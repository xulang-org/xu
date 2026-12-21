#!/usr/bin/env python3
"""v0.18.9 audit regression suite: ast_cache concurrency, @pcc soundness, XUSCRIPT-2 sandbox, and cross-targets."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def default_xu_path() -> Path:
    exe = "xu.exe" if platform.system().lower().startswith("win") else "xu"
    return ROOT / "bin" / exe


def make_env(stdlib_root: Path | None = None, cache_dir: Path | None = None, verify_mir: bool = False) -> dict[str, str]:
    env = os.environ.copy()
    env["XU_ROOT"] = str(ROOT)
    env["XU_STDLIB_ROOT"] = str(stdlib_root or (ROOT / "src"))
    env["XUPATH"] = ""
    if cache_dir is not None:
        env["XU_CACHE"] = str(cache_dir)
    if verify_mir:
        env["XU_VERIFY_MIR"] = "1"
    else:
        env.pop("XU_VERIFY_MIR", None)
    return env


def test_ast_cache_concurrency(xu: Path, work: Path) -> None:
    cache_dir = work / "shared_cache"
    cache_dir.mkdir()
    alt_root = work / "alt_root"
    alt_root.mkdir()
    alt_src = alt_root / "src"
    try:
        alt_src.symlink_to(ROOT / "src", target_is_directory=True)
    except OSError:
        shutil.copytree(ROOT / "src", alt_src)

    src = work / "cache_probe.xu"
    src.write_text(
        '@main\n'
        '#strings\n'
        '#bytes\n'
        'fn main() int {\n'
        '    s := strings.to_upper(&"hello")\n'
        '    r := strings.repeat(&"ab", 3)\n'
        '    if s != "HELLO" || r != "ababab" { << 1 }\n'
        '    << 0\n'
        '}\n',
        encoding="utf-8",
    )

    def run_one(idx: int) -> tuple[int, str, str]:
        std = (ROOT / "src") if (idx % 2 == 0) else alt_src
        out = work / f"probe_{idx}"
        cmd = [str(xu), "build"]
        if idx % 3 == 0:
            cmd.append("--no-opt")
        cmd.extend([str(src), "-o", str(out)])
        proc = subprocess.run(cmd, capture_output=True, text=True, env=make_env(stdlib_root=std, cache_dir=cache_dir), timeout=90)
        return proc.returncode, proc.stdout, proc.stderr

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run_one, range(8)))

    for idx, (rc, out, err) in enumerate(results):
        if rc != 0:
            raise AssertionError(f"ast_cache concurrent build {idx} failed (rc={rc}):\n{out}\n{err}")
        if "ast_cache:" in out or "ast_cache:" in err:
            raise AssertionError(f"ast_cache error emitted on build {idx}:\n{out}\n{err}")
    print("PASS ast_cache_concurrency (8 parallel workers across dual stdlib roots)")


def test_pcc_soundness(xu: Path, work: Path) -> None:
    env = make_env()
    pos_src = work / "pcc_pos.xu"
    pos_bin = work / "pcc_pos_bin"
    cert_path = work / "pos.xupcc"
    pos_src.write_text(
        '@main\n'
        '@pcc\n'
        'pub fn bounded_sum(n int, d int) int {\n'
        '    if d == 0 || n <= 0 || n > 100 { << 0 }\n'
        '    $acc := 0\n'
        '    for i in 0:n {\n'
        '        acc += i / d\n'
        '    }\n'
        '    << acc\n'
        '}\n'
        'fn main() int {\n'
        '    << bounded_sum(10, 2) - 20\n'
        '}\n',
        encoding="utf-8",
    )
    p = subprocess.run(
        [str(xu), "build", "--release", f"--emit-pcc={cert_path}", str(pos_src), "-o", str(pos_bin)],
        capture_output=True, text=True, env=env, timeout=60,
    )
    if p.returncode != 0 or not cert_path.is_file() or cert_path.stat().st_size != 64:
        raise AssertionError(f"pcc positive build failed:\n{p.stdout}\n{p.stderr}")
    run_p = subprocess.run([str(pos_bin)], capture_output=True, text=True, timeout=30)
    if run_p.returncode != 0:
        raise AssertionError(f"pcc positive binary failed rc={run_p.returncode}")

    neg_cases = [
        (
            "multi_def_branch_trap",
            '@main\n@pcc\npub fn bad_branch(y int) int {\n'
            '    $k := 1\n'
            '    if y > 0 { k = 0 }\n'
            '    if k == 0 { println("esc") }\n'
            '    << k\n'
            '}\nfn main() int { << bad_branch(1) }\n',
        ),
        (
            "multi_def_div_zero",
            '@main\n@pcc\npub fn bad_div(x int, y int) int {\n'
            '    $d := 1\n'
            '    if y > 0 { d = 0 }\n'
            '    << x / d\n'
            '}\nfn main() int { << bad_div(10, 1) }\n',
        ),
        (
            "loop_non_carried_add_expr",
            '@main\n@pcc\npub fn inf_expr(x int, n int) int {\n'
            '    while (x + 1) < n { }\n'
            '    << x\n'
            '}\nfn main() int { << inf_expr(10, 5) }\n',
        ),
        (
            "loop_wrong_direction",
            '@main\n@pcc\npub fn inf_dir(x int) int {\n'
            '    $i := x\n'
            '    while i >= 0 { i += 1 }\n'
            '    << i\n'
            '}\nfn main() int { << inf_dir(-1) }\n',
        ),
        (
            "loop_signed_shr",
            '@main\n@pcc\npub fn inf_shr(x int) int {\n'
            '    $i := x\n'
            '    while i != 0 { i = i >> 1 }\n'
            '    << i\n'
            '}\nfn main() int { << inf_shr(0) }\n',
        ),
        (
            "pred_local_clobbered_before_div",
            '@main\n@pcc\npub fn clobber_div(a int) int {\n'
            '    $x := a\n'
            '    t := x\n'
            '    x = 0\n'
            '    if t != 0 { << 10 / x }\n'
            '    << 0\n'
            '}\nfn main() int { << clobber_div(0) }\n',
        ),
    ]
    for name, code in neg_cases:
        nsrc = work / f"pcc_neg_{name}.xu"
        nbin = work / f"pcc_neg_{name}_bin"
        nsrc.write_text(code, encoding="utf-8")
        r = subprocess.run(
            [str(xu), "build", "--release", str(nsrc), "-o", str(nbin)],
            capture_output=True, text=True, env=env, timeout=60,
        )
        if r.returncode == 0:
            raise AssertionError(f"pcc negative case '{name}' unexpectedly compiled!")
        if "@pcc proof failed" not in r.stderr and "@pcc proof failed" not in r.stdout:
            raise AssertionError(f"pcc negative case '{name}' failed without @pcc proof diagnostic:\n{r.stdout}\n{r.stderr}")
    print(f"PASS pcc_soundness (1 positive + {len(neg_cases)} negative cases)")


def test_xuscript_and_pcc_gates(xu: Path, work: Path) -> None:
    gate_src = work / "script_gate_audit.xu"
    gate_bin = work / "script_gate_audit"
    gate_src.write_text(
        '@main\n'
        'bc #script/bytecode\n'
        'sc #script/compiler\n'
        'vm #script/vm\n'
        'pcc #script/pcc\n'
        'fn expect_hot_swap_err(inst $&vm.Instance, cand bc.Module, abi &vm.AbiContract) bool {\n'
        '    _ := inst.hot_swap_verified(cand, abi) >>> (err) {\n'
        '        _ := err\n'
        '        << true\n'
        '    }\n'
        '    << false\n'
        '}\n'
        'fn expect_rollback_err(inst $&vm.Instance) bool {\n'
        '    _ := inst.rollback_generation(false) >>> (err) {\n'
        '        _ := err\n'
        '        << true\n'
        '    }\n'
        '    << false\n'
        '}\n'
        'fn expect_decode_err(bundle &string, idx int) bool {\n'
        '    _ := pcc.decode_cert_at(bundle, idx) >>> (err) {\n'
        '        _ := err\n'
        '        << true\n'
        '    }\n'
        '    << false\n'
        '}\n'
        'fn expect_verify_err(cert &pcc.ProofCert, name &string, pol &pcc.GatePolicy) bool {\n'
        '    _ := pcc.verify_cert_for_fn(cert, name, pol) >>> (err) {\n'
        '        _ := err\n'
        '        << true\n'
        '    }\n'
        '    << false\n'
        '}\n'
        'fn run() int {\n'
        '    schema := "{\\"profile\\":\\"xu-agent-v2\\",\\"module\\":\\"audit/mod\\",\\"class\\":\\"Agent\\"," +\n'
        '        "\\"fields\\":[{\\"id\\":1,\\"name\\":\\"x\\",\\"type\\":\\"f64\\",\\"default\\":0.0}]}"\n'
        '    src_ext := "@audit/mod\\nstruct Agent { x f64 }\\n" +\n'
        '        "pub fn (self $&Agent) tick(a f64, b f64) f64 {\\n" +\n'
        '        "    self.x = host_call(7, a) + b\\n" +\n'
        '        "    << self.x\\n}\\n"\n'
        '    src_pure := "@audit/mod\\nstruct Agent { x f64 }\\n" +\n'
        '        "pub fn (self $&Agent) tick(a f64, b f64) f64 {\\n" +\n'
        '        "    << a + b\\n}\\n"\n'
        '    m_ext := sc.compile(src_ext, schema + "", "ext.xus") >>>\n'
        '    m_pure := sc.compile(src_pure, schema + "", "pure.xus") >>>\n'
        '    $inst := vm.instantiate(m_ext.clone() >>>) >>>\n'
        '    $abi := vm.default_abi_contract()\n'
        '    _ := inst.hot_swap_verified(m_pure.clone() >>>, &abi) >>>\n'
        '    _ := inst.set_sandbox_policy(bc.fail_closed_policy()) >>>\n'
        '    // 1) Permissive AbiContract must NOT bypass active instance.sandbox_policy.\n'
        '    $perm_abi := vm.default_abi_contract()\n'
        '    perm_abi.enforce_capabilities = true\n'
        '    perm_abi.capabilities = bc.unrestricted_policy()\n'
        '    if !expect_hot_swap_err($&inst, m_ext.clone() >>>, &perm_abi) { << 10 }\n'
        '    // 2) Rollback into privileged prior generation under active sandbox MUST fail.\n'
        '    if !expect_rollback_err($&inst) { << 11 }\n'
        '    // 3) Tight fuel mem_bytes quota must reject hot-swap to module exceeding quota.\n'
        '    inst.clear_sandbox_policy()\n'
        '    _ := inst.set_fuel_quota(vm.strict_fuel(1000, 16, 0, 0)) >>>\n'
        '    if !expect_hot_swap_err($&inst, m_pure.clone() >>>, &abi) { << 14 }\n'
        '    // 4) PCC decode_cert_at large-index overflow & negative step_cost checks.\n'
        '    dummy_bundle := "0000000000000000000000000000000000000000000000000000000000000000"\n'
        '    if !expect_decode_err(&dummy_bundle, 1 << 58) { << 15 }\n'
        '    $tlo := 0\n'
        '    $thi := 0\n'
        '    lh := pcc.hash_fn_name(&"bad_fn")\n'
        '    pcc.compute_cert_tags(1, pcc.PCC_ALL_PROVEN, 0, 0, -5, lh, 123, $&tlo, $&thi)\n'
        '    neg_cert := pcc.ProofCert{version: 1, proof_mask: pcc.PCC_ALL_PROVEN, cap_mask: 0, nparams: 0, ret_ty: 0, max_steps: -5, label_hash: lh, mir_hash: 123, tag_lo: tlo, tag_hi: thi}\n'
        '    pol := pcc.strict_gate_policy(100)\n'
        '    if !expect_verify_err(&neg_cert, &"bad_fn", &pol) { << 16 }\n'
        '    println("PASS xuscript_and_pcc_gates")\n'
        '    << 0\n'
        '}\n'
        'fn main() int {\n'
        '    << run() >>> (err) {\n'
        '        eprintln(err.msg())\n'
        '        << 1\n'
        '    }\n'
        '}\n',
        encoding="utf-8",
    )
    env = make_env()
    b = subprocess.run([str(xu), "build", str(gate_src), "-o", str(gate_bin)], capture_output=True, text=True, env=env, timeout=90)
    if b.returncode != 0:
        raise AssertionError(f"script_gate_audit build failed:\n{b.stdout}\n{b.stderr}")
    r = subprocess.run([str(gate_bin)], capture_output=True, text=True, env=env, timeout=30)
    if r.returncode != 0 or "PASS xuscript_and_pcc_gates" not in r.stdout:
        raise AssertionError(f"script_gate_audit run failed (rc={r.returncode}):\n{r.stdout}\n{r.stderr}")
    print("PASS xuscript_and_pcc_gates")


def test_cross_targets_mir(xu: Path, work: Path) -> None:
    ops = work / "cross_ops.xu"
    ops.write_text(
        '@main\n'
        'fn bswap_test(b &[]u8, i int) int {\n'
        '    << (int(b[i]) << 24) | (int(b[i + 1]) << 16) | (int(b[i + 2]) << 8) | int(b[i + 3])\n'
        '}\n'
        'fn rotr_test(x u32) u32 {\n'
        '    << (x >> 7) | (x << 25)\n'
        '}\n'
        'fn rotr64_test(x u64) u64 {\n'
        '    << (x >> 13) | (x << 51)\n'
        '}\n'
        'fn divc_test(x int) int {\n'
        '    << x / 10 + x % 7\n'
        '}\n'
        'fn main() int {\n'
        '    $b := []u8{}\n'
        '    b.push(1)\n'
        '    b.push(2)\n'
        '    b.push(3)\n'
        '    b.push(4)\n'
        '    << bswap_test(&b, 0) + int(rotr_test(0x12345678)) + int(rotr64_test(0x123456789abcdef0)) + divc_test(12345)\n'
        '}\n',
        encoding="utf-8",
    )
    env = make_env(verify_mir=True)
    for tgt in ("macos-arm64", "linux-x64", "linux-riscv64", "linux-loongarch64", "wasm32-wasi"):
        out = work / f"cross_{tgt}"
        p = subprocess.run([str(xu), "build", str(ops), "--target", tgt, "-o", str(out)], capture_output=True, text=True, env=env, timeout=90)
        if p.returncode != 0:
            raise AssertionError(f"cross compile {tgt} with XU_VERIFY_MIR=1 failed:\n{p.stdout}\n{p.stderr}")
    node = shutil.which("node")
    if node:
        wasi_out = work / "cross_wasm32-wasi"
        vn = subprocess.run(
            [node, "-e", "const fs=require('fs'),a=require('assert');a.ok(WebAssembly.validate(fs.readFileSync(process.argv[1])));", str(wasi_out)],
            capture_output=True, text=True, timeout=30,
        )
        if vn.returncode != 0:
            raise AssertionError(f"wasm32-wasi WebAssembly.validate failed:\n{vn.stdout}\n{vn.stderr}")
    print("PASS cross_targets_mir (5 targets with XU_VERIFY_MIR=1)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xu", default=str(default_xu_path()))
    args = parser.parse_args()
    xu = Path(args.xu).resolve()
    if not xu.is_file():
        raise SystemExit(f"missing compiler binary: {xu}")

    with tempfile.TemporaryDirectory(prefix="xu-audit-v0189-") as td:
        work = Path(td)
        test_ast_cache_concurrency(xu, work)
        test_pcc_soundness(xu, work)
        test_xuscript_and_pcc_gates(xu, work)
        test_cross_targets_mir(xu, work)

    print("ALL v0.18.9 AUDIT REGRESSION CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
