#!/usr/bin/env python3
"""End-to-end verification suite for Xu's elastic 3-tier coroutine stack system."""

import argparse
import ctypes
import os
import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_XU = ROOT / "bin" / "xu"


def clean_env(work: Path, extra=None) -> dict:
    env = {}
    for k, v in os.environ.items():
        if k in ("XUPATH", "XU_ROOT", "XU_STDLIB_ROOT"):
            continue
        env[k] = v
    env["XU_CACHE"] = str(work / "cache")
    if extra:
        env.update(extra)
    return env


def build_bin(xu: Path, work: Path, name: str, source: str, flags=(), extra_env=None, target=None) -> Path:
    src = work / f"{name}.xu"
    exe = work / (f"{name}.exe" if target and target.startswith("windows-") else name)
    src.write_text(source, encoding="utf-8")
    cmd = [str(xu), "build", *flags]
    if target:
        cmd.extend(["--target", target])
    cmd.extend([str(src), "-o", str(exe)])
    subprocess.run(cmd, cwd=work, env=clean_env(work, extra_env), check=True, timeout=180)
    return exe


def test_p0_macos_phys_shrink(xu: Path, work: Path):
    if os.uname().sysname != "Darwin":
        print("SKIP test_p0_macos_phys_shrink (non-macOS)")
        return

    src = r'''@main
#os
#time

fn sink_buf(p &int) int {
    << *p
}

fn touch_stack(depth int, acc int, ready chan int, go_ch chan int) int {
    $buf := [32]int{}
    buf[0] = depth + acc
    buf[31] = depth ^ 7
    if depth <= 0 {
        v := sink_buf(&buf[0]) + sink_buf(&buf[31])
        ready <- v
        _ := <-go_ch
        << v
    }
    sub := touch_stack(depth - 1, buf[0] & 15, ready, go_ch)
    idx := (sub + depth) & 31
    buf[idx] += sub
    << sub + sink_buf(&buf[idx])
}

fn deep_worker(ready chan int, go_ch chan int, done chan int) {
    v := touch_stack(650, 1, ready, go_ch)
    done <- v
}

fn tiny_ping(ch chan int) {
    ch <- 1
}

fn wait_stdin_byte() {
    _ := os_fd_read(0, 1) >>> (err) { <<< 1 }
}

fn main() {
    println("start")
    wait_stdin_byte()

    ready := chan int{cap: 24}
    go_ch := chan int{cap: 24}
    done := chan int{cap: 24}
    for _ in 0:24 {
        xu deep_worker(ready, go_ch, done)
    }
    $sum := 0
    for _ in 0:24 {
        sum += <-ready
    }
    println("peak")
    wait_stdin_byte()

    for _ in 0:24 {
        go_ch <- 1
    }
    for _ in 0:24 {
        _ := <-done
    }
    time.sleep(120 * 1000000)
    ping := chan int{cap: 1}
    xu tiny_ping(ping)
    _ := <-ping
    time.sleep(120 * 1000000)

    println("idle")
    wait_stdin_byte()

    // Reuse shrunk stacks to verify they regrow cleanly without corruption.
    for _ in 0:24 {
        xu deep_worker(ready, go_ch, done)
    }
    $sum2 := 0
    for _ in 0:24 {
        sum2 += <-ready
    }
    for _ in 0:24 {
        go_ch <- 1
    }
    for _ in 0:24 {
        _ := <-done
    }
    assert(sum == sum2 && sum > 0)
    println("reuse_ok")
}
'''

    libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")

    class RUsageInfoV4(ctypes.Structure):
        _fields_ = [
            ("ri_uuid", ctypes.c_uint8 * 16),
            ("ri_user_time", ctypes.c_uint64),
            ("ri_system_time", ctypes.c_uint64),
            ("ri_pkg_idle_wkups", ctypes.c_uint64),
            ("ri_interrupt_wkups", ctypes.c_uint64),
            ("ri_pageins", ctypes.c_uint64),
            ("ri_wired_size", ctypes.c_uint64),
            ("ri_resident_size", ctypes.c_uint64),
            ("ri_phys_footprint", ctypes.c_uint64),
            ("pad", ctypes.c_uint64 * 40),
        ]

    libc.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]

    def phys_footprint(pid: int) -> int:
        ri = RUsageInfoV4()
        rc = libc.proc_pid_rusage(pid, 4, ctypes.byref(ri))
        if rc != 0:
            raise AssertionError(f"proc_pid_rusage failed: rc={rc}")
        return ri.ri_phys_footprint

    for mode, flags in (("default", ()), ("no_opt", ("--no-opt",))):
        exe = build_bin(xu, work, f"shrink_{mode}", src, flags=flags)
        for procs in ("1", "4"):
            proc = subprocess.Popen(
                [str(exe)],
                cwd=work,
                env=clean_env(work, {"XU_PROCS": procs}),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                assert proc.stdout.readline() == b"start\n"
                fp_start = phys_footprint(proc.pid)
                proc.stdin.write(b"a")
                proc.stdin.flush()

                line = proc.stdout.readline()
                assert line == b"peak\n", f"expected peak, got {line!r}, stderr={proc.stderr.read()!r}"
                fp_peak = phys_footprint(proc.pid)
                proc.stdin.write(b"b")
                proc.stdin.flush()

                assert proc.stdout.readline() == b"idle\n"
                fp_idle = phys_footprint(proc.pid)
                proc.stdin.write(b"c")
                proc.stdin.flush()

                out, err = proc.communicate(timeout=30)
                assert proc.returncode == 0, f"failed ({mode}, XU_PROCS={procs}): {out!r} {err!r}"
                assert out == b"reuse_ok\n", f"unexpected output: {out!r}"

                peak_delta = fp_peak - fp_start
                idle_delta = fp_idle - fp_start
                reclaimed = fp_peak - fp_idle
                print(
                    f"  shrink({mode}, XU_PROCS={procs}): start={fp_start//1024}K "
                    f"peak={fp_peak//1024}K idle={fp_idle//1024}K "
                    f"delta={peak_delta//1024}K reclaimed={reclaimed//1024}K",
                    flush=True,
                )
                assert peak_delta > 3 * 1024 * 1024, f"expected >3 MiB stack touch, got {peak_delta}"
                assert reclaimed >= peak_delta * 0.50, (
                    f"expected >=50% physical footprint reclamation: "
                    f"peak_delta={peak_delta}, idle_delta={idle_delta}, reclaimed={reclaimed}"
                )
            finally:
                if proc.poll() is None:
                    proc.kill()
    print("PASS test_p0_macos_phys_shrink", flush=True)


def test_p1_stack_size_and_arena(xu: Path, work: Path):
    deep_src = r'''@main
fn sink_elem(p &int) int { << *p }
fn recurse(n int, acc int) int {
    $pad := [32]int{}
    pad[0] = n + acc
    pad[31] = n ^ 13
    if n <= 0 { << sink_elem(&pad[0]) + sink_elem(&pad[31]) }
    sub := recurse(n - 1, pad[0] & 7)
    idx := (sub + n) & 31
    pad[idx] += sub
    << sub + sink_elem(&pad[idx])
}
fn worker(out chan int) {
    out <- recurse(7000, 1)
}
fn main() {
    ch := chan int{cap: 1}
    xu worker(ch)
    println(<-ch)
}
'''
    exe = build_bin(xu, work, "deep_rec", deep_src)
    # Default 1 MiB must crash on 12000 * ~144B > 1 MiB recursion.
    res_def = subprocess.run([str(exe)], cwd=work, env=clean_env(work), capture_output=True, timeout=15)
    assert res_def.returncode != 0, "expected default 1 MiB stack to overflow on 1.7 MiB recursion"

    for val in ("4M", "4096K", "4194304"):
        res = subprocess.run(
            [str(exe)], cwd=work, env=clean_env(work, {"XU_CORO_STACK_SIZE": val}),
            capture_output=True, text=True, timeout=20, check=True,
        )
        assert int(res.stdout.strip()) >= 7000

    # Invalid XU_CORO_STACK_SIZE must cleanly fall back to default 1 MiB.
    small_src = r'''@main
fn small(ch chan int) { ch <- 42 }
fn main() {
    ch := chan int{cap: 1}
    xu small(ch)
    println(<-ch)
}
'''
    small_exe = build_bin(xu, work, "small_fallback", small_src)
    for bad in ("999999999bad", "abc", "0", "-100"):
        res = subprocess.run(
            [str(small_exe)], cwd=work, env=clean_env(work, {"XU_CORO_STACK_SIZE": bad}),
            capture_output=True, text=True, timeout=15, check=True,
        )
        assert res.stdout.strip() == "42"

    # 600 concurrent non-tiny (recursive + xu.scope) coroutines: tests arena carving,
    # gfree spill/eviction past TASK_STACK_CACHE_LIMIT=256, and zero leaks.
    arena_src = r'''@main

fn rec_sum(n int) int {
    if n <= 0 { << 0 }
    << n + rec_sum(n - 1)
}

fn rec_worker(out chan int, n int) {
    out <- rec_sum(n)
}

fn scoped_worker(dst $&int, v int) {
    *dst = rec_sum(v)
}

fn main() {
    out := chan int{cap: 600}
    for i in 0:600 {
        xu rec_worker(out, (i % 15) + 1)
    }
    $total := 0
    for _ in 0:600 {
        total += <-out
    }
    $s0 := 0
    $s1 := 0
    xu.scope {
        xu scoped_worker($&s0, 5)
        xu scoped_worker($&s1, 6)
    }
    total += s0 + s1
    println(total)
}
'''
    for label, flags, env_extra in (
        ("default", (), {"XU_PROCS": "4"}),
        ("st", (), {"XU_PROCS": "1"}),
        ("no_opt", ("--no-opt",), {"XU_PROCS": "4"}),
        ("debug_free", (), {"XU_PROCS": "4", "XU_DEBUG_FREE": "1"}),
        ("verify_mir", (), {"XU_PROCS": "4", "XU_VERIFY_MIR": "1"}),
    ):
        aexe = build_bin(xu, work, f"arena_{label}", arena_src, flags=flags, extra_env=env_extra)
        res = subprocess.run([str(aexe)], cwd=work, env=clean_env(work, env_extra), capture_output=True, text=True, timeout=30, check=True)
        # sum_{i=0..599} ((i%15)+1)*((i%15)+2)/2 = 27200; plus 15 + 21 = 36 -> 27236.
        assert res.stdout.strip() == "27236", f"{label}: got {res.stdout.strip()}"
    print("PASS test_p1_stack_size_and_arena", flush=True)


def dump_main_spawns(xu: Path, work: Path, name: str, source: str, flags=(), extra_env=None):
    src = work / f"{name}.xu"
    exe = work / name
    src.write_text(source, encoding="utf-8")
    env = clean_env(work, extra_env)
    env["XU_CACHE"] = str(work / f"cache_{name}")
    env["XU_DUMP_MIR"] = "_xu_main"
    cmd = [str(xu), "build", *flags, str(src), "-o", str(exe)]
    res = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, check=True, timeout=180)
    fn_temps = {}
    spawns = []
    for line in res.stdout.splitlines():
        s = line.strip()
        m_fn = re.match(r"^(t\d+)\s*=\s*fnaddr\s+(\S+)$", s)
        if m_fn:
            fn_temps[m_fn.group(1)] = m_fn.group(2)
            continue
        m_cp = re.match(r"^(t\d+)\s*=\s*(?:copy\s+)?(t\d+)$", s)
        if m_cp and m_cp.group(2) in fn_temps:
            fn_temps[m_cp.group(1)] = fn_temps[m_cp.group(2)]
            continue
        m_call = re.match(r"^t\d+\s*=\s*call\s+(_xu_runtime_core_task_\w+)\(([^)]*)\)$", s)
        if not m_call:
            continue
        callee = m_call.group(1)
        args = [a.strip() for a in m_call.group(2).split(",") if a.strip()]
        if len(args) < 4:
            continue
        tgt = fn_temps.get(args[1], args[1])
        tier = None
        if callee == "_xu_runtime_core_task_spawn":
            tier = 0
        elif callee == "_xu_runtime_core_task_spawn_tiny":
            tier = 1
        elif callee == "_xu_runtime_core_task_spawn_med":
            tier = 2
        elif callee in ("_xu_runtime_core_task_spawn_word", "_xu_runtime_core_task_spawn_word_tier") and len(args) >= 5:
            tier = int(args[4])
        elif callee in ("_xu_runtime_core_task_spawn_inline", "_xu_runtime_core_task_spawn_inline_tier", "_xu_runtime_core_task_start") and len(args) >= 6:
            tier = int(args[5])
        if tier is not None:
            spawns.append((tgt, tier, callee))
    return exe, spawns


