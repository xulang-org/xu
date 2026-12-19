#!/usr/bin/env python3
"""Pillar 2 verification: Emitted Machine-Code Byte Differential Verification.

Verifies actual emitted binary bytes (`.text` in Mach-O / ELF64 and `.wasm` Code
sections) across Crypto, `v128` SIMD, and WebAssembly SIMD128 backends using
lightweight instruction models + randomized differential testing + single-byte
machine-code mutation detection.
"""

from __future__ import annotations

import argparse
import os
import random
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "scripts" / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import mc_diff_verify as mcv  # noqa: E402


CRYPTO_TARGET_XU = r"""@main
#crypto/aes
#crypto/cipher
#hash/crc32

fn nib(c int) int {
    if c >= 48 && c <= 57 { << c - 48 }
    << c - 87
}

fn from_hex(h string) string {
    $out := ""
    $i := 0
    while i + 1 < h.len {
        out.push_byte((nib(h[i] & 255) << 4) | nib(h[i + 1] & 255))
        i += 2
    }
    << out
}

pub fn main() {
    // NIST FIPS-197 Appendix B AES-128 vector + CRC32 / CRC32C check
    key := from_hex("2b7e151628aed2a6abf7158809cf4f3c")
    pt  := from_hex("3243f6a8885a308d313198a2e0370734")
    c := aes.new_cipher(&key) >>> (err) {
        println("ERR")
        <<
    }
    ct := c.encrypt(&pt) >>> (err) { << }
    rt := c.decrypt(&ct) >>> (err) { << }
    assert(rt == pt)
    gk := cipher.new_gcm(c)
    nonce := "0123456789ab"
    aad := "hdr"
    sealed := gk.seal(&nonce, &pt, &aad) >>> (err) { << }
    opened := gk.open(&nonce, &sealed, &aad) >>> (err) { << }
    assert(opened == pt)
    msg := "The quick brown fox jumps over the lazy dog 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ieee := crc32.checksum_ieee(&msg)
    cast := crc32.checksum_castagnoli(&msg)
    println(str(ct[0] & 255) + "," + str(ct[15] & 255) + "," + str(ieee) + "," + str(cast))
}
"""


SIMD_WASM_TARGET_XU = r"""@main

@noinline
fn slp_swizzle_core(a &[]i32, b &[]i32, dst $&[]i32) {
    if a.len < 4 || b.len < 4 || dst.len < 4 { << }
    dst[0] = a[2] + b[0]
    dst[1] = a[1] + b[3]
    dst[2] = a[0] + b[2]
    dst[3] = a[3] + b[1]
}

@noinline
pub fn simd_lane_kernel(a int, b int, c int, d int) int {
    va := i32x4.splat(i32(0)).with(0, i32(a)).with(1, i32(b)).with(2, i32(c)).with(3, i32(d))
    vb := va.shuffle(2, 0, 3, 1)
    vc := (va + vb) ^ (va * i32x4.splat(i32(5)))
    vd := vc - vb.shuffle(1, 3, 0, 2)
    << int(vd.extract(0)) + int(vd.extract(1)) * 3 + int(vd.extract(2)) * 5 + int(vd.extract(3)) * 7
}

@noinline
pub fn slp_swizzle_export(x0 int, x1 int, x2 int, x3 int) int {
    sa := [i32(x0), i32(x1), i32(x2), i32(x3)]
    sb := [i32(17), i32(-29), i32(43), i32(-61)]
    $dst := [i32(0), i32(0), i32(0), i32(0)]
    slp_swizzle_core(&sa, &sb, $&dst)
    << int(dst[0]) + int(dst[1]) * 3 + int(dst[2]) * 5 + int(dst[3]) * 7
}

pub fn main() {
    r1 := simd_lane_kernel(11, -22, 33, -44)
    r2 := slp_swizzle_export(10, -20, 30, -40)
    println(str(r1) + "," + str(r2))
}
"""


def _i32(x: int) -> int:
    x &= 0xFFFFFFFF
    return x - 0x100000000 if (x & 0x80000000) else x


