#!/usr/bin/env python3
"""E2E verification suite for the Nim-inspired compiler evolution (Stages 1-3).

Stages:
  1 (P0): NIF-like binary user-package .xuast/.xub/.xui caches, deterministic
          parallel package parsing, .xui Early Cutoff, @prototype warm reject,
          and --ic generalized user-package fn_cache.
  2 (P1): strictNotNil 4-state path fact engine (XL009/XL010 + multi-hop
          non-zero field propagation) and comptime reflection (@tag + @variants
          + field_tag/variant_* type queries).
  3 (P2/P3): Post-typecheck Typed IR JSON export (xu introspect --typed-ir &
             JSONL), --plugin post-typecheck runner + re-check, and =sink
             overwrite-reuse lowering on string / POD []T.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def run_cmd(cmd: list[str], cwd: Path, env: dict[str, str], check: bool = True) -> subprocess.CompletedProcess[str]:
    clean_env = dict(env)
    for k in ("XUPATH", "XU_ROOT", "XU_STDLIB_ROOT"):
        clean_env.pop(k, None)
    cp = subprocess.run(cmd, cwd=str(cwd), env=clean_env, capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError(
            f"command failed ({cp.returncode}): {' '.join(cmd)}\n"
            f"--- stdout ---\n{cp.stdout}\n--- stderr ---\n{cp.stderr}"
        )
    return cp


def make_env(cache_dir: Path, **extra: str) -> dict[str, str]:
    env = dict(os.environ)
    env["XU_CACHE_DIR"] = str(cache_dir)
    for k, v in extra.items():
        env[k] = v
    return env


def test_stage1(compiler: Path) -> None:
    print("[stage1] Testing NIF-inspired user-pkg cache, Early Cutoff, par_parse, @prototype, and --ic...")
    with tempfile.TemporaryDirectory(prefix="xu_nim_s1_") as td_str:
        td = Path(td_str)
        cache = td / "cache"
        proj = td / "proj"
        for d in ("mod_a", "mod_b", "mod_c", "app"):
            (proj / d).mkdir(parents=True)

        # mod_a: 6 files (1 skipped via compile tag) to exercise parallel package parse >= 4 files
        heavy_lines = "\n".join(f"    acc = (acc * 3 + {i}) ^ (acc >> 2)" for i in range(1, 35))
        (proj / "mod_a" / "a1.xu").write_text(
            f"@mod_a\n\npub fn add_one(x int) int {{\n    $acc := x\n{heavy_lines}\n    if acc == -999999 {{ << acc }}\n    << x + 1\n}}\n",
            encoding="utf-8",
        )
        (proj / "mod_a" / "a2.xu").write_text(
            "@mod_a\n\npub fn mul_two(x int) int {\n    << x * 2\n}\n",
            encoding="utf-8",
        )
        (proj / "mod_a" / "a3.xu").write_text(
            "@mod_a\n\npub struct Pair {\n    pub a int\n    pub b int\n}\n",
            encoding="utf-8",
        )
        (proj / "mod_a" / "a4.xu").write_text(
            "@mod_a\n\npub fn sum_pair(p Pair) int {\n    << p.a + p.b\n}\n",
            encoding="utf-8",
        )
        (proj / "mod_a" / "a5.xu").write_text(
            "@mod_a\n\npub const BASE_VAL = 10\n",
            encoding="utf-8",
        )
        (proj / "mod_a" / "a_skip.xu").write_text(
            "@mod_a\n$wasi\n\npub fn never_built() int { << 999 }\n",
            encoding="utf-8",
        )

        (proj / "mod_b" / "b1.xu").write_text(
            f"@mod_b\n#mod_a\n\npub fn compute_b(x int) int {{\n    p := mod_a.Pair{{a: x, b: mod_a.BASE_VAL}}\n    $acc := mod_a.sum_pair(p)\n{heavy_lines}\n    if acc == -999999 {{ << acc }}\n    << mod_a.add_one(mod_a.sum_pair(p))\n}}\n",
            encoding="utf-8",
        )
        (proj / "mod_c" / "c1.xu").write_text(
            "@mod_c\n\npub fn tag_c() string {\n    << \"ok-c\"\n}\n",
            encoding="utf-8",
        )
        (proj / "app" / "main.xu").write_text(
            "@main\n#mod_a\n#mod_b\n#mod_c\n\nfn main() {\n    v := mod_b.compute_b(mod_a.mul_two(5))\n    println(mod_c.tag_c() + \":\" + str(v))\n}\n",
            encoding="utf-8",
        )

        def run_with_xupath(cmd: list[str], extra_env: dict[str, str], check: bool = True) -> subprocess.CompletedProcess[str]:
            e = dict(os.environ)
            e.update(extra_env)
            e.pop("XU_ROOT", None)
            if (compiler.parent.parent / "src" / "runtime" / "core").exists():
                e.pop("XU_STDLIB_ROOT", None)
            else:
                e["XU_STDLIB_ROOT"] = str(REPO_ROOT / "src")
            e["XUPATH"] = str(proj)
            cp = subprocess.run(cmd, cwd=str(proj), env=e, capture_output=True, text=True)
            if check and cp.returncode != 0:
                raise AssertionError(f"failed ({cp.returncode}): {' '.join(cmd)}\nstdout:\n{cp.stdout}\nstderr:\n{cp.stderr}")
            return cp

        out_bin = td / "app_bin"
        # 1. Cold build populates usr_*.xuast + .xui + usr_*.xufc
        cp_cold = run_with_xupath([str(compiler), "build", "--ic", "-v", "--timings", "-o", str(out_bin), "app/main.xu"], {"XU_CACHE": str(cache)})
        ast_files = list(cache.glob("ast_cache/v*/usr_*.xuast"))
        xui_files = list(cache.glob("iface_cache/v*/*.xui"))
        xufc_usr_files = list(cache.glob("fn_cache/*/usr_*.xufc"))
        assert len(ast_files) >= 3, f"expected >=3 usr_*.xuast, got {ast_files}"
        assert len(xui_files) >= 4, f"expected >=4 .xui files, got {xui_files}"
        assert len(xufc_usr_files) >= 2, f"expected >=2 usr_*.xufc files, got {xufc_usr_files}"
        run_out = subprocess.run([str(out_bin)], capture_output=True, text=True, check=True)
        assert run_out.stdout.strip() == "ok-c:21", f"unexpected cold run stdout: {run_out.stdout!r}"

        # 2. Warm build hits iface_cutoffs=N/N and fn_cache hits > 0
        cp_warm = run_with_xupath([str(compiler), "build", "--ic", "-v", "--timings", "-o", str(out_bin), "app/main.xu"], {"XU_CACHE": str(cache)})
        m = re.search(r"iface_cutoffs=(\d+)/(\d+)", cp_warm.stderr)
        assert m is not None and int(m.group(1)) == int(m.group(2)) and int(m.group(2)) >= 4, f"expected full iface_cutoffs on warm build, stderr:\n{cp_warm.stderr}"
        m_fc = re.search(r"info: fn-cache hits=(\d+) misses=(\d+)", cp_warm.stdout)
        assert m_fc is not None and int(m_fc.group(1)) >= 2, f"expected fn-cache hits >= 2 on warm --ic, stdout:\n{cp_warm.stdout}"

        # 3. Body-only edit in mod_a: .xuast updates, Early Cutoff remains unchanged for mod_a
        (proj / "mod_a" / "a1.xu").write_text(
            f"@mod_a\n\npub fn add_one(x int) int {{\n    $acc := x + 7\n{heavy_lines}\n    if acc == -999999 {{ << acc }}\n    y := x\n    << y + 1\n}}\n",
            encoding="utf-8",
        )
        cp_body = run_with_xupath([str(compiler), "build", "--ic", "-v", "--timings", "-o", str(out_bin), "app/main.xu"], {"XU_CACHE": str(cache)})
        m_body = re.search(r"iface_cutoffs=(\d+)/(\d+)", cp_body.stderr)
        assert m_body is not None and int(m_body.group(1)) == int(m_body.group(2)), f"body-only edit should keep interface hash unchanged! stderr:\n{cp_body.stderr}"
        m_fc_body = re.search(r"info: fn-cache hits=(\d+) misses=(\d+)", cp_body.stdout)
        assert m_fc_body is not None and int(m_fc_body.group(1)) >= 1, f"untouched packages should still hit fn_cache: {cp_body.stdout}"

        # 4. Signature edit in mod_c: Early Cutoff drops by 1!
        (proj / "mod_c" / "c1.xu").write_text(
            "@mod_c\n\npub fn tag_c(n int) string {\n    << \"ok-c-\" + str(n)\n}\n",
            encoding="utf-8",
        )
        (proj / "app" / "main.xu").write_text(
            "@main\n#mod_a\n#mod_b\n#mod_c\n\nfn main() {\n    v := mod_b.compute_b(mod_a.mul_two(5))\n    println(mod_c.tag_c(7) + \":\" + str(v))\n}\n",
            encoding="utf-8",
        )
        cp_sig = run_with_xupath([str(compiler), "build", "--ic", "--timings", "-o", str(out_bin), "app/main.xu"], {"XU_CACHE": str(cache)})
        m_sig = re.search(r"iface_cutoffs=(\d+)/(\d+)", cp_sig.stderr)
        assert m_sig is not None and int(m_sig.group(1)) < int(m_sig.group(2)), f"pub fn signature change should invalidate .xui cutoff: {cp_sig.stderr}"
        run_out2 = subprocess.run([str(out_bin)], capture_output=True, text=True, check=True)
        assert run_out2.stdout.strip() == "ok-c-7:21", f"unexpected sig-edited stdout: {run_out2.stdout!r}"

        # 5. Deterministic parallel parse == sequential parse byte-for-byte
        bin_par = td / "bin_par"
        bin_seq = td / "bin_seq"
        cache_par = td / "c_par"
        cache_seq = td / "c_seq"
        run_with_xupath([str(compiler), "build", "-o", str(bin_par), "app/main.xu"], {"XU_CACHE": str(cache_par)})
        run_with_xupath([str(compiler), "build", "-o", str(bin_seq), "app/main.xu"], {"XU_CACHE": str(cache_seq), "XU_NO_PAR_PARSE": "1"})
        assert bin_par.read_bytes() == bin_seq.read_bytes(), "parallel package parse output differs from XU_NO_PAR_PARSE=1!"

        # 6. --no-opt and XU_NO_USER_CACHE=1 parity
        bin_noopt = td / "bin_noopt"
        bin_nocache = td / "bin_nocache"
        run_with_xupath([str(compiler), "build", "--no-opt", "-o", str(bin_noopt), "app/main.xu"], {"XU_CACHE": str(cache)})
        run_with_xupath([str(compiler), "build", "-o", str(bin_nocache), "app/main.xu"], {"XU_CACHE": str(cache), "XU_NO_USER_CACHE": "1"})
        assert subprocess.check_output([str(bin_noopt)], text=True).strip() == "ok-c-7:21"
        assert subprocess.check_output([str(bin_nocache)], text=True).strip() == "ok-c-7:21"

        # 7. @prototype package cached in .xuast must STILL be rejected in release build (passes --debug-build)
        (proj / "mod_proto").mkdir()
        (proj / "mod_proto" / "p1.xu").write_text("@mod_proto\n@prototype\n\npub fn pfn() int { << 42 }\n", encoding="utf-8")
        (proj / "mod_proto" / "p2.xu").write_text("@mod_proto\n\npub fn pfn2() int { << 1 }\n", encoding="utf-8")
        (proj / "proto_main.xu").write_text("@main\n#mod_proto\n\nfn main() { println(mod_proto.pfn()) }\n", encoding="utf-8")
        cache_proto = td / "c_proto"
        cp_ok_proto = run_with_xupath([str(compiler), "build", "--debug-build", "-o", str(td / "proto_dbg_bin"), "proto_main.xu"], {"XU_CACHE": str(cache_proto)})
        assert cp_ok_proto.returncode == 0
        cp_rej_proto = run_with_xupath([str(compiler), "build", "-o", str(td / "proto_bin"), "proto_main.xu"], {"XU_CACHE": str(cache_proto)}, check=False)
        assert cp_rej_proto.returncode != 0, "cached @prototype user package was accepted in release build!"
        assert "prototype" in (cp_rej_proto.stderr + cp_rej_proto.stdout).lower(), f"expected prototype error: {cp_rej_proto.stderr}"

    print("[stage1] PASS")


def test_stage2(compiler: Path) -> None:
    print("[stage2] Testing strictNotNil path facts (XL009/XL010, multi-hop zero guard) & comptime (@tag, @variants)...")
    with tempfile.TemporaryDirectory(prefix="xu_nim_s2_") as td_str:
        td = Path(td_str)
        cache = td / "cache"

        def run_xu(args: list[str], extra_env: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
            e = dict(os.environ)
            e["XU_CACHE"] = str(cache)
            e.pop("XU_ROOT", None)
            if (compiler.parent.parent / "src" / "runtime" / "core").exists():
                e.pop("XU_STDLIB_ROOT", None)
            else:
                e["XU_STDLIB_ROOT"] = str(REPO_ROOT / "src")
            if extra_env:
                e.update(extra_env)
            cp = subprocess.run([str(compiler), *args], cwd=str(td), env=e, capture_output=True, text=True)
            if check and cp.returncode != 0:
                raise AssertionError(f"failed ({cp.returncode}): {compiler} {' '.join(args)}\nstdout:\n{cp.stdout}\nstderr:\n{cp.stderr}")
            return cp

        # 1. XL009 positive & negative (guarded, early-return, alias invalidation, disjoint sibling field)
        xl009_xu = td / "xl009.xu"
        xl009_xu.write_text(
            """@main

