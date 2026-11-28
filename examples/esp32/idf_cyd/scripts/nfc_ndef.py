#!/usr/bin/env python3
"""NTAG213 NDEF encoder/decoder and ESP32 node tag provisioning helper.

The FoloToy AI Passport (ESP32-C3) includes a passive NTAG213 tag (144 bytes
of user memory, pages 4..39) that is not wired to ESP32 GPIOs. The firmware
publishes each node's identity and canonical NFC URI over serial and MQTT
(/status); this tool builds, inspects, verifies and writes matching NDEF data.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

NTAG213_USER_BYTES = 144
NTAG213_PAGE_SIZE = 4
NTAG213_FIRST_USER_PAGE = 4
NTAG213_PAGE_COUNT = NTAG213_USER_BYTES // NTAG213_PAGE_SIZE

# NFC Forum URI Record Type Definition prefix table (code -> prefix).
URI_PREFIXES: tuple[str, ...] = (
    "",
    "http://www.",
    "https://www.",
    "http://",
    "https://",
    "tel:",
    "mailto:",
    "ftp://anonymous:anonymous@",
    "ftp://ftp.",
    "ftps://",
    "sftp://",
    "smb://",
    "nfs://",
    "ftp://",
    "dav://",
    "news:",
    "telnet://",
    "imap:",
    "rtsp://",
    "urn:",
    "pop:",
    "sip:",
    "sips:",
    "tftp:",
    "btspp://",
    "btl2cap://",
    "btgoep://",
    "tcpobex://",
    "irdaobex://",
    "file://",
    "urn:epc:id:",
    "urn:epc:tag:",
    "urn:epc:pat:",
    "urn:epc:raw:",
    "urn:epc:",
    "urn:nfc:",
)

SCRIPT_DIR = Path(__file__).resolve().parent
CYD_ROOT = SCRIPT_DIR.parent
ANDROID_WRITER_DIR = CYD_ROOT / "tools" / "android_nfc_writer"


def uri_prefix_code(uri: str) -> tuple[int, str]:
    """Return (prefix_code, remainder) picking the longest matching NFC URI prefix."""
    best_code = 0
    best_len = 0
    for code, prefix in enumerate(URI_PREFIXES):
        if code == 0 or not prefix:
            continue
        if uri.startswith(prefix) and len(prefix) > best_len:
            best_code = code
            best_len = len(prefix)
    return best_code, uri[best_len:]


def encode_record(
    tnf: int,
    rec_type: bytes,
    payload: bytes,
    rec_id: bytes = b"",
    mb: bool = True,
    me: bool = True,
) -> bytes:
    """Encode a single NDEF record."""
    if not (0 <= tnf <= 7):
        raise ValueError(f"invalid TNF: {tnf}")
    if len(rec_type) > 255 or len(rec_id) > 255:
        raise ValueError("NDEF type/id length exceeds 255 bytes")
    sr = len(payload) < 256
    il = len(rec_id) > 0
    flags = (
        (0x80 if mb else 0)
        | (0x40 if me else 0)
        | (0x10 if sr else 0)
        | (0x08 if il else 0)
        | (tnf & 0x07)
    )
    out = bytearray([flags, len(rec_type)])
    if sr:
        out.append(len(payload))
    else:
        out.extend(struct.pack(">I", len(payload)))
    if il:
        out.append(len(rec_id))
    out.extend(rec_type)
    if il:
        out.extend(rec_id)
    out.extend(payload)
    return bytes(out)


def encode_uri_record(uri: str, rec_id: bytes = b"") -> tuple[int, bytes, bytes, bytes]:
    """Return raw record tuple (tnf, type, payload, id) for a Well-Known URI record."""
    if not uri:
        raise ValueError("URI must not be empty")
    code, tail = uri_prefix_code(uri)
    payload = bytes([code]) + tail.encode("utf-8")
    return (0x01, b"U", payload, rec_id)


def encode_text_record(text: str, lang: str = "en", rec_id: bytes = b"") -> tuple[int, bytes, bytes, bytes]:
    """Return raw record tuple (tnf, type, payload, id) for a UTF-8 Well-Known Text record."""
    lang_bytes = lang.encode("ascii")
    if len(lang_bytes) > 63:
        raise ValueError("language code too long")
    payload = bytes([len(lang_bytes) & 0x3F]) + lang_bytes + text.encode("utf-8")
    return (0x01, b"T", payload, rec_id)


def encode_mime_record(mime_type: str, data: bytes, rec_id: bytes = b"") -> tuple[int, bytes, bytes, bytes]:
    """Return raw record tuple (tnf, type, payload, id) for a Media-type record."""
    return (0x02, mime_type.encode("ascii"), data, rec_id)


def encode_ndef_message(records: list[tuple[int, bytes, bytes, bytes]]) -> bytes:
    """Encode a list of record tuples into one NDEF message."""
    if not records:
        raise ValueError("at least one NDEF record is required")
    buf = bytearray()
    last = len(records) - 1
    for idx, (tnf, rec_type, payload, rec_id) in enumerate(records):
        buf.extend(
            encode_record(
                tnf=tnf,
                rec_type=rec_type,
                payload=payload,
                rec_id=rec_id,
                mb=(idx == 0),
                me=(idx == last),
            )
        )
    return bytes(buf)


def wrap_type2_tlv(ndef_bytes: bytes, max_user_bytes: int = NTAG213_USER_BYTES) -> bytes:
    """Wrap an NDEF message in NFC Forum Type 2 Tag TLV framing (0x03 ... 0xFE)."""
    n = len(ndef_bytes)
    if n < 0xFF:
        tlv = bytes([0x03, n]) + ndef_bytes + b"\xFE"
    elif n <= 0xFFFF:
        tlv = bytes([0x03, 0xFF, (n >> 8) & 0xFF, n & 0xFF]) + ndef_bytes + b"\xFE"
    else:
        raise ValueError("NDEF message exceeds 64 KiB Type 2 limit")
    if max_user_bytes > 0 and len(tlv) > max_user_bytes:
        raise ValueError(
            f"Type 2 TLV requires {len(tlv)} bytes, exceeding NTAG213 capacity ({max_user_bytes} bytes)"
        )
    return tlv


def decode_ndef_message(data: bytes) -> list[dict[str, Any]]:
    """Decode an NDEF message into a list of parsed record dictionaries."""
    records: list[dict[str, Any]] = []
    pos = 0
    saw_end = False
    while pos < len(data):
        flags = data[pos]
        pos += 1
        mb = bool(flags & 0x80)
        me = bool(flags & 0x40)
        cf = bool(flags & 0x20)
        sr = bool(flags & 0x10)
        il = bool(flags & 0x08)
        tnf = flags & 0x07
        if cf:
            raise ValueError("chunked NDEF records are not supported")
        if not records and not mb:
            raise ValueError("first NDEF record missing MB flag")
        if pos >= len(data):
            raise ValueError("truncated NDEF record header")
        type_len = data[pos]
        pos += 1
        if sr:
            if pos >= len(data):
                raise ValueError("truncated SR payload length")
            payload_len = data[pos]
            pos += 1
        else:
            if pos + 4 > len(data):
                raise ValueError("truncated 32-bit payload length")
            payload_len = struct.unpack(">I", data[pos : pos + 4])[0]
            pos += 4
        id_len = 0
        if il:
            if pos >= len(data):
                raise ValueError("truncated ID length")
            id_len = data[pos]
            pos += 1
        if pos + type_len + id_len + payload_len > len(data):
            raise ValueError("truncated NDEF record body")
        rec_type = data[pos : pos + type_len]
        pos += type_len
        rec_id = data[pos : pos + id_len]
        pos += id_len
        payload = data[pos : pos + payload_len]
        pos += payload_len

        item: dict[str, Any] = {
            "tnf": tnf,
            "type": rec_type.decode("ascii", "replace"),
            "id": rec_id.decode("utf-8", "replace") if rec_id else "",
            "payload_len": len(payload),
            "payload_hex": payload.hex(),
        }
        if tnf == 0x01 and rec_type == b"U" and payload:
            code = payload[0]
            prefix = URI_PREFIXES[code] if code < len(URI_PREFIXES) else ""
            item["kind"] = "uri"
            item["prefix_code"] = code
            item["uri"] = prefix + payload[1:].decode("utf-8", "replace")
        elif tnf == 0x01 and rec_type == b"T" and payload:
            status = payload[0]
            lang_len = status & 0x3F
            is_utf16 = bool(status & 0x80)
            lang = payload[1 : 1 + lang_len].decode("ascii", "replace")
            raw_text = payload[1 + lang_len :]
            encoding = "utf-16" if is_utf16 else "utf-8"
            item["kind"] = "text"
            item["lang"] = lang
            item["text"] = raw_text.decode(encoding, "replace")
        elif tnf == 0x02:
            item["kind"] = "mime"
            item["mime"] = rec_type.decode("ascii", "replace")
            item["text"] = payload.decode("utf-8", "replace")
        else:
            item["kind"] = "raw"
        records.append(item)
        if me:
            saw_end = True
            break
    if not records or not saw_end:
        raise ValueError("incomplete NDEF message (missing ME flag)")
    return records


def decode_type2_tlv(raw: bytes) -> bytes:
    """Extract the NDEF Message TLV (0x03) payload from Type 2 tag bytes."""
    pos = 0
    while pos < len(raw):
        tag = raw[pos]
        pos += 1
        if tag == 0x00:
            continue
        if tag == 0xFE:
            break
        if pos >= len(raw):
            raise ValueError("truncated TLV length")
        length = raw[pos]
        pos += 1
        if length == 0xFF:
            if pos + 2 > len(raw):
                raise ValueError("truncated 3-byte TLV length")
            length = (raw[pos] << 8) | raw[pos + 1]
            pos += 2
        if pos + length > len(raw):
            raise ValueError("truncated TLV value")
        value = raw[pos : pos + length]
        pos += length
        if tag == 0x03:
            return value
    raise ValueError("NDEF Message TLV (0x03) not found")


def format_ntag213_pages(tlv: bytes) -> list[tuple[int, bytes]]:
    """Split Type 2 TLV bytes into 4-byte NTAG213 pages starting at page 4."""
    if len(tlv) > NTAG213_USER_BYTES:
        raise ValueError(f"TLV size {len(tlv)} exceeds {NTAG213_USER_BYTES} bytes")
    padded = tlv + b"\x00" * ((NTAG213_PAGE_SIZE - (len(tlv) % NTAG213_PAGE_SIZE)) % NTAG213_PAGE_SIZE)
    pages = []
    for i in range(0, len(padded), NTAG213_PAGE_SIZE):
        pages.append((NTAG213_FIRST_USER_PAGE + (i // NTAG213_PAGE_SIZE), padded[i : i + NTAG213_PAGE_SIZE]))
    return pages


def build_node_uri(
    base_url: str,
    hid_name: str,
    bt_mac: str = "",
    mqtt_root: str = "xu/esp32/cyd",
    node_id: str = "",
    max_user_bytes: int = NTAG213_USER_BYTES,
) -> str:
    """Build canonical ESP32 node URI matching xu_host.c's rebuild_nfc_identity()."""
    clean_root = (mqtt_root or "xu/esp32/cyd").strip()
    derived_id = node_id.strip() if node_id.strip() else (clean_root.rsplit("/", 1)[-1] or "cyd")
    mac_hex = re.sub(r"[^0-9A-Fa-f]", "", bt_mac or "").upper()

    sep = "&" if "?" in base_url else "?"
    params = [
        ("id", derived_id),
        ("ble", hid_name or "XU-CYD-02"),
    ]
    if mac_hex:
        params.append(("mac", mac_hex))

    def render(pairs: list[tuple[str, str]]) -> str:
        qs = "&".join(f"{k}={urllib.parse.quote(v, safe='-_.~')}" for k, v in pairs)
        return f"{base_url}{sep}{qs}"

    full_uri = render(params + [("root", clean_root)])
    try:
        ndef = encode_ndef_message([encode_uri_record(full_uri)])
        wrap_type2_tlv(ndef, max_user_bytes=max_user_bytes)
        return full_uri
    except ValueError:
        short_uri = render(params)
        ndef = encode_ndef_message([encode_uri_record(short_uri)])
        wrap_type2_tlv(ndef, max_user_bytes=max_user_bytes)
        return short_uri


