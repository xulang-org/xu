#!/usr/bin/env python3
"""Host-side automated verification for XU-ZERO."""

from __future__ import annotations

import csv
import re
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[2]
XU_BIN = REPO / "bin" / "xu"

import sys

sys.path.insert(0, str(ROOT / "scripts"))
import xu_companion  # noqa: E402


def check_no_forbidden_refs() -> None:
    pattern = re.compile(r"xuplay|mqtt|game", re.IGNORECASE)
    for folder in ("main", "xu", "scripts"):
        for path in (ROOT / folder).rglob("*"):
            if not path.is_file() or path.name == "test_xu_flipper_host.py":
                continue
            text = path.read_text(errors="ignore")
            m = pattern.search(text)
            assert m is None, f"Forbidden token {m.group(0)!r} found in {path}"
    sdk = (ROOT / "sdkconfig.defaults").read_text()
    assert not pattern.search(sdk), "Forbidden token in sdkconfig.defaults"
    print("PASS: zero xuplay/mqtt/game references")


def check_xu_rv32_compile() -> None:
    xu_files = sorted(str(p) for p in (ROOT / "xu").glob("*.xu"))
    assert xu_files, "No .xu files found"
    with tempfile.TemporaryDirectory() as td:
        obj = Path(td) / "xu_app.o"
        cmd = [
            str(XU_BIN),
            "build",
            "--target",
            "riscv32imac-none",
            "--allow-int64-pairs",
            "--emit-obj",
            "-o",
            str(obj),
            *xu_files,
        ]
        res = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"Xu compile failed:\n{res.stdout}\n{res.stderr}"
        assert obj.exists() and obj.stat().st_size > 1024, "Missing xu_app.o output"
        raw = obj.read_bytes()
        assert b"_rom_cb_" in raw and b"xu_app_main" in raw, "Expected entry symbol missing in xu_app.o"
    print(f"PASS: compiled {len(xu_files)} Xu modules to RV32 ELF object")


def check_png_rle_decoder() -> None:
    sample = [
        "@SCR_BEGIN 4 2",
        "@F 0 0 4 2 F800",  # pure red 0xF800
        "@P 1 0 2 1 0107E001001F",  # green (0x07E0) then blue (0x001F)
        "@SCR_END",
    ]
    w, h, rgb = xu_companion.decode_screen_lines(sample)
    assert (w, h) == (4, 2)
    assert rgb[0:3] == b"\xff\x00\x00"
    assert rgb[3:6] == b"\x00\xff\x00"
    assert rgb[6:9] == b"\x00\x00\xff"
    assert rgb[9:12] == b"\xff\x00\x00"
    png = xu_companion.encode_png_rgb(w, h, rgb)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    ihdr_len = struct.unpack(">I", png[8:12])[0]
    assert ihdr_len == 13 and png[12:16] == b"IHDR"
    pw, ph = struct.unpack(">II", png[16:24])
    assert (pw, ph) == (4, 2)
    # Verify zlib decompression of IDAT payload succeeds
    pos = 8
    idat_data = bytearray()
    while pos < len(png):
        clen = struct.unpack(">I", png[pos : pos + 4])[0]
        ctype = png[pos + 4 : pos + 8]
        cpay = png[pos + 8 : pos + 8 + clen]
        if ctype == b"IDAT":
            idat_data.extend(cpay)
        pos += 12 + clen
    raw_scanlines = zlib.decompress(bytes(idat_data))
    assert len(raw_scanlines) == (1 + 4 * 3) * 2
    print("PASS: RLE + fill screenshot decoder and PNG encoder")


def check_partitions() -> None:
    part_file = ROOT / "partitions.csv"
    rows = []
    for line in part_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in next(csv.reader([line]))]
        name, ptype, subtype, offset, size = parts[:5]

        def parse_sz(s: str) -> int:
            if s.endswith("K"):
                return int(s[:-1], 0) * 1024
            if s.endswith("M"):
                return int(s[:-1], 0) * 1024 * 1024
            return int(s, 0)

        rows.append((name, parse_sz(offset), parse_sz(size)))

    flash_limit = 8 * 1024 * 1024
    prev_end = 0
    for name, off, sz in rows:
        assert off >= prev_end, f"Overlap on partition {name}"
        assert off + sz <= flash_limit, f"Partition {name} exceeds 8 MB flash"
        prev_end = off + sz
    print(f"PASS: partitions.csv verified ({len(rows)} partitions within 8 MB)")


def main() -> None:
    check_no_forbidden_refs()
    check_xu_rv32_compile()
    check_png_rle_decoder()
    check_partitions()
    print("ALL HOST TESTS PASSED")


if __name__ == "__main__":
    main()
