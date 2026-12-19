#!/usr/bin/env python3
"""Offline Python + Z3 (QF_BV / QF_ABV) formal equivalence & single-pass translation verifier for Xu MIR.

Supports:
  1. Whole-pipeline scalar equivalence (`--no-opt` vs `default` / `--fast`) under `QF_BV`.
  2. Single-pass A/B translation validation (`--pass {narrow,sret,slp,licm}`) comparing MIR
     with only the target pass disabled vs enabled.
  3. Byte-addressed memory + narrow load/store (`1,-1,2,-2,4,-4,8`) + `.sret` out-pointer
     + `v128` 128-bit SIMD (`kind50..54`: `MI_VLOAD128`, `MI_VSTORE128`, `MI_VBIN128`
     including `BIN_V32_SHUFFLE`, `MI_VPACK128`, `MI_VEXTRACT`) equivalence under `QF_ABV`.
  4. Bounded-latency dead-trap reachability auditing (`--find-dead-traps`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple


DEFAULT_Z3_PATH = "/opt/homebrew/bin/z3"
INT64_MIN_S = -(1 << 63)
BV64_ZERO = "#x0000000000000000"
BV64_ONE = "#x0000000000000001"
BV64_MAX_SLICE_LEN = "#x1000000000000000"
BV64_INT_MIN = "#x8000000000000000"
BV64_NEG_ONE = "#xffffffffffffffff"
BV64_MASK_63 = "#x000000000000003f"
BV32_MASK_31 = "#x0000001f"
BV128_ZERO = "#x00000000000000000000000000000000"
TRAP_CALLEES = {
    "_xu_runtime_core_rt_panic",
    "_xu_runtime_core_index_panic",
    "_xu_runtime_core_assert_fail",
}
PASS_DISABLE_ENV = {
    "narrow": {"XU_NO_NARROW_SLICE": "1"},
    "sret": {"XU_NO_SRET_CONST": "1"},
    "slp": {"XU_NO_SLP": "1"},
    "licm": {"XU_NO_LICM": "1"},
    "gvn": {"XU_NO_GVN": "1"},
}


@dataclass
class MirInstr:
    op: str
    dst: Optional[int] = None
    args: Tuple[str, ...] = ()
    local: Optional[Tuple[int, int]] = None  # (local_id, word_offset)
    val: Optional[str] = None
    madd_raw: Optional[Tuple[int, int, int, int]] = None
    raw_kind: Optional[Tuple[int, int, int, int, int]] = None
    imm_comment: Optional[str] = None
    is_bounds: bool = False


@dataclass
class MirBlock:
    bid: int
    instrs: List[MirInstr] = field(default_factory=list)
    term_op: str = "open"
    term_args: Tuple[str, ...] = ()


@dataclass
class MirFunc:
    label: str
    nparams: int
    nlocals: int
    ntemps: int
    blocks: Dict[int, MirBlock] = field(default_factory=dict)


FN_HDR_RE = re.compile(
    r"^fn\s+(\S+)\s+params=(\d+)(?:\s+scalar)?(?:\s+err_w=\d+)?\s+locals=(\d+)\s+temps=(\d+)\s*$"
)
BB_RE = re.compile(r"^\s*bb(\d+):\s*$")
LOAD_RE = re.compile(r"^t(\d+)\s*=\s*load\s+l(\d+)(?:\([^)]*\))?\+(\d+)\s*$")
STORE_RE = re.compile(r"^store\s+l(\d+)(?:\([^)]*\))?\+(\d+),\s*(\S+)\s*$")
LOAD_PTR_RE = re.compile(r"^t(\d+)\s*=\s*load(-?\d+)\s+\[([^+\]]+)([+-]\d+)?\](?:\s+@\d+)?\s*$")
STORE_PTR_RE = re.compile(r"^store(-?\d+)\s+\[([^+\]]+)([+-]\d+)?\],\s*(\S+)(?:\s+@\d+)?\s*$")
ADDR_RE = re.compile(r"^t(\d+)\s*=\s*addr\s+l(\d+)(?:\([^)]*\))?(?:\+(\d+))?\s*$")
FNADDR_RE = re.compile(r"^t(\d+)\s*=\s*fnaddr\s+(\S+)\s*$")
STR_RE = re.compile(r"^t(\d+)\s*=\s*str\s+(\d+)\s+bytes\s*$")
SELECT_RE = re.compile(r"^t(\d+)\s*=\s*select\s+(\S+),\s*(\S+),\s*(\S+)\s*$")
BIN_RE = re.compile(r"^t(\d+)\s*=\s*([a-z0-9_]+)\s+(\S+),\s*(\S+)(\s*;.*)?\s*$")
UN_RE = re.compile(r"^t(\d+)\s*=\s*un(\d+)\s+(\S+)\s*$")
COPY_RE = re.compile(r"^t(\d+)\s*=\s*(\S+)\s*$")
KIND_RE = re.compile(
    r"^kind(\d+)\s+a=(-?\d+)\s+b=(-?\d+)\s+c=(-?\d+)\s+d=(-?\d+)(?:\s*;\s*(.*))?\s*$"
)
CALL_RE = re.compile(r"^t(\d+)(?:,\s*t(\d+))?\s*=\s*call\s+(\S+)\(([^)]*)\)\s*$")
VOID_CALL_RE = re.compile(r"^call\s+(\S+)\(([^)]*)\)\s*$")
BR_RE = re.compile(r"^br\s+(\S+),\s*bb(\d+),\s*bb(\d+)\s*$")
JUMP_RE = re.compile(r"^jump\s+bb(\d+)\s*$")
RET_RE = re.compile(r"^ret\s+(\S+)(?:,\s*(\S+))?\s*$")


def find_z3() -> str:
    if os.path.isfile(DEFAULT_Z3_PATH) and os.access(DEFAULT_Z3_PATH, os.X_OK):
        return DEFAULT_Z3_PATH
    found = shutil.which("z3")
    if found:
        return found
    raise FileNotFoundError("z3 binary not found at /opt/homebrew/bin/z3 or on PATH")


def bv64_const(val: int) -> str:
    u = val & 0xFFFFFFFFFFFFFFFF
    return f"#x{u:016x}"


def bv128_const(val: int) -> str:
    u = val & ((1 << 128) - 1)
    return f"#x{u:032x}"


def parse_mir_functions(text: str) -> Dict[str, MirFunc]:
    funcs: Dict[str, MirFunc] = {}
    cur_fn: Optional[MirFunc] = None
    cur_bb: Optional[MirBlock] = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("Build complete:"):
            if line.startswith("Build complete:"):
                cur_fn = None
                cur_bb = None
            continue
        m_fn = FN_HDR_RE.match(line)
        if m_fn:
            cur_fn = MirFunc(
                label=m_fn.group(1),
                nparams=int(m_fn.group(2)),
                nlocals=int(m_fn.group(3)),
                ntemps=int(m_fn.group(4)),
            )
            funcs[cur_fn.label] = cur_fn
            cur_bb = None
            continue
        if cur_fn is None:
            continue
        m_bb = BB_RE.match(raw_line)
        if m_bb:
            bid = int(m_bb.group(1))
            cur_bb = MirBlock(bid=bid)
            cur_fn.blocks[bid] = cur_bb
            continue
        if cur_bb is None:
            continue

        if line == "nop":
            cur_bb.instrs.append(MirInstr(op="nop"))
        elif m := LOAD_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="load",
                    dst=int(m.group(1)),
                    local=(int(m.group(2)), int(m.group(3))),
                )
            )
        elif m := STORE_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="store",
                    local=(int(m.group(1)), int(m.group(2))),
                    val=m.group(3),
                )
            )
        elif m := LOAD_PTR_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="load_ptr",
                    dst=int(m.group(1)),
                    args=(m.group(3).strip(), m.group(4) or "0", m.group(2)),
                )
            )
        elif m := STORE_PTR_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="store_ptr",
                    args=(m.group(2).strip(), m.group(3) or "0", m.group(1), m.group(4)),
                )
            )
        elif m := ADDR_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="addr",
                    dst=int(m.group(1)),
                    local=(int(m.group(2)), int(m.group(3) or "0")),
                )
            )
        elif m := FNADDR_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="fn_addr",
                    dst=int(m.group(1)),
                    val=m.group(2),
                )
            )
        elif m := STR_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="str_const",
                    dst=int(m.group(1)),
                    val=m.group(2),
                )
            )
        elif m := CALL_RE.match(line):
            callee = m.group(3)
            if callee in TRAP_CALLEES:
                cur_bb.instrs.append(
                    MirInstr(op="trap", dst=int(m.group(1)), val=m.group(4))
                )
            else:
                raw_args = tuple(a.strip() for a in (m.group(4) or "").split(",") if a.strip())
                cur_bb.instrs.append(
                    MirInstr(op="uf_call", dst=int(m.group(1)), val=callee, args=raw_args)
                )
        elif m := VOID_CALL_RE.match(line):
            callee = m.group(1)
            if callee in TRAP_CALLEES:
                cur_bb.instrs.append(
                    MirInstr(op="trap", val=m.group(2))
                )
            else:
                cur_bb.instrs.append(MirInstr(op="nop"))
        elif m := SELECT_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="select",
                    dst=int(m.group(1)),
                    args=(m.group(2), m.group(3), m.group(4)),
                )
            )
        elif m := BIN_RE.match(line):
            comment = m.group(5) or ""
            cur_bb.instrs.append(
                MirInstr(
                    op=m.group(2),
                    dst=int(m.group(1)),
                    args=(m.group(3), m.group(4)),
                    is_bounds="bounds" in comment,
                )
            )
        elif m := UN_RE.match(line):
            raise ValueError(f"unsupported unary op un{m.group(2)} in scalar MIR: {line}")
        elif m := COPY_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(op="copy", dst=int(m.group(1)), val=m.group(2))
            )
        elif m := KIND_RE.match(line):
            kind = int(m.group(1))
            ka, kb, kc, kd = int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5))
            cmm = (m.group(6) or "").strip()
            if kind in (56, 57):
                cur_bb.instrs.append(
                    MirInstr(
                        op="madd" if kind == 56 else "msub",
                        dst=ka,
                        madd_raw=(ka, kb, kc, kd),
                        imm_comment=cmm,
                    )
                )
            elif kind in (50, 51, 52, 53, 54):
                vop = {50: "vload128", 51: "vstore128", 52: "vbin128", 53: "vpack128", 54: "vextract"}[kind]
                cur_bb.instrs.append(
                    MirInstr(
                        op=vop,
                        dst=ka if kind != 51 else None,
                        raw_kind=(kind, ka, kb, kc, kd),
                        imm_comment=cmm,
                    )
                )
            else:
                raise ValueError(f"unsupported MIR instruction kind{kind}: {line}")
        elif m := BR_RE.match(line):
            cur_bb.term_op = "br"
            cur_bb.term_args = (m.group(1), m.group(2), m.group(3))
        elif m := JUMP_RE.match(line):
            cur_bb.term_op = "jump"
            cur_bb.term_args = (m.group(1),)
        elif m := RET_RE.match(line):
            cur_bb.term_op = "ret"
            cur_bb.term_args = (m.group(1),)
        elif line == "open":
            cur_bb.term_op = "open"
        else:
            raise ValueError(f"unrecognized MIR line: {line}")

    return funcs


class SmtBuilder:
    def __init__(self, prefix: str):
        self.prefix = prefix
        self.decls: List[str] = []
        self.mem_decls: List[str] = []
        self.ro_mem_syms: Dict[Tuple[str, int, int], str] = {}
        self.ro_mem_names: set = set()
        self.assumptions: List[str] = []
        self._seen_assumptions: set = set()
        self._id = 0

    def declare_ro_mem(self, key: Tuple[str, int, int]) -> str:
        if key in self.ro_mem_syms:
            return self.ro_mem_syms[key]
        name = f"{self.prefix}_mem_{len(self.mem_decls)}"
        self.mem_decls.append(f"(declare-const {name} (_ BitVec 64))")
        self.ro_mem_syms[key] = name
        self.ro_mem_names.add(name)
        return name

    def add_assumption(self, expr: str) -> None:
        if expr not in self._seen_assumptions:
            self._seen_assumptions.add(expr)
            self.assumptions.append(expr)

    def let_bv(self, expr: str, hint: str = "v") -> str:
        self._id += 1
        name = f"{self.prefix}_{hint}_{self._id}"
        self.decls.append(f"(define-fun {name} () (_ BitVec 64) {expr})")
        return name

    def let_bv128(self, expr: str, hint: str = "q") -> str:
        self._id += 1
        name = f"{self.prefix}_{hint}_{self._id}"
        self.decls.append(f"(define-fun {name} () (_ BitVec 128) {expr})")
        return name

    def let_mem(self, expr: str, hint: str = "m") -> str:
        self._id += 1
        name = f"{self.prefix}_{hint}_{self._id}"
        self.decls.append(
            f"(define-fun {name} () (Array (_ BitVec 64) (_ BitVec 8)) {expr})"
        )
        return name

    def let_bool(self, expr: str, hint: str = "c") -> str:
        if expr in ("true", "false"):
            return expr
        self._id += 1
        name = f"{self.prefix}_{hint}_{self._id}"
        self.decls.append(f"(define-fun {name} () Bool {expr})")
        return name

    def smt_and(self, a: str, b: str) -> str:
        if a == "false" or b == "false":
            return "false"
        if a == "true":
            return b
        if b == "true":
            return a
        if a == b:
            return a
        return self.let_bool(f"(and {a} {b})", "and")

    def smt_or(self, a: str, b: str) -> str:
        if a == "true" or b == "true":
            return "true"
        if a == "false":
            return b
        if b == "false":
            return a
        if a == b:
            return a
        return self.let_bool(f"(or {a} {b})", "or")

    def smt_not(self, a: str) -> str:
        if a == "true":
            return "false"
        if a == "false":
            return "true"
        return self.let_bool(f"(not {a})", "not")

    def ite_bv(self, cond: str, t_val: str, f_val: str) -> str:
        if cond == "true":
            return t_val
        if cond == "false":
            return f_val
        if t_val == f_val:
            return t_val
        return self.let_bv(f"(ite {cond} {t_val} {f_val})", "ite")

    def ite_bv128(self, cond: str, t_val: str, f_val: str) -> str:
        if cond == "true":
            return t_val
        if cond == "false":
            return f_val
        if t_val == f_val:
            return t_val
        return self.let_bv128(f"(ite {cond} {t_val} {f_val})", "qite")

    def ite_mem(self, cond: str, t_mem: str, f_mem: str) -> str:
        if cond == "true":
            return t_mem
        if cond == "false":
            return f_mem
        if t_mem == f_mem:
            return t_mem
        return self.let_mem(f"(ite {cond} {t_mem} {f_mem})", "mite")


def _succs(bb: MirBlock) -> List[int]:
    if bb.term_op == "jump":
        return [int(bb.term_args[0])]
    if bb.term_op == "br":
        return [int(bb.term_args[1]), int(bb.term_args[2])]
    return []


def compute_rpo_and_backedges(fn: MirFunc) -> Tuple[List[int], set]:
    visited = set()
    active = set()
    post: List[int] = []
    back_edges = set()

    def dfs(u: int) -> None:
        visited.add(u)
        active.add(u)
        bb = fn.blocks[u]
        for v in _succs(bb):
            if v not in visited:
                dfs(v)
            elif v in active:
                back_edges.add((u, v))
        active.remove(u)
        post.append(u)

    if 0 in fn.blocks:
        dfs(0)
    post.reverse()
    return post, back_edges


def _eval_scalar_bin(b: SmtBuilder, fn_label: str, op: str, lhs: str, rhs: str, reach: str) -> Tuple[str, str]:
    nt = "true"
    if op == "add":
        expr = f"(bvadd {lhs} {rhs})"
    elif op == "sub":
        expr = f"(bvsub {lhs} {rhs})"
    elif op == "mul":
        expr = f"(bvmul {lhs} {rhs})"
    elif op == "div":
        nt = b.let_bool(
            f"(=> {reach} (and (not (= {rhs} {BV64_ZERO})) "
            f"(not (and (= {lhs} {BV64_INT_MIN}) (= {rhs} {BV64_NEG_ONE})))))",
            "div_nt",
        )
        expr = f"(bvsdiv {lhs} {rhs})"
    elif op == "mod":
        nt = b.let_bool(
            f"(=> {reach} (and (not (= {rhs} {BV64_ZERO})) "
            f"(not (and (= {lhs} {BV64_INT_MIN}) (= {rhs} {BV64_NEG_ONE})))))",
            "mod_nt",
        )
        expr = f"(bvsrem {lhs} {rhs})"
    elif op == "and":
        expr = f"(bvand {lhs} {rhs})"
    elif op == "or":
        expr = f"(bvor {lhs} {rhs})"
    elif op == "xor":
        expr = f"(bvxor {lhs} {rhs})"
    elif op == "shl":
        expr = f"(bvshl {lhs} (bvand {rhs} {BV64_MASK_63}))"
    elif op == "shr":
        expr = f"(bvashr {lhs} (bvand {rhs} {BV64_MASK_63}))"
    elif op == "eq":
        expr = f"(ite (= {lhs} {rhs}) {BV64_ONE} {BV64_ZERO})"
    elif op == "ne":
        expr = f"(ite (not (= {lhs} {rhs})) {BV64_ONE} {BV64_ZERO})"
    elif op == "lt":
        expr = f"(ite (bvslt {lhs} {rhs}) {BV64_ONE} {BV64_ZERO})"
    elif op == "le":
        expr = f"(ite (bvsle {lhs} {rhs}) {BV64_ONE} {BV64_ZERO})"
    elif op == "gt":
        expr = f"(ite (bvsgt {lhs} {rhs}) {BV64_ONE} {BV64_ZERO})"
    elif op == "ge":
        expr = f"(ite (bvsge {lhs} {rhs}) {BV64_ONE} {BV64_ZERO})"
    elif op == "mulh":
        expr = (
            f"((_ extract 127 64) "
            f"(bvmul ((_ sign_extend 64) {lhs}) ((_ sign_extend 64) {rhs})))"
        )
    elif op == "mulhu":
        expr = (
            f"((_ extract 127 64) "
            f"(bvmul ((_ zero_extend 64) {lhs}) ((_ zero_extend 64) {rhs})))"
        )
    elif op == "rotr32":
        amt = f"(bvand ((_ extract 31 0) {rhs}) {BV32_MASK_31})"
        lo32 = f"((_ extract 31 0) {lhs})"
        rot = f"(bvor (bvlshr {lo32} {amt}) (bvshl {lo32} (bvsub #x00000020 {amt})))"
        expr = f"((_ zero_extend 32) {rot})"
    elif op == "rotr64":
        amt = f"(bvand {rhs} {BV64_MASK_63})"
        expr = f"(bvor (bvlshr {lhs} {amt}) (bvshl {lhs} (bvsub #x0000000000000040 {amt})))"
    elif op == "bswap32":
        b0 = f"((_ extract 7 0) {lhs})"
        b1 = f"((_ extract 15 8) {lhs})"
        b2 = f"((_ extract 23 16) {lhs})"
        b3 = f"((_ extract 31 24) {lhs})"
        expr = f"((_ zero_extend 32) (concat {b0} (concat {b1} (concat {b2} {b3}))))"
    else:
        raise ValueError(f"unsupported scalar MIR binop '{op}' in {fn_label}")
    return b.let_bv(expr, op), nt


def _mem_load_bytes_le(mem: str, addr: str, nbytes: int) -> str:
    parts = []
    for k in range(nbytes - 1, -1, -1):
        ak = addr if k == 0 else f"(bvadd {addr} {bv64_const(k)})"
        parts.append(f"(select {mem} {ak})")
    cur = parts[0]
    for nxt in parts[1:]:
        cur = f"(concat {cur} {nxt})"
    return cur


def _mem_load_scalar(b: SmtBuilder, mem: str, base_bv: str, off: int, wcode: int) -> str:
    addr = base_bv if off == 0 else b.let_bv(f"(bvadd {base_bv} {bv64_const(off)})", "lpa")
    if wcode in (0, 8, -8):
        return b.let_bv(_mem_load_bytes_le(mem, addr, 8), "ld8")
    if wcode == 1:
        return b.let_bv(f"((_ zero_extend 56) (select {mem} {addr}))", "ldu1")
    if wcode == -1:
        return b.let_bv(f"((_ sign_extend 56) (select {mem} {addr}))", "lds1")
    if wcode == 2:
        return b.let_bv(f"((_ zero_extend 48) {_mem_load_bytes_le(mem, addr, 2)})", "ldu2")
    if wcode == -2:
        return b.let_bv(f"((_ sign_extend 48) {_mem_load_bytes_le(mem, addr, 2)})", "lds2")
    if wcode == 4:
        return b.let_bv(f"((_ zero_extend 32) {_mem_load_bytes_le(mem, addr, 4)})", "ldu4")
    if wcode == -4:
        return b.let_bv(f"((_ sign_extend 32) {_mem_load_bytes_le(mem, addr, 4)})", "lds4")
    raise ValueError(f"unsupported load_ptr width {wcode}")


def _mem_store_bytes_le(b: SmtBuilder, mem: str, addr: str, val_bv: str, nbytes: int) -> str:
    cur = mem
    for k in range(nbytes):
        ak = addr if k == 0 else f"(bvadd {addr} {bv64_const(k)})"
        hi = k * 8 + 7
        lo = k * 8
        byte_expr = f"((_ extract {hi} {lo}) {val_bv})"
        cur = f"(store {cur} {ak} {byte_expr})"
    return b.let_mem(cur, f"st{nbytes}")


def _mem_store_scalar(b: SmtBuilder, mem: str, base_bv: str, off: int, wcode: int, val_bv: str) -> str:
    addr = base_bv if off == 0 else b.let_bv(f"(bvadd {base_bv} {bv64_const(off)})", "spa")
    nb = 8 if wcode in (0, 8, -8) else abs(wcode)
    if nb not in (1, 2, 4, 8):
        raise ValueError(f"unsupported store_ptr width {wcode}")
    return _mem_store_bytes_le(b, mem, addr, val_bv, nb)


def _extract_lane(vec: str, bits: int, idx: int) -> str:
    lo = idx * bits
    hi = lo + bits - 1
    return f"((_ extract {hi} {lo}) {vec})"


def _concat_lanes_le(lanes: Sequence[str]) -> str:
    # lanes[0] is lowest-order lane [bits-1 : 0]
    cur = lanes[-1]
    for ln in reversed(lanes[:-1]):
        cur = f"(concat {cur} {ln})"
    return cur


def _parse_imm_comment(cmm: Optional[str]) -> Optional[int]:
    if not cmm:
        return None
    m = re.search(r"\bimm=(-?\d+)\b", cmm)
    if m:
        return int(m.group(1))
    return None


def _parse_ops_comment(cmm: Optional[str]) -> Optional[Tuple[str, str, str]]:
    if not cmm:
        return None
    m = re.search(r"\bops=([^,\s]+),([^,\s]+),([^,\s]+)\b", cmm)
    if m:
        return (m.group(1), m.group(2), m.group(3))
    return None


def _eval_vbin128(b: SmtBuilder, op: int, vc: str, vd: Optional[str], imm: Optional[int], fn_label: str) -> str:
    if op == 11:  # BIN_AND
        assert vd is not None
        return b.let_bv128(f"(bvand {vc} {vd})", "vand")
    if op == 12:  # BIN_OR
        assert vd is not None
        return b.let_bv128(f"(bvor {vc} {vd})", "vor")
    if op == 16:  # BIN_XOR
        assert vd is not None
        return b.let_bv128(f"(bvxor {vc} {vd})", "vxor")
    if op == 65:  # BIN_V32_ANDNOT: c & (~d)
        assert vd is not None
        return b.let_bv128(f"(bvand {vc} (bvnot {vd}))", "vandn")
    if op in (1, 2, 3):  # 2x64 add/sub/mul
        assert vd is not None
        bop = {1: "bvadd", 2: "bvsub", 3: "bvmul"}[op]
        lanes = [f"({bop} {_extract_lane(vc, 64, i)} {_extract_lane(vd, 64, i)})" for i in range(2)]
        return b.let_bv128(_concat_lanes_le(lanes), "v2d")
    if op in (60, 61, 62):  # 4x32 add/sub/mul
        assert vd is not None
        bop = {60: "bvadd", 61: "bvsub", 62: "bvmul"}[op]
        lanes = [f"({bop} {_extract_lane(vc, 32, i)} {_extract_lane(vd, 32, i)})" for i in range(4)]
        return b.let_bv128(_concat_lanes_le(lanes), "v4s")
    if op in (66, 67, 68, 69, 70, 71):  # 4x32 comparisons
        assert vd is not None
        lanes = []
        for i in range(4):
            lc = _extract_lane(vc, 32, i)
            ld = _extract_lane(vd, 32, i)
            if op == 66:
                 cmp_e = f"(= {lc} {ld})"
            elif op == 67:
                cmp_e = f"(not (= {lc} {ld}))"
            elif op == 68:
                cmp_e = f"(bvslt {lc} {ld})"
            elif op == 69:
                cmp_e = f"(bvsle {lc} {ld})"
            elif op == 70:
                cmp_e = f"(bvsgt {lc} {ld})"
            else:
                cmp_e = f"(bvsge {lc} {ld})"
            lanes.append(f"(ite {cmp_e} #xffffffff #x00000000)")
        return b.let_bv128(_concat_lanes_le(lanes), "vcmp32")
    if op in (72, 73, 74):  # 4x32 shift immediate
        if imm is None:
            raise ValueError(f"missing `; imm=` comment on kind52 shift op={op} in {fn_label}")
        sh = imm & 31
        sh_hex = f"#x{sh:08x}"
        sop = {72: "bvshl", 73: "bvashr", 74: "bvlshr"}[op]
        lanes = [f"({sop} {_extract_lane(vc, 32, i)} {sh_hex})" for i in range(4)]
        return b.let_bv128(_concat_lanes_le(lanes), "vsh32")
    if op in (105, 106, 107):  # 2x64 shift immediate
        if imm is None:
            raise ValueError(f"missing `; imm=` comment on kind52 64b shift op={op} in {fn_label}")
        sh = imm & 63
        sh_hex = bv64_const(sh)
        sop = {105: "bvshl", 106: "bvashr", 107: "bvlshr"}[op]
        lanes = [f"({sop} {_extract_lane(vc, 64, i)} {sh_hex})" for i in range(2)]
        return b.let_bv128(_concat_lanes_le(lanes), "vsh64")
    if op == 108:  # BIN_V32_SHUFFLE
        if imm is None:
            raise ValueError(f"missing `; imm=` comment on BIN_V32_SHUFFLE in {fn_label}")
        mask = imm & 255
        lanes = [_extract_lane(vc, 32, (mask >> (2 * k)) & 3) for k in range(4)]
        return b.let_bv128(_concat_lanes_le(lanes), "vshuf")
    if op == 79:  # BIN_V2D_SWAP
        lanes = [_extract_lane(vc, 64, 1), _extract_lane(vc, 64, 0)]
        return b.let_bv128(_concat_lanes_le(lanes), "vswap")
    if op in (81, 82, 83, 84):  # widening 32x32->64 mul lo/hi
        assert vd is not None
        base_idx = 0 if op in (81, 83) else 2
        ext = "sign_extend" if op in (81, 82) else "zero_extend"
        lanes = []
        for k in range(2):
            lc = f"((_ {ext} 32) {_extract_lane(vc, 32, base_idx + k)})"
            ld = f"((_ {ext} 32) {_extract_lane(vd, 32, base_idx + k)})"
            lanes.append(f"(bvmul {lc} {ld})")
        return b.let_bv128(_concat_lanes_le(lanes), "vmull")
    if op in (85, 86, 87, 88):  # 4x32 min/max
        assert vd is not None
        lanes = []
        for i in range(4):
            lc = _extract_lane(vc, 32, i)
            ld = _extract_lane(vd, 32, i)
            if op == 85:
                cond = f"(bvslt {lc} {ld})"
            elif op == 86:
                cond = f"(bvsgt {lc} {ld})"
            elif op == 87:
                cond = f"(bvult {lc} {ld})"
            else:
                cond = f"(bvugt {lc} {ld})"
            lanes.append(f"(ite {cond} {lc} {ld})")
        return b.let_bv128(_concat_lanes_le(lanes), "vmm32")
    if op in (93, 94):  # 16xu8 add/sub
        assert vd is not None
        bop = "bvadd" if op == 93 else "bvsub"
        lanes = [f"({bop} {_extract_lane(vc, 8, i)} {_extract_lane(vd, 8, i)})" for i in range(16)]
        return b.let_bv128(_concat_lanes_le(lanes), "v16b")
    raise ValueError(f"unsupported MI_VBIN128 op={op} in {fn_label}")


def encode_mir_func(
    fn: MirFunc,
    b: SmtBuilder,
    param_syms: List[str],
    unroll: int,
    trap_out: Optional[List[Dict[str, str]]] = None,
    abstract_ro_mem: bool = False,
    trunc_out: Optional[Dict[str, str]] = None,
    init_mem_sym: Optional[str] = None,
    mem_out: Optional[Dict[str, str]] = None,
) -> Tuple[str, str, str]:
    """Encode MIR function execution up to `unroll` back-edge iterations.

    When `init_mem_sym` is provided, uses full byte-addressed QF_ABV memory
    semantics (supporting narrow loads/stores, `.sret`, and `v128` SIMD) and
    stores the final return-merged memory symbol into `mem_out["mem"]`.
    """
    use_full_mem = init_mem_sym is not None

    addr_def: Dict[str, int] = {}
    read_locals = set()
    load_ptr_bases = set()
    for bb in fn.blocks.values():
        for ins in bb.instrs:
            if ins.op == "addr" and ins.dst is not None and ins.local is not None:
                addr_def[f"t{ins.dst}"] = ins.local[0]
            elif ins.op == "load" and ins.local is not None:
                read_locals.add(ins.local[0])
            elif ins.op == "load_ptr" and ins.args:
                load_ptr_bases.add(ins.args[0])

    def is_scratch_store(ins: MirInstr) -> bool:
        return (
            ins.op == "store_ptr"
            and bool(ins.args)
            and ins.args[0] in addr_def
            and addr_def[ins.args[0]] not in read_locals
            and ins.args[0] not in load_ptr_bases
        )

    if not use_full_mem:
        for bb in fn.blocks.values():
            for ins in bb.instrs:
                if ins.op == "store_ptr" and not is_scratch_store(ins):
                    raise ValueError(
                        f"unsupported non-scratch store_ptr in scalar MIR of {fn.label}"
                    )

    rpo, back_edges = compute_rpo_and_backedges(fn)
    has_loops = len(back_edges) > 0
    rounds = (unroll + 1) if has_loops else 1
    trap_reach: Dict[Tuple[int, str], str] = {}

    def record_trap(bid: int, kind: str, cond: str) -> None:
        if trap_out is None or cond == "false":
            return
        k = (bid, kind)
        prev = trap_reach.get(k, "false")
        trap_reach[k] = b.smt_or(prev, cond)

    init_locals: Dict[Tuple[int, int], str] = {
        (i, 0): param_syms[i] for i in range(fn.nparams)
    }
    start_mem = init_mem_sym or ""

    # State tuple: (reach, locals, temps64, vtemps128, mem, non_trap)
    StateT = Tuple[
        str,
        Dict[Tuple[int, int], str],
        Dict[int, str],
        Dict[int, str],
        str,
        str,
    ]

    def merge_state(dst: StateT, src: StateT) -> StateT:
        dst_reach, dst_locals, dst_temps, dst_vtemps, dst_mem, dst_nt = dst
        src_reach, src_locals, src_temps, src_vtemps, src_mem, src_nt = src
        if src_reach == "false":
            return dst
        if dst_reach == "false":
            return (
                src_reach,
                dict(src_locals),
                dict(src_temps),
                dict(src_vtemps),
                src_mem,
                src_nt,
            )
        new_reach = b.smt_or(dst_reach, src_reach)
        new_nt = b.smt_and(dst_nt, src_nt)
        all_keys = sorted(set(dst_locals.keys()) | set(src_locals.keys()))
        merged_locs: Dict[Tuple[int, int], str] = {}
        for k in all_keys:
            dv = dst_locals.get(k, BV64_ZERO)
            sv = src_locals.get(k, BV64_ZERO)
            merged_locs[k] = b.ite_bv(src_reach, sv, dv)
        common_t = sorted(set(dst_temps.keys()) | set(src_temps.keys()))
        merged_temps: Dict[int, str] = {}
        for tk in common_t:
            if tk in dst_temps and tk in src_temps:
                merged_temps[tk] = b.ite_bv(src_reach, src_temps[tk], dst_temps[tk])
            elif tk in dst_temps:
                merged_temps[tk] = dst_temps[tk]
            else:
                merged_temps[tk] = src_temps[tk]
        common_vt = sorted(set(dst_vtemps.keys()) | set(src_vtemps.keys()))
        merged_vtemps: Dict[int, str] = {}
        for vtk in common_vt:
            if vtk in dst_vtemps and vtk in src_vtemps:
                merged_vtemps[vtk] = b.ite_bv128(src_reach, src_vtemps[vtk], dst_vtemps[vtk])
            elif vtk in dst_vtemps:
                merged_vtemps[vtk] = dst_vtemps[vtk]
            else:
                merged_vtemps[vtk] = src_vtemps[vtk]
        merged_mem = b.ite_mem(src_reach, src_mem, dst_mem) if use_full_mem else ""
        return (new_reach, merged_locs, merged_temps, merged_vtemps, merged_mem, new_nt)

    def eval_val(token: str, temps: Dict[int, str]) -> str:
        if token.startswith("t") and token[1:].isdigit():
            tid = int(token[1:])
            if tid not in temps:
                raise ValueError(f"use of undefined temp t{tid} in {fn.label}")
            return temps[tid]
        return bv64_const(int(token))

    empty_state: StateT = ("false", {}, {}, {}, start_mem, "true")
    cur_round_in: Dict[int, StateT] = {
        0: ("true", init_locals, {}, {}, start_mem, "true")
    }
    ret_cond = "false"
    ret_val = BV64_ZERO
    ret_mem = start_mem
    total_nt = "true"

    for _rnd in range(rounds):
        in_states: Dict[int, StateT] = dict(cur_round_in)
        next_round_in: Dict[int, StateT] = {}

        for bid in rpo:
            if bid not in in_states:
                continue
            reach, locs, temps, vtemps, cur_mem, bb_nt = in_states[bid]
            if reach == "false":
                continue
            locs = dict(locs)
            temps = dict(temps)
            vtemps = dict(vtemps)
            bb = fn.blocks[bid]

            for ins in bb.instrs:
                if ins.op == "nop":
                    continue
                elif ins.op == "uf_call":
                    assert ins.dst is not None
                    arg_bvs = tuple(eval_val(a, temps) for a in ins.args)
                    temps[ins.dst] = b.declare_ro_mem(("uf_call", str(ins.val), *arg_bvs))
                elif ins.op == "trap":
                    record_trap(bid, "panic", reach)
                    bb_nt = b.smt_and(bb_nt, b.smt_not(reach))
                    reach = "false"
                    break
                elif ins.op == "load_ptr":
                    assert ins.dst is not None
                    base_bv = eval_val(ins.args[0], temps)
                    off_i = int(ins.args[1])
                    w_i = int(ins.args[2])
                    if use_full_mem:
                        temps[ins.dst] = _mem_load_scalar(b, cur_mem, base_bv, off_i, w_i)
                    else:
                        if not abstract_ro_mem:
                            raise ValueError(f"load_ptr requires abstract_ro_mem=True in {fn.label}")
                        temps[ins.dst] = b.declare_ro_mem((base_bv, off_i, w_i))
                elif ins.op == "store_ptr":
                    if use_full_mem:
                        base_bv = eval_val(ins.args[0], temps)
                        off_i = int(ins.args[1])
                        w_i = int(ins.args[2])
                        val_bv = eval_val(ins.args[3], temps)
                        cur_mem = _mem_store_scalar(b, cur_mem, base_bv, off_i, w_i, val_bv)
                    else:
                        if not is_scratch_store(ins):
                            raise ValueError(f"unsupported store_ptr in scalar MIR: {fn.label}")
                        continue
                elif ins.op == "vload128":
                    if not use_full_mem:
                        raise ValueError(f"vload128 requires QF_ABV memory mode in {fn.label}")
                    assert ins.raw_kind is not None
                    _, ka, kb, kc, kd = ins.raw_kind
                    base_bv = temps[kb]
                    addr = base_bv if kc == 0 else b.let_bv(f"(bvadd {base_bv} {bv64_const(kc)})", "vla")
                    if kd <= 0:
                        vtemps[ka] = b.let_bv128(_mem_load_bytes_le(cur_mem, addr, 16), "vld16")
                    elif kd == 2:
                        vtemps[ka] = b.let_bv128(f"((_ zero_extend 64) {_mem_load_bytes_le(cur_mem, addr, 8)})", "vld8z")
                    elif kd == 4:
                        raw8 = b.let_bv(_mem_load_bytes_le(cur_mem, addr, 8), "vld8s")
                        l0 = f"((_ sign_extend 32) ((_ extract 31 0) {raw8}))"
                        l1 = f"((_ sign_extend 32) ((_ extract 63 32) {raw8}))"
                        vtemps[ka] = b.let_bv128(_concat_lanes_le([l0, l1]), "vld2x32s")
                    elif kd == 1:
                        raw4 = _mem_load_bytes_le(cur_mem, addr, 4)
                        raw4_sym = b.let_bv(f"((_ zero_extend 32) {raw4})", "vld4b")
                        lanes = [f"((_ zero_extend 24) ((_ extract {8*i+7} {8*i}) {raw4_sym}))" for i in range(4)]
                        vtemps[ka] = b.let_bv128(_concat_lanes_le(lanes), "vld4u8")
                    elif kd == 3:
                        raw8 = b.let_bv(_mem_load_bytes_le(cur_mem, addr, 8), "vld4h")
                        lanes = [f"((_ zero_extend 16) ((_ extract {16*i+15} {16*i}) {raw8}))" for i in range(4)]
                        vtemps[ka] = b.let_bv128(_concat_lanes_le(lanes), "vld4u16")
                    else:
                        vtemps[ka] = b.let_bv128(_mem_load_bytes_le(cur_mem, addr, 16), "vld16")
                elif ins.op == "vstore128":
                    if not use_full_mem:
                        raise ValueError(f"vstore128 requires QF_ABV memory mode in {fn.label}")
                    assert ins.raw_kind is not None
                    _, ka, kb, kc, kd = ins.raw_kind
                    base_bv = temps[ka]
                    vval = vtemps[kb]
                    addr = base_bv if kc == 0 else b.let_bv(f"(bvadd {base_bv} {bv64_const(kc)})", "vsa")
                    if kd <= 0:
                        cur_mem = _mem_store_bytes_le(b, cur_mem, addr, vval, 16)
                    elif kd == 2:
                        lanes16 = [f"((_ extract 15 0) {_extract_lane(vval, 32, i)})" for i in range(4)]
                        packed64 = b.let_bv(_concat_lanes_le(lanes16), "vpk16")
                        cur_mem = _mem_store_bytes_le(b, cur_mem, addr, packed64, 8)
                    elif kd == 1:
                        lanes8 = [f"((_ extract 7 0) {_extract_lane(vval, 32, i)})" for i in range(4)]
                        packed32 = b.let_bv(f"((_ zero_extend 32) {_concat_lanes_le(lanes8)})", "vpk8")
                        cur_mem = _mem_store_bytes_le(b, cur_mem, addr, packed32, 4)
                    else:
                        cur_mem = _mem_store_bytes_le(b, cur_mem, addr, vval, 16)
                elif ins.op == "vpack128":
                    assert ins.raw_kind is not None
                    _, ka, kb, kc, kd = ins.raw_kind
                    ops_cmm = _parse_ops_comment(ins.imm_comment)
                    if ops_cmm is not None:
                        b_tok, c_tok, _ = ops_cmm
                        vb = eval_val(b_tok, temps)
                        vc_s = eval_val(c_tok, temps) if kd == 1 else BV64_ZERO
                    else:
                        if kb < 0 or (kd == 1 and kc < 0):
                            raise ValueError(f"vpack128 const operand missing `; ops=` comment in {fn.label}")
                        vb = temps[kb]
                        vc_s = temps[kc] if kd == 1 else BV64_ZERO
                    if kd == 0:
                        vtemps[ka] = b.let_bv128(_concat_lanes_le([vb, vb]), "vsplat64")
                    elif kd == 1:
                        vtemps[ka] = b.let_bv128(_concat_lanes_le([vb, vc_s]), "vpack64")
                    elif kd == 2:
                        lo32 = f"((_ extract 31 0) {vb})"
                        vtemps[ka] = b.let_bv128(_concat_lanes_le([lo32, lo32, lo32, lo32]), "vsplat32")
                    elif kd == 3:
                        lo8 = f"((_ extract 7 0) {vb})"
                        vtemps[ka] = b.let_bv128(_concat_lanes_le([lo8] * 16), "vsplat8")
                    else:
                        raise ValueError(f"unsupported vpack128 mode d={kd}")
                elif ins.op == "vextract":
                    assert ins.raw_kind is not None
                    _, ka, kb, kc, kd = ins.raw_kind
                    vv = vtemps[kb]
                    if kd == 1:
                        temps[ka] = b.let_bv(_extract_lane(vv, 64, 0), "vext0")
                    elif kd == 2:
                        temps[ka] = b.let_bv(_extract_lane(vv, 64, 1), "vext1")
                    elif kd == 0 and kc == 1:  # horizontal 2x64 BIN_ADD
                        temps[ka] = b.let_bv(
                            f"(bvadd {_extract_lane(vv, 64, 0)} {_extract_lane(vv, 64, 1)})",
                            "vred2d",
                        )
                    elif kd == 4:  # horizontal sum of 16 u8 bytes
                        acc = f"((_ zero_extend 56) {_extract_lane(vv, 8, 0)})"
                        for i in range(1, 16):
                            acc = f"(bvadd {acc} ((_ zero_extend 56) {_extract_lane(vv, 8, i)}))"
                        temps[ka] = b.let_bv(acc, "vredu8")
                    else:
                        raise ValueError(f"unsupported vextract c={kc} d={kd} in {fn.label}")
                elif ins.op == "vbin128":
                    assert ins.raw_kind is not None
                    _, ka, kb_op, kc, kd = ins.raw_kind
                    vc = vtemps[kc]
                    vd = vtemps[kd] if kd >= 0 else None
                    imm = _parse_imm_comment(ins.imm_comment)
                    vtemps[ka] = _eval_vbin128(b, kb_op, vc, vd, imm, fn.label)
                elif ins.op == "addr":
                    assert ins.dst is not None and ins.local is not None
                    base_loc = 0x200000000 if use_full_mem else 0x10000
                    stride_loc = 0x1000 if use_full_mem else 256
                    word_scale = 8 if use_full_mem else 1
                    temps[ins.dst] = bv64_const(
                        base_loc + ins.local[0] * stride_loc + ins.local[1] * word_scale
                    )
                elif ins.op == "fn_addr":
                    assert ins.dst is not None
                    temps[ins.dst] = bv64_const(0x400000000 + ins.dst * 0x1000 if use_full_mem else 0x40000 + ins.dst)
                elif ins.op == "str_const":
                    assert ins.dst is not None
                    temps[ins.dst] = bv64_const(0x300000000 + ins.dst * 0x1000 if use_full_mem else 0x20000 + ins.dst)
                elif ins.op == "load":
                    assert ins.dst is not None and ins.local is not None
                    if ins.local[0] in vtemps and f"vloc_{ins.local[0]}" in locs:
                        vtemps[ins.dst] = locs[(ins.local[0], -16)]  # type: ignore[index]
                    else:
                        temps[ins.dst] = locs.get(ins.local, BV64_ZERO)
                elif ins.op == "store":
                    assert ins.local is not None and ins.val is not None
                    if ins.val.startswith("t") and ins.val[1:].isdigit() and int(ins.val[1:]) in vtemps:
                        locs[(ins.local[0], -16)] = vtemps[int(ins.val[1:])]
                    else:
                        locs[ins.local] = eval_val(ins.val, temps)
                elif ins.op == "copy":
                    assert ins.dst is not None and ins.val is not None
                    if ins.val.startswith("t") and ins.val[1:].isdigit() and int(ins.val[1:]) in vtemps:
                        vtemps[ins.dst] = vtemps[int(ins.val[1:])]
                    else:
                        temps[ins.dst] = eval_val(ins.val, temps)
                elif ins.op == "select":
                    assert ins.dst is not None
                    c_bv = eval_val(ins.args[0], temps)
                    t_bv = eval_val(ins.args[1], temps)
                    f_bv = eval_val(ins.args[2], temps)
                    c_bool = b.let_bool(f"(not (= {c_bv} {BV64_ZERO}))", "selc")
                    temps[ins.dst] = b.ite_bv(c_bool, t_bv, f_bv)
                elif ins.op in ("madd", "msub"):
                    assert ins.dst is not None and ins.madd_raw is not None
                    _, b_id, c_id, d_id = ins.madd_raw
                    ops_cmm = _parse_ops_comment(ins.imm_comment)
                    if ops_cmm is not None:
                        vb = eval_val(ops_cmm[0], temps)
                        vc_m = eval_val(ops_cmm[1], temps)
                        vd_m = eval_val(ops_cmm[2], temps)
                    else:
                        if b_id not in temps or c_id not in temps or d_id not in temps:
                            raise ValueError(
                                f"madd/msub with const operands cannot be decoded from text dump in {fn.label}"
                            )
                        vb, vc_m, vd_m = temps[b_id], temps[c_id], temps[d_id]
                    prod = b.let_bv(f"(bvmul {vb} {vc_m})", "mul")
                    if ins.op == "madd":
                        temps[ins.dst] = b.let_bv(f"(bvadd {vd_m} {prod})", "madd")
                    else:
                        temps[ins.dst] = b.let_bv(f"(bvsub {vd_m} {prod})", "msub")
                else:
                    assert ins.dst is not None
                    lhs = eval_val(ins.args[0], temps)
                    rhs = eval_val(ins.args[1], temps)
                    if ins.is_bounds and ins.op == "ge" and rhs in b.ro_mem_names:
                        b.add_assumption(
                            f"(and (bvsge {rhs} {BV64_ZERO}) (bvsle {rhs} {BV64_MAX_SLICE_LEN}))"
                        )
                    res, step_nt = _eval_scalar_bin(b, fn.label, ins.op, lhs, rhs, reach)
                    temps[ins.dst] = res
                    if step_nt != "true":
                        record_trap(bid, f"{ins.op}_trap", b.smt_not(step_nt))
                    bb_nt = b.smt_and(bb_nt, step_nt)

            if reach == "false":
                total_nt = b.smt_and(total_nt, bb_nt)
                continue
            if bb.term_op == "ret":
                rv = BV64_ZERO if bb.term_args[0] == "?" else eval_val(bb.term_args[0], temps)
                ret_cond = b.smt_or(ret_cond, reach)
                ret_val = b.ite_bv(reach, rv, ret_val)
                if use_full_mem:
                    ret_mem = b.ite_mem(reach, cur_mem, ret_mem)
                total_nt = b.smt_and(total_nt, bb_nt)
            elif bb.term_op == "jump":
                tgt = int(bb.term_args[0])
                target_map = next_round_in if (bid, tgt) in back_edges else in_states
                prev_st = target_map.get(tgt, empty_state)
                target_map[tgt] = merge_state(
                    prev_st, (reach, locs, temps, vtemps, cur_mem, bb_nt)
                )
            elif bb.term_op == "br":
                c_bv = eval_val(bb.term_args[0], temps)
                t_bb = int(bb.term_args[1])
                f_bb = int(bb.term_args[2])
                c_t = b.let_bool(f"(not (= {c_bv} {BV64_ZERO}))", "brt")
                c_f = b.smt_not(c_t)
                for edge_bb, edge_cond in ((t_bb, c_t), (f_bb, c_f)):
                    edge_reach = b.smt_and(reach, edge_cond)
                    if edge_reach == "false":
                        continue
                    target_map = (
                        next_round_in if (bid, edge_bb) in back_edges else in_states
                    )
                    prev_st = target_map.get(edge_bb, empty_state)
                    target_map[edge_bb] = merge_state(
                        prev_st, (edge_reach, locs, temps, vtemps, cur_mem, bb_nt)
                    )
            else:
                raise ValueError(f"unsupported terminator {bb.term_op} in bb{bid} of {fn.label}")

        cur_round_in = next_round_in
        if not cur_round_in:
            break

    if trunc_out is not None:
        trunc_expr = "false"
        for st in cur_round_in.values():
            trunc_expr = b.smt_or(trunc_expr, st[0])
        trunc_out["truncated"] = trunc_expr

    if trap_out is not None:
        for (bid, kind), r_expr in sorted(trap_reach.items()):
            trap_out.append({"bid": str(bid), "kind": kind, "reach": r_expr})

    if mem_out is not None and use_full_mem:
        mem_out["mem"] = ret_mem

    return ret_cond, ret_val, total_nt


def check_equivalence(
    fn_unopt: MirFunc,
    fn_opt: MirFunc,
    unroll: int = 8,
    z3_bin: Optional[str] = None,
) -> Tuple[str, str]:
    if fn_unopt.nparams != fn_opt.nparams:
        raise ValueError(
            f"param count mismatch: unopt={fn_unopt.nparams}, opt={fn_opt.nparams}"
        )
    if z3_bin is None:
        z3_bin = find_z3()

    lines: List[str] = ["(set-logic QF_BV)"]
    param_syms: List[str] = []
    for i in range(fn_unopt.nparams):
        pname = f"p{i}"
        param_syms.append(pname)
        lines.append(f"(declare-const {pname} (_ BitVec 64))")

    b_u = SmtBuilder("u")
    u_term, u_ret, u_nt = encode_mir_func(fn_unopt, b_u, param_syms, unroll)
    b_o = SmtBuilder("o")
    o_term, o_ret, o_nt = encode_mir_func(fn_opt, b_o, param_syms, unroll)

    lines.extend(b_u.decls)
    lines.extend(b_o.decls)
    lines.append(f"(assert {u_nt})")
    lines.append(f"(assert {u_term})")
    lines.append(f"(assert (not (and {o_nt} {o_term} (= {u_ret} {o_ret}))))")
    lines.append("(check-sat)")
    lines.append("(get-model)")
    smt_script = "\n".join(lines) + "\n"

    proc = subprocess.run(
        [z3_bin, "-smt2", "-in"],
        input=smt_script,
        capture_output=True,
        text=True,
        timeout=30,
    )
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    first_line = out.splitlines()[0].strip() if out else ""
    if first_line == "unsat":
        return "unsat", ""
    if first_line == "sat":
        return "sat", out
    raise RuntimeError(
        f"unexpected Z3 response (rc={proc.returncode}): stdout={out!r} stderr={err!r}"
    )


def check_mem_equivalence(
    fn_before: MirFunc,
    fn_after: MirFunc,
    unroll: int = 8,
    z3_bin: Optional[str] = None,
    ptr_params: Sequence[int] = (),
    slice_desc_params: Sequence[Tuple[int, int]] = (),
    observe_regions: Sequence[Tuple[int, int]] = (),
    extra_assumptions: Sequence[str] = (),
    check_ret: bool = True,
    check_trap_parity: bool = False,
) -> Tuple[str, str]:
    """Prove QF_ABV equivalence across scalar return value AND byte-addressed memory.

    Args:
      ptr_params: parameter indices fixed to disjoint aligned 64-bit base pointers
        `0x100000000 + idx * 0x100000` (e.g. `.sret` pointer at param 0 or raw pointers).
      slice_desc_params: `(param_idx, min_elem_len)` pairs where parameter `param_idx`
        points to a 24-byte slice descriptor `[data_ptr, len, cap]` whose `.data` is a
        disjoint buffer `0x180000000 + idx * 0x100000` and `.len >= min_elem_len`.
      observe_regions: `(base_addr_int_or_param_idx, nbytes)` regions where every output
        byte `[base + 0 .. base + nbytes)` must be bit-identical between `fn_before` and `fn_after`.
        If `base < 64`, it refers to parameter `p{base}` (or its slice `.data` if in `slice_desc_params`).
    """
    if fn_before.nparams != fn_after.nparams:
        raise ValueError(
            f"param count mismatch: before={fn_before.nparams}, after={fn_after.nparams}"
        )
    if z3_bin is None:
        z3_bin = find_z3()

    lines: List[str] = ["(set-logic QF_ABV)"]
    lines.append("(declare-const init_mem (Array (_ BitVec 64) (_ BitVec 8)))")

    ptr_set = set(ptr_params)
    slice_map = dict(slice_desc_params)
    param_syms: List[str] = []
    param_data_addrs: Dict[int, int] = {}

    for i in range(fn_before.nparams):
        pname = f"p{i}"
        param_syms.append(pname)
        lines.append(f"(declare-const {pname} (_ BitVec 64))")
        if i in ptr_set:
            base = 0x100000000 + i * 0x100000
            param_data_addrs[i] = base
            lines.append(f"(assert (= {pname} {bv64_const(base)}))")
        elif i in slice_map:
            desc_addr = 0x100000000 + i * 0x100000
            data_addr = 0x180000000 + i * 0x100000
            min_len = slice_map[i]
            param_data_addrs[i] = data_addr
            lines.append(f"(assert (= {pname} {bv64_const(desc_addr)}))")
            # Constrain descriptor [desc+0] == data_addr and [desc+8] >= min_len (<= 2^28)
            lines.append(
                f"(assert (= {_mem_load_bytes_le('init_mem', bv64_const(desc_addr), 8)} {bv64_const(data_addr)}))"
            )
            len_expr = _mem_load_bytes_le("init_mem", bv64_const(desc_addr + 8), 8)
            lines.append(
                f"(assert (and (bvsge {len_expr} {bv64_const(min_len)}) (bvsle {len_expr} {bv64_const(1 << 24)})))"
            )

    for asm in extra_assumptions:
        lines.append(f"(assert {asm})")

    b_u = SmtBuilder("u")
    u_mem_out: Dict[str, str] = {}
    u_trunc_out: Dict[str, str] = {}
    u_term, u_ret, u_nt = encode_mir_func(
        fn_before,
        b_u,
        param_syms,
        unroll,
        init_mem_sym="init_mem",
        mem_out=u_mem_out,
        trunc_out=u_trunc_out,
    )

    b_o = SmtBuilder("o")
    o_mem_out: Dict[str, str] = {}
    o_trunc_out: Dict[str, str] = {}
    o_term, o_ret, o_nt = encode_mir_func(
        fn_after,
        b_o,
        param_syms,
        unroll,
        init_mem_sym="init_mem",
        mem_out=o_mem_out,
        trunc_out=o_trunc_out,
    )

    lines.extend(b_u.decls)
    lines.extend(b_o.decls)

    val_conjuncts = [o_term]
    if check_ret:
        val_conjuncts.append(f"(= {u_ret} {o_ret})")

    u_final_mem = u_mem_out["mem"]
    o_final_mem = o_mem_out["mem"]
    for base_spec, nbytes in observe_regions:
        if base_spec < 64:
            base_addr = param_data_addrs[base_spec]
        else:
            base_addr = base_spec
        for k in range(nbytes):
            ak = bv64_const(base_addr + k)
            val_conjuncts.append(
                f"(= (select {u_final_mem} {ak}) (select {o_final_mem} {ak}))"
            )

    if check_trap_parity:
        u_tr = u_trunc_out.get("truncated", "false")
        o_tr = o_trunc_out.get("truncated", "false")
        if u_tr != "false":
            lines.append(f"(assert (not {u_tr}))")
        if o_tr != "false":
            lines.append(f"(assert (not {o_tr}))")
        lines.append(
            f"(assert (not (and (= {u_nt} {o_nt}) "
            f"(=> (and {u_nt} {u_term}) (and {' '.join(val_conjuncts)})))))"
        )
    else:
        eq_conjuncts = [o_nt] + val_conjuncts
        lines.append(f"(assert {u_nt})")
        lines.append(f"(assert {u_term})")
        lines.append(f"(assert (not (and {' '.join(eq_conjuncts)})))")
    lines.append("(check-sat)")
    lines.append("(get-model)")
    smt_script = "\n".join(lines) + "\n"

    proc = subprocess.run(
        [z3_bin, "-smt2", "-in"],
        input=smt_script,
        capture_output=True,
        text=True,
        timeout=30,
    )
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    first_line = out.splitlines()[0].strip() if out else ""
    if first_line == "unsat":
        return "unsat", ""
    if first_line == "sat":
        return "sat", out
    raise RuntimeError(
        f"unexpected Z3 QF_ABV response (rc={proc.returncode}): stdout={out!r} stderr={err!r}"
    )


def _run_z3_reach_query(
    z3_bin: str,
    param_syms: List[str],
    b: SmtBuilder,
    target_expr: str,
    timeout_ms: int,
    want_model: bool = True,
) -> Tuple[str, str]:
    lines: List[str] = [f"(set-option :timeout {timeout_ms})", "(set-logic QF_BV)"]
    for pname in param_syms:
        lines.append(f"(declare-const {pname} (_ BitVec 64))")
    lines.extend(b.mem_decls)
    lines.extend(b.decls)
    for asm in b.assumptions:
        lines.append(f"(assert {asm})")
    lines.append(f"(assert {target_expr})")
    lines.append("(check-sat)")
    if want_model:
        lines.append("(get-model)")
    smt_script = "\n".join(lines) + "\n"
    proc = subprocess.run(
        [z3_bin, "-smt2", "-in"],
        input=smt_script,
        capture_output=True,
        text=True,
        timeout=max(5.0, timeout_ms / 1000.0 + 5.0),
    )
    out = (proc.stdout or "").strip()
    first_line = out.splitlines()[0].strip() if out else ""
    if first_line == "unsat":
        return "unsat", ""
    if first_line == "sat":
        return "sat", out
    return "unknown", out or (proc.stderr or "").strip()


def find_dead_traps(
    fn: MirFunc,
    unroll: int = 8,
    z3_bin: Optional[str] = None,
    timeout_ms: int = 2000,
    abstract_ro_mem: bool = True,
) -> List[Dict[str, object]]:
    """Bounded-latency SMT audit of all trap/panic sites in a MIR function."""
    if z3_bin is None:
        z3_bin = find_z3()
    b = SmtBuilder("t")
    param_syms = [f"p{i}" for i in range(fn.nparams)]
    traps: List[Dict[str, str]] = []
    trunc_info: Dict[str, str] = {}
    encode_mir_func(
        fn,
        b,
        param_syms,
        unroll=unroll,
        trap_out=traps,
        abstract_ro_mem=abstract_ro_mem,
        trunc_out=trunc_info,
    )
    trunc_expr = trunc_info.get("truncated", "false")
    trunc_checked = False
    trunc_unsat = trunc_expr == "false"

    results: List[Dict[str, object]] = []
    for item in traps:
        bid = int(item["bid"])
        kind = item["kind"]
        reach_expr = item["reach"]
        st, model = _run_z3_reach_query(
            z3_bin, param_syms, b, reach_expr, timeout_ms=timeout_ms, want_model=True
        )
        if st == "unsat":
            if not trunc_unsat and not trunc_checked:
                trunc_st, _ = _run_z3_reach_query(
                    z3_bin, param_syms, b, trunc_expr, timeout_ms=timeout_ms, want_model=False
                )
                trunc_unsat = trunc_st == "unsat"
                trunc_checked = True
            status = "dead_trap_proven" if trunc_unsat else "bounded_unsat_only"
        elif st == "sat":
            status = "reachable"
        else:
            status = "unknown"
        results.append(
            {
                "bid": bid,
                "kind": kind,
                "status": status,
                "z3_result": st,
                "model": model if st == "sat" else "",
            }
        )
    return results


def dump_mir_with_env(
    xu_bin: str,
    src_path: str,
    fn_sub: str,
    opt_mode: str = "default",
    extra_env: Optional[Dict[str, str]] = None,
    xu_root: Optional[str] = None,
) -> str:
    env = os.environ.copy()
    env.pop("XUPATH", None)
    root = xu_root or env.get("XU_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(xu_bin)))
    env["XU_ROOT"] = root
    env["XU_STDLIB_ROOT"] = os.path.join(root, "src")
    env["XU_DUMP_MIR"] = fn_sub
    if extra_env:
        env.update(extra_env)

    out_bin = src_path + f".verify_{opt_mode}_{os.getpid()}"
    cmd = [xu_bin, "build"]
    if opt_mode == "no-opt":
        cmd.append("--no-opt")
    elif opt_mode == "fast":
        cmd.append("--fast")
    elif opt_mode != "default":
        raise ValueError(f"unknown opt mode: {opt_mode}")
    cmd.extend(["-o", out_bin, src_path])

    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
    try:
        if os.path.exists(out_bin):
            os.remove(out_bin)
    except OSError:
        pass
    if proc.returncode != 0:
        raise RuntimeError(
            f"xu build ({opt_mode}) failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    return proc.stdout


def dump_mir_for_mode(
    xu_bin: str, src_path: str, fn_sub: str, opt_mode: str
) -> str:
    return dump_mir_with_env(xu_bin, src_path, fn_sub, opt_mode=opt_mode)


def select_matching_func(funcs: Dict[str, MirFunc], fn_name: str) -> MirFunc:
    if fn_name in funcs:
        return funcs[fn_name]
    matches = [f for lbl, f in funcs.items() if fn_name in lbl]
    if len(matches) == 1:
        return matches[0]
    exact_suffix = [f for lbl, f in funcs.items() if lbl.endswith("_" + fn_name)]
    if len(exact_suffix) == 1:
        return exact_suffix[0]
    raise KeyError(
        f"expected unique MIR function matching '{fn_name}', found {[f.label for f in matches]}"
    )


def run_self_test() -> int:
    z3_bin = find_z3()
    sample_unopt = """
