#!/usr/bin/env python3
"""Host checks for the IDF CYD control envelope, Xtensa/RISC-V objects, and NFC NDEF.

Command parsing and MQTT run in Xu (examples/esp32/idf_cyd/xu/app.xu, using
#embedded/bluetooth/control and #embedded/mqtt). This checks:
1. The shared Xu parser on the host,
2. That app.xu builds as both Xtensa (ESP32) and RISC-V (ESP32-C3)
   relocatable objects with expected exports and C host references,
3. The C HID report map and calibration hooks in hid_abs.c,
4. The NTAG213 NDEF encoder/decoder and node URI builder in nfc_ndef.py.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from companion_repos import project_root

ROOT = Path(__file__).resolve().parents[1]
CYD = project_root("examples") / "examples/esp32/idf_cyd"
XU = ROOT / "bin/xu"

sys.path.insert(0, str(CYD / "scripts"))
import nfc_ndef  # noqa: E402

PROBE = """@main
#embedded/bluetooth/control

fn show(bytes string) {
    command := control.parse(&bytes)
    $line := "0"
    if command.valid { line = "1" }
    line = line + " " + str(command.op) + " " + str(command.target) + " " + str(command.report.len)
    for i in 0:command.report.len { line = line + " " + str(command.report[i]) }
    println(line)
}

