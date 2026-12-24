#!/usr/bin/env python3
"""Dogfood vs Benchmark MIR pass hit-rate auditor (`XU_PASS_STATS=1`).

Compiles representative real Xu codebases (`xu` compiler & tools, `nexus` game
engine, `xuos` kernel/userland) and the `bench` corpus with `XU_PASS_STATS=1`,
aggregates per-pass call/hit counts, cross-references `src/xu/opt/` file sizes,
and classifies every pass into:
  - dead_everywhere      (dogfood_hits == 0 and bench_hits == 0)
  - bench_only_suspect   (dogfood_hits == 0 and bench_hits > 0)
  - overfit_skew         (dogfood_hits <= 2 and bench_hits >= 5)
  - low_roi_rare         (dogfood_hits > 0 and dogfood_hit_rate < 0.002)
  - core_universal       (everything else)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent

STAT_RE = re.compile(r"^pass-stats:\s+(\S+)\s+calls=(\d+)\s+hits=(\d+)$")
BEGIN_RE = re.compile(r"^pass-stats-begin:\s+fns=(\d+)$")
TIMING_RE = re.compile(r"^timings-pass-(pre|mid|post):\s+total=(\d+)ms(?:\s+(.*))?$")
KV_MS_RE = re.compile(r"(\S+)=(\d+)ms")
VOID_PASSES = {"fold", "inline_leaf"}


DOGFOOD_GROUPS = ("xu", "xu_fast", "nexus", "xuos")


def default_targets() -> dict[str, list[tuple[str, list[str], Path]]]:
    groups: dict[str, list[tuple[str, list[str], Path]]] = {
        "xu_fast": [
            ("xu/compile", ["build", "src/cmd/compile"], ROOT),
            ("xu/compile-x64", ["build", "--target", "linux-x64", "src/cmd/compile"], ROOT),
        ],
        "xu": [
            ("xu/compile", ["build", "src/cmd/compile"], ROOT),
            ("xu/lsp", ["build", "src/cmd/lsp"], ROOT),
            ("xu/fmt", ["build", "src/cmd/fmt"], ROOT),
            ("xu/doc", ["build", "src/cmd/doc"], ROOT),
            ("xu/doctor", ["build", "src/cmd/doctor"], ROOT),
            ("xu/map", ["build", "src/cmd/map"], ROOT),
            ("xu/compile-x64", ["build", "--target", "linux-x64", "src/cmd/compile"], ROOT),
        ],
        "nexus": [],
        "xuos": [],
        "bench_arm64": [],
        "bench_x64": [],
    }
    nexus = WS / "nexus"
    if nexus.is_dir():
        for rel in [
            "cmd/nexus_mcp",
            "cmd/scriptc/main.xu",
            "cmd/project",
            "cmd/project_validate/main.xu",
            "tests/pathtrace_agx_checks.xu",
            "tests/solid_pipe_checks.xu",
            "tests/determinism_replay_checks.xu",
            "tests/character_anatomy_checks.xu",
            "tests/garment_drape_checks.xu",
            "tests/hair_studio_checks.xu",
            "tests/ai_bt_nav_checks.xu",
            "tests/audio_dsp_adpcm_checks.xu",
            "tests/cascade_core_checks.xu",
            "tests/xacp_checks.xu",
        ]:
            if (nexus / rel).exists():
                groups["nexus"].append((f"nexus/{rel}", ["build", rel], nexus))
    xuos = WS / "xuos"
    if xuos.is_dir():
        xuos_specs = [
            ("xuos/kernel_x64", ["build", "--profile=freestanding", "--target=x64-none", "--chip=x86-64-generic", "--no-sse", "--emit-obj", "main.xu"]),
            ("xuos/user_hello", ["build", "--profile=freestanding", "--target=x64-none", "--chip=x86-64-generic", "--emit-obj", "userprog/hello.xu"]),
            ("xuos/user_vfs_ipc", ["build", "--profile=freestanding", "--target=x64-none", "--chip=x86-64-generic", "--emit-obj", "userprog/vfs_ipc.xu"]),
            ("xuos/user_darwin_xnu", ["build", "--profile=freestanding", "--target=x64-none", "--chip=x86-64-generic", "--emit-obj", "userprog/darwin_xnu.xu"]),
            ("xuos/native_xex", ["build", "--target=xuos-x64", "apps/native/main.xu", "apps/native/sys_x64.xu"]),
            ("xuos/hosted_xex", ["build", "--target=xuos-x64", "apps/hosted/main.xu"]),
            ("xuos/desktop_linux", ["build", "--target=linux-x64", "apps/desktop"]),
        ]
        for label, args in xuos_specs:
            src_arg = next((a for a in reversed(args) if not a.startswith("-")), "")
            if src_arg and (xuos / src_arg).exists():
                groups["xuos"].append((label, args, xuos))
    bench_dir = WS / "bench" / "tests" / "bench"
    if bench_dir.is_dir():
        for p in sorted(bench_dir.glob("*.xu")):
            groups["bench_arm64"].append((f"bench_a64/{p.stem}", ["build", "--target", "macos-arm64", str(p)], ROOT))
            groups["bench_x64"].append((f"bench_x64/{p.stem}", ["build", "--target", "linux-x64", str(p)], ROOT))
    return groups


def scan_opt_file_sizes() -> dict[str, int]:
    """Map pass name stem -> line count of matching file in src/xu/opt/."""
    opt_dir = ROOT / "src" / "xu" / "opt"
    sizes: dict[str, int] = {}
    for p in sorted(opt_dir.glob("*.xu")):
        try:
            sizes[p.stem] = sum(1 for _ in p.open("r", encoding="utf-8", errors="ignore"))
        except OSError:
            pass
    return sizes


def run_one(
    xu_bin: str,
    stdlib_root: str,
    tmp_dir: Path,
    idx: int,
    group: str,
    label: str,
    args: list[str],
    cwd: Path,
) -> dict:
    out_file = tmp_dir / f"out_{idx}"
    home_dir = tmp_dir / f"home_{idx}"
    home_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update({
        "HOME": str(home_dir),
        "XU_ROOT": str(ROOT),
        "XU_STDLIB_ROOT": stdlib_root,
        "XUPATH": f"{stdlib_root}:{WS}/packages",
        "XU_PASS_STATS": "1",
        "XU_TIMINGS_DETAIL": "1",
        "XU_DISABLE_CACHE": "1",
        "XU_NO_USER_CACHE": "1",
    })
    # For --emit-obj outputs, keep a clean .o suffix if needed
    out_path = str(out_file) + (".o" if "--emit-obj" in args else "")
    cmd = [xu_bin] + args + ["-o", out_path]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        return {"group": group, "label": label, "ok": False, "err": "timeout", "fns": 0, "stats": {}, "timings": {}}

    stats: dict[str, tuple[int, int]] = {}
    timings: dict[str, int] = {}
    fns = 0
    for line in proc.stderr.splitlines():
        m = BEGIN_RE.match(line)
        if m:
            fns += int(m.group(1))
            continue
        m = STAT_RE.match(line)
        if m:
            nm = m.group(1)
            c, h = int(m.group(2)), int(m.group(3))
            pc, ph = stats.get(nm, (0, 0))
            stats[nm] = (pc + c, ph + h)
            continue
        m = TIMING_RE.match(line)
        if m:
            phase = m.group(1)
            rest = m.group(3) or ""
            for km in KV_MS_RE.finditer(rest):
                k = f"{phase}.{km.group(1)}"
                timings[k] = timings.get(k, 0) + int(km.group(2))

    # Clean up output binary immediately to save disk space
    for cand in (out_file, Path(out_path)):
        if cand.exists():
            try:
                cand.unlink()
            except OSError:
                pass
    ok = proc.returncode == 0 and bool(stats)
    err = "" if ok else (proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else f"rc={proc.returncode}")
    return {"group": group, "label": label, "ok": ok, "err": err, "fns": fns, "stats": stats, "timings": timings}


def classify(pnm: str, df_calls: int, df_hits: int, bn_calls: int, bn_hits: int) -> str:
    if pnm in VOID_PASSES:
        return "void_no_hit_counter"
    if df_hits == 0 and bn_hits == 0:
        return "dead_everywhere"
    if df_hits == 0 and bn_hits > 0:
        return "bench_only_suspect"
    if df_hits <= 2 and bn_hits >= 5:
        return "overfit_skew"
    df_rate = (df_hits / df_calls) if df_calls > 0 else 0.0
    if df_rate < 0.002 and df_hits < 20:
        return "low_roi_rare"
    return "core_universal"


def evaluate_gate(
    rows: list[dict],
    want_groups: set[str],
    group_skip: dict[str, int],
    baseline: dict,
    strict_ratchet: bool = False,
) -> tuple[list[str], list[str]]:
    """Evaluate pass-stats rows against a monotonically decreasing ratchet baseline."""
    failures: list[str] = []
    ratchet_tips: list[str] = []
    for g in sorted(want_groups):
        if group_skip.get(g, 0) > 0:
            failures.append(f"target compile failure/skip in group {g!r}: {group_skip[g]}")
    if not rows:
        failures.append("no pass-stats rows collected")
        return failures, ratchet_tips

    has_bench = any(g.startswith("bench") for g in want_groups)
    has_dogfood = any(g in DOGFOOD_GROUPS for g in want_groups)
    if not has_bench:
        allow_key = "xu_fast_zero_hit_allowlist" if want_groups == {"xu_fast"} else "xu_zero_hit_allowlist"
        allow = set(baseline.get(allow_key, []))
        zero_hits = {
            r["pass"] for r in rows
            if r["pass"] not in VOID_PASSES and r["dogfood_hits"] == 0
        }
        new_zero = sorted(zero_hits - allow)
        if new_zero:
            failures.append(f"new dogfood zero-hit passes ({allow_key}): {new_zero}")
        removable = sorted(allow - zero_hits)
        if removable:
            msg = f"ratchet tightening available ({allow_key} now hitting): {removable}"
            ratchet_tips.append(msg)
            if strict_ratchet:
                failures.append(msg)
        return failures, ratchet_tips

    if not has_dogfood:
        failures.append("bench-only gate invocation is invalid; include at least one dogfood group")
        return failures, ratchet_tips

    checks = [
        ("bench_only_suspect", "bench_only_allowlist"),
        ("overfit_skew", "overfit_skew_allowlist"),
        ("dead_everywhere", "dead_everywhere_allowlist"),
    ]
    for category, allow_key in checks:
        allow = set(baseline.get(allow_key, []))
        found = {r["pass"] for r in rows if r["category"] == category}
        new_items = sorted(found - allow)
        if new_items:
            failures.append(f"new {category} passes ({allow_key}): {new_items}")
        removable = sorted(allow - found)
        if removable:
            msg = f"ratchet tightening available ({allow_key} no longer {category}): {removable}"
            ratchet_tips.append(msg)
            if strict_ratchet:
                failures.append(msg)
    return failures, ratchet_tips


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xu", default=str(ROOT / "bin" / "xu"))
    ap.add_argument("--stdlib", default=str(ROOT / "src"))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--groups", default="xu,nexus,xuos,bench_arm64,bench_x64")
    ap.add_argument("--out-md", default="")
    ap.add_argument("--out-json", default="")
    ap.add_argument("--baseline", default=str(ROOT / "scripts" / "anti_overfit_baseline.json"))
    ap.add_argument("--gate", action="store_true", help="Fail closed against the ratchet baseline.")
    ap.add_argument("--strict-ratchet", action="store_true", help="Also fail if allowlisted passes can be removed.")
    args = ap.parse_args()

    want = set(g.strip() for g in args.groups.split(",") if g.strip())
    all_groups = default_targets()
    work: list[tuple[int, str, str, list[str], Path]] = []
    idx = 0
    for gname, items in all_groups.items():
        if gname not in want:
            continue
        for label, cmd_args, cwd in items:
            work.append((idx, gname, label, cmd_args, cwd))
            idx += 1

    print(f"audit_pass_stats: running {len(work)} targets across {sorted(want)} (jobs={args.jobs})...", flush=True)
    results: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="xu_pass_audit_") as td:
        tmp_dir = Path(td)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
            futs = [
                ex.submit(run_one, args.xu, args.stdlib, tmp_dir, i, g, lbl, a, c)
                for i, g, lbl, a, c in work
            ]
            done = 0
            for fut in concurrent.futures.as_completed(futs):
                res = fut.result()
                results.append(res)
                done += 1
                if done % 25 == 0 or done == len(work) or not res["ok"]:
                    st = "OK" if res["ok"] else f"SKIP({res['err'][:60]})"
                    print(f"  [{done}/{len(work)}] {res['label']}: {st}", flush=True)

    # Aggregate per group and pass
    agg: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    group_ok: dict[str, int] = defaultdict(int)
    group_skip: dict[str, int] = defaultdict(int)
    group_fns: dict[str, int] = defaultdict(int)
    timings_agg: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    skipped: list[dict] = []
    pass_names: set[str] = set()
    # Track which exact targets fired each pass (top examples for bench_only/overfit)
    pass_bench_targets: dict[str, list[str]] = defaultdict(list)
    pass_df_targets: dict[str, list[str]] = defaultdict(list)

    for r in sorted(results, key=lambda x: x["label"]):
        g = r["group"]
        if not r["ok"]:
            group_skip[g] += 1
            skipped.append({"group": g, "label": r["label"], "err": r["err"]})
            continue
        group_ok[g] += 1
        group_fns[g] += r["fns"]
        for k, ms in r["timings"].items():
            timings_agg[g][k] += ms
        for pnm, (c, h) in r["stats"].items():
            pass_names.add(pnm)
            agg[g][pnm][0] += c
            agg[g][pnm][1] += h
            if h > 0:
                if g in DOGFOOD_GROUPS:
                    if len(pass_df_targets[pnm]) < 5:
                        pass_df_targets[pnm].append(f"{r['label']}({h})")
                else:
                    if len(pass_bench_targets[pnm]) < 8:
                        pass_bench_targets[pnm].append(f"{r['label']}({h})")

    file_sizes = scan_opt_file_sizes()
    rows = []
    for pnm in sorted(pass_names):
        def gh(g: str) -> tuple[int, int]:
            v = agg[g].get(pnm, [0, 0])
            return v[0], v[1]
        xc, xh = gh("xu")
        xfc, xfh = gh("xu_fast")
        nc, nh = gh("nexus")
        oc, oh = gh("xuos")
        bac, bah = gh("bench_arm64")
        bxc, bxh = gh("bench_x64")
        dfc, dfh = xc + xfc + nc + oc, xh + xfh + nh + oh
        bnc, bnh = bac + bxc, bah + bxh
        cat = classify(pnm, dfc, dfh, bnc, bnh)
        rows.append({
            "pass": pnm,
            "category": cat,
            "xu_calls": xc, "xu_hits": xh,
            "xu_fast_calls": xfc, "xu_fast_hits": xfh,
            "nexus_calls": nc, "nexus_hits": nh,
            "xuos_calls": oc, "xuos_hits": oh,
            "dogfood_calls": dfc, "dogfood_hits": dfh,
            "dogfood_rate": (dfh / dfc) if dfc else 0.0,
            "bench_a64_calls": bac, "bench_a64_hits": bah,
            "bench_x64_calls": bxc, "bench_x64_hits": bxh,
            "bench_calls": bnc, "bench_hits": bnh,
            "bench_rate": (bnh / bnc) if bnc else 0.0,
            "df_examples": pass_df_targets[pnm],
            "bench_examples": pass_bench_targets[pnm],
        })

    # Write JSON (optional)
    payload = {
        "group_ok": dict(group_ok),
        "group_skip": dict(group_skip),
        "group_fns": dict(group_fns),
        "skipped": skipped,
        "timings_ms": {g: dict(sorted(v.items(), key=lambda kv: -kv[1])) for g, v in timings_agg.items()},
        "opt_file_lines": file_sizes,
        "passes": rows,
    }
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Build Markdown report
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_cat[row["category"]].append(row)

    md: list[str] = []
    md.append("# Phase 0: `XU_PASS_STATS=1` Dogfood vs Benchmark 触发率审计报告\n")
    md.append("## 1. 语料覆盖统计\n")
    md.append("| 语料组 | 编译成功 | 跳过/失败 | 优化函数总数 (fns) |")
    md.append("|---|---:|---:|---:|")
    for g in ["xu", "xu_fast", "nexus", "xuos", "bench_arm64", "bench_x64"]:
        if g in want:
            md.append(f"| `{g}` | {group_ok[g]} | {group_skip[g]} | {group_fns[g]} |")
    if skipped:
        md.append("\n> [!NOTE]\n> 跳过/未编译目标（多为缺少原生库或独立链接条件）：")
        for s in skipped[:25]:
            md.append(f"> - `{s['label']}`: `{s['err']}`")

    md.append("\n## 2. Pass 分类汇总\n")
    md.append(f"- 统计 Pass 总数：**{len(rows)}**（覆盖 `driver.xu` / `pipeline.xu` / `pm_par_post.xu` 全部 146 个 `opt_*` 调用点）")
    for c, label in [
        ("bench_only_suspect", "Bench-Only 窄化嫌疑 (`dogfood_hits == 0 && bench_hits > 0`)"),
        ("overfit_skew", "严重偏斜嫌疑 (`dogfood_hits <= 2 && bench_hits >= 5`)"),
        ("dead_everywhere", "全局 0 命中 (`dogfood_hits == 0 && bench_hits == 0`)"),
        ("void_no_hit_counter", "无返回值仅记调用数 (`fold`/`inline_leaf`)"),
        ("low_roi_rare", "真实代码极低频 (`dogfood_rate < 0.2% && dogfood_hits < 20`)"),
        ("core_universal", "通用核心 Pass"),
    ]:
        md.append(f"- **{label}**：**{len(by_cat[c])}** 个")

    def render_table(title: str, items: list[dict], show_examples: bool = True) -> None:
        md.append(f"\n## {title}\n")
        if not items:
            md.append("_（无）_\n")
            return
        hdr = "| Pass | `xu` | `nexus` | `xuos` | Dogfood 命中率 | Bench 命中率 | 触发样例 |" if show_examples else "| Pass | `xu` | `nexus` | `xuos` | Dogfood 命中率 | Bench 命中率 |"
        sep = "|---|---:|---:|---:|---:|---:|---|" if show_examples else "|---|---:|---:|---:|---:|---:|"
        md.append(hdr)
        md.append(sep)
        for r in items:
            ex = ""
            if show_examples:
                parts = []
                if r["df_examples"]:
                    parts.append("DF: " + ", ".join(r["df_examples"][:2]))
                if r["bench_examples"]:
                    parts.append("BN: " + ", ".join(r["bench_examples"][:3]))
                ex = " / ".join(parts)
            line = (
                f"| `{r['pass']}` | {r['xu_hits']}/{r['xu_calls']} | {r['nexus_hits']}/{r['nexus_calls']} | "
                f"{r['xuos_hits']}/{r['xuos_calls']} | {r['dogfood_hits']}/{r['dogfood_calls']} ({r['dogfood_rate']*100:.2f}%) | "
                f"{r['bench_hits']}/{r['bench_calls']} ({r['bench_rate']*100:.2f}%) |"
            )
            if show_examples:
                line += f" {ex} |"
            md.append(line)

    render_table("3. Bench-Only 窄化嫌疑（真实代码 0 命中，仅 Bench 命中）",
                 sorted(by_cat["bench_only_suspect"], key=lambda r: -r["bench_hits"]))
    render_table("4. 严重偏斜嫌疑（Dogfood ≤ 2 次，Bench ≥ 5 次）",
                 sorted(by_cat["overfit_skew"], key=lambda r: -(r["bench_hits"] / max(1, r["dogfood_hits"]))))
    render_table("5. 全局 0 命中（清理候选）",
                 sorted(by_cat["dead_everywhere"], key=lambda r: -r["dogfood_calls"]), show_examples=False)
    render_table("6. 真实代码极低频 Pass（`<0.2%` 且 `<20` 次）",
                 sorted(by_cat["low_roi_rare"], key=lambda r: (r["dogfood_hits"], -r["bench_hits"])))
    render_table("7. 通用核心 Pass Top 30（按 Dogfood 命中数排序）",
                 sorted(by_cat["core_universal"], key=lambda r: -r["dogfood_hits"])[:30], show_examples=False)

    md.append("\n## 8. 编译耗时 Top 15 阶段（`timings-pass-*` 汇总 ms）\n")
    df_t: dict[str, int] = defaultdict(int)
    for g in ("xu", "xu_fast", "nexus", "xuos"):
        for k, ms in timings_agg[g].items():
            df_t[k] += ms
    bn_t: dict[str, int] = defaultdict(int)
    for g in ("bench_arm64", "bench_x64"):
        for k, ms in timings_agg[g].items():
            bn_t[k] += ms
    all_t_keys = sorted(set(df_t) | set(bn_t), key=lambda k: -(df_t[k] + bn_t[k]))[:15]
    md.append("| 阶段 | Dogfood ms | Bench ms | 合计 ms |")
    md.append("|---|---:|---:|---:|")
    for k in all_t_keys:
        md.append(f"| `{k}` | {df_t[k]} | {bn_t[k]} | {df_t[k]+bn_t[k]} |")

    md.append("\n## 9. `src/xu/opt/` 最大文件（行数 Top 15）\n")
    md.append("| 文件 | 行数 |")
    md.append("|---|---:|")
    for stem, ln in sorted(file_sizes.items(), key=lambda kv: -kv[1])[:15]:
        md.append(f"| `src/xu/opt/{stem}.xu` | {ln} |")

    if args.out_md:
        Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_md).write_text("\n".join(md) + "\n", encoding="utf-8")
    if args.out_md or args.out_json:
        print(f"audit_pass_stats: wrote md={args.out_md or '-'} json={args.out_json or '-'}", flush=True)

    if args.gate or args.strict_ratchet:
        baseline_path = Path(args.baseline)
        if not baseline_path.is_file():
            print(f"audit_pass_stats FAIL: baseline not found: {baseline_path}", file=sys.stderr, flush=True)
            return 1
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        failures, ratchet_tips = evaluate_gate(rows, want, group_skip, baseline, strict_ratchet=args.strict_ratchet)
        for tip in ratchet_tips:
            print(f"audit_pass_stats NOTE: {tip}", flush=True)
        if failures:
            print("audit_pass_stats FAIL:", file=sys.stderr, flush=True)
            for msg in failures:
                print(f"  - {msg}", file=sys.stderr, flush=True)
            return 1
        print(f"audit_pass_stats PASS: {len(rows)} passes across {sorted(want)} within ratchet baseline", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
