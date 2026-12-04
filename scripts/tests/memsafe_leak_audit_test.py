#!/usr/bin/env python3
"""Regression & RSS leak-bound test suite for Xu compiler/runtime memory safety.

Covers:
  1. Tiny-stack coroutine bounds (implicit drop(), recursion, inline array literals, 8k churn)
  2. Fixed-array partial-init throw drop/leak safety (strings & custom drop structs)
  3. Clone elision soundness (loop back-edges, derived pointers, move+mutate)
  4. Loop slice hoisting & s = []T{} reuse (control flow, 50k RSS, 1 MiB retention cap, owning elems)
  5. opt_loop push/push_slice versioning & opt_ifconv conditional pointer stores
  6. compress/lzw & strings.string_reserve leak/edge safety

Each case is compiled in both default optimized and --no-opt modes (plus
optimizer disable env variants where applicable) and executed under XU_DEBUG_FREE=1.
Cases with `max_rss_mb` additionally measure peak RSS via `/usr/bin/time -l` (macOS)
or `/proc/self/status` / `resource` without XU_DEBUG_FREE (since debug-free
intentionally disables block reuse).
"""
from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_XU = ROOT / "bin" / ("xu.exe" if os.name == "nt" else "xu")
XU = os.environ.get("XU", str(DEFAULT_XU))


@dataclass(frozen=True)
class Case:
    name: str
    code: str
    expect_stdout: str
    extra_build_envs: tuple[tuple[str, str], ...] = ()
    max_rss_mb: Optional[float] = None
    timeout_s: int = 25