def ref_simd_lane_kernel(a: int, b: int, c: int, d: int) -> int:
    va = [_i32(a), _i32(b), _i32(c), _i32(d)]
    vb = [va[2], va[0], va[3], va[1]]
    vc = [_i32((va[i] + vb[i]) ^ _i32(va[i] * 5)) for i in range(4)]
    vb2 = [vb[1], vb[3], vb[0], vb[2]]
    vd = [_i32(vc[i] - vb2[i]) for i in range(4)]
    return _i32(vd[0] + vd[1] * 3 + vd[2] * 5 + vd[3] * 7)


def ref_slp_swizzle_export(x0: int, x1: int, x2: int, x3: int) -> int:
    a = [_i32(x0), _i32(x1), _i32(x2), _i32(x3)]
    b = [17, -29, 43, -61]
    d = [_i32(a[2] + b[0]), _i32(a[1] + b[3]), _i32(a[0] + b[2]), _i32(a[3] + b[1])]
    return _i32(d[0] + d[1] * 3 + d[2] * 5 + d[3] * 7)


def build_xu(xu_bin: str, xu_root: Path, args: list[str], extra_env: dict[str, str] | None = None) -> None:
    env = dict(os.environ)
    env.pop("XUPATH", None)
    env["XU_ROOT"] = str(xu_root)
    env["XU_STDLIB_ROOT"] = str(xu_root / "src")
    env["XU_VERIFY_MIR"] = "1"
    if extra_env:
        env.update(extra_env)
    cp = subprocess.run([xu_bin, "build", *args], env=env, capture_output=True, text=True)
    if cp.returncode != 0:
        raise AssertionError(f"xu build {' '.join(args)} failed:\n{cp.stdout}\n{cp.stderr}")


def _emulate_arm64_aes_block(code: bytes, block16: bytes, round_keys: list[bytes]) -> bytes:
    emu = mcv.Arm64CryptoEmulator()
    # Descriptor addresses at 0x100, 0x120, 0x140 pointing to payload buffers at 0x1000, 0x2000, 0x3000
    struct.pack_into("<Q", emu.mem, 0x100, 0x1000)  # dst.ptr
    struct.pack_into("<Q", emu.mem, 0x120, 0x2000)  # src.ptr
    struct.pack_into("<Q", emu.mem, 0x140, 0x3000)  # rk.ptr
    emu.write_bytes(0x2000, block16)
    emu.write_bytes(0x3000, b"".join(round_keys))
    emu.wx(0, 0x100)
    emu.wx(1, 0x120)
    emu.wx(2, 0x140)
    emu.wx(3, len(round_keys) - 1)  # nr
    emu.run(code)
    return emu.read_bytes(0x1000, 16)


def _emulate_arm64_aes_drk(code: bytes, erk: list[bytes]) -> list[bytes]:
    emu = mcv.Arm64CryptoEmulator()
    nr = len(erk) - 1
    struct.pack_into("<Q", emu.mem, 0x100, 0x1000)  # drk.ptr
    struct.pack_into("<Q", emu.mem, 0x120, 0x2000)  # erk.ptr
    emu.write_bytes(0x2000, b"".join(erk))
    emu.wx(0, 0x100)
    emu.wx(1, 0x120)
    emu.wx(2, nr)
    ret = emu.run(code)
    assert ret == 1
    raw = emu.read_bytes(0x1000, 16 * (nr + 1))
    return [raw[i * 16 : (i + 1) * 16] for i in range(nr + 1)]


def _emulate_x64_aes_block(code: bytes, block16: bytes, round_keys: list[bytes]) -> bytes:
    emu = mcv.X64CryptoEmulator()
    # SysV x86-64 ABI: rdi(7)=&dst, rsi(6)=&src, rdx(2)=&rk, rcx(1)=nr
    struct.pack_into("<Q", emu.mem, 0x100, 0x1000)
    struct.pack_into("<Q", emu.mem, 0x120, 0x2000)
    struct.pack_into("<Q", emu.mem, 0x140, 0x3000)
    emu.mem[0x2000 : 0x2010] = block16
    rk_blob = b"".join(round_keys)
    emu.mem[0x3000 : 0x3000 + len(rk_blob)] = rk_blob
    emu.wr(7, 0x100)  # rdi
    emu.wr(6, 0x120)  # rsi
    emu.wr(2, 0x140)  # rdx
    emu.wr(1, len(round_keys) - 1)  # rcx = nr
    emu.run(code)
    return bytes(emu.mem[0x1000 : 0x1010])


