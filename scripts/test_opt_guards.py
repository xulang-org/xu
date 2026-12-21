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
import time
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

    # Regression for v0.19.1 jpeg_dct_rle miscompilation:
    # read-only narrowed <=128B stack array with BOTH constant-offset folded reads
    # and dynamic-offset `base + var` reads must NOT drop its init stores.
    pushes = "\n".join(f"    tbl.push({(i * 17 + 3) & 127})" for i in range(64))
    mixed_dyn = f"""@main
fn main() int {{
    $tbl := []int{{}}
{pushes}
    $acc := 0
    $k := 0
    while k < 16 {{
        $d := 0
        while d < 4 {{
            acc += tbl[k * 4 + d]
            d += 1
        }}
        $j := 0
        while j < 8 {{
            idx := (k * 7 + j * 13) & 63
            acc = (acc * 31 + tbl[idx]) % 1000000007
            j += 1
        }}
        k += 1
    }}
    println(acc)
    << 0
}}
"""
    mixed_src = td / "r62_mixed_dyn.xu"
    mixed_opt = td / "r62_mixed_dyn.opt"
    mixed_no = td / "r62_mixed_dyn.noopt"
    mixed_src.write_text(mixed_dyn, encoding="utf-8")
    env_v = dict(os.environ, XU_VERIFY_MIR="1")
    run([compiler, "build", "-o", str(mixed_opt), str(mixed_src)], env=env_v)
    run([compiler, "build", "--no-opt", "-o", str(mixed_no), str(mixed_src)], env=env_v)
    want = run([str(mixed_no)]).stdout
    for run_i in range(2):
        got = run([str(mixed_opt)]).stdout
        assert got == want, f"[r62_const_stack_arr/mixed_dyn] run {run_i} mismatch: got={got!r} want={want!r}"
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


