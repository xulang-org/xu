#!/usr/bin/env python3
"""Lightweight Emitted-Byte Machine-Code Models & Differential Verifier (Pillar 2).

Verifies final emitted binary bytes (rather than trusting MIR) across three high-value
compiler backend targets:
  1. WebAssembly + SIMD128 (`0xFD` prefix) bytecode interpreter executing real `.wasm`
     binaries produced by `xu build --target=wasm32-wasi --wasm-export <fn>`.
  2. ARM64 (`macos-arm64` Mach-O / `linux-arm64` ELF64) crypto & CRC32 `.text` byte
     extractor and ARMv8 AESE/AESMC/AESD/AESIMC + PMULL GHASH + NEON ChaCha20 + CRC32/CRC32C micro-emulator.
  3. x86-64 (`linux-x64` ELF64) crypto & CRC32C `.text` byte extractor and AES-NI +
     PCLMULQDQ GHASH + SSE2 ChaCha20 + SSE4.2 `crc32b/q` micro-emulator.
"""

from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


# ============================================================================
# 1. Reference FIPS-197 AES, SP 800-38D GHASH, RFC 8439 ChaCha20 & CRC32 Math
# ============================================================================

def _build_aes_tables() -> Tuple[List[int], List[int]]:
    gf_exp = [0] * 512
    gf_log = [0] * 256
    x = 1
    for i in range(255):
        gf_exp[i] = x
        gf_log[x] = i
        x ^= (x << 1) ^ (0x11B if (x & 0x80) else 0)
        x &= 0xFF
    for i in range(255, 512):
        gf_exp[i] = gf_exp[i - 255]

    def gf_inv(a: int) -> int:
        return 0 if a == 0 else gf_exp[255 - gf_log[a]]

    sbox = [0] * 256
    inv_sbox = [0] * 256
    for a in range(256):
        ia = gf_inv(a)
        s = ia ^ ((ia << 1) | (ia >> 7)) ^ ((ia << 2) | (ia >> 6)) ^ ((ia << 3) | (ia >> 5)) ^ ((ia << 4) | (ia >> 4)) ^ 0x63
        s &= 0xFF
        sbox[a] = s
        inv_sbox[s] = a
    return sbox, inv_sbox


AES_SBOX, AES_INV_SBOX = _build_aes_tables()


def _gf_mul(a: int, b: int) -> int:
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def aes_shift_rows_sub(st: bytes) -> bytes:
    perm = (0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11)
    return bytes(AES_SBOX[st[p]] for p in perm)


def aes_inv_shift_rows_sub(st: bytes) -> bytes:
    perm = (0, 13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3)
    return bytes(AES_INV_SBOX[st[p]] for p in perm)


def aes_mix_columns(st: bytes) -> bytes:
    out = bytearray(16)
    for c in range(4):
        i = c * 4
        s0, s1, s2, s3 = st[i], st[i + 1], st[i + 2], st[i + 3]
        out[i + 0] = _gf_mul(2, s0) ^ _gf_mul(3, s1) ^ s2 ^ s3
        out[i + 1] = s0 ^ _gf_mul(2, s1) ^ _gf_mul(3, s2) ^ s3
        out[i + 2] = s0 ^ s1 ^ _gf_mul(2, s2) ^ _gf_mul(3, s3)
        out[i + 3] = _gf_mul(3, s0) ^ s1 ^ s2 ^ _gf_mul(2, s3)
    return bytes(out)


def aes_inv_mix_columns(st: bytes) -> bytes:
    out = bytearray(16)
    for c in range(4):
        i = c * 4
        s0, s1, s2, s3 = st[i], st[i + 1], st[i + 2], st[i + 3]
        out[i + 0] = _gf_mul(14, s0) ^ _gf_mul(11, s1) ^ _gf_mul(13, s2) ^ _gf_mul(9, s3)
        out[i + 1] = _gf_mul(9, s0) ^ _gf_mul(14, s1) ^ _gf_mul(11, s2) ^ _gf_mul(13, s3)
        out[i + 2] = _gf_mul(13, s0) ^ _gf_mul(9, s1) ^ _gf_mul(14, s2) ^ _gf_mul(11, s3)
        out[i + 3] = _gf_mul(11, s0) ^ _gf_mul(13, s1) ^ _gf_mul(9, s2) ^ _gf_mul(14, s3)
    return bytes(out)


def aes_xor16(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def ref_aes_encrypt_block(pt: bytes, round_keys: Sequence[bytes]) -> bytes:
    nr = len(round_keys) - 1
    st = aes_xor16(pt, round_keys[0])
    for r in range(1, nr):
        st = aes_xor16(aes_mix_columns(aes_shift_rows_sub(st)), round_keys[r])
    return aes_xor16(aes_shift_rows_sub(st), round_keys[nr])


def ref_aes_derive_drk(erk: Sequence[bytes]) -> List[bytes]:
    nr = len(erk) - 1
    drk = [erk[nr]]
    for r in range(nr - 1, 0, -1):
        drk.append(aes_inv_mix_columns(erk[r]))
    drk.append(erk[0])
    return drk


def ref_aes_decrypt_block(ct: bytes, drk: Sequence[bytes]) -> bytes:
    nr = len(drk) - 1
    st = aes_xor16(ct, drk[0])
    for r in range(1, nr):
        st = aes_xor16(aes_inv_mix_columns(aes_inv_shift_rows_sub(st)), drk[r])
    return aes_xor16(aes_inv_shift_rows_sub(st), drk[nr])


def _crc32_step_bits(crc: int, val: int, nbits: int, poly: int) -> int:
    c = crc & 0xFFFFFFFF
    for i in range(nbits):
        bit = ((val >> i) ^ c) & 1
        c >>= 1
        if bit:
            c ^= poly
    return c & 0xFFFFFFFF


def ref_crc32_update(init_crc: int, data: bytes, castagnoli: bool = False) -> int:
    poly = 0x82F63B78 if castagnoli else 0xEDB88320
    c = (~init_crc) & 0xFFFFFFFF
    for b in data:
        c = _crc32_step_bits(c, b, 8, poly)
    return (~c) & 0xFFFFFFFF


def _clmul64(a: int, b: int) -> int:
    """Carry-less 64x64 -> 128-bit polynomial multiply over GF(2)."""
    a &= 0xFFFFFFFFFFFFFFFF
    b &= 0xFFFFFFFFFFFFFFFF
    p = 0
    for i in range(64):
        if (b >> i) & 1:
            p ^= a << i
    return p & ((1 << 128) - 1)


def _rbit8(b: int) -> int:
    b &= 0xFF
    b = ((b & 0xF0) >> 4) | ((b & 0x0F) << 4)
    b = ((b & 0xCC) >> 2) | ((b & 0x33) << 2)
    b = ((b & 0xAA) >> 1) | ((b & 0x55) << 1)
    return b


def ref_ghash_mul(x16: bytes, h16: bytes) -> bytes:
    """NIST SP 800-38D §6.3 GF(2^128) bit-reflected multiplication (R = 0xE1 << 120)."""
    x = int.from_bytes(x16, "big")
    v = int.from_bytes(h16, "big")
    z = 0
    r_poly = 0xE1 << 120
    for i in range(128):
        if (x >> (127 - i)) & 1:
            z ^= v
        lsb = v & 1
        v >>= 1
        if lsb:
            v ^= r_poly
    return z.to_bytes(16, "big")


def ref_ghash_blocks(state16: bytes, h16: bytes, data: bytes) -> bytes:
    """NIST SP 800-38D §6.4 multi-block GHASH update over 16-byte blocks."""
    if len(data) % 16 != 0:
        raise ValueError(f"GHASH block data length {len(data)} is not a multiple of 16")
    y = bytes(state16)
    for off in range(0, len(data), 16):
        y = ref_ghash_mul(aes_xor16(y, data[off : off + 16]), h16)
    return y


def ref_aes_ctr_xor(src: bytes, round_keys: Sequence[bytes], iv_ctr16: bytes) -> bytes:
    """NIST SP 800-38D §6.5 GCTR with inc_32 modulo 2^32 on rightmost 32-bit lane."""
    if len(iv_ctr16) != 16:
        raise ValueError("iv_ctr16 must be 16 bytes")
    nonce12 = iv_ctr16[:12]
    ctr32 = struct.unpack_from(">I", iv_ctr16, 12)[0]
    out = bytearray(len(src))
    off = 0
    n = len(src)
    while off < n:
        cb = nonce12 + struct.pack(">I", ctr32 & 0xFFFFFFFF)
        ks = ref_aes_encrypt_block(cb, round_keys)
        ctr32 = (ctr32 + 1) & 0xFFFFFFFF
        take = min(16, n - off)
        for j in range(take):
            out[off + j] = src[off + j] ^ ks[j]
        off += take
    return bytes(out)


def _rotl32(v: int, r: int) -> int:
    v &= 0xFFFFFFFF
    return (((v << r) & 0xFFFFFFFF) | (v >> (32 - r))) & 0xFFFFFFFF


def _chacha_qr(st: List[int], a: int, b: int, c: int, d: int) -> None:
    st[a] = (st[a] + st[b]) & 0xFFFFFFFF
    st[d] = _rotl32(st[d] ^ st[a], 16)
    st[c] = (st[c] + st[d]) & 0xFFFFFFFF
    st[b] = _rotl32(st[b] ^ st[c], 12)
    st[a] = (st[a] + st[b]) & 0xFFFFFFFF
    st[d] = _rotl32(st[d] ^ st[a], 8)
    st[c] = (st[c] + st[d]) & 0xFFFFFFFF
    st[b] = _rotl32(st[b] ^ st[c], 7)


def ref_chacha20_block(key32: bytes, counter: int, nonce12: bytes) -> bytes:
    """RFC 8439 §2.3 20-round ChaCha20 64-byte block function."""
    if len(key32) != 32 or len(nonce12) != 12:
        raise ValueError("ChaCha20 requires 32-byte key and 12-byte nonce")
    init = [
        0x61707865,
        0x3320646E,
        0x79622D32,
        0x6B206574,
        *struct.unpack("<8I", key32),
        counter & 0xFFFFFFFF,
        *struct.unpack("<3I", nonce12),
    ]
    ws = list(init)
    for _ in range(10):
        _chacha_qr(ws, 0, 4, 8, 12)
        _chacha_qr(ws, 1, 5, 9, 13)
        _chacha_qr(ws, 2, 6, 10, 14)
        _chacha_qr(ws, 3, 7, 11, 15)
        _chacha_qr(ws, 0, 5, 10, 15)
        _chacha_qr(ws, 1, 6, 11, 12)
        _chacha_qr(ws, 2, 7, 8, 13)
        _chacha_qr(ws, 3, 4, 9, 14)
    return struct.pack("<16I", *((ws[i] + init[i]) & 0xFFFFFFFF for i in range(16)))


def ref_chacha20_xor(src: bytes, key32: bytes, counter: int, nonce12: bytes) -> bytes:
    """RFC 8439 §2.4 ChaCha20 stream cipher XOR with 32-bit block counter wrap."""
    out = bytearray(len(src))
    off = 0
    n = len(src)
    blk_idx = 0
    while off < n:
        ks = ref_chacha20_block(key32, (counter + blk_idx) & 0xFFFFFFFF, nonce12)
        blk_idx += 1
        take = min(64, n - off)
        for j in range(take):
            out[off + j] = src[off + j] ^ ks[j]
        off += take
    return bytes(out)


# ============================================================================
# 2. Mach-O & ELF64 `.text` Symbol Byte Extractor
# ============================================================================

def parse_symmap(symmap_path: Path) -> List[Tuple[int, str]]:
    entries: List[Tuple[int, str]] = []
    for raw in symmap_path.read_text(encoding="utf-8").splitlines():
        parts = raw.strip().split()
        if len(parts) >= 2 and parts[0].isdigit():
            entries.append((int(parts[0]), parts[1]))
    entries.sort(key=lambda x: x[0])
    return entries


def extract_macho_text_base(data: bytes) -> Tuple[int, int]:
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from("<IIIIIIII", data, 0)
    if magic != 0xFEEDFACF:
        raise ValueError(f"expected 64-bit Mach-O magic 0xFEEDFACF, got 0x{magic:08x}")
    pos = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, pos)
        if cmd == 0x19:  # LC_SEGMENT_64
            nsects = struct.unpack_from("<I", data, pos + 64)[0]
            spos = pos + 72
            for _ in range(nsects):
                sectname = data[spos : spos + 16].split(b"\x00", 1)[0].decode("ascii", "replace")
                segname = data[spos + 16 : spos + 32].split(b"\x00", 1)[0].decode("ascii", "replace")
                size = struct.unpack_from("<Q", data, spos + 40)[0]
                offset = struct.unpack_from("<I", data, spos + 48)[0]
                if segname == "__TEXT" and sectname == "__text":
                    return offset, size
                spos += 80
        pos += cmdsize
    raise ValueError("Mach-O __TEXT,__text section not found")


