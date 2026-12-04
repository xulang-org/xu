#!/usr/bin/env python3
"""Byte-for-byte equivalence oracle for Xu compiler refactoring (S0-S7, E1-E2).

Compiles every program in testdata/equiv/manifest.txt across the target and
optimization-profile matrix with both --base and --candidate compilers, then
asserts byte-for-byte identical SHA-256 digests on every produced artifact.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[2]

ALL_TARGETS = [
    "macos-arm64",
    "macos-x64",
    "linux-x64",
    "linux-arm64",
    "windows-x64",
    "riscv64",
    "wasm32",
    "thumb",
    "xtensa",
]
HOSTED_TARGETS = [
    "macos-arm64",
    "macos-x64",
    "linux-x64",
    "linux-arm64",
    "windows-x64",
    "riscv64",
]

PROFILE_FLAGS: dict[str, list[str]] = {
    "no-opt": ["--no-opt"],
    "default": [],
    "release": ["--release"],
    "ra1": ["--ra=1"],
}


@dataclass(frozen=True)
class ManifestEntry:
    scope: str
    rel_path: str


@dataclass(frozen=True)
class CaseResult:
    program: str
    target: str
    profile: str
    ok: bool
    base_sha256: str
    cand_sha256: str
    base_size: int
    cand_size: int
    error: str = ""


def parse_manifest(path: Path) -> list[ManifestEntry]:
    entries: list[ManifestEntry] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 2 or parts[0] not in {"all", "hosted"}:
            raise ValueError(f"{path}:{lineno}: expected '<all|hosted> | <path>', got {raw!r}")
        full = ROOT / parts[1]
        if not full.is_file():
            raise FileNotFoundError(f"{path}:{lineno}: missing source file {parts[1]}")
        entries.append(ManifestEntry(scope=parts[0], rel_path=parts[1]))
    return entries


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


def resolve_artifact(out_base: Path) -> Path | None:
    for cand in (out_base, Path(str(out_base) + ".exe"), out_base.with_suffix(".exe")):
        if cand.is_file():
            return cand
    return None


def compile_once(
    compiler: Path,
    src_rel: str,
    target: str,
    profile: str,
    work_dir: Path,
    label: str,
) -> tuple[str, int, str]:
    run_dir = work_dir / label
    run_dir.mkdir(parents=True, exist_ok=True)
    out_base = run_dir / "artifact"
    cmd = [
        str(compiler),
        "build",
        str((ROOT / src_rel).resolve()),
        "--target",
        target,
        *PROFILE_FLAGS[profile],
        "-o",
        str(out_base),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        env=hermetic_env(run_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "").strip().splitlines()
        tail = msg[-1] if msg else f"exit {proc.returncode}"
        return "", 0, f"{label} compile failed (rc={proc.returncode}): {tail}"
    art = resolve_artifact(out_base)
    if art is None:
        return "", 0, f"{label} produced no output artifact at {out_base}"
    data = art.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data), ""


def run_case(
    base: Path,
    candidate: Path,
    entry: ManifestEntry,
    target: str,
    profile: str,
) -> CaseResult:
    with tempfile.TemporaryDirectory(prefix="xu-equiv-") as td:
        work = Path(td)
        b_sha, b_sz, b_err = compile_once(base, entry.rel_path, target, profile, work, "base")
        if b_err:
            return CaseResult(entry.rel_path, target, profile, False, "", "", 0, 0, b_err)
        c_sha, c_sz, c_err = compile_once(candidate, entry.rel_path, target, profile, work, "cand")
        if c_err:
            return CaseResult(entry.rel_path, target, profile, False, b_sha, "", b_sz, 0, c_err)
        if b_sha != c_sha:
            return CaseResult(
                entry.rel_path,
                target,
                profile,
                False,
                b_sha,
                c_sha,
                b_sz,
                c_sz,
                f"SHA-256 mismatch: base={b_sha[:12]}({b_sz}B) != cand={c_sha[:12]}({c_sz}B)",
            )
        return CaseResult(entry.rel_path, target, profile, True, b_sha, c_sha, b_sz, c_sz, "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="bin/xu.base", help="baseline compiler binary (default: bin/xu.base)")
    parser.add_argument("--candidate", default="bin/xu", help="candidate compiler binary (default: bin/xu)")
    parser.add_argument("--manifest", default="testdata/equiv/manifest.txt", help="manifest path")
    parser.add_argument(
        "--targets",
        default=",".join(ALL_TARGETS),
        help="comma-separated target subset (default: all 9 targets)",
    )
    parser.add_argument(
        "--profiles",
        default="no-opt,default,release,ra1",
        help="comma-separated optimization profiles (default: no-opt,default,release,ra1)",
    )
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 2), help="parallel worker threads")
    parser.add_argument("--json-out", default="", help="optional path to write JSON report")
    args = parser.parse_args()

    base = (ROOT / args.base).resolve() if not Path(args.base).is_absolute() else Path(args.base).resolve()
    cand = (ROOT / args.candidate).resolve() if not Path(args.candidate).is_absolute() else Path(args.candidate).resolve()
    manifest_path = (ROOT / args.manifest).resolve() if not Path(args.manifest).is_absolute() else Path(args.manifest).resolve()

    for label, p in (("base", base), ("candidate", cand)):
        if not p.is_file():
            print(f"equiv_oracle: missing {label} compiler: {p}", file=sys.stderr)
            return 2

    selected_targets = [t.strip() for t in args.targets.split(",") if t.strip()]
    selected_profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]
    for p in selected_profiles:
        if p not in PROFILE_FLAGS:
            print(f"equiv_oracle: unknown profile {p!r} (valid: {', '.join(PROFILE_FLAGS)})", file=sys.stderr)
            return 2

    entries = parse_manifest(manifest_path)
    cases: list[tuple[ManifestEntry, str, str]] = []
    for entry in entries:
        allowed_targets = ALL_TARGETS if entry.scope == "all" else HOSTED_TARGETS
        for target in selected_targets:
            if target in allowed_targets:
                for prof in selected_profiles:
                    cases.append((entry, target, prof))

    t0 = time.perf_counter()
    results: list[CaseResult] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futs = [pool.submit(run_case, base, cand, e, t, p) for (e, t, p) in cases]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())

    results.sort(key=lambda r: (r.program, r.target, r.profile))
    elapsed = time.perf_counter() - t0
    passed = sum(1 for r in results if r.ok)
    failed = [r for r in results if not r.ok]

    print(
        f"equiv_oracle: {'PASS' if not failed else 'FAIL'} "
        f"({passed}/{len(results)} byte-identical in {elapsed:.1f}s; "
        f"base={base.name}, cand={cand.name})"
    )
    if failed:
        for r in failed:
            print(f"  FAIL {r.program} [{r.target} / {r.profile}]: {r.error}", file=sys.stderr)

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ok": len(failed) == 0,
            "base": str(base),
            "candidate": str(cand),
            "manifest": str(manifest_path),
            "total": len(results),
            "passed": passed,
            "failed": len(failed),
            "elapsed_sec": round(elapsed, 3),
            "results": [r.__dict__ for r in results],
        }
        out_p.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