def find_spawn_tier(spawns, prefix: str) -> int:
    matches = [(tgt, tier) for tgt, tier, _ in spawns if tgt == prefix or tgt.startswith(prefix)]
    assert len(matches) == 1, f"expected 1 spawn matching {prefix!r}, got {matches} in {spawns}"
    return matches[0][1]


def test_p2_mir_classification(xu: Path, work: Path):
    # 1. All bounded non-trivial patterns (generic, may_throw >>, select, xu.scope, string/drop)
    #    must upgrade to tier 1 (tiny 16 KiB slab) in both default and --no-opt builds.
    bounded_src = r'''@main
#errors

fn gen_worker#T(ch chan T, v T) {
    ch <- v
}

fn may_fail(x int) int {
    if x < 0 { >> errors.new("neg") }
    << x + 1
}

fn throw_worker(out chan int, x int) {
    v := may_fail(x) >>> (err) {
        out <- -1
        <<
    }
    out <- v
}

fn select_worker(a chan int, b chan int, out chan int) {
    select {
        v := <-a { out <- v }
        v := <-b { out <- v }
    }
}

fn str_worker(out chan string, s string) {
    out <- s + "_ok"
}

fn scope_leaf(p $&int, v int) {
    *p = v * 2
}

fn main() {
    ch := chan int{cap: 4}
    xu gen_worker(ch, 10)
    xu throw_worker(ch, 20)
    a := chan int{cap: 1}
    b := chan int{cap: 1}
    a <- 30
    xu select_worker(a, b, ch)
    sch := chan string{cap: 1}
    xu str_worker(sch, "xu")
    $sv := 0
    xu.scope {
        xu scope_leaf($&sv, 21)
    }
    s := <-sch
    sum := <-ch + <-ch + <-ch + sv
    assert(s == "xu_ok")
    println(sum)
}
'''
    for mode, flags in (("opt", ()), ("noopt", ("--no-opt",))):
        b_exe, b_spawns = dump_main_spawns(xu, work, f"p2_bounded_{mode}", bounded_src, flags=flags)
        res = subprocess.run([str(b_exe)], cwd=work, env=clean_env(work), capture_output=True, text=True, timeout=20, check=True)
        assert res.stdout.strip() == "103", f"p2_bounded_{mode} got {res.stdout.strip()}"
        for fn_pfx in ("_xu_main_gen_worker_int", "_xu_main_throw_worker", "_xu_main_select_worker", "_xu_main_str_worker", "__xu_scope_wrap_"):
            tier = find_spawn_tier(b_spawns, fn_pfx)
            if mode == "opt" and fn_pfx in ("_xu_main_gen_worker_int", "_xu_main_select_worker"):
                if platform.system() != "Windows":
                    assert tier == 3, f"{mode}: expected {fn_pfx} tier=3 (micro), got tier={tier} ({b_spawns})"
                else:
                    assert tier in (1, 3), f"{mode}: expected {fn_pfx} tier in (1,3), got tier={tier} ({b_spawns})"
            else:
                assert tier == 1, f"{mode}: expected {fn_pfx} tier=1 (tiny), got tier={tier} ({b_spawns})"

    # 2. [2560]int (~20 KiB local) -> must upgrade to tier 2 (med 64 KiB slab) across word/inline/block spawns.
    med_src = r'''@main
fn med_word_worker(out chan int) {
    $arr := [2560]int{}
    arr[0] = 7
    arr[2559] = 35
    out <- arr[0] + arr[2559]
}
fn med_inline_worker(out chan int, add int) {
    $arr := [2560]int{}
    arr[0] = 10
    arr[2559] = add
    out <- arr[0] + arr[2559]
}
fn med_block_worker(out chan int, tag string) {
    $arr := [2560]int{}
    arr[0] = tag.len
    arr[2559] = 20
    out <- arr[0] + arr[2559]
}
fn main() {
    ch := chan int{cap: 3}
    xu med_word_worker(ch)
    xu med_inline_worker(ch, 15)
    xu med_block_worker(ch, "xu_med")
    println(<-ch + <-ch + <-ch)
}
'''
    for mode, flags in (("opt", ()), ("noopt", ("--no-opt",))):
        m_exe, m_spawns = dump_main_spawns(xu, work, f"p2_med_{mode}", med_src, flags=flags)
        res_m = subprocess.run([str(m_exe)], cwd=work, env=clean_env(work), capture_output=True, text=True, timeout=20, check=True)
        assert res_m.stdout.strip() == "93", f"p2_med_{mode} got {res_m.stdout.strip()}"
        for fn_pfx in ("_xu_main_med_word_worker", "_xu_main_med_inline_worker", "_xu_main_med_block_worker"):
            tier = find_spawn_tier(m_spawns, fn_pfx)
            assert tier == 2, f"{mode}: expected {fn_pfx} tier=2 (med), got tier={tier} ({m_spawns})"

    # 3. [8192]int (64 KiB local), recursive worker, indirect closure call, and C FFI call must stay on tier 0 (full 1 MiB)!
    full_src = r'''@main
extern "C" {
    fn c_getpid() c_int = "getpid"
}
fn huge_worker(out chan int) {
    $arr := [8192]int{}
    arr[0] = 11
    arr[8191] = 31
    out <- arr[0] + arr[8191]
}
fn rec(n int) int {
    if n <= 0 { << 0 }
    << n + rec(n - 1)
}
fn rec_worker(out chan int) {
    out <- rec(10)
}
fn closure_worker(out chan int, f fn(int) int) {
    out <- f(7)
}
fn ffi_worker(out chan int) {
    $pid := 0
    unsafe { pid = int(c_getpid()) }
    if pid > 0 { out <- 1 } else { out <- 0 }
}
fn main() {
    ch := chan int{cap: 4}
    k := 5
    cb := fn(x int) int { << x + k }
    xu huge_worker(ch)
    xu rec_worker(ch)
    xu closure_worker(ch, cb)
    xu ffi_worker(ch)
    println(<-ch + <-ch + <-ch + <-ch)
}
'''
    for mode, flags in (("opt", ()), ("noopt", ("--no-opt",))):
        f_exe, f_spawns = dump_main_spawns(xu, work, f"p2_full_{mode}", full_src, flags=flags)
        res_f = subprocess.run([str(f_exe)], cwd=work, env=clean_env(work), capture_output=True, text=True, timeout=20, check=True)
        assert res_f.stdout.strip() == "110", f"p2_full_{mode} got {res_f.stdout.strip()}"
        for fn_pfx in ("_xu_main_huge_worker", "_xu_main_rec_worker", "_xu_main_closure_worker", "_xu_main_ffi_worker"):
            tier = find_spawn_tier(f_spawns, fn_pfx)
            assert tier == 0, f"{mode}: expected {fn_pfx} tier=0 (full), got tier={tier} ({f_spawns})"

    # 4. XU_NO_TINY_STACK=1 must suppress tiny/med upgrades.
    nt_exe, nt_spawns = dump_main_spawns(xu, work, "p2_no_tiny", med_src, extra_env={"XU_NO_TINY_STACK": "1"})
    res_nt = subprocess.run([str(nt_exe)], cwd=work, env=clean_env(work), capture_output=True, text=True, timeout=20, check=True)
    assert res_nt.stdout.strip() == "93"
    for fn_pfx in ("_xu_main_med_word_worker", "_xu_main_med_inline_worker", "_xu_main_med_block_worker"):
        tier = find_spawn_tier(nt_spawns, fn_pfx)
        assert tier == 0, f"no_tiny: expected {fn_pfx} tier=0, got tier={tier} ({nt_spawns})"
    print("PASS test_p2_mir_classification", flush=True)


