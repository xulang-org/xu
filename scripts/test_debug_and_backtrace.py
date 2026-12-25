#!/usr/bin/env python3
"""Verification suite for symbolized panic backtraces and DWARF v4 debug info.

Part 1: Multi-frame OOB panic backtrace (XU_BACKTRACE=1 vs unset) across host
native/Rosetta targets (opt + --no-opt), cross-compilation to Linux/Windows,
and freestanding zero-unresolved-symbol checks on none-arm64 / none-x64.

Part 2: DWARF v4 verification (`dwarfdump --verify`, `--debug-info`, and
`lldb` `frame variable`) for structs, nested structs, slices, refs, arrays,
enums, and sized scalar types.
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

BACKTRACE_SOURCE = r"""@main
#errors

@noinline
fn boom(xs &[]int, idx int) int {
    $guard := idx
    ptr := &guard
    if *ptr < 0 { >> errors.new("negative index") }
    << xs[*ptr]
}

@noinline
fn beta(xs &[]int, idx int) int {
    $local := idx + 1
    ptr := &local
    val := boom(xs, idx) >>> (err) { << -1 }
    << val + *ptr
}

@noinline
fn alpha(xs &[]int, idx int, depth int) int {
    $local := idx + depth
    ptr := &local
    if depth > 0 {
        << alpha(xs, idx, depth - 1) + *ptr
    }
    val := beta(xs, idx)
    << val + *ptr
}

fn main() int {
    xs := [10, 20, 30]
    println(alpha(&xs, 99, 1))
    << 0
}
"""

FREESTANDING_SOURCE = r"""@main
$freestanding

fn main() int {
    << 0
}
"""

DWARF_SOURCE = r"""@main

struct Point {
    x int
    y int
}

struct Rect {
    origin Point
    label string
    active bool
}

enum Color {
    Red
    Green
    Blue
}

fn inspect(pt Point, rect Rect, pts []Point, arr [4]int, col Color, r &Rect) int {
    $s_i8 := i8(-5)
    $s_i16 := i16(300)
    $s_u16 := u16(500)
    $s_u64 := u64(9000)
    $s_f32 := f32(1.5)
    $pin := pt.x + rect.origin.y + pts.len + arr[0] + int(s_i8) + int(s_i16) + int(s_u16) + int(s_u64) + int(s_f32)
    ref := $&pin
    match col {
        Color.Red { *ref += 1 }
        Color.Green { *ref += 2 }
        Color.Blue { *ref += 3 }
    }
    if r.active {
        *ref += r.label.len
    }
    << *ref
}

