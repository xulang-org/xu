#!/usr/bin/env python3
"""P1 Batch 2 verification suite: freestanding errors/hooks, *raw T indexing/arith, and #core upgrades."""

import os
import select
import shutil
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


def test_zero_heap_errors_enum_assert(tmp):
    src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

struct ErrDivZero {{}}
pub fn (e ErrDivZero) msg() string {{ << "div0" }}

enum Op {{
    Add
    Sub
    Scale(int)
}}

fn fail_code(c int) int {{
    m := "ZH_ERR_FAIL\\n"
    emit_str(&m)
    park_cpu()
    << c
}}

fn divide_safe(a int, b int) int {{
    if b == 0 {{
        >> ErrDivZero{{}}
    }}
    << a / b
}}

fn eval_op(op Op, x int, y int) int {{
    v := divide_safe(x, y) >>>
    match op {{
        Op.Add {{ << v + 1 }}
        Op.Sub {{ << v - 1 }}
        Op.Scale(k) {{ << v * k }}
    }}
}}

fn run_zero_heap_ok() int {{
    << eval_op(Op.Scale(3), 20, 4) >>> (e) {{
        _ := e
        << -1
    }}
}}

fn run_zero_heap_catch() int {{
    v := eval_op(Op.Add, 10, 0) >>> (e) {{
        if e is ErrDivZero {{
            << 77
        }}
        << -1
    }}
    << v
}}

