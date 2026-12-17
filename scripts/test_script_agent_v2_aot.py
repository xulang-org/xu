#!/usr/bin/env python3
"""End-to-end verification gate for Xu `#script/{bytecode,compiler,vm,aot}` 10 unified capabilities.

Verifies XUSCRIPT-2 binary round-trip, [N]f64 bounded vectors, 60-bit deterministic PRNG bit-exact
parity across VM / Static-Xu AOT / Native C99 AOT, HotSpot tiered VM->AOT promotion, verified
atomic hot-swap + generational rollback back into AOT, and AOT_ERR_DEOPT_VM (-9) dynamic bailout.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def native_target() -> str:
    system = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}[platform.system()]
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}[platform.machine().lower()]
    return f"{system}-{arch}"


GEN_XU = r'''@main
bc #script/bytecode
sc #script/compiler
aot #script/aot
#os

fn run() int {
    src := "@agent/kernel\n" +
        "struct AgentKernel {\n" +
        "    score f64\n" +
        "    w [4]f64\n" +
        "    x [4]f64\n" +
        "}\n" +
        "pub fn (self $&AgentKernel) tick(alpha f64, host_mode f64) f64 {\n" +
        "    vec_fill(self.x, alpha)\n" +
        "    $i := 0.0\n" +
        "    while i < vec_len(self.w) {\n" +
        "        r := rand_f64()\n" +
        "        self.w[i] = self.w[i] * 0.9 + (r - 0.5) * alpha\n" +
        "        i = i + 1.0\n" +
        "    }\n" +
        "    if host_mode > 0.5 {\n" +
        "        h := host_call(808, alpha)\n" +
        "        self.score = self.score + h\n" +
        "        << self.score\n" +
        "    }\n" +
        "    d := vec_dot(self.w, self.x) + vec_min(self.w) + vec_max(self.w) + vec_norm(self.w)\n" +
        "    self.score = self.score * 0.5 + d\n" +
        "    if self.score > 1.5 { emit_signal(\"spike\", self.score) }\n" +
        "    << self.score\n" +
        "}\n" +
        "pub fn (self $&AgentKernel) on_probe(idx f64) f64 {\n" +
        "    << self.w[idx]\n" +
        "}\n" +
        "pub fn (self $&AgentKernel) bg_coro(seed f64) f64 {\n" +
        "    self.score = seed\n" +
        "    yield_frame()\n" +
        "    << self.score\n" +
        "}\n"
    schema := "{\"profile\":\"xu-agent-v2\",\"module\":\"agent/kernel\",\"class\":\"AgentKernel\"," +
        "\"fields\":[{\"id\":1,\"name\":\"score\",\"type\":\"f64\",\"default\":0.25}]," +
        "\"vectors\":[{\"id\":10,\"name\":\"w\",\"len\":4,\"default\":0.5},{\"id\":11,\"name\":\"x\",\"len\":4,\"default\":0.0}]," +
        "\"signals\":[{\"id\":7,\"name\":\"spike\"}]," +
        "\"handlers\":[{\"id\":20,\"name\":\"on_probe\"}]," +
        "\"coroutines\":[{\"id\":30,\"name\":\"bg_coro\"}]}"

    src_v2 := "@agent/kernel\n" +
        "struct AgentKernel {\n" +
        "    score f64\n" +
        "    w [4]f64\n" +
        "    x [4]f64\n" +
        "}\n" +
        "pub fn (self $&AgentKernel) tick(alpha f64, host_mode f64) f64 {\n" +
        "    self.score = self.score + 50.0 + alpha * 0.0 + host_mode * 0.0\n" +
        "    << self.score\n" +
        "}\n" +
        "pub fn (self $&AgentKernel) on_probe(idx f64) f64 {\n" +
        "    << self.w[idx]\n" +
        "}\n"
    schema_v2 := "{\"profile\":\"xu-agent-v2\",\"module\":\"agent/kernel\",\"class\":\"AgentKernel\"," +
        "\"fields\":[{\"id\":1,\"name\":\"score\",\"type\":\"f64\",\"default\":0.25}]," +
        "\"vectors\":[{\"id\":10,\"name\":\"w\",\"len\":4,\"default\":0.5},{\"id\":11,\"name\":\"x\",\"len\":4,\"default\":0.0}]," +
        "\"signals\":[{\"id\":7,\"name\":\"spike\"}]," +
        "\"handlers\":[{\"id\":20,\"name\":\"on_probe\"}]}"

    prog := sc.compile(src, schema, "kernel.xus") >>>
    prog2 := sc.compile(src_v2, schema_v2, "kernel_v2.xus") >>>
    os.write("kernel.xubc2", prog.encode_v2() >>>) >>>
    os.write("kernel_v2.xubc2", prog2.encode_v2() >>>) >>>

    bundle := aot.compile_aot(&prog, "agent_kernel_native", "ak_") >>>
    os.write("kernel.c", bundle.c_source) >>>
    os.write("native.json", bundle.manifest_json) >>>
    os.write("runner/dual.xu", "@\"example/agent_aot_gate/runner\"\n" + bundle.wrapper_xu) >>>
    os.write("runner/static.xu", "@\"example/agent_aot_gate/runner\"\n" + bundle.static_xu) >>>
    << 0
}
fn main() int {
    << run() >>> (err) {
        eprintln(err.msg())
        << 1
    }
}
'''


CHECK_GATE_XU = r'''@main
bc #script/bytecode
vm #script/vm
runner #"example/agent_aot_gate/runner"
#math
#os

fn near(a f64, b f64) bool { << math.abs(a - b) < 1e-12 }

fn expect_exec_err(r $&runner.DualTrackRunner, a f64, b f64) bool {
    _ := r.execute(a, b, 4096, 100000.0) >>> (err) {
        _ := err
        << true
    }
    << false
}

fn expect_handler_err(r $&runner.DualTrackRunner, id int, idx f64) bool {
    _ := r.invoke_handler(id, idx, 1024, 10000.0) >>> (err) {
        _ := err
        << true
    }
    << false
}

fn run() int {
    raw := os.read("kernel.xubc2") >>>
    raw2 := os.read("kernel_v2.xubc2") >>>
    mod_vm := bc.decode(&raw) >>>
    mod_aot := bc.decode(&raw) >>>
    mod_tier := bc.decode(&raw) >>>
    mod_v2 := bc.decode(&raw2) >>>

    $v_inst := vm.instantiate(mod_vm) >>>
    $a_inst := runner.new_dual_track(mod_aot) >>>
    assert(a_inst.is_aot())

    // 1. Bit-exact 60-bit PRNG + [4]f64 Vector + Signal parity across VM, Native C99 AOT, and Static-Xu AOT.
    v_inst.set_seed(777777)
    a_inst.set_seed(777777)
    $s_state := [0.25, 0.5, 0.5, 0.5, 0.5, 0.0, 0.0, 0.0, 0.0]
    $s_rng := 777777

    for step in 0:40 {
        alpha := 0.35 + f64(step % 5) * 0.15
        $s_ids := []int{}
        $s_vals := []f64{}
        rv := v_inst.execute(alpha, 0.0, 4096, 100000.0) >>>
        ra := a_inst.execute(alpha, 0.0, 4096, 100000.0) >>>
        rs := runner.ak_run_agent(0, alpha, 0.0, 4096, 100000.0, $&s_state, $&s_ids, $&s_vals, $&s_rng) >>>
        assert(near(rv, ra) && near(rv, rs))
        assert(v_inst.seed() == a_inst.seed() && v_inst.seed() == s_rng)
        for k in 0:4 {
            vw := v_inst.vector_at(10, k) >>>
            aw := a_inst.vector_at(10, k) >>>
            assert(near(vw, aw) && near(vw, s_state[1 + k]))
        }
    }
    sv := v_inst.drain_signals() >>>
    sa := a_inst.drain_signals() >>>
    assert(sv.len == sa.len)

    // Vector bounds check (-10) parity & rollback in C99 AOT.
    assert(near(a_inst.invoke_handler(20, 2.0, 1024, 10000.0) >>>, v_inst.vector_at(10, 2) >>>))
    assert(expect_handler_err($&a_inst, 20, 4.0))
    assert(expect_handler_err($&a_inst, 20, -1.0))

    // 2. HotSpot Tiered Dual-Track Promotion (VM -> Native C99 AOT once hotness >= 25).
    $t_inst := runner.new_tiered_dual_track(mod_tier, 25) >>>
    assert(!t_inst.is_aot() && t_inst.promotions() == 0)
    t_inst.set_seed(12345)
    $ref_vm := vm.instantiate(bc.decode(&raw) >>>) >>>
    ref_vm.set_seed(12345)
    for k in 0:10 {
        rt := t_inst.execute(0.5, 0.0, 4096, 100000.0) >>>
        rr := ref_vm.execute(0.5, 0.0, 4096, 100000.0) >>>
        assert(near(rt, rr))
    }
    assert(t_inst.is_aot() && t_inst.promotions() == 1)
    assert(near(t_inst.state(1) >>>, ref_vm.state(1) >>>) && t_inst.seed() == ref_vm.seed())

    // 3. Verified Hot-Swap from AOT -> VM v2, then Generational Rollback restoring AOT.
    contract := vm.default_abi_contract()
    assert(a_inst.hot_swap_verified(mod_v2, &contract) >>> == 1)
    assert(!a_inst.is_aot() && a_inst.epoch() == 2)
    pre_s := a_inst.state(1) >>>
    assert(near(a_inst.execute(0.0, 0.0, 1024, 100000.0) >>>, pre_s + 50.0))
    assert(a_inst.rollback_generation(true) >>> == 0)
    assert(a_inst.is_aot() && a_inst.epoch() == 3 && near(a_inst.state(1) >>>, pre_s + 50.0))

    // 4. Dynamic Deoptimization (AOT_ERR_DEOPT_VM = -9) when conditional CALL_HOST branch is taken.
    $deopt_runner := runner.new_dual_track(bc.decode(&raw) >>>) >>>
    assert(deopt_runner.is_aot() && deopt_runner.deopts() == 0)
    assert(expect_exec_err($&deopt_runner, 0.5, 1.0))
    assert(!deopt_runner.is_aot() && deopt_runner.deopts() == 1 && near(deopt_runner.state(1) >>>, 0.25))
    tape := [vm.HostTapeEntry{callsite: 0, fn_id: 808, argc: 1, arg0: 0.5, result: 99.75}]
    vmut := deopt_runner.vm_mut() >>>
    vmut.begin_replay_tape(42, &tape)
    res_deopt := deopt_runner.execute(0.5, 1.0, 4096, 100000.0) >>>
    assert(near(res_deopt, 100.0))

    println("PASS: script agent-v2 AOT gate verified ([N]f64 vectors, 60-bit PRNG, Tiered VM->AOT, Hot-Swap->AOT rollback, -9 deopt)")
    << 0
}
fn main() int {
    << run() >>> (err) {
        eprintln(err.msg())
        << 1
    }
}
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xu", default=str(ROOT / "bin/xu"))
    args = parser.parse_args()
    xu_bin = str(Path(args.xu).resolve())
    host = native_target()
    exe_ext = ".exe" if os.name == "nt" else ""
    env = dict(os.environ)
    env["XU_ROOT"] = str(ROOT)
    env["XU_STDLIB_ROOT"] = str(ROOT / "src")
    env["XUPATH"] = ""

    with tempfile.TemporaryDirectory(prefix="xu-script-agent-aot-") as tmp:
        work = Path(tmp)
        (work / "runner").mkdir()
        (work / "gen.xu").write_text(GEN_XU, encoding="utf-8", newline="\n")
        gen_bin = work / ("gen_tool" + exe_ext)
        subprocess.run([xu_bin, "build", str(work / "gen.xu"), "-o", str(gen_bin)], cwd=work, env=env, check=True)
        subprocess.run([str(gen_bin)], cwd=work, env=env, check=True)

        (work / "xu.xun").write_text(
            "module: example/agent_aot_gate\n"
            "version: !ver 0.1.0\n"
            "xu: !ver 0.18.9\n"
            "native:\n"
            "  agent_kernel_native: file:./agent_kernel.xulib\n",
            encoding="utf-8",
            newline="\n",
        )
        subprocess.run(
            [xu_bin, "native", "compile", "--manifest", str(work / "native.json"),
             "--target", host, "-o", str(work / "agent_kernel.a"), "-O3", str(work / "kernel.c")],
            cwd=work, env=env, check=True,
        )
        subprocess.run(
            [xu_bin, "native", "pack", "--manifest", str(work / "native.json"),
             "--slice", f"{host}={work / 'agent_kernel.a'}", "-o", str(work / "agent_kernel.xulib")],
            cwd=work, env=env, check=True,
        )
        (work / "check_gate.xu").write_text(CHECK_GATE_XU, encoding="utf-8", newline="\n")
        gate_bin = work / ("check_gate" + exe_ext)
        subprocess.run([xu_bin, "build", "--release", str(work / "check_gate.xu"), "-o", str(gate_bin)],
                       cwd=work, env=env, check=True)
        subprocess.run([str(gate_bin)], cwd=work, env=env, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
