# Xu Release Notes

<p align="center">
  <b>English</b> | <a href="RELEASES.zh-CN.md">简体中文</a> &nbsp;•&nbsp; <a href="README.md">← Back to README</a>
</p>

---

## Xu 0.20.28

- **Compile Speed & Compiler Memory (Rounds 1–3)**:
  - Added MIR dead-slot compaction (`mfn_compact_dead` / `mfn_compact_instrs_live` in `src/xu/mir/mir.xu`) and pool release (`mir.mfn_release_pools` in `src/xu/opt/pipeline.xu`), plus bounds guards in `mfn_copy` (`src/xu/mir/helpers.xu`).
  - Added zero-copy `mfn_take` parallel divc IPO (`dc_run_ipo_stage_par` in `src/xu/opt/opt_divc_slice.xu`, `opt_divc_p3.xu`) and deterministic LPT parallel mid-pipeline cleanup (`src/xu/opt/pm_par_mid.xu`, `pm_par_post.xu`).
  - Replaced quadratic scans with compact worklists, O(1) dominance accumulator bounds, per-local IV CSR, and `is_nn` fast-paths (`src/xu/opt/opt_local_narrow.xu`, `opt_local_p4.xu`, `opt_local_slice_fold.xu`, `opt_licm_extra.xu`), and eliminated inlined local-name string churn (`src/xu/opt/opt_inl.xu`).
  - Verified uncached interleaved A/B improvements vs `7ebf0f4e`: `src/cmd/compile/main.xu -j 8` wall `-17.15%` (`32.679s → 27.075s`, `mid` `-23.36%`), Max RSS `-13.77%` (`1366.8 → 1178.5 MiB`), Peak Footprint `-15.52%` (`1387.9 → 1172.5 MiB`; `-j 1` Peak Footprint `-17.07%`), and `src/cmd/lsp` compile `-6.99%` (`1.539s → 1.431s`).
- **Codegen, Runtime & Binary Size**:
  - Added hardware FP rounding, x86_64 dead-spill and load sinking, smart 16-byte function alignment (`x64_fn_align`), and RIP-relative f64 constant folding in `x64_fbin_direct_ex` (`src/xu/codegen/x64_base_opt.xu`, `x64_base_helpers.xu`, `x64_base_isel.xu`, `src/xu/driver/driver.xu`, `par_codegen.xu`), reducing `vmovsd(%rip)` loads on `llama_quant_infer` x64 from `93 → 42` (`51` folded ops).
  - Extended cold panic-block and 2-word constant-return block deduplication (`src/xu/opt/opt_size.xu`), shrinking `__text` across all 10 tested `macos-x64` benchmarks (`-0.10%` to `-0.74%`) and `xu-lsp` (`arm64` `-16 B`, `x64` `-288 B`).
  - Fixed ARM64/x86-64 unreachable-`MI_ADDR` frameless tail-call mismatch via `mir.mfn_reach_has_addr` (`src/xu/mir/helpers.xu`, `src/xu/codegen/arm64_base_helpers.xu`, `arm64_base_stubs.xu`, `x64_base_isel.xu`), preventing `bl; ret` without saving `x30` on functions with dead address-taken branches such as `linux-arm64` `host_fork`.
- **Debug Info, Runtime Safety & Specification**:
  - Added native PE32+ DWARF v4 (`-g`) emission (`src/xu/obj/dwarf.xu`, `src/xu/obj/pe.xu`), Windows slab guards, backtrace hardening (`make debug-backtrace`), tiny-stack isolation, `crypto/gmtls` wipe audit, `SPEC.md`/`SECURITY.md`/`STABILITY.md` synchronization, and the compiler differential-fuzzing gate (`make diff-fuzz`).
- **CLI, Tooling & Compiler Architecture**:
  - Standardized help/version JSON parity across 30 subcommands, skipped vendor directories in `xu-doc`/`xu-map`, added `make subcommands-test` E2E gate, and split 15 compiler monoliths (files `> 2,000` lines reduced `18 → 3` in `src/xu/`, `21 → 6` in `src/`).

---

## Xu 0.20.25

- **Compile Speed**:
  - Fixed the `XU_TIMINGS` parse path (`src/xu/driver/`), skipped non-target `runtime/core` files during compilation, gated `iface_cache` when unused, and batched disjoint `full_unroll` rewrites.
  - Eliminated quadratic scans via pre-indexed 2-store SLP lookup (`src/xu/opt/opt_slp_la.xu`), fast-bail and memoized loop BCE (`src/xu/opt/opt_loop_bce.xu`), and CSR/active-local/site-indexed GVN (`src/xu/opt/opt_gvn.xu`, `opt_gvn_p7.xu`, `opt_gvn_mem.xu`, `opt_gvn_ranges.xu`).
  - Verified cold/warm compile-time improvements: `loop_sum` `-24.2%` / `-6.0%`, `blake3_merkle` `-15.7%` / `-14.8%`, `llama_quant_infer` `-11.2%` / `-10.8%` (`slp` `27ms → 4ms`), and `startup` `-9.8%` / `-5.2%`.
- **Binary Size**:
  - Decoupled Winsock initialization from `write_fd` so non-networking Windows binaries omit Winsock linking (`src/runtime/core/`), and extended x86_64 dead-spill elision and direct `rax` RHS lowering (`src/xu/codegen/x64_base*.xu`).
  - Verified Windows target size reductions: `windows-x64` `startup -35.1%`, `loop_sum -31.6%`; `windows-arm64` `startup -34.4%`, `loop_sum -30.3%`, `osprey_binarytrees -2.9%`, `blake3_merkle -1.8%`. Compiler binary `bin/xu` (`macos-arm64`) is `9,177,104 B`.
- **Runtime Efficiency**:
  - Added loop-weighted conservative copy coalescing and multi-hop hint chaining in register allocation (`src/xu/codegen/regalloc_loop.xu`), `fstat`-sized `read_file` allocation (`src/runtime/core/`), and x86_64 `BIN_AND(x, imm32) -> MI_SELECT` fusion on registers and stack spills (`x64_test_rsp_imm32` / `x64_emit_test_mode5` in `src/xu/codegen/x64_base*.xu`).
  - Verified runtime improvements: `file_roundtrip` ARM64 `-7.0%`, `aes256_encrypt` & `aes128_encrypt` x64 `-3.9%` each, and `blake3_merkle` x64 `-1.4%`.
- **Memory Footprint & Runtime**:
  - Added a 4 KiB 0-byte-header slab allocator for small heap allocations (`<= 64 B`) in `src/runtime/core/core.xu` and tightened Windows stack commit.
  - Verified Peak RSS reductions: `expr_tree` `-13.4%` (`3.38 → 2.92 MiB`) and `osprey_binarytrees` `-7.7%` (`2.62 → 2.42 MiB`).
- **Standard Library (`database/sqlite`)**:
  - Added safe-by-default hardening (`PRAGMA trusted_schema=OFF`, `sqlite3_enable_load_extension(db, 0)`) and a streaming-safe LRU prepared statement cache (`src/database/sqlite/`).
- **Verification**:
  - Verified `make xu` (`Gen2 == Gen3`, 11 tools, 8 cross targets, `166s`), `v0.20.24 → v0.20.25` hosted seed bootstrap (`SEED_FIXED_POINT_IDENTICAL`), `check_release_identity.py --require-cli` (`PASS`), `boundary --strict-freeze` (`PASS`, 408 closure files), `compiler-layers` (`Size >2000 lines`: `src/xu=18/18, src/=21/21`), `check_ncall_registry`, `check_crypto_constant_time`, `check_const_casing` / `check_const_placement` (`1254/1254`), `check-anti-overfit` (`builtin 11/11`, 0 cliffs), and `audit-anti-overfit` against clean `xuos HEAD` (`354/354 OK`, `100 passes`, `overfit_skew=0`, `bench 18/18`, 0 confirmed cliffs, 0 equiv mismatches).

---

## Xu 0.20.24

- **Anti-Overfitting Governance & Gates**:
  - Formalized the 4-layer anti-narrowing / anti-overfitting compiler rules (`XU-OPT-31`–`XU-OPT-34` in `.github/XU_OPTIMIZATION_RULES.md`) and added the release gate requirement in `.github/RELEASE_PROCESS.md`.
  - Added static contract enforcement (`scripts/check_anti_overfit_contracts.py` verifying `C1` pass registry, `C2` 100% `XU_PASS_STATS=1` instrumentation coverage, `C3` baseline schema/freshness, and `C4` zero hardcoded benchmark identifiers in `src/xu/opt/` & `src/xu/codegen/`), monotonically decreasing ratchet baseline (`scripts/anti_overfit_baseline.json`), and unit tests (`scripts/test_anti_overfit_gates.py`, `11/11`).
  - Upgraded `scripts/audit_pass_stats.py` (`xu_fast`, `--gate`, `--strict-ratchet`) and `scripts/audit_perturb_cliffs.py` (4 equivalent perturbations: `runtime_bound`, `struct_wrap`, `branch_swap`, `helper_fn` across `builtin` & `bench` corpora with interleaved 9-run retries and `EQUIV_FAIL` detection), wired into `Makefile`, `mk/gates.mk`, and `.github/workflows/ci.yml` (`contracts` & `product-gate`).
- **Unified Optimizer Convergence**:
  - Wired unified `SCEV+VRA` (`src/xu/opt/opt_scev_vra.xu`, `< 2,000` lines) into `opt_divc_fn_full_ub` (`src/xu/opt/opt_divc_slice.xu`), with strict bounds guards in `scev_vra_query_at`.
  - Absorbed local non-negative inference (`sv_propagate_nonneg_locals`) + `select`/`and` signed-to-unsigned comparison fusion and even-step IV bitmask residue folding into `src/xu/opt/opt_scev_vra.xu`, adding a parallel post-unroll `opt_scev_vra_simplify_ex` pass in `src/xu/opt/pm_par_post.xu` (`pm_post_dfe_part1b_fn`).
  - Absorbed single-block OR-chain range guard fusion (generalized for both `gt(H, C - x)` and `lt(C - x, H)`) into `fuse_range_checks` (`src/xu/opt/opt_cfg.xu`), compacting `"bounds"`-tagged triples contiguously at block tail, and skipped GVN CSE on `"bounds"`-tagged `BIN_LT`/`BIN_GE` (`src/xu/opt/opt_gvn_mem.xu`) to preserve 2-instruction ARM64/x64 unsigned bounds checks.
- **Dead / Low-ROI / Bench-Only Pruning & Binary Size**:
  - Pruned 13 dead, low-ROI, or untested bench-only passes across Phases 11–14 (`PS_COUNT: 113 → 100`, `src/xu/opt/` reduced to `148,219` lines, `bench_only_allowlist: 4 → 2`, `xu_zero_hit_allowlist` & `xu_fast_zero_hit_allowlist` tightened to `16`, `overfit_skew_allowlist: []`, `known_cliffs: []`), deleting whole files `src/xu/opt/opt_slice_elem_bce.xu` and `src/xu/opt/opt_slice_cogrown_bce.xu` plus 24 orphaned dead private helpers.
  - Compiler binary `bin/xu` (`macos-arm64`) shrank to `9,160,688 B` (down `-297,056 B` / `-3.14%` from the published `v0.20.20` binary `9,457,744 B`), with size reductions across all 8 platform targets; uncached `src/cmd/compile` build time improved to `~36.7s`.
- **Verification**:
  - Verified `audit_pass_stats.py --strict-ratchet --gate` (`354/354 OK`, `100 passes`, `overfit_skew=0`), `audit_perturb_cliffs.py` (`builtin` `11/11` & `bench` `18/18`, 0 confirmed cliffs, 0 equiv mismatches), `test_opt_guards.py` (`23/23`), `test_v018_features.py` (`171/171`), `test_memory_safety.py` (`140/140`), `programs-gen3` (`90/90`), `safety-cross` (`42/42`), `compiler-layers` (`Size >2000 lines`: `src/xu=18/18, src/=21/21`), and `v0.20.20 → v0.20.24` hosted seed bootstrap (`Gen2 == Gen3`).

---

## Xu 0.20.20

- **Compile Speed**:
  - Replaced quadratic scans with iterative O(B+E) Tarjan SCC cycle detection (`opt_cyclic_blocks` in `src/xu/opt/analysis.xu`), O(B+I) `imm_ref_const_prop_ex` and forward must-constant-length `const_slice_ref_len_prop_ex` (`src/xu/opt/opt_local_p4.xu`, `opt_local_slice_fold.xu`), lazy `DomTree` construction, 2-pass CSR and `NarrowLocStores` linearization across `narrow_slice`, `jump_thread`, and `seb_late` (`src/xu/opt/opt_local_narrow.xu`, `opt_local.xu`, `opt_jump_thread.xu`, `opt_nssf_ctx.xu`, `opt_slice_elem_bce.xu`, `opt_struct_slice_narrow.xu`), and zero-alloc pre-scans across `mid.ifconv`, `mid.licm`, `loop_carry`, `mid.divc`, `post.slp`, `mid.full_unroll`, and `nonneg_cmp`: real Dogfood 13-target compile wall time dropped `-39.04%` (`91.83 s → 55.98 s`, `nexus` `2.23×–2.64×` faster, `xuos/desktop_linux` `-27.2%`, `xu/compile` cold `-11.2%`), and full 354-target Dogfood optimizer time dropped `-15.39%` from the Phase 1 baseline (`337,697 → 285,738 ms`).
- **Binary Size**:
  - Audited and pruned 29 zero-hit dead or single-benchmark overfit passes (deleting 8 dead files and reducing `src/xu/opt/` by ~18.5k lines, `175,573 → 157,040`), and added an 8-byte aligned raw constant pool (`align == -8`) with RIP-relative `vmovsd`/`movsd` for non-zero FP constants on x86_64 (`src/xu/mc/code_buffer.xu`, `src/xu/codegen/x64_base*.xu`): four-platform compiler binaries shrunk `-6.15%` to `-6.74%` (`macos-arm64` `10.12 → 9.44 MB`, `macos-x64` `13.34 → 12.49 MB`, `linux-arm64` `10.04 → 9.43 MB`, `linux-x64` `13.26 → 12.42 MB`).
- **Runtime Efficiency & Optimizer Architecture**:
  - Added the zero-overhead `XU_PASS_STATS=1` anti-overfitting gate (`src/xu/opt/pm_timings.xu`, `scripts/audit_pass_stats.py`) and equivalence perturbation cliff detector (`scripts/audit_perturb_cliffs.py`), introduced canonical loop preheaders (`src/xu/opt/opt_loop_canon.xu`) and unified affine SCEV + interval VRA (`src/xu/opt/opt_scev_vra.xu`) consuming ownership masks with `BIN_OR`/`BIN_XOR` upper bounds, generalized `BIN_MOD` symbolic upper bounds, range-proven panic-branch folding, redundant bitmask removal, and non-negative div/mod strength reduction.
  - Generalized bottom-tested loop BCE to penetrate intra-block `MI_COPY` and non-address-taken local `STORE → LOAD` (`src/xu/opt/pm_par_post.xu`, `opt_loop_bce.xu`), extended `dc_compute_nn_ext` bottom-tested loop guards to handle cross-block dominating IV loads (`src/xu/opt/opt_divc_magic.xu`), and avoided `cmp/test mem, imm` in hot x86_64 loops (`depth > 0 && !opt_size`) to preserve macro-fusion and `rax` caching.
- **Memory Footprint & Runtime**:
  - Added general ownership-based overwrite drop hoisting (`opt_hoist_overwrite_drops` in `src/xu/opt/opt_drop_reuse.xu`) with zero hardcoded function names—handling both fallible and infallible calls across SROA pairs and 3-slot descriptors with strict `eff == 0 && noesc` and error-path BFS taint verification—eliminating overwrite buffer residency spikes (`file_roundtrip` peak RSS `-14.22%`, `3,600 → 3,088 KB`).
  - Guarded `TIER==2` coroutine stack downgrades with `fv==0` so `TINY` (16 KiB) spawns remain compact on Windows (`src/xu/opt/opt_coro_stack.xu`), restored single-threaded medium-heap page release thresholds (`1 MiB` / `4.5 MiB` cap in `src/runtime/core/core.xu`), compacted 4-tier global/per-M freelist slots with shift indexing (`src/runtime/core/sched.xu`), and cut compiler self-host peak RSS by `-6.1%`.

---

## Xu 0.20.7

- **Compile Speed**:
  - Eliminated per-stage deep MIR and work-buffer clones across all 13 parallel optimizer workers and parallel backend codegen via O(1) `core.slice_take#T`, `mir.mfn_take`, `mir.label_index_take`, and `gvn_work_take` (`src/runtime/core/core_extra.xu`, `src/xu/mir/helpers.xu`, `src/xu/opt/opt_gvn.xu`, `src/xu/opt/pm_par_post.xu`, `src/xu/opt/pipeline.xu`, `src/xu/driver/par_codegen.xu`), skipped redundant second jump-threading and post-unroll LICM/promote rounds, added an O(`nb`) fast pre-filter in `opt_tail_dup_branch` (`src/xu/opt/opt_cfg_layout.xu`) and zero-alloc DAG backedge fast-exit (`pm_fn_has_backedge`), and extended `LAZY_XUB` deferral to `crypto/md5` and `crypto/sha512` (`src/xu/driver/ast_cache.xu`): cold self-hosted compiler build cut from `26.48s` (`0.20.6`) to `20.1–23.0s` (best `20.05s`, full 3-gen self-host + 11 tools + 8 cross targets in `226s`), `cdcl_sat_solver` cold compile `416ms → 305–310ms`, `http_concurrent` cold compile `-12.8%` arm64 / `-23.2%` x64.
- **Binary Size**:
  - Added x86_64 dead-spill elision (`x64_prepare_dead_spills`), spilled-temp immediate/register `cmpq` folding, and `TKIND_BRANCH` memory/cached-`rax` compares (`src/xu/codegen/x64_base.xu`, `x64_base_bin.xu`, `x64_base_isel.xu`, `x64_base_opt.xu`), and generalized symbolic counted push-loop slice length inference across versioned fast-path diamonds and pure LICM preheaders with an outside-read zero-bloat filter (`src/xu/opt/opt_loop_vrp.xu`, `opt_loop_full_helpers.xu`, `opt_licm_extra.xu`): `cdcl_sat_solver` MIR bounds checks cut `142 → 97` (`-31.7%`) with `__text` `-2,032 B` (`-9.78%` arm64) / `-2,352 B` (`-9.11%` x64), `scimark_montecarlo` `__text` `-704 B` arm64 / `-744 B` x64, `http_concurrent` x64 binary `285,266 → 277,010 B` (`-8.2 KB`), and `bin/xu` trimmed to `10,063,568 B` (`__text` `10,012,728 B`).
- **Runtime Efficiency**:
  - Coalesced HTTP/1.1 response headers and body into a single pre-reserved packet (`response_packet_bytes`) with fast decimal formatting (`src/net/http/client_extra.xu`, `context.xu`, `server.xu`), switched runtime timer-heap sift-down (`p26_sift_down_ints_ptr`) to Wegener bottom-up sift-down (`src/runtime/core/host_net.xu`), hoisted ARM64 `tst` before `csel` (`src/xu/codegen/arm64_base.xu`, `arm64_base_helpers.xu`, `arm64_base_stubs.xu`), added dominated variable-divisor `a % b → a - (a / b) * b` rewriting (`opt_fold_dom_mod` in `src/xu/opt/opt_divc_p3.xu`), cyclic-decrement and `BIN_XOR`/`BIN_OR` nonneg/upper-bound GVN range tracking (`src/xu/opt/opt_gvn.xu`, `opt_gvn_extra.xu`, `opt_gvn_ranges.xu`), and architecture-aware loop vectorization and single-caller loop inlining (`src/xu/opt/opt_loop_vec.xu`, `opt_inl_body.xu`): `aes256_encrypt` x64 `34.81 → 24.99 ms` (`-28.2%`), `file_roundtrip` arm64 `33.17 → 10.33 ms`, `scimark_montecarlo` arm64 `-7.0%`, `rans_entropy_codec` `-2.9%` arm64 / `-1.9%` x64, `cdcl_sat_solver` x64 `-3.9%` / `-1.7%` / `-0.7%` across waves, and `regexp_search_cap` `-2.1%` arm64 / `-3.3%` x64.
- **Memory Footprint**:
  - Added 4 KiB contiguous micro-stack slabs behind a single guard page for signal-free optimized bounded coroutines (`STACK_TIER_MICRO`, `sched_stack_map_micro`, `CS_MICRO_LIMIT = 1984` in `src/runtime/core/sched.xu`, `sched_stack.xu`, `src/xu/opt/opt_coro_stack.xu`), hoisted owned-buffer drops before `host_read_file` for in-place medium-block reuse (`opt_hoist_drop_before_read_file` in `src/xu/opt/opt_sroa.xu`, `opt_drop_reuse.xu`), tuned multi-threaded medium-block cache caps and page-release thresholds (`src/runtime/core/core.xu`), and eagerly freed dead checker and pass-manager arenas before codegen (`Checker.release_after_check`, `opt.pass_manager_release` in `src/xu/checker/checker.xu`, `src/xu/opt/pipeline.xu`, `src/xu/driver/driver.xu`): `thread_ring` macOS arm64 Peak RSS `10.39 → 4.55 MiB` (`-56.2%`), `file_roundtrip` Peak RSS `3.52 → 3.00 MiB` (`-14.8%` arm64) / `5.20 → 4.70 MiB` (`-9.6%` x64), and cold self-compile peak memory footprint reduced `1640.6 → 1534.4 MiB` (`-106.2 MiB`, Peak RSS `-85.7 MiB`).
- **UI & Design Tokens**:
  - Synchronized Paper / Obsidian / Cinnabar light and dark palette tokens, semantic badge tones, and focus/danger accents across `src/ui/phone/{canvas,design}.xu` and `src/ui/widgets/{appearance,design_tokens,mod,style}.xu`.

---

## Xu 0.20.6

- **Compile Speed**:
  - Added deterministic Longest-Processing-Time (LPT) function-parallel MIR execution across 14 middle/late optimizer stages and post-inline multi-round scalar/GVN cleanup, with workload-adaptive scaling up to 8 workers (`src/xu/opt/pm_par_post.xu`, `src/xu/opt/pipeline.xu`, `src/xu/driver/driver.xu`, `src/xu/driver/par_codegen.xu`): cold self-hosted `Gen2`/`Gen3` fixed-point build cut `50s → 25s` (`-50%`), `cmd/lsp` cold `-41.5%` / warm `-44.4%`, `cmd/doc` cold `-40.4%` / warm `-42.6%`.
  - Extended verified lazy `.xub` stdlib function-body deferral (`LAZY_XUB`) across 56 non-throwing stdlib packages and clean `strings` importers (`src/xu/driver/ast_cache.xu`, `src/xu/driver/pkg_cache.xu`, `src/xu/checker/checker.xu`): `regexp` compile time `-47.7%` cold / `-55.7%` warm, compiler cold Peak RSS `-31%` to `-51.6%`.
  - Introduced the shared single-parse `@xu/frontend` package (`SemanticBuffer`, `DeclEntry`, `CommentEntry`, `ParseDiag` in `src/xu/frontend/buffer.xu`, `src/xu/frontend/render.xu`) reused across `xu-fmt`, `xu-doc`, and `xu-lsp` (`-607` lines in `src/cmd/doc/main.xu`).
