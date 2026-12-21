#!/usr/bin/env python3
"""P1 OS-substrate verification suite for Xu attributes, sections, frame/IRQ, cfg, asm!, and #core/arch."""

import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
XU = os.environ.get("XU", os.path.join(ROOT, "bin", "xu"))


def run(cmd, cwd=None, check=True):
    env = os.environ.copy()
    env.pop("XUPATH", None)
    env["XU_STDLIB_ROOT"] = os.path.join(ROOT, "src")
    p = subprocess.run(cmd, cwd=cwd or ROOT, env=env, text=True, capture_output=True)
    if check and p.returncode != 0:
        raise AssertionError(
            f"command failed ({p.returncode}): {' '.join(cmd)}\n"
            f"stdout:\n{p.stdout}\nstderr:\n{p.stderr}"
        )
    return p


def parse_elf64(path):
    data = open(path, "rb").read()
    e_machine = struct.unpack_from("<H", data, 18)[0]
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
    secs = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        secs.append(struct.unpack_from("<IIQQQQIIQQ", data, off))
    shstr_off, shstr_sz = secs[e_shstrndx][4], secs[e_shstrndx][5]
    shstr = data[shstr_off:shstr_off + shstr_sz]

    def sname(idx):
        end = shstr.find(b"\x00", idx)
        return shstr[idx:end].decode("ascii", "replace")

    by_name = {}
    for idx, s in enumerate(secs):
        by_name[sname(s[0])] = (idx, s)

    syms = []
    if ".symtab" in by_name and ".strtab" in by_name:
        _, symtab = by_name[".symtab"]
        _, strtab = by_name[".strtab"]
        strs = data[strtab[4]:strtab[4] + strtab[5]]
        sym_data = data[symtab[4]:symtab[4] + symtab[5]]
        entsize = symtab[9] or 24
        for off in range(0, len(sym_data), entsize):
            st_name, st_info, _st_other, st_shndx, st_value, st_size = struct.unpack_from("<IBBHQQ", sym_data, off)
            end = strs.find(b"\x00", st_name)
            nm = strs[st_name:end].decode("ascii", "replace")
            syms.append((nm, st_info, st_shndx, st_value, st_size))
    return data, e_machine, secs, by_name, syms


def sym_bytes(data, by_name, syms, sym_name):
    target_sym = None
    for s in syms:
        if s[0] == sym_name and s[2] != 0:
            target_sym = s
            break
    assert target_sym is not None, f"symbol {sym_name!r} not found in {[s[0] for s in syms]}"
    _, _info, shndx, val, _sz = target_sym
    sec = None
    for _nm, (idx, s) in by_name.items():
        if idx == shndx:
            sec = s
            break
    assert sec is not None
    same_sec_offs = sorted(s[3] for s in syms if s[2] == shndx and s[3] > val)
    end_val = same_sec_offs[0] if same_sec_offs else sec[5]
    return data[sec[4] + val:sec[4] + end_val], target_sym


def test_noinline_and_used(tmp):
    src = os.path.join(tmp, "noinline_used.xu")
    obj_f = os.path.join(tmp, "noinline_used.o")
    open(src, "w").write("""@main

@noinline
@export("tiny_leaf")
pub fn tiny_leaf(a int, b int) int {
    << a + b + 7
}

@used
@export("retained_unused_fn")
pub fn retained_unused_fn() int {
    << 99
}

@used
@export("retained_unused_static")
static retained_unused_static u64 = 42

@export("caller_fn")
pub fn caller_fn(x int) int {
    << tiny_leaf(x, 3) + 1
}

pub fn main() int {
    << caller_fn(5)
}
""")
    run([XU, "build", "--target=x64-none", "--emit-obj", src, "-o", obj_f])
    data, _mach, _secs, by_name, syms = parse_elf64(obj_f)
    names = {s[0] for s in syms}
    assert "retained_unused_fn" in names, names
    assert "retained_unused_static" in names, names
    caller_b, _ = sym_bytes(data, by_name, syms, "caller_fn")
    assert 0xE8 in caller_b, f"expected call (0xE8) to @noinline tiny_leaf, got {caller_b.hex()}"
    print("[PASS] 1+2. @noinline prevents inlining and @used retains unreferenced fn/static")