fn _xu_main_div8 params=1 scalar locals=1 temps=2
  bb0:
    t0 = load l0(x)+0
    t1 = div t0, 8
    ret t1
"""
    sample_opt = """
fn _xu_main_div8 params=1 scalar locals=1 temps=6
  bb0:
    t0 = load l0(x)+0
    t1 = shr t0, 63
    t2 = and t1, 7
    t3 = add t0, t2
    t4 = shr t3, 3
    ret t4
"""
    sample_buggy = """
fn _xu_main_div8 params=1 scalar locals=1 temps=6
  bb0:
    t0 = load l0(x)+0
    t1 = shr t0, 63
    t2 = and t1, 6
    t3 = add t0, t2
    t4 = shr t3, 3
    ret t4
"""
    fu = parse_mir_functions(sample_unopt)["_xu_main_div8"]
    fo = parse_mir_functions(sample_opt)["_xu_main_div8"]
    fb = parse_mir_functions(sample_buggy)["_xu_main_div8"]

    res_ok, _ = check_equivalence(fu, fo, unroll=8, z3_bin=z3_bin)
    if res_ok != "unsat":
        print(f"FAIL self-test valid div8 expected unsat, got {res_ok}")
        return 1
    res_bug, _ = check_equivalence(fu, fb, unroll=8, z3_bin=z3_bin)
    if res_bug != "sat":
        print(f"FAIL self-test buggy div8 expected sat, got {res_bug}")
        return 1
    sample_ret7 = """