- **Binary Size**:
  - Specialized static `regexp` patterns via `compile_ascii`, `compile_ascii_byte`, and `compile_utf8_dfa` to prune dead Unicode property, POSIX class, and extended-escape tables (`src/regexp/`, `src/xu/checker/modules.xu`): `regexp_log_ops` `-66.0 KB` (`-30.7%` macOS) / `-70.9 KB` (`-26.3%` Linux), `regexp_search_cap` `-49.5 KB` (`-23.1%` macOS) / `-51.0 KB` (`-19.1%` Linux).
  - Compacted `ce_slash_copy_short` into an 8-byte SWAR loop with a packed 64-bit tail (`src/runtime/core/float.xu`) and deduplicated `..` path trimming in `toolpath.real_path` (`src/internal/toolpath/mod.xu`): `bin/xu-fmt` reduced `-16.5 KB` (`132,530 → 116,018` B, `-12.5%`).
  - Compacted Linux static ELF code offset alignment from `4096` to `16` bytes (`src/xu/obj/elf.xu`) and aligned `-j 1` / `-j N` 16-byte function padding in `par_codegen.xu` (`linux-x64` minimal static binary `15,696 → 4,000` B, `-74.5%`).
- **Runtime Efficiency**:
  - Added ARM64 64-bit `adds`/`subs` + signed `b.pl`/`b.mi` (`>= 0` / `< 0`) branch fusion (`src/xu/codegen/arm64_base_helpers.xu`, `src/xu/codegen/arm64_base_stubs.xu`), ARM64 multi-use (`2..6` uses) `BIN_SHL -> BIN_ADD` clone-sinking for folded shifted-register `add`/`ldr` (`src/xu/opt/opt_fold_p3.xu`), and `orig_tail`-bounded block-local scalar IV step sinking (`opt_sink_local_iv_step` in `src/xu/opt/opt_fold.xu`): `plb2_nqueen` retired instructions reduced `7.64B → 5.95B` (`-22.2%`).
  - Added equality-barrier loop-header jump-threading bounds along with bit-algebra, GVN range, SLP, and slice/drop reuse refinements (`src/xu/opt/opt_jump_thread.xu`, `opt_bit_algebra.xu`, `opt_gvn_ranges.xu`, `opt_slp*.xu`, `opt_slice_recycle.xu`, `opt_drop_reuse.xu`): `ip_radix_lpm` `-14.7%` runtime (`-8.9%` instructions), `bm25_search` `-11.5%` instructions.
- **Memory Footprint**:
  - Added dynamic-limit offset-IV and read-site bounds in local slice width narrowing (`src/xu/opt/opt_local.xu`, `opt_local_narrow_aux.xu`, `opt_local_intervals.xu`, `opt_local_narrow_acc.xu`) plus co-inductive struct-slice narrowing across pre-BCE 1-arm clamp diamonds and `MI_SELECT` `x - min(x, y)` updates (`src/xu/opt/opt_struct_slice_narrow.xu`, `opt_struct_slice_narrow_vrp.xu`): `bm25_search` Peak RSS `6.64 → 3.48 MiB` (`-47.6%`), `order_book_match` Peak RSS `7.58 → 4.06 MiB` (`-46.4%`, `OrderBook.o_qty` `8B → 1B`), `ip_radix_lpm` Peak RSS `5.94 → 3.92 MiB` (`-34.0%`).
  - Added `release_medium_pages` OS physical page reclamation (`MADV_FREE_REUSABLE` on macOS, `MADV_DONTNEED` on Linux, `MEM_RESET` on Windows) for cached `>= 256 KiB` medium heap blocks when cache exceeds `1 MiB` (`src/runtime/core/core.xu`, `src/runtime/core/heap_release.xu`).
- **Runtime & Correctness Hardening**:
  - Integrated OS-level futex / macOS `ulock` / Windows `WaitOnAddress` worker parking and stack sizing refinements (`src/runtime/core/sched.xu`, `sched_os.xu`, `sched_stack.xu`), WASI argv/env/path/readdir bounds validation (`src/runtime/core/host_wasi.xu`), and `host_argc` fast path (`src/runtime/ABI.json`).
  - Fixed a dangling `&f.instrs[aii]` borrow across `shl_prepend_instr` reallocation in `opt_fold_loop_iv_vrp` (`src/xu/opt/opt_loop_vrp.xu`).

---

## Xu 0.20.5

- **Compile Speed**:
  - Replaced dense `opt_locals` exit matrix with sparse CSR representation and postorder store-gated DSE (`src/xu/opt/opt_local.xu`).
  - Eliminated per-round allocations in `opt_fold_with`, added `bmay` early exit, and added linear block merging (`src/xu/opt/opt_fold.xu`, `src/xu/opt/opt_fold_sink.xu`).
  - Accelerated `dc_compute_nn_ext` with an O(1) dominator-tree edge-dominance fast path and hoisted wrap-joins (`src/xu/opt/opt_divc_magic.xu`).
  - Added O(N) early-exit pre-checks and hoisted wrap-joins across post-mid passes (`src/xu/opt/opt_divc_slice.xu`, `src/xu/opt/opt_loop_push_slice.xu`, `src/xu/opt/opt_local_const.xu`, `src/xu/opt/opt_fold_sink.xu`).
  - Eliminated quadratic scans, dead-IR work, and redundant reallocations across loop unroll, LICM, if-conversion, jump threading, slice VRP, struct-slice narrowing, push coalescing, drop reuse, dominator forwarding, `divc`, and inliner passes.
- **Binary Size**:
  - Omitted the Mach-O `__DATA_CONST` segment when no libSystem imports are needed.
  - Specialized unused `netpoll` runtime hooks (requiring scheduler or signals before activation).
  - Dropped redundant ARM64 16-byte function/loop padding, allocated `MI_LOAD_FN_ADDR` directly, and enabled ARM64 block peephole compaction across call/string blocks and leaf functions (`bin/xu` reduced to `9,948,656` B).
  - Outlined `StrErr` literal/owned and cold/large struct interface boxing, and compacted runtime backtrace, panic, errno/int formatting, scheduler, channel, and `mcache` slow paths.
- **Runtime Efficiency**:
  - Expanded the small allocator to 25 fine-grained size classes with an inlined small-class fast path and restored 1024-byte `M` stride.
  - Promoted `str_push` loop descriptors to registers with deferred constant-length NUL writes.
  - Extended affine rematerialization to constant shifts and live-covered bases, hoisted single-instruction ARM64 constants in small cold-call loops (keeping zero LHS inline for `BIN_SUB`), and tightened `BIN_AND` non-negative range tracking in the 4×32 SIMD loop vectorizer.
- **Memory Footprint**:
  - Unmapped grown-out big string and map buffers on hosts without `mremap` (macOS).
  - Classified bounded runtime error helpers for tiny coroutine stack slabs.
- **Correctness Fixes**:
  - Hardened the `--fast` single-pass register allocator (`src/xu/codegen/regalloc_fast.xu`, `src/xu/codegen/arm64_base.xu`, `src/xu/codegen/x64_base_stubs.xu`): fixed single-block back-edge liveness (`def_pos`), initialized float temp masks from MIR types, excluded float locals and over-cap params using ABI parameter-register limits (ARM64 `8`, x64 SysV `6`, Win64 `4`), and guarded Pass 3 rematerialization and Pass 4 caller-saved allocation to single-slot non-float temps.
  - Fixed speculative mutation of `loc_node` and `temp_node` in `analyze_fast_entry` (`src/xu/codegen/arm64_base_helpers.xu`) by snapshotting state and committing only when a block is skipped.
  - Skipped dead outgoing edges of noreturn blocks in jump threading.

---

## Xu 0.20.4

- **Compile Speed & Function-Cache Determinism**:
  - Extended stdlib function caching down to 32 MIR instructions (`FN_CACHE_MIN_INSTRS = 32`) while exempting small user-called stdlib helpers (`< 160` MIR instructions, 1-hop) via `FN_CACHE_INLINE_MIN_INSTRS` and mixing eligibility into transitive cache hashes for cross-program soundness (`src/xu/driver/fn_cache.xu`).
  - Fixed cold-vs-warm DFE determinism on codegen-inlined `bits_hw_entry_ex` and pre-codegen stub relocation scanning (`src/xu/opt/opt_dce.xu`, `src/xu/driver/driver_cli.xu`, `src/xu/driver/driver.xu`).
  - Replaced opcode predicate chains with bitmask lookups (`src/xu/mir/helpers.xu`), switched function-label sorting to bottom-up merge sort (`src/xu/opt/opt_inl_body.xu`, `src/xu/driver/fn_cache.xu`), and eliminated quadratic `O(nf²)` caller scans and unnecessary warm-hit work across 4 IPA passes (`opt_const_slice_ref_len_prop_ex`, `opt_elide_ro_wide_param_copies_unit`, `opt_elide_ro_str_arg_clones_unit`, `opt_struct_slice_reset_reuse_unit`): warm self-build `5.70s → 4.34s` (`-23.9%`), `timings-pass-mid` `1,647 → 419 ms` (`3.93x`), cold self-build `55.25s → 53.56s`.
- **Binary Size**:
  - Compressed Unicode classification and case tables into deduplicated 16-rune block tables (`src/unicode/`, `-99–115 KB` on `regexp` binaries).
  - Compacted `regexp` static ASCII frequency rank and Unicode property lookup/range tables (`src/regexp/parse.xu`, `src/regexp/unicode_props.xu`, `-10.8 KB` `__text`, `regexp_search_cap` / `regexp_log_ops` `248 KB → 231 KB`).
  - Unrooted unreachable stdlib `@pcc` kernels from DFE (`src/xu/driver/driver.xu`, `-33 KB` on `http_concurrent`) and specialized unused signal runtime hooks (`sig_live` across `src/xu/mir/helpers.xu`, `src/xu/lower/lower_expr.xu`, `src/xu/opt/opt_dce.xu`, `src/xu/opt/opt_pcc.xu`, `src/xu/driver/fn_cache.xu`, dropping `thread_ring` and `onebrc_parallel` `99.5 KB → 83.0 KB`).
- **Runtime Efficiency**:
  - Cached the x86-64 SSSE3 CPUID probe for hardware Base64 dispatch (`src/xu/codegen/hex.xu`).
  - Restored small user-called stdlib inlining under hermetic `fn_cache` (`strings_io` `-40.9%`, `string_count` `-29.4%`, `string_repeat` `-18.4%`, `skynet` `-3.4%`–`-5.4%`).
- **Memory Footprint**:
  - Unmapped grown-out large heap buffers on hosts without `mremap` (macOS, `src/runtime/core/core.xu`, `src/runtime/core/heap_release.xu`, `-23%` to `-42%` RSS on growing-buffer workloads including `btree_index`, `plb2_bedcov`, `heap_priority`, and `lsm_compaction`).
  - Lowered Windows PE `SizeOfStackCommit` from `4 MiB` (`0x400000`) to `64 KiB` (`0x10000`) while keeping the `16 MiB` reserve and `__xu_win_chkstk` stack probing (`src/xu/obj/pe.xu`, `src/runtime/core/sched_os.xu`, saving `3.94 MiB` of eager committed stack RAM per Windows x64/ARM64 process).

---

## Xu 0.20.0

- **Breaking Changes**:
  - **Removed `let` bindings and `extern` `let` declarations**: `let` is no longer a keyword and is rejected with a migration diagnostic. Use `name := value` / `$name := value` for local bindings, `T(value)` for explicit scalar conversions, `Iface(value)` for `struct@` boxing, helper functions (parameters/returns) for `temp`/`any` boxing or explicit `$&T` reborrowing, and `static` / `$static` in `extern` blocks.
  - **Removed `?:` ternary operator**: `cond ? a : b` is rejected with a migration diagnostic. Use `match cond { true { a } false { b } }` or `if`/`else`. The Option-shaped `??` coalesce operator is unaffected.
