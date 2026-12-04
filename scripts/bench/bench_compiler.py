#!/usr/bin/env python3
"""Compiler performance benchmark harness (XU-OPT-20/21/22 protocol).

Measures wall time, CPU time, and peak RSS across:
  - selfhost      : single-hop compiler self-build (Gen2 -> Gen3 source closure)
  - stdlib-matrix : generate_stdlib_matrix.py full scan
  - cmd/lsp       : src/cmd/lsp/main.xu
  - regexp        : tests_stdlib_ext/test_regexp_conformance.xu
  - net/http      : synthesized harness importing #net/http
  - crypto/tls    : synthesized harness importing #crypto/tls
  - ui            : synthesized harness importing #ui

Supports baseline-only capture (S0) and interleaved A/B comparison (--base vs
--candidate) with warmup, median, IQR, and raw JSON/Markdown output.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shlex
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_WORKLOADS = [
    "selfhost",
    "stdlib-matrix",
    "cmd/lsp",
    "regexp",
    "net/http",
    "crypto/tls",
    "ui",
]


def load_gen1_sources() -> list[str]:
    proc = subprocess.run(
        ["bash", "-lc", ". ./scripts/gen1_sources.sh && printf '%s\\n' $GEN1_SRCS"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


def hermetic_env(tmp_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    for key in ("XUOS", "XUARCH", "XU_BOOT_EXTRA", "XU_HEAP_STATS", "XU_SEED", "XU_PRODUCT_XUPATH"):
        env.pop(key, None)
    cache = tmp_dir / "cache"
    home = tmp_dir / "home"
    cache.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    env["LC_ALL"] = "C"
    env["XUPATH"] = ""
    env["XU_STDLIB_ROOT"] = (ROOT / "src").resolve().as_posix()
    env["XU_CACHE"] = cache.resolve().as_posix()
    env["HOME"] = home.resolve().as_posix()
    env["USERPROFILE"] = env["HOME"]
    return env


def run_timed(cmd: list[str], env: dict[str, str]) -> dict:
    system = platform.system()
    if system == "Darwin":
        wrapped = ["/usr/bin/time", "-l", *cmd]
    elif system == "Linux" and Path("/usr/bin/time").is_file():
        wrapped = ["/usr/bin/time", "-v", *cmd]
    else:
        wrapped = cmd

    t0 = time.perf_counter()
    proc = subprocess.run(
        wrapped,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    wall_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        err = (proc.stdout + "\n" + proc.stderr).strip()
        raise RuntimeError(f"command failed (rc={proc.returncode}): {' '.join(cmd[:6])}...\n{err[:800]}")

    user_ms = 0.0
    sys_ms = 0.0
    rss_bytes = 0
    stderr = proc.stderr or ""
    if system == "Darwin":
        m_t = re.search(r"([0-9.]+)\s+real\s+([0-9.]+)\s+user\s+([0-9.]+)\s+sys", stderr)
        if m_t:
            user_ms = float(m_t.group(2)) * 1000.0
            sys_ms = float(m_t.group(3)) * 1000.0
        m_r = re.search(r"(\d+)\s+maximum resident set size", stderr)
        if m_r:
            rss_bytes = int(m_r.group(1))
    elif system == "Linux":
        m_u = re.search(r"User time \(seconds\):\s*([0-9.]+)", stderr)
        m_s = re.search(r"System time \(seconds\):\s*([0-9.]+)", stderr)
        m_r = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", stderr)
        if m_u:
            user_ms = float(m_u.group(1)) * 1000.0
        if m_s:
            sys_ms = float(m_s.group(1)) * 1000.0
        if m_r:
            rss_bytes = int(m_r.group(1)) * 1024

    return {
        "wall_ms": round(wall_ms, 2),
        "cpu_ms": round(user_ms + sys_ms, 2),
        "rss_mb": round(rss_bytes / (1024.0 * 1024.0), 2),
    }


def prepare_harnesses(scratch: Path) -> dict[str, Path]:
    harnesses: dict[str, Path] = {}
    specs = {
        "net/http": "@main\n\n#net/http\n\nfn main() int {\n    r := http.new_response()\n    << r.status_code()\n}\n",
        "crypto/tls": "@main\n\n#crypto/tls\n\nfn main() int {\n    $c := tls.new_config(\"example.com\")\n    c.set_min_version(0x0303)\n    << 0\n}\n",
        "ui": "@main\n\n#ui\n\nfn main() int {\n    _ := ui.file_dialog_options()\n    << 0\n}\n",
    }
    for name, code in specs.items():
        p = scratch / f"harness_{name.replace('/', '_')}.xu"
        p.write_text(code, encoding="utf-8")
        harnesses[name] = p
    return harnesses


def build_command(
    workload: str,
    compiler: Path,
    gen1_srcs: list[str],
    harnesses: dict[str, Path],
    run_dir: Path,
    extra_args: list[str],
) -> list[str]:
    out_bin = run_dir / "out.xin"
    if workload == "selfhost":
        return [str(compiler), "build", *extra_args, *gen1_srcs, "-o", str(out_bin)]
    if workload == "stdlib-matrix":
        return [sys.executable, str(ROOT / "scripts/generate_stdlib_matrix.py"), "--output", str(run_dir / "matrix.json")]
    if workload == "cmd/lsp":
        return [str(compiler), "build", *extra_args, str(ROOT / "src/cmd/lsp/main.xu"), "-o", str(out_bin)]
    if workload == "regexp":
        return [str(compiler), "build", *extra_args, str(ROOT / "tests_stdlib_ext/test_regexp_conformance.xu"), "-o", str(out_bin)]
    if workload in harnesses:
        return [str(compiler), "build", *extra_args, str(harnesses[workload]), "-o", str(out_bin)]
    raise ValueError(f"unknown workload: {workload}")


def summarize(samples: list[dict]) -> dict:
    def stats(vals: list[float]) -> dict:
        s = sorted(vals)
        med = statistics.median(s)
        if len(s) >= 4:
            qs = statistics.quantiles(s, n=4)
            iqr = qs[2] - qs[0]
        else:
            iqr = s[-1] - s[0] if s else 0.0
        return {
            "median": round(med, 2),
            "iqr": round(iqr, 2),
            "min": round(s[0], 2) if s else 0.0,
            "max": round(s[-1], 2) if s else 0.0,
        }

    return {
        "n": len(samples),
        "wall_ms": stats([x["wall_ms"] for x in samples]),
        "cpu_ms": stats([x["cpu_ms"] for x in samples]),
        "rss_mb": stats([x["rss_mb"] for x in samples]),
        "raw": samples,
    }


def render_markdown(report: dict) -> str:
    lines = [
        f"# Xu Compiler Benchmark Report ({report['mode']})",
        "",
        f"- Host: `{report['host']['platform']}` ({report['host']['machine']})",
        f"- Git HEAD: `{report['git_head']}`",
        f"- Base: `{report['base']}`",
    ]
    if report.get("candidate"):
        lines.append(f"- Candidate: `{report['candidate']}`")
    lines.append(f"- Warmup: {report['warmup']} | Rounds: {report['rounds']}")
    lines.append("")

    if report.get("candidate"):
        lines.append("| Workload | Base Wall (ms, med/IQR) | Cand Wall (ms, med/IQR) | Wall Δ | Base RSS (MB) | Cand RSS (MB) | RSS Δ |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|")
        for wl, data in report["workloads"].items():
            bw = data["base"]["wall_ms"]
            cw = data["candidate"]["wall_ms"]
            br = data["base"]["rss_mb"]
            cr = data["candidate"]["rss_mb"]
            dw = ((cw["median"] - bw["median"]) / bw["median"] * 100.0) if bw["median"] else 0.0
            dr = ((cr["median"] - br["median"]) / br["median"] * 100.0) if br["median"] else 0.0
            lines.append(
                f"| `{wl}` | {bw['median']:.1f} ± {bw['iqr']:.1f} | {cw['median']:.1f} ± {cw['iqr']:.1f} | {dw:+.1f}% | "
                f"{br['median']:.1f} | {cr['median']:.1f} | {dr:+.1f}% |"
            )
    else:
        lines.append("| Workload | Wall (ms, med / IQR) | CPU (ms, med / IQR) | Peak RSS (MB, med / IQR) |")
        lines.append("|---|---:|---:|---:|")
        for wl, data in report["workloads"].items():
            b = data["base"]
            lines.append(
                f"| `{wl}` | {b['wall_ms']['median']:.1f} / {b['wall_ms']['iqr']:.1f} | "
                f"{b['cpu_ms']['median']:.1f} / {b['cpu_ms']['iqr']:.1f} | "
                f"{b['rss_mb']['median']:.1f} / {b['rss_mb']['iqr']:.1f} |"
            )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="bin/xu.base", help="baseline compiler binary")
    parser.add_argument("--candidate", default="", help="candidate compiler binary (omit for baseline-only capture)")
    parser.add_argument("--workloads", default=",".join(DEFAULT_WORKLOADS), help="comma-separated workloads")
    parser.add_argument("--warmup", type=int, default=1, help="warmup rounds per workload (default: 1)")
    parser.add_argument("--rounds", type=int, default=10, help="measured rounds per workload (default: 10)")
    parser.add_argument("--extra-args", default="", help="extra compiler flags")
    parser.add_argument("--json-out", default="", help="path to write raw JSON report")
    parser.add_argument("--md-out", default="", help="path to write Markdown summary")
    args = parser.parse_args()

    base = (ROOT / args.base).resolve() if not Path(args.base).is_absolute() else Path(args.base).resolve()
    cand = None
    if args.candidate:
        cand = (ROOT / args.candidate).resolve() if not Path(args.candidate).is_absolute() else Path(args.candidate).resolve()
        if not cand.is_file():
            print(f"bench_compiler: missing candidate compiler: {cand}", file=sys.stderr)
            return 2
    if not base.is_file():
        print(f"bench_compiler: missing base compiler: {base}", file=sys.stderr)
        return 2

    workloads = [w.strip() for w in args.workloads.split(",") if w.strip()]
    extra_args = shlex.split(args.extra_args) if args.extra_args else []
    gen1_srcs = load_gen1_sources() if "selfhost" in workloads else []

    git_head = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ).stdout.strip() or "unknown"

    report: dict = {
        "mode": "ab-interleaved" if cand else "baseline-only",
        "git_head": git_head,
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "base": str(base),
        "candidate": str(cand) if cand else "",
        "warmup": args.warmup,
        "rounds": args.rounds,
        "workloads": {},
    }

    with tempfile.TemporaryDirectory(prefix="xu-bench-") as td:
        scratch = Path(td)
        harnesses = prepare_harnesses(scratch)

        for wl in workloads:
            print(f"[bench] workload={wl} (warmup={args.warmup}, rounds={args.rounds})...", flush=True)
            # Warmup
            for w_idx in range(args.warmup):
                rdir = scratch / f"warm_{wl.replace('/', '_')}_{w_idx}_b"
                run_timed(build_command(wl, base, gen1_srcs, harnesses, rdir, extra_args), hermetic_env(rdir))
                if cand and wl != "stdlib-matrix":
                    rdir_c = scratch / f"warm_{wl.replace('/', '_')}_{w_idx}_c"
                    run_timed(build_command(wl, cand, gen1_srcs, harnesses, rdir_c, extra_args), hermetic_env(rdir_c))

            base_samples: list[dict] = []
            cand_samples: list[dict] = []
            for r_idx in range(args.rounds):
                order = ["base", "cand"] if (r_idx % 2 == 0) else ["cand", "base"]
                if not cand or wl == "stdlib-matrix":
                    order = ["base"]
                for who in order:
                    comp = base if who == "base" else cand
                    assert comp is not None
                    rdir = scratch / f"run_{wl.replace('/', '_')}_{r_idx}_{who}"
                    sample = run_timed(build_command(wl, comp, gen1_srcs, harnesses, rdir, extra_args), hermetic_env(rdir))
                    if who == "base":
                        base_samples.append(sample)
                    else:
                        cand_samples.append(sample)

            entry = {"base": summarize(base_samples)}
            if cand and cand_samples:
                entry["candidate"] = summarize(cand_samples)
            report["workloads"][wl] = entry

    md = render_markdown(report)
    print("\n" + md)

    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.md_out:
        mp = Path(args.md_out)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(md, encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