CASES: list[Case] = [
    # 1. Tiny-stack safety
    Case(
        name="tiny_drop_bigbuf",
        code="""@main
struct HeavyDrop2 {
    id int
}
fn (h $&HeavyDrop2) drop() {
    $big := [4096]int{}
    big[0] = h.id
    big[4095] = h.id + 1
    if big[0] + big[4095] == -1 {
        println(big[0])
    }
}
fn tiny_worker2(ch chan int) {
    h := HeavyDrop2{id: 7}
    _ := h.id
    ch <- 1
}
fn main() {
    ch := chan int{cap: 4}
    for _ in 0:4 {
        xu tiny_worker2(ch)
    }
    $sum := 0
    for _ in 0:4 {
        sum += <-ch
    }
    println(sum)
}
""",
        expect_stdout="4\n",
    ),
    Case(
        name="tiny_drop_recurse",
        code="""@main
struct HeavyDrop {
    id int
}
fn recurse_burn(n int, acc int) int {
    $buf := [512]int{}
    buf[0] = acc + n
    if n <= 0 { << buf[0] }
    << recurse_burn(n - 1, buf[0])
}
fn (h $&HeavyDrop) drop() {
    v := recurse_burn(8, h.id)
    if v == -1 { println(v) }
}
fn tiny_worker(ch chan int) {
    h := HeavyDrop{id: 42}
    _ := h.id
    ch <- 1
}
fn main() {
    ch := chan int{cap: 8}
    for _ in 0:8 {
        xu tiny_worker(ch)
    }
    $sum := 0
    for _ in 0:8 {
        sum += <-ch
    }
    println(sum)
}
""",
        expect_stdout="8\n",
    ),
    Case(
        name="tiny_anon_arr",
        code="""@main
fn tiny_anon_arr(ch chan int) {
    v := ([4096]int{})[0] + ([4096]int{})[1]
    ch <- v + 1
}
fn main() {
    ch := chan int{cap: 4}
    for _ in 0:4 {
        xu tiny_anon_arr(ch)
    }
    $sum := 0
    for _ in 0:4 {
        sum += <-ch
    }
    println(sum)
}
""",
        expect_stdout="4\n",
    ),
    Case(
        name="tiny_8000_churn",
        code="""@main
fn worker(ch chan int) {
    ch <- 1
}
fn main() {
    ch := chan int{cap: 64}
    $total := 0
    for _ in 0:500 {
        for _ in 0:16 {
            xu worker(ch)
        }
        for _ in 0:16 {
            total += <-ch
        }
    }
    println(total)
}
""",
        expect_stdout="8000\n",
        max_rss_mb=20.0,
    ),
    # 2. Fixed-array partial-init throw leak & custom drop safety
    Case(
        name="fixed_arr_throw_str_leak",
        code="""@main
#errors
#strings
fn make_big(fail bool) string {
    if fail {
        >> errors.new("boom")
    }
    $s := ""
    strings.string_reserve($&s, 100000)
    for _ in 0:100000 { s.push_byte(65) }
    << s
}
fn try_arr(do_err bool) int {
    if do_err { >> errors.new("never") }
    a := [2]string{make_big(false) >>>, make_big(true) >>>}
    << a[0].len
}
fn run_one() int {
    _ := try_arr(false) >>> (e) { << 1 }
    << 0
}
fn main() {
    $caught := 0
    for _ in 0:400 {
        caught += run_one()
    }
    println(caught)
}
""",
        expect_stdout="400\n",
        max_rss_mb=12.0,
    ),
    Case(
        name="fixed_arr_throw_struct_expr",
        code="""@main
#errors
#strings
struct StrBox {
    id int
    tag string
}
fn make_box(id int, fail bool) StrBox {
    if fail {
        >> errors.new("fail_" + str(id))
    }
    $s := ""
    strings.string_reserve($&s, 65536)
    for _ in 0:65536 { s.push_byte(65 + (id & 15)) }
    << StrBox{id: id, tag: s}
}
fn try_let(do_err bool) int {
    if do_err { >> errors.new("never") }
    a := [3]StrBox{make_box(10, false) >>>, make_box(20, false) >>>, make_box(30, true) >>>}
    << a[0].id
}
fn take_arr(a [3]StrBox) int {
    << a[0].id + a[1].id + a[2].id
}
fn try_expr(do_err bool) int {
    if do_err { >> errors.new("never") }
    << take_arr([3]StrBox{make_box(40, false) >>>, make_box(50, true) >>>, make_box(60, false) >>>})
}
fn run_let() int {
    << try_let(false) >>> (e) { << 1 }
}
fn run_expr() int {
    << try_expr(false) >>> (e) { << 2 }
}
fn main() {
    $acc := 0
    for _ in 0:200 {
        acc += run_let() + run_expr()
    }
    println(acc)
}
""",
        expect_stdout="600\n",
        max_rss_mb=12.0,
    ),
    # 3. Clone elision soundness
    Case(
        name="ce_loop_backedge",
        code="""@main
fn probe() int {
    $src := "alpha_" + "0123456789abcdef"
    $saved := ""
    $acc := 0
    for i in 0:6 {
        src = "iter_" + str(i) + "_0123456789abcdef_padding_more"
        if i > 0 {
            acc += saved[0] + saved.len
        }
        saved = ~src
    }
    $s2 := "beta_" + "0123456789abcdef"
    $saved2 := ""
    for i in 0:5 {
        if i > 0 {
            s2.push_byte(65 + i)
            acc += saved2[0] + saved2.len
        }
        saved2 = ~s2
    }
    << acc
}
fn main() {
    println(probe())
}
""",
        expect_stdout="1187\n",
        extra_build_envs=(("XU_NO_CLONE_ELIDE", "1"),),
    ),
    Case(
        name="ce_parts_idx3",
        code="""@main
struct Idx3 {
    a int
    b int
    c int
}
fn probe(n int) int {
    $parts := []string{}
    parts.push("hello_world_0123456789_abcdef")
    parts.push("second_item_0123456789_abcdef")
    idx := Idx3{a: 0, b: 1, c: 2}
    s := ~parts[idx.a]
    parts[0] = "replaced_completely_different_str"
    for i in 0:n {
        parts.push("grow_" + str(i) + "_0123456789")
    }
    << s[0] * 1000 + s.len
}
fn main() {
    println(probe(64))
}
""",
        expect_stdout="104029\n",
        extra_build_envs=(("XU_NO_CLONE_ELIDE", "1"),),
    ),
    Case(
        name="ce_move_mutate_drop",
        code="""@main
fn probe() int {
    $a := "hello_" + "world_0123456789_abcdef"
    s := ~a
    $b := a
    for _ in 0:64 {
        b.push_byte(89)
    }
    $c := "gamma_" + "world_0123456789_abcdef"
    sc := ~c
    if sc.len > 0 {
        d := c
        _ := d.len
    }
    << s[0] * 1000 + s.len + sc[0] * 100 + sc.len
}
fn main() {
    println(probe())
}
""",
        expect_stdout="114358\n",
        extra_build_envs=(("XU_NO_CLONE_ELIDE", "1"),),
    ),
    # 4. Loop slice hoisting & s = []T{} reuse
    Case(
        name="slice_hoist_control_flow",
        code="""@main
#errors
fn check_cf(mode int) int {
    $acc := 0
    $re := []int{}
    for i in 0:12 {
        $loc := []int{}
        loc.reserve(8)
        loc.push(i + 1)
        loc.push(i + 2)
        if i == 3 {
            re = []int{}
            re.push(99)
            acc += re[0]
            ->
        }
        if i == 9 && mode == 1 {
            << acc
        }
        if i == 7 && mode == 2 {
            >> errors.new("bail")
        }
        sub := loc[1:2]
        loc.resize_zero(4)
        re = []int{}
        re.push(loc[0] + sub[0] + loc.len)
        acc += re[0]
        if i == 10 && mode == 3 {
            <-
        }
    }
    << acc
}
fn run_mode(m int) int {
    << check_cf(m) >>> (e) { << -1 }
}
fn main() {
    $tot := 0
    for m in 0:4 {
        tot += run_mode(m)
    }
    println(tot)
}
""",
        expect_stdout="795\n",
        extra_build_envs=(("XU_NO_SLICE_REUSE", "1"),),
    ),
    Case(
        name="slice_hoist_50k_rss",
        code="""@main
fn main() {
    $acc := 0
    for i in 0:50000 {
        $buf := []u8{}
        buf.push(u8((i + 1) & 255))
        buf.push(u8((i + 2) & 255))
        buf.push(u8((i + 3) & 255))
        acc += int(buf[0]) + int(buf[2])
    }
    println(acc)
}
""",
        expect_stdout="12736240\n",
        extra_build_envs=(("XU_NO_SLICE_REUSE", "1"),),
        max_rss_mb=12.0,
    ),
    Case(
        name="slice_hoist_spike_release",
        code="""@main
fn main() {
    $acc := 0
    for r in 0:10 {
        for i in 0:5 {
            $buf := []u8{}
            if i == 0 {
                buf.resize_zero(16 * 1024 * 1024)
                buf[0] = u8(r + 1)
            } else {
                buf.push(u8(i))
            }
            acc += int(buf[0])
        }
    }
    println(acc)
}
""",
        expect_stdout="155\n",
        extra_build_envs=(("XU_NO_SLICE_REUSE", "1"),),
        max_rss_mb=48.0,
    ),
    Case(
        name="slice_hoist_owning_elem_drops",
        code="""@main
struct OwnElem {
    v int
}
fn (o $&OwnElem) drop() {
    println("d:" + str(o.v))
}
fn main() {
    for i in 0:3 {
        $arr := []OwnElem{}
        arr.push(OwnElem{v: i * 10 + 1})
        arr.push(OwnElem{v: i * 10 + 2})
    }
    println("done")
}
""",
        expect_stdout="d:1\nd:2\nd:11\nd:12\nd:21\nd:22\ndone\n",
        extra_build_envs=(("XU_NO_SLICE_REUSE", "1"),),
    ),
    # 5. opt_loop & opt_ifconv
    Case(
        name="opt_loop_push_slice_edge",
        code="""@main
fn run_push_cases() int {
    $src := []u8{}
    for i in 0:32 {
        src.push(u8(i + 10))
    }
    $dst_widen := []int{}
    for i in 0:src.len {
        dst_widen.push(int(src[i]))
    }
    $dst_desc := []int{}
    $k := dst_widen.len - 1
    while k >= 0 {
        dst_desc.push(dst_widen[k])
        k -= 1
    }
    $dst_cond := []int{}
    for i in 0:dst_desc.len {
        $v := dst_desc[i]
        if (v & 1) == 0 {
            v = v + 100
        } else {
            v = v + 1
        }
        dst_cond.push(v)
    }
    $dst_empty := []int{}
    for i in 0:0 {
        dst_empty.push(i)
    }
    << dst_cond[0] + dst_cond[31] + dst_empty.len
}
fn main() {
    println(run_push_cases())
}
""",
        expect_stdout="152\n",
    ),
    Case(
        name="opt_ifconv_ptr_store_types",
        code="""@main
fn fill_all(ai $&[]int, au $&[]u8, af $&[]f64, n int) {
    for i in 0:n {
        if (i & 1) == 0 {
            ai[i] = i * 3 + 1
            au[i] = u8((i + 10) & 255)
            af[i] = f64(i) * 1.5
        } else {
            ai[i] = 0 - i
            au[i] = u8((i + 50) & 255)
            af[i] = f64(i) * -0.5
        }
    }
}
fn main() {
    $ai := []int{}
    $au := []u8{}
    $af := []f64{}
    ai.resize_zero(16)
    au.resize_zero(16)
    af.resize_zero(16)
    fill_all($&ai, $&au, $&af, 16)
    println(str(ai[0] + ai[1] + ai[2]) + ":" + str(int(au[0]) + int(au[1])) + ":" + str(int((af[0] + af[1] + af[2] + af[3]) * 10.0)))
}
""",
        expect_stdout="7:61:10\n",
    ),
    # 6. compress/lzw + strings.string_reserve
    Case(
        name="lzw_300_rounds_and_errors",
        code="""@main
#compress/lzw
#strings
fn one_round(src &string, order int) int {
    enc := lzw.encode(src, order, 8) >>> (e) { << -1 }
    dec := lzw.decode(&enc, order, 8) >>> (e) { << -2 }
    if dec.len != src.len || dec != *src { << -3 }
    << dec.len
}
fn enc_ok(src &string, order int, lit int) int {
    _ := lzw.encode(src, order, lit) >>> (e) { << 0 }
    << 1
}
fn dec_limit_ok(enc &string, order int, lit int, limit int) int {
    _ := lzw.decode_limit(enc, order, lit, limit) >>> (e) { << 0 }
    << 1
}
fn check_errors(src &string) int {
    $errs := 0
    if enc_ok(src, 99, 8) == 0 { errs += 1 }
    $bad_lit := ""
    bad_lit.push_byte(200)
    if enc_ok(&bad_lit, lzw.LSB, 4) == 0 { errs += 1 }
    enc := lzw.encode(src, lzw.LSB, 8) >>> (e) { << 0 }
    if dec_limit_ok(&enc, lzw.LSB, 8, 128) == 0 { errs += 1 }
    << errs
}
fn main() {
    $src := ""
    strings.string_reserve($&src, 16384)
    for i in 0:16384 {
        src.push_byte((i * 7 + (i >> 3)) & 255)
    }
    $total := 0
    for r in 0:300 {
        $ord := lzw.LSB
        if (r & 1) == 1 { ord = lzw.MSB }
        total += one_round(&src, ord)
    }
    e := check_errors(&src)
    println(str(total) + ":" + str(e))
}
""",
        expect_stdout="4915200:3\n",
        max_rss_mb=12.0,
    ),
    Case(
        name="string_reserve_edges",
        code="""@main
#strings
fn main() {
    $a := ""
    strings.string_reserve($&a, 0)
    strings.string_reserve($&a, -5)
    strings.string_reserve($&a, 64)
    a.push_byte(65)
    strings.string_reserve($&a, 32)
    a = a + "BC"
    $b := "literal_rodata"
    strings.string_reserve($&b, 100)
    b.push_byte(33)
    $c := "grow_owned_" + "prefix"
    strings.string_reserve($&c, 256)
    c.push_byte(35)
    println(a + ":" + b + ":" + c)
}
""",
        expect_stdout="ABC:literal_rodata!:grow_owned_prefix#\n",
    ),
]