- **License Change**:
  - **Adopted `Xu Commercial License 1.0`** (`SPDX-License-Identifier: LicenseRef-Xu-Commercial-1.0`): Free for personal, non-commercial, and evaluation use; commercial, production, and AI/ML training uses require a separate written commercial license (see [xulang.org](https://xulang.org)).
- **Language & Tooling**:
  - **Boolean `match` subjects**: `match` now accepts `bool` subjects with `true` / `false` patterns, `true | false`, guards, `else`, and full exhaustiveness checking for both statement and expression forms (including definite-return and `>>>` definite-assignment analysis).
  - **AST Cache**: Bumped `XUPA_FORMAT_VERSION` from 6 to 7 for `NK_ARM_BOOL`.
  - **LSP & Formatter**: Removed `let`, `return`, `throw`, `break`, and `continue` from the LSP keyword table (`src/cmd/lsp/main.xu`) and removed obsolete ternary spacing rules from `src/xu/printer/printer.xu`.
- **Checker, Runtime, Optimizer & Stdlib Quality Hardening**:
  - Unified exhaustive `match` termination across checker/throw/borrow (`match_check.xu`, `target_query.xu`, `throw.xu`, `stmt.xu`).
  - Fixed `net/dns` tx_id & record parsing, `crypto/cipher/modes_ext` CCM and `crypto/argon2` error propagation, and added `encoding/toml` strict numeric getters (`get_int_strict`, `get_f64_strict`, `get_in_int_strict`, `get_in_f64_strict`).
  - Consolidated the keyword table into `src/xu/token/token.xu` (`lookup_keyword_range`) and eliminated `make xu` div-by-zero false positives.
  - Fixed `xuos` DNS cache init/lookup race (`host_xuos_net.xu`, `host_xuos_fs.xu`) and hardened Chase-Lev `steal_work` shared slot read with `atomic_load` (`src/runtime/core/sched.xu`).
  - Unified MIR `instr_defines_a` predicates across 10 optimizer passes and 2 codegen files; hardened non-XuOS stubs, pruned dead AST/token slots and internal `(M...)` diagnostic tags, enabled `soft_errors` in `xu map`/`xu doc`, and added `math/big` `text_base_checked` / `sqrt_checked`.

| Previous syntax | Xu 0.20.0 syntax |
| --- | --- |
| `let x: i32 = 3` | `x := i32(3)` |
| `let $x: int = 1` | `$x := 1` |
| `let e: temp = v` | `fn box_temp(v temp) temp { << v }`; `e := box_temp(v)` |
| `let e: Iface = S{...}` | `e := Iface(S{...})` |
| `let s: &int = x` | `s := &x` |
| `let p: $&int = &*r` | `fn reb(r $&int) $&int { << r }`; `p := reb(&*r)` |
| `extern "C" { let sym u64 }` | `extern "C" { static sym u64 }` (`$static` for mutable) |
| `cond ? a : b` | `match cond { true { a } false { b } }` |

---

## Xu 0.19.3

- **Cross-Architecture Runtime Optimizations (R65–R70)**:
  - **x86_64**: Expanded leaf-except-noreturn GPR pools to include `rbp`/`r15` under `!emit_cfi` with cold-call restore (`src/xu/codegen/x64_base_stubs.xu`, `src/xu/codegen/x64_base_isel.xu`, `hmac_pbkdf2` `-47.7%` / `0.75x` vs Clang `-O3`, `sha256_compute` stack ops `-68.3%`); added CPUID-gated universal SSSE3 hardware Base64 encode/decode (`src/xu/codegen/hex.xu`, `base64_codec` `-28.8%`); added 32-bit unsigned `divl` and multi-predecessor nonzero guard elimination (`src/xu/opt/opt_divc_p3.xu`, `src/xu/codegen/x64_base_opt.xu`); gated `test+cmovne` CRC32 bit-cond-xor (`opt_bit_cond_xor_arch`) and sparse loop jump tables (`opt_dispatch_jtab_arch`) for x86_64; added `opt_sink_br_sub`, spilled-temp `cmp reg, imm32` reuse, and AVX FP-domain `vmovddup` (`src/xu/codegen/x64_vec32.xu`).
  - **ARM64**: Marked `MI_VPACK128` float operands in `ra_fp_mask` (`src/xu/codegen/regalloc.xu`, `q8_gemv` `dup_gpr: 16 -> 0`, `mov16b: 13 -> 6`); exposed `x16`/`x17` to pure call-free/asm-free/switch-free small-local leaves (`src/xu/codegen/arm64_base.xu`, frameless `sd_update`); added lazy-`uses` single-use-verified post-GVN constant-bound 2-insn unsigned BCE range-guard folding (`opt_fold_const_range_guard` in `src/xu/opt/opt_cfg.xu`, `sd_update` `guard_cset: 3 -> 0`); added Myers companion-counter BCE (`comp_loc`, `myers_diff` `-5.4%`); added outer-preheader integer and high-frequency FP `cost==1` constant hoisting (`src/xu/opt/opt_licm_extra.xu`); and folded dominated non-zero `BIN_OR` branches in GVN (`opt_gvn_p7.xu`, `opt_gvn_effects.xu`, `opt_gvn_mem.xu`).
  - **Wasm32**: Added compact string/data packing and `>128`-function reordering (`src/xu/codegen/wasm_size.xu`, `src/xu/codegen/wasm_base.xu`).
- **Algorithmic & Mid-Pipeline Compile-Time Reductions (R65–R69)**:
  - Added $O(1)$ `LoopQueryCache` (`lqc`) in `inv_*` BCE helpers, monotonic epoch suffix bounds for GVN `w.hdrs`, `NssfFnInfo` loop caching, `gvn_diff_query` short-circuits, $O(N)$ `opt_fold_trivial_nonneg_cmp`, lazy SLP/vectorization/element-BCE analyses, and $O(B^4) \to O(B)$ loop push-slice cleanup (`http_router_parse` `-35.1%`, `roaring_bitmap_ops` `-34.8%`, `awfy_havlak` `-34.6%`, `make xu` self-host `-10.2%`).
- **Concurrency, Relational BCE & Formal Verification (9/9 Pillars)**:
  - Added verified lock-free `core/sync.ChaseLevDeque64` work-stealing deque and Octagon relational difference-bound BCE (`src/xu/opt/opt_octagon.xu`).
  - Expanded three-pillar formal verification (`scripts/verify_formal_pillars.py`, 9/9 PASS) and paired optimization regression guards (`scripts/test_opt_guards.py`, 9 → 22 guards).
- **Soundness & CI/Tooling Fixes**:
  - Fixed `temps_nslots` synchronization across `opt_loop_vec`, `opt_loop_push_slice`, `opt_slp`, `opt_v128`, `opt_jump_thread`, and `opt_inline` (25/25 cross-target `XU_VERIFY_MIR=1` PASS); fixed `xu_mir_mfn_copy` bounds under `opt_pass_tv`; updated `scripts/tests/wasm32_smoke.sh` for current freestanding/WASI ABIs.

---

## Xu 0.19.2

- **Optimizer Soundness Hotfix (`opt_const_stack_arr`)**:
  - Fixed dead initialization-store cleanup in `src/xu/opt/opt_const_stack_arr.xu` (`csa_fold_and_cleanup`) to treat untracked derived pointers (`MI_BIN` `base + var` dynamic-offset accesses, out-of-range offsets, untracked `MI_COPY`), direct `MI_LOAD_LOCAL` reads, and block-terminator references as live buffer reads, preventing read-only stack-promoted arrays (`<= 128 B`) with mixed constant-offset and dynamic-offset reads from having their initialization stores deleted (fixes `jpeg_dct_rle` uninitialized stack read miscompilation across all 6 platforms).
  - Hardened Step 3 `t_derived_ok` escape propagation to enforce explicit fixpoint convergence (up to 16 iterations, conservatively disqualifying on non-convergence).
  - Added mixed constant + dynamic read-only stack-array regression coverage to `test_r62_const_stack_arr` in `scripts/test_opt_guards.py`.

---

## Xu 0.19.1

- **Nim-Inspired Compiler Evolution (Stages 1–3)**:
  - **Stage 1 (Incremental & Parallel Frontend)**: Added binary user-package AST cache (`.xuast`/`.xub`, XUPA v6, `XU_NO_USER_CACHE=1`) preserving `@prototype` constraint checks, deterministic parallel multi-file package parsing (`par_parse_pkg_files`, `XU_NO_PAR_PARSE=1`), typed public interface summaries (`.xui`, XUIF v1) with early cutoff (`iface_cutoffs=N/M`), and generalized `--ic`/`--fast` user-package function-level caching (`XUFC v7`); documented `--ic`, `--plugin`, `XU_IC`/`XU_PLUGIN`, and `--size-aggressive` in CLI help and shell completions.
  - **Stage 2 (`strictNotNil` Path Facts & Comptime Reflection)**: Added 4-state path-fact and alias tracking (`PF_UNREACHABLE`/`PF_EMPTY`/`PF_SAFE`/`PF_MAYBE`) with static lint rules `XL009` (unguarded nullable pointer dereference) and `XL010` (provably redundant null/empty check), multi-hop non-zero field guards with prefix-precise invalidation, struct field `@tag("...")` / `f.tag` / `field_tag(T, i)`, and `enum` reflection (`for const v in @variants(E)`, `variant_count`, `variant_name`, `variant_payload_count`, `variant_disc`).
  - **Stage 3 (Typed IR Plugins & `=sink` Reuse)**: Added deterministic post-typecheck Typed IR JSON export (`xu introspect --typed-ir`, JSONL `{"cmd":"typed_ir"}`), repeatable `--plugin <path>` / `XU_PLUGIN` execution with full second-pass type/borrow re-verification and cache isolation, and explicit `=sink` in-place overwrite reuse (`dst = ~src`, `dst = src[lo:hi]`) for owning `string` and POD slices (`XU_NO_SINK_REUSE=1`).
- **Three-Pillar Formal Verification & Machine-Code Byte Audit**:
  - Added in-compiler single-pass MIR pass translation validation (`src/xu/opt/opt_pass_tv.xu`, covering GVN and BCE) paired with Z3 `QF_ABV` semantic verification (`scripts/test_pass_translation_verify.py`).
  - Added emitted machine-code byte differential verification (`scripts/tools/mc_diff_verify.py`, `scripts/test_mc_diff_verify.py`) across ARM64, x86-64, and Wasm32+SIMD128 `.text`/`.wasm` output.
  - Unified all 6 high-assurance suites under `scripts/verify_formal_pillars.py` and wired them into `scripts/hardening_gate.sh`.
- **Verified (`@pcc` `XUPCC001`) & Supersonic Standard Library**:
  - Shipped `@pcc`-certified supersonic `compress/lz4` (`fast.xu`, `verified.xu`) and `compress/zlib` / `compress/flate` (`verified.xu`, zero-allocation `deflate_framed_into` and `zlib_stamp_frame_inplace`).
  - Shipped `@pcc`-certified 4/8-way hardware-pipelined AES-GCM with 4-block Karatsuba GHASH (`src/crypto/cipher/gcm_verified.xu`, `src/xu/codegen/aes.xu`) and verified 4-way NEON / 2-way SSE2 `crypto/chacha20poly1305` & XChaCha20 (`src/crypto/chacha20poly1305/verified.xu`, `src/crypto/poly1305/mod.xu`, `src/runtime/core/host_crypto_sw.xu`).
- **Optimizer, Codegen & 3-Axis Slimming (R55–R64)**:
  - Landed optimizer rounds R55–R62: non-recursive counted-IV interval lookup above depth 4, intra-block dead ARM64 spill-store elimination, struct-slice field narrowing ordering / constant byte offsets / power-of-2 shift strides (`shl >= 3`), generalized struct-slice VRP BCE for cursor locals / rotated IVs / compound unsigned guards, branchless `trip <= 4` constant-trip full unrolling, sparse loop jump-table density & bitmask-guard peeling (`opt_jtab.xu`), CRC32/AES serial-shift bit-algebra (`opt_bit_algebra.xu`), ARM64 redundant same-block `cmp`/`cmn`/`tst` elimination & `dead_out` fix, and constant stack-array load folding (`opt_const_stack_arr.xu`).
  - Executed 3-axis slimming: removed 4 dead opt passes and 0-caller legacy functions while consolidating shared helpers into `src/xu/opt/opt_mir_util.xu` (`-1,914` net lines in `src/xu/`, `-82 KB` on `bin/xu`); gated ARM64/x64 task/HW/atomic stubs & `__xu_symtab` on demand with post-opt DFE and `--size-aggressive` (`hello` `__text` `-54.1%`, `aes128`/`aes256` file `-33.0%`); added ARM64 prologue/epilogue/call-site and block-level `stp`/`ldp` pairing plus redundant `mov` peepholes.
  - Added the paired optimization-guard regression suite (`scripts/test_opt_guards.py`, 9/9 guards).
- **Soundness & Correctness Fixes**:
  - Hardened SLP non-escaping address provenance across dynamic offsets with `MI_STORE_LOCAL` invalidation (`opt_slp.xu`, `opt_slp_la.xu`) and fixed leaf-inliner `scope_id` remapping (`opt_inline.xu`).
  - Gated automatic `@pcc` verification on `use_ra && !eff_fast` (`src/xu/driver/driver.xu`) so `--fast` builds importing `@pcc` stdlib packages succeed without `XU_NO_PCC` while preserving explicit `--emit-pcc` / `XU_VERIFY_PCC=1`, and added `fo_color_fallback_local` $O(N)$ block-local spill-slot reuse (`src/xu/codegen/frame_opt.xu`) for oversized functions.
  - Restored package-local `push_u32_be` in `src/compress/zlib/stream.xu` and added whole-package `xu check` plus multi-block/empty `zlib.copy_stream` round-trip and Python interop regression checks.

---

## Xu 0.19.0

- **Language, Compiler & Metaprogramming**:
  - Added first-class portable 128-bit SIMD types and WebAssembly SIMD128 backend lowering alongside stdlib kernels.
  - Added `const` generics, `@layout` deterministic memory views, view bounds-check elimination, interface devirtualization / guarded devirtualization (GDV), read-only wide-parameter elision, cross-target `comptime` queries, `xu size` binary/module size reporting, and `--strip` Wasm symbol redaction.
  - Added automatic differentiation MIR (`@grad` / `@custom_vjp`), proof-carrying code certificates (`@pcc`) with soundness hardening, GPU kernel emitters (`@kernel` targeting MSL and SPIR-V), `#gpu/ukernel`, and `#xacp` perception primitives.
  - Unified split stdlib modules and hardened lazy initialization and IPO boundaries; expanded AST cache concurrency hardening and CLI help/shell completions (`strip`, `run`, `size`, `pcc`, `kernel`).
- **XUSCRIPT-2 & Sandboxing**:
  - Upgraded the scripting container/runtime to `XUSCRIPT-2` with single-pass StackMap verification, safepoint/IC/tiered AOT deoptimization, copy-on-write (`COW`) forking, deterministic replay, 4D fuel sandboxing, verified hot-swap rollback, and bounded vectors.
- **Runtime, Concurrency, GPU & Memory**:
  - Added a 3-tier elastic coroutine stack with physical memory shrinking, Windows lazy-commit TEB/`chkstk` guard probing, arena pooling, and MIR bounded stack tiering.
  - Added zero-copy host GPU buffer binding, shared buffer pointers, `ComputePass.write_buffer`, and `Mapping.advise_dontneed`.
  - Added Abort Gate, $O(1)$ bulk detach, and split wake-up to `core/sync` `WaitQueue`.
- **Standard Library & Companion Ecosystem**:
  - Added `ByteSet`/`SearchValues`, `FrozenMap`/`FrozenSet`, `BytePipe`, `RefSpan`, comptime JSON/HTTP codec and static router, `IoStep`, `IndexedHeap`, and standalone `xulang-org/xllm` integration for LLM inference/benchmarking scripts.
- **Optimizer & Codegen Rounds (R43–R53)**:
  - Implemented 16B `sret` two-register (`reg2`) ABI, page-convex LICM, IPA read-only argument promotion & borrow elision, POD slice lifecycle reuse, hot-leaf inline budgets, XOR tree factoring, mixed-struct & histogram slice narrowing, co-inductive and arena bounds-licensed VRP/BCE, `BIN_V32_SHUFFLE` SLP vector fusion, native `VF=16` `BIN_V16B_EQ` byte-equality count reduction emitters (`ARM64` `uaddlv` / `x86-64` `psadbw`), and Z3-backed dead-trap probes.
- **Code Quality & Deduplication Audit (Waves 1–6)**:
  - Consolidated duplicate implementations across compiler optimizer passes (`src/xu/opt`), codegen/MIR/checker, `runtime/core`, `crypto` (`field25519`, `sm4/gcm`, `gmtls`, `sm9`), `net/http2`, `internal/platform` (window event queues, audio dummy drains, Metal LUT, GPU stats), `ui/widgets`, `core/{pci,ahci,nvme,xhci}`, `io`, `bufio`, `regexp`, `maps`, `math/big`, `compress/flate`, and `media/xumbridge` across 22 refactoring/fix commits (net `-5,611` lines; 20-line clone coverage reduced from `2.70%` to `1.77%`, structural function duplicates reduced by `-57.7%`).

---

## Xu 0.18.6

- **Optimizer & Performance Fixes**:
  - Added header invariant-exit unswitching (`unsw_try_header_inv_exit` in `src/xu/opt/opt_loop_full.xu`) and 2-block mid-exit counted-loop full unrolling with safe single-def header-escaping temp rewriting (`fu_try_shape_c_midexit` in `src/xu/opt/opt_loop_p11.xu`).
  - Updated `src/xu/opt/opt_loop_bce.xu` (`version_loop_dbg`) to route `MI_ADDR` local slice descriptors through `ptr_under_store` + `inv_resolve_root` + `inv_cand_disjoint` disjointness verification instead of rejecting whenever a hoisted element-buffer pointer store is present, restoring full BCE versioning and downstream optimization on field-arithmetic loops (`x25519_dh`).
  - Added `midexit_unroll_and_addr_bce` and `const_bce_coalesce` regression coverage in `scripts/test_v018_features.py`.
  - Extended `opt_coalesce_adj_bounds` (`src/xu/opt/opt_byte_gather.xu`) to recognize non-negative inline constant indices and coalesce interleaved straight-line slice bounds checks per length group (`blake3_merkle`, `aes`, `plb2_sudoku`).
  - Restored SROA splitting on non-escaping owning structs while propagating `locals_owning` (`src/xu/opt/opt_addr.xu`), exempted arg-0 descriptor growth/slicing calls in `store_ptr_into_local` (`src/xu/opt/opt_loop_bce.xu`), and added exclusive-param `scope_id` disjointness to `opt_dse_block_stores` (`src/xu/opt/opt_fold_p3.xu`).
  - Added direct non-loop `RT_ALLOC`/`RT_ALLOC_UNZEROED` disjoint alias scope tracking (`src/xu/opt/opt_licm_carry.xu`) so SROA'd slice buffers retain disjointness for `.piv` store-to-load loop-carry forwarding, with `dp_piv_carry` regression coverage in `scripts/test_v018_features.py`.
  - Guarded `cold_arm` branch demotion in `src/xu/codegen/regalloc_freq.xu` (`ra_compute_call_weights_ex`) by loop depth so call-containing loop arms retain callee-saved register priority, and capped non-FP constant `0` register weight in `src/xu/codegen/regalloc.xu` so zero constants do not displace loop values from callee-saved registers (`fib`, `osprey_fib`, `physics_collision`), with `ra_callee_saved_loop_call` coverage in `scripts/test_v018_features.py`.
  - Added ARM64 32-bit `ldp w`/`stp w` and `ldp s`/`stp s` pairing (`a64_pair32`, `src/xu/codegen/arm64_base_helpers.xu`, `arm64_base_stubs.xu`), Z-flag-only `subs`/`adds` + `b.eq`/`b.ne` countdown branch fusion on ARM64, and `zf_reg`-backed redundant `test` elimination for direct branches on x86-64 (`src/xu/codegen/x64_base_isel.xu`), with `arm64_ldp32_and_countdown` coverage in `scripts/test_v018_features.py`.
  - Unified all product version strings (`xu`, `xu-setup`, `xu-desktop`, and `scripts/module_versions.py`) around the single `toolpath.toolchain_version()` source in `src/internal/toolpath/mod.xu`.
- **Memory-Safety Hardening (Batch M1 — Runtime, Stdlib & `unsafe` Gates)**:
  - Made interface/error box refcounting (`BOX_RC` retain, release, and `as` unboxing in `src/xu/lower/lower_resource.xu`, `lower_iface.xu`, `lower_err.xu`) atomic via `shared_atomic_load`/`shared_atomic_add`.
  - Replaced non-atomic MT free tag updates in `free_owned` and `free_checked` (`src/runtime/core/core.xu`) with `atomic_cas`, and preserved aliased self-elements in `slice_push` across buffer reallocation.
  - Added integer-overflow, match-distance, pointer-tag, and slice-bounds hardening across `src/slices/mod.xu` (`repeat_*`) and `src/runtime/core/` (`ffi.xu`, `map.xu`, `core_extra.xu`, `fnval.xu`, `iface.xu`, `err.xu`, `intrin.xu`, `sched_os.xu`).
  - Checked `mprotect` return status in `map_task_stack`, added 16 KiB `PROT_NONE` guard pages with 32 KiB stride in `map_tiny_stack` on macOS/Linux, and guarded XuOS ST `task_exit` stack-cache unmapping with `!xuos_stack_slab_enabled()` (`src/runtime/core/sched.xu`).
  - Enforced `unsafe` blocks for `atomic_load`/`atomic_store`/`atomic_add`/`atomic_cas(c_ptr)` (`src/xu/checker/call.xu`) and `c_call6` (`src/xu/checker/call_hosted.xu`).
- **Memory-Safety Hardening (Batch M2 — MIR Lowering & RAII/Move Safety)**:
  - Fixed odd-aligned `-95` bound method values (`src/xu/lower/lower_fnval.xu`, `lower_expr.xu`) via `__xu_bm_wrap_<fi>` heap-boxed receiver wrappers when static/place alignment `< 2`, fixed closure captures to retain `sync.Shared#T` / `!w.owns` views / erased function values (`closure_cap_moves`, `clone_into`), and marked `locals_owning[slot] = true` (`lower_stmt.xu`, `lower.xu`) paired with pre-inline `opt_addr` + `opt_fnval_zero_env_drops_ex` (`src/xu/opt/pipeline.xu`, `opt_addr.xu`) to preserve zero-env devirtualization.
  - Fixed `($&e) as T` interface unboxing (`lower_err.xu`), `Interface(val)` `-93` temp freshness (`lower.xu`, `lower_stmt.xu`), RHS-before-address evaluation for `xs[i].f = rhs` (`lower_expr.xu`), recursive `type_contains_ref` for deferred temporary scopes (`lower.xu`, `lower_expr.xu`), `while` condition move barriers (`checker/stmt.xu`), dynamic drop-flag propagation on conditional moves (`OP_AND`/`OP_OR`/`else if`/`?:`/`get_or`/`>>>`), `>>>` shadowing-let rejection (`checker/stmt.xu`), `xu.scope` argument evaluation before `xus_cnt` increment (`lower_scope.xu`), and `__xu_scope_wrap_`/`__xu_det_wrap_` cleanup for throwing or owning spawned `xu` calls (`lower_scope.xu`, `lower_chan.xu`).
- **Memory-Safety Hardening (Batch M3 — Borrow & Ownership Verification)**:
  - Enabled `borrow_check_fn` across all user code, external packages, and public stdlib modules (`mod_needs_borrow_check` in `src/xu/checker/checker.xu`), paired with `fn_alias_safe` in `src/xu/lower/lower.xu` so unchecked `runtime/core` and `xu/*` compiler internals never receive unsound `noalias` hints, while fixing 10 stdlib borrow conflicts (`src/archive/zip/`, `src/crypto/ecdh/`, `src/image/`, `src/net/http/`, `src/ui/`) and 14 compiler UAF/aliasing bugs (`src/xu/lower/`, `src/xu/opt/`).
  - Fixed `path_lcp(PATH_ROOT, PATH_ROOT)` (`src/xu/borrow/path.xu`) and upgraded field-path encoding from base-64 to base-512; hardened captured `_env` borrow/mutation/reborrow tracking (`borrow.xu`, `borrow_stmt.xu`, `path.xu`) and `expr_ref_origin` (`scope_move.xu`).
  - Blocked `map[K]Wrap`/`map[K][$]T` reference-bearing map values (`checker/layout.xu`), `lview` (`self`/`for`) dynamic `as`-consume (`checker/scope_move.xu`), partial-move calls & `field_get`/`field_get_mut` (`checker/method.xu`, `checker/comptime.xu`), `@obligation` boxing (`checker/modules.xu`), `$&` mut-ref container moves/closures (`borrow.xu`, `borrow_stmt.xu`), and `xu.scope` shared pin conflicts & trailing arm-local escapes (`borrow.xu`, `borrow_stmt.xu`, `borrow/comptime.xu`).
- **Memory-Safety Hardening (Batch M4 — MIR Optimizer Soundness & Regression Suite)**:
  - Fixed 18 MIR optimizer soundness bugs across bounds-check elimination, escape/promotion analysis, speculation, and GVN/DSE: signed wrap guards for `hdr_off`, `sq_bound`, and `lower_only` in `opt_loop_bce.xu`/`opt_loop_sr.xu`; converged whole-function aliasing in `store_ptr_into_local` (`opt_loop_bce.xu`); CFG block-order comparisons in `opt_loop_heap_bce.xu`; standalone `BIN_GE` `"bounds"` signed vs unsigned `"u"` classification & coalescing (`opt_byte_gather.xu`, `opt_local_const.xu`); lower-bound inference & store checks (`opt_byte_gather.xu`); `RT_TASK_SPAWN*` and `_xu_main` mutual-recursion detection for BSS promotion (`pipeline.xu`); write-only local slice ownership & nullity checks (`opt_local_p4.xu`); converged `.s1cell` interprocedural fixpoints & intra-block ordering (`opt_local_p4_slice.xu`); `lo <= hi` slice-reuse guard, Transform A1 pure-temp escape check, and converged `ptr_loc` escape analysis (`opt_drop_reuse.xu`); `bytes_new` clone-elision target validation (`opt_clone_elide.xu`); descriptor disjointness (`opt_loop_push_slice.xu`); speculative `MI_LOAD_PTR` hoisting & store offset checks (`opt_licm_carry.xu`, `opt_licm.xu`); `fn_alias_safe` reference-only `scope_id` propagation (`lower.xu`, `lower_expr.xu`); unsigned `"u"` branch facts/folding in GVN (`opt_gvn_effects.xu`, `opt_gvn_mem.xu`); `@20000+` `sret` `fresh_buf_safe` invalidation (`opt_gvn_p7.xu`); and whitelist `no_free_b0`/converged `loc_esc` in `opt_fold_p3.xu`.
  - Expanded `scripts/test_memory_safety.py` with M1–M4 compile-time and runtime regression coverage across optimized, `--no-opt`, and `XU_DEBUG_FREE=1` modes.
- **Optimizer & Performance Fixes (Batch 1)**:
  - Updated `src/xu/opt/opt_byte_gather.xu` (`drc_avail_strictly_doms` in `opt_dom_and_ro_buf_const` Step 3A) to prevent forwarding loop-defined non-constant SSA temporaries across natural loop boundaries into exit blocks, restoring counted-loop 4× unrolling and NEON/x64 IV-reduction vectorization for loops rotated before `opt_unroll_ex` (`nested_loop`, `fn_val_sum`, `match_sum`).
  - Added the `codegen_loop_canary` regression check in `scripts/test_v018_features.py` covering output equivalence and macOS ARM64 NEON `.2d` / 4× table-lookup codegen.
- **ELF Binary Size Fix**:
  - Updated `src/xu/obj/elf.xu` (`elf_linux_static_code_vaddr`, `elf_write_linux_static_executable`) to place `.text` at a 4 KiB-aligned file offset (`code_off := elf_align_up(ro_end, 4096)`) while keeping `p_align == page` (64 KiB on `linux-arm64` and `linux-loongarch64`), trimming `PT_LOAD` (`PF_R`) to `ro_end` and using a zero-length `PT_GNU_RELRO` on static-PIE binaries with no writable segments (~60 KiB binary size reduction on 64 KiB-page Linux targets).
- **x86-64 Codegen**:
  - Updated `src/xu/codegen/x64_base_helpers.xu` (`x64_divmod`) and `src/xu/codegen/x64_base_opt.xu` (`x64_emit_guarded_idiv`) to emit a runtime 32-bit unsigned `div r32` fast path (`(rax | rm) >> 32 == 0`) for variable signed division and remainder before falling back to 64-bit `cqo; idiv`, with `x64_div_bypass` Rosetta regression coverage in `scripts/test_v018_features.py`.

---

## Xu 0.18.5

- **WebAssembly Backend Fix**:
  - Updated `src/xu/codegen/wasm_base.xu` (`wasm_instr`) to skip `mir.MI_NOP` instructions instead of falling through to `unreachable` (`0x00`) when late CFG adjacent-comparison folding (`src/xu/opt/opt_cfg.xu`) clears superseded instructions to `MI_NOP` after `opt_dce`.
  - Added `wasm32-wasi` regression coverage for CFG comparison folding / `MI_NOP` lowering in `scripts/test_v018_features.py` (`wasm_freestanding_and_f32`).

---

## Xu 0.18.4

- **Optimizer & Correctness Fixes**:
  - Fixed unroll-and-jam (`src/xu/opt/opt_loop_jam.xu`) remapping of inner and outer loop-header induction-variable temporaries (`h_in`/`h_out`), added pre-entry materialization of outer-loop invariant operands in `g_pre`, and enforced pre-emit dominance and opcode validation (resolves `llama_quant_infer` miscompilation while preserving 4-row sharing of invariant vector loads).
  - Added regression test `R18_loop_jam_inner_header_iv_remap` in `scripts/test_memory_safety.py`.

---

## Xu 0.18.3

- **Standard Library Additions & Core Upgrades**:
  - Added `database/sqlite` (`options.xu`, `recovery.xu`), `encoding/protobuf`, `log/trace`, `net/dns`, `net/oauth2` (OIDC/JWKS, PKCE, flows, and token sources), `os/atomic`, `time/cron` (parser and scheduler), `net/pool` TTL eviction, `net/smtp` MIME encoding, and `encoding/json` arena encoder (`src/encoding/json/arena_encode.xu`).
  - Upgraded `src/runtime/core/map.xu` SwissTable probing to **16-slot native SIMD** (`NEON` on ARM64, `SSE2` on x86-64, with scalar SWAR fallback under `--no-fp`/`--no-sse`) and **128-bit folded-multiply** hashing.
  - Upgraded `src/strings/` substring search to a **rare-byte-pair SIMD filter** (`BYTE_FREQ_RANK` + 32B/iter vector scan) with **Two-Way $O(n)$** worst-case linear-time fallback, `src/sort/` (`pdq.xu`, `mod.xu`) to branchless **BlockQuicksort (`pdqsort`)**, and `src/index/suffixarray/mod.xu` to **$O(n)$ SA-IS induced sorting**.
  - Optimized `src/crypto/cipher/gcm.xu`, `src/runtime/core/intrin.xu`, and stdlib hot paths with unzeroed allocations, 4-block interleaved CTR pipelining under `XU-CT-CONTRACT v1`, and zero-alloc/SWAR/SIMD fast paths across compression (`flate`, `gzip`, `lz4`, `lzw`, `zstd`, `brotli`, `bzip2`), crypto (`aes`, `chacha20`, `sha1`, `sha256`, `sha512`, `blake3`, `argon2`, `pbkdf2`, `mlkem`, `mldsa`, `sm3`, `sm4`), codecs (`base64`, `hex`, `json`, `xml`, `xun`, `toml`, `yaml`, `csv`), networking (`http`, `http2`, `websocket`, `x509`), `runtime/pprof`, and image codecs.
- **Compiler Optimizer, Codegen & Object Emitters**:
  - Landed MIR middle-end optimization rounds R18–R31: multi-block memory GVN, rotated push-slice fusion, arena promotion, SWAR/subrange BCE, disjoint DSE, 64-bit little-endian byte-gather load combining (`src/xu/opt/opt_byte_gather.xu`), `QF_BV`-sound affine interval jump threading (`src/xu/opt/opt_jump_thread.xu`), cold `>>> (err)` error-path out-of-lining (`src/xu/lower/lower_err.xu`, `src/xu/opt/opt_cfg.xu`), and `TKIND_SWITCH` live-range splitting (`src/xu/opt/opt_ra_split.xu`).
  - Landed Phase 20–31 backend optimizations across ARM64 NEON / ARMv8 crypto, x64 AVX/BMI2/SSE4.2, RV32, and Thumb codegen.
  - Upgraded PE relocation sorting to $O(N \log N)$ heapsort (`src/xu/obj/pe.xu`), ELF symbol lookup to open-addressing indexing (`src/xu/obj/elf.xu`, `src/xu/obj/elf_dyn.xu`), Mach-O `__DATA` BSS layout to 64 KiB page-aligned sizing (`src/xu/obj/macho.xu`), and Linux static-PIE `PT_LOAD #1` to a full page-backed read-only segment (`filesz == memsz == page`) fixing `qemu-user` (`PT_LOAD with non-writable bss`).
- **Runtime, Networking, Crypto, XuOS & Tooling Fixes**:
  - Expanded XuOS v0.50–v0.57 POSIX/184–240 VFS/syscall substrate and zero-heap NIST/RFC crypto primitives (AEGIS-128L/256, TurboSHAKE/KT128/KT256/HopMAC, TupleHash/ParallelHash, AES-FF1/FF3-1, CTR_DRBG/Hash_DRBG/HMAC-DRBG, SP 800-108/56C/Ascon-CXOF128, RFC 9380/9180 KDF).
  - Added HTTP zero-copy request handoff (`core.string_take`), per-connection read/write timeout reduction (`src/net/http/`), and Windows persistent WSAPoll + loopback UDP wake `EventSet` (`src/runtime/core/intrin_event_win.xu`, `src/net/poller/event_set.xu`).
  - Fixed Darwin XACP `ENOBUFS` backpressure & transient TCP write retries (`src/xacp/stdio.xu`), `script` soft-error frontend parsing, `host_xuos` checker nonzero-divisor guards eliminating `XUW02` warning noise in `xu-lsp`, and `xu/rtabi` R5 & compiler file-size contract compliance.

## Xu 0.18.2

- **Runtime Global Slot Isolation (`G_MEDIUM_BYTES` vs `G_FFI_CACHE`)**:
  - Moved `G_MEDIUM_BYTES` from runtime global word `13` to `166` in `src/runtime/core/core.xu`, eliminating a slot collision with `G_FFI_CACHE = 13` (`src/runtime/core/ffi.xu`) where caching freed medium buffers (`>= 32 KiB`) could overwrite the FFI symbol table pointer and trigger a `SIGSEGV` on subsequent `extern "C"` calls.
  - Added cross-platform regression test `R15_medium_freelist_ffi_slot_isolation` (`opt` + `--no-opt`, `debug_free=False`) to `scripts/test_memory_safety.py`.

## Xu 0.18.1

`Xu 0.18.1` supersedes the unpublished `0.18.0` cut and includes all `0.18.0` features listed below alongside a bounds-check soundness fix:

- **Dominator Entry-Block Soundness & Bounds-Check Preservation**:
  - Fixed `block_dom` (`src/xu/opt/opt_loop.xu`) and `licm_dom` (`src/xu/opt/opt_licm.xu`) to return `false` when `target == 0` for non-entry `d != 0`, check block bounds up front, and traverse `TKIND_SWITCH` successors via `mir.switch_succs`.
  - Prevents `opt_post_ifconv_ver_bce` from falsely treating a nested-loop `ver_guard` fast-entry block as dominating entry block `bb0` and dropping outer `ver_guard` bounds checks (such as `XU_TASK_POLL=1` builds of nested slice kernels).
  - Added cross-platform regression test `R14_nested_ver_guard_bb0_task_poll_oob` (`opt` + `no-opt`) to `scripts/test_memory_safety.py`.

## Xu 0.18.0

- **Breaking — `${name}` String Interpolation & Literal `$`**:
  - Switched string interpolation from `$name` / `$$` to `${identifier}` (`src/xu/parser/parser.xu`, `src/xu/parser/expressions.xu`).
  - Bare `$` not followed by `{` (`$`, `$$`, `$1`, `$name`, `$(cmd)`, `CONOUT$`) is now preserved as a literal `$`; `\$` escapes `$` so `\${name}` yields literal `${name}`, while malformed `${...}` raises a parse error.
  - Raw backtick strings, `const` initializers (`src/xu/parser/statements.xu`), `match` string patterns, and `static_assert` messages remain non-interpolating (escape cooking only on normal strings).

- **Borrow Checking Precision, Return-Lifetime Soundness & Structured Diagnostics (`P0-1`, `P0-2`)**:
  - **Path-Sensitive Disjoint Field Borrows & Struct Ref-Field Rebinding**: added 64-ary path encoding in `src/xu/borrow/path.xu` to permit disjoint mutable/shared borrows across distinct struct fields (`$&o.sub.x`, `$&o.sub.y`), tracked struct initializer reference fields by field index for M162 NLL rebinding (`src/xu/borrow/borrow.xu`, `src/xu/borrow/borrow_stmt.xu`), respected explicit callee return lifetimes when filtering M156 call result loans, and upgraded `expr_ref_origin` multi-parameter provenance in `src/xu/checker/scope_move.xu`.
  - **Ref-Payload Enums & Loop Back-Edge Fixed-Point Analysis (`P2-1`)**: allowed `Opt#&T` / `Opt#$&T` reference-bearing enum returns and pattern bindings (`src/xu/checker/`, `src/xu/parser/`), and added Kleene fixed-point loop back-edge borrow checking with path widening (`src/xu/borrow/loop.xu`).
  - **Structured JSON Diagnostics & Error Code Refinement**: added `summary`, `related_spans` (`borrow_start`, `borrow_last_use`), `notes`, and `help` arrays in `src/xu/typeenv/diag_json.xu`, borrow conflict timelines in `src/xu/borrow/borrow.xu`, and expanded ownership/error classification (`XU020` / `XU099`).

- **Fast Dev Compilation, Drop-Guided Reuse & Affine Rematerialization (`P0-3`, `P1-3`)**:
  - **`--fast` / `XU_FAST_DEV=1` Development Profile**: added single-pass linear register allocation (`src/xu/codegen/regalloc_fast.xu`), lightweight `opt.pm_run_fast` mid-end (`src/xu/opt/pipeline.xu`), and isolated `fn_cache` keying across `xu run`, `xu build`, and `xu test` (`src/xu/driver/`).
  - **Slice Drop-Guided Reuse & Affine Rematerialization**: extended Perceus-inspired in-place buffer reuse to owned slices `[]T` (`src/xu/opt/opt_drop_reuse.xu`) and added affine `base + imm` rematerialization across pressure spans (`src/xu/codegen/regalloc_remat.xu`).

- **Structured Concurrency, Non-Owning Slice Views, Comptime Reflection & FFI Obligations (`P1-1`, `P1-2`)**:
  - **`split_mut` (`[$]T`), `xu.scope`, and `sync.Shared#T`**: added zero-copy disjoint slice splitting via non-owning `[$]T` views (`split_mut`), lexical `xu.scope { ... }` structured coroutine borrowing, and immutable atomic RC handles in `src/sync/shared.xu` (`src/xu/checker/concurrency.xu`, `src/xu/lower/lower_scope.xu`, plus temporary `sync.Shared` receiver/borrow cleanup in `src/xu/lower/lower.xu`).
  - **Compile-Time Field Reflection & FFI Resource Contracts**: added monomorphization-time `if const`, `for const`, `@fields(T)`, and field accessors (`field_get`, `field_get_mut`, `field_set`) with zero-loop MIR materialization (`src/xu/checker/comptime.xu`, `src/xu/borrow/comptime.xu`, `src/xu/lower/lower_comptime.xu`), plus `@acquire` / `@release` FFI annotations integrated with `@obligation` checking and C11 `xu cbind` headers (`src/xu/ffi/`, `src/xu/cbind/cbind.xu`).

- **SMT Equivalence Verification, XACP Enhancements & CI Coverage (`P2-2`)**:
  - **Offline Z3 MIR Verifier & Optimizer Fix**: added `scripts/tools/mir_smt_verify.py` (`QF_BV` equivalence checking between `--no-opt` and default/`--fast`, enforcing candidate no-trap predicates) and fixed `opt_divc` dead-instruction unlinking plus signed-overflow soundness in `dc_propagate_temps` `BIN_ADD`/`BIN_MUL` (`src/xu/opt/opt_divc_slice.xu`, `src/xu/opt/opt_divc.xu`).
  - **Language, Lowering & Wasm Fixes**: preserved narrow integer const types/wrapping and type-mismatch checks (`src/xu/checker/const_eval.xu`), fixed `@arith(saturate)` `u32` multiplication clamp across signed bit 63 (`src/xu/lower/lower_arith.xu`), enforced non-returning control-flow exit for `@noreturn` (`src/xu/checker/fn_check.xu`), added recursive control-flow checking for `>>>` catch blocks (`src/xu/checker/throw.xu`), omitted WASI imports on freestanding `wasm32` (`src/xu/driver/driver.xu`), and implemented Wasm `f32`/`fsqrt` lowering ops (`src/xu/codegen/wasm_base.xu`).
  - **Stdlib, LSP, Diagnostics & Test Runner Fixes**: added multi-byte UTF-8 CSV delimiter support (`src/encoding/csv/mod.xu`), overflow-free `unix_milli`/`unix_micro` construction (`src/time/mod.xu`), NUL-delimited directory enumeration in `os.entries`, `os.dir_fs.read_dir`, and `os.remove_all` preserving filenames containing newlines while keeping `os.read_dir`/`os.listdir` newline-delimited (`src/runtime/core/host_fs.xu`, `src/runtime/core/host_win.xu`, `src/os/mod.xu`), `token()` + `decode_next()` stack synchronization (`src/encoding/json/stream.xu`), function-scoped and string/comment-safe LSP rename (`src/cmd/lsp/main.xu`), soft lex/parse JSON diagnostics for `xu check --diag-format=json` and resident `xu introspect --jsonl` (`src/xu/lexer/`, `src/xu/parser/`, `src/xu/driver/`), and full `xu test` harness execution (`src/xu/ast/program.xu`, `src/xu/driver/`).
  - **XACP Control Protocol & Packaging**: added non-blocking `ui.wait_for` predicates (`src/xacp/wait.xu`), pure-Xu ring-buffered `proc.output` and `xu xacp record` fallbacks for Windows (`src/xacp/output.xu`, `src/cmd/xacp/main.xu`), and `--desktop --xacp [--xacp-port PORT]` bundle integration (`src/xu/driver/`, `src/cmd/desktop/`).
  - **XuOS Substrate, Seed Isolation & Tracked v0.18 Feature Gate**: expanded XuOS runtime substrate bindings (`src/runtime/core/`), isolated XuOS `@naked` x64 kernels behind `$xuos x64` / `$!xuos` / `$xuos !x64` (`src/runtime/core/host_xuos_naked_*.xu`, `src/xu/ffi/ffi.xu`, `src/xu/checker/checker.xu`) so `0.17.x` seeds bootstrap `0.18.0` directly, synced `VERSION` and module manifests to `0.18.0`, and added `scripts/test_v018_features.py` (`make v018-test` in `.github/workflows/ci.yml`).

## Xu 0.17.2

- **MIR Optimization, SIMD Auto-Vectorization & Backend Codegen**:
  - **Jump-Table Dispatch & Frequency-Weighted Regalloc**: added bounded loop jump-table dispatch lowering with ARM64/x64 table codegen, loop-frequency-weighted register allocation, and cold-path split placement (`src/xu/opt/`, `src/xu/codegen/`).
  - **4x32 SIMD, `f64x2` SLP FMA Chains & Paired 128-Bit Loads/Stores**: added predicated 4x32 SIMD loop vectorization, small vector helper inlining, 4x byte gather combine, ARM64 paired 128-bit `LDP`/`STP` vector memory ops, and `f64x2` SLP vectorization for parallel narrow-int-to-`f64` FMA chains on ARM64 NEON (`fmla.2d`) and x64 SSE2/FMA3 (`src/xu/opt/opt_loop_vec.xu`, `src/xu/opt/opt_slp.xu`, `src/xu/codegen/{arm64,x64}_vec32.xu`).
  - **Loop Unswitching, Narrowing, GVN/LICM & Runtime Fast Paths**: added monotonic loop guard unswitching (`src/xu/opt/opt_loop_full.xu`), multi-stage push-loop versioning, `divc` magic/slice and relational/interval narrowing, same-block constant len tracking in `gvn_compute_counted_push_lens` (`src/xu/opt/opt_gvn_extra.xu`), GVN/LICM/if-conversion refinements, cached per-map hash seeds (`M_SEED`) and SWAR empty-slot checks in SwissTable (`src/runtime/core/map.xu`), and HTTP readiness/dispatch fast paths (`src/net/http/`).
- **XuOS Runtime, Codegen & 32-Bit Softfloat Support**:
  - Added `XexStartInfo` fast monotonic/wall clocks and kernel RNG, direct XuOS syscalls (`src/runtime/core/host_xuos.xu`, `core.xu`, `host_fs.xu`, `host_proc.xu`, `sched.xu`), and ARM64/x64/ARM32 Thumb/RV32 XuOS runtime stubs (`src/xu/codegen/`).
  - Seeded `softfloat.xu` for 32-bit softfloat architectures across non-freestanding targets (`src/xu/checker/checker.xu`).
- **Standard Library & Graphics/Audio Expansions**:
  - Added `audio/stream` with SDL audio stream backend (`src/audio/stream/mod.xu`, `src/internal/sdl/audio.xu`), GPU texture arrays and extended sampler/render bindings (`src/gpu/`, `src/internal/sdl/render_ext.xu`), bulk byte helpers in `encoding/binary`, `ffi`, and `os/mmap` (`src/encoding/binary/bytes.xu`, `src/ffi/mod.xu`, `src/os/mmap/mod.xu`), expanded `html` named entity support (`src/html/mod.xu`), and expanded `regexp` Unicode property and execution support (`src/regexp/`).
- **Release & Constant-Time Audit Verification**:
  - Recognized constant-time x64 `0xF7 /2` (`NOT`) and `0xF7 /3` (`NEG`) in `scripts/check_crypto_constant_time_codegen.py` while continuing to reject variable-time `DIV`/`IDIV` (`0xF7 /6`, `/7`).

## Xu 0.17.1

- **Compiler Throughput, Memory Layout & Standard Library (`P0`–`P2`)**:
  - **Dense Compiler Representation & Parallel Codegen**: migrated `CodeBuffer`/mc/obj/driver builders to `[]u8`, compacted `MInstr` (`88B -> 72B`), eliminated deep clones in adaptive parallel codegen (`-j <= 4`) with streaming pool release and Windows-x64 unwind fixes, packed non-`@repr("C")` struct fields by descending alignment, added lazy `MFn` hash/FFI pools, optimized `SymTable`/`CoreLut`/`file_of`/`sval` lookups, and added 2-register error-union return ABI (`opt_err_reg2`).
  - **Runtime, Containers, Strings, SIMD & Target Support**: added `O(1)` allocator `size_class_of`, `MEDIUM_LIMIT` bump (`8 -> 32`), bulk `free_owned_descs` drops, Linux `try_mremap_big`, default `TCP_NODELAY`, hosted `container/arena` and `container/soa` with compile-time field reflection, zero-alloc `strings` iterators/views/buffers and SWAR byte ops, vectorized `simd` kernels, ESP32-P4 target support (`src/xu/target/chips/esp32_p4/`), and `@arith` lowering.
- **Backend Register Allocation, Auto-Vectorization & FMA**:
  - **Priority-Driven Greedy Register Allocation**: added priority-driven greedy register allocation with ARM64 indexed-load/store fusion preservation (`src/xu/codegen/regalloc*.xu`).
  - **SIMD Auto-Vectorization & FMA Scheduling**: added ARM64 NEON `fmla.2d`/`fmls.2d` and `VF=4`/`VF=8` 128-bit counted-loop auto-vectorization (`src/xu/opt/opt_loop_vec.xu`), enabled `MI_VSTORE128` fusion while vetoing SLP packs of single-use integer products (`src/xu/opt/opt_slp.xu`), and added critical-path depth-aware FMA/MADD selection (`opt_sink_mul_add`).
- **MIR Loop, BCE, Narrowing, Division & Inlining Optimizations (Phases 1–8)**:
  - **Outer-Loop Unroll-and-Jam & Small-Loop Unrolling**: added 4-way outer-loop unroll-and-jam (`src/xu/opt/opt_loop_jam.xu`), table-driven inner-loop unrolling (`src/xu/opt/opt_loop_p11.xu`, guarded against outer/div loops), and multi-push loop pre-reservation (`src/xu/opt/opt_loop_push_slice.xu`, `src/xu/opt/opt_loop_full.xu`).
  - **BCE, Narrowing, Division & Folding**: extended binary-heap sift-down/sift-up BCE (`src/xu/opt/opt_loop_heap_bce.xu`), 2-level unscaled and lookahead BCE (`src/xu/opt/opt_loop_bce.xu`), signed/non-negative `divc` magic multiplication and branchless `< 2*d` `MI_SELECT` fast paths (`src/xu/opt/opt_divc.xu`, `src/xu/opt/opt_divc_magic.xu`, `src/xu/opt/opt_divc_slice.xu`), interprocedural `[]u8` narrowing and read-only constant-slice folding (`src/xu/opt/opt_local*.xu`), bounded loop/panic-leaf inlining (`src/xu/opt/opt_inl*.xu`), and slice-base clone elision (`src/xu/opt/opt_clone_elide.xu`).
- **Release Hygiene & Verification**:
  - Split `>2000`-line compiler modules (`rv32_base*.xu`, `opt_divc*.xu`, `opt_local*.xu`) to pass `scripts/check_compiler_layers.py`, recognized x64 `xchg` (`0x87`) in `scripts/check_crypto_constant_time_codegen.py`, and marked `scripts/test_debug_and_backtrace.py` probe frames `@noinline`.

## Xu 0.17.0

- **Compiler Layered Architecture, Codegen Evolution (P0–P3) & Parallel Codegen**:
  - **Enforced DAG Compiler Layers & Modular Codebase**: restructured the compiler into an explicit DAG module hierarchy (`src/xu/{span,sym,token,rtabi,ast,lexer,parser,typeenv,types,borrow,checker,mir,lower,opt,mc,codegen,obj,driver}/`), added parallel per-function codegen (`src/xu/driver/par_codegen.xu`), split all `>2000`-line files across compiler, stdlib, runtime, and LSP into same-package modules, split `Makefile` into `mk/*.mk`, organized `scripts/{bench,release,tests,tools}/`, and added CI layer, equivalence, and benchmark gates (`scripts/check_compiler_layers.py`, `scripts/tools/equiv_oracle.py`, `scripts/bench/bench_compiler.py`).
  - **Proof-Driven Optimizations, Obligations, Stub Pruning & Static Aspects (P0–P3)**: added proof-driven guarded recurrence folding (`src/xu/opt/opt_recurrence.xu`), compile-time `@obligation` linear resource verification (`src/xu/checker/scope_move.xu`), on-demand vec/atomic/symtab stub pruning with an 8-backend `validate_mir_target_constraints` fail-loud matrix (`src/xu/driver/driver_build.xu`), zero-overhead static `@tap(enter, exit)` hooks, and layout-specialized `encoding/json` marshaling (`src/xu/lower/lower_json_spec.xu`, `src/encoding/json/encode.xu`).
- **Diagnostics, Static Analysis & `xu introspect` / `xu-lsp` Upgrade**:
  - **Diagnostic Codes & Error Matrix**: added registered diagnostic codes (`XU001`–`XU099` / `XUW01`–`XUW99`), machine-readable `xu check --diag-format=json`, and the error matrix generator (`scripts/tools/generate_error_matrix.py`, `src/xu/typeenv/env.xu`, `src/xu/checker/`, `src/xu/driver/driver_cli.xu`).
  - **Call-Graph Purity, Concurrency Flood & GVN ABI Guard**: added bottom-up purity and top-down single-thread concurrency flood analysis (`src/xu/checker/diag.xu`, `src/xu/opt/opt_gvn.xu`) and guarded the pure-call GVN fast-path against `.sret` and non-scalar ABI writes (`src/xu/opt/opt_gvn.xu`).
  - **Compiler-Backed `xu introspect` & `xu-lsp` Integration**: added `xu introspect` (`--hover`, `--def`, `--complete`, resident `--jsonl`) (`src/xu/checker/typed_export.xu`, `src/xu/driver/driver_build.xu`) and upgraded `xu-lsp` with JSON diagnostics and compiler-backed hover (preserving source doc comments), go-to-definition, and completion (`src/cmd/lsp/`).
- **XuOS Native Targets & Safety/Debug Tooling**:
  - **XuOS Targets & Runtime**: added `xuos-x64` / `xuos-arm64` targets, `.xex` executable emitter (`src/xu/obj/xex.xu`), XuCore VFS/`sleep`/`pread`/`pwrite`/`munmap` syscalls (`src/runtime/core/host_xuos.xu`), and platform stubs (`src/crypto/x509/system_xuos.xu`, `src/ui/host_open_xuos.xu`).
  - **Allocator Reuse Mode & `@prototype` Gate**: added `XU_DEBUG_FREE=reuse` allocator reuse-hazard detection (`src/runtime/core/core.xu`) and module-level `@prototype` release build gating (`src/xu/parser/parser.xu`, `src/xu/ast/program.xu`, `src/xu/driver/driver.xu`).
- **Codegen & Standard Library Performance**:
  - **ARM64/x64 `f32` FP Register Allocation**: allocated `f32` values directly in FP registers on ARM64 and x86-64 (`src/xu/codegen/regalloc.xu`, `src/xu/codegen/arm64_base*.xu`, `src/xu/codegen/x64_base*.xu`).
  - **Precompiled `net/http` `ServeMux` Routing**: compiled `ServeMux` routes into a segment prefix decision tree (`src/net/http/mux.xu`).

## Xu 0.16.8

- **Persistent GVN Call Summaries & MIR Optimization Expansion**:
  - **Cached Interprocedural GVN Summaries**: persist `GvnFnSummary` call-effect and no-escape metadata across `fn_cache.xu`, `driver.xu`, and `opt_gvn.xu` (`gvn_summarize_call_effects_cached`, `gvn_extract_fn_summary`, `dfe_compact_gvn_summaries`) so cached builds retain interprocedural aliasing and purity precision.
  - **Narrowing, `divc`, If-Conversion & Small-Loop Unrolling**: expand bounded byte-slice narrowing and conditional bound refinement (`narrow_refine_cond_bounds`, `narrow_unscale_op`, `src/xu/mir/opt_local.xu`), signed/non-negative propagation (`opt_divc_fn_full`, `src/xu/mir/opt_divc.xu`), tiny/shared-store triangle if-conversion (`ifc_shared_store_arm_ok`, `ifc_arm_tiny_tri_ok`, `src/xu/mir/opt_ifconv.xu`), early-exit Shape-B full loop unrolling (`opt_full_unroll_small`, `src/xu/mir/opt_loop.xu`), and single-task DFE specialization (`opt_dfe_cfg`, `src/xu/mir/opt_dce.xu`).
- **Compiler Correctness & Release Provenance Fixes**:
  - **MIR Reallocation & M:N Scheduler Entry Fixes**: evaluate `narrow_unscale_op` before mutating `f.instrs[ii]` to avoid slice reallocation hazards (`src/xu/mir/opt_local.xu`), and keep `_xu_runtime_core_sched_m0_entry` and `_xu_runtime_core_sched_worker_run` in `inl_is_noinline_fn` (`src/xu/mir/opt_inl.xu`) so M:N multi-core worker entries are always retained under typed inlining and DFE.
  - **SDK Provenance Metadata**: embed verified provenance metadata in SDK `bundle.json` (`scripts/pack_release_bundle.py`, `scripts/verify_release_bundle.py`).

## Xu 0.16.7

- **Typed Read-Only `const` Lookup Tables Across Compiler, Stdlib & CLI Tools**:
  - **Typed Read-Only `const` Table Lowering**: extend `const_eval.xu` and MIR `lower.xu` (`lower_const_fix_index_addr`, `collect_str_field_offs`) for typed read-only fixed-size lookup tables and string/struct fields, and hoist read-only lookup tables to `UPPER_SNAKE_CASE` top-of-file `const` declarations across `src/xu/`, stdlib modules, and `src/cmd/` tools (`scripts/check_const_casing.py`).
- **Regexp DFA, Runtime & MIR / Driver Optimizations**:
  - **Regexp DFA & Unicode Parity**: add `regexp/dfa.xu`, Unicode property tables, slab/slice fast paths, and SIMD/MIR optimizations across lowering and register allocation (`src/regexp/`, `src/runtime/core/`, `src/xu/mir/`, `src/xu/codegen/`).
  - **Stdlib AST/Fn Caches & Checker/Memory Safety Regression**: add stdlib AST cache (`ast_cache.xu`), function codegen cache (`fn_cache.xu`), lazy checking, cold/warm IPO parity, qualified-method call check hardening (`src/xu/checker/method.xu`), `scripts/memsafe_leak_audit_test.py`, and exclude compiler build-cache artifacts from package-protocol cache snapshots (`scripts/test_package_protocol.py`).

## Xu 0.16.6

- **MIR Lowering & Tensor Test Hardening**:
  - **Overloaded `const_of` Guard in MIR Lowering**: add `is_const_ref` guard in `lower_addr`, `wants_clone`, `fresh_temp`, and `transfer_safe` so non-constant AST nodes whose `nconst` slot is overloaded (`NK_CALL` / `NK_METHOD_CALL` / `NK_OR_CATCH`) cannot index into `const_tys` out of bounds (`src/xu/mir/lower.xu`).
  - **Tensor Kernel Parity Probe**: mark all `fn kernel_*` functions in `scripts/test_tensor_opt.py` `@noinline` so MIR inspection retains standalone fused kernel functions under global DFE.

## Xu 0.16.5

- **Typed Read-Only `const` & Deferred Expression Temp Drops**:
  - **Typed Read-Only `const` Declarations**: support optional explicit type annotations, float/scalar/string const expressions, fixed-size `[N]T` arrays, and non-union/non-drop const structs across parser, checker, MIR, `xu-doc`, and 8-byte-aligned codegen pools (`src/xu/parser/`, `src/xu/checker/`, `src/xu/mir/`, `src/xu/codegen/`, `src/cmd/doc/`).
  - **Deferred Expression & Block Temp Drops**: track temporary owners across borrowed, projected, method-receiver, and foreach expressions without double-free or dangling references (`src/xu/checker/`, `src/xu/mir/`).
- **Standard Library Phase 7 — Brotli, ESP32-C3 HAL & Call-Stack Profiling**:
  - **`compress/brotli`**: pure-Xu RFC 7932 Brotli decoder/encoder and streaming `StreamEncoder#W` / `StreamDecoder#R` (`src/compress/brotli/`).
  - **`embedded/chips/esp32c3` / `runtime/pprof`**: RISC-V ESP32-C3 GPIO, IO_MUX, UART0, and LEDC PWM HAL drivers (`src/embedded/chips/esp32c3/`), plus deterministic call-stack profiler and SVG FlameGraph generator (`src/runtime/pprof/`, `tests_stdlib_ext/test_phase7_brotli_pprof_esp32c3.xu`).
- **Constant-Time & CI / Release Hardening**:
  - **`crypto/subtle` `@noinline` / `@used` & Crypto Boundary**: mark `XU-CT-CONTRACT v1` primitives `@noinline` / `@used` (`src/crypto/subtle/mod.xu`) so caller constant folding, interprocedural specialization, and DFE do not eliminate or rewrite contracted symbols; drive `opt_const_arg_prop` / `opt_imm_ref_const_prop` skip lists via `inl_skip_entries` (`src/xu/mir/opt_local.xu`, `src/xu/driver/driver.xu`) and preserve Windows PE `.pdata`/`.xdata` unwind probe frames under DFE (`scripts/test_windows_pe_unwind.py`).

## Xu 0.16.4

- **Standard Library Phase 6 — Post-Quantum Signatures, HPKE, Structured Codecs, Filesystem & Embedded HAL**:
  - **`crypto/mldsa` / `crypto/hpke`**: NIST FIPS 204 ML-DSA-65 digital signatures and RFC 9180 HPKE (`src/crypto/mldsa/`, `src/crypto/hpke/`).
  - **`encoding/cbor` / `encoding/yaml`**: RFC 8949 deterministic CBOR and YAML 1.2 Core Schema codecs (`src/encoding/cbor/`, `src/encoding/yaml/`).
  - **`os/fsnotify`, `io/fs`, `testing`**: filesystem watcher, `walk_dir` / `glob`, and fuzz/bench test runners, verified by the Phase 6 standard vector and completeness suite (`src/os/fsnotify/`, `src/io/fs/`, `src/testing/`).
  - **`embedded/hal`**: chip-agnostic peripheral constraints and transaction wrappers (`src/embedded/hal/`).
- **Compiler, MIR & Register Allocation Optimizations (Waves 4–5)**:
  - **Loop BCE, Canonical `.piv` Coalescing & Scaled Versioning**: constant-folded slice lengths accepted in loop BCE and versioning; canonical scaled-invariant `.piv` coalescing unlocking stencil carry forwarding; bottom-tested scaled-affine loop versioning, stride-16 strength reduction, shift/addressing reassociation, and full unrolling of small loops containing panic traps (`src/xu/mir/opt_loop.xu`, `src/xu/mir/opt_fold.xu`, `src/xu/mir/opt_addr.xu`).
  - **Interprocedural Specialization, Zero-Alloc & If-Conversion**: demanded-bits tracking across non-escaping scalar locals, rotated/diamond byte-slice narrowing, `__xu_vec_sum64 -> __xu_vec_sum8`, bounded dynamic and local zero-fill reserve lowering to `_xu_runtime_core_alloc`, interprocedural `.sret` / uniform-constant-arg / immutable-ref constant field propagation, dead-branch-aware inlining, private-slice triangle store if-conversion, GVN same-buffer disjointness and constant-bound propagation, and full spill weights for 64-bit / rematerializable constants (`src/xu/mir/opt_local.xu`, `src/xu/mir/opt_gvn.xu`, `src/xu/mir/opt_ifconv.xu`, `src/xu/mir/opt_inl.xu`, `src/xu/mir/opt_licm.xu`, `src/xu/codegen/regalloc.xu`, `src/xu/driver/driver.xu`, `scripts/test_gap3_opt.py`, `scripts/test_p0_opt.py`).
- **Binary Size Pruning, Pre-Codegen Global DFE & `XUSYMTB2` / `--strip`**:
  - Whole-unit pre-codegen dead function elimination (`mir.opt_dfe`), single-task/non-FFI/non-XACP specialization, and string-table inline guards (`src/xu/mir/opt_dce.xu`, `src/xu/mir/opt_inl.xu`, `src/xu/driver/driver.xu`).
  - FNV-1a C-string literal interning across all 8 codegen backends, compact `XUSYMTB2` runtime backtrace symbol tables with a shared underscore-prefix dictionary, and `xu build -s / --strip` (`src/xu/mc/code_buffer.xu`, `src/xu/codegen/`, `src/xu/driver/driver.xu`, `src/runtime/core/core.xu`).
  - Deduplicated Unicode case lookup tables and branch `unicode.is_space`, compact `BUILTIN_PORTS_TABLE`, base-10 `strconv.atoi` fast path, plaintext HTTP decoupled from `crypto/tls`, and OS-guarded native netpoll fallbacks (`src/unicode/`, `src/net/`, `src/strconv/`, `src/runtime/core/`).
- **XACP v0.2.0-dev & CI Hardening**:
  - Strict XUN v0.2.0-dev `!f` float and `!b64` binary/control-string wire encoding with hardened `xu xacp call` (`src/xacp/`, `src/cmd/xacp/`), plus dev-PR CI triggers and fork seed guards (`.github/workflows/`).

## Xu 0.16.3

- **OS Substrate (Phases 0–3) — Writing Freestanding Kernels in Xu**:
  - **Language & Toolchain**: OS attributes, `@section` custom sections, `@interrupt("machine" | "supervisor")` interrupt handlers with privilege-mode return, `cfg` tags, and inline `asm!` / `asm` blocks with explicit operands (`src/xu/parser/ffi.xu`, `src/xu/parser/expressions.xu`, `src/xu/checker/expr.xu`, `src/xu/types/schema.xu`); raw pointer indexing and arithmetic plus freestanding runtime hooks for bare-metal targets (`src/xu/checker/stmt.xu`, `src/xu/mir/lower.xu`).
  - **Kernel Library**: C-ABI fieldless enums, ARM64 GICv3 SGI and distributor access, RISC-V and generic cache-barrier (`cbo`) stubs (`src/core/arch/gicv3_arm64.xu`, `src/core/arch/cbo_rv64.xu`), ACPI SRAT/DMAR table discovery, and PCI MSI-X / BAR64 decoding (`src/core/acpi/mod.xu`, `src/core/pci/mod.xu`).
  - **Soundness**: alignment and GVN barrier soundness fixes so kernel code paths keep the guarantees the optimizer relies on (`src/xu/mir/opt_gvn.xu`, `src/xu/mir/opt_local.xu`).
- **Standard Library Phase 5 — Compression, Cryptography, PKIX, Unicode Regexp and Image Codecs**:
  - **`compress/zstd`**: RFC 8878 compressed-block codec — 1-Stream / 4-Stream Huffman literal coding, FSE state tables (Predefined / RLE / FSE_Compressed / Repeat_Mode), the `rep[0..2]` repeated-offset state machine and the `RingWindow` sliding window across blocks; compression levels `0 / 1 / 3 / 9` with streaming `StreamEncoder#W` / `StreamDecoder#R`, verified byte-for-byte against the system `zstd` CLI (`src/compress/zstd/`).
  - **`compress/bzip2`**: native Burrows–Wheeler transform (16-bit radix counting sort with cyclic-doubling suffix ordering, worst case `O(N log N)`), RLE1, MTF, the bijective `RUNA`/`RUNB` zero-run coding, and 17-bit length-limited 2–6 table iterative Canonical Huffman coding with a stream-level rolling CRC-32; streaming `StreamEncoder#W`, `StreamDecoder#R`, `copy_stream` and `decompress_stream`, verified byte-for-byte against `/usr/bin/bzip2` (`src/compress/bzip2/`).
  - **`crypto/pbkdf2` / `crypto/password`**: multi-hash midstate fast paths for SHA-1/SHA-256/SHA-384/SHA-512/SHA3-256/SM3 with a generic `key_with_digests#H:Hash`, plus `$pbkdf2-sha384$` and `$pbkdf2-sha512$` password hashing and constant-time verification (`src/crypto/pbkdf2/midstate.xu`, `src/crypto/password/`).
  - **`crypto/x509/pkix`**: RFC 4514 / RFC 5280 codec — `RDNSequence`, `AttributeTypeAndValue`, `AlgorithmIdentifier`, `Extension`, RFC 4514 string escaping/parsing, and bidirectional DER coding for UTF8String / PrintableString / IA5String / TeletexString / BMPString; `crypto/x509` DN coding and extension wrapping converge onto `pkix`, with new `subject_rdns` / `issuer_rdns` / `extensions` accessors and custom-`[]pkix.Extension` issuance (`src/crypto/x509/pkix/`).
  - **`regexp` / `image`**: Unicode property classes wired into PikeVM (`\p{...}` / `\P{...}`, POSIX classes, inline and scoped `(?ims:...)` flags, non-capturing and named groups, word boundaries, `{m,n}` quantifiers), and a zero-cycle `image/codec` dispatcher over PNG / JPEG / GIF / BMP / WebP `decode` / `decode_config` / `encode` on top of `image.detect_format` (`src/regexp/`, `src/image/`).
  - **Housekeeping**: every `possible division by zero` static warning cleared across `strconv`, `math/big`, `time`, `crypto/argon2`, `crypto/scrypt` and `image/*`, with the self-host and product build scripts hardened (`src/`, `scripts/`).
- **Post-Quantum and Privacy-Friendly Cryptography**:
  - **`crypto/ristretto255`**: RFC 9496 prime-order group over 10-limb GF(2^255-19) with zero `math/big` allocations, canonical encode/decode, Elligator 2 double-map from `uniform_bytes`, `hash_to_element`, constant-shape scalar multiplication and 4-bit windowed verification (`src/crypto/ristretto255/mod.xu`).
  - **`crypto/ring`**: compact unlinkable SAG and domain-separated Scoped bLSAG over ristretto255, with constant-time signer-index lookup, oblivious ring traversal and duplicate/identity member rejection (`src/crypto/ring/mod.xu`).
  - **`crypto/mlkem` / `crypto/kem`**: NIST FIPS 203 ML-KEM-768 and ML-KEM-1024 with implicit rejection, and an X25519 + ML-KEM-768 hybrid post-quantum KEM (`src/crypto/mlkem/mod.xu`, `src/crypto/kem/mod.xu`).
  - **`crypto/subtle` / `crypto/sha3`**: branchless helpers synced against the `XU-CT-CONTRACT` v1 four-function set, plus SHA3-384/512 and SHAKE256 helpers (`src/crypto/subtle/`, `src/crypto/sha3/`).
- **MIR and Codegen Optimization (Waves 2–3)**:
  - **Bounds & GVN**: local and arithmetic constant-interval propagation plus slice element bounds in `opt_gvn` (`src/xu/mir/opt_gvn.xu`); non-negativity propagation across non-escaping int slices and byte loads in `opt_divc` (`src/xu/mir/opt_divc.xu`); dominance-versioned length guards tightened under shifted primary checks, and multi-slice push reserve/fill generalized to struct-field slices (`src/xu/mir/opt_loop.xu`).
  - **Loop & Inlining**: single-callsite loop inlining and counted slice length/element bounds with byte-slice narrowing (`src/xu/mir/opt_inl.xu`, `src/xu/mir/opt_local.xu`, `src/xu/driver/driver.xu`).
  - **Codegen**: direct-register unsigned `div`/`mod` with redundant local stack traffic elided, SIB FP loads folded into FMA, spilled temporaries compared in memory (`src/xu/codegen/x64_base.xu`).
  - **Runtime**: small channel rings inlined with a per-M channel freelist, non-blocking `connect` with netpoller/`select` on Windows, and a compact small-input LSB-8 fast path for `compress/lzw` (`src/runtime/core/chan.xu`, `src/runtime/core/host_win.xu`, `src/net/runtime.xu`, `src/compress/lzw/mod.xu`).
- **Correctness and Self-Hosting Hardening**:
  - Counted push length DP relaxed to a fixed point across inner loop back-edges, fixing the Wave 3 regression (`src/xu/mir/lower.xu`).
  - Aliased module and receiver calls disambiguated in cycle analysis, removing false positives in the checker and the risk analyzer (`src/xu/checker/checker.xu`, `src/xu/risks/risks.xu`).
  - A duplicate `string_reserve` definition that broke the self-host chain was dropped (`src/runtime/core/core.xu`).
- **UI Hardening — Secret Input Rendering and Copying**:
  - `secret_input` now enables password mode, so a secret input renders masked on screen instead of showing its value in plaintext, and copying its content is disabled. The XACP `RAW` permission still reads the plaintext back as the protocol requires (`src/ui/widgets/screen_controls.xu`, `src/ui/widgets/screen_password.xu`).
- **Repository Layout — Flattened Companion Examples**:
  - The `xulang-org/examples` repository was flattened (the `examples/` prefix removed) and gained the `baremetal`, `esp32`, `llm_engine`, `phone` and `xacp` examples migrated out of the core repository, which no longer ships an `examples/` directory. Companion resolution accepts both the flattened and the legacy layout (`scripts/companion_repos.py`).

## Xu 0.16.2

- **Compiler, MIR, Codegen & Runtime Optimization Batch (Phases 1–6)**:
  - **Runtime & Stdlib**: Loop-local slice-assignment capacity reuse and empty-slice capacity hoisting in MIR lowering (`src/xu/mir/lower.xu`, `lower_chan.xu`, `lower_fnval.xu`); `compress/lzw` stack arrays and `string_reserve` (`src/compress/lzw/mod.xu`, `src/strings/storage.xu`); a 512-byte `copy_mem`/`zero_mem` runtime-call cutoff with the Tiny stack default (`src/runtime/core/core.xu`); and the Windows AFD/IOCP netpoller integrated with M:N `os/signal` wakeup (`host_win.xu`, `sched_netpoll.xu`).
  - **Codegen**: `x86-64-v3` (`VEX`/`AVX2`/`FMA3`/`BMI2`) support (`src/xu/codegen/x64_base.xu`, `bits.xu`); ARM64 `fcmp dN, #0.0` and spilled-FP `MI_SELECT` → `fcsel` (`arm64_base.xu`); Wu-Larus loop early-exit and backedge layout (`arm64_base.xu`, `opt_cfg.xu`); SLP `MI_VEXTRACT` plus FP register-allocation hints (`regalloc.xu`, `opt_slp.xu`).
  - **MIR Optimization Passes**: `opt_fold` power-of-two `FDIV` and FP mul-add sinking; `opt_addr` indexed-pointer reassociation with a pair-count guard; bulk slice-append loop versioning (`1B -> 8B` plus an inline `need > cap0` fast path) and a post-if-conversion push-loop pass; GVN nested push-slice length facts; generalized if-conversion (nested-select pure-arm budget, multi-select and FP compare sinking, same-address pointer-store diamonds) with a post-GVN `opt_ifconv_with` re-run; condition-aware BCE upper-offset (`hi_off`) clamping and constant-index BCE in `version_loop` / `clone_loop`; IV-constant substitution full unrolling (up to `trip=16` with IV branch folding), equal-constant multi-predecessor init, and post-unroll GVN before DSE; cycle-free multi-primary `version_inv_len_dom` and subsumed inner `ver_guard` elimination (`src/xu/mir/opt_loop.xu`, `src/xu/driver/driver.xu`).
- **Compiler Correctness — GVN Escape Analysis for Aliased Frame Slots**:
  - Tracked locals whose address escapes (passed to a call, stored through, or taken) and restricted GVN's frame-slot disjointness and slice-header rules to slots that never escape, preventing a live load from being removed when a backing-buffer store could alias the slot itself.
  - Fixed an `x86-64` miscompile that broke the `#crypto/ecdh` X25519 handshake with `crypto/ecdh: bad input point` and failed the "Native macOS Intel SDK and platform seeds" gate (`src/xu/mir/opt_gvn.xu`).

## Xu 0.16.1

- **Runtime (`os/signal`) — M:N Multi-Core Signal Delivery & Shutdown Reliability**:
  - Wired `G_SIGNAL_EVENT` (`kqueue` on macOS, `signalfd4` on Linux) persistently into the M:N `netpoll` loop (`NP_FD` with sentinel `-2`), draining `rt_signal_poll(0)` outside `NP_LOCK` while holding `NP_POLLING` exclusion (PR #320).
  - Added lock-free `rt_signal_has_waiters()` via `G_SIGNAL_ACTIVE_MASK` and `netpoll_has_mt_sources(s)` so M:N polling watches signal events even with zero socket/timer waiters, and wakes cleanly via `netpoll_wake(s)` during `task_drain()` / `sched_stop_mt_and_join()` (PR #320).
  - Synchronized Linux per-M OS thread `rt_sigprocmask` via `MT_M_SIG_MASK` across `sched_worker_run`, `sched_m_loop`, `task_poll`, and `signal_sync_mt_after_hook`, updated Windows/fallback `sched_poll_waiters_mt_fallback` to poll `rt_signal_poll`, and refreshed hooks after `chan_close` (PR #320).
  - Expanded `scripts/test_mn_scheduler.py` and `scripts/test_signal_step.py` with M:N and POSIX ST/MT `SIGTERM` delivery & drain regression coverage (PR #320).

## Xu 0.16.0

- **Breaking Language Change — Top-of-File `const` Declaration Placement**:
  - Enforced in the parser that module-level `const` declarations must appear above `fn`, `struct`, `enum`, `interface`, `impl`, and module-level `let` declarations, with clear diagnostics, updated `xu-lsp` support, `scripts/check_const_placement.py` enforcement, and companion repository updates (`xulang-org/packages`) (PR #319).
- **Compiler, MIR & Runtime Performance (Batches Q–T)**:
  - Landed lock-free MPMC channel rings, ARM64 30-FP register allocation and FP spill support, fanout-scored loop promotion, modular standalone M:N scheduler with lock-free `runq`/`gfree` and persistent netpoller, Stage-3 M:N I/O and wake/steal tuning (PR #313), and Windows 1 MiB guarded stack cache capping.
  - Added SLP multi-use DAG vectorization and forward chain climbing, bottom-tested loop BCE and parameter-slice scope LICM/BCE, cold-push loop helper inlining, and hardened `opt_ptr_sr` alias checks (PR #315), plus MT timer parking, BCE GVN, `xuobj` relocations (PR #314), FFI GOT offset isolation (`2048 -> 2560`), Loong64/RV64A atomics, POSIX `kqueue`/`signalfd` signals, and seeded map hashing.
- **Media, SIMD, Zero-Copy Span & Headless GPU Compute (U3–U11)**:
  - Added NEON/SSE2 SIMD primitives, zero-copy `#span`, media pipeline utilities, and headless GPU compute support (PR #309).
- **Embedded ESP32 & ESP32-C3 (RV32) Support**:
  - Added ELF32 `ET_REL` `--emit-obj` output, `c_call6`, `rom_callback`, and bare-heap counters for ESP32/ESP32-C3, expanded `examples/esp32/idf_cyd` with ESP32-C3 target, Kconfig panel wiring, narrow UI layout, and NFC NDEF tools (PR #317), and added the `examples/esp32/xu_flipper` ESP32-C3 project (PR #318).
- **Freestanding `#core` & Kernel Codegen**:
  - Added x86-64 bare-metal baseline, ARM64/RV64 SMP and EL0/U-mode trap trampolines, RV64 nested traps, ARM64/RV64 FP trap register save, `--no-fp` vector gating, `#core/nvme`, `#core/ahci`, `#core/rtc`, `#core/xhci`, VirtIO-GPU 2D, `VirtioPciRng`, ECAM MSI-X, FAT32/ext2 (including double-indirect)/USTAR tar, and TCP server/RST/retransmit/DNS support.
- **Standard Library Hardening, `#flag` Extensions & Documentation**:
  - Hardened and optimized `#crypto` (TLS/X.509/GMTLS/JWT/RSA/Ed25519/SM9/SHA3/Poly1305/GCM/PBKDF2), `#net`/`#http`/`#http2`/`#sql`, `#encoding`/`#compress`/`#archive`/`#image`/`#regexp`/`#text` (decompression-bomb & ReDoS guards, fast float/JSON/PNG/JPEG/CRC), `#os`/`#sync`/`#timer`/`#math`/`#tensor`, `#core`/`#embedded`/`#gpu`/`#ui` (WebView XSS, font layout, `ByteBuilder` buffer reservation), and XACP XUN v0.2.0-dev smokes (PR #310, PR #316).
  - Extended `#flag` with `allow_unknown`, colon fallback, repeatable string lists, ordered events, and `parse_from` (PR #312), and added academic paper references and acknowledgments to localized `README*.md` files.
- **Platforms & Upgrade**: Upgrade the compiler, standard library, and SDK tools together. Any module-level `const` declarations placed below `fn`/`struct`/`enum`/`interface`/`impl`/module `let` declarations must be moved to the top of the file. See also [Chinese release notes](https://github.com/xulang-org/xu/blob/v0.16.0/RELEASES.zh-CN.md#xu-0160).

## Xu 0.15.0

- **Breaking Language Change — Legacy `or` Error Syntax Removed**:
  - Removed `"or"` from compiler and LSP keywords (freeing `or` as a regular identifier) and replaced legacy `or (err) { }` / `or >>` error handlers with hard parser diagnostics directing users to `>>> (err) { }` / `>>>` (and `>> expr` to throw errors) (PR #306).
  - Updated the self-hosted compiler, CLI tools, formatter, standard library, localized `README.*.md` docs (PR #308), and companion repositories (`packages`, `examples`, `vscode-xu`).
- **Compiler, MIR, Codegen & Runtime Optimizations (Batches A–P)**:
  - Landed comprehensive MIR/codegen optimizations across x86-64 and ARM64: IPA ModRef refinement, cold-call and `.okp` inlining, multi-push reserve, full loop unrolling, correlated/positive-div/heap BCE, ARM64 LFTR/post-index/NZCV reuse, x86-64 SSE2 `mem_copy`/`mem_zero`/hex decode/SHA-NI/FP memops/`MULH`/two-address RA/`cmov`/`fcmp-jcc`, inline atomics/TLS, and a strict MIR verifier (PR #307).
  - Fixed M:N `EventSet` drain livelocks, optimized buffered channels, added M cache-line isolation, and expanded NEON/SSE2 string primitives (PR #307).
- **v1.0 Readiness, Tooling & Diagnostics**:
  - Added symbolized panic backtraces, DWARF compound type emission, enhanced `xu-lsp` (workspace symbols and quick-fix code actions including deprecated `or` -> `>>>`), differential compiler fuzzing (`scripts/test_compiler_diff_fuzz.py`), v1.0 language conformance gate (`scripts/test_conformance_v1.py`), and updated `SECURITY.md`/`STABILITY.md` (PR #307).
- **Standard Library (`#encoding/xun`)**:
  - Rebuilt `#encoding/xun` with a zero-slice span arena parser, fast encoder, and XUN v0.2.0-dev specification parity (PR #305).
- **Freestanding & OS Kernel Primitives (`#core`)**:
  - Added `#core/mmu`, `#core/backtrace`, `#core/net` (VirtIO PCI-Net, DHCP/TCP), `#core/disk`, `#core/sync` (`Semaphore`), GICv3, PSCI/SBI, PIE/RELRO helpers in `#core/elf`, BAR size/MSI-X decoding in `#core/pci`, and expanded `mem`/`crc`/`ds`/`alloc`/`fdt`/`uart`/`uefi`.
  - Gated x86-64/ARM64 `popcnt`/crypto instructions by target CPU features, fixed ARM64 `sti`, and added ARM64/RV64 MMU+IRQ bare-metal demos.
- **Platforms & Upgrade**: Upgrade the compiler, standard library, and SDK tools together. Any remaining code using legacy `or (err) { }` / `or >>` must migrate to `>>> (err) { }` / `>>>` (and use `>> expr` to throw errors). See also [Chinese release notes](https://github.com/xulang-org/xu/blob/v0.15.0/RELEASES.zh-CN.md#xu-0150).

## Xu 0.14.4

- **Runtime & Multi-Core Scheduler**:
  - Enabled multi-core M:N coroutine scheduling by default on Linux and macOS (`#sync/pool`), with per-worker allocation caching, thread-safe heap/FFI/signal/I/O synchronization, and OS-thread/TLS/dual-return syscall stubs across `arm64`, `x64`, and Windows (PR #303).
  - Fixed macOS `SYS_SYSCALL_R1` (`nr -14`) stub across `x64` and `arm64` to clear the third syscall argument register (`rdx`/`x2`) before issuing `gettimeofday`/dual-return syscalls, resolving spurious X.509 certificate validity failures.
  - Set Windows M:N worker thread initial stack commit to `G0_STACK` (64 KiB) in `CreateThread` while keeping the PE 16 MiB reserve, avoiding eager 4 MiB `SizeOfStackCommit` overhead per worker thread.
  - Accounted for M:N `task_yield()` calls during `task_drain()` (`PARK_DRAIN_YIELD`) so background tasks idling only on external timers or I/O exit cleanly when `main` returns without starving active I/O peers or preemptive CPU loops.
- **UI Widgets & Focus Semantics**:
  - Added `:focus-visible` (`is_focus_visible()`) semantics across `#ui/widgets` non-text controls (`Button`, `Tabs`, `Select`, `ListBox`, `Slider`, `Stepper`, `Scroll`, and composite wrappers) to distinguish pointer vs keyboard `ROUTE_FOCUS`, fixed segmented `Tabs` double focus rings, and aligned `button`/`checkbox` `focus_inset` (PR #304).
- **Platforms & Upgrade**: Upgrade the compiler, standard library, and SDK tools together. See also [Chinese release notes](https://github.com/xulang-org/xu/blob/v0.14.4/RELEASES.zh-CN.md#xu-0144).

## Xu 0.14.3

- **Language & Error-Handling Syntax**:
  - Updated error-handling syntax across the compiler, CLI tools, standard library, examples, and test suites: `>>` throws errors while `>>>` / `>>> (err) { }` propagates and handles errors cleanly alongside nested `>>>` generic closing.
- **Compiler Optimizations, Diagnostics & Codegen Parity**:
  - Added Phase 5–7 general MIR/codegen optimizations: single-caller inlining, 1-block and countdown-loop unrolling, non-negative GVN value-range propagation across `div`/`mod`/guarded subtraction, canonical-offset state promotion, cold-call constant hoisting, ARM64 `CCMP`/`CCMN` branch fusion and shift-add constant multiplication, plus x86-64 `mul_const`/`imul`/`madd` parity.
  - Standardized all binary formats & modern platform hardening: Windows PE32+ W^X (`.text` RX, `.rdata` R, `.data` RW), `.reloc` base relocations, PE Load Config / Security Cookie (`IMAGE_GUARD_CF_INSTRUMENTED` / `_load_config_used`), and `.pdata`/`.xdata` OS unwind tables across `windows-arm64` and `windows-x64`; Linux ELF32/ELF64 (`linux-x64`, `linux-arm64`, `linux-riscv64`, `linux-loongarch64`, `linux-riscv32`) with strict W^X, `ET_DYN` PIE, Full RELRO (`DF_BIND_NOW`), `.note.gnu.build-id`, Intel CET IBT (`endbr64`), CFI/unwind frames, and section headers; macOS Mach-O (`__DATA_CONST`, `LC_UUID`, `LC_BUILD_VERSION`, `LC_CODE_SIGNATURE` across release/debug builds); plus hardened COFF/ELF/Mach-O object writers and WASM hardening, three x86-64 tensor stub fixes, and Windows PE cleanup portability across test runners.
  - Added multi-error checker & per-function borrow recovery (up to `MAX_DIAG_ERRORS = 25` across declarations and functions with `ERROR_TY`/`fn_failed()` cascade suppression) alongside regression suite `scripts/test_checker_multi_error.py`.
- **Runtime, Concurrency, OS Substrate & Standard Library**:
  - Added `@interrupt`, `@weak`, `@naked`, `extern static`, strict `--no-sse`, `--stack-size`, relocatable DWARF, `x64-uefi` and `arm64-uefi`, parameterized x64 inline asm, `arm64`/`rv64` inline asm operands, `#core/acpi`, `#core/fdt`, `#core/pci`, `#core/uefi`, VirtIO 1.0 Modern MMIO, HPET, UEFI MemMap, and built-in Mach-O ad-hoc code signing.
  - Added thread-safe heap/FFI locking and the M:N multi-core coroutine scheduler (`#sync/pool`) on Linux and macOS, plus hardware `u8`/`u16`/`u32`/`u64` atomic intrinsics and fixes for `resize_zero` heap zeroing and `net/poller` wakeup scheduling.
- **AI Inference, Tensor, UI, Tooling & Embedded**:
  - Expanded `#tensor` and `examples/llm_engine` with Q4_K/Q6_K/Q4_1/Q5_1/Q2_K/Q3_K/Q5_0 kernels, `M=12` GEMM, paged SIMD attention, `--threads N` CPU parallelism, training backward ops, GBNF Trie/schema support, and `mmproj.gguf` VLM vision support.
  - Upgraded `#ui/widgets` with responsive layout, style classes, FLIP transitions, DnD, shortcuts, focus zones, and Rounds 12–14 productivity, virtualization, forms, shell, and inspector capabilities (`screen_aria`, `screen_virtual`, `screen_forms`, `screen_commands`, `screen_canvas_tools`, etc.).
  - Strengthened `xu doctor` SDK, desktop, and mobile phone diagnostics, hardened `#ui/phone` and `xu phone` P0–P3 mobile runtime/networking/IME/controls/CLI/assets, and updated ESP32 BLE HID / ESP-IDF CYD support.
- **Release & Bootstrap Policy**:
  - Updated CI/release workflows (`release.yml`, `restore_product_seed.py`) so every release always seeds from the immediately preceding published release rather than a static version or cache, with one-time `>>>` syntax and runtime atomic bridging (`seed_error_syntax_bridge.py`) when bootstrapping from `v0.14.2`.
- **Platforms & Upgrade**: Upgrade the compiler, standard library, and SDK tools together. See also [Chinese release notes](https://github.com/xulang-org/xu/blob/v0.14.3/RELEASES.zh-CN.md#xu-0143).

## Xu 0.14.2

- **Compiler Optimizations, Vectorization & Code Layout**:
  - **128-bit Intra-Block SLP Auto-Vectorization** (`opt_slp`, opt-out via `XU_NO_SLP=1`): Packs isomorphic unrolled array loads/ALU/stores and 4-way associative integer reductions into 128-bit SIMD lanes targeting ARM64 NEON (`LDUR`/`LDR Q`, `.2D`/`.16B`, `ADDP`) and baseline x86-64 SSE2 (`movupd`, `addpd`/`subpd`/`mulpd`/`divpd`, `paddq`, `punpck*`), with non-escaping `MI_ADDR` alias checks and strict IEEE-754 left-to-right preservation.
  - **Ext-TSP Basic Block Layout & Correlated Jump Threading**: Replaces greedy trace ordering in `opt_cfg` with Wu–Larus static edge weights and `cfg_exttsp_hot_order` chain merging plus loop rotation alignment; adds dominator- and range-based correlated jump threading (`opt_jump_thread`, opt-out via `XU_NO_JT=1`).
  - **Register Allocation & Loop/Scalar Pipeline**: Adds lifetime holes, Ball–Larus call-site weighting, selective caller-saved allocation across cold calls, and zero-spill constant/`MI_ADDR` rematerialization (`regalloc`); strengthens GVN load forwarding, scope-disjoint LICM hoisting and loop promotion (`opt_licm`), multi-factor loop unrolling, SROA (`opt_sroa`), `float64_bits`/`float64_from_bits` MIR lowering, and ARM64 indexed `f64` shift emission.
- **Runtime & Standard Library**:
  - Replaces `core/map` linear probing with compact SwissTable 8-slot SWAR `CTRL_LANE_MUL` control probing and 7/8 load factor; improves `core/chan`, `compress/lzw`, and word-level byte primitives in `core/intrin`.
- **Freestanding, Kernel & `#core` Primitives**:
  - Adds `usize`/`isize`, packed/union/bitfield C structs, freestanding `.bss`/`.data`/`.rodata`/`@section`/`@align`/`@export` statics, `[CONST]T`, `sizeof`/`alignof`/`offsetof`, generalized const evaluation, `static_assert`, `@noreturn`, `@panic_handler`, freestanding atomics/`irq_save`/GDT/IDT/CR/MSR/port-IO/`cpuid`/`syscall4` intrinsics, and multi-section ELF `ET_EXEC`/`ET_REL` (`.rela.<sec>`) across `x64-none`, `arm64-none`, and `riscv64-none`.
  - Adds `#core/addr`, `#core/ds`, `#core/elf`, `#core/fmt`, `#core/mmio` and expands `#core/arch`, `#core/alloc`, `#core/mem`, `#core/sync`, `#core/virtio` (including multi-sector `virtio-blk` reads).
- **AI Inference, Tensor & GPU**:
  - Adds low-precision tensor storage and inference support (`src/tensor`: `float`, `quant`, `view`) plus P4K4 signed Q4/Q8 kernels, `M=12` GEMM, and paged SIMD attention (`src/xu/mir/ai`).
  - Expands GPU/SDL support (`R32_UINT`, MRT `begin_render_targets`, storage texture/buffer bindings, `draw_indirect`/`draw_indexed_indirect`, `dispatch_indirect`) and adds hostless `Screen`/`Context` support plus `TreeView` multi-selection and cursor tracking fixes in `#ui/widgets`.
- **Platforms & Upgrade**: Upgrade the compiler, standard library, and SDK tools together. See also [Chinese release notes](https://github.com/xulang-org/xu/blob/v0.14.2/RELEASES.zh-CN.md#xu-0142).

## Xu 0.14.1

- **AI inference**. The pure-Xu LLM example packs GGUF Q4_0 and Q8_0 weights into the internal P4K4 layout for grouped matrix-vector and matrix-matrix kernels. Its paged key/value cache supports batched prefill and autoregressive decoding. The example loads F32 Safetensors and supported Llama- and Qwen2-compatible GGUF models.
- **Compiler**. Opt-in tensor fusion recognizes paged attention scores, scaled softmax and value accumulation. The compiler selects available scalar or SIMD kernel implementations by target. The optimizing pipeline also improves loop-invariant code motion, loop unrolling, global value numbering for direct calls, register coalescing and native code generation.
- **Runtime and standard library**. Short string operations use faster paths. X25519 and modular exponentiation use optimized arithmetic. TLS 1.3 completes more supported handshake combinations, and the JSON parser checks node limits.
- **Platforms and upgrade**. macOS SDK binaries and standalone installers are ad-hoc signed. The CLI signs temporary executables for native Apple Silicon runs and tests. Upgrade the compiler, standard library and SDK tools together. GGUF files keep their existing format and are packed in memory as they load. See the [technical release article](https://xulang.org/blog/xu-0-14-1) and [Chinese release notes](https://github.com/xulang-org/xu/blob/v0.14.1/RELEASES.zh-CN.md#xu-0141).

## Xu 0.14.0

- **Operating System Kernel & Bare-Metal Support (Freestanding & #core)**:
  - Adds freestanding unhosted execution profiles: source directive `$freestanding`, project manifest `xu.xun` (`profile: freestanding`), and CLI flags `--profile=freestanding` / `--no-std`, completely isolating the compiler output from host OS syscalls, schedulers, and libc.
  - Strictly isolated hardware contracts: introduces raw pointer type `*raw T` guarded by mandatory `unsafe { ... }` blocks, volatile MMIO intrinsics (`volatile_read` / `volatile_write`), and precise structure layout attributes (`@repr("C", align: N)` and `@repr("C", packed)`).
  - Pure static `#core` foundation library: includes `#core/arch` (CPU interrupt handling, control registers, 8259A PIC, 8254 PIT, IDT gates), `#core/mem` (zero-allocation memory primitives), `#core/alloc` (pluggable `GlobalAlloc` allocator contract), `#core/sync` (interrupt-safe spinlocks `IrqSpinlock`/`Spinlock` with RAII auto-restoring guards), `#core/task` (cross-architecture 192-byte atomic context switching, `TrapFrame` exception snapshots, and syscall dispatch entries), and `#core/virtio` (VirtIO MMIO drivers, block devices, and network devices).
  - Scaffolding & Developer Tooling: adds `xu init --baremetal <name>` and `xu new --baremetal <name>` commands to scaffold multi-architecture kernel projects, custom linker scripts, and Makefiles emitting lean freestanding kernel ELFs (~1.9 KB to 2.4 KB).
- **Advanced Compiler & Memory Optimizations**:
  - GVN can reuse loads across direct call chains proven to only read memory or write to their own stack frames. Recursive cycles, indirect calls and calls without analyzable bodies remain conservative.
  - GVN can retain loads across stores to disjoint byte ranges of the same base, including constant-index slice element stores.
  - Direct acyclic call chains preserve unrelated loads when every possible write maps to a fixed byte range relative to an unchanged incoming argument.
  - GVN retains dominating load facts at control-flow joins whose incoming paths all carry the same memory version as the immediate dominator.
  - Single-read PGO profile indexing: builds read and index the PGO profile once, accept tab-separated block counts, and report the line of malformed data. Profile-guided function reordering preserves DWARF function ranges and source locations.
  - Matrix loops use the normal typed lowering on ARM64 and x64; experimental GEMM rewrite is kept inactive pending complete bounds and dependency checks.
  - Cooperative scheduling polling: set `XU_TASK_POLL=1` at build time to try cooperative scheduling polls in main module `while` and integer range loops on optimized native ARM64 and x64 executables.
- **Installer, Toolchain & Platform Improvements**:
  - Native setup installer and interactive wizard strictly enforce pure English ASCII across all terminal locales and encoding environments.
  - Setup installer automatically ad-hoc codesigns unsigned macOS arm64 tools and execution outputs (`codesign --force --deep --sign -`), eliminating Gatekeeper blocks and process kills on Apple Silicon.
- Upgrade the compiler, standard library, and SDK tools together.

## Xu 0.13.3

- **Ownership-Aware Optimization & Alias Disambiguation**:
  - Propagates borrow exclusivity and disjoint ownership scopes (`scope_id`) into SSA memory instructions.
  - Implements scope-disjoint loop invariant hoisting (`opt_licm`), safely hoisting invariant memory loads past loop stores belonging to disjoint alias domains.
  - Hardens GVN load forwarding with monotonic global epoch verification, eliminating stale value forwarding across aliased stores.
- **Microsecond Scheduler & Bounded Coroutine Stack Analysis**:
  - Adds interprocedural call-graph stack analysis to calculate bounded frame heights, routing bounded coroutines ($\le 12$ KB) to zero-syscall 16KB tiny stack slabs (`task_spawn_tiny`).
  - Implements `S_AFFINITY` L1/L2 cache handoff slots in the scheduler deque to drastically minimize tail latency and context-switch ping-pong.
  - Strictly preserves the standard 1MB guarded stack allocation contract on desktop platforms.
- **Channel Communication & SPSC Move Elision**:
  - Optimizes provably sequential 1:1 single-producer single-consumer channels into direct SSA register moves (`opt_chan_elide`), eliminating runtime channel queues and allocation overhead.
  - Achieves zero-copy direct stack-to-stack rendezvous handoffs on unbuffered channels (`C_RDST`, `C_DIRECT`).
- **MEMOIR GEMM Vectorization & Local SROA**:
  - Scalarizes local aggregate structures into distinct SSA virtual registers (`opt_sroa`), eliminating struct padding holes.
  - Vectorizes GEMM 3-level loop nests with embedded micro-kernel tiling runtime routines (`opt_tile`).
- **Profile-Guided Optimization (PGO) & Binary Layout Reordering**:
  - Adds native CLI `--pgo <file>` and `--pgo-file=<file>` flag parsing in the compiler driver.
  - Reorders binary functions according to execution weight (BOLT-style clustering) across all architectures (ARM64, x64, RISC-V, LoongArch).
  - Out-of-lines cold blocks and reverses branch conditions in `opt_cfg_pgo` to make happy paths fall through with zero Taken-branch decoding stalls.
  - Delivers standalone PGO profile inspection and merging utility (`scripts/generate_pgo_profile.py`).
- Upgrade the compiler, standard library, and SDK tools together.

## Xu 0.13.2

- HTTP bounds pending server request and client receive buffers, decodes chunked bodies incrementally, and serves static `HEAD` and byte-range responses without reading the whole file.
- File I/O reuses buffer capacity in `DirFS`, avoids an extra allocation when a whole-file read reaches EOF, and releases Windows directory enumeration buffers on success and failure.
- The cooperative scheduler batches socket waits when it runs out of runnable tasks. The runtime also reduces hash map memory and reuses AES initialization tables.
- String operations scan shorter buffers a word at a time on ARM64 and x64 and use single-byte paths for prefix and suffix checks. Split results keep owning their strings when the result array grows.
- Upgrade the compiler, standard library, and SDK tools together. The SDK targets Linux, macOS, and Windows on ARM64 and x64, with cross-built Linux LoongArch64 and RISC-V SDKs.

## Xu 0.13.1

- Standard Library Hardening & Full Zero-Stub Implementation:
  - `compress/zstd`: Corrects frame header content size encoding and parsing; enforces complete last block verification with truncated input protection; cross-verified with `bsdtar` libzstd 1.5.7.
  - `sync.Cond`: Re-engineers notification semantics on registered waiter queues, ensuring exact 1-waiter signaling, full broadcast waking without waiter limits (verified with 4097 coroutines), and zero unobserved notification leakage.
  - `os/exec`: Implements cross-platform streaming pipes (`stdin_pipe`, `stdout_pipe`, `stderr_pipe`) with Windows handle inheritance and descriptor recycling on startup failure.
  - `os/signal`: Implements real OS console signal trapping and dispatching (Windows SRWLock+Event and Unix signal hooks) with channel ownership preservation on invalid input.
  - `net/http`: Adds HTTPS connection pooling and reuse by host/SNI and TLS config, idle connection pruning on `Connection: close`, explicit `close_idle_connections()`, and safe idempotent retries.
  - `net/poller`: Bridges `Poller` onto `EventSet` persistence; implements native Windows `WSAPoll` batch socket polling for zero-latency wakeups.
  - `net/http2`: Adds RFC 7541 HPACK Huffman decoding (`decode_huffman`) for response status and header parsing.
  - `net`: Implements real `SOCK_RAW` IP socket support (`dial_ip`, `listen_ip`, `listen_packet`) for IPv4/IPv6 and protocol dispatch.
  - `crypto/cipher` & `encoding/json`: Adds AES-CFB and AES-OFB streaming cipher modes; expands JSON parsing capacity to 64 MiB with `parse_max`.
  - `time`: Adds cross-platform external IANA TZif database loading via `$env:ZONEINFO` with builtin Windows fallback.
- WebAssembly & Phone Game Linking:
  - Export top-level functions to WebAssembly with `--wasm-export`.
  - Added native archive and C bridge linking for ARM64 iOS and Android app objects.
- Runtime & Concurrency:
  - Guarded task stack cache, optimized `strings.Reader` borrow, and bridged hosted socket wrappers for published seeds.
- Upgrade the compiler, standard library and SDK tools together.

## Xu 0.12.6

- Complete C FFI & `xu cbind`: Adds full object/app/native linking across ARM64, x64, RISC-V, and LoongArch backends, C unions and bitfields, `extern` globals, C closure callbacks, FFI diagnostics, and `xu cbind` C header generation with layout assertions.
- Native Phone Game Host & `#app`: Adds `xu build --phone --phone-profile game` for native SDL GPU mobile apps, `#app` stdlib module and resource packaging (`examples/phone_game`), ARM64 stack-switching phone game runtime, and safe-area/back-key/resume events.
- Memory safety & Zero-GC hardening: Tightens static borrow, move, `unsafe`, closure, `match`/`select`/`or`, and `xu` spawn checks across containers and generics; adds string COW byte writes, immortal static headers for boxed zero-sized structs, 16KB task stack guard pages, runtime overflow checks, and the 67-check `memsafe-gate` regression suite.
- MIR optimizer & codegen performance: Adds x64 XMM register allocation and direct SSE2 `f64` lowering, x64 `cmp+cmovcc` select fusion and `lea` lowering, ARM64 power-of-2 parity/div/`mul 2^k+1`/`cmp+csel` fusion, compound `||`/`&&` fast-entry guards, dominator range bounds and div/cmp folding in `opt_gvn`, inclusive `<=` loop versioning in `opt_bce`, small constant-trip loop unrolling in `opt_ifconv`, and local-backed switch LUTs with zero-env function-value devirtualization.
- Runtime hot paths: Accelerates Base64, string operations, and MD5 block compression and hex formatting in `runtime/core`.
- Upgrade the compiler, standard library and SDK tools together.

## Xu 0.12.5

- Pure-Xu `#internal/sdl` backend with dynamic FFI: Replaces the C driver in `#internal/sdl` with a pure-Xu implementation via dynamic FFI, eliminating C native build friction for windowing and GPU subsystems.
- Hostless `#ui/font` stack: Adds `FontStack`, `GlyphAtlas`, text layout, hit-testing, caret navigation, builtin ASCII fallback rasterization, and standalone TrueType (TTF) parsing.
- Hostless XDF1 export: Adds `Frame.export_xdf()` and `phone.Canvas.export_xdf()` to serialize UI draw commands into sealed XDF1 binary buffers for headless replay, testing, and cross-process streaming.
- `#gpu` SoftBlob & SoftBlobRef: Adds CPU-side mesh and texture payloads with ownership tracking and bounds validation for software renderers and headless pipelines; adds `gpu.is_available()` device probe.
- Multi-touch events: Adds `Event.touch_id` contact identification and `EVENT_TOUCH_*` event handling in SDL input queues.
- Software framebuffer presentation: Adds `Window.present_rgba` for CPU-side raster display and software fallback.
- Text selection and copy: Adds selectable text and clipboard copy infrastructure across widgets; fixes phone `TextField.selected_text` mutability.
- Upgrade the compiler, standard library and SDK tools together.

## Xu 0.12.4

- Extends typed-MIR optimization with global value numbering, loop-invariant code motion, loop bounds-check elimination, and forwarding values from stores to loads across loop iterations. Set `XU_DUMP_MIR` to a function label substring or `*` to inspect the optimized MIR.
- Improves ARM64 and x64 code generation for constant division, conditional selection, integer rotates, and floating-point square roots.
- Adds iOS and Android project generation through `xu build --phone` and the `#ui/phone` kit. The native hosts provide edge-to-edge insets, text input via the system IME, clipboard access, and haptics. Mobile packaging requires the platform toolchain. Physical-device and app-store acceptance require separate validation. See [phone host setup](src/ui/host/phone/README.md).
- Aligns desktop and phone controls with XUUI design tokens and fixes non-ASCII text in installer and uninstaller scripts.
- Upgrade the compiler, standard library and SDK tools together.

## Xu 0.12.3

- Restores typed-MIR inlining, integer tail recursion and periodic loop folding. String repetition allocates its output once. Hardware AES, ARM64 SHA-256, bit operations and hex encoding use native instructions where supported. Linux and macOS I/O waiters share each idle poll round.
- Fixes implicit shared borrows in bindings and assignments, restores native linking and resource cleanup, and bounds DEFLATE compressor output growth.
- Adds explicit-endian binary32/binary64 storage and bit conversions, and a WASI host for compiler tooling.
- Adds standard-library GPU render and compute passes, validated non-owning resource references, window surfaces and per-window input events. Native GPU support depends on the platform backend.
- Upgrade the compiler, standard library and SDK tools together.

## Xu 0.12.3-dev.8 (development)

Adds pure portable `window/events` data and per-window input queues for keyboard, fractional pointer/wheel and owned UTF-8 text/IME editing. Window supports text activation/caret area and relative/grab pointer controls. Focus loss and bounded-queue/text/allocation failures clear cached held input; an explicit reset event reports lost input, with repeat suppression until a fresh key press. Events retain window routing, physical versus logical keys and modifiers without exposing SDL event pointers. Input actions and gameplay remain in engines. SDK acceptance checks pure event data without C/SDL and compiles input APIs; other-platform real OS input and custom IME candidates/touch/gamepad remain unverified or pending. This is an unpublished development build. See [window](src/window/README.md).

## Xu 0.12.3-dev.7 (development)

Adds independent window lifecycle/state and typed GPU surfaces/frames for SDR presentation. Render and compute passes share the acquired frame command, retained resources and fences. Acquired images never escape as ordinary textures; abandonment clears black and submits because acquired swapchain commands cannot be cancelled. Surface/window/device closure safely invalidates descendants and preserves the first cleanup error. The packages share one private SDL backend and `XU_SDL_LIBRARY`, replacing the unpublished GPU-specific override. Window input streams, HDR presentation and Vulkan/D3D12 hardware execution remain pending. This is an unpublished development build. See [window](src/window/README.md) and [GPU contracts](src/gpu/README.md).

## Xu 0.12.3-dev.6 (development)

Adds buffer compute pipelines/passes, explicit read/write bindings, uniform data and dispatch on the standard GPU encoder. Compute and render passes share retained resources and fence submission; dependent dispatches use separate passes. Validates binding counts, usages, aliases, workgroup dimensions and closed/foreign owners. Shader metadata and indexing remain the author's contract. Metal hardware checks cover exact chained results, early owner closure, cancellation and cleanup/retry after injected failures; Vulkan/D3D12 execution, storage textures and presentation remain pending. This is an unpublished development build. See [GPU contracts](src/gpu/README.md).

## Xu 0.12.3-dev.5 (development)

Adds safe IEEE binary64 bit reinterpretation, binary32 conversion with ties-to-even rounding, and explicit-endian integer/float storage in tight u8 arrays. Corrects abs/copysign/signbit for negative zero and NaN sign bits. UI wire scalars share the standard conversion while retaining canonical positive zero and finite-only decoding. Existing []int binary APIs are unchanged; no C/GPU dependency or binary32 numeric type is added. This is an unpublished development build.

## Xu 0.12.3-dev.4 (development)

Adds standard GPU textures/mips, samplers, vertex/fragment shaders, configurable graphics pipelines, command encoders and render passes with resource retention, depth, indexed/instanced draws and pixel readback. C2 accepts existing C1 scalar signatures alongside borrowed spans, including mixed floating calls/results. Offscreen hardware acceptance covers macOS arm64 Metal; Vulkan/D3D12 execution, presentation, compute and advanced render features remain pending. See [GPU contracts](src/gpu/README.md). This is an unpublished development build, not a release.

## Xu 0.12.2

The product compiler lowers checked programs to typed MIR and self-hosts from the published `v0.12.2-seed.1` compiler. Upgrade the compiler, standard library and SDK tools together.

- Windows ARM64 supports native executables and COFF application objects. Windows socket readiness rejects non-socket handles, and environment lookups handle mixed-case names.
- The Windows installer and updater declare current-user execution for per-user installation and reinstall. Packaging failures include the compiler's output and exit status.
- Project builds resolve local package requirements. Builds optimize by default. Use `--no-opt` to disable optimization. Numeric `-O` flags have been removed.
- `xu get` and `xu install` restore pinned package installation with lockfiles and checksum verification. `--offline` and `--frozen` use local dependency data.
- Linux x64 and ARM64 support application objects and native desktop packaging.
- `xu build` and `xu run` support opt-in XACP startup, discovery and loopback TCP. XACP-enabled programs on Linux and macOS support process output capture.
- The SDK targets macOS, Linux and Windows on ARM64 and x64. Linux LoongArch64 and RISC-V SDKs are cross-built.

## Xu 0.12.2-seed.1 (bootstrap seed prerelease)

Dedicated seed release of the restored self-hosting compiler, frozen before integrating PR #197. Use this explicitly pinned version to build the next compiler generation. It retains the old product compiler and matching standard library and tools; it does not include the new compiler implementation from PR #197. This is a bootstrap prerelease, not a stable product release. Platform acceptance and artifact hashes are recorded with the GitHub Release.

## Xu 0.12.2-dev.1 (development)

Restores the self-hosting product compiler (`src/cmd/compile`, `src/xu`) from `0.12.0-dev.1`. The clean-architecture compiler shipped in 0.12.1 miscompiles common programs (`for` range loops, slice fields, string concatenation and comparison, struct returns) and cannot build itself, so the hosted seed → Gen1 → Gen2 → Gen3 chain is blocked. With the restored compiler the chain reaches a byte-identical Gen2/Gen3 fixed point again. Development of the clean-architecture compiler continues on its own branch and is not part of the product chain until it can self-host. `internal/modulepath` prefix matching is restored for every prefix.

## Xu 0.12.1

- Compiler Clean Architecture: fully eliminated legacy monolith compiler code (-125k lines), establishing a strictly layered, acyclic modular compiler (L0 Span/Token/Lexer/AST/Parser -> L3 MIR -> L4 MC/Target/Codegen/Obj -> L5 Driver -> L6 CLI).
- Microarchitecture & Chip-Aware Optimization:
  - Per-chip modular package architecture (`@xu/target/chips/*`) supporting Apple Silicon (M1/M2/M3/M4), ARM Cortex-A76, Cortex-A53, Cortex-M4, x86-64-v3, ESP32-C3 (RV32IMC), ESP32-LX6, and generic fallbacks.
  - Hardware cryptographic instruction sets integration for Apple Silicon (AES, SHA-256, SHA-512, SHA-3, SM3, SM4, scalar CRC32, LSE atomics).
  - Pre-emission instruction-level fusion (`opt_fuse`): automatic detection and emission of hardware single-cycle Fused Multiply-Add (`madd`) and Fused Multiply-Sub (`msub`), eliminating temporary register spills.
  - Target-directed optimization pipeline: automatic host chip detection and manual `--chip`/`-march` flags driving cost models for If-Conversion (`MI_SELECT`), loop unrolling, and loop rotation (Loop Inversion).
- Performance & Correctness:
  - 13/13 benchmark suites pass with 100% bit-exact output match against Clang -O3, delivering substantial latency improvements (e.g. `gcd_sum` within 1.06x of Clang, `nested_loop` eliminating 64 million branch jumps).
  - 8/8 cross-platform execution tests pass across native ARM64 Mach-O and x64 ELF.

## Xu 0.11.4

- Compiler: eligible ARM64 integer/bool sibling tail calls restore the caller frame before jumping. Pure scalar additive self recursion can use an accumulator loop; checked arithmetic, bounded readonly byte scans, string operations and proved eight-round CRC loops retain their specialized paths. Ownership, address, ABI, debugging and instrumentation exclusions keep their ordinary fallback. No general performance improvement is claimed.
- XUN & standard library: XUN duration validation advances through its input, collection nesting is bounded by `MAX_DEPTH` (64), multiline payload indentation is preserved, and typed-list parsing/serialization retains its tag and validates inherited scalar types (typed-list output spelling changes; legacy nonempty `!s[...]` scalar input remains accepted). Standard library adds `sys_setsockopt` / `os.setsockopt` and IPv4 UDP multicast (`net.listen_multicast_udp`, `join_group`, `leave_group`), TOML `[[array]]` table-of-tables parsing, and resumable `crypto/cipher` CTR keystreams.
- Desktop & UI: `ui.App.with_content` adds host-side content windows across macOS, Windows and Linux; `xu desktop` supports native app content plugins and macOS `Info.plist.fragment` / resource bundle merging.
- ESP32: adds portable display surfaces (`embedded/display`), MQTT/BLE remote control (`embedded/mqtt`, `embedded/wifi/tcp`), 16-bit absolute HID pointer reports (`0..32767`, 5-byte control payload), and Xtensa relocatable ELF object emission (`--emit-obj`) with `c_call6` external C symbol bridging for linking against official ESP-IDF static libraries (`examples/esp32/idf_cyd`, `0.5.0`). The fixed-profile pure Xu Wi-Fi/BLE coexistence and CYD status application remain experimental source with documented WPA2-PSK/CCMP and single-peer legacy SMP Just Works limits.
- Brand assets: retain the original 0.11.2 UI morph source snapshot with its provenance, credits and external rendering requirements. The historical creative copy does not identify the current SDK.

Upgrade the compiler, standard library and product tools together. Desktop is `1.3.57`, setup is `1.2.48`, and the native tool remains `0.1.3`. No firmware is flashed or distributed by this SDK release. Native acceptance covers macOS, Linux and Windows on ARM64/x64; LoongArch64 and RISC-V packages are cross-built. Benchmark results retain their own measured compiler version and source commit.

## Xu 0.11.4-dev.5 (development)

## Xu 0.11.4-dev.4 (development)

Integrates the reviewed ARM64 tail-call and byte-processing optimizations with XUN duration/depth bounds, multiline indentation and typed-list round trips. Adds the experimental fixed-profile ESP32 Wi-Fi/BLE status application and the original 0.11.2 UI morph source snapshot. Compiler, standard library and tools must be upgraded together. Desktop is `1.3.55` and setup is `1.2.46`.

ESP32 coexistence retains the documented WPA2-PSK/CCMP and single-peer Just Works limits. Final external full-MTU reply acceptance remains pending after a host LAN `EHOSTUNREACH`; previous gateway probes do not complete that acceptance. DHCP renewal, Group Rekey, DNS/TCP, SoftAP and WPA3/PMF remain unavailable. This development integration does not claim a completed hardware release.

## Xu 0.11.4-dev.3 (development)

Integrates safe framed ARM64 sibling tail calls with the scalar accumulator, checked-arithmetic register allocation, readonly byte-scan, string SIMD and CRC-loop optimizations. Restore saved registers and the current frame before an eligible in-unit integer/bool sibling jump; retain ordinary calls for frame addresses, owners, references, instrumentation, debug modes and coroutine stack checks. Both optimization groups are validated together. This is a development build; upgrade the compiler, standard library and tools together. Desktop is `1.3.54` and setup is `1.2.45`.

## Xu 0.11.4-dev.2 (development)

- Compiler: keep checked integer loops in registers across reserved arithmetic traps, and admit bounded, call-free byte scans of shared string parameters to ARM64 register allocation.
- Optimization: turn pure scalar self recursion with one wrapping integer addition per recursive result into an accumulator loop. Non-additive recursion, ownership, references and side effects retain their existing paths. Recognize the CRC bit loop after load commoning and preserve the exact eight-iteration proof.
- Strings: specialize empty and one-byte `contains`, use a borrowed prefix scan, and expose byte replacement invariants to the checked SIMD emitter. Preserve byte values, independent result ownership and scalar tails.

This is a development build. Performance measurements apply to their recorded workload, compiler and host; no general speedup or timing parity across targets is claimed. Upgrade the compiler, standard library and tools together. Desktop is `1.3.53` and setup is `1.2.44`.

## Xu 0.11.4-dev.1 (development)

ARM64 code generation can restore a caller's stack frame and saved registers before jumping to an eligible sibling function. This allows integer/bool mutual tail recursion to run with bounded stack usage even when parameters occupy frame slots. Admission is limited to in-unit direct calls with at most six register arguments and a matching scalar return; functions with non-scalar locals or temps, address formation, or drop operations retain ordinary calls. Debug, coverage, test, unoptimized, and coroutine-stack-check builds retain the existing framed call path. Other architectures and self calls keep their existing behavior.

## Xu 0.11.3

- Compiler: SSA reassociation and periodic-reduction proofs preserve the actual loop backedge; narrow integer normalization follows the physical register width; very small GEMM tiles retain the scalar path when kernel setup would dominate.
- Native interoperability: opt-in `xu-c-2` passes synchronous borrowed i64 spans through checked `&[]int` / `$&[]int` parameters. Call-scoped descriptors expose length and data only. Existing C1 libraries remain supported; older products explicitly reject C2 objects. C2 currently accepts 64-bit integer scalars and `int` / `void` results; use a Xu wrapper for native function values.
- Correctness: binary64 rounding preserves integral large values, signed zero and non-finite inputs; `log(±0)` returns negative infinity, and `log(+Inf)` / `frexp` special inputs terminate. Wide unsigned multiplication/division use all input lanes and diagnose quotient overflow. Owned string slices index complete descriptors and preserve independent ownership.
- ESP32: pure Xu Xtensa ELF/image generation, ROM calls/callbacks, BLE building blocks, and bounded WPA2/CCMP/DHCP/ARP/ICMP primitives. The supported board profile is ESP32-D0WD-V3 rev3.1, 40 MHz XTAL, 4 MiB flash. Standard `WifiDevice` APIs remain unavailable; persistent station operation, lease renewal, DNS/TCP, Internet access and BLE/Wi-Fi coexistence are not supplied by these primitives. Just Works and plaintext bond-storage limitations remain as documented in the packages.
- Windows SDK: installers carry an `asInvoker` application manifest for current-user startup. All-users installation still requires administrator privileges.

Upgrade the compiler, standard library and product tools together. Desktop is `1.3.52`, setup is `1.2.43`, and the native tool remains `0.1.3`. Release acceptance covers native SDK builds, runtime protocols and installation on macOS, Linux and Windows, each on ARM64/x64; LoongArch64 and RISC-V SDKs are cross-built. This release does not claim a general speedup. Cross-language measurements identify their own compiler commit and workload inputs.

## Xu 0.11.3-dev.15 (development)

Integrates binary64 special-value rounding, full-width unsigned arithmetic, correct owned string-slice indexing, Windows SDK current-user installer manifests, and ESP32 WPA2/CCMP/IPv4 protocol primitives. Retains the borrowed i64 native ABI and pure Xu ESP32 backend. Standard `WifiDevice` APIs remain unavailable until a persistent hardware driver is connected; protocol and board probes do not imply a complete Wi-Fi application. No general performance improvement is claimed for this integration.

## Xu 0.11.3-dev.14 (development)

Fixes string-array slicing reading later elements at byte offsets instead of descriptor offsets. Source and destination indexing now share the existing scaled element offset, preserving the 24-byte descriptor layout, independent slice ownership and bounds traps without adding another per-element multiplication. This is a development build.

## Xu 0.11.3-dev.13 (development)

Fixes unsigned full-width integer arithmetic in math/bits: mul64 now masks logical high-lane shifts, and div64 divides the complete 128-bit dividend, reports quotient overflow and preserves unsigned quotient/remainder bit patterns. A zero high lane uses bounded unsigned 64/64 shortcuts instead of the general 64-step division. Only ARM64 and x64 calls use the existing native high-multiply helper; other targets retain the semantic implementation. No new ISA or constant-time guarantee is introduced. This is a development build.

## Xu 0.11.3-dev.12 (development)

Windows SDK installers now embed an `asInvoker` application manifest, so current-user installation can start from a normal terminal on ARM64 and on x64 builds using the native PE fallback. Existing GUI installer resources remain intact. SDK installation checks verify the embedded policy through the Windows loader, including on administrator CI runners. This is a development build.

Fixes software binary64 floor, ceil, truncation and rounding for non-finite values, signed zero and large integral inputs. Round compares the fractional part instead of adding 0.5, avoiding incorrect results near half-integers and the 2^52 boundary. Log now returns negative infinity for either zero and terminates for positive infinity; Frexp preserves zero, infinity and NaN with exponent zero. Hardware rounding paths remain available. This does not change finite Log approximation or provide a new FMA accuracy guarantee. This is a development build.

## Xu 0.11.3-dev.10 (development)

Adds the opt-in `xu-c-2` native ABI for synchronous borrowed i64 spans. `i64_span` and `i64_span_mut` parameters become Xu `&[]int` and `$&[]int`; a call-scoped C view exposes length and contiguous data without transferring array ownership or capacity. The platform adapter handles integer register and stack arguments, including Win64 shadow space. Both native pack tools accept the versioned format; older products reject it instead of interpreting a borrow as an integer. Existing `xu-c-1` archives remain supported. This ABI currently accepts 64-bit `int` scalars and `void`/`int` results; native function values require a Xu wrapper. This is a development build.

## Xu 0.11.3-dev.9 (development)

Integrates SSA integer/mask reassociation with SCCP, periodic reductions, floating-point negation correctness, and guarded Tile cost selection from the reviewed development stack. Preserve all prior optimization and module versions during integration. Periodic-reduction proofs now follow the additive bias on the actual backedge value, including the reassociated (sum + masked) + bias form, without inferring it from an unused sibling expression. The shared narrow-result normalization now uses the physical GPR width: i32 is already a full register on RV32 and Thumb, so it no longer executes the 64-bit shift/sign-extension idiom there. Native macOS ARM64 SDK checks use the supported macos-15 ARM64 runner after macos-26 jobs repeatedly ended before runner assignment; the same build, installation and runtime checks remain enabled. This is a development build.

## Xu 0.11.3-dev.8 (development)

Integer GEMM Tile lowering now keeps tiny positive nests with M+N+K below five on ARM64 or four on x64 on the original scalar path, avoiding the micro-kernel's full entry guards and register saves. Known tiny bounds omit the guarded micro-kernel entirely; bounds that already prove the minimum size need no runtime cost check. Bounds, alias checks and scalar trap behavior remain intact. This is a development build.

## Xu 0.11.3-dev.7 (development)

Integer GEMM Tile recognition now accepts a proven inner backedge copy at the end of a merged self-loop as well as a separate copy latch. It preserves B's element count across descriptor reloads in the alias guard, retains bounds and dependence proofs, and writes the correct final induction value for each representation. Unsafe early copies, side effects and ambiguous entries retain scalar lowering. This is a development build.

## Xu 0.11.3-dev.6 (development)

Constant unary negation now distinguishes integer arithmetic from f64 bit patterns. Floating constants flip only their sign bit, preserving signed zero, infinities and NaN payloads instead of negating their encoded integer value. This fixes optimized negative floating literals in matrix, norm and reduction code without changing the integer wrapping contract. This is a development build.

## Xu 0.11.3-dev.5 (development)

The verified SSA window now performs bounded sparse conditional constant propagation before Phi destruction. A monotone constant lattice and executable-edge worklist jointly simplify integer/boolean values, branches and Phi inputs, then remove proved unreachable blocks. Loads, calls, floating-point values, exposed storage and exceptional arithmetic remain conservative. Analysis-budget rejection leaves the original function intact. This is a development build.

## Xu 0.11.3-dev.4 (development)

ARM64 periodic integer reductions with the same proved constant induction at every entry now fold in MIR before register and frame planning. The rewrite preserves the incoming accumulator and final induction, then reuses CFG and dead-code cleanup to remove the loop's temporary storage. Dynamic, differing and width-converting entries keep their existing paths. This is a development build.

## Xu 0.11.3-dev.3 (development)

Proved ARM64 integer reductions of `(i & mask) + bias` use a constant-step periodic sum when the mask is `2^k - 1` through 65535. The slot and SSA paths share the same lowering, preserving signed starting indices, wrapping accumulation, zero-trip guards and the final induction value. Other masks keep the existing SIMD path. This is a development build.

## Xu 0.11.3-dev.2 (development)

ARM64 shift/add and shift/sub fusion now proves that the shift result and any skipped local load have only one use across the whole function. This preserves values shared across basic blocks by CSE instead of leaving later reads uninitialized. It fixes optimized compilation failures in mutable-method and named-function-value reduction loops while keeping their SIMD lowering available. No API or ABI changes. This is a development build.

## Xu 0.11.3-dev.1 (development)

The SSA simplifier linearizes bounded, same-block word-integer addition/subtraction and AND/OR/XOR trees before common-subexpression elimination. It combines separated constants and masks, cancels opposite arithmetic terms and duplicate XOR terms, and removes repeated AND/OR operands. Shared intermediate values remain intact; floating-point, narrow integers, address-exposed storage and Phi edges retain their existing semantics. No API or ABI changes. This is a development build.

## Xu 0.11.2

- **Event-driven HTTP server**: Linux epoll/eventfd and macOS kqueue manage persistent connections with bounded accept and handler scheduling. The EventSet backend has a configurable 110,000-connection ceiling; actual capacity depends on OS limits and resources. Optional `sync_handlers` runs short, nonblocking handlers on the event-loop thread; other platforms retain the legacy backend.
- **Explicit desktop builds**: UI imports and a `www/` directory no longer enable desktop packaging or WebView during `xu build`. Use `xu build App/ --desktop` for the Draw host, and add `--webview` explicitly for WebView applications.

- Route hosted security-store and socket-readiness calls to their dedicated emitters; reject unknown MIR calls explicitly. Darwin socket readiness now builds and decodes kevent fields using the correct register operands, widths and flags.
- Wake SQL pool waiters when capacity changes or the database closes, including discarded/expired connections and increased connection limits. Publish returned idle connections under the pool state lock.
- Enforce HTTP request-body limits at zero and other decimal boundaries. In-memory pipes notify both endpoints of closure, interrupt blocked operations and retain already-buffered reads before peer EOF.

Stable release integrating architectural modularization, self-hosting reproducibility, scale stability governance, and unified target constraints since 0.11.1. Upgrade the compiler, standard library, and product tools together. Platform binaries and checksums are listed with the release assets.

- **Modular UI Architecture**: Chart components are fully decoupled into an independent `@ui/chart` package, featuring 30 chart series types, animation state management, and high-level drawing, decoupling from `@ui/widgets` and sample applications like `component_workshop`.
- **Compiler Robustness and Self-Hosting**: Fixed XUN configuration infinite loops on empty keys and block body parsing; added regression tests for invalid inputs and empty-type arrays; restored reproducible three-generation self-hosting (`Gen2 == Gen3` fixed point) across supported seeds.
- **Optimization Scale Stability**: Established a stability testing harness across varying translation unit sizes, ensuring consistent optimization admission and transformation invariants without threshold-induced divergences.
- **Unified Register Constraints and Function Analysis Summaries**: Standardized target machine register footprint constraints (`td_extra_gpr_home`) and introduced read-only function analysis summary abstractions (`mir_fn_summary_ro` / `MFn.summary()`).
- **Runtime and Linker Integrity**: Preserved subprocess interrupt symbol `___error` on macOS native static linking, with full cross-platform deadline and cancellation cleanup in `os/exec.command_context`.
- **Compiler Warning Elimination**: Resolved all compilation and link diagnostics across self-hosted and native product tool builds, including zero-division guard paths, Clang tautological comparisons, Swift UTType migration, and layout modularization for composite desktop UI setup models.

## Xu 0.11.2-dev.3 (development)

Native macOS static linking preserves the `___error` symbol used when subprocess waits are interrupted. The compiler-owned Mach-O object converter now matches the UI packaging converter, so programs using `os/exec` can link native archives without an undefined `__error` symbol. This is a development build.

## Xu 0.11.2-dev.2 (development)

Remove duplicate empty-block, operand-freshness and shift-chain helper declarations introduced when optimizer changes were combined in dev. The existing CFG and conservative shift-chain implementations remain authoritative. Conditional branches use the established two-path emission again while the new fallthrough optimization is reworked; this preserves compiler argument parsing and register-cache edge state during self-hosting. This is a development build.

## Xu 0.11.2-dev.1 (development)

Commands created with `os/exec.command_context` now observe cancellation and monotonic deadlines while running. `run`, output capture and `start`/`wait` terminate and wait for the direct child before reporting the context error. Unix waits retain the exact child PID across pipe descriptor cleanup and retry interrupted waits; Windows retains process handles until termination completes. Normal exit status and the public command API remain compatible. Descendant process trees are outside this contract. This is a development build.

## Xu 0.11.1

Stable release integrating the changes since 0.10.12. Upgrade the compiler, standard library and product tools together. Platform binaries and checksums are listed with the release assets.

**Source migration:** legacy `mut name :=`, `let mut name: T = ...`, `mut &value` and `&mut T` syntax is removed. The parser rejects these spellings with H38 diagnostics. Use `$name :=` or `let $name: T = ...` for mutable bindings, `$&value` for writable borrows and `$&T` for writable reference types. LSP completions and highlighting follow the current syntax.

- Compiler performance work ([#84](https://github.com/xulang-org/xu/pull/84)) improves scan/carry vector pattern recognition, small-unit CFG inlining and single-byte string replacement.
- Constant array literals receive independent owned storage, fixing shared SHA-256 workspace races that corrupted RSA-PSS and TLS verification on macOS x64 ([#78](https://github.com/xulang-org/xu/pull/78)). Optimized interface calls also preserve coroutine context and live ARM64 scalar values, fixing SQL pool crashes.
- UI adds typed action dispatch by control ID, separates Screen appearance from event handling and includes split project sources in desktop builds. Chart expands to 30 series types; drawing gains affine transforms, geometry and path helpers, hit testing, text/image fitting and palettes. Menu hover and active items use contrasting accent colors across dark, light and high-contrast themes.
- HTTP/2 TCP and TLS clients require complete responses and report truncation, resets, GOAWAY, malformed frames and resource limits as errors while preserving the received prefix. Frame handling, SETTINGS/PING acknowledgments and HPACK static status indexes are corrected; full HPACK and flow control remain outside the supported subset. HTTP adds ServeMux and reverse-proxy/dump helpers; WebSocket and HTTP upgrade support are expanded, with fallible errors propagated.
- Standard library additions include HKDF, X25519 ECDH, PBKDF2, ChaCha20-Poly1305, CFB/OFB modes, `sync.Map`, `sync.Pool`, parallel-reader RWMutex, timezone/DST fallback, JSON `parse_max`, regexp character classes and subprocess stderr pipes. Basic TOML parsing and Zstandard raw/RLE block support are added, alongside tar and signal handling improvements.
- XACP `ui.record` samples registered Screens into bounded XAR1 segments with byte, record, duration and frame limits. Frame mode captures screenshots; event mode reports current-state observations rather than input history. Control transport applies a monotonic per-frame write deadline through `XU_XACP_WRITE_TIMEOUT_MS`, closing stalled sessions on expiry.

## Xu 0.10.13-dev.4 (development)

HTTP/2 TCP and TLS clients only report success after the current stream ends with complete frames and header blocks. Truncation, resets, GOAWAY, malformed frames and resource limits now return errors and retire the connection while preserving the received response prefix. Reads and writes check progress; SETTINGS and PING are acknowledged, header continuations and padding are handled, and HPACK static status indexes are corrected. Unsupported HPACK encodings and oversized single-frame requests fail explicitly. Full HPACK and flow control remain outside this subset.

XACP control sessions now bound each outgoing frame with a monotonic write deadline (`XU_XACP_WRITE_TIMEOUT_MS`, default 10000 ms, range 1..600000). POSIX stdio and TCP wait for write readiness and write bounded chunks; expiry closes the session as a transport failure.

`@ui/widgets` improves `Menu` item hover and active styling with `styles.menu_style()`, providing high-contrast `palette.accent` background and `palette.on_accent` text, indicators, and shortcuts across dark, light, and high-contrast themes. This is a development build.

## Xu 0.10.13-dev.3 (development)

`@ui/widgets` expands `Chart` from 5 to 30 series types (`CHART_STEP_LINE`, `CHART_STACKED_AREA`, `CHART_STACKED_BAR`, `CHART_HORIZONTAL_BAR`, `CHART_PIE`, `CHART_ROSE`, `CHART_RADAR`, `CHART_GAUGE`, `CHART_BUBBLE`, `CHART_HISTOGRAM`, `CHART_BOXPLOT`, `CHART_HEATMAP`, `CHART_CANDLESTICK`, `CHART_WATERFALL`, `CHART_FUNNEL`, `CHART_SMOOTH_LINE`, `CHART_SMOOTH_AREA`, `CHART_POLAR_BAR`, `CHART_TREEMAP`, `CHART_SANKEY`, `CHART_VIOLIN`, `CHART_BULLET`, `CHART_LOLLIPOP`, `CHART_DUMBBELL`, and `CHART_PARETO`) with `chart_bubble_point` and `chart_range_point` constructors, hit testing, and animated transitions. `@ui/draw` adds 2D affine transforms (`Matrix2D`, `rotate_around`, `scale_around`, `Path.transform`, `Path.append`, `Path.bounds`), geometric hit-testing and flattening (`point_in_rect`, `point_in_circle`, `point_in_ellipse`, `point_in_round_rect`, `point_in_triangle`, `point_in_polygon`, `point_in_sector`, `distance_to_segment`, `point_near_polyline`, `Path.flatten`, `Path.contains`, `Path.hit_stroke`), high-level `Path` and `Frame` geometry/curve/pattern builders (`rect`, `round_rect`, `round_rect_corners`, `capsule`, `circle`, `ellipse`, `diamond`, `arc`, `ellipse_arc`, `sector`, `ring_sector`, `ring`, `polyline`, `polygon`, `rounded_polyline`, `rounded_polygon`, `regular_polygon`, `star`, `smooth_spline`, `smooth_curve`, `wave`, `cross`, `checkmark`, `chevron`, `callout`, `ribbon`, `heart`, `shield`, `gear`, `spiral`, `hatch_rect`, `cross_hatch_rect`, `dot_grid`, `quad_curve`, `cubic_curve`, `dashed_line`, `dashed_rect`, `arrow`, `double_arrow`, `grid`, `box_shadow`, and gradient shape fills), text/image helpers (`measure_text`, `text_aligned`, `text_pill`, `image_fit`), and color/palette/stroke utilities (`hex`, `hsl`, `hsla`, `lerp_color`, `with_opacity`, `opacity`, `lighten`, `darken`, `invert`, `grayscale`, `luminance`, `contrast_ratio`, `contrasting_ink`, `mix_palette`, `palette_colors`, `sample_palette`, `multi_stop_linear`, `multi_stop_radial`, `round_stroke`, `dashed_stroke`, `two_stop_linear`, `two_stop_radial`).

Interface method calls now restore the coroutine stack-check marker before entering user code. The ARM64 register cache reserves that marker home for pinned locals and call results, preventing optimized SQL pool operations from crashing or replacing live scalar values. This is a development build; no stable release is published.

## Xu 0.10.12

Stable release of the 0.10.12 line. Phase C markers are now the documented spelling: `$name :=` declares a mutable binding, `$&value` takes a writable borrow and `$&T` names its type. Product sources, examples (including `examples/xacp`) and compiler diagnostics use these markers; diagnostics for immutable assignment and mutable borrows now suggest `$x := value` and `$&owner`. Upgrade the compiler, standard library and product tools together. Published binaries and checksums are listed with the release assets.

Also includes the fixes from 0.10.12-rc.2 and rc.3:


Windows socket readiness fully initializes the `WSAPOLLFD` event fields and rejects zero-extended `SOCKET_ERROR` results. Previously stale stack flags could make a nonblocking readiness check report a large positive count, causing the HTTP intake loop to block in `accept` before processing connected clients. No public API or ABI changes.

Winsock adapters sign-extend 32-bit status and byte-count results, including TCP/UDP send and receive errors, while preserving pointer-width SOCKET handles. Invalid I/O can no longer become a positive byte count or an oversized received string.

## Xu 0.10.12-rc.1 (prerelease)

This release candidate promotes the validated development branch for wider testing. It adds the Phase C markers: `$name :=` for mutable bindings and `$&` for writable borrow expressions and reference types. The legacy `mut name :=`, `mut &value` and `&mut T` spellings remain compatible. A name of type `$&T` is accepted where a shared `&T` is expected. XACP smoke tests pin the companion examples to the current XACP API and tolerate stdin closing at the hello deadline on slow runners.

This is a prerelease; APIs and syntax may still change before 0.10.12. Upgrade the compiler, standard library and product tools together. Published binaries and checksums are listed with the release assets.

## Xu 0.10.11

This release integrates the validated development branch with the 0.10.10 native widget baseline. It includes the Phase B shared-reborrow checks, framed XACP transport and Screen marshalling, Windows UI boundary fixes, WASM smoke coverage, and terminal progress for SDK installation and updates. The native password input and monotonic pointer-clock fixes from main are retained.

**Source migration:** a writable local reference can be passed where the same direct pointee is expected through a shared reference. Aliasing a shared reborrow and a writable parent in one call is rejected in either argument order; split the operations or end the shared loan before mutating. This does not introduce recursive container conversions or automatic reborrows of arbitrary values. Upgrade the compiler, standard library and product tools together.

XACP clients must use the framed control transport and the matching companion examples. SDK bundle inputs are pinned to complete companion commits. The stricter compiler, native UI, WASM and installed-SDK checks are run on the combined release source; platform-specific binary availability and checksums are listed with the release assets. Cross-built targets are not claimed as native GUI acceptance.

## Xu 0.10.10

This version brings the public native widget APIs needed by the 46-entry component workshop, including Chart, RangeSlider, SplitView and structured menus. The bundled workshop keeps WebView support, and its action toolbar wraps and scrolls with large text instead of clipping labels at 200%. Native WebView content retains its own CSS and system child surface.

Native map adapters now restore the current coroutine context before calling ordinary Xu hashing and growth-policy functions. Without that context, function entry stack guards could interpret map storage as a coroutine and crash a desktop worker during startup. Installed-SDK validation exercises integer and string maps inside a coroutine at `-O0`, `-O2` and `-O3`.

Aggregate borrows from dynamic arrays and maps are converted to the ordinary reference-call layout; mutable calls write changes back before handling success or errors. Packed array copies preserve their final bytes. Returning a reference through an adapted aggregate call is rejected instead of exposing a temporary view; copy the element to a local before such a call. `Screen.button_with_icon()` adds visible text and supports leading, trailing, above and below icon placement, separately from icon-only buttons. `Screen.measure_button()` returns the intrinsic size for the current text, icon placement, style and scale, allowing content-sized buttons and wrapping layouts.

Tooltips distinguish delayed pointer hover from immediate keyboard/programmatic focus, dismiss during pointer interaction, and position against the visible anchor inside scroll clips. Top/center is the default; `Tooltip.set_placement()` and `Screen.set_tooltip_placement()` configure all four sides with edge flipping. Installed-SDK validation exercises delay, dismissal, refocus and placement without claiming native GUI coverage.

PasswordInput adds grapheme masking, reveal/hide, native editing and paste while blocking copy/cut and native surrounding-text disclosure. `Screen.password_input()`, `set_password_visible()` and `text_value()` keep display policy separate from the application value. Masked native layouts preserve the source UTF-8 positions for selection, caret and input bindings.

Native pointer timestamps now share the Xu monotonic clock. macOS previously used system uptime, which differed by about 4.29 seconds on the acceptance machine and delayed a 500ms tooltip to nearly five seconds. The SDK smoke invokes the actual native mouse callback and checks its timestamp against the runtime clock. Passive hover also works before the window is activated.

Compiler updates include borrow-flow join fixes, Thumb/freestanding concurrency checks, stack guards and a LoongArch far-branch correction. **Source migration:** moving an owned non-string field out of a borrowed struct is rejected. Borrow the field when its lifetime permits, or use the public widget `clone()` API for temporary measurement and painting snapshots. The bundled style gallery uses explicit clones; upgrade compiler, standard library and tools together. XACP control examples now live in the companion examples repository.

Desktop packing and Doctor locate host sources beside their own installed executables, including PATH/symlink launches, before considering environment or checkout fallbacks. This makes `xu build --desktop` work outside a source checkout without letting a stale `XU_ROOT` select another SDK. Linux and Windows host compilation also preserves SDK include paths containing spaces. Every desktop target selects the UI coroutine-stack profile while emitting its object.

Native Windows desktop packing explicitly launches the Git Bash/MSYS2 `sh` required by its recipes, resolves sibling `.exe` tools, and uses the native temporary directory with normalized paths. Doctor now checks that shell dependency. Installed-SDK validation also enters the desktop packer from an unrelated directory and verifies its sibling Doctor selects the installed SDK.

SDK workflows pin the corrected example sources and check the installed workshop alongside existing UI and service samples. Native installed-SDK checks cover macOS, Linux and Windows on ARM64/x64; these checks do not imply desktop GUI acceptance on every platform. Workshop GUI acceptance is on macOS ARM64. Canvas accessibility bridging, editor undo history and touch long-press remain documented limitations. LoongArch64 and RISC-V SDKs are cross-built.

Published binary availability, source revisions and SHA-256 checksums are recorded in [GitHub Releases](https://github.com/xulang-org/xu/releases).

## Xu 0.10.7 release

This patch repairs reinstalling over an existing SDK, including read-only standard-library files. Setup and `xu update` prepare a complete SDK beside the target, verify every recorded file and all ten tools, retain the old directory as a backup, then replace the target. Failed replacement or verification restores the original SDK. User data outside SDK-managed components is preserved; stale managed files are removed.

The online Bash and PowerShell installers delegate to this same native transaction. They select the existing SDK on PATH unless an explicit prefix is supplied, and support installation without modifying shell profiles. Reinstalling the same version repairs its full contents. The compiler also retains a separate legacy banner so older 0.10.2 updaters can recognize the release.

Release SDKs are built and verified in a read-only CI job. A separate publication job uploads those exact verified files using the short-lived GitHub Actions token; it does not run the packaged tools or dependencies. All published tags and assets remain immutable.

[Download Xu v0.10.7](https://github.com/xulang-org/xu/releases/tag/v0.10.7). For old or partially installed SDKs, rerun the installation command on the [download page](https://xulang.org/download/).

## Xu 0.10.6 release

This patch release completes the imported-constant migration in the bundled examples. UI, WebSocket and DNS examples now use the uppercase constants exported by the compiler and bundled packages. The release, SDK and core CI workflows pin the corrected examples at `854c7c3`. Installed-SDK validation checks real UI and service examples, so a working compiler alone cannot hide this packaging regression.

Offline extraction also reuses one DEFLATE history buffer and reads TAR headers without cloning the whole archive per entry. This removes repeated archive-sized copies that caused the Intel macOS standalone installer to exceed its installation timeout. Timeout diagnostics preserve the captured installer output.

The full release also builds and includes the pinned VS Code extension VSIX (extension version 0.3.0). An explicitly selected extension checkout without its built VSIX now fails packaging instead of silently shipping only metadata.

All 54 website-curated examples pass compilation with the corrected sources; SQLite examples require the native bridge described in their README. Compiler, tools and SDK manifests use 0.10.6. Install the full SDK to keep its components together.

[Download Xu v0.10.6](https://github.com/xulang-org/xu/releases/tag/v0.10.6). The original v0.10.5 tag and archives remain intact.

## Xu 0.10.5 release

Adds source debugging through `xu debug`, compiler/stdlib improvements, native Setup installation and standard-library update progress, uppercase constant naming, ARM32 integer/ABI support, LSP diagnostic URI preservation and a simplified version banner. The original bundles contain incomplete imported-constant migrations in some examples; use 0.10.6 for the corrected full SDK.

## Xu 0.10.2 release

This official release resolves ambient toolchain resolution issues, brings native non-blocking socket readiness across all supported operating systems, adds bounded LZ77 RFC1951 DEFLATE compression, and integrates ergonomic UI abstractions:

- **CLI / Toolchain Self-Perception**: `xu env` now resolves `XU_ROOT` and `XU_STDLIB_ROOT` relative to the running compiler executable (`argv[0]`) rather than letting ambient shell variables (`~/.xu`) hijack build lookups. Companion standard library directory detection validates readability and preserves strong consistency between toolchain root and standard library paths.
- **Native Socket Readiness (epoll / kqueue / IOCP)**: Added native non-blocking socket wait primitives (`sys_socket_wait` / `os.socket_wait`). Linux uses `epoll`, macOS/BSD uses `kqueue`, and Windows delegates to `IOCP` with overlapped I/O completion requests.
- **RFC1951 DEFLATE Compression**: Full fixed-Huffman LZ77 compression with bounded 32 KiB history ring buffers, fast 3-byte hashing, and stored-block fallback for incompressible data.
- **UI Screen Ergonomics**: Introduced high-level `Screen` abstraction and hardened styled widgets layout and slot layout.
- **ARM32 / Thumb-2 Codegen**: Merged Thumb-2 virtual register allocation, T16 narrow encoding, and branch relaxation.

Download from [Xu v0.10.2](https://github.com/xulang-org/xu/releases/tag/v0.10.2).

## Xu 0.10.1 release

This official release includes all development changes through `930f189`: styled UI controls and the unified style switcher, desktop request handling, Thumb-2 code generation, cryptography fixes, and HTTP, regexp, JSON and compression corrections.

**Migration:** regexp match/find/split/replace APIs now require error handling when their work budget is exhausted. HTTP handlers can run concurrently; synchronize shared mutable state. Draw camera panning requires `draw.set_pan_enabled(1)`. See the development entries below for API details and limits.

The earlier `0.11.0-dev.3` preview remains a separate historical release. This source and its SDK use the explicitly selected official version **0.10.1**. Download from [Xu v0.10.1](https://github.com/xulang-org/xu/releases/tag/v0.10.1).

## Xu 0.11.0-dev.2

This development update integrates the remote `arm32` compiler changes: Thumb-2 register allocation, compact 16-bit instruction encoding and branch relaxation. It retains the standard library changes and migration requirements below.

## Xu 0.11.0-dev.1 development update

This development branch integrates the latest `main` and `arm32` work, then fixes standard library correctness and concurrency issues:

- HTTP servers dispatch complete requests concurrently. Idle and partial requests are polled with bounded connection, buffer and timeout limits. Handlers may now overlap; synchronize shared mutable state. `server_options()` supplies defaults for `serve_with_options`.
- Regexp matching uses explicit heap stacks and a work budget. **Migration:** matching, finding, splitting and replacement calls now require error handling, for example `matched := re.match_string(&text) or (err) { << 1 }`. Budget exhaustion reports an error; valid nonmatches retain their usual empty/false results. Expressions are limited to 65,536 bytes and 64 nested groups.
- DEFLATE writers now use bounded LZ77 matches with fixed Huffman codes and a stored-block fallback for incompressible data.
- JSON `as_int` and `as_f64` propagate conversion errors. Legacy `number_int` and `number_f64` retain their zero fallback; use the checked accessors when conversion must succeed.

This is a development source version; published installers remain on the releases page.

## Xu 0.10.1-dev.3

UI controls add a compatible `Styles` API while retaining the existing `Theme` and painting APIs.

- Dark, light and high-contrast palettes; global font family, weight, line height, text scale and control density; per-control font and palette overrides.
- Button radius, borders, padding, alignment, layered shadows and image icon placement, size and opacity; checkbox mark size, gap and stroke; rounded progress with disabled and error states.
- Input/TextArea selection foreground/background, placeholder, caret, preedit underline, hover, error and read-only states. Read-only controls retain selection/copy and release the native edit session.
- Styled scrollbars share painting and hit-test geometry, with thumb dragging, page clicks, keyboard and wheel support.
- `View.set_styles`, `set_style_scope` and `clear_style_scope` invalidate affected descendant repaint boundaries automatically. Palette changes reuse shaped text; font and geometry changes also remeasure controls. Local scopes are complete theme snapshots preserving explicit overrides.

Use `StyledLabel`, `set_style_measure`, `layout_styled` / `present_styled` for retained scenes. Call `mark_measure` after changing label text and `place_editor` after layout to update native IME geometry. `StyledPainter.overlay_styled` paints scrollbars after children. Shadows use a bounded approximation of up to eight layers. Applications switch themes explicitly; system menus/dialogs and WebView content use platform appearance and CSS respectively.


`ControlStyle.states` supports ordered `StatePaint` overrides for combined hover/press/focus/selected/disabled/error/read-only states, including foreground, border, selection, focus and icon opacity. Each rule declares a `when` mask, optional `unless` exclusions and the paint fields to override.

UI object builds reserve a separate coroutine stack budget for native font-library calls. Styled painting borrows themes instead of copying them at every tree level; the gallery drains input bursts before submitting a frame. Ordinary CLI task stacks keep their existing size.

## Xu 0.10.1-dev.2

Draw canvases keep their position by default on macOS, Windows and Linux. Drag and wheel events still reach the application; built-in camera panning requires explicit opt-in with `draw.set_pan_enabled(1)` after the canvas is ready.

This development version also adds:

- Persistent `widgets.input` / `widgets.text_area` controls with native text sessions, shaped selection/caret geometry, keyboard focus, multiline scrolling and asynchronous clipboard edits. Place editors after retained layout with `widgets.place_editor` before presenting.
- Per-window `MenuEntry` trees with submenus, separators, checked/disabled items and shortcuts, plus asynchronous `screens_async` snapshots. Screen results explicitly report coordinate units and whether primary/work-area information is known.
- Bounded WebView requests with unique IDs, cancellation, deadlines, window-generation ownership and UI-thread completion. `__XU__.invoke` supports `timeoutMs`, `AbortSignal` and `.cancel()`; scoped Xu callbacks use `bind_ipc_requests_www`. Eval/find/cookie requests finish through `ev_request`.

WebView limits are 64 outstanding dispatch leases, 1 MiB per invoke body and an 8 MiB shared body/result budget. Cancelling a running callback discards its response; its lease remains occupied until user code returns. Native query results are limited to 64 KiB. Windows editor hit testing requires real DirectWrite; older Wine builds return `E_NOTIMPL`.

## Xu 0.10.0 source update

This update adds the UI drawing and desktop foundations while retaining the compiler improvements from 0.9.4:

- Frame recording, reusable display lists, paths, image/text resources, layers, gradients and bounded caches.
- A retained layout tree with repaint boundaries, input routing, focus, scrolling and basic controls.
- Dynamic desktop windows and asynchronous clipboard, file-open, save-path and folder requests with cancellation and timeouts.
- Compiler-owned version identity for `xu env`, project initialization and update checks; downloaded compilers must match the requested version before installation.

These are source-development changes. Published installers remain available from the release link below.

## Xu 0.9.4

The source tree also retains the compiler consistency and optimizer work described below:

- **Borrow Checking Soundness**: The borrow checker now walks every expression kind (with a conservative fallback for unknown kinds), so aliasing such as `f($&v, &v)` is reported even when nested inside casts or arithmetic; borrows taken inside a loop now stay live across the back edge. Programs that previously compiled only because of these gaps now receive a diagnostic.
- **Generics and Type Table Limits**: Generic declarations are no longer limited to four type parameters, type-id range overflow is asserted instead of silently wrapping, and backends that do not support a requested target fail explicitly.
- **MIR Verification**: `XU_VERIFY=1` runs the full MIR verifier after every optimization pass; mismatches between the verifier, lowering and the backend were fixed. `XU_DUMP_MIR=<fn>` dumps a function's MIR.
- **SSA Loop Optimization**: Scalar SSA promotion no longer depends on a per-shape whitelist, and the ARM64 loop kernels (scan, saxpy, CRC, binary search, fill, stride, predicated scan) have SSA-based matchers. Loops bounded by an `[]int` length are rotated so they qualify. Measured speedups versus 0.9.3 include `bloom_filter` ~12%, `chase_index` 9-11%, `f64_sum` ~8% and `algorithm_search` ~9% at `-O3`, with no regressions and slightly faster self-compilation.
- **Pattern Diagnostics**: `--timings` reports `pattern-hits:` and per-function register-allocation mode; `XU_PATTERNS_OFF` disables named backend patterns for differential testing (`scripts/pattern_diff.sh`).

Published SDKs and installers are listed on the [releases page](https://github.com/xulang-org/xu/releases). The [benchmark dashboard](https://xulang.org/benchmarks) retains each measurement's actual compiler version and provenance.

The product self-host chain uses a verified hosted seed, hashes the source manifest,
and requires a fixed point between adjacent generations. The repository does not
claim a seed-free bootstrap from only the checked-in sources.

Coroutine calls are ownership boundaries: `xu` transfers owned values or uses
channels, while borrowed `&T` and `$&T` values do not cross into another
coroutine. The `<-` token is context-sensitive by design: a statement form is
`break`, while an expression such as `<-ch` receives from a channel.
