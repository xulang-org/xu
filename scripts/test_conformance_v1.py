#!/usr/bin/env python3
"""Xu v1.0 language & core standard-library conformance gate.

Compiles each conformance suite with XU_VERIFY_MIR=1 in both optimized and
--no-opt modes, runs under XU_DEBUG_FREE=1, and checks exact stdout/exit codes.
Also verifies freestanding compilation with --profile=freestanding.
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class SuiteCase:
    name: str
    code: str
    expected_stdout: str
    debug_free: bool = True


def default_xu_path() -> Path:
    exe = "xu.exe" if platform.system().lower().startswith("win") else "xu"
    return REPO_ROOT / "bin" / exe


def compiler_env(*, verify_mir: bool = False, debug_free: bool = False) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("XU")}
    env.update(XU_ROOT=str(REPO_ROOT), XU_STDLIB_ROOT=str(REPO_ROOT / "src"), XUPATH="")
    if verify_mir:
        env["XU_VERIFY_MIR"] = "1"
    if debug_free:
        env["XU_DEBUG_FREE"] = "1"
    return env


def sys_ffi_source() -> str:
    if platform.system() == "Windows":
        extern_block = """extern "C" link "kernel32" {
    fn c_getpid() u32 = "GetCurrentProcessId"
}"""
    else:
        extern_block = """extern "C" {
    fn c_getpid() c_int = "getpid"
}"""

    return f"""@main
#os

{extern_block}

@repr("C")
struct CHeader {{
    tag u8
    pad u8
    flags u16
    len u32
    addr u64
}}

static_assert(sizeof(CHeader) == 16 && alignof(CHeader) == 8 && offsetof(CHeader, flags) == 2 && offsetof(CHeader, len) == 4 && offsetof(CHeader, addr) == 8, "CHeader C layout mismatch")

fn main() int {{
    $x := 100
    $y := 0
    unsafe {{
        p := ($&x) as *raw int
        *p = *p + 23
        rp := (&x) as *raw int
        y = *rp
    }}
    if y != 123 {{ << 1 }}

    $pid_c := 0
    unsafe {{
        pid_c = int(c_getpid())
    }}
    pid_os := os.getpid()
    if pid_c <= 0 || pid_c != pid_os {{ << 2 }}

    if sizeof(CHeader) != 16 || alignof(CHeader) != 8 || offsetof(CHeader, addr) != 8 {{ << 3 }}

    println("sys-ffi-ok:" + str(y) + ":match")
    << 0
}}
"""


SUITES: list[SuiteCase] = [
    SuiteCase(
        name="01_scalars_casts_bitwise",
        code=r"""@main

fn main() int {
    a := i8(-12)
    b := i16(300)
    c := i32(-70000)
    d := u8(250)
    e := u16(60000)
    f := u32(4000000000)
    g := u64(9000000000000)
    h := f32(2.5)
    k := 1.25
    flag := true

    sum := int(a) + int(b) + int(c) + int(d) + int(e) + int(f) + int(g)
    fp := int((f64(h) + k) * 100.0)

    $bits := (0x5A & 0x3C) | (0x03 << 4)
    bits = (bits ^ 0xFF) & 0xFF
    shifted := (bits << 2) >> 1

    println(sum)
    println(fp)
    println(shifted)
    println(flag)
    << 0
}
""",
        expected_stdout="9003999990538\n375\n398\ntrue\n",
    ),
    SuiteCase(
        name="02_control_flow_and_match",
        code=r"""@main

enum Shape {
    Circle(int)
    Rect(int, int)
    Point
}

fn classify_int(n int) string {
    match n {
        -1 { << "neg-one" }
        0 { << "zero" }
        1 { << "one" }
        else { << "other" }
    }
}

fn classify_str(s &string) int {
    match *s {
        "alpha" { << 10 }
        "beta" { << 20 }
        else { << 99 }
    }
}

fn shape_score(sh Shape) int {
    match sh {
        Shape.Circle(r) { << r * r }
        Shape.Rect(w, h) { << w * h }
        Shape.Point { << 1 }
    }
}

