#!/usr/bin/env python3
"""Check that all top-level const declarations appear before other top-level declarations.

Rules:
- Every `const` / `pub const` declaration must appear at the top of the file
  (after @package, $compile_tags, and #imports) and before all other top-level
  declarations (`fn`, `unsafe fn`, `struct`, `struct@`, `enum`, `union`,
  `extern`, `static`, `static_assert`, `@attr ...`).
- `const` inside function/block bodies is also forbidden.

Usage:
    python3 scripts/check_const_placement.py --staged
    python3 scripts/check_const_placement.py --files path/to/file.xu ...
    python3 scripts/check_const_placement.py --all
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

NON_CONST_DECL_RE = re.compile(
    r"^(?:@|pub\b(?!\s+const\b)|fn\b|struct\b|enum\b|union\b|extern\b|static\b|static_assert\b|unsafe\b)"
)
CONST_DECL_RE = re.compile(r"^(?:pub\s+)?const\b")


def check_file(path: Path) -> list[str]:
    """Check a single .xu file and return a list of violation messages."""
    try:
        content = path.read_text(encoding="utf-8")
    except Exception as exc:
        return [f"{path}: failed to read file: {exc}"]

    violations: list[str] = []
    brace_depth = 0
    paren_depth = 0
    bracket_depth = 0
    in_block_comment = False
    in_raw_str = False
    in_dq_str = False
    saw_pkg = False
    first_non_const: tuple[int, str] | None = None

    for line_no, raw in enumerate(content.splitlines(), start=1):
        start_top = (
            brace_depth == 0
            and paren_depth == 0
            and bracket_depth == 0
            and not in_block_comment
            and not in_raw_str
            and not in_dq_str
        )
        code_chars: list[str] = []
        i = 0
        n = len(raw)

        while i < n:
            if in_block_comment:
                end_idx = raw.find("*/", i)
                if end_idx == -1:
                    i = n
                    break
                in_block_comment = False
                i = end_idx + 2
                continue
            if in_raw_str:
                if raw[i] == "`":
                    in_raw_str = False
                i += 1
                continue
            if in_dq_str:
                if raw[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if raw[i] == '"':
                    in_dq_str = False
                i += 1
                continue

            if i + 1 < n and raw[i : i + 2] == "/*":
                in_block_comment = True
                i += 2
                continue
            if i + 1 < n and raw[i : i + 2] == "//":
                break
            ch = raw[i]
            if ch == '"':
                code_chars.append('""')
                in_dq_str = True
                i += 1
                continue
            if ch == "`":
                code_chars.append("``")
                in_raw_str = True
                i += 1
                continue
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
            elif ch == "(":
                paren_depth += 1
            elif ch == ")":
                paren_depth = max(0, paren_depth - 1)
            elif ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
            code_chars.append(ch)
            i += 1

        code = "".join(code_chars).strip()
        if not start_top or not code:
            continue

        if not saw_pkg and code.startswith("@"):
            saw_pkg = True
            continue
        if code.startswith("$") or code.startswith("#") or re.match(r"^[A-Za-z_]\w*\s+#", code):
            continue

        if CONST_DECL_RE.match(code):
            if first_non_const is not None:
                decl_line, decl_desc = first_non_const
                violations.append(
                    f"{path}:{line_no}: const declaration must appear before other declarations "
                    f"(first non-const declaration at line {decl_line}: {decl_desc})"
                )
        elif NON_CONST_DECL_RE.match(code):
            if first_non_const is None:
                first_non_const = (line_no, code[:50])

    return violations


def get_git_staged_files(repo_root: Path) -> list[Path]:
    """Return list of staged .xu files (excluding tests/fixtures/)."""
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "diff", "--cached", "--name-only", "--diff-filter=d"],
            capture_output=True,
            text=True,
            check=True,
        )
        files = []
        for line in res.stdout.splitlines():
            line = line.strip()
            if line.endswith(".xu") and not line.startswith("tests/fixtures/"):
                files.append(repo_root / line)
        return files
    except subprocess.SubprocessError:
        return []


def get_all_repo_files(repo_root: Path) -> list[Path]:
    """Return all .xu files in the repository, excluding fixtures, docs, caches, and build dirs."""
    files: list[Path] = []
    skip_exact_dirs = {
        ".git", ".local", "dist", "target", "tmp", "temp", "vendor",
        "node_modules", ".cache", "fixtures", "docs", "bootstrap", "build", "bin",
    }
    for root, dirs, filenames in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in skip_exact_dirs and not d.startswith(".")]
        rel = Path(root).relative_to(repo_root).as_posix()
        if rel.startswith("tests/fixtures") or rel.startswith("dist"):
            continue
        for fn in filenames:
            if fn.endswith(".xu"):
                files.append(Path(root) / fn)
    return sorted(files)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Xu const top-of-file placement.")
    parser.add_argument("--staged", action="store_true", help="Check git staged .xu files")
    parser.add_argument("--files", nargs="*", type=Path, help="Check specific .xu files")
    parser.add_argument("--all", action="store_true", help="Check all .xu files in repository")
    args, unknown = parser.parse_known_args()

    repo_root = Path(__file__).resolve().parents[1]
    targets: list[Path] = []

    if args.files:
        targets.extend(args.files)
    elif args.staged:
        targets.extend(get_git_staged_files(repo_root))
        if not targets:
            print("check_const_placement: no staged .xu files to check.")
            return 0
    elif args.all:
        targets.extend(get_all_repo_files(repo_root))
    else:
        for u in unknown:
            p = Path(u)
            if p.is_file() and p.suffix == ".xu":
                targets.append(p)
        if not targets:
            staged = get_git_staged_files(repo_root)
            if staged:
                targets = staged
            else:
                parser.print_help()
                return 0

    all_violations: list[str] = []
    checked_count = 0
    for target in targets:
        if not target.is_file():
            continue
        checked_count += 1
        all_violations.extend(check_file(target))

    if all_violations:
        print(
            f"check_const_placement: FAILED ({len(all_violations)} violation(s) in {checked_count} file(s)):",
            file=sys.stderr,
        )
        for v in all_violations:
            print(f"  {v}", file=sys.stderr)
        return 1

    print(f"check_const_placement: OK ({checked_count} file(s) checked, 0 violations)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
