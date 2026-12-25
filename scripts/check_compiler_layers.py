#!/usr/bin/env python3
"""Enforce Xu compiler layered architecture contracts (R1-R6) and file-size budgets.

Rules enforced:
  R1  Unidirectional acyclic dependency graph across src/xu modules.
  R2  Middle/backend isolation from frontend (only xu/lower* may import AST & MIR).
  R3  Parser isolation (only driver, cache, and frontend may import xu/parser).
  R4  Backend decoupled from target/chips/* and internal/uiabi; chips/* decoupled from xu/mc.
  R5  Runtime ABI single source of truth (no "_xu_runtime_core_" literals outside xu/rtabi).
  R6  Single environment entry point (only xu/driver/options.xu may call os.getenv).

Baseline allowlists and ratchet ceilings reflect the S0 snapshot and are strictly
monotonically decreasing: any new violation fails CI immediately.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
XU_DIR = SRC_DIR / "xu"

IMPORT_RE = re.compile(r"^\s*#([a-zA-Z0-9_./-]+)")
GETENV_RE = re.compile(r"\bos\.getenv\b")
RT_SYM_RE = re.compile(r'"_xu_runtime_core_[A-Za-z0-9_]*"')
SIZE_EXCEPTION_RE = re.compile(r"//\s*xu:size-exception\b")

FILE_LINE_LIMIT = 2000

# Layer map for current and planned src/xu modules.
# Lower numbers are lower layers; dependencies must flow high -> low (or within same layer).
def module_layer(mod: str) -> int | None:
    if mod in {"xu/span", "xu/ds", "xu/sym", "xu/rtabi", "xu/mc"}:
        return 0
    if mod in {"xu/token", "xu/ast", "xu/lexer", "xu/parser", "xu/printer", "xu/format", "xu/frontend"}:
        return 1
    if mod in {"xu/types", "xu/typeenv", "xu/borrow", "xu/ffi", "xu/cbind", "xu/risks", "xu/checker"}:
        return 2
    if mod in {"xu/mir", "xu/mir/ai"} or mod.startswith(("xu/lower", "xu/opt")):
        return 3
    if mod in {"xu/target", "xu/obj"} or mod.startswith(("xu/target/", "xu/codegen")):
        return 4
    if mod in {"xu/pkgmgr", "xu/cache", "xu/pack", "xu/driver"}:
        return 5
    return None


FRONTEND_MODS = {
    "xu/ast", "xu/parser", "xu/token", "xu/lexer", "xu/types", "xu/checker",
}

# Architecturally permitted cross-layer edge: target description / Caps is pure data
# consumed by L3 (mir/lower/opt) as well as L4 (codegen/obj).
PERMITTED_LAYER_EDGES: set[tuple[str, str]] = {
    ("xu/mir", "xu/target"),
    ("xu/lower", "xu/target"),
    ("xu/lower/tensor", "xu/target"),
    ("xu/lower/ai", "xu/target"),
    ("xu/opt", "xu/target"),
    ("xu/opt/analysis", "xu/target"),
}

# S0 baseline allowlists (strictly monotonically decreasing; remove entries as stages land).
BASELINE_R2_EDGES: set[tuple[str, str]] = {
    # Cleared in S5 when lower* moved to xu/lower and opt_* moved to xu/opt.
}

BASELINE_R3_EDGES: set[tuple[str, str]] = {
    # Removed in S4 when ast.Program separates from parser.Parser.
}

BASELINE_R4_EDGES: set[tuple[str, str]] = {
    # Cleared in S6: codegen decoupled from chips/*, chips/* decoupled from xu/mc.
}

# Ratchet ceilings (S3: R5 runtime-ABI literals = 0; S1: src/xu >2000-line files = 0).
BASELINE_R5_MAX_OCCURRENCES = 0

BASELINE_R6_MAX_OCCURRENCES = 0
BASELINE_R6_ALLOWED_PREFIXES: tuple[str, ...] = ()

BASELINE_MAX_LARGE_XU_FILES = 13
BASELINE_MAX_LARGE_ALL_FILES = 16


def collect_imports() -> tuple[set[str], dict[tuple[str, str], list[str]]]:
    modules: set[str] = set()
    edge_files: dict[tuple[str, str], list[str]] = defaultdict(list)
    for path in sorted(XU_DIR.rglob("*.xu")):
        mod = path.parent.relative_to(SRC_DIR).as_posix()
        modules.add(mod)
        rel = path.relative_to(ROOT).as_posix()
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            m = IMPORT_RE.match(line)
            if not m:
                continue
            dst = m.group(1)
            if dst.startswith("xu/") or dst == "internal/uiabi":
                edge_files[(mod, dst)].append(rel)
    return modules, edge_files


def find_cycles(edges: set[tuple[str, str]]) -> list[list[str]]:
    adj: dict[str, list[str]] = defaultdict(list)
    nodes: set[str] = set()
    for a, b in edges:
        if a.startswith("xu/") and b.startswith("xu/"):
            adj[a].append(b)
            nodes.add(a)
            nodes.add(b)
    color: dict[str, int] = {}
    stack: list[str] = []
    cycles: list[list[str]] = []

    def dfs(u: str) -> None:
        color[u] = 1
        stack.append(u)
        for v in sorted(adj.get(u, [])):
            c = color.get(v, 0)
            if c == 1:
                idx = stack.index(v)
                cycles.append(stack[idx:] + [v])
            elif c == 0:
                dfs(v)
        stack.pop()
        color[u] = 2

    for n in sorted(nodes):
        if color.get(n, 0) == 0:
            dfs(n)
    return cycles


def is_middle_or_backend_non_lower(mod: str) -> bool:
    if mod.startswith("xu/lower"):
        return False
    return (
        mod == "xu/mir"
        or mod == "xu/mir/ai"
        or mod == "xu/opt"
        or mod.startswith("xu/opt/")
        or mod == "xu/codegen"
        or mod.startswith("xu/codegen/")
        or mod == "xu/obj"
    )


def scan_file_metrics() -> dict:
    rt_files: dict[str, int] = {}
    getenv_files: dict[str, int] = {}
    large_xu: list[tuple[int, str]] = []
    large_all: list[tuple[int, str]] = []
    size_exceptions: list[tuple[int, str]] = []

    for path in sorted(SRC_DIR.rglob("*.xu")):
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        line_count = len(lines)
        has_exc = any(SIZE_EXCEPTION_RE.search(ln) for ln in lines[:20])

        if line_count > FILE_LINE_LIMIT:
            if has_exc:
                size_exceptions.append((line_count, rel))
            else:
                large_all.append((line_count, rel))
                if rel.startswith("src/xu/"):
                    large_xu.append((line_count, rel))

        if rel.startswith("src/xu/"):
            if not rel.startswith("src/xu/rtabi/"):
                rt_cnt = len(RT_SYM_RE.findall(text))
                if rt_cnt:
                    rt_files[rel] = rt_cnt
            if rel != "src/xu/driver/options.xu":
                ge_cnt = len(GETENV_RE.findall(text))
                if ge_cnt:
                    getenv_files[rel] = ge_cnt

    large_xu.sort(reverse=True)
    large_all.sort(reverse=True)
    size_exceptions.sort(reverse=True)
    return {
        "rt_files": rt_files,
        "rt_total": sum(rt_files.values()),
        "getenv_files": getenv_files,
        "getenv_total": sum(getenv_files.values()),
        "large_xu": large_xu,
        "large_all": large_all,
        "size_exceptions": size_exceptions,
    }


def evaluate(strict: bool = False) -> dict:
    modules, edge_files = collect_imports()
    edges = set(edge_files.keys())
    errors: list[str] = []
    baseline_hits: dict[str, list[str]] = defaultdict(list)

    # Check unknown modules
    for m in sorted(modules):
        if module_layer(m) is None:
            errors.append(f"R1: unlayered compiler module '{m}' — register it in module_layer()")

    # R1: Acyclic & unidirectional
    cycles = find_cycles(edges)
    for cyc in cycles:
        errors.append("R1: dependency cycle detected: " + " -> ".join(cyc))

    for src_m, dst_m in sorted(edges):
        if not dst_m.startswith("xu/"):
            continue
        ls = module_layer(src_m)
        ld = module_layer(dst_m)
        if ls is None or ld is None:
            continue
        if ls < ld and (src_m, dst_m) not in PERMITTED_LAYER_EDGES:
            errors.append(f"R1: upward layer edge L{ls}({src_m}) -> L{ld}({dst_m})")

    # R2: Middle/backend isolated from frontend
    for src_m, dst_m in sorted(edges):
        if is_middle_or_backend_non_lower(src_m) and dst_m in FRONTEND_MODS:
            if not strict and (src_m, dst_m) in BASELINE_R2_EDGES:
                baseline_hits["R2"].append(f"{src_m} -> {dst_m}")
            else:
                errors.append(f"R2: middle/backend imports frontend: {src_m} -> {dst_m}")

    # R3: Parser isolation
    for src_m, dst_m in sorted(edges):
        if dst_m == "xu/parser" and src_m not in {"xu/driver", "xu/cache", "xu/frontend"}:
            if not strict and (src_m, dst_m) in BASELINE_R3_EDGES:
                baseline_hits["R3"].append(f"{src_m} -> {dst_m}")
            else:
                errors.append(f"R3: unauthorized parser import: {src_m} -> {dst_m}")

    # R4: Backend decoupled from chips/* and internal/uiabi; chips/* decoupled from xu/mc
    for src_m, dst_m in sorted(edges):
        viol = False
        if (src_m == "xu/codegen" or src_m.startswith("xu/codegen/")) and (
            dst_m.startswith("xu/target/chips/") or dst_m == "internal/uiabi"
        ):
            viol = True
        if src_m.startswith("xu/target/chips/") and dst_m == "xu/mc":
            viol = True
        if viol:
            if not strict and (src_m, dst_m) in BASELINE_R4_EDGES:
                baseline_hits["R4"].append(f"{src_m} -> {dst_m}")
            else:
                errors.append(f"R4: backend/chip coupling violation: {src_m} -> {dst_m}")

    # Metrics for R5, R6, and file sizes
    m = scan_file_metrics()

    # R5: Runtime ABI literals
    if strict:
        if m["rt_total"] > 0:
            errors.append(f"R5: {m['rt_total']} '_xu_runtime_core_*' literals remain across {len(m['rt_files'])} files")
    else:
        if m["rt_total"] > BASELINE_R5_MAX_OCCURRENCES:
            errors.append(
                f"R5: '_xu_runtime_core_*' occurrences grew to {m['rt_total']} "
                f"(baseline ceiling {BASELINE_R5_MAX_OCCURRENCES})"
            )


    # R6: os.getenv single entry
    if strict:
        if m["getenv_total"] > 0:
            errors.append(f"R6: {m['getenv_total']} os.getenv calls remain outside src/xu/driver/options.xu")
    else:
        if m["getenv_total"] > BASELINE_R6_MAX_OCCURRENCES:
            errors.append(
                f"R6: os.getenv calls grew to {m['getenv_total']} "
                f"(baseline ceiling {BASELINE_R6_MAX_OCCURRENCES})"
            )
        for f in sorted(m["getenv_files"].keys()):
            if not f.startswith(BASELINE_R6_ALLOWED_PREFIXES):
                errors.append(f"R6: new file calls os.getenv outside driver/options.xu: {f}")

    # File-size budget
    if strict:
        if m["large_xu"]:
            errors.append(f"SIZE: {len(m['large_xu'])} files in src/xu exceed {FILE_LINE_LIMIT} lines")
        if m["large_all"]:
            errors.append(f"SIZE: {len(m['large_all'])} files in src/ exceed {FILE_LINE_LIMIT} lines")
    else:
        if len(m["large_xu"]) > BASELINE_MAX_LARGE_XU_FILES:
            errors.append(
                f"SIZE: src/xu files >{FILE_LINE_LIMIT} lines grew to {len(m['large_xu'])} "
                f"(baseline ceiling {BASELINE_MAX_LARGE_XU_FILES})"
            )
        if len(m["large_all"]) > BASELINE_MAX_LARGE_ALL_FILES:
            errors.append(
                f"SIZE: src/ files >{FILE_LINE_LIMIT} lines grew to {len(m['large_all'])} "
                f"(baseline ceiling {BASELINE_MAX_LARGE_ALL_FILES})"
            )

    # Unique cross-layer baseline edge count (R3 + R4; R2 mir->parser overlaps R3)
    unique_violating_edges = sorted(
        set(baseline_hits["R2"]) | set(baseline_hits["R3"]) | set(baseline_hits["R4"])
    )

    return {
        "ok": len(errors) == 0,
        "strict": strict,
        "modules_count": len(modules),
        "edges_count": len(edges),
        "errors": errors,
        "baseline_allowlist_hits": dict(baseline_hits),
        "unique_baseline_edges": len(unique_violating_edges),
        "r5_rt_symbol_literals": {
            "occurrences": m["rt_total"],
            "files": len(m["rt_files"]),
            "ceiling_occurrences": BASELINE_R5_MAX_OCCURRENCES,
        },
        "r6_os_getenv": {
            "occurrences": m["getenv_total"],
            "files": len(m["getenv_files"]),
            "ceiling_occurrences": BASELINE_R6_MAX_OCCURRENCES,
        },
        "file_size_report": {
            "limit": FILE_LINE_LIMIT,
            "src_xu_over_limit": len(m["large_xu"]),
            "src_xu_ceiling": BASELINE_MAX_LARGE_XU_FILES,
            "src_all_over_limit": len(m["large_all"]),
            "src_all_ceiling": BASELINE_MAX_LARGE_ALL_FILES,
            "exceptions": len(m["size_exceptions"]),
            "top_src_xu": [{"lines": n, "path": p} for n, p in m["large_xu"]],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true", help="fail on any remaining baseline allowlist item")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON report")
    parser.add_argument("--report-sizes", action="store_true", help="print full >2000-line file list")
    args = parser.parse_args()

    report = evaluate(strict=args.strict)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["ok"] else 1

    print(
        f"compiler-layers: {'PASS' if report['ok'] else 'FAIL'} "
        f"(modules={report['modules_count']}, edges={report['edges_count']}, "
        f"baseline_edges={report['unique_baseline_edges']})"
    )
    print(
        f"  R5 runtime-ABI literals : {report['r5_rt_symbol_literals']['occurrences']} "
        f"across {report['r5_rt_symbol_literals']['files']} files "
        f"(ceiling {report['r5_rt_symbol_literals']['ceiling_occurrences']})"
    )
    print(
        f"  R6 os.getenv outside opt: {report['r6_os_getenv']['occurrences']} "
        f"across {report['r6_os_getenv']['files']} files "
        f"(ceiling {report['r6_os_getenv']['ceiling_occurrences']})"
    )
    fs = report["file_size_report"]
    print(
        f"  Size >{fs['limit']} lines       : src/xu={fs['src_xu_over_limit']}/{fs['src_xu_ceiling']}, "
        f"src/={fs['src_all_over_limit']}/{fs['src_all_ceiling']} (exceptions={fs['exceptions']})"
    )
    if args.report_sizes and fs["top_src_xu"]:
        print("  src/xu files >2000 lines:")
        for item in fs["top_src_xu"]:
            print(f"    {item['lines']:6d}  {item['path']}")

    if report["errors"]:
        print("Violations:", file=sys.stderr)
        for err in report["errors"]:
            print(f"  - {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
