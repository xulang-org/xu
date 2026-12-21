#!/usr/bin/env python3
"""P2 verification suite: alignment/packed soundness, GVN barriers, asm! depth, and #core upgrades."""

import os
import select
import subprocess
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
XU = os.environ.get("XU", os.path.join(ROOT, "bin", "xu"))

SERIAL_HELPER = """
fn emit_c(b u8) {
    a := xu_target_arch()
    unsafe {
        if a == 1 {
            arch.out8(u16(0x3f8), b)
        } else if a == 0 {
            *(u64(0x09000000) as *raw u8) = b
        } else {
            *(u64(0x10000000) as *raw u8) = b
        }
    }
}

fn emit_str(s &string) {
    for i in 0:s.len {
        emit_c(u8(s[i]))
    }
}

fn park_cpu() {
    a := xu_target_arch()
    unsafe {
        if a == 1 { arch.halt() } else { arch.wfi() }
    }
}
"""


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


def build_and_run_3arch(tmp, name, src_text, marker, archs=("x64-none", "arm64-none", "riscv64-none")):
    src = os.path.join(tmp, f"{name}.xu")
    open(src, "w").write(src_text)
    for tgt in archs:
        elf = os.path.join(tmp, f"{name}_{tgt}.elf")
        cmd_build = [XU, "build", f"--target={tgt}", src, "-o", elf]
        if tgt == "riscv64-none":
            cmd_build = [XU, "build", "--target=riscv64-none", "--base-addr=0x80200000", src, "-o", elf]
        run(cmd_build)
        run_qemu_expect(tgt, elf, marker)


