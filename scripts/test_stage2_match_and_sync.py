#!/usr/bin/env python3
"""Stage 2 verification suite: @no_send/@no_sync and match expressiveness.

Covers:
1. Positive runtime tests across default, --fast, --no-opt, XU_DEBUG_FREE=1,
   and XU_VERIFY_MIR=1:
   - @no_send / @no_sync local structs & unions, &NoSync single-thread borrow,
     owned NoSync sent over chan, transitive fields, xu cbind header notes
   - `_` enum payload wildcard (Copy and owned string payloads)
   - `|` OR patterns across int, range, string, and fieldless enum variants
   - `if <cond>` guards on int, range, string, enum (including payload binding
     and owned fallthrough with `_` under XU_DEBUG_FREE=1), and `|` OR arms
   - Expression-form `match` (int, string, enum, nested match, diverging arms,
     owned string/struct returns under XU_DEBUG_FREE=1)
   - `xu fmt` idempotency on all Stage 2 syntax
   - Cross-compile checks for linux-x64 and linux-riscv64 (emit object/binary)
2. Negative compile-rejection tests (19 cases) verifying diagnostics.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


POSITIVE_MAIN_XU = r"""@main

#sync

@no_send
struct LocalToken {
    id int
    tag string
}

@no_sync
struct ThreadCell {
    val int
    label string
}

@repr("C")
@no_sync
union LocalUnion {
    i int
    b u8
}

struct HoldsNoSend {
    tok LocalToken
}

struct HoldsNoSync {
    cell ThreadCell
}

enum Packet {
    Empty
    Ping
    Pong
    IntPair(int, int)
    Named(string, int)
    Triple(string, int, string)
}

enum Color {
    Red
    Green
    Blue
}

fn read_cell(c &ThreadCell) int {
    << c.val + c.label.len
}

fn send_owned_nosync(ch chan ThreadCell, c ThreadCell) {
    ch <- c
}

fn classify_int(n int) string {
    res := match n {
        0 | 1 | 2 { "small" }
        3:6 | 10:13 if n % 2 == 0 { "even_range" }
        3:6 | 10:13 { "odd_range" }
        else { "other" }
    }
    << res
}

fn classify_packet(p Packet) int {
    << match p {
        Packet.Empty | Packet.Ping | Packet.Pong { 1 }
        Packet.IntPair(a, _) if a > 10 { a * 2 }
        Packet.IntPair(_, b) { b }
        Packet.Named(name, _) if name.len > 3 { name.len + 100 }
        Packet.Named(_, k) { k }
        Packet.Triple(_, mid, _) if mid < 0 { << -1 }
        Packet.Triple(s, mid, _) { s.len + mid }
    }
}

fn nested_expr_match(a int, b int) string {
    out := match a {
        0 {
            match b {
                1 | 2 { "z12" }
                else { "zother" }
            }
        }
        1 if b > 0 { "one_pos" }
        else {
            prefix := "fallback_"
            prefix + str(b)
        }
    }
    << out
}

fn move_outer_in_expr(flag int) string {
    s1 := "alpha" + "_owned"
    s2 := "beta" + "_owned"
    picked := match flag {
        1 { s1 }
        else { s2 }
    }
    << picked
}

fn guard_str_match(s string) int {
    << match s {
        "red" | "crimson" if s.len == 3 { 10 }
        "red" | "crimson" { 20 }
        "blue" { 30 }
        else { 0 }
    }
}

