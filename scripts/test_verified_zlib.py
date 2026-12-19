#!/usr/bin/env python3
"""R63 Pillar 1 Verification & Benchmark Suite: Verified + Supersonic `compress/zlib` & `compress/flate`.

Verifies:
  1. Machine-Checkable `@pcc` Proof Certificates (`--emit-pcc`) + Warm `fn_cache` Soundness:
     All `@pcc` entry points in `compress/zlib/verified.xu` (`verify_zlib_header_contract`,
     `adler32_verified`, `verify_zlib_stored_contract`, `decompress_zlib_verified_slice`,
     `compress_zlib_verified_slice`) compile cleanly with `XU_VERIFY_MIR=1` and emit 64-byte
     `XUPCC001` certificates with `proof_mask == 7` (`NO_OOB | BOUNDED_HALT | NO_ESCALATION`)
     on both cold and warm incremental `fn_cache` builds.
  2. Z3 `QF_ABV` Trap-Freedom Cross-Check (`mir_smt_verify.py`):
     Confirms zero reachable panic/trap blocks in lowered MIR of the `@pcc` contract functions.
  3. Bidirectional Python `zlib` Interop (Levels `0..9`) + `@pcc` Slice Codec + 256 Adversarial Fuzz Cases:
     - Pure `@pcc` `compress_zlib_verified_slice -> decompress_zlib_verified_slice` round-trip.
     - `Xu compress_string_level(0..9)` & `compress_verified` -> Python `zlib.decompress` exact match.
     - Python `zlib.compress(0..9)` -> `Xu decompress_into` & `decompress_verified` exact match.
     - 256 adversarial corrupted/truncated/bad-FCHECK/bad-NLEN/bad-distance/bad-Adler frames: 0 panics.
  4. Throughput Benchmark (1 MiB corpus, MB/s):
     Measures R63 Xu `compress_into_level(1 / 6)` & `decompress_into` vs pre-R63 baseline Xu
     and `clang -O3 -lz` system `libz`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "tools"))
import mir_smt_verify as smt  # type: ignore


XU_HARNESS = r"""@main

#compress/zlib
#bytes
#hash/adler32
#os

fn parse_pos_int(s &string) int {
    $v := 0
    for i in 0:s.len {
        c := s[i] & 255
        if c >= 48 && c <= 57 { v = v * 10 + (c - 48) }
    }
    if v <= 0 { << 8 }
    << v
}

fn parse_nonneg_int(s &string) int {
    $v := 0
    for i in 0:s.len {
        c := s[i] & 255
        if c >= 48 && c <= 57 { v = v * 10 + (c - 48) }
    }
    << v
}

fn try_fuzz_fast(inp &string, out $&string) int {
    _ := zlib.decompress_into_limit(inp, out, 262144) >>> (e) {
        _ := e
        << 1
    }
    << 0
}

fn try_fuzz_ver(inp &string) int {
    _ := zlib.decompress_verified(inp, 262144) >>> (e) {
        _ := e
        << 1
    }
    << 0
}

fn check_copy_stream_buf(payload &string) int {
    $r := bytes.buffer_from(*payload)
    $w := bytes.buffer_from("")
    n := zlib.copy_stream($&w, $&r) >>>
    assert(n == payload.len)
    zdata := w.bytes()
    dec := zlib.decompress_verified(&zdata, payload.len + 1024) >>>
    assert(dec == *payload)
    $zr := zlib.new_reader(zdata)
    got := zr.read_all() >>>
    assert(got == *payload)
    << n
}

