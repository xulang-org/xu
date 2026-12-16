#!/usr/bin/env python3
"""Stage 3 verification suite: introspect hints/hover, lint (XL001-XL008), ?? coalescing, and #ui/layout DeclNode."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


INTROSPECT_SRC = r"""@main

@obligation
struct Guarded {
    v int
}

@release
fn release_guarded(g Guarded) {
    _ := g.v
}

@no_send
struct LocalPin {
    id int
}

@no_sync
struct LocalCell {
    n int
}

enum Wrap {
    Some(int)
    None
}

fn helper(r &int) int {
    << *r
}

fn main() int {
    g := Guarded{v: 7}
    $pin := LocalPin{id: 3}
    cell := LocalCell{n: 5}
    num := 10
    r := &num
    w := Wrap.Some(42)
    match w {
        Wrap.Some(v) { _ := v }
        Wrap.None { }
    }
    _ := pin.id + cell.n + helper(r)
    release_guarded(g)
    << 0
}
"""


LINT_BAD_SRC = r"""@main
#errors

fn may_err(x int) int {
    if x < 0 { >> errors.new("neg") }
    << x
}

fn bg() { }

fn main() int {
    $imm := 10
    _ := imm
    unsafe { }
    unsafe {
        unsafe {
            _ := 1
        }
    }
    $i := 0
    while i < 1 {
        xu bg()
        i += 1
    }
    res := may_err(1) >>> (err) { << 0 }
    _ := res
    c := ~imm
    _ := c
    if true_bool() == true {
        _ := 1
    }
    $a := 5
    a = a
    if a == a {
        _ := 1
    }
    << 0
}

fn true_bool() bool { << true }
"""


LINT_CLEAN_SRC = r"""@main
#errors

fn may_err(x int) int {
    if x < 0 { >> errors.new("neg") }
    << x
}

fn scoped_worker(v &int) {
    _ := *v
}

fn main() int {
    $mut_acc := 1
    mut_acc += 2
    $xs := [1, 2]
    xs.push(3)
    $s := "hi"
    s.push_str("!")
    f := 1.5
    if f != f {
        mut_acc += 1
    }
    xu.scope {
        for i in 0:2 {
            _ := i
            xu scoped_worker(&mut_acc)
        }
    }
    val := may_err(-1) >>> (err) {
        _ := err
        << 0
    }
    unsafe {
        p := c_ptr(0)
        _ := p
    }
    << val + xs.len + s.len
}
"""


COALESCE_POS_SRC = r"""@main

enum BoxOpt#T {
    Some(T)
    None
}

fn pick_int(ok bool) BoxOpt#int {
    if ok { << BoxOpt#int.Some(77) }
    << BoxOpt#int.None
}

fn pick_str(ok bool) BoxOpt#string {
    if ok { << BoxOpt#string.Some("val" + "_ok") }
    << BoxOpt#string.None
}

fn side_bump(c $&int, out int) int {
    *c += 1
    << out
}

fn main() int {
    $calls := 0
    a := pick_int(true) ?? side_bump($&calls, 99)
    if a != 77 || calls != 0 { << 1 }

    b := pick_int(false) ?? side_bump($&calls, 88)
    if b != 88 || calls != 1 { << 2 }

    chained := pick_int(false) ?? pick_int(true) ?? 5
    if chained != 77 { << 3 }

    // Owned string coalescing (Some moves out cleanly; None evaluates rhs cleanly)
    s1 := pick_str(true) ?? ("fall" + "_a")
    if s1 != "val_ok" { << 4 }

    s2 := pick_str(false) ?? ("fall" + "_b")
    if s2 != "fall_b" { << 5 }

    local_opt := BoxOpt#string.Some("loc" + "_1")
    s3 := local_opt ?? ("fall" + "_c")
    if s3 != "loc_1" { << 6 }

    println("COALESCE_OK")
    << 0
}
"""


COALESCE_NEG_CASES: list[tuple[str, str, str]] = [
    (
        "non_option_enum_rejected",
        r"""@main
enum Bad {
    First(int)
    Second
}
fn main() int {
    x := Bad.First(1)
    << x ?? 2
}
""",
        "Some(T) and None",
    ),
    (
        "mismatch_fallback_rejected",
        r"""@main
enum BoxOpt#T { Some(T) None }
fn main() int {
    x := BoxOpt#int.None
    _ := x ?? "bad"
    << 0
}
""",
        "fallback type mismatch",
    ),
    (
        "ref_bearing_rejected",
        r"""@main
enum RefOpt {
    Some(&int)
    None
}
fn main() int {
    v := 5
    r := RefOpt.Some(&v)
    _ := r ?? &v
    << 0
}
""",
        "cannot yield a reference",
    ),
]


UI_DECL_SRC = r"""@main
#ui/layout