fn main() int {
    tok := LocalToken{id: 7, tag: "local"}
    if tok.id != 7 || tok.tag.len != 5 { << 1 }

    hw := HoldsNoSend{tok: tok}
    if hw.tok.id != 7 { << 2 }

    $cell := ThreadCell{val: 40, label: "ab"}
    if read_cell(&cell) != 42 { << 3 }

    $u := LocalUnion{i: 9}
    $ui := 0
    unsafe { ui = u.i }
    if ui != 9 { << 4 }

    $hn := HoldsNoSync{cell: ThreadCell{val: 3, label: "x"}}
    if hn.cell.val != 3 { << 5 }

    ch := chan ThreadCell{cap: 1}
    xu send_owned_nosync(ch, ThreadCell{val: 88, label: "ok"})
    got_cell := <- ch
    if got_cell.val != 88 || got_cell.label != "ok" { << 6 }

    if classify_int(1) != "small" { << 7 }
    if classify_int(4) != "even_range" { << 8 }
    if classify_int(11) != "odd_range" { << 9 }
    if classify_int(99) != "other" { << 10 }

    if classify_packet(Packet.Ping) != 1 { << 11 }
    if classify_packet(Packet.Pong) != 1 { << 12 }
    if classify_packet(Packet.IntPair(15, 3)) != 30 { << 13 }
    if classify_packet(Packet.IntPair(5, 3)) != 3 { << 14 }
    if classify_packet(Packet.Named("hel" + "lo", 9)) != 105 { << 15 }
    if classify_packet(Packet.Named("h" + "i", 9)) != 9 { << 16 }
    if classify_packet(Packet.Triple("a" + "a", -5, "b" + "b")) != -1 { << 17 }
    if classify_packet(Packet.Triple("ab" + "cd", 6, "ta" + "il")) != 10 { << 18 }

    if nested_expr_match(0, 2) != "z12" { << 19 }
    if nested_expr_match(1, 5) != "one_pos" { << 20 }
    if nested_expr_match(9, 4) != "fallback_4" { << 21 }

    if move_outer_in_expr(1) != "alpha_owned" { << 22 }
    if move_outer_in_expr(2) != "beta_owned" { << 23 }

    if guard_str_match("red") != 10 { << 24 }
    if guard_str_match("crimson") != 20 { << 25 }
    if guard_str_match("blue") != 30 { << 26 }
    if guard_str_match("other") != 0 { << 27 }

    // Statement match using _ wildcard, |, and guard + side effect.
    $acc := 0
    $c := Color.Blue
    match c {
        Color.Red | Color.Blue if acc == 0 {
            acc = 55
        }
        Color.Red | Color.Blue {
            acc = 66
        }
        Color.Green {
            acc = 77
        }
    }
    if acc != 55 { << 28 }

    // Expression match as direct call argument & field access.
    ln := (match acc {
        55 { "fifty_five" }
        else { "other" }
    }).len
    if ln != 10 { << 29 }

    println("STAGE2_OK")
    << 0
}
"""


CBIND_SOURCE = r"""@lib
@repr("C")
@no_send
pub struct NoSendHandle {
    pub raw int
}

@repr("C")
@no_sync
pub struct NoSyncState {
    pub count int
}

@export("use_handles")
pub fn use_handles(a NoSendHandle, b NoSyncState) int {
    << a.raw + b.count
}
"""


NEGATIVE_CASES: list[tuple[str, str, str]] = [
    (
        "no_send_chan",
        r"""@main
@no_send
struct Token { v int }
fn main() int {
    ch := chan Token{cap: 1}
    ch <- Token{v: 1}
    << 0
}
""",
        "@no_send",
    ),
    (
        "transitive_no_send_xu",
        r"""@main
@no_send
struct Inner { v int }
struct Outer { inner Inner }
fn worker(o Outer) { _ := o.inner.v }
fn main() int {
    o := Outer{inner: Inner{v: 1}}
    xu worker(o)
    << 0
}
""",
        "@no_send",
    ),
    (
        "no_sync_shared",
        r"""@main
#sync
@no_sync
struct Cell { v int }
fn main() int {
    _ := sync.shared(Cell{v: 1})
    << 0
}
""",
        "@no_sync",
    ),
    (
        "transitive_no_sync_xu_scope",
        r"""@main
@no_sync
struct Cell { v int }
struct Boxed { cell Cell }
fn worker(b &Boxed) { _ := b.cell.v }
fn main() int {
    b := Boxed{cell: Cell{v: 7}}
    xu.scope {
        xu worker(&b)
    }
    << 0
}
""",
        "@no_sync",
    ),
    (
        "no_send_on_fn_rejected",
        r"""@main
@no_send
fn bad() int { << 0 }
fn main() int { << bad() }
""",
        "@no_send",
    ),
    (
        "wildcard_obligation_rejected",
        r"""@main
@obligation
struct MustUse { v int }
@release
fn use_res(m MustUse) { _ := m.v }
enum Wrap { One(MustUse) }
fn main() int {
    w := Wrap.One(MustUse{v: 1})
    match w {
        Wrap.One(_) { << 0 }
    }
    << 0
}
""",
        "obligation",
    ),
    (
        "enum_or_with_payload_rejected",
        r"""@main
enum E {
    Some(int)
    None
}
fn main() int {
    e := E.Some(1)
    match e {
        E.Some(x) | E.None { << 0 }
    }
    << 0
}
""",
        "fieldless",
    ),
    (
        "enum_or_duplicate_variant_rejected",
        r"""@main
