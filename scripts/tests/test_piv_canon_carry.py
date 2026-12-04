#!/usr/bin/env python3
"""Verify canonical .piv coalescing across distributed base+(inv<<s) and wide stencil offsets."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


PROGRAM = """@main

@noinline
fn sor_step(n int, iters int) int {
    $g := []f64{}
    $idx := 0
    while idx < n * n {
        g.push(f64((idx * 17 + 5) & 255) * 0.125)
        idx += 1
    }
    omega := 1.25
    omega_over_four := omega * 0.25
    one_minus_omega := 1.0 - omega
    $p := 0
    while p < iters {
        $i := 1
        while i < n - 1 {
            row := i * n
            up := (i - 1) * n
            dn := (i + 1) * n
            $j := 1
            while j < n - 1 {
                g[row + j] = omega_over_four * (g[up + j] + g[dn + j] + g[row + j - 1] + g[row + j + 1]) + one_minus_omega * g[row + j]
                j += 1
            }
            i += 1
        }
        p += 1
    }
    $acc := 0.0
    idx = 0
    while idx < n * n {
        acc += g[idx]
        idx += 1
    }
    << int(acc * 1000.0)
}

@noinline
fn wide_stencil_512() int {
    w := 512
    h := 8
    total := w * h
    $img := []int{}
    $blur := []int{}
    $i := 0
    while i < total {
        img.push((i * 31 + 7) & 255)
        blur.push(0)
        i += 1
    }
    $y := 1
    while y < h - 1 {
        row := y * w
        $x := 1
        while x < w - 1 {
            idx := row + x
            s := img[idx - w - 1] + 2 * img[idx - w] + img[idx - w + 1] + 2 * img[idx - 1] + 4 * img[idx] + 2 * img[idx + 1] + img[idx + w - 1] + 2 * img[idx + w] + img[idx + w + 1]
            blur[idx] = s >> 4
            x += 1
        }
        y += 1
    }
    $ck := 0
    i = 0
    while i < total {
        ck = (ck * 131 + blur[i]) % 1000000007
        i += 1
    }
    << ck
}

@noinline
fn sor_const_n(iters int) int {
    n := 32
    $g := []f64{}
    $idx := 0
    while idx < n * n {
        g.push(f64((idx * 17 + 5) & 255) * 0.125)
        idx += 1
    }
    omega := 1.25
    omega_over_four := omega * 0.25
    one_minus_omega := 1.0 - omega
    $p := 0
    while p < iters {
        $i := 1
        while i < n - 1 {
            row := i * n
            up := (i - 1) * n
            dn := (i + 1) * n
            $j := 1
            while j < n - 1 {
                g[row + j] = omega_over_four * (g[up + j] + g[dn + j] + g[row + j - 1] + g[row + j + 1]) + one_minus_omega * g[row + j]
                j += 1
            }
            i += 1
        }
        p += 1
    }
    $acc := 0.0
    idx = 0
    while idx < n * n {
        acc += g[idx]
        idx += 1
    }
    << int(acc * 1000.0)
}

fn main() {
    println(sor_const_n(12))
    println(sor_step(32, 12))
    println(sor_step(33, 12))
    println(wide_stencil_512())
}
"""


def sign_if_darwin(binary: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["codesign", "-fs", "-", binary], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    compiler = args.compiler.resolve()

    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = work / "piv_canon_carry.xu"
        src.write_text(PROGRAM, encoding="utf-8")

        outputs: dict[str, str] = {}
        mir_sor = ""
        for mode, flags in (("product", []), ("no-opt", ["--no-opt"])):
            out_bin = work / mode
            env = os.environ.copy()
            if mode == "product":
                env["XU_DUMP_MIR"] = "sor_const_n"
            proc = subprocess.run(
                [compiler, "build", *flags, src, "-o", out_bin],
                env=env,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            )
            if mode == "product":
                mir_sor = proc.stdout
            sign_if_darwin(out_bin)
            outputs[mode] = subprocess.check_output([out_bin], text=True)

        assert outputs["product"] == outputs["no-opt"], outputs
        assert "(.lc)" in mir_sor, f"Expected loop-carried .lc register forwarding in sor_step MIR:\n{mir_sor}"

    print("Canonical .piv coalescing & SOR loop-carry forwarding checks passed")


if __name__ == "__main__":
    main()
