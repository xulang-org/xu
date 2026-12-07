#!/usr/bin/env python3
"""Self-contained regression gate for Xu v0.18 language & compiler features.

Covers field-disjoint borrows, M156/M162 lifetime/rebind soundness, JSON
diagnostics, --fast dev builds, split_mut/[$]T, xu.scope, sync.Shared#T,
compile-time @fields/for const/if const, @acquire/@release obligations,
perceus drop-reuse/affine remat, ref-payload enums, and loop back-edge fixes.
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from v018_cases_neg import NEG_CASES, NegCase
from v018_cases_pos import POS_CASES, PosCase


SYNTAX_NOISE = (
    "unexpected character",
    "unexpected token",
    "expected ",
    "undefined name",
    "unknown type",
    "unknown compile tag",
)


def default_xu_path() -> Path:
    exe = "xu.exe" if platform.system().lower().startswith("win") else "xu"
    return REPO_ROOT / "bin" / exe


def make_env(xu_path: Path, debug_free: bool = False) -> dict[str, str]:
    env = os.environ.copy()
    env["XU_ROOT"] = str(REPO_ROOT)
    env["XU_STDLIB_ROOT"] = str(REPO_ROOT / "src")
    env["XUPATH"] = str(REPO_ROOT / "src")
    if debug_free:
        env["XU_DEBUG_FREE"] = "1"
    else:
        env.pop("XU_DEBUG_FREE", None)
    return env


def run_neg(xu: Path, tmpdir: Path, idx: int, case: NegCase) -> Optional[str]:
    src = tmpdir / f"neg_{idx:03d}.xu"
    src.write_text(case.code, encoding="utf-8")
    cmd = [str(xu), "check"]
    if case.diag_code or case.check_timeline_json:
        cmd.append("--diag-format=json")
    cmd.append(str(src))
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=make_env(xu),
        timeout=60,
    )
    raw_out = (proc.stdout + "\n" + proc.stderr).strip()
    out = raw_out.replace(str(src), "<src>")
    if proc.returncode == 0:
        return f"expected compile error, but succeeded:\n{out}"
    low = out.lower()
    if not case.allow_noise:
        for noise in SYNTAX_NOISE:
            if noise in low:
                return f"unexpected syntax/front-end error ({noise}):\n{out}"

    if case.diag_code or case.check_timeline_json:
        payload = None
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("{") and '"diagnostics"' in line:
                try:
                    payload = json.loads(line)
                    break
                except json.JSONDecodeError as e:
                    return f"invalid JSON output: {e}: {line[:200]}"
        if payload is None:
            return f"missing JSON output; rc={proc.returncode}; out={out[:300]}"
        if payload.get("ok") is not False:
            return f"expected ok=false in JSON payload, got {payload.get('ok')}"
        diags = payload.get("diagnostics", [])
        if not diags:
            return "expected non-empty diagnostics list in JSON payload"
        d0 = diags[0]
        for key in ("code", "severity", "file", "line", "col", "summary", "message", "related_spans", "notes", "help"):
            if key not in d0:
                return f"diagnostic missing JSON key '{key}'"
        if case.diag_code and all(d.get("code") != case.diag_code for d in diags):
            return f"expected diag code {case.diag_code}, got {[d.get('code') for d in diags]} msg={d0.get('summary')!r}"
        if case.check_timeline_json:
            roles = {sp.get("role") for sp in d0.get("related_spans", [])}
            if "borrow_start" not in roles or "borrow_last_use" not in roles:
                return f"expected borrow_start & borrow_last_use related_spans, got {d0.get('related_spans')}"
            if not d0.get("help"):
                return f"expected non-empty help array, got {d0.get('help')}"
    elif case.expect_substrings and not any(s.lower() in low for s in case.expect_substrings):
        return (
            f"missing expected diagnostic {case.expect_substrings!r};\n"
            f"actual output:\n{out}"
        )
    return None


def run_pos_mode(
    xu: Path,
    tmpdir: Path,
    idx: int,
    case: PosCase,
    mode: str,
    target: str = "",
) -> Optional[str]:
    tag = mode.lstrip("-")
    exe_suffix = ".exe" if (target.startswith("windows-") or platform.system().lower().startswith("win")) else ""
    src = tmpdir / f"pos_{idx:03d}_{tag}.xu"
    exe = tmpdir / f"pos_{idx:03d}_{tag}{exe_suffix}"
    src.write_text(case.code, encoding="utf-8")

    cmd = [str(xu), "build", "-o", str(exe)]
    if mode in ("--fast", "--no-opt"):
        cmd.append(mode)
    if target:
        cmd.extend(["--target", target])
    cmd.append(str(src))

    comp = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=make_env(xu),
        timeout=120,
    )
    if comp.returncode != 0:
        return f"[{tag}] build failed ({comp.returncode}):\n{comp.stdout}\n{comp.stderr}"

    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        env=make_env(xu, debug_free=True),
        timeout=60,
    )
    out = run.stdout
    err = run.stderr
    combined = (out + "\n" + err).lower()

    if case.expect_trap:
        if run.returncode == 0:
            return f"[{tag}] expected runtime trap, but exited 0; stdout={out!r} stderr={err!r}"
        if run.returncode in (-11, -10, 139, 138):
            return f"[{tag}] raw memory crash rc={run.returncode}; stdout={out!r} stderr={err!r}"
        if case.expect_trap_substrings and not any(
            s.lower() in combined for s in case.expect_trap_substrings
        ):
            return (
                f"[{tag}] trap rc={run.returncode} missing expected message "
                f"{case.expect_trap_substrings!r}; out={out!r} err={err!r}"
            )
        return None

    if run.returncode != 0:
        return f"[{tag}] runtime failed rc={run.returncode}:\nstdout:\n{out}\nstderr:\n{err}"

    if case.expect_stdout is not None and out != case.expect_stdout:
        return f"[{tag}] stdout mismatch:\nwant: {case.expect_stdout!r}\ngot:  {out!r}"
    for line in case.expect_stdout_lines:
        if line not in out:
            return f"[{tag}] stdout missing {line!r};\ngot:\n{out}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Xu v0.18 language feature regression gate")
    parser.add_argument("--xu", type=Path, default=default_xu_path(), help="Path to xu compiler")
    parser.add_argument("--filter", default="", help="Only run tests whose name contains substring")
    parser.add_argument("--target", default="", help="Optional --target passed to xu build")
    args = parser.parse_args()

    xu = args.xu.resolve()
    if not xu.is_file():
        print(f"error: xu binary not found: {xu}", file=sys.stderr)
        return 2

    tmpdir = Path(tempfile.mkdtemp(prefix="xu_v018_gate_"))
    failures: list[str] = []
    ran = 0
    try:
        for idx, nc in enumerate(NEG_CASES):
            if args.filter and args.filter not in nc.name:
                continue
            ran += 1
            err = run_neg(xu, tmpdir, idx, nc)
            if err:
                failures.append(f"FAIL [NEG] {nc.name}: {err}")
                print(f"FAIL [NEG] {nc.name}")
            else:
                print(f"PASS [NEG] {nc.name}")

        for idx, pc in enumerate(POS_CASES):
            if args.filter and args.filter not in pc.name:
                continue
            for mode in pc.modes:
                ran += 1
                tag = mode.lstrip("-")
                err = run_pos_mode(xu, tmpdir, idx, pc, mode=mode, target=args.target)
                if err:
                    failures.append(f"FAIL [POS/{tag}] {pc.name}: {err}")
                    print(f"FAIL [POS/{tag}] {pc.name}")
                else:
                    print(f"PASS [POS/{tag}] {pc.name}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    print(f"\nSummary: {ran - len(failures)}/{ran} checks passed")
    if failures:
        print("\nDetails:")
        for f in failures:
            print("---")
            print(f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
