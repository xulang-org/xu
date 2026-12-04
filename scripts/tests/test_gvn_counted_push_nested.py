#!/usr/bin/env python3
"""Verify GVN counted-loop slice.push length inference across nested loops."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


PROGRAM = """@main

@noinline
fn nested_mid_push_3d(cen &[]f64, cos_t &[]f64) int {
    $tmp := []f64{}
    for y in 0:32 {
        row_o := y * 32
        for u in 0:8 {
            $sum := 0.0
            cu := u * 32
            for x in 0:32 {
                sum = sum + cen[row_o + x] * cos_t[cu + x]
            }
            tmp.push(sum)
        }
    }
    $acc := 0.0
    for i in 1:256 {
        acc = acc + tmp[i]
    }
    << tmp.len * 100000 + int(acc)
}

@noinline
fn nested_inner_push_2d(tmp &[]f64, cos_t &[]f64) int {
    $dct := []f64{}
    for v in 0:8 {
        cv := v * 32
        for u in 0:8 {
            $sum := 0.0
            for y in 0:32 {
                sum = sum + tmp[y * 8 + u] * cos_t[cv + y]
            }
            dct.push(sum)
        }
    }
    $acc := 0.0
    for i in 1:64 {
        acc = acc + dct[i]
    }
    << dct.len * 1000000 + int(acc)
}

@noinline
fn outer_push_with_readonly_inner(cen &[]f64) int {
    $out := []f64{}
    for y in 0:32 {
        row_o := y * 32
        $sum := 0.0
        for x in 0:32 {
            sum = sum + cen[row_o + x]
        }
        out.push(sum)
    }
    << out.len
}

@noinline
fn inner_cycle_bridges_zero_and_one_push(n_bias int) int {
    $out := []int{}
    for i in 0:16 {
        $phase := i & 1
        $steps := 0
        if phase == 0 {
            out.push(i + n_bias)
        }
        while steps < 2 {
            steps += 1
        }
    }
    << out.len
}

fn main() {
    $cen := []f64{}
    for i in 0:1024 { cen.push(1.0) }
    $cos_t := []f64{}
    for i in 0:256 { cos_t.push(1.0) }
    println(nested_mid_push_3d(&cen, &cos_t))

    $tmp := []f64{}
    for i in 0:256 { tmp.push(2.0) }
    println(nested_inner_push_2d(&tmp, &cos_t))

    println(outer_push_with_readonly_inner(&cen))
    println(inner_cycle_bridges_zero_and_one_push(3))
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    expected_out = "25608160\n64004032\n32\n8\n"
    with TemporaryDirectory() as work:
        source = Path(work) / "nested_push.xu"
        source.write_text(PROGRAM)
        for mode, options in (("product", []), ("no-opt", ["--no-opt"])):
            binary = Path(work) / mode
            env = os.environ.copy()
            if mode == "product":
                env["XU_DUMP_MIR"] = "outer_push_with_readonly_inner"
            run = subprocess.run(
                [args.compiler.resolve(), "build", *options, source, "-o", binary],
                env=env,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            )
            if mode == "product":
                assert re.search(r"(?m)^\s*ret 32\s*$", run.stdout), run.stdout
            if sys.platform == "darwin":
                subprocess.run(["codesign", "-fs", "-", binary], check=True)
            actual = subprocess.check_output([binary], text=True)
            assert actual == expected_out, (mode, actual, expected_out)
    print("GVN counted-loop nested slice.push checks passed")


if __name__ == "__main__":
    main()