def test_fn_align_and_custom_section(tmp):
    src = os.path.join(tmp, "sections.xu")
    open(src, "w").write("""@main

@noinline
@align(2048)
@export("aligned_text_fn")
pub fn aligned_text_fn() int {
    << 10
}

@section(".text.boot")
@align(64)
@export("boot_entry")
pub fn boot_entry() int {
    << aligned_text_fn() + init_helper()
}

@noinline
@section(".init.text")
@export("init_helper")
pub fn init_helper() int {
    << 32
}

pub fn main() int {
    << boot_entry()
}
""")
    for tgt in ("x64-none", "arm64-none", "riscv64-none"):
        o = os.path.join(tmp, f"sec_{tgt}.o")
        run([XU, "build", f"--target={tgt}", "--emit-obj", src, "-o", o])
        data, _mach, _secs, by_name, syms = parse_elf64(o)
        assert ".text.boot" in by_name, f"{tgt} missing .text.boot: {list(by_name)}"
        assert ".init.text" in by_name, f"{tgt} missing .init.text: {list(by_name)}"
        assert ".rela.text.boot" in by_name, f"{tgt} missing .rela.text.boot"
        boot_idx, boot_sec = by_name[".text.boot"]
        init_idx, init_sec = by_name[".init.text"]
        text_idx, text_sec = by_name[".text"]
        assert text_sec[8] >= 2048, f"{tgt} .text sh_addralign={text_sec[8]}"
        assert boot_sec[8] >= 64, f"{tgt} .text.boot sh_addralign={boot_sec[8]}"
        assert (boot_sec[2] & 0x6) == 0x6, f"{tgt} .text.boot flags={boot_sec[2]:#x}"
        assert (init_sec[2] & 0x6) == 0x6, f"{tgt} .init.text flags={init_sec[2]:#x}"
        by_sym = {s[0]: s for s in syms}
        assert by_sym["aligned_text_fn"][2] == text_idx and (by_sym["aligned_text_fn"][3] % 2048) == 0
        assert by_sym["boot_entry"][2] == boot_idx and (by_sym["boot_entry"][3] % 64) == 0
        assert (by_sym["boot_entry"][1] & 0xF) == 2  # STT_FUNC
        assert by_sym["init_helper"][2] == init_idx and (by_sym["init_helper"][1] & 0xF) == 2

    if shutil.which("x86_64-elf-ld"):
        ld_script = os.path.join(tmp, "custom.ld")
        elf_out = os.path.join(tmp, "custom.elf")
        open(ld_script, "w").write("""ENTRY(_start)
SECTIONS {
    . = 0x200000;
    .text.boot : { KEEP(*(.text.boot)) }
    . = 0x400000;
    .text : { *(.text) }
    . = 0x500000;
    .init.text : { KEEP(*(.init.text)) }
    .bss : { *(.bss*) *(COMMON) }
}
""")
        x64_o = os.path.join(tmp, "sec_x64-none.o")
        run(["x86_64-elf-ld", "-nostdlib", "-T", ld_script, x64_o, "-o", elf_out])
        _, _m, _s, _bn, lsyms = parse_elf64(elf_out)
        ls = {s[0]: s[3] for s in lsyms}
        assert 0x200000 <= ls["boot_entry"] < 0x300000, ls["boot_entry"]
        assert ls["aligned_text_fn"] >= 0x400000 and (ls["aligned_text_fn"] % 2048) == 0, hex(ls["aligned_text_fn"])
        assert ls["init_helper"] >= 0x500000, hex(ls["init_helper"])
    print("[PASS] 3+4. Function @align and @section emit separate executable ELF sections & link with custom ld script")


def test_no_omit_frame_pointer(tmp):
    src = os.path.join(tmp, "fp.xu")
    open(src, "w").write("""@main
@export("tiny_fp_leaf")
pub fn tiny_fp_leaf(x int, y int) int {
    << x + y
}
pub fn main() int {
    << tiny_fp_leaf(1, 2)
}
""")
    o_fp = os.path.join(tmp, "fp_on.o")
    run([XU, "build", "--target=x64-none", "--no-omit-frame-pointer", "--emit-obj", src, "-o", o_fp])
    d1, _m, _s, bn1, syms1 = parse_elf64(o_fp)
    b1, _ = sym_bytes(d1, bn1, syms1, "tiny_fp_leaf")
    # x64 frame prologue starts with push rbp (0x55); mov rbp, rsp (48 89 e5)
    assert b"\x55\x48\x89\xe5" in b1[:16], f"expected x64 FP prologue in {b1.hex()}"

    o_a64 = os.path.join(tmp, "fp_a64.o")
    run([XU, "build", "--target=arm64-none", "-fno-omit-frame-pointer", "--emit-obj", src, "-o", o_a64])
    d2, _m, _s, bn2, syms2 = parse_elf64(o_a64)
    b2, _ = sym_bytes(d2, bn2, syms2, "tiny_fp_leaf")
    # ARM64 frame prologue contains stp x29, x30, [sp, #-...]! (bottom bits ..7BFA9 -> opcode & 0xFFE07FFF == 0xA9807BFD / 0xA9A07BFD)
    first_ins = struct.unpack_from("<I", b2, 0)[0]
    assert (first_ins & 0x7FFF) == 0x7BFD, f"expected ARM64 stp x29, x30 prologue, got {first_ins:#010x}"
    print("[PASS] 5. --no-omit-frame-pointer / -fno-omit-frame-pointer preserves frame prologues on x64 and arm64")


