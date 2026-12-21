#!/usr/bin/env python3
"""Scan src/xu/checker, src/xu/borrow, src/xu/ffi and tests/ to generate docs/ERROR_MATRIX.md."""
from __future__ import annotations

import pathlib
import re
import sys
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[2]
TYPEENV_ENV = ROOT / "src/xu/typeenv/env.xu"
SCAN_DIRS = [
    ROOT / "src/xu/checker",
    ROOT / "src/xu/borrow",
    ROOT / "src/xu/ffi",
]
TESTS_DIR = ROOT / "tests"
OUT_MD = ROOT / "docs/ERROR_MATRIX.md"

CODE_DESCRIPTIONS = {
    "XU001": ("Name Resolution", "Undefined identifier, function, type, or symbol"),
    "XU002": ("Name Resolution", "Duplicate declaration, alias, parameter, or field"),
    "XU003": ("Visibility", "Access to private symbol or field across module boundary"),
    "XU004": ("Entry Point", "Missing or duplicate `main` function"),
    "XU005": ("Module/Import", "Unresolved module import or duplicate import alias"),
    "XU010": ("Type Checking", "Type mismatch, invalid assignment or conversion"),
    "XU011": ("Type Checking", "Unknown struct field or enum variant"),
    "XU012": ("Type Checking", "Call/method arity or parameter mismatch"),
    "XU013": ("Type Checking", "Invalid cast, operator, index, or slice type"),
    "XU014": ("Type Checking", "Generic, interface, or constraint bound error"),
    "XU020": ("Ownership", "Use of moved value or ownership violation"),
    "XU021": ("Borrowing", "Conflicting mutable/shared borrow or aliasing error"),
    "XU022": ("Mutability", "Write to immutable binding or through shared reference"),
    "XU023": ("Lifetime", "Dangling reference or lifetime escape"),
    "XU024": ("Resource Safety", "Undischarged `@obligation` or resource drop violation"),
    "XU030": ("Control Flow", "Missing return, unreachable code, or non-exhaustive match"),
    "XU031": ("Error Handling", "Unhandled throwing call or invalid `>>` / `>>>` usage"),
    "XU032": ("Control Flow", "Loop control (`<-` / `->`) outside loop"),
    "XU040": ("Arithmetic Safety", "Compile-time division by zero"),
    "XU041": ("Arithmetic Safety", "Compile-time division overflow (`INT_MIN / -1`)"),
    "XU042": ("Const/Static", "Invalid constant/static initializer or integer out of range"),
    "XU043": ("Static Assert", "Compile-time `static_assert` failure"),
    "XU050": ("Unsafe/Low-Level", "Unsafe operation outside `unsafe` block or raw pointer misuse"),
    "XU051": ("FFI/ABI", "Invalid `extern \"C\"`, `@repr(C)`, or variadic ABI usage"),
    "XU052": ("Memory Layout", "Invalid `offsetof`, `sizeof`, `@align`, or `@bits` layout"),
    "XU053": ("Concurrency/IRQ", "Channel, `xu` spawn, `select`, or IRQ restriction violation"),
    "XU099": ("Semantic", "General semantic error"),
    "XUW01": ("Warning", "Unbounded or mutual recursion warning"),
    "XUW02": ("Warning", "Possible runtime division by zero warning"),
    "XUW03": ("Warning", "Unused or shadowed binding warning"),
    "XUW99": ("Warning", "General compiler warning"),
}

ERR_RULES = [
    ("division by zero", "XU040"),
    ("division overflow", "XU041"),
    ("static_assert", "XU043"),
    ("no main function", "XU004"),
    ("multiple main functions", "XU004"),
    ("not found in compilation inputs", "XU005"),
    ("duplicate import", "XU005"),
    ("not imported", "XU005"),
    ("is private", "XU003"),
    ("undefined", "XU001"),
    ("unknown type", "XU001"),
    ("unknown function", "XU001"),
    ("not found", "XU001"),
    ("duplicate", "XU002"),
    ("already defined", "XU002"),
    ("redeclared", "XU002"),
    ("use of moved", "XU020"),
    ("cannot move", "XU020"),
    ("moved out", "XU020"),
    ("moved", "XU020"),
    ("use after move", "XU020"),
    ("borrow", "XU021"),
    ("aliasing", "XU021"),
    ("frozen reference", "XU021"),
    ("while it is", "XU021"),
    ("while an element", "XU021"),
    ("immutable", "XU022"),
    ("mutable", "XU022"),
    ("cannot assign", "XU022"),
    ("read-only", "XU022"),
    ("shared reference", "XU022"),
    ("lifetime", "XU023"),
    ("dangling", "XU023"),
    ("escape", "XU023"),
    ("outlive", "XU023"),
    ("local data", "XU023"),
    ("obligation", "XU024"),
    ("drop", "XU024"),
    ("resource", "XU024"),
    ("throw", "XU031"),
    (">>>", "XU031"),
    ("error handler", "XU031"),
    ("outside loop", "XU032"),
    ("break", "XU032"),
    ("continue", "XU032"),
    ("missing return", "XU030"),
    ("exhaustive", "XU030"),
    ("unreachable", "XU030"),
    ("non-void", "XU030"),
    ("end with a return", "XU030"),
    ("unsafe", "XU050"),
    ("raw pointer", "XU050"),
    ("mmio", "XU050"),
    ("MMIO", "XU050"),
    ("freestanding", "XU050"),
    ("hosted targets", "XU050"),
    ("only available in", "XU050"),
    ("native function", "XU050"),
    ("extern", "XU051"),
    ("ffi", "XU051"),
    ("repr(C)", "XU051"),
    ("variadic", "XU051"),
    ("offsetof", "XU052"),
    ("sizeof", "XU052"),
    ("align", "XU052"),
    ("bitfield", "XU052"),
    ("layout", "XU052"),
    ("chan", "XU053"),
    ("irq", "XU053"),
    ("spawn", "XU053"),
    ("select", "XU053"),
    ("in xu", "XU053"),
    ("xu ", "XU053"),
    ("constant", "XU042"),
    ("const ", "XU042"),
    ("static ", "XU042"),
    ("out of range", "XU042"),
    ("has no field", "XU011"),
    ("unknown field", "XU011"),
    ("variant", "XU011"),
    ("struct init", "XU011"),
    ("union initializer", "XU011"),
    ("generic", "XU014"),
    ("interface", "XU014"),
    ("type param", "XU014"),
    ("constraint", "XU014"),
    ("argument", "XU012"),
    ("parameter", "XU012"),
    ("method", "XU012"),
    ("call", "XU012"),
    ("expects ", "XU012"),
    ("needs a ", "XU012"),
    ("only supports ", "XU012"),
    ("cast", "XU013"),
    ("operator", "XU013"),
    ("index", "XU013"),
    ("slice", "XU013"),
    ("out of bounds", "XU013"),
    ("expected", "XU010"),
    ("mismatch", "XU010"),
    ("cannot convert", "XU010"),
    (", found ", "XU010"),
    ("type", "XU010"),
]

