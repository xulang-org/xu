#!/usr/bin/env python3
"""Verify loop BCE and slow-path panic safety when GVN folds slice.len to a constant."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


FAST_PROGRAM = """@main

@noinline
fn matmul_const_len(limit int) int {
    n := 16
    $a := []int{}
    $b := []int{}
    $c := []int{}
    $t := 0
    while t < 256 {
        a.push(0)
        b.push(0)
        c.push(0)
        t += 1
    }
    $i := 0
    while i < n {
        $j := 0
        while j < n {
            a[i * n + j] = (i * 31 + j * 7) & 63
            b[i * n + j] = (i * 17 + j * 13) & 63
            j += 1
        }
        i += 1
    }
    i = 0
    while i < n {
        $k := 0
        while k < n {
            aik := a[i * n + k]
            $j := 0
            while j < limit {
                c[i * n + j] += aik * b[k * n + j]
                j += 1
            }
            k += 1
        }
        i += 1
    }
    $s := 0
    t = 0
    while t < 256 {
        s += c[t]
        t += 1
    }
    << s
}

@noinline
fn sor_const_len(n int) int {
    $g := []int{}
    $t := 0
    while t < 256 {
        g.push(t + 1)
        t += 1
    }
    $i := 1
    while i < n - 1 {
        row := i * n
        up := (i - 1) * n
        dn := (i + 1) * n
        $j := 1
        while j < n - 1 {
            g[row + j] = (g[up + j] + g[dn + j] + g[row + j - 1] + g[row + j + 1]) >> 2
            j += 1
        }
        i += 1
    }
    << g[n + 1] + g[(n - 2) * n + (n - 2)]
}

@noinline
fn dp_inclusive_const_len(la int, lb int) int {
    $a := []int{}
    $b := []int{}
    $i := 0
    while i < 64 {
        a.push((i * 5 + 1) & 7)
        b.push((i * 3 + 2) & 7)
        i += 1
    }
    $dp := []int{}
    i = 0
    while i < 128 {
        dp.push(0)
        i += 1
    }
    $j := 0
    while j <= lb {
        dp[j] = j
        j += 1
    }
    i = 1
    while i <= la {
        cur_off := (i & 1) * 64
        prev_off := 64 - cur_off
        dp[cur_off] = i
        ai := a[i - 1]
        j = 1
        while j <= lb {
            $cost := 1
            if ai == b[j - 1] {
                cost = 0
            }
            d1 := dp[prev_off + j] + 1
            d2 := dp[cur_off + j - 1] + 1
            d3 := dp[prev_off + j - 1] + cost
            $best := d1
            if d2 < best { best = d2 }
            if d3 < best { best = d3 }
            dp[cur_off + j] = best
            j += 1
        }
        i += 1
    }
    << dp[(la & 1) * 64 + lb]
}

@noinline
fn binsearch_const_len(hi_init int, target int) int {
    $arr := []int{}
    $i := 0
    while i < 64 {
        arr.push(i * 3)
        i += 1
    }
    $lo := 0
    $hi := hi_init
    while lo < hi {
        mid := lo + ((hi - lo) >> 1)
        if arr[mid] < target {
            lo = mid + 1
        } else {
            hi = mid
        }
    }
    << lo
}

fn main() {
    println(matmul_const_len(16))
    println(sor_const_len(16))
    println(dp_inclusive_const_len(40, 44))
    println(binsearch_const_len(64, 93))
}
"""

OOB_CASES = [
    ("matmul_oob", FAST_PROGRAM.replace("println(matmul_const_len(16))", "println(matmul_const_len(17))")),
    ("sor_oob", FAST_PROGRAM.replace("println(sor_const_len(16))", "println(sor_const_len(18))")),
    ("dp_oob", FAST_PROGRAM.replace("println(dp_inclusive_const_len(40, 44))", "println(dp_inclusive_const_len(40, 65))")),
    ("binsearch_oob", FAST_PROGRAM.replace("println(binsearch_const_len(64, 93))", "println(binsearch_const_len(80, 300))")),
]


def sign_if_darwin(binary: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["codesign", "-fs", "-", binary], check=True)


def count_loop_bounds_checks(mir: str) -> int:
    """Count remaining `; bounds` instructions inside cloned fast-path loops."""
    blocks: dict[int, tuple[list[str], list[int]]] = {}
    cur_b = -1
    for raw in mir.splitlines():
        line = raw.strip()
        if line.startswith("bb") and line.endswith(":"):
            cur_b = int(line[2:-1])
            blocks[cur_b] = ([], [])
        elif cur_b >= 0 and line:
            blocks[cur_b][0].append(line)
            if line.startswith("jump bb"):
                blocks[cur_b][1].append(int(line.split("bb", 1)[1]))
            elif line.startswith("br "):
                parts = [p.strip() for p in line.split(",")]
                for p in parts[1:]:
                    if p.startswith("bb"):
                        blocks[cur_b][1].append(int(p[2:]))
    # In matmul_const_len(16), the cloned inner loop is a self-looping single block (succ contains itself).
    self_loops = [
        b for b, (ins, succs) in blocks.items()
        if b in succs and any("mul " in s for s in ins)
    ]
    assert self_loops, f"Expected single-block inner matmul fast loop in MIR:\n{mir}"
    for b in self_loops:
        for ins in blocks[b][0]:
            assert "; bounds" not in ins, f"Unexpected bounds check in fast loop bb{b}:\n{mir}"
    return len(self_loops)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    compiler = args.compiler.resolve()

    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = work / "const_len_bce.xu"
        src.write_text(FAST_PROGRAM, encoding="utf-8")

        outputs: dict[str, str] = {}
        for mode, flags in (("product", []), ("no-opt", ["--no-opt"])):
            out_bin = work / mode
            env = os.environ.copy()
            if mode == "product":
                env["XU_DUMP_MIR"] = "matmul_const_len"
            proc = subprocess.run(
                [compiler, "build", *flags, src, "-o", out_bin],
                env=env,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            )
            if mode == "product":
                count_loop_bounds_checks(proc.stdout)
            sign_if_darwin(out_bin)
            outputs[mode] = subprocess.check_output([out_bin], text=True)

        assert outputs["product"] == outputs["no-opt"], outputs

        for name, code in OOB_CASES:
            oob_src = work / f"{name}.xu"
            oob_bin = work / name
            oob_src.write_text(code, encoding="utf-8")
            subprocess.run([compiler, "build", oob_src, "-o", oob_bin], check=True, stdout=subprocess.DEVNULL)
            sign_if_darwin(oob_bin)
            res = subprocess.run([oob_bin], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            assert res.returncode != 0, f"{name} should have panicked on out-of-bounds access"

    print("Constant-length slice loop BCE & OOB slow-path checks passed")


if __name__ == "__main__":
    main()
