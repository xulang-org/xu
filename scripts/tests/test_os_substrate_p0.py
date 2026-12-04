#!/usr/bin/env python3
"""P0 OS-substrate verification suite for Xu freestanding/compiler/core fixes."""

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


def host_target():
    sys_name = platform.system()
    mach = platform.machine().lower()
    if sys_name == "Darwin":
        return "macos-arm64" if mach in ("arm64", "aarch64") else "macos-x64"
    if sys_name == "Linux":
        return "linux-arm64" if mach in ("arm64", "aarch64") else "linux-x64"
    raise RuntimeError(f"unsupported host: {sys_name} {mach}")


def parse_elf64_sym_bytes(path, sym_name):
    data = open(path, "rb").read()
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sections.append(struct.unpack_from("<IIQQQQIIQQ", data, off))
    shstr_off = sections[e_shstrndx][4]
    shstr_sz = sections[e_shstrndx][5]
    shstr = data[shstr_off:shstr_off + shstr_sz]

    def sname(idx):
        end = shstr.find(b"\x00", idx)
        return shstr[idx:end].decode("ascii", "replace")

    symtab = None
    strtab = None
    text_sec = None
    for s in sections:
        nm = sname(s[0])
        if nm == ".symtab":
            symtab = s
        elif nm == ".strtab":
            strtab = s
        elif nm == ".text":
            text_sec = s
    assert symtab is not None and strtab is not None and text_sec is not None
    strs = data[strtab[4]:strtab[4] + strtab[5]]
    sym_data = data[symtab[4]:symtab[4] + symtab[5]]
    entsize = symtab[9] or 24
    syms = []
    for off in range(0, len(sym_data), entsize):
        st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from(
            "<IBBHQQ", sym_data, off
        )
        end = strs.find(b"\x00", st_name)
        nm = strs[st_name:end].decode("ascii", "replace")
        syms.append((nm, st_info, st_shndx, st_value))

    target_off = None
    next_off = text_sec[5]
    text_idx = sections.index(text_sec)
    for nm, _info, shndx, val in syms:
        if shndx == text_idx:
            if nm == sym_name:
                target_off = val
            elif target_off is not None and val > target_off and val < next_off:
                next_off = val
    # Handle aliases at identical offset cleanly by scanning all sorted text offsets
    if target_off is not None:
        text_offs = sorted(
            val for _nm, _info, shndx, val in syms if shndx == text_idx and val > target_off
        )
        if text_offs:
            next_off = text_offs[0]
        return data[text_sec[4] + target_off:text_sec[4] + next_off], syms
    return None, syms


def test_gvn_barrier_soundness(tmp):
    src = os.path.join(tmp, "gvn_barrier.xu")
    exe = os.path.join(tmp, "gvn_barrier")
    open(src, "w").write("""@main

fn fence_wrap() {
    unsafe {
        asm!("compiler_fence")
    }
}

fn mutate_via_ptr(p *raw int, v int) {
    unsafe {
        *p = v
    }
}

fn check_barrier(a $&int, alias *raw int) int {
    first := *a
    mutate_via_ptr(alias, 99)
    fence_wrap()
    second := *a
    << first * 1000 + second
}

fn main() int {
    $x := 7
    p := ($&x) as *raw int
    res := check_barrier($&x, p)
    println(res)
    if res != 7099 { << 1 }
    << 0
}
""")
    run([XU, "build", src, "-o", exe])
    p = run([exe])
    assert p.stdout.strip() == "7099", p.stdout
    print("[PASS] 1. GVN/LICM fence & volatile wrapper soundness")