fn main() int {
    $acc := 0
    for i in 0:10 {
        if i == 2 { -> }
        if i == 7 { <- }
        acc += i
    }
    $w := 3
    while w > 0 {
        acc += w
        w -= 1
    }

    s1 := "alpha"
    s2 := "gamma"
    total := classify_str(&s1) + classify_str(&s2) + shape_score(Shape.Circle(3)) + shape_score(Shape.Rect(4, 5)) + shape_score(Shape.Point)
    println(classify_int(-1) + "," + classify_int(0) + "," + classify_int(42))
    println(acc)
    println(total)
    << 0
}
""",
        expected_stdout="neg-one,zero,other\n25\n139\n",
    ),
    SuiteCase(
        name="03_errors_propagation_cleanup",
        code=r"""@main
#errors

struct Guard {
    id int
}

fn (g $&Guard) drop() {
    println("drop:" + str(g.id))
}

fn leaf(fail bool) int {
    if fail { >> errors.new("leaf-boom") }
    << 42
}

fn mid(fail bool) int {
    g := Guard{id: 101}
    buf := "owned-cleanup-" + str(g.id)
    v := leaf(fail) >>>
    println("mid-ok:" + buf)
    << v + g.id
}

fn top(fail bool) int {
    g := Guard{id: 202}
    xs := [10, 20, 30]
    res := mid(fail) >>> (err) {
        println("caught:" + err.msg() + ":xs=" + str(xs.len) + ":g=" + str(g.id))
        << -1
    }
    << res
}

fn main() int {
    r1 := top(true)
    println("r1=" + str(r1))
    r2 := top(false)
    println("r2=" + str(r2))
    << 0
}
""",
        expected_stdout=(
            "drop:101\n"
            "caught:leaf-boom:xs=3:g=202\n"
            "drop:202\n"
            "r1=-1\n"
            "mid-ok:owned-cleanup-101\n"
            "drop:101\n"
            "drop:202\n"
            "r2=143\n"
        ),
    ),
    SuiteCase(
        name="04_ownership_borrows_lifo_drops",
        code=r"""@main

struct Trace {
    id int
}

fn (t $&Trace) drop() {
    println("drop:" + str(t.id))
}

struct Bundle {
    tr Trace
    name string
    nums []int
    meta map[string]int
}

fn bump(nums $&[]int, tr &Trace) int {
    nums.push(tr.id)
    << nums.len
}

fn consume(b Bundle) int {
    << b.tr.id + b.nums.len + b.meta["k"] + b.name.len
}

fn main() int {
    first := Trace{id: 1}
    second := Trace{id: 2}
    $bundle := Bundle{
        tr: Trace{id: 3},
        name: "bundle",
        nums: [10, 20],
        meta: map[string]int{}
    }
    bundle.meta["k"] = 7
    n := bump($&bundle.nums, &second)
    println("len=" + str(n))
    score := consume(bundle)
    println("score=" + str(score) + ":first=" + str(first.id))
    << 0
}
""",
        expected_stdout="len=3\ndrop:3\nscore=19:first=1\ndrop:2\ndrop:1\n",
    ),
    SuiteCase(
        name="05_generics_interfaces_is_as",
        code=r"""@main

struct@ Speaker {
    fn speak() string
}

struct Dog {
    name string
}

struct Cat {
    name string
}

fn (d Dog) speak() string { << "woof:" + d.name }
fn (c Cat) speak() string { << "meow:" + c.name }

struct Pair#A, B {
    first A
    second B
}

fn (p &Pair#A, B) describe() string {
    << "pair"
}

fn pick_first#T(a T, b T) T {
    << a
}

