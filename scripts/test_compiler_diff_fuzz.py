#!/usr/bin/env python3
"""Differential compiler fuzzer & front-end crash/ICE resistance suite.

Phase A: Generates deterministic random valid Xu programs exercising integers,
bitwise ops, safe division/shifts, nested if/else, while, for-range, structs
(value and $& mut-ref), slices, strings, errors (>>/>>>), closures, generics,
and f64 math. Compiles with XU_VERIFY_MIR=1 and verifies identical stdout
across host/Rosetta opt and --no-opt builds.

Phase B: Generates mutated, deeply nested, syntactically broken, and
borrow-conflicting .xu inputs and runs `xu check`, asserting zero compiler
panics, ICEs, OOB traps, or signal crashes.
"""
from __future__ import annotations

import argparse
import os
import platform
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

CRASH_MARKERS = (
    "index out of bounds",
    "backtrace:",
    "rt_panic",
    "internal compiler error",
    "segmentation fault",
    "sigsegv",
    "fatal error",
    "assertion failed",
    "panic:",
)


def default_xu_path() -> Path:
    exe = "xu.exe" if platform.system().lower().startswith("win") else "xu"
    return REPO_ROOT / "bin" / exe


def compiler_env(*, verify_mir: bool = False) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("XU")}
    env.update(XU_ROOT=str(REPO_ROOT), XU_STDLIB_ROOT=str(REPO_ROOT / "src"), XUPATH="")
    if verify_mir:
        env["XU_VERIFY_MIR"] = "1"
    return env


def native_target() -> str:
    system = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}.get(platform.system(), "")
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(
        platform.machine().lower(), ""
    )
    return f"{system}-{arch}"


def has_rosetta() -> bool:
    if platform.system() != "Darwin":
        return False
    res = subprocess.run(["/usr/bin/arch", "-x86_64", "/usr/bin/true"], capture_output=True)
    return res.returncode == 0


def gen_int_expr(rng: random.Random, vars_pool: list[str], depth: int = 0) -> str:
    if depth >= 3 or (depth >= 1 and rng.random() < 0.45):
        if vars_pool and rng.random() < 0.65:
            return rng.choice(vars_pool)
        return str(rng.randint(-50, 50))
    op = rng.choice(["+", "-", "*", "&", "|", "^", "shl", "shr", "sdiv", "smod"])
    lhs = gen_int_expr(rng, vars_pool, depth + 1)
    rhs = gen_int_expr(rng, vars_pool, depth + 1)
    if op == "shl":
        return f"((({lhs}) & 65535) << (({rhs}) & 7))"
    if op == "shr":
        return f"((({lhs}) & 65535) >> (({rhs}) & 7))"
    if op == "sdiv":
        return f"safe_div({lhs}, {rhs})"
    if op == "smod":
        return f"safe_mod({lhs}, {rhs})"
    if op == "*":
        return f"((({lhs}) % 251) * (({rhs}) % 251))"
    return f"(({lhs}) {op} ({rhs}))"