struct PtrPair {
    p *u8
    other int
}

fn bad_deref(p *u8) u8 {
    unsafe { << *p }
}

fn bad_null_init() u8 {
    p := 0 as *u8
    unsafe { << *p }
}

fn good_guarded(p *u8) u8 {
    if p == (0 as *u8) { << 0 }
    unsafe { << *p }
}

fn good_field_disjoint(x int) u8 {
    $pp := PtrPair{p: &x as *u8, other: 1}
    pp.other = 2
    unsafe { << *pp.p }
}

fn bad_after_write(p *u8) u8 {
    $q := p
    if q == (0 as *u8) { << 0 }
    q = 0 as *u8
    unsafe { << *q }
}

fn bad_atomic_nil() int {
    p := c_ptr(0)
    unsafe { << atomic_load(p) }
}

fn main() {
    _ := good_guarded(0 as *u8)
}
""",
            encoding="utf-8",
        )
        cp9 = run_xu(["lint", str(xl009_xu)], check=False)
        diag9 = cp9.stdout + cp9.stderr
        assert diag9.count("[XL009]") == 4, f"expected 4 XL009 warnings, got:\n{diag9}"
        assert ":9:" in diag9 and ":14:" in diag9 and ":32:" in diag9 and ":37:" in diag9, diag9
        assert "good_guarded" not in diag9 and ":19:" not in diag9, f"false positive XL009 in good_guarded:\n{diag9}"
        assert ":24:" not in diag9, f"false positive XL009 after disjoint field write:\n{diag9}"

        # 2. XL010 positive & silent after mutation
        xl010_xu = td / "xl010.xu"
        xl010_xu.write_text(
            """@main