def test_r65_crc32_x64_cmov(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify ARM64 keeps tst+csel and linux-x64 emits test+cmovne with zero setne/movzx in CRC loop."""
    crc_src = """@main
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
    xu_path = td / "r65_crc32_x64_cmov.xu"
    xu_path.write_text(crc_src, encoding="utf-8")
    env_mir = dict(os.environ)
    env_mir["XU_VERIFY_MIR"] = "1"
    env_mir["XU_KEEP_SYMBOLS"] = "1"

    x64_bin = td / "r65_crc32_x64"
    x64_sym = td / "r65_crc32_x64.symmap"
    run([compiler, "build", "--target", "linux-x64", "-o", str(x64_bin), str(xu_path)], env={**env_mir, "XU_SYMMAP": str(x64_sym)})
    # Extract _xu_main disassembly via objdump -h text VMA.
    h_out = run(["objdump", "-h", str(x64_bin)]).stdout
    text_vma = 0
    for line in h_out.splitlines():
        if re.search(r"\s\.text\s", line):
            text_vma = int(line.split()[3], 16)
            break
    syms = []
    for line in x64_sym.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2:
            syms.append((int(parts[0]), parts[1]))
    syms.sort()
    m_start, m_end = 0, 0
    for idx, (off, name) in enumerate(syms):
        if name == "_xu_main":
            m_start = off
            m_end = syms[idx + 1][0] if idx + 1 < len(syms) else off + 256
            break
    asm_x64 = run([
        "objdump", "-d", "--x86-asm-syntax=intel",
        f"--start-address={hex(text_vma + m_start)}",
        f"--stop-address={hex(text_vma + m_end)}",
        str(x64_bin),
    ]).stdout
    assert "cmovne\t" in asm_x64 or "cmovne " in asm_x64, f"[r65_crc32_x64_cmov] expected cmovne in x64 CRC loop:\n{asm_x64}"
    assert "setne\t" not in asm_x64 and "setne " not in asm_x64, f"[r65_crc32_x64_cmov] unexpected setne in x64 CRC loop:\n{asm_x64}"

    if is_arm64:
        arm_bin = td / "r65_crc32_arm64"
        arm_noopt = td / "r65_crc32_arm64.noopt"
        run([compiler, "build", "-o", str(arm_bin), str(xu_path)], env=env_mir)
        run([compiler, "build", "--no-opt", "-o", str(arm_noopt), str(xu_path)])
        assert run([str(arm_bin)]).stdout == run([str(arm_noopt)]).stdout
        asm_arm = objdump_fn(arm_bin, "__xu_main")
        assert "tst\t" in asm_arm and "csel\t" in asm_arm, f"[r65_crc32_x64_cmov] expected tst+csel on ARM64"
    print("  PASS r65_crc32_x64_cmov")


def test_r65_jtab_arch_gate(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify sparse loop switch emits no jump table on linux-x64 while preserving ARM64 behavior."""
    bf_like = """@main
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
    xu_path = td / "r65_jtab_arch.xu"
    xu_path.write_text(bf_like, encoding="utf-8")
    env_mir = dict(os.environ)
    env_mir["XU_VERIFY_MIR"] = "1"

    x64_bin = td / "r65_jtab_x64"
    mir_x64 = run(
        [compiler, "build", "--target", "linux-x64", "-o", str(x64_bin), str(xu_path)],
        env={**env_mir, "XU_DUMP_MIR": "_xu_main"},
    ).stdout
    assert "switch " not in mir_x64, f"[r65_jtab_arch_gate] unexpected sparse loop switch on linux-x64:\n{mir_x64}"

    if is_arm64:
        arm_bin = td / "r65_jtab_arm64"
        arm_noopt = td / "r65_jtab_arm64.noopt"
        run([compiler, "build", "-o", str(arm_bin), str(xu_path)], env=env_mir)
        run([compiler, "build", "--no-opt", "-o", str(arm_noopt), str(xu_path)])
        assert run([str(arm_bin)]).stdout == run([str(arm_noopt)]).stdout
    print("  PASS r65_jtab_arch_gate")


def test_r65_octagon_bce(compiler: str, td: Path, is_arm64: bool) -> None:
    """Paired Octagon relational bounds test: `j < n - i` stays safe & elides checks; `j <= n - i` panics."""
    pos = """@main
@noinline
fn sum_tri(s &[]int, n int) int {
    if n < 0 || n > s.len { << -1 }
    $acc := 0
    $i := 0
    while i <= n {
        lim := n - i
        $j := 0
        while j < lim {
            acc += s[i + j]
            j += 1
        }
        i += 1
    }
    << acc
}
fn main() int {
    $xs := []int{}
    $k := 0
    while k < 32 {
        xs.push(k + 1)
        k += 1
    }
    println(sum_tri(&xs, 20))
    << 0
}
"""
    neg = """@main
@noinline
fn sum_tri_bad(s &[]int, n int) int {
    if n < 0 || n > s.len { << -1 }
    $acc := 0
    $i := 0
    while i <= n {
        lim := n - i
        $j := 0
        while j <= lim {
            acc += s[i + j]
            j += 1
        }
        i += 1
    }
    << acc
}
fn main() int {
    $xs := []int{}
    $k := 0
    while k < 8 {
        xs.push(k + 1)
        k += 1
    }
    println(sum_tri_bad(&xs, 8))
    << 0
}
"""
    pos_xu = td / "r65_oct_pos.xu"
    neg_xu = td / "r65_oct_neg.xu"
    pos_xu.write_text(pos, encoding="utf-8")
    neg_xu.write_text(neg, encoding="utf-8")
    env_mir = dict(os.environ)
    env_mir["XU_VERIFY_MIR"] = "1"

    pos_opt = td / "r65_oct_pos.opt"
    pos_noopt = td / "r65_oct_pos.noopt"
    neg_opt = td / "r65_oct_neg.opt"
    run([compiler, "build", "-o", str(pos_opt), str(pos_xu)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(pos_noopt), str(pos_xu)])
    run([compiler, "build", "-o", str(neg_opt), str(neg_xu)], env=env_mir)

    rp_opt = run([str(pos_opt)])
    rp_no = run([str(pos_noopt)])
    assert rp_opt.stdout == rp_no.stdout, f"[r65_octagon_bce] pos mismatch: {rp_opt.stdout!r} vs {rp_no.stdout!r}"

    rn = run([str(neg_opt)], check=False)
    assert rn.returncode != 0, f"[r65_octagon_bce] negative off-by-one failed to panic! stdout={rn.stdout!r}"
    print("  PASS r65_octagon_bce")


def test_r65_wasm_size_passes(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify Wasm size passes (MemoryPacking without 8B string padding, >128 fn reorder) emit valid compact modules."""
    fns = "\n".join(f"fn f_{i}(x int) int {{ << x + {i + 1} }}" for i in range(132))
    calls = "\n".join(f"    acc += f_{i}(acc & 7)" for i in range(132))
    src = f"""@main
{fns}
fn main() int {{
    $acc := 0
{calls}
    a := "a"
    b := "b"
    c := "c"
    d := "d"
    e := "e"
    f := "f"
    g := "g"
    h := "h"
    println(str(acc) + a + b + c + d + e + f + g + h)
    << 0
}}
"""
    xu_path = td / "r65_wasm_size.xu"
    wasm_out = td / "r65_wasm_size.wasm"
    xu_path.write_text(src, encoding="utf-8")
    env_mir = dict(os.environ)
    env_mir["XU_VERIFY_MIR"] = "1"
    run([compiler, "build", "--target", "wasm32-wasi", "-o", str(wasm_out), str(xu_path)], env=env_mir)
    val = run([
        "node", "-e",
        'const fs=require("fs"); process.stdout.write(String(WebAssembly.validate(fs.readFileSync(process.argv[1]))))',
        str(wasm_out),
    ]).stdout
    assert val == "true", f"[r65_wasm_size_passes] WebAssembly.validate failed: {val}"
    # Verify tight packing of 1-byte string literals ("a\0b\0c\0d\0e\0f\0g\0h\0") with zero 8-byte padding.
    raw = wasm_out.read_bytes()
    assert b"a\x00b\x00c\x00d\x00e\x00f\x00g\x00h\x00" in raw, (
        "[r65_wasm_size_passes] expected tightly packed NUL-terminated strings without 8-byte zero padding"
    )
    print("  PASS r65_wasm_size_passes")


def test_r66_slp_temps_nslots_sync(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify temps_nslots stays synced across opt_loop_vec, opt_loop_push_slice, and opt_slp under XU_VERIFY_MIR=1."""
    # Combines constant-length copy/store (opt_loop_vec), loop peeling (opt_loop_push_slice),
    # and adjacent 8-byte load/store pairs (opt_slp) in one function.
    src = """@main
fn pair_mix(a $&[]int, b &[]int, out $&[]int, n int) int {
    $acc := 0
    $i := 0
    while i + 1 < n {
        x0 := b[i]
        x1 := b[i + 1]
        y0 := a[i]
        y1 := a[i + 1]
        out[i] = x0 + y0
        out[i + 1] = x1 + y1
        acc += (x0 + y0) ^ (x1 + y1)
        i += 2
    }
    << acc
}
fn main() int {
    $a := []int{}
    $b := []int{}
    $c := []int{}
    $k := 0
    while k < 32 {
        a.push(k * 3 + 1)
        b.push(k * 5 + 2)
        c.push(0)
        k += 1
    }
    $s := pair_mix($&a, &b, $&c, 32)
    $m := 0
    while m < 16 {
        s += c[m]
        m += 1
    }
    println(s)
    << 0
}
"""
    xu_path = td / "r66_slp_nslots.xu"
    opt_bin = td / "r66_slp_nslots.opt"
    noopt_bin = td / "r66_slp_nslots.noopt"
    xu_path.write_text(src, encoding="utf-8")
    env_mir = dict(os.environ)
    env_mir["XU_VERIFY_MIR"] = "1"
    run([compiler, "build", "-o", str(opt_bin), str(xu_path)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xu_path)])
    assert run([str(opt_bin)]).stdout == run([str(noopt_bin)]).stdout
    hrp = Path("/Users/dmy/work/xulang-org/bench/tests/bench/http_router_parse.xu")
    if hrp.is_file():
        hrp_bin = td / "r66_hrp_verify"
        cp = subprocess.run([compiler, "build", "-o", str(hrp_bin), str(hrp)], env=env_mir, capture_output=True, text=True)
        assert cp.returncode == 0 and "forbids v128" not in (cp.stdout + cp.stderr), (
            f"[r66_slp_temps_nslots_sync] http_router_parse failed XU_VERIFY_MIR=1:\n{cp.stdout}\n{cp.stderr}"
        )
    print("  PASS r66_slp_temps_nslots_sync")


def test_r67_x64_u32_div_nonzero(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify VRP u32 + multi-pred nonzero guard emits pure divl on linux-x64 for josephus & gcd_sum patterns."""
    src_jos = """@main
fn main() int {
    $result := 0
    $i := 2
    while i <= 1000000 {
        result = (result + 7) % i
        i += 1
    }
    println(result)
    << 0
}
"""
    src_gcd = """@main
fn gcd(a int, b int) int {
    if b == 0 { << a }
    << gcd(b, a % b)
}
fn main() int {
    $result := 0
    $i := 1
    while i < 200000 {
        result += gcd(i, 1234567)
        i += 1
    }
    println(result)
    << 0
}
"""
    for name, src in (("jos", src_jos), ("gcd", src_gcd)):
        xp = td / f"r67_{name}.xu"
        xp.write_text(src, encoding="utf-8")
        opt_bin = td / f"r67_{name}.opt"
        noopt_bin = td / f"r67_{name}.noopt"
        run([compiler, "build", "-o", str(opt_bin), str(xp)])
        run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xp)])
        assert run([str(opt_bin)]).stdout == run([str(noopt_bin)]).stdout, f"mismatch {name}"
        x64_bin = td / f"r67_{name}.x64"
        sym = td / f"r67_{name}.x64.sym"
        run([compiler, "build", "--target", "linux-x64", "-o", str(x64_bin), str(xp)], env={**os.environ, "XU_SYMMAP": str(sym), "XU_VERIFY_MIR": "1"})
        dis = run(["objdump", "-d", str(x64_bin)]).stdout
        syms = sorted((int(p[0], 10), p[1]) for ln in sym.read_text().splitlines() for p in [ln.strip().split()] if len(p) >= 2 and p[0].isdigit())
        insns = [(int(m.group(1), 16), m.group(2).strip()) for ln in dis.splitlines() for m in [re.match(r"\s*([0-9a-f]+):\s+(?:[0-9a-f]{2}\s+)+\s*(.+)", ln)] if m]
        base = insns[0][0]
        ops = []
        for idx, (off, sn) in enumerate(syms):
            if sn == "_xu_main":
                s = base + off
                e = base + syms[idx + 1][0] if idx + 1 < len(syms) else s + 0x100000
                ops = [i.split()[0] for a, i in insns if s <= a < e]
                break
        assert ops.count("divl") >= 1 and ops.count("divq") == 0 and ops.count("idivq") == 0 and ops.count("shrq") == 0, (
            f"[r67_x64_u32_div_nonzero] {name} expected pure divl on x64: divl={ops.count('divl')} divq={ops.count('divq')} idivq={ops.count('idivq')} shrq={ops.count('shrq')}"
        )
    print("  PASS r67_x64_u32_div_nonzero")


def test_r67_nested_const_hoist(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify nested-loop 64-bit magic divider constant is hoisted outside the outer loop on ARM64."""
    src = """@main
fn main() int {
    $total := 0
    $i := 1
    while i <= 20000 {
        $n := i
        $s := 0
        while n >= 10 {
            s += n % 10
            n = n / 10
        }
        total += s + n
        i += 1
    }
    println(total)
    << 0
}
"""
    xp = td / "r67_digitsum.xu"
    xp.write_text(src, encoding="utf-8")
    opt_bin = td / "r67_digitsum.opt"
    noopt_bin = td / "r67_digitsum.noopt"
    sym = td / "r67_digitsum.sym"
    run([compiler, "build", "-o", str(opt_bin), str(xp)], env={**os.environ, "XU_SYMMAP": str(sym), "XU_VERIFY_MIR": "1"})
    run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xp)])
    assert run([str(opt_bin)]).stdout == run([str(noopt_bin)]).stdout
    if is_arm64:
        dis = run(["objdump", "-d", str(opt_bin)]).stdout
        syms = sorted((int(p[0], 10), p[1]) for ln in sym.read_text().splitlines() for p in [ln.strip().split()] if len(p) >= 2 and p[0].isdigit())
        insns = [(int(m.group(1), 16), m.group(2).strip()) for ln in dis.splitlines() for m in [re.match(r"\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(.+)", ln)] if m]
        base = insns[0][0]
        fn_ins = []
        for idx, (off, sn) in enumerate(syms):
            if sn == "_xu_main":
                s = base + off
                e = base + syms[idx + 1][0] if idx + 1 < len(syms) else s + 0x100000
                fn_ins = [(a, i) for a, i in insns if s <= a < e]
                break
        umulh_a = [a for a, i in fn_ins if i.startswith("umulh")]
        assert umulh_a, "[r67_nested_const_hoist] expected umulh in _xu_main"
        movk_after = [i for a, i in fn_ins if a > umulh_a[0] and i.startswith("movk")]
        assert not movk_after, f"[r67_nested_const_hoist] movk remained inside/after loop: {movk_after}"
    print("  PASS r67_nested_const_hoist")