WARN_RULES = [
    ("recursion", "XUW01"),
    ("division by zero", "XUW02"),
    ("unused", "XUW03"),
    ("shadow", "XUW03"),
]

CALL_RE = re.compile(
    r"\b(fail_node|fail_at|fail_expr|warn_node|warn_at)\s*\(([^;\n]+)\)"
)
STR_LIT_RE = re.compile(r'"((?:\\.|[^"\\])*)"')


def classify(kind: str, msg: str) -> str:
    if kind.startswith("warn"):
        for sub, code in WARN_RULES:
            if sub in msg:
                return code
        return "XUW99"
    for sub, code in ERR_RULES:
        if sub in msg:
            return code
    return "XU099"


def scan_diagnostics() -> dict[str, list[tuple[str, int, str]]]:
    by_code: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    for d in SCAN_DIRS:
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*.xu")):
            rel = str(p.relative_to(ROOT))
            for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                m = CALL_RE.search(line)
                if not m:
                    continue
                kind, args = m.group(1), m.group(2)
                lits = STR_LIT_RE.findall(args)
                if not lits:
                    continue
                msg = "".join(lits)
                code = classify(kind, msg)
                by_code[code].append((rel, lineno, msg))
    return by_code


def scan_test_coverage(by_code: dict[str, list[tuple[str, int, str]]]) -> dict[str, int]:
    cov: dict[str, int] = {code: 0 for code in CODE_DESCRIPTIONS}
    if not TESTS_DIR.is_dir():
        return cov
    test_texts: list[str] = []
    for p in sorted(TESTS_DIR.rglob("*")):
        if p.is_file() and p.suffix in (".xu", ".sh", ".py", ".txt", ".out", ".err"):
            try:
                test_texts.append(p.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    joined = "\n".join(test_texts)
    for code, sites in by_code.items():
        matched = 0
        seen_phrases = set()
        for _, _, msg in sites:
            phrase = msg.strip()
            if len(phrase) < 8 or phrase in seen_phrases:
                continue
            seen_phrases.add(phrase)
            if phrase in joined:
                matched += 1
        cov[code] = matched
    return cov


def main() -> int:
    by_code = scan_diagnostics()
    cov = scan_test_coverage(by_code)
    total_sites = sum(len(v) for v in by_code.values())
    active_codes = sum(1 for c in CODE_DESCRIPTIONS if by_code.get(c))

    lines = [
        "# Xu Compiler Diagnostic Error Matrix",
        "",
        "Auto-generated by `scripts/tools/generate_error_matrix.py` from `src/xu/typeenv/env.xu`, `src/xu/checker/`, `src/xu/borrow/`, and `src/xu/ffi/`.",
        "",
        f"- **Registered diagnostic codes**: {len(CODE_DESCRIPTIONS)} ({active_codes} active in frontend)",
        f"- **Total diagnostic call sites scanned**: {total_sites}",
        "- **Machine-readable output**: `xu check --diag-format=json <input.xu>`",
        "",
        "| Code | Category | Description | Sites | Test Matches | Sample Diagnostic |",
        "| :--- | :--- | :--- | ---: | ---: | :--- |",
    ]
    for code in sorted(CODE_DESCRIPTIONS.keys()):
        cat, desc = CODE_DESCRIPTIONS[code]
        sites = by_code.get(code, [])
        sample = sites[0][2].replace("|", "\\|") if sites else "—"
        if len(sample) > 64:
            sample = sample[:61] + "..."
        lines.append(
            f"| `{code}` | {cat} | {desc} | {len(sites)} | {cov.get(code, 0)} | `{sample}` |"
        )
    lines.append("")
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated {OUT_MD.relative_to(ROOT)} ({active_codes} active codes, {total_sites} sites)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