fn run_layout() int {
    ins5 := layout.insets(5.0) >>>
    root := layout.vstack(10.0, [
        layout.leaf(200.0, 40.0).with_tag(1),
        layout.hstack(8.0, [
            layout.leaf(50.0, 20.0).with_tag(2),
            layout.spacer(1.0).with_tag(3),
            layout.pad(ins5, layout.leaf(30.0, 20.0).with_tag(4)).with_tag(5)
        ]).with_size(200.0, 40.0).with_tag(6)
    ]).with_padding(10.0)

    $built := layout.build_decl(&root) >>>
    lim := layout.tight(400.0, 200.0) >>>
    sz := built.tree.layout(&lim) >>>
    if int(sz.width) != 400 || int(sz.height) != 200 { << 1 }

    id1 := built.id_of(1)
    id2 := built.id_of(2)
    id3 := built.id_of(3)
    id5 := built.id_of(5)
    id6 := built.id_of(6)
    if id1 < 0 || id2 < 0 || id3 < 0 || id5 < 0 || id6 < 0 { << 2 }

    r1 := built.tree.bounds(id1) >>>
    r6 := built.tree.bounds(id6) >>>
    r2 := built.tree.bounds(id2) >>>
    r3 := built.tree.bounds(id3) >>>
    r5 := built.tree.bounds(id5) >>>

    // Inside 10px padding: first leaf starts at (10,10), size 200x40.
    if int(r1.x) != 10 || int(r1.y) != 10 || int(r1.width) != 200 || int(r1.height) != 40 { << 3 }
    // HStack starts at y = 10 + 40 + 10 = 60
    if int(r6.x) != 10 || int(r6.y) != 60 || int(r6.width) != 200 { << 4 }
    // Child 2 has width 50, Child 5 (pad 5 + 30) has width 40 -> spacer width = 200 - 50 - 40 - 16 = 94
    if int(r2.width) != 50 || int(r5.width) != 40 || int(r3.width) != 94 { << 5 }

    println("UI_DECL_OK")
    << 0
}

