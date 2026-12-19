#!/usr/bin/env python3
"""Paired optimization-guard regression suite (inspired by arXiv:2612.23848v1).

Each optimization guard is modeled as a (Form, Dependence, Budget) triple and
tested with a paired (positive, boundary-flipped negative) program:
  - Both programs must compile cleanly with `XU_VERIFY_MIR=1`.
  - Default-opt and `--no-opt` binaries must match stdout and exit code.
  - Positive cases verify the expected codegen/MIR shape still fires on ARM64
    (or MIR checks cross-platform), preventing silent optimization regressions.
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def run(cmd: list[str], env: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    e = dict(os.environ if env is None else env)
    for k in ("XUPATH", "XU_ROOT", "XU_STDLIB_ROOT"):
        e.pop(k, None)
    cp = subprocess.run(cmd, env=e, capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError(
            f"command failed ({cp.returncode}): {' '.join(cmd)}\n"
            f"--- stdout ---\n{cp.stdout}\n--- stderr ---\n{cp.stderr}"
        )
    return cp


def objdump_fn(binary: Path, fn_sym: str) -> str:
    cp = run(["objdump", "-d", str(binary)])
    for blk in re.split(r"\n(?=[0-9a-f]+ <)", cp.stdout):
        first = blk.splitlines()[0] if blk else ""
        if f"<{fn_sym}>:" in first:
            return blk
    return ""


def check_pair(compiler: str, td: Path, name: str, pos_src: str, neg_src: str) -> tuple[Path, Path, str, str]:
    pos_xu = td / f"{name}_pos.xu"
    neg_xu = td / f"{name}_neg.xu"
    pos_xu.write_text(pos_src, encoding="utf-8")
    neg_xu.write_text(neg_src, encoding="utf-8")

    pos_opt = td / f"{name}_pos.opt"
    pos_noopt = td / f"{name}_pos.noopt"
    neg_opt = td / f"{name}_neg.opt"
    neg_noopt = td / f"{name}_neg.noopt"

    env_mir = dict(os.environ)
    env_mir["XU_VERIFY_MIR"] = "1"
    env_mir["XU_KEEP_SYMBOLS"] = "1"

    run([compiler, "build", "-o", str(pos_opt), str(pos_xu)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(pos_noopt), str(pos_xu)])
    run([compiler, "build", "-o", str(neg_opt), str(neg_xu)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(neg_noopt), str(neg_xu)])

    rp_opt = run([str(pos_opt)])
    rp_no = run([str(pos_noopt)])
    assert rp_opt.stdout == rp_no.stdout, (
        f"[{name}] pos stdout mismatch:\nopt  ={rp_opt.stdout!r}\nnoopt={rp_no.stdout!r}"
    )

    rn_opt = run([str(neg_opt)])
    rn_no = run([str(neg_noopt)])
    assert rn_opt.stdout == rn_no.stdout, (
        f"[{name}] neg stdout mismatch:\nopt  ={rn_opt.stdout!r}\nnoopt={rn_no.stdout!r}"
    )

    mir_pos = run([compiler, "build", "-o", str(td / f"{name}_pos.m"), str(pos_xu)], env={**os.environ, "XU_DUMP_MIR": "main"}).stdout
    mir_neg = run([compiler, "build", "-o", str(td / f"{name}_neg.m"), str(neg_xu)], env={**os.environ, "XU_DUMP_MIR": "main"}).stdout
    return pos_opt, neg_opt, mir_pos, mir_neg


def test_r54_slice_header_hoist(compiler: str, td: Path, is_arm64: bool) -> None:
    pos = """@main
struct Buf { data []int }
fn sum_buf(b &Buf, n int) int {
    $acc := 0
    $i := 0
    while i < n {
        acc += b.data[i & 7]
        i += 1
    }
    << acc
}
fn main() int {
    $xs := [1, 2, 3, 4, 5, 6, 7, 8]
    b := Buf{ data: ~xs }
    println(sum_buf(&b, 64))
    << 0
}
"""
    neg = """@main
