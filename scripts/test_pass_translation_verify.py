#!/usr/bin/env python3
"""Pillar 1 verification: Single-Pass MIR Translation Validation (In-Compiler + Z3 QF_ABV).

Verifies two complementary layers guarding Xu's highest-risk optimization passes
(`.sret` constant/VRP propagation, R58/R59 bit-width narrowing, look-ahead SLP
`opt_slp_la.xu`, and `opt_licm.xu`):
  1. In-compiler `xu/opt` per-pass translation validator (`opt_pass_tv.xu` wired
     alongside `XU_VERIFY_MIR=1`), tested on valid IR transformations AND 5 seeded
     silent-miscompilation faults (`.sret` branch poisoning, `.sret` self-alias,
     narrowing constant truncation overflow & offset misalignment, SLP in-place
     store->vload128 RAW overlap, and LICM speculative trapping div hoist).
  2. Offline Z3 `QF_ABV` / `QF_BV` bit-exact single-pass translation equivalence
     prover (`scripts/tools/mir_smt_verify.py`) proving `UNSAT` on real compiled
     Xu functions before/after each pass AND returning `SAT` counterexamples on
     4 seeded miscompilations.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "scripts" / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import mir_smt_verify as msv  # noqa: E402


IN_COMPILER_TV_HARNESS_XU = r"""@main
#xu/mir
#xu/opt

fn add_local(f $&mir.MFn, name string, nslots int) int {
    id := f.locals.len
    f.locals.push(1)
    f.locals_nslots.push(nslots)
    f.locals_owning.push(false)
    f.local_names.push(name)
    << id
}

fn add_block(f $&mir.MFn, tk int, ta int, tb int, tc int) int {
    bi := f.blocks.len
    $b := mir.mblock_new()
    b.tkind = tk
    b.ta = ta
    b.tb = tb
    b.tc = tc
    f.blocks.push(b)
    << bi
}

fn push_marg(f $&mir.MFn, v int, nxt int) int {
    idx := f.margs.len
    f.margs.push(mir.MArg{v: v, next: nxt})
    << idx
}

// Test 1: .sret valid multi-return constant vs .sret branch poisoning & self-alias
fn test_sret_tv() {
    // Build callee `mk_pair(.sret, cond)`:
    //   bb0: t0 = load l0(.sret)+0; t1 = load l1(cond)+0; br t1, bb1, bb2
    //   bb1: store8 [t0+0], 42; ret -1
    //   bb2: store8 [t0+0], 42; ret -1   (valid universal 42)
    $g := mir.mfn_new("mk_pair", "_xu_t_mk_pair")
    _ := add_local($&g, ".sret", 1)
    _ := add_local($&g, "cond", 1)
    g.nparams = 2
    t_sr := mir.alloc_temp($&g)
    t_cd := mir.alloc_temp($&g)
    c42_g := mir.alloc_const($&g, 42)
    c99_g := mir.alloc_const($&g, 99)
    _ := add_block($&g, mir.TKIND_BRANCH, t_cd, 1, 2)
    _ := add_block($&g, mir.TKIND_RETURN, -1, -1, -1)
    _ := add_block($&g, mir.TKIND_RETURN, -1, -1, -1)

    $ld0 := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ld0.a = t_sr
    ld0.b = 0
    ld0.c = 0
    _ := mir.emit_to_bb($&g, 0, ld0)

    $ld1 := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ld1.a = t_cd
    ld1.b = 1
    ld1.c = 0
    _ := mir.emit_to_bb($&g, 0, ld1)

    $st1 := mir.minstr_new(mir.MI_STORE_PTR)
    st1.a = t_sr
    st1.b = c42_g
    st1.c = 0
    st1.d = 8
    _ := mir.emit_to_bb($&g, 1, st1)

    $st2 := mir.minstr_new(mir.MI_STORE_PTR)
    st2.a = t_sr
    st2.b = c42_g
    st2.c = 0
    st2.d = 8
    st2_ii := mir.emit_to_bb($&g, 2, st2)

    // Caller `caller(c)`:
    //   l0 = param c, l1 = out_box (2 slots)
    //   t0 = addr l1; t1 = load l0+0; t2 = call _xu_t_mk_pair(t0, t1); t3 = load8 [t0+0]; ret t3
    $f := mir.mfn_new("caller", "_xu_t_caller")
    _ := add_local($&f, "c", 1)
    _ := add_local($&f, "box", 2)
    f.nparams = 1
    tf_addr := mir.alloc_temp($&f)
    tf_c := mir.alloc_temp($&f)
    tf_call := mir.alloc_temp($&f)
    tf_out := mir.alloc_temp($&f)
    c42_f := mir.alloc_const($&f, 42)
    _ := add_block($&f, mir.TKIND_RETURN, tf_out, -1, -1)

    $ia := mir.minstr_new(mir.MI_ADDR)
    ia.a = tf_addr
    ia.b = 1
    ia.c = 0
    _ := mir.emit_to_bb($&f, 0, ia)

    $ilc := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ilc.a = tf_c
    ilc.b = 0
    ilc.c = 0
    _ := mir.emit_to_bb($&f, 0, ilc)

    ma1 := push_marg($&f, tf_c, -1)
    ma0 := push_marg($&f, tf_addr, ma1)
    $ic := mir.minstr_new(mir.MI_CALL)
    ic.a = tf_call
    ic.c = ma0
    ic.sym = mir.mfn_intern_sval_str($&f, "_xu_t_mk_pair")
    _ := mir.emit_to_bb($&f, 0, ic)

    $ild := mir.minstr_new(mir.MI_LOAD_PTR)
    ild.a = tf_out
    ild.b = tf_addr
    ild.c = 0
    ild.d = 8
    ld_ii := mir.emit_to_bb($&f, 0, ild)

    $u := mir.mir_new()
    _ := u.add_fn(g)
    _ := u.add_fn(f)

    snap := opt.tv_snap_sret_unit(&u)
    // Simulate valid .sret fold: t3 = 42
    u.fns[1].instrs[ld_ii].kind = mir.MI_COPY
    u.fns[1].instrs[ld_ii].b = c42_f
    u.fns[1].instrs[ld_ii].c = -1
    u.fns[1].instrs[ld_ii].d = -1
    ch := [false, true]
    $errs_ok := []string{}
    assert(opt.tv_verify_sret_unit(&u, &snap, &ch, $&errs_ok))
    assert(errs_ok.len == 0)

    // Fault 1A: Poison callee branch bb2 so it stores 99 instead of 42!
    u.fns[0].instrs[st2_ii].b = c99_g
    $errs_poison := []string{}
    assert(!opt.tv_verify_sret_unit(&u, &snap, &ch, $&errs_poison))
    assert(errs_poison.len > 0)

    // Restore universal 42, then Fault 1B: alias .sret arg0 with arg1 (`mk_pair(&box, &box)`)!
    u.fns[0].instrs[st2_ii].b = c42_g
    u.fns[1].margs[ma1].v = tf_addr
    $errs_alias := []string{}
    assert(!opt.tv_verify_sret_unit(&u, &snap, &ch, $&errs_alias))
    assert(errs_alias.len > 0)
    println("PASS_TV_SRET")
}