enum C { R G B }
fn main() int {
    c := C.R
    match c {
        C.R | C.R { << 0 }
        else { << 1 }
    }
}
""",
        "more than once",
    ),
    (
        "else_guard_rejected",
        r"""@main
fn main() int {
    match 1 {
        else if true { << 0 }
    }
    << 0
}
""",
        "else arm cannot use",
    ),
    (
        "non_bool_guard_rejected",
        r"""@main
fn main() int {
    x := 1
    match x {
        1 if 42 { << 0 }
        else { << 1 }
    }
}
""",
        "match guard must be bool",
    ),
    (
        "move_in_guard_rejected",
        r"""@main
enum E {
    S(string)
    None
}
fn take_it(s string) bool { << s.len > 0 }
fn main() int {
    e := E.S("hel" + "lo")
    match e {
        E.S(s) if take_it(s) { << 0 }
        else { << 1 }
    }
}
""",
        "cannot move value in match guard",
    ),
    (
        "guarded_enum_non_exhaustive_rejected",
        r"""@main
enum C { R G }
fn main() int {
    c := C.R
    x := 1
    match c {
        C.R if x > 0 { << 0 }
        C.G { << 1 }
    }
    << 0
}
""",
        "non-exhaustive match",
    ),
    (
        "expr_match_int_without_else_rejected",
        r"""@main
fn main() int {
    x := match 1 {
        1 { 10 }
    }
    << x
}
""",
        "requires an else arm",
    ),
    (
        "expr_match_arm_type_mismatch_rejected",
        r"""@main
fn main() int {
    x := match 1 {
        1 { 10 }
        else { "bad" }
    }
    _ := x
    << 0
}
""",
        "match arm type mismatch",
    ),
    (
        "expr_match_arm_void_rejected",
        r"""@main
fn main() int {
    x := match 1 {
        1 { println("hi") }
        else { 2 }
    }
    << x
}
""",
        "cannot yield void",
    ),
    (
        "expr_match_arm_non_expr_rejected",
        r"""@main
fn main() int {
    x := match 1 {
        1 { y := 2 }
        else { 3 }
    }
    << x
}
""",
        "must end with a value expression",
    ),
    (
        "expr_match_ref_yield_rejected",
        r"""@main
fn main() int {
    v := 10
    r := match 1 {
        1 { &v }
        else { &v }
    }
    << *r
}
""",
        "cannot yield a reference",
    ),
    (
        "expr_match_all_diverge_rejected",
        r"""@main
fn helper(k int) int {
    _ := match k {
        1 { << 1 }
        else { << 2 }
    }
    << 0
}
fn main() int { << helper(1) }
""",
        "at least one non-diverging arm",
    ),
    (
        "or_mixed_pattern_kinds_rejected",
        r"""@main