fn main() int {
    pt := Point{x: 11, y: 22}
    rect := Rect{origin: Point{x: 11, y: 22}, label: "box", active: true}
    rect2 := Rect{origin: Point{x: 55, y: 66}, label: "box2", active: true}
    pts := [Point{x: 11, y: 22}, Point{x: 33, y: 44}]
    arr := [4]int{1, 2, 3, 4}
    col := Color.Green
    out := inspect(pt, rect, pts, arr, col, &rect2)
    println(out)
    << 0
}
"""


def default_xu_path() -> Path:
    exe = "xu.exe" if platform.system().lower().startswith("win") else "xu"
    return REPO_ROOT / "bin" / exe


def compiler_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("XU")}
    env.update(XU_ROOT=str(REPO_ROOT), XU_STDLIB_ROOT=str(REPO_ROOT / "src"), XUPATH="")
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


def check_elf_no_undefined_symbols(elf_path: Path) -> None:
    data = elf_path.read_bytes()
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise AssertionError(f"{elf_path} is not an ELF binary")
    if data[4] != 2 or data[5] != 1:
        raise AssertionError(f"{elf_path} is not ELF64 little-endian")
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize = struct.unpack_from("<H", data, 58)[0]
    e_shnum = struct.unpack_from("<H", data, 60)[0]
    if e_shoff == 0 or e_shnum == 0:
        return
    sections: list[tuple[int, int, int, int, int]] = []
    for idx in range(e_shnum):
        off = e_shoff + idx * e_shentsize
        sh_type = struct.unpack_from("<I", data, off + 4)[0]
        sh_offset = struct.unpack_from("<Q", data, off + 24)[0]
        sh_size = struct.unpack_from("<Q", data, off + 32)[0]
        sh_link = struct.unpack_from("<I", data, off + 40)[0]
        sh_entsize = struct.unpack_from("<Q", data, off + 56)[0]
        sections.append((sh_type, sh_offset, sh_size, sh_link, sh_entsize))

    SHT_SYMTAB = 2
    SHT_DYNSYM = 11
    for sh_type, sh_offset, sh_size, sh_link, sh_entsize in sections:
        if sh_type not in (SHT_SYMTAB, SHT_DYNSYM) or sh_entsize == 0:
            continue
        strtab = b""
        if 0 <= sh_link < len(sections):
            _, str_off, str_sz, _, _ = sections[sh_link]
            strtab = data[str_off : str_off + str_sz]
        count = sh_size // sh_entsize
        for i in range(1, count):
            sym_off = sh_offset + i * sh_entsize
            st_name = struct.unpack_from("<I", data, sym_off)[0]
            st_shndx = struct.unpack_from("<H", data, sym_off + 6)[0]
            if st_shndx == 0 and st_name > 0:
                end = strtab.find(b"\x00", st_name)
                sym_name = strtab[st_name:end].decode("utf-8", errors="replace") if end != -1 else "<unknown>"
                raise AssertionError(f"{elf_path} has unresolved symbol: {sym_name}")

    nm_bin = shutil.which("nm")
    if nm_bin:
        nm_res = subprocess.run([nm_bin, "-u", str(elf_path)], capture_output=True, text=True)
        if nm_res.returncode == 0 and nm_res.stdout.strip():
            raise AssertionError(f"{elf_path} nm -u reported undefined symbols:\n{nm_res.stdout}")


def run_backtrace_check(
    compiler: Path,
    work: Path,
    src: Path,
    target: str,
    no_opt: bool,
    run_prefix: list[str],
) -> None:
    mode = "no-opt" if no_opt else "opt"
    suffix = ".exe" if target.startswith("windows-") else ""
    out_bin = work / f"bt_{target}_{mode}{suffix}"
    cmd = [str(compiler), "build", "--target", target, "-o", str(out_bin)]
    if no_opt:
        cmd.append("--no-opt")
    cmd.append(str(src))

    build_res = subprocess.run(cmd, cwd=work, env=compiler_env(), capture_output=True, text=True, timeout=120)
    if build_res.returncode != 0:
        raise AssertionError(
            f"build failed for {target} ({mode}):\nstdout:\n{build_res.stdout}\nstderr:\n{build_res.stderr}"
        )

    env_bt = compiler_env()
    env_bt["XU_BACKTRACE"] = "1"
    res_bt = subprocess.run(
        [*run_prefix, str(out_bin)],
        cwd=work,
        env=env_bt,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res_bt.returncode == 0:
        raise AssertionError(f"{target} ({mode}) with XU_BACKTRACE=1 exited 0 unexpectedly")
    if "index out of bounds" not in res_bt.stderr:
        raise AssertionError(f"{target} ({mode}) missing 'index out of bounds' in stderr:\n{res_bt.stderr}")
    if "backtrace:" not in res_bt.stderr:
        raise AssertionError(f"{target} ({mode}) missing 'backtrace:' in stderr:\n{res_bt.stderr}")
    for sym in ("boom", "beta", "alpha", "main"):
        if sym not in res_bt.stderr:
            raise AssertionError(f"{target} ({mode}) missing frame symbol {sym!r} in stderr:\n{res_bt.stderr}")
    if "+0x" not in res_bt.stderr:
        raise AssertionError(f"{target} ({mode}) missing '+0x' offset in backtrace stderr:\n{res_bt.stderr}")

    env_no_bt = compiler_env()
    env_no_bt.pop("XU_BACKTRACE", None)
    res_no_bt = subprocess.run(
        [*run_prefix, str(out_bin)],
        cwd=work,
        env=env_no_bt,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res_no_bt.returncode == 0:
        raise AssertionError(f"{target} ({mode}) without XU_BACKTRACE exited 0 unexpectedly")
    if "index out of bounds" not in res_no_bt.stderr:
        raise AssertionError(
            f"{target} ({mode}) without XU_BACKTRACE missing 'index out of bounds':\n{res_no_bt.stderr}"
        )
    if "backtrace:" in res_no_bt.stderr:
        raise AssertionError(
            f"{target} ({mode}) without XU_BACKTRACE unexpectedly printed 'backtrace:':\n{res_no_bt.stderr}"
        )
    print(f"PASS backtrace {target} ({mode})", flush=True)


def run_part1_backtrace(compiler: Path, work: Path) -> None:
    src = work / "backtrace.xu"
    src.write_text(BACKTRACE_SOURCE, encoding="utf-8", newline="\n")

    host_system = platform.system()
    host_target = native_target()

    if host_system == "Darwin":
        if host_target == "macos-arm64":
            for no_opt in (False, True):
                run_backtrace_check(compiler, work, src, "macos-arm64", no_opt, [])
            if has_rosetta():
                for no_opt in (False, True):
                    run_backtrace_check(compiler, work, src, "macos-x64", no_opt, ["/usr/bin/arch", "-x86_64"])
            else:
                print("SKIP backtrace macos-x64 execution (Rosetta unavailable)", flush=True)
        else:
            for no_opt in (False, True):
                run_backtrace_check(compiler, work, src, "macos-x64", no_opt, [])
            for no_opt in (False, True):
                out_arm = work / f"bt_macos-arm64_{'no-opt' if no_opt else 'opt'}"
                cmd = [str(compiler), "build", "--target", "macos-arm64", "-o", str(out_arm)]
                if no_opt:
                    cmd.append("--no-opt")
                cmd.append(str(src))
                res = subprocess.run(cmd, cwd=work, env=compiler_env(), capture_output=True, text=True, timeout=120)
                if res.returncode != 0:
                    raise AssertionError(f"cross-compile macos-arm64 failed:\n{res.stdout}\n{res.stderr}")
                print(f"PASS cross-compile macos-arm64 ({'no-opt' if no_opt else 'opt'})", flush=True)
    else:
        for no_opt in (False, True):
            run_backtrace_check(compiler, work, src, host_target, no_opt, [])

    for cross_target in ("linux-arm64", "linux-x64", "windows-x64", "windows-arm64"):
        suffix = ".exe" if cross_target.startswith("windows-") else ""
        out = work / f"cross_{cross_target}{suffix}"
        res = subprocess.run(
            [str(compiler), "build", "--target", cross_target, "-o", str(out), str(src)],
            cwd=work,
            env=compiler_env(),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if res.returncode != 0:
            raise AssertionError(f"cross-compile {cross_target} failed:\n{res.stdout}\n{res.stderr}")
        print(f"PASS cross-compile {cross_target}", flush=True)

    fs_src = work / "freestanding.xu"
    fs_src.write_text(FREESTANDING_SOURCE, encoding="utf-8", newline="\n")
    for fs_target in ("none-arm64", "none-x64"):
        fs_out = work / f"fs_{fs_target}.elf"
        res = subprocess.run(
            [str(compiler), "build", "--target", fs_target, "-o", str(fs_out), str(fs_src)],
            cwd=work,
            env=compiler_env(),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if res.returncode != 0:
            raise AssertionError(f"freestanding build {fs_target} failed:\n{res.stdout}\n{res.stderr}")
        check_elf_no_undefined_symbols(fs_out)
        print(f"PASS freestanding {fs_target} (zero unresolved symbols)", flush=True)


def run_part2_dwarf(compiler: Path, work: Path) -> None:
    src = work / "dwarf_types.xu"
    src.write_text(DWARF_SOURCE, encoding="utf-8", newline="\n")
    exe_suffix = ".exe" if platform.system().lower().startswith("win") else ""
    bin_path = work / f"dwarf_types{exe_suffix}"

    build_res = subprocess.run(
        [str(compiler), "build", "-g", "-o", str(bin_path), str(src)],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if build_res.returncode != 0:
        raise AssertionError(f"DWARF -g build failed:\n{build_res.stdout}\n{build_res.stderr}")

    run_res = subprocess.run([str(bin_path)], cwd=work, env=compiler_env(), capture_output=True, text=True, timeout=30)
    if run_res.returncode != 0:
        raise AssertionError(f"DWARF binary execution failed rc={run_res.returncode}:\n{run_res.stderr}")

    dwarfdump = shutil.which("dwarfdump") or shutil.which("llvm-dwarfdump")
    lldb = shutil.which("lldb")

    if dwarfdump:
        verify_res = subprocess.run([dwarfdump, "--verify", str(bin_path)], capture_output=True, text=True, timeout=60)
        if verify_res.returncode != 0:
            raise AssertionError(
                f"dwarfdump --verify failed rc={verify_res.returncode}:\n{verify_res.stdout}\n{verify_res.stderr}"
            )
        info_res = subprocess.run([dwarfdump, "--debug-info", str(bin_path)], capture_output=True, text=True, timeout=60)
        if info_res.returncode != 0:
            raise AssertionError(f"dwarfdump --debug-info failed:\n{info_res.stderr}")
        info = info_res.stdout
        required_tokens = (
            "Point",
            "Rect",
            "DW_TAG_structure_type",
            "DW_TAG_member",
            "origin",
            "label",
            "ptr",
            "len",
            "cap",
            "DW_TAG_array_type",
        )
        missing = [tok for tok in required_tokens if tok not in info]
        if missing:
            raise AssertionError(f"dwarfdump --debug-info missing tokens {missing}:\n{info[:4000]}")
        print("PASS dwarfdump --verify & --debug-info", flush=True)
    else:
        print("SKIP dwarfdump checks (dwarfdump not found)", flush=True)

    if platform.system() == "Darwin" and lldb:
        lldb_res = subprocess.run(
            [
                lldb,
                "--batch",
                "-o",
                "b inspect",
                "-o",
                "run",
                "-o",
                "frame variable",
                "-o",
                "kill",
                str(bin_path),
            ],
            cwd=work,
            env=compiler_env(),
            capture_output=True,
            text=True,
            timeout=60,
        )
        combined = lldb_res.stdout + "\n" + lldb_res.stderr
        if lldb_res.returncode != 0:
            raise AssertionError(f"lldb batch failed rc={lldb_res.returncode}:\n{combined}")
        for tok in ("11", "22", "Point", "Rect", "len ="):
            if tok not in combined:
                raise AssertionError(f"lldb frame variable missing {tok!r}:\n{combined}")
        print("PASS lldb frame variable inspection", flush=True)
    else:
        print("SKIP lldb frame variable inspection", flush=True)

    for pe_target in ("windows-x64", "windows-arm64"):
        verify_windows_pe_dwarf(compiler, work, src, pe_target)


def verify_windows_pe_dwarf(compiler: Path, work: Path, src: Path, target: str) -> None:
    exe_path = work / f"dwarf_types_{target}.exe"
    build_res = subprocess.run(
        [str(compiler), "build", "-g", "--target", target, "-o", str(exe_path), str(src)],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if build_res.returncode != 0:
        raise AssertionError(
            f"Windows PE DWARF -g build failed for {target}:\n{build_res.stdout}\n{build_res.stderr}"
        )

    raw = exe_path.read_bytes()
    if raw[:2] != b"MZ":
        raise AssertionError(f"{target}: bad DOS magic")
    e_lfanew = struct.unpack_from("<I", raw, 0x3C)[0]
    if raw[e_lfanew : e_lfanew + 4] != b"PE\0\0":
        raise AssertionError(f"{target}: bad PE signature")
    _mach, nsec, _ts, ptr_symtab, num_syms, opt_sz, _ch = struct.unpack_from(
        "<HHIIIHH", raw, e_lfanew + 4
    )
    if ptr_symtab <= 0 or num_syms != 0:
        raise AssertionError(
            f"{target}: expected PointerToSymbolTable > 0 and NumberOfSymbols == 0, got {ptr_symtab}, {num_syms}"
        )
    strtab_sz = struct.unpack_from("<I", raw, ptr_symtab)[0]
    strtab = raw[ptr_symtab : ptr_symtab + strtab_sz]
    opt = e_lfanew + 24
    tbl = opt + opt_sz
    sec_chars: dict[str, int] = {}
    for i in range(nsec):
        at = tbl + i * 40
        raw_name = raw[at : at + 8].split(b"\0", 1)[0].decode("ascii", "replace")
        chars = struct.unpack_from("<I", raw, at + 36)[0]
        if (chars & 0xA0000000) == 0xA0000000:
            raise AssertionError(f"{target}: W^X violation in section {raw_name}: {hex(chars)}")
        if raw_name.startswith("/"):
            off = int(raw_name[1:])
            end = strtab.find(b"\0", off)
            sec_name = strtab[off:end].decode("ascii", "replace") if end != -1 else raw_name
        else:
            sec_name = raw_name
        sec_chars[sec_name] = chars

    for req_sec in (".debug_line", ".debug_info", ".debug_abbrev", ".debug_str"):
        if req_sec not in sec_chars:
            raise AssertionError(f"{target}: missing PE DWARF section {req_sec}; got {sorted(sec_chars)}")
        if sec_chars[req_sec] != 0x42000040:
            raise AssertionError(
                f"{target}: unexpected characteristics for {req_sec}: {hex(sec_chars[req_sec])}"
            )

    dwarfdump = shutil.which("dwarfdump") or shutil.which("llvm-dwarfdump")
    if dwarfdump:
        verify_res = subprocess.run([dwarfdump, "--verify", str(exe_path)], capture_output=True, text=True, timeout=60)
        if verify_res.returncode != 0:
            raise AssertionError(
                f"{target}: dwarfdump --verify failed rc={verify_res.returncode}:\n{verify_res.stdout}\n{verify_res.stderr}"
            )
        info_res = subprocess.run([dwarfdump, "--debug-info", str(exe_path)], capture_output=True, text=True, timeout=60)
        if info_res.returncode != 0:
            raise AssertionError(f"{target}: dwarfdump --debug-info failed:\n{info_res.stderr}")
        info = info_res.stdout
        required_tokens = (
            "Point",
            "Rect",
            "DW_TAG_structure_type",
            "DW_TAG_member",
            "origin",
            "label",
            "ptr",
            "len",
            "cap",
            "DW_TAG_array_type",
        )
        missing = [tok for tok in required_tokens if tok not in info]
        if missing:
            raise AssertionError(f"{target}: dwarfdump --debug-info missing tokens {missing}:\n{info[:4000]}")
        line_res = subprocess.run([dwarfdump, "--debug-line", str(exe_path)], capture_output=True, text=True, timeout=60)
        if line_res.returncode != 0:
            raise AssertionError(f"{target}: dwarfdump --debug-line failed:\n{line_res.stderr}")
        if "dwarf_types.xu" not in line_res.stdout:
            raise AssertionError(f"{target}: dwarfdump --debug-line missing dwarf_types.xu")
        print(f"PASS PE32+ DWARF v4 {target} (W^X + dwarfdump --verify/--debug-info/--debug-line)", flush=True)
    else:
        print(f"PASS PE32+ DWARF v4 {target} (W^X + COFF sections; dwarfdump unavailable)", flush=True)


PRETTY_SOURCE = r"""@main