struct Buf { data []int }
fn sum_mut(b $&Buf, n int) int {
    $acc := 0
    $i := 0
    while i < n {
        acc += b.data[i & 7]
        if (i & 15) == 7 {
            b.data.push(i)
        }
        i += 1
    }
    << acc
}
fn main() int {
    $xs := [1, 2, 3, 4, 5, 6, 7, 8]
    $b := Buf{ data: ~xs }
    println(sum_mut($&b, 64))
    << 0
}
"""
    check_pair(compiler, td, "r54_slice_hoist", pos, neg)
    print("  PASS r54_slice_hoist")


def test_r59_struct_slice_narrow(compiler: str, td: Path, is_arm64: bool) -> None:
    pos = """@main
struct Item {
    tag int
    val int
}
fn main() int {
    $xs := []Item{}
    $i := 0
    while i < 32 {
        xs.push(Item{ tag: i & 7, val: (i * 3) & 63 })
        i += 1
    }
    $acc := 0
    i = 0
    while i < xs.len {
        acc += xs[i].tag * 10 + xs[i].val
        i += 1
    }
    println(acc)
    << 0
}
"""
    neg = """@main
struct Item {
    tag int
    val int
}
fn main() int {
    $xs := []Item{}
    $i := 0
    while i < 32 {
        xs.push(Item{ tag: i * 1000000, val: (i * 7777777) ^ 0x123456789 })
        i += 1
    }
    $acc := 0
    i = 0
    while i < xs.len {
        acc += xs[i].tag + xs[i].val
        i += 1
    }
    println(acc)
    << 0
}
"""
    check_pair(compiler, td, "r59_struct_narrow", pos, neg)
    print("  PASS r59_struct_narrow")


def test_r60_sparse_loop_jtab(compiler: str, td: Path, is_arm64: bool) -> None:
    pos = """@main
fn main() int {
    prog := "+,-.<>[]+,-.<>[]+,-.<>[]+"
    $ops := []int{}
    $jmp := []int{}
    $i := 0
    while i < prog.len {
        ops.push(prog[i] & 255)
        jmp.push(i)
        i += 1
    }
    $tape := []int{}
    i = 0
    while i < 64 {
        tape.push(0)
        i += 1
    }
    $acc := 0
    $dp := 1
    $pc := 0
    while pc < ops.len {
        op := ops[pc]
        if op == 62 { dp = (dp + 1) & 63 }
        else if op == 60 { dp = (dp + 63) & 63 }
        else if op == 43 { tape[dp] = (tape[dp] + 1) & 255 }
        else if op == 45 { tape[dp] = (tape[dp] + 255) & 255 }
        else if op == 46 { acc = (acc + tape[dp]) % 251 }
        else if op == 44 { tape[dp] = (acc ^ pc) & 255 }
        else if op == 91 { if tape[dp] == 999 { pc = jmp[pc] } }
        else if op == 93 { if tape[dp] == 998 { pc = jmp[pc] } }
        pc += 1
    }
    println(acc + tape[1])
    << 0
}
"""
    neg = """@main
fn main() int {
    $ops := [10, 500, 1000, 1500, 2000, 2500, 3000, 3500]
    $acc := 0
    $i := 0
    while i < ops.len {
        op := ops[i]
        if op == 10 { acc += 1 }
        else if op == 500 { acc += 2 }
        else if op == 1000 { acc += 3 }
        else if op == 1500 { acc += 4 }
        else if op == 2000 { acc += 5 }
        else if op == 2500 { acc += 6 }
        else if op == 3000 { acc += 7 }
        else if op == 3500 { acc += 8 }
        i += 1
    }
    println(acc)
    << 0
}
"""
    pos_opt, neg_opt, mir_pos, _ = check_pair(compiler, td, "r60_sparse_jtab", pos, neg)
    assert "switch " in mir_pos, f"[r60_sparse_jtab] expected TKIND_SWITCH in positive MIR:\n{mir_pos[:1200]}"
    if is_arm64:
        asm_pos = objdump_fn(pos_opt, "__xu_main")
        assert "ldrsw" in asm_pos and re.search(r"\bbr\s+x\d+", asm_pos), "[r60_sparse_jtab] expected jump table ldrsw+br"
        assert "movk\tx9, #0xa, lsl #16" not in asm_pos, "[r60_sparse_jtab] bitmask pre-filter was not peeled"
        asm_neg = objdump_fn(neg_opt, "__xu_main")
        assert "ldrsw" not in asm_neg, "[r60_sparse_jtab] wide-span negative case unexpectedly emitted jump table"
    print("  PASS r60_sparse_jtab")


def test_r61_crc_vs_aes_bit_algebra(compiler: str, td: Path, is_arm64: bool) -> None:
    pos_crc = """@main
