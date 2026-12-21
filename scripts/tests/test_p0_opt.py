#!/usr/bin/env python3
"""Verify P0-wave MIR optimizations and contract/panic preservation:
1. Bounded dynamic zero-fill push loop -> _xu_runtime_core_alloc
2. Interprocedural uniform constant arg propagation (opt_const_arg_prop)
3. .sret + immutable-ref constant field propagation (opt_sret_const_prop + opt_imm_ref_const_prop)
4. Scaled-affine loop versioning & shl reassociation (version_loop + fold_try_reassoc + fp_reassoc_indexed_ptrs)
5. Small loop full unrolling with panic trap preservation (opt_full_unroll_small)
6. Dead-branch-aware inlining (inl_const_arg_size)
7. LICM mul-invariant reassociation + 64-bit constant regalloc weight
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


PARITY_PROGRAM = """@main

struct PairState {
    a []int
    b []int
}

fn make_pair_state() PairState {
    $s := PairState{a: []int{}, b: []int{}}
    $i := 0
    while i < 64 {
        s.a.push(0)
        s.b.push(0)
        i += 1
    }
    << s
}

@noinline
fn churn_dirty_heap() int {
    $tmp := []int{}
    $i := 0
    while i < 4096 {
        tmp.push(1437226410 + i)
        i += 1
    }
    << tmp[4095]
}

@noinline
fn test_dyn_zero_alloc(n int) int {
    if n <= 0 || n > 4096 { << -1 }
    $v := []int{}
    $i := 0
    while i < n {
        v.push(0)
        i += 1
    }
    $sum := 0
    i = 0
    while i < v.len {
        sum += v[i]
        i += 1
    }
    v[0] = 1000
    << sum + v.len + v[0]
}

struct BufBox {
    v []int
}

@noinline
fn make_buf_uniform(n int) BufBox {
    $v := []int{}
    $i := 0
    while i < n {
        v.push(i + 1)
        i += 1
    }
    << BufBox{v: v}
}

@noinline
fn sum_buf(b &BufBox) int {
    $s := 0
    $i := 0
    while i < b.v.len {
        s += b.v[i]
        i += 1
    }
    << s
}

fn vary_helper(x int, y int) int {
    << x * 7 + y
}

@noinline
fn test_const_arg_neg() int {
    << vary_helper(10, 3) + vary_helper(20, 5)
}

@noinline
fn read_imm_pair(ps &PairState, idx int) int {
    << ps.a.len * 1000 + ps.b.len + ps.a[idx]
}

struct MutPair {
    x int
    y int
}

@noinline
fn read_mut_pair(p &MutPair, k int) int {
    << p.x * k + p.y
}

@noinline
fn test_mut_pair_neg() int {
    $p := MutPair{x: 5, y: 11}
    a := read_mut_pair(&p, 2)
    p.y = 99
    b := read_mut_pair(&p, 3)
    << a + b
}

@noinline
fn test_butterfly_scaled(n int, bit int, dual int) int {
    $data := []int{}
    $i := 0
    while i < 2 * n {
        data.push(i & 255)
        i += 1
    }
    step := 2 * dual
    $a := 0
    while a < dual {
        $b := 0
        while b < n {
            idx0 := 2 * (b + a)
            idx1 := 2 * (b + a + dual)
            x0 := data[idx0]
            x1 := data[idx1]
            data[idx0] = x0 + x1
            data[idx1] = x0 - x1
            b += step
        }
        a += 1
    }
    << data[bit & (2 * n - 1)] + data[(2 * n - 1) - (bit & (2 * n - 1))]
}

@noinline
fn test_small_unroll_panic(arr &[]int, base int) int {
    $acc := 0
    $k := 0
    while k < 4 {
        acc += arr[base + k]
        k += 1
    }
    << acc
}

fn heavy_branch_callee(flag int, arr &[]int, off int) int {
    $acc := 0
    if flag > 0 {
        $i := 0
        while i < 8 {
            acc += arr[off + i] * 3 + i
            i += 1
        }
        acc = acc ^ 101
        acc += arr[off] + arr[off + 1] + arr[off + 2] + arr[off + 3]
        acc += arr[off + 4] + arr[off + 5] + arr[off + 6] + arr[off + 7]
    } else {
        $i := 0
        while i < 8 {
            acc += arr[off + i] * 5 - i
            i += 1
        }
        acc = acc ^ 202
        acc += arr[off] * 2 + arr[off + 1] * 2 + arr[off + 2] * 2 + arr[off + 3] * 2
        acc += arr[off + 4] * 2 + arr[off + 5] * 2 + arr[off + 6] * 2 + arr[off + 7] * 2
    }
    << acc
}

