#!/usr/bin/env python3
"""R64-R66 Unified Formal, Machine-Code Byte & `@pcc` Stdlib Verification Gate.

Orchestrates all 9 high-assurance verification suites in deterministic order:
  1. `scripts/test_pass_translation_verify.py`      — In-compiler MIR pass translation validation + Z3 `QF_ABV`
  2. `scripts/test_mc_diff_verify.py`               — Emitted ARM64/x64/Wasm32+SIMD128 `.text`/`.wasm` byte verifier
  3. `scripts/test_verified_lz4.py`                 — `@pcc` `XUPCC001` + supersonic `compress/lz4`
  4. `scripts/test_verified_zlib.py`                — `@pcc` `XUPCC001` + supersonic `compress/zlib` & `compress/flate`
  5. `scripts/test_verified_aes_gcm.py`             — `@pcc` `XUPCC001` + 4/8-way pipelined AES-GCM + 4-block Karatsuba GHASH
  6. `scripts/test_verified_chacha20poly1305.py`    — `@pcc` `XUPCC001` + 4-way NEON / 2-way SSE2 ChaCha20-Poly1305 & XChaCha20
  7. `scripts/check_crypto_constant_time.py`        — Constant-time contract & boundary audit
  8. `scripts/check_crypto_constant_time_codegen.py`— Constant-time machine-code audit (ARM64/x64)
  9. `scripts/test_chase_lev_deque.py`              — Chase-Lev work-stealing deque (Z3 weak-memory BMC, barrier audit, 8-worker stress)
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUITES = (
    ("Single-Pass MIR Translation Validation (XU_VERIFY_MIR + Z3 QF_ABV)", "scripts/test_pass_translation_verify.py"),
    ("Emitted Machine-Code Byte Differential Verification (ARM64/x64/Wasm)", "scripts/test_mc_diff_verify.py"),
    ("Verified + Supersonic compress/lz4 (@pcc XUPCC001 + CLI Interop)", "scripts/test_verified_lz4.py"),
    ("Verified + Supersonic compress/zlib & flate (@pcc XUPCC001 + libz Interop)", "scripts/test_verified_zlib.py"),
    ("Verified + Hardware-Pipelined AES-GCM (@pcc XUPCC001 + NIST SP 800-38D)", "scripts/test_verified_aes_gcm.py"),
    ("Verified + Supersonic ChaCha20-Poly1305 & XChaCha20 (@pcc XUPCC001 + RFC 8439)", "scripts/test_verified_chacha20poly1305.py"),
    ("Constant-Time Contract & Boundary Audit (XU-CT-CONTRACT v1)", "scripts/check_crypto_constant_time.py"),
    ("Constant-Time Machine-Code Audit (ARM64/x64 Branchless Codegen)", "scripts/check_crypto_constant_time_codegen.py"),
    ("Chase-Lev Work-Stealing Deque (Z3 Weak-Memory + Barrier Audit + 8-Worker Stress)", "scripts/test_chase_lev_deque.py"),
)


def build_suite_cmd(script_path: Path, xu_bin: str, xu_root: Path, quick: bool) -> list[str]:
    src = script_path.read_text(encoding="utf-8")
    cmd = [sys.executable, str(script_path)]
    if '"--compiler"' in src or "'--compiler'" in src:
        cmd.extend(["--compiler", xu_bin])
    elif '"--xu"' in src or "'--xu'" in src:
        cmd.extend(["--xu", xu_bin])
    if '"--xu-root"' in src or "'--xu-root'" in src:
        cmd.extend(["--xu-root", str(xu_root)])
    if quick and ('"--quick"' in src or "'--quick'" in src):
        cmd.append("--quick")
    return cmd


def main() -> int:
    ap = argparse.ArgumentParser(description="Run all 6 formal, machine-code & @pcc stdlib verification suites.")
    ap.add_argument("--compiler", default=str(ROOT / "bin" / "xu"), help="Path to xu compiler binary")
    ap.add_argument("--xu-root", default=str(ROOT), help="Path to xu repository root")
    ap.add_argument("--quick", action="store_true", help="Run bounded fast profile for pre-commit / hardening_gate")
    args = ap.parse_args()

    xu_bin = str(Path(args.compiler).resolve())
    xu_root = Path(args.xu_root).resolve()
    if not os.access(xu_bin, os.X_OK):
        print(f"verify_formal_pillars: compiler not executable: {xu_bin}", file=sys.stderr)
        return 1

    env = dict(os.environ)
    env.pop("XUPATH", None)
    env["XU_ROOT"] = str(xu_root)
    env["XU_STDLIB_ROOT"] = str(xu_root / "src")
    env["XU_COMPILER"] = xu_bin

    t_start = time.monotonic()
    mode_str = "quick" if args.quick else "full"
    print(f"== Xu Three-Pillar Formal & Machine-Code Verification Gate ({mode_str}) ==")
    print(f"  compiler: {xu_bin}")
    print(f"  xu_root:  {xu_root}")

    for idx, (title, rel_script) in enumerate(SUITES, 1):
        script_path = xu_root / rel_script
        if not script_path.is_file():
            print(f"FAIL [{idx}/{len(SUITES)}] missing suite {script_path}", file=sys.stderr)
            return 1
        cmd = build_suite_cmd(script_path, xu_bin, xu_root, args.quick)
        print(f"\n-- [{idx}/{len(SUITES)}] {title} --")
        t0 = time.monotonic()
        cp = subprocess.run(cmd, cwd=str(xu_root), env=env)
        dt = time.monotonic() - t0
        if cp.returncode != 0:
            print(f"FAIL [{idx}/{len(SUITES)}] {rel_script} exited {cp.returncode} ({dt:.2f}s)", file=sys.stderr)
            return cp.returncode
        print(f"OK [{idx}/{len(SUITES)}] {rel_script} ({dt:.2f}s)")

    total_s = time.monotonic() - t_start
    print(f"\nALL {len(SUITES)}/{len(SUITES)} FORMAL, MACHINE-CODE & @pcc STDLIB PILLAR SUITES PASSED ({total_s:.2f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