// Test 2: R58/R59 Narrowing valid u8/u16 vs constant truncation overflow & misaligned offset
fn test_narrow_tv() {
    $f := mir.mfn_new("nar_fn", "_xu_t_nar_fn")
    _ := add_local($&f, "p", 1)
    f.nparams = 1
    t_p := mir.alloc_temp($&f)
    t_v := mir.alloc_temp($&f)
    c200 := mir.alloc_const($&f, 200)
    c300 := mir.alloc_const($&f, 300)
    _ := add_block($&f, mir.TKIND_RETURN, t_v, -1, -1)

    $lp := mir.minstr_new(mir.MI_LOAD_LOCAL)
    lp.a = t_p
    lp.b = 0
    lp.c = 0
    _ := mir.emit_to_bb($&f, 0, lp)

    $st := mir.minstr_new(mir.MI_STORE_PTR)
    st.a = t_p
    st.b = c200
    st.c = 0
    st.d = 8
    st_ii := mir.emit_to_bb($&f, 0, st)

    $ld := mir.minstr_new(mir.MI_LOAD_PTR)
    ld.a = t_v
    ld.b = t_p
    ld.c = 16
    ld.d = 8
    ld_ii := mir.emit_to_bb($&f, 0, ld)

    $u := mir.mir_new()
    _ := u.add_fn(f)
    snap := opt.tv_snap_narrow_unit(&u)

    // Valid narrowing 8 -> u16 (d=2): offset 16 -> (16>>3)*2 = 4, val 200 fits [0, 65535]
    u.fns[0].instrs[st_ii].d = 2
    u.fns[0].instrs[ld_ii].d = 2
    u.fns[0].instrs[ld_ii].c = 4
    ch := [true]
    $errs_ok := []string{}
    assert(opt.tv_verify_narrow_unit(&u, &snap, &ch, $&errs_ok))

    // Fault 2A: Narrow to u8 (d=1) with constant 300 -> truncation overflow (300 > 255)!
    u.fns[0].instrs[st_ii].d = 1
    u.fns[0].instrs[st_ii].b = c300
    u.fns[0].instrs[ld_ii].d = 1
    u.fns[0].instrs[ld_ii].c = 2
    $errs_ovf := []string{}
    assert(!opt.tv_verify_narrow_unit(&u, &snap, &ch, $&errs_ovf))
    assert(errs_ovf.len > 0)

    // Fault 2B: Valid constant 200 for u16 (d=2), but misaligned byte offset c=3!
    u.fns[0].instrs[st_ii].d = 2
    u.fns[0].instrs[st_ii].b = c200
    u.fns[0].instrs[ld_ii].d = 2
    u.fns[0].instrs[ld_ii].c = 3
    $errs_align := []string{}
    assert(!opt.tv_verify_narrow_unit(&u, &snap, &ch, $&errs_align))
    assert(errs_align.len > 0)
    println("PASS_TV_NARROW")
}

// Test 3: Look-Ahead SLP valid 128-bit load/store vs overlapping scalar store -> vload128 RAW hazard
fn test_slp_tv() {
    $f := mir.mfn_new("slp_fn", "_xu_t_slp_fn")
    _ := add_local($&f, "src", 1)
    _ := add_local($&f, "dst", 1)
    f.nparams = 2
    t_src := mir.alloc_temp($&f)
    t_dst := mir.alloc_temp($&f)
    c42 := mir.alloc_const($&f, 42)
    c0 := mir.alloc_const($&f, 0)
    _ := add_block($&f, mir.TKIND_RETURN, c0, -1, -1)

    $ls := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ls.a = t_src
    ls.b = 0
    ls.c = 0
    _ := mir.emit_to_bb($&f, 0, ls)

    $ld := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ld.a = t_dst
    ld.b = 1
    ld.c = 0
    _ := mir.emit_to_bb($&f, 0, ld)

    // Preceding scalar store4 [t_src + 4], 42 and 4x4=16B stores on t_dst
    $st_haz := mir.minstr_new(mir.MI_STORE_PTR)
    st_haz.a = t_src
    st_haz.b = c42
    st_haz.c = 4
    st_haz.d = 4
    _ := mir.emit_to_bb($&f, 0, st_haz)

    for k in 0:4 {
        $sd := mir.minstr_new(mir.MI_STORE_PTR)
        sd.a = t_dst
        sd.b = c42
        sd.c = k * 4
        sd.d = 4
        _ := mir.emit_to_bb($&f, 0, sd)
    }

    snap := opt.tv_snap_slp_fn(&f)

    // Fault 3: Append a new SLP MI_VLOAD128 reading [t_src + 0..16) AFTER scalar store4 [t_src + 4]!
    tv := mir.alloc_temp($&f)
    f.temps[tv] = 3
    $vl := mir.minstr_new(mir.MI_VLOAD128)
    vl.a = tv
    vl.b = t_src
    vl.c = 0
    vl.d = 0
    _ := mir.emit_to_bb($&f, 0, vl)

    $errs_raw := []string{}
    assert(!opt.tv_verify_slp_fn(&f, &snap, true, $&errs_raw))
    assert(errs_raw.len > 0)
    println("PASS_TV_SLP")
}