def gen_valid_program(rng: random.Random, idx: int) -> str:
    c_a = rng.randint(1, 20)
    c_b = rng.randint(-15, 25)
    c_c = rng.randint(2, 9)
    loop_n = rng.randint(3, 10)
    while_lim = rng.randint(3, 12)
    err_thresh = rng.randint(-5, 10)
    fp_a = rng.randint(2, 12)
    fp_b = rng.randint(1, 9)
    const_tag = rng.randint(10, 99)

    vars_pool = ["a", "b", "acc", "st.v"]
    expr1 = gen_int_expr(rng, vars_pool)
    expr2 = gen_int_expr(rng, vars_pool)
    expr3 = gen_int_expr(rng, ["i", "acc", "a"])

    str_seed = rng.choice(["xu", "ab", "k9", "zz"])
    use_break = rng.random() < 0.7
    use_cont = rng.random() < 0.7

    break_stmt = f"if i == {loop_n - 2} {{ <- }}" if use_break else ""
    cont_stmt = "if (i & 1) == 0 { -> }" if use_cont else ""

    # Randomized feature subset mix while staying 100% deterministic & leak/overflow-safe.
    return f"""@main
#errors
#math

const FUZZ_CONST_{idx} = {const_tag}

struct AccState {{
    v int
    tag string
}}

struct Box#T {{
    item T
}}

fn (s $&AccState) add(delta int) {{
    s.v = (s.v + delta) % 1000000
}}

fn (b &Box#T) get() T {{
    << b.item
}}

fn id_val#T(x T) T {{
    << x
}}

fn safe_div(x int, y int) int {{
    if y == 0 {{ << x }}
    if x < -1000000000 && y == -1 {{ << x }}
    << x / y
}}

fn safe_mod(x int, y int) int {{
    if y == 0 {{ << 0 }}
    if x < -1000000000 && y == -1 {{ << 0 }}
    << x % y
}}

fn check_err(n int) int {{
    if n < {err_thresh} {{
        >> errors.new("below threshold")
    }}
    << n * 3 + FUZZ_CONST_{idx}
}}

fn run_err(n int) int {{
    << check_err(n) >>> (err) {{
        _ := err.msg()
        << -77
    }}
}}

fn str_len_sum(s &string, extra int) int {{
    << s.len + extra
}}

fn fp_calc(p int, q int) int {{
    $fx := f64(p) * 1.25 + f64(q) * 0.5
    if fx > 4.0 {{
        fx = fx - 1.5
    }} else {{
        fx = fx + 2.25
    }}
    r_fl := int(math.floor(fx))
    r_cl := int(math.ceil(fx))
    r_tr := int(math.trunc(0.0 - fx))
    r_rn := int(math.round_to_even(fx))
    << int(fx * 100.0) + r_fl * 3 + r_cl * 5 + r_tr * 7 + r_rn * 11
}}

fn mutate_slice(xs $&[]int, delta int) {{
    if xs.len > 0 {{
        xs[0] = (xs[0] + delta) % 997
    }}
}}

fn fixed_arr_sum(seed int) int {{
    $arr := [4]int{{seed, seed + 2, seed - 1, seed * 2}}
    for i in 0:4 {{
        arr[i] = (arr[i] ^ (i + 1)) % 101
    }}
    << arr[0] + arr[1] + arr[2] + arr[3]
}}

fn main() int {{
    $a := {c_a}
    $b := {c_b}
    $acc := {c_c}
    $st := AccState{{v: a + b, tag: "{str_seed}"}}

    if ({expr1}) > ({expr2}) {{
        if a > 5 {{
            acc += 7
        }} else {{
            acc -= 3
        }}
    }} else {{
        if b < 0 {{
            acc = (acc ^ 15) + 4
        }} else {{
            acc = (acc | 3) - 1
        }}
    }}

    $w := 0
    while w < {while_lim} {{
        st.add(w * 2 - 1)
        w += 1
    }}

    $nums := [1, 2, 3]
    for i in 0:{loop_n} {{
        {cont_stmt}
        {break_stmt}
        v := ({expr3}) % 97
        nums.push(v)
        acc = (acc + v) % 100000
    }}

    mutate_slice($&nums, a - b)
    $slice_sum := 0
    for i in 0:nums.len {{
        slice_sum += nums[i]
    }}
    arr_res := fixed_arr_sum(acc % 31)

    $msg := st.tag + "-ok"
    if nums.len > 4 {{
        msg = msg + "-big"
    }}
    slen := str_len_sum(&msg, msg.len)

    e_val := run_err(a - b)

    cap_val := a + st.v
    clo := fn(k int) int {{
        << (k * 5 + cap_val) % 9973
    }}

    bx := Box#int{{item: clo(b)}}
    gen_res := id_val(bx.get())
    fp_res := fp_calc({fp_a}, {fp_b})

    println(acc)
    println(st.v)
    println(slice_sum)
    println(slen)
    println(e_val)
    println(gen_res)
    println(fp_res)
    println(arr_res)
    println(msg)
    << 0
}}
"""