fn main() {
%s
}
"""

CASES = [
    '{"id":"tap-1","op":"hid.mouse","report":[1,255,63,255,63]}',
    '{"id":"tap-t2","op":"hid.mouse","target":2,"report":[1,255,63,255,63]}',
    '{"id":"bad-target","op":"hid.mouse","target":4,"report":[1,255,63,255,63]}',
    '{"id":"over","op":"hid.mouse","report":[0,0,128,0,0]}',
    '{"id":"status-1","op":"status"}',
    '{"id":"key-1","op":"hid.keyboard","report":[0,0,115,0,0,0,0,0]}',
    '{"id":"scr-1","op":"screen.size","target":1,"report":[56,4,128,7]}',
    '{"id":"rst-1","op":"wifi.reset"}',
]


def xu_env() -> dict[str, str]:
    env = dict(os.environ)
    env["XU_ROOT"] = str(ROOT)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    env["XUPATH"] = str(ROOT / "src")
    return env


def parse_cases() -> list[list[int]]:
    calls = "\n".join("    show(%s)" % ('"' + c.replace('"', '\\"') + '"') for c in CASES)
    with tempfile.TemporaryDirectory(prefix="xu-idf-cyd-") as tmp:
        src = Path(tmp) / "probe.xu"
        exe = Path(tmp) / "probe"
        src.write_text(PROBE % calls)
        subprocess.check_call([str(XU), "build", str(src), "-o", str(exe)], cwd=ROOT, env=xu_env())
        out = subprocess.check_output([str(exe)], text=True, env=xu_env())
    return [list(map(int, line.split())) for line in out.splitlines()]


def check_app_object(triple: str, expected_machine: int, extra_flags: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="xu-idf-cyd-") as tmp:
        stage = Path(tmp) / "xu_src"
        stage.mkdir()
        for src in [*sorted((CYD / "xu").glob("*.xu")), CYD.parent / "status_demo/ui.xu"]:
            shutil.copy(src, stage / src.name)
        obj = Path(tmp) / "xu_app.o"
        subprocess.check_call(
            [str(XU), "build", "--target", triple, *extra_flags, "--emit-obj", "-o", str(obj),
             *map(str, sorted(stage.glob("*.xu")))],
            cwd=ROOT,
            env=xu_env(),
        )
        data = obj.read_bytes()
    assert data[:4] == b"\x7fELF" and data[4] == 1, f"{triple}: ELF32 object expected"
    got_machine = int.from_bytes(data[18:20], "little")
    assert got_machine == expected_machine, f"{triple}: e_machine={got_machine}, expected {expected_machine}"
    for sym in (
        b"xu_rt_init",
        b"_rom_cb_xu_main_xu_app_main",
        b"_rt_bare_heap_live",
        b"xu_host_hid_mouse",
        b"xu_host_lcd_write",
        b"xu_host_tcp_send",
        b"xu_host_config_len",
        b"xu_host_config_copy",
    ):
        assert sym in data, f"{triple}: {sym.decode()} missing from xu_app.o"


def check_nfc_ndef() -> None:
    uri = nfc_ndef.build_node_uri(
        base_url="https://xuplay.local/esp",
        hid_name="XU-CYD-02",
        bt_mac="98:C3:77:F5:3B:68",
        mqtt_root="xu/esp32/cyd",
    )
    assert uri == "https://xuplay.local/esp?id=cyd&ble=XU-CYD-02&mac=98C377F53B68&root=xu%2Fesp32%2Fcyd", uri
    ndef = nfc_ndef.encode_ndef_message([nfc_ndef.encode_uri_record(uri)])
    tlv = nfc_ndef.wrap_type2_tlv(ndef)
    assert len(tlv) <= nfc_ndef.NTAG213_USER_BYTES
    parsed = nfc_ndef.decode_ndef_message(nfc_ndef.decode_type2_tlv(tlv))
    assert len(parsed) == 1 and parsed[0]["kind"] == "uri" and parsed[0]["uri"] == uri
    assert parsed[0]["prefix_code"] == 4

    # Multi-record round-trip (URI + Text) within NTAG213 budget.
    multi = nfc_ndef.encode_ndef_message([
        nfc_ndef.encode_uri_record("https://xuplay.local/esp?id=cyd&ble=XU-CYD-02&mac=98C377F53B68"),
        nfc_ndef.encode_text_record("XU-CYD-02", lang="en"),
    ])
    multi_tlv = nfc_ndef.wrap_type2_tlv(multi)
    assert len(multi_tlv) <= nfc_ndef.NTAG213_USER_BYTES
    parsed_multi = nfc_ndef.decode_ndef_message(nfc_ndef.decode_type2_tlv(multi_tlv))
    assert len(parsed_multi) == 2
    assert parsed_multi[1]["kind"] == "text" and parsed_multi[1]["text"] == "XU-CYD-02"

    # Page alignment for NTAG213 user memory.
    pages = nfc_ndef.format_ntag213_pages(tlv)
    assert pages[0][0] == 4 and all(len(p[1]) == 4 for p in pages)

    # Overflow guard: exceeding 144 bytes must raise ValueError.
    too_long = "https://xuplay.local/esp?" + ("x" * 160)
    try:
        nfc_ndef.wrap_type2_tlv(nfc_ndef.encode_ndef_message([nfc_ndef.encode_uri_record(too_long)]))
        raise AssertionError("expected NTAG213 capacity overflow error")
    except ValueError:
        pass

    # Fallback omits &root when base URL leaves room only for id/ble/mac.
    tight_base = "https://example.com/" + ("a" * 68)
    fallback_uri = nfc_ndef.build_node_uri(
        base_url=tight_base,
        hid_name="XU-CYD-02",
        bt_mac="98:C3:77:F5:3B:68",
        mqtt_root="xu/esp32/cyd",
    )
    assert "&root=" not in fallback_uri and "&mac=98C377F53B68" in fallback_uri


def main() -> int:
    tap, tap_t2, bad_target, over, status, key, scr, rst = parse_cases()
    assert tap[:4] == [1, 7, -1, 5], "absolute mouse envelope must parse with default target -1"
    assert tap_t2[:4] == [1, 7, 2, 5], "explicit target 2 must parse"
    assert bad_target[0] == 0, "target >= 4 must be rejected"
    x = tap[5] | (tap[6] << 8)
    y = tap[7] | (tap[8] << 8)
    assert x == 16383 and y == 16383
    assert over[0] == 0, "axis above 32767 must be rejected"
    assert status[0] == 1
    assert key[0] == 1
    assert scr[:4] == [1, 10, 1, 4]
    assert rst[:4] == [1, 9, -1, 0]

    app = (CYD / "xu/app.xu").read_text()
    assert "command.op == control.MOUSE && command.report.len != 5" in app, \
        "CYD app must reject relative 4-byte mouse reports at MQTT layer"
    assert '\\"nfc_uri\\"' in app and '\\"bt_mac\\"' in app

    check_app_object("xtensa-esp32-none", 94, [])
    check_app_object("riscv32imac-none", 243, ["--allow-int64-pairs"])

    # Report map in hid_abs.c exposes standard relative mouse for iOS AssistiveTouch
    # while hid_abs_send_mouse_to converts 5-byte 0..32767 MQTT reports per peer.
    hid = (CYD / "main/hid_abs.c").read_text()
    hid_compact = hid.replace(" ", "").replace("\n", "")
    assert "0x81,0x06" in hid_compact, "hid_abs report map must advertise standard relative mouse Input"
    assert "0x15,0x81" in hid_compact and "0x25,0x7F" in hid_compact, "relative logical bounds -127..127 required"
    assert "s_last_x" in hid and "s_last_y" in hid and "hid_abs_set_screen_size" in hid

    host_c = (CYD / "main/xu_host.c").read_text()
    assert "xu_host_nfc_uri" in host_c and "144" in host_c

    readme = (CYD / "README.md").read_text()
    assert "2097152" in readme and "partitions.csv" in readme
    assert "IDF_VERSION" in readme

    check_nfc_ndef()
    print("idf_cyd control, xtensa/riscv object, and NFC NDEF checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