def extract_elf64_exec_base(data: bytes) -> Tuple[int, int]:
    if data[:4] != b"\x7fELF" or data[4] != 2:
        raise ValueError("expected 64-bit ELF binary")
    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    for i in range(e_phnum):
        p_type, p_flags, p_offset, _, _, p_filesz = struct.unpack_from(
            "<IIQQQQ", data, e_phoff + i * e_phentsize
        )
        if p_type == 1 and (p_flags & 1):  # PT_LOAD + PF_X
            e_shoff = struct.unpack_from("<Q", data, 40)[0]
            e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
            if e_shoff and e_shnum and e_shstrndx < e_shnum:
                str_off, str_sz = struct.unpack_from("<QQ", data, e_shoff + e_shstrndx * e_shentsize + 24)
                shstr = data[str_off : str_off + str_sz]
                for si in range(e_shnum):
                    sh_name, sh_type, sh_flags, _, sh_offset, sh_size = struct.unpack_from(
                        "<IIQQQQ", data, e_shoff + si * e_shentsize
                    )
                    nm = shstr[sh_name:].split(b"\x00", 1)[0]
                    if nm == b".text" and (sh_flags & 0x4):
                        return sh_offset, sh_size
            return p_offset, p_filesz
    raise ValueError("ELF64 executable segment not found")


def extract_symbol_bytes(binary_path: Path, symmap_path: Path, symbol: str) -> bytes:
    raw = binary_path.read_bytes()
    if raw[:4] == b"\xcf\xfa\xed\xfe":
        text_off, text_sz = extract_macho_text_base(raw)
    elif raw[:4] == b"\x7fELF":
        text_off, text_sz = extract_elf64_exec_base(raw)
    else:
        raise ValueError(f"unsupported binary format for {binary_path}")

    entries = parse_symmap(symmap_path)
    for idx, (off, name) in enumerate(entries):
        if name == symbol:
            end_off = entries[idx + 1][0] if idx + 1 < len(entries) else text_sz
            return raw[text_off + off : text_off + end_off]
    raise KeyError(f"symbol '{symbol}' not found in {symmap_path}")


# ============================================================================
# 3. Lightweight ARM64 Crypto, ChaCha20 & CRC32 Machine-Code Byte Micro-Emulator
# ============================================================================

