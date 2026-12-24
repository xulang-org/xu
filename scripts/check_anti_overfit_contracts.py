#!/usr/bin/env python3
"""Static anti-overfitting / anti-narrowing contract checker for the Xu compiler.

Checks:
  C1  PS_* registry integrity in src/xu/opt/pm_timings.xu (contiguous IDs
      0..PS_COUNT-1, names.push count == PS_COUNT, PS_COUNT <= baseline max).
  C2  100% XU_PASS_STATS=1 instrumentation coverage for every opt_* pass call
      in pipeline.xu, pm_par_post.xu, and driver.xu.
  C3  anti_overfit_baseline.json schema integrity, sorted unique allowlists,
      empty overfit_skew_allowlist, and zero stale pass names.
  C4  Zero hardcoded benchmark names in non-comment code under src/xu/opt/
      and src/xu/codegen/.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_ALLOWLIST_KEYS = (
    "xu_fast_zero_hit_allowlist",
    "xu_zero_hit_allowlist",
    "bench_only_allowlist",
    "overfit_skew_allowlist",
    "dead_everywhere_allowlist",
)
# Documented non-pass helpers or wrapper-recorded calls in pipeline/driver.
HELPER_CALL_ALLOWLIST = {
    ("src/xu/opt/pipeline.xu", "opt_unit_has_alloc_unzeroed"),
    ("src/xu/driver/driver.xu", "opt_dfe_attribution"),
    ("src/xu/driver/driver.xu", "opt_v128_scalarize"),
}
WRAPPER_CALLS = {
    "opt_sret_const_prop_ex": "pm_run_sret_ex_tv",
    "opt_sret_const_prop_vrp": "pm_run_sret_vrp_tv",
}
SKIP_CALL_NAMES = {"opt_cfg", "opt_pipeline", "opt_jobs", "opt_pass_mgr"}
BENCH_NAME_RE = re.compile(
    r"\b(scimark|blackscholes|smith_waterman|awfy|plb2|osprey|hmac_pbkdf2|"
    r"llama_quant|mandelbrot|nbody|sieve_primes|spectralnorm|fannkuch|fasta|bvh_ray)\b",
    re.IGNORECASE,
)


def parse_ps_registry(pm_timings_path: Path) -> tuple[list[str], int | None, list[str]]:
    errors: list[str] = []
    if not pm_timings_path.is_file():
        return [], None, [f"missing {pm_timings_path}"]
    text = pm_timings_path.read_text(encoding="utf-8", errors="replace")

    count_m = re.search(r"(?m)^pub const PS_COUNT\s*=\s*(\d+)\s*$", text)
    if not count_m:
        return [], None, ["C1: missing `pub const PS_COUNT = <N>` in pm_timings.xu"]
    ps_count = int(count_m.group(1))

    consts: dict[str, int] = {}
    dup_consts: list[str] = []
    for m in re.finditer(r"(?m)^pub const (PS_[A-Z0-9_]+)\s*=\s*(\d+)\s*$", text):
        nm, val = m.group(1), int(m.group(2))
        if nm == "PS_COUNT":
            continue
        if nm in consts:
            dup_consts.append(nm)
        consts[nm] = val
    if dup_consts:
        errors.append(f"C1: duplicate PS_* constants: {sorted(set(dup_consts))}")

    ids = sorted(consts.values())
    expected = list(range(ps_count))
    if ids != expected:
        errors.append(f"C1: PS_* IDs are not contiguous 0..{ps_count - 1}: got len={len(ids)}, min={ids[0] if ids else None}, max={ids[-1] if ids else None}")

    fn_m = re.search(r"(?s)\bfn pm_ps_new\b.*?\n\}", text)
    if not fn_m:
        errors.append("C1: missing `fn pm_ps_new` in pm_timings.xu")
        return [], ps_count, errors
    names = re.findall(r'names\.push\("([a-z0-9_]+)"\)', fn_m.group(0))
    if len(names) != ps_count:
        errors.append(f"C1: pm_ps_new names.push count ({len(names)}) != PS_COUNT ({ps_count})")
    if len(set(names)) != len(names):
        seen: set[str] = set()
        dups = sorted({n for n in names if n in seen or seen.add(n)})
        errors.append(f"C1: duplicate pass names in pm_ps_new: {dups}")
    return names, ps_count, errors


DRIVER_DEFERRED_RECORD = {
    "opt_coro_stack_unit_ex": "PS_CORO_STACK",
}


def check_instrumentation(root: Path) -> list[str]:
    errors: list[str] = []
    targets = [
        "src/xu/opt/pipeline.xu",
        "src/xu/opt/pm_par_post.xu",
        "src/xu/driver/driver.xu",
    ]
    for rel in targets:
        p = root / rel
        if not p.is_file():
            errors.append(f"C2: missing {rel}")
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        for i, ln in enumerate(lines, 1):
            stripped = ln.lstrip()
            if stripped.startswith("//") or stripped.startswith("fn ") or stripped.startswith("pub fn "):
                continue
            code = ln.split("//", 1)[0]
            for m in re.finditer(r"\b(opt_[a-z0-9_]+)\s*\(", code):
                nm = m.group(1)
                if nm in SKIP_CALL_NAMES or (rel, nm) in HELPER_CALL_ALLOWLIST:
                    continue
                if rel == "src/xu/opt/pipeline.xu" and nm in WRAPPER_CALLS:
                    continue
                if rel == "src/xu/driver/driver.xu" and nm in DRIVER_DEFERRED_RECORD:
                    ps_sym = DRIVER_DEFERRED_RECORD[nm]
                    if f"pm_record_driver_stat($&pm, opt.{ps_sym}" not in text:
                        errors.append(f"C2: deferred driver stat missing for {nm}() -> {ps_sym}")
                    continue
                window = "\n".join(lines[max(0, i - 3):min(len(lines), i + 4)])
                if "pm_ps_" not in window and "pm_record_driver_stat" not in window:
                    errors.append(f"C2: uninstrumented pass call {rel}:{i}: {nm}()")
        if rel == "src/xu/opt/pipeline.xu":
            for raw_fn, wrapper in WRAPPER_CALLS.items():
                for i, ln in enumerate(lines, 1):
                    s = ln.lstrip()
                    if s.startswith("//") or s.startswith("fn "):
                        continue
                    code = ln.split("//", 1)[0]
                    if re.search(rf"\b{re.escape(wrapper)}\s*\(", code):
                        window = "\n".join(lines[max(0, i - 1):min(len(lines), i + 4)])
                        if "pm_ps_u(" not in window:
                            errors.append(f"C2: uninstrumented wrapper call {rel}:{i}: {wrapper}() (for {raw_fn})")
    return errors


def check_baseline(baseline_path: Path, valid_names: set[str], ps_count: int | None) -> tuple[dict, list[str]]:
    errors: list[str] = []
    if not baseline_path.is_file():
        return {}, [f"C3: missing baseline file {baseline_path}"]
    try:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {}, [f"C3: invalid JSON in {baseline_path}: {exc}"]
    if not isinstance(baseline, dict):
        return {}, ["C3: baseline root must be a JSON object"]

    if baseline.get("schema_version") != 1:
        errors.append(f"C3: schema_version must be 1, got {baseline.get('schema_version')!r}")
    max_passes = baseline.get("max_opt_passes")
    if not isinstance(max_passes, int) or max_passes < 1:
        errors.append(f"C3: max_opt_passes must be a positive int, got {max_passes!r}")
    elif ps_count is not None and ps_count > max_passes:
        errors.append(f"C1/C3: PS_COUNT ({ps_count}) exceeds baseline max_opt_passes ({max_passes})")

    for key in REQUIRED_ALLOWLIST_KEYS:
        val = baseline.get(key)
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            errors.append(f"C3: {key} must be a list of strings")
            continue
        if val != sorted(set(val)):
            errors.append(f"C3: {key} must be sorted and unique")
        if key == "overfit_skew_allowlist" and val:
            errors.append(f"C3: overfit_skew_allowlist must remain empty, got {val}")
        if valid_names:
            stale = sorted(set(val) - valid_names)
            if stale:
                errors.append(f"C3: stale pass names in {key} (not in pm_timings.xu): {stale}")

    known_cliffs = baseline.get("known_cliffs")
    if not isinstance(known_cliffs, list) or not all(isinstance(x, str) for x in known_cliffs):
        errors.append("C3: known_cliffs must be a list of strings")
    elif known_cliffs != sorted(set(known_cliffs)):
        errors.append("C3: known_cliffs must be sorted and unique")

    return baseline, errors


def check_no_hardcoded_bench_names(root: Path) -> list[str]:
    errors: list[str] = []
    for sub in ("src/xu/opt", "src/xu/codegen"):
        d = root / sub
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*.xu")):
            rel = p.relative_to(root).as_posix()
            for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if ln.lstrip().startswith("//"):
                    continue
                code = ln.split("//", 1)[0]
                m = BENCH_NAME_RE.search(code)
                if m:
                    errors.append(f"C4: hardcoded benchmark identifier {m.group(0)!r} in {rel}:{i}")
    return errors


def check_repo(root: Path, baseline_path: Path) -> list[str]:
    names, ps_count, errs = parse_ps_registry(root / "src/xu/opt/pm_timings.xu")
    errs.extend(check_instrumentation(root))
    _, b_errs = check_baseline(baseline_path, set(names), ps_count)
    errs.extend(b_errs)
    errs.extend(check_no_hardcoded_bench_names(root))
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--baseline", default="")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    baseline_path = Path(args.baseline) if args.baseline else (root / "scripts" / "anti_overfit_baseline.json")
    errors = check_repo(root, baseline_path)
    if errors:
        print("check_anti_overfit_contracts FAIL:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("check_anti_overfit_contracts PASS (C1 registry, C2 coverage, C3 baseline, C4 no bench names)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