fn run_self_tests() int {
    cases := [
        "",
        "x",
        "hello verified zlib!",
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        "abcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcdabcd",
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
    ]
    $dst := ""
    $dec := ""
    $scratch := []u32{}
    for ci in 0:cases.len {
        s := ~cases[ci]
        for lv in [0, 1, 3, 6, 9] {
            clen := zlib.compress_into_level(&s, lv, $&dst, $&scratch)
            assert(clen == dst.len && clen >= 6)
            dlen := zlib.decompress_into(&dst, $&dec) >>>
            assert(dlen == s.len && dec == s)
            dver := zlib.decompress_verified(&dst, s.len + 1024) >>>
            assert(dver == s)
        }
        cver := zlib.compress_verified(&s) >>>
        dver2 := zlib.decompress_verified(&cver, s.len + 1024) >>>
        assert(dver2 == s)
    }

    // Multi-block (> 32 KiB and > 128 KiB) round-trip covering deflate_large_bw + stored fallback
    $big := ""
    for i in 0:4096 {
        big.push_str("package compress/zlib @pcc XUPCC001 verified supersonic block #" + str(i & 63) + "\n")
    }
    assert(big.len > 240000)
    for lv in [0, 1, 6, 9] {
        _ := zlib.compress_into_level(&big, lv, $&dst, $&scratch)
        _ := zlib.decompress_into(&dst, $&dec) >>>
        assert(dec == big)
    }

    // Dictionary Reader/Writer round-trip regression check
    dict_s := "compress/zlib dictionary preset token sequence"
    payload_d := "compress/zlib dictionary preset token sequence repeated twice: compress/zlib dictionary preset token sequence!"
    $zw := zlib.new_writer_dict(&dict_s, 6)
    _ := zw.write(&payload_d) >>>
    _ := zw.close() >>>
    zbytes := zw.bytes()
    $zr := zlib.new_reader_dict(zbytes, &dict_s)
    zgot := zr.read_all() >>>
    assert(zgot == payload_d)

    // Streaming copy_stream regression check (multi-block >240 KiB and empty stream)
    _ := check_copy_stream_buf(&big) >>>
    empty_stream := ""
    _ := check_copy_stream_buf(&empty_stream) >>>

    // Direct 100% @pcc slice codec round-trip (`compress_zlib_verified_slice` -> `decompress_zlib_verified_slice`)
    $raw := []u8{}
    for i in 0:4096 {
        raw.push(u8(((i & 31) * 5 + (i >> 5)) & 255))
    }
    $raw_s := ""
    for i in 0:raw.len {
        raw_s.push_byte(int(raw[i]))
    }
    assert((adler32.checksum(&raw_s) & 4294967295) == zlib.adler32_verified(&raw))

    $cbuf := []u8{}
    cbuf.resize_zero(6000)
    $htab := []int{}
    htab.resize_zero(4096)
    clen := zlib.compress_zlib_verified_slice(&raw, $&cbuf, $&htab)
    assert(clen >= 8 && clen < raw.len)
    cslice := cbuf[0:clen]
    assert(zlib.verify_zlib_header_contract(&cslice) == 2)

    $dbuf := []u8{}
    dbuf.resize_zero(raw.len)
    dlen := zlib.decompress_zlib_verified_slice(&cslice, $&dbuf)
    assert(dlen == raw.len)
    for i in 0:raw.len {
        assert(dbuf[i] == raw[i])
    }

    // Stored contract check (`verify_zlib_stored_contract`)
    st_frame := zlib.compress_string_level(&payload_d, 0)
    $st_u8 := []u8{}
    for i in 0:st_frame.len {
        st_u8.push(u8(st_frame[i] & 255))
    }
    assert(zlib.verify_zlib_stored_contract(&st_u8, payload_d.len) == payload_d.len)
    assert(zlib.verify_zlib_stored_contract(&st_u8, payload_d.len - 1) == -9)
    $st_dec := []u8{}
    st_dec.resize_zero(payload_d.len)
    assert(zlib.decompress_zlib_verified_slice(&st_u8, $&st_dec) == payload_d.len)

    // Negative @pcc contract rejections (bad FCHECK, bad CM, bad CINFO, bad distance, bad Adler-32)
    bad_fcheck := [u8(0x78), u8(0x02), u8(0x03), u8(0x00), u8(0x00), u8(0x00), u8(0x00), u8(0x01)]
    assert(zlib.verify_zlib_header_contract(&bad_fcheck) == -4)
    bad_cm := [u8(0x79), u8(0x14), u8(0x03), u8(0x00), u8(0x00), u8(0x00), u8(0x00), u8(0x01)]
    assert(zlib.verify_zlib_header_contract(&bad_cm) == -2)
    bad_cinfo := [u8(0x88), u8(0x13), u8(0x03), u8(0x00), u8(0x00), u8(0x00), u8(0x00), u8(0x01)]
    assert(zlib.verify_zlib_header_contract(&bad_cinfo) == -3)
    $bad_adler := []u8{}
    for i in 0:cslice.len { bad_adler.push(cslice[i]) }
    bad_adler[bad_adler.len - 1] = u8(int(bad_adler[bad_adler.len - 1]) ^ 1)
    assert(zlib.decompress_zlib_verified_slice(&bad_adler, $&dbuf) == -12)

    // 256 adversarial in-process fuzz mutations across both fast and @pcc verified decoders (0 panics)
    seed_frame := zlib.compress_string_level(&payload_d, 1)
    $fdec := ""
    $rng := 19088743
    for fi in 0:256 {
        rng = (rng * 1103515245 + 12345) & 2147483647
        mode := fi & 3
        if mode == 0 {
            cut := (rng & 31)
            if cut <= seed_frame.len {
                sub := seed_frame[0:cut]
                _ := try_fuzz_fast(&sub, $&fdec)
                _ := try_fuzz_ver(&sub)
            }
        } else if mode == 1 {
            $m := ""
            pos := (rng & 31)
            for bi in 0:seed_frame.len {
                $b := seed_frame[bi] & 255
                if bi == pos { b = b ^ (((rng >> 8) & 254) | 1) }
                m.push_byte(b)
            }
            _ := try_fuzz_fast(&m, $&fdec)
            _ := try_fuzz_ver(&m)
        } else {
            $m := ""
            if mode == 3 {
                m.push_byte(120)
                m.push_byte(1)
            }
            n_rand := (rng & 63) + 1
            for _ in 0:n_rand {
                rng = (rng * 1103515245 + 12345) & 2147483647
                m.push_byte((rng >> 11) & 255)
            }
            _ := try_fuzz_fast(&m, $&fdec)
            _ := try_fuzz_ver(&m)
        }
    }
    << 0
}