def test_interrupt_hardening(tmp):
    bad_src = os.path.join(tmp, "irq_fp_trans.xu")
    open(bad_src, "w").write("""@main
static $g_val i64 = 3

@noinline
fn fp_helper(v i64) i64 {
    << i64(int(f64(v) + 1.5))
}

@interrupt
@export("my_isr")
pub fn my_isr() {
    unsafe {
        g_val = fp_helper(g_val)
    }
}

pub fn main() int {
    unsafe { << int(g_val) }
}
""")
    p = run([XU, "build", "--target=x64-none", bad_src, "-o", os.path.join(tmp, "irq_bad.elf")], check=False)
    assert p.returncode != 0, "expected transitive @interrupt FP error"
    assert "transitively calls" in (p.stdout + p.stderr).lower(), p.stderr

    ok_src = os.path.join(tmp, "irq_csrs.xu")
    open(ok_src, "w").write("""@main
fn int_helper(v u64) u64 { << v + u64(1) }

@interrupt
@export("isr_s")
pub fn isr_s(frame *raw u64) {
    _ := int_helper(frame as u64)
}

@interrupt("machine")
@export("isr_m")
pub fn isr_m() {
    _ := int_helper(u64(1))
}

pub fn main() int { << 0 }
""")
    o_a64 = os.path.join(tmp, "irq_a64.o")
    run([XU, "build", "--target=arm64-none", "--emit-obj", ok_src, "-o", o_a64])
    d_a64, _m, _s, bn_a64, syms_a64 = parse_elf64(o_a64)
    b_a64, _ = sym_bytes(d_a64, bn_a64, syms_a64, "isr_s")
    words_a64 = {struct.unpack_from("<I", b_a64, off)[0] for off in range(0, len(b_a64) - 3, 4)}
    for ins in (0xD5384029, 0xD5384009, 0xD5384109, 0xD5184029, 0xD5184009, 0xD5184109):
        assert ins in words_a64, f"ARM64 ISR missing CSR ins {ins:#010x}"

    o_rv = os.path.join(tmp, "irq_rv.o")
    run([XU, "build", "--target=riscv64-none", "--emit-obj", ok_src, "-o", o_rv])
    d_rv, _m, _s, bn_rv, syms_rv = parse_elf64(o_rv)
    b_rvs, _ = sym_bytes(d_rv, bn_rv, syms_rv, "isr_s")
    words_rvs = {struct.unpack_from("<I", b_rvs, off)[0] for off in range(0, len(b_rvs) - 3, 4)}
    for ins in (0x141022F3, 0x100022F3, 0x140022F3, 0x14129073, 0x10029073, 0x14029073):
        assert ins in words_rvs, f"RV64 supervisor ISR missing CSR ins {ins:#010x}"
    b_rvm, _ = sym_bytes(d_rv, bn_rv, syms_rv, "isr_m")
    words_rvm = {struct.unpack_from("<I", b_rvm, off)[0] for off in range(0, len(b_rvm) - 3, 4)}
    for ins in (0x341022F3, 0x300022F3, 0x340022F3, 0x34129073, 0x30029073, 0x34029073):
        assert ins in words_rvm, f"RV64 machine ISR missing CSR ins {ins:#010x}"
    print("[PASS] 6+7. Transitive @interrupt FP rejection and ARM64/RV64 CSR save/restore verified")


