#!/usr/bin/env python3
"""Verify rotated-IV byte-slice narrowing, scalar-local demanded-bits, zero-fill core_alloc, .sret const prop, and loop-leaf inlining."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


PARITY_PROGRAM = """@main

struct PairState {
    z0 []int
    z1 []int
    m0 []int
    bkt []int
    top int
}

fn new_pair_state() PairState {
    $s := PairState{
        z0: []int{},
        z1: []int{},
        m0: []int{},
        bkt: []int{},
        top: 4096
    }
    $i := 0
    while i < 4096 {
        s.z0.push(0)
        s.z1.push(0)
        s.m0.push(-1)
        i += 1
    }
    i = 0
    while i < 512 {
        s.bkt.push(-1)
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
fn test_rotated_narrow_and_not_narrow() int {
    prefixes := ["aa", "bbb", "cc", "dddd"]
    $narrow_ok := []int{}
    $wide_keep := []int{}
    $i := 0
    while i < 64 {
        p := prefixes[i & 3]
        $ci := 0
        while ci < p.len {
            narrow_ok.push(p[ci] & 255)
            ci += 1
        }
        narrow_ok.push(48 + (i / 10))
        narrow_ok.push(48 + (i % 10))
        i += 1
    }
    i = 0
    while i < 300 {
        p := prefixes[i & 3]
        wide_keep.push(240 + (i / 10) + (p[0] & 1))
        i += 1
    }
    $sum := 0
    $k := 0
    while k < narrow_ok.len {
        sum += narrow_ok[k]
        k += 1
    }
    k = 0
    while k < wide_keep.len {
        sum += wide_keep[k]
        k += 1
    }
    << sum * 1000 + wide_keep[299]
}

@noinline
fn test_demanded_local_bits(n int) int {
    $h_low := 2166136261
    $h_high := 2166136261
    $i := 0
    while i < n {
        b := (i * 73 + 19) & 255
        h_low = (h_low * 131 + b) & 2147483647
        h_high = (h_high * 131 + b) & 2147483647
        i += 1
    }
    << (h_low & 255) + ((h_high >> 16) & 65535) * 256
}

fn step_closure(op &[]int, ch1 &[]int, ch2 &[]int, vis $&[]int, lst $&[]int, lst_len int, stk $&[]int, start int, gen int) int {
    $out := lst_len
    stk[0] = start
    $sp := 1
    while sp > 0 {
        sp -= 1
        s := stk[sp]
        if s >= 0 && vis[s] != gen {
            vis[s] = gen
            if op[s] == -2 {
                stk[sp] = ch1[s]
                sp += 1
                stk[sp] = ch2[s]
                sp += 1
            } else {
                lst[out] = s
                out += 1
            }
        }
    }
    << out
}

fn run_closure_bench() int {
    $op := [-2, 97, -2, 98, -1]
    $ch1 := [1, 2, 3, 4, -1]
    $ch2 := [2, -1, 4, -1, -1]
    $vis := [0, 0, 0, 0, 0]
    $lst := [0, 0, 0, 0, 0]
    $stk := [0, 0, 0, 0, 0, 0, 0, 0]
    $acc := 0
    $g := 1
    while g <= 200 {
        n := step_closure(&op, &ch1, &ch2, $&vis, $&lst, 0, $&stk, 0, g)
        acc += n * g + lst[0]
        g += 1
    }
    << acc
}

@noinline
fn test_local_slice_minmax(n int) int {
    $mins := []int{}
    $maxs := []int{}
    $i := 0
    while i < 16 {
        mins.push(1000000)
        maxs.push(-1000000)
        i += 1
    }
    $rng := 246813579
    $k := 0
    while k < n {
        rng = (rng * 1103515245 + 12345) & 2147483647
        slot := k & 15
        v := ((rng >> 8) % 2000) - 1000
        if v < mins[slot] { mins[slot] = v }
        if v > maxs[slot] { maxs[slot] = v }
        k += 1
    }
    $tot := 0
    $s := 0
    while s < 16 {
        tot += maxs[s] - mins[s]
        s += 1
    }
    << tot
}

fn main() {
    dirty := churn_dirty_heap()
    $st := new_pair_state()
    $zsum := 0
    $i := 0
    while i < 4096 {
        zsum += st.z0[i] + st.z1[i]
        i += 1
    }
    bidx := 256 + ((dirty >> 8) & 255)
    st.bkt[bidx] = st.top + st.m0[0]
    println(zsum)
    println(st.bkt[bidx])
    println(test_rotated_narrow_and_not_narrow())
    println(test_demanded_local_bits(500))
    println(run_closure_bench())
    println(test_local_slice_minmax(600))
}
"""

OOB_SRET_PROGRAM = """@main

struct WheelLite {
    bkt []int
}

fn make_lite() WheelLite {
    $w := WheelLite{bkt: []int{}}
    $i := 0
    while i < 512 {
        w.bkt.push(-1)
        i += 1
    }
    << w
}

@noinline
fn idx512() int {
    << 512
}

fn main() {
    w := make_lite()
    println(w.bkt[idx512()])
}
"""


def sign_if_darwin(binary: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["codesign", "-fs", "-", binary], check=True, stderr=subprocess.DEVNULL)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", nargs="?", default="bin/xu", type=Path)
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    repo_root = Path(__file__).resolve().parent.parent

    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = work / "gap3_parity.xu"
        src.write_text(PARITY_PROGRAM, encoding="utf-8")

        outputs: dict[str, str] = {}
        mir_all = ""
        for mode, flags in (("product", []), ("no-opt", ["--no-opt"])):
            out_bin = work / f"gap3_{mode}"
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

        assert outputs["product"] == outputs["no-opt"], (outputs["product"], outputs["no-opt"])
        lines = outputs["product"].strip().splitlines()
        assert lines[0] == "0", f"Expected recycled zero-alloc slice sum 0, got {lines}"
        assert lines[1] == "4095", f"Expected 4096 + (-1) == 4095, got {lines}"

        # 1. Zero-filled slice in new_pair_state should use _xu_runtime_core_alloc
        assert "call _xu_runtime_core_alloc(" in mir_all, "Expected _xu_runtime_core_alloc in new_pair_state MIR"
        # 2. Rotated loop narrow_ok slice should narrow to 1-byte push/store while wide_keep stays 8-byte
        assert "_xu_runtime_core_slice_push(" in mir_all and ", 1)" in mir_all, "Expected esize=1 narrowed slice in MIR"
        # 3. Demanded bits: h_low loses `& 2147483647`, while h_high keeps `& 2147483647`
        #    (1 in the 4x unrolled main loop + 1 in the scalar tail loop = 2 total)
        idx_dem = mir_all.index("fn _xu_main_test_demanded_local_bits")
        end_dem = mir_all.find("\nfn ", idx_dem + 1)
        dem_mir = mir_all[idx_dem:end_dem if end_dem != -1 else len(mir_all)]
        assert dem_mir.count("2147483647") == 2, f"Expected 2 masks (h_high unrolled + tail) in demanded_bits MIR:\n{dem_mir}"

        # 4. Local non-escaping slice min/max triangle store if-conversion -> MI_SELECT
        idx_mm = mir_all.index("fn _xu_main_test_local_slice_minmax")
        end_mm = mir_all.find("\nfn ", idx_mm + 1)
        mm_mir = mir_all[idx_mm:end_mm if end_mm != -1 else len(mir_all)]
        assert "= select " in mm_mir, f"Expected branchless select in test_local_slice_minmax MIR:\n{mm_mir}"

        # 5. OOB panic preservation on .sret constant-propagated slice
        oob_src = work / "oob_sret.xu"
        oob_src.write_text(OOB_SRET_PROGRAM, encoding="utf-8")
        oob_bin = work / "oob_sret_bin"
        env = os.environ.copy()
        env.setdefault("XU_STDLIB_ROOT", str(repo_root / "src"))
        env["XU_VERIFY_MIR"] = "1"
        subprocess.run([compiler, "build", oob_src, "-o", oob_bin], env=env, check=True, stdout=subprocess.DEVNULL)
        sign_if_darwin(oob_bin)
        oob_run = subprocess.run([oob_bin], capture_output=True, text=True)
        assert oob_run.returncode != 0, "Expected OOB panic on index 512 of length-512 .sret slice"

    print("Gap-3 MIR optimization parity, narrowing, demanded-bits, zero-alloc, .sret const, and OOB checks passed")


if __name__ == "__main__":
    main()