def read_provision_file(path: Path) -> dict[str, str]:
    """Read key=value settings from sdkconfig.provision."""
    vals: dict[str, str] = {}
    if not path.exists():
        return vals
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r'^(CONFIG_XU_[A-Z0-9_]+)="(.*)"$', line.strip())
        if m:
            vals[m.group(1)] = m.group(2)
    return vals


def _mqtt_encode_rem_len(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n % 128
        n //= 128
        if n > 0:
            b |= 0x80
        out.append(b)
        if n == 0:
            break
    return bytes(out)


def _mqtt_read_packet(sock: socket.socket, deadline: float) -> tuple[int, bytes] | None:
    sock.settimeout(max(0.1, deadline - time.time()))
    hdr = sock.recv(1)
    if not hdr:
        return None
    mult = 1
    rem = 0
    for _ in range(4):
        b = sock.recv(1)
        if not b:
            return None
        val = b[0]
        rem += (val & 0x7F) * mult
        if (val & 0x80) == 0:
            break
        mult *= 128
    body = bytearray()
    while len(body) < rem:
        sock.settimeout(max(0.1, deadline - time.time()))
        chunk = sock.recv(rem - len(body))
        if not chunk:
            break
        body.extend(chunk)
    return hdr[0], bytes(body)


def fetch_mqtt_status(host: str, port: int, topic_root: str, timeout: float = 3.0) -> dict[str, Any]:
    """Subscribe to <topic_root>/status over plain MQTT 3.1.1 and return parsed JSON."""
    status_topic = f"{topic_root.rstrip('/')}/status"
    cid = f"xu-nfc-{os.getpid()}".encode("ascii")[:23]
    connect_body = b"\x00\x04MQTT\x04\x02\x00\x14" + struct.pack(">H", len(cid)) + cid
    connect_pkt = b"\x10" + _mqtt_encode_rem_len(len(connect_body)) + connect_body

    topic_b = status_topic.encode("utf-8")
    sub_body = struct.pack(">HH", 1, len(topic_b)) + topic_b + b"\x00"
    sub_pkt = b"\x82" + _mqtt_encode_rem_len(len(sub_body)) + sub_body

    deadline = time.time() + timeout
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(connect_pkt)
        pkt = _mqtt_read_packet(sock, deadline)
        if not pkt or (pkt[0] >> 4) != 2 or len(pkt[1]) < 2 or pkt[1][1] != 0:
            raise RuntimeError("MQTT CONNACK rejected")
        sock.sendall(sub_pkt)
        while time.time() < deadline:
            pkt = _mqtt_read_packet(sock, deadline)
            if not pkt:
                break
            ptype = pkt[0] >> 4
            if ptype == 3:
                body = pkt[1]
                tlen = struct.unpack(">H", body[:2])[0]
                pos = 2 + tlen
                if pkt[0] & 0x06:
                    pos += 2
                payload = body[pos:].decode("utf-8", "replace").strip()
                if payload in ("", "0"):
                    continue
                data = json.loads(payload)
                if isinstance(data, dict):
                    return data
        raise TimeoutError(f"no online status message received on {status_topic}")


def fetch_serial_nfc_info(port: str, timeout: float = 12.0, reset: bool = True) -> dict[str, str]:
    """Capture ESP32 boot log from serial port and extract NFC URI / BT MAC / HID name."""
    try:
        import serial  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "pyserial is not available in this Python; run with ESP-IDF python or pass --mqtt-host"
        ) from exc

    info: dict[str, str] = {}
    ser = serial.Serial(port, 115200, timeout=0.25)
    try:
        if reset:
            ser.dtr = False
            ser.rts = True
            time.sleep(0.12)
            ser.rts = False
            time.sleep(0.35)
        end = time.time() + timeout
        while time.time() < end:
            raw = ser.readline()
            if not raw:
                continue
            line = re.sub(r"\x1b\[[0-9;]*m", "", raw.decode("utf-8", "replace")).strip()
            m_uri = re.search(r"Passive NFC \(NTAG213\): uri=(\S+)", line)
            if m_uri:
                info["nfc_uri"] = m_uri.group(1)
            m_stage2 = re.search(r"Stage 2 HID ready:.*root=(\S+)\s+HID=(\S+)\s+NFC=(\S+)", line)
            if m_stage2:
                info["mqtt_root"] = m_stage2.group(1)
                info["hid_name"] = m_stage2.group(2)
                info["nfc_uri"] = m_stage2.group(3)
                break
            if "nfc_uri" in info and "BLE Provisioning" in line:
                break
    finally:
        ser.close()
    if "nfc_uri" not in info:
        raise TimeoutError(f"did not observe NFC URI log on {port} within {timeout}s")
    return info