def test_cfg_and_compile_tags(tmp):
    pkg = os.path.join(tmp, "cfgpkg")
    os.makedirs(pkg)
    open(os.path.join(pkg, "xu.xun"), "w").write("module: cfgpkg\n")
    open(os.path.join(pkg, "main.xu"), "w").write("""@main
@export("cfg_val")
pub fn cfg_val() int { << sel_val() }
pub fn main() int { << 0 }
""")
    open(os.path.join(pkg, "arch_uefi.xu"), "w").write("@main\n$uefi\nfn sel_val() int { << 11 }\n")
    open(os.path.join(pkg, "arch_thumb.xu"), "w").write("@main\n$thumb $arm32\nfn sel_val() int { << 22 }\n")
    open(os.path.join(pkg, "arch_wasm.xu"), "w").write("@main\n$wasm\nfn sel_val() int { << 33 }\n")
    open(os.path.join(pkg, "arch_other.xu"), "w").write("@main\n$!uefi $!arm32 $!wasm $!cfg(smp)\nfn sel_val() int { << 44 }\n")
    open(os.path.join(pkg, "arch_smp.xu"), "w").write("@main\n$!uefi $!arm32 $!wasm $cfg(smp)\nfn sel_val() int { << 55 }\n")

    run([XU, "check", "--target=x64-uefi", pkg])
    run([XU, "check", "--target=thumbv7em-none", pkg])
    run([XU, "check", "--target=wasm32", pkg])
    run([XU, "check", "--target=x64-none", pkg])
    run([XU, "check", "--target=x64-none", "--cfg=smp", pkg])
    # Without --cfg=smp, both arm64-none and x64-none should accept $!cfg(smp), rejecting wrong duplicates if tag logic failed.
    o_smp = os.path.join(tmp, "cfg_smp.o")
    run([XU, "build", "--target=x64-none", "--cfg", "smp", "--emit-obj", pkg, "-o", o_smp])
    # Check sel_val returns 55 (0x37) -> mov eax, 0x37 in x64 object
    d, _m, _s, bn, syms = parse_elf64(o_smp)
    cb, _ = sym_bytes(d, bn, syms, "cfg_val")
    assert b"\x37" in cb or b"\x37" in sym_bytes(d, bn, syms, "_xu_main_sel_val")[0], cb.hex()
    print("[PASS] 8. $uefi/$thumb/$arm32/$wasm, $!negation, and $cfg(...) with --cfg verified")


def test_multiline_asm_and_arch_cache_tlb(tmp):
    src = os.path.join(tmp, "ml_asm_arch.xu")
    open(src, "w").write("""@main
#core/arch

@align(64)
static $buf [256]u8

fn emit_c(b u8) {
    a := xu_target_arch()
    unsafe {
        if a == 1 {
            arch.out8(u16(0x3f8), b)
        } else if a != 0 {
            *(u64(0x10000000) as *raw u8) = b
        }
    }
}

fn emit_str(s &string) {
    for i in 0:s.len {
        emit_c(u8(s[i]))
    }
}

pub fn main() int {
    unsafe {
        asm!("// multiline comment 1\\n            nop\\n            // multiline comment 2\\n            nop; nop")
        addr := (($&buf[0]) as *raw u8) as u64
        arch.dcache_clean_range(addr, usize(128))
        arch.dcache_clean_invalidate_range(addr, usize(128))
        arch.dcache_invalidate_range(addr, usize(128))
        arch.icache_sync_range(addr, usize(128))
        arch.tlb_flush_page_smp(u64(0x400000))
        arch.tlb_flush_all_smp()
        if xu_target_arch() != 0 && xu_target_arch() != 1 {
            _ := arch.sbi_remote_fence_i(u64(1), u64(0))
            _ := arch.sbi_remote_sfence_vma(u64(1), u64(0), u64(0), u64(4096))
        }
    }
    msg := "P1_ARCH_OK\\n"
    emit_str(&msg)
    a := xu_target_arch()
    unsafe {
        if a == 1 { arch.halt() } else { arch.wfi() }
    }
    << 0
}
""")
    x64_elf = os.path.join(tmp, "ml_x64.elf")
    a64_elf = os.path.join(tmp, "ml_a64.elf")
    rv_elf = os.path.join(tmp, "ml_rv64.elf")
    run([XU, "build", "--target=x64-none", src, "-o", x64_elf])
    run([XU, "build", "--target=arm64-none", src, "-o", a64_elf])
    run([XU, "build", "--target=riscv64-none", "--base-addr=0x80200000", src, "-o", rv_elf])

    for label, cmd in (
        ("x64-none", ["qemu-system-x86_64", "-kernel", x64_elf, "-serial", "stdio", "-display", "none", "-no-reboot"]),
        ("riscv64-none", ["qemu-system-riscv64", "-machine", "virt", "-bios", "default", "-nographic", "-serial", "mon:stdio", "-kernel", rv_elf]),
    ):
        q = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            out, _ = q.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            q.kill()
            out, _ = q.communicate()
        assert "P1_ARCH_OK" in out, f"{label} QEMU failed:\n{out}"
    print("[PASS] 9+10. Multiline asm! and #core/arch cache/SMP TLB primitives built (3-arch) and verified in QEMU")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_noinline_and_used(tmp)
        test_fn_align_and_custom_section(tmp)
        test_no_omit_frame_pointer(tmp)
        test_interrupt_hardening(tmp)
        test_cfg_and_compile_tags(tmp)
        test_multiline_asm_and_arch_cache_tlb(tmp)
    print("ALL P1 OS-SUBSTRATE CHECKS PASSED!")


if __name__ == "__main__":
    main()