fn red_cptr(x int) int {
    p := &x as *u8
    if p != (0 as *u8) {
        << 1
    }
    << 0
}

fn red_len() int {
    s := "hello"
    if s.len == 0 {
        << 0
    }
    << s.len
}

fn ok_after_mut(s $&string) int {
    if s.len > 0 {
        s.push_byte(65)
        if s.len == 0 {
            << 0
        }
    }
    << s.len
}

fn main() {
    $sx := "x"
    println(red_cptr(1) + red_len() + ok_after_mut($&sx))
}
""",
            encoding="utf-8",
        )
        cp10 = run_xu(["lint", str(xl010_xu)], check=False)
        diag10 = cp10.stdout + cp10.stderr
        assert diag10.count("[XL010]") == 2, f"expected exactly 2 XL010 warnings (not in ok_after_mut), got:\n{diag10}"

        # 3. Multi-hop non-zero field propagation (if cfg.inner.cap <= 0 { << 0 })
        mz_xu = td / "multihop_nz.xu"
        mz_xu.write_text(
            """@main

struct InnerCfg {
    pub cap int
}

struct OuterCfg {
    pub inner InnerCfg
}

fn good_multihop(x int, cfg OuterCfg) int {
    if cfg.inner.cap <= 0 { << 0 }
    << x % cfg.inner.cap
}

