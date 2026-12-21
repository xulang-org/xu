#!/usr/bin/env python3
"""P3 verification suite: C-ABI fieldless enums, cache/GICv3 asm!, #core/acpi SRAT/DMAR, #core/pci MSI-X/BAR64, DWARF."""

import os
import select
import struct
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


def elf64_section_names(obj_bytes):
    e_shoff = struct.unpack_from("<Q", obj_bytes, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", obj_bytes, 58)
    assert e_shoff > 0 and e_shentsize >= 64 and e_shstrndx < e_shnum
    str_sh_off = e_shoff + e_shstrndx * e_shentsize
    sh_offset, sh_size = struct.unpack_from("<QQ", obj_bytes, str_sh_off + 24)
    strtab = obj_bytes[sh_offset : sh_offset + sh_size]
    names = []
    for i in range(e_shnum):
        sh_name = struct.unpack_from("<I", obj_bytes, e_shoff + i * e_shentsize)[0]
        end = strtab.find(b"\x00", sh_name)
        names.append(strtab[sh_name:end].decode("ascii", "replace"))
    return names


def test_c_abi_enums_qemu(tmp):
    src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

@repr("u8")
enum RegMode {{
    Read = 1
    Write
    Flush = 1 << 4
}}

@repr("i32")
enum Errno {{
    Ok = 0
    Einval = -22
    Ebusy = 16
}}

@repr("C")
enum IrqKind {{
    Timer = 32
    Keyboard
}}

@repr("u16")
enum PortTag {{
    Primary = 0x1F0
    Secondary = 0x170
}}

@repr("u64")
enum WideFlag {{
    Bit40 = 1u64 << 40u64
}}

@repr("C")
struct HwDesc {{
    pub mode RegMode
    pub pad u8
    pub port PortTag
    pub err Errno
    pub irq IrqKind
    pub pad2 u32
    pub wf WideFlag
}}

@repr("C", packed)
struct PackedHwDesc {{
    pub pad u8
    pub mode RegMode
    pub port PortTag
    pub err Errno
}}

static_assert(sizeof(RegMode) == 1 && alignof(RegMode) == 1, "RegMode size/align")
static_assert(sizeof(PortTag) == 2 && alignof(PortTag) == 2, "PortTag size/align")
static_assert(sizeof(Errno) == 4 && alignof(Errno) == 4, "Errno size/align")
static_assert(sizeof(IrqKind) == 4 && alignof(IrqKind) == 4, "IrqKind size/align")
static_assert(sizeof(WideFlag) == 8 && alignof(WideFlag) == 8, "WideFlag size/align")
static_assert(sizeof(HwDesc) == 24 && offsetof(HwDesc, port) == 2 && offsetof(HwDesc, err) == 4 && offsetof(HwDesc, wf) == 16, "HwDesc ABI")
static_assert(sizeof(PackedHwDesc) == 8 && offsetof(PackedHwDesc, port) == 2 && offsetof(PackedHwDesc, err) == 4, "PackedHwDesc ABI")
static_assert(int(RegMode.Write) == 2 && int(RegMode.Flush) == 16 && int(Errno.Einval) == -22, "enum const eval")
static_assert(RegMode.Write == RegMode.Write && RegMode.Read != RegMode.Flush, "enum const eq")

static $g_mode RegMode = RegMode.Flush

fn classify(e Errno) int {{
    match e {{
        Errno.Ok {{ << 10 }}
        Errno.Einval {{ << 20 }}
        Errno.Ebusy {{ << 30 }}
    }}
}}

pub fn main() int {{
    $gm := RegMode.Read
    unsafe {{ gm = g_mode }}
    if gm != RegMode.Flush || u8(gm) != u8(16) {{
        m := "ENUM_FAIL_GLOBAL\\n"
        emit_str(&m)
        park_cpu()
        << 1
    }}

    $d := HwDesc{{
        mode: RegMode.Write,
        pad: u8(0),
        port: PortTag.Primary,
        err: Errno.Einval,
        irq: IrqKind.Keyboard,
        pad2: u32(0),
        wf: WideFlag.Bit40
    }}
    if u8(d.mode) != u8(2) || u16(d.port) != u16(0x1F0) || i32(d.err) != i32(-22) ||
       (d.irq as u32) != u32(33) || (d.wf as u64) != (u64(1) << u64(40)) {{
        m := "ENUM_FAIL_STRUCT\\n"
        emit_str(&m)
        park_cpu()
        << 1
    }}
    if classify(d.err) != 20 || d.err == Errno.Ok {{
        m := "ENUM_FAIL_MATCH\\n"
        emit_str(&m)
        park_cpu()
        << 1
    }}

    $pd := PackedHwDesc{{
        pad: u8(0xAA),
        mode: RegMode.Read,
        port: PortTag.Secondary,
        err: Errno.Einval
    }}
    unsafe {{
        raw_d := ((($&pd) as *raw u8) as u64)
        if *((raw_d + u64(1)) as *raw u8) != u8(1) || i32(pd.err) != i32(-22) {{
            m := "ENUM_FAIL_PACKED\\n"
            emit_str(&m)
            park_cpu()
            << 1
        }}
        decoded := i32(-22) as Errno
        if decoded != Errno.Einval {{
            m := "ENUM_FAIL_UNSAFE_AS\\n"
            emit_str(&m)
            park_cpu()
            << 1
        }}
    }}

    ok := "C_ABI_ENUM_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "c_abi_enum", src, "C_ABI_ENUM_OK")
    print("[PASS] 1. C-ABI fieldless enums (@repr, explicit/negative discs, struct/static/match/==/casts) verified on 3-arch QEMU")


def test_negative_enum_checks(tmp):
    cases = [
        (
            "dup_disc",
            "@main\n@repr(\"u8\")\nenum E {\n    A = 2\n    B = 2\n}\npub fn main() int { << int(E.A) }\n",
            "duplicate discriminant",
        ),
        (
            "oor_u8_hi",
            "@main\n@repr(\"u8\")\nenum E {\n    A = 256\n}\npub fn main() int { << int(E.A) }\n",
            "out of range",
        ),
        (
            "oor_u8_neg",
            "@main\n@repr(\"u8\")\nenum E {\n    A = -1\n}\npub fn main() int { << int(E.A) }\n",
            "out of range",
        ),
        (
            "repr_payload",
            "@main\n@repr(\"u8\")\nenum E {\n    A(int)\n}\npub fn main() int { << 0 }\n",
            "fieldless",
        ),
        (
            "disc_payload",
            "@main\nenum E {\n    A(int) = 1\n}\npub fn main() int { << 0 }\n",
            "payload",
        ),
        (
            "unsafe_cast",
            "@main\n@repr(\"u8\")\nenum E {\n    A = 1\n}\npub fn main() int {\n    _ := 1 as E\n    << 0\n}\n",
            "unsafe",
        ),
        (
            "repr_struct_u8",
            "@main\n@repr(\"u8\")\nstruct S {\n    pub x u8\n}\npub fn main() int { << 0 }\n",
            "fieldless enums",
        ),
    ]
    for name, src, expected_substr in cases:
        p = os.path.join(tmp, f"neg_{name}.xu")
        o = os.path.join(tmp, f"neg_{name}.bin")
        open(p, "w").write(src)
        res = run([XU, "build", p, "-o", o], check=False)
        assert res.returncode != 0, f"expected failure for {name}, but succeeded"
        combined = (res.stdout + res.stderr).lower()
        assert expected_substr in combined, f"{name}: expected {expected_substr!r} in:\n{res.stderr}"
    print("[PASS] 2. All 7 negative enum checks rejected cleanly")


def test_asm_encodings_and_wrappers(tmp):
    # X64 runtime test + .o encoding check
    x64_rt = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

pub fn main() int {{
    $buf := [64]u8{{}}
    unsafe {{
        p := ((($&buf[0]) as *raw u8) as u64)
        asm!("prefetcht0 [rax]", in("rax", p))
        arch.arm64_gicv3_send_sgi1(u64(0))
        arch.rv64_cbo_clean(p)
        arch.rv64_cbo_flush(p)
        arch.rv64_cbo_inval(p)
        arch.rv64_cbo_zero(p)
    }}
    ok := "ASM_P3_X64_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "asm_p3_x64", x64_rt, "ASM_P3_X64_OK", archs=("x64-none",))

    # Privileged/system binary encodings on all 3 arches
    x64_obj = os.path.join(tmp, "p3_x64.o")
    x64_s = os.path.join(tmp, "p3_x64.xu")
    open(x64_s, "w").write("""@p3_x64
$freestanding
@export("p3_x64_asm")
pub fn p3_x64_asm() {
    unsafe {
        asm!("rdpmc; monitor; mwait; clwb [rax]; xsave [rax]; xrstor [rax]; prefetcht0 [rax]; prefetchw [rax]; invpcid rax, [rcx]")
    }
}
""")
    run([XU, "build", "--target=x64-none", "--emit-obj", x64_s, "-o", x64_obj])
    raw_x64 = open(x64_obj, "rb").read()
    expected_x64 = (
        bytes([0x0F, 0x33])                 # rdpmc
        + bytes([0x0F, 0x01, 0xC8])         # monitor
        + bytes([0x0F, 0x01, 0xC9])         # mwait
        + bytes([0x66, 0x0F, 0xAE, 0x30])   # clwb [rax]
        + bytes([0x0F, 0xAE, 0x20])         # xsave [rax]
        + bytes([0x0F, 0xAE, 0x28])         # xrstor [rax]
        + bytes([0x0F, 0x18, 0x08])         # prefetcht0 [rax]
        + bytes([0x0F, 0x0D, 0x08])         # prefetchw [rax]
        + bytes([0x66, 0x0F, 0x38, 0x82, 0x01])  # invpcid rax, [rcx]
    )
    assert expected_x64 in raw_x64, "missing expected P3 x64 opcode sequence in .o"

    a64_obj = os.path.join(tmp, "p3_a64.o")
    a64_s = os.path.join(tmp, "p3_a64.xu")
    open(a64_s, "w").write("""@p3_a64
$freestanding
#core/arch
@export("p3_a64_asm")
pub fn p3_a64_asm() {
    unsafe {
        arch.arm64_gicv3_send_sgi1(u64(0))
        asm!("msr icc_asgi1r_el1, x0; msr icc_sgi0r_el1, x0; msr icc_dir_el1, x0; mrs x0, icc_rpr_el1; mrs x0, icc_hppir1_el1; mrs x0, icc_iar0_el1; msr icc_eoir0_el1, x0; msr icc_igrpen0_el1, x0")
    }
}
""")
    run([XU, "build", "--target=arm64-none", "--emit-obj", a64_s, "-o", a64_obj])
    raw_a64 = open(a64_obj, "rb").read()
    expected_a64 = b"".join(w.to_bytes(4, "little") for w in [
        0xD5100000 | 0x8CBC0 | 0,  # msr icc_asgi1r_el1, x0
        0xD5100000 | 0x8CBE0 | 0,  # msr icc_sgi0r_el1, x0
        0xD5100000 | 0x8CB20 | 0,  # msr icc_dir_el1, x0
        0xD5300000 | 0x8CB60 | 0,  # mrs x0, icc_rpr_el1
        0xD5300000 | 0x8CC40 | 0,  # mrs x0, icc_hppir1_el1
        0xD5300000 | 0x8C800 | 0,  # mrs x0, icc_iar0_el1
        0xD5100000 | 0x8C820 | 0,  # msr icc_eoir0_el1, x0
        0xD5100000 | 0x8CCC0 | 0,  # msr icc_igrpen0_el1, x0
    ])
    assert expected_a64 in raw_a64, "missing expected P3 ARM64 GICv3 sysreg sequence in .o"

    rv_obj = os.path.join(tmp, "p3_rv.o")
    rv_s = os.path.join(tmp, "p3_rv.xu")
    open(rv_s, "w").write("""@p3_rv
$freestanding
#core/arch
@export("p3_rv_asm")
pub fn p3_rv_asm() {
    unsafe {
        arch.rv64_cbo_clean(u64(0x1000))
        asm!("cbo.inval a0; cbo.clean a0; cbo.flush a0; cbo.zero a0")
    }
}
""")
    run([XU, "build", "--target=riscv64-none", "--emit-obj", rv_s, "-o", rv_obj])
    raw_rv = open(rv_obj, "rb").read()
    expected_rv = b"".join(w.to_bytes(4, "little") for w in [
        0x0000200F | (10 << 15),  # cbo.inval a0
        0x0010200F | (10 << 15),  # cbo.clean a0
        0x0020200F | (10 << 15),  # cbo.flush a0
        0x0040200F | (10 << 15),  # cbo.zero a0
    ])
    assert expected_rv in raw_rv, "missing expected P3 RV64 Zicbom/Zicboz sequence in .o"
    print("[PASS] 3. Kernel P3 asm! encodings (x64 invpcid/clwb/xsave/prefetch, ARM64 GICv3, RV64 CBO) + #core/arch wrappers verified")


def test_acpi_srat_dmar(tmp):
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
    $srat_buf := [256]u8{{}}
    $dmar_buf := [160]u8{{}}
    sim_hhdm := u64(0x0000100000000000u64)

    unsafe {{
        rsdp := ((($&rsdp_buf[0]) as *raw u8) as u64)
        xsdt := ((($&xsdt_buf[0]) as *raw u8) as u64)
        srat := ((($&srat_buf[0]) as *raw u8) as u64)
        dmar := ((($&dmar_buf[0]) as *raw u8) as u64)

        // SRAT (48 + 16 + 40 + 24 + 18 = 146)
        *((srat + u64(0)) as *raw u8) = u8(83) // "SRAT"
        *((srat + u64(1)) as *raw u8) = u8(82)
        *((srat + u64(2)) as *raw u8) = u8(65)
        *((srat + u64(3)) as *raw u8) = u8(84)
        w32(srat, 4, u32(146))
        *((srat + u64(8)) as *raw u8) = u8(3)
        $o := 48
        // Type 0: LAPIC (16) dom=0x01000002 (lo=2, hi_b9=0, hi_b11=1), apic=5, flags=1
        *((srat + u64(o)) as *raw u8) = u8(0)
        *((srat + u64(o + 1)) as *raw u8) = u8(16)
        *((srat + u64(o + 2)) as *raw u8) = u8(2)
        *((srat + u64(o + 3)) as *raw u8) = u8(5)
        w32(srat, o + 4, u32(1))
        *((srat + u64(o + 11)) as *raw u8) = u8(1)
        o += 16
        // Type 1: MEM (40) dom=2, base=0x100000000, len=0x80000000, flags=1
        *((srat + u64(o)) as *raw u8) = u8(1)
        *((srat + u64(o + 1)) as *raw u8) = u8(40)
        w32(srat, o + 2, u32(2))
        w64(srat, o + 8, u64(0x100000000u64))
        w64(srat, o + 16, u64(0x80000000u64))
        w32(srat, o + 28, u32(1))
        o += 40
        // Type 2: X2APIC (24) dom=3, x2apic=0x201, flags=1
        *((srat + u64(o)) as *raw u8) = u8(2)
        *((srat + u64(o + 1)) as *raw u8) = u8(24)
        w32(srat, o + 4, u32(3))
        w32(srat, o + 8, u32(0x201))
        w32(srat, o + 12, u32(1))
        o += 24
        // Type 3: GICC (18) dom=4, uid=7, flags=1
        *((srat + u64(o)) as *raw u8) = u8(3)
        *((srat + u64(o + 1)) as *raw u8) = u8(18)
        w32(srat, o + 2, u32(4))
        w32(srat, o + 6, u32(7))
        w32(srat, o + 10, u32(1))
        fix_checksum(srat, 146, 9)

        // DMAR (48 + 16 + 24 = 88)
        *((dmar + u64(0)) as *raw u8) = u8(68) // "DMAR"
        *((dmar + u64(1)) as *raw u8) = u8(77)
        *((dmar + u64(2)) as *raw u8) = u8(65)
        *((dmar + u64(3)) as *raw u8) = u8(82)
        w32(dmar, 4, u32(88))
        *((dmar + u64(8)) as *raw u8) = u8(1)
        *((dmar + u64(36)) as *raw u8) = u8(47)
        *((dmar + u64(37)) as *raw u8) = u8(3)
        // Type 0: DRHD (16)
        w16(dmar, 48, u16(0))
        w16(dmar, 50, u16(16))
        *((dmar + u64(52)) as *raw u8) = u8(1)
        w16(dmar, 54, u16(0))
        w64(dmar, 56, u64(0xFED90000u64))
        // Type 1: RMRR (24)
        w16(dmar, 64, u16(1))
        w16(dmar, 66, u16(24))
        w16(dmar, 70, u16(2))
        w64(dmar, 72, u64(0x7F000000u64))
        w64(dmar, 80, u64(0x7FFFFFFFu64))
        fix_checksum(dmar, 88, 9)

        // XSDT with 2 entries (52 bytes)
        *((xsdt + u64(0)) as *raw u8) = u8(88)
        *((xsdt + u64(1)) as *raw u8) = u8(83)
        *((xsdt + u64(2)) as *raw u8) = u8(68)
        *((xsdt + u64(3)) as *raw u8) = u8(84)
        w32(xsdt, 4, u32(52))
        w64(xsdt, 36, srat - sim_hhdm)
        w64(xsdt, 44, dmar - sim_hhdm)
        fix_checksum(xsdt, 52, 9)

        // RSDP v2 (36 bytes)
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

        fs := acpi.find_srat_hhdm(rsdp, sim_hhdm)
        fd := acpi.find_dmar_hhdm(rsdp, sim_hhdm)
        if fs != srat || fd != dmar {{
            m := "ACPI3_FIND_FAIL\\n"
            emit_str(&m)
            park_cpu()
            << 1
        }}

        $si := acpi.SratInfo{{cpu_count: 0, cpus: [32]acpi.SratCpuAffinity{{}}, mem_count: 0, mems: [16]acpi.SratMemAffinity{{}}}}
        $di := acpi.DmarInfo{{host_addr_width: u8(0), flags: u8(0), drhd_count: 0, drhds: [8]acpi.DmarDrhd{{}}, rmrr_count: 0, rmrrs: [8]acpi.DmarRmrr{{}}}}
        if !acpi.parse_srat(fs, ($&si) as *raw acpi.SratInfo) || !acpi.parse_dmar(fd, ($&di) as *raw acpi.DmarInfo) {{
            m := "ACPI3_PARSE_FAIL\\n"
            emit_str(&m)
            park_cpu()
            << 1
        }}
        if si.cpu_count != 3 || si.cpus[0].domain != u32(0x01000002) || si.cpus[0].apic_id != u32(5) ||
           si.cpus[1].domain != u32(3) || si.cpus[1].apic_id != u32(0x201) ||
           si.cpus[2].domain != u32(4) || si.cpus[2].apic_id != u32(7) ||
           si.mem_count != 1 || si.mems[0].base_addr != u64(0x100000000u64) || si.mems[0].length != u64(0x80000000u64) ||
           di.host_addr_width != u8(47) || di.flags != u8(3) ||
           di.drhd_count != 1 || di.drhds[0].reg_base != u64(0xFED90000u64) ||
           di.rmrr_count != 1 || di.rmrrs[0].segment != u16(2) || di.rmrrs[0].limit_addr != u64(0x7FFFFFFFu64) {{
            m := "ACPI3_FIELD_FAIL\\n"
            emit_str(&m)
            park_cpu()
            << 1
        }}
    }}

    ok := "ACPI_SRAT_DMAR_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "acpi_srat_dmar", src, "ACPI_SRAT_DMAR_OK")
    print("[PASS] 4. #core/acpi SRAT & DMAR parsing with HHDM verified on 3-arch QEMU")


def test_pci_msix_bar64(tmp):
    src = f"""@main
$freestanding
#core/arch
#core/pci

{SERIAL_HELPER}

fn w32(base u64, off int, v u32) {{
    unsafe {{
        *((base + u64(off)) as *raw u32) = v
    }}
}}

pub fn main() int {{
    $cfg := [256]u8{{}}
    $msix_tbl := [64]u8{{}}
    unsafe {{
        eb := ((($&cfg[0]) as *raw u8) as u64)
        // Put dev=0, func=0 config space at offset 0 of ECAM
        w32(eb, 0x00, u32(0x10011AF4))
        w32(eb, 0x04, u32(0x00100006)) // Status bit 4 (Capabilities List) | Command MEM+BM
        // Cap ptr at 0x34 -> 0x50
        *((eb + u64(0x34)) as *raw u8) = u8(0x50)
        // BAR0+BAR1 = 64-bit MEM BAR at 0x00000008_FEBD0000 (type=0x04)
        w32(eb, 0x10, u32(0xFEBD0004))
        w32(eb, 0x14, u32(0x00000008))
        // BAR2 = 32-bit MEM BAR at 0xC0001000
        w32(eb, 0x18, u32(0xC0001000))
        // MSI-X cap at 0x50: id=0x11, next=0, msg_ctrl=(4-1=3)
        w32(eb, 0x50, u32(0x00030011))
        // Table BAR1 + offset 0x2000
        w32(eb, 0x54, u32(0x00002001))
        // PBA BAR2 + offset 0x4000
        w32(eb, 0x58, u32(0x00004002))

        b64 := pci.ecam_read_bar64(eb, u8(0), u8(0), u8(0), u8(0))
        b32 := pci.ecam_read_bar64(eb, u8(0), u8(0), u8(0), u8(2))
        $pbar := u8(0)
        $poff := u32(0)
        ok_pba := pci.ecam_msix_pba_info(eb, u8(0), u8(0), u8(0), ($&pbar) as *raw u8, ($&poff) as *raw u32)
        pci.ecam_disable_intx(eb, u8(0), u8(0), u8(0))
        cmd_after := pci.ecam_read16(eb, u8(0), u8(0), u8(0), u16(0x04))
        ok_fmask1 := pci.ecam_msix_set_function_mask(eb, u8(0), u8(0), u8(0), true)
        ctrl_masked := pci.ecam_read16(eb, u8(0), u8(0), u8(0), u16(0x52))
        ok_fmask0 := pci.ecam_msix_set_function_mask(eb, u8(0), u8(0), u8(0), false)
        ctrl_unmasked := pci.ecam_read16(eb, u8(0), u8(0), u8(0), u16(0x52))

        tbl_v := ((($&msix_tbl[0]) as *raw u8) as u64)
        pci.ecam_msix_set_entry_raw(tbl_v, u16(1), u64(0xFEE00000), u32(0x50))
        pci.pci_msix_mask_entry(tbl_v, u16(1), true)
        vctl1 := volatile_read((tbl_v + u64(16) + u64(12)) as *raw u32)
        pci.pci_msix_mask_entry(tbl_v, u16(1), false)
        vctl0 := volatile_read((tbl_v + u64(16) + u64(12)) as *raw u32)

        if b64 != u64(0x00000008FEBD0000u64) || b32 != u64(0xC0001000u64) ||
           !ok_pba || pbar != u8(2) || poff != u32(0x4000) ||
           (cmd_after & u16(pci.PCI_CMD_INTX_DISABLE)) == u16(0) ||
           !ok_fmask1 || (ctrl_masked & u16(0x4000)) == u16(0) ||
           !ok_fmask0 || (ctrl_unmasked & u16(0x4000)) != u16(0) ||
           vctl1 != u32(1) || vctl0 != u32(0) {{
            m := "PCI_MSIX_FAIL\\n"
            emit_str(&m)
            park_cpu()
            << 1
        }}
    }}

    ok := "PCI_MSIX_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "pci_msix", src, "PCI_MSIX_OK")
    print("[PASS] 5. #core/pci ECAM BAR64, INTx disable, MSI-X PBA & vector/function mask verified on 3-arch QEMU")


def test_freestanding_dwarf_and_enum(tmp):
    src_text = """@dwarf_test
$freestanding

@repr("u8")
enum Mode {
    Init = 1
    Active = 2
}

@repr("C")
struct FrameInfo {
    pub mode Mode
    pub count u32
}

@export("dwarf_entry")
pub fn dwarf_entry(x u32) u32 {
    fi := FrameInfo{mode: Mode.Active, count: x}
    if fi.mode == Mode.Active {
        << fi.count + u32(u8(fi.mode))
    }
    << x
}
"""
    src = os.path.join(tmp, "dwarf_enum.xu")
    open(src, "w").write(src_text)
    for tgt in ("x64-none", "arm64-none", "riscv64-none"):
        obj = os.path.join(tmp, f"dwarf_{tgt}.o")
        run([XU, "build", f"--target={tgt}", "-g", "--emit-obj", src, "-o", obj])
        secs = elf64_section_names(open(obj, "rb").read())
        assert ".debug_info" in secs and ".debug_line" in secs, f"{tgt} missing DWARF sections: {secs}"
    print("[PASS] 6. Freestanding -g --emit-obj emits .debug_info & .debug_line across all 3 arches")


def main():
    with tempfile.TemporaryDirectory(prefix="xu_p3_") as tmp:
        test_c_abi_enums_qemu(tmp)
        test_negative_enum_checks(tmp)
        test_asm_encodings_and_wrappers(tmp)
        test_acpi_srat_dmar(tmp)
        test_pci_msix_bar64(tmp)
        test_freestanding_dwarf_and_enum(tmp)
    print("\nALL 6 P3 TEST GROUPS PASSED")


if __name__ == "__main__":
    main()
