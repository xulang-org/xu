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


def run_xu_test_cli_checks(xu: Path, tmpdir: Path, name_filter: str) -> list[tuple[str, Optional[str]]]:
    """Regression suite for `xu test` discovery, harness execution, and rejection rules."""
    tdir = tmpdir / "xu_test_cli"
    tdir.mkdir(parents=True, exist_ok=True)
    main_xu = tdir / "main.xu"
    main_xu.write_text(
        '@main\nfn helper() int { << 41 }\nfn main() int {\n    println("APP-MAIN")\n    << 0\n}\n',
        encoding="utf-8",
    )
    delib_xu = tdir / "test.deliberate.xu"
    delib_xu.write_text(
        '@main\nfn test_deliberate() {\n    println("TEST-BODY")\n    <<< 17\n}\n',
        encoding="utf-8",
    )
    solo_xu = tdir / "test.solo.xu"
    solo_xu.write_text(
        '@main\nfn test_solo() {\n    println("SOLO-OK")\n}\n',
        encoding="utf-8",
    )
    add_xu = tdir / "test.add.xu"
    add_xu.write_text(
        '@main\nfn test_add() {\n    if helper() + 1 != 42 { <<< 9 }\n    println("ADD-OK")\n}\n',
        encoding="utf-8",
    )
    a_xu = tdir / "test.a.xu"
    a_xu.write_text('@main\nfn test_a() {\n    println("RUN-A")\n}\n', encoding="utf-8")
    b_xu = tdir / "test.b.xu"
    b_xu.write_text('@main\nfn test_b() {\n    println("RUN-B")\n}\n', encoding="utf-8")
    bad_xu = tdir / "bad.xu"
    bad_xu.write_text('@main\nfn test_bad() {\n    println("BAD")\n}\n', encoding="utf-8")
    pkg_dir = tdir / "pkg_dir"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "main.xu").write_text(main_xu.read_text(encoding="utf-8"), encoding="utf-8")
    (pkg_dir / "test.add.xu").write_text(add_xu.read_text(encoding="utf-8"), encoding="utf-8")

    env = make_env(xu)
    results: list[tuple[str, Optional[str]]] = []

    def invoke(args_list: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(xu), *args_list],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )

    def check_case(name: str, fn) -> None:
        if name_filter and name_filter not in name:
            return
        results.append((name, fn()))

    def check_list_standalone() -> Optional[str]:
        p = invoke(["test", "-list", str(delib_xu)])
        if p.returncode != 0 or "test_deliberate" not in p.stdout:
            return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
        return None

    check_case("xu_test_list_standalone", check_list_standalone)

    for mode in ("", "--fast", "--no-opt"):
        tag = mode.lstrip("-") or "default"
        mflag = [mode] if mode else []

        def check_standalone_fail(mf=mflag) -> Optional[str]:
            p = invoke(["test", *mf, str(delib_xu)])
            comb = p.stdout + "\n" + p.stderr
            if p.returncode == 0 or "TEST-BODY" not in p.stdout or "no main function" in comb or "PASS:" in p.stdout:
                return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
            return None

        def check_with_main_fail(mf=mflag) -> Optional[str]:
            p = invoke(["test", *mf, str(main_xu), str(delib_xu)])
            comb = p.stdout + "\n" + p.stderr
            if p.returncode == 0 or "TEST-BODY" not in p.stdout or "APP-MAIN" in comb or "PASS:" in p.stdout:
                return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
            return None

        def check_standalone_pass(mf=mflag) -> Optional[str]:
            p = invoke(["test", *mf, str(solo_xu)])
            if p.returncode != 0 or "SOLO-OK" not in p.stdout or "ok (all tests passed)" not in p.stdout:
                return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
            return None

        def check_with_main_pass(mf=mflag) -> Optional[str]:
            p = invoke(["test", *mf, str(main_xu), str(add_xu)])
            comb = p.stdout + "\n" + p.stderr
            if p.returncode != 0 or "ADD-OK" not in p.stdout or "APP-MAIN" in comb:
                return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
            return None

        check_case(f"xu_test_standalone_fail/{tag}", check_standalone_fail)
        check_case(f"xu_test_with_main_fail/{tag}", check_with_main_fail)
        check_case(f"xu_test_standalone_pass/{tag}", check_standalone_pass)
        check_case(f"xu_test_with_main_pass/{tag}", check_with_main_pass)

    def check_multi_file_once() -> Optional[str]:
        p = invoke(["test", "-v", str(a_xu), str(b_xu)])
        if (
            p.returncode != 0
            or p.stdout.count("RUN-A") != 1
            or p.stdout.count("RUN-B") != 1
            or "=== RUN   test_a" not in p.stdout
            or "--- PASS: test_a" not in p.stdout
            or "=== RUN   test_b" not in p.stdout
            or "--- PASS: test_b" not in p.stdout
        ):
            return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
        return None

    def check_dir_mode() -> Optional[str]:
        p = invoke(["test", str(pkg_dir)])
        comb = p.stdout + "\n" + p.stderr
        if p.returncode != 0 or "ADD-OK" not in p.stdout or "APP-MAIN" in comb:
            return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
        return None

    def check_no_tests_rejected() -> Optional[str]:
        p = invoke(["test", str(main_xu)])
        comb = p.stdout + "\n" + p.stderr
        if p.returncode == 0 or "no test functions" not in comb or "PASS:" in p.stdout:
            return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
        return None

    def check_bad_filename_rejected() -> Optional[str]:
        p = invoke(["test", str(bad_xu)])
        comb = p.stdout + "\n" + p.stderr
        if p.returncode == 0 or "only allowed in test.<name>.xu files" not in comb:
            return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
        return None

    check_case("xu_test_multi_file_once", check_multi_file_once)
    check_case("xu_test_dir_mode", check_dir_mode)
    check_case("xu_test_no_tests_rejected", check_no_tests_rejected)
    check_case("xu_test_bad_filename_rejected", check_bad_filename_rejected)
    return results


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

        if not args.target:
            for cname, err in run_xu_test_cli_checks(xu, tmpdir, args.filter):
                ran += 1
                if err:
                    failures.append(f"FAIL [CLI] {cname}: {err}")
                    print(f"FAIL [CLI] {cname}")
                else:
                    print(f"PASS [CLI] {cname}")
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