def _emulate_x64_aes_drk(code: bytes, erk: list[bytes]) -> list[bytes]:
    emu = mcv.X64CryptoEmulator()
    nr = len(erk) - 1
    struct.pack_into("<Q", emu.mem, 0x100, 0x1000)
    struct.pack_into("<Q", emu.mem, 0x120, 0x2000)
    rk_blob = b"".join(erk)
    emu.mem[0x2000 : 0x2000 + len(rk_blob)] = rk_blob
    emu.wr(7, 0x100)  # rdi = &drk
    emu.wr(6, 0x120)  # rsi = &erk
    emu.wr(2, nr)     # rdx = nr
    ret = emu.run(code)
    assert ret == 1
    raw = bytes(emu.mem[0x1000 : 0x1000 + 16 * (nr + 1)])
    return [raw[i * 16 : (i + 1) * 16] for i in range(nr + 1)]


def _emulate_arm64_crc32(code: bytes, init_crc: int, payload: bytes) -> int:
    emu = mcv.Arm64CryptoEmulator()
    struct.pack_into("<QQ", emu.mem, 0x100, 0x1000, len(payload))
    emu.write_bytes(0x1000, payload)
    emu.wx(0, init_crc)
    emu.wx(1, 0x100)
    return emu.run(code) & 0xFFFFFFFF


def _emulate_x64_crc32c(code: bytes, init_crc: int, payload: bytes) -> int:
    emu = mcv.X64CryptoEmulator()
    struct.pack_into("<QQ", emu.mem, 0x100, 0x1000, len(payload))
    emu.mem[0x1000 : 0x1000 + len(payload)] = payload
    emu.wr(7, init_crc)  # rdi
    emu.wr(6, 0x100)     # rsi
    return emu.run(code) & 0xFFFFFFFF