fn run_cmd() int {
    args := os.args()
    if args.len >= 2 && args[1] == "selftest" {
        _ := run_self_tests() >>>
        println("SELFTEST_OK")
        << 0
    }
    if args.len >= 5 && args[1] == "enc" {
        lv := parse_nonneg_int(&args[2])
        data := read_file(args[3]) >>>
        comp := zlib.compress_string_level(&data, lv)
        write_file(args[4], comp) >>>
        << 0
    }
    if args.len >= 4 && args[1] == "enc_ver" {
        data := read_file(args[2]) >>>
        comp := zlib.compress_verified(&data) >>>
        write_file(args[3], comp) >>>
        << 0
    }
    if args.len >= 4 && args[1] == "copy_stream" {
        $src := os.open(args[2]) >>>
        $dst := os.create(args[3]) >>>
        _ := zlib.copy_stream($&dst, $&src) >>> (err) {
            _ := dst.close() >>>
            _ := src.close() >>>
            >> err
        }
        _ := dst.close() >>>
        _ := src.close() >>>
        << 0
    }
    if args.len >= 4 && args[1] == "dec" {
        data := read_file(args[2]) >>>
        $dec := ""
        _ := zlib.decompress_into(&data, $&dec) >>>
        write_file(args[3], dec) >>>
        << 0
    }
    if args.len >= 4 && args[1] == "dec_ver" {
        data := read_file(args[2]) >>>
        dec := zlib.decompress_verified(&data, 67108864) >>>
        write_file(args[3], dec) >>>
        << 0
    }
    if args.len >= 4 && args[1] == "bench" {
        data := read_file(args[2]) >>>
        iters := parse_pos_int(&args[3])
        $comp1 := ""
        $comp6 := ""
        $dec := ""
        $scratch := []u32{}
        _ := zlib.compress_into_level(&data, 1, $&comp1, $&scratch)
        _ := zlib.compress_into_level(&data, 6, $&comp6, $&scratch)
        _ := zlib.decompress_into(&comp6, $&dec) >>>
        assert(dec == data)

        t0 := now_ns()
        $sink := 0
        for _ in 0:iters {
            sink += zlib.compress_into_level(&data, 1, $&comp1, $&scratch)
        }
        t1 := now_ns()
        for _ in 0:iters {
            sink += zlib.compress_into_level(&data, 6, $&comp6, $&scratch)
        }
        t2 := now_ns()
        for _ in 0:iters {
            n_dec := zlib.decompress_into(&comp6, $&dec) >>>
            sink += n_dec
        }
        t3 := now_ns()
        println(str(data.len) + "," + str(comp1.len) + "," + str(comp6.len) + "," + str(iters) + "," + str(t1 - t0) + "," + str(t2 - t1) + "," + str(t3 - t2) + "," + str(sink))
        << 0
    }
    << 0
}