fn main() int {
    $speakers := []Speaker{}
    speakers.push(Dog{name: "rex"})
    speakers.push(Cat{name: "luna"})
    for i in 0:speakers.len {
        println(speakers[i].speak())
    }

    let boxed: Speaker = Dog{name: "bolt"}
    if !(boxed is Cat) {
        println("not-cat")
    }
    if boxed is Dog {
        d := boxed as Dog
        println("as-dog:" + d.name)
    }

    p := Pair#int, string{first: 7, second: "seven"}
    println(p.describe() + ":" + str(pick_first(p.first, 99)) + ":" + p.second)
    << 0
}
""",
        expected_stdout="woof:rex\nmeow:luna\nnot-cat\nas-dog:bolt\npair:7:seven\n",
    ),
    SuiteCase(
        name="06_closures_and_fn_callbacks",
        code=r"""@main

fn inc(x int) int {
    << x + 1
}

fn apply_twice(f fn(int) int, x int) int {
    << f(f(x))
}

fn map_sum(xs &[]int, f fn(int) int) int {
    $acc := 0
    for i in 0:xs.len {
        acc += f(xs[i])
    }
    << acc
}

fn main() int {
    factor := 3
    offset := 5
    mul_add := fn(v int) int {
        << v * factor + offset
    }
    scale := fn(v int) int {
        << v * factor + offset
    }

    r1 := apply_twice(inc, 10)
    r2 := apply_twice(mul_add, 2)
    xs := [1, 2, 3, 4]
    r3 := map_sum(&xs, scale)
    println(str(r1) + ":" + str(r2) + ":" + str(r3))
    << 0
}
""",
        expected_stdout="12:38:50\n",
    ),
    SuiteCase(
        name="07_concurrency_chan_select_sync",
        code=r"""@main
#sync

fn worker(idx int, ch chan int, box chan int, mu_in sync.Mutex, wg_in sync.WaitGroup) {
    $mu := mu_in
    $wg := wg_in
    mu.lock()
    cur := <-box
    box <- (cur + idx + 1)
    mu.unlock()
    ch <- (idx * 2)
    wg.done()
}

fn main() int {
    $mu := sync.mutex()
    $wg := sync.wait_group()
    $atomic_acc := 0
    box := chan int{cap: 1}
    box <- 0
    ch := chan int{cap: 4}
    ready := chan string{cap: 1}
    idle := chan string{cap: 0}

    wg.add(4)
    for i in 0:4 {
        _ := sync.add_int($&atomic_acc, i + 10)
        xu worker(i, ch, box, mu, wg)
    }
    wg.wait_pending()

    shared := <-box
    $ch_sum := 0
    for _ in 0:4 {
        ch_sum += <-ch
    }

    ready <- "ok"
    $sel_msg := ""
    select {
        msg := <-ready {
            sel_msg = msg
        }
        idle <- "skip" {
            sel_msg = "bad"
        }
    }

    println(sel_msg + ":" + str(shared) + ":" + str(ch_sum) + ":" + str(sync.load_int($&atomic_acc)))
    << 0
}
""",
        expected_stdout="ok:10:12:46\n",
    ),
    SuiteCase(
        name="09_core_stdlib",
        code=r"""@main
#strings
#strconv
#encoding/json
#crypto/sha256
#crypto/subtle
#sort
#math