def run_qemu_expect(tgt, elf, marker):
    if tgt == "x64-none":
        qcmd = ["qemu-system-x86_64", "-kernel", elf, "-serial", "stdio", "-display", "none", "-no-reboot"]
    elif tgt == "arm64-none":
        qcmd = ["qemu-system-aarch64", "-machine", "virt", "-cpu", "cortex-a72", "-nographic", "-kernel", elf]
    else:
        qcmd = ["qemu-system-riscv64", "-machine", "virt", "-bios", "default", "-nographic", "-serial", "mon:stdio", "-kernel", elf]
    q = subprocess.Popen(qcmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    buf = b""
    found = False
    deadline = time.monotonic() + 5.0
    fd = q.stdout.fileno()
    os.set_blocking(fd, False)
    try:
        while time.monotonic() < deadline:
            rem = max(0.05, deadline - time.monotonic())
            r, _, _ = select.select([fd], [], [], min(0.2, rem))
            if r:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                buf += chunk
                if marker.encode("ascii") in buf:
                    found = True
                    break
            elif q.poll() is not None:
                break
    finally:
        if q.poll() is None:
            q.kill()
        try:
            rest, _ = q.communicate(timeout=1)
            if rest:
                buf += rest
        except Exception:
            pass
    full = buf.decode("utf-8", "replace")
    assert found or marker in full, f"{tgt} QEMU missing {marker!r}:\n{full}"


def test_alignment_and_packed(tmp):
    src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

@repr("C")
struct UnalignedTail {{
    pub hdr u32
    pub payload [60]u8
    pub tail u32
}}

@repr("C", packed)
struct PackedMix {{
    pub tag u8
    pub val64 u64
    pub mid u16
    pub val32 u32
    pub end u8
}}

@repr("C")
struct InnerAligned {{
    pub x u64
    pub y u32
}}

@repr("C", packed)
struct OuterPacked {{
    pub flag u8
    pub inner InnerAligned
    pub arr [2]u64
}}

static_assert(sizeof(UnalignedTail) == 68, "UnalignedTail size mismatch")
static_assert(sizeof(PackedMix) == 16, "PackedMix size mismatch")

fn fail(tag &string) int {{
    emit_str(tag)
    park_cpu()
    << 1
}}

fn pass_copy_packed(pm PackedMix) u64 {{
    << pm.val64 + u64(pm.val32) + u64(pm.mid)
}}

pub fn main() int {{
    // 1. Offset +4 [60]u8 zero-init/copy (ARM64 MMU-off stp abort regression check)
    $ut := UnalignedTail{{hdr: u32(0x11223344), payload: [60]u8{{}}, tail: u32(0x55667788)}}
    ut.payload[0] = u8(0xAA)
    ut.payload[59] = u8(0xBB)
    $ut2 := ut
    if ut2.hdr != u32(0x11223344) || ut2.payload[0] != u8(0xAA) || ut2.payload[59] != u8(0xBB) || ut2.tail != u32(0x55667788) {{
        m := "ALIGN_FAIL_UT\\n"
        << fail(&m)
    }}

    // 2. Stack packed struct scalar & compound access
    $pm := PackedMix{{
        tag: u8(0x7F),
        val64: u64(0x0123456789ABCDEFu64),
        mid: u16(0xBEEF),
        val32: u32(0xCAFEBABE),
        end: u8(0x5A)
    }}
    pm.val64 += u64(1)
    pm.val32 += u32(2)
    pm.mid += u16(1)
    if pm.tag != u8(0x7F) || pm.val64 != u64(0x0123456789ABCDF0u64) || pm.mid != u16(0xBEF0) || pm.val32 != u32(0xCAFEBAC0) || pm.end != u8(0x5A) {{
        m := "ALIGN_FAIL_PM\\n"
        << fail(&m)
    }}
    expected_sum := u64(0x0123456789ABCDF0u64) + u64(0xCAFEBAC0) + u64(0xBEF0)
    if pass_copy_packed(pm) != expected_sum {{
        m := "ALIGN_FAIL_COPY\\n"
        << fail(&m)
    }}

    // 3. Deliberately odd-byte-aligned raw buffer *raw PackedMix & nested OuterPacked
    $rawbuf := [64]u8{{}}
    unsafe {{
        rb := ((($&rawbuf[0]) as *raw u8) as u64) + u64(1)
        odd := rb as *raw PackedMix
        (*odd) = pm
        (*odd).val64 += u64(16)
        (*odd).mid = u16(0x1234)
        if (*odd).val64 != u64(0x0123456789ABCE00u64) || (*odd).mid != u16(0x1234) || (*odd).val32 != u32(0xCAFEBAC0) {{
            m := "ALIGN_FAIL_ODD\\n"
            << fail(&m)
        }}

        $op_local := OuterPacked{{
            flag: u8(9),
            inner: InnerAligned{{x: u64(0x8877665544332211u64), y: u32(0xA1B2C3D4)}},
            arr: [2]u64{{u64(100), u64(200)}}
        }}
        op_local.arr[1] += u64(50)
        op_ptr := rb as *raw OuterPacked
        (*op_ptr) = op_local
        if (*op_ptr).flag != u8(9) || (*op_ptr).inner.x != u64(0x8877665544332211u64) || (*op_ptr).inner.y != u32(0xA1B2C3D4) || (*op_ptr).arr[0] != u64(100) || (*op_ptr).arr[1] != u64(250) {{
            m := "ALIGN_FAIL_NESTED\\n"
            << fail(&m)
        }}
    }}

    ok := "ALIGN_PACKED_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "align_packed", src, "ALIGN_PACKED_OK")
    print("[PASS] 1. Alignment-safe copy_mem/zero_mem and @packed unaligned field/nested/array accesses verified on 3-arch QEMU")


def test_gvn_barriers(tmp):
    src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

@repr("C")
struct Cell {{
    pub v u64
}}

fn check_gvn_volatile_and_asm() bool {{
    $c := Cell{{v: u64(10)}}
    unsafe {{
        p := ($&c) as *raw u64
        a := c.v
        volatile_write(p, u64(99))
        b := c.v
        if a != u64(10) || b != u64(99) {{
            << false
        }}
        v0 := volatile_read(p)
        *p = u64(123)
        asm!("compiler_fence", clobber("memory"))
        v1 := c.v
        if v0 != u64(99) || v1 != u64(123) {{
            << false
        }}
    }}
    << true
}}

pub fn main() int {{
    if !check_gvn_volatile_and_asm() {{
        m := "GVN_BARRIER_FAIL\\n"
        emit_str(&m)
        park_cpu()
        << 1
    }}
    ok := "GVN_BARRIER_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "gvn_barrier", src, "GVN_BARRIER_OK")
    print("[PASS] 2. GVN barriers on MI_VOLATILE_STORE/MI_VOLATILE_LOAD/MI_ASM verified on 3-arch QEMU")


def test_kernel_asm_exec_and_encodings(tmp):
    # Part A: Execute safe instructions on each architecture in QEMU.
    x64_src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

@repr("C")
struct DescTablePtr {{
    pub limit u16
    pub base u64
}}

pub fn main() int {{
    $buf := [16]u8{{}}
    $gdtr := [10]u8{{}}
    $idtr := [10]u8{{}}
    $popped := u64(0)
    $ldtr_v := u64(0xFFFF)
    $tr_v := u64(0xFFFF)
    unsafe {{
        p := ((($&buf[0]) as *raw u8) as u64)
        gp := ((($&gdtr[0]) as *raw u8) as u64)
        ip := ((($&idtr[0]) as *raw u8) as u64)
        asm!("lfence; sfence; mfence", clobber("memory"))
        asm!("clflush [rax]", in("rax", p), clobber("memory"))
        asm!("sgdt [rax]", in("rax", gp), clobber("memory"))
        asm!("sidt [rax]", in("rax", ip), clobber("memory"))
        asm!("push rbx; pop rax", in("rbx", u64(0x123456789ABCDEF0u64)), out("rax", $&popped), clobber("rbx"))
        asm!("sldt ax", out("ax", $&ldtr_v))
        asm!("str ax", out("ax", $&tr_v))
        _ := ldtr_v
        _ := tr_v
    }}
    if popped != u64(0x123456789ABCDEF0u64) {{
        bad := "ASM_X64_FAIL\\n"
        emit_str(&bad)
        park_cpu()
        << 1
    }}
    ok := "ASM_X64_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "asm_x64", x64_src, "ASM_X64_OK", archs=("x64-none",))

    arm64_src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

pub fn main() int {{
    $midr := u64(0)
    $ctr := u64(0)
    $dczid := u64(0)
    $mmfr0 := u64(0)
    $daif0 := u64(0)
    $daif1 := u64(0)
    $tpidrro := u64(0)
    $par := u64(0)
    $buf := [128]u8{{}}
    unsafe {{
        bp := ((($&buf[64]) as *raw u8) as u64)
        asm!("mrs x0, midr_el1", out("x0", $&midr))
        asm!("mrs x0, ctr_el0", out("x0", $&ctr))
        asm!("mrs x0, dczid_el0", out("x0", $&dczid))
        asm!("mrs x0, id_aa64mmfr0_el1", out("x0", $&mmfr0))
        asm!("mrs x0, tpidrro_el0", out("x0", $&tpidrro))
        asm!("msr daifset, #2", clobber("memory"))
        asm!("mrs x0, daif", out("x0", $&daif0))
        asm!("msr daifclr, #2", clobber("memory"))
        asm!("mrs x0, daif", out("x0", $&daif1))
        asm!("dc cvac, x0; dsb sy", in("x0", bp), clobber("memory"))
        asm!("dc civac, x0; dsb sy", in("x0", bp), clobber("memory"))
        asm!("ic iallu; dsb sy; isb", clobber("memory"))
        asm!("tlbi vaae1is, x0; dsb sy; isb", in("x0", u64(0)), clobber("memory"))
        asm!("at s1e1r, x0; isb", in("x0", bp), clobber("memory"))
        asm!("mrs x0, par_el1", out("x0", $&par))
        asm!("sev; sevl; yield")
        _ := ctr
        _ := dczid
        _ := mmfr0
        _ := tpidrro
        _ := par
    }}
    if midr == u64(0) || (daif0 & u64(0x80)) == u64(0) || (daif1 & u64(0x80)) != u64(0) {{
        bad := "ASM_ARM64_FAIL\\n"
        emit_str(&bad)
        park_cpu()
        << 1
    }}
    ok := "ASM_ARM64_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "asm_arm64", arm64_src, "ASM_ARM64_OK", archs=("arm64-none",))

    rv64_src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

pub fn main() int {{
    $saved := u64(0)
    $prev := u64(0)
    $after_set := u64(0)
    $after_clr := u64(0)
    $scnt := u64(0)
    unsafe {{
        asm!("csrrw a0, sscratch, a1", in("a1", u64(0x10)), out("a0", $&saved))
        asm!("csrrs a0, sscratch, a1", in("a1", u64(0x05)), out("a0", $&prev))
        asm!("csrrsi a0, sscratch, 0x02", out("a0", $&after_set))
        asm!("csrrci a0, sscratch, 0x07", out("a0", $&after_clr))
        asm!("csrr a0, scounteren", out("a0", $&scnt))
        asm!("sfence.vma a0; fence.i", in("a0", u64(0)), clobber("memory"))
        asm!("csrw sscratch, a0", in("a0", saved))
        _ := scnt
    }}
    if prev != u64(0x10) || after_set != u64(0x15) || after_clr != u64(0x17) {{
        bad := "ASM_RV64_FAIL\\n"
        emit_str(&bad)
        park_cpu()
        << 1
    }}
    ok := "ASM_RV64_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "asm_rv64", rv64_src, "ASM_RV64_OK", archs=("riscv64-none",))

    # Part B: Verify binary encodings emitted in --emit-obj for privileged-only instructions.
    x64_priv = """@priv_x64
$freestanding
@export("x64_priv_test")
pub fn x64_priv_test() {
    unsafe {
        asm!("mov cr8, rax; mov rax, cr8; clflushopt [rax]; fxsave [rax]; fxrstor [rax]; invd; clts; lldt ax")
    }
}
"""
    x64_obj = os.path.join(tmp, "x64_priv.o")
    x64_psrc = os.path.join(tmp, "x64_priv.xu")
    open(x64_psrc, "w").write(x64_priv)
    run([XU, "build", "--target=x64-none", "--emit-obj", x64_psrc, "-o", x64_obj])
    raw_x64 = open(x64_obj, "rb").read()
    expected_x64_seq = (
        bytes([0x44, 0x0F, 0x22, 0xC0])       # mov cr8, rax
        + bytes([0x44, 0x0F, 0x20, 0xC0])     # mov rax, cr8
        + bytes([0x66, 0x0F, 0xAE, 0x38])     # clflushopt [rax]
        + bytes([0x0F, 0xAE, 0x00])           # fxsave [rax]
        + bytes([0x0F, 0xAE, 0x08])           # fxrstor [rax]
        + bytes([0x0F, 0x08])                 # invd
        + bytes([0x0F, 0x06])                 # clts
        + bytes([0x0F, 0x00, 0xD0])           # lldt ax
    )
    assert expected_x64_seq in raw_x64, "missing expected x64 privileged opcode sequence in .o"

    arm64_priv = """@priv_a64
$freestanding
@export("arm64_priv_test")
pub fn arm64_priv_test() {
    unsafe {
        asm!("mrs x0, hcr_el2; msr vttbr_el2, x0; svc #0x1234; hvc #1; smc #2; brk #7; dc ivac, x0; tlbi aside1is, x0")
    }
}
"""
    a64_obj = os.path.join(tmp, "a64_priv.o")
    a64_psrc = os.path.join(tmp, "a64_priv.xu")
    open(a64_psrc, "w").write(arm64_priv)
    run([XU, "build", "--target=arm64-none", "--emit-obj", a64_psrc, "-o", a64_obj])
    raw_a64 = open(a64_obj, "rb").read()
    expected_a64_words = [
        0xD53C1100,  # mrs x0, hcr_el2
        0xD51C2100,  # msr vttbr_el2, x0
        0xD4000001 | (0x1234 << 5),  # svc #0x1234
        0xD4000002 | (1 << 5),       # hvc #1
        0xD4000003 | (2 << 5),       # smc #2
        0xD4200000 | (7 << 5),       # brk #7
        0xD5087620,  # dc ivac, x0
        0xD5088340,  # tlbi aside1is, x0
    ]
    expected_a64_seq = b"".join(w.to_bytes(4, "little") for w in expected_a64_words)
    assert expected_a64_seq in raw_a64, "missing expected ARM64 privileged opcode sequence in .o"

    rv64_priv = """@priv_rv64
$freestanding
@export("rv64_priv_test")
pub fn rv64_priv_test() {
    unsafe {
        asm!("csrr a0, medeleg; csrw pmpaddr0, a0; csrr a0, pmpcfg0; csrr a0, mvendorid; csrr a0, stimecmp")
    }
}
"""
    rv_obj = os.path.join(tmp, "rv64_priv.o")
    rv_psrc = os.path.join(tmp, "rv64_priv.xu")
    open(rv_psrc, "w").write(rv64_priv)
    run([XU, "build", "--target=riscv64-none", "--emit-obj", rv_psrc, "-o", rv_obj])
    raw_rv = open(rv_obj, "rb").read()
    expected_rv_words = [
        (0x302 << 20) | (2 << 12) | (10 << 7) | 0x73,   # csrr a0, medeleg
        (0x3B0 << 20) | (10 << 15) | (1 << 12) | 0x73,  # csrw pmpaddr0, a0
        (0x3A0 << 20) | (2 << 12) | (10 << 7) | 0x73,   # csrr a0, pmpcfg0
        (0xF11 << 20) | (2 << 12) | (10 << 7) | 0x73,   # csrr a0, mvendorid
        (0x14D << 20) | (2 << 12) | (10 << 7) | 0x73,   # csrr a0, stimecmp
    ]
    expected_rv_seq = b"".join(w.to_bytes(4, "little") for w in expected_rv_words)
    assert expected_rv_seq in raw_rv, "missing expected RV64 privileged opcode sequence in .o"

    print("[PASS] 3. Kernel-grade asm! execution (3-arch QEMU) + privileged opcode encoding verification passed")


def test_acpi_hhdm_madt_ext(tmp):
    src = f"""@main
$freestanding
#core/arch
#core/acpi

{SERIAL_HELPER}

fn w16(base u64, off int, v u16) {{
    unsafe {{
        *((base + u64(off)) as *raw u8) = u8(v & u16(0xFF))
        *((base + u64(off + 1)) as *raw u8) = u8((v >> u16(8)) & u16(0xFF))
    }}
}}

fn w32(base u64, off int, v u32) {{
    unsafe {{
        *((base + u64(off)) as *raw u8) = u8(v & u32(0xFF))
        *((base + u64(off + 1)) as *raw u8) = u8((v >> u32(8)) & u32(0xFF))
        *((base + u64(off + 2)) as *raw u8) = u8((v >> u32(16)) & u32(0xFF))
        *((base + u64(off + 3)) as *raw u8) = u8((v >> u32(24)) & u32(0xFF))
    }}
}}

fn w64(base u64, off int, v u64) {{
    w32(base, off, u32(v & u64(0xFFFFFFFF)))
    w32(base, off + 4, u32((v >> u64(32)) & u64(0xFFFFFFFF)))
}}

fn fix_checksum(base u64, len int, cksum_off int) {{
    unsafe {{
        *((base + u64(cksum_off)) as *raw u8) = u8(0)
        $s := u32(0)
        for i in 0:len {{
            s = (s + u32(*((base + u64(i)) as *raw u8))) & u32(0xFF)
        }}
        *((base + u64(cksum_off)) as *raw u8) = u8((u32(256) - s) & u32(0xFF))
    }}
}}

pub fn main() int {{
    $rsdp_buf := [64]u8{{}}
    $xsdt_buf := [64]u8{{}}
    $madt_buf := [256]u8{{}}
    sim_hhdm := u64(0x0000100000000000u64)

    unsafe {{
        rsdp := ((($&rsdp_buf[0]) as *raw u8) as u64)
        xsdt := ((($&xsdt_buf[0]) as *raw u8) as u64)
        madt := ((($&madt_buf[0]) as *raw u8) as u64)

        // MADT total = 44 + 8 (LAPIC) + 12 (IOAPIC) + 10 (ISO) + 16 (X2APIC) + 76 (GICC) + 24 (GICD) = 190
        *((madt + u64(0)) as *raw u8) = u8(65) // "APIC"
        *((madt + u64(1)) as *raw u8) = u8(80)
        *((madt + u64(2)) as *raw u8) = u8(73)
        *((madt + u64(3)) as *raw u8) = u8(67)
        w32(madt, 4, u32(190))
        *((madt + u64(8)) as *raw u8) = u8(4)
        w32(madt, 36, u32(0xFEE00000))
        w32(madt, 40, u32(1))

        $o := 44
        // Type 0: LAPIC (8)
        *((madt + u64(o)) as *raw u8) = u8(0)
        *((madt + u64(o + 1)) as *raw u8) = u8(8)
        *((madt + u64(o + 3)) as *raw u8) = u8(3)
        w32(madt, o + 4, u32(1))
        o += 8
        // Type 1: IOAPIC (12)
        *((madt + u64(o)) as *raw u8) = u8(1)
        *((madt + u64(o + 1)) as *raw u8) = u8(12)
        *((madt + u64(o + 2)) as *raw u8) = u8(5)
        w32(madt, o + 4, u32(0xFEC00000))
        w32(madt, o + 8, u32(24))
        o += 12
        // Type 2: ISO (10)
        *((madt + u64(o)) as *raw u8) = u8(2)
        *((madt + u64(o + 1)) as *raw u8) = u8(10)
        *((madt + u64(o + 3)) as *raw u8) = u8(0)
        w32(madt, o + 4, u32(2))
        w16(madt, o + 8, u16(5))
        o += 10
        // Type 9: X2APIC (16)
        *((madt + u64(o)) as *raw u8) = u8(9)
        *((madt + u64(o + 1)) as *raw u8) = u8(16)
        w32(madt, o + 4, u32(0x102))
        w32(madt, o + 8, u32(1))
        w32(madt, o + 12, u32(7))
        o += 16
        // Type 11: GICC (76)
        *((madt + u64(o)) as *raw u8) = u8(11)
        *((madt + u64(o + 1)) as *raw u8) = u8(76)
        w32(madt, o + 4, u32(2))
        w32(madt, o + 8, u32(9))
        w32(madt, o + 12, u32(1))
        w64(madt, o + 60, u64(0x080A0000))
        w64(madt, o + 68, u64(0x00000102))
        o += 76
        // Type 12: GICD (24)
        *((madt + u64(o)) as *raw u8) = u8(12)
        *((madt + u64(o + 1)) as *raw u8) = u8(24)
        w32(madt, o + 4, u32(1))
        w64(madt, o + 8, u64(0x08000000))
        *((madt + u64(o + 20)) as *raw u8) = u8(3)
        fix_checksum(madt, 190, 9)

        // XSDT (44 bytes) storing physical address = madt - sim_hhdm
        *((xsdt + u64(0)) as *raw u8) = u8(88) // "XSDT"
        *((xsdt + u64(1)) as *raw u8) = u8(83)
        *((xsdt + u64(2)) as *raw u8) = u8(68)
        *((xsdt + u64(3)) as *raw u8) = u8(84)
        w32(xsdt, 4, u32(44))
        w64(xsdt, 36, madt - sim_hhdm)
        fix_checksum(xsdt, 44, 9)

        // RSDP v2 (36 bytes) storing physical address = xsdt - sim_hhdm
        *((rsdp + u64(0)) as *raw u8) = u8(82)
        *((rsdp + u64(1)) as *raw u8) = u8(83)
        *((rsdp + u64(2)) as *raw u8) = u8(68)
        *((rsdp + u64(3)) as *raw u8) = u8(32)
        *((rsdp + u64(4)) as *raw u8) = u8(80)
        *((rsdp + u64(5)) as *raw u8) = u8(84)
        *((rsdp + u64(6)) as *raw u8) = u8(82)
        *((rsdp + u64(7)) as *raw u8) = u8(32)
        *((rsdp + u64(15)) as *raw u8) = u8(2)
        w32(rsdp, 16, u32(0))
        w32(rsdp, 20, u32(36))
        w64(rsdp, 24, xsdt - sim_hhdm)
        fix_checksum(rsdp, 20, 8)
        fix_checksum(rsdp, 36, 32)

        found_madt := acpi.find_madt_hhdm(rsdp, sim_hhdm)
        if found_madt != madt {{
            bad := "ACPI_HHDM_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        $ext := acpi.MadtExtInfo{{
            base: acpi.MadtInfo{{
                lapic_addr: u64(0),
                ioapic_addr: u64(0),
                ioapic_id: u8(0),
                ioapic_gsi_base: u32(0),
                lapic_count: 0,
                lapic_ids: [32]u8{{}},
                iso_count: 0,
                isos: [16]acpi.MadtIso{{}}
            }},
            x2apic_count: 0,
            x2apics: [32]acpi.MadtX2Apic{{}},
            gicc_count: 0,
            giccs: [16]acpi.MadtGicc{{}},
            gicd_addr: u64(0),
            gicd_id: u32(0),
            gic_version: u8(0)
        }}
        if !acpi.parse_madt_ext(found_madt, ($&ext) as *raw acpi.MadtExtInfo) {{
            bad := "ACPI_PARSE_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        if ext.base.lapic_count != 1 || ext.base.lapic_ids[0] != u8(3) ||
           ext.base.ioapic_id != u8(5) || ext.base.ioapic_gsi_base != u32(24) ||
           ext.base.iso_count != 1 || ext.base.isos[0].gsi != u32(2) ||
           ext.x2apic_count != 1 || ext.x2apics[0].x2apic_id != u32(0x102) ||
           ext.gicc_count != 1 || ext.giccs[0].gicr_base != u64(0x080A0000) || ext.giccs[0].mpidr != u64(0x00000102) ||
           ext.gicd_addr != u64(0x08000000) || ext.gicd_id != u32(1) || ext.gic_version != u8(3) {{
            bad := "ACPI_FIELDS_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
    }}
    ok := "ACPI_HHDM_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "acpi_hhdm", src, "ACPI_HHDM_OK")
    print("[PASS] 4. #core/acpi HHDM discovery + MADT x2APIC/GICC/GICD verified on 3-arch QEMU")


def test_fdt_depth(tmp):
    src = f"""@main
$freestanding
#core/arch
#core/fdt

{SERIAL_HELPER}

fn pb(buf *raw u8, pos $&int, v u8) {{
    unsafe {{
        *(((buf as u64) + u64(*pos)) as *raw u8) = v
        *pos += 1
    }}
}}

fn p32(buf *raw u8, pos $&int, v u32) {{
    pb(buf, pos, u8((v >> u32(24)) & u32(0xFF)))
    pb(buf, pos, u8((v >> u32(16)) & u32(0xFF)))
    pb(buf, pos, u8((v >> u32(8)) & u32(0xFF)))
    pb(buf, pos, u8(v & u32(0xFF)))
}}

fn p64(buf *raw u8, pos $&int, v u64) {{
    p32(buf, pos, u32((v >> u64(32)) & u64(0xFFFFFFFF)))
    p32(buf, pos, u32(v & u64(0xFFFFFFFF)))
}}

fn palign4(buf *raw u8, pos $&int) {{
    while (*pos & 3) != 0 {{
        pb(buf, pos, u8(0))
    }}
}}

fn pcstr(buf *raw u8, pos $&int, s &string) {{
    for i in 0:s.len {{
        pb(buf, pos, u8((*s)[i]))
    }}
    pb(buf, pos, u8(0))
}}

pub fn main() int {{
    $dtb := [512]u8{{}}
    unsafe {{
        bp := ($&dtb[0]) as *raw u8
        baddr := bp as u64

        // memreserve at 40: 2 entries + (0,0) terminator = 48 bytes -> ends at 88
        $p := 40
        p64(bp, $&p, u64(0x80000000u64))
        p64(bp, $&p, u64(0x10000u64))
        p64(bp, $&p, u64(0x90000000u64))
        p64(bp, $&p, u64(0x20000u64))
        p64(bp, $&p, u64(0))
        p64(bp, $&p, u64(0))

        // strings block at 400: "bootargs" (0), "linux,initrd-start" (9), "linux,initrd-end" (28), "reg" (45)
        $sp := 400
        s0 := "bootargs"
        s1 := "linux,initrd-start"
        s2 := "linux,initrd-end"
        s3 := "reg"
        pcstr(bp, $&sp, &s0)
        off_s1 := sp - 400
        pcstr(bp, $&sp, &s1)
        off_s2 := sp - 400
        pcstr(bp, $&sp, &s2)
        off_s3 := sp - 400
        pcstr(bp, $&sp, &s3)
        str_sz := u32(sp - 400)

        off_struct := 88
        p = off_struct
        // root "/"
        p32(bp, $&p, u32(1))
        pb(bp, $&p, u8(0))
        palign4(bp, $&p)
        // child "chosen"
        p32(bp, $&p, u32(1))
        sc := "chosen"
        pcstr(bp, $&p, &sc)
        palign4(bp, $&p)
        // prop bootargs = "console=tty0" (13 bytes)
        ba := "console=tty0"
        p32(bp, $&p, u32(3))
        p32(bp, $&p, u32(ba.len + 1))
        p32(bp, $&p, u32(0))
        pcstr(bp, $&p, &ba)
        palign4(bp, $&p)
        // prop initrd-start (8B) & end (8B)
        p32(bp, $&p, u32(3))
        p32(bp, $&p, u32(8))
        p32(bp, $&p, u32(off_s1))
        p64(bp, $&p, u64(0x44000000u64))
        p32(bp, $&p, u32(3))
        p32(bp, $&p, u32(8))
        p32(bp, $&p, u32(off_s2))
        p64(bp, $&p, u64(0x45000000u64))
        p32(bp, $&p, u32(2)) // end chosen
        // child "dev@1000"
        p32(bp, $&p, u32(1))
        sd := "dev@1000"
        pcstr(bp, $&p, &sd)
        palign4(bp, $&p)
        // reg with 2-cell addr + 1-cell size x 2 entries = 24 bytes
        p32(bp, $&p, u32(3))
        p32(bp, $&p, u32(24))
        p32(bp, $&p, u32(off_s3))
        p64(bp, $&p, u64(0x0000000100001000u64))
        p32(bp, $&p, u32(0x1000))
        p64(bp, $&p, u64(0x0000000200002000u64))
        p32(bp, $&p, u32(0x2000))
        p32(bp, $&p, u32(2)) // end dev@1000
        p32(bp, $&p, u32(2)) // end root
        p32(bp, $&p, u32(9)) // FDT_END
        struct_sz := u32(p - off_struct)

        // Write FDT header at 0
        $hp := 0
        p32(bp, $&hp, u32(0xD00DFEED))
        p32(bp, $&hp, u32(512))
        p32(bp, $&hp, u32(off_struct))
        p32(bp, $&hp, u32(400))
        p32(bp, $&hp, u32(40))
        p32(bp, $&hp, u32(17))
        p32(bp, $&hp, u32(16))
        p32(bp, $&hp, u32(0))
        p32(bp, $&hp, str_sz)
        p32(bp, $&hp, struct_sz)

        if fdt.fdt_memreserve_count(baddr) != 2 {{
            bad := "FDT_RSVCNT_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        $rsv := fdt.FdtMemReserve{{addr: u64(0), size: u64(0)}}
        if !fdt.fdt_memreserve_entry(baddr, 1, ($&rsv) as *raw fdt.FdtMemReserve) || rsv.addr != u64(0x90000000u64) || rsv.size != u64(0x20000u64) {{
            bad := "FDT_RSV_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        $balen := u32(0)
        bap := fdt.fdt_chosen_bootargs(baddr, ($&balen) as *raw u32)
        if bap == u64(0) || balen != u32(13) || *(bap as *raw u8) != u8(99) {{
            bad := "FDT_BA_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        $istart := u64(0)
        $iend := u64(0)
        if !fdt.fdt_chosen_initrd(baddr, ($&istart) as *raw u64, ($&iend) as *raw u64) ||
           istart != u64(0x44000000u64) || iend != u64(0x45000000u64) {{
            bad := "FDT_INITRD_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        sdev := "/dev"
        dnode := fdt.fdt_find_node(baddr, &sdev)
        $raddr := u64(0)
        $rsize := u64(0)
        if dnode == u64(0) || !fdt.fdt_read_reg_cells(baddr, dnode, 2, 1, 1, ($&raddr) as *raw u64, ($&rsize) as *raw u64) ||
           raddr != u64(0x0000000200002000u64) || rsize != u64(0x2000u64) {{
            bad := "FDT_REGCELL_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
    }}
    ok := "FDT_DEPTH_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "fdt_depth", src, "FDT_DEPTH_OK")
    print("[PASS] 5. #core/fdt memreserve, chosen bootargs/initrd, and cell-aware reg verified on 3-arch QEMU")


def test_elf_and_backtrace_symtab(tmp):
    src = f"""@main
$freestanding
#core/arch
#core/elf
#core/backtrace

{SERIAL_HELPER}

pub fn main() int {{
    $arena := [1024]u8{{}}
    $auxv := [4]elf.AuxvEntry{{}}
    $syms := [3]backtrace.SymEntry{{}}

    unsafe {{
        base := ((($&arena[0]) as *raw u8) as u64)
        eh := base as *raw elf.Elf64Ehdr
        (*eh).magic = u32(elf.ELF_MAGIC)
        (*eh).elf_class = u8(elf.ELFCLASS64)
        (*eh).elf_data = u8(elf.ELFDATA2LSB)
        (*eh).elf_version = u8(1)
        (*eh).e_type = u16(elf.ET_DYN)
        (*eh).e_phoff = u64(64)
        (*eh).e_phentsize = u16(56)
        (*eh).e_phnum = u16(2)

        ph0 := (base + u64(64)) as *raw elf.Elf64Phdr
        (*ph0).p_type = u32(elf.PT_GNU_RELRO)
        (*ph0).p_vaddr = u64(0x2000)
        (*ph0).p_memsz = u64(0x1000)

        ph1 := (base + u64(120)) as *raw elf.Elf64Phdr
        (*ph1).p_type = u32(elf.PT_DYNAMIC)
        (*ph1).p_vaddr = u64(256)
        (*ph1).p_memsz = u64(64)

        // DT_RELA, DT_RELASZ, DT_RELAENT, DT_NULL at base + 256
        dyn := (base + u64(256)) as *raw elf.Elf64Dyn
        (*dyn) = elf.Elf64Dyn{{d_tag: i64(elf.DT_RELA), d_val: u64(384)}}
        *((base + u64(272)) as *raw elf.Elf64Dyn) = elf.Elf64Dyn{{d_tag: i64(elf.DT_RELASZ), d_val: u64(48)}}
        *((base + u64(288)) as *raw elf.Elf64Dyn) = elf.Elf64Dyn{{d_tag: i64(elf.DT_RELAENT), d_val: u64(24)}}
        *((base + u64(304)) as *raw elf.Elf64Dyn) = elf.Elf64Dyn{{d_tag: i64(elf.DT_NULL), d_val: u64(0)}}

        a := xu_target_arch()
        $mach := u16(elf.EM_X86_64)
        $rtype := u64(elf.R_X86_64_RELATIVE)
        if a == 0 {{
            mach = u16(elf.EM_AARCH64)
            rtype = u64(elf.R_AARCH64_RELATIVE)
        }} else if a == 2 {{
            mach = u16(elf.EM_RISCV)
            rtype = u64(elf.R_RISCV_RELATIVE)
        }}
        (*eh).e_machine = mach

        *((base + u64(384)) as *raw elf.Elf64Rela) = elf.Elf64Rela{{r_offset: u64(512), r_info: rtype, r_addend: i64(0x111)}}
        *((base + u64(408)) as *raw elf.Elf64Rela) = elf.Elf64Rela{{r_offset: u64(520), r_info: rtype, r_addend: i64(0x222)}}

        img := elf.elf64_parse(($&arena[0]) as *raw u8, usize(1024))
        $relro := elf.Elf64RelroInfo{{vaddr: u64(0), mem_sz: u64(0)}}
        if !img.relro_info(($&relro) as *raw elf.Elf64RelroInfo) || relro.vaddr != u64(0x2000) || relro.mem_sz != u64(0x1000) {{
            bad := "ELF_RELRO_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        applied := img.apply_relative_relocs(base, mach)
        slot0 := *((base + u64(512)) as *raw u64)
        slot1 := *((base + u64(520)) as *raw u64)
        if applied != 2 || slot0 != base + u64(0x111) || slot1 != base + u64(0x222) {{
            bad := "ELF_RELOC_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        // Negative check: wrong reloc type returns -1
        if elf.apply_relative_relocs_raw((base + u64(384)) as *raw elf.Elf64Rela, 1, base, u32(999)) != -1 {{
            bad := "ELF_NEG_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}

        // AuxvBuilder
        $ab := elf.auxv_builder_init(($&auxv[0]) as *raw elf.AuxvEntry, 4)
        if !ab.push(u64(elf.AT_PAGESZ), u64(4096)) ||
           !ab.push(u64(elf.AT_ENTRY), u64(0x401000)) ||
           !ab.push(u64(elf.AT_PHNUM), u64(2)) ||
           ab.push(u64(elf.AT_UID), u64(0)) {{
            bad := "AUXV_PUSH_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        cnt := ab.finish()
        if cnt != 4 || auxv[0].a_val != u64(4096) || auxv[3].a_type != u64(elf.AT_NULL) {{
            bad := "AUXV_FIN_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}

        // resolve_symtab
        $n0 := [4]u8{{u8(107), u8(48), u8(0), u8(0)}} // "k0"
        $n1 := [4]u8{{u8(107), u8(49), u8(0), u8(0)}} // "k1"
        $n2 := [4]u8{{u8(107), u8(50), u8(0), u8(0)}} // "k2"
        syms[0] = backtrace.SymEntry{{addr: u64(0x1000), size: u64(0x100), name: ($&n0[0]) as *raw u8}}
        syms[1] = backtrace.SymEntry{{addr: u64(0x2000), size: u64(0x80), name: ($&n1[0]) as *raw u8}}
        syms[2] = backtrace.SymEntry{{addr: u64(0x3000), size: u64(0), name: ($&n2[0]) as *raw u8}}
        $out_a := u64(0)
        r0 := backtrace.resolve_symtab(($&syms[0]) as *raw backtrace.SymEntry, 3, u64(0x2040), ($&out_a) as *raw u64)
        if (r0 as usize) == usize(0) || out_a != u64(0x2000) || *(((r0 as u64) + u64(1)) as *raw u8) != u8(49) {{
            bad := "SYMTAB_HIT_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        r_zero_sz := backtrace.resolve_symtab(($&syms[0]) as *raw backtrace.SymEntry, 3, u64(0x3120), ($&out_a) as *raw u64)
        if (r_zero_sz as usize) == usize(0) || out_a != u64(0x3000) {{
            bad := "SYMTAB_Z_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
        r_miss := backtrace.resolve_symtab(($&syms[0]) as *raw backtrace.SymEntry, 3, u64(0x20A0), ($&out_a) as *raw u64)
        if (r_miss as usize) != usize(0) {{
            bad := "SYMTAB_MISS_FAIL\\n"
            emit_str(&bad)
            park_cpu()
            << 1
        }}
    }}
    ok := "ELF_BT_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "elf_bt", src, "ELF_BT_OK")
    print("[PASS] 6. #core/elf PT_GNU_RELRO/R_*_RELATIVE/AuxvBuilder & #core/backtrace resolve_symtab verified on 3-arch QEMU")


def main():
    with tempfile.TemporaryDirectory(prefix="xu_p2_") as tmp:
        test_alignment_and_packed(tmp)
        test_gvn_barriers(tmp)
        test_kernel_asm_exec_and_encodings(tmp)
        test_acpi_hhdm_madt_ext(tmp)
        test_fdt_depth(tmp)
        test_elf_and_backtrace_symtab(tmp)
    print("\nALL 6 P2 TEST GROUPS PASSED")


if __name__ == "__main__":
    main()