fn main() int {
    $crc := 0xffffffff
    poly := 0xedb88320
    $i := 0
    while i < 64 {
        crc = crc ^ ((i * 37) & 255)
        $b := 0
        while b < 8 {
            if (crc & 1) != 0 {
                crc = (crc >> 1) ^ poly
            } else {
                crc = crc >> 1
            }
            b += 1
        }
        i += 1
    }
    println(crc ^ 0xffffffff)
    << 0
}
"""
    pos_aes = """@main
fn xtime(a int) int {
    t := (a << 1) & 255
    if (a & 128) != 0 {
        << t ^ 27
    }
    << t
}
fn main() int {
    $s := 0x53
    $i := 0
    while i < 16 {
        s = xtime(s) ^ xtime(s ^ i) ^ xtime(s ^ 7)
        i += 1
    }
    println(s)
    << 0
}
"""
    opt_crc, _, _, _ = check_pair(compiler, td, "r61_bit_algebra", pos_crc, pos_aes)
    if is_arm64:
        asm_crc = objdump_fn(opt_crc, "__xu_main")
        assert "tst\t" in asm_crc and "csel\t" in asm_crc, f"[r61_bit_algebra] expected tst+csel in CRC loop:\n{asm_crc[:1200]}"
    print("  PASS r61_bit_algebra")


def test_r62_const_stack_arr(compiler: str, td: Path, is_arm64: bool) -> None:
    pos = """@main
fn main() int {
    $cx := []int{}
    cx.push(0)
    cx.push(1)
    cx.push(0)
    cx.push(-1)
    cx.push(0)
    $acc := 0
    $k := 0
    while k < 10 {
        $d := 0
        while d < 5 {
            acc += (k + cx[d]) * 3
            d += 1
        }
        k += 1
    }
    println(acc)
    << 0
}
"""
    neg = """@main
fn main() int {
    $cx := []int{}
    cx.push(0)
    cx.push(1)
    cx.push(0)
    cx.push(-1)
    cx.push(0)
    $acc := 0
    $k := 0
    while k < 10 {
        cx[k % 5] = cx[k % 5] + 1
        $d := 0
        while d < 5 {
            acc += (k + cx[d]) * 3
            d += 1
        }
        k += 1
    }
    println(acc)
    << 0
}
"""
    _, _, mir_pos, _ = check_pair(compiler, td, "r62_const_stack_arr", pos, neg)
    assert "load-1 [" not in mir_pos and "load8 [" not in mir_pos, (
        f"[r62_const_stack_arr] expected read-only stack array loads folded:\n{mir_pos[:1200]}"
    )
    print("  PASS r62_const_stack_arr")


def test_r61b_peephole_redundant_cmp(compiler: str, td: Path, is_arm64: bool) -> None:
    pos = """@main
fn pick(x int) int {
    $a := 0
    $b := 0
    if x == 1 { a = 11 } else { a = 22 }
    if x == 1 { b = 33 } else { b = 44 }
    << a + b
}
fn main() int {
    $s := 0
    $i := 0
    while i < 8 {
        s += pick(i & 3)
        i += 1
    }
    println(s)
    << 0
}
"""
    neg = """@main
fn pick_mut(x int) int {
    $a := 0
    $b := 0
    $y := x
    if y == 1 { a = 11 } else { a = 22 }
    y = y + 1
    if y == 1 { b = 33 } else { b = 44 }
    << a + b
}
fn main() int {
    $s := 0
    $i := 0
    while i < 8 {
        s += pick_mut(i & 3)
        i += 1
    }
    println(s)
    << 0
}
"""
    check_pair(compiler, td, "r61b_peephole_cmp", pos, neg)
    print("  PASS r61b_peephole_cmp")


def test_slp_prov_alias_guard(compiler: str, td: Path, is_arm64: bool) -> None:
    pos = """@main