// Test 4: LICM valid non-zero const div hoist vs speculative dynamic div trap hoist
fn test_licm_tv() {
    // bb0 (preheader): t_n = load l0+0; t_a = load l1+0; t_d = load l2+0; jump bb1
    // bb1 (loop header): br t_n, bb2, bb3
    // bb2 (loop body): t_q = div t_a, t_d; jump bb1
    // bb3 (exit): ret 0
    $f := mir.mfn_new("licm_fn", "_xu_t_licm_fn")
    _ := add_local($&f, "n", 1)
    _ := add_local($&f, "a", 1)
    _ := add_local($&f, "d", 1)
    f.nparams = 3
    t_n := mir.alloc_temp($&f)
    t_a := mir.alloc_temp($&f)
    t_d := mir.alloc_temp($&f)
    t_q := mir.alloc_temp($&f)
    c0 := mir.alloc_const($&f, 0)
    c8 := mir.alloc_const($&f, 8)

    _ := add_block($&f, mir.TKIND_JUMP, 1, -1, -1)
    _ := add_block($&f, mir.TKIND_BRANCH, t_n, 2, 3)
    _ := add_block($&f, mir.TKIND_JUMP, 1, -1, -1)
    _ := add_block($&f, mir.TKIND_RETURN, c0, -1, -1)

    $ln := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ln.a = t_n
    ln.b = 0
    ln.c = 0
    _ := mir.emit_to_bb($&f, 0, ln)

    $la := mir.minstr_new(mir.MI_LOAD_LOCAL)
    la.a = t_a
    la.b = 1
    la.c = 0
    _ := mir.emit_to_bb($&f, 0, la)

    $ld := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ld.a = t_d
    ld.b = 2
    ld.c = 0
    _ := mir.emit_to_bb($&f, 0, ld)

    $idiv := mir.minstr_new(mir.MI_BIN)
    idiv.a = t_q
    idiv.b = mir.BIN_DIV
    idiv.c = t_a
    idiv.d = t_d
    div_ii := mir.emit_to_bb($&f, 2, idiv)

    snap := opt.tv_snap_licm_fn(&f)

    // Fault 4: Speculatively hoist dynamic division `t_q = div t_a, t_d` from loop bb2 to preheader bb0!
    assert(mir.mir_detach_instr($&f, 2, div_ii))
    mir.mir_append_instr($&f, 0, div_ii)
    $errs_div := []string{}
    assert(!opt.tv_verify_licm_fn(&f, &snap, $&errs_div))
    assert(errs_div.len > 0)

    // Valid LICM hoist: constant non-zero divisor `8` (`!= 0 && != -1`) is safe to hoist!
    f.instrs[div_ii].d = c8
    $errs_ok := []string{}
    assert(opt.tv_verify_licm_fn(&f, &snap, $&errs_ok))
    assert(errs_ok.len == 0)
    println("PASS_TV_LICM")
}

fn build_bce_sample(guard_mode int) mir.MFn {
    // guard_mode: 0 = valid (0 <= idx < len), 1 = off-by-one (0 <= idx <= len),
    //             2 = missing lower (idx < len), 3 = signed wrap (0 <= idx && idx + 2 < len)
    // bb0: load s, idx, len; check nonneg (except mode 2) -> bb1 else bb5 (ret -1)
    // bb1: check upper -> bb2 (bounds check) else bb5
    // bb2: full bounds check `lt(idx, 0) | ge(idx, len)` -> bb3 (panic) else bb4 (elem load)
    $f := mir.mfn_new("bce_fn", "_xu_t_bce_fn")
    _ := add_local($&f, "s", 1)
    _ := add_local($&f, "idx", 1)
    f.nparams = 2
    t_s := mir.alloc_temp($&f)
    t_i := mir.alloc_temp($&f)
    t_len := mir.alloc_temp($&f)
    t_g0 := mir.alloc_temp($&f)
    t_ip2 := mir.alloc_temp($&f)
    t_g1 := mir.alloc_temp($&f)
    t_lt := mir.alloc_temp($&f)
    t_ge := mir.alloc_temp($&f)
    t_or := mir.alloc_temp($&f)
    t_p := mir.alloc_temp($&f)
    t_dp := mir.alloc_temp($&f)
    t_off := mir.alloc_temp($&f)
    t_ep := mir.alloc_temp($&f)
    t_el := mir.alloc_temp($&f)
    c0 := mir.alloc_const($&f, 0)
    c2 := mir.alloc_const($&f, 2)
    c3 := mir.alloc_const($&f, 3)
    cm1 := mir.alloc_const($&f, -1)

    _ := add_block($&f, mir.TKIND_BRANCH, t_g0, 1, 5)
    _ := add_block($&f, mir.TKIND_BRANCH, t_g1, 2, 5)
    _ := add_block($&f, mir.TKIND_BRANCH, t_or, 3, 4)
    _ := add_block($&f, mir.TKIND_RETURN, c0, -1, -1)
    _ := add_block($&f, mir.TKIND_RETURN, t_el, -1, -1)
    _ := add_block($&f, mir.TKIND_RETURN, cm1, -1, -1)

    $ls := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ls.a = t_s  ls.b = 0  ls.c = 0
    _ := mir.emit_to_bb($&f, 0, ls)
    $li := mir.minstr_new(mir.MI_LOAD_LOCAL)
    li.a = t_i  li.b = 1  li.c = 0
    _ := mir.emit_to_bb($&f, 0, li)
    $ll := mir.minstr_new(mir.MI_LOAD_PTR)
    ll.a = t_len  ll.b = t_s  ll.c = 8  ll.d = 8
    _ := mir.emit_to_bb($&f, 0, ll)
    if guard_mode == 2 {
        $cp1 := mir.minstr_new(mir.MI_COPY)
        cp1.a = t_g0  cp1.b = mir.alloc_const($&f, 1)
        _ := mir.emit_to_bb($&f, 0, cp1)
    } else {
        $ige := mir.minstr_new(mir.MI_BIN)
        ige.a = t_g0  ige.b = mir.BIN_GE  ige.c = t_i  ige.d = c0
        _ := mir.emit_to_bb($&f, 0, ige)
    }

    if guard_mode == 3 {
        $iadd := mir.minstr_new(mir.MI_BIN)
        iadd.a = t_ip2  iadd.b = mir.BIN_ADD  iadd.c = t_i  iadd.d = c2
        _ := mir.emit_to_bb($&f, 1, iadd)
        $ilt := mir.minstr_new(mir.MI_BIN)
        ilt.a = t_g1  ilt.b = mir.BIN_LT  ilt.c = t_ip2  ilt.d = t_len
        _ := mir.emit_to_bb($&f, 1, ilt)
    } else {
        $iu := mir.minstr_new(mir.MI_BIN)
        iu.a = t_g1
        if guard_mode == 1 { iu.b = mir.BIN_LE } else { iu.b = mir.BIN_LT }
        iu.c = t_i  iu.d = t_len
        _ := mir.emit_to_bb($&f, 1, iu)
    }

    $blt := mir.minstr_new(mir.MI_BIN)
    blt.a = t_lt  blt.b = mir.BIN_LT  blt.c = t_i  blt.d = c0
    _ := mir.emit_to_bb($&f, 2, blt)
    $bge := mir.minstr_new(mir.MI_BIN)
    bge.a = t_ge  bge.b = mir.BIN_GE  bge.c = t_i  bge.d = t_len
    _ := mir.emit_to_bb($&f, 2, bge)
    $bor := mir.minstr_new(mir.MI_BIN)
    bor.a = t_or  bor.b = mir.BIN_OR  bor.c = t_lt  bor.d = t_ge
    bor.sym = mir.mfn_intern_sval_str($&f, "bounds")
    _ := mir.emit_to_bb($&f, 2, bor)

    mp := push_marg($&f, t_i, -1)
    $icp := mir.minstr_new(mir.MI_CALL)
    icp.a = t_p  icp.c = mp
    icp.sym = mir.mfn_intern_sval_str($&f, "_xu_runtime_core_index_panic")
    _ := mir.emit_to_bb($&f, 3, icp)

    $ldp := mir.minstr_new(mir.MI_LOAD_PTR)
    ldp.a = t_dp  ldp.b = t_s  ldp.c = 0  ldp.d = 8
    _ := mir.emit_to_bb($&f, 4, ldp)
    $ish := mir.minstr_new(mir.MI_BIN)
    ish.a = t_off  ish.b = mir.BIN_SHL  ish.c = t_i  ish.d = c3
    _ := mir.emit_to_bb($&f, 4, ish)
    $iep := mir.minstr_new(mir.MI_BIN)
    iep.a = t_ep  iep.b = mir.BIN_ADD  iep.c = t_dp  iep.d = t_off
    _ := mir.emit_to_bb($&f, 4, iep)
    $lel := mir.minstr_new(mir.MI_LOAD_PTR)
    lel.a = t_el  lel.b = t_ep  lel.c = 0  lel.d = 8
    _ := mir.emit_to_bb($&f, 4, lel)
    << f
}

