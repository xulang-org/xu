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


def run_review_regression_cli_checks(xu: Path, tmpdir: Path, name_filter: str) -> list[tuple[str, Optional[str]]]:
    """Regression checks for SMT trap, JSON parse diags, introspect --jsonl, Wasm, and scoped LSP rename."""
    import json as _json
    import shutil as _shutil

    rdir = tmpdir / "review_cli"
    rdir.mkdir(parents=True, exist_ok=True)
    env = make_env(xu)
    results: list[tuple[str, Optional[str]]] = []

    def check_case(name: str, fn) -> None:
        if name_filter and name_filter not in name:
            return
        results.append((name, fn()))

    def check_json_diag_parse_error() -> Optional[str]:
        bad = rdir / "parse_err.xu"
        bad.write_text("@main\nfn main() {\n    x :=\n}\n", encoding="utf-8")
        p = subprocess.run([str(xu), "check", "--diag-format=json", str(bad)], capture_output=True, text=True, env=env, timeout=60)
        if p.returncode == 0:
            return f"expected rc != 0, got 0 out={p.stdout!r}"
        try:
            obj = _json.loads(p.stdout)
        except Exception as exc:
            return f"invalid JSON on stdout: {exc}; stdout={p.stdout!r} stderr={p.stderr!r}"
        if obj.get("ok") is not False or not obj.get("diagnostics"):
            return f"unexpected diag json: {obj!r}"
        return None

    def check_introspect_jsonl_survives_parse_error() -> Optional[str]:
        ok_p = rdir / "intr_ok.xu"
        bad_p = rdir / "intr_bad.xu"
        ok_p.write_text("@main\nfn main() int {\n    << 0\n}\n", encoding="utf-8")
        bad_p.write_text("@main\nfn main() {\n    x :=\n}\n", encoding="utf-8")
        reqs = "\n".join([
            _json.dumps({"cmd": "check", "file": str(ok_p)}),
            _json.dumps({"cmd": "check", "file": str(bad_p)}),
            _json.dumps({"cmd": "check", "file": str(ok_p)}),
            _json.dumps({"cmd": "quit"}),
        ]) + "\n"
        p = subprocess.run([str(xu), "introspect", "--jsonl"], input=reqs, capture_output=True, text=True, env=env, timeout=60)
        lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
        if p.returncode != 0 or len(lines) != 4:
            return f"rc={p.returncode} lines={len(lines)} out={p.stdout!r} err={p.stderr!r}"
        try:
            objs = [_json.loads(ln) for ln in lines]
        except Exception as exc:
            return f"invalid JSONL response: {exc}; out={p.stdout!r}"
        if not objs[0].get("ok") or objs[1].get("ok") is not False or not objs[2].get("ok") or not objs[3].get("ok"):
            return f"unexpected JSONL sequence: {objs!r}"
        return None

    def check_smt_trap_detection() -> Optional[str]:
        smt_script = Path(__file__).resolve().parent / "tools" / "mir_smt_verify.py"
        if not smt_script.is_file() or not _shutil.which("z3"):
            return None
        p = subprocess.run([sys.executable, str(smt_script), "--self-test"], capture_output=True, text=True, timeout=60)
        if p.returncode != 0 or "trap=sat" not in p.stdout:
            return f"rc={p.returncode} out={p.stdout!r} err={p.stderr!r}"
        return None

    def check_wasm_freestanding_and_f32() -> Optional[str]:
        if not _shutil.which("node"):
            return None
        fs_src = rdir / "fs_zero.xu"
        fs_wasm = rdir / "fs_zero.wasm"
        fs_src.write_text("@main\nfn main() int {\n    << 0\n}\n", encoding="utf-8")
        p1 = subprocess.run([str(xu), "build", "--target", "wasm32", "-o", str(fs_wasm), str(fs_src)], capture_output=True, text=True, env=env, timeout=60)
        if p1.returncode != 0:
            return f"wasm32 build failed: {p1.stdout}\n{p1.stderr}"
        js_fs = "const fs=require('node:fs'),a=require('node:assert/strict');const m=new WebAssembly.Module(fs.readFileSync(process.argv[1]));a.equal(WebAssembly.Module.imports(m).length,0);const inst=new WebAssembly.Instance(m,{});inst.exports._start();"
        r1 = subprocess.run(["node", "-e", js_fs, str(fs_wasm)], capture_output=True, text=True, timeout=30)
        if r1.returncode != 0:
            return f"wasm32 instantiate failed: {r1.stdout}\n{r1.stderr}"

        f32_src = rdir / "wasi_f32.xu"
        f32_src.write_text("@main\npub fn single(a int) int { << int(f32(a) + f32(a)) }\npub fn dbl(a int) int { << int(f64(a) + f64(a)) }\nfn main() int { << 0 }\n", encoding="utf-8")
        js_wasi = "const fs=require('node:fs'),a=require('node:assert/strict'),{WASI}=require('node:wasi');const wasi=new WASI({version:'preview1'});const m=new WebAssembly.Module(fs.readFileSync(process.argv[1]));const inst=new WebAssembly.Instance(m,wasi.getImportObject());a.equal(inst.exports.single(3),6);a.equal(inst.exports.dbl(3),6);"
        for mode in ("", "--no-opt"):
            f32_wasm = rdir / f"wasi_f32_{mode.lstrip('-') or 'def'}.wasm"
            cmd = [str(xu), "build", "--target", "wasm32-wasi", "--wasm-export", "single", "--wasm-export", "dbl", "-o", str(f32_wasm)] + ([mode] if mode else []) + [str(f32_src)]
            pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
            if pb.returncode != 0:
                return f"wasi build {mode} failed: {pb.stdout}\n{pb.stderr}"
            rw = subprocess.run(["node", "--no-warnings", "-e", js_wasi, str(f32_wasm)], capture_output=True, text=True, timeout=30)
            if rw.returncode != 0:
                return f"wasi f32 {mode} node failed: {rw.stdout}\n{rw.stderr}"
        nop_src = rdir / "wasi_cfg_nop.xu"
        nop_src.write_text(
            "@main\npub fn classify(k int) int {\n"
            "    if k == 16 || k == 17 { << 1 }\n"
            "    else if k == 18 || k == 19 { << 2 }\n"
            "    else if k == 20 || k == 21 { << 3 }\n"
            "    << 0\n"
            "}\nfn main() int { << 0 }\n",
            encoding="utf-8",
        )
        js_nop = (
            "const fs=require('node:fs'),a=require('node:assert/strict'),{WASI}=require('node:wasi');"
            "const wasi=new WASI({version:'preview1'});"
            "const m=new WebAssembly.Module(fs.readFileSync(process.argv[1]));"
            "const inst=new WebAssembly.Instance(m,wasi.getImportObject());"
            "const c=inst.exports.classify;"
            "for(const[k,e]of[[15,0],[16,1],[17,1],[18,2],[19,2],[20,3],[21,3],[22,0]])a.equal(c(k),e);"
        )
        for mode in ("", "--no-opt"):
            nop_wasm = rdir / f"wasi_cfg_nop_{mode.lstrip('-') or 'def'}.wasm"
            cmd = [str(xu), "build", "--target", "wasm32-wasi", "--wasm-export", "classify", "-o", str(nop_wasm)] + ([mode] if mode else []) + [str(nop_src)]
            pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
            if pb.returncode != 0:
                return f"wasi cfg_nop build {mode} failed: {pb.stdout}\n{pb.stderr}"
            rw = subprocess.run(["node", "--no-warnings", "-e", js_nop, str(nop_wasm)], capture_output=True, text=True, timeout=30)
            if rw.returncode != 0:
                return f"wasi cfg_nop {mode} node failed: {rw.stdout}\n{rw.stderr}"
        return None

    def check_lsp_scoped_rename() -> Optional[str]:
        lsp_bin = xu.parent / ("xu-lsp.exe" if xu.name.endswith(".exe") else "xu-lsp")
        if not lsp_bin.is_file():
            return None
        src_path = rdir / "lsp_scope.xu"
        code = '@main\nfn first(count int) int {\n    << count + 1\n}\nfn second(count int) int {\n    label := "count"\n    _ := label\n    << count + 2\n}\nfn main() int {\n    << first(1) + second(2)\n}\n'
        src_path.write_text(code, encoding="utf-8")
        uri = src_path.as_uri()
        def msg(obj) -> bytes:
            b = _json.dumps(obj).encode("utf-8")
            return f"Content-Length: {len(b)}\r\n\r\n".encode("utf-8") + b
        wire = b"".join([
            msg({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"capabilities": {}}}),
            msg({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {"uri": uri, "languageId": "xu", "version": 1, "text": code}}}),
            msg({"jsonrpc": "2.0", "id": 2, "method": "textDocument/rename", "params": {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 9}, "newName": "n_items"}}),
            msg({"jsonrpc": "2.0", "id": 3, "method": "shutdown", "params": {}}),
            msg({"jsonrpc": "2.0", "method": "exit"}),
        ])
        p = subprocess.run([str(xu), "lsp"], input=wire, capture_output=True, env=env, timeout=60)
        buf = p.stdout
        replies = []
        idx = 0
        while True:
            hdr_end = buf.find(b"\r\n\r\n", idx)
            if hdr_end < 0:
                break
            hdr = buf[idx:hdr_end].decode("utf-8", "replace")
            cl = 0
            for hl in hdr.splitlines():
                if hl.lower().startswith("content-length:"):
                    cl = int(hl.split(":", 1)[1].strip())
            body_start = hdr_end + 4
            replies.append(_json.loads(buf[body_start:body_start + cl].decode("utf-8")))
            idx = body_start + cl
        ren = [r for r in replies if r.get("id") == 2]
        if not ren:
            return f"missing rename reply; replies={replies!r}"
        edits = ren[0].get("result", {}).get("changes", {}).get(uri, [])
        if len(edits) != 2 or any(e["range"]["start"]["line"] not in (1, 2) for e in edits):
            return f"expected 2 scoped edits on lines 1-2, got {edits!r}"
        return None

    def check_codegen_loop_canary() -> Optional[str]:
        import re as _re
        cases = [
            (
                "nested_loop",
                "@main\nfn main() int {\n    $s := 0\n    $i := 0\n    while i < 400 {\n        $j := 0\n        while j < 400 {\n            s += (i * j) & 1023\n            j += 1\n        }\n        i += 1\n    }\n    println(s)\n    << 0\n}\n",
                f"{sum((i * j) & 1023 for i in range(400) for j in range(400))}\n",
                "vec2d",
            ),
            (
                "fn_val_sum",
                "@main\nfn bump(x int) int {\n    << x + 1\n}\nfn main() int {\n    f := bump\n    $s := 0\n    $i := 0\n    while i < 100000 {\n        s += f(i & 7)\n        i += 1\n    }\n    println(s)\n    << 0\n}\n",
                "450000\n",
                "vec2d",
            ),
            (
                "match_sum",
                "@main\nfn main() int {\n    $s := 0\n    $i := 0\n    while i < 300000 {\n        k := i & 7\n        match k {\n            0 { s += 1 }\n            1 { s += 3 }\n            2 { s += 5 }\n            3 { s += 7 }\n            4 { s += 11 }\n            5 { s += 13 }\n            6 { s += 17 }\n            else { s += 19 }\n        }\n        i += 1\n    }\n    println(s)\n    println(i)\n    << 0\n}\n",
                "2850000\n300000\n",
                "unroll4_ldr",
            ),
        ]
        is_macos_arm64 = sys.platform == "darwin" and platform.machine() == "arm64"
        for name, code, expect, asm_kind in cases:
            src_path = rdir / f"canary_{name}.xu"
            src_path.write_text(code, encoding="utf-8")
            for mode in ("", "--no-opt"):
                out_bin = rdir / f"canary_{name}_{mode.lstrip('-') or 'def'}"
                cmd = [str(xu), "build", str(src_path), "-o", str(out_bin)] + ([mode] if mode else [])
                pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
                if pb.returncode != 0:
                    return f"{name} ({mode or 'default'}) build failed: {pb.stdout}\n{pb.stderr}"
                pr = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
                if pr.returncode != 0:
                    return f"{name} ({mode or 'default'}) run failed: rc={pr.returncode} {pr.stderr}"
                if pr.stdout.replace("\r\n", "\n") != expect:
                    return f"{name} ({mode or 'default'}) stdout mismatch: got={pr.stdout!r}, want={expect!r}"
                if mode == "" and is_macos_arm64:
                    dis = subprocess.run(["otool", "-tv", str(out_bin)], capture_output=True, text=True, timeout=30)
                    if dis.returncode != 0:
                        return f"{name} otool failed: {dis.stderr}"
                    if asm_kind == "vec2d":
                        n2d = dis.stdout.count(".2d")
                        if n2d < 4:
                            return f"{name} lost NEON .2d vectorization: count={n2d}"
                    elif asm_kind == "unroll4_ldr":
                        nldr = len(_re.findall(r"ldr\s+x\d+,\s*\[x\d+,\s*x\d+,\s*lsl #3\]", dis.stdout))
                        if nldr < 4:
                            return f"{name} lost 4x unrolled table lookup: ldr_lsl3={nldr}"
        return None

    def check_x64_div_bypass() -> Optional[str]:
        min_i64 = -(1 << 63)
        pairs = [
            (4294967295, 7),
            (4294967295, 4294967295),
            (2147483648, 7),
            (2147483648, 2147483648),
            (4294967296, 3),
            (7, 4294967296),
            (4611686018427400249, 4294967303),
            (-100, 7),
            (100, -7),
            (-100, -7),
            (min_i64, 2),
            (min_i64, 3),
        ]
        guard_only_pairs = [
            (min_i64, -1),
            (12345, 0),
            (0, 0),
        ]
        def c_div(a: int, b: int) -> int:
            if b == 0:
                return 0
            if a == min_i64 and b == -1:
                return min_i64
            q = abs(a) // abs(b)
            return -q if (a < 0) ^ (b < 0) else q
        def c_mod(a: int, b: int) -> int:
            if b == 0:
                return a
            if a == min_i64 and b == -1:
                return 0
            return a - c_div(a, b) * b
        def xu_int_lit(v: int) -> str:
            return "-9223372036854775807 - 1" if v == min_i64 else str(v)

        xs_lit = ", ".join(xu_int_lit(a) for a, _ in pairs)
        ys_lit = ", ".join(xu_int_lit(b) for _, b in pairs)
        gxs_lit = ", ".join(xu_int_lit(a) for a, _ in guard_only_pairs)
        gys_lit = ", ".join(xu_int_lit(b) for _, b in guard_only_pairs)
        code = (
            "@main\n"
            "fn div_u(a int, b int) int {\n"
            "    << a / b\n"
            "}\n"
            "fn mod_u(a int, b int) int {\n"
            "    << a % b\n"
            "}\n"
            "fn div_g(a int, b int) int {\n"
            "    minv := -9223372036854775807 - 1\n"
            "    if b != 0 && !(a == minv && b == -1) {\n"
            "        << a / b\n"
            "    }\n"
            "    << 0\n"
            "}\n"
            "fn mod_g(a int, b int) int {\n"
            "    minv := -9223372036854775807 - 1\n"
            "    if b != 0 && !(a == minv && b == -1) {\n"
            "        << a % b\n"
            "    }\n"
            "    << a\n"
            "}\n"
            "fn highreg_guarded(n int) int {\n"
            "    $a := 4294967295\n"
            "    $b := 2147483648\n"
            "    $c := 1000000007\n"
            "    $d := 97\n"
            "    $e := 193\n"
            "    $f := 389\n"
            "    $g := 769\n"
            "    $h := 1543\n"
            "    $acc := 0\n"
            "    $i := 0\n"
            "    while i < n {\n"
            "        den := 3 + (i & 31)\n"
            "        acc += a / den + b % den + c / (d + 1) + e % (f + 1) + g / (h + 1)\n"
            "        a = a - 17\n"
            "        b = b + 29\n"
            "        i += 1\n"
            "    }\n"
            "    << acc\n"
            "}\n"
            "fn main() int {\n"
            f"    xs := [{xs_lit}]\n"
            f"    ys := [{ys_lit}]\n"
            "    $i := 0\n"
            "    while i < xs.len {\n"
            "        a := xs[i]\n"
            "        b := ys[i]\n"
            "        println(div_u(a, b))\n"
            "        println(mod_u(a, b))\n"
            "        println(div_g(a, b))\n"
            "        println(mod_g(a, b))\n"
            "        i += 1\n"
            "    }\n"
            f"    gxs := [{gxs_lit}]\n"
            f"    gys := [{gys_lit}]\n"
            "    $j := 0\n"
            "    while j < gxs.len {\n"
            "        ga := gxs[j]\n"
            "        gb := gys[j]\n"
            "        println(div_g(ga, gb))\n"
            "        println(mod_g(ga, gb))\n"
            "        j += 1\n"
            "    }\n"
            "    println(highreg_guarded(64))\n"
            "    << 0\n"
            "}\n"
        )
        expect_lines = []
        for a, b in pairs:
            du = c_div(a, b)
            mu = c_mod(a, b)
            expect_lines.extend([str(du), str(mu), str(du), str(mu)])
        for a, _ in guard_only_pairs:
            expect_lines.extend(["0", str(a)])
        a, b, c, d, e, f, g, h, acc = 4294967295, 2147483648, 1000000007, 97, 193, 389, 769, 1543, 0
        for i in range(64):
            den = 3 + (i & 31)
            acc += c_div(a, den) + c_mod(b, den) + c_div(c, d + 1) + c_mod(e, f + 1) + c_div(g, h + 1)
            a -= 17
            b += 29
        expect_lines.append(str(acc))
        expect = "\n".join(expect_lines) + "\n"

        src_path = rdir / "x64_div_bypass.xu"
        src_path.write_text(code, encoding="utf-8")
        native_out = ""
        for mode in ("", "--no-opt"):
            out_bin = rdir / f"x64_div_bypass_{mode.lstrip('-') or 'def'}"
            cmd = [str(xu), "build", str(src_path), "-o", str(out_bin)] + ([mode] if mode else [])
            pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
            if pb.returncode != 0:
                return f"native build ({mode or 'default'}) failed: {pb.stdout}\n{pb.stderr}"
            pr = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
            if pr.returncode != 0:
                return f"native run ({mode or 'default'}) failed: rc={pr.returncode} {pr.stderr}"
            got = pr.stdout.replace("\r\n", "\n")
            if got != expect:
                return f"native stdout mismatch ({mode or 'default'}):\ngot={got!r}\nwant={expect!r}"
            if mode == "":
                native_out = got

        can_rosetta = False
        if sys.platform == "darwin" and platform.machine() == "arm64":
            probe = subprocess.run(["arch", "-x86_64", "/usr/bin/true"], capture_output=True)
            can_rosetta = probe.returncode == 0
        if can_rosetta:
            for mode in ("", "--no-opt"):
                x64_bin = rdir / f"x64_div_bypass_x64_{mode.lstrip('-') or 'def'}"
                cmd = [str(xu), "build", "--target", "macos-x64", str(src_path), "-o", str(x64_bin)] + ([mode] if mode else [])
                pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
                if pb.returncode != 0:
                    return f"macos-x64 build ({mode or 'default'}) failed: {pb.stdout}\n{pb.stderr}"
                pr = subprocess.run(["arch", "-x86_64", str(x64_bin)], capture_output=True, text=True, timeout=30)
                if pr.returncode != 0:
                    return f"macos-x64 run ({mode or 'default'}) failed: rc={pr.returncode} {pr.stderr}"
                got = pr.stdout.replace("\r\n", "\n")
                if got != native_out:
                    return f"macos-x64 stdout mismatch ({mode or 'default'}) vs native:\ngot={got!r}\nwant={native_out!r}"
                if mode == "":
                    dis = subprocess.run(["otool", "-tv", str(x64_bin)], capture_output=True, text=True, timeout=30)
                    if dis.returncode != 0:
                        return f"x64_div_bypass otool failed: {dis.stderr}"
                    if "divl" not in dis.stdout:
                        return "macos-x64 x64_div_bypass missing 32-bit divl fast path"

        trap_probes = [
            ("trap_ovf", "-9223372036854775807 - 1", "-1", "division overflow"),
            ("trap_zero", "12345", "0", "division by zero"),
        ]
        for tname, ta, tb, expected_err in trap_probes:
            tsrc = rdir / f"x64_div_{tname}.xu"
            tsrc.write_text(
                "@main\n"
                "fn div_u(a int, b int) int {\n"
                "    << a / b\n"
                "}\n"
                "fn main() int {\n"
                f"    xs := [{ta}]\n"
                f"    ys := [{tb}]\n"
                "    println(div_u(xs[0], ys[0]))\n"
                "    << 0\n"
                "}\n",
                encoding="utf-8",
            )
            for mode in ("", "--no-opt"):
                tbin = rdir / f"x64_div_{tname}_{mode.lstrip('-') or 'def'}"
                cmd = [str(xu), "build", str(tsrc), "-o", str(tbin)] + ([mode] if mode else [])
                pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
                if pb.returncode != 0:
                    return f"{tname} build ({mode or 'default'}) failed: {pb.stdout}\n{pb.stderr}"
                pr = subprocess.run([str(tbin)], capture_output=True, text=True, timeout=30)
                if pr.returncode != 1 or expected_err not in pr.stderr:
                    return f"{tname} native ({mode or 'default'}) expected rc=1 + {expected_err!r}, got rc={pr.returncode} err={pr.stderr!r}"
                if can_rosetta:
                    tx64 = rdir / f"x64_div_{tname}_x64_{mode.lstrip('-') or 'def'}"
                    cmd = [str(xu), "build", "--target", "macos-x64", str(tsrc), "-o", str(tx64)] + ([mode] if mode else [])
                    pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
                    if pb.returncode != 0:
                        return f"{tname} macos-x64 build ({mode or 'default'}) failed: {pb.stdout}\n{pb.stderr}"
                    pr = subprocess.run(["arch", "-x86_64", str(tx64)], capture_output=True, text=True, timeout=30)
                    if pr.returncode != 1 or expected_err not in pr.stderr:
                        return f"{tname} macos-x64 ({mode or 'default'}) expected rc=1 + {expected_err!r}, got rc={pr.returncode} err={pr.stderr!r}"
        return None

    def check_midexit_unroll_and_addr_bce() -> Optional[str]:
        import re as _re
        code = (
            "@main\n"
            "fn car16(o $&[]int) {\n"
            "    $i := 0\n"
            "    while i < 16 {\n"
            "        c := o[i] >> 16\n"
            "        o[i] = o[i] & 65535\n"
            "        if i < 15 {\n"
            "            o[i + 1] += c\n"
            "        } else {\n"
            "            o[0] += c * 38\n"
            "        }\n"
            "        i += 1\n"
            "    }\n"
            "}\n"
            "fn run_local_addr_bce(seed int) int {\n"
            "    $t := []int{}\n"
            "    $i := 0\n"
            "    while i < 16 {\n"
            "        t.push(seed + i * 70001)\n"
            "        i += 1\n"
            "    }\n"
            "    t[0] = t[0] + 130996\n"
            "    i = 1\n"
            "    while i < 16 {\n"
            "        t[i] = t[i] + 131070 - i\n"
            "        i += 1\n"
            "    }\n"
            "    car16($&t)\n"
            "    car16($&t)\n"
            "    $acc := 0\n"
            "    i = 0\n"
            "    while i < 16 {\n"
            "        acc += t[i]\n"
            "        i += 1\n"
            "    }\n"
            "    << acc\n"
            "}\n"
            "fn main() int {\n"
            "    println(run_local_addr_bce(123456))\n"
            "    << 0\n"
            "}\n"
        )
        src_path = rdir / "canary_midexit_bce.xu"
        src_path.write_text(code, encoding="utf-8")
        outs: dict[str, str] = {}
        for mode in ("", "--no-opt"):
            out_bin = rdir / f"canary_midexit_bce_{mode.lstrip('-') or 'def'}"
            build_env = dict(env)
            if mode == "":
                build_env["XU_KEEP_SYMBOLS"] = "1"
                build_env["XU_DEBUG_FULL"] = "1"
            cmd = [str(xu), "build", str(src_path), "-o", str(out_bin)] + ([mode] if mode else [])
            pb = subprocess.run(cmd, capture_output=True, text=True, env=build_env, timeout=60)
            if pb.returncode != 0:
                return f"midexit_bce ({mode or 'default'}) build failed: {pb.stdout}\n{pb.stderr}"
            if mode == "" and "ACCEPT:C" not in pb.stderr:
                return f"midexit_bce did not trigger ACCEPT:C mid-exit unroll:\n{pb.stderr}"
            pr = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
            if pr.returncode != 0:
                return f"midexit_bce ({mode or 'default'}) run failed: rc={pr.returncode} {pr.stderr}"
            outs[mode] = pr.stdout.replace("\r\n", "\n")
        if outs[""] != outs["--no-opt"]:
            return f"midexit_bce output mismatch: opt={outs['']!r} noopt={outs['--no-opt']!r}"
        return None

    def check_const_bce_coalesce() -> Optional[str]:
        import re as _re
        code = (
            "@main\n"
            "#os\n"
            "fn mix_interleaved(a &[]int, b $&[]int) int {\n"
            "    $s := a[0] + b[0] + 1\n"
            "    b[1] = b[1] + a[1] + s\n"
            "    s = (s ^ b[2]) + a[2]\n"
            "    b[3] = b[3] + a[3] + s\n"
            "    b[4] = b[4] + b[5]\n"
            "    b[6] = b[6] + b[7]\n"
            "    b[8] = b[8] + b[9]\n"
            "    b[10] = b[10] + b[11]\n"
            "    b[12] = b[12] + b[13]\n"
            "    b[14] = b[14] + b[15]\n"
            "    << b[1] + b[14] + b[15] + s\n"
            "}\n"
            "fn main() int {\n"
            "    $a := [3, 5, 7, 11]\n"
            "    $b := []int{}\n"
            "    $i := 0\n"
            "    while i < 16 {\n"
            "        b.push(i * 3 + 1)\n"
            "        i += 1\n"
            "    }\n"
            "    println(mix_interleaved(&a, $&b))\n"
            "    if os.getenv(\"XU_CONST_BCE_OOB\") == \"1\" {\n"
            "        $short := [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]\n"
            "        println(mix_interleaved(&a, $&short))\n"
            "    }\n"
            "    << 0\n"
            "}\n"
        )
        src_path = rdir / "canary_const_bce.xu"
        src_path.write_text(code, encoding="utf-8")
        outs: dict[str, str] = {}
        for mode in ("", "--no-opt"):
            out_bin = rdir / f"canary_const_bce_{mode.lstrip('-') or 'def'}"
            build_env = dict(env)
            if mode == "":
                build_env["XU_KEEP_SYMBOLS"] = "1"
            cmd = [str(xu), "build", str(src_path), "-o", str(out_bin)] + ([mode] if mode else [])
            pb = subprocess.run(cmd, capture_output=True, text=True, env=build_env, timeout=60)
            if pb.returncode != 0:
                return f"const_bce ({mode or 'default'}) build failed: {pb.stdout}\n{pb.stderr}"
            pr = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
            if pr.returncode != 0:
                return f"const_bce ({mode or 'default'}) run failed: rc={pr.returncode} {pr.stderr}"
            outs[mode] = pr.stdout.replace("\r\n", "\n")
            oob_env = dict(os.environ)
            oob_env["XU_CONST_BCE_OOB"] = "1"
            poob = subprocess.run([str(out_bin)], capture_output=True, text=True, env=oob_env, timeout=30)
            if poob.returncode == 0 or "index out of bounds" not in poob.stderr:
                return f"const_bce ({mode or 'default'}) short slice did not trap as expected: rc={poob.returncode} err={poob.stderr!r}"
            if mode == "" and platform.system() == "Darwin" and platform.machine().lower() in ("arm64", "aarch64"):
                pd = subprocess.run(["otool", "-tv", str(out_bin)], capture_output=True, text=True, timeout=30)
                if pd.returncode != 0:
                    return f"otool failed on {out_bin}: {pd.stderr}"
                fn_lines: list[str] = []
                in_fn = False
                for ln in pd.stdout.splitlines():
                    if ln.startswith("__xu_main_mix_interleaved:"):
                        in_fn = True
                    elif in_fn and _re.match(r"^[a-zA-Z_]", ln):
                        break
                    elif in_fn:
                        fn_lines.append(ln)
                bl_cnt = sum(1 for ln in fn_lines if "\tbl\t" in ln or "\tbl " in ln)
                if bl_cnt > 4:
                    return f"const_bce did not coalesce mix_interleaved bounds checks (bl={bl_cnt} > 4)"
        if outs[""] != outs["--no-opt"]:
            return f"const_bce output mismatch: opt={outs['']!r} noopt={outs['--no-opt']!r}"
        return None

    def check_dp_piv_carry() -> Optional[str]:
        code = (
            "@main\n"
            "fn dp_step_alias(a $&[]int, b &[]int) {\n"
            "    $c := 1\n"
            "    while c < a.len && c < b.len {\n"
            "        a[c] = b[c - 1] + 1\n"
            "        c += 1\n"
            "    }\n"
            "}\n"
            "fn dp_run(n int) int {\n"
            "    $prev := []int{}\n"
            "    $curr := []int{}\n"
            "    $e := []int{}\n"
            "    $i := 0\n"
            "    while i < n {\n"
            "        prev.push(i * 3 + 1)\n"
            "        curr.push(i * 2)\n"
            "        e.push(-10)\n"
            "        i += 1\n"
            "    }\n"
            "    $best := 0\n"
            "    $r := 1\n"
            "    while r < 24 {\n"
            "        curr[0] = 0\n"
            "        $f := -100\n"
            "        $c := 1\n"
            "        while c < n {\n"
            "            eg := prev[c] - 5\n"
            "            ev := e[c] - 1\n"
            "            $e_best := ev\n"
            "            if eg > e_best { e_best = eg }\n"
            "            e[c] = e_best\n"
            "            fg := curr[c - 1] - 5\n"
            "            fv := f - 1\n"
            "            if fv > fg { f = fv } else { f = fg }\n"
            "            $sc := prev[c - 1] + ((c + r) & 3)\n"
            "            if e_best > sc { sc = e_best }\n"
            "            if f > sc { sc = f }\n"
            "            if 0 > sc { sc = 0 }\n"
            "            curr[c] = sc\n"
            "            if sc > best { best = sc }\n"
            "            c += 1\n"
            "        }\n"
            "        $t := ~prev\n"
            "        prev = ~curr\n"
            "        curr = ~t\n"
            "        r += 1\n"
            "    }\n"
            "    dp_step_alias($&prev, &curr)\n"
            "    << best + prev[n - 1]\n"
            "}\n"
            "fn main() int {\n"
            "    println(dp_run(32))\n"
            "    << 0\n"
            "}\n"
        )
        src_path = rdir / "canary_dp_piv_carry.xu"
        src_path.write_text(code, encoding="utf-8")
        outs: dict[str, str] = {}
        for mode in ("", "--no-opt"):
            out_bin = rdir / f"canary_dp_piv_carry_{mode.lstrip('-') or 'def'}"
            cmd = [str(xu), "build", str(src_path), "-o", str(out_bin)] + ([mode] if mode else [])
            pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
            if pb.returncode != 0:
                return f"dp_piv_carry ({mode or 'default'}) build failed: {pb.stdout}\n{pb.stderr}"
            pr = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
            if pr.returncode != 0:
                return f"dp_piv_carry ({mode or 'default'}) run failed: rc={pr.returncode} {pr.stderr}"
            outs[mode] = pr.stdout.replace("\r\n", "\n")
        if outs[""] != outs["--no-opt"]:
            return f"dp_piv_carry output mismatch: opt={outs['']!r} noopt={outs['--no-opt']!r}"
        if platform.system() == "Darwin" and shutil.which("arch") is not None:
            x64_bin = rdir / "canary_dp_piv_carry_x64"
            pbx = subprocess.run(
                [str(xu), "build", "--target", "macos-x64", str(src_path), "-o", str(x64_bin)],
                capture_output=True, text=True, env=env, timeout=60,
            )
            if pbx.returncode != 0:
                return f"dp_piv_carry (macos-x64) build failed: {pbx.stdout}\n{pbx.stderr}"
            prx = subprocess.run(["arch", "-x86_64", str(x64_bin)], capture_output=True, text=True, timeout=30)
            if prx.returncode != 0:
                return f"dp_piv_carry (macos-x64) run failed: rc={prx.returncode} {prx.stderr}"
            if prx.stdout.replace("\r\n", "\n") != outs[""]:
                return f"dp_piv_carry x64 parity mismatch: arm64={outs['']!r} x64={prx.stdout!r}"
        return None

    def check_ra_callee_saved_loop_call() -> Optional[str]:
        code = (
            "@main\n"
            "fn fib_loop(n int) int {\n"
            "    if n < 2 { << n }\n"
            "    $s := 0\n"
            "    $i := 0\n"
            "    while i < 2 {\n"
            "        s += fib_loop(n - 1 - i)\n"
            "        i += 1\n"
            "    }\n"
            "    << s\n"
            "}\n"
            "fn main() int {\n"
            "    println(fib_loop(16))\n"
            "    << 0\n"
            "}\n"
        )
        src_path = rdir / "canary_ra_loop_call.xu"
        src_path.write_text(code, encoding="utf-8")
        outs: dict[str, str] = {}
        def_bin = rdir / "canary_ra_loop_call_def"
        for mode in ("", "--no-opt"):
            out_bin = def_bin if mode == "" else rdir / "canary_ra_loop_call_noopt"
            cmd = [str(xu), "build", str(src_path), "-o", str(out_bin)] + ([mode] if mode else [])
            pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
            if pb.returncode != 0:
                return f"ra_loop_call ({mode or 'default'}) build failed: {pb.stdout}\n{pb.stderr}"
            pr = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
            if pr.returncode != 0:
                return f"ra_loop_call ({mode or 'default'}) run failed: rc={pr.returncode} {pr.stderr}"
            outs[mode] = pr.stdout.replace("\r\n", "\n")
        if outs[""] != outs["--no-opt"] or outs[""].strip() != "987":
            return f"ra_loop_call output mismatch: opt={outs['']!r} noopt={outs['--no-opt']!r}"
        if sys.platform == "darwin" and platform.machine() == "arm64":
            otool = shutil.which("otool")
            nm = shutil.which("nm")
            if otool is not None and nm is not None:
                pnm = subprocess.run([nm, "-n", str(def_bin)], capture_output=True, text=True, timeout=30)
                fib_addr = None
                for ln in pnm.stdout.splitlines():
                    parts = ln.split()
                    if len(parts) >= 3 and "fib_loop" in parts[2]:
                        fib_addr = int(parts[0], 16)
                        break
                pot = subprocess.run([otool, "-tv", str(def_bin)], capture_output=True, text=True, timeout=30)
                if pot.returncode == 0:
                    lines = pot.stdout.splitlines()
                    if fib_addr is not None:
                        start_idx = next((idx for idx, ln in enumerate(lines) if f"{fib_addr:016x}" in ln), 0)
                        fn_lines = []
                        for ln in lines[start_idx:]:
                            fn_lines.append(ln)
                            if "\tret" in ln:
                                break
                        # Inside the loop around `bl`, state stays in callee-saved x19-x28 without sp spills.
                        bl_indices = [idx for idx, ln in enumerate(fn_lines) if "\tbl\t" in ln or "\tbl " in ln]
                        if not bl_indices:
                            return "ra_loop_call missing recursive bl in fib_loop"
                        body = "\n".join(fn_lines[bl_indices[0] - 4 : bl_indices[0] + 6]) if bl_indices[0] >= 4 else "\n".join(fn_lines)
                        if not any(f"x{r}" in "\n".join(fn_lines[:6]) for r in range(19, 29)):
                            return "ra_loop_call prologue did not allocate callee-saved register in fib_loop"
                        if "[sp," in body and ("\tstr\t" in body or "\tldr\t" in body):
                            return f"ra_loop_call unexpectedly spilled loop state to [sp] around bl:\n{body}"
            if shutil.which("arch") is not None:
                x64_bin = rdir / "canary_ra_loop_call_x64"
                pbx = subprocess.run(
                    [str(xu), "build", "--target", "macos-x64", str(src_path), "-o", str(x64_bin)],
                    capture_output=True, text=True, env=env, timeout=60,
                )
                if pbx.returncode != 0:
                    return f"ra_loop_call (macos-x64) build failed: {pbx.stdout}\n{pbx.stderr}"
                prx = subprocess.run(["arch", "-x86_64", str(x64_bin)], capture_output=True, text=True, timeout=30)
                if prx.returncode != 0:
                    return f"ra_loop_call (macos-x64) run failed: rc={prx.returncode} {prx.stderr}"
                if prx.stdout.replace("\r\n", "\n") != outs[""]:
                    return f"ra_loop_call x64 parity mismatch: arm64={outs['']!r} x64={prx.stdout!r}"
        return None

    def check_arm64_ldp32_and_countdown() -> Optional[str]:
        code = (
            "@main\n"
            "fn pair_u32_sum(xs &[]u32) int {\n"
            "    if xs.len < 4 { << 0 }\n"
            "    a := int(xs[0])\n"
            "    b := int(xs[1])\n"
            "    << a + b + int(xs[2]) + int(xs[3])\n"
            "}\n"
            "fn pair_u32_write(xs $&[]u32, a u32, b u32) {\n"
            "    if xs.len < 2 { << }\n"
            "    xs[0] = a\n"
            "    xs[1] = b\n"
            "}\n"
            "fn pair_i32_sum(xs &[]i32) int {\n"
            "    if xs.len < 2 { << 0 }\n"
            "    << int(xs[0]) + int(xs[1])\n"
            "}\n"
            "fn pair_f32_sum(xs &[]f32) f64 {\n"
            "    if xs.len < 2 { << 0.0 }\n"
            "    << f64(xs[0]) + f64(xs[1])\n"
            "}\n"
            "fn countdown_sum(n int) int {\n"
            "    $k := n\n"
            "    $acc := 0\n"
            "    while k != 0 {\n"
            "        acc += k\n"
            "        k -= 1\n"
            "    }\n"
            "    << acc\n"
            "}\n"
            "fn int64_min_wrap(x int) int {\n"
            "    y := x - 1\n"
            "    if y > 0 { << 1 }\n"
            "    << 2\n"
            "}\n"
            "fn main() int {\n"
            "    $us := []u32{}\n"
            "    us.push(u32(0x80000001))\n"
            "    us.push(u32(0xffffffff))\n"
            "    us.push(u32(3))\n"
            "    us.push(u32(4))\n"
            "    pair_u32_write($&us, u32(0x80000002), u32(0xffffffff))\n"
            "    $ul := []u32{}\n"
            "    $ui := 0\n"
            "    while ui < 32 {\n"
            "        ul.push(u32(0x80000000) + u32(ui + 1))\n"
            "        ui += 1\n"
            "    }\n"
            "    $ivals := []i32{}\n"
            "    ivals.push(i32(-1))\n"
            "    ivals.push(i32(-2147483647 - 1))\n"
            "    $fs := []f32{}\n"
            "    fs.push(f32(1.5))\n"
            "    fs.push(f32(2.25))\n"
            "    mn := 0 - 9223372036854775807 - 1\n"
            "    println(pair_u32_sum(&us))\n"
            "    println(pair_u32_sum(&ul))\n"
            "    println(pair_i32_sum(&ivals))\n"
            "    println(int(pair_f32_sum(&fs)))\n"
            "    println(countdown_sum(100))\n"
            "    println(int64_min_wrap(mn))\n"
            "    << 0\n"
            "}\n"
        )
        src_path = rdir / "canary_arm64_ldp32_countdown.xu"
        src_path.write_text(code, encoding="utf-8")
        outs: dict[str, str] = {}
        def_bin = rdir / "canary_arm64_ldp32_countdown_def"
        for mode in ("", "--no-opt"):
            out_bin = def_bin if mode == "" else rdir / "canary_arm64_ldp32_countdown_noopt"
            cmd = [str(xu), "build", str(src_path), "-o", str(out_bin)] + ([mode] if mode else [])
            pb = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
            if pb.returncode != 0:
                return f"arm64_ldp32 ({mode or 'default'}) build failed: {pb.stdout}\n{pb.stderr}"
            pr = subprocess.run([str(out_bin)], capture_output=True, text=True, timeout=30)
            if pr.returncode != 0:
                return f"arm64_ldp32 ({mode or 'default'}) run failed: rc={pr.returncode} {pr.stderr}"
            outs[mode] = pr.stdout.replace("\r\n", "\n")
        if outs[""] != outs["--no-opt"] or outs[""].strip().splitlines() != ["6442450952", "8589934602", "-2147483649", "3", "5050", "1"]:
            return f"arm64_ldp32 output mismatch: opt={outs['']!r} noopt={outs['--no-opt']!r}"
        if sys.platform == "darwin" and platform.machine() == "arm64":
            otool = shutil.which("otool")
            if otool is not None:
                pot = subprocess.run([otool, "-tv", str(def_bin)], capture_output=True, text=True, timeout=30)
                if pot.returncode == 0:
                    asm = pot.stdout
                    if "ldp\tw" not in asm:
                        return "arm64_ldp32 missing `ldp w` in ARM64 disassembly"
                    if "stp\tw" not in asm:
                        return "arm64_ldp32 missing `stp w` in ARM64 disassembly"
                    if "\tsubs\t" not in asm:
                        return "arm64_ldp32 missing `subs` countdown in ARM64 disassembly"
            if shutil.which("arch") is not None:
                x64_bin = rdir / "canary_arm64_ldp32_countdown_x64"
                pbx = subprocess.run(
                    [str(xu), "build", "--target", "macos-x64", str(src_path), "-o", str(x64_bin)],
                    capture_output=True, text=True, env=env, timeout=60,
                )
                if pbx.returncode != 0:
                    return f"arm64_ldp32 (macos-x64) build failed: {pbx.stdout}\n{pbx.stderr}"
                prx = subprocess.run(["arch", "-x86_64", str(x64_bin)], capture_output=True, text=True, timeout=30)
                if prx.returncode != 0:
                    return f"arm64_ldp32 (macos-x64) run failed: rc={prx.returncode} {prx.stderr}"
                if prx.stdout.replace("\r\n", "\n") != outs[""]:
                    return f"arm64_ldp32 x64 parity mismatch: arm64={outs['']!r} x64={prx.stdout!r}"
        return None

    def check_warm_xu_cache_generic_recv_throw() -> Optional[str]:
        warm_cache = rdir / "warm_xu_cache"
        warm_cache.mkdir(parents=True, exist_ok=True)
        wenv = dict(env)
        wenv["XU_CACHE"] = str(warm_cache)

        hal_src = rdir / "warm_hal_i2c.xu"
        hal_src.write_text(
            "@main\n"
            "#embedded/hal\n\n"
            "fn main() {\n"
            "    $bus := hal.new_mock_i2c_bus()\n"
            "    bus.attach_device(72) >>> (err) { << }\n"
            "    $sensor := hal.new_i2c_reg_device(bus, 72) >>> (err) {\n"
            "        println(err.msg())\n"
            "        <<\n"
            "    }\n"
            "    _ := sensor.write_u8(1, 96) >>> (err) { << }\n"
            "    _ := sensor.update_bits_u8(1, 7, 5) >>> (err) { << }\n"
            "    cfg := sensor.read_u8(1) >>> (err) { << }\n"
            "    $adc := hal.new_mock_adc(12, 3300, 2048)\n"
            "    mv := hal.adc_read_mv($&adc) >>> (err) { << }\n"
            '    println("reg=" + str(cfg) + " adc_mv=" + str(mv))\n'
            "}\n",
            encoding="utf-8",
        )
        brotli_src = rdir / "warm_brotli_stream.xu"
        brotli_src.write_text(
            "@main\n"
            "#compress/brotli\n"
            "#io\n"
            "#strings\n\n"
            "fn main() {\n"
            '    unit := "Xu native Brotli RFC 7932 stream codec! "\n'
            "    plain := strings.repeat(&unit, 16)\n"
            "    packed := brotli.compress_level(&plain, 6) >>> (err) { << }\n"
            "    restored := brotli.decompress(&packed) >>> (err) { << }\n"
            "    $enc := brotli.new_stream_encoder_level(io.buffer(), 4) >>> (err) { << }\n"
            '    _ := enc.write_str("stream-") >>> (err) { << }\n'
            '    _ := enc.write_str("roundtrip") >>> (err) { << }\n'
            "    _ := enc.close() >>> (err) { << }\n"
            "    stream_wire := enc.inner().bytes()\n"
            "    $dec := brotli.new_stream_decoder(io.cursor(stream_wire)) >>> (err) { << }\n"
            "    out := dec.read_n(64) >>> (err) { << }\n"
            '    println("match=" + str(restored == plain) + " smaller=" + str(packed.len < plain.len) + " stream=" + out)\n'
            "}\n",
            encoding="utf-8",
        )

        cases = [
            ("hal", hal_src, "reg=101 adc_mv=1650\n"),
            ("brotli", brotli_src, "match=true smaller=true stream=stream-roundtrip\n"),
        ]
        for round_idx in range(1, 4):
            for label, spath, expected in cases:
                pr = subprocess.run(
                    [str(xu), "run", str(spath)],
                    capture_output=True,
                    text=True,
                    env=wenv,
                    timeout=60,
                )
                if pr.returncode != 0:
                    return f"warm_xu_cache ({label} round {round_idx}) failed rc={pr.returncode}: {pr.stdout}\n{pr.stderr}"
                got = pr.stdout.replace("\r\n", "\n")
                if got != expected:
                    return f"warm_xu_cache ({label} round {round_idx}) mismatch: got={got!r} want={expected!r}"
        return None

    def check_non_wasm_export_entry_const_arg_prop() -> Optional[str]:
        src_path = rdir / "canary_entry_const_arg_prop.xu"
        src_path.write_text(
            "@main\n"
            "#os\n\n"
            "struct@ ExtDriver {\n"
            "    fn step(int) int\n"
            "}\n\n"
            "struct MockDrv {\n"
            "    mul int\n"
            "}\n\n"
            "fn (m MockDrv) step(x int) int {\n"
            "    << m.mul * x\n"
            "}\n\n"
            "pub struct Program {\n"
            "    pub base int\n"
            "}\n\n"
            "pub struct Replay {\n"
            "    pub ticks int\n"
            "}\n\n"
            "pub fn playground_drive(program &Program, replay $&Replay, drv ExtDriver, resume int) int {\n"
            "    if resume == 0 {\n"
            "        replay.ticks += program.base + drv.step(1)\n"
            "        << 107 + replay.ticks\n"
            "    }\n"
            "    replay.ticks += program.base + drv.step(resume * 10)\n"
            "    << 209 + replay.ticks\n"
            "}\n\n"
            "pub fn host_scalar_step(replay $&Replay, resume int) int {\n"
            "    if resume == 0 {\n"
            "        replay.ticks += 1\n"
            "        << 10 + replay.ticks\n"
            "    }\n"
            "    replay.ticks += resume * 10\n"
            "    << 200 + replay.ticks\n"
            "}\n\n"
            "fn internal_drive(program &Program, replay $&Replay, drv ExtDriver, resume int) int {\n"
            "    if resume == 0 {\n"
            "        << 311 + program.base + replay.ticks + drv.step(1)\n"
            "    }\n"
            "    << 9919 + program.base + replay.ticks\n"
            "}\n\n"
            "fn main() int {\n"
            "    prog := Program{ base: 3 }\n"
            "    $rep := Replay{ ticks: 5 }\n"
            "    drv := MockDrv{ mul: 2 }\n"
            "    if os.argv().len > 100 {\n"
            "        println(playground_drive(&prog, $&rep, drv, 0))\n"
            "        println(host_scalar_step($&rep, 0))\n"
            "    }\n"
            "    drv2 := MockDrv{ mul: 4 }\n"
            "    v := internal_drive(&prog, $&rep, drv2, 0)\n"
            "    if v != 323 {\n"
            "        << 1\n"
            "    }\n"
            "    << 0\n"
            "}\n",
            encoding="utf-8",
        )

        def extract_mir_fn(dump_text: str, fn_label: str) -> Optional[str]:
            lines = dump_text.splitlines()
            buf: list[str] = []
            in_fn = False
            for ln in lines:
                if ln.startswith(f"fn {fn_label}(") or ln.startswith(f"fn {fn_label} "):
                    in_fn = True
                    buf.append(ln)
                elif in_fn:
                    buf.append(ln)
                    if ln == "}":
                        break
            return "\n".join(buf) if buf else None

        denv = dict(env)
        denv["XU_DUMP_MIR"] = "_xu_main_"
        native_bin = rdir / "canary_entry_const_arg_prop_bin"
        pb = subprocess.run(
            [str(xu), "build", str(src_path), "-o", str(native_bin)],
            capture_output=True,
            text=True,
            env=denv,
            timeout=60,
        )
        if pb.returncode != 0:
            return f"entry_const_arg_prop native build failed: {pb.stdout}\n{pb.stderr}"
        pr = subprocess.run([str(native_bin)], capture_output=True, text=True, timeout=30)
        if pr.returncode != 0:
            return f"entry_const_arg_prop native run failed: rc={pr.returncode} {pr.stderr}"

        mir_text = pb.stdout + "\n" + pb.stderr
        drive_mir = extract_mir_fn(mir_text, "_xu_main_playground_drive")
        if drive_mir is None:
            return "entry_const_arg_prop: _xu_main_playground_drive missing from post-DFE MIR"
        if "107" not in drive_mir or "209" not in drive_mir:
            return f"entry_const_arg_prop: playground_drive constant-folded resume=0:\n{drive_mir}"

        scalar_mir = extract_mir_fn(mir_text, "_xu_main_host_scalar_step")
        if scalar_mir is None:
            return "entry_const_arg_prop: _xu_main_host_scalar_step missing from post-DFE MIR (inlined away)"
        if "10" not in scalar_mir or "200" not in scalar_mir:
            return f"entry_const_arg_prop: host_scalar_step constant-folded resume=0:\n{scalar_mir}"

        priv_mir = extract_mir_fn(mir_text, "_xu_main_internal_drive")
        if priv_mir is not None and "9919" in priv_mir:
            return f"entry_const_arg_prop: private internal_drive lost whole-program const_arg_prop:\n{priv_mir}"

        wasm_bin = rdir / "canary_entry_const_arg_prop.wasm"
        pw = subprocess.run(
            [str(xu), "build", "--target", "wasm32-wasi", str(src_path), "-o", str(wasm_bin)],
            capture_output=True,
            text=True,
            env=denv,
            timeout=60,
        )
        if pw.returncode != 0:
            return f"entry_const_arg_prop wasm32 build failed: {pw.stdout}\n{pw.stderr}"
        wmir_text = pw.stdout + "\n" + pw.stderr
        wdrive_mir = extract_mir_fn(wmir_text, "_xu_main_playground_drive")
        if wdrive_mir is None or "107" not in wdrive_mir or "209" not in wdrive_mir:
            return f"entry_const_arg_prop wasm32 folded or stripped _xu_main_playground_drive:\n{wdrive_mir}"
        if b"_xu_main_playground_drive" not in wasm_bin.read_bytes():
            return "entry_const_arg_prop wasm32 binary missing _xu_main_playground_drive in name section"

        obj_out = rdir / "canary_entry_const_arg_prop.o"
        po = subprocess.run(
            [str(xu), "build", "--emit-obj", str(src_path), "-o", str(obj_out)],
            capture_output=True,
            text=True,
            env=denv,
            timeout=60,
        )
        if po.returncode != 0:
            return f"entry_const_arg_prop --emit-obj failed: {po.stdout}\n{po.stderr}"
        omir_text = po.stdout + "\n" + po.stderr
        oscalar_mir = extract_mir_fn(omir_text, "_xu_main_host_scalar_step")
        if oscalar_mir is None or "10" not in oscalar_mir or "200" not in oscalar_mir:
            return f"entry_const_arg_prop --emit-obj folded _xu_main_host_scalar_step:\n{oscalar_mir}"
        return None

    check_case("json_diag_parse_error", check_json_diag_parse_error)
    check_case("introspect_jsonl_parse_recovery", check_introspect_jsonl_survives_parse_error)
    check_case("smt_verifier_introduced_trap", check_smt_trap_detection)
    check_case("wasm_freestanding_and_f32", check_wasm_freestanding_and_f32)
    check_case("lsp_scoped_rename", check_lsp_scoped_rename)
    check_case("codegen_loop_canary", check_codegen_loop_canary)
    check_case("midexit_unroll_and_addr_bce", check_midexit_unroll_and_addr_bce)
    check_case("const_bce_coalesce", check_const_bce_coalesce)
    check_case("dp_piv_carry", check_dp_piv_carry)
    check_case("ra_callee_saved_loop_call", check_ra_callee_saved_loop_call)
    check_case("arm64_ldp32_and_countdown", check_arm64_ldp32_and_countdown)
    check_case("x64_div_bypass", check_x64_div_bypass)
    check_case("warm_xu_cache_generic_recv_throw", check_warm_xu_cache_generic_recv_throw)
    check_case("non_wasm_export_entry_const_arg_prop", check_non_wasm_export_entry_const_arg_prop)
    def check_r45_opt_pillars() -> Optional[str]:
        rdir = tmpdir / "r45_opt_pillars"
        rdir.mkdir(parents=True, exist_ok=True)
        src_p = rdir / "r45_canary.xu"
        src_p.write_text("""@main

fn tiny_sext12(v int) int {
    if (v & 2048) != 0 { << v - 4096 }
    << v
}

fn step4(src &[]int, k int) []int {
    $out := []int{}
    out.push((src[0] ^ (k & 255)) & 255)
    out.push((src[1] ^ ((k + 1) & 255)) & 255)
    out.push((src[2] ^ ((k + 2) & 255)) & 255)
    out.push((src[3] ^ ((k + 3) & 255)) & 255)
    << out
}

fn run_pingpong(rounds int) int {
    $seed := []int{}
    for i in 0:32 {
        seed.push(i & 255)
    }
    $blk := []int{}
    for i in 0:16 {
        blk.push(i * 17)
    }
    for it in 0:rounds {
        blk = step4(&blk, it)
    }
    $tag := make_string(2)
    $res := seed[31] + int(tag.len)
    for j in 0:16 {
        tag[j & 1] = 65 + (blk[j & 3] & 15)
        res += blk[j & 3]
    }
    << res
}

fn newton_isqrt(n int) int {
    if n <= 0 { << 0 }
    $x := n
    $y := (x + 1) >> 1
    while y < x {
        x = y
        y = (x + n / x) >> 1
    }
    << x
}

fn main() int {
    scale := 1.0 / f64(512)
    $u_arr := []int{}
    for i in 0:512 {
        u_arr.push((i * 97) & 511)
    }
    $col := []int{}
    for _ in 0:512 {
        col.push(0)
    }
    for i in 0:512 {
        col[i] = u_arr[511 - i]
    }
    $vals := []f64{}
    for i in 0:512 {
        vals.push(f64(i) * scale)
    }
    $acc_f := 0.0
    for e in 0:512 {
        acc_f += vals[col[e]]
    }
    $acc := run_pingpong(200)
    for it in 0:200 {
        acc += tiny_sext12((it * 37) & 4095) + newton_isqrt(it * it + 15)
    }
    if int(acc_f) != 255 { << 1 }
    println(acc)
    << 0
}
""")
        bin_opt = rdir / "r45_opt"
        bin_no = rdir / "r45_noopt"
        denv = dict(os.environ, XU_STDLIB_ROOT=str(Path(__file__).resolve().parents[1] / "src"), XU_VERIFY_MIR="1", XU_DUMP_MIR="_xu_main")
        p1 = subprocess.run([str(xu), "build", "-o", str(bin_opt), str(src_p)], capture_output=True, text=True, env=denv, timeout=60)
        if p1.returncode != 0:
            return f"r45 opt build failed: {p1.stdout}\n{p1.stderr}"
        p2 = subprocess.run([str(xu), "build", "--no-opt", "-o", str(bin_no), str(src_p)], capture_output=True, text=True, env=dict(denv, XU_DUMP_MIR=""), timeout=60)
        if p2.returncode != 0:
            return f"r45 no-opt build failed: {p2.stdout}\n{p2.stderr}"
        r1 = subprocess.run([str(bin_opt)], capture_output=True, text=True, env=dict(os.environ, XU_DEBUG_FREE="1"), timeout=30)
        r2 = subprocess.run([str(bin_no)], capture_output=True, text=True, timeout=30)
        if r1.returncode != 0 or r2.returncode != 0 or r1.stdout != r2.stdout:
            return f"r45 parity mismatch: opt=({r1.returncode},{r1.stdout!r}) noopt=({r2.returncode},{r2.stdout!r})"
        mir = p1.stdout + "\n" + p1.stderr
        if "call _xu_main_tiny_sext12" in mir:
            return "r45 Pillar A: tiny_sext12 was not inlined into _xu_main"
        if ".pp_alt" not in mir:
            return "r45 Pillar B: non-entry pingpong fixed-slice reuse (.pp_alt) did not fire"
        if "load2" not in mir:
            return "r45 Pillar C: u_arr/col did not narrow to u16 (load2) under MI_UN"
        if "; u32" not in mir:
            return "r45 Pillar D: newton_isqrt division was not proven u32"
        return None

    check_case("r45_opt_pillars", check_r45_opt_pillars)

    def check_r46_opt_pillars() -> Optional[str]:
        rdir = tmpdir / "r46_opt_pillars"
        rdir.mkdir(parents=True, exist_ok=True)
        src_p = rdir / "r46_canary.xu"
        src_p.write_text("""@main

struct MixBox {
    pub b_u8 []int
    pub s_i16 []int
    pub w_i32 []int
    pub count int
}

fn new_mix_box(cap int) MixBox {
    $u := []int{}
    $s := []int{}
    $w := []int{}
    $i := 0
    while i < cap {
        u.push(i & 255)
        s.push((i & 511) - 256)
        w.push(0)
        i += 1
    }
    << MixBox{b_u8: u, s_i16: s, w_i32: w, count: cap}
}

fn (m $&MixBox) mix_put(idx int, k int) {
    m.w_i32[idx] = k + int(m.b_u8[idx]) + int(m.s_i16[idx])
}

fn lut_code(c int) int {
    if c == 10 { << 31 }
    if c == 11 { << 37 }
    if c == 12 { << 41 }
    if c == 13 { << 43 }
    if c == 14 { << 47 }
    if c == 15 { << 53 }
    << 7
}

fn gf_xtime(v int) int {
    s := (v << 1) & 255
    if (v & 128) != 0 {
        << s ^ 27
    }
    << s
}

fn gf_inv_col(s0 int, s1 int, s2 int, s3 int) int {
    a2 := gf_xtime(s0)
    a4 := gf_xtime(a2)
    a8 := gf_xtime(a4)
    b2 := gf_xtime(s1)
    b4 := gf_xtime(b2)
    b8 := gf_xtime(b4)
    r0 := a8 ^ a4 ^ a2 ^ b8 ^ b2 ^ b1_id(s1) ^ s2 ^ s3
    r1 := s0 ^ a8 ^ b8 ^ b4 ^ b2 ^ s2 ^ s3
    r2 := s0 ^ a8 ^ a2 ^ s1 ^ b8 ^ b4 ^ s3
    r3 := a8 ^ a4 ^ s0 ^ b8 ^ s1 ^ s2 ^ s3
    << (r0 & 255) + ((r1 & 255) << 8) + ((r2 & 255) << 16) + ((r3 & 255) << 24)
}

fn b1_id(v int) int {
    << v
}

fn rec_ways(amt int, idx int) int {
    if amt == 0 { << 1 }
    if amt < 0 || idx <= 0 { << 0 }
    $step := 1
    if idx == 2 { step = 5 }
    else if idx == 3 { step = 10 }
    << rec_ways(amt, idx - 1) + rec_ways(amt - step, idx)
}

fn main() int {
    $mb := new_mix_box(64)
    $seed := 1234567
    for i in 0:64 {
        seed = (seed * 1103515245 + 12345) & 2147483647
        k := seed % 100000
        mb.mix_put(i, k)
    }
    $acc := 0
    for i in 0:64 {
        acc += mb.w_i32[i] + lut_code(8 + (i & 15))
        acc = acc ^ gf_inv_col((i * 17) & 255, (i * 31) & 255, (i * 43) & 255, (i * 59) & 255)
    }
    acc += rec_ways(45, 3)
    println(acc)
    << 0
}
""")
        bin_opt = rdir / "r46_opt"
        bin_no = rdir / "r46_noopt"
        denv = dict(
            os.environ,
            XU_STDLIB_ROOT=str(Path(__file__).resolve().parents[1] / "src"),
            XU_CACHE=str(rdir / "xcache"),
            XU_VERIFY_MIR="1",
            XU_DUMP_MIR="_xu_main",
        )
        p1 = subprocess.run([str(xu), "build", "-o", str(bin_opt), str(src_p)], capture_output=True, text=True, env=denv, timeout=60)
        if p1.returncode != 0:
            return f"r46 opt build failed: {p1.stdout}\n{p1.stderr}"
        p2 = subprocess.run([str(xu), "build", "--no-opt", "-o", str(bin_no), str(src_p)], capture_output=True, text=True, env=dict(denv, XU_DUMP_MIR=""), timeout=60)
        if p2.returncode != 0:
            return f"r46 no-opt build failed: {p2.stdout}\n{p2.stderr}"
        r1 = subprocess.run([str(bin_opt)], capture_output=True, text=True, env=dict(os.environ, XU_DEBUG_FREE="1"), timeout=30)
        r2 = subprocess.run([str(bin_no)], capture_output=True, text=True, timeout=30)
        if r1.returncode != 0 or r2.returncode != 0 or r1.stdout != r2.stdout:
            return f"r46 parity mismatch: opt=({r1.returncode},{r1.stdout!r}) noopt=({r2.returncode},{r2.stdout!r})"
        mir = p1.stdout + "\n" + p1.stderr
        if ", 63" not in mir:
            return "r46 Pillar A: chained bit-test conditional XOR (`shr ..., 63`) did not fire"
        if "load1" not in mir or "load-2" not in mir or "load-4" not in mir:
            return "r46 Pillar B: mixed struct slice multi-width narrowing (u8/i16/i32) did not fire"
        if "call _xu_main_MixBox_mix_put" in mir:
            return "r46 Pillar C: MixBox.mix_put helper was not inlined into _xu_main"
        if "rec_ways" in mir and mir.count("call _xu_main_rec_ways") < 2:
            return "r46 Pillar D: 1-level self-recursive call peeling did not expand rec_ways"
        return None

    check_case("r46_opt_pillars", check_r46_opt_pillars)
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
            for cname, err in run_review_regression_cli_checks(xu, tmpdir, args.filter):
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