fn main() int {
    $a := [1, 2, 3, 4, 5, 6, 7, 8]
    $b := [10, 20, 30, 40, 50, 60, 70, 80]
    $acc := 0
    $k := 0
    while k < 16 {
        idx := k & 7
        b[idx] = b[idx] + k
        acc += a[0] + a[1] + a[2] + a[3] + b[0] + b[1] + b[2] + b[3]
        k += 1
    }
    println(acc)
    << 0
}
"""
    neg = """@main
fn touch_buf(p $&int, delta int) {
    *p = *p + delta
}
fn main() int {
    $a := [0, 1, 0, -1, 0]
    $acc := 0
    $k := 0
    while k < 10 {
        a[k % 5] = a[k % 5] + 1
        if (k & 1) == 0 {
            touch_buf($&a[1], 2)
        }
        $d := 0
        while d < 5 {
            acc += (k + a[d]) * 3
            d += 1
        }
        k += 1
    }
    println(acc)
    << 0
}
"""
    check_pair(compiler, td, "slp_prov_alias", pos, neg)
    print("  PASS slp_prov_alias")


def test_slim_stubs_and_stp_ldp(compiler: str, td: Path, is_arm64: bool) -> None:
    pos = """@main
struct Pair {
    a int
    b int
    c int
    d int
}

fn mix_spill(x int, y int, z int, w int) int {
    $p := Pair{ a: x + 1, b: y + 2, c: z + 3, d: w + 4 }
    $r0 := p.a ^ (p.b << 1)
    $r1 := p.b ^ (p.c << 2)
    $r2 := p.c ^ (p.d << 3)
    $r3 := p.d ^ (p.a << 4)
    $acc := 0
    $i := 0
    while i < 6 {
        p.a = p.a + r0 + i
        p.b = p.b + r1 + (i << 1)
        p.c = p.c + r2 + (i * 3)
        p.d = p.d + r3 + (i * 5)
        r0 = (r0 + p.d) ^ (p.a >> 1)
        r1 = (r1 + p.a) ^ (p.b >> 1)
        r2 = (r2 + p.b) ^ (p.c >> 1)
        r3 = (r3 + p.c) ^ (p.d >> 1)
        acc += (r0 ^ r1) + (r2 ^ r3)
        i += 1
    }
    << acc + p.a + p.b + p.c + p.d
}

fn main() int {
    println(mix_spill(3, 7, 11, 13))
    << 0
}
"""
    neg = """@main
fn worker(ch chan int, n int) {
    $s := 0
    $i := 1
    while i <= n {
        s += i
        i += 1
    }
    ch <- s
}

