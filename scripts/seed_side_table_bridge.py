#!/usr/bin/env python3
"""Build a disposable transition compiler with an expanded checker side-table limit.

An older published seed (such as v0.18.2) enforces a 2,000,000-entry checker
side-table limit in `src/xu/typeenv/schema.xu`, which the expanded v0.18.3+
self-host closure exceeds, and carries a caller-saved `remat_aff` base-register
clobber in `src/xu/codegen/regalloc_remat.xu`. Use the published seed's
SHA-bound SDK sources with only those targeted transition patches to compile a
disposable transition compiler once, then restart Gen1 against the complete,
unchanged current source tree and require the normal fixed point.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


OLD_GUARD = "if i > 2000000 {"
NEW_GUARD = "if i > 8000000 {"

OLD_REMAT_CASE2 = """                if r >= 0 && r < 32 {
                    inv := (loc < f.nparams && loc_store_cnt[loc] == 0) ||
                           (loc >= f.nparams && loc_store_cnt[loc] == 1 && loc_store_blk[loc] == 0 && !bb0_has_pred && loc_store_pos[loc] < s.start[t])
                    in_callee := ra_is_in_callee(callee, r)
                    $span_lo := 0
                    if loc >= f.nparams { span_lo = loc_store_pos[loc] }
                    live_cov := ra_segs_cover(segs, nt + loc, t) && (in_callee || !crosses[t])
                    excl_ok := ra_reg_exclusive(info, nt, nl, r, nt + loc) && (in_callee || s.calls.len == 0)
                    local_ok := !s.is_global[t] && !bb0_has_pred && s.home[t] == 0 &&
                                (in_callee || ra_no_calls_in(s, span_lo, s.end[t])) &&
                                ra_reg_free_in_span(segs, info, nt, nl, r, nt + loc, span_lo, s.end[t])"""

NEW_REMAT_CASE2 = """                if r >= 0 && r < 32 && ra_is_in_callee(callee, r) {
                    inv := (loc < f.nparams && loc_store_cnt[loc] == 0) ||
                           (loc >= f.nparams && loc_store_cnt[loc] == 1 && loc_store_blk[loc] == 0 && !bb0_has_pred && loc_store_pos[loc] < s.start[t])
                    $span_lo := 0
                    if loc >= f.nparams { span_lo = loc_store_pos[loc] }
                    live_cov := ra_segs_cover(segs, nt + loc, t)
                    excl_ok := ra_reg_exclusive(info, nt, nl, r, nt + loc)
                    local_ok := !s.is_global[t] && !bb0_has_pred && s.home[t] == 0 &&
                                ra_reg_free_in_span(segs, info, nt, nl, r, nt + loc, span_lo, s.end[t])"""

OLD_REMAT_CASE3 = """            if dom && !ra_segs_contain_pos(segs, t, def_pos[src_t]) {
                r := info.temp_reg[src_t]
                in_callee := ra_is_in_callee(callee, r)
                live_cov := ra_segs_cover(segs, src_t, t) && (in_callee || (!crosses[t] && !crosses[src_t]))
                excl_ok := ra_reg_exclusive(info, nt, nl, r, src_t) && (in_callee || s.calls.len == 0)
                local_ok := !s.is_global[t] && def_blk[src_t] == s.home[t] &&
                            (in_callee || ra_no_calls_in(s, def_pos[src_t], s.end[t])) &&
                            ra_reg_free_in_span(segs, info, nt, nl, r, src_t, def_pos[src_t], s.end[t])"""

NEW_REMAT_CASE3 = """            r := info.temp_reg[src_t]
            if ra_is_in_callee(callee, r) && dom && !ra_segs_contain_pos(segs, t, def_pos[src_t]) {
                live_cov := ra_segs_cover(segs, src_t, t)
                excl_ok := ra_reg_exclusive(info, nt, nl, r, src_t)
                local_ok := !s.is_global[t] && def_blk[src_t] == s.home[t] &&
                            ra_reg_free_in_span(segs, info, nt, nl, r, src_t, def_pos[src_t], s.end[t])"""


def source_digest(source: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(source.rglob("*.xu")):
        digest.update(path.relative_to(source).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def prepare(seed: Path, destination: Path) -> dict[str, str]:
    version_output = subprocess.check_output([str(seed), "--version"], text=True)
    plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", version_output)
    match = re.search(r"Xu Compiler Toolchain v(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)", plain)
    digest = hashlib.sha256(seed.read_bytes()).hexdigest()
    if not match:
        raise ValueError("Unrecognized hosted SDK seed identity: sha256=" + digest + " output=" + repr(plain))
    version = match.group(1)
    print("seed_side_table_bridge: original seed version=" + version + " sha256=" + digest, flush=True)
    candidates = [seed.parent / ".xu-seed-sources" / digest, seed.parent.parent]
    sdk = next(
        (
            p
            for p in candidates
            if (p / "VERSION").is_file()
            and (p / "VERSION").read_text(encoding="utf-8").strip() == version
            and (p / "src/cmd/compile/main.xu").is_file()
            and (p / "src/xu/typeenv/schema.xu").is_file()
        ),
        None,
    )
    if sdk is None:
        raise ValueError("Matching published seed sources missing; restore its SDK again")

    shutil.copytree(sdk / "src", destination / "src")
    shutil.copy2(sdk / "VERSION", destination / "VERSION")

    schema_path = destination / "src/xu/typeenv/schema.xu"
    schema_text = schema_path.read_text(encoding="utf-8")
    if schema_text.count(OLD_GUARD) != 1:
        raise ValueError("Expected single checker side-table 2M guard in published seed schema.xu")
    schema_path.write_text(schema_text.replace(OLD_GUARD, NEW_GUARD, 1), encoding="utf-8")

    remat_path = destination / "src/xu/codegen/regalloc_remat.xu"
    if remat_path.is_file():
        remat_text = remat_path.read_text(encoding="utf-8")
        c2 = remat_text.count(OLD_REMAT_CASE2)
        c3 = remat_text.count(OLD_REMAT_CASE3)
        if c2 != c3 or (c2 not in (0, 1)):
            raise ValueError(f"Unexpected regalloc_remat.xu caller-saved match counts: case2={c2}, case3={c3}")
        if c2 == 1:
            remat_text = remat_text.replace(OLD_REMAT_CASE2, NEW_REMAT_CASE2, 1)
            remat_text = remat_text.replace(OLD_REMAT_CASE3, NEW_REMAT_CASE3, 1)
            remat_path.write_text(remat_text, encoding="utf-8")

    return {
        "transition": "side_table_limit_v1",
        "published_version": version,
        "published_seed_sha256": digest,
        "transition_source_sha256": source_digest(destination / "src"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, required=True, help="original published seed identity")
    parser.add_argument("--compiler", type=Path, required=True, help="effective seed after existing syntax bridges")
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("compiler_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    seed, compiler = args.seed.resolve(), args.compiler.resolve()
    destination, output = args.destination.resolve(), args.output.resolve()
    if destination == seed.parent.parent or destination.exists():
        raise ValueError("Transition must use a fresh private source directory")

    record = prepare(seed, destination)
    private_seed = destination / "bin" / compiler.name
    private_seed.parent.mkdir()
    shutil.copy2(compiler, private_seed)
    private_seed.chmod(0o755)
    record["effective_seed_sha256"] = hashlib.sha256(private_seed.read_bytes()).hexdigest()
    (destination / "source.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (destination / "source.sha256").write_text(record["transition_source_sha256"] + "\n", encoding="utf-8")
    print("seed_side_table_bridge: " + json.dumps(record, sort_keys=True), flush=True)

    sources = sorted((destination / "src/cmd/compile").glob("*.xu"))
    main_source = destination / "src/cmd/compile/main.xu"
    sources.remove(main_source)
    profile = args.compiler_args[1:] if args.compiler_args[:1] == ["--"] else args.compiler_args
    env = dict(os.environ, XU_ROOT=str(destination), XU_STDLIB_ROOT=str(destination / "src"), XUPATH="")
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [str(private_seed), "build", *profile, str(main_source), *map(str, sources), "-o", str(output)],
        cwd=destination,
        env=env,
        check=True,
    )


if __name__ == "__main__":
    main()