def test_r68_x64_b64_ssse3(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify x86_64 hardware Base64 emits SSSE3 kernels and matches --no-opt (plus Rosetta 2 if available)."""
    _ = is_arm64
    src = """@main

b64 #encoding/base64

fn decode_std_fails(s string) bool {
    _ := b64.decode_string(s) >>> (_) {
        << true
    }
    << false
}

fn check_b64_str() bool {
    $msg := ""
    for i in 0:100 {
        msg.push_byte((i * 29 + 11) & 255)
    }
    enc := b64.encode_to_string(~msg)
    dec := b64.decode_string(~enc) >>> (_) { << false }
    if dec != msg {
        println("BAD_STD")
        << false
    }
    uenc := b64.encode_url(~msg)
    udec := b64.decode_url(~uenc) >>> (_) { << false }
    if udec != msg {
        println("BAD_URL")
        << false
    }
    udec2 := b64.decode_url(~enc) >>> (_) { << false }
    if udec2 != msg {
        println("BAD_URL_LENIENT")
        << false
    }
    $bad := ""
    for i in 0:44 {
        if i == 19 { bad.push_byte(45) } else { bad.push_byte(65) }
    }
    if !decode_std_fails(~bad) {
        println("BAD_ACCEPT")
        << false
    }
    println(enc.len + dec.len + uenc.len + udec.len)
    << true
}

fn main() int {
    if !check_b64_str() { << 1 }
    << 0
}
"""
    xp = td / "r68_b64.xu"
    xp.write_text(src, encoding="utf-8")
    opt_bin = td / "r68_b64.opt"
    noopt_bin = td / "r68_b64.noopt"
    run([compiler, "build", "-o", str(opt_bin), str(xp)])
    run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xp)])
    out_opt = run([str(opt_bin)]).stdout
    out_noopt = run([str(noopt_bin)]).stdout
    assert out_opt == out_noopt, f"[r68_x64_b64_ssse3] native mismatch: {out_opt!r} vs {out_noopt!r}"

    x64_lin = td / "r68_b64.lin.x64"
    sym = td / "r68_b64.lin.sym"
    run([compiler, "build", "--target", "linux-x64", "-o", str(x64_lin), str(xp)], env={**os.environ, "XU_SYMMAP": str(sym), "XU_VERIFY_MIR": "1"})
    dis = run(["objdump", "-d", str(x64_lin)]).stdout
    syms = sorted((int(p[0], 10), p[1]) for ln in sym.read_text().splitlines() for p in [ln.strip().split()] if len(p) >= 2 and p[0].isdigit())
    insns = [(int(m.group(1), 16), m.group(2).strip()) for ln in dis.splitlines() for m in [re.match(r"\s*([0-9a-f]+):\s+(?:[0-9a-f]{2}\s+)+\s*(.+)", ln)] if m]
    base = insns[0][0]
    def fn_ops(name: str) -> list[str]:
        for idx, (off, sn) in enumerate(syms):
            if sn == name:
                s = base + off
                e = base + syms[idx + 1][0] if idx + 1 < len(syms) else s + 0x100000
                return [i.split()[0] for a, i in insns if s <= a < e]
        return []
    sup_ops = fn_ops("_xu_encoding_base64_b64_hw_supported")
    enc_ops = fn_ops("_xu_encoding_base64_b64_hw_encode")
    dec_ops = fn_ops("_xu_encoding_base64_b64_hw_decode")
    assert "cpuid" in sup_ops, f"[r68_x64_b64_ssse3] missing cpuid: {sup_ops}"
    assert "pshufb" in enc_ops and "pmulhuw" in enc_ops, "[r68_x64_b64_ssse3] encode missing pshufb/pmulhuw"
    for op in ("pshufb", "pmaddubsw", "pmaddwd", "movd"):
        assert op in dec_ops, f"[r68_x64_b64_ssse3] decode missing {op}"

    if platform.system() == "Darwin":
        chk = subprocess.run(["arch", "-x86_64", "/usr/bin/true"], capture_output=True)
        if chk.returncode == 0:
            x64_mac = td / "r68_b64.mac.x64"
            run([compiler, "build", "--target", "macos-x64", "-o", str(x64_mac), str(xp)], env={**os.environ, "XU_VERIFY_MIR": "1"})
            out_x64 = run(["arch", "-x86_64", str(x64_mac)]).stdout
            assert out_x64 == out_opt, f"[r68_x64_b64_ssse3] Rosetta 2 mismatch: {out_x64!r} vs {out_opt!r}"
    print("  PASS r68_x64_b64_ssse3")


def test_r68_gvn_or_dead_branch_and_fp_hoist(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify GVN folds dominated BIN_OR branch and LICM hoists high-frequency outer FP cost==1 constants."""
    src = """@main

fn dead_r68_marker(v int) int {
    println("DEAD_R68_MARKER")
    << v + 9999
}

fn main() int {
    $acc := 0.0
    $i := 0
    while i < 200 {
        a := (i & 3) + 1
        b := i & 7
        if a != 0 {
            if (a != 0) || (b != 0) {
                $x := f64(a)
                $j := 0
                if b == 0 {
                    while j < 2 {
                        x = x + 0.125
                        j += 1
                    }
                }
                acc = acc + x * 3.0 + 1.0 + (x - 1.0) * 4.5 + (x + 1.0) * 3.0 + (x + 1.0) * 4.5
                acc = acc + (x + 1.0) * 3.0 + (x - 1.0) * 4.5 + (x + 1.0) * 3.0 + (x + 1.0) * 1.0
                acc = acc + (x - 1.0) * 4.5 + (x + 1.0) * 3.0 + (x - 1.0) * 1.0 + (x + 1.0) * 4.5
                acc = acc + (x + 1.0) * 3.0 + (x - 1.0) * 4.5 + (x + 1.0) * 1.0 + (x + 1.0) * 3.0
            } else {
                acc = acc + f64(dead_r68_marker(i))
            }
        }
        i += 1
    }
    println(int(acc))
    << 0
}
"""
    xp = td / "r68_gvn_fp.xu"
    xp.write_text(src, encoding="utf-8")
    opt_bin = td / "r68_gvn_fp.opt"
    noopt_bin = td / "r68_gvn_fp.noopt"
    sym_opt = td / "r68_gvn_fp.opt.sym"
    sym_no = td / "r68_gvn_fp.noopt.sym"
    run([compiler, "build", "-o", str(opt_bin), str(xp)], env={**os.environ, "XU_SYMMAP": str(sym_opt), "XU_VERIFY_MIR": "1"})
    run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xp)], env={**os.environ, "XU_SYMMAP": str(sym_no)})
    out_opt = run([str(opt_bin)]).stdout
    out_noopt = run([str(noopt_bin)]).stdout
    assert out_opt == out_noopt, f"[r68_gvn_or_dead_branch_and_fp_hoist] mismatch: {out_opt!r} vs {out_noopt!r}"
    if is_arm64:
        def fn_insns(bn: Path, sp: Path) -> list[str]:
            dis = run(["objdump", "-d", str(bn)]).stdout
            syms = sorted((int(p[0], 10), p[1]) for ln in sp.read_text().splitlines() for p in [ln.strip().split()] if len(p) >= 2 and p[0].isdigit())
            insns = [(int(m.group(1), 16), m.group(2).strip()) for ln in dis.splitlines() for m in [re.match(r"\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(.+)", ln)] if m]
            base = insns[0][0]
            for idx, (off, sn) in enumerate(syms):
                if sn == "_xu_main":
                    s = base + off
                    e = base + syms[idx + 1][0] if idx + 1 < len(syms) else s + 0x100000
                    return [i for a, i in insns if s <= a < e]
            return []
        opt_ins = fn_insns(opt_bin, sym_opt)
        no_ins = fn_insns(noopt_bin, sym_no)
        dead_calls = [i for i in opt_ins if "dead_r68_marker" in i]
        assert not dead_calls, f"[r68_gvn_or_dead_branch_and_fp_hoist] dead branch call remained: {dead_calls}"
        fmov_opt = sum(1 for i in opt_ins if i.startswith("fmov") and "#" in i)
        fmov_no = sum(1 for i in no_ins if i.startswith("fmov") and "#" in i)
        assert fmov_opt < fmov_no and fmov_opt <= 8, (
            f"[r68_gvn_or_dead_branch_and_fp_hoist] expected FP imm hoist: opt={fmov_opt} noopt={fmov_no}"
        )
    print("  PASS r68_gvn_or_dead_branch_and_fp_hoist")