fn bad_after_clobber(x int, cfg $&OuterCfg) int {
    if cfg.inner.cap <= 0 { << 0 }
    cfg.inner.cap = 0
    << x % cfg.inner.cap
}

fn main() {
    c := OuterCfg{inner: InnerCfg{cap: 5}}
    println(good_multihop(17, c))
}
""",
            encoding="utf-8",
        )
        cp_mz = run_xu(["check", str(mz_xu)], check=False)
        dmz = cp_mz.stdout + cp_mz.stderr
        assert dmz.count("possible division by zero") == 1, f"expected 1 div-by-zero (only after clobber), got:\n{dmz}"
        assert ":12:" not in dmz and ":13:" not in dmz, f"good_multihop should suppress div-by-zero warning:\n{dmz}"

        # 4. Comptime reflection (@tag, @variants, generic enums, field_tag, variant_*) + JSON serializer
        meta_xu = td / "meta_reflect.xu"
        meta_xu.write_text(
            """@main

struct User {
    id int @tag("user_id")
    name string @tag("full_name")
    secret int
}

enum Status {
    Ok = 200
    Created = 201
    NotFound = 404
}

enum Event {
    Empty
    Click(int, int)
    Rename(string)
}

enum Boxed#T {
    None
    Some(T)
}

fn json_escape_simple(s string) string {
    << "\\"" + s + "\\""
}

fn dump_json#T(v &T) string {
    $out := "{"
    $first := true
    for const f in @fields(T) {
        if !first { out.push_str(",") }
        first = false
        $key := f.name
        if f.tag.len > 0 {
            key = f.tag
        }
        out.push_str(json_escape_simple(key) + ":")
        val := f.get(v)
        if const f.type_name == "int" {
            out.push_str(str(*val))
        } else if const f.type_name == "string" {
            out.push_str(json_escape_simple(*val))
        } else {
            out.push_str("null")
        }
    }
    out.push_str("}")
    << out
}

fn status_names() string {
    $out := ""
    for const v in @variants(Status) {
        if v.index > 0 { out.push_str("|") }
        out.push_str(v.name + "=" + str(v.disc) + ":" + str(v.payload_count) + ":" + str(v.has_payload))
    }
    << out
}

fn event_info() string {
    $out := ""
    for const v in @variants(Event) {
        if v.index > 0 { out.push_str(",") }
        out.push_str(v.name + "#" + str(v.disc) + "/" + str(v.payload_count))
    }
    << out
}