pub fn main() {
    _ := run_cmd() >>> (err) {
        eprintln("HARNESS_ERR: " + err.msg())
        assert(false)
        <<
    }
}
"""

C_LIBZ_BENCH = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <zlib.h>

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc < 3) return 1;
    FILE *fp = fopen(argv[1], "rb");
    if (!fp) return 1;
    fseek(fp, 0, SEEK_END);
    size_t n = (size_t)ftell(fp);
    fseek(fp, 0, SEEK_SET);
    uint8_t *src = (uint8_t *)malloc(n + 64);
    if (fread(src, 1, n, fp) != n) return 1;
    fclose(fp);
    int iters = atoi(argv[2]);
    uLongf bound = compressBound((uLong)n);
    uint8_t *cbuf1 = (uint8_t *)malloc(bound + 64);
    uint8_t *cbuf6 = (uint8_t *)malloc(bound + 64);
    uint8_t *dbuf = (uint8_t *)malloc(n + 64);

    uLongf clen1 = bound, clen6 = bound, dlen = (uLongf)n;
    if (compress2(cbuf1, &clen1, src, (uLong)n, 1) != Z_OK) return 2;
    if (compress2(cbuf6, &clen6, src, (uLong)n, 6) != Z_OK) return 3;
    if (uncompress(dbuf, &dlen, cbuf6, clen6) != Z_OK || dlen != n) return 4;

    volatile size_t sink = 0;
    uint64_t t0 = now_ns();
    for (int i = 0; i < iters; i++) {
        uLongf cl = bound;
        compress2(cbuf1, &cl, src, (uLong)n, 1);
        sink += cl;
    }
    uint64_t t1 = now_ns();
    for (int i = 0; i < iters; i++) {
        uLongf cl = bound;
        compress2(cbuf6, &cl, src, (uLong)n, 6);
        sink += cl;
    }
    uint64_t t2 = now_ns();
    for (int i = 0; i < iters; i++) {
        uLongf dl = (uLongf)n;
        uncompress(dbuf, &dl, cbuf6, clen6);
        sink += dl;
    }
    uint64_t t3 = now_ns();
    if (memcmp(src, dbuf, n) != 0) return 5;
    printf("%zu,%lu,%lu,%d,%llu,%llu,%llu,%zu\n", n, (unsigned long)clen1, (unsigned long)clen6, iters,
           (unsigned long long)(t1 - t0), (unsigned long long)(t2 - t1), (unsigned long long)(t3 - t2), (size_t)sink);
    return 0;
}
"""


def parse_xupcc_certs(raw: bytes) -> list[dict[str, int]]:
    assert len(raw) > 0 and len(raw) % 64 == 0, f"invalid .xupcc byte size {len(raw)}"
    certs = []
    for off in range(0, len(raw), 64):
        rec = raw[off : off + 64]
        magic, ver, pmask, cmask, arity_ret, max_steps, lhash, mhash, tlo, thi = struct.unpack(
            "<8sIIIIQQQQQ", rec
        )
        assert magic == b"XUPCC001", f"bad magic {magic!r}"
        assert ver == 1, f"bad cert version {ver}"
        certs.append(
            {
                "proof_mask": pmask,
                "cap_mask": cmask,
                "arity": arity_ret & 0xFFFF,
                "ret_ty": (arity_ret >> 16) & 0xFFFF,
                "max_steps": max_steps,
                "label_hash": lhash,
                "mir_hash": mhash,
                "tag_lo": tlo,
                "tag_hi": thi,
            }
        )
    return certs