pub fn main() int {{
    assert(true, "assert ok")
    if run_zero_heap_ok() != 15 {{ << fail_code(1) }}
    if run_zero_heap_catch() != 77 {{ << fail_code(2) }}

    ok := "ZERO_HEAP_ERR_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "zero_heap_err", src, "ZERO_HEAP_ERR_OK")
    print("[PASS] 1. Freestanding zero-heap >>/>>> + enum/match + assert(true) verified on 3-arch QEMU")


def test_freestanding_assert_panic_hook(tmp):
    src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

@panic_handler
pub fn kernel_panic(code int) {{
    if code == 3 {{
        ok := "ASSERT_PANIC_CODE3_OK\\n"
        emit_str(&ok)
    }} else {{
        bad := "ASSERT_PANIC_BAD\\n"
        emit_str(&bad)
    }}
    park_cpu()
}}

pub fn main() int {{
    assert(false, "boom")
    << 0
}}
"""
    build_and_run_3arch(tmp, "assert_panic", src, "ASSERT_PANIC_CODE3_OK")
    print("[PASS] 2. Freestanding assert(false) invokes @panic_handler(3) on 3-arch QEMU")


def test_kalloc_payload_error_str_and_iface(tmp):
    src = f"""@main
$freestanding
#core/arch
#core/alloc

{SERIAL_HELPER}

@align(16)
static $kheap_mem [16384]u8
static $kheap alloc.LinkedListAllocator
static $kheap_ready bool

fn ensure_kheap() {{
    unsafe {{
        if !kheap_ready {{
            p := ($&kheap_mem[0]) as *raw u8
            hp := ($&kheap) as *raw alloc.LinkedListAllocator
            kheap_ready = alloc.linked_list_init(hp, p, usize(16384))
        }}
    }}
}}

@export("__xu_kalloc")
pub fn kernel_kalloc(size usize) *raw u8 {{
    ensure_kheap()
    unsafe {{
        << kheap.alloc_raw(size, usize(16))
    }}
}}

@export("__xu_kfree")
pub fn kernel_kfree(ptr *raw u8) {{
    unsafe {{
        _ := kheap.dealloc_raw(ptr)
    }}
}}

@panic_handler
pub fn kpanic(code int) {{
    m := "KALLOC_PANIC\\n"
    emit_str(&m)
    park_cpu()
}}

struct ErrIo {{
    code int
    lba u64
}}
pub fn (e ErrIo) msg() string {{ << "io" }}

struct ErrTimeout {{
    code int
}}
pub fn (e ErrTimeout) msg() string {{ << "disk timeout" }}

struct KernelAllocWrap {{
    heap *raw alloc.LinkedListAllocator
}}

pub fn (w KernelAllocWrap) alloc(layout alloc.Layout) *raw u8 {{
    if !layout.is_valid() || layout.size == 0 {{
        << 0 as *raw u8
    }}
    unsafe {{
        << (*w.heap).alloc_raw(usize(layout.size), usize(layout.align))
    }}
}}

pub fn (w KernelAllocWrap) dealloc(ptr *raw u8, _layout alloc.Layout) {{
    unsafe {{
        _ := (*w.heap).dealloc_raw(ptr)
    }}
}}

fn fail_msg() int {{
    m := "KALLOC_FAIL\\n"
    emit_str(&m)
    park_cpu()
    << 1
}}

fn trigger_payload(bad bool) int {{
    if bad {{
        >> ErrIo{{code: 42, lba: u64(77)}}
    }}
    << 9
}}

fn trigger_str(bad bool) int {{
    if bad {{
        >> ErrTimeout{{code: 5}}
    }}
    << 1
}}

fn use_global_alloc(ga alloc.GlobalAlloc) bool {{
    p := ga.alloc(alloc.layout_new(64, 16))
    if (p as usize) == usize(0) {{ << false }}
    unsafe {{ *p = u8(0x5A) }}
    ga.dealloc(p, alloc.layout_new(64, 16))
    << true
}}

fn check_payload_catch() bool {{
    _ := trigger_payload(true) >>> (e) {{
        if e is ErrIo {{
            io := ($&e) as ErrIo
            << io.code == 42 && io.lba == u64(77)
        }}
        << false
    }}
    << false
}}

fn check_str_catch() bool {{
    _ := trigger_str(true) >>> (e) {{
        msg := e.msg()
        << msg == "disk timeout"
    }}
    << false
}}

pub fn main() int {{
    if !check_payload_catch() {{ << fail_msg() }}
    if !check_str_catch() {{ << fail_msg() }}

    ensure_kheap()
    $before_used := usize(0)
    unsafe {{ before_used = kheap.used() }}
    if before_used != usize(0) {{ << fail_msg() }}

    $local_heap := alloc.LinkedListAllocator{{
        base: usize(0), end: usize(0), head: usize(0), bytes_used: usize(0),
        bytes_free: usize(0), block_count: usize(0), alloc_count: usize(0), free_count: usize(0)
    }}
    $lbuf := [2048]u8{{}}
    $wrap := KernelAllocWrap{{heap: 0 as *raw alloc.LinkedListAllocator}}
    unsafe {{
        lhp := ($&local_heap) as *raw alloc.LinkedListAllocator
        if !alloc.linked_list_init(lhp, ($&lbuf[0]) as *raw u8, usize(2048)) {{
            << fail_msg()
        }}
        wrap = KernelAllocWrap{{heap: lhp}}
    }}
    if !use_global_alloc(wrap) {{ << fail_msg() }}

    ok := "KALLOC_HOOKS_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "kalloc_hooks", src, "KALLOC_HOOKS_OK")
    print("[PASS] 3. Kernel __xu_kalloc/__xu_kfree enable payload errors, string errors, & struct@ on 3-arch QEMU")


def test_multi_tu_kalloc_override(tmp):
    if not shutil.which("x86_64-elf-ld"):
        print("[SKIP] 4. x86_64-elf-ld not installed")
        return
    tu1 = os.path.join(tmp, "mtu_kalloc.xu")
    tu2 = os.path.join(tmp, "mtu_worker.xu")
    o1 = os.path.join(tmp, "mtu1.o")
    o2 = os.path.join(tmp, "mtu2.o")
    elf = os.path.join(tmp, "mtu_kalloc.elf")

    open(tu1, "w").write(f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

@align(16)
static $arena [4096]u8
static $off usize

extern "C" fn worker_check() int

@export("__xu_kalloc")
pub fn kalloc(sz usize) *raw u8 {{
    unsafe {{
        aligned := (off + usize(15)) & (usize(0) - usize(16))
        if aligned + sz > usize(4096) {{ << 0 as *raw u8 }}
        p := (($&arena[0]) as *raw u8) + aligned
        off = aligned + sz
        << p
    }}
}}

@export("__xu_kfree")
pub fn kfree(_p *raw u8) {{}}

@panic_handler
pub fn khalt(_c int) {{
    m := "MTU_PANIC\\n"
    emit_str(&m)
    park_cpu()
}}

pub fn main() int {{
    $res := 0
    unsafe {{ res = worker_check() }}
    if res == 42 {{
        m := "MTU_KALLOC_OK\\n"
        emit_str(&m)
    }} else {{
        m := "MTU_KALLOC_BAD\\n"
        emit_str(&m)
    }}
    park_cpu()
    << 0
}}
""")

    open(tu2, "w").write("""@worker
$freestanding

struct ErrWorker {
    code int
}
pub fn (e ErrWorker) msg() string { << "tu2 err" }

fn worker_fail() int {
    >> ErrWorker{code: 42}
}

@export("worker_check")
pub fn worker_check() int {
    _ := worker_fail() >>> (e) {
        if e is ErrWorker {
            w := ($&e) as ErrWorker
            if w.code == 42 && e.msg() == "tu2 err" {
                << 42
            }
        }
        << 0
    }
    << 0
}
""")
    run([XU, "build", "--target=x64-none", "--no-sse", "--emit-obj", tu1, "-o", o1])
    run([XU, "build", "--target=x64-none", "--no-sse", "--emit-obj", tu2, "-o", o2])
    run(["x86_64-elf-ld", "-nostdlib", o1, o2, "-o", elf])

    def find_sym(path, name):
        data = open(path, "rb").read()
        e_shoff = int.from_bytes(data[40:48], "little")
        e_shentsize = int.from_bytes(data[58:60], "little")
        e_shnum = int.from_bytes(data[60:62], "little")
        e_shstrndx = int.from_bytes(data[62:64], "little")
        secs = [data[e_shoff + i * e_shentsize:e_shoff + (i + 1) * e_shentsize] for i in range(e_shnum)]
        shstr_off = int.from_bytes(secs[e_shstrndx][24:32], "little")
        shstr_sz = int.from_bytes(secs[e_shstrndx][32:40], "little")
        shstr = data[shstr_off:shstr_off + shstr_sz]
        symtab = strtab = None
        for s in secs:
            n_off = int.from_bytes(s[0:4], "little")
            nm = shstr[n_off:shstr.find(b"\x00", n_off)].decode("ascii", "replace")
            if nm == ".symtab":
                symtab = s
            elif nm == ".strtab":
                strtab = s
        assert symtab and strtab
        st_off, st_sz, ent = int.from_bytes(symtab[24:32], "little"), int.from_bytes(symtab[32:40], "little"), int.from_bytes(symtab[56:64], "little") or 24
        str_off, str_sz = int.from_bytes(strtab[24:32], "little"), int.from_bytes(strtab[32:40], "little")
        strs = data[str_off:str_off + str_sz]
        for off in range(st_off, st_off + st_sz, ent):
            nm_off = int.from_bytes(data[off:off + 4], "little")
            st_info = data[off + 4]
            st_shndx = int.from_bytes(data[off + 6:off + 8], "little")
            st_val = int.from_bytes(data[off + 8:off + 16], "little")
            nm = strs[nm_off:strs.find(b"\x00", nm_off)].decode("ascii", "replace")
            if nm == name and st_shndx != 0:
                return st_info >> 4, st_val, st_shndx
        return None

    b1, _v1, _ = find_sym(o1, "_runtime_core_missing_alloc")
    b2, _v2, _ = find_sym(o2, "_runtime_core_missing_alloc")
    b_elf, v_elf, _ = find_sym(elf, "_runtime_core_missing_alloc")
    assert b1 == 1, f"expected STB_GLOBAL in TU1, got {b1}"
    assert b2 == 2, f"expected STB_WEAK in TU2, got {b2}"
    assert b_elf == 1 and v_elf != 0, f"expected linked global _runtime_core_missing_alloc, got {(b_elf, v_elf)}"
    assert find_sym(elf, "__xu_kalloc") is not None and find_sym(elf, "worker_check") is not None
    print("[PASS] 4. Multi-TU --emit-obj strong/weak runtime hook resolution verified & linked via x86_64-elf-ld")


def test_raw_ptr_arith_and_index(tmp):
    src = f"""@main
$freestanding
#core/arch

{SERIAL_HELPER}

@repr("C")
struct Entry {{
    id u32
    val i64
}}

fn fail_r(c int) int {{
    m := "RAWPTR_FAIL\\n"
    emit_str(&m)
    park_cpu()
    << c
}}

pub fn main() int {{
    $bytes := [16]u8{{}}
    $ints := [6]i32{{}}
    $entries := [4]Entry{{}}
    unsafe {{
        bp := ($&bytes[0]) as *raw u8
        bp[0] = u8(0x11)
        *(bp + 3) = u8(0x44)
        bp2 := bp + 5
        *(bp2 - 2) = u8(0x22)
        if bp[0] != u8(0x11) || bp[3] != u8(0x22) {{ << fail_r(1) }}
        if (bp2 - bp) != 5 || (bp - bp2) != -5 {{ << fail_r(2) }}
        if bp2[-5] != u8(0x11) {{ << fail_r(3) }}

        ip := ($&ints[0]) as *raw i32
        ip[0] = i32(-10)
        ip[2] = i32(100)
        ip[2] += i32(25)
        ip3 := ip + 3
        ip3[-1] -= i32(5)
        if ip[0] != i32(-10) || ip[2] != i32(120) {{ << fail_r(4) }}

        ep := ($&entries[0]) as *raw Entry
        for i in 0:4 {{
            ep[i] = Entry{{id: u32(i + 1), val: i64(i * 100)}}
        }}
        ep[2].val = i64(999)
        ep2 := ep + 2
        if (ep2 - ep) != 2 || ep2[0].id != u32(3) || ep[2].val != i64(999) {{ << fail_r(5) }}
        if ep2[-1].id != u32(2) || ep2[-1].val != i64(100) {{ << fail_r(6) }}

        r_entry := &ep[1]
        if r_entry.id != u32(2) {{ << fail_r(7) }}
        mr_entry := $&ep[1]
        mr_entry.val += i64(50)
        if ep[1].val != i64(150) {{ << fail_r(8) }}
    }}
    ok := "RAWPTR_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "rawptr_ok", src, "RAWPTR_OK")

    neg_cases = [
        ("add", "fn f(p *raw u32) *raw u32 { << p + 1 }"),
        ("sub", "fn f(p *raw u32) *raw u32 { << p - 1 }"),
        ("diff", "fn f(a *raw u32, b *raw u32) int { << a - b }"),
        ("idx_read", "fn f(p *raw u32) u32 { << p[0] }"),
        ("idx_write", "fn f(p *raw u32) { p[0] = u32(1) }"),
    ]
    for name, body in neg_cases:
        nsrc = os.path.join(tmp, f"neg_{name}.xu")
        open(nsrc, "w").write(f"@main\n$freestanding\n{body}\npub fn main() int {{ << 0 }}\n")
        p = run([XU, "check", "--target=x64-none", nsrc], check=False)
        assert p.returncode != 0, f"expected unsafe error for {name}"
        assert "unsafe" in (p.stdout + p.stderr).lower(), p.stderr
    print("[PASS] 5. *raw T arithmetic & indexing (+/-/diff/p[i]/p[i].f/&p[i]/unsafe guard) verified on 3-arch QEMU")


def test_core_mmu_arch_alloc_sync(tmp):
    src = f"""@main
$freestanding
#core/arch
#core/mmu
#core/alloc
#core/sync
#core/mem

{SERIAL_HELPER}

@align(4096)
static $pt_pool [65536]u8

@align(4096)
static $buddy_mem [65536]u8
@align(16)
static $pool_mem [2048]u8
@align(16)
static $ll_mem [8192]u8
@align(64)
static $dma_buf [256]u8

static $woken_sum u64

struct ErrAbort {{}}
pub fn (e ErrAbort) msg() string {{ << "abort" }}

struct FakeVmCtx {{
    hhdm u64
    base_phys u64
    next_off usize
    limit usize
}}

fn vm_alloc_page(ctx *raw u8) u64 {{
    unsafe {{
        c := ctx as *raw FakeVmCtx
        if (*c).next_off + usize(4096) > (*c).limit {{
            << u64(0)
        }}
        p := (*c).base_phys + u64((*c).next_off)
        (*c).next_off += usize(4096)
        << p
    }}
}}

fn vm_alloc_fail(_ctx *raw u8) u64 {{
    << u64(0)
}}

fn on_wake_sum(n *raw sync.WaitNode) {{
    unsafe {{
        woken_sum += (*n).task_id + (*n).wake_arg
    }}
}}

fn preempt_early_err(ctr *raw u32) int {{
    _pg := sync.preempt_disable(ctr)
    if sync.preempt_count(ctr) != u32(1) {{ << 0 }}
    >> ErrAbort{{}}
}}

fn run_preempt_err(pcp *raw u32) int {{
    _ := preempt_early_err(pcp) >>> (_e) {{ << 1 }}
    << 0
}}

fn fail_c(c int) int {{
    unsafe {{
        emit_c(u8(69))
        emit_c(u8(48 + c / 10))
        emit_c(u8(48 + c % 10))
        emit_c(u8(10))
    }}
    park_cpu()
    << c
}}

pub fn main() int {{
    // --- A. #core/mmu HHDM writable page tables across x64, arm64, rv64 ---
    unsafe {{
        buf_vaddr := (($&pt_pool[0]) as *raw u8) as u64
        // Simulate non-zero HHDM by encoding phys = buf_vaddr - fake_hhdm
        fake_hhdm := u64(0x10000)
        $vm := FakeVmCtx{{
            hhdm: fake_hhdm,
            base_phys: buf_vaddr - fake_hhdm,
            next_off: usize(4096),
            limit: usize(65536)
        }}
        ctx := ($&vm) as *raw u8
        root := vm.base_phys
        mem.memset(($&pt_pool[0]) as *raw u8, u8(0), 65536)

        va := 0xFFFF800000201000u64
        pa := u64(0x0000000040501000)
        rc := mmu.x64_map_4k_hhdm(root, va, pa, mmu.X64_PTE_WRITABLE | mmu.X64_PTE_NX, fake_hhdm, vm_alloc_page, ctx)
        if rc != mmu.MMU_OK {{ << fail_c(1) }}
        pte := mmu.x64_walk_4k_hhdm(root, va, fake_hhdm)
        if mmu.x64_pte_phys(pte) != pa || (pte & mmu.X64_PTE_WRITABLE) == u64(0) || (pte & mmu.X64_PTE_NX) == u64(0) {{
            << fail_c(2)
        }}
        if mmu.x64_protect_4k_hhdm(root, va, u64(0), fake_hhdm) != mmu.MMU_OK {{ << fail_c(3) }}
        pte2 := mmu.x64_walk_4k_hhdm(root, va, fake_hhdm)
        if mmu.x64_pte_phys(pte2) != pa || (pte2 & mmu.X64_PTE_WRITABLE) != u64(0) {{ << fail_c(4) }}
        if mmu.x64_unmap_4k_hhdm(root, va, fake_hhdm) != pa {{ << fail_c(5) }}
        if mmu.x64_walk_4k_hhdm(root, va, fake_hhdm) != u64(0) {{ << fail_c(6) }}

        // 2M huge page + MMU_ERR_HUGE check
        va2m := 0xFFFF800000400000u64
        pa2m := u64(0x0000000080200000)
        if mmu.x64_map_2m_hhdm(root, va2m, pa2m, mmu.X64_PTE_WRITABLE, fake_hhdm, vm_alloc_page, ctx) != mmu.MMU_OK {{
            << fail_c(7)
        }}
        if mmu.x64_map_4k_hhdm(root, va2m + u64(0x1000), pa, mmu.X64_PTE_WRITABLE, fake_hhdm, vm_alloc_page, ctx) != mmu.MMU_ERR_HUGE {{
            << fail_c(8)
        }}
        // NOMEM check
        if mmu.x64_map_4k_hhdm(root, u64(0x0000100000001000), pa, mmu.X64_PTE_WRITABLE, fake_hhdm, vm_alloc_fail, ctx) != mmu.MMU_ERR_NOMEM {{
            << fail_c(9)
        }}

        // ARM64 HHDM map/protect (BBM)/unmap
        vm.next_off = usize(4096)
        mem.memset(($&pt_pool[0]) as *raw u8, u8(0), 65536)
        a_flags := mmu.ARM64_AF | mmu.ARM64_SH_INNER | mmu.ARM64_AP_RW_EL1
        if mmu.arm64_map_4k_hhdm(root, va, pa, a_flags, fake_hhdm, vm_alloc_page, ctx) != mmu.MMU_OK {{ << fail_c(10) }}
        if mmu.arm64_pte_phys(mmu.arm64_walk_4k_hhdm(root, va, fake_hhdm)) != pa {{ << fail_c(11) }}
        if mmu.arm64_protect_4k_hhdm(root, va, mmu.ARM64_AF | mmu.ARM64_AP_RO_EL1, fake_hhdm) != mmu.MMU_OK {{ << fail_c(12) }}
        if (mmu.arm64_walk_4k_hhdm(root, va, fake_hhdm) & mmu.ARM64_AP_RO_EL1) == u64(0) {{ << fail_c(13) }}
        if mmu.arm64_unmap_4k_hhdm(root, va, fake_hhdm) != pa {{ << fail_c(14) }}
        if mmu.arm64_walk_4k_hhdm(root, va, fake_hhdm) != u64(0) {{ << fail_c(15) }}

        // RV64 Sv39 HHDM map/protect/unmap
        vm.next_off = usize(4096)
        mem.memset(($&pt_pool[0]) as *raw u8, u8(0), 65536)
        rva := 0xFFFFFFC000201000u64
        rv_flags := mmu.RV64_PTE_R | mmu.RV64_PTE_W
        if mmu.rv64_sv39_map_4k_hhdm(root, rva, pa, rv_flags, fake_hhdm, vm_alloc_page, ctx) != mmu.MMU_OK {{ << fail_c(16) }}
        if mmu.rv64_sv39_pte_phys(mmu.rv64_sv39_walk_hhdm(root, rva, fake_hhdm)) != pa {{ << fail_c(17) }}
        if mmu.rv64_sv39_protect_4k_hhdm(root, rva, mmu.RV64_PTE_R | mmu.RV64_PTE_X, fake_hhdm) != mmu.MMU_OK {{ << fail_c(18) }}
        rpte := mmu.rv64_sv39_walk_hhdm(root, rva, fake_hhdm)
        if (rpte & mmu.RV64_PTE_X) == u64(0) || (rpte & mmu.RV64_PTE_W) != u64(0) {{ << fail_c(19) }}
        if mmu.rv64_sv39_unmap_4k_hhdm(root, rva, fake_hhdm) != pa {{ << fail_c(20) }}
        if mmu.rv64_sv39_walk_hhdm(root, rva, fake_hhdm) != u64(0) {{ << fail_c(21) }}

        // --- B. #core/arch DmaRegion ---
        d_addr := (($&dma_buf[0]) as *raw u8) as u64
        dma_coh := arch.dma_region_new(d_addr, d_addr, usize(128), true)
        dma_coh.sync_for_device(arch.DMA_TO_DEVICE)
        dma_coh.sync_for_cpu(arch.DMA_FROM_DEVICE)
        dma_nc := arch.dma_region_new(d_addr + u64(8), d_addr + u64(8), usize(96), false)
        dma_nc.sync_for_device(arch.DMA_TO_DEVICE)
        dma_nc.sync_for_cpu(arch.DMA_FROM_DEVICE)
        dma_nc.sync_for_device(arch.DMA_BIDIRECTIONAL)

        // --- C. #core/alloc O(1) Buddy, Pool & LinkedList.realloc ---
        $ba := alloc.BuddyAllocator{{
            base: u64(0), total_pages: usize(0), free_pages: usize(0),
            max_order: 0, pad0: u32(0), free_lists: [11]u64{{}}
        }}
        bbase := (($&buddy_mem[0]) as *raw u8) as u64
        if !alloc.buddy_init(($&ba) as *raw alloc.BuddyAllocator, bbase, usize(16)) {{ << fail_c(22) }}
        bp0 := ba.alloc_order(0)
        bp2 := ba.alloc_order(2)
        if bp0 == u64(0) || bp2 == u64(0) {{ << fail_c(23) }}
        // Fill allocated page with BUDDY_FREE_MAGIC; free_order must STILL succeed cleanly!
        (*(bp0 as *raw alloc.BuddyBlock)) = alloc.BuddyBlock{{
            next: u64(0), prev: u64(0), magic: u64(0x5855425544445946), order: u64(0)
        }}
        if !ba.free_order(bp0, 0) {{ << fail_c(24) }}
        if ba.free_order(bp0, 0) {{ << fail_c(25) }}
        if !ba.free_order(bp2, 2) {{ << fail_c(26) }}
        if ba.free_order(bp2, 0) {{ << fail_c(27) }}
        if ba.free_page_count() != usize(16) {{ << fail_c(28) }}

        // FixedPoolAllocator O(1) free + user magic collision safety
        $fp := alloc.FixedPoolAllocator{{
            base: usize(0), end: usize(0), slot_size: usize(0),
            capacity: usize(0), free_head: usize(0), free_count: usize(0)
        }}
        cap := alloc.fixed_pool_init(($&fp) as *raw alloc.FixedPoolAllocator, ($&pool_mem[0]) as *raw u8, usize(2048), usize(32), usize(16))
        if cap == usize(0) {{ << fail_c(29) }}
        s1 := fp.alloc_slot()
        if (s1 as usize) == usize(0) {{ << fail_c(30) }}
        *((s1 + 8) as *raw u64) = u64(0x5855504F4F4C4652) ^ u64(s1 as usize)
        if !fp.free_slot(s1) {{ << fail_c(31) }}
        if fp.free_slot(s1) {{ << fail_c(32) }}

        // LinkedListAllocator.realloc: shrink, grow in-place, relocate
        $ll := alloc.LinkedListAllocator{{
            base: usize(0), end: usize(0), head: usize(0), bytes_used: usize(0),
            bytes_free: usize(0), block_count: usize(0), alloc_count: usize(0), free_count: usize(0)
        }}
        if !alloc.linked_list_init(($&ll) as *raw alloc.LinkedListAllocator, ($&ll_mem[0]) as *raw u8, usize(8192)) {{
            << fail_c(33)
        }}
        p_a := ll.alloc_raw(usize(128), usize(16))
        p_b := ll.alloc_raw(usize(64), usize(16))
        p_a[0] = u8(0xAB)
        p_a[31] = u8(0xCD)
        // Shrink p_a in-place (frees tail adjacent to p_a)
        p_a2 := ll.realloc(p_a, usize(32), usize(16))
        if p_a2 != p_a || p_a2[0] != u8(0xAB) || p_a2[31] != u8(0xCD) {{ << fail_c(34) }}
        // Grow p_a in-place into newly created free tail
        p_a3 := ll.realloc(p_a2, usize(96), usize(16))
        if p_a3 != p_a2 || p_a3[0] != u8(0xAB) || p_a3[31] != u8(0xCD) {{ << fail_c(35) }}
        // Force relocate beyond p_b
        p_a4 := ll.realloc(p_a3, usize(512), usize(32))
        if (p_a4 as usize) == usize(0) || p_a4 == p_a3 || p_a4[0] != u8(0xAB) || p_a4[31] != u8(0xCD) {{
            << fail_c(36)
        }}
        // OOM realloc must preserve original block
        if (ll.realloc(p_a4, usize(100000), usize(16)) as usize) != usize(0) {{ << fail_c(37) }}
        if p_a4[0] != u8(0xAB) {{ << fail_c(38) }}
        _ := ll.dealloc_raw(p_b)
        _ := ll.dealloc_raw(p_a4)

        // --- D. #core/sync PaddedSpinlock, PreemptGuard, WaitQueue ---
        $ps := sync.padded_spinlock_new()
        if sizeof(sync.PaddedSpinlock) != 64 || alignof(sync.PaddedSpinlock) != 64 {{ << fail_c(39) }}
        if true {{
            _pg := ps.acquire()
            if ps.try_lock() {{ << fail_c(40) }}
        }}
        if !ps.try_lock() {{ << fail_c(41) }}
        ps.unlock()

        $pcnt := u32(0)
        pcp := ($&pcnt) as *raw u32
        pv := run_preempt_err(pcp)
        if pv != 1 || sync.preempt_count(pcp) != u32(0) {{ << fail_c(42) }}

        $wq := sync.wait_queue_new()
        $n1 := sync.wait_node_new(u64(10))
        $n2 := sync.wait_node_new(u64(20))
        $n3 := sync.wait_node_new(u64(30))
        p1 := ($&n1) as *raw sync.WaitNode
        p2 := ($&n2) as *raw sync.WaitNode
        p3 := ($&n3) as *raw sync.WaitNode
        if !wq.enqueue(p1, u64(10)) || wq.enqueue(p1, u64(10)) {{ << fail_c(43) }}
        if !wq.enqueue(p2, u64(20)) || !wq.enqueue(p3, u64(30)) {{ << fail_c(44) }}
        if !wq.remove(p2) || wq.remove(p2) {{ << fail_c(45) }}
        if wq.len() != usize(2) {{ << fail_c(46) }}
        w1 := wq.wake_one(u64(5))
        if w1 != p1 || n1.state != u32(sync.WAIT_WOKEN) || n1.wake_arg != u64(5) {{ << fail_c(47) }}
        if !wq.enqueue(p2, u64(20)) {{ << fail_c(48) }}
        woken_sum = u64(0)
        n_woken := wq.wake_all(u64(7), on_wake_sum)
        if n_woken != usize(2) || !wq.is_empty() || woken_sum != u64(64) {{ << fail_c(49) }}
    }}

    ok := "CORE_P1B2_OK\\n"
    emit_str(&ok)
    park_cpu()
    << 0
}}
"""
    build_and_run_3arch(tmp, "core_p1b2", src, "CORE_P1B2_OK")
    print("[PASS] 6-9. #core/{mmu,arch,alloc,sync} P1 Batch 2 upgrades verified on 3-arch QEMU")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_zero_heap_errors_enum_assert(tmp)
        test_freestanding_assert_panic_hook(tmp)
        test_kalloc_payload_error_str_and_iface(tmp)
        test_multi_tu_kalloc_override(tmp)
        test_raw_ptr_arith_and_index(tmp)
        test_core_mmu_arch_alloc_sync(tmp)
    print("ALL P1 BATCH 2 OS-SUBSTRATE CHECKS PASSED!")


if __name__ == "__main__":
    main()
