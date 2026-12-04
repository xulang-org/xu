#!/usr/bin/env python3
"""Verify stdlib `#flag` enhancements (`allow_unknown`, `allow_colon_fallback`,
`define_string_list`, `define_float64_alias`, `event_list`, `unknown_flags`, `parse_from`).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

TEST_FLAG_XU = r'''@main

#flag

fn abs_f(v f64) f64 {
    if v < 0.0 { << 0.0 - v }
    << v
}

fn test_basic_scalars_and_aliases() {
    $fs := flag.new_set("xum")
    fs.define_bool("json", false, "json output")
    fs.define_string_alias("output", "o", "", "output file")
    fs.define_int_alias("threads", "t", 4, "threads")
    fs.define_float64_alias("threshold", "T", -35.0, "threshold dB")

    raw := ["xum", "silence", "--json", "-o", "out.wav", "--threshold", "-24.5", "--threads=8", "in.wav", "-", "--", "-literal"]
    _ := fs.parse_from(&raw, 2) >>> (err) {
        assert(false)
        <<
    }

    assert(fs.get_bool("json"))
    assert(fs.get_string("output") == "out.wav")
    assert(fs.get_string("o") == "out.wav")
    assert(fs.get_int("threads") == 8)
    assert(fs.is_set("threads"))
    assert(abs_f(fs.get_float64("threshold") + 24.5) < 1e-9)

    rest := fs.args()
    assert(rest.len == 3)
    assert(rest[0] == "in.wav")
    assert(rest[1] == "-")
    assert(rest[2] == "-literal")
}

fn parse_fails(fs $&flag.Set, args []string) bool {
    _ := fs.parse(args) >>> (err) {
        << true
    }
    << false
}

fn test_strict_errors() {
    $fs := flag.new_set("strict")
    fs.define_bool("json", false, "json")

    assert(parse_fails($&fs, ["--nope"]))
    assert(parse_fails($&fs, ["--help"]))
}

fn test_repeatable_colon_unknown_and_events() {
    $fs := flag.new_set("ffmpeg")
    fs.allow_unknown(true)
    fs.allow_colon_fallback(true)
    fs.define_string_list("i", "input")
    fs.define_string("ss", "", "seek")
    fs.define_string("c", "", "codec")
    fs.define_string("c:v", "", "vcodec")
    fs.define_string_list("metadata", "meta")
    fs.define_bool("y", false, "overwrite")

    _ := fs.parse([
        "-y",
        "-ss", "5",
        "-i", "a.mp4",
        "-i", "b.mp4",
        "-c:v:0", "libx265",
        "-metadata:s:a:0", "language=jpn",
        "-metadata", "title=Demo",
        "-stats",
        "out.mp4"
    ]) >>> (err) {
        assert(false)
        <<
    }

    ins := fs.get_strings("i")
    assert(ins.len == 2)
    assert(ins[0] == "a.mp4")
    assert(ins[1] == "b.mp4")
    assert(fs.get_string("c:v") == "libx265")

    metas := fs.get_strings("metadata")
    assert(metas.len == 2)
    assert(metas[0] == "language=jpn")
    assert(metas[1] == "title=Demo")

    unks := fs.unknown_flags()
    assert(unks.len == 1)
    assert(unks[0] == "-stats")

    evs := fs.event_list()
    assert(evs.len == 9)
    assert(evs[0].kind == flag.EVENT_FLAG)
    assert(evs[0].name == "y")
    assert(evs[1].name == "ss")
    assert(evs[2].name == "i")
    assert(evs[2].value == "a.mp4")
    assert(evs[4].raw == "c:v:0")
    assert(evs[4].name == "c:v")
    assert(evs[5].raw == "metadata:s:a:0")
    assert(evs[5].name == "metadata")
    assert(evs[7].kind == flag.EVENT_UNKNOWN)
    assert(evs[7].raw == "-stats")
    assert(evs[8].kind == flag.EVENT_ARG)
    assert(evs[8].value == "out.mp4")

    rest := fs.args()
    assert(rest.len == 1)
    assert(rest[0] == "out.mp4")
}

fn main() int {
    test_basic_scalars_and_aliases()
    test_strict_errors()
    test_repeatable_colon_unknown_and_events()
    println("flag tests passed!")
    << 0
}
'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xu", default=str(ROOT / "bin" / "xu"), help="Path to xu compiler binary")
    args = ap.parse_args()
    xu_bin = os.path.abspath(args.xu)
    env = os.environ.copy()
    env["XU_ROOT"] = str(ROOT)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")

    with tempfile.NamedTemporaryFile(mode="w", suffix=".xu", delete=False, encoding="utf-8") as tf:
        tf.write(TEST_FLAG_XU)
        tmp_path = tf.name

    try:
        for cmd in ([xu_bin, "run", tmp_path], [xu_bin, "run", "--no-opt", tmp_path]):
            res = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
            if "flag tests passed!" not in res.stdout:
                raise AssertionError(f"Unexpected output for {cmd}: {res.stdout}\n{res.stderr}")
            print(f"[PASS] {' '.join(cmd)}")

        for target in ("macos-arm64", "linux-arm64", "windows-x64"):
            subprocess.run([xu_bin, "check", "--target", target, tmp_path], env=env, capture_output=True, text=True, check=True)
            print(f"[PASS] xu check --target {target}")
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)

    print("test_flag_compat: ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