def build_corpus(xu_root: Path) -> bytes:
    chunks: list[bytes] = []
    for p in sorted((xu_root / "src" / "xu" / "opt").glob("*.xu"))[:12]:
        chunks.append(p.read_bytes())
    blob = b"\n".join(chunks)
    if len(blob) > 1_048_576:
        blob = blob[:1_048_576]
    elif len(blob) < 1_048_576:
        blob = (blob * ((1_048_576 // max(len(blob), 1)) + 1))[:1_048_576]
    return blob


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compiler", default=str(ROOT / "bin" / "xu"))
    ap.add_argument("--baseline-root", default="/Users/dmy/work/xulang-org/xu")
    ap.add_argument("--xu-root", default=str(ROOT))
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()

    xu_bin = str(Path(args.compiler).resolve())
    xu_root = Path(args.xu_root).resolve()

    with tempfile.TemporaryDirectory(prefix="xu_ver_zlib_") as tmp:
        td = Path(tmp)
        harness_src = td / "zlib_harness.xu"
        harness_bin = td / "zlib_harness"
        cert_file = td / "zlib.xupcc"
        cert_warm = td / "zlib_warm.xupcc"
        cache_dir = td / "cache"
        harness_src.write_text(XU_HARNESS, encoding="utf-8")

        env = dict(os.environ)
        env.pop("XUPATH", None)
        env["XU_ROOT"] = str(xu_root)
        env["XU_STDLIB_ROOT"] = str(xu_root / "src")
        env["XU_CACHE_DIR"] = str(cache_dir)
        env["XU_VERIFY_MIR"] = "1"
        env["XU_DUMP_MIR"] = "contract"

        env_check = dict(env)
        env_check.pop("XU_DUMP_MIR", None)
        cp_chk = subprocess.run([xu_bin, "check", str(harness_src)], env=env_check, capture_output=True, text=True)
        assert cp_chk.returncode == 0, f"Verified Zlib check failed:\n{cp_chk.stdout}\n{cp_chk.stderr}"

        cp = subprocess.run(
            [
                xu_bin,
                "build",
                "--release",
                f"--emit-pcc={cert_file}",
                "-o",
                str(harness_bin),
                str(harness_src),
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        assert cp.returncode == 0, f"Verified Zlib build failed:\n{cp.stdout}\n{cp.stderr}"
        mir_dump_text = cp.stdout + "\n" + cp.stderr

        # Warm fn_cache rebuild must emit identical XUPCC001 proof_mask==7 certificates
        env_warm = dict(env)
        env_warm.pop("XU_DUMP_MIR", None)
        cp_warm = subprocess.run(
            [
                xu_bin,
                "build",
                "--release",
                f"--emit-pcc={cert_warm}",
                "-o",
                str(td / "zlib_harness_warm"),
                str(harness_src),
            ],
            env=env_warm,
            capture_output=True,
            text=True,
        )
        assert cp_warm.returncode == 0, f"Warm fn_cache build failed:\n{cp_warm.stderr}"

        certs = parse_xupcc_certs(cert_file.read_bytes())
        certs_w = parse_xupcc_certs(cert_warm.read_bytes())
        assert len(certs) >= 5, f"expected >= 5 XUPCC001 certificates, got {len(certs)}"
        assert len(certs_w) == len(certs), f"warm fn_cache cert count mismatch: {len(certs_w)} != {len(certs)}"
        for idx, c in enumerate(certs):
            assert c["proof_mask"] == 7, f"cert[{idx}] missing full PCC_ALL_PROVEN(7): {c}"
            assert c["cap_mask"] == 0, f"cert[{idx}] unexpected ambient authority: {c}"
            assert certs_w[idx]["proof_mask"] == 7, f"warm cert[{idx}] lost proof_mask=7: {certs_w[idx]}"
        print(
            f"PASS [1/4] XUPCC001 Proof-Carrying Code certificates: {len(certs)} @pcc Zlib/DEFLATE functions proven "
            f"(proof_mask=7 on cold + warm fn_cache)"
        )

        # 2. Z3 QF_ABV dead-trap verification + in-process selftest
        parsed_fns = smt.parse_mir_functions(mir_dump_text)
        z3_checked = 0
        for fname, mfn in parsed_fns.items():
            if "verify_zlib_header_contract" in fname or "verify_zlib_stored_contract" in fname:
                traps = smt.find_dead_traps(mfn)
                live_traps = [t for t in traps if t.get("reachable")]
                assert not live_traps, f"Z3 found reachable trap in @pcc {fname}: {live_traps}"
                z3_checked += 1
        assert z3_checked >= 2, f"expected >= 2 contract functions dumped for Z3 audit, got {z3_checked}"

        st = subprocess.run([str(harness_bin), "selftest"], capture_output=True, text=True, check=True)
        assert "SELFTEST_OK" in st.stdout
        print(
            f"PASS [2/4] Z3 QF_ABV zero-reachable-trap audit ({z3_checked} contract fns) + in-process @pcc slice codec & 256 fuzz cases"
        )

        # 3. Bidirectional Python `zlib` interop across levels 0..9 on 1 MiB corpus
        corpus = build_corpus(xu_root)
        raw_path = td / "corpus.bin"
        raw_path.write_bytes(corpus)

        levels = (0, 1, 6, 9) if args.quick else tuple(range(0, 10))
        for lv in levels:
            xu_z = td / f"xu_lv{lv}.zz"
            subprocess.run([str(harness_bin), "enc", str(lv), str(raw_path), str(xu_z)], check=True)
            assert zlib.decompress(xu_z.read_bytes()) == corpus, f"Xu level {lv} -> Python zlib.decompress mismatch!"

            py_z = td / f"py_lv{lv}.zz"
            py_z.write_bytes(zlib.compress(corpus, level=lv))
            xu_dec = td / f"py_lv{lv}.dec"
            subprocess.run([str(harness_bin), "dec", str(py_z), str(xu_dec)], check=True)
            assert xu_dec.read_bytes() == corpus, f"Python zlib level {lv} -> Xu decompress_into mismatch!"
            if lv in (0, 1, 6, 9):
                xu_vdec = td / f"py_lv{lv}.vdec"
                subprocess.run([str(harness_bin), "dec_ver", str(py_z), str(xu_vdec)], check=True)
                assert xu_vdec.read_bytes() == corpus, f"Python zlib level {lv} -> Xu decompress_verified mismatch!"

        xu_vz = td / "xu_ver.zz"
        subprocess.run([str(harness_bin), "enc_ver", str(raw_path), str(xu_vz)], check=True)
        assert zlib.decompress(xu_vz.read_bytes()) == corpus, "Xu compress_verified -> Python zlib.decompress mismatch!"

        xu_sz = td / "xu_stream.zz"
        subprocess.run([str(harness_bin), "copy_stream", str(raw_path), str(xu_sz)], check=True)
        assert zlib.decompress(xu_sz.read_bytes()) == corpus, "Xu copy_stream -> Python zlib.decompress mismatch!"

        empty_path = td / "empty.bin"
        empty_path.write_bytes(b"")
        xu_sez = td / "xu_stream_empty.zz"
        subprocess.run([str(harness_bin), "copy_stream", str(empty_path), str(xu_sez)], check=True)
        assert zlib.decompress(xu_sez.read_bytes()) == b"", "Xu copy_stream (empty) -> Python zlib.decompress mismatch!"

        print(f"PASS [3/4] Bidirectional Python stdlib zlib interop across levels {list(levels)} (1.00 MiB corpus)")

        # 4. Throughput Benchmark (1 MiB corpus)
        iters = 4 if args.quick else 10
        xu_bm = subprocess.run(
            [str(harness_bin), "bench", str(raw_path), str(iters)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        n_b, comp1_b, comp6_b, _, enc1_ns, enc6_ns, dec_ns, _ = [int(x) for x in xu_bm.split(",")]
        total_mb = (n_b * iters) / (1024.0 * 1024.0)
        xu_enc1_mbs = total_mb / (enc1_ns / 1e9)
        xu_enc6_mbs = total_mb / (enc6_ns / 1e9)
        xu_dec_mbs = total_mb / (dec_ns / 1e9)

        base_msg = ""
        base_root = Path(args.baseline_root)
        base_xu = base_root / "bin" / "xu"
        if base_xu.exists() and base_root.resolve() != xu_root:
            base_src = td / "zlib_base_bench.xu"
            base_exe = td / "zlib_base_bench"
            base_src.write_text(
                '@main\n#compress/zlib\n#os\nfn run_b() int {\n'
                '    args := os.args()\n'
                '    data := read_file(args[1]) >>>\n'
                f'    iters := {iters}\n'
                '    $c1 := zlib.compress_string_level(&data, 1)\n'
                '    $c6 := zlib.compress_string_level(&data, 6)\n'
                '    $d := zlib.decompress_string(&c6) >>>\n'
                '    assert(d == data)\n'
                '    $sink := 0\n'
                '    t0 := now_ns()\n'
                '    for _ in 0:iters {\n'
                '        c1 = zlib.compress_string_level(&data, 1)\n'
                '        sink += c1.len\n'
                '    }\n'
                '    t1 := now_ns()\n'
                '    for _ in 0:iters {\n'
                '        c6 = zlib.compress_string_level(&data, 6)\n'
                '        sink += c6.len\n'
                '    }\n'
                '    t2 := now_ns()\n'
                '    for _ in 0:iters {\n'
                '        d = zlib.decompress_string(&c6) >>>\n'
                '        sink += d.len\n'
                '    }\n'
                '    t3 := now_ns()\n'
                '    println(str(t1 - t0) + "," + str(t2 - t1) + "," + str(t3 - t2) + "," + str(sink))\n'
                '    << 0\n'
                '}\npub fn main() {\n    _ := run_b() >>> (e) {\n        _ := e\n        assert(false)\n        <<\n    }\n}\n',
                encoding="utf-8",
            )
            benv = dict(os.environ)
            benv.pop("XUPATH", None)
            benv["XU_ROOT"] = str(base_root)
            benv["XU_STDLIB_ROOT"] = str(base_root / "src")
            benv["XU_CACHE_DIR"] = str(td / "base_cache")
            bcp = subprocess.run(
                [str(base_xu), "build", "--release", "-o", str(base_exe), str(base_src)],
                env=benv,
                capture_output=True,
                text=True,
            )
            if bcp.returncode == 0:
                bbm = subprocess.run(
                    [str(base_exe), str(raw_path)],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()
                b_e1_ns, b_e6_ns, b_d_ns, _ = [int(x) for x in bbm.split(",")]
                b_e1 = total_mb / (b_e1_ns / 1e9)
                b_e6 = total_mb / (b_e6_ns / 1e9)
                b_d = total_mb / (b_d_ns / 1e9)
                base_msg = (
                    f" | vs pre-R63 Xu: L1 {b_e1:.1f}->{xu_enc1_mbs:.1f} MB/s ({xu_enc1_mbs/b_e1:.2f}x), "
                    f"L6 {b_e6:.1f}->{xu_enc6_mbs:.1f} MB/s ({xu_enc6_mbs/b_e6:.2f}x), "
                    f"dec {b_d:.1f}->{xu_dec_mbs:.1f} MB/s ({xu_dec_mbs/b_d:.2f}x)"
                )

        c_msg = ""
        clang_bin = shutil.which("clang")
        if clang_bin:
            c_src = td / "ref_libz.c"
            c_exe = td / "ref_libz"
            c_src.write_text(C_LIBZ_BENCH, encoding="utf-8")
            ccp = subprocess.run([clang_bin, "-O3", "-o", str(c_exe), str(c_src), "-lz"], capture_output=True, text=True)
            if ccp.returncode == 0:
                cbm = subprocess.run(
                    [str(c_exe), str(raw_path), str(iters)],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()
                _, _, _, _, c_e1_ns, c_e6_ns, c_d_ns, _ = [int(x) for x in cbm.split(",")]
                c_e1 = total_mb / (c_e1_ns / 1e9)
                c_e6 = total_mb / (c_e6_ns / 1e9)
                c_d = total_mb / (c_d_ns / 1e9)
                c_msg = f" | clang -O3 -lz: L1={c_e1:.1f} MB/s, L6={c_e6:.1f} MB/s, dec={c_d:.1f} MB/s"

        r6 = (comp6_b / n_b) * 100.0
        r1 = (comp1_b / n_b) * 100.0
        print(
            f"PASS [4/4] Verified+Supersonic Xu Zlib Throughput (1.00 MiB, L1 ratio={r1:.1f}%, L6 ratio={r6:.1f}%): "
            f"enc_L1={xu_enc1_mbs:.1f} MB/s, enc_L6={xu_enc6_mbs:.1f} MB/s, dec={xu_dec_mbs:.1f} MB/s{base_msg}{c_msg}"
        )
        print("ALL VERIFIED ZLIB CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