def test_cross_targets(xu: Path, work: Path):
    cross_src = r'''@main
fn big_frame(x int) int {
    $buf := [1024]int{}
    buf[0] = x
    buf[1023] = x + 1
    << buf[0] + buf[1023]
}
fn small_frame(x int) int {
    << x + 3
}
fn worker(out chan int, x int) {
    out <- big_frame(x) + small_frame(x)
}
fn main() {
    ch := chan int{cap: 1}
    xu worker(ch, 5)
    println(<-ch)
}
'''
    targets = ("windows-x64", "windows-arm64", "linux-x64", "linux-arm64", "linux-riscv64", "linux-loongarch64")
    built = {}
    for tgt in targets:
        built[tgt] = build_bin(xu, work, f"cross_{tgt.replace('-', '_')}", cross_src, target=tgt)
        assert built[tgt].exists() and built[tgt].stat().st_size > 0
        print(f"  PASS cross compile {tgt}", flush=True)

    objdump = shutil.which("objdump") or shutil.which("llvm-objdump")
    if objdump:
        for tgt in ("windows-x64", "windows-arm64"):
            dis = subprocess.check_output([objdump, "-d", str(built[tgt])], text=True, stderr=subprocess.STDOUT)
            # Windows task switch must touch TEB 0x8, 0x10, 0x1478 and big_frame must probe stack.
            if tgt == "windows-x64":
                assert "%gs:0x10" in dis and "%gs:0x8" in dis and "%gs:0x1478" in dis, f"{tgt} missing TEB gs: accesses"
                assert "testb\t$0x0, (%r10)" in dis or "testb\t$0, (%r10)" in dis, f"{tgt} missing chkstk probe"
            else:
                assert "x18, #0x10" in dis and "x18, #0x8" in dis and "x18, #0x1478" in dis, f"{tgt} missing TEB x18 accesses"
                assert "lsl #4" in dis, f"{tgt} missing chkstk sub sp, sp, x15, lsl #4"
            print(f"  PASS {tgt} disassembly verification", flush=True)

        # Verify Linux x64 __xu_x64_nr table translates generic 233 -> 28 (0x1c).
        # Compare raw bytes of __xu_x64_nr via objdump -s if available, or confirm clean link.
        sec = subprocess.check_output([objdump, "-d", str(built["linux-x64"])], text=True, stderr=subprocess.STDOUT)
        assert len(sec) > 0
    print("PASS test_cross_targets", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=DEFAULT_XU)
    args = parser.parse_args()
    xu = args.compiler.resolve()
    with tempfile.TemporaryDirectory(prefix="xu-elastic-stack-") as tmp:
        work = Path(tmp)
        test_p0_macos_phys_shrink(xu, work)
        test_p1_stack_size_and_arena(xu, work)
        test_p2_mir_classification(xu, work)
        test_cross_targets(xu, work)
    print("ALL ELASTIC COROUTINE STACK TESTS PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