def build_payload_from_args(args: argparse.Namespace) -> tuple[str, bytes, bytes]:
    """Resolve URI + optional Text/MIME records and validate NTAG213 capacity."""
    uri = args.uri or ""
    if not uri:
        prov = read_provision_file(Path(args.provision))
        mqtt_root = args.topic_root or prov.get("CONFIG_XU_MQTT_ROOT", "xu/esp32/cyd")
        hid_name = args.hid_name or prov.get("CONFIG_XU_HID_NAME", "XU-CYD-02")
        if hid_name == "XU-IDF-HID":
            hid_name = "XU-CYD-02"
        base_url = args.base_url or prov.get("CONFIG_XU_NFC_URL", "https://xuplay.local/esp")
        bt_mac = args.mac or ""

        if args.mqtt_host:
            st = fetch_mqtt_status(args.mqtt_host, args.mqtt_port, mqtt_root, timeout=args.timeout)
            uri = str(st.get("nfc_uri") or "")
            bt_mac = bt_mac or str(st.get("bt_mac") or "")
            hid_name = str(st.get("hid_name") or hid_name)
        elif args.port:
            info = fetch_serial_nfc_info(args.port, timeout=args.timeout, reset=not args.no_reset)
            uri = info.get("nfc_uri", "")

        if not uri:
            uri = build_node_uri(
                base_url=base_url,
                hid_name=hid_name,
                bt_mac=bt_mac,
                mqtt_root=mqtt_root,
                node_id=args.node_id or "",
                max_user_bytes=args.max_bytes,
            )

    records: list[tuple[int, bytes, bytes, bytes]] = [encode_uri_record(uri)]
    if getattr(args, "text", ""):
        records.append(encode_text_record(args.text, lang=getattr(args, "lang", "en")))
    if getattr(args, "mime_type", "") and getattr(args, "mime_data", ""):
        records.append(encode_mime_record(args.mime_type, args.mime_data.encode("utf-8")))

    ndef = encode_ndef_message(records)
    tlv = wrap_type2_tlv(ndef, max_user_bytes=args.max_bytes)
    # Round-trip sanity check before returning.
    parsed = decode_ndef_message(decode_type2_tlv(tlv))
    if not parsed or parsed[0].get("uri") != uri:
        raise AssertionError("NDEF round-trip check failed")
    return uri, ndef, tlv


