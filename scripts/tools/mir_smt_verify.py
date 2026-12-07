#!/usr/bin/env python3
"""Offline Python + Z3 (QF_BV) formal equivalence verifier for Xu scalar MIR.

Compares unoptimized (`--no-opt`) MIR against optimized (`default` or `--fast`) MIR
dumped via `XU_DUMP_MIR=<fn>`, encodes 64-bit bitvector semantics (including signed
`mulh`/`mulhu`, `opt_divc`, `select`, `shl`/`shr`, bitwise/arithmetic ops, and
bounded loop unrolling up to `--unroll K`), and invokes `/opt/homebrew/bin/z3`
(or `z3` on PATH) with `(set-logic QF_BV)`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


DEFAULT_Z3_PATH = "/opt/homebrew/bin/z3"
INT64_MIN_S = -(1 << 63)
BV64_ZERO = "#x0000000000000000"
BV64_ONE = "#x0000000000000001"
BV64_INT_MIN = "#x8000000000000000"
BV64_NEG_ONE = "#xffffffffffffffff"
BV64_MASK_63 = "#x000000000000003f"
BV32_MASK_31 = "#x0000001f"


@dataclass
class MirInstr:
    op: str
    dst: Optional[int] = None
    args: Tuple[str, ...] = ()
    local: Optional[Tuple[int, int]] = None  # (local_id, word_offset)
    val: Optional[str] = None
    madd_raw: Optional[Tuple[int, int, int, int]] = None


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
SELECT_RE = re.compile(r"^t(\d+)\s*=\s*select\s+(\S+),\s*(\S+),\s*(\S+)\s*$")
BIN_RE = re.compile(r"^t(\d+)\s*=\s*([a-z0-9_]+)\s+(\S+),\s*(\S+)(?:\s*;.*)?\s*$")
UN_RE = re.compile(r"^t(\d+)\s*=\s*un(\d+)\s+(\S+)\s*$")
COPY_RE = re.compile(r"^t(\d+)\s*=\s*(\S+)\s*$")
KIND_RE = re.compile(r"^kind(\d+)\s+a=(-?\d+)\s+b=(-?\d+)\s+c=(-?\d+)\s+d=(-?\d+)\s*$")
CALL_RE = re.compile(r"^t(\d+)(?:,\s*t(\d+))?\s*=\s*call\s+(\S+)\(([^)]*)\)\s*$")
BR_RE = re.compile(r"^br\s+(\S+),\s*bb(\d+),\s*bb(\d+)\s*$")
JUMP_RE = re.compile(r"^jump\s+bb(\d+)\s*$")
RET_RE = re.compile(r"^ret\s+(\S+)\s*$")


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
        elif m := SELECT_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op="select",
                    dst=int(m.group(1)),
                    args=(m.group(2), m.group(3), m.group(4)),
                )
            )
        elif m := BIN_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(
                    op=m.group(2),
                    dst=int(m.group(1)),
                    args=(m.group(3), m.group(4)),
                )
            )
        elif m := UN_RE.match(line):
            raise ValueError(f"unsupported unary op un{m.group(2)} in scalar MIR: {line}")
        elif m := CALL_RE.match(line):
            callee = m.group(3)
            if callee == "_xu_runtime_core_rt_panic":
                cur_bb.instrs.append(
                    MirInstr(op="trap", dst=int(m.group(1)), val=m.group(4))
                )
            else:
                raise ValueError(f"unsupported call in scalar MIR: {line}")
        elif m := COPY_RE.match(line):
            cur_bb.instrs.append(
                MirInstr(op="copy", dst=int(m.group(1)), val=m.group(2))
            )
        elif m := KIND_RE.match(line):
            kind = int(m.group(1))
            if kind in (56, 57):
                cur_bb.instrs.append(
                    MirInstr(
                        op="madd" if kind == 56 else "msub",
                        dst=int(m.group(2)),
                        madd_raw=(
                            int(m.group(2)),
                            int(m.group(3)),
                            int(m.group(4)),
                            int(m.group(5)),
                        ),
                    )
                )
            else:
                raise ValueError(f"unsupported scalar MIR instruction kind{kind}: {line}")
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
        self._id = 0

    def let_bv(self, expr: str, hint: str = "v") -> str:
        self._id += 1
        name = f"{self.prefix}_{hint}_{self._id}"
        self.decls.append(f"(define-fun {name} () (_ BitVec 64) {expr})")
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


def encode_mir_func(
    fn: MirFunc, b: SmtBuilder, param_syms: List[str], unroll: int
) -> Tuple[str, str, str]:
    """Encode MIR function execution up to `unroll` back-edge iterations.

    Returns `(terminated_bool, ret_bv64, non_trap_bool)`.
    """
    rpo, back_edges = compute_rpo_and_backedges(fn)
    has_loops = len(back_edges) > 0
    rounds = (unroll + 1) if has_loops else 1

    init_locals: Dict[Tuple[int, int], str] = {
        (i, 0): param_syms[i] for i in range(fn.nparams)
    }

    def merge_state(
        dst_reach: str,
        dst_locals: Dict[Tuple[int, int], str],
        dst_temps: Dict[int, str],
        dst_nt: str,
        src_reach: str,
        src_locals: Dict[Tuple[int, int], str],
        src_temps: Dict[int, str],
        src_nt: str,
    ) -> Tuple[str, Dict[Tuple[int, int], str], Dict[int, str], str]:
        if src_reach == "false":
            return dst_reach, dst_locals, dst_temps, dst_nt
        if dst_reach == "false":
            return src_reach, dict(src_locals), dict(src_temps), src_nt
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
        return new_reach, merged_locs, merged_temps, new_nt

    def eval_val(token: str, temps: Dict[int, str]) -> str:
        if token.startswith("t") and token[1:].isdigit():
            tid = int(token[1:])
            if tid not in temps:
                raise ValueError(f"use of undefined temp t{tid} in {fn.label}")
            return temps[tid]
        return bv64_const(int(token))

    def eval_bin(op: str, lhs: str, rhs: str, reach: str) -> Tuple[str, str]:
        # Returns (result_bv64, step_non_trap_bool)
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
        else:
            raise ValueError(f"unsupported scalar MIR binop '{op}' in {fn.label}")
        return b.let_bv(expr, op), nt

    cur_round_in: Dict[int, Tuple[str, Dict[Tuple[int, int], str], Dict[int, str], str]] = {
        0: ("true", init_locals, {}, "true")
    }
    ret_cond = "false"
    ret_val = BV64_ZERO
    total_nt = "true"

    for rnd in range(rounds):
        in_states: Dict[int, Tuple[str, Dict[Tuple[int, int], str], Dict[int, str], str]] = dict(
            cur_round_in
        )
        next_round_in: Dict[int, Tuple[str, Dict[Tuple[int, int], str], Dict[int, str], str]] = {}

        for bid in rpo:
            if bid not in in_states:
                continue
            reach, locs, temps, bb_nt = in_states[bid]
            if reach == "false":
                continue
            locs = dict(locs)
            temps = dict(temps)
            bb = fn.blocks[bid]

            for ins in bb.instrs:
                if ins.op == "nop":
                    continue
                elif ins.op == "trap":
                    bb_nt = b.smt_and(bb_nt, b.smt_not(reach))
                    reach = "false"
                    break
                elif ins.op == "load":
                    assert ins.dst is not None and ins.local is not None
                    temps[ins.dst] = locs.get(ins.local, BV64_ZERO)
                elif ins.op == "store":
                    assert ins.local is not None and ins.val is not None
                    locs[ins.local] = eval_val(ins.val, temps)
                elif ins.op == "copy":
                    assert ins.dst is not None and ins.val is not None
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
                    if b_id not in temps or c_id not in temps or d_id not in temps:
                        raise ValueError(
                            f"madd/msub with const operands cannot be decoded from text dump in {fn.label}"
                        )
                    prod = b.let_bv(f"(bvmul {temps[b_id]} {temps[c_id]})", "mul")
                    if ins.op == "madd":
                        temps[ins.dst] = b.let_bv(f"(bvadd {temps[d_id]} {prod})", "madd")
                    else:
                        temps[ins.dst] = b.let_bv(f"(bvsub {temps[d_id]} {prod})", "msub")
                else:
                    assert ins.dst is not None
                    lhs = eval_val(ins.args[0], temps)
                    rhs = eval_val(ins.args[1], temps)
                    res, step_nt = eval_bin(ins.op, lhs, rhs, reach)
                    temps[ins.dst] = res
                    bb_nt = b.smt_and(bb_nt, step_nt)

            if reach == "false":
                total_nt = b.smt_and(total_nt, bb_nt)
                continue
            if bb.term_op == "ret":
                rv = eval_val(bb.term_args[0], temps)
                ret_cond = b.smt_or(ret_cond, reach)
                ret_val = b.ite_bv(reach, rv, ret_val)
                total_nt = b.smt_and(total_nt, bb_nt)
            elif bb.term_op == "jump":
                tgt = int(bb.term_args[0])
                target_map = next_round_in if (bid, tgt) in back_edges else in_states
                d_r, d_l, d_t, d_nt = target_map.get(tgt, ("false", {}, {}, "true"))
                target_map[tgt] = merge_state(d_r, d_l, d_t, d_nt, reach, locs, temps, bb_nt)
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
                    d_r, d_l, d_t, d_nt = target_map.get(edge_bb, ("false", {}, {}, "true"))
                    target_map[edge_bb] = merge_state(
                        d_r, d_l, d_t, d_nt, edge_reach, locs, temps, bb_nt
                    )
            else:
                raise ValueError(f"unsupported terminator {bb.term_op} in bb{bid} of {fn.label}")

        cur_round_in = next_round_in
        if not cur_round_in:
            break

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


def dump_mir_for_mode(
    xu_bin: str, src_path: str, fn_sub: str, opt_mode: str
) -> str:
    env = os.environ.copy()
    env.pop("XUPATH", None)
    root = os.path.dirname(os.path.dirname(os.path.abspath(xu_bin)))
    env["XU_ROOT"] = root
    env["XU_STDLIB_ROOT"] = os.path.join(root, "src")
    env["XU_DUMP_MIR"] = fn_sub

    out_bin = src_path + f".verify_{opt_mode}.out"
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
    res_bug, model = check_equivalence(fu, fb, unroll=8, z3_bin=z3_bin)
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
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify scalar MIR optimization equivalence via Z3 QF_BV.")
    ap.add_argument("--self-test", action="store_true", help="Run built-in Z3 QF_BV sanity checks")
    ap.add_argument("--xu", help="Path to xu compiler binary")
    ap.add_argument("--src", help="Path to .xu source file")
    ap.add_argument("--fn", help="Function name substring to verify")
    ap.add_argument("--opt", choices=("default", "fast"), default="default")
    ap.add_argument("--unroll", type=int, default=8)
    args = ap.parse_args()

    if args.self_test:
        return run_self_test()

    if not args.xu or not args.src or not args.fn:
        ap.error("--xu, --src, and --fn are required unless --self-test is set")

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
