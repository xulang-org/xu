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
import json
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


def run_interleaved(orig_cmd: list[str], var_cmd: list[str], runs: int) -> tuple[bool, bool, str, str, float, float]:
    orig_times: list[float] = []
    var_times: list[float] = []
    orig_out = ""
    var_out = ""
    for i in range(runs):
        pair = [(0, orig_cmd), (1, var_cmd)] if (i % 2 == 0) else [(1, var_cmd), (0, orig_cmd)]
        for kind, cmd in pair:
            t0 = time.perf_counter()
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
            dt = time.perf_counter() - t0
            if p.returncode != 0:
                if kind == 0:
                    return False, True, f"rc={p.returncode}", "", 0.0, 0.0
                return True, False, orig_out, f"rc={p.returncode}", 0.0, 0.0
            if kind == 0:
                if not orig_out:
                    orig_out = p.stdout
                orig_times.append(dt)
            else:
                if not var_out:
                    var_out = p.stdout
                var_times.append(dt)
    return True, True, orig_out, var_out, statistics.median(orig_times), statistics.median(var_times)


def _find_enclosing_fn_span(src: str, pos: int) -> tuple[int, int, str] | None:
    """Return (fn_start, fn_end_exclusive, fn_header) for the top-level fn enclosing pos."""
    fn_matches = list(re.finditer(r'(?m)^fn\s+[a-zA-Z_][a-zA-Z0-9_]*\s*\([^)]*\)[^{]*\{', src))
    for m in reversed(fn_matches):
        if m.start() > pos:
            continue
        depth = 0
        i = m.end() - 1
        in_str = False
        esc = False
        n = len(src)
        while i < n:
            ch = src[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "/" and i + 1 < n and src[i + 1] == "/":
                nl = src.find("\n", i)
                i = n if nl == -1 else nl
                continue
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    if pos < i:
                        return (m.start(), i + 1, m.group(0))
                    break
            i += 1
    return None


def _collect_scalar_types(fn_header: str, fn_body: str) -> dict[str, str]:
    types: dict[str, str] = {}
    slice_elem_types: dict[str, str] = {}
    pm = re.search(r'\(([^)]*)\)', fn_header)
    if pm:
        for part in pm.group(1).split(","):
            toks = part.strip().split()
            if len(toks) == 2 and toks[1] in ("int", "f64"):
                types[toks[0]] = toks[1]
            elif len(toks) >= 2:
                sm = re.search(r'\[\](int|f64)\b', part)
                if sm:
                    slice_elem_types[toks[0]] = sm.group(1)
    for lm in re.finditer(r'(?m)^\s*\$?([a-zA-Z_][a-zA-Z0-9_]*)\s*:=\s*\[\](int|f64)\{', fn_body):
        slice_elem_types[lm.group(1)] = lm.group(2)
    for fm in re.finditer(r'(?m)^\s*for\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+in\s+', fn_body):
        types[fm.group(1)] = "int"
    for lm in re.finditer(r'(?m)^\s*\$?([a-zA-Z_][a-zA-Z0-9_]*)\s*:=\s*([^/\n]+)', fn_body):
        nm, rhs = lm.group(1), lm.group(2).strip()
        if re.fullmatch(r'-?\d+', rhs):
            types[nm] = "int"
        elif re.fullmatch(r'-?\d+\.\d+', rhs):
            types[nm] = "f64"
        else:
            im = re.fullmatch(r'([a-zA-Z_][a-zA-Z0-9_]*)\[[^\]]+\]', rhs)
            if im and im.group(1) in slice_elem_types:
                types[nm] = slice_elem_types[im.group(1)]
    return types


def builtin_corpus() -> list[tuple[str, str]]:
    """Self-contained pure-Xu benchmarks (~15-40ms each on arm64) for standalone CI gating."""
    return [
        (
            "builtin_slice_sum",
            "@main\n\n"
            "fn main() int {\n"
            "    n := 250000\n"
            "    $arr := []int{}\n"
            "    for i in 0:n {\n"
            "        arr.push((i * 31 + 7) & 1023)\n"
            "    }\n"
            "    $acc := 0\n"
            "    for rep in 0:24 {\n"
            "        for i in 0:arr.len {\n"
            "            v := arr[i]\n"
            "            acc += v\n"
            "        }\n"
            "        acc = acc ^ rep\n"
            "    }\n"
            "    println(str(acc))\n"
            "    << 0\n"
            "}\n",
        ),
        (
            "builtin_branch_filter",
            "@main\n\n"
            "fn main() int {\n"
            "    n := 200000\n"
            "    $arr := []int{}\n"
            "    for i in 0:n {\n"
            "        arr.push((i * 17 + 13) % 997)\n"
            "    }\n"
            "    $acc := 0\n"
            "    for rep in 0:24 {\n"
            "        for i in 0:arr.len {\n"
            "            x := arr[i]\n"
            "            if x < 500 {\n"
            "                acc += x * 3\n"
            "            } else {\n"
            "                acc += x - 11\n"
            "            }\n"
            "        }\n"
            "        acc = acc + rep\n"
            "    }\n"
            "    println(str(acc))\n"
            "    << 0\n"
            "}\n",
        ),
        (
            "builtin_stencil_1d",
            "@main\n\n"
            "fn main() int {\n"
            "    n := 120000\n"
            "    $buf := []int{}\n"
            "    for i in 0:n {\n"
            "        buf.push((i * 13 + 5) & 255)\n"
            "    }\n"
            "    $acc := 0\n"
            "    for rep in 0:30 {\n"
            "        for i in 1:buf.len - 1 {\n"
            "            acc += buf[i - 1] + buf[i] * 2 + buf[i + 1]\n"
            "        }\n"
            "        buf[rep % (n - 2) + 1] = acc & 255\n"
            "    }\n"
            "    println(str(acc))\n"
            "    << 0\n"
            "}\n",
        ),
        (
            "builtin_affine_mix",
            "@main\n\n"
            "fn main() int {\n"
            "    n := 2500000\n"
            "    $acc := 1\n"
            "    $x := 17\n"
            "    for i in 0:n {\n"
            "        q := i / 7\n"
            "        if q < 100000 {\n"
            "            acc += x\n"
            "        } else {\n"
            "            acc -= x\n"
            "        }\n"
            "        x = (x * 5 + q) & 65535\n"
            "    }\n"
            "    println(str(acc))\n"
            "    << 0\n"
            "}\n",
        ),
    ]


def auto_perturb_source(name: str, src: str) -> list[tuple[str, str, str]]:
    """Generate clean, syntactic semantic-equivalent perturbations tailored to the source."""
    out: list[tuple[str, str, str]] = []
    # 1. runtime_bound: wrap the first integer literal bound on a local count/limit variable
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

    # 2. struct_wrap: scope strictly to the enclosing function body and avoid member/key/fn collisions
    sm = re.search(r'(?m)^([ \t]*)(\$?)([a-z][a-z0-9_]{1,12})\s*:=\s*\[\](int|f64|u8|i64)\{[^}\n]*\}', src)
    if sm and "struct __Wrap" not in src:
        indent, mut, var, elem = sm.group(1), sm.group(2), sm.group(3), sm.group(4)
        span = _find_enclosing_fn_span(src, sm.start())
        if span is not None:
            fn_start, fn_end, _ = span
            fn_body = src[fn_start:fn_end]
            if not re.search(rf'\$?&\s*{re.escape(var)}\b', fn_body):
                decl_re = re.compile(
                    rf'(?m)^([ \t]*){re.escape(mut)}{re.escape(var)}\s*:=\s*(\[\]{elem}\{{[^}}\n]*\}})'
                )
                new_body, cnt = decl_re.subn(rf'\1{mut}{var}_w := __Wrap{{data: \2}}', fn_body, count=1)
                if cnt == 1:
                    # Rewrite standalone variable references inside this function only, skipping
                    # member accesses (`.var`), struct field keys (`var:`), and `var_w`.
                    var_use_re = re.compile(rf'(?<![.\w]){re.escape(var)}(?!(?:_w\b|\s*:|\w))')
                    lines_out = []
                    for idx, ln in enumerate(new_body.splitlines(keepends=True)):
                        if f"{var}_w := __Wrap" in ln:
                            lines_out.append(ln)
                        elif ln.lstrip().startswith("//") or ln.lstrip().startswith("fn "):
                            lines_out.append(ln)
                        else:
                            lines_out.append(var_use_re.sub(f"{var}_w.data", ln))
                    p_src = src[:fn_start] + "".join(lines_out) + src[fn_end:]
                    p_src = re.sub(
                        r'^(@\S+\s*\n)',
                        rf'\1\nstruct __Wrap {{ pub data []{elem} }}\n',
                        p_src,
                        count=1,
                    )
                    out.append(("struct_wrap", f"将局部切片 `{var} []{elem}` 包装进结构体字段 `{var}_w.data`", p_src))

    # 3. branch_swap: flip the first simple `if a < b { ... } else { ... }`
    bm = re.search(r'(?m)^([ \t]*)if\s+([a-zA-Z0-9_.\[\]]+)\s*<\s*([a-zA-Z0-9_.\[\]]+)\s*\{\n([^{}]*?)\n\1\}\s*else\s*\{\n([^{}]*?)\n\1\}', src)
    if bm:
        ind, lhs, rhs, body_t, body_f = bm.groups()
        repl = f"{ind}if {lhs} >= {rhs} {{\n{body_f}\n{ind}}} else {{\n{body_t}\n{ind}}}"
        p_src = src[:bm.start()] + repl + src[bm.end():]
        out.append(("branch_swap", f"交换 `{lhs} < {rhs}` 的 if/else 分支顺序", p_src))

    # 4. helper_fn: extract a pure scalar loop update into a top-level helper function
    if "fn pert_step_fn(" not in src:
        hm = re.search(r'(?m)^([ \t]{8,})([a-zA-Z_][a-zA-Z0-9_]*)\s*([+\-*^])=\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*$', src)
        if hm:
            ind, lhs, op, rhs = hm.groups()
            span = _find_enclosing_fn_span(src, hm.start())
            if span is not None:
                fn_start, fn_end, fn_hdr = span
                types = _collect_scalar_types(fn_hdr, src[fn_start:fn_end])
                lhs_ty = types.get(lhs)
                rhs_ty = types.get(rhs)
                if lhs_ty in ("int", "f64") and lhs_ty == rhs_ty and not (lhs_ty == "f64" and op == "^"):
                    helper = f"fn pert_step_fn(a {lhs_ty}, b {lhs_ty}) {lhs_ty} {{\n    << a {op} b\n}}\n\n"
                    p_src = src[:hm.start()] + f"{ind}{lhs} = pert_step_fn({lhs}, {rhs})" + src[hm.end():]
                    p_src = p_src[:fn_start] + helper + p_src[fn_start:]
                    out.append(("helper_fn", f"将 `{lhs} {op}= {rhs}` 提取为辅助函数 `pert_step_fn`", p_src))

    return out


def evaluate_cliff_gate(
    rows: list[dict],
    equiv_failures: list[str],
    baseline: dict,
) -> list[str]:
    """Fail closed on equivalence mismatches, zero pairs, or unallowlisted confirmed cliffs."""
    failures: list[str] = []
    if equiv_failures:
        failures.append(f"semantic equivalence mismatch/crash: {equiv_failures}")
    if not rows:
        failures.append("no valid perturbation pairs executed")
        return failures
    known = set(baseline.get("known_cliffs", []))
    for r in rows:
        if r["flag"] == "CLIFF":
            key = f"{r['bench']}/{r['variant']}/{r['target']}"
            if key not in known:
                failures.append(
                    f"confirmed CLIFF {key}: {r['orig_s']:.3f}s -> {r['var_s']:.3f}s "
                    f"({r['delta_pct']:+.1f}%) dropped={r['dropped'][:5]}"
                )
    return failures


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xu", default=str(ROOT / "bin" / "xu"))
    ap.add_argument("--stdlib", default=str(ROOT / "src"))
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--retry-runs", type=int, default=9)
    ap.add_argument("--max-slowdown", type=float, default=0.30)
    ap.add_argument("--min-delta-s", type=float, default=0.005)
    ap.add_argument("--targets", default="macos-arm64")
    ap.add_argument("--corpus", choices=("auto", "bench", "builtin"), default="auto")
    ap.add_argument("--benches", default="sieve_primes,blackscholes_opt,smith_waterman,bvh_ray_mesh,lsm_compaction,csv_aggregate,mlkem_ntt,http_router_parse,markdown_render,aes128_encrypt,blake3_merkle,protobuf_varint,hnsw_ann_search,llama_quant_infer,chacha20_stream,expr_bytecode_vm,awfy_richards,plb2_sudoku")
    ap.add_argument("--baseline", default=str(ROOT / "scripts" / "anti_overfit_baseline.json"))
    ap.add_argument("--gate", action="store_true", help="Fail closed on confirmed cliffs or equivalence errors.")
    ap.add_argument("--out-json", default="")
    ap.add_argument("--append-md", default="")
    args = ap.parse_args()

    tlist = [t.strip() for t in args.targets.split(",") if t.strip()]
    blist = [b.strip() for b in args.benches.split(",") if b.strip()]
    use_builtin = args.corpus == "builtin" or (args.corpus == "auto" and not BENCH_DIR.is_dir())
    sources: list[tuple[str, str, Path | None]] = []
    if use_builtin:
        for nm, txt in builtin_corpus():
            sources.append((nm, txt, None))
    else:
        for bname in blist:
            bpath = BENCH_DIR / f"{bname}.xu"
            if not bpath.exists():
                cands = sorted(BENCH_DIR.glob(f"{bname}*.xu"))
                if not cands:
                    continue
                bpath = cands[0]
                bname = bpath.stem
            sources.append((bname, bpath.read_text(encoding="utf-8"), bpath))

    rows: list[dict] = []
    equiv_failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="xu_perturb_") as td:
        tmp = Path(td)
        for bname, src_txt, maybe_path in sources:
            variants = auto_perturb_source(bname, src_txt)
            if not variants:
                continue
            orig_src_path = maybe_path
            if orig_src_path is None:
                orig_src_path = tmp / f"{bname}_orig.xu"
                orig_src_path.write_text(src_txt, encoding="utf-8")
            for tgt in tlist:
                orig_bin = tmp / f"{bname}_{tgt}_orig"
                ok, orig_hits, err = build_and_stats(args.xu, args.stdlib, orig_src_path, orig_bin, tgt)
                if not ok:
                    print(f"SKIP orig {bname}/{tgt}: {err}", flush=True)
                    if use_builtin and args.gate:
                        equiv_failures.append(f"{bname}/orig/{tgt}:build:{err[:80]}")
                    continue
                prefix = ["arch", "-x86_64"] if tgt == "macos-x64" else []
                rok, orig_out, orig_t = run_timed(prefix + [str(orig_bin)], args.runs)
                if not rok:
                    print(f"SKIP run orig {bname}/{tgt}: {orig_out}", flush=True)
                    if use_builtin and args.gate:
                        equiv_failures.append(f"{bname}/orig/{tgt}:run:{orig_out}")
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
                        print(f"  [EQUIV_FAIL] {bname}/{vname}/{tgt}: ok={vrok} eq={vout == orig_out}", flush=True)
                        equiv_failures.append(f"{bname}/{vname}/{tgt}:ok={vrok},eq={vout == orig_out}")
                        continue
                    dropped = []
                    gained = []
                    for pk in sorted(set(orig_hits) | set(vhits)):
                        oh, vh = orig_hits.get(pk, 0), vhits.get(pk, 0)
                        if oh > vh:
                            dropped.append(f"{pk}:{oh}->{vh}")
                        elif vh > oh:
                            gained.append(f"{pk}:{oh}->{vh}")
                    cur_orig_t, cur_vt = orig_t, vt
                    is_cliff = cur_vt > cur_orig_t * (1.0 + args.max_slowdown) and (cur_vt - cur_orig_t) > args.min_delta_s
                    if is_cliff and args.retry_runs > 0:
                        ro, rv, _, _, r_orig_t, r_vt = run_interleaved(
                            prefix + [str(orig_bin)], prefix + [str(vbin)], args.retry_runs
                        )
                        if ro and rv:
                            cur_orig_t, cur_vt = r_orig_t, r_vt
                            is_cliff = cur_vt > cur_orig_t * (1.0 + args.max_slowdown) and (cur_vt - cur_orig_t) > args.min_delta_s
                    slowdown = ((cur_vt - cur_orig_t) / cur_orig_t * 100.0) if cur_orig_t > 0 else 0.0
                    flag = "CLIFF" if is_cliff else ("PASS_DROP" if dropped else "OK")
                    print(f"  [{flag}] {bname}/{vname}/{tgt}: {cur_orig_t:.3f}s -> {cur_vt:.3f}s ({slowdown:+.1f}%) dropped={dropped[:5]}", flush=True)
                    rows.append({
                        "bench": bname, "variant": vname, "target": tgt, "desc": vdesc,
                        "orig_s": cur_orig_t, "var_s": cur_vt, "delta_pct": slowdown,
                        "flag": flag, "dropped": dropped, "gained": gained,
                    })

    if args.out_json:
        p = Path(args.out_json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"corpus": "builtin" if use_builtin else "bench", "rows": rows, "equiv_failures": equiv_failures}, indent=2), encoding="utf-8")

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

    if args.gate:
        baseline_path = Path(args.baseline)
        baseline = json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.is_file() else {"known_cliffs": []}
        failures = evaluate_cliff_gate(rows, equiv_failures, baseline)
        if failures:
            print("audit_perturb_cliffs FAIL:", file=sys.stderr, flush=True)
            for msg in failures:
                print(f"  - {msg}", file=sys.stderr, flush=True)
            return 1
        print(f"audit_perturb_cliffs PASS: {len(rows)} pairs ({'builtin' if use_builtin else 'bench'}), 0 confirmed cliffs, 0 equiv mismatches", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
