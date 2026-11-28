#!/usr/bin/env python3
"""XU-ZERO USB Serial/JTAG Companion Tool.

Communicates safely with XU-ZERO over ESP32-C3 USB Serial/JTAG without
asserting DTR/RTS reset/boot lines.
"""

from __future__ import annotations

import argparse
import base64
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Iterable, Tuple

try:
    import termios  # type: ignore
except ImportError:
    termios = None

try:
    import serial  # type: ignore
except ImportError:
    serial = None


def rgb565_to_rgb888(val: int) -> Tuple[int, int, int]:
    r5 = (val >> 11) & 0x1F
    g6 = (val >> 5) & 0x3F
    b5 = val & 0x1F
    r = (r5 << 3) | (r5 >> 2)
    g = (g6 << 2) | (g6 >> 4)
    b = (b5 << 3) | (b5 >> 2)
    return (r, g, b)


def encode_png_rgb(width: int, height: int, rgb_bytes: bytes) -> bytes:
    """Encode packed RGB888 bytes into a valid PNG image using stdlib only."""
    expected = width * height * 3
    if len(rgb_bytes) != expected:
        raise ValueError(f"Expected {expected} RGB bytes, got {len(rgb_bytes)}")

    raw_rows = bytearray()
    stride = width * 3
    for y in range(height):
        raw_rows.append(0)  # filter type 0 (None)
        raw_rows.extend(rgb_bytes[y * stride : (y + 1) * stride])

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def decode_screen_lines(lines: Iterable[str]) -> Tuple[int, int, bytes]:
    """Decode @SCR_BEGIN / @F / @P / @SCR_END stream into (w, h, rgb888_bytes)."""
    width, height = 240, 320
    started = False
    ended = False
    fb = bytearray()

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@SCR_BEGIN "):
            parts = line.split()
            width = int(parts[1])
            height = int(parts[2])
            fb = bytearray(width * height * 3)
            started = True
            ended = False
        elif line.startswith("@F ") and started:
            parts = line.split()
            x, y, w, h = int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])
            col = int(parts[5], 16)
            r, g, b = rgb565_to_rgb888(col)
            row_bytes = bytes((r, g, b)) * max(0, min(w, width - x))
            if not row_bytes:
                continue
            for py in range(max(0, y), min(height, y + h)):
                x0 = max(0, x)
                off = (py * width + x0) * 3
                fb[off : off + len(row_bytes)] = row_bytes
        elif line.startswith("@P ") and started:
            parts = line.split(None, 5)
            if len(parts) < 6:
                continue
            x, y, w, h = int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])
            hex_stream = parts[5].strip()
            total = w * h
            idx = 0
            pos = 0
            nhex = len(hex_stream)
            while pos + 6 <= nhex and idx < total:
                run = int(hex_stream[pos : pos + 2], 16)
                col = int(hex_stream[pos + 2 : pos + 6], 16)
                pos += 6
                r, g, b = rgb565_to_rgb888(col)
                for _ in range(run):
                    if idx >= total:
                        break
                    px = x + (idx % w)
                    py = y + (idx // w)
                    if 0 <= px < width and 0 <= py < height:
                        off = (py * width + px) * 3
                        fb[off] = r
                        fb[off + 1] = g
                        fb[off + 2] = b
                    idx += 1
        elif line == "@SCR_END" and started:
            ended = True
            break

    if not started or not ended:
        raise RuntimeError(f"Incomplete screen stream (started={started}, ended={ended})")
    return width, height, bytes(fb)


def open_serial(port: str, baud: int = 115200):
    if serial is None:
        raise RuntimeError("pyserial is not installed in the active Python environment")
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.25
    ser.dsrdtr = False
    ser.rtscts = False
    ser.rts = False
    ser.dtr = True
    ser.open()
    if termios is not None:
        try:
            attrs = termios.tcgetattr(ser.fileno())
            attrs[2] &= ~termios.HUPCL
            termios.tcsetattr(ser.fileno(), termios.TCSANOW, attrs)
        except Exception:
            pass
    return ser


def send_cmd(ser, cmd: str, wait_prefix: str = "@OK", timeout_s: float = 3.0) -> list[str]:
    ser.reset_input_buffer()
    ser.write((cmd.rstrip("\r\n") + "\n").encode("utf-8"))
    ser.flush()
    out: list[str] = []
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        raw = ser.readline()
        if not raw:
            continue
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.append(line)
        if line.startswith(wait_prefix) or line.startswith("@ERR"):
            break
    return out


def read_extra_lines(ser, quiet_s: float = 0.25) -> list[str]:
    lines: list[str] = []
    deadline = time.monotonic() + quiet_s
    while time.monotonic() < deadline:
        raw = ser.readline()
        if raw:
            lines.append(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
            deadline = time.monotonic() + quiet_s
    return lines


def cmd_screenshot(ser, out_path: Path, timeout_s: float = 12.0) -> None:
    ser.reset_input_buffer()
    ser.write(b"screen\n")
    ser.flush()
    captured: list[str] = []
    deadline = time.monotonic() + timeout_s
    started = False
    while time.monotonic() < deadline:
        raw = ser.readline()
        if not raw:
            continue
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        if line.startswith("@SCR_BEGIN "):
            started = True
        if started:
            captured.append(line)
            if line == "@SCR_END":
                break
    w, h, rgb = decode_screen_lines(captured)
    png = encode_png_rgb(w, h, rgb)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(png)
    print(f"Saved {w}x{h} screenshot to {out_path} ({len(png)} bytes, {len(captured)} lines)")


def main() -> int:
    ap = argparse.ArgumentParser(description="XU-ZERO USB CLI Companion")
    ap.add_argument("--port", default="/dev/cu.usbmodem21201", help="Serial port path")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("info", help="Query device stats and health")
    sub.add_parser("ls", help="List files on SPIFFS /storage")

    p_cat = sub.add_parser("cat", help="Print file from SPIFFS")
    p_cat.add_argument("path")

    p_put = sub.add_parser("put", help="Upload local file to SPIFFS")
    p_put.add_argument("local_file")
    p_put.add_argument("remote_path")

    p_rm = sub.add_parser("rm", help="Delete file from SPIFFS")
    p_rm.add_argument("path")

    p_key = sub.add_parser("key", help="Inject button event (up|down|ok|back|dbl|uplong|downlong)")
    p_key.add_argument("name")

    p_aud = sub.add_parser("audio", help="Send audio subcommand string")
    p_aud.add_argument("args", nargs="+")

    p_wifi = sub.add_parser("wifi", help="Send wifi subcommand (scan|status|aps|sniff on|sniff off)")
    p_wifi.add_argument("args", nargs="+")

    p_ble = sub.add_parser("ble", help="Send ble subcommand (scan|status|stop|hid on|hid off)")
    p_ble.add_argument("args", nargs="+")

    p_scr = sub.add_parser("screenshot", help="Capture live screen as PNG")
    p_scr.add_argument("--out", required=True, help="Output PNG path")

    p_mon = sub.add_parser("monitor", help="Stream live serial log")
    p_mon.add_argument("--seconds", type=float, default=10.0)

    args = ap.parse_args()
    with open_serial(args.port) as ser:
        if args.cmd in ("info", "ls", "rm", "key"):
            line_cmd = args.cmd
            if args.cmd == "rm":
                line_cmd = f"rm {args.path}"
            elif args.cmd == "key":
                line_cmd = f"key {args.name}"
            for line in send_cmd(ser, line_cmd):
                print(line)
        elif args.cmd == "cat":
            ser.reset_input_buffer()
            ser.write(f"cat {args.path}\n".encode("utf-8"))
            ser.flush()
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                raw = ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                print(line)
                if line == "@DATA_END" or line.startswith("@ERR"):
                    break
        elif args.cmd == "put":
            raw_data = Path(args.local_file).read_bytes()
            if len(raw_data) > 700:
                raise SystemExit("File > 700B exceeds single-line CLI limit (1400 B base64).")
            b64 = base64.b64encode(raw_data).decode("ascii")
            for line in send_cmd(ser, f"put {args.remote_path} {b64}"):
                print(line)
        elif args.cmd in ("audio", "wifi", "ble"):
            full = f"{args.cmd} {' '.join(args.args)}"
            for line in send_cmd(ser, full):
                print(line)
            for extra in read_extra_lines(ser, quiet_s=0.25):
                print(extra)
        elif args.cmd == "screenshot":
            cmd_screenshot(ser, Path(args.out))
        elif args.cmd == "monitor":
            end_t = time.monotonic() + args.seconds
            while time.monotonic() < end_t:
                raw = ser.readline()
                if raw:
                    print(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
