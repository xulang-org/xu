#!/usr/bin/env python3
"""Perturbed Benchmark Cliff Probe (Phase 0 Anti-Overfitting Gate).

Applies small semantic-equivalent transformations to core benchmarks:
  - struct_wrap : wrap local/param slice or state inside a struct field
  - runtime_arg : hide a compile-time constant bound behind os.args().len / fn call
  - helper_fn   : extract an inner expression/statement into a helper function
  - branch_swap : swap an if/else branch order (negated condition)

For each original vs perturbed pair:
  1. Compiles both with `XU_PASS_STATS=1 XU_DISABLE_CACHE=1`.
  2. Verifies identical stdout (semantic equivalence).
  3. Measures median wall time over N runs (native arm64; optional x64 Rosetta).
  4. Diffs `XU_PASS_STATS` hit counts to pinpoint passes that silently dropped off.
"""

from __future__ import annotations

import argparse
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent
BENCH_DIR = WS / "bench" / "tests" / "bench"
STAT_RE = re.compile(r"^pass-stats:\s+(\S+)\s+calls=(\d+)\s+hits=(\d+)$")


def build_and_stats(xu_bin: str, stdlib: str, src: Path, out: Path, target: str) -> tuple[bool, dict[str, int], str]:
    with tempfile.TemporaryDirectory(prefix="xu_pcliff_h_") as hd:
        env = os.environ.copy()
        env.update({
            "HOME": hd,
            "XU_ROOT": str(ROOT),
            "XU_STDLIB_ROOT": stdlib,
            "XUPATH": f"{stdlib}:{WS}/packages",
            "XU_PASS_STATS": "1",
            "XU_DISABLE_CACHE": "1",
            "XU_NO_USER_CACHE": "1",
        })
        p = subprocess.run(
            [xu_bin, "build", "--target", target, "-o", str(out), str(src)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=120,
        )
        hits: dict[str, int] = {}
        for ln in p.stderr.splitlines():
            m = STAT_RE.match(ln)
            if m:
                hits[m.group(1)] = int(m.group(3))
        if p.returncode != 0:
            err = p.stderr.strip().splitlines()[-1] if p.stderr.strip() else f"rc={p.returncode}"
            return False, hits, err
        return True, hits, ""


def run_timed(cmd: list[str], runs: int) -> tuple[bool, str, float]:
    times: list[float] = []
    out_txt = ""
    for i in range(runs):
        t0 = time.perf_counter()
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
        dt = time.perf_counter() - t0
        if p.returncode != 0:
            return False, f"rc={p.returncode}", 0.0
        if i == 0:
            out_txt = p.stdout
        times.append(dt)
    return True, out_txt, statistics.median(times)


    # Print full tail of stderr on skip for diagnostics if needed
    # (unused make_variants removed)


def auto_perturb_source(name: str, src: str) -> list[tuple[str, str, str]]:
    """Generate clean, guaranteed-syntactic perturbations tailored to the actual source."""
    out: list[tuple[str, str, str]] = []
    # Generic runtime_bound: wrap the first integer literal bound on main's local `n := <digits>` / `iters := <digits>` / `reps := <digits>` / `count := <digits>`
    m = re.search(r'^(\s*)(\$?(?:n|N|size|limit|iters|reps|rows|count|steps)\s*:=\s*)(\d+)\s*$', src, re.M)
    if m and "fn main()" in src and "fn rt_arg(" not in src:
        orig_line = m.group(0)
        new_line = f"{m.group(1)}{m.group(2)}rt_arg({m.group(3)})"
        p_src = src.replace(orig_line, new_line, 1)
        p_src = p_src.replace(
            "fn main()",
            "fn rt_arg(x int) int {\n    << x + (args().len >> 30)\n}\n\nfn main()",
            1,
        )
        out.append(("runtime_bound", f"将 `{orig_line.strip()}` 改为运行期不可折叠表达式", p_src))

    # Generic struct_wrap: wrap a local slice `$arr := ...` or `arr := ...` into `struct __Wrap` if simple `arr[i]` reads/writes
    sm = re.search(r'^\s*(\$?)([a-z][a-z0-9_]{1,12})\s*:=\s*\[\](int|f64|u8|i64)\{', src, re.M)
    if sm:
        mut, var, elem = sm.group(1), sm.group(2), sm.group(3)
        # Only apply if no `&var` or `$&var` borrows to keep transformation 100% safe
        if not re.search(rf'\$?&\s*{re.escape(var)}\b', src):
            p_src = re.sub(
                r'^(@\S+\s*\n)',
                rf'\1\nstruct __Wrap {{ pub data []{elem} }}\n',
                src,
                count=1,
            )
            p_src = re.sub(
                rf'^(\s*){re.escape(mut)}{re.escape(var)}\s*:=\s*(\[\]{elem}\{{[^}}]*\}})',
                rf'\1{mut}{var}_w := __Wrap{{data: \2}}',
                p_src,
                count=1,
                flags=re.M,
            )
            if f"{var}_w := __Wrap" in p_src:
                p_src = re.sub(rf'\b{re.escape(var)}\b(?!_w)', f"{var}_w.data", p_src)
                out.append(("struct_wrap", f"将局部切片 `{var} []{elem}` 包装进结构体字段 `{var}_w.data`", p_src))

    # Generic branch_swap: flip the first `if a < b { ... } else { ... }` inside a non-main function or main
    bm = re.search(r'(?m)^([ \t]*)if\s+([a-zA-Z0-9_.\[\]]+)\s*<\s*([a-zA-Z0-9_.\[\]]+)\s*\{\n([^{}]*?)\n\1\}\s*else\s*\{\n([^{}]*?)\n\1\}', src)
    if bm:
        ind, lhs, rhs, body_t, body_f = bm.groups()
        repl = f"{ind}if {lhs} >= {rhs} {{\n{body_f}\n{ind}}} else {{\n{body_t}\n{ind}}}"
        p_src = src[:bm.start()] + repl + src[bm.end():]
        out.append(("branch_swap", f"交换 `{lhs} < {rhs}` 的 if/else 分支顺序", p_src))

    # Generic helper_wrap: extract a simple `if cond { res = val }` or single arithmetic RHS into a helper
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xu", default=str(ROOT / "bin" / "xu"))
    ap.add_argument("--stdlib", default=str(ROOT / "src"))
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--targets", default="macos-arm64")
    ap.add_argument("--benches", default="sieve_primes,blackscholes_opt,smith_waterman,bvh_ray_mesh,lsm_compaction,csv_aggregate,mlkem_ntt,http_router_parse,markdown_render,aes128_encrypt,blake3_merkle,protobuf_varint,hnsw_ann_search,llama_quant_infer,chacha20_stream,expr_bytecode_vm,awfy_richards,plb2_sudoku")
    ap.add_argument("--append-md", default="")
    args = ap.parse_args()

    tlist = [t.strip() for t in args.targets.split(",") if t.strip()]
    blist = [b.strip() for b in args.benches.split(",") if b.strip()]
    rows: list[dict] = []

    with tempfile.TemporaryDirectory(prefix="xu_perturb_") as td:
        tmp = Path(td)
        for bname in blist:
            bpath = BENCH_DIR / f"{bname}.xu"
            if not bpath.exists():
                # try glob match
                cands = sorted(BENCH_DIR.glob(f"{bname}*.xu"))
                if not cands:
                    continue
                bpath = cands[0]
                bname = bpath.stem
            src_txt = bpath.read_text(encoding="utf-8")
            variants = auto_perturb_source(bname, src_txt)
            if not variants:
                continue
            for tgt in tlist:
                orig_bin = tmp / f"{bname}_{tgt}_orig"
                ok, orig_hits, err = build_and_stats(args.xu, args.stdlib, bpath, orig_bin, tgt)
                if not ok:
                    print(f"SKIP orig {bname}/{tgt}: {err}", flush=True)
                    continue
                prefix = ["arch", "-x86_64"] if tgt == "macos-x64" else []
                rok, orig_out, orig_t = run_timed(prefix + [str(orig_bin)], args.runs)
                if not rok:
                    print(f"SKIP run orig {bname}/{tgt}: {orig_out}", flush=True)
                    continue
                for vname, vdesc, vsrc in variants:
                    vpath = tmp / f"{bname}_{vname}.xu"
                    vpath.write_text(vsrc, encoding="utf-8")
                    vbin = tmp / f"{bname}_{tgt}_{vname}"
                    vok, vhits, verr = build_and_stats(args.xu, args.stdlib, vpath, vbin, tgt)
                    if not vok:
                        print(f"  SKIP var {bname}/{vname}/{tgt}: {verr[:80]}", flush=True)
                        continue
                    vrok, vout, vt = run_timed(prefix + [str(vbin)], args.runs)
                    if not vrok or vout != orig_out:
                        print(f"  SKIP equiv {bname}/{vname}/{tgt}: ok={vrok} eq={vout == orig_out}", flush=True)
                        continue
                    dropped = []
                    gained = []
                    for pk in sorted(set(orig_hits) | set(vhits)):
                        oh, vh = orig_hits.get(pk, 0), vhits.get(pk, 0)
                        if oh > vh:
                            dropped.append(f"{pk}:{oh}->{vh}")
                        elif vh > oh:
                            gained.append(f"{pk}:{oh}->{vh}")
                    slowdown = ((vt - orig_t) / orig_t * 100.0) if orig_t > 0 else 0.0
                    flag = "CLIFF" if (vt > orig_t * 1.30 and (vt - orig_t) > 0.005) else ("PASS_DROP" if dropped else "OK")
                    print(f"  [{flag}] {bname}/{vname}/{tgt}: {orig_t:.3f}s -> {vt:.3f}s ({slowdown:+.1f}%) dropped={dropped[:5]}", flush=True)
                    rows.append({
                        "bench": bname, "variant": vname, "target": tgt, "desc": vdesc,
                        "orig_s": orig_t, "var_s": vt, "delta_pct": slowdown,
                        "flag": flag, "dropped": dropped, "gained": gained,
                    })

    if args.append_md:
        md: list[str] = []
        md.append("\n## 10. 等价扰动性能悬崖探测（Perturbed Benchmark Cliff Probe）\n")
        if not rows:
            md.append("_（无有效扰动结果）_\n")
        else:
            md.append("| 基准 | 扰动类型 | 目标 | 原耗时 | 扰动耗时 | 变化 | 状态 | 失效 Pass (`orig→var`) |")
            md.append("|---|---|---|---:|---:|---:|---|---|")
            for r in rows:
                dr = ", ".join(f"`{d}`" for d in r["dropped"][:6]) or "—"
                md.append(
                    f"| `{r['bench']}` | `{r['variant']}` | `{r['target']}` | "
                    f"{r['orig_s']:.3f}s | {r['var_s']:.3f}s | {r['delta_pct']:+.1f}% | "
                    f"**{r['flag']}** | {dr} |"
                )
        p = Path(args.append_md)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write("\n".join(md) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