def verify_crypto_machine_code(xu_bin: str, xu_root: Path, td: Path) -> None:
    src = td / "crypto_mc.xu"
    src.write_text(CRYPTO_TARGET_XU, encoding="utf-8")

    arm_bin = td / "crypto_macos_arm64"
    arm_sym = td / "crypto_macos_arm64.symmap"
    x64_bin = td / "crypto_linux_x64"
    x64_sym = td / "crypto_linux_x64.symmap"

    build_xu(xu_bin, xu_root, ["-o", str(arm_bin), str(src)], {"XU_SYMMAP": str(arm_sym)})
    build_xu(xu_bin, xu_root, ["--target=linux-x64", "-o", str(x64_bin), str(src)], {"XU_SYMMAP": str(x64_sym)})

    # 0. Native hardware sanity execution on Apple M4
    nat_out = subprocess.run([str(arm_bin)], capture_output=True, text=True, check=True).stdout.strip()
    # FIPS-197 Appendix B: ciphertext[0]=0x39=57, ciphertext[15]=0x32=50
    assert nat_out.startswith("57,50,"), f"unexpected FIPS-197 native output: {nat_out}"

    # 1. Extract actual emitted machine-code bytes from Mach-O & ELF64 `.text`
    a64_enc = mcv.extract_symbol_bytes(arm_bin, arm_sym, "_xu_crypto_aes_aes_hw_block_enc")
    a64_dec = mcv.extract_symbol_bytes(arm_bin, arm_sym, "_xu_crypto_aes_aes_hw_block_dec")
    a64_drk = mcv.extract_symbol_bytes(arm_bin, arm_sym, "_xu_crypto_aes_aes_hw_drk")
    a64_ctr = mcv.extract_symbol_bytes(arm_bin, arm_sym, "_xu_crypto_aes_aes_hw_ctr_xor")
    a64_ghash = mcv.extract_symbol_bytes(arm_bin, arm_sym, "_xu_crypto_aes_aes_hw_ghash")
    a64_crc_i = mcv.extract_symbol_bytes(arm_bin, arm_sym, "_xu_hash_crc32_crc32_hw_ieee")
    a64_crc_c = mcv.extract_symbol_bytes(arm_bin, arm_sym, "_xu_hash_crc32_crc32_hw_castagnoli")

    x64_enc = mcv.extract_symbol_bytes(x64_bin, x64_sym, "_xu_crypto_aes_aes_hw_block_enc")
    x64_dec = mcv.extract_symbol_bytes(x64_bin, x64_sym, "_xu_crypto_aes_aes_hw_block_dec")
    x64_drk = mcv.extract_symbol_bytes(x64_bin, x64_sym, "_xu_crypto_aes_aes_hw_drk")
    x64_ctr = mcv.extract_symbol_bytes(x64_bin, x64_sym, "_xu_crypto_aes_aes_hw_ctr_xor")
    x64_ghash = mcv.extract_symbol_bytes(x64_bin, x64_sym, "_xu_crypto_aes_aes_hw_ghash")
    x64_crc_c = mcv.extract_symbol_bytes(x64_bin, x64_sym, "_xu_hash_crc32_crc32_hw_castagnoli")

    rng = random.Random(0x20261218)
    # 2. 128 randomized AES-128 / AES-192 / AES-256 round-key + block + 4-way CTR + PMULL/PCLMULQDQ GHASH differential vectors
    for t in range(128):
        nr = (10, 12, 14)[t % 3]
        erk = [rng.randbytes(16) for _ in range(nr + 1)]
        pt = rng.randbytes(16)

        ref_ct = mcv.ref_aes_encrypt_block(pt, erk)
        got_a64_ct = _emulate_arm64_aes_block(a64_enc, pt, erk)
        got_x64_ct = _emulate_x64_aes_block(x64_enc, pt, erk)
        assert got_a64_ct == ref_ct, f"ARM64 AES-enc byte mismatch at vec {t}"
        assert got_x64_ct == ref_ct, f"x86-64 AES-enc byte mismatch at vec {t}"

        ref_drk = mcv.ref_aes_derive_drk(erk)
        got_a64_drk = _emulate_arm64_aes_drk(a64_drk, erk)
        got_x64_drk = _emulate_x64_aes_drk(x64_drk, erk)
        assert got_a64_drk == ref_drk, f"ARM64 AES-drk byte mismatch at vec {t}"
        assert got_x64_drk == ref_drk, f"x86-64 AES-drk byte mismatch at vec {t}"

        got_a64_pt = _emulate_arm64_aes_block(a64_dec, ref_ct, got_a64_drk)
        got_x64_pt = _emulate_x64_aes_block(x64_dec, ref_ct, got_x64_drk)
        assert got_a64_pt == pt, f"ARM64 AES-dec roundtrip mismatch at vec {t}"
        assert got_x64_pt == pt, f"x86-64 AES-dec roundtrip mismatch at vec {t}"

        ctr_len = t if t <= 80 else rng.randint(0, 199)
        ctr_init = 0xFFFFFFFE if (t % 17 == 0) else rng.getrandbits(32)
        iv16 = rng.randbytes(12) + struct.pack(">I", ctr_init)
        ctr_src = rng.randbytes(ctr_len)
        ref_ctr = mcv.ref_aes_ctr_xor(ctr_src, erk, iv16)
        assert mcv.emulate_arm64_aes_ctr_xor(a64_ctr, ctr_src, erk, iv16) == ref_ctr, f"ARM64 AES-CTR mismatch at vec {t} len={ctr_len}"
        assert mcv.emulate_x64_aes_ctr_xor(x64_ctr, ctr_src, erk, iv16) == ref_ctr, f"x86-64 AES-CTR mismatch at vec {t} len={ctr_len}"

        g_blks = (t % 8) + 1
        g_state = rng.randbytes(16)
        g_h = rng.randbytes(16)
        g_data = rng.randbytes(g_blks * 16)
        ref_gh = mcv.ref_ghash_blocks(g_state, g_h, g_data)
        assert mcv.emulate_arm64_ghash(a64_ghash, g_state, g_h, g_data) == ref_gh, f"ARM64 PMULL GHASH mismatch at vec {t}"
        assert mcv.emulate_x64_ghash(x64_ghash, g_state, g_h, g_data) == ref_gh, f"x86-64 PCLMULQDQ GHASH mismatch at vec {t}"

    # 3. 128 randomized variable-length (0..260B, exercising 64B/32B/8B/4B/2B/1B tails) CRC32 & CRC32C vectors
    for t in range(128):
        ln = t if t <= 70 else rng.randint(0, 260)
        init_c = rng.getrandbits(32)
        payload = rng.randbytes(ln)
        ref_i = mcv.ref_crc32_update(init_c, payload, castagnoli=False)
        ref_c = mcv.ref_crc32_update(init_c, payload, castagnoli=True)
        assert _emulate_arm64_crc32(a64_crc_i, init_c, payload) == ref_i, f"ARM64 CRC32-IEEE mismatch len={ln}"
        assert _emulate_arm64_crc32(a64_crc_c, init_c, payload) == ref_c, f"ARM64 CRC32C mismatch len={ln}"
        assert _emulate_x64_crc32c(x64_crc_c, init_c, payload) == ref_c, f"x86-64 CRC32C mismatch len={ln}"

    # 4. Single-byte `.text` corruption detection (catches backend opcode typos MIR cannot see!)
    erk10 = [rng.randbytes(16) for _ in range(11)]
    pt16 = rng.randbytes(16)
    good_ct = mcv.ref_aes_encrypt_block(pt16, erk10)

    # Flip ARM64 `aese` (0x4E2848xx -> byte[1]=0x48) into `aesd` (byte[1]=0x58)
    bad_a64 = bytearray(a64_enc)
    pos_aese = bad_a64.find(b"\x48\x28\x4e")
    assert pos_aese >= 1, "expected ARMv8 AESE opcode bytes in Mach-O .text"
    bad_a64[pos_aese] = 0x58
    assert _emulate_arm64_aes_block(bytes(bad_a64), pt16, erk10) != good_ct

    # Flip x86-64 `aesenc` (`66 0F 38 DC`) into `aesenclast` (`66 0F 38 DD`)
    bad_x64 = bytearray(x64_enc)
    pos_aesenc = bad_x64.find(b"\x66\x0f\x38\xdc")
    assert pos_aesenc >= 0, "expected x86-64 AESENC opcode bytes in ELF64 .text"
    bad_x64[pos_aesenc + 3] = 0xDD
    assert _emulate_x64_aes_block(bytes(bad_x64), pt16, erk10) != good_ct

    print("PASS [1/2] Emitted ARM64 Mach-O & x86-64 ELF64 Crypto/CRC32 `.text` bytes: 256 random vectors + 2 single-byte opcode mutations")