fn _xu_main_ret7 params=1 scalar locals=1 temps=1
  bb0:
    ret 7
"""
    sample_trap7 = """
fn _xu_main_ret7 params=1 scalar locals=1 temps=2
  bb0:
    t0 = load l0(x)+0
    t1 = div 1, t0
    ret 7
"""
    f_r7 = parse_mir_functions(sample_ret7)["_xu_main_ret7"]
    f_t7 = parse_mir_functions(sample_trap7)["_xu_main_ret7"]
    res_trap, _ = check_equivalence(f_r7, f_t7, unroll=8, z3_bin=z3_bin)
    if res_trap != "sat":
        print(f"FAIL self-test introduced trap expected sat, got {res_trap}")
        return 1
    print(f"mir_smt_verify self-test PASS (z3={z3_bin}; valid=unsat, buggy=sat, trap=sat)")

    dead_trap_mir = """
fn _xu_main_dead_trap_check params=2 scalar locals=2 temps=8
  bb0:
    t0 = load l0(a)+0
    t1 = load l1(b)+0
    t2 = gt t0, t1
    br t2, bb1, bb4
  bb1:
    t3 = ge t1, 0
    br t3, bb2, bb4
  bb2:
    t4 = eq t0, 0
    br t4, bb3, bb4
  bb3:
    t5 = call _xu_runtime_core_rt_panic(1)
    ret 0
  bb4:
    ret 0