struct TagBox {
    label string
    nums []int
}

@noinline
fn inspect_box(b TagBox) int {
    << b.label.len + b.nums.len
}

fn main() int {
    b := TagBox{label: "box", nums: [10, 20, 30]}
    println(inspect_box(b))
    << 0
}
"""

TASKS_INSPECT_SOURCE = r"""@main
#time

fn worker(ready chan int, hold chan int) {
    ready <- 1
    _ := <-hold
}

@noinline
fn inspect_tasks(hold chan int) int {
    << 1
}

fn main() int {
    ready := chan int{cap: 2}
    hold := chan int{cap: 0}
    xu worker(ready, hold)
    xu worker(ready, hold)
    _ := <-ready
    _ := <-ready
    time.sleep(20 * 1000000)
    res := inspect_tasks(hold)
    hold <- 1
    hold <- 1
    println(res)
    << 0
}
"""


def run_part3_xu_debug_runtime(compiler: Path, work: Path) -> None:
    import re

    dbg = shutil.which("lldb") or shutil.which("gdb")
    if not dbg:
        print("SKIP xu debug runtime helpers (no lldb/gdb)", flush=True)
        return

    pretty_src = work / "pretty_types.xu"
    pretty_src.write_text(PRETTY_SOURCE, encoding="utf-8", newline="\n")

    pretty_res = subprocess.run(
        [
            str(compiler),
            "debug",
            "--batch",
            "-b",
            "inspect_box",
            "--run",
            "-e",
            "frame variable b",
            "-e",
            "kill",
            str(pretty_src),
        ],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    pretty_out = pretty_res.stdout + "\n" + pretty_res.stderr
    if pretty_res.returncode != 0:
        raise AssertionError(f"xu debug pretty-printer failed rc={pretty_res.returncode}:\n{pretty_out}")
    if '"box" (len = 3)' not in pretty_out:
        raise AssertionError(f"xu debug missing formatted string summary '\"box\" (len = 3)':\n{pretty_out}")
    if "len = 3" not in pretty_out or "[10, 20, 30]" not in pretty_out:
        raise AssertionError(f"xu debug missing slice summary 'len = 3 ... [10, 20, 30]':\n{pretty_out}")
    print("PASS xu debug pretty-printer", flush=True)

    raw_res = subprocess.run(
        [
            str(compiler),
            "debug",
            "--no-pretty",
            "--batch",
            "-b",
            "inspect_box",
            "--run",
            "-e",
            "frame variable b",
            "-e",
            "kill",
            str(pretty_src),
        ],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    raw_out = raw_res.stdout + "\n" + raw_res.stderr
    if raw_res.returncode != 0:
        raise AssertionError(f"xu debug --no-pretty failed rc={raw_res.returncode}:\n{raw_out}")
    if '"box" (len = 3)' in raw_out:
        raise AssertionError(f"xu debug --no-pretty unexpectedly applied string summary:\n{raw_out}")
    print("PASS xu debug --no-pretty", flush=True)

    tasks_src = work / "tasks_inspect.xu"
    tasks_src.write_text(TASKS_INSPECT_SOURCE, encoding="utf-8", newline="\n")
    tasks_res = subprocess.run(
        [
            str(compiler),
            "debug",
            "--batch",
            "-b",
            "inspect_tasks",
            "--run",
            "-e",
            "xu tasks",
            "-e",
            "xu chan hold",
            "-e",
            "kill",
            str(tasks_src),
        ],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    tasks_out = tasks_res.stdout + "\n" + tasks_res.stderr
    if tasks_res.returncode != 0:
        raise AssertionError(f"xu debug tasks/chan failed rc={tasks_res.returncode}:\n{tasks_out}")
    if "Xu Scheduler:" not in tasks_out:
        raise AssertionError(f"xu tasks missing 'Xu Scheduler:':\n{tasks_out}")
    m_nt = re.search(r"ntasks=(\d+)", tasks_out)
    if not m_nt or int(m_nt.group(1)) < 3:
        raise AssertionError(f"xu tasks expected ntasks >= 3:\n{tasks_out}")
    m_blk = re.search(r"blocked=(\d+)", tasks_out)
    if not m_blk or int(m_blk.group(1)) < 2:
        raise AssertionError(f"xu tasks expected blocked >= 2:\n{tasks_out}")
    if "task 0x" not in tasks_out:
        raise AssertionError(f"xu tasks expected at least one task line:\n{tasks_out}")
    if "Xu Channel 0x" not in tasks_out:
        raise AssertionError(f"xu chan hold missing 'Xu Channel 0x':\n{tasks_out}")
    recv_waits = re.findall(r"task 0x[0-9a-f]+ \[recv-wait\].*sp=0x[0-9a-f]+", tasks_out)
    if len(recv_waits) < 2:
        raise AssertionError(f"xu chan hold expected >= 2 recv-wait tasks, got {len(recv_waits)}:\n{tasks_out}")
    print("PASS xu debug xu tasks & xu chan inspection", flush=True)

    # --cfg conditional compilation inside xu debug
    cfg_dir = work / "cfg_dbg_proj"
    cfg_dir.mkdir(exist_ok=True)
    (cfg_dir / "xu.xun").write_text(
        "module: cfgdbg\nversion: !ver 0.1.0\nxu: !ver 0.18.8\n",
        encoding="utf-8",
        newline="\n",
    )
    (cfg_dir / "main.xu").write_text(
        "@main\nfn main() int {\n    println(cfg_probe())\n    << 0\n}\n",
        encoding="utf-8",
        newline="\n",
    )
    (cfg_dir / "probe_on.xu").write_text(
        "@main\n$cfg(extra_dbg)\nfn cfg_probe() int {\n    secret := 777\n    << secret\n}\n",
        encoding="utf-8",
        newline="\n",
    )
    cfg_res = subprocess.run(
        [
            str(compiler),
            "debug",
            "--cfg",
            "extra_dbg",
            "--batch",
            "-b",
            "cfg_probe",
            "--run",
            "-e",
            "frame variable secret",
            "-e",
            "kill",
            str(cfg_dir),
        ],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    cfg_out = cfg_res.stdout + "\n" + cfg_res.stderr
    if cfg_res.returncode != 0 or "777" not in cfg_out:
        raise AssertionError(f"xu debug --cfg extra_dbg failed rc={cfg_res.returncode}:\n{cfg_out}")
    print("PASS xu debug --cfg", flush=True)

    # --offline and --frozen (including --run before --frozen) enforcement
    dep_dir = work / "dep_dbg_proj"
    dep_dir.mkdir(exist_ok=True)
    (dep_dir / "xu.xun").write_text(
        'module: dbgapp\nversion: !ver 0.1.0\nrequire:\n  "rempkg": https://invalid.example/rempkg.xu\n',
        encoding="utf-8",
        newline="\n",
    )
    (dep_dir / "main.xu").write_text(
        '@main\nlib #"rempkg"\nfn main() int {\n    println(lib.answer())\n    << 0\n}\n',
        encoding="utf-8",
        newline="\n",
    )
    dep_env = compiler_env()
    dep_env["XU_CACHE"] = str(work / "dep_cache")
    dep_env["XUPATH"] = ""
    off_res = subprocess.run(
        [str(compiler), "debug", "--offline", "--batch", str(dep_dir / "main.xu")],
        cwd=dep_dir,
        env=dep_env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if off_res.returncode == 0 or "offline" not in (off_res.stderr + off_res.stdout):
        raise AssertionError(f"xu debug --offline should reject uncached dep:\n{off_res.stdout}\n{off_res.stderr}")
    frz_res = subprocess.run(
        [str(compiler), "debug", "--run", "--frozen", "--batch", str(dep_dir / "main.xu")],
        cwd=dep_dir,
        env=dep_env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if frz_res.returncode == 0 or "existing xu.lock" not in (frz_res.stderr + frz_res.stdout):
        raise AssertionError(f"xu debug --run --frozen should reject missing lock:\n{frz_res.stdout}\n{frz_res.stderr}")
    print("PASS xu debug --offline & --frozen", flush=True)

    # -run without --test must be rejected
    bad_run = subprocess.run(
        [str(compiler), "debug", "-run", "test_target", str(pretty_src)],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if bad_run.returncode == 0 or "-run requires --test" not in bad_run.stderr:
        raise AssertionError(f"xu debug -run without --test must fail:\n{bad_run.stdout}\n{bad_run.stderr}")

    # --test -run PATTERN debugging a single test_* function
    test_src = work / "test.sample.xu"
    test_src.write_text(
        "@main\n"
        "fn helper_double(v int) int {\n"
        "    << v * 2\n"
        "}\n"
        "fn test_target() {\n"
        "    probe_val := helper_double(21)\n"
        "    assert(probe_val == 42)\n"
        "    println(\"RAN_TARGET\")\n"
        "}\n"
        "fn test_other() {\n"
        "    println(\"RAN_OTHER\")\n"
        "    assert(true)\n"
        "}\n",
        encoding="utf-8",
        newline="\n",
    )
    tdbg_res = subprocess.run(
        [
            str(compiler),
            "debug",
            "--test",
            "-run",
            "test_target",
            "--batch",
            "-b",
            "test_target",
            "--run",
            "-e",
            "bt",
            "-e",
            "c",
            str(test_src),
        ],
        cwd=work,
        env=compiler_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    tdbg_out = tdbg_res.stdout + "\n" + tdbg_res.stderr
    if tdbg_res.returncode != 0:
        raise AssertionError(f"xu debug --test -run test_target failed rc={tdbg_res.returncode}:\n{tdbg_out}")
    if "test_target" not in tdbg_out or "RAN_TARGET" not in tdbg_out:
        raise AssertionError(f"xu debug --test did not hit test_target:\n{tdbg_out}")
    if "RAN_OTHER" in tdbg_out:
        raise AssertionError(f"xu debug --test -run test_target unexpectedly ran test_other:\n{tdbg_out}")
    print("PASS xu debug --test -run PATTERN", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=default_xu_path(), help="Path to xu compiler")
    args = parser.parse_args()

    compiler = args.compiler.resolve()
    if not compiler.is_file():
        print(f"ERROR: xu compiler not found: {compiler}", file=sys.stderr)
        return 2

    tmpdir = Path(tempfile.mkdtemp(prefix="xu_debug_bt_"))
    try:
        run_part1_backtrace(compiler, tmpdir)
        run_part2_dwarf(compiler, tmpdir)
        run_part3_xu_debug_runtime(compiler, tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("ALL DEBUG AND BACKTRACE CHECKS PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