// Test 5: GVN/VRP BCE valid guard vs off-by-one, missing-nonneg, and INT64_MAX wrap faults
fn test_bce_tv() {
    // 5.0 Valid BCE (`0 <= idx < s.len` -> jump bb4)
    $f_ok := build_bce_sample(0)
    snap_ok := opt.tv_snap_gvn_bce_fn(&f_ok)
    f_ok.blocks[2].tkind = mir.TKIND_JUMP
    f_ok.blocks[2].ta = 4
    $errs_ok := []string{}
    assert(opt.tv_verify_gvn_bce_fn(&f_ok, &snap_ok, $&errs_ok))
    assert(errs_ok.len == 0)

    // Fault 5A: Off-by-one (`0 <= idx <= s.len` unsoundly folds bounds check -> caught on idx=1,len=1)
    $f_obo := build_bce_sample(1)
    snap_obo := opt.tv_snap_gvn_bce_fn(&f_obo)
    f_obo.blocks[2].tkind = mir.TKIND_JUMP
    f_obo.blocks[2].ta = 4
    $errs_obo := []string{}
    assert(!opt.tv_verify_gvn_bce_fn(&f_obo, &snap_obo, $&errs_obo))
    assert(errs_obo.len > 0)

    // Fault 5B: Missing non-negative guard (`idx < s.len` unsoundly folds bounds check -> caught on idx=-1,len=1)
    $f_neg := build_bce_sample(2)
    snap_neg := opt.tv_snap_gvn_bce_fn(&f_neg)
    f_neg.blocks[2].tkind = mir.TKIND_JUMP
    f_neg.blocks[2].ta = 4
    $errs_neg := []string{}
    assert(!opt.tv_verify_gvn_bce_fn(&f_neg, &snap_neg, $&errs_neg))
    assert(errs_neg.len > 0)

    // Fault 5C: INT64_MAX wrap (`idx >= 0 && idx + 2 < s.len` unsoundly folds bounds check -> caught on INT64_MAX)
    $f_wrap := build_bce_sample(3)
    snap_wrap := opt.tv_snap_gvn_bce_fn(&f_wrap)
    f_wrap.blocks[2].tkind = mir.TKIND_JUMP
    f_wrap.blocks[2].ta = 4
    $errs_wrap := []string{}
    assert(!opt.tv_verify_gvn_bce_fn(&f_wrap, &snap_wrap, $&errs_wrap))
    assert(errs_wrap.len > 0)
    println("PASS_TV_BCE")
}

fn test_bitalg_tv() {
    // 6.0 Valid bit-algebra rewrite: replace select with valid shift (63) + mask + xor
    $f_ok := mir.mfn_new("bitalg_ok", "_xu_bitalg_ok")
    _ := add_local($&f_ok, "a", 1)
    _ := add_local($&f_ok, "b", 1)
    f_ok.nparams = 2
    t0 := mir.alloc_temp($&f_ok)
    t1 := mir.alloc_temp($&f_ok)
    t2 := mir.alloc_temp($&f_ok)
    t3 := mir.alloc_temp($&f_ok)
    t4 := mir.alloc_temp($&f_ok)
    c63 := mir.alloc_const($&f_ok, 63)
    cm := mir.alloc_const($&f_ok, 3988292384)
    b0 := add_block($&f_ok, mir.TKIND_RETURN, t4, -1, -1)
    $ll0 := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ll0.a = t0
    ll0.b = 0
    ll0.c = 0
    _ := mir.emit_to_bb($&f_ok, b0, ll0)
    $ll1 := mir.minstr_new(mir.MI_LOAD_LOCAL)
    ll1.a = t1
    ll1.b = 1
    ll1.c = 0
    _ := mir.emit_to_bb($&f_ok, b0, ll1)
    snap_ok := opt.tv_snap_bit_algebra_fn(&f_ok)
    $ishl := mir.minstr_new(mir.MI_BIN)
    ishl.a = t2
    ishl.b = mir.BIN_SHL
    ishl.c = t0
    ishl.d = c63
    _ := mir.emit_to_bb($&f_ok, b0, ishl)
    $iasr := mir.minstr_new(mir.MI_BIN)
    iasr.a = t3
    iasr.b = mir.BIN_SHR
    iasr.c = t2
    iasr.d = c63
    _ := mir.emit_to_bb($&f_ok, b0, iasr)
    $iand := mir.minstr_new(mir.MI_BIN)
    iand.a = t4
    iand.b = mir.BIN_AND
    iand.c = t3
    iand.d = cm
    _ := mir.emit_to_bb($&f_ok, b0, iand)
    $errs_ok := []string{}
    assert(opt.tv_verify_bit_algebra_fn(&f_ok, &snap_ok, true, $&errs_ok))
    assert(errs_ok.len == 0)

    // Fault 6A: poison shift amount >= 64 -> caught by Alive2 refinement check
    $f_sh := mir.mfn_new("bitalg_bad_shift", "_xu_bitalg_bad_shift")
    _ := add_local($&f_sh, "a", 1)
    _ := add_local($&f_sh, "b", 1)
    f_sh.nparams = 2
    st0 := mir.alloc_temp($&f_sh)
    st1 := mir.alloc_temp($&f_sh)
    c64 := mir.alloc_const($&f_sh, 64)
    sb0 := add_block($&f_sh, mir.TKIND_RETURN, st1, -1, -1)
    $sll0 := mir.minstr_new(mir.MI_LOAD_LOCAL)
    sll0.a = st0
    sll0.b = 0
    sll0.c = 0
    _ := mir.emit_to_bb($&f_sh, sb0, sll0)
    snap_sh := opt.tv_snap_bit_algebra_fn(&f_sh)
    $sbad := mir.minstr_new(mir.MI_BIN)
    sbad.a = st1
    sbad.b = mir.BIN_SHL
    sbad.c = st0
    sbad.d = c64
    _ := mir.emit_to_bb($&f_sh, sb0, sbad)
    $errs_sh := []string{}
    assert(!opt.tv_verify_bit_algebra_fn(&f_sh, &snap_sh, true, $&errs_sh))
    assert(errs_sh.len > 0)

    // Fault 6B: newly introduced trapping op (BIN_DIV) -> caught by trap-refinement check
    $f_tr := mir.mfn_new("bitalg_bad_trap", "_xu_bitalg_bad_trap")
    _ := add_local($&f_tr, "a", 1)
    _ := add_local($&f_tr, "b", 1)
    f_tr.nparams = 2
    tt0 := mir.alloc_temp($&f_tr)
    tt1 := mir.alloc_temp($&f_tr)
    c2 := mir.alloc_const($&f_tr, 2)
    tb0 := add_block($&f_tr, mir.TKIND_RETURN, tt1, -1, -1)
    $tll0 := mir.minstr_new(mir.MI_LOAD_LOCAL)
    tll0.a = tt0
    tll0.b = 0
    tll0.c = 0
    _ := mir.emit_to_bb($&f_tr, tb0, tll0)
    snap_tr := opt.tv_snap_bit_algebra_fn(&f_tr)
    $tbad := mir.minstr_new(mir.MI_BIN)
    tbad.a = tt1
    tbad.b = mir.BIN_DIV
    tbad.c = tt0
    tbad.d = c2
    _ := mir.emit_to_bb($&f_tr, tb0, tbad)
    $errs_tr := []string{}
    assert(!opt.tv_verify_bit_algebra_fn(&f_tr, &snap_tr, true, $&errs_tr))
    assert(errs_tr.len > 0)
    println("PASS_TV_BITALG")
}