"""
    f_dead = parse_mir_functions(dead_trap_mir)["_xu_main_dead_trap_check"]
    dead_res = find_dead_traps(f_dead, unroll=8, z3_bin=z3_bin)
    if len(dead_res) != 1 or dead_res[0]["status"] != "dead_trap_proven":
        print(f"FAIL self-test dead_trap_check expected dead_trap_proven, got {dead_res}")
        return 1

    reach_trap_mir = """
fn _xu_main_reach_trap_check params=2 scalar locals=2 temps=6
  bb0:
    t0 = load l0(x)+0
    t1 = load l1(n)+0
    t2 = le t0, t1
    br t2, bb1, bb3
  bb1:
    t3 = ge t0, t1
    br t3, bb2, bb3
  bb2:
    t4 = call _xu_runtime_core_rt_panic(1)
    ret 0
  bb3:
    ret 0
"""
    f_reach = parse_mir_functions(reach_trap_mir)["_xu_main_reach_trap_check"]
    reach_res = find_dead_traps(f_reach, unroll=8, z3_bin=z3_bin)
    if len(reach_res) != 1 or reach_res[0]["status"] != "reachable":
        print(f"FAIL self-test reach_trap_check expected reachable, got {reach_res}")
        return 1

    wrap_trap_mir = """