def test_asm_clobber_preservation(tmp):
    src = os.path.join(tmp, "asm_clob.xu")
    exe = os.path.join(tmp, "asm_clob")
    arch = platform.machine().lower()
    if arch in ("arm64", "aarch64"):
        # Mutate x19 inside asm using .u32 (movz x19, #0x1234 = 0xD2824693) while live locals span across it
        asm_stmt = 'asm(".u32 0xD2824693", clobber("x19"))'
        # Mutate caller-saved x9 in a small leaf function (movz x9, #0x1234 = 0xD2824689)
        leaf_asm = 'asm(".u32 0xD2824689", clobber("x9"))'
    else:
        # Mutate rbx inside asm using .byte (mov ebx, 0x1234 = bb 34 12 00 00)
        asm_stmt = 'asm(".byte 0xbb, 0x34, 0x12, 0x00, 0x00", clobber("rbx"))'
        # Mutate caller-saved r10 (mov r10d, 0x1234 = 41 ba 34 12 00 00)
        leaf_asm = 'asm(".byte 0x41, 0xba, 0x34, 0x12, 0x00, 0x00", clobber("r10"))'
    open(src, "w").write(f"""@main

fn helper(v int) int {{
    << v + 1
}}

fn leaf_clob(x int, y int) int {{
    unsafe {{
        {leaf_asm}
    }}
    << x + y
}}

fn main() int {{
    $a := helper(10)
    $b := helper(20)
    $c := helper(30)
    $d := helper(40)
    $e := helper(50)
    $f := helper(60)
    unsafe {{
        {asm_stmt}
    }}
    sum := a + b + c + d + e + f + leaf_clob(1, 2)
    println(sum)
    if sum != 219 {{ << 1 }}
    << 0
}}
""")
    run([XU, "build", src, "-o", exe])
    p = run([exe])
    assert p.stdout.strip() == "219", p.stdout
    print("[PASS] 2. Inline asm clobber(...) callee/caller register preservation")


def test_naked_with_ops_and_no_sse_and_multi_tu(tmp):
    has_ld = shutil.which("x86_64-elf-ld") is not None
    tu1 = os.path.join(tmp, "tu1.xu")
    tu2 = os.path.join(tmp, "tu2.xu")
    o1 = os.path.join(tmp, "tu1.o")
    o2 = os.path.join(tmp, "tu2.o")
    elf = os.path.join(tmp, "linked.elf")

    open(tu1, "w").write("""@main
#core/mem
#core/sync

extern "C" fn tu2_add(a int, b int) int

@weak
@export("weak_hook")
pub fn weak_hook() int {
    << 1
}

@naked
@export("naked_ret")
pub fn naked_ret() {
    unsafe {
        asm(".byte 0xC3", clobber("cc"))
    }
}

pub fn call_weak_and_lock() int {
    $lk := sync.irq_spinlock_new()
    lk.lock()
    v := weak_hook()
    lk.unlock()
    << v
}

pub fn main() int {
    $buf := [8]u8{}
    unsafe {
        mem.memset(($&buf[0]) as *raw u8, u8(0), 8)
        << tu2_add(call_weak_and_lock(), 10)
    }
}
""")
    open(tu2, "w").write("""@main
#core/mem

@export("weak_hook")
pub fn weak_hook() int {
    << 42
}

@export("tu2_add")
pub fn tu2_add(a int, b int) int {
    $buf := [4]u8{}
    unsafe {
        mem.memset(($&buf[0]) as *raw u8, u8(0), 4)
    }
    << a + b
}
""")
    run([XU, "build", "--target=x64-none", "--no-sse", "--emit-obj", tu1, "-o", o1])
    run([XU, "build", "--target=x64-none", "--no-sse", "--emit-obj", tu2, "-o", o2])

    # 3. @naked with @ops: emits actual 0xC3 bytes
    naked_bytes, syms1 = parse_elf64_sym_bytes(o1, "naked_ret")
    assert naked_bytes is not None and len(naked_bytes) >= 1 and naked_bytes[0] == 0xC3, f"naked_ret={naked_bytes!r}"
    print("[PASS] 3. @naked with @ops:/clobber emits actual machine code")

    # 4. @weak is STB_WEAK and call_weak_and_lock does NOT inline weak_hook() to 1
    weak_sym = [s for s in syms1 if s[0] == "weak_hook"]
    assert weak_sym and (weak_sym[0][1] >> 4) == 2, f"expected STB_WEAK for weak_hook, got {weak_sym}"
    # Also check call_weak_and_lock contains a call (0xE8) and not just `mov eax, 1`
    caller_bytes, _ = parse_elf64_sym_bytes(o1, "_xu_main_call_weak_and_lock")
    assert caller_bytes is not None and 0xE8 in caller_bytes, f"expected call reloc in caller: {caller_bytes!r}"
    print("[PASS] 4. @weak emits STB_WEAK and is not inlined")

    # 5. Multi-TU link without main in tu2 and without strong stub collision
    if has_ld:
        run(["x86_64-elf-ld", "-nostdlib", o1, o2, "-o", elf])
        print("[PASS] 5. Multi-TU x64-none --emit-obj links cleanly with x86_64-elf-ld")
    else:
        print("[SKIP] 5. x86_64-elf-ld not found")

    # 6. --no-sse __xu_start has no CR0/CR4 writes (0F 20 / 0F 22)
    start_bytes, _ = parse_elf64_sym_bytes(o1, "__xu_start")
    assert start_bytes is not None
    assert b"\x0f\x20\xc0" not in start_bytes and b"\x0f\x22\xc0" not in start_bytes, start_bytes.hex()
    assert b"\x0f\x20\xe0" not in start_bytes and b"\x0f\x22\xe0" not in start_bytes, start_bytes.hex()
    print("[PASS] 6. --no-sse __xu_start emits no SSE CR0/CR4 instructions")

    # 10d. IrqSpinlock lock/unlock contain no CPUID (0F A2)
    lock_bytes, _ = parse_elf64_sym_bytes(o1, "_xu_core_sync_IrqSpinlock_lock")
    unlock_bytes, _ = parse_elf64_sym_bytes(o1, "_xu_core_sync_IrqSpinlock_unlock")
    assert lock_bytes is not None, "missing _xu_core_sync_IrqSpinlock_lock"
    assert unlock_bytes is not None, "missing _xu_core_sync_IrqSpinlock_unlock"
    assert b"\x0f\xa2" not in lock_bytes, f"found cpuid in IrqSpinlock.lock: {lock_bytes.hex()}"
    assert b"\x0f\xa2" not in unlock_bytes, f"found cpuid in IrqSpinlock.unlock: {unlock_bytes.hex()}"
    print("[PASS] 10d. IrqSpinlock contains no cpuid instruction")