def test_r69_opt_compile_time_and_parity(compiler: str, td: Path, is_arm64: bool) -> None:
    """Guard R69 O(N) LoopQueryCache BCE, GVN hdrs suffix, NSSF loop cache, and nonneg cmp against regressions."""
    _ = is_arm64
    src = """@main

struct BufBag {
    a []int
    b []int
    c []int
    d []int
}

fn fill_bag(bag $&BufBag, n int) {
    $i := 0
    while i < n {
        bag.a.push(i + 1)
        bag.b.push(i * 2 + 3)
        bag.c.push((i ^ 5) + 1)
        bag.d.push((i + 7) & 31)
        i += 1
    }
}

fn compute_bag(bag &BufBag, n int) int {
    $s := 0
    $i := 0
    while i < n {
        if i < bag.a.len && i < bag.b.len && i < bag.c.len && i < bag.d.len {
            $v := bag.a[i] + bag.b[i]
            if v > 0 {
                s += v + bag.c[i] + bag.d[i]
            }
        }
        i += 1
    }
    << s
}

fn main() int {
    $bag := BufBag{a: []int{}, b: []int{}, c: []int{}, d: []int{}}
    fill_bag($&bag, 200)
    $local_s := []int{}
    $k := 0
    while k < 200 {
        local_s.push(k * 3)
        k += 1
    }
    $acc := compute_bag(&bag, 200)
    $j := 0
    while j < 200 {
        $x := local_s[j]
        $y := bag.a[j]
        $z := bag.b[j]
        if j >= 0 && x >= 0 && y >= 0 && z >= 0 {
            acc += (x ^ y) + z
        }
        j += 1
    }
    $m := 0
    while m < 100 {
        local_s[m] = local_s[m] + bag.c[m]
        acc += local_s[m] + bag.d[m]
        m += 1
    }
    println(acc)
    << 0
}
"""
    xp = td / "r69_ct.xu"
    xp.write_text(src, encoding="utf-8")
    opt_bin = td / "r69_ct.opt"
    noopt_bin = td / "r69_ct.noopt"
    # Warm compile with MIR verification, then time warm rebuild
    run([compiler, "build", "-o", str(opt_bin), str(xp)], env={**os.environ, "XU_VERIFY_MIR": "1"})
    t0 = time.perf_counter()
    run([compiler, "build", "-o", str(opt_bin), str(xp)])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xp)])
    out_opt = run([str(opt_bin)]).stdout
    out_noopt = run([str(noopt_bin)]).stdout
    assert out_opt == out_noopt, f"[r69_opt_compile_time_and_parity] mismatch: {out_opt!r} vs {out_noopt!r}"
    assert elapsed_ms < 5000.0, f"[r69_opt_compile_time_and_parity] compile too slow: {elapsed_ms:.1f}ms >= 5000ms"
    print(f"  PASS r69_opt_compile_time_and_parity ({elapsed_ms:.1f}ms)")