pub fn main() {
    test_sret_tv()
    test_narrow_tv()
    test_slp_tv()
    test_licm_tv()
    test_bce_tv()
    test_bitalg_tv()
    println("ALL_IN_COMPILER_TV_OK")
}
"""


Z3_SINGLE_PASS_SRC = r"""@main
#os

@noinline
fn tv_slp_swizzle_alu(a &[]i32, b &[]i32, dst $&[]i32) int {
    if a.len < 4 || b.len < 4 || dst.len < 4 { << 0 }
    dst[0] = a[2] + b[0]
    dst[1] = a[1] + b[3]
    dst[2] = a[0] + b[2]
    dst[3] = a[3] + b[1]
    << 1
}

@noinline
fn tv_slp_pair64(a &[]int, b &[]int, dst $&[]int) int {
    if a.len < 2 || b.len < 2 || dst.len < 2 { << 0 }
    dst[0] = (a[0] + b[0]) ^ 12345
    dst[1] = (a[1] + b[1]) ^ 67890
    << 1
}

@noinline
fn tv_licm_inv_loop(n int, a int, b int) int {
    trips := n & 3
    $acc := 0
    $i := 0
    while i < trips {
        inv := ((a ^ 0x1357) + (b * 5)) / 8
        acc = (acc + inv) ^ (i * 3)
        i += 1
    }
    << acc
}

@noinline
pub fn tv_gvn_bce_guarded(s &[]int, idx int) int {
    if idx >= 0 && idx < s.len {
        << s[idx] ^ 0x5A5A
    }
    << -1
}

@noinline
pub fn tv_gvn_bce_window2(s &[]int, idx int) int {
    if idx >= 0 && idx < s.len - 1 {
        << s[idx] + s[idx + 1]
    }
    << 0
}