def test_unsafe_and_volatile_width_rejects(tmp):
    cases = [
        ("safe_asm", """@main
fn main() int {
    asm!("nop")
    << 0
}
""", "unsafe"),
        ("safe_volatile_read", """@main
fn main() int {
    p := 0x1000 as *raw u32
    _ := volatile_read(p)
    << 0
}
""", "unsafe"),
        ("safe_volatile_write", """@main
fn main() int {
    p := 0x1000 as *raw u32
    volatile_write(p, u32(1))
    << 0
}
""", "unsafe"),
        ("safe_raw_as_ref", """@main
fn main() int {
    p := 0x1000 as *raw u8
    _ := p as &u8
    << 0
}
""", "unsafe"),
        ("safe_raw_as_mutref", """@main
fn main() int {
    p := 0x1000 as *raw u8
    _ := p as $&u8
    << 0
}
""", "unsafe"),
        ("safe_raw_as_fn", """@main
fn main() int {
    p := 0x1000 as *raw u8
    _ := p as fn() int
    << 0
}
""", "unsafe"),
        ("safe_union_read", """@main
@repr("C")
union U {
    a u32
    b u8
}
fn main() int {
    u := U{a: u32(42)}
    _ := u.b
    << 0
}
""", "unsafe"),
        ("safe_union_write", """@main
@repr("C")
union U {
    a u32
    b u8
}
fn main() int {
    $u := U{a: u32(42)}
    u.b = u8(1)
    << 0
}
""", "unsafe"),
        ("volatile_write_width", """@main
fn main() int {
    p := 0x1000 as *raw u8
    x := 123456
    unsafe {
        volatile_write(p, x)
    }
    << 0
}
""", "mismatch"),
    ]
    for idx, (name, code, expect_sub) in enumerate(cases):
        src = os.path.join(tmp, f"{name}.xu")
        open(src, "w").write(code)
        p = run([XU, "check", "--target=x64-none", src], check=False)
        assert p.returncode != 0, f"{name} unexpectedly passed check!"
        combined = (p.stdout + p.stderr).lower()
        assert expect_sub in combined, f"{name} missing {expect_sub!r}: {combined}"
    print(f"[PASS] 7+8. All {len(cases)} unsafe & volatile_write width negative checks rejected")


def test_loong64_emachine(tmp):
    src = os.path.join(tmp, "loong.xu")
    elf = os.path.join(tmp, "loong.elf")
    open(src, "w").write("""@main
pub fn main() int {
    << 0
}
""")
    run([XU, "build", "--target=linux-loongarch64", src, "-o", elf])
    hdr = open(elf, "rb").read(24)
    e_machine = struct.unpack_from("<H", hdr, 18)[0]
    assert e_machine == 258, f"expected EM_LOONGARCH (258), got {e_machine}"
    print("[PASS] 9. linux-loongarch64 ELF e_machine == 258 (EM_LOONGARCH)")