def test_r70_x64_leaf_noreturn_regpool_and_panic(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify x64 leaf-except-noreturn expands GPR pool (rbp/r15) and still panics cleanly without SIGSEGV."""
    _ = is_arm64
    def make_src(oob_at: str) -> str:
        return f"""@main
@noinline
fn mix_leaf(w &[]int, rounds int) int {{
    $a := 1779033703
    $b := 3144134277
    $c := 1013904242
    $d := 2773480762
    $e := 1359893119
    $f := 2600822924
    $g := 528734635
    $h := 1541459225
    $t := 0
    $i := 0
    while i < rounds {{
        k := w[{oob_at}]
        s1 := ((e >> 6) | (e << 26)) ^ ((e >> 11) | (e << 21))
        ch := (e & f) ^ ((~e) & g)
        t1 := (h + s1 + ch + k + i) & 4294967295
        s0 := ((a >> 2) | (a << 30)) ^ ((a >> 13) | (a << 19))
        mj := (a & b) ^ (a & c) ^ (b & c)
        t2 := (s0 + mj) & 4294967295
        h = g
        g = f
        f = e
        e = (d + t1) & 4294967295
        d = c
        c = b
        b = a
        a = (t1 + t2) & 4294967295
        t = (t ^ a ^ e) & 4294967295
        i += 1
    }}
    << (a + b + c + d + e + f + g + h + t) & 4294967295
}}
fn main() int {{
    $w := []int{{}}
    for i in 0:16 {{ w.push((i * 2654435761 + 17) & 4294967295) }}
    println(mix_leaf(&w, 64))
    << 0
}}
"""
    pos_xu = td / "r70_x64_leaf_pos.xu"
    neg_xu = td / "r70_x64_leaf_neg.xu"
    pos_xu.write_text(make_src("i & 15"), encoding="utf-8")
    neg_xu.write_text(make_src("i"), encoding="utf-8")
    env_mir = {**os.environ, "XU_VERIFY_MIR": "1"}

    pos_opt = td / "r70_x64_leaf.opt"
    pos_noopt = td / "r70_x64_leaf.noopt"
    run([compiler, "build", "-o", str(pos_opt), str(pos_xu)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(pos_noopt), str(pos_xu)])
    out_nat = run([str(pos_opt)]).stdout
    assert out_nat == run([str(pos_noopt)]).stdout, "[r70_x64_leaf] native opt vs noopt mismatch"

    x64_lin = td / "r70_x64_leaf.lin"
    sym = td / "r70_x64_leaf.lin.sym"
    run([compiler, "build", "--target", "linux-x64", "-o", str(x64_lin), str(pos_xu)], env={**env_mir, "XU_SYMMAP": str(sym)})
    dis = run(["objdump", "-d", "--x86-asm-syntax=intel", str(x64_lin)]).stdout
    syms = sorted((int(p[0], 10), p[1]) for ln in sym.read_text().splitlines() for p in [ln.strip().split()] if len(p) >= 2 and p[0].isdigit())
    insns = [(int(m.group(1), 16), m.group(2).strip()) for ln in dis.splitlines() for m in [re.match(r"\s*([0-9a-f]+):\s+(?:[0-9a-f]{2}\s+)+\s*(.+)", ln)] if m]
    base = insns[0][0]
    fn_txt = ""
    for idx, (off, sn) in enumerate(syms):
        if "mix_leaf" in sn:
            s = base + off
            e = base + syms[idx + 1][0] if idx + 1 < len(syms) else s + 0x10000
            fn_txt = "\n".join(i for a, i in insns if s <= a < e)
            break
    assert fn_txt, "[r70_x64_leaf] mix_leaf symbol not found"
    assert re.search(r"\b(rbp|ebp|r15|r15d)\b", fn_txt), f"[r70_x64_leaf] expected rbp/r15 in expanded GPR pool:\n{fn_txt[:800]}"

    if platform.system() == "Darwin" and subprocess.run(["arch", "-x86_64", "/usr/bin/true"], capture_output=True).returncode == 0:
        x64_pos = td / "r70_x64_leaf.mac.pos"
        x64_neg = td / "r70_x64_leaf.mac.neg"
        run([compiler, "build", "--target", "macos-x64", "-o", str(x64_pos), str(pos_xu)], env=env_mir)
        run([compiler, "build", "--target", "macos-x64", "-o", str(x64_neg), str(neg_xu)], env=env_mir)
        assert run(["arch", "-x86_64", str(x64_pos)]).stdout == out_nat, "[r70_x64_leaf] Rosetta 2 parity mismatch"
        rn = run(["arch", "-x86_64", str(x64_neg)], check=False)
        assert rn.returncode != 0 and rn.returncode not in (-11, 139), f"[r70_x64_leaf] unexpected crash rc={rn.returncode} stderr={rn.stderr!r}"
        assert "index out of bounds" in rn.stderr, f"[r70_x64_leaf] expected bounds panic msg, got: {rn.stderr!r}"
    print("  PASS r70_x64_leaf_noreturn_regpool_and_panic")


def test_r70_vpack128_fp_domain_and_leaf_noframe(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify FP-domain MI_VPACK128 (0 GPR->NEON dup.2d, AVX vmovddup) and ARM64 pure-leaf x16/x17 frameless codegen."""
    src = """@main
@noinline
fn slp_f64_dot(a &[]f64, b &[]f64, n int, scale f64) f64 {
    $acc0 := 0.0
    $acc1 := 0.0
    $i := 0
    while i + 1 < n {
        acc0 = acc0 + (a[i] * scale) * b[i]
        acc1 = acc1 + (a[i + 1] * scale) * b[i + 1]
        i += 2
    }
    << acc0 + acc1
}
@noinline
fn pure_leaf9(x0 int, x1 int, x2 int, x3 int, x4 int, x5 int, x6 int, x7 int) int {
    $a := x0 + x1
    $b := x2 ^ x3
    $c := x4 + x5
    $d := x6 ^ x7
    $e := (a + c) ^ (b + d)
    $f := (a - d) + (b ^ c)
    $g := (e + x0) ^ (f + x3)
    $h := (g + x5) ^ (a + x7)
    $k := (h ^ b) + (c ^ d) + (e & f)
    << (a ^ b ^ c ^ d ^ e ^ f ^ g ^ h ^ k) + (x1 + x2 + x4 + x6)
}
fn main() int {
    $a := []f64{}
    $b := []f64{}
    for i in 0:64 {
        a.push(f64(i + 1) * 0.25)
        b.push(f64(64 - i) * 0.5)
    }
    d := slp_f64_dot(&a, &b, 64, 1.5)
    p := pure_leaf9(3, 5, 7, 11, 13, 17, 19, 23)
    println(str(int(d * 100.0)) + ":" + str(p))
    << 0
}
"""
    xp = td / "r70_vpack_leaf.xu"
    xp.write_text(src, encoding="utf-8")
    env_mir = {**os.environ, "XU_VERIFY_MIR": "1", "XU_KEEP_SYMBOLS": "1"}
    opt_bin = td / "r70_vpack_leaf.opt"
    noopt_bin = td / "r70_vpack_leaf.noopt"
    run([compiler, "build", "-o", str(opt_bin), str(xp)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xp)])
    assert run([str(opt_bin)]).stdout == run([str(noopt_bin)]).stdout, "[r70_vpack_leaf] opt vs noopt mismatch"

    if is_arm64:
        nm_out = run(["nm", "-n", str(opt_bin)]).stdout
        syms = [(int(p[0], 16), p[2]) for ln in nm_out.splitlines() for p in [ln.split()] if len(p) >= 3]
        def fn_asm(pat: str) -> str:
            for idx, (addr, sn) in enumerate(syms):
                if pat in sn:
                    end = syms[idx + 1][0] if idx + 1 < len(syms) else addr + 0x4000
                    return run(["objdump", "-d", f"--start-address={hex(addr)}", f"--stop-address={hex(end)}", str(opt_bin)]).stdout
            return ""
        dot_asm = fn_asm("slp_f64_dot")
        leaf_asm = fn_asm("pure_leaf9")
        assert dot_asm and not re.search(r"dup\.2d\s+v\d+,\s+x\d+", dot_asm), (
            f"[r70_vpack_leaf] unexpected GPR->NEON dup.2d:\n{dot_asm}"
        )
        assert leaf_asm and "stp\tx29" not in leaf_asm and "stp x29" not in leaf_asm, (
            f"[r70_vpack_leaf] expected frameless pure_leaf9:\n{leaf_asm}"
        )

    x64_lin = td / "r70_vpack_leaf.lin"
    sym = td / "r70_vpack_leaf.lin.sym"
    run([compiler, "build", "--target", "linux-x64", "--chip", "x86-64-v3", "-o", str(x64_lin), str(xp)], env={**os.environ, "XU_VERIFY_MIR": "1", "XU_SYMMAP": str(sym)})
    dis = run(["objdump", "-d", "--x86-asm-syntax=intel", str(x64_lin)]).stdout
    assert "vpunpcklqdq" not in dis or "vmovddup" in dis, "[r70_vpack_leaf] expected FP-domain vmovddup on AVX x64"
    print("  PASS r70_vpack128_fp_domain_and_leaf_noframe")