fn main() {
    args := os.args()
    k := i32(args.len)
    sa := [k, k + i32(1), k + i32(2), k + i32(3)]
    sb := [i32(10), i32(20), i32(30), i32(40)]
    $sd := [i32(0), i32(0), i32(0), i32(0)]
    r1 := tv_slp_swizzle_alu(&sa, &sb, $&sd)

    pa := [args.len, args.len + 5]
    pb := [args.len * 3 + 100, args.len * 5 + 200]
    $pd := [0, 0]
    r2 := tv_slp_pair64(&pa, &pb, $&pd)

    r3 := tv_licm_inv_loop(args.len, args.len + 11, args.len + 29)
    r4 := tv_gvn_bce_guarded(&pa, args.len - 1)
    r5 := tv_gvn_bce_window2(&pb, 0)
    println(r1 + r2 + r3 + r4 + r5 + int(sd[0]) + pd[0])
}
"""


def run_in_compiler_tv_harness(xu_bin: str, xu_root: Path, td: Path) -> None:
    src = td / "tv_harness.xu"
    out = td / "tv_harness_bin"
    src.write_text(IN_COMPILER_TV_HARNESS_XU, encoding="utf-8")
    env = dict(os.environ)
    env.pop("XUPATH", None)
    env["XU_ROOT"] = str(xu_root)
    env["XU_STDLIB_ROOT"] = str(xu_root / "src")
    env["XU_VERIFY_MIR"] = "1"
    cp = subprocess.run([xu_bin, "build", "-o", str(out), str(src)], env=env, capture_output=True, text=True)
    if cp.returncode != 0:
        raise AssertionError(f"tv_harness build failed:\n{cp.stdout}\n{cp.stderr}")
    rp = subprocess.run([str(out)], capture_output=True, text=True)
    if rp.returncode != 0 or "ALL_IN_COMPILER_TV_OK" not in rp.stdout:
        raise AssertionError(f"tv_harness run failed (rc={rp.returncode}):\n{rp.stdout}\n{rp.stderr}")
    for tag in ("PASS_TV_SRET", "PASS_TV_NARROW", "PASS_TV_SLP", "PASS_TV_LICM", "PASS_TV_BCE", "PASS_TV_BITALG"):
        assert tag in rp.stdout, rp.stdout
    print("PASS [1/7] In-compiler opt_pass_tv.xu positive & 10 fault-injection checks (sret/alias/narrow/slp/licm/bce/bitalg)")


def run_z3_slp_pass_proofs(xu_bin: str, xu_root: Path, z3_bin: str, td: Path) -> None:
    src = td / "z3_passes.xu"
    src.write_text(Z3_SINGLE_PASS_SRC, encoding="utf-8")

    # 1. Single-pass A/B dump for opt_slp / opt_slp_la.xu: XU_NO_SLP=1 vs default
    mir_no_slp = msv.dump_mir_with_env(
        xu_bin, str(src), "tv_slp_", opt_mode="default",
        extra_env={"XU_NO_SLP": "1", "XU_VERIFY_MIR": "1"}, xu_root=str(xu_root),
    )
    mir_with_slp = msv.dump_mir_with_env(
        xu_bin, str(src), "tv_slp_", opt_mode="default",
        extra_env={"XU_VERIFY_MIR": "1"}, xu_root=str(xu_root),
    )
    assert "kind50" in mir_with_slp and "kind51" in mir_with_slp and "b=108" in mir_with_slp, (
        f"expected MI_VLOAD128/MI_VSTORE128/BIN_V32_SHUFFLE in SLP MIR:\n{mir_with_slp}"
    )

    f_swiz_off = msv.select_matching_func(msv.parse_mir_functions(mir_no_slp), "tv_slp_swizzle_alu")
    f_swiz_on = msv.select_matching_func(msv.parse_mir_functions(mir_with_slp), "tv_slp_swizzle_alu")
    st, model = msv.check_mem_equivalence(
        f_swiz_off,
        f_swiz_on,
        unroll=4,
        z3_bin=z3_bin,
        slice_desc_params=[(0, 4), (1, 4), (2, 4)],
        observe_regions=[(2, 16)],
    )
    assert st == "unsat", f"SLP 4x32 swizzle+ALU failed Z3 QF_ABV proof: {st}\n{model}"

    f_p64_off = msv.select_matching_func(msv.parse_mir_functions(mir_no_slp), "tv_slp_pair64")
    f_p64_on = msv.select_matching_func(msv.parse_mir_functions(mir_with_slp), "tv_slp_pair64")
    st2, model2 = msv.check_mem_equivalence(
        f_p64_off,
        f_p64_on,
        unroll=4,
        z3_bin=z3_bin,
        slice_desc_params=[(0, 2), (1, 2), (2, 2)],
        observe_regions=[(2, 16)],
    )
    assert st2 == "unsat", f"SLP 2x64 pair failed Z3 QF_ABV proof: {st2}\n{model2}"

    # Seeded SLP bug: corrupt BIN_V32_SHUFFLE lane permutation mask (`; imm=N` -> `; imm=0`)
    corrupted_slp = re.sub(r"(b=108\s+c=\d+\s+d=-\d+\s*;\s*imm=)(\d+)", r"\g<1>0", mir_with_slp, count=1)
    assert corrupted_slp != mir_with_slp, "expected `; imm=` on BIN_V32_SHUFFLE"
    f_swiz_bad = msv.select_matching_func(msv.parse_mir_functions(corrupted_slp), "tv_slp_swizzle_alu")
    st_bad, _ = msv.check_mem_equivalence(
        f_swiz_off,
        f_swiz_bad,
        unroll=4,
        z3_bin=z3_bin,
        slice_desc_params=[(0, 4), (1, 4), (2, 4)],
        observe_regions=[(2, 16)],
    )
    assert st_bad == "sat", f"expected Z3 SAT counterexample on corrupted SLP shuffle mask, got {st_bad}"
    print("PASS [2/7] Z3 QF_ABV single-pass SLP (opt_slp_la 4x32 swizzle + 2x64 pair == XU_NO_SLP, unsat; bad shuffle=sat)")


def run_z3_licm_pass_proofs(xu_bin: str, xu_root: Path, z3_bin: str, td: Path) -> None:
    src = td / "z3_passes.xu"
    mir_no_licm = msv.dump_mir_with_env(
        xu_bin, str(src), "tv_licm_inv_loop", opt_mode="default",
        extra_env={"XU_NO_LICM": "1", "XU_VERIFY_MIR": "1"}, xu_root=str(xu_root),
    )
    mir_with_licm = msv.dump_mir_with_env(
        xu_bin, str(src), "tv_licm_inv_loop", opt_mode="default",
        extra_env={"XU_VERIFY_MIR": "1"}, xu_root=str(xu_root),
    )
    f_off = msv.select_matching_func(msv.parse_mir_functions(mir_no_licm), "tv_licm_inv_loop")
    f_on = msv.select_matching_func(msv.parse_mir_functions(mir_with_licm), "tv_licm_inv_loop")
    st, model = msv.check_equivalence(f_off, f_on, unroll=6, z3_bin=z3_bin)
    assert st == "unsat", f"LICM single-pass failed Z3 QF_BV proof: {st}\n{model}"

    # Seeded LICM bug: speculatively hoisting `a / d` out of a possibly 0-trip loop!
    licm_before = """
fn _xu_licm_div_guard params=3 scalar locals=4 temps=8
  bb0:
    t0 = load l0(trips)+0
    t1 = load l1(a)+0
    t2 = load l2(d)+0
    t3 = gt t0, 0
    br t3, bb1, bb2
  bb1:
    t4 = div t1, t2
    ret t4
  bb2:
    ret 0
"""
    licm_bad_hoist = """
fn _xu_licm_div_guard params=3 scalar locals=4 temps=8
  bb0:
    t0 = load l0(trips)+0
    t1 = load l1(a)+0
    t2 = load l2(d)+0
    t4 = div t1, t2
    t3 = gt t0, 0
    br t3, bb1, bb2
  bb1:
    ret t4
  bb2:
    ret 0
"""
    fb = msv.parse_mir_functions(licm_before)["_xu_licm_div_guard"]
    fa = msv.parse_mir_functions(licm_bad_hoist)["_xu_licm_div_guard"]
    st_trap, _ = msv.check_equivalence(fb, fa, unroll=4, z3_bin=z3_bin)
    assert st_trap == "sat", f"expected Z3 SAT counterexample on speculative LICM div hoist, got {st_trap}"
    print("PASS [3/7] Z3 QF_BV single-pass LICM (opt_licm == XU_NO_LICM, unsat; speculative div-hoist=sat)")


def run_z3_narrow_and_sret_proofs(z3_bin: str) -> None:
    # 1. R58/R59 Narrowing QF_ABV proof: 64-bit masked [0..65535] field store/load vs narrowed u16 (store2/load2)
    wide_mir = """
fn _xu_narrow_u16 params=3 locals=3 temps=10
  bb0:
    t0 = load l0(buf)+0
    t1 = load l1(idx)+0
    t2 = load l2(val)+0
    t3 = and t1, 15
    t4 = and t2, 65535
    t5 = shl t3, 3
    t6 = add t0, t5
    store8 [t6+16], t4
    t7 = load8 [t6+16]
    ret t7