def gen_crash_input(rng: random.Random, idx: int) -> str:
    kind = idx % 8
    if kind == 0:
        # Deeply nested parentheses and blocks.
        depth = rng.randint(40, 120)
        return "@main\nfn main() int {\n    x := " + ("(" * depth) + "1" + (")" * depth) + "\n    << x\n}\n"
    if kind == 1:
        # Borrow / move conflict mutations.
        return rng.choice([
            "@main\nfn main() {\n    $x := 1\n    r1 := $&x\n    r2 := $&x\n    *r1 = *r2 + 1\n}\n",
            "@main\nfn bad() &int {\n    x := 5\n    << &x\n}\nfn main() { println(*bad()) }\n",
            "@main\nfn main() {\n    $xs := [1, 2]\n    for v in xs { xs.push(v) }\n}\n",
            "@main\nstruct S { v int }\nfn (s $&S) drop() {}\nfn eat(s S) {}\nfn main() {\n    s := S{v: 1}\n    r := &s\n    eat(s)\n    println(r.v)\n}\n",
        ])
    if kind == 2:
        # Broken generics / interfaces / recursive types.
        return rng.choice([
            "@main\nstruct Bad { next Bad }\nfn main() {}\n",
            "@main\nfn f#T(x T) U { << x }\nfn main() { _ := f(1) }\n",
            "@main\nstruct@ I { fn m(UnknownType) int }\nfn main() {}\n",
            "@main\nfn main() { let x: [] = [] }\n",
        ])
    if kind == 3:
        # Broken error-handling syntax.
        return rng.choice([
            "@main\nfn main() {\n    >> errors.new(\"no pragma\")\n}\n",
            "@main\n#errors\nfn f() int { >> \"not an error\" }\nfn main() { _ := f() >>> }\n",
            "@main\n#errors\nfn main() { _ := 1 >>> (e) { << \"bad\" } }\n",
        ])
    if kind == 4:
        # Random byte/token mutation of a valid program.
        base = list(gen_valid_program(rng, idx))
        for _ in range(rng.randint(3, 18)):
            pos = rng.randrange(len(base))
            base[pos] = rng.choice(["$", "&", "#", ">", "<", "{", "}", "(", ")", ":", "\x00", "?", "~", ";"])
        return "".join(base)
    if kind == 5:
        # Truncated valid program.
        base = gen_valid_program(rng, idx)
        cut = rng.randint(1, max(2, len(base) // 2))
        return base[:cut]
    if kind == 6:
        # Deeply nested if/else/match chain.
        depth = rng.randint(25, 65)
        lines = ["@main", "fn main() int {", "    $x := 1"]
        for d in range(depth):
            lines.append("    " + ("  " * (d % 6)) + f"if x > {d} {{ x += 1 }} else {{")
        lines.append("    x -= 1")
        for _ in range(depth):
            lines.append("    }")
        lines.append("    << x\n}")
        return "\n".join(lines)
    # Random token soup.
    toks = [
        "@main", "fn", "struct", "enum", "match", "if", "else", "while", "for", "in",
        "chan", "select", "unsafe", "extern", "const", "let", "$", "&", "$&", "<<",
        ">>", ">>>", "<-", "->", "int", "string", "bool", "{", "}", "(", ")", "[", "]",
        ":=", "=", "+", "-", "*", "/", "0", "1", "\"abc\"", "\n", " ",
    ]
    return " ".join(rng.choice(toks) for _ in range(rng.randint(15, 70)))


def build_and_run(
    compiler: Path,
    work: Path,
    src: Path,
    tag: str,
    target: str,
    no_opt: bool,
    run_prefix: list[str] | None,
) -> str | None:
    suffix = ".exe" if target.startswith("windows-") else ""
    out_bin = work / f"{tag}_{target}_{'noopt' if no_opt else 'opt'}{suffix}"
    cmd = [str(compiler), "build", "--target", target, "-o", str(out_bin)]
    if no_opt:
        cmd.append("--no-opt")
    cmd.append(str(src))

    comp = subprocess.run(
        cmd,
        cwd=work,
        env=compiler_env(verify_mir=True),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if comp.returncode != 0:
        raise AssertionError(
            f"[{tag} {target} {'no-opt' if no_opt else 'opt'}] build failed (rc={comp.returncode}):\n"
            f"stdout:\n{comp.stdout}\nstderr:\n{comp.stderr}"
        )

    if run_prefix is None:
        return None

    run = subprocess.run(
        [*run_prefix, str(out_bin)],
        cwd=work,
        env=compiler_env(verify_mir=False),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if run.returncode != 0:
        raise AssertionError(
            f"[{tag} {target} {'no-opt' if no_opt else 'opt'}] runtime failed (rc={run.returncode}):\n"
            f"stdout:\n{run.stdout}\nstderr:\n{run.stderr}"
        )
    return run.stdout


def run_phase_a(compiler: Path, work: Path, rng: random.Random, count: int) -> None:
    host = native_target()
    rosetta_ok = host == "macos-arm64" and has_rosetta()

    for idx in range(count):
        code = gen_valid_program(rng, idx)
        src = work / f"fuzz_{idx:03d}.xu"
        src.write_text(code, encoding="utf-8", newline="\n")
        tag = f"fuzz_{idx:03d}"

        outputs: list[tuple[str, str]] = []

        if host == "macos-arm64" and rosetta_ok:
            configs = [
                ("macos-arm64", False, []),
                ("macos-arm64", True, []),
                ("macos-x64", False, ["/usr/bin/arch", "-x86_64"]),
                ("macos-x64", True, ["/usr/bin/arch", "-x86_64"]),
            ]
        elif host == "macos-arm64":
            configs = [
                ("macos-arm64", False, []),
                ("macos-arm64", True, []),
                ("macos-x64", False, None),
                ("macos-x64", True, None),
            ]
        elif host == "macos-x64":
            configs = [
                ("macos-x64", False, []),
                ("macos-x64", True, []),
                ("macos-arm64", False, None),
                ("macos-arm64", True, None),
            ]
        else:
            cross_arch = "arm64" if host.endswith("-x64") else "x64"
            host_os = host.split("-")[0]
            configs = [
                (host, False, []),
                (host, True, []),
                (f"{host_os}-{cross_arch}", False, None),
                (f"{host_os}-{cross_arch}", True, None),
            ]

        for target, no_opt, prefix in configs:
            out = build_and_run(compiler, work, src, tag, target, no_opt, prefix)
            if out is not None:
                outputs.append((f"{target}/{'no-opt' if no_opt else 'opt'}", out))

        baseline_label, baseline_out = outputs[0]
        for label, out in outputs[1:]:
            if out != baseline_out:
                raise AssertionError(
                    f"[{tag}] stdout mismatch between {baseline_label} and {label}:\n"
                    f"--- {baseline_label} ---\n{baseline_out!r}\n"
                    f"--- {label} ---\n{out!r}\n"
                    f"--- source ---\n{code}"
                )

    print(f"PASS Phase A: {count} differential fuzz programs verified (XU_VERIFY_MIR=1)", flush=True)


def run_phase_b(compiler: Path, work: Path, rng: random.Random, crash_count: int) -> None:
    for idx in range(crash_count):
        code = gen_crash_input(rng, idx)
        src = work / f"crash_{idx:03d}.xu"
        src.write_text(code, encoding="utf-8", newline="\n")

        res = subprocess.run(
            [str(compiler), "check", str(src)],
            cwd=work,
            env=compiler_env(verify_mir=False),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode < 0 or res.returncode >= 128:
            raise AssertionError(
                f"[crash_{idx:03d}] compiler crashed with signal rc={res.returncode}:\n"
                f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}\nsource:\n{code}"
            )
        combined = (res.stdout + "\n" + res.stderr).lower()
        for marker in CRASH_MARKERS:
            if marker in combined:
                raise AssertionError(
                    f"[crash_{idx:03d}] compiler emitted crash marker {marker!r}:\n"
                    f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}\nsource:\n{code}"
                )

    print(f"PASS Phase B: {crash_count} malformed/adversarial inputs checked without compiler crash/ICE", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=default_xu_path(), help="Path to xu compiler")
    parser.add_argument("--seed", type=int, default=20261128, help="PRNG seed")
    parser.add_argument("--count", type=int, default=60, help="Number of Phase A differential fuzz programs")
    parser.add_argument("--crash-count", type=int, default=80, help="Number of Phase B negative/crash-test inputs")
    args = parser.parse_args()

    compiler = args.compiler.resolve()
    if not compiler.is_file():
        print(f"ERROR: xu compiler not found: {compiler}", file=sys.stderr)
        return 2

    rng = random.Random(args.seed)
    tmpdir = Path(tempfile.mkdtemp(prefix="xu_diff_fuzz_"))
    try:
        run_phase_a(compiler, tmpdir, rng, args.count)
        run_phase_b(compiler, tmpdir, rng, args.crash_count)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("ALL COMPILER DIFF FUZZ CHECKS PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