fn main() int {
    << run_layout() >>> (err) {
        _ := err
        << 99
    }
}
"""


def run_cmd(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    for var in ("XUPATH", "XU_ROOT", "XU_STDLIB_ROOT"):
        merged.pop(var, None)
    if env:
        merged.update(env)
    return subprocess.run(cmd, cwd=cwd, env=merged, input=stdin_text, text=True, capture_output=True)


def find_line_col(text: str, needle: str) -> tuple[int, int]:
    for idx, line in enumerate(text.splitlines(), 1):
        c = line.find(needle)
        if c >= 0:
            return idx, c + 1
    raise AssertionError(f"Needle not found: {needle}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compiler", default="bin/xu")
    args = ap.parse_args()
    compiler = Path(args.compiler)
    if not compiler.is_absolute():
        compiler = (REPO_ROOT / compiler).resolve()
    if not compiler.exists():
        print(f"ERROR: compiler not found: {compiler}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="xu_stage3_test_") as td:
        tmp = Path(td)

        # 1. Introspect inlay hints + hover ownership/obligation/@no_send/@no_sync
        intro_src = tmp / "intro.xu"
        intro_src.write_text(INTROSPECT_SRC, encoding="utf-8")

        r_ih = run_cmd([str(compiler), "introspect", "--inlay-hints", "0:0", str(intro_src)], REPO_ROOT)
        assert r_ih.returncode == 0, f"introspect --inlay-hints failed: {r_ih.stderr}"
        ih_data = json.loads(r_ih.stdout)
        by_name = {h["name"]: h for h in ih_data["hints"]}
        assert by_name["g"]["obligation"] is True and by_name["g"]["ownership"] == "owned", by_name
        assert by_name["pin"]["mut"] is True and by_name["pin"]["no_send"] is True, by_name
        assert by_name["cell"]["no_sync"] is True, by_name
        assert by_name["r"]["ownership"] == "ref", by_name
        assert by_name["v"]["type"] == "int", by_name

        # Resident JSONL inlay_hints
        jsonl_in = (
            json.dumps({"cmd": "check", "file": str(intro_src), "text": INTROSPECT_SRC, "lib": False}) + "\n"
            + json.dumps({"cmd": "inlay_hints", "file": str(intro_src), "start_line": 0, "end_line": 0}) + "\n"
            + json.dumps({"cmd": "quit"}) + "\n"
        )
        r_jl = run_cmd([str(compiler), "introspect", "--jsonl"], REPO_ROOT, stdin_text=jsonl_in)
        assert r_jl.returncode == 0, r_jl.stderr
        jl_lines = [json.loads(line) for line in r_jl.stdout.strip().splitlines()]
        assert len(jl_lines) == 3 and "hints" in jl_lines[1] and len(jl_lines[1]["hints"]) >= 5, jl_lines

        gl, gc = find_line_col(INTROSPECT_SRC, "g := Guarded")
        r_hov = run_cmd([str(compiler), "introspect", "--hover", f"{gl}:{gc}", str(intro_src)], REPO_ROOT)
        assert r_hov.returncode == 0, r_hov.stderr
        hov = json.loads(r_hov.stdout)
        assert hov["found"] is True and hov["obligation"] is True and hov["ownership"] == "owned", hov
        assert "@obligation" in hov["markdown"] and "owned" in hov["markdown"], hov
        print("PASS [stage3.1 introspect inlay-hints & hover metadata]")

        # 2. Lint (XL001-XL008), allow/deny/list-rules, check vs lint boundary, and zero-false-positive clean check
        r_rules = run_cmd([str(compiler), "lint", "--list-rules"], REPO_ROOT)
        assert r_rules.returncode == 0, r_rules.stderr
        for code_id in ("XL001", "XL002", "XL003", "XL004", "XL005", "XL006", "XL007", "XL008"):
            assert code_id in r_rules.stdout, r_rules.stdout

        bad_src = tmp / "lint_bad.xu"
        bad_src.write_text(LINT_BAD_SRC, encoding="utf-8")

        r_lint_json = run_cmd([str(compiler), "lint", "--diag-format=json", str(bad_src)], REPO_ROOT, {"XU_CACHE": str(tmp / "cold_cache")})
        assert r_lint_json.returncode == 0, f"xu lint without --deny-warnings must exit 0: rc={r_lint_json.returncode}\nstdout={r_lint_json.stdout}\nstderr={r_lint_json.stderr}"
        ldata = json.loads(r_lint_json.stdout)
        codes = {d["code"] for d in ldata["diagnostics"] if d["severity"] == "warning"}
        for expected in ("XL001", "XL002", "XL003", "XL004", "XL005", "XL006", "XL007", "XL008"):
            assert expected in codes, f"Missing {expected} in {codes}; diagnostics={ldata}"

        r_allow = run_cmd([str(compiler), "lint", "--allow", "XL001,XL002", "--diag-format=json", str(bad_src)], REPO_ROOT)
        assert r_allow.returncode == 0, r_allow.stderr
        acodes = {d["code"] for d in json.loads(r_allow.stdout)["diagnostics"] if d["severity"] == "warning"}
        assert "XL001" not in acodes and "XL002" not in acodes, acodes
        for expected in ("XL003", "XL004", "XL005", "XL006", "XL007", "XL008"):
            assert expected in acodes, f"Expected {expected} with --allow XL001,XL002, got {acodes}"

        r_deny = run_cmd([str(compiler), "lint", "--deny-warnings", str(bad_src)], REPO_ROOT)
        assert r_deny.returncode != 0, "Expected xu lint --deny-warnings to return non-zero"
        assert "XL001" in r_deny.stderr and "XL008" in r_deny.stderr, r_deny.stderr

        r_deny_xl4 = run_cmd([str(compiler), "lint", "--deny", "XL004", str(bad_src)], REPO_ROOT)
        assert r_deny_xl4.returncode != 0, "Expected xu lint --deny XL004 to fail"
        r_allow_xl4 = run_cmd([str(compiler), "lint", "--allow", "XL004", "--deny", "XL004", str(bad_src)], REPO_ROOT)
        assert r_allow_xl4.returncode == 0, f"Expected suppressed XL004 not to trip --deny XL004: {r_allow_xl4.stderr}"

        # Boundary checks: xu check rejects lint flags; xu lint rejects --deny-cap
        for lint_flag in (["--lint"], ["--deny-warnings"], ["--allow", "XL001"], ["--deny", "XL001"], ["--list-rules"]):
            rb_chk = run_cmd([str(compiler), "check", *lint_flag, str(bad_src)], REPO_ROOT)
            assert rb_chk.returncode != 0 and "xu lint" in rb_chk.stderr, (lint_flag, rb_chk.stderr)
        rb_lnt = run_cmd([str(compiler), "lint", "--deny-cap", "ffi", str(bad_src)], REPO_ROOT)
        assert rb_lnt.returncode != 0 and "xu check" in rb_lnt.stderr, rb_lnt.stderr

        # Resident introspect --jsonl --lint
        lint_jsonl_in = (
            json.dumps({"cmd": "check", "file": str(bad_src), "text": LINT_BAD_SRC, "lib": False, "lint": True, "allow": "XL001"}) + "\n"
            + json.dumps({"cmd": "quit"}) + "\n"
        )
        r_lint_jl = run_cmd([str(compiler), "introspect", "--jsonl", "--lint"], REPO_ROOT, stdin_text=lint_jsonl_in)
        assert r_lint_jl.returncode == 0, r_lint_jl.stderr
        jl_diag_obj = json.loads(r_lint_jl.stdout.strip().splitlines()[0])
        jl_codes = {d["code"] for d in jl_diag_obj["diagnostics"] if d["severity"] == "warning"}
        assert "XL001" not in jl_codes and {"XL002", "XL004", "XL008"}.issubset(jl_codes), jl_diag_obj

        clean_src = tmp / "lint_clean.xu"
        clean_src.write_text(LINT_CLEAN_SRC, encoding="utf-8")
        r_clean = run_cmd([str(compiler), "lint", "--diag-format=json", "--deny-warnings", str(clean_src)], REPO_ROOT)
        assert r_clean.returncode == 0, f"Unexpected lint warnings on clean code:\n{r_clean.stdout}\n{r_clean.stderr}"
        print("PASS [stage3.2 xu lint & xu check/lint boundary XL001-XL008]")

        # 3. ?? coalescing operator across modes, targets, fmt, and negative checks
        coal_src = tmp / "coalesce.xu"
        coal_src.write_text(COALESCE_POS_SRC, encoding="utf-8")
        for label, flags, env_extra in (
            ("default", [], {}),
            ("--fast", ["--fast"], {}),
            ("--no-opt", ["--no-opt"], {}),
            ("XU_DEBUG_FREE=1", [], {"XU_DEBUG_FREE": "1"}),
            ("XU_VERIFY_MIR=1", [], {"XU_VERIFY_MIR": "1"}),
        ):
            out_b = tmp / f"coal_{label.replace('=', '_')}"
            rb = run_cmd([str(compiler), "build", str(coal_src), "-o", str(out_b), *flags], REPO_ROOT, env_extra)
            assert rb.returncode == 0, f"coalesce build {label} failed:\n{rb.stdout}\n{rb.stderr}"
            rr = run_cmd([str(out_b)], REPO_ROOT, env_extra)
            assert rr.returncode == 0 and "COALESCE_OK" in rr.stdout, f"coalesce run {label} failed: rc={rr.returncode}\n{rr.stdout}\n{rr.stderr}"

        for target in ("linux-x64", "linux-riscv64"):
            rc = run_cmd([str(compiler), "build", str(coal_src), "--target", target, "-o", str(tmp / f"coal_{target}")], REPO_ROOT)
            assert rc.returncode == 0, f"coalesce cross {target} failed:\n{rc.stderr}"

        fmt_coal = tmp / "coalesce_fmt.xu"
        shutil.copy2(coal_src, fmt_coal)
        assert run_cmd([str(compiler), "fmt", str(fmt_coal)], REPO_ROOT).returncode == 0
        f1 = fmt_coal.read_text(encoding="utf-8")
        assert " ?? " in f1, f1
        assert run_cmd([str(compiler), "fmt", str(fmt_coal)], REPO_ROOT).returncode == 0
        assert fmt_coal.read_text(encoding="utf-8") == f1, "xu fmt on ?? is not idempotent"

        for name, nsrc, exp in COALESCE_NEG_CASES:
            nf = tmp / f"coal_neg_{name}.xu"
            nf.write_text(nsrc, encoding="utf-8")
            nr = run_cmd([str(compiler), "build", str(nf), "-o", str(tmp / f"coal_neg_{name}")], REPO_ROOT)
            combined = nr.stdout + "\n" + nr.stderr
            assert nr.returncode != 0 and exp.lower() in combined.lower(), f"Neg {name} failed: rc={nr.returncode}\n{combined}"
        print("PASS [stage3.3 ?? coalescing positive/cross/fmt/negative]")

        # 4. #ui/layout declarative DeclNode builder
        ui_src = tmp / "ui_decl.xu"
        ui_src.write_text(UI_DECL_SRC, encoding="utf-8")
        for label, env_extra in (("default", {}), ("XU_DEBUG_FREE=1", {"XU_DEBUG_FREE": "1"})):
            ub = tmp / f"ui_{label.replace('=', '_')}"
            rb = run_cmd([str(compiler), "build", str(ui_src), "-o", str(ub)], REPO_ROOT, env_extra)
            assert rb.returncode == 0, f"ui_decl build {label} failed:\n{rb.stderr}"
            rr = run_cmd([str(ub)], REPO_ROOT, env_extra)
            assert rr.returncode == 0 and "UI_DECL_OK" in rr.stdout, f"ui_decl run {label} failed: rc={rr.returncode}\n{rr.stdout}\n{rr.stderr}"
        print("PASS [stage3.4 #ui/layout declarative DeclNode]")

    print("ALL STAGE 3 DX AND UI TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