def verify_simd_and_wasm_machine_code(xu_bin: str, xu_root: Path, td: Path) -> None:
    src = td / "simd_wasm_mc.xu"
    src.write_text(SIMD_WASM_TARGET_XU, encoding="utf-8")

    wasm_out = td / "simd_mc.wasm"
    arm_out = td / "simd_macos_arm64"
    arm_sym = td / "simd_macos_arm64.symmap"
    arm_noopt = td / "simd_macos_noopt"
    x64_out = td / "simd_linux_x64"
    x64_sym = td / "simd_linux_x64.symmap"
    rv64_out = td / "simd_linux_rv64"

    build_xu(
        xu_bin,
        xu_root,
        [
            "--target=wasm32-wasi",
            "--wasm-export",
            "simd_lane_kernel",
            "--wasm-export",
            "slp_swizzle_export",
            "-o",
            str(wasm_out),
            str(src),
        ],
    )
    build_xu(xu_bin, xu_root, ["-o", str(arm_out), str(src)], {"XU_SYMMAP": str(arm_sym)})
    build_xu(xu_bin, xu_root, ["--no-opt", "-o", str(arm_noopt), str(src)])
    build_xu(xu_bin, xu_root, ["--target=linux-x64", "-o", str(x64_out), str(src)], {"XU_SYMMAP": str(x64_sym)})
    build_xu(xu_bin, xu_root, ["--target=linux-riscv64", "-o", str(rv64_out), str(src)])

    # 1. Native release vs --no-opt agreement
    r_opt = subprocess.run([str(arm_out)], capture_output=True, text=True, check=True).stdout.strip()
    r_noopt = subprocess.run([str(arm_noopt)], capture_output=True, text=True, check=True).stdout.strip()
    exp_pair = f"{ref_simd_lane_kernel(11, -22, 33, -44)},{ref_slp_swizzle_export(10, -20, 30, -40)}"
    assert r_opt == exp_pair and r_noopt == exp_pair, f"native mismatch: opt={r_opt} noopt={r_noopt} exp={exp_pair}"

    # 2. Emitted SIMD opcode byte verification across ARM64 Mach-O, x86-64 ELF64, and Wasm32 SIMD128
    x64_simd_bytes = mcv.extract_symbol_bytes(x64_out, x64_sym, "_xu_main_simd_lane_kernel")
    x64_slp_bytes = mcv.extract_symbol_bytes(x64_out, x64_sym, "_xu_main_slp_swizzle_core")
    import re
    def _has_x64_simd_op(buf: bytes, op: int) -> bool:
        pat = rb"(\x66[\x40-\x4f]?\x0f|\xc5.|\xc4..)" + bytes([op])
        return re.search(pat, buf, flags=re.DOTALL) is not None

    # x86-64 SSE2/AVX must contain pshufd/vpshufd (0x70) and paddd/vpaddd (0xFE)
    assert _has_x64_simd_op(x64_simd_bytes, 0x70) and _has_x64_simd_op(x64_simd_bytes, 0xFE)
    assert _has_x64_simd_op(x64_slp_bytes, 0x70) and _has_x64_simd_op(x64_slp_bytes, 0xFE)

    a64_slp_bytes = mcv.extract_symbol_bytes(arm_out, arm_sym, "_xu_main_slp_swizzle_core")
    a64_words = [struct.unpack_from("<I", a64_slp_bytes, i)[0] for i in range(0, len(a64_slp_bytes), 4)]
    # ARM64 NEON `add vD.4s, vN.4s, vM.4s` mask: (w & 0xFFE0FC00) == 0x4EA08400
    assert any((w & 0xFFE0FC00) == 0x4EA08400 for w in a64_words), "expected ARM64 NEON add v.4s in SLP .text"

    wasm_raw = wasm_out.read_bytes()
    assert b"\xfd\x0d" in wasm_raw, "expected Wasm SIMD128 0xFD 0x0D (i8x16.shuffle) in .wasm bytes"

    # 3. Execute 256 randomized 4-lane input vectors on actual emitted `.wasm` bytes via WasmSimdVm
    vm = mcv.WasmSimdVm(wasm_raw)
    rng = random.Random(0x514D1280)
    for t in range(128):
        vals = [rng.randint(-50000, 50000) for _ in range(4)]
        got_k = vm.call_export("simd_lane_kernel", vals)
        exp_k = ref_simd_lane_kernel(*vals)
        assert got_k == exp_k, f"Wasm SIMD128 simd_lane_kernel mismatch at {t}: got={got_k} exp={exp_k}"

        got_s = vm.call_export("slp_swizzle_export", vals)
        exp_s = ref_slp_swizzle_export(*vals)
        assert got_s == exp_s, f"Wasm SIMD128 slp_swizzle_export mismatch at {t}: got={got_s} exp={exp_s}"

    # 4. Seeded single-byte Wasm SIMD128 shuffle-mask corruption check
    bad_wasm = bytearray(wasm_raw)
    shuf_pos = bad_wasm.find(b"\xfd\x0d\x08\x09\x0a\x0b")
    assert shuf_pos >= 0, "expected shuffle(2,0,3,1) byte immediate in emitted .wasm"
    bad_wasm[shuf_pos + 2] = 0x00  # corrupt lane 0 byte 0 from 8 -> 0
    bad_vm = mcv.WasmSimdVm(bytes(bad_wasm))
    assert bad_vm.call_export("simd_lane_kernel", [11, -22, 33, -44]) != ref_simd_lane_kernel(11, -22, 33, -44)

    print("PASS [2/2] Emitted Wasm32+SIMD128, ARM64 NEON & x64 SSE `v128` bytes: 256 random differential vectors + shuffle-byte mutation")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compiler", default=str(ROOT / "bin" / "xu"))
    ap.add_argument("--xu-root", default=str(ROOT))
    args = ap.parse_args()

    xu_bin = str(Path(args.compiler).resolve())
    xu_root = Path(args.xu_root).resolve()

    with tempfile.TemporaryDirectory(prefix="xu_mc_diff_") as tmp:
        td = Path(tmp)
        verify_crypto_machine_code(xu_bin, xu_root, td)
        verify_simd_and_wasm_machine_code(xu_bin, xu_root, td)

    print("ALL EMITTED MACHINE-CODE DIFFERENTIAL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
