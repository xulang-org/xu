#!/usr/bin/env python3
"""Unified end-to-end verification suite across every `xu` CLI subcommand,
help topic, metadata JSON mode, incremental cache invalidation, and sibling tool.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

ALL_SUBCOMMANDS = (
    "build", "run", "check", "lint", "test", "debug", "init", "new", "get", "install",
    "introspect", "cbind", "targets", "std", "env", "completion", "version", "help",
    "fmt", "doc", "map", "doctor", "lsp", "up", "update", "desktop", "phone",
    "native", "xacp", "setup",
)

ALL_HELP_TOPICS = (
    "targets", "chips", "env", "caps", "manifest", "tags", "pgo", "completion", "debug-env",
)


def default_xu_path() -> Path:
    exe = "xu.exe" if platform.system().lower().startswith("win") else "xu"
    return REPO_ROOT / "bin" / exe


def make_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("XU")}
    env.update(
        XU_ROOT=str(REPO_ROOT),
        XU_STDLIB_ROOT=str(REPO_ROOT / "src"),
        XUPATH=str(REPO_ROOT / "src"),
    )
    if extra:
        env.update(extra)
    return env


def run_xu(
    compiler: Path,
    args: list[str],
    *,
    cwd: Path | None = None,
    inp: str | bytes | None = None,
    extra_env: dict[str, str] | None = None,
    timeout: int = 60,
) -> subprocess.CompletedProcess:
    text_mode = not isinstance(inp, bytes)
    return subprocess.run(
        [str(compiler), *args],
        cwd=cwd,
        env=make_env(extra_env),
        input=inp,
        capture_output=True,
        text=text_mode,
        timeout=timeout,
    )


def assert_ok(res: subprocess.CompletedProcess, label: str) -> None:
    if res.returncode != 0:
        raise AssertionError(
            f"[{label}] expected rc=0, got rc={res.returncode}\n"
            f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
        )


def assert_fail(res: subprocess.CompletedProcess, label: str) -> None:
    if res.returncode == 0:
        raise AssertionError(
            f"[{label}] expected non-zero rc, got rc=0\n"
            f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
        )


def check_help_and_topics(compiler: Path) -> None:
    for sub in ALL_SUBCOMMANDS:
        r1 = run_xu(compiler, [sub, "--help"])
        assert_ok(r1, f"xu {sub} --help")
        r2 = run_xu(compiler, ["help", sub])
        assert_ok(r2, f"xu help {sub}")
    for topic in ALL_HELP_TOPICS:
        r = run_xu(compiler, ["help", topic])
        assert_ok(r, f"xu help {topic}")
    assert_fail(run_xu(compiler, ["__no_such_subcommand__"]), "unknown subcommand")
    assert_fail(run_xu(compiler, ["help", "__no_such_topic__"]), "unknown help topic")
    print(f"PASS help parity ({len(ALL_SUBCOMMANDS)} subcommands, {len(ALL_HELP_TOPICS)} topics)", flush=True)


def check_metadata_and_completion(compiler: Path) -> None:
    assert_ok(run_xu(compiler, ["version"]), "xu version")
    assert_ok(run_xu(compiler, ["version", "--all"]), "xu version --all")

    v_json = run_xu(compiler, ["version", "--json"])
    assert_ok(v_json, "xu version --json")
    vd = json.loads(v_json.stdout)
    assert "version" in vd and "host" in vd and "target" in vd["host"] and "chip" in vd["host"], vd

    va_json = run_xu(compiler, ["version", "--all", "--json"])
    assert_ok(va_json, "xu version --all --json")
    vad = json.loads(va_json.stdout)
    assert "compiler" in vad and "xu_root" in vad and "stdlib_root" in vad and "siblings" in vad, vad
    assert "xu-fmt" in vad["siblings"] and "xu-doc" in vad["siblings"] and "xu-map" in vad["siblings"], vad

    assert_ok(run_xu(compiler, ["targets"]), "xu targets")
    tj = run_xu(compiler, ["targets", "--json"])
    assert_ok(tj, "xu targets --json")
    td = json.loads(tj.stdout)
    by_name = {t["name"]: t for t in td["targets"]}
    assert by_name["windows-x64"]["capabilities"]["dwarf"] is True
    assert by_name["windows-arm64"]["capabilities"]["dwarf"] is True

    assert_ok(run_xu(compiler, ["std"]), "xu std")
    sj = run_xu(compiler, ["std", "--json"])
    assert_ok(sj, "xu std --json")
    sd = json.loads(sj.stdout)
    assert isinstance(sd.get("packages"), list) and len(sd["packages"]) > 10

    assert_ok(run_xu(compiler, ["env"]), "xu env")
    ej = run_xu(compiler, ["env", "--json"])
    assert_ok(ej, "xu env --json")
    ed = json.loads(ej.stdout)
    assert "XU_VERSION" in ed or "version" in ed or len(ed) > 0

    for sh in ("bash", "zsh", "fish"):
        rc = run_xu(compiler, ["completion", sh])
        assert_ok(rc, f"xu completion {sh}")
        assert len(rc.stdout.strip()) > 20, f"empty completion for {sh}"
    print("PASS metadata JSON & shell completions", flush=True)


def check_lifecycle_and_ic(compiler: Path, work: Path) -> None:
    p_init = work / "proj_init"
    p_new = work / "proj_new"
    p_bm = work / "proj_baremetal"
    for d in (p_init, p_new, p_bm):
        d.mkdir()

    assert_ok(run_xu(compiler, ["init", "proj_init"], cwd=p_init), "xu init")
    assert (p_init / "main.xu").is_file() and (p_init / "xu.xun").is_file()
    assert_ok(run_xu(compiler, ["new", "proj_new"], cwd=p_new), "xu new")
    assert (p_new / "main.xu").is_file() and (p_new / "xu.xun").is_file()
    assert_ok(run_xu(compiler, ["init", "--baremetal", "proj_bm"], cwd=p_bm), "xu init --baremetal")
    assert (p_bm / "main.xu").is_file() and (p_bm / "xu.xun").is_file() and (p_bm / "linker.ld").is_file()

    assert_ok(run_xu(compiler, ["check", str(p_init / "main.xu")], cwd=p_init), "xu check")
    assert_ok(run_xu(compiler, ["lint", str(p_init / "main.xu")], cwd=p_init), "xu lint")
    lj = run_xu(compiler, ["lint", "--diag-format=json", str(p_init / "main.xu")], cwd=p_init)
    assert_ok(lj, "xu lint --diag-format=json")
    assert json.loads(lj.stdout)["ok"] is True

    bad_src = work / "bad_borrow.xu"
    bad_src.write_text("@main\nfn main() {\n    $x := 1\n    r1 := $&x\n    r2 := $&x\n    *r1 = *r2\n}\n")
    cj = run_xu(compiler, ["check", "--diag-format=json", str(bad_src)], cwd=work)
    assert_fail(cj, "xu check bad_borrow")
    cjd = json.loads(cj.stdout)
    assert cjd["ok"] is False and cjd["error_count"] >= 1, cjd

    for flag in ([], ["--lint"]):
        ir = run_xu(compiler, ["introspect", *flag, str(p_init / "main.xu")], cwd=p_init)
        assert_ok(ir, f"xu introspect {' '.join(flag)}")
        json.loads(ir.stdout)

    # xu run with argument forwarding
    arg_src = work / "args_echo.xu"
    arg_src.write_text("@main\n#os\nfn main() int {\n    av := os.argv()\n    println(av[1] + \":\" + av[2])\n    << 0\n}\n")
    rr = run_xu(compiler, ["run", str(arg_src), "--", "hello", "xu"], cwd=work)
    assert_ok(rr, "xu run -- args")
    assert rr.stdout.strip() == "hello:xu", repr(rr.stdout)

    # xu build modes
    for mode, flags in (("default", []), ("no-opt", ["--no-opt"]), ("fast", ["--fast"]), ("dwarf", ["-g"])):
        out_bin = work / f"app_{mode}"
        br = run_xu(compiler, ["build", *flags, "-o", str(out_bin), str(p_init / "main.xu")], cwd=p_init)
        assert_ok(br, f"xu build {mode}")
        assert out_bin.is_file()

    # xu build --ic cold + warm + invalidation on const change
    ic_dir = work / "ic_proj"
    ic_cache = work / "ic_cache"
    (ic_dir / "src" / "helper").mkdir(parents=True)
    (ic_dir / "xu.xun").write_text("module: demo\nxu: 0.20.27\n")
    helper_xu = ic_dir / "src" / "helper" / "lib.xu"
    helper_tpl = (
        "@helper\npub const BASE = {base}\n"
        "pub fn heavy(n int) int {{\n"
        "    $acc := 0\n"
        "    for i in 0:n {{\n"
        "        $t := i * 17 + BASE\n"
        "        if (t & 1) == 0 {{ acc += t / 2 }} else {{ acc += t * 3 + 1 }}\n"
        "        acc = (acc ^ (t << 2)) % 1000003\n"
        "    }}\n"
        "    << acc\n"
        "}}\n"
    )
    helper_xu.write_text(helper_tpl.format(base=10))
    main_xu = ic_dir / "main.xu"
    main_xu.write_text("@main\n#helper\nfn main() int {\n    println(helper.heavy(100))\n    << 0\n}\n")
    ic_sep = ";" if os.name == "nt" else ":"
    ic_env = {"XUPATH": f"{ic_dir / 'src'}{ic_sep}{REPO_ROOT / 'src'}", "XU_CACHE_DIR": str(ic_cache)}

    outs = {}
    for label, flags in (("base", []), ("cold", ["--ic"]), ("warm", ["--ic"])):
        bpath = ic_dir / f"b_{label}"
        assert_ok(run_xu(compiler, ["build", *flags, "-o", str(bpath), str(main_xu)], cwd=ic_dir, extra_env=ic_env), f"ic {label}")
        outs[label] = subprocess.run([str(bpath)], capture_output=True, text=True, check=True).stdout.strip()
    assert outs["base"] == outs["cold"] == outs["warm"], outs

    helper_xu.write_text(helper_tpl.format(base=20))
    for label, flags in (("inv_ic", ["--ic"]), ("inv_noic", [])):
        bpath = ic_dir / f"b_{label}"
        assert_ok(run_xu(compiler, ["build", *flags, "-o", str(bpath), str(main_xu)], cwd=ic_dir, extra_env=ic_env), f"ic {label}")
        outs[label] = subprocess.run([str(bpath)], capture_output=True, text=True, check=True).stdout.strip()
    assert outs["inv_ic"] == outs["inv_noic"] and outs["inv_ic"] != outs["base"], outs

    # xu test: -list, -v, -run, --ic, directory mode
    tfile = p_init / "test.math.xu"
    tfile.write_text("@main\nfn test_add() {\n    assert(1 + 2 == 3)\n}\nfn test_mul() {\n    assert(2 * 3 == 6)\n}\n")
    tl = run_xu(compiler, ["test", "-list", str(tfile)], cwd=p_init)
    assert_ok(tl, "xu test -list")
    assert "test_add" in tl.stdout and "test_mul" in tl.stdout, tl.stdout

    tv = run_xu(compiler, ["test", "-v", str(tfile)], cwd=p_init)
    assert_ok(tv, "xu test -v")
    assert "PASS: test_add" in tv.stdout and "PASS: test_mul" in tv.stdout, tv.stdout

    tr = run_xu(compiler, ["test", "-v", "-run", "test_mul", str(tfile)], cwd=p_init)
    assert_ok(tr, "xu test -run")
    assert "PASS: test_mul" in tr.stdout and "PASS: test_add" not in tr.stdout, tr.stdout

    assert_ok(run_xu(compiler, ["test", "--ic", str(tfile)], cwd=p_init), "xu test --ic")
    tdr = run_xu(compiler, ["test", "-v", str(p_init)], cwd=p_init)
    assert_ok(tdr, "xu test <dir>")
    assert "PASS: test_add" in tdr.stdout and "PASS: test_mul" in tdr.stdout, tdr.stdout

    # xu cbind
    c_api = work / "c_api.xu"
    c_api.write_text('@main\nextern "C" {\n    fn c_abs(x c_int) c_int = "abs"\n}\nfn main() int { << 0 }\n')
    cb = run_xu(compiler, ["cbind", str(c_api)], cwd=work)
    assert_ok(cb, "xu cbind")
    assert "xu cbind" in cb.stdout, cb.stdout

    # xu install --offline on 0-dep project
    assert_ok(run_xu(compiler, ["install", "--offline", str(p_init)], cwd=p_init), "xu install --offline")
    print("PASS lifecycle, build modes, --ic invalidation, test, cbind, install", flush=True)


def check_sibling_tools(compiler: Path, work: Path) -> None:
    proj = work / "tools_proj"
    proj.mkdir()
    assert_ok(run_xu(compiler, ["init", "tools_proj"], cwd=proj), "init tools_proj")
    for skip_dir in ("vendor", "build", "target", "node_modules"):
        d = proj / skip_dir
        d.mkdir()
        (d / "hidden.xu").write_text(f"@hidden\npub fn leaked_{skip_dir}_fn() int {{ << 1 }}\n")

    # xu fmt
    f_chk = run_xu(compiler, ["fmt", "--check", str(proj / "main.xu")], cwd=proj)
    assert_ok(f_chk, "xu fmt --check")
    f_list = run_xu(compiler, ["fmt", "--list", str(proj)], cwd=proj)
    assert_ok(f_list, "xu fmt --list")
    for skip_dir in ("vendor", "build", "target", "node_modules"):
        assert f"{skip_dir}/hidden.xu" not in f_list.stdout, f_list.stdout

    sample_src = "@main\nfn main() { println(1) }\n"
    f1 = run_xu(compiler, ["fmt", "-"], inp=sample_src)
    assert_ok(f1, "xu fmt - pass1")
    f2 = run_xu(compiler, ["fmt", "-"], inp=f1.stdout)
    assert_ok(f2, "xu fmt - pass2")
    assert f1.stdout == f2.stdout, "xu fmt not idempotent"

    # xu doc
    for extra in ([], ["--html"], ["--public"]):
        dr = run_xu(compiler, ["doc", *extra, str(proj)], cwd=proj)
        assert_ok(dr, f"xu doc {' '.join(extra)}")
        for skip_dir in ("vendor", "build", "target", "node_modules"):
            assert f"leaked_{skip_dir}_fn" not in dr.stdout, f"xu doc leaked {skip_dir}"

    # xu map
    for extra in ([], ["--graph"]):
        mr = run_xu(compiler, ["map", *extra, str(proj)], cwd=proj)
        assert_ok(mr, f"xu map {' '.join(extra)}")
        for skip_dir in ("vendor", "build", "target", "node_modules"):
            assert f"leaked_{skip_dir}_fn" not in mr.stdout, f"xu map leaked {skip_dir}"

    # xu doctor
    assert_ok(run_xu(compiler, ["doctor", "--version"]), "xu doctor --version")
    assert_ok(run_xu(compiler, ["doctor"]), "xu doctor")

    # xu lsp minimal JSON-RPC initialize -> shutdown -> exit
    assert_ok(run_xu(compiler, ["lsp", "--version"]), "xu lsp --version")
    def lsp_msg(obj: dict) -> bytes:
        body = json.dumps(obj).encode("utf-8")
        return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
    lsp_in = (
        lsp_msg({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"capabilities": {}}})
        + lsp_msg({"jsonrpc": "2.0", "id": 2, "method": "shutdown", "params": None})
        + lsp_msg({"jsonrpc": "2.0", "method": "exit"})
    )
    lr = run_xu(compiler, ["lsp"], inp=lsp_in, timeout=20)
    assert_ok(lr, "xu lsp session")
    assert b"capabilities" in lr.stdout, lr.stdout[:200]

    # Version / help checks for remaining sibling tools
    for label, args in (
        ("xu desktop --version", ["desktop", "--version"]),
        ("xu phone --version", ["phone", "--version"]),
        ("xu phone doctor", ["phone", "doctor"]),
        ("xu native --version", ["native", "--version"]),
        ("xu native inspect --help", ["native", "inspect", "--help"]),
        ("xu xacp --version", ["xacp", "--version"]),
        ("xu xacp inspect --help", ["xacp", "inspect", "--help"]),
        ("xu update -V", ["update", "-V"]),
        ("xu up --help", ["up", "--help"]),
        ("xu setup -V", ["setup", "-V"]),
        ("xu setup --help", ["setup", "--help"]),
        ("xu debug --help", ["debug", "--help"]),
    ):
        assert_ok(run_xu(compiler, args), label)
    print("PASS all sibling product tools", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=default_xu_path())
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    if not compiler.is_file():
        print(f"ERROR: xu compiler not found: {compiler}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="xu_all_subcmds_") as td:
        work = Path(td)
        check_help_and_topics(compiler)
        check_metadata_and_completion(compiler)
        check_lifecycle_and_ic(compiler, work)
        check_sibling_tools(compiler, work)

    print("ALL SUBCOMMAND E2E CHECKS PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