"""
    narrow_valid_mir = """
fn _xu_narrow_u16 params=3 locals=3 temps=10
  bb0:
    t0 = load l0(buf)+0
    t1 = load l1(idx)+0
    t2 = load l2(val)+0
    t3 = and t1, 15
    t4 = and t2, 65535
    t5 = shl t3, 1
    t6 = add t0, t5
    store2 [t6+4], t4
    t7 = load2 [t6+4]
    ret t7
"""
    # Unbounded narrowing overflow bug: value masked to 131071 (17 bits) narrowed into u16 store2/load2!
    wide_unbounded = wide_mir.replace("65535", "131071")
    narrow_overflow = narrow_valid_mir.replace("65535", "131071")

    fw = msv.parse_mir_functions(wide_mir)["_xu_narrow_u16"]
    fn_ok = msv.parse_mir_functions(narrow_valid_mir)["_xu_narrow_u16"]
    st_ok, model_ok = msv.check_mem_equivalence(fw, fn_ok, unroll=2, z3_bin=z3_bin, ptr_params=[0])
    assert st_ok == "unsat", f"valid u16 narrowing failed QF_ABV equivalence: {st_ok}\n{model_ok}"

    fw_ub = msv.parse_mir_functions(wide_unbounded)["_xu_narrow_u16"]
    fn_ovf = msv.parse_mir_functions(narrow_overflow)["_xu_narrow_u16"]
    st_ovf, _ = msv.check_mem_equivalence(fw_ub, fn_ovf, unroll=2, z3_bin=z3_bin, ptr_params=[0])
    assert st_ovf == "sat", f"expected Z3 SAT counterexample on u16 narrowing overflow, got {st_ovf}"
    print("PASS [4/7] Z3 QF_ABV R58/R59 bit-width narrowing (stride+offset scaling==wide, unsat; 17-bit->u16 overflow=sat)")

    # 2. .sret out-pointer QF_ABV proof: valid universal .sret field fold vs poisoned branch .sret fold
    sret_unopt = """
fn _xu_sret_caller params=2 locals=2 temps=8
  bb0:
    t0 = load l0(sret)+0
    t1 = load l1(cond)+0
    br t1, bb1, bb2
  bb1:
    store8 [t0+0], 42
    store8 [t0+8], 777
    jump bb3
  bb2:
    store8 [t0+0], 42
    store8 [t0+8], 777
    jump bb3
  bb3:
    t2 = load8 [t0+0]
    t3 = load8 [t0+8]
    t4 = add t2, t3
    ret t4
"""
    sret_valid_fold = """
fn _xu_sret_caller params=2 locals=2 temps=8
  bb0:
    t0 = load l0(sret)+0
    t1 = load l1(cond)+0
    store8 [t0+0], 42
    store8 [t0+8], 777
    ret 819
"""
    sret_poisoned_unopt = sret_unopt.replace("bb2:\n    store8 [t0+0], 42", "bb2:\n    store8 [t0+0], 99")

    fs_u = msv.parse_mir_functions(sret_unopt)["_xu_sret_caller"]
    fs_ok = msv.parse_mir_functions(sret_valid_fold)["_xu_sret_caller"]
    fs_poison = msv.parse_mir_functions(sret_poisoned_unopt)["_xu_sret_caller"]

    st_sret_ok, m_sret = msv.check_mem_equivalence(
        fs_u, fs_ok, unroll=2, z3_bin=z3_bin, ptr_params=[0], observe_regions=[(0, 16)]
    )
    assert st_sret_ok == "unsat", f"valid .sret fold failed QF_ABV proof: {st_sret_ok}\n{m_sret}"

    st_sret_bad, _ = msv.check_mem_equivalence(
        fs_poison, fs_ok, unroll=2, z3_bin=z3_bin, ptr_params=[0], observe_regions=[(0, 16)]
    )
    assert st_sret_bad == "sat", f"expected Z3 SAT counterexample on .sret branch poisoning, got {st_sret_bad}"
    print("PASS [5/7] Z3 QF_ABV .sret out-memory equivalence (universal .sret==folded, unsat; poisoned branch=sat)")


def run_z3_gvn_bce_pass_proofs(xu_bin: str, xu_root: Path, z3_bin: str, td: Path) -> None:
    src = td / "z3_passes.xu"
    mir_no_gvn = msv.dump_mir_with_env(
        xu_bin, str(src), "tv_gvn_bce_", opt_mode="default",
        extra_env={"XU_NO_GVN": "1", "XU_VERIFY_MIR": "1"}, xu_root=str(xu_root),
    )
    mir_with_gvn = msv.dump_mir_with_env(
        xu_bin, str(src), "tv_gvn_bce_", opt_mode="default",
        extra_env={"XU_VERIFY_MIR": "1"}, xu_root=str(xu_root),
    )
    assert (
        "_xu_runtime_core_index_panic" in mir_no_gvn or "_xu_runtime_core_rt_panic" in mir_no_gvn
    ), f"expected panic trap in XU_NO_GVN MIR:\n{mir_no_gvn}"
    assert (
        "_xu_runtime_core_index_panic" not in mir_with_gvn
        and "_xu_runtime_core_rt_panic" not in mir_with_gvn
    ), f"expected GVN BCE to eliminate all panic traps in tv_gvn_bce_*:\n{mir_with_gvn}"

    for fn_sub in ("tv_gvn_bce_guarded", "tv_gvn_bce_window2"):
        f_off = msv.select_matching_func(msv.parse_mir_functions(mir_no_gvn), fn_sub)
        f_on = msv.select_matching_func(msv.parse_mir_functions(mir_with_gvn), fn_sub)
        st, model = msv.check_mem_equivalence(
            f_off,
            f_on,
            unroll=4,
            z3_bin=z3_bin,
            slice_desc_params=[(0, 0)],
            check_trap_parity=True,
        )
        assert st == "unsat", f"GVN BCE {fn_sub} failed Z3 QF_ABV trap-parity proof: {st}\n{model}"

    # Seeded BCE Fault A: off-by-one `idx <= len` guard with elided bounds check -> SAT at idx == len
    bce_obo_unopt = """
fn _xu_bce_obo params=2 locals=2 temps=12
  bb0:
    t0 = load l0(s)+0
    t1 = load l1(idx)+0
    t2 = load8 [t0+8]
    t3 = ge t1, 0
    br t3, bb1, bb5
  bb1:
    t4 = le t1, t2
    br t4, bb2, bb5
  bb2:
    t5 = lt t1, 0
    t6 = ge t1, t2 ; bounds
    t7 = or t5, t6 ; bounds
    br t7, bb3, bb4
  bb3:
    t8 = call _xu_runtime_core_index_panic(t1)
    ret 0
  bb4:
    t9 = load8 [t0+0]
    t10 = shl t1, 3
    t11 = add t9, t10
    t8 = load8 [t11+0]
    ret t8
  bb5:
    ret -1