fn _xu_main_wrap_trap_check params=2 locals=2 temps=8
  bb0:
    t0 = load l0(arr)+0
    t1 = load l1(i)+0
    t2 = ge t1, 0
    br t2, bb1, bb4
  bb1:
    t3 = add t1, 2
    t4 = load8 [t0+8]
    t5 = lt t3, t4
    br t5, bb2, bb4
  bb2:
    t6 = ge t1, t4 ; bounds
    br t6, bb3, bb4
  bb3:
    t7 = call _xu_runtime_core_rt_panic(1)
    ret 0
  bb4:
    ret 0
"""
    f_wrap = parse_mir_functions(wrap_trap_mir)["_xu_main_wrap_trap_check"]
    wrap_res = find_dead_traps(f_wrap, unroll=8, z3_bin=z3_bin)
    if len(wrap_res) != 1 or wrap_res[0]["status"] != "reachable":
        print(f"FAIL self-test wrap_trap_check expected reachable (INT64_MAX wrap), got {wrap_res}")
        return 1

    print("mir_smt_verify dead-trap probe self-test PASS (dead=unsat, reach=sat, int64_wrap=sat)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify MIR optimization equivalence via Z3 QF_BV / QF_ABV.")
    ap.add_argument("--self-test", action="store_true", help="Run built-in Z3 QF_BV sanity checks")
    ap.add_argument("--find-dead-traps", action="store_true", help="Audit trap/panic reachability with Z3")
    ap.add_argument("--pass", dest="single_pass", choices=tuple(PASS_DISABLE_ENV.keys()), help="Verify a single high-risk optimization pass A/B")
    ap.add_argument("--timeout-ms", type=int, default=2000, help="Per-query Z3 timeout in ms (default 2000)")
    ap.add_argument("--json", action="store_true", help="Emit JSON report (with --find-dead-traps)")
    ap.add_argument("--xu", help="Path to xu compiler binary")
    ap.add_argument("--src", help="Path to .xu source file")
    ap.add_argument("--fn", help="Function name substring to verify")
    ap.add_argument("--opt", choices=("no-opt", "default", "fast"), default="default")
    ap.add_argument("--unroll", type=int, default=8)
    args = ap.parse_args()

    if args.self_test:
        return run_self_test()

    if not args.xu or not args.src or not args.fn:
        ap.error("--xu, --src, and --fn are required unless --self-test is set")

    if args.find_dead_traps:
        mir_dump = dump_mir_for_mode(args.xu, args.src, args.fn, args.opt)
        f_target = select_matching_func(parse_mir_functions(mir_dump), args.fn)
        traps = find_dead_traps(f_target, unroll=args.unroll, timeout_ms=args.timeout_ms)
        if args.json:
            print(json.dumps({"fn": f_target.label, "opt": args.opt, "traps": traps}, indent=2))
        else:
            print(f"TRAP_AUDIT {f_target.label} ({args.opt}): {len(traps)} trap site(s)")
            for t in traps:
                print(f"  bb{t['bid']} [{t['kind']}]: {t['status']}")
        return 0

    if args.single_pass:
        before_dump = dump_mir_with_env(
            args.xu, args.src, args.fn, opt_mode="default", extra_env=PASS_DISABLE_ENV[args.single_pass]
        )
        after_dump = dump_mir_with_env(args.xu, args.src, args.fn, opt_mode="default")
        fb = select_matching_func(parse_mir_functions(before_dump), args.fn)
        fa = select_matching_func(parse_mir_functions(after_dump), args.fn)
        status, model = check_equivalence(fb, fa, unroll=args.unroll)
        if status == "unsat":
            print(f"PASS {fb.label} (pass:{args.single_pass} on == off, unsat)")
            return 0
        print(f"FAIL {fb.label} (pass:{args.single_pass} on != off, sat counterexample):\n{model}")
        return 1

    if args.opt == "no-opt":
        ap.error("--opt cannot be no-opt when comparing against no-opt")

    unopt_dump = dump_mir_for_mode(args.xu, args.src, args.fn, "no-opt")
    opt_dump = dump_mir_for_mode(args.xu, args.src, args.fn, args.opt)
    fu = select_matching_func(parse_mir_functions(unopt_dump), args.fn)
    fo = select_matching_func(parse_mir_functions(opt_dump), args.fn)
    status, model = check_equivalence(fu, fo, unroll=args.unroll)
    if status == "unsat":
        print(f"PASS {fu.label} ({args.opt} == no-opt, unsat)")
        return 0
    print(f"FAIL {fu.label} ({args.opt} != no-opt, sat counterexample):\n{model}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