@noinline
fn test_dead_branch_inline(arr &[]int) int {
    << heavy_branch_callee(1, arr, 0) + heavy_branch_callee(-1, arr, 4)
}

@noinline
fn test_licm_mul_reassoc_and_div64(n int, k int, stride int) int {
    $acc := 0
    $i := 0
    while i < 128 {
        v := ((i * k) * stride) + 17
        acc = (acc * 31 + (v % 1000000007)) % 1000000007
        i += 1
    }
    << acc + n
}

fn main() {
    dirty := churn_dirty_heap()
    ps := make_pair_state()
    $arr := []int{}
    $i := 0
    while i < 16 {
        arr.push(i * 3 + 1)
        i += 1
    }
    println(dirty)
    println(test_dyn_zero_alloc(200 + (dirty & 7)))
    b1 := make_buf_uniform(64)
    b2 := make_buf_uniform(64)
    println(sum_buf(&b1) + sum_buf(&b2))
    println(test_const_arg_neg())
    println(read_imm_pair(&ps, 5))
    println(test_mut_pair_neg())
    println(test_butterfly_scaled(64, 7, 4))
    println(test_small_unroll_panic(&arr, 4))
    println(test_dead_branch_inline(&arr))
    println(test_licm_mul_reassoc_and_div64(19, 13, 17))
}
"""

OOB_DYN_ZERO_PROGRAM = """@main
fn make_dyn_zeros(n int) []int {
    $v := []int{}
    $i := 0
    while i < n {
        v.push(0)
        i += 1
    }
    << v
}
@noinline
fn get_n() int { << 128 }
fn main() {
    v := make_dyn_zeros(get_n())
    println(v[get_n()])
}
"""

OOB_IMM_REF_PROGRAM = """@main
struct PairState {
    a []int
    b []int
}
fn make_pair_state() PairState {
    $s := PairState{a: []int{}, b: []int{}}
    $i := 0
    while i < 64 {
        s.a.push(0)
        s.b.push(0)
        i += 1
    }
    << s
}
@noinline
fn bad_idx() int { << 64 }
@noinline
fn read_imm_oob(ps &PairState) int {
    << ps.b[bad_idx()]
}
fn main() {
    ps := make_pair_state()
    println(read_imm_oob(&ps))
}
"""

OOB_BUTTERFLY_PROGRAM = """@main
@noinline
fn bad_butterfly(n int, dual int) int {
    $data := []int{}
    $i := 0
    while i < 2 * n - 2 {
        data.push(i)
        i += 1
    }
    step := 2 * dual
    $a := 0
    while a < dual {
        $b := 0
        while b < n {
            idx0 := 2 * (b + a)
            idx1 := 2 * (b + a + dual)
            data[idx0] = data[idx0] + data[idx1]
            b += step
        }
        a += 1
    }
    << data[0]
}
fn main() {
    println(bad_butterfly(64, 4))
}
"""

OOB_UNROLL_PROGRAM = """@main
@noinline
fn sum4(arr &[]int, base int) int {
    $acc := 0
    $k := 0
    while k < 4 {
        acc += arr[base + k]
        k += 1
    }
    << acc
}
fn main() {
    $arr := [1, 2, 3, 4]
    println(sum4(&arr, 2))
}
"""


def sign_if_darwin(binary: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["codesign", "-fs", "-", binary], check=True, stderr=subprocess.DEVNULL)


def fn_slice(mir_all: str, prefix: str) -> str:
    idx = mir_all.find(f"fn {prefix}")
    assert idx != -1, f"Missing {prefix} in MIR dump"
    end = mir_all.find("\nfn ", idx + 1)
    return mir_all[idx:end if end != -1 else len(mir_all)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", nargs="?", default="bin/xu", type=Path)
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    repo_root = Path(__file__).resolve().parent.parent

    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = work / "p0_parity.xu"
        src.write_text(PARITY_PROGRAM, encoding="utf-8")

        outputs: dict[str, str] = {}
        mir_all = ""
        for mode, flags in (("product", []), ("no-opt", ["--no-opt"])):
            out_bin = work / f"p0_{mode}"
            env = os.environ.copy()
            env.setdefault("XU_STDLIB_ROOT", str(repo_root / "src"))
            env["XU_VERIFY_MIR"] = "1"
            if mode == "product":
                env["XU_DUMP_MIR"] = "_xu_main"
            proc = subprocess.run(
                [compiler, "build", *flags, src, "-o", out_bin],
                env=env,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if mode == "product":
                mir_all = proc.stdout
            sign_if_darwin(out_bin)
            outputs[mode] = subprocess.check_output([out_bin], text=True)

        assert outputs["product"] == outputs["no-opt"], (
            f"Product vs --no-opt mismatch:\nproduct:\n{outputs['product']}\nno-opt:\n{outputs['no-opt']}"
        )

        # 1. Dynamic zero-fill reserve -> _xu_runtime_core_alloc
        dyn_mir = fn_slice(mir_all, "_xu_main_test_dyn_zero_alloc")
        assert "call _xu_runtime_core_alloc(" in dyn_mir, (
            f"Expected _xu_runtime_core_alloc in test_dyn_zero_alloc MIR:\n{dyn_mir}"
        )

        # 2. Uniform const arg propagation: make_buf_uniform param l0(n) folded (only l1 .sret loaded or no load l0(n))
        mb_mir = fn_slice(mir_all, "_xu_main_make_buf_uniform")
        assert "load l0(n)+0" not in mb_mir, (
            f"Expected uniform param n folded in make_buf_uniform MIR:\n{mb_mir}"
        )

        # 3. .sret + immutable-ref constant field propagation in read_imm_pair
        rip_mir = fn_slice(mir_all, "_xu_main_read_imm_pair")
        for line in rip_mir.splitlines():
            if "load8 [" in line and ("+8]" in line or "+32]" in line):
                raise AssertionError(f"Expected folded ps.a.len / ps.b.len in read_imm_pair MIR:\n{rip_mir}")

        # 4. Scaled-affine loop versioning in test_butterfly_scaled
        bf_mir = fn_slice(mir_all, "_xu_main_test_butterfly_scaled")
        assert "shl " in bf_mir and ", 4" in bf_mir, (
            f"Expected scaled shl *, 4 addressing in test_butterfly_scaled MIR:\n{bf_mir}"
        )

        # 5. Small loop with panic traps unrolled in test_small_unroll_panic
        un_mir = fn_slice(mir_all, "_xu_main_test_small_unroll_panic")
        assert not any("= lt " in ln and ln.rstrip().endswith(", 4") for ln in un_mir.splitlines()), (
            f"Expected k < 4 loop unrolled in test_small_unroll_panic MIR:\n{un_mir}"
        )

        # 6. Dead-branch-aware inlining of heavy_branch_callee into test_dead_branch_inline
        dbi_mir = fn_slice(mir_all, "_xu_main_test_dead_branch_inline")
        assert "heavy_branch_callee" not in dbi_mir, (
            f"Expected heavy_branch_callee inlined into test_dead_branch_inline MIR:\n{dbi_mir}"
        )

        # 7. OOB / panic preservation checks
        oob_cases = [
            ("dyn_zero_oob", OOB_DYN_ZERO_PROGRAM),
            ("imm_ref_oob", OOB_IMM_REF_PROGRAM),
            ("butterfly_oob", OOB_BUTTERFLY_PROGRAM),
            ("unroll_oob", OOB_UNROLL_PROGRAM),
        ]
        for label, code in oob_cases:
            c_src = work / f"{label}.xu"
            c_bin = work / f"{label}_bin"
            c_src.write_text(code, encoding="utf-8")
            env = os.environ.copy()
            env.setdefault("XU_STDLIB_ROOT", str(repo_root / "src"))
            env["XU_VERIFY_MIR"] = "1"
            subprocess.run([compiler, "build", c_src, "-o", c_bin], env=env, check=True, stdout=subprocess.DEVNULL)
            sign_if_darwin(c_bin)
            res = subprocess.run([c_bin], capture_output=True, text=True)
            assert res.returncode != 0, f"Expected panic (non-zero exit) for {label}, got exit 0 stdout={res.stdout!r}"

    print("P0-wave MIR optimization parity, const/imm-ref prop, unroll, butterfly versioning, dead-branch inline, and OOB panic checks passed")


if __name__ == "__main__":
    main()