fn main() int {
    match 1 {
        1 | "a" { << 0 }
        else { << 1 }
    }
}
""",
        "int subject",
    ),
]


def run_cmd(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    for var in ("XUPATH", "XU_ROOT", "XU_STDLIB_ROOT"):
        merged.pop(var, None)
    if env:
        merged.update(env)
    return subprocess.run(cmd, cwd=cwd, env=merged, text=True, capture_output=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compiler", default="bin/xu", help="Path to xu compiler binary")
    args = ap.parse_args()

    compiler = Path(args.compiler)
    if not compiler.is_absolute():
        compiler = (REPO_ROOT / compiler).resolve()
    if not compiler.exists():
        print(f"ERROR: compiler not found: {compiler}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="xu_stage2_test_") as td:
        tmp = Path(td)
        pos_src = tmp / "pos.xu"
        pos_src.write_text(POSITIVE_MAIN_XU, encoding="utf-8")

        # 1. Compile & run under modes: default, --fast, --no-opt, XU_DEBUG_FREE=1, XU_VERIFY_MIR=1
        modes: list[tuple[str, list[str], dict[str, str]]] = [
            ("default", [], {}),
            ("--fast", ["--fast"], {}),
            ("--no-opt", ["--no-opt"], {}),
            ("XU_DEBUG_FREE=1", [], {"XU_DEBUG_FREE": "1"}),
            ("XU_VERIFY_MIR=1", [], {"XU_VERIFY_MIR": "1"}),
        ]
        for label, flags, env_extra in modes:
            out_bin = tmp / f"pos_{label.replace('=', '_')}"
            res = run_cmd([str(compiler), "build", str(pos_src), "-o", str(out_bin), *flags], REPO_ROOT, env_extra)
            if res.returncode != 0:
                print(f"FAIL [positive build {label}]:\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}", file=sys.stderr)
                return 1
            run_res = run_cmd([str(out_bin)], REPO_ROOT, env_extra)
            if run_res.returncode != 0 or "STAGE2_OK" not in run_res.stdout:
                print(
                    f"FAIL [positive run {label}] rc={run_res.returncode}:\nstdout:\n{run_res.stdout}\nstderr:\n{run_res.stderr}",
                    file=sys.stderr,
                )
                return 1
            if "leak" in (run_res.stderr + run_res.stdout).lower() and label == "XU_DEBUG_FREE=1":
                print(f"FAIL [leak detected under XU_DEBUG_FREE=1]:\n{run_res.stderr}", file=sys.stderr)
                return 1
            print(f"PASS [positive {label}]")

        # 2. Cross-compile sanity for linux-x64 and linux-riscv64 (without executing Linux ELF on macOS)
        for target in ("linux-x64", "linux-riscv64"):
            cross_out = tmp / f"pos_{target}"
            res = run_cmd([str(compiler), "build", str(pos_src), "--target", target, "-o", str(cross_out)], REPO_ROOT)
            if res.returncode != 0:
                print(f"FAIL [cross-compile {target}]:\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}", file=sys.stderr)
                return 1
            print(f"PASS [cross-compile {target}]")

        # 3. `xu fmt` idempotency check
        fmt_copy = tmp / "fmt_test.xu"
        shutil.copy2(pos_src, fmt_copy)
        r1 = run_cmd([str(compiler), "fmt", str(fmt_copy)], REPO_ROOT)
        if r1.returncode != 0:
            print(f"FAIL [xu fmt pass 1]:\n{r1.stderr}", file=sys.stderr)
            return 1
        once = fmt_copy.read_text(encoding="utf-8")
        r2 = run_cmd([str(compiler), "fmt", str(fmt_copy)], REPO_ROOT)
        if r2.returncode != 0:
            print(f"FAIL [xu fmt pass 2]:\n{r2.stderr}", file=sys.stderr)
            return 1
        twice = fmt_copy.read_text(encoding="utf-8")
        if once != twice:
            print("FAIL [xu fmt idempotency]: formatted output differed on second pass", file=sys.stderr)
            return 1
        # Formatted output must still compile cleanly.
        fmt_bin = tmp / "fmt_bin"
        r3 = run_cmd([str(compiler), "build", str(fmt_copy), "-o", str(fmt_bin)], REPO_ROOT)
        if r3.returncode != 0:
            print(f"FAIL [xu fmt rebuild]:\n{r3.stderr}", file=sys.stderr)
            return 1
        print("PASS [xu fmt idempotency & rebuild]")

        # 4. `xu cbind` header comments check for @no_send / @no_sync
        cbind_src = tmp / "cbind_mod.xu"
        cbind_hdr = tmp / "cbind_mod.h"
        cbind_src.write_text(CBIND_SOURCE, encoding="utf-8")
        cb_res = run_cmd([str(compiler), "cbind", str(cbind_src), "-o", str(cbind_hdr)], REPO_ROOT)
        if cb_res.returncode != 0 or not cbind_hdr.exists():
            print(f"FAIL [xu cbind]:\nstdout:\n{cb_res.stdout}\nstderr:\n{cb_res.stderr}", file=sys.stderr)
            return 1
        hdr_text = cbind_hdr.read_text(encoding="utf-8")
        if "@no_send" not in hdr_text or "@no_sync" not in hdr_text:
            print(f"FAIL [xu cbind missing @no_send/@no_sync comments]:\n{hdr_text}", file=sys.stderr)
            return 1
        print("PASS [xu cbind @no_send/@no_sync comments]")

        # 5. Negative compile-rejection suite (all 19 cases)
        for name, src, expected in NEGATIVE_CASES:
            neg_src = tmp / f"neg_{name}.xu"
            neg_out = tmp / f"neg_{name}_bin"
            neg_src.write_text(src, encoding="utf-8")
            nres = run_cmd([str(compiler), "build", str(neg_src), "-o", str(neg_out)], REPO_ROOT)
            combined = nres.stdout + "\n" + nres.stderr
            if nres.returncode == 0:
                print(f"FAIL [negative {name}]: unexpectedly compiled cleanly!", file=sys.stderr)
                return 1
            if expected.lower() not in combined.lower():
                print(
                    f"FAIL [negative {name}]: expected '{expected}' in diagnostics, got:\n{combined}",
                    file=sys.stderr,
                )
                return 1
            print(f"PASS [negative {name}]")

    print("ALL STAGE 2 MATCH AND SYNC TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