fn main() int {
    // strings
    raw := "  Xu,Lang,v1  "
    trimmed := strings.trim_space(&raw)
    parts := strings.split(&trimmed, ",")
    joined := strings.join(parts, "|")
    if joined != "Xu|Lang|v1" || !strings.has_prefix(&joined, "Xu|") { << 1 }

    // strconv
    n := strconv.atoi(&"1234") >>> (err) { << 2 }
    s_n := strconv.itoa(n + 6)
    b_ok := strconv.parse_bool(&"true") >>> (err) { << 3 }
    if s_n != "1240" || !b_ok { << 4 }

    // encoding/json
    jtxt := "{\"ok\":true,\"items\":[3,1,2]}"
    doc := json.parse(&jtxt)
    if !doc.ok() { << 5 }
    ok_val := doc.as_bool(doc.get(doc.root(), "ok")) >>> (err) { << 6 }
    if !ok_val { << 7 }

    // crypto/sha256 & crypto/subtle
    digest := sha256.sum256("abc")
    if digest != "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" { << 8 }
    a := "secret"
    b := "secret"
    c := "secreX"
    if subtle.constant_time_compare(&a, &b) != 1 || subtle.constant_time_compare(&a, &c) != 0 { << 9 }

    // sort
    $nums := [5, 1, 4, 2, 3]
    sort.ints($&nums)
    if !sort.is_sorted_ints(&nums) || nums[0] != 1 || nums[4] != 5 { << 10 }

    // math
    sq := int(math.sqrt(144.0) + math.abs(-3.0))
    if sq != 15 { << 11 }

    println("stdlib-ok:" + s_n + ":" + str(nums[2]) + ":" + str(sq))
    << 0
}
""",
        expected_stdout="stdlib-ok:1240:3:15\n",
    ),
]


def run_suite(compiler: Path, work: Path, case: SuiteCase, no_opt: bool) -> None:
    mode = "no-opt" if no_opt else "opt"
    src = work / f"{case.name}_{mode}.xu"
    src.write_text(case.code, encoding="utf-8", newline="\n")
    exe_suffix = ".exe" if platform.system().lower().startswith("win") else ""
    out_bin = work / f"{case.name}_{mode}{exe_suffix}"

    cmd = [str(compiler), "build", "-o", str(out_bin)]
    if no_opt:
        cmd.append("--no-opt")
    cmd.append(str(src))

    comp = subprocess.run(
        cmd,
        cwd=work,
        env=compiler_env(verify_mir=True),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if comp.returncode != 0:
        raise AssertionError(
            f"[{case.name} {mode}] build failed rc={comp.returncode}:\n"
            f"stdout:\n{comp.stdout}\nstderr:\n{comp.stderr}"
        )

    run = subprocess.run(
        [str(out_bin)],
        cwd=work,
        env=compiler_env(debug_free=case.debug_free),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if run.returncode != 0:
        raise AssertionError(
            f"[{case.name} {mode}] execution failed rc={run.returncode}:\n"
            f"stdout:\n{run.stdout}\nstderr:\n{run.stderr}"
        )
    if run.stdout != case.expected_stdout:
        raise AssertionError(
            f"[{case.name} {mode}] stdout mismatch:\n"
            f"want: {case.expected_stdout!r}\ngot:  {run.stdout!r}"
        )
    print(f"PASS {case.name} ({mode})", flush=True)


def run_freestanding_profile(compiler: Path, work: Path) -> None:
    src = work / "freestanding_profile.xu"
    src.write_text(
        "@main\n$freestanding\n\nfn main() int {\n    << 0\n}\n",
        encoding="utf-8",
        newline="\n",
    )
    for no_opt in (False, True):
        mode = "no-opt" if no_opt else "opt"
        out = work / f"fs_profile_{mode}.elf"
        cmd = [str(compiler), "build", "--profile=freestanding", "-o", str(out)]
        if no_opt:
            cmd.append("--no-opt")
        cmd.append(str(src))
        res = subprocess.run(
            cmd,
            cwd=work,
            env=compiler_env(verify_mir=True),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if res.returncode != 0:
            raise AssertionError(
                f"[08_freestanding_profile {mode}] build failed rc={res.returncode}:\n"
                f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
            )
        print(f"PASS 08_freestanding_profile ({mode})", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=default_xu_path(), help="Path to xu compiler")
    args = parser.parse_args()

    compiler = args.compiler.resolve()
    if not compiler.is_file():
        print(f"ERROR: xu compiler not found: {compiler}", file=sys.stderr)
        return 2

    all_suites = list(SUITES)
    all_suites.insert(
        7,
        SuiteCase(
            name="08_systems_unsafe_ffi",
            code=sys_ffi_source(),
            expected_stdout="sys-ffi-ok:123:match\n",
        ),
    )

    tmpdir = Path(tempfile.mkdtemp(prefix="xu_conformance_v1_"))
    try:
        for case in all_suites:
            for no_opt in (False, True):
                run_suite(compiler, tmpdir, case, no_opt=no_opt)
        run_freestanding_profile(compiler, tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("ALL V1 CONFORMANCE SUITES PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