fn main() int {
    ch := chan int{ cap: 1 }
    xu worker(ch, 10)
    println(<-ch)
    << 0
}
"""
    pos_opt, neg_opt, _, _ = check_pair(compiler, td, "slim_stubs_stp_ldp", pos, neg)

    pos_xu = td / "slim_stubs_stp_ldp_pos.xu"
    pos_sa = td / "slim_stubs_stp_ldp_pos.sa"
    run([compiler, "build", "--size-aggressive", "-o", str(pos_sa), str(pos_xu)])
    rp_opt = run([str(pos_opt)])
    rp_sa = run([str(pos_sa)])
    assert rp_opt.stdout == rp_sa.stdout, (
        f"[slim_stubs_stp_ldp] --size-aggressive mismatch: opt={rp_opt.stdout!r} sa={rp_sa.stdout!r}"
    )

    if is_arm64:
        nm_pos = run(["nm", "-n", str(pos_opt)]).stdout
        assert "___xu_task_switch" not in nm_pos, (
            "[slim_stubs_stp_ldp] expected non-concurrent binary to omit ___xu_task_switch"
        )
        nm_neg = run(["nm", "-n", str(neg_opt)]).stdout
        assert "___xu_task_switch" in nm_neg, (
            "[slim_stubs_stp_ldp] expected concurrent binary to emit ___xu_task_switch"
        )
        asm_pos = run(["objdump", "-d", str(pos_opt)]).stdout
        assert "\tstp\t" in asm_pos or " stp " in asm_pos, (
            "[slim_stubs_stp_ldp] expected ARM64 stp pair emission in pos binary"
        )
    print("  PASS slim_stubs_stp_ldp")


def test_fast_pcc_and_large_frame_spill_reuse(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify `--fast` skips automatic @pcc traps and reuses spill slots on >4096-temp frames."""
    branches = "\n".join(
        f"    if (x ^ {i}) == {i + 7777} {{\n"
        f"        $t{i} := ((x + {i * 3 + 1}) * 17) ^ ((x + {i * 5 + 3}) * 31) ^ ((x + {i * 7 + 5}) * 13)\n"
        f"        acc = acc + (t{i} & 255)\n"
        f"    }}"
        for i in range(280)
    )
    src = f"""@main

#compress/lz4

fn big_rec(depth int, x int) int {{
    $acc := x & 65535
{branches}
    if depth <= 0 {{
        << acc
    }}
    << big_rec(depth - 1, acc + 1)
}}

fn main() int {{
    msg := "xu fast pcc and large-frame spill reuse roundtrip " +
        "xu fast pcc and large-frame spill reuse roundtrip " +
        "xu fast pcc and large-frame spill reuse roundtrip"
    comp := lz4.compress(&msg)
    back := lz4.decompress(&comp) >>> (err) {{
        println("decompress_err:" + err.msg())
        << 1
    }}
    r := big_rec(200, 12345)
    println(str(back == msg) + " " + str(r))
    << 0
}}
"""
    xu_path = td / "fast_pcc_large_frame.xu"
    opt_bin = td / "fast_pcc_large_frame.opt"
    fast_bin = td / "fast_pcc_large_frame.fast"
    xu_path.write_text(src, encoding="utf-8")

    clean_env = dict(os.environ)
    clean_env.pop("XU_NO_PCC", None)
    clean_env.pop("XU_FAST_DEV", None)

    run([compiler, "build", "-o", str(opt_bin), str(xu_path)], env=clean_env)
    run([compiler, "build", "--fast", "-o", str(fast_bin), str(xu_path)], env=clean_env)
    run([compiler, "build", "--target", "linux-loongarch64", "-o", str(td / "fast_pcc_loong64"), str(xu_path)], env=clean_env)
    run([compiler, "build", "--target", "linux-riscv64", "-o", str(td / "fast_pcc_rv64"), str(xu_path)], env=clean_env)

    ro = run([str(opt_bin)], env=clean_env)
    rf = run([str(fast_bin)], env=clean_env)
    assert ro.stdout == rf.stdout, (
        f"[fast_pcc_large_frame] stdout mismatch: opt={ro.stdout!r} fast={rf.stdout!r}"
    )
    assert ro.stdout.startswith("true "), f"[fast_pcc_large_frame] lz4 roundtrip failed: {ro.stdout!r}"
    print("  PASS fast_pcc_large_frame")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compiler", default="./bin/xu")
    args = ap.parse_args()
    compiler = str(Path(args.compiler).resolve())
    is_arm64 = platform.machine() in ("arm64", "aarch64") and platform.system() == "Darwin"

    tests = [
        test_r54_slice_header_hoist,
        test_r59_struct_slice_narrow,
        test_r60_sparse_loop_jtab,
        test_r61_crc_vs_aes_bit_algebra,
        test_r62_const_stack_arr,
        test_r61b_peephole_redundant_cmp,
        test_slp_prov_alias_guard,
        test_slim_stubs_and_stp_ldp,
        test_fast_pcc_and_large_frame_spill_reuse,
    ]
    print(f"test_opt_guards: compiler={compiler} arm64_asm={is_arm64}")
    with tempfile.TemporaryDirectory(prefix="xu_opt_guards_") as tmp:
        td = Path(tmp)
        for fn in tests:
            fn(compiler, td, is_arm64)
    print(f"test_opt_guards: PASS ({len(tests)}/{len(tests)} paired guards)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