fn boxed_info#T() string {
    $out := ""
    for const v in @variants(Boxed#T) {
        if v.index > 0 { out.push_str(",") }
        out.push_str(v.name + ":" + str(v.payload_count))
    }
    << out
}

fn main() {
    u := User{id: 42, name: "ada", secret: 7}
    js := dump_json#User(&u)
    q1 := field_tag(User, 0) + "|" + field_tag(User, 2)
    q2 := str(variant_count(Status)) + "|" + variant_name(Status, 2) + "|" + str(variant_disc(Status, 2)) + "|" + str(variant_payload_count(Event, 1))
    println(js)
    println(status_names())
    println(event_info())
    println(boxed_info#int())
    println(q1)
    println(q2)
}
""",
            encoding="utf-8",
        )
        expected_meta = [
            '{"user_id":42,"full_name":"ada","secret":7}',
            "Ok=200:0:false|Created=201:0:false|NotFound=404:0:false",
            "Empty#0/0,Click#1/2,Rename#2/1",
            "None:0,Some:1",
            "user_id|",
            "3|NotFound|404|2",
        ]
        for label, extra_args, extra_env in [
            ("default", [], {}),
            ("debug_free", [], {"XU_DEBUG_FREE": "1"}),
            ("verify_mir", [], {"XU_VERIFY_MIR": "1"}),
            ("no_opt", ["--no-opt"], {}),
        ]:
            out_bin = td / f"meta_{label}"
            run_xu(["build", *extra_args, "-o", str(out_bin), str(meta_xu)], extra_env)
            ro = subprocess.run([str(out_bin)], capture_output=True, text=True, check=True)
            lines = [ln.strip() for ln in ro.stdout.strip().splitlines()]
            assert lines == expected_meta, f"meta_{label} mismatch: got {lines}, want {expected_meta}"

        # 5. xu fmt idempotency on @tag and @variants
        fmt_bin = compiler.parent / "xu-fmt"
        if fmt_bin.exists():
            f1 = subprocess.check_output([str(fmt_bin), str(meta_xu)], text=True)
            f1_path = td / "meta_fmt1.xu"
            f1_path.write_text(f1, encoding="utf-8")
            f2 = subprocess.check_output([str(fmt_bin), str(f1_path)], text=True)
            assert f1 == f2, "xu-fmt is not idempotent on @tag/@variants syntax!"

        # 6. Cross-target compilation (linux-x64, linux-riscv64)
        for tgt in ("linux-x64", "linux-riscv64"):
            run_xu(["build", "--target", tgt, "-o", str(td / f"meta_{tgt}"), str(meta_xu)])

        # 7. Negative compile-rejection checks for Stage 2 reflection
        neg_cases = [
            ("union_tag", "@main\n@repr(\"C\")\nunion U { a int @tag(\"bad\") }\nfn main() {}\n", "@tag is not allowed on union"),
            ("dup_tag", "@main\nstruct S { a int @tag(\"x\") @tag(\"y\") }\nfn main() {}\n", "duplicate @tag"),
            ("non_str_tag", "@main\nstruct S { a int @tag(123) }\nfn main() {}\n", "string literal"),
            ("oob_ftag", "@main\nstruct S { a int }\nfn main() { println(field_tag(S, 3)) }\n", "out of bounds"),
            ("non_enum_variants", "@main\nstruct S { a int }\nfn main() { for const v in @variants(S) {} }\n", "requires an enum"),
            ("non_enum_vcount", "@main\nstruct S { a int }\nfn main() { println(variant_count(S)) }\n", "requires an enum"),
            ("oob_vname", "@main\nenum E { A }\nfn main() { println(variant_name(E, 2)) }\n", "out of bounds"),
        ]
        for cname, src, err_sub in neg_cases:
            p = td / f"neg_{cname}.xu"
            p.write_text(src, encoding="utf-8")
            cp_n = run_xu(["check", str(p)], check=False)
            assert cp_n.returncode != 0, f"negative case {cname} unexpectedly passed!"
            msg = (cp_n.stdout + cp_n.stderr).lower()
            assert err_sub.lower() in msg, f"negative case {cname} missing '{err_sub}': {msg}"

    print("[stage2] PASS")


def test_stage3(compiler: Path) -> None:
    print("[stage3] Testing Typed IR JSON, --plugin runner + re-check, and =sink overwrite reuse...")
    import json
    import stat

    with tempfile.TemporaryDirectory(prefix="xu_nim_s3_") as td_str:
        td = Path(td_str)
        cache = td / "cache"
        env = make_env(cache)

        def run_xu(args: list[str], cwd: Path = REPO_ROOT, check: bool = True, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
            e = dict(env)
            if extra_env:
                e.update(extra_env)
            return run_cmd([str(compiler)] + args, cwd, e, check=check)

        # 1. xu introspect --typed-ir & JSONL cmd:"typed_ir"
        ir_xu = td / "ir_sample.xu"
        ir_xu.write_text(
            """@main

pub struct User {
    pub id int @tag("user_id")
    name string @tag("user_name")
}

pub enum Outcome {
    Ok(int)
    Err(string)
}

pub fn add_ids(a int, b int) int {
    << a + b
}

pub fn might_fail(flag bool) int {
    if !flag {
        >> "boom"
    }
    << 42
}

fn main() {
    println(add_ids(1, 2))
}
""",
            encoding="utf-8",
        )
        cp_ir1 = run_xu(["introspect", "--typed-ir", str(ir_xu)])
        cp_ir2 = run_xu(["introspect", "--typed-ir", str(ir_xu)])
        assert cp_ir1.stdout == cp_ir2.stdout, "Typed IR JSON output is not deterministic!"
        ir = json.loads(cp_ir1.stdout)
        assert ir["schema"] == 1, ir
        assert "main" in ir["modules"], ir["modules"]
        user_s = next((s for s in ir["structs"] if s["name"] == "User"), None)
        assert user_s is not None and user_s["pub"] is True, ir["structs"]
        f_id = next(f for f in user_s["fields"] if f["name"] == "id")
        f_nm = next(f for f in user_s["fields"] if f["name"] == "name")
        assert f_id["tag"] == "user_id" and f_id["offset"] == 0 and f_id["size"] == 8, f_id
        assert f_nm["tag"] == "user_name" and f_nm["size"] == 24, f_nm
        out_e = next((e for e in ir["enums"] if e["name"] == "Outcome"), None)
        assert out_e is not None and len(out_e["variants"]) == 2, out_e
        assert out_e["variants"][0]["name"] == "Ok" and out_e["variants"][0]["payload_types"] == ["int"], out_e
        add_fn = next(f for f in ir["fns"] if f["name"] == "add_ids")
        fail_fn = next(f for f in ir["fns"] if f["name"] == "might_fail")
        assert isinstance(add_fn["pure"], bool) and add_fn["params"] == ["int", "int"] and add_fn["ret"] == "int", add_fn
        assert add_fn["throws"] is False and fail_fn["throws"] is True, (add_fn, fail_fn)

        # JSONL typed_ir command
        jsonl_reqs = "\n".join([
            json.dumps({"cmd": "check", "file": str(ir_xu), "text": ir_xu.read_text(encoding="utf-8")}),
            json.dumps({"cmd": "typed_ir", "file": str(ir_xu)}),
            json.dumps({"cmd": "quit"}),
        ]) + "\n"
        cp_j = subprocess.run(
            [str(compiler), "introspect", "--jsonl"],
            cwd=str(td),
            env={k: v for k, v in env.items() if k not in ("XUPATH", "XU_ROOT", "XU_STDLIB_ROOT")},
            input=jsonl_reqs,
            capture_output=True,
            text=True,
            check=True,
        )
        jlines = [json.loads(line) for line in cp_j.stdout.splitlines() if line.strip()]
        assert len(jlines) >= 2 and jlines[1]["schema"] == 1, jlines
        assert any(s["name"] == "User" for s in jlines[1]["structs"]), jlines[1]

        # 2. Post-typecheck --plugin & XU_PLUGIN
        def write_plugin(name: str, body: str) -> Path:
            p = td / name
            p.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
            p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            return p

        good_plugin = write_plugin(
            "good_plugin.py",
            """import json, sys
ir_path, out_path = sys.argv[1], sys.argv[2]
ir = json.loads(open(ir_path, encoding="utf-8").read())
acct = next(s for s in ir["structs"] if s["name"] == "Account")
tags = ",".join(f["tag"] for f in acct["fields"] if f["tag"])
src = (
    "@main\\n\\n"
    f"fn gen_tags_summary() string {{ << \\"{tags}\\" }}\\n"
    "fn test_plugin_generated() {\\n"
    "    s := gen_tags_summary()\\n"
    "    if s.len == 0 { <<< 1 }\\n"
    "}\\n"
)
open(out_path, "w", encoding="utf-8").write(json.dumps({
    "schema": 1,
    "diagnostics": [],
    "files": [{"name": "gen_meta.xu", "source": src}],
}))
""",
        )
        plug_xu = td / "plug_app.xu"
        plug_xu.write_text(
            """@main

struct Account {
    id int @tag("acct_id")
    owner string @tag("acct_owner")
}

fn main() {
    a := Account{id: 7, owner: "xu"}
    println(a.owner)
}
""",
            encoding="utf-8",
        )
        run_xu(["check", "--plugin", str(good_plugin), str(plug_xu)])
        plug_bin = td / "plug_app_bin"
        run_xu(["build", "--plugin", str(good_plugin), "-o", str(plug_bin), str(plug_xu)])
        cp_prun = run_cmd([str(plug_bin)], td, env)
        assert cp_prun.stdout.strip() == "xu", cp_prun.stdout
        cp_run_env = run_xu(["run", str(plug_xu)], extra_env={"XU_PLUGIN": str(good_plugin)})
        assert cp_run_env.stdout.strip() == "xu", cp_run_env.stdout

        # Bad borrow/type code emitted by plugin MUST be rejected by post-plugin pass-2 recheck
        bad_borrow_plugin = write_plugin(
            "bad_borrow_plugin.py",
            """import json, sys
out_path = sys.argv[2]
src = "@main\\nfn bad_gen_borrow() {\\n    a := \\"hello\\"\\n    b := a\\n    println(a)\\n    println(b)\\n}\\n"
open(out_path, "w", encoding="utf-8").write(json.dumps({
    "schema": 1,
    "files": [{"name": "bad_gen.xu", "source": src}],
}))
""",
        )
        cp_bb = run_xu(["check", "--plugin", str(bad_borrow_plugin), str(plug_xu)], check=False)
        assert cp_bb.returncode != 0, "post-plugin use-after-move was not rejected!"
        cp_bb2 = run_xu(["build", "--plugin", str(bad_borrow_plugin), "-o", str(td / "bad_bin"), str(plug_xu)], check=False)
        assert cp_bb2.returncode != 0, "xu build accepted ill-borrowed plugin output!"

        # Diagnostic error plugin
        diag_plugin = write_plugin(
            "diag_plugin.py",
            """import json, sys
open(sys.argv[2], "w", encoding="utf-8").write(json.dumps({
    "schema": 1,
    "diagnostics": [{"severity": "error", "code": "XP900", "file": "plug_app.xu", "line": 3, "col": 1, "message": "policy violation from plugin"}],
}))
""",
        )
        cp_dp = run_xu(["check", "--plugin", str(diag_plugin), str(plug_xu)], check=False)
        assert cp_dp.returncode != 0 and "XP900" in (cp_dp.stdout + cp_dp.stderr), cp_dp.stderr

        # Invalid filename / path traversal guard
        for bad_name in ("../evil.xu", "sub/evil.xu", "evil.txt"):
            trav_plugin = write_plugin(
                "trav_plugin.py",
                f"""import json, sys
open(sys.argv[2], "w", encoding="utf-8").write(json.dumps({{
    "schema": 1,
    "files": [{{"name": {bad_name!r}, "source": "@main\\n"}}],
}}))
""",
            )
            cp_tr = run_xu(["check", "--plugin", str(trav_plugin), str(plug_xu)], check=False)
            assert cp_tr.returncode != 0 and "invalid generated filename" in (cp_tr.stdout + cp_tr.stderr), cp_tr.stderr

        # 3. Explicit =sink overwrite reuse (dst = ~src, dst = src[lo:hi])
        sink_xu = td / "sink_reuse.xu"
        sink_xu.write_text(
            """@main

fn take_str(s string) int {
    << s.len
}

fn str_buf_ptr(s &string) int {
    q := s as *int
    unsafe { << *q }
}

fn arr_buf_ptr(a &[]int) int {
    q := a as *int
    unsafe { << *q }
}

fn bump_lo(hits $&int) int {
    *hits = *hits + 1
    << 1
}

fn bump_hi(hits $&int) int {
    *hits = *hits + 1
    << 4
}

fn main() {
    // a. String clone & slice overwrite pointer stability (heap string initial buffer + rodata cap=0 safety)
    $lit := "rodata_literal_should_not_reuse"
    lit = ~"ok_lit"
    $dst := "0123456789abcdefghij" + "klmnopqrstuvwxyz0123456789"
    p0 := str_buf_ptr(&dst)
    src_a := "hello_world_reuse"
    src_b := "XYZ_SLICE_DATA_99"
    $same_str_ptr := 1
    for i in 0:4 {
        dst = ~src_a
        if str_buf_ptr(&dst) != p0 { same_str_ptr = 0 }
        dst = src_b[1:10]
        if str_buf_ptr(&dst) != p0 { same_str_ptr = 0 }
    }
    println("lit=" + lit + " str_same=" + str(same_str_ptr) + " dst=" + dst)

    // b. POD []int clone & slice overwrite pointer stability
    $arr := []int{}
    for k in 0:32 { arr.push(k) }
    q0 := arr_buf_ptr(&arr)
    src_v1 := [10, 20, 30, 40, 50, 60]
    $same_arr_ptr := 1
    for i in 0:4 {
        arr = ~src_v1
        if arr_buf_ptr(&arr) != q0 { same_arr_ptr = 0 }
        arr = src_v1[1:4]
        if arr_buf_ptr(&arr) != q0 { same_arr_ptr = 0 }
    }
    println("arr_same=" + str(same_arr_ptr) + " arr=" + str(arr[0]) + "," + str(arr[1]) + "," + str(arr[2]))

    // c. Self-overwrite aliasing safety
    $me := "abcdefghij"
    me = me[2:8]
    me = ~me
    $nums := [5, 6, 7, 8, 9]
    nums = nums[1:4]
    nums = ~nums
    println("self=" + me + " nums=" + str(nums[0]) + "," + str(nums[2]))

    // d. Side-effect-once on fast & slow paths
    $side_hits := 0
    $se := "01234567890123456789"
    se = src_b[bump_lo($&side_hits):bump_hi($&side_hits)]
    $se_small := "ab"
    se_small = "0123456789abcdef"[bump_lo($&side_hits):bump_hi($&side_hits)]
    println("hits=" + str(side_hits) + " se=" + se + " small=" + se_small)

    // e. Conditional move / drop-flag safety & growth fallback
    $cond := "initial_large_string_buffer_0123456789"
    $acc := 0
    for i in 0:6 {
        if i % 2 == 0 {
            acc += take_str(cond)
        }
        cond = ~"loop_val"
    }
    $grow := "hi"
    grow = ~"grown_payload_exceeding_initial_capacity_1234567890"
    p_grown := str_buf_ptr(&grow)
    grow = grow[0:0]
    if grow.len != 0 { acc += 1 }
    $grow2 := "grown_payload_" + "exceeding_initial_capacity_1234567890"
    p_g2 := str_buf_ptr(&grow2)
    grow2 = ~"short_reused"
    $same_g2 := 0
    if str_buf_ptr(&grow2) == p_g2 { same_g2 = 1 }
    println("acc=" + str(acc) + " cond=" + cond)
    println("g2=" + str(same_g2) + " gp=" + str(p_grown != 0))
}
""",
            encoding="utf-8",
        )
        sink_bin = td / "sink_bin"
        sink_no_reuse_bin = td / "sink_no_reuse_bin"
        sink_dbg_bin = td / "sink_dbg_bin"
        run_xu(["build", "-o", str(sink_bin), str(sink_xu)])
        run_xu(["build", "-o", str(sink_no_reuse_bin), str(sink_xu)], extra_env={"XU_NO_SINK_REUSE": "1"})
        run_xu(["build", "--debug-build", "-o", str(sink_dbg_bin), str(sink_xu)])

        cp_s1 = run_cmd([str(sink_bin)], td, env)
        cp_s2 = run_cmd([str(sink_no_reuse_bin)], td, env)
        cp_sd = run_cmd([str(sink_dbg_bin)], td, make_env(cache, XU_DEBUG_FREE="1"))

        assert "lit=ok_lit str_same=1 dst=YZ_SLICE_" in cp_s1.stdout, cp_s1.stdout
        assert "arr_same=1 arr=20,30,40" in cp_s1.stdout, cp_s1.stdout
        assert "self=cdefgh nums=6,8" in cp_s1.stdout, cp_s1.stdout
        assert "hits=4 se=YZ_ small=123" in cp_s1.stdout, cp_s1.stdout
        assert "acc=54 cond=loop_val" in cp_s1.stdout, cp_s1.stdout
        assert "g2=1 gp=true" in cp_s1.stdout, cp_s1.stdout
        assert cp_s1.stdout.splitlines()[2:5] == cp_s2.stdout.splitlines()[2:5], (
            f"semantic mismatch between reuse and XU_NO_SINK_REUSE=1:\n{cp_s1.stdout}\nvs\n{cp_s2.stdout}"
        )
        assert cp_s1.stdout.splitlines()[2:5] == cp_sd.stdout.splitlines()[2:5], cp_sd.stdout

        # OOB panic on slice overwrite
        oob_xu = td / "sink_oob.xu"
        oob_xu.write_text(
            """@main
fn dyn_hi() int { << 99 }
fn main() {
    $s := "0123456789abcdef"
    src := "abc"
    s = src[1:dyn_hi()]
    println(s)
}
""",
            encoding="utf-8",
        )
        oob_bin = td / "sink_oob_bin"
        run_xu(["build", "-o", str(oob_bin), str(oob_xu)])
        cp_oob = run_cmd([str(oob_bin)], td, env, check=False)
        assert cp_oob.returncode != 0, "OOB =sink slice did not panic!"

        # Cross-target build of =sink reuse code
        for tgt in ("linux-x64", "linux-riscv64"):
            run_xu(["build", "--target", tgt, "-o", str(td / f"sink_{tgt}"), str(sink_xu)])

    print("[stage3] PASS")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compiler", default=str(REPO_ROOT / "bin" / "xu"))
    ap.add_argument("--stage", choices=["1", "2", "3", "all"], default="all")
    args = ap.parse_args()
    compiler = Path(args.compiler).resolve()
    if not compiler.exists():
        print(f"compiler not found: {compiler}", file=sys.stderr)
        return 2
    if args.stage in ("1", "all"):
        test_stage1(compiler)
    if args.stage in ("2", "all"):
        test_stage2(compiler)
    if args.stage in ("3", "all"):
        test_stage3(compiler)
    return 0


if __name__ == "__main__":
    sys.exit(main())