def _sxt(val: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return (val & (sign - 1)) - (val & sign)


class Arm64CryptoEmulator:
    """Executes raw ARM64 `.text` instruction words for AES, GHASH, ChaCha20, and CRC32/CRC32C."""

    CODE_BASE = 0xA000
    INIT_SP = 0xF000

    def __init__(self) -> None:
        self.mem = bytearray(65536)
        self.x = [0] * 32
        self.sp = self.INIT_SP
        self.v = [b"\x00" * 16 for _ in range(32)]
        self.nzcv = (0, 0, 0, 0)  # N, Z, C, V

    def rx(self, reg: int) -> int:
        return 0 if reg == 31 else (self.x[reg] & 0xFFFFFFFFFFFFFFFF)

    def rbase(self, reg: int) -> int:
        return (self.sp & 0xFFFFFFFFFFFFFFFF) if reg == 31 else self.rx(reg)

    def wx(self, reg: int, val: int) -> None:
        if reg < 31:
            self.x[reg] = val & 0xFFFFFFFFFFFFFFFF

    def wsp(self, reg: int, val: int) -> None:
        if reg == 31:
            self.sp = val & 0xFFFFFFFFFFFFFFFF
        else:
            self.wx(reg, val)

    def rw(self, reg: int) -> int:
        return 0 if reg == 31 else (self.x[reg] & 0xFFFFFFFF)

    def ww(self, reg: int, val: int) -> None:
        if reg < 31:
            self.x[reg] = val & 0xFFFFFFFF

    def write_bytes(self, addr: int, data: bytes) -> None:
        self.mem[addr : addr + len(data)] = data

    def read_bytes(self, addr: int, n: int) -> bytes:
        return bytes(self.mem[addr : addr + n])

    def _set_flags_sub(self, a: int, b: int, bits: int = 64) -> int:
        mask = (1 << bits) - 1
        sign_bit = bits - 1
        a &= mask
        b &= mask
        res = (a - b) & mask
        n = (res >> sign_bit) & 1
        z = 1 if res == 0 else 0
        c = 1 if a >= b else 0
        sa = (a >> sign_bit) & 1
        sb = (b >> sign_bit) & 1
        sr = (res >> sign_bit) & 1
        v = 1 if (sa != sb and sa != sr) else 0
        self.nzcv = (n, z, c, v)
        return res

    def _set_flags_sub64(self, a: int, b: int) -> int:
        return self._set_flags_sub(a, b, 64)

    def _cond_holds(self, cond: int) -> bool:
        n, z, c, v = self.nzcv
        base = cond >> 1
        if base == 0:
            ok = z == 1
        elif base == 1:
            ok = c == 1
        elif base == 2:
            ok = n == 1
        elif base == 3:
            ok = v == 1
        elif base == 4:
            ok = c == 1 and z == 0
        elif base == 5:
            ok = n == v
        elif base == 6:
            ok = z == 0 and n == v
        else:
            ok = True
        if (cond & 1) and cond != 0xF:
            ok = not ok
        return ok

    def run(self, code: bytes, max_steps: int = 250000) -> int:
        if len(code) % 4 != 0:
            raise ValueError(f"ARM64 code length {len(code)} is not 4-byte aligned")
        self.mem[self.CODE_BASE : self.CODE_BASE + len(code)] = code
        pc = 0
        steps = 0
        while True:
            if pc < 0 or pc + 4 > len(code):
                raise RuntimeError(f"ARM64 PC out of bounds: pc={pc} len={len(code)}")
            steps += 1
            if steps > max_steps:
                raise RuntimeError("ARM64 emulator step budget exceeded")
            ins = struct.unpack_from("<I", code, pc)[0]
            if ins == 0xD65F03C0:  # ret
                return self.rx(0)
            if ins in (0xD503201F, 0xD503245F, 0xD50324DF):  # nop / bti
                pc += 4
                continue
            # PC-relative `adr xD, rel21`
            if (ins & 0x9F000000) == 0x10000000:
                immlo = (ins >> 29) & 3
                immhi = (ins >> 5) & 0x7FFFF
                rel = _sxt((immhi << 2) | immlo, 21)
                rd = ins & 0x1F
                self.wx(rd, self.CODE_BASE + pc + rel)
                pc += 4
                continue
            # Unconditional branch `b imm26`
            if (ins & 0xFC000000) == 0x14000000:
                off = _sxt(ins & 0x03FFFFFF, 26) * 4
                pc += off
                continue
            # Conditional branch `b.cond imm19`
            if (ins & 0xFF000010) == 0x54000000:
                cond = ins & 0xF
                off = _sxt((ins >> 5) & 0x7FFFF, 19) * 4
                pc = (pc + off) if self._cond_holds(cond) else (pc + 4)
                continue
            # cbz / cbnz 32-bit or 64-bit
            if (ins & 0x7E000000) == 0x34000000:
                sf = (ins >> 31) & 1
                is_nz = (ins >> 24) & 1
                rt = ins & 0x1F
                off = _sxt((ins >> 5) & 0x7FFFF, 19) * 4
                val = self.rx(rt) if sf else self.rw(rt)
                take = (val != 0) if is_nz else (val == 0)
                pc = (pc + off) if take else (pc + 4)
                continue
            # movz / movn / movk 64-bit
            if (ins & 0xFF800000) in (0xD2800000, 0x92800000, 0xF2800000):
                opc = (ins >> 29) & 3
                hw = ((ins >> 21) & 3) * 16
                imm16 = (ins >> 5) & 0xFFFF
                rd = ins & 0x1F
                if opc == 2:  # movz
                    self.wx(rd, imm16 << hw)
                elif opc == 0:  # movn
                    self.wx(rd, ~(imm16 << hw))
                else:  # movk
                    cur = self.rx(rd) & ~(0xFFFF << hw)
                    self.wx(rd, cur | (imm16 << hw))
                pc += 4
                continue
            # mvn wD, wM (orn wD, wzr, wM: 0x2A2003E0)
            if (ins & 0xFFE0FFE0) == 0x2A2003E0:
                rm = (ins >> 16) & 0x1F
                rd = ins & 0x1F
                self.ww(rd, (~self.rw(rm)) & 0xFFFFFFFF)
                pc += 4
                continue
            # add / sub / subs 32-bit immediate
            if (ins & 0xFF000000) in (0x11000000, 0x51000000, 0x71000000):
                op_hi = (ins >> 24) & 0xFF
                sh = 12 if ((ins >> 22) & 1) else 0
                imm12 = ((ins >> 10) & 0xFFF) << sh
                rn = (ins >> 5) & 0x1F
                rd = ins & 0x1F
                lhs = (self.sp & 0xFFFFFFFF) if (rn == 31 and op_hi != 0x71) else self.rw(rn)
                if op_hi == 0x11:
                    if rd == 31:
                        self.sp = (lhs + imm12) & 0xFFFFFFFF
                    else:
                        self.ww(rd, lhs + imm12)
                elif op_hi == 0x51:
                    if rd == 31:
                        self.sp = (lhs - imm12) & 0xFFFFFFFF
                    else:
                        self.ww(rd, lhs - imm12)
                else:
                    res = self._set_flags_sub(lhs, imm12, 32)
                    self.ww(rd, res)
                pc += 4
                continue
            # add / sub / subs 64-bit immediate
            if (ins & 0xFF000000) in (0x91000000, 0xD1000000, 0xF1000000):
                op_hi = (ins >> 24) & 0xFF
                sh = 12 if ((ins >> 22) & 1) else 0
                imm12 = ((ins >> 10) & 0xFFF) << sh
                rn = (ins >> 5) & 0x1F
                rd = ins & 0x1F
                lhs = self.rbase(rn)
                if op_hi == 0x91:
                    self.wsp(rd, lhs + imm12)
                elif op_hi == 0xD1:
                    self.wsp(rd, lhs - imm12)
                else:  # subs / cmp (rd=31 is XZR)
                    res = self._set_flags_sub64(lhs, imm12)
                    self.wx(rd, res)
                pc += 4
                continue
            # add / sub / subs 64-bit shifted register
            if (ins & 0xFF200000) in (0x8B000000, 0xCB000000, 0xEB000000):
                op_hi = (ins >> 24) & 0xFF
                shift_t = (ins >> 22) & 3
                rm = (ins >> 16) & 0x1F
                imm6 = (ins >> 10) & 0x3F
                rn = (ins >> 5) & 0x1F
                rd = ins & 0x1F
                rhs = self.rx(rm)
                if shift_t == 0:
                    rhs = (rhs << imm6) & 0xFFFFFFFFFFFFFFFF
                elif shift_t == 1:
                    rhs = rhs >> imm6
                lhs = self.rx(rn)
                if op_hi == 0x8B:
                    self.wx(rd, lhs + rhs)
                elif op_hi == 0xCB:
                    self.wx(rd, lhs - rhs)
                else:
                    res = self._set_flags_sub64(lhs, rhs)
                    self.wx(rd, res)
                pc += 4
                continue
            # orr xD, xN, xM (including mov xD, xM)
            if (ins & 0xFF200000) == 0xAA000000:
                shift_t = (ins >> 22) & 3
                rm = (ins >> 16) & 0x1F
                imm6 = (ins >> 10) & 0x3F
                rn = (ins >> 5) & 0x1F
                rd = ins & 0x1F
                rhs = self.rx(rm)
                if shift_t == 0:
                    rhs = (rhs << imm6) & 0xFFFFFFFFFFFFFFFF
                elif shift_t == 1:
                    rhs = rhs >> imm6
                self.wx(rd, self.rx(rn) | rhs)
                pc += 4
                continue
            # eor wD/xD, wN/xN, wM/xM
            if (ins & 0x7F200000) == 0x4A000000:
                sf = (ins >> 31) & 1
                shift_t = (ins >> 22) & 3
                rm = (ins >> 16) & 0x1F
                imm6 = (ins >> 10) & 0x3F
                rn = (ins >> 5) & 0x1F
                rd = ins & 0x1F
                if sf == 1:
                    rhs = self.rx(rm)
                    if shift_t == 0:
                        rhs = (rhs << imm6) & 0xFFFFFFFFFFFFFFFF
                    elif shift_t == 1:
                        rhs = rhs >> imm6
                    self.wx(rd, self.rx(rn) ^ rhs)
                else:
                    rhs = self.rw(rm)
                    if shift_t == 0:
                        rhs = (rhs << (imm6 & 31)) & 0xFFFFFFFF
                    elif shift_t == 1:
                        rhs = rhs >> (imm6 & 31)
                    self.ww(rd, self.rw(rn) ^ rhs)
                pc += 4
                continue
            # ldr / str wT, [xN, #uimm12*4]
            if (ins & 0xFFC00000) in (0xB9400000, 0xB9000000):
                is_load = ((ins >> 22) & 1) == 1
                imm12 = ((ins >> 10) & 0xFFF) * 4
                rn = (ins >> 5) & 0x1F
                rt = ins & 0x1F
                addr = self.rbase(rn) + imm12
                if is_load:
                    self.ww(rt, struct.unpack_from("<I", self.mem, addr)[0])
                else:
                    struct.pack_into("<I", self.mem, addr, self.rw(rt))
                pc += 4
                continue
            # ldr / str xT, [xN, #uimm12*8]
            if (ins & 0xFFC00000) in (0xF9400000, 0xF9000000):
                is_load = ((ins >> 22) & 1) == 1
                imm12 = ((ins >> 10) & 0xFFF) * 8
                rn = (ins >> 5) & 0x1F
                rt = ins & 0x1F
                addr = self.rbase(rn) + imm12
                if is_load:
                    self.wx(rt, struct.unpack_from("<Q", self.mem, addr)[0])
                else:
                    struct.pack_into("<Q", self.mem, addr, self.rx(rt))
                pc += 4
                continue
            # ldp xT1, xT2, [xN, #imm7*8]
            if (ins & 0xFFC00000) == 0xA9400000:
                imm7 = _sxt((ins >> 15) & 0x7F, 7) * 8
                rt2 = (ins >> 10) & 0x1F
                rn = (ins >> 5) & 0x1F
                rt1 = ins & 0x1F
                addr = self.rbase(rn) + imm7
                self.wx(rt1, struct.unpack_from("<Q", self.mem, addr)[0])
                self.wx(rt2, struct.unpack_from("<Q", self.mem, addr + 8)[0])
                pc += 4
                continue
            # Post-indexed scalar loads
            if (ins & 0x3FE00C00) == 0x38400400:
                size_log2 = (ins >> 30) & 3
                imm9 = _sxt((ins >> 12) & 0x1FF, 9)
                rn = (ins >> 5) & 0x1F
                rt = ins & 0x1F
                addr = self.rbase(rn)
                if size_log2 == 3:
                    self.wx(rt, struct.unpack_from("<Q", self.mem, addr)[0])
                elif size_log2 == 2:
                    self.ww(rt, struct.unpack_from("<I", self.mem, addr)[0])
                elif size_log2 == 1:
                    self.ww(rt, struct.unpack_from("<H", self.mem, addr)[0])
                else:
                    self.ww(rt, self.mem[addr])
                self.wsp(rn, addr + imm9)
                pc += 4
                continue
            # Post-indexed scalar stores
            if (ins & 0x3FE00C00) == 0x38000400:
                size_log2 = (ins >> 30) & 3
                imm9 = _sxt((ins >> 12) & 0x1FF, 9)
                rn = (ins >> 5) & 0x1F
                rt = ins & 0x1F
                addr = self.rbase(rn)
                if size_log2 == 3:
                    struct.pack_into("<Q", self.mem, addr, self.rx(rt))
                elif size_log2 == 2:
                    struct.pack_into("<I", self.mem, addr, self.rw(rt))
                elif size_log2 == 1:
                    struct.pack_into("<H", self.mem, addr, self.rw(rt) & 0xFFFF)
                else:
                    self.mem[addr] = self.rw(rt) & 0xFF
                self.wsp(rn, addr + imm9)
                pc += 4
                continue
            # ldrb wT, [xN, #uimm12]
            if (ins & 0xFFC00000) == 0x39400000:
                imm12 = (ins >> 10) & 0xFFF
                rn = (ins >> 5) & 0x1F
                rt = ins & 0x1F
                self.ww(rt, self.mem[self.rbase(rn) + imm12])
                pc += 4
                continue
            # Post-indexed 128-bit Q-register ldr / str: [xN], #s9
            if (ins & 0xFFE00C00) in (0x3CC00400, 0x3C800400):
                is_load = ((ins >> 22) & 1) == 1
                imm9 = _sxt((ins >> 12) & 0x1FF, 9)
                rn = (ins >> 5) & 0x1F
                vt = ins & 0x1F
                addr = self.rbase(rn)
                if is_load:
                    self.v[vt] = bytes(self.mem[addr : addr + 16])
                else:
                    self.mem[addr : addr + 16] = self.v[vt]
                self.wsp(rn, addr + imm9)
                pc += 4
                continue
            # 128-bit Q-register ldr / str: 0x3DC00000 / 0x3D800000
            if (ins & 0xFFC00000) in (0x3DC00000, 0x3D800000):
                is_load = ((ins >> 22) & 1) == 1
                imm12 = ((ins >> 10) & 0xFFF) * 16
                rn = (ins >> 5) & 0x1F
                vt = ins & 0x1F
                addr = self.rbase(rn) + imm12
                if is_load:
                    self.v[vt] = bytes(self.mem[addr : addr + 16])
                else:
                    self.mem[addr : addr + 16] = self.v[vt]
                pc += 4
                continue
            # ARMv8 AES: aese (0x4E284800), aesd (0x4E285800), aesmc (0x4E286800), aesimc (0x4E287800)
            if (ins & 0xFFFFFC00) in (0x4E284800, 0x4E285800, 0x4E286800, 0x4E287800):
                subop = ins & 0xFFFFFC00
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                if subop == 0x4E284800:
                    self.v[vd] = aes_shift_rows_sub(aes_xor16(self.v[vd], self.v[vn]))
                elif subop == 0x4E285800:
                    self.v[vd] = aes_inv_shift_rows_sub(aes_xor16(self.v[vd], self.v[vn]))
                elif subop == 0x4E286800:
                    self.v[vd] = aes_mix_columns(self.v[vn])
                else:
                    self.v[vd] = aes_inv_mix_columns(self.v[vn])
                pc += 4
                continue
            # rbit vD.16b, vN.16b (0x6E605800), rev32 vD.16b (0x6E200800), rev32 vD.8h (0x6E600800)
            if (ins & 0xFFFFFC00) == 0x6E605800:
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                self.v[vd] = bytes(_rbit8(b) for b in self.v[vn])
                pc += 4
                continue
            if (ins & 0xFFFFFC00) == 0x6E200800:
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                src_b = self.v[vn]
                self.v[vd] = bytes(
                    src_b[i * 4 + (3 - j)] for i in range(4) for j in range(4)
                )
                pc += 4
                continue
            if (ins & 0xFFFFFC00) == 0x6E600800:  # rev32 vD.8h, vN.8h (rotl32 by 16)
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                lanes = struct.unpack("<4I", self.v[vn])
                self.v[vd] = struct.pack("<4I", *((((w << 16) | (w >> 16)) & 0xFFFFFFFF) for w in lanes))
                pc += 4
                continue
            # shl vD.4s, vN.4s, #sh (0x4F205400..0x4F3F5400) & ushr vD.4s, vN.4s, #rsh (0x6F200400..0x6F3F0400)
            if (ins & 0xFF80FC00) == 0x4F005400:
                immhb = (ins >> 16) & 0x7F
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                if 32 <= immhb < 64:
                    sh = immhb - 32
                    lanes = struct.unpack("<4I", self.v[vn])
                    self.v[vd] = struct.pack("<4I", *(((w << sh) & 0xFFFFFFFF) for w in lanes))
                    pc += 4
                    continue
            if (ins & 0xFF80FC00) == 0x6F000400:
                immhb = (ins >> 16) & 0x7F
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                if 32 <= immhb < 64:
                    rsh = 64 - immhb
                    lanes = struct.unpack("<4I", self.v[vn])
                    self.v[vd] = struct.pack("<4I", *((w >> rsh) for w in lanes))
                    pc += 4
                    continue
            # ext vD.16b, vN.16b, vM.16b, #imm4 (0x6E000000)
            if (ins & 0xFFE08400) == 0x6E000000:
                vm = (ins >> 16) & 0x1F
                imm4 = (ins >> 11) & 0xF
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                concat = self.v[vn] + self.v[vm]
                self.v[vd] = concat[imm4 : imm4 + 16]
                pc += 4
                continue
            # pmull vD.1q, vN.1d, vM.1d (0x0EE0E000) & pmull2 vD.1q, vN.2d, vM.2d (0x4EE0E000)
            if (ins & 0xBFE0FC00) == 0x0EE0E000:
                is_hi = ((ins >> 30) & 1) == 1
                vm = (ins >> 16) & 0x1F
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                off = 8 if is_hi else 0
                a64 = struct.unpack_from("<Q", self.v[vn], off)[0]
                b64 = struct.unpack_from("<Q", self.v[vm], off)[0]
                self.v[vd] = _clmul64(a64, b64).to_bytes(16, "little")
                pc += 4
                continue
            # ins vD.<T>[idx], xN/wN (0x4E001C00)
            if (ins & 0xFFE0FC00) == 0x4E001C00:
                imm5 = (ins >> 16) & 0x1F
                rn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                buf = bytearray(self.v[vd])
                if imm5 & 1:
                    buf[imm5 >> 1] = self.rw(rn) & 0xFF
                elif imm5 & 2:
                    struct.pack_into("<H", buf, (imm5 >> 2) * 2, self.rw(rn) & 0xFFFF)
                elif imm5 & 4:
                    struct.pack_into("<I", buf, (imm5 >> 3) * 4, self.rw(rn) & 0xFFFFFFFF)
                elif imm5 & 8:
                    struct.pack_into("<Q", buf, (imm5 >> 4) * 8, self.rx(rn))
                self.v[vd] = bytes(buf)
                pc += 4
                continue
            # add vD.4s, vN.4s, vM.4s (0x4EA08400)
            if (ins & 0xFFE0FC00) == 0x4EA08400:
                vm = (ins >> 16) & 0x1F
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                la = struct.unpack("<4I", self.v[vn])
                lb = struct.unpack("<4I", self.v[vm])
                self.v[vd] = struct.pack("<4I", *((x + y) & 0xFFFFFFFF for x, y in zip(la, lb)))
                pc += 4
                continue
            # orr vD.16b, vN.16b, vM.16b (0x4EA01C00, also mov vD.16b, vN.16b)
            if (ins & 0xFFE0FC00) == 0x4EA01C00:
                vm = (ins >> 16) & 0x1F
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                self.v[vd] = bytes(x | y for x, y in zip(self.v[vn], self.v[vm]))
                pc += 4
                continue
            # eor vD.16b, vN.16b, vM.16b (0x6E201C00)
            if (ins & 0xFFE0FC00) == 0x6E201C00:
                vm = (ins >> 16) & 0x1F
                vn = (ins >> 5) & 0x1F
                vd = ins & 0x1F
                self.v[vd] = aes_xor16(self.v[vn], self.v[vm])
                pc += 4
                continue
            # ARMv8 CRC32 / CRC32C: 0x1AC04000 (b/h/w) or 0x9AC04C00 (x)
            if (ins & 0x7FE0E000) == 0x1AC04000:
                sf = (ins >> 31) & 1
                rm = (ins >> 16) & 0x1F
                is_c = ((ins >> 12) & 1) == 1
                sz = (ins >> 10) & 3
                rn = (ins >> 5) & 0x1F
                rd = ins & 0x1F
                nbits = 64 if (sf == 1 and sz == 3) else (8 << sz)
                poly = 0x82F63B78 if is_c else 0xEDB88320
                val = self.rx(rm) if nbits == 64 else self.rw(rm)
                self.ww(rd, _crc32_step_bits(self.rw(rn), val, nbits, poly))
                pc += 4
                continue
            raise RuntimeError(f"unhandled ARM64 instruction 0x{ins:08x} at pc={pc}")


# ============================================================================
# 4. Lightweight x86-64 Crypto, ChaCha20 & CRC32C Machine-Code Byte Micro-Emulator
# ============================================================================

class X64CryptoEmulator:
    """Executes raw x86-64 `.text` machine-code bytes for AES-NI, PCLMULQDQ, SSE2 ChaCha20, and CRC32C."""

    CODE_BASE = 0xA000
    INIT_RSP = 0xF000

    def __init__(self) -> None:
        self.mem = bytearray(65536)
        # 0:rax, 1:rcx, 2:rdx, 3:rbx, 4:rsp, 5:rbp, 6:rsi, 7:rdi, 8..15:r8..r15
        self.r = [0] * 16
        self.r[4] = self.INIT_RSP
        self.xmm = [b"\x00" * 16 for _ in range(16)]
        self.zf = 0
        self.sf = 0
        self.of = 0

    def rr(self, idx: int) -> int:
        return self.r[idx] & 0xFFFFFFFFFFFFFFFF

    def wr(self, idx: int, val: int, w64: bool = True) -> None:
        mask = 0xFFFFFFFFFFFFFFFF if w64 else 0xFFFFFFFF
        self.r[idx] = val & mask

    def _set_flags_sub(self, a: int, b: int, bits: int = 64) -> int:
        mask = (1 << bits) - 1
        sign_bit = bits - 1
        a &= mask
        b &= mask
        res = (a - b) & mask
        self.zf = 1 if res == 0 else 0
        self.sf = (res >> sign_bit) & 1
        sa = (a >> sign_bit) & 1
        sb = (b >> sign_bit) & 1
        sr = self.sf
        self.of = 1 if (sa != sb and sa != sr) else 0
        return res

    def _cc_holds(self, cc: int) -> bool:
        if cc == 0x4:  # E / Z
            return self.zf == 1
        if cc == 0x5:  # NE / NZ
            return self.zf == 0
        if cc == 0xC:  # L (SF != OF)
            return self.sf != self.of
        if cc == 0xD:  # GE (SF == OF)
            return self.sf == self.of
        if cc == 0xE:  # LE (ZF=1 or SF!=OF)
            return self.zf == 1 or (self.sf != self.of)
        if cc == 0xF:  # G (ZF=0 and SF==OF)
            return self.zf == 0 and (self.sf == self.of)
        raise RuntimeError(f"unsupported x64 condition code 0x{cc:x}")

    def _decode_modrm_ea(self, code: bytes, pos: int, rex_b: int, rex_x: int) -> Tuple[int, int, int, bool]:
        modrm = code[pos]
        pos += 1
        mod = (modrm >> 6) & 3
        reg = (modrm >> 3) & 7
        rm = modrm & 7
        if mod == 3:
            return reg, rm | (rex_b << 3), pos, True
        if mod == 0 and rm == 5:  # [rip + disp32] in 64-bit mode
            disp = struct.unpack_from("<i", code, pos)[0]
            pos += 4
            return reg, (self.CODE_BASE + pos + disp) & 0xFFFFFFFFFFFFFFFF, pos, False
        if rm == 4:  # SIB
            sib = code[pos]
            pos += 1
            scale = 1 << ((sib >> 6) & 3)
            idx = ((sib >> 3) & 7) | (rex_x << 3)
            base = (sib & 7) | (rex_b << 3)
            ea = self.rr(base) + (0 if idx == 4 else self.rr(idx) * scale)
        else:
            ea = self.rr(rm | (rex_b << 3))
        if mod == 1:
            disp = _sxt(code[pos], 8)
            pos += 1
            ea = (ea + disp) & 0xFFFFFFFFFFFFFFFF
        elif mod == 2:
            disp = struct.unpack_from("<i", code, pos)[0]
            pos += 4
            ea = (ea + disp) & 0xFFFFFFFFFFFFFFFF
        return reg, ea, pos, False

    def run(self, code: bytes, max_steps: int = 250000) -> int:
        self.mem[self.CODE_BASE : self.CODE_BASE + len(code)] = code
        pc = 0
        steps = 0
        while True:
            if pc < 0 or pc >= len(code):
                raise RuntimeError(f"x64 PC out of bounds: pc={pc} len={len(code)}")
            steps += 1
            if steps > max_steps:
                raise RuntimeError("x64 emulator step budget exceeded")
            # endbr64
            if code[pc : pc + 4] == b"\xf3\x0f\x1e\xfa":
                pc += 4
                continue
            pfx_66 = False
            pfx_f2 = False
            pfx_f3 = False
            while code[pc] in (0x66, 0xF2, 0xF3):
                b0 = code[pc]
                if b0 == 0x66:
                    pfx_66 = True
                elif b0 == 0xF2:
                    pfx_f2 = True
                elif b0 == 0xF3:
                    pfx_f3 = True
                pc += 1
            rex = 0
            if 0x40 <= code[pc] <= 0x4F:
                rex = code[pc]
                pc += 1
            rex_w = (rex >> 3) & 1
            rex_r = (rex >> 2) & 1
            rex_x = (rex >> 1) & 1
            rex_b = rex & 1

            op = code[pc]
            pc += 1
            if op == 0xC3:  # ret
                return self.rr(0)
            if op == 0x90:  # nop
                continue
            # lea r, m (0x8D)
            if op == 0x8D:
                reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                assert not is_reg
                self.wr(reg | (rex_r << 3), target, w64=bool(rex_w))
                continue
            # mov r/m8, r8 (0x88)
            if op == 0x88:
                reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                rfull = reg | (rex_r << 3)
                bval = self.rr(rfull) & 0xFF
                if is_reg:
                    self.wr(target, (self.rr(target) & ~0xFF) | bval, w64=True)
                else:
                    self.mem[target] = bval
                continue
            # test r/m, r (0x85)
            if op == 0x85:
                reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                rfull = reg | (rex_r << 3)
                bits = 64 if rex_w else 32
                mask = (1 << bits) - 1
                lhs = self.rr(target) if is_reg else (
                    struct.unpack_from("<Q" if rex_w else "<I", self.mem, target)[0]
                )
                res = (lhs & self.rr(rfull)) & mask
                self.zf = 1 if res == 0 else 0
                self.sf = (res >> (bits - 1)) & 1
                self.of = 0
                continue
            # mov r/m, r (0x89) or mov r, r/m (0x8B)
            if op in (0x89, 0x8B):
                reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                rfull = reg | (rex_r << 3)
                w64 = rex_w == 1
                if op == 0x8B:
                    val = self.rr(target) if is_reg else (
                        struct.unpack_from("<Q" if w64 else "<I", self.mem, target)[0]
                    )
                    self.wr(rfull, val, w64=w64)
                else:
                    val = self.rr(rfull)
                    if is_reg:
                        self.wr(target, val, w64=w64)
                    elif w64:
                        struct.pack_into("<Q", self.mem, target, val)
                    else:
                        struct.pack_into("<I", self.mem, target, val & 0xFFFFFFFF)
                continue
            # mov reg, imm32/imm64 (0xB8..0xBF) or 0xC7 /0 mov r/m, imm32
            if 0xB8 <= op <= 0xBF:
                rd = (op - 0xB8) | (rex_b << 3)
                if rex_w:
                    imm = struct.unpack_from("<Q", code, pc)[0]
                    pc += 8
                    self.wr(rd, imm, w64=True)
                else:
                    imm = struct.unpack_from("<I", code, pc)[0]
                    pc += 4
                    self.wr(rd, imm, w64=False)
                continue
            if op == 0xC7:
                _, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                imm = struct.unpack_from("<i", code, pc)[0]
                pc += 4
                if is_reg:
                    self.wr(target, imm, w64=bool(rex_w))
                continue
            # inc / dec r/m (0xFF /0, /1)
            if op == 0xFF:
                sub, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                assert is_reg
                bits = 64 if rex_w else 32
                mask = (1 << bits) - 1
                a = self.rr(target) & mask
                if sub == 0:
                    res = (a + 1) & mask
                    self.zf = 1 if res == 0 else 0
                    self.sf = (res >> (bits - 1)) & 1
                    self.of = 1 if a == ((1 << (bits - 1)) - 1) else 0
                    self.wr(target, res, w64=bool(rex_w))
                    continue
                if sub == 1:
                    res = self._set_flags_sub(a, 1, bits)
                    self.wr(target, res, w64=bool(rex_w))
                    continue
                raise RuntimeError(f"unhandled x64 0xFF /{sub}")
            # not r/m (0xF7 /2)
            if op == 0xF7:
                sub, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                if sub == 2 and is_reg:
                    self.wr(target, ~self.rr(target), w64=bool(rex_w))
                    continue
                raise RuntimeError(f"unhandled x64 0xF7 /{sub}")
            # shift imm8 (0xC1 /4 shl, /5 shr)
            if op == 0xC1:
                sub, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                imm = code[pc] & (63 if rex_w else 31)
                pc += 1
                assert is_reg
                if sub == 4:
                    self.wr(target, self.rr(target) << imm, w64=bool(rex_w))
                elif sub == 5:
                    v = self.rr(target) if rex_w else (self.rr(target) & 0xFFFFFFFF)
                    self.wr(target, v >> imm, w64=bool(rex_w))
                else:
                    raise RuntimeError(f"unhandled x64 0xC1 /{sub}")
                continue
            # ALU reg-to-rm: 0x01 add, 0x09 or, 0x21 and, 0x29 sub, 0x31 xor, 0x39 cmp
            if op in (0x01, 0x09, 0x21, 0x29, 0x31, 0x39):
                reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                assert is_reg
                rsrc = reg | (rex_r << 3)
                bits = 64 if rex_w else 32
                mask = (1 << bits) - 1
                a = self.rr(target)
                b = self.rr(rsrc)
                if op == 0x01:
                    self.wr(target, a + b, w64=bool(rex_w))
                elif op in (0x09, 0x21, 0x31):
                    res = ((a | b) if op == 0x09 else ((a & b) if op == 0x21 else (a ^ b))) & mask
                    self.zf = 1 if res == 0 else 0
                    self.sf = (res >> (bits - 1)) & 1
                    self.of = 0
                    self.wr(target, res, w64=bool(rex_w))
                elif op == 0x29:
                    res = self._set_flags_sub(a, b, bits)
                    self.wr(target, res, w64=bool(rex_w))
                else:  # 0x39 cmp r/m, reg -> target - rsrc
                    self._set_flags_sub(a, b, bits)
                continue
            # ALU imm8 (0x83) or imm32 (0x81): /0 add, /4 and, /5 sub, /7 cmp
            if op in (0x81, 0x83):
                sub, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                assert is_reg
                if op == 0x83:
                    imm = _sxt(code[pc], 8)
                    pc += 1
                else:
                    imm = struct.unpack_from("<i", code, pc)[0]
                    pc += 4
                bits = 64 if rex_w else 32
                a = self.rr(target)
                if sub == 0:
                    self.wr(target, a + imm, w64=bool(rex_w))
                elif sub == 4:
                    self.wr(target, a & imm, w64=bool(rex_w))
                elif sub == 5:
                    res = self._set_flags_sub(a, imm, bits)
                    self.wr(target, res, w64=bool(rex_w))
                elif sub == 7:
                    self._set_flags_sub(a, imm, bits)
                else:
                    raise RuntimeError(f"unhandled x64 0x{op:02x} /{sub}")
                continue
            # Short jcc (0x70..0x7F) & short jmp (0xEB) & near jmp (0xE9)
            if 0x70 <= op <= 0x7F:
                rel = _sxt(code[pc], 8)
                pc += 1
                if self._cc_holds(op & 0xF):
                    pc += rel
                continue
            if op == 0xEB:
                rel = _sxt(code[pc], 8)
                pc = pc + 1 + rel
                continue
            if op == 0xE9:
                rel = struct.unpack_from("<i", code, pc)[0]
                pc = pc + 4 + rel
                continue
            # Two/three-byte 0x0F opcodes
            if op == 0x0F:
                op2 = code[pc]
                pc += 1
                if 0x80 <= op2 <= 0x8F:  # near jcc
                    rel = struct.unpack_from("<i", code, pc)[0]
                    pc += 4
                    if self._cc_holds(op2 & 0xF):
                        pc += rel
                    continue
                if op2 == 0xB6:  # movzx r, r/m8
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    rfull = reg | (rex_r << 3)
                    val = (self.rr(target) & 0xFF) if is_reg else self.mem[target]
                    self.wr(rfull, val, w64=bool(rex_w))
                    continue
                if (pfx_f3 or pfx_66) and op2 in (0x6F, 0x7F, 0x28, 0x29):  # movdqu / movdqa / movapd
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    vreg = reg | (rex_r << 3)
                    if op2 in (0x6F, 0x28):
                        self.xmm[vreg] = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                    else:
                        if is_reg:
                            self.xmm[target] = self.xmm[vreg]
                        else:
                            self.mem[target : target + 16] = self.xmm[vreg]
                    continue
                if pfx_66 and op2 == 0x6C:  # punpcklqdq
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    vdst = reg | (rex_r << 3)
                    rhs = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                    self.xmm[vdst] = self.xmm[vdst][:8] + rhs[:8]
                    continue
                if pfx_66 and op2 == 0x6E:  # movd / movq xmm, r/m
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    vdst = reg | (rex_r << 3)
                    if rex_w:
                        v = self.rr(target) if is_reg else struct.unpack_from("<Q", self.mem, target)[0]
                        self.xmm[vdst] = struct.pack("<QQ", v & 0xFFFFFFFFFFFFFFFF, 0)
                    else:
                        v = (self.rr(target) & 0xFFFFFFFF) if is_reg else struct.unpack_from("<I", self.mem, target)[0]
                        self.xmm[vdst] = struct.pack("<IIQ", v, 0, 0)
                    continue
                if pfx_66 and op2 == 0x70:  # pshufd
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    imm = code[pc]
                    pc += 1
                    vdst = reg | (rex_r << 3)
                    src_b = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                    lanes = struct.unpack("<4I", src_b)
                    self.xmm[vdst] = struct.pack("<4I", *(lanes[(imm >> (2 * k)) & 3] for k in range(4)))
                    continue
                if pfx_66 and op2 == 0x72:  # psrld /2, pslld /6
                    sub, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    imm = code[pc]
                    pc += 1
                    assert is_reg
                    lanes = struct.unpack("<4I", self.xmm[target])
                    if sub == 2:  # psrld
                        self.xmm[target] = (
                            b"\x00" * 16 if imm >= 32 else struct.pack("<4I", *((x >> imm) for x in lanes))
                        )
                    elif sub == 6:  # pslld
                        self.xmm[target] = (
                            b"\x00" * 16
                            if imm >= 32
                            else struct.pack("<4I", *(((x << imm) & 0xFFFFFFFF) for x in lanes))
                        )
                    else:
                        raise RuntimeError(f"unhandled x64 66 0F 72 /{sub}")
                    continue
                if pfx_66 and op2 == 0x73:  # psrlq /2, psrldq /3, psllq /6, pslldq /7
                    sub, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    imm = code[pc]
                    pc += 1
                    assert is_reg
                    cur = self.xmm[target]
                    if sub == 2:  # psrlq
                        l0, l1 = struct.unpack("<2Q", cur)
                        sh = imm
                        if sh >= 64:
                            self.xmm[target] = b"\x00" * 16
                        else:
                            self.xmm[target] = struct.pack("<2Q", l0 >> sh, l1 >> sh)
                    elif sub == 6:  # psllq
                        l0, l1 = struct.unpack("<2Q", cur)
                        sh = imm
                        if sh >= 64:
                            self.xmm[target] = b"\x00" * 16
                        else:
                            m64 = 0xFFFFFFFFFFFFFFFF
                            self.xmm[target] = struct.pack("<2Q", (l0 << sh) & m64, (l1 << sh) & m64)
                    elif sub == 3:  # psrldq (byte shift right)
                        sh_b = min(imm, 16) * 8
                        v128 = int.from_bytes(cur, "little") >> sh_b
                        self.xmm[target] = v128.to_bytes(16, "little")
                    elif sub == 7:  # pslldq (byte shift left)
                        sh_b = min(imm, 16) * 8
                        v128 = (int.from_bytes(cur, "little") << sh_b) & ((1 << 128) - 1)
                        self.xmm[target] = v128.to_bytes(16, "little")
                    else:
                        raise RuntimeError(f"unhandled x64 66 0F 73 /{sub}")
                    continue
                if pfx_66 and op2 == 0xEB:  # por
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    vdst = reg | (rex_r << 3)
                    rhs = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                    self.xmm[vdst] = bytes(x | y for x, y in zip(self.xmm[vdst], rhs))
                    continue
                if pfx_66 and op2 == 0xEF:  # pxor
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    vdst = reg | (rex_r << 3)
                    rhs = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                    self.xmm[vdst] = aes_xor16(self.xmm[vdst], rhs)
                    continue
                if pfx_66 and op2 == 0xFE:  # paddd
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    vdst = reg | (rex_r << 3)
                    rhs = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                    la = struct.unpack("<4I", self.xmm[vdst])
                    lb = struct.unpack("<4I", rhs)
                    self.xmm[vdst] = struct.pack("<4I", *((x + y) & 0xFFFFFFFF for x, y in zip(la, lb)))
                    continue
                if op2 == 0x38:
                    op3 = code[pc]
                    pc += 1
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    rfull = reg | (rex_r << 3)
                    if pfx_66 and op3 == 0x00:  # pshufb
                        rhs = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                        st = self.xmm[rfull]
                        self.xmm[rfull] = bytes(0 if (m & 0x80) else st[m & 0xF] for m in rhs)
                        continue
                    if pfx_66 and op3 in (0xDB, 0xDC, 0xDD, 0xDE, 0xDF):
                        rhs = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                        st = self.xmm[rfull]
                        if op3 == 0xDB:  # aesimc
                            self.xmm[rfull] = aes_inv_mix_columns(rhs)
                        elif op3 == 0xDC:  # aesenc
                            self.xmm[rfull] = aes_xor16(aes_mix_columns(aes_shift_rows_sub(st)), rhs)
                        elif op3 == 0xDD:  # aesenclast
                            self.xmm[rfull] = aes_xor16(aes_shift_rows_sub(st), rhs)
                        elif op3 == 0xDE:  # aesdec
                            self.xmm[rfull] = aes_xor16(aes_inv_mix_columns(aes_inv_shift_rows_sub(st)), rhs)
                        else:  # 0xDF aesdeclast
                            self.xmm[rfull] = aes_xor16(aes_inv_shift_rows_sub(st), rhs)
                        continue
                    if pfx_f2 and op3 in (0xF0, 0xF1):  # SSE4.2 crc32b / crc32q
                        if op3 == 0xF0:
                            val = (self.rr(target) & 0xFF) if is_reg else self.mem[target]
                            nbits = 8
                        else:
                            nbits = 64 if rex_w else 32
                            if is_reg:
                                val = self.rr(target)
                            else:
                                val = struct.unpack_from("<Q" if rex_w else "<I", self.mem, target)[0]
                        crc = self.rr(rfull) & 0xFFFFFFFF
                        self.wr(rfull, _crc32_step_bits(crc, val, nbits, 0x82F63B78), w64=False)
                        continue
                if op2 == 0x3A:
                    op3 = code[pc]
                    pc += 1
                    reg, target, pc, is_reg = self._decode_modrm_ea(code, pc, rex_b, rex_x)
                    imm = code[pc]
                    pc += 1
                    rfull = reg | (rex_r << 3)
                    if pfx_66 and op3 == 0x22:  # pinsrd / pinsrq
                        buf = bytearray(self.xmm[rfull])
                        if rex_w:
                            val = self.rr(target) if is_reg else struct.unpack_from("<Q", self.mem, target)[0]
                            struct.pack_into("<Q", buf, (imm & 1) * 8, val)
                        else:
                            val = (self.rr(target) & 0xFFFFFFFF) if is_reg else struct.unpack_from("<I", self.mem, target)[0]
                            struct.pack_into("<I", buf, (imm & 3) * 4, val)
                        self.xmm[rfull] = bytes(buf)
                        continue
                    if pfx_66 and op3 == 0x44:  # pclmulqdq
                        rhs = self.xmm[target] if is_reg else bytes(self.mem[target : target + 16])
                        a64 = struct.unpack_from("<Q", self.xmm[rfull], 8 if (imm & 1) else 0)[0]
                        b64 = struct.unpack_from("<Q", rhs, 8 if (imm & 0x10) else 0)[0]
                        self.xmm[rfull] = _clmul64(a64, b64).to_bytes(16, "little")
                        continue
            raise RuntimeError(f"unhandled x64 opcode 0x{op:02x} at pc={pc - 1}")


# ============================================================================
# 5. Lightweight WebAssembly + SIMD128 (`0xFD`) Bytecode Virtual Machine
# ============================================================================

def _read_uleb(data: bytes, pos: int) -> Tuple[int, int]:
    val = 0
    shift = 0
    while True:
        b = data[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


def _read_sleb(data: bytes, pos: int, bits: int = 64) -> Tuple[int, int]:
    val = 0
    shift = 0
    while True:
        b = data[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        shift += 7
        if not (b & 0x80):
            if shift < bits and (b & 0x40):
                val |= -(1 << shift)
            elif (b & 0x40):
                val -= (1 << shift)
            return val, pos


class _WasmBranch(Exception):
    def __init__(self, depth: int):
        self.depth = depth


class _WasmReturn(Exception):
    pass


def _v128_lanes(v: int, bits: int, signed: bool = False) -> List[int]:
    cnt = 128 // bits
    mask = (1 << bits) - 1
    sign = 1 << (bits - 1)
    out = []
    for i in range(cnt):
        x = (v >> (i * bits)) & mask
        if signed and (x & sign):
            x -= (1 << bits)
        out.append(x)
    return out


def _v128_pack(lanes: Sequence[int], bits: int) -> int:
    mask = (1 << bits) - 1
    acc = 0
    for i, x in enumerate(lanes):
        acc |= (int(x) & mask) << (i * bits)
    return acc & ((1 << 128) - 1)


class WasmSimdVm:
    """Self-contained Wasm32 + i64 + f32/f64 + Bulk-Memory + SIMD128 (`0xFD`) interpreter."""

    def __init__(self, wasm_bytes: bytes):
        if wasm_bytes[:8] != b"\x00asm\x01\x00\x00\x00":
            raise ValueError("invalid Wasm magic/version header")
        self.types: List[Tuple[Tuple[int, ...], Tuple[int, ...]]] = []
        self.num_imports = 0
        self.import_types: List[int] = []
        self.func_types: List[int] = []
        self.globals: List[int] = []
        self.exports: Dict[str, Tuple[int, int]] = {}
        self.code_bodies: List[bytes] = []
        self.mem = bytearray(65536 * 16)
        self._parse_module(wasm_bytes)

    def _parse_module(self, raw: bytes) -> None:
        pos = 8
        mem_pages = 16
        data_segs: List[Tuple[int, bytes]] = []
        while pos < len(raw):
            sid = raw[pos]
            pos += 1
            sz, pos = _read_uleb(raw, pos)
            sec = raw[pos : pos + sz]
            pos += sz
            if sid == 1:  # Type
                q = 0
                cnt, q = _read_uleb(sec, q)
                for _ in range(cnt):
                    assert sec[q] == 0x60
                    q += 1
                    np, q = _read_uleb(sec, q)
                    params = tuple(sec[q : q + np])
                    q += np
                    nr, q = _read_uleb(sec, q)
                    rets = tuple(sec[q : q + nr])
                    q += nr
                    self.types.append((params, rets))
            elif sid == 2:  # Import
                q = 0
                cnt, q = _read_uleb(sec, q)
                for _ in range(cnt):
                    l1, q = _read_uleb(sec, q)
                    q += l1
                    l2, q = _read_uleb(sec, q)
                    q += l2
                    kd = sec[q]
                    q += 1
                    if kd == 0:
                        tidx, q = _read_uleb(sec, q)
                        self.import_types.append(tidx)
                        self.num_imports += 1
                    else:
                        raise ValueError(f"unsupported Wasm import kind {kd}")
            elif sid == 3:  # Function
                q = 0
                cnt, q = _read_uleb(sec, q)
                for _ in range(cnt):
                    tidx, q = _read_uleb(sec, q)
                    self.func_types.append(tidx)
            elif sid == 5:  # Memory
                q = 0
                cnt, q = _read_uleb(sec, q)
                if cnt >= 1:
                    flags = sec[q]
                    q += 1
                    init_p, q = _read_uleb(sec, q)
                    mem_pages = max(init_p, 1)
                    if flags & 1:
                        _, q = _read_uleb(sec, q)
            elif sid == 6:  # Global
                q = 0
                cnt, q = _read_uleb(sec, q)
                for _ in range(cnt):
                    _vtype = sec[q]
                    _flag = sec[q + 1]
                    q += 2
                    gval, q = self._eval_const_expr(sec, q)
                    self.globals.append(gval)
            elif sid == 7:  # Export
                q = 0
                cnt, q = _read_uleb(sec, q)
                for _ in range(cnt):
                    nl, q = _read_uleb(sec, q)
                    nm = sec[q : q + nl].decode("utf-8")
                    q += nl
                    kd = sec[q]
                    q += 1
                    idx, q = _read_uleb(sec, q)
                    self.exports[nm] = (kd, idx)
            elif sid == 10:  # Code
                q = 0
                cnt, q = _read_uleb(sec, q)
                for _ in range(cnt):
                    bsz, q = _read_uleb(sec, q)
                    self.code_bodies.append(sec[q : q + bsz])
                    q += bsz
            elif sid == 11:  # Data
                q = 0
                cnt, q = _read_uleb(sec, q)
                for _ in range(cnt):
                    mode, q = _read_uleb(sec, q)
                    if mode == 0:
                        off, q = self._eval_const_expr(sec, q)
                        dl, q = _read_uleb(sec, q)
                        data_segs.append((off, sec[q : q + dl]))
                        q += dl
                    elif mode == 1:
                        dl, q = _read_uleb(sec, q)
                        q += dl
                    else:
                        raise ValueError(f"unsupported Wasm data mode {mode}")

        self.mem = bytearray(mem_pages * 65536)
        for off, payload in data_segs:
            if off + len(payload) > len(self.mem):
                need_pages = (off + len(payload) + 65535) // 65536
                self.mem.extend(b"\x00" * (need_pages * 65536 - len(self.mem)))
            self.mem[off : off + len(payload)] = payload

    def _eval_const_expr(self, buf: bytes, q: int) -> Tuple[int, int]:
        op = buf[q]
        q += 1
        if op == 0x41:
            v, q = _read_sleb(buf, q, 32)
            assert buf[q] == 0x0B
            return v & 0xFFFFFFFF, q + 1
        if op == 0x42:
            v, q = _read_sleb(buf, q, 64)
            assert buf[q] == 0x0B
            return v & 0xFFFFFFFFFFFFFFFF, q + 1
        raise ValueError(f"unsupported const expr op 0x{op:02x}")

    def call_export(self, name: str, args: Sequence[int]) -> int:
        if name not in self.exports:
            raise KeyError(f"Wasm export '{name}' not found (available: {list(self.exports)})")
        kd, fidx = self.exports[name]
        if kd != 0:
            raise ValueError(f"export '{name}' is not a function")
        res = self._call_func(fidx, list(args))
        if not res:
            return 0
        t_idx = self.func_types[fidx - self.num_imports]
        _, rets = self.types[t_idx]
        v = res[0]
        if rets and rets[0] == 0x7F:
            v &= 0xFFFFFFFF
            return v - 0x100000000 if (v & 0x80000000) else v
        return v

    def _block_arity(self, bt: int) -> Tuple[int, int]:
        if bt < 0:
            bt &= 0x7F
        if bt == 0x40:
            return (0, 0)
        if bt in (0x7F, 0x7E, 0x7D, 0x7C, 0x7B):
            return (0, 1)
        params, rets = self.types[bt]
        return (len(params), len(rets))

    def _preparse_blocks(self, code: bytes, start_pc: int) -> Tuple[Dict[int, int], Dict[int, int]]:
        end_map: Dict[int, int] = {}
        else_map: Dict[int, int] = {}
        stk: List[int] = []
        pc = start_pc
        n = len(code)
        while pc < n:
            op = code[pc]
            ins_pc = pc
            pc += 1
            if op in (0x02, 0x03, 0x04):
                _, pc = _read_sleb(code, pc, 33)
                stk.append(ins_pc)
            elif op == 0x05:
                else_map[stk[-1]] = ins_pc
            elif op == 0x0B:
                if stk:
                    open_pc = stk.pop()
                    end_map[open_pc] = ins_pc
                else:
                    break
            elif op in (0x0C, 0x0D, 0x10, 0x20, 0x21, 0x22, 0x23, 0x24):
                _, pc = _read_uleb(code, pc)
            elif op == 0x0E:
                cnt, pc = _read_uleb(code, pc)
                for _ in range(cnt + 1):
                    _, pc = _read_uleb(code, pc)
            elif op == 0x11:
                _, pc = _read_uleb(code, pc)
                _, pc = _read_uleb(code, pc)
            elif op in (0x3F, 0x40):
                pc += 1
            elif op == 0x41:
                _, pc = _read_sleb(code, pc, 32)
            elif op == 0x42:
                _, pc = _read_sleb(code, pc, 64)
            elif op == 0x43:
                pc += 4
            elif op == 0x44:
                pc += 8
            elif 0x28 <= op <= 0x3E:
                _, pc = _read_uleb(code, pc)
                _, pc = _read_uleb(code, pc)
            elif op == 0xFC:
                sub, pc = _read_uleb(code, pc)
                if sub == 10:
                    pc += 2
                elif sub == 11:
                    pc += 1
            elif op == 0xFD:
                sub, pc = _read_uleb(code, pc)
                if sub in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 92, 93):
                    _, pc = _read_uleb(code, pc)
                    _, pc = _read_uleb(code, pc)
                elif 84 <= sub <= 91:
                    _, pc = _read_uleb(code, pc)
                    _, pc = _read_uleb(code, pc)
                    pc += 1
                elif sub == 12:
                    pc += 16
                elif sub == 13:
                    pc += 16
                elif 21 <= sub <= 34:
                    pc += 1
        return end_map, else_map

    def _call_func(self, fidx: int, args: List[int]) -> List[int]:
        if fidx < self.num_imports:
            t_idx = self.import_types[fidx]
            _, rets = self.types[t_idx]
            return [0] * len(rets)

        cidx = fidx - self.num_imports
        t_idx = self.func_types[cidx]
        param_tys, ret_tys = self.types[t_idx]
        body = self.code_bodies[cidx]
        q = 0
        ldecls, q = _read_uleb(body, q)
        locals_list = list(args)
        for p_i, pt in enumerate(param_tys):
            if pt == 0x7F:
                locals_list[p_i] &= 0xFFFFFFFF
            elif pt == 0x7E:
                locals_list[p_i] &= 0xFFFFFFFFFFFFFFFF
        for _ in range(ldecls):
            cnt, q = _read_uleb(body, q)
            _vt = body[q]
            q += 1
            locals_list.extend([0] * cnt)

        end_map, else_map = self._preparse_blocks(body, q)
        stack: List[int] = []
        frames: List[Tuple[str, int, int, int, int]] = []
        pc = q
        n = len(body)

        def do_branch(depth: int) -> int:
            nonlocal frames, stack
            if depth == len(frames):
                return -1
            target_idx = len(frames) - 1 - depth
            kind, start_p, end_p, sh, ar = frames[target_idx]
            if kind == "loop":
                frames = frames[: target_idx + 1]
                vals = stack[-ar:] if ar > 0 else []
                del stack[sh:]
                stack.extend(vals)
                return start_p
            else:
                frames = frames[:target_idx]
                vals = stack[-ar:] if ar > 0 else []
                del stack[sh:]
                stack.extend(vals)
                return end_p + 1

        while pc < n:
            op = body[pc]
            ins_pc = pc
            pc += 1
            if op == 0x00:
                raise RuntimeError(f"Wasm unreachable executed in func {fidx} at pc={ins_pc}")
            elif op == 0x01:
                continue
            elif op in (0x02, 0x03):
                bt, pc = _read_sleb(body, pc, 33)
                _, ar = self._block_arity(bt)
                frames.append(("loop" if op == 0x03 else "block", pc, end_map[ins_pc], len(stack), ar))
            elif op == 0x04:
                bt, pc = _read_sleb(body, pc, 33)
                _, ar = self._block_arity(bt)
                cond = stack.pop() & 0xFFFFFFFF
                end_p = end_map[ins_pc]
                if cond != 0:
                    frames.append(("if", pc, end_p, len(stack), ar))
                else:
                    if ins_pc in else_map:
                        frames.append(("if", pc, end_p, len(stack), ar))
                        pc = else_map[ins_pc] + 1
                    else:
                        pc = end_p + 1
            elif op == 0x05:
                _, _, end_p, _, _ = frames.pop()
                pc = end_p + 1
            elif op == 0x0B:
                if frames:
                    frames.pop()
                else:
                    break
            elif op == 0x0C:
                d, pc = _read_uleb(body, pc)
                npc = do_branch(d)
                if npc < 0:
                    break
                pc = npc
            elif op == 0x0D:
                d, pc = _read_uleb(body, pc)
                c = stack.pop() & 0xFFFFFFFF
                if c != 0:
                    npc = do_branch(d)
                    if npc < 0:
                        break
                    pc = npc
            elif op == 0x0E:
                cnt, pc = _read_uleb(body, pc)
                targets = []
                for _ in range(cnt + 1):
                    t, pc = _read_uleb(body, pc)
                    targets.append(t)
                idx = stack.pop() & 0xFFFFFFFF
                chosen = targets[idx] if idx < cnt else targets[-1]
                npc = do_branch(chosen)
                if npc < 0:
                    break
                pc = npc
            elif op == 0x0F:
                break
            elif op == 0x10:
                callee, pc = _read_uleb(body, pc)
                if callee < self.num_imports:
                    ct_idx = self.import_types[callee]
                else:
                    ct_idx = self.func_types[callee - self.num_imports]
                c_params, _ = self.types[ct_idx]
                np_c = len(c_params)
                c_args = stack[-np_c:] if np_c > 0 else []
                if np_c > 0:
                    del stack[-np_c:]
                stack.extend(self._call_func(callee, c_args))
            elif op == 0x1A:
                stack.pop()
            elif op == 0x1B:
                c = stack.pop() & 0xFFFFFFFF
                v2 = stack.pop()
                v1 = stack.pop()
                stack.append(v1 if c != 0 else v2)
            elif op == 0x20:
                idx, pc = _read_uleb(body, pc)
                stack.append(locals_list[idx])
            elif op == 0x21:
                idx, pc = _read_uleb(body, pc)
                locals_list[idx] = stack.pop()
            elif op == 0x22:
                idx, pc = _read_uleb(body, pc)
                locals_list[idx] = stack[-1]
            elif op == 0x23:
                idx, pc = _read_uleb(body, pc)
                stack.append(self.globals[idx])
            elif op == 0x24:
                idx, pc = _read_uleb(body, pc)
                self.globals[idx] = stack.pop()
            elif 0x28 <= op <= 0x35:
                _align, pc = _read_uleb(body, pc)
                off, pc = _read_uleb(body, pc)
                addr = (stack.pop() & 0xFFFFFFFF) + off
                if op in (0x28, 0x2A):
                    stack.append(struct.unpack_from("<I", self.mem, addr)[0])
                elif op in (0x29, 0x2B):
                    stack.append(struct.unpack_from("<Q", self.mem, addr)[0])
                elif op == 0x2C:
                    stack.append(_sxt(self.mem[addr], 8) & 0xFFFFFFFF)
                elif op == 0x2D:
                    stack.append(self.mem[addr])
                elif op == 0x2E:
                    stack.append(_sxt(struct.unpack_from("<H", self.mem, addr)[0], 16) & 0xFFFFFFFF)
                elif op == 0x2F:
                    stack.append(struct.unpack_from("<H", self.mem, addr)[0])
                elif op == 0x30:
                    stack.append(_sxt(self.mem[addr], 8) & 0xFFFFFFFFFFFFFFFF)
                elif op == 0x31:
                    stack.append(self.mem[addr])
                elif op == 0x32:
                    stack.append(_sxt(struct.unpack_from("<H", self.mem, addr)[0], 16) & 0xFFFFFFFFFFFFFFFF)
                elif op == 0x33:
                    stack.append(struct.unpack_from("<H", self.mem, addr)[0])
                elif op == 0x34:
                    stack.append(struct.unpack_from("<i", self.mem, addr)[0] & 0xFFFFFFFFFFFFFFFF)
                elif op == 0x35:
                    stack.append(struct.unpack_from("<I", self.mem, addr)[0])
            elif 0x36 <= op <= 0x3E:
                _align, pc = _read_uleb(body, pc)
                off, pc = _read_uleb(body, pc)
                val = stack.pop()
                addr = (stack.pop() & 0xFFFFFFFF) + off
                if op in (0x36, 0x38, 0x3E):
                    struct.pack_into("<I", self.mem, addr, val & 0xFFFFFFFF)
                elif op in (0x37, 0x39):
                    struct.pack_into("<Q", self.mem, addr, val & 0xFFFFFFFFFFFFFFFF)
                elif op in (0x3A, 0x3C):
                    self.mem[addr] = val & 0xFF
                elif op in (0x3B, 0x3D):
                    struct.pack_into("<H", self.mem, addr, val & 0xFFFF)
            elif op == 0x3F:
                pc += 1
                stack.append(len(self.mem) // 65536)
            elif op == 0x40:
                pc += 1
                delta = stack.pop() & 0xFFFFFFFF
                old_pages = len(self.mem) // 65536
                self.mem.extend(b"\x00" * (delta * 65536))
                stack.append(old_pages)
            elif op == 0x41:
                v, pc = _read_sleb(body, pc, 32)
                stack.append(v & 0xFFFFFFFF)
            elif op == 0x42:
                v, pc = _read_sleb(body, pc, 64)
                stack.append(v & 0xFFFFFFFFFFFFFFFF)
            elif op == 0x43:
                stack.append(struct.unpack_from("<I", body, pc)[0])
                pc += 4
            elif op == 0x44:
                stack.append(struct.unpack_from("<Q", body, pc)[0])
                pc += 8
            elif 0x45 <= op <= 0xA6 or 0xA7 <= op <= 0xBF:
                self._exec_core_alu(op, stack)
            elif op == 0xFC:
                sub, pc = _read_uleb(body, pc)
                if sub == 10:
                    pc += 2
                    n_b = stack.pop() & 0xFFFFFFFF
                    src_a = stack.pop() & 0xFFFFFFFF
                    dst_a = stack.pop() & 0xFFFFFFFF
                    self.mem[dst_a : dst_a + n_b] = bytes(self.mem[src_a : src_a + n_b])
                elif sub == 11:
                    pc += 1
                    n_b = stack.pop() & 0xFFFFFFFF
                    val_b = stack.pop() & 0xFF
                    dst_a = stack.pop() & 0xFFFFFFFF
                    self.mem[dst_a : dst_a + n_b] = bytes([val_b]) * n_b
                elif sub == 2:
                    dval = struct.unpack("<d", struct.pack("<Q", stack.pop() & 0xFFFFFFFFFFFFFFFF))[0]
                    if dval != dval:
                        stack.append(0)
                    elif dval >= float((1 << 63) - 1):
                        stack.append((1 << 63) - 1)
                    elif dval <= -float(1 << 63):
                        stack.append(1 << 63)
                    else:
                        stack.append(int(dval) & 0xFFFFFFFFFFFFFFFF)
                else:
                    raise RuntimeError(f"unhandled Wasm 0xFC subop {sub}")
            elif op == 0xFD:
                pc = self._exec_simd128(body, pc, stack)
            else:
                raise RuntimeError(f"unhandled Wasm opcode 0x{op:02x} at pc={ins_pc}")

        nret = len(ret_tys)
        return stack[-nret:] if nret > 0 else []

    def _exec_core_alu(self, op: int, stack: List[int]) -> None:
        if op == 0x45:
            stack.append(1 if (stack.pop() & 0xFFFFFFFF) == 0 else 0)
        elif 0x46 <= op <= 0x4F:
            b = stack.pop() & 0xFFFFFFFF
            a = stack.pop() & 0xFFFFFFFF
            sa, sb = _sxt(a, 32), _sxt(b, 32)
            res = {
                0x46: a == b, 0x47: a != b, 0x48: sa < sb, 0x49: a < b,
                0x4A: sa > sb, 0x4B: a > b, 0x4C: sa <= sb, 0x4D: a <= b,
                0x4E: sa >= sb, 0x4F: a >= b,
            }[op]
            stack.append(1 if res else 0)
        elif op == 0x50:
            stack.append(1 if (stack.pop() & 0xFFFFFFFFFFFFFFFF) == 0 else 0)
        elif 0x51 <= op <= 0x5A:
            b = stack.pop() & 0xFFFFFFFFFFFFFFFF
            a = stack.pop() & 0xFFFFFFFFFFFFFFFF
            sa, sb = _sxt(a, 64), _sxt(b, 64)
            res = {
                0x51: a == b, 0x52: a != b, 0x53: sa < sb, 0x54: a < b,
                0x55: sa > sb, 0x56: a > b, 0x57: sa <= sb, 0x58: a <= b,
                0x59: sa >= sb, 0x5A: a >= b,
            }[op]
            stack.append(1 if res else 0)
        elif 0x6A <= op <= 0x78:
            b = stack.pop() & 0xFFFFFFFF
            a = stack.pop() & 0xFFFFFFFF
            if op == 0x6A:
                r = a + b
            elif op == 0x6B:
                r = a - b
            elif op == 0x6C:
                r = a * b
            elif op == 0x6D:
                sa, sb = _sxt(a, 32), _sxt(b, 32)
                q = abs(sa) // abs(sb)
                r = -q if (sa < 0) ^ (sb < 0) else q
            elif op == 0x6E:
                r = a // b
            elif op == 0x6F:
                sa, sb = _sxt(a, 32), _sxt(b, 32)
                rem = abs(sa) % abs(sb)
                r = -rem if sa < 0 else rem
            elif op == 0x70:
                r = a % b
            elif op == 0x71:
                r = a & b
            elif op == 0x72:
                r = a | b
            elif op == 0x73:
                r = a ^ b
            elif op == 0x74:
                r = a << (b & 31)
            elif op == 0x75:
                r = _sxt(a, 32) >> (b & 31)
            elif op == 0x76:
                r = a >> (b & 31)
            elif op == 0x77:
                sh = b & 31
                r = ((a << sh) | (a >> ((32 - sh) & 31)))
            else:
                sh = b & 31
                r = ((a >> sh) | (a << ((32 - sh) & 31)))
            stack.append(r & 0xFFFFFFFF)
        elif 0x7C <= op <= 0x8A:
            b = stack.pop() & 0xFFFFFFFFFFFFFFFF
            a = stack.pop() & 0xFFFFFFFFFFFFFFFF
            if op == 0x7C:
                r = a + b
            elif op == 0x7D:
                r = a - b
            elif op == 0x7E:
                r = a * b
            elif op == 0x7F:
                sa, sb = _sxt(a, 64), _sxt(b, 64)
                q = abs(sa) // abs(sb)
                r = -q if (sa < 0) ^ (sb < 0) else q
            elif op == 0x80:
                r = a // b
            elif op == 0x81:
                sa, sb = _sxt(a, 64), _sxt(b, 64)
                rem = abs(sa) % abs(sb)
                r = -rem if sa < 0 else rem
            elif op == 0x82:
                r = a % b
            elif op == 0x83:
                r = a & b
            elif op == 0x84:
                r = a | b
            elif op == 0x85:
                r = a ^ b
            elif op == 0x86:
                r = a << (b & 63)
            elif op == 0x87:
                r = _sxt(a, 64) >> (b & 63)
            elif op == 0x88:
                r = a >> (b & 63)
            elif op == 0x89:
                sh = b & 63
                r = ((a << sh) | (a >> ((64 - sh) & 63)))
            else:
                sh = b & 63
                r = ((a >> sh) | (a << ((64 - sh) & 63)))
            stack.append(r & 0xFFFFFFFFFFFFFFFF)
        elif op == 0xA7:
            stack.append(stack.pop() & 0xFFFFFFFF)
        elif op == 0xAC:
            stack.append(_sxt(stack.pop() & 0xFFFFFFFF, 32) & 0xFFFFFFFFFFFFFFFF)
        elif op == 0xAD:
            stack.append(stack.pop() & 0xFFFFFFFF)
        elif op in (0xA0, 0xA1, 0xA2, 0xA3):
            fb = struct.unpack("<d", struct.pack("<Q", stack.pop() & 0xFFFFFFFFFFFFFFFF))[0]
            fa = struct.unpack("<d", struct.pack("<Q", stack.pop() & 0xFFFFFFFFFFFFFFFF))[0]
            fr = {0xA0: fa + fb, 0xA1: fa - fb, 0xA2: fa * fb, 0xA3: fa / fb}[op]
            stack.append(struct.unpack("<Q", struct.pack("<d", fr))[0])
        elif op in (0x92, 0x93, 0x94, 0x95):
            fb = struct.unpack("<f", struct.pack("<I", stack.pop() & 0xFFFFFFFF))[0]
            fa = struct.unpack("<f", struct.pack("<I", stack.pop() & 0xFFFFFFFF))[0]
            fr = {0x92: fa + fb, 0x93: fa - fb, 0x94: fa * fb, 0x95: fa / fb}[op]
            stack.append(struct.unpack("<I", struct.pack("<f", fr))[0])
        elif op == 0xBC:
            stack.append(stack.pop() & 0xFFFFFFFF)
        elif op == 0xBD:
            stack.append(stack.pop() & 0xFFFFFFFFFFFFFFFF)
        elif op == 0xBE:
            stack.append(stack.pop() & 0xFFFFFFFF)
        elif op == 0xBF:
            stack.append(stack.pop() & 0xFFFFFFFFFFFFFFFF)
        else:
            raise RuntimeError(f"unhandled core ALU op 0x{op:02x}")

    def _exec_simd128(self, body: bytes, pc: int, stack: List[int]) -> int:
        sub, pc = _read_uleb(body, pc)
        m128 = (1 << 128) - 1
        if sub == 0x00:
            _, pc = _read_uleb(body, pc)
            off, pc = _read_uleb(body, pc)
            addr = (stack.pop() & 0xFFFFFFFF) + off
            stack.append(int.from_bytes(self.mem[addr : addr + 16], "little"))
        elif sub == 0x03:
            _, pc = _read_uleb(body, pc)
            off, pc = _read_uleb(body, pc)
            addr = (stack.pop() & 0xFFFFFFFF) + off
            l0, l1 = struct.unpack_from("<ii", self.mem, addr)
            stack.append(_v128_pack([l0, l1], 64))
        elif sub == 0x04:
            _, pc = _read_uleb(body, pc)
            off, pc = _read_uleb(body, pc)
            addr = (stack.pop() & 0xFFFFFFFF) + off
            l0, l1 = struct.unpack_from("<II", self.mem, addr)
            stack.append(_v128_pack([l0, l1], 64))
        elif sub == 0x5C:
            _, pc = _read_uleb(body, pc)
            off, pc = _read_uleb(body, pc)
            addr = (stack.pop() & 0xFFFFFFFF) + off
            stack.append(struct.unpack_from("<I", self.mem, addr)[0])
        elif sub == 0x5D:
            _, pc = _read_uleb(body, pc)
            off, pc = _read_uleb(body, pc)
            addr = (stack.pop() & 0xFFFFFFFF) + off
            stack.append(struct.unpack_from("<Q", self.mem, addr)[0])
        elif sub == 0x0B:
            _, pc = _read_uleb(body, pc)
            off, pc = _read_uleb(body, pc)
            val = stack.pop() & m128
            addr = (stack.pop() & 0xFFFFFFFF) + off
            self.mem[addr : addr + 16] = val.to_bytes(16, "little")
        elif sub in (0x5A, 0x5B):
            _, pc = _read_uleb(body, pc)
            off, pc = _read_uleb(body, pc)
            lane = body[pc]
            pc += 1
            val = stack.pop() & m128
            addr = (stack.pop() & 0xFFFFFFFF) + off
            if sub == 0x5A:
                lv = _v128_lanes(val, 32)[lane]
                struct.pack_into("<I", self.mem, addr, lv)
            else:
                lv = _v128_lanes(val, 64)[lane]
                struct.pack_into("<Q", self.mem, addr, lv)
        elif sub == 0x0C:
            stack.append(int.from_bytes(body[pc : pc + 16], "little"))
            pc += 16
        elif sub == 0x0D:
            lanes_imm = body[pc : pc + 16]
            pc += 16
            vb = (stack.pop() & m128).to_bytes(16, "little")
            va = (stack.pop() & m128).to_bytes(16, "little")
            ab = va + vb
            out = bytes(ab[idx & 31] for idx in lanes_imm)
            stack.append(int.from_bytes(out, "little"))
        elif sub == 0x0F:
            v = stack.pop() & 0xFF
            stack.append(_v128_pack([v] * 16, 8))
        elif sub == 0x11:
            v = stack.pop() & 0xFFFFFFFF
            stack.append(_v128_pack([v] * 4, 32))
        elif sub == 0x12:
            v = stack.pop() & 0xFFFFFFFFFFFFFFFF
            stack.append(_v128_pack([v] * 2, 64))
        elif sub == 0x18:
            ln = body[pc]; pc += 1
            stack.append(_v128_lanes(stack.pop(), 8)[ln])
        elif sub == 0x1B:
            ln = body[pc]; pc += 1
            stack.append(_v128_lanes(stack.pop(), 32)[ln])
        elif sub == 0x1C:
            ln = body[pc]; pc += 1
            val = stack.pop() & 0xFFFFFFFF
            lanes = _v128_lanes(stack.pop(), 32)
            lanes[ln] = val
            stack.append(_v128_pack(lanes, 32))
        elif sub == 0x1D:
            ln = body[pc]; pc += 1
            stack.append(_v128_lanes(stack.pop(), 64)[ln])
        elif sub == 0x1E:
            ln = body[pc]; pc += 1
            val = stack.pop() & 0xFFFFFFFFFFFFFFFF
            lanes = _v128_lanes(stack.pop(), 64)
            lanes[ln] = val
            stack.append(_v128_pack(lanes, 64))
        elif sub in (0x4E, 0x4F, 0x50, 0x51):
            b = stack.pop() & m128
            a = stack.pop() & m128
            r = {0x4E: a & b, 0x4F: a & (~b & m128), 0x50: a | b, 0x51: a ^ b}[sub]
            stack.append(r)
        elif sub in (0xAE, 0xB1, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9):
            b = stack.pop()
            a = stack.pop()
            if sub in (0xB6, 0xB8):
                la, lb = _v128_lanes(a, 32, signed=True), _v128_lanes(b, 32, signed=True)
                fn = min if sub == 0xB6 else max
                stack.append(_v128_pack([fn(x, y) for x, y in zip(la, lb)], 32))
            else:
                la, lb = _v128_lanes(a, 32), _v128_lanes(b, 32)
                if sub == 0xAE:
                    out_l = [x + y for x, y in zip(la, lb)]
                elif sub == 0xB1:
                    out_l = [x - y for x, y in zip(la, lb)]
                elif sub == 0xB5:
                    out_l = [x * y for x, y in zip(la, lb)]
                elif sub == 0xB7:
                    out_l = [min(x, y) for x, y in zip(la, lb)]
                else:
                    out_l = [max(x, y) for x, y in zip(la, lb)]
                stack.append(_v128_pack(out_l, 32))
        elif sub in (0xAB, 0xAC, 0xAD):
            sh = stack.pop() & 31
            v = stack.pop()
            if sub == 0xAB:
                stack.append(_v128_pack([x << sh for x in _v128_lanes(v, 32)], 32))
            elif sub == 0xAC:
                stack.append(_v128_pack([x >> sh for x in _v128_lanes(v, 32, signed=True)], 32))
            else:
                stack.append(_v128_pack([x >> sh for x in _v128_lanes(v, 32)], 32))
        elif sub in (0xCE, 0xD1, 0xD5):
            lb = _v128_lanes(stack.pop(), 64)
            la = _v128_lanes(stack.pop(), 64)
            if sub == 0xCE:
                out_l = [x + y for x, y in zip(la, lb)]
            elif sub == 0xD1:
                out_l = [x - y for x, y in zip(la, lb)]
            else:
                out_l = [x * y for x, y in zip(la, lb)]
            stack.append(_v128_pack(out_l, 64))
        elif sub in (0xCB, 0xCC, 0xCD):
            sh = stack.pop() & 63
            v = stack.pop()
            if sub == 0xCB:
                stack.append(_v128_pack([x << sh for x in _v128_lanes(v, 64)], 64))
            elif sub == 0xCC:
                stack.append(_v128_pack([x >> sh for x in _v128_lanes(v, 64, signed=True)], 64))
            else:
                stack.append(_v128_pack([x >> sh for x in _v128_lanes(v, 64)], 64))
        elif sub in (0xDC, 0xDD, 0xDE, 0xDF):
            signed = sub in (0xDC, 0xDD)
            base = 0 if sub in (0xDC, 0xDE) else 2
            lb = _v128_lanes(stack.pop(), 32, signed=signed)
            la = _v128_lanes(stack.pop(), 32, signed=signed)
            stack.append(_v128_pack([la[base] * lb[base], la[base + 1] * lb[base + 1]], 64))
        elif sub in (0x6E, 0x71):
            lb = _v128_lanes(stack.pop(), 8)
            la = _v128_lanes(stack.pop(), 8)
            out_l = [(x + y) if sub == 0x6E else (x - y) for x, y in zip(la, lb)]
            stack.append(_v128_pack(out_l, 8))
        elif sub in (0x87, 0x88, 0xA7, 0xA8):
            v = stack.pop()
            if sub == 0x87:
                stack.append(_v128_pack(_v128_lanes(v, 8, signed=True)[:8], 16))
            elif sub == 0x88:
                stack.append(_v128_pack(_v128_lanes(v, 8)[:8], 16))
            elif sub == 0xA7:
                stack.append(_v128_pack(_v128_lanes(v, 16, signed=True)[:4], 32))
            else:
                stack.append(_v128_pack(_v128_lanes(v, 16)[:4], 32))
        else:
            raise RuntimeError(f"unhandled Wasm SIMD128 0xFD subop 0x{sub:02x}")
        return pc


# ============================================================================
# 6. Emulation Harness Helpers for Pipelined AES-CTR, GHASH & ChaCha20
# ============================================================================

def _seed_arm64_callee_saved(emu: Arm64CryptoEmulator) -> List[bytes]:
    saved = [bytes([(r * 17 + j) & 0xFF for j in range(16)]) for r in range(8, 16)]
    for idx, val in enumerate(saved):
        emu.v[8 + idx] = val
    return saved


def _check_arm64_callee_saved(emu: Arm64CryptoEmulator, saved: Sequence[bytes]) -> None:
    if emu.sp != emu.INIT_SP:
        raise AssertionError(f"ARM64 SP corrupted: got 0x{emu.sp:x}, expected 0x{emu.INIT_SP:x}")
    for idx, want in enumerate(saved):
        if emu.v[8 + idx][:8] != want[:8]:
            raise AssertionError(f"ARM64 callee-saved d{8 + idx} clobbered")


def _seed_x64_callee_saved(emu: X64CryptoEmulator) -> List[bytes]:
    saved = [bytes([(r * 23 + j) & 0xFF for j in range(16)]) for r in range(8, 16)]
    for idx, val in enumerate(saved):
        emu.xmm[8 + idx] = val
    return saved


def _check_x64_callee_saved(emu: X64CryptoEmulator, saved: Sequence[bytes]) -> None:
    if emu.rr(4) != emu.INIT_RSP:
        raise AssertionError(f"x86-64 RSP corrupted: got 0x{emu.rr(4):x}, expected 0x{emu.INIT_RSP:x}")
    for idx, want in enumerate(saved):
        if emu.xmm[8 + idx] != want:
            raise AssertionError(f"x86-64 callee-saved xmm{8 + idx} clobbered")


def emulate_arm64_aes_ctr_xor(
    code: bytes, src: bytes, round_keys: Sequence[bytes], iv_ctr16: bytes
) -> bytes:
    emu = Arm64CryptoEmulator()
    saved = _seed_arm64_callee_saved(emu)
    nr = len(round_keys) - 1
    struct.pack_into("<QQQ", emu.mem, 0x200, 0x1000, nr, 0x1800)
    emu.write_bytes(0x1000, b"".join(round_keys))
    emu.write_bytes(0x1800, iv_ctr16)
    emu.write_bytes(0x2000, src)
    emu.wx(0, 0x200)
    emu.wx(1, 0x4000)
    emu.wx(2, 0x2000)
    emu.wx(3, len(src))
    rc = emu.run(code)
    if rc != 0:
        raise AssertionError(f"ARM64 aes_hw_ctr_xor returned {rc}")
    _check_arm64_callee_saved(emu, saved)
    return emu.read_bytes(0x4000, len(src))


def emulate_x64_aes_ctr_xor(
    code: bytes, src: bytes, round_keys: Sequence[bytes], iv_ctr16: bytes
) -> bytes:
    emu = X64CryptoEmulator()
    saved = _seed_x64_callee_saved(emu)
    nr = len(round_keys) - 1
    struct.pack_into("<QQQ", emu.mem, 0x200, 0x1000, nr, 0x1800)
    rk_blob = b"".join(round_keys)
    emu.mem[0x1000 : 0x1000 + len(rk_blob)] = rk_blob
    emu.mem[0x1800 : 0x1810] = iv_ctr16
    emu.mem[0x2000 : 0x2000 + len(src)] = src
    emu.wr(7, 0x200)
    emu.wr(6, 0x4000)
    emu.wr(2, 0x2000)
    emu.wr(1, len(src))
    rc = emu.run(code)
    if rc != 0:
        raise AssertionError(f"x86-64 aes_hw_ctr_xor returned {rc}")
    _check_x64_callee_saved(emu, saved)
    return bytes(emu.mem[0x4000 : 0x4000 + len(src)])


def emulate_arm64_ghash(code: bytes, state16: bytes, h16: bytes, data: bytes) -> bytes:
    if len(data) % 16 != 0:
        raise ValueError("data length must be a multiple of 16")
    emu = Arm64CryptoEmulator()
    saved = _seed_arm64_callee_saved(emu)
    emu.write_bytes(0x1000, state16)
    emu.write_bytes(0x1400, h16)
    emu.write_bytes(0x2000, data)
    emu.wx(0, 0x1000)
    emu.wx(1, 0x1400)
    emu.wx(2, 0x2000)
    emu.wx(3, len(data) // 16)
    rc = emu.run(code)
    if rc != 0:
        raise AssertionError(f"ARM64 aes_hw_ghash returned {rc}")
    _check_arm64_callee_saved(emu, saved)
    return emu.read_bytes(0x1000, 16)


def emulate_x64_ghash(code: bytes, state16: bytes, h16: bytes, data: bytes) -> bytes:
    if len(data) % 16 != 0:
        raise ValueError("data length must be a multiple of 16")
    emu = X64CryptoEmulator()
    saved = _seed_x64_callee_saved(emu)
    emu.mem[0x1000 : 0x1010] = state16
    emu.mem[0x1400 : 0x1410] = h16
    emu.mem[0x2000 : 0x2000 + len(data)] = data
    emu.wr(7, 0x1000)
    emu.wr(6, 0x1400)
    emu.wr(2, 0x2000)
    emu.wr(1, len(data) // 16)
    rc = emu.run(code)
    if rc != 0:
        raise AssertionError(f"x86-64 aes_hw_ghash returned {rc}")
    _check_x64_callee_saved(emu, saved)
    return bytes(emu.mem[0x1000 : 0x1010])


def emulate_arm64_chacha20_block_key(
    code: bytes, key32: bytes, counter: int, nonce12: bytes
) -> bytes:
    emu = Arm64CryptoEmulator()
    saved = _seed_arm64_callee_saved(emu)
    struct.pack_into("<QQ", emu.mem, 0x100, 0x1000, 32)
    struct.pack_into("<QQ", emu.mem, 0x120, 0x1400, 32)
    struct.pack_into("<QQ", emu.mem, 0x140, 0x1800, 12)
    emu.write_bytes(0x1400, key32)
    emu.write_bytes(0x1800, nonce12)
    emu.wx(0, 0x100)
    emu.wx(1, 0x120)
    emu.wx(2, counter & 0xFFFFFFFF)
    emu.wx(3, 0x140)
    rc = emu.run(code)
    if rc != 1:
        raise AssertionError(f"ARM64 chacha20_hw_block_key returned {rc}")
    _check_arm64_callee_saved(emu, saved)
    return emu.read_bytes(0x1000, 32)


def emulate_x64_chacha20_block_key(
    code: bytes, key32: bytes, counter: int, nonce12: bytes
) -> bytes:
    emu = X64CryptoEmulator()
    saved = _seed_x64_callee_saved(emu)
    struct.pack_into("<QQ", emu.mem, 0x100, 0x1000, 32)
    struct.pack_into("<QQ", emu.mem, 0x120, 0x1400, 32)
    struct.pack_into("<QQ", emu.mem, 0x140, 0x1800, 12)
    emu.mem[0x1400 : 0x1420] = key32
    emu.mem[0x1800 : 0x180C] = nonce12
    emu.wr(7, 0x100)  # rdi = &dst
    emu.wr(6, 0x120)  # rsi = &key
    emu.wr(2, counter & 0xFFFFFFFF)  # rdx = ctr
    emu.wr(1, 0x140)  # rcx = &nonce
    rc = emu.run(code)
    if rc != 1:
        raise AssertionError(f"x86-64 chacha20_hw_block_key returned {rc}")
    _check_x64_callee_saved(emu, saved)
    return bytes(emu.mem[0x1000 : 0x1020])


def emulate_arm64_chacha20_xor(
    code: bytes, src: bytes, key32: bytes, counter: int, nonce12: bytes
) -> bytes:
    emu = Arm64CryptoEmulator()
    saved = _seed_arm64_callee_saved(emu)
    struct.pack_into("<QQ", emu.mem, 0x100, 0x4000, len(src))
    struct.pack_into("<QQ", emu.mem, 0x120, 0x2000, len(src))
    struct.pack_into("<QQ", emu.mem, 0x140, 0x1400, 32)
    struct.pack_into("<QQ", emu.mem, 0x160, 0x1800, 12)
    emu.write_bytes(0x1400, key32)
    emu.write_bytes(0x1800, nonce12)
    emu.write_bytes(0x2000, src)
    emu.wx(0, 0x100)
    emu.wx(1, 0x120)
    emu.wx(2, len(src))
    emu.wx(3, 0x140)
    emu.wx(4, counter & 0xFFFFFFFF)
    emu.wx(5, 0x160)
    rc = emu.run(code)
    if rc != 1:
        raise AssertionError(f"ARM64 chacha20_hw_xor returned {rc}")
    _check_arm64_callee_saved(emu, saved)
    return emu.read_bytes(0x4000, len(src))


def emulate_x64_chacha20_xor(
    code: bytes, src: bytes, key32: bytes, counter: int, nonce12: bytes
) -> bytes:
    emu = X64CryptoEmulator()
    saved = _seed_x64_callee_saved(emu)
    struct.pack_into("<QQ", emu.mem, 0x100, 0x4000, len(src))
    struct.pack_into("<QQ", emu.mem, 0x120, 0x2000, len(src))
    struct.pack_into("<QQ", emu.mem, 0x140, 0x1400, 32)
    struct.pack_into("<QQ", emu.mem, 0x160, 0x1800, 12)
    emu.mem[0x1400 : 0x1420] = key32
    emu.mem[0x1800 : 0x180C] = nonce12
    emu.mem[0x2000 : 0x2000 + len(src)] = src
    emu.wr(7, 0x100)  # rdi = &dst
    emu.wr(6, 0x120)  # rsi = &src
    emu.wr(2, len(src))  # rdx = src_len
    emu.wr(1, 0x140)  # rcx = &key
    emu.wr(8, counter & 0xFFFFFFFF)  # r8 = ctr
    emu.wr(9, 0x160)  # r9 = &nonce
    rc = emu.run(code)
    if rc != 1:
        raise AssertionError(f"x86-64 chacha20_hw_xor returned {rc}")
    _check_x64_callee_saved(emu, saved)
    return bytes(emu.mem[0x4000 : 0x4000 + len(src)])