def print_summary(uri: str, ndef: bytes, tlv: bytes, max_bytes: int) -> None:
    parsed = decode_ndef_message(decode_type2_tlv(tlv))
    print(f"URI      : {uri}")
    print(f"NDEF     : {len(ndef)} bytes ({len(parsed)} record(s))")
    print(f"TLV      : {len(tlv)} / {max_bytes} bytes (NTAG213 user memory)")
    print(f"NDEF hex : {ndef.hex()}")
    print(f"TLV hex  : {tlv.hex()}")
    print("Records  :")
    for idx, rec in enumerate(parsed):
        print(f"  [{idx}] kind={rec.get('kind')} type={rec.get('type')} payload={rec.get('payload_len')}B -> {rec.get('uri') or rec.get('text') or rec.get('payload_hex')}")
    if max_bytes <= NTAG213_USER_BYTES:
        print("NTAG213 pages:")
        for page_no, page_bytes in format_ntag213_pages(tlv):
            print(f"  Page {page_no:02d} (0x{page_no:02X}): {page_bytes.hex(' ')}")


def write_android(args: argparse.Namespace) -> int:
    adb = shutil.which("adb")
    if not adb:
        expanded = Path.home() / "Library/Android/sdk/platform-tools/adb"
        if expanded.exists():
            adb = str(expanded)
    if not adb:
        raise RuntimeError("adb not found on PATH or ~/Library/Android/sdk/platform-tools/adb")

    uri, ndef, tlv = build_payload_from_args(args)
    print_summary(uri, ndef, tlv, args.max_bytes)

    if args.build_apk or not (ANDROID_WRITER_DIR / "build" / "xu-nfc-writer.apk").exists():
        build_script = ANDROID_WRITER_DIR / "build.sh"
        subprocess.check_call(["bash", str(build_script)])
    apk = ANDROID_WRITER_DIR / "build" / "xu-nfc-writer.apk"

    adb_base = [adb] + (["-s", args.adb_serial] if args.adb_serial else [])
    subprocess.check_call(adb_base + ["install", "-r", "-t", str(apk)])
    subprocess.run(adb_base + ["logcat", "-c"], check=False)

    cmd = adb_base + [
        "shell",
        "am",
        "start",
        "-W",
        "-n",
        "org.xulang.nfcwriter/.MainActivity",
        "--es",
        "mode",
        "write",
        "--es",
        "uri",
        uri,
    ]
    if args.text:
        cmd.extend(["--es", "text", args.text])
    subprocess.check_call(cmd)
    print("\nTap the Android phone's NFC antenna to the FoloToy AI Passport back cover (NTAG213)...")

    proc = subprocess.Popen(
        adb_base + ["logcat", "-v", "raw", "-s", "XuNfcWriter:I"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.time() + args.wait_tap
    try:
        assert proc.stdout is not None
        while time.time() < deadline:
            line = proc.stdout.readline()
            if not line:
                time.sleep(0.1)
                continue
            line = line.strip()
            if not line:
                continue
            print(f"[phone] {line}")
            if line.startswith("XU_NFC_WRITE_OK"):
                return 0
            if line.startswith("XU_NFC_WRITE_ERR"):
                return 1
        raise TimeoutError(f"timed out after {args.wait_tap}s waiting for NFC tap")
    finally:
        proc.terminate()
        proc.wait(timeout=2)


def add_common_node_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--uri", default="", help="Explicit NDEF URI (skips auto-discovery)")
    p.add_argument("--base-url", default="", help="Base URL when building canonical node URI")
    p.add_argument("--node-id", default="", help="Explicit node id override")
    p.add_argument("--hid-name", default="", help="Explicit BLE HID name override")
    p.add_argument("--mac", default="", help="Bluetooth MAC address (AA:BB:CC:DD:EE:FF)")
    p.add_argument("--topic-root", default="", help="MQTT topic root override")
    p.add_argument("--provision", default=str(CYD_ROOT / "sdkconfig.provision"), help="Path to sdkconfig.provision")
    p.add_argument("--mqtt-host", default="", help="Query live node /status from this MQTT broker IP/host")
    p.add_argument("--mqtt-port", type=int, default=1883, help="MQTT broker port")
    p.add_argument("--port", default="", help="Read canonical NFC URI from ESP32 serial console")
    p.add_argument("--no-reset", action="store_true", help="Do not pulse DTR/RTS when reading serial")
    p.add_argument("--timeout", type=float, default=12.0, help="Discovery timeout seconds")
    p.add_argument("--text", default="", help="Optional UTF-8 Text NDEF record")
    p.add_argument("--lang", default="en", help="Language code for --text record")
    p.add_argument("--mime-type", default="", help="Optional MIME type record")
    p.add_argument("--mime-data", default="", help="Optional MIME payload string")
    p.add_argument("--max-bytes", type=int, default=NTAG213_USER_BYTES, help="Type 2 user memory budget (default 144)")
    p.add_argument("--out-ndef", default="", help="Write raw NDEF bytes to file")
    p.add_argument("--out-tlv", default="", help="Write Type 2 TLV bytes to file")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NTAG213 NDEF encoder/decoder & ESP32 NFC provisioning tool")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_enc = sub.add_parser("encode", help="Encode NDEF + NTAG213 Type 2 TLV for an ESP32 node")
    add_common_node_args(p_enc)

    p_dec = sub.add_parser("decode", help="Decode NDEF or Type 2 TLV hex/binary")
    p_dec.add_argument("--hex", default="", help="Hex bytes to decode")
    p_dec.add_argument("--file", default="", help="Binary file to decode")
    p_dec.add_argument("--tlv", action="store_true", help="Input is Type 2 TLV (0x03 ... 0xFE) rather than raw NDEF")

    p_android = sub.add_parser("write-android", help="Write & verify NTAG213 via ADB-connected Android NFC phone")
    add_common_node_args(p_android)
    p_android.add_argument("--adb-serial", default="", help="Target ADB device serial")
    p_android.add_argument("--build-apk", action="store_true", help="Force rebuild of Android NFC writer APK")
    p_android.add_argument("--wait-tap", type=float, default=60.0, help="Seconds to wait for NFC tap")

    args = parser.parse_args(argv)
    if args.cmd == "decode":
        raw = bytes.fromhex(args.hex.replace(" ", "")) if args.hex else Path(args.file).read_bytes()
        ndef = decode_type2_tlv(raw) if args.tlv else raw
        print(json.dumps(decode_ndef_message(ndef), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "write-android":
        return write_android(args)

    uri, ndef, tlv = build_payload_from_args(args)
    if args.out_ndef:
        Path(args.out_ndef).write_bytes(ndef)
    if args.out_tlv:
        Path(args.out_tlv).write_bytes(tlv)
    print_summary(uri, ndef, tlv, args.max_bytes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