def test_r70_bce_unsigned_guard_and_myers(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify (a) constant-bound BCE 2-insn guard (incl. fixed-len 2916), (b) Myers companion-counter BCE + panic."""
    def make_pos() -> str:
        return """@main
@noinline
fn const_guard_sum(s &[]int, base int) int {
    $acc := 0
    $i := 0
    while i < 4 {
        acc += s[base + i]
        i += 1
    }
    << acc
}
@noinline
fn const_2916_sum(s &[]int, base int) int {
    $acc := 0
    $i := 0
    while i < 4 {
        acc += s[base + i]
        i += 1
    }
    << acc
}
@noinline
fn myers_walk(a &[]int, b &[]int, x0 int, y0 int, n int, m int) int {
    $x := x0
    $y := y0
    while x < n && y < m && a[x] == b[y] {
        x += 1
        y += 1
    }
    << x * 100 + y
}
fn main() int {
    $s := []int{}
    for k in 0:64 { s.push(k + 1) }
    $big := []int{}
    for k in 0:2916 { big.push((k * 3 + 1) & 127) }
    $a := []int{}
    $b := []int{}
    for k in 0:16 {
        a.push(k & 7)
        b.push((k + 1) & 7)
    }
    b[2] = a[1]
    b[3] = a[2]
    b[4] = a[3]
    r0 := const_guard_sum(&s, 10)
    r1 := myers_walk(&a, &b, 1, 2, 16, 16)
    r2 := myers_walk(&a, &b, 5, 1, 16, 16)
    r3 := const_2916_sum(&big, 12) + const_2916_sum(&big, 2912)
    println(str(r0) + ":" + str(r1) + ":" + str(r2) + ":" + str(r3))
    << 0
}
"""
    neg_myers = """@main
@noinline
fn myers_bad(a &[]int, b &[]int, n int, m int) int {
    $x := 0
    $y := 0
    while x <= n && y <= m && a[x] == b[y] {
        x += 1
        y += 1
    }
    << x
}
fn main() int {
    $a := []int{}
    a.push(1)
    a.push(2)
    a.push(3)
    $b := []int{}
    b.push(1)
    b.push(2)
    b.push(3)
    println(myers_bad(&a, &b, 3, 3))
    << 0
}
"""
    neg_2916 = """@main
@noinline
fn const_2916_bad(s &[]int, base int) int {
    $acc := 0
    $i := 0
    while i < 4 {
        acc += s[base + i]
        i += 1
    }
    << acc
}
fn main() int {
    $big := []int{}
    for k in 0:2916 { big.push(k & 127) }
    println(const_2916_bad(&big, 2913))
    << 0
}
"""
    pos_xu = td / "r70_bce_pos.xu"
    nm_xu = td / "r70_bce_myers_neg.xu"
    n2_xu = td / "r70_bce_2916_neg.xu"
    pos_xu.write_text(make_pos(), encoding="utf-8")
    nm_xu.write_text(neg_myers, encoding="utf-8")
    n2_xu.write_text(neg_2916, encoding="utf-8")

    env_mir = {**os.environ, "XU_VERIFY_MIR": "1", "XU_KEEP_SYMBOLS": "1"}
    pos_opt = td / "r70_bce.opt"
    pos_noopt = td / "r70_bce.noopt"
    nm_opt = td / "r70_bce_myers.neg"
    n2_opt = td / "r70_bce_2916.neg"
    run([compiler, "build", "-o", str(pos_opt), str(pos_xu)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(pos_noopt), str(pos_xu)])
    run([compiler, "build", "-o", str(nm_opt), str(nm_xu)], env=env_mir)
    run([compiler, "build", "-o", str(n2_opt), str(n2_xu)], env=env_mir)

    out_opt = run([str(pos_opt)]).stdout
    out_no = run([str(pos_noopt)]).stdout
    assert out_opt == out_no, f"[r70_bce] opt vs noopt mismatch: {out_opt!r} vs {out_no!r}"

    rm = run([str(nm_opt)], check=False)
    assert rm.returncode != 0, "[r70_bce] negative myers failed to panic"
    r2 = run([str(n2_opt)], check=False)
    assert r2.returncode != 0 and "index out of bounds" in r2.stderr, (
        f"[r70_bce] negative 2916 guard failed to panic cleanly: rc={r2.returncode} stderr={r2.stderr!r}"
    )

    if is_arm64:
        nm_out = run(["nm", "-n", str(pos_opt)]).stdout
        syms = [(int(p[0], 16), p[2]) for ln in nm_out.splitlines() for p in [ln.split()] if len(p) >= 3]
        def fn_asm(pat: str) -> str:
            for idx, (addr, sn) in enumerate(syms):
                if pat in sn:
                    end = syms[idx + 1][0] if idx + 1 < len(syms) else addr + 0x4000
                    return run(["objdump", "-d", f"--start-address={hex(addr)}", f"--stop-address={hex(end)}", str(pos_opt)]).stdout
            return ""
        cg_asm = fn_asm("const_guard_sum")
        c2_asm = fn_asm("const_2916_sum")
        assert cg_asm and not re.search(r"\bcset\b", "\n".join(cg_asm.splitlines()[:16])), (
            f"[r70_bce] unexpected cset in const_guard_sum entry guard:\n{cg_asm}"
        )
        assert c2_asm and re.search(r"cmp\s+x\d+,\s+#0xb61\n[^\n]+\bb\.(lo|hs)\b", c2_asm), (
            f"[r70_bce] expected 2-insn unsigned guard (#0xb61) in const_2916_sum:\n{c2_asm}"
        )
    print("  PASS r70_bce_unsigned_guard_and_myers")


def test_r71_arm64_leaf_ip0_ip1_clobber_guard(compiler: str, td: Path, is_arm64: bool) -> None:
    """Verify ARM64 pure-leaf allocator does not clobber live x16/x17 via global loads, wide offsets, or big stack."""
    src_hosted = """@main

@noinline
fn leaf_wide_offsets_and_stack(p *raw u8, a0 int, a1 int, a2 int, a3 int, a4 int, a5 int, a6 int) int {
    $buf := [512]u64{}
    $k := 0
    while k < 16 {
        buf[k] = u64(a0 + a1 + k * 3)
        buf[k + 480] = u64(a2 + a3 + k * 5)
        k += 1
    }
    unsafe {
        u := *((((p as usize) + usize(260))) as *raw u64)
        n := int(*((((p as usize) - usize(300))) as *raw u8))
        w := int(*((((p as usize) + usize(4100))) as *raw u8))
        $x0 := a0 + a1 + n
        $x1 := a2 ^ a3 ^ w
        $x2 := a4 + a5 + int(u & u64(0xFF))
        $x3 := a6 ^ int((u >> u64(8)) & u64(0xFF))
        $x4 := (x0 + x2) ^ (x1 + x3)
        $x5 := (x0 - x3) + (x1 ^ x2)
        $x6 := int(buf[(a0 & 15)] + buf[480 + (a1 & 15)])
        $x7 := int(buf[(a2 & 15)] ^ buf[480 + (a3 & 15)])
        << (x0 + x1 + x2 + x3 + x4 + x5 + x6 + x7) + (a0 + a1 + a2 + a3 + a4 + a5 + a6) + int(u & u64(0xFFFF)) + n + w
    }
}

fn main() int {
    $arena := [5120]u8{}
    $i := 0
    while i < 5120 {
        arena[i] = u8((i * 17 + 13) & 255)
        i += 1
    }
    $r2 := 0
    unsafe {
        base := (((($&arena[0]) as *raw u8) as usize) + usize(512)) as *raw u8
        r2 = leaf_wide_offsets_and_stack(base, 3, 5, 7, 11, 13, 17, 19)
    }
    println(str(r2))
    << 0
}
"""
    src_fs = """@main
$freestanding

static $g0 u64 = u64(11)
static $g1 u64 = u64(23)
static $g2 u64 = u64(37)
static $g3 u64 = u64(53)
static $g4 u64 = u64(71)
static $g5 u64 = u64(97)

@noinline
fn leaf_globals_pressure(a0 u64, a1 u64, a2 u64, a3 u64, a4 u64, a5 u64, a6 u64, a7 u64) u64 {
    $t0 := a0 + a1
    $t1 := a2 ^ a3
    $t2 := a4 + a5
    $t3 := a6 ^ a7
    $t4 := (t0 + t2) ^ (t1 + t3)
    $t5 := (t0 - t3) + (t1 ^ t2)
    unsafe {
        g0 = g0 + t0 + a0
        t4 = t4 ^ g1
        g2 = g2 + t1 + a2
        t5 = t5 + g3
        g4 = g4 ^ (t2 + a4)
        t0 = t0 + g5
        g1 = g1 + t3 + a6
        t1 = t1 ^ g0
        g3 = g3 + t4 + a1
        t2 = t2 + g2
        g5 = g5 ^ (t5 + a5)
        t3 = t3 + g4
        << (t0 ^ t1 ^ t2 ^ t3 ^ t4 ^ t5) + (a0 + a1 + a2 + a3 + a4 + a5 + a6 + a7) + g0 + g1 + g2 + g3 + g4 + g5
    }
}

fn main() int {
    r0 := leaf_globals_pressure(1, 2, 3, 5, 7, 11, 13, 17)
    r1 := leaf_globals_pressure(19, 23, 29, 31, 37, 41, 43, 47)
    << int((r0 ^ r1) & u64(0xFF))
}
"""
    xp = td / "r71_leaf_ip.xu"
    xp.write_text(src_hosted, encoding="utf-8")
    env_mir = {**os.environ, "XU_VERIFY_MIR": "1", "XU_KEEP_SYMBOLS": "1"}
    opt_bin = td / "r71_leaf_ip.opt"
    noopt_bin = td / "r71_leaf_ip.noopt"
    run([compiler, "build", "-o", str(opt_bin), str(xp)], env=env_mir)
    run([compiler, "build", "--no-opt", "-o", str(noopt_bin), str(xp)])
    out_opt = run([str(opt_bin)]).stdout
    out_noopt = run([str(noopt_bin)]).stdout
    assert out_opt == out_noopt, f"[r71_arm64_leaf_ip0_ip1_clobber_guard] opt vs noopt mismatch: {out_opt!r} vs {out_noopt!r}"

    fs_xu = td / "r71_leaf_fs.xu"
    fs_xu.write_text(src_fs, encoding="utf-8")
    fs_elf = td / "r71_leaf_fs.elf"
    run([compiler, "build", "--profile=freestanding", "--target=arm64-none", "-o", str(fs_elf), str(fs_xu)], env={**os.environ, "XU_VERIFY_MIR": "1"})

    if is_arm64:
        nm_out = run(["nm", "-n", str(opt_bin)]).stdout
        syms = [(int(p[0], 16), p[2]) for ln in nm_out.splitlines() for p in [ln.split()] if len(p) >= 3]
        def fn_asm(pat: str) -> str:
            for idx, (addr, sn) in enumerate(syms):
                if pat in sn:
                    end = syms[idx + 1][0] if idx + 1 < len(syms) else addr + 0x4000
                    return run(["objdump", "-d", f"--start-address={hex(addr)}", f"--stop-address={hex(end)}", str(opt_bin)]).stdout
            return ""
        w_asm = fn_asm("leaf_wide_offsets_and_stack")
        assert w_asm, "[r71_arm64_leaf_ip0_ip1_clobber_guard] leaf_wide_offsets_and_stack not found"
        w_lines = [ln.strip() for ln in w_asm.splitlines() if re.match(r"^[0-9a-f]+:", ln.strip())]
        x17_def = False
        for ln in w_lines:
            if not re.search(r"\b[xw]17\b", ln):
                continue
            if re.search(r"\b(movz?|movn|movk)\s+[xw]17,", ln):
                x17_def = True
            elif x17_def and re.search(r"\b(ldr|str|ldrb|strb|ldrh|strh|ldrsw|ldrsb|ldrsh)\s+\S+,\s*\[(?!x17\b|w17\b)[^]]*,\s*x17\s*\]", ln):
                x17_def = False
            else:
                raise AssertionError(
                    f"[r71_arm64_leaf_ip0_ip1_clobber_guard] unsafe x17 usage in leaf_wide_offsets_and_stack: {ln}\n{w_asm}"
                )

        fs_dis = run(["objdump", "-d", str(fs_elf)]).stdout
        g_lines: list[str] = []
        in_g = False
        for ln in fs_dis.splitlines():
            m = re.match(r"^[0-9a-f]+ <([^>]+)>:", ln)
            if m:
                if in_g:
                    break
                if "leaf_globals_pressure" in m.group(1):
                    in_g = True
                continue
            if in_g:
                g_lines.append(ln)
        g_asm = "\n".join(g_lines)
        assert g_asm, "[r71_arm64_leaf_ip0_ip1_clobber_guard] leaf_globals_pressure not found in freestanding ELF"
        assert not re.search(r"\bldr\s+x16,", g_asm), (
            f"[r71_arm64_leaf_ip0_ip1_clobber_guard] unexpected ldr x16 in leaf_globals_pressure:\n{g_asm}"
        )
        assert not re.search(r"\b[xw]16\b", g_asm), (
            f"[r71_arm64_leaf_ip0_ip1_clobber_guard] unexpected x16 usage in leaf_globals_pressure:\n{g_asm}"
        )
    print("  PASS r71_arm64_leaf_ip0_ip1_clobber_guard")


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
        test_r65_crc32_x64_cmov,
        test_r65_jtab_arch_gate,
        test_r65_octagon_bce,
        test_r65_wasm_size_passes,
        test_r66_slp_temps_nslots_sync,
        test_r67_x64_u32_div_nonzero,
        test_r67_nested_const_hoist,
        test_r68_x64_b64_ssse3,
        test_r68_gvn_or_dead_branch_and_fp_hoist,
        test_r69_opt_compile_time_and_parity,
        test_r70_x64_leaf_noreturn_regpool_and_panic,
        test_r70_vpack128_fp_domain_and_leaf_noframe,
        test_r70_bce_unsigned_guard_and_myers,
        test_r71_arm64_leaf_ip0_ip1_clobber_guard,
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