"""
    bce_obo_bad_opt = bce_obo_unopt.replace("br t7, bb3, bb4", "jump bb4")
    st_obo, _ = msv.check_mem_equivalence(
        msv.parse_mir_functions(bce_obo_unopt)["_xu_bce_obo"],
        msv.parse_mir_functions(bce_obo_bad_opt)["_xu_bce_obo"],
        unroll=2,
        z3_bin=z3_bin,
        slice_desc_params=[(0, 0)],
        check_trap_parity=True,
    )
    assert st_obo == "sat", f"expected Z3 SAT counterexample on off-by-one idx<=len BCE bug, got {st_obo}"

    # Seeded BCE Fault B: missing `idx >= 0` lower check (`idx < len` only) -> SAT at idx < 0
    bce_neg_unopt = bce_obo_unopt.replace("t4 = le t1, t2", "t4 = lt t1, t2").replace("br t3, bb1, bb5", "jump bb1")
    bce_neg_bad_opt = bce_neg_unopt.replace("br t7, bb3, bb4", "jump bb4")
    st_neg, _ = msv.check_mem_equivalence(
        msv.parse_mir_functions(bce_neg_unopt)["_xu_bce_obo"],
        msv.parse_mir_functions(bce_neg_bad_opt)["_xu_bce_obo"],
        unroll=2,
        z3_bin=z3_bin,
        slice_desc_params=[(0, 0)],
        check_trap_parity=True,
    )
    assert st_neg == "sat", f"expected Z3 SAT counterexample on negative-index BCE bug, got {st_neg}"
    print("PASS [6/7] Z3 QF_ABV single-pass GVN+BCE trap-parity (XU_NO_GVN==default, unsat; off-by-one & neg-idx=sat)")


def run_z3_bit_algebra_pass_proofs(z3_bin: str) -> None:
    def check_smt(smt: str, expect: str, label: str) -> None:
        cp = subprocess.run([z3_bin, "-in"], input=smt, capture_output=True, text=True, check=True)
        ans = cp.stdout.strip().splitlines()[0].strip() if cp.stdout.strip() else ""
        assert ans == expect, f"{label}: expected {expect}, got {ans!r}\n{cp.stdout}\n{cp.stderr}"

    # 1. Valid 64-bit select-to-mask-xor refinement (for all b in [0, 62])
    valid_smt = """(set-logic QF_BV)
(declare-const x (_ BitVec 64))
(declare-const y (_ BitVec 64))
(declare-const mask (_ BitVec 64))
(declare-const b (_ BitVec 64))
(assert (bvule b (_ bv62 64)))
(define-fun lhs () (_ BitVec 64)
  (ite (not (= (bvand x (bvshl (_ bv1 64) b)) (_ bv0 64)))
       (bvxor y mask)
       y))
(define-fun sh_amt () (_ BitVec 64) (bvsub (_ bv63 64) b))
(define-fun rhs () (_ BitVec 64)
  (bvxor (bvand (bvashr (bvshl x sh_amt) (_ bv63 64)) mask) y))
(assert (not (= lhs rhs)))
(check-sat)
"""
    check_smt(valid_smt, "unsat", "bit-algebra select->mask-xor valid")

    # 2. Fault injection: off-by-one shift (62 - b instead of 63 - b) -> SAT
    bad_shift_smt = valid_smt.replace("(bvsub (_ bv63 64) b)", "(bvsub (_ bv62 64) b)")
    check_smt(bad_shift_smt, "sat", "bit-algebra off-by-one shift fault")

    # 3. Valid CRC-32 serial bit step equivalence (x86 cmov & ARM64 tst+csel)
    crc_valid_smt = """(set-logic QF_BV)
(declare-const crc (_ BitVec 64))
(declare-const poly (_ BitVec 64))
(assert (= (bvlshr crc (_ bv32 64)) (_ bv0 64)))
(define-fun orig () (_ BitVec 64)
  (ite (not (= (bvand crc (_ bv1 64)) (_ bv0 64)))
       (bvxor (bvand (bvashr crc (_ bv1 64)) (_ bv2147483647 64)) poly)
       (bvand (bvashr crc (_ bv1 64)) (_ bv2147483647 64))))
(define-fun cmov_opt () (_ BitVec 64)
  (let ((shr (bvlshr crc (_ bv1 64))))
    (ite (not (= (bvand crc (_ bv1 64)) (_ bv0 64)))
         (bvxor shr poly)
         shr)))
(assert (not (= orig cmov_opt)))
(check-sat)
"""
    check_smt(crc_valid_smt, "unsat", "crc32 cmov refinement valid")

    # 4. Fault injection: inverted mask/condition -> SAT
    crc_bad_smt = crc_valid_smt.replace(
        "(let ((shr (bvlshr crc (_ bv1 64))))\n    (ite (not (= (bvand crc (_ bv1 64)) (_ bv0 64)))",
        "(let ((shr (bvlshr crc (_ bv1 64))))\n    (ite (= (bvand crc (_ bv1 64)) (_ bv0 64))",
        1,
    )
    assert crc_bad_smt != crc_valid_smt
    check_smt(crc_bad_smt, "sat", "crc32 inverted condition fault")
    print("PASS [7/7] Z3 QF_BV Alive2-style bit-algebra & CRC refinement (valid=unsat; off-by-one shift & bad cond=sat)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--compiler", default=str(ROOT / "bin" / "xu"))
    ap.add_argument("--xu-root", default=str(ROOT))
    args = ap.parse_args()

    xu_bin = str(Path(args.compiler).resolve())
    xu_root = Path(args.xu_root).resolve()
    z3_bin = msv.find_z3()

    with tempfile.TemporaryDirectory(prefix="xu_pass_tv_") as tmp:
        td = Path(tmp)
        run_in_compiler_tv_harness(xu_bin, xu_root, td)
        run_z3_slp_pass_proofs(xu_bin, xu_root, z3_bin, td)
        run_z3_licm_pass_proofs(xu_bin, xu_root, z3_bin, td)
        run_z3_narrow_and_sret_proofs(z3_bin)
        run_z3_gvn_bce_pass_proofs(xu_bin, xu_root, z3_bin, td)
        run_z3_bit_algebra_pass_proofs(z3_bin)

    print("ALL SINGLE-PASS TRANSLATION VALIDATION CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