def test_core_unit_fixes(tmp):
    src = os.path.join(tmp, "core_checks.xu")
    elf = os.path.join(tmp, "core_checks.elf")
    open(src, "w").write("""@main
#core/arch
#core/virtio
#core/net
#core/disk
#core/task
#core/mem

@align(16)
static $sb [2048]u8

fn serial_str(s &string) {
    for i in 0:s.len {
        unsafe { arch.out8(u16(0x3f8), u8(s[i])) }
    }
}

fn fail_code(code int) int {
    msg := "CORE_UNIT_FAIL\\n"
    serial_str(&msg)
    unsafe { arch.halt() }
    << code
}

fn main() int {
    if virtio.VIRTIO_DEV_GPU != 16 { << fail_code(1) }

    // TCP CLOSE_WAIT -> LAST_ACK -> CLOSED
    mac := net.MacAddr{b0: u8(1), b1: u8(2), b2: u8(3), b3: u8(4), b4: u8(5), b5: u8(6)}
    ip1 := net.ipv4_pack(u8(10), u8(0), u8(2), u8(15))
    ip2 := net.ipv4_pack(u8(10), u8(0), u8(2), u8(2))
    $c := net.tcp_conn_new(mac, mac, ip1, ip2, u16(1234), u16(80), u32(100))
    c.state = net.TCP_STATE_CLOSE_WAIT
    c.snd_una = u32(101)
    c.snd_nxt = u32(101)
    c.rcv_nxt = u32(201)
    $pkt := [256]u8{}
    unsafe {
        bp := ($&pkt[0]) as *raw u8
        if net.tcp_conn_build_fin(($&c) as *raw net.TcpConn, bp, 256) <= 0 { << fail_code(2) }
        if c.state != net.TCP_STATE_LAST_ACK { << fail_code(3) }
        ack_n := net.tcp_build_segment(bp, 256, &mac, &mac, ip2, ip1, u16(80), u16(1234), u32(201), u32(102), u8(net.TCP_ACK), u16(4096), 0 as *raw u8, 0)
        $iph := net.Ipv4Header{version_ihl: u8(0), tos: u8(0), total_len: u16(0), id: u16(0), flags_frag: u16(0), ttl: u8(0), proto: u8(0), checksum: u16(0), src_ip: u32(0), dst_ip: u32(0)}
        $tcph := net.TcpHeader{src_port: u16(0), dst_port: u16(0), seq: u32(0), ack: u32(0), data_off_flags: u16(0), window: u16(0), checksum: u16(0), urgent_ptr: u16(0)}
        $poff := 0
        $plen := 0
        $act := 0
        if !net.tcp_parse_segment(bp, ack_n, ($&iph) as *raw net.Ipv4Header, ($&tcph) as *raw net.TcpHeader, ($&poff) as *raw int, ($&plen) as *raw int) { << fail_code(4) }
        if !net.tcp_conn_on_segment(($&c) as *raw net.TcpConn, &iph, &tcph, plen, ($&act) as *raw int) { << fail_code(5) }
        if c.state != net.TCP_STATE_CLOSED || act != net.TCP_ACTION_CLOSED { << fail_code(6) }

        // TCP simultaneous close: FIN_WAIT_1 -> CLOSING -> TIME_WAIT
        $c2 := net.tcp_conn_new(mac, mac, ip1, ip2, u16(1235), u16(80), u32(100))
        c2.state = net.TCP_STATE_FIN_WAIT_1
        c2.snd_una = u32(101)
        c2.snd_nxt = u32(102)
        c2.rcv_nxt = u32(201)
        fin_n := net.tcp_build_segment(bp, 256, &mac, &mac, ip2, ip1, u16(80), u16(1235), u32(201), u32(101), u8(net.TCP_FIN | net.TCP_ACK), u16(4096), 0 as *raw u8, 0)
        if !net.tcp_parse_segment(bp, fin_n, ($&iph) as *raw net.Ipv4Header, ($&tcph) as *raw net.TcpHeader, ($&poff) as *raw int, ($&plen) as *raw int) { << fail_code(7) }
        if !net.tcp_conn_on_segment(($&c2) as *raw net.TcpConn, &iph, &tcph, plen, ($&act) as *raw int) { << fail_code(8) }
        if c2.state != net.TCP_STATE_CLOSING || act != net.TCP_ACTION_SEND_ACK { << fail_code(9) }
        ack2_n := net.tcp_build_segment(bp, 256, &mac, &mac, ip2, ip1, u16(80), u16(1235), u32(202), u32(102), u8(net.TCP_ACK), u16(4096), 0 as *raw u8, 0)
        if !net.tcp_parse_segment(bp, ack2_n, ($&iph) as *raw net.Ipv4Header, ($&tcph) as *raw net.TcpHeader, ($&poff) as *raw int, ($&plen) as *raw int) { << fail_code(10) }
        if !net.tcp_conn_on_segment(($&c2) as *raw net.TcpConn, &iph, &tcph, plen, ($&act) as *raw int) { << fail_code(11) }
        if c2.state != net.TCP_STATE_TIME_WAIT { << fail_code(12) }

        // ext2 incompat_features check
        sbp := ($&sb[0]) as *raw u8
        mem.memset(sbp, u8(0), 1024)
        disk.put_le32(((sbp as usize) + usize(32)) as *raw u8, u32(8192))
        disk.put_le32(((sbp as usize) + usize(40)) as *raw u8, u32(1024))
        *(((sbp as usize) + usize(56)) as *raw u8) = u8(0x53)
        *(((sbp as usize) + usize(57)) as *raw u8) = u8(0xEF)
        disk.put_le32(((sbp as usize) + usize(76)) as *raw u8, u32(1))
        disk.put_le32(((sbp as usize) + usize(96)) as *raw u8, u32(0x40)) // EXTENTS
        $esb := disk.Ext2Superblock{inodes_count: u32(0), blocks_count: u32(0), first_data_block: u32(0), block_size: u32(0), blocks_per_group: u32(0), inodes_per_group: u32(0), inode_size: u16(0), magic: u16(0), magic_pad: u32(0)}
        if disk.ext2_parse_superblock(sbp, ($&esb) as *raw disk.Ext2Superblock) { << fail_code(13) }
        disk.put_le32(((sbp as usize) + usize(96)) as *raw u8, u32(0x02)) // FILETYPE
        if !disk.ext2_parse_superblock(sbp, ($&esb) as *raw disk.Ext2Superblock) { << fail_code(14) }
    }

    // TaskContext.init x64 ABI stack alignment (sp % 16 == 8)
    $ctx := task.task_context_new()
    ctx.init(u64(0x401000), u64(0x200000))
    if (ctx.sp & u64(15)) != u64(8) { << fail_code(15) }

    ok_msg := "CORE_UNIT_PASS\\n"
    serial_str(&ok_msg)
    unsafe { arch.halt() }
    << 0
}
""")
    # Check it compiles cleanly on x64-none, arm64-none, and riscv64-none
    run([XU, "build", "--target=x64-none", "--no-sse", src, "-o", elf])
    run([XU, "build", "--target=arm64-none", "--no-sse", src, "-o", elf + ".a64"])
    run([XU, "build", "--target=riscv64-none", "--no-sse", src, "-o", elf + ".rv64"])
    # Execute x64-none binary in QEMU to verify all assertions at runtime
    q = subprocess.Popen(
        ["qemu-system-x86_64", "-kernel", elf, "-serial", "stdio", "-display", "none", "-no-reboot"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        out, _ = q.communicate(timeout=4)
    except subprocess.TimeoutExpired:
        q.kill()
        out, _ = q.communicate()
    assert "CORE_UNIT_PASS" in out, f"core_checks QEMU failed:\n{out}"
    print("[PASS] 10a-c. #core/{virtio,net,disk,task} unit (QEMU) & multi-arch build checks")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_gvn_barrier_soundness(tmp)
        test_asm_clobber_preservation(tmp)
        test_naked_with_ops_and_no_sse_and_multi_tu(tmp)
        test_unsafe_and_volatile_width_rejects(tmp)
        test_loong64_emachine(tmp)
        test_core_unit_fixes(tmp)
    print("ALL P0 OS-SUBSTRATE CHECKS PASSED!")


if __name__ == "__main__":
    main()
