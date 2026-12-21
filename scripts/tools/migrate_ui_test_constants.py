#!/usr/bin/env python3
"""Migrate local UI tests to canonical uppercase public constants.

Tests are kept outside the repository's upload scope. Run with --write after
updating an existing local test corpus; --check detects any remaining uses.
Only known constants qualified by ui/draw, ui, or draw are changed. Functions
such as ui.request_of and non-UI fields retain their names.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC_CONST = re.compile(r"^pub const ([A-Z][A-Z0-9_]*) =", re.MULTILINE)
REFERENCE = re.compile(r"\b(ui/draw|ui|draw)\.([a-z][a-z0-9_]*)\b")
PREFIXES = ("EV_", "BUTTON_", "MOD_", "CURSOR_", "KEY_", "REQUEST_", "SAMPLER_")


def canonical_names() -> dict[str, set[str]]:
    names: dict[str, set[str]] = {}
    for package in ("ui", "ui/draw"):
        names[package] = {
            name
            for path in (ROOT / "src" / package).glob("*.xu")
            for name in PUBLIC_CONST.findall(path.read_text(encoding="utf-8"))
            if name.startswith(PREFIXES)
        }
    names["draw"] = names["ui/draw"]
    return names


def migrate(source: str, names: dict[str, set[str]]) -> tuple[str, int]:
    count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal count
        package, name = match.groups()
        canonical = name.upper()
        if canonical not in names[package]:
            return match.group(0)
        count += 1
        return f"{package}.{canonical}"

    return REFERENCE.sub(replace, source), count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--write", action="store_true", help="update tests in place")
    modes.add_argument("--check", action="store_true", help="fail if migration is needed (default)")
    parser.add_argument("--tests-root", type=Path, default=ROOT / "tests")
    args = parser.parse_args()
    if not args.tests_root.is_dir():
        parser.error(f"test directory does not exist: {args.tests_root}")
    names = canonical_names()
    files = replacements = 0
    for path in sorted(args.tests_root.rglob("*")):
        if path.suffix not in {".py", ".xu"} or not path.is_file() or path.is_symlink():
            continue
        source = path.read_text(encoding="utf-8")
        # Includes Xu source embedded in the Python bridge tests.
        if "#ui" not in source:
            continue
        updated, count = migrate(source, names)
        if not count:
            continue
        files += 1
        replacements += count
        print(f"{path}: {count} reference(s)")
        if args.write:
            path.write_text(updated, encoding="utf-8")
    action = "migrated" if args.write else "remaining"
    print(f"UI constants: {replacements} {action} reference(s) in {files} file(s)")
    return int(not args.write and files > 0)


if __name__ == "__main__":
    raise SystemExit(main())