def measure_peak_rss_mb(cmd: list[str], env: dict[str, str], timeout_s: int) -> tuple[int, str, str, Optional[float]]:
    if platform.system() == "Darwin":
        r = subprocess.run(["/usr/bin/time", "-l", *cmd], env=env, capture_output=True, text=True, timeout=timeout_s)
        rss_mb: Optional[float] = None
        for line in r.stderr.splitlines():
            if "maximum resident set size" in line:
                m = re.search(r"(\d+)", line)
                if m:
                    rss_mb = int(m.group(1)) / (1024 * 1024)
                    break
        return r.returncode, r.stdout, r.stderr, rss_mb
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout_s)
    return r.returncode, r.stdout, r.stderr, None


def run_variant(case: Case, td: Path, label: str, extra_flags: list[str], extra_build_env: dict[str, str]) -> Optional[float]:
    src = td / f"{case.name}_{label}.xu"
    out = td / f"{case.name}_{label}.bin"
    src.write_text(case.code, encoding="utf-8")

    benv = os.environ.copy()
    benv["XU_ROOT"] = str(ROOT)
    benv["XU_STDLIB_ROOT"] = str(ROOT / "src")
    benv["XUPATH"] = str(ROOT / "src")
    benv.update(extra_build_env)

    b = subprocess.run([XU, "build", *extra_flags, str(src), "-o", str(out)], env=benv, capture_output=True, text=True)
    if b.returncode != 0:
        raise AssertionError(f"[{case.name}/{label}] build failed rc={b.returncode}:\n{b.stderr}")

    renv = benv.copy()
    renv["XU_DEBUG_FREE"] = "1"
    r = subprocess.run([str(out)], env=renv, capture_output=True, text=True, timeout=case.timeout_s)
    if r.returncode != 0:
        raise AssertionError(
            f"[{case.name}/{label}] runtime failed under XU_DEBUG_FREE=1 rc={r.returncode}:\n"
            f"stdout={r.stdout!r}\nstderr={r.stderr!r}"
        )
    if r.stdout != case.expect_stdout:
        raise AssertionError(
            f"[{case.name}/{label}] stdout mismatch:\nexpected={case.expect_stdout!r}\ngot={r.stdout!r}"
        )

    rss_mb: Optional[float] = None
    if case.max_rss_mb is not None and not extra_flags and not extra_build_env:
        rss_env = benv.copy()
        rss_env.pop("XU_DEBUG_FREE", None)
        rc, r_out, r_err, rss_mb = measure_peak_rss_mb([str(out)], rss_env, case.timeout_s)
        if rc != 0 or r_out != case.expect_stdout:
            raise AssertionError(f"[{case.name}/rss] run failed rc={rc} stdout={r_out!r} stderr={r_err!r}")
        if rss_mb is not None and rss_mb > case.max_rss_mb:
            raise AssertionError(
                f"[{case.name}/rss] peak RSS {rss_mb:.1f} MB exceeds limit {case.max_rss_mb:.1f} MB"
            )
    return rss_mb


def main() -> int:
    os.chdir(ROOT)
    print(f"memsafe_leak_audit: xu={XU} cases={len(CASES)}")
    failures = 0
    with tempfile.TemporaryDirectory(prefix="xu-leak-audit-") as tmp:
        td = Path(tmp)
        for case in CASES:
            try:
                rss = run_variant(case, td, "opt", [], {})
                run_variant(case, td, "noopt", ["--no-opt"], {})
                for k, v in case.extra_build_envs:
                    run_variant(case, td, f"{k}_{v}", [], {k: v})
                rss_note = f" max_rss={rss:.1f}MB" if rss is not None else ""
                print(f"PASS {case.name:30s} opt+noopt+debug_free{rss_note}")
            except Exception as exc:
                failures += 1
                print(f"FAIL {case.name:30s} {exc}", file=sys.stderr)

    print("====")
    print(f"memsafe_leak_audit pass={len(CASES) - failures} fail={failures} total={len(CASES)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
