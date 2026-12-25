# Xu 版本说明

<p align="center">
  <a href="RELEASES.md">English</a> | <b>简体中文</b> &nbsp;•&nbsp; <a href="README.zh-CN.md">← 返回 README</a>
</p>

---

## Xu 0.20.28

- **编译速度与编译器内存（第一至三轮）**：
  - 新增 MIR 死槽压缩（`src/xu/mir/mir.xu` 中的 `mfn_compact_dead` / `mfn_compact_instrs_live`）与哈希池释放（`src/xu/opt/pipeline.xu` 复用 `mir.mfn_release_pools`），并在 `mfn_copy`（`src/xu/mir/helpers.xu`）补齐越界防护。
  - 新增基于 `mfn_take` 零拷贝往返的并行 `divc` IPO（`src/xu/opt/opt_divc_slice.xu` 的 `dc_run_ipo_stage_par`、`opt_divc_p3.xu`）及确定性 LPT 并行中端清理（`src/xu/opt/pm_par_mid.xu`、`pm_par_post.xu`）。
  - 以紧凑工作表、O(1) 支配累加界、按局部 IV CSR 与 `is_nn` 快路径替代二次扫描（`src/xu/opt/opt_local_narrow.xu`、`opt_local_p4.xu`、`opt_local_slice_fold.xu`、`opt_licm_extra.xu`），并消除内联局部变量拼接字符串开销（`src/xu/opt/opt_inl.xu`）。
  - 无缓存交错 A/B 实测（对比 `7ebf0f4e`）：`src/cmd/compile/main.xu -j 8` 墙钟 **`-17.15%`**（`32.679s → 27.075s`，`mid` `-23.36%`）、Max RSS **`-13.77%`**（`1366.8 → 1178.5 MiB`）、峰值内存占用 **`-15.52%`**（`1387.9 → 1172.5 MiB`，`-j 1` 峰值占用 `-17.07%`），`src/cmd/lsp` 编译 **`-6.99%`**（`1.539s → 1.431s`）。
- **代码生成、运行效率与文件体积**：
  - 新增硬件浮点舍入、x86_64 死溢出消除与加载下沉、智能 16 字节函数对齐（`x64_fn_align`）及 `x64_fbin_direct_ex` 的 RIP 相对 f64 常量折叠（`src/xu/codegen/x64_base_opt.xu`、`x64_base_helpers.xu`、`x64_base_isel.xu`、`src/xu/driver/driver.xu`、`par_codegen.xu`），`llama_quant_infer` x64 的 `vmovsd(%rip)` 加载从 `93` 降至 `42`（折叠 `51` 条算术/比较指令）。
  - 扩展冷 panic 块与双字常量返回块去重（`src/xu/opt/opt_size.xu`），10 项 `macos-x64` 基准 `__text` 全面缩减（`-0.10%` ~ `-0.74%`），`xu-lsp` `__text` 缩减（`arm64` `-16 B`、`x64` `-288 B`）。
  - 修复 ARM64/x86-64 不可达 `MI_ADDR` 导致的无栈帧尾调用不一致问题（新增 `mir.mfn_reach_has_addr`，修改 `src/xu/mir/helpers.xu`、`src/xu/codegen/arm64_base_helpers.xu`、`arm64_base_stubs.xu`、`x64_base_isel.xu`），避免 `linux-arm64` `host_fork` 等含死取地址分支的函数生成未保存 `x30` 的 `bl; ret` 死循环。
- **调试信息、运行时安全与规范**：
  - 新增原生 PE32+ DWARF v4（`-g`）输出（`src/xu/obj/dwarf.xu`、`src/xu/obj/pe.xu`）、Windows Slab 守卫、栈回溯加固（`make debug-backtrace`）、微栈隔离、`crypto/gmtls` 擦除审计、`SPEC.md`/`SECURITY.md`/`STABILITY.md` 同步及编译器差分模糊测试门禁（`make diff-fuzz`）。
- **CLI、工具链与编译器架构**：
  - 统一 30 个子命令的 help/version JSON 对齐、`xu-doc`/`xu-map` 跳过 vendor 目录、新增 `make subcommands-test` 端到端门禁，并拆分 15 个编译器单体文件（`> 2,000` 行文件数：`src/xu/` `18 → 3`、`src/` `21 → 6`）。

---

## Xu 0.20.25

- **编译速度**：
  - 修复 `XU_TIMINGS` 解析路径（`src/xu/driver/`），在编译期间跳过非目标平台的 `runtime/core` 文件，在未使用时门控 `iface_cache`，并批量处理互不相交的 `full_unroll` 改写。
  - 消除多处二次方扫描：预索引 2-store SLP 查找（`src/xu/opt/opt_slp_la.xu`）、快速退出与记忆化循环 BCE（`src/xu/opt/opt_loop_bce.xu`），以及 CSR / 活跃局部变量 / 站点索引 GVN（`src/xu/opt/opt_gvn.xu`、`opt_gvn_p7.xu`、`opt_gvn_mem.xu`、`opt_gvn_ranges.xu`）。
  - 冷/热编译耗时实测改善：`loop_sum` `-24.2%` / `-6.0%`、`blake3_merkle` `-15.7%` / `-14.8%`、`llama_quant_infer` `-11.2%` / `-10.8%`（`slp` `27ms → 4ms`）、`startup` `-9.8%` / `-5.2%`。
- **文件体积**：
  - 将 Winsock 初始化与 `write_fd` 解耦，使非网络 Windows 二进制不再链接 Winsock（`src/runtime/core/`），并扩展 x86_64 死溢出消除与直接 `rax` 右操作数降级（`src/xu/codegen/x64_base*.xu`）。
  - Windows 目标体积实测缩减：`windows-x64` `startup -35.1%`、`loop_sum -31.6%`；`windows-arm64` `startup -34.4%`、`loop_sum -30.3%`、`osprey_binarytrees -2.9%`、`blake3_merkle -1.8%`。编译器二进制 `bin/xu`（`macos-arm64`）为 `9,177,104 B`。
- **运行效率**：
  - 在寄存器分配中新增循环加权保守拷贝合并与多跳提示链（`src/xu/codegen/regalloc_loop.xu`），`read_file` 改为基于 `fstat` 精确预分配（`src/runtime/core/`），并在 x86_64 寄存器与栈溢出上融合 `BIN_AND(x, imm32) -> MI_SELECT`（`x64_test_rsp_imm32` / `x64_emit_test_mode5`，`src/xu/codegen/x64_base*.xu`）。
  - 运行耗时实测改善：`file_roundtrip` ARM64 `-7.0%`、`aes256_encrypt` 与 `aes128_encrypt` x64 各 `-3.9%`、`blake3_merkle` x64 `-1.4%`。
- **内存占用与运行时**：
  - 为小堆分配（`<= 64 B`）引入 4 KiB 零字节头 Slab 分配器（`src/runtime/core/core.xu`），并收紧 Windows 栈提交尺寸。
  - 峰值 RSS 实测下降：`expr_tree` `-13.4%`（`3.38 → 2.92 MiB`）、`osprey_binarytrees` `-7.7%`（`2.62 → 2.42 MiB`）。
- **标准库（`database/sqlite`）**：
  - 新增默认安全加固（`PRAGMA trusted_schema=OFF`、`sqlite3_enable_load_extension(db, 0)`）及流式安全的 LRU 预处理语句缓存（`src/database/sqlite/`）。
- **验证**：
  - `make xu`（`Gen2 == Gen3`，11 工具与 8 跨平台产物，`166s`）、`v0.20.24 → v0.20.25` 托管种子自举（`SEED_FIXED_POINT_IDENTICAL`）、`check_release_identity.py --require-cli`（`PASS`）、`boundary --strict-freeze`（`PASS`，408 闭包文件）、`compiler-layers`（`Size >2000 lines`: `src/xu=18/18, src/=21/21`）、`check_ncall_registry`、`check_crypto_constant_time`、`check_const_casing` / `check_const_placement`（`1254/1254`）、`check-anti-overfit`（`builtin 11/11`，0 悬崖）以及基于干净 `xuos HEAD` 的 `audit-anti-overfit`（`354/354 OK`、`100 passes`、`overfit_skew=0`、`bench 18/18`，0 悬崖 / 0 语义差异）全部通过。

---

## Xu 0.20.24

- **防窄化治理与门禁体系**：
  - 在 `.github/XU_OPTIMIZATION_RULES.md` 固化四层防窄化/防过拟合规则（`XU-OPT-31`～`XU-OPT-34`），并在 `.github/RELEASE_PROCESS.md` 纳入发布前强制门禁。
  - 新增静态契约校验（`scripts/check_anti_overfit_contracts.py`：覆盖 `C1` Pass 注册表、`C2` `XU_PASS_STATS=1` 100% 埋点、`C3` 基线格式与无陈旧项、`C4` `src/xu/opt/` 与 `src/xu/codegen/` 零硬编码横测名）、单调收紧棘轮基线（`scripts/anti_overfit_baseline.json`）及正负向单测（`scripts/test_anti_overfit_gates.py`，`11/11`）。
  - 升级 `scripts/audit_pass_stats.py`（支持 `xu_fast`、`--gate`、`--strict-ratchet`）与 `scripts/audit_perturb_cliffs.py`（`builtin` 与 `bench` 语料上的 4 类等价扰动：`runtime_bound`、`struct_wrap`、`branch_swap`、`helper_fn`，含 9 轮交错复测与 `EQUIV_FAIL` 校验），接入 `Makefile`、`mk/gates.mk` 及 `.github/workflows/ci.yml`（`contracts` 与 `product-gate`）。
- **统一优化器收敛**：
  - 将统一 `SCEV+VRA`（`src/xu/opt/opt_scev_vra.xu`，`< 2,000` 行）接入 `opt_divc_fn_full_ub`（`src/xu/opt/opt_divc_slice.xu`），并在 `scev_vra_query_at` 中补齐数组越界防护。
  - 将局部非负推断（`sv_propagate_nonneg_locals`）+ `select`/`and` 有符号转无符号比较融合、以及偶数步长 IV 位掩码余数折叠吸收进 `src/xu/opt/opt_scev_vra.xu`，并在 `src/xu/opt/pm_par_post.xu`（`pm_post_dfe_part1b_fn`）中新增并行展开后 `opt_scev_vra_simplify_ex` 调用。
  - 将单块 `OR` 范围守卫折叠（泛化支持 `gt(H, C - x)` 与 `lt(C - x, H)`）吸收进 `fuse_range_checks`（`src/xu/opt/opt_cfg.xu`），将 `"bounds"` 三元组紧凑排列至块尾，并在 `src/xu/opt/opt_gvn_mem.xu` 跳过 `"bounds"` 标记 `BIN_LT`/`BIN_GE` 的 GVN CSE，确保 ARM64/x64 2 指令无符号边界检查融合生效。
- **死代码/低 ROI/横测特化修剪与体积缩减**：
  - Phase 11–14 累计移除 13 个失效、低 ROI 或未受测试保护的 `bench_only_suspect` Pass（`PS_COUNT: 113 → 100`，`src/xu/opt/` 降至 `148,219` 行，`bench_only_allowlist: 4 → 2`，`xu_zero_hit_allowlist` 与 `xu_fast_zero_hit_allowlist` 收紧至 `16`，`overfit_skew_allowlist: []`，`known_cliffs: []`），整文件删除 `src/xu/opt/opt_slice_elem_bce.xu` 与 `src/xu/opt/opt_slice_cogrown_bce.xu` 并清扫 24 个孤立死私有辅助函数。
  - 编译器二进制 `bin/xu`（`macos-arm64`）缩减至 `9,160,688 B`（较正式发布的 `v0.20.20` 二进制 `9,457,744 B` 缩小 `-297,056 B` / `-3.14%`，全部 8 平台体积全面缩小），`src/cmd/compile` 无缓存编译耗时降至 `~36.7s`。
- **验证**：
  - `audit_pass_stats.py --strict-ratchet --gate`（`354/354 OK`、`100 passes`、`overfit_skew=0`）、`audit_perturb_cliffs.py`（`builtin` `11/11` 与 `bench` `18/18`，0 悬崖 / 0 语义差异）、`test_opt_guards.py`（`23/23`）、`test_v018_features.py`（`171/171`）、`test_memory_safety.py`（`140/140`）、`programs-gen3`（`90/90`）、`safety-cross`（`42/42`）、`compiler-layers`（`Size >2000 lines`: `src/xu=18/18, src/=21/21`）及 `v0.20.20 → v0.20.24` 托管种子自举（`Gen2 == Gen3`）全部通过。

---

## Xu 0.20.20

- **编译速度**：
  - 将二次方扫描替换为迭代式 O(B+E) Tarjan SCC 环检测（`src/xu/opt/analysis.xu` 的 `opt_cyclic_blocks`）、O(B+I) 的 `imm_ref_const_prop_ex` 与前向必常长度传播 `const_slice_ref_len_prop_ex`（`src/xu/opt/opt_local_p4.xu`、`opt_local_slice_fold.xu`），引入懒加载 `DomTree`、覆盖 `narrow_slice` / `jump_thread` / `seb_late` 的 2-pass CSR 与 `NarrowLocStores` 线性化（`src/xu/opt/opt_local_narrow.xu`、`opt_local.xu`、`opt_jump_thread.xu`、`opt_nssf_ctx.xu`、`opt_slice_elem_bce.xu`、`opt_struct_slice_narrow.xu`），以及 `mid.ifconv` / `mid.licm` / `loop_carry` / `mid.divc` / `post.slp` / `mid.full_unroll` / `nonneg_cmp` 零分配预扫描：13 项真实 Dogfood 大项目总墙钟缩短 **`-39.04%`**（`91.83 s → 55.98 s`，`nexus` 提速 `2.23×–2.64×`，`xuos/desktop_linux` `-27.2%`，`xu/compile` 冷自举 `-11.2%`），354 目标全量 Dogfood 优化总耗时较 Phase 1 基线下降 **`-15.39%`**（`337,697 → 285,738 ms`）。
- **文件体积**：
  - 审计并裁减 29 个真实代码零命中死 Pass 或单横测特化 Pass（整文件移除 8 个失效模块，`src/xu/opt/` 净删约 18.5k 行，`175,573 → 157,040`），并在 x86_64 后端新增 8 字节对齐原始常量池（`align == -8`）与非零浮点常量的 RIP 相对 `vmovsd`/`movsd`（`src/xu/mc/code_buffer.xu`、`src/xu/codegen/x64_base*.xu`）：四平台编译器二进制缩减 **`-6.15% ~ -6.74%`**（`macos-arm64` `10.12 → 9.44 MB`、`macos-x64` `13.34 → 12.49 MB`、`linux-arm64` `10.04 → 9.43 MB`、`linux-x64` `13.26 → 12.42 MB`）。
- **运行效率与优化器架构**：
  - 新增默认零开销的 `XU_PASS_STATS=1` 抗窄化审计门禁（`src/xu/opt/pm_timings.xu`、`scripts/audit_pass_stats.py`）与等价扰动悬崖检测（`scripts/audit_perturb_cliffs.py`）；引入循环前导块规范化（`src/xu/opt/opt_loop_canon.xu`）与统一仿射 SCEV + 区间 VRA 基础设施（`src/xu/opt/opt_scev_vra.xu`），融合所有权掩码、`BIN_OR`/`BIN_XOR` 上界、一般化 `BIN_MOD` 符号上界、区间 panic 分支折叠、冗余位掩码消除及非负除模强度削减。
  - 通用化底部测试循环 BCE 以穿透同块 `MI_COPY` 与非取址局部 `STORE → LOAD`（`src/xu/opt/pm_par_post.xu`、`opt_loop_bce.xu`），将 `dc_compute_nn_ext` 底部测试循环归纳变量守卫扩展至跨块支配 `load`（`src/xu/opt/opt_divc_magic.xu`），并在 x86_64 热循环分支（`depth > 0 && !opt_size`）避免 `cmp/test mem, imm` 以保留宏融合与 `rax` 缓存。
- **内存占用与运行时**：
  - 在 `src/xu/opt/opt_drop_reuse.xu` 新增零函数名硬编码的通用覆写提前释放提升 `opt_hoist_overwrite_drops`（同时支持可失败与不可失败调用、SROA 标量对与 3-slot 描述符，基于 `eff == 0 && noesc` 与错误路径 BFS 污点分析严格校验安全性），消除覆写期间旧/新缓冲同时驻留的峰值内存翻倍（`file_roundtrip` 峰值 RSS `-14.22%`，`3,600 → 3,088 KB`）。
  - 修复 Windows 上 `TINY`（16 KiB）协程栈被误降级为 `MED` 的问题（`src/xu/opt/opt_coro_stack.xu`），恢复单线程中堆物理页归还阈值（`1 MiB` / 上限 `4.5 MiB`，`src/runtime/core/core.xu`），以连续槽位与移位索引重写 4 级 freelist（`src/runtime/core/sched.xu`），编译器自举峰值 RSS 下降 **`-6.1%`**。

---

## Xu 0.20.7

- **编译速度**：
  - 通过 O(1) 所有权转移原语 `core.slice_take#T`、`mir.mfn_take`、`mir.label_index_take` 与 `gvn_work_take` 消除全部 13 个并行优化器工作线程及并行后端代码生成中的每阶段深拷贝（`src/runtime/core/core_extra.xu`、`src/xu/mir/helpers.xu`、`src/xu/opt/opt_gvn.xu`、`src/xu/opt/pm_par_post.xu`、`src/xu/opt/pipeline.xu`、`src/xu/driver/par_codegen.xu`），跳过冗余的第二轮跳转线程化及展开后 LICM/提升轮次，为 `opt_tail_dup_branch` 新增 O(`nb`) 快速预过滤（`src/xu/opt/opt_cfg_layout.xu`）及零分配 DAG 回边早退（`pm_fn_has_backedge`），并将 `LAZY_XUB` 延迟加载扩展至 `crypto/md5` 与 `crypto/sha512`（`src/xu/driver/ast_cache.xu`）：冷自举编译耗时自 `0.20.6` 的 `26.48s` 降至 `20.1–23.0s`（最佳 `20.05s`，完整三代自举 + 11 工具 + 8 跨平台产物 `226s`），`cdcl_sat_solver` 冷编译 `416ms → 305–310ms`，`http_concurrent` 冷编译 arm64 `-12.8%` / x64 `-23.2%`。
- **文件体积**：
  - 新增 x86_64 死溢出消除（`x64_prepare_dead_spills`）、溢出临时量立即数/寄存器 `cmpq` 折叠以及 `TKIND_BRANCH` 内存/缓存 `rax` 比较（`src/xu/codegen/x64_base.xu`、`x64_base_bin.xu`、`x64_base_isel.xu`、`x64_base_opt.xu`），并将符号化计数 push 循环切片长度推导推广至带快速路径菱形与纯 LICM preheader，配合外部读取零膨胀过滤（`src/xu/opt/opt_loop_vrp.xu`、`opt_loop_full_helpers.xu`、`opt_licm_extra.xu`）：`cdcl_sat_solver` MIR 边界检查由 `142` 降至 `97`（`-31.7%`），`__text` 缩减 `-2,032 B`（arm64 `-9.78%`）/ `-2,352 B`（x64 `-9.11%`），`scimark_montecarlo` `__text` 缩减 `-704 B` arm64 / `-744 B` x64，`http_concurrent` x64 产物 `285,266 → 277,010 B`（`-8.2 KB`），`bin/xu` 缩减至 `10,063,568 B`（`__text` `10,012,728 B`）。
- **运行效率**：
  - 将 HTTP/1.1 响应头与响应体合并至单次预分配数据包（`response_packet_bytes`）并采用快速十进制格式化（`src/net/http/client_extra.xu`、`context.xu`、`server.xu`），将运行时定时器堆下滤（`p26_sift_down_ints_ptr`）切换为 Wegener 自底向上下滤（`src/runtime/core/host_net.xu`），支持 ARM64 `csel` 前提升 `tst`（`src/xu/codegen/arm64_base.xu`、`arm64_base_helpers.xu`、`arm64_base_stubs.xu`），新增被支配可变除数 `a % b → a - (a / b) * b` 重写（`opt_fold_dom_mod`，`src/xu/opt/opt_divc_p3.xu`）、循环递减与 `BIN_XOR`/`BIN_OR` 非负/上界 GVN 范围追踪（`src/xu/opt/opt_gvn.xu`、`opt_gvn_extra.xu`、`opt_gvn_ranges.xu`）以及架构感知的循环向量化与单调用者循环内联（`src/xu/opt/opt_loop_vec.xu`、`opt_inl_body.xu`）：`aes256_encrypt` x64 `34.81 → 24.99 ms`（`-28.2%`），`file_roundtrip` arm64 `33.17 → 10.33 ms`，`scimark_montecarlo` arm64 `-7.0%`，`rans_entropy_codec` arm64 `-2.9%` / x64 `-1.9%`，`cdcl_sat_solver` x64 多轮累计 `-3.9%` / `-1.7%` / `-0.7%`，`regexp_search_cap` arm64 `-2.1%` / x64 `-3.3%`。
- **内存占用**：
  - 为无信号的优化有界协程新增共享单保护页的 4 KiB 连续微栈 slab（`STACK_TIER_MICRO`、`sched_stack_map_micro`、`CS_MICRO_LIMIT = 1984`，`src/runtime/core/sched.xu`、`sched_stack.xu`、`src/xu/opt/opt_coro_stack.xu`），在 `host_read_file` 前提前释放待覆写的自有缓冲区以实现中型堆块原地复用（`opt_hoist_drop_before_read_file`，`src/xu/opt/opt_sroa.xu`、`opt_drop_reuse.xu`），调整多线程中型堆块缓存上限与物理页回收阈值（`src/runtime/core/core.xu`），并在代码生成前主动释放检查器与 Pass 管理器冗余内存（`Checker.release_after_check`、`opt.pass_manager_release`，`src/xu/checker/checker.xu`、`src/xu/opt/pipeline.xu`、`src/xu/driver/driver.xu`）：`thread_ring` macOS arm64 峰值 RSS `10.39 → 4.55 MiB`（`-56.2%`），`file_roundtrip` 峰值 RSS arm64 `3.52 → 3.00 MiB`（`-14.8%`）/ x64 `5.20 → 4.70 MiB`（`-9.6%`），冷自举峰值内存占用 `1640.6 → 1534.4 MiB`（`-106.2 MiB`，峰值 RSS `-85.7 MiB`）。
- **UI 与设计令牌**：
  - 同步更新 `src/ui/phone/{canvas,design}.xu` 与 `src/ui/widgets/{appearance,design_tokens,mod,style}.xu` 中的 Paper / Obsidian / Cinnabar 明暗调色板、语义徽章与焦点/危险态配色令牌。

---

## Xu 0.20.6

- **编译速度**：
  - 引入基于最长处理时间（LPT）确定性分桶的函数级并行 MIR 执行，覆盖 14 个中端/后端优化阶段及内联后多轮标量/GVN 清理，并支持按工作量自适应扩展至 8 个工作线程（`src/xu/opt/pm_par_post.xu`、`src/xu/opt/pipeline.xu`、`src/xu/driver/driver.xu`、`src/xu/driver/par_codegen.xu`）：冷自举 `Gen2`/`Gen3` 不动点构建 `50s → 25s`（`-50%`），`cmd/lsp` 冷 `-41.5%` / 热 `-44.4%`，`cmd/doc` 冷 `-40.4%` / 热 `-42.6%`。
  - 将经过验证的 `.xub` 标准库函数体延迟加载（`LAZY_XUB`）扩展至 56 个无异常抛出标准库包及纯净 `strings` 导入方（`src/xu/driver/ast_cache.xu`、`src/xu/driver/pkg_cache.xu`、`src/xu/checker/checker.xu`）：`regexp` 编译耗时冷 `-47.7%` / 热 `-55.7%`，编译器冷编译峰值 RSS 下降 `31%–51.6%`。
  - 新增共享单遍解析的 `@xu/frontend` 包（`SemanticBuffer`、`DeclEntry`、`CommentEntry`、`ParseDiag`，位于 `src/xu/frontend/buffer.xu`、`src/xu/frontend/render.xu`），统一复用至 `xu-fmt`、`xu-doc` 与 `xu-lsp`（`src/cmd/doc/main.xu` 精简 607 行）。
- **文件体积**：
  - 针对静态 `regexp` 模式引入 `compile_ascii`、`compile_ascii_byte` 与 `compile_utf8_dfa` 特化路径，裁剪不可达的 Unicode 属性、POSIX 字符类与扩展转义表（`src/regexp/`、`src/xu/checker/modules.xu`）：`regexp_log_ops` macOS `-66.0 KB`（`-30.7%`）/ Linux `-70.9 KB`（`-26.3%`），`regexp_search_cap` macOS `-49.5 KB`（`-23.1%`）/ Linux `-51.0 KB`（`-19.1%`）。
  - 将 `ce_slash_copy_short` 压缩为 8 字节 SWAR 循环加打包 64 位尾部（`src/runtime/core/float.xu`），并去重 `toolpath.real_path` 中的 `..` 路径裁剪逻辑（`src/internal/toolpath/mod.xu`）：`bin/xu-fmt` 缩减 `-16.5 KB`（`132,530 → 116,018` B，`-12.5%`）。
  - 将 Linux 静态 ELF 代码段偏移对齐从 `4096` 字节压缩至 `16` 字节（`src/xu/obj/elf.xu`），并对齐 `par_codegen.xu` 在 `-j 1` 与 `-j N` 下的 16 字节函数填充（`linux-x64` 最小静态二进制 `15,696 → 4,000` B，`-74.5%`）。
- **运行效率**：
  - 新增 ARM64 64 位 `adds`/`subs` + 有符号 `b.pl`/`b.mi`（`>= 0` / `< 0`）分支融合（`src/xu/codegen/arm64_base_helpers.xu`、`src/xu/codegen/arm64_base_stubs.xu`）、ARM64 多用途（`2..6` 次使用）`BIN_SHL -> BIN_ADD` 克隆下沉以折叠移位寄存器 `add`/`ldr`（`src/xu/opt/opt_fold_p3.xu`），以及 `orig_tail` 有界的块内标量归纳变量步进下沉（`opt_sink_local_iv_step`，`src/xu/opt/opt_fold.xu`）：`plb2_nqueen` 退役指令数降至 `5.95B`（自 `7.64B` `-22.2%`）。
  - 新增等值屏障循环头跳转线程化边界及位代数、GVN 范围、SLP 与切片/drop 复用优化（`src/xu/opt/opt_jump_thread.xu`、`opt_bit_algebra.xu`、`opt_gvn_ranges.xu`、`opt_slp*.xu`、`opt_slice_recycle.xu`、`opt_drop_reuse.xu`）：`ip_radix_lpm` 运行耗时 `-14.7%`（指令数 `-8.9%`），`bm25_search` 指令数 `-11.5%`。
- **内存占用**：
  - 在局部切片位宽收窄中新增动态上限偏移归纳变量与读取点界限（`src/xu/opt/opt_local.xu`、`opt_local_narrow_aux.xu`、`opt_local_intervals.xu`、`opt_local_narrow_acc.xu`），并支持跨 BCE 前单臂夹紧菱形与 `MI_SELECT` `x - min(x, y)` 更新的共归纳结构体切片收窄（`src/xu/opt/opt_struct_slice_narrow.xu`、`opt_struct_slice_narrow_vrp.xu`）：`bm25_search` 峰值 RSS `6.64 → 3.48 MiB`（`-47.6%`），`order_book_match` 峰值 RSS `7.58 → 4.06 MiB`（`-46.4%`，`OrderBook.o_qty` 从 `8B` 降至 `1B`），`ip_radix_lpm` 峰值 RSS `5.94 → 3.92 MiB`（`-34.0%`）。
  - 新增 `release_medium_pages` 物理内存页回收（macOS `MADV_FREE_REUSABLE`、Linux `MADV_DONTNEED`、Windows `MEM_RESET`），当缓存超过 `1 MiB` 时回收 `>= 256 KiB` 中型堆块（`src/runtime/core/core.xu`、`src/runtime/core/heap_release.xu`）。
- **运行时与正确性加固**：
  - 集成 OS 级 futex / macOS `ulock` / Windows `WaitOnAddress` 工作线程休眠机制与栈尺寸调整（`src/runtime/core/sched.xu`、`sched_os.xu`、`sched_stack.xu`）、WASI argv/env/path/readdir 边界校验（`src/runtime/core/host_wasi.xu`）及 `host_argc` 快路径（`src/runtime/ABI.json`）。
  - 修复 `opt_fold_loop_iv_vrp`（`src/xu/opt/opt_loop_vrp.xu`）中 `&f.instrs[aii]` 借用跨越 `shl_prepend_instr` 扩容导致的悬垂指针崩溃问题。

---

## Xu 0.20.5

- **编译速度**：
  - 将 `opt_locals` 稠密出口矩阵替换为稀疏 CSR 结构，并引入后序 store 门控 DSE（`src/xu/opt/opt_local.xu`）。
  - 消除 `opt_fold_with` 每轮重复分配，新增 `bmay` 早退与线性基本块合并（`src/xu/opt/opt_fold.xu`、`src/xu/opt/opt_fold_sink.xu`）。
  - 使用 O(1) 支配树边支配快路径与提升 wrap-join 加速 `dc_compute_nn_ext`（`src/xu/opt/opt_divc_magic.xu`）。
  - 在 post-mid 各 Pass 中新增 O(N) 早退预检查并提升 wrap-join（`src/xu/opt/opt_divc_slice.xu`、`src/xu/opt/opt_loop_push_slice.xu`、`src/xu/opt/opt_local_const.xu`、`src/xu/opt/opt_fold_sink.xu`）。
  - 消除循环展开、LICM、if-conversion、跳转线程化、切片 VRP、结构体切片收窄、push 合并、drop 复用、支配前向传播、`divc` 与内联 Pass 中的二次方扫描、死 IR 与重复分配。
- **文件体积**：
  - 在无需 libSystem 导入时省略 Mach-O `__DATA_CONST` 段。
  - 特化未使用的 `netpoll` 运行时钩子（仅在启用调度器或信号时激活）。
  - 移除冗余 ARM64 16 字节函数/循环对齐填充、直接分配 `MI_LOAD_FN_ADDR`，并在调用/字符串基本块及叶子函数中启用 ARM64 块级窥孔压缩（`bin/xu` 降至 `9,948,656` B）。
  - 外联 `StrErr` 字面量/自有变体及冷/大型结构体接口装箱，并压缩运行时回溯、panic、errno/整数格式化、调度器、channel 与 `mcache` 慢路径。
- **运行效率**：
  - 将小对象分配器扩展至 25 个细粒度尺寸分级，内联小尺寸快路径并恢复 1024 字节 `M` 步长。
  - 将 `str_push` 循环描述符提升至寄存器并延迟定长 NUL 写入。
  - 将仿射重物化扩展至常量移位与活跃覆盖基址，在小型冷调用循环中提升单指令 ARM64 常量（`BIN_SUB` 零左操作数保持内联），并收紧 4×32 SIMD 循环向量化中 `BIN_AND` 的非负范围判定。
- **内存占用**：
  - 在无 `mremap` 的宿主（macOS）上 `munmap` 释放扩容后废弃的大字符串与 map 缓冲区。
  - 对有界运行时错误处理辅助函数进行分类，适配更小的协程栈块。
- **正确性修复**：
  - 加固 `--fast` 单遍寄存器分配器（`src/xu/codegen/regalloc_fast.xu`、`src/xu/codegen/arm64_base.xu`、`src/xu/codegen/x64_base_stubs.xu`）：修复单块回边活跃判定（`def_pos`）、从 MIR 类型初始化浮点临时变量掩码、排除浮点局部变量及超出 ABI 参数寄存器上限的参数（ARM64 `8`、x64 SysV `6`、Win64 `4`），并限制 Pass 3 重物化与 Pass 4 caller-saved 分配仅针对单槽非浮点临时变量。
  - 修复 `analyze_fast_entry`（`src/xu/codegen/arm64_base_helpers.xu`）投机模拟时原地修改 `loc_node`/`temp_node` 的问题，改为快照后仅在确认跳过块时提交。
  - 在跳转线程化中跳过 `noreturn` 基本块的无效出边。

---

## Xu 0.20.4

- **编译速度与函数缓存确定性**：
  - 将标准库函数缓存阈值扩展至 32 条 MIR 指令（`FN_CACHE_MIN_INSTRS = 32`），同时通过 `FN_CACHE_INLINE_MIN_INSTRS = 160` 豁免用户代码直接调用（及 1 跳内部封装）的小型标准库函数并将可缓存状态混入传递哈希，兼顾跨程序缓存健全性与内联优化（`src/xu/driver/fn_cache.xu`）。
  - 修复 codegen 内联函数 `bits_hw_entry_ex` 与预代码生成桩重定位扫描的冷/热 DFE 确定性问题（`src/xu/opt/opt_dce.xu`、`src/xu/driver/driver_cli.xu`、`src/xu/driver/driver.xu`）。
  - 使用位掩码查表替换 MIR opcode 判定链（`src/xu/mir/helpers.xu`），将函数标签排序改为自底向上归并排序（`src/xu/opt/opt_inl_body.xu`、`src/xu/driver/fn_cache.xu`），并消除 4 个 IPA Pass（`opt_const_slice_ref_len_prop_ex`、`opt_elide_ro_wide_param_copies_unit`、`opt_elide_ro_str_arg_clones_unit`、`opt_struct_slice_reset_reuse_unit`）中的 `O(nf²)` 调用者扫描与热命中无效工作：热自举 `5.70s → 4.34s`（`-23.9%`）、`timings-pass-mid` `1,647 → 419 ms`（`3.93×`），冷自举 `55.25s → 53.56s`。
- **文件体积**：
  - 将 Unicode 分类与大小写表压缩为去重 16-rune 块表（`src/unicode/`，`regexp` 产物缩减 `99–115 KB`）。
  - 压缩 `regexp` 静态 ASCII 频率表与 Unicode 属性查找/区间表（`src/regexp/parse.xu`、`src/regexp/unicode_props.xu`，`__text` `-10.8 KB`，`regexp_search_cap` / `regexp_log_ops` `248 KB → 231 KB`）。
  - 从 DFE 根集合剔除不可达的标准库 `@pcc` 内核（`src/xu/driver/driver.xu`，`http_concurrent` `-33 KB`），并特化未使用的信号运行时钩子（`sig_live`，涉及 `src/xu/mir/helpers.xu`、`src/xu/lower/lower_expr.xu`、`src/xu/opt/opt_dce.xu`、`src/xu/opt/opt_pcc.xu`、`src/xu/driver/fn_cache.xu`，`thread_ring` 与 `onebrc_parallel` 从 `99.5 KB` 降至 `83.0 KB`）。
- **运行效率**：
  - 缓存 x86-64 SSSE3 CPUID 探测结果用于 Base64 硬件分发（`src/xu/codegen/hex.xu`）。
  - 恢复隔离 `fn_cache` 下小型用户调用标准库函数的内联（`strings_io` `-40.9%`、`string_count` `-29.4%`、`string_repeat` `-18.4%`、`skynet` `-3.4%`–`-5.4%`）。
- **内存占用**：
  - 在无 `mremap` 的宿主（macOS）上释放扩容后废弃的大堆缓冲区（`src/runtime/core/core.xu`、`src/runtime/core/heap_release.xu`，`btree_index`、`plb2_bedcov`、`heap_priority`、`lsm_compaction` 等增长缓冲区工作负载 RSS `-23%` 至 `-42%`）。
  - 将 Windows PE `SizeOfStackCommit` 从 `4 MiB`（`0x400000`）降至 `64 KiB`（`0x10000`），保留 `16 MiB` 预留栈与 `__xu_win_chkstk` 探测（`src/xu/obj/pe.xu`、`src/runtime/core/sched_os.xu`，每个 Windows x64/ARM64 进程减少 `3.94 MiB` 预提交栈内存）。

---

## Xu 0.20.0

- **破坏性变更**：
  - **移除 `let` 绑定与 `extern` 中的 `let`**：`let` 不再是关键字，解析器会报出带迁移提示的错误。局部绑定统一使用 `name := value` / `$name := value`，显式标量转换用 `T(value)`，`struct@` 装箱用 `Iface(value)`，`temp`/`any` 装箱与显式 `$&T` 重借用通过参数/返回辅助函数完成，`extern` 全局变量统一使用 `static` / `$static`。
  - **移除 `?:` 三元运算符**：`cond ? a : b` 会报出带迁移提示的错误。条件取值请使用 `match cond { true { a } false { b } }` 或 `if`/`else`。`??` 空合并运算符不受影响。
- **许可证变更**：
  - **切换为 `Xu Commercial License 1.0` 商业授权协议**（`SPDX-License-Identifier: LicenseRef-Xu-Commercial-1.0`）：个人学习、非商业与评估用途免费；任何商业、企业、生产环境使用及 AI/ML 训练与数据挖掘均需获取书面商业授权（详见 [xulang.org](https://xulang.org)）。
- **语言与工具链**：
  - **`match` 支持 `bool` subject**：支持 `true` / `false`、`true | false`、守卫与 `else`，语句与表达式形式均强制穷尽检查，并同步接入必定返回与 `>>>` 定值分析。
  - **AST 缓存**：因新增 `NK_ARM_BOOL`，`XUPA_FORMAT_VERSION` 从 6 递增到 7。
  - **LSP 与格式化器**：从 LSP 关键字表（`src/cmd/lsp/main.xu`）移除 `let`、`return`、`throw`、`break`、`continue`，并移除 `src/xu/printer/printer.xu` 中旧的三元空格规则。
- **检查器、运行时、优化器与标准库质量加固**：
  - 统一 checker/throw/borrow 中的穷尽 `match` 终止判断（`match_check.xu`、`target_query.xu`、`throw.xu`、`stmt.xu`）。
  - 修复 `net/dns` tx_id 与记录解析、`crypto/cipher/modes_ext` CCM 与 `crypto/argon2` 错误传播，并为 `encoding/toml` 补充严格数值读取接口（`get_int_strict`、`get_f64_strict`、`get_in_int_strict`、`get_in_f64_strict`）。
  - 将关键字表收敛至 `src/xu/token/token.xu`（`lookup_keyword_range`），消除 `make xu` 中的除零误报。
  - 修复 `xuos` DNS 缓存延迟初始化与读写竞态（`host_xuos_net.xu`、`host_xuos_fs.xu`），并将 Chase-Lev `steal_work` 共享槽读取加固为 `atomic_load`（`src/runtime/core/sched.xu`）。
  - 在 10 个优化器 pass 与 2 个 codegen 文件中统一 MIR `instr_defines_a` 判定；加固非 XuOS 存根、清理废弃 AST/token 槽位与内部 `(M...)` 诊断标签、在 `xu map`/`xu doc` 中启用 `soft_errors`，并补充 `math/big` 的 `text_base_checked` / `sqrt_checked`。

| 旧写法 | Xu 0.20.0 写法 |
| --- | --- |
| `let x: i32 = 3` | `x := i32(3)` |
| `let $x: int = 1` | `$x := 1` |
| `let e: temp = v` | `fn box_temp(v temp) temp { << v }`；`e := box_temp(v)` |
| `let e: Iface = S{...}` | `e := Iface(S{...})` |
| `let s: &int = x` | `s := &x` |
| `let p: $&int = &*r` | `fn reb(r $&int) $&int { << r }`；`p := reb(&*r)` |
| `extern "C" { let sym u64 }` | `extern "C" { static sym u64 }`（可变用 `$static`） |
| `cond ? a : b` | `match cond { true { a } false { b } }` |

---

## Xu 0.19.3

- **跨架构运行效率优化（R65–R70）**：
  - **x86_64**：在 `!emit_cfi` 下为仅含冷 `noreturn` 调用的叶子函数开放 `rbp`/`r15` 并加入冷调用前状态恢复（`src/xu/codegen/x64_base_stubs.xu`、`src/xu/codegen/x64_base_isel.xu`，`hmac_pbkdf2` `-47.7%` / 相对 Clang `-O3` 达 `0.75x`，`sha256_compute` 栈访问 `-68.3%`）；新增 CPUID 门控的通用 SSSE3 硬件 Base64 编解码（`src/xu/codegen/hex.xu`，`base64_codec` `-28.8%`）；新增 32 位无符号 `divl` 与多前驱非零守卫消除（`src/xu/opt/opt_divc_p3.xu`、`src/xu/codegen/x64_base_opt.xu`）；为 x86_64 门控 `test+cmovne` CRC32 位条件异或（`opt_bit_cond_xor_arch`）与稀疏循环跳转表（`opt_dispatch_jtab_arch`）；新增 `opt_sink_br_sub`、溢出临时量 `cmp reg, imm32` 复用及 AVX 浮点域 `vmovddup`（`src/xu/codegen/x64_vec32.xu`）。
  - **ARM64**：在 `ra_fp_mask` 中将 `MI_VPACK128` 浮点操作数归入 FP 域（`src/xu/codegen/regalloc.xu`，`q8_gemv` `dup_gpr: 16 -> 0`、`mov16b: 13 -> 6`）；向无调用/无内联汇编/无 `switch` 的小局部纯叶子函数开放 `x16`/`x17`（`src/xu/codegen/arm64_base.xu`，`sd_update` 实现无栈帧）；新增惰性计算 `uses` 且严格校验单次使用的后置 GVN 常量区间守卫折叠 `opt_fold_const_range_guard`（`src/xu/opt/opt_cfg.xu`，`sd_update` `guard_cset: 3 -> 0`）；新增 Myers 伴随计数器 BCE（`comp_loc`，`myers_diff` `-5.4%`）；新增外层 preheader 整数与高频浮点 `cost==1` 常量外提（`src/xu/opt/opt_licm_extra.xu`）；在 GVN 中折叠被支配的非零 `BIN_OR` 分支（`opt_gvn_p7.xu`、`opt_gvn_effects.xu`、`opt_gvn_mem.xu`）。
  - **Wasm32**：新增紧凑字符串/数据打包与 `>128` 函数重排（`src/xu/codegen/wasm_size.xu`、`src/xu/codegen/wasm_base.xu`）。
- **算法级与中端编译耗时优化（R65–R69）**：
  - 在 `inv_*` BCE 辅助函数中引入 $O(1)$ `LoopQueryCache`（`lqc`），为 GVN `w.hdrs` 增加单调 epoch 后缀边界，在 `NssfFnInfo` 中缓存循环分析，优化 `gvn_diff_query` 短路与 $O(N)$ `opt_fold_trivial_nonneg_cmp`，延迟计算 SLP/向量化/元素 BCE 分析，并将循环 `push_slice` 清理从 $O(B^4)$ 降至 $O(B)$（`http_router_parse` `-35.1%`、`roaring_bitmap_ops` `-34.8%`、`awfy_havlak` `-34.6%`、`make xu` 自举 `-10.2%`）。
- **并发原语、关系型 BCE 与形式化验证（9/9 支柱）**：
  - 新增经验证的无锁 `core/sync.ChaseLevDeque64` 工作窃取双端队列与 Octagon 关系型差分边界检查消除（`src/xu/opt/opt_octagon.xu`）。
  - 扩展三支柱形式化验证（`scripts/verify_formal_pillars.py`，`9/9 PASS`）与配对优化回归守卫（`scripts/test_opt_guards.py`，9 → 22 项）。
- **健全性与 CI/工具链修复**：
  - 修复 `opt_loop_vec`、`opt_loop_push_slice`、`opt_slp`、`opt_v128`、`opt_jump_thread`、`opt_inline` 中的 `temps_nslots` 同步问题（跨平台 `XU_VERIFY_MIR=1` `25/25 PASS`）；修复 `opt_pass_tv` 下 `xu_mir_mfn_copy` 越界问题；同步更新 `scripts/tests/wasm32_smoke.sh` 适配 freestanding/WASI ABI。

---

## Xu 0.19.2

- **优化器健全性热修复（`opt_const_stack_arr`）**：
  - 修复 `src/xu/opt/opt_const_stack_arr.xu`（`csa_fold_and_cleanup`）死初始化存储清理阶段遗漏 `MI_BIN` 动态偏移派生指针（`base + var`）、越界/未追踪 `MI_COPY`、`MI_LOAD_LOCAL` 直接读与块终结符引用的问题，防止同时存在展开后常量偏移读与动态偏移读的只读栈提升数组（`<= 128 B`）被误删初始化 `MI_STORE_PTR`（修复六大平台 `jpeg_dct_rle` 读取未初始化栈内存的错编译问题）。
  - 加固 Step 3 `t_derived_ok` 逃逸传播的不动点收敛检查（上限 16 轮，未收敛时保守取消优化）。
  - 在 `scripts/test_opt_guards.py` 的 `test_r62_const_stack_arr` 中补入混合常量/动态偏移只读栈数组回归守卫。

---

## Xu 0.19.1

- **受 Nim 启发的编译器三阶段演进（Stages 1–3）**：
  - **Stage 1（增量与并行前端）**：新增用户包二进制 AST 缓存（`.xuast`/`.xub`、XUPA v6、`XU_NO_USER_CACHE=1`，热路径保留 `@prototype` 约束校验）、多文件包确定性并行解析（`par_parse_pkg_files`、`XU_NO_PAR_PARSE=1`）、类型化公共接口摘要（`.xui`、XUIF v1）与早截止（`iface_cutoffs=N/M`），以及通用化 `--ic`/`--fast` 用户包函数级缓存（`XUFC v7`）；并在 CLI 帮助与 Shell 补全中同步补充 `--ic`、`--plugin`、`XU_IC`/`XU_PLUGIN` 与 `--size-aggressive`。
  - **Stage 2（`strictNotNil` 路径事实与编译期反射补全）**：新增 4 态路径事实与别名追踪分析（`PF_UNREACHABLE`/`PF_EMPTY`/`PF_SAFE`/`PF_MAYBE`）及静态规则 `XL009`（未守卫可空裸指针解引用）与 `XL010`（可证明冗余空指针/空长度检查）；新增带字段路径前缀精准失效的多跳非零字段守卫；补全结构体字段 `@tag("...")`/`f.tag`/`field_tag(T, i)` 与枚举反射（`for const v in @variants(E)`、`variant_count`、`variant_name`、`variant_payload_count`、`variant_disc`）。
  - **Stage 3（Typed IR 插件与 `=sink` 原地复用）**：新增确定性类型检查后 Typed IR JSON 导出（`xu introspect --typed-ir`、JSONL `{"cmd":"typed_ir"}`）、可重复 `--plugin <path>` / `XU_PLUGIN` 插件执行（含生成文件安全校验、完整第二遍类型/借用复检与缓存隔离），以及针对 owning `string` 和 POD 动态切片的显式 `=sink` 原地覆盖复用（`dst = ~src`、`dst = src[lo:hi]`，`XU_NO_SINK_REUSE=1`）。
- **三支柱形式化验证与机器码字节审计**：
  - 新增编译器内单遍 MIR Pass 翻译验证（`src/xu/opt/opt_pass_tv.xu`，覆盖 GVN 与 BCE）并结合 Z3 `QF_ABV` 语义验证（`scripts/test_pass_translation_verify.py`）。
  - 新增发射机器码字节差分验证器（`scripts/tools/mc_diff_verify.py`、`scripts/test_mc_diff_verify.py`），覆盖 ARM64、x86-64 与 Wasm32+SIMD128 的 `.text`/`.wasm` 产物。
  - 通过 `scripts/verify_formal_pillars.py` 统一收口 6 套高保证验证套件并接入 `scripts/hardening_gate.sh`。
- **携带证明（`@pcc` `XUPCC001`）与极速标准库**：
  - 新增经 `@pcc` 证明的极速 `compress/lz4`（`fast.xu`、`verified.xu`）与 `compress/zlib` / `compress/flate`（`verified.xu`、零分配 `deflate_framed_into` 与 `zlib_stamp_frame_inplace`）。
  - 新增经 `@pcc` 证明的 4/8 路硬件流水线 AES-GCM 与 4 块 Karatsuba GHASH（`src/crypto/cipher/gcm_verified.xu`、`src/xu/codegen/aes.xu`），以及经验证的 4 路 NEON / 2 路 SSE2 `crypto/chacha20poly1305` 与 XChaCha20（`src/crypto/chacha20poly1305/verified.xu`、`src/crypto/poly1305/mod.xu`、`src/runtime/core/host_crypto_sw.xu`）。
- **优化器、代码生成与三轴瘦身（R55–R64）**：
  - 落地 R55–R62 优化专项：深度 > 4 的非递归计数归纳变量区间查询、ARM64 基本块内冗余溢出存储消除、结构体切片字段窄化顺序与常量偏移/2 的幂步长（`shl >= 3`）扩展、面向游标局部量/旋转归纳变量/复合无符号守卫的通用结构体切片 VRP BCE、无分支 `trip <= 4` 常量循环全展开、循环稀疏跳转表密度放宽与纯位掩码守卫剥离（`opt_jtab.xu`）、CRC32/AES 串行移位位代数优化（`opt_bit_algebra.xu`）、ARM64 同块冗余 `cmp`/`cmn`/`tst` 消除与 `dead_out` 修复，以及只读常量栈数组加载折叠（`opt_const_stack_arr.xu`）。
  - 完成三轴瘦身：清理 4 个死优化文件与零调用遗留函数并抽提共享模块 `src/xu/opt/opt_mir_util.xu`（`src/xu/` 净减 `1,914` 行，`bin/xu` 缩减 `82 KB`）；按需门控 ARM64/x64 任务/硬件/内联原子桩与 `__xu_symtab` 并加入后置 DFE 与 `--size-aggressive`（`hello` `__text` `-54.1%`，`aes128`/`aes256` 体积 `-33.0%`）；新增 ARM64 函数序言/尾声/调用点与块级 `stp`/`ldp` 成对访存折叠及冗余 `mov` 窥孔消除。
  - 新增成对优化守卫回归套件（`scripts/test_opt_guards.py`，9/9 通过）。
- **健全性与正确性修复**：
  - 将 SLP 未逃逸地址溯源升级为覆盖动态偏移的白名单不动点分析并补齐 `MI_STORE_LOCAL` 失效（`opt_slp.xu`、`opt_slp_la.xu`），修复叶子内联器 `scope_id` 重映射（`opt_inline.xu`）。
  - 在 `src/xu/driver/driver.xu` 将自动 `@pcc` 校验门控为 `use_ra && !eff_fast`，修复 `--fast` 构建导入 `@pcc` 标准库包失败的问题（保留显式 `--emit-pcc` / `XU_VERIFY_PCC=1`），并在 `src/xu/codegen/frame_opt.xu` 新增超大函数 $O(N)$ 块内溢出槽线性扫描复用回退（`fo_color_fallback_local`）。
  - 恢复 `src/compress/zlib/stream.xu` 包内私有大端写入函数 `push_u32_be`，并在 `scripts/test_verified_zlib.py` 补入全包 `xu check` 与多块/空流 `zlib.copy_stream` 往返及 Python 互操作回归测试。

---

## Xu 0.19.0

- **语言特性、编译器与元编程**：
  - 新增一等公民可移植 128 位 SIMD 类型与 WebAssembly SIMD128 后端指令生成及标准库内核。
  - 新增 `const` 泛型、`@layout` 布局视图与视图边界检查消除（BCE）、接口去虚化与守卫去虚化（GDV）、只读宽参数消除、跨目标 `comptime` 查询、`xu size` 产物/模块体积分析与 Wasm `--strip` 符号脱敏。
  - 新增自动微分 MIR（`@grad` / `@custom_vjp`）、携带证明代码证书（`@pcc`）及完备性加固、`@kernel`（MSL / SPIR-V）GPU 着色器发射器、`#gpu/ukernel` 与 `#xacp` 模块。
  - 完成分拆标准库统一与惰性/IPO 边界加固；强化 `ast_cache` 并发一致性，并同步 `xu` CLI 帮助与 Shell 自动补全（`strip`、`run`、`size`、`pcc`、`kernel`）。
- **XUSCRIPT-2 脚本容器与沙箱**：
  - 升级 `XUSCRIPT-2` 二进制容器，支持单遍 StackMap 校验、安全点 / IC / 分层 AOT 去优化、写时复制（COW）分叉、确定性重放、四维燃料（4D Fuel）沙箱、已验证热切换回滚与有界向量。
- **运行时、并发、GPU 与内存管理**：
  - 新增带物理内存收缩的三级弹性协程栈、Windows 延迟提交 TEB / `chkstk` 探测、Arena 池化与 MIR 有界分层分析。
  - 新增零拷贝主机 GPU 缓冲区绑定、共享缓冲区指针、`ComputePass.write_buffer` 与 `Mapping.advise_dontneed`。
  - 为 `core/sync` `WaitQueue` 新增中止门（Abort Gate）、$O(1)$ 批量摘除与分路唤醒机制。
- **标准库与生态整合**：
  - 新增 `ByteSet`/`SearchValues`、`FrozenMap`/`FrozenSet`、`BytePipe`、`RefSpan`、编译期 JSON/HTTP 编解码与静态路由、`IoStep`、`IndexedHeap`，并将 LLM 推理/基准测试入口衔接至独立仓库 `xulang-org/xllm`。
- **优化器与代码生成专项（R43–R53）**：
  - 落地 16B `sret` 双寄存器（`reg2`）ABI、页凸集 LICM、过程间只读提升、只读字符串参数借用与 POD 切片生命周期复用、热叶子内联预算、XOR 树因式分解、混合结构体与直方图切片窄化、余归纳与 Arena 边界许可 VRP/BCE、`BIN_V32_SHUFFLE` SLP 融合、原生 `VF=16` `BIN_V16B_EQ` 字节相等计数规约发射器（ARM64 `uaddlv` / x64 `psadbw`）及 Z3 死陷阱探测。
- **全仓代码质量审计与六波段去重**：
  - 通过 22 笔重构与修复提交集中合并优化器、代码生成、运行时内核、`crypto`（`field25519`/`sm4`/`gmtls`/`sm9`）、`net/http2`、`internal/platform`、`ui/widgets`、`core/{pci,ahci,nvme,xhci}`、`io`、`bufio`、`regexp`、`maps`、`math/big`、`compress/flate` 与 `media/xumbridge` 中的重复逻辑（累计净减少 `5,611` 行；全仓 20 行净窗口克隆率由 `2.70%` 降至 `1.77%`，12 行结构重复函数冗余行减少 `57.7%`）。

---

## Xu 0.18.6

- **优化器与性能改进**：
  - 在 `src/xu/opt/opt_loop_full.xu` 新增循环头不变量退出条件切换（`unsw_try_header_inv_exit`），并在 `src/xu/opt/opt_loop_p11.xu` 新增支持单定义循环头逃逸临时值重写的双块中置退出计数循环全展开（`fu_try_shape_c_midexit`）。
  - 更新 `src/xu/opt/opt_loop_bce.xu`（`version_loop_dbg`），在循环存在外提数据指针写操作时不再直接拒绝 `MI_ADDR` 局部切片描述符，而是纳入 `ptr_under_store` 与 `inv_resolve_root`/`inv_cand_disjoint` 不相交校验路径，恢复域运算与局部切片循环的边界检查版本化与后续展开优化（`x25519_dh`）。
  - 在 `scripts/test_v018_features.py` 新增 `midexit_unroll_and_addr_bce` 与 `const_bce_coalesce` 回归测试。
  - 扩展 `opt_coalesce_adj_bounds`（`src/xu/opt/opt_byte_gather.xu`），识别非负内联常量下标并按长度分组跨交错直行指令合并切片边界检查（`blake3_merkle`、`aes`、`plb2_sudoku`）。
  - 恢复 `opt_addr` 对未逃逸 owning 结构体的标量替换并在拆分词上保留 `locals_owning`（`src/xu/opt/opt_addr.xu`），在 `store_ptr_into_local` 中豁免只写第 0 个描述符参数的运行时辅助调用（`src/xu/opt/opt_loop_bce.xu`），并在 `opt_dse_block_stores`（`src/xu/opt/opt_fold_p3.xu`）新增基于独占参数 `scope_id` 的不相交死存储消除。
  - 在 `src/xu/opt/opt_licm_carry.xu` 新增非循环直连 `RT_ALLOC`/`RT_ALLOC_UNZEROED` 分配的不相交别名域追踪，使标量替换（SROA）后的切片缓冲区保留不相交性以支持 `.piv` 存写到读取循环传递优化，并在 `scripts/test_v018_features.py` 新增 `dp_piv_carry` 回归测试。
  - 在 `src/xu/codegen/regalloc_freq.xu`（`ra_compute_call_weights_ex`）中为 `cold_arm` 降权补充循环深度守卫，防止循环体内含调用的分支被错误降权，并在 `src/xu/codegen/regalloc.xu` 限制非浮点常量 `0` 的寄存器权重以免占用被调用者保存寄存器（`fib`、`osprey_fib`、`physics_collision`），同时在 `scripts/test_v018_features.py` 新增 `ra_callee_saved_loop_call` 回归测试。
  - 新增 ARM64 32 位成对访存 `ldp w`/`stp w` 与 `ldp s`/`stp s` 配对（`a64_pair32`、`src/xu/codegen/arm64_base_helpers.xu`、`arm64_base_stubs.xu`）、ARM64 仅 Z 标志位 `subs`/`adds` + `b.eq`/`b.ne` 递减分支融合及 x86-64 直接分支 `zf_reg` 冗余 `test` 消除（`src/xu/codegen/x64_base_isel.xu`），并在 `scripts/test_v018_features.py` 新增 `arm64_ldp32_and_countdown` 回归测试。
  - 将 `xu`、`xu-setup`、`xu-desktop` 与 `scripts/module_versions.py` 的版本真源统一收口至 `src/internal/toolpath/mod.xu`（`toolpath.toolchain_version()`）。
- **内存安全加固（M1 批次 — 运行时、标准库与 `unsafe` 门禁）**：
  - 将接口/错误堆盒引用计数（`src/xu/lower/lower_resource.xu`、`lower_iface.xu`、`lower_err.xu` 中的 `BOX_RC` 增加、释放与 `as` 拆箱）改为通过 `shared_atomic_load`/`shared_atomic_add` 执行原子操作。
  - 在 `src/runtime/core/core.xu` 中将多线程 `free_owned`/`free_checked` 的释放标记写入替换为 `atomic_cas`，并在 `slice_push` 扩容重分配前保存并重算自引用元素偏移。
  - 修复 `src/slices/mod.xu`（`repeat_*`）与 `src/runtime/core/`（`ffi.xu`、`map.xu`、`core_extra.xu`、`fnval.xu`、`iface.xu`、`err.xu`、`intrin.xu`、`sched_os.xu`）中的整数乘法溢出、失效 `slice_check` 回退、编解码回溯越界及指针有效性校验问题。
  - 在 `src/runtime/core/sched.xu` 中校验 `map_task_stack` 的 `mprotect` 返回值，为 macOS/Linux `map_tiny_stack` 增加 32 KiB 步进与 16 KiB `PROT_NONE` 保护页，并在单线程 `task_exit` 栈缓存淘汰中补充 `!xuos_stack_slab_enabled()` 判断。
  - 在 `src/xu/checker/call.xu` 与 `call_hosted.xu` 中要求非 `runtime/core` 模块下调用 `atomic_*(c_ptr)` 与 `c_call6` 时必须位于 `unsafe` 块内。
- **内存安全加固（M2 批次 — MIR 降级与所有权/移动生命周期）**：
  - 修复 1 字节对齐 `-95` 绑定方法值在 `env & -2` 时截断奇地址接收者并误触发盒释放的问题（`src/xu/lower/lower_fnval.xu`、`lower_expr.xu` 新增 `__xu_bm_wrap_<fi>` 包装适配器）；修复闭包捕获 `sync.Shared#T`、只读借用视图（`!w.owns`）及函数值（`closure_cap_moves`、`clone_into`）的深拷贝/引用计数保持与 `for s in arr`/`map` 闭包捕获崩溃；在 `own_declare`/`own_temp_slot` 设置 `locals_owning[slot] = true` 并配合内联前 `opt_addr` + `opt_fnval_zero_env_drops_ex`（`src/xu/opt/pipeline.xu`、`opt_addr.xu`）保留零环境函数值去虚化优化。
  - 修复 `($&e) as T` 接口强转（`lower_err.xu`）、`Interface(val)`（`-93`）临时所有权判定（`lower.xu`、`lower_stmt.xu`）、`xs[i].f = rhs` 复合目标左值先于右值求值导致悬空写（`lower_expr.xu`）、含引用复合类型的临时生命周期延迟释放（`type_contains_ref`）、`while` 条件表达式移动屏障（`checker/stmt.xu`）、条件短路/`else if`/`?:`/`get_or`/`>>>` 条件移动动态释放标志（`check_cond_moves`）、`>>>` 遮蔽绑定重复释放拒绝（`checker/stmt.xu`）、`xu.scope` 参数求值先于 `xus_cnt` 计数递增，以及并发任务返回/抛出所有权结果的封装清理（`__xu_scope_wrap_`/`__xu_det_wrap_`）。
- **内存安全加固（M3 批次 — 借用检查与所有权分析完备性）**：
  - 将借用检查（`borrow_check_fn`）覆盖范围扩大至全部用户代码、外部包与公开标准库（`src/xu/checker/checker.xu` 中的 `mod_needs_borrow_check`），并在 `src/xu/lower/lower.xu` 中与 `fn_alias_safe` 联动确保未检查的 `runtime/core` 与编译器 `xu/*` 内部函数不会获取不安全 `noalias` 提示；同步修复 10 处标准库真实借用冲突与 14 处编译器 UAF/别名缺陷。
  - 修复 `path_lcp(PATH_ROOT, PATH_ROOT)`（`src/xu/borrow/path.xu`）并将字段路径编码从 64 进制升级为 512 进制；完善闭包捕获 `_env` 借用/可变写入追踪（`borrow.xu`、`borrow_stmt.xu`、`path.xu`）与 `expr_ref_origin` 引用来源检查（`scope_move.xu`）。
  - 禁止 `map[K]Wrap`/`map[K][$]T` 等含引用值存入 `map`（`checker/layout.xu`）、禁止通过 `lview` 只读视图消费动态盒字段/元素（`checker/scope_move.xu`）、补充部分移动后的方法调用与 `field_get`/`field_get_mut` 检查（`checker/method.xu`、`checker/comptime.xu`）、补充接口装箱 `@obligation` 拒绝（`checker/modules.xu`）、加固 `$&` 结构体/切片/闭包移动传播，以及 `xu.scope` 共享借用互斥与尾部分支局部变量逃逸检查。
- **内存安全加固（M4 批次 — MIR 优化器健全性与回归套件）**：
  - 修复 18 项 MIR 优化器健全性缺陷：完善 `hdr_off`、`sq_bound` 与 `lower_only` 64 位有符号溢出前置守卫（`opt_loop_bce.xu`、`opt_loop_sr.xu`）；将 `store_ptr_into_local` 升级为全函数不动点别名追踪；将 `opt_loop_heap_bce.xu` 指令序比较改为链表位置判定；修复独立 `BIN_GE`（`"bounds"`）与无符号 `"u"` 比较在合并与值域分析中的混淆及下界推断存写冲突（`opt_byte_gather.xu`、`opt_local_const.xu`）；完善 BSS 提升对 `RT_TASK_SPAWN*` 并发与 `_xu_main` 互递归的检测（`pipeline.xu`）；修复只写局部切片消除误删切片视图写入及空指针比较（`opt_local_p4.xu`）；为 `.s1cell` 过程间不动点补充收敛兜底与块内调用先后序校验（`opt_local_p4_slice.xu`）；修复切片复用 `lo <= hi` 溢回校验、Transform A1 跨块纯临时值逃逸与 `ptr_loc` 逃逸收敛分析（`opt_drop_reuse.xu`）；禁止跨字节数组写入误省 `bytes_new` 克隆（`opt_clone_elide.xu`）；收紧描述符不相交分析（`opt_loop_push_slice.xu`）；移除不安全 `MI_LOAD_PTR` 推测外提并补齐存储偏移比对（`opt_licm_carry.xu`、`opt_licm.xu`）；收紧 `scope_id` 仅标注 `fn_alias_safe` 引用/接收者参数（`lower.xu`、`lower_expr.xu`）；修复 GVN 对 `"u"` 无符号分支事实与折叠的误判（`opt_gvn_effects.xu`、`opt_gvn_mem.xu`）；完善 `@20000+` `sret` 缓冲安全失效判定（`opt_gvn_p7.xu`）及 `opt_fold_p3.xu` DSE 白名单/逃逸分析。
  - 在 `scripts/test_memory_safety.py` 新增覆盖 M1–M4 的编译期拒绝与运行时陷阱/等价性回归测试（涵盖默认优化、`--no-opt` 与 `XU_DEBUG_FREE=1`）。
- **优化器与性能修复（Batch 1）**：
  - 更新 `src/xu/opt/opt_byte_gather.xu`（`opt_dom_and_ro_buf_const` Step 3A 中的 `drc_avail_strictly_doms`），禁止将自然循环内部定义的非常量 SSA 临时值跨循环边界前向替换到循环出口块，避免引入逃逸循环临时值，从而为前置旋转后的计数循环恢复 4× 展开与 NEON/x64 归纳变量规约向量化（`nested_loop`、`fn_val_sum`、`match_sum`）。
  - 在 `scripts/test_v018_features.py` 新增 `codegen_loop_canary` 回归检查，校验默认优化与 `--no-opt` 输出一致及 macOS ARM64 下 `.2d` 向量化/4× 查表展开代码生成特征。
- **ELF 产物体积优化**：
  - 更新 `src/xu/obj/elf.xu`（`elf_linux_static_code_vaddr`、`elf_write_linux_static_executable`），对 Linux 静态 PIE 可执行文件将 `.text` 文件偏移按 4 KiB 对齐（`elf_align_up(ro_end, 4096)`），同时保持 `p_align == page`（在 `linux-arm64` 与 `linux-loongarch64` 上为 64 KiB 并通过 `elf_next_seg_vaddr` 保证模页同余），将只读 `PT_LOAD` 大小收敛为 `ro_end`、无写段静态 PIE 的 `PT_GNU_RELRO` 设为 0 长度，从而使 64 KiB 页 Linux 目标的可执行文件体积缩减约 60 KiB。
- **x86-64 代码生成优化**：
  - 更新 `src/xu/codegen/x64_base_helpers.xu`（`x64_divmod`）与 `src/xu/codegen/x64_base_opt.xu`（`x64_emit_guarded_idiv`），为可变有符号整型除法与取模加入 `(rax | rm) >> 32 == 0` 的 32 位无符号 `div r32` 快速路径（大值回退 64 位 `cqo; idiv`），并在 `scripts/test_v018_features.py` 新增 `x64_div_bypass` Rosetta 等价性与 `divl` 回归测试。

---

## Xu 0.18.5

- **WebAssembly 后端修复**：
  - 修复 `src/xu/codegen/wasm_base.xu`（`wasm_instr`）未跳过 `mir.MI_NOP` 指令的问题——此前在 `opt_dce` 之后运行的 CFG 相邻整型比较折叠（`src/xu/opt/opt_cfg.xu`）会将被替换的指令置为 `MI_NOP`，`wasm32`/`wasm32-wasi` 后端漏判导致落入 `unreachable`（`0x00`）运行时陷阱。
  - 在 `scripts/test_v018_features.py`（`wasm_freestanding_and_f32`）中新增 `wasm32-wasi` 相邻比较折叠与 `MI_NOP` 回归测试。

---

## Xu 0.18.4

- **优化器与正确性修复**：
  - 修复循环展开合并（unroll-and-jam，`src/xu/opt/opt_loop_jam.xu`）对内外层循环头归纳变量临时寄存器（`h_in`/`h_out`）的重映射遗漏，在 `g_pre` 中具象化外循环不变量操作数，并增加发射前支配关系与操作码校验（修复 `llama_quant_infer` 误编译问题，同时保留 4 行循环不变量向量加载共享）。
  - 在 `scripts/test_memory_safety.py` 中新增 `R18_loop_jam_inner_header_iv_remap` 回归测试。

---

## Xu 0.18.3

- **标准库扩展与核心算法升级**：
  - 新增 `database/sqlite`（`options.xu`、`recovery.xu`）、`encoding/protobuf`、`log/trace`、`net/dns`、`net/oauth2`（OIDC/JWKS、PKCE、授权流与令牌源）、`os/atomic`、`time/cron`（解析器与调度器）、`net/pool` TTL 淘汰、`net/smtp` MIME 编码及 `encoding/json` 竞技场编码器（`src/encoding/json/arena_encode.xu`）。
  - 将 `src/runtime/core/map.xu` SwissTable 探测升级为 **16 槽原生 SIMD**（ARM64 `NEON`、x86-64 `SSE2`，在 `--no-fp`/`--no-sse` 下自动回退标量 SWAR）与 **128-bit 折叠乘法**哈希。
  - 将 `src/strings/` 子串搜索升级为 **稀有字节对 SIMD 过滤**（`BYTE_FREQ_RANK` + 每轮 32B 向量扫描）+ **Two-Way $O(n)$** 兜底，`src/sort/` 升级为无分支 **BlockQuicksort（`pdqsort`）**，`src/index/suffixarray/mod.xu` 升级为 **$O(n)$ SA-IS 诱导排序**。
  - 在 `XU-CT-CONTRACT v1` 下优化 `src/crypto/cipher/gcm.xu`、`src/runtime/core/intrin.xu` 及各标准库热点路径，覆盖压缩（`flate`、`gzip`、`lz4`、`lzw`、`zstd`、`brotli`、`bzip2`）、密码学（`aes`、`chacha20`、`sha1`、`sha256`、`sha512`、`blake3`、`argon2`、`pbkdf2`、`mlkem`、`mldsa`、`sm3`、`sm4`）、编解码（`base64`、`hex`、`json`、`xml`、`xun`、`toml`、`yaml`、`csv`）、网络（`http`、`http2`、`websocket`、`x509`）、`runtime/pprof` 与图像编解码。
- **编译器优化器、代码生成与目标文件发射器**：
  - 合入 MIR 中端优化 R18–R31：多块内存 GVN、旋转 push-slice 融合、栈上竞技场提升、SWAR/子区间边界检查消除、不相交 DSE、64-bit 小端字节聚合宽加载合并（`src/xu/opt/opt_byte_gather.xu`）、满足 `QF_BV` 的仿射区间跳转线程化（`src/xu/opt/opt_jump_thread.xu`）、`>>> (err)` 冷路径外提（`src/xu/lower/lower_err.xu`、`src/xu/opt/opt_cfg.xu`）及 `TKIND_SWITCH` 活跃区间分裂（`src/xu/opt/opt_ra_split.xu`）。
  - 合入第 20–31 阶段 ARM64 NEON / ARMv8 加密指令、x64 AVX/BMI2/SSE4.2、RV32 与 Thumb 后端代码生成优化。
  - PE 重定位排序升级为 $O(N \log N)$ 堆排序（`src/xu/obj/pe.xu`），ELF 符号查找升级为开放寻址索引（`src/xu/obj/elf.xu`、`src/xu/obj/elf_dyn.xu`），Mach-O `__DATA` BSS 布局对齐 64 KiB 页尺寸（`src/xu/obj/macho.xu`），并将 Linux static-PIE 只读 `PT_LOAD #1` 设为完整页对齐只读段（`filesz == memsz == page`），消除 `qemu-user` 下 `PT_LOAD with non-writable bss` 报错。
- **运行时、网络、密码学、XuOS 与工具链修复**：
  - 扩展 XuOS v0.50–v0.57 POSIX/184–240 VFS/系统调用底座及零堆 NIST/RFC 密码原语（AEGIS-128L/256、TurboSHAKE/KT128/KT256/HopMAC、TupleHash/ParallelHash、AES-FF1/FF3-1、CTR_DRBG/Hash_DRBG/HMAC-DRBG、SP 800-108/56C/Ascon-CXOF128、RFC 9380/9180 KDF）。
  - 合入 HTTP 零拷贝请求交接（`core.string_take`）、连接级读写超时瘦身（`src/net/http/`）以及 Windows 持久 WSAPoll + 回环 UDP 唤醒 `EventSet`（`src/runtime/core/intrin_event_win.xu`、`src/net/poller/event_set.xu`）。
  - 修复 Darwin XACP `ENOBUFS` 背压与瞬态 TCP 写重试（`src/xacp/stdio.xu`）、`script` 软错误前端解析、`host_xuos` 除数非零守卫消除 `xu-lsp` `XUW02` 告警干扰，以及 `xu/rtabi` R5 与编译器文件行数契约合规。

## Xu 0.18.2

- **运行时全局槽位隔离（`G_MEDIUM_BYTES` 与 `G_FFI_CACHE` 冲突修复）**：
  - 将 `src/runtime/core/core.xu` 中的 `G_MEDIUM_BYTES` 从全局槽位 `13` 迁至 `166`，消除与 `src/runtime/core/ffi.xu` 中 `G_FFI_CACHE = 13` 的槽位冲突，避免释放中型缓冲（`>= 32 KiB`）后覆盖 FFI 符号缓存指针并在后续 `extern "C"` 调用时触发 `SIGSEGV`。
  - 在 `scripts/test_memory_safety.py` 新增跨平台回归用例 `R15_medium_freelist_ffi_slot_isolation`（覆盖 `opt` 与 `--no-opt`，`debug_free=False`）。

## Xu 0.18.1

`Xu 0.18.1` 替代未正式发布的 `0.18.0` 构建，包含下方列出的全部 `0.18.0` 特性及一项优化器边界检查健全性修复：

- **支配关系入口块健全性与边界检查保留**：
  - 修复 `block_dom`（`src/xu/opt/opt_loop.xu`）与 `licm_dom`（`src/xu/opt/opt_licm.xu`）在 `d != 0` 且 `target == 0` 时漏判入口块导致误返回 `true` 的缺陷，前置下标越界检查并补全 `TKIND_SWITCH` 后继遍历（`mir.switch_succs`）。
  - 消除嵌套循环通过 `version_inv_len_dom` 版本化且外层 `ver_guard` 并入 `bb0` 后（如 `XU_TASK_POLL=1` 下编译嵌套切片内核），`opt_post_ifconv_ver_bce` 误判支配关系并删除外层 `ver_guard` 边界检查的风险。
  - 在 `scripts/test_memory_safety.py` 新增跨平台回归用例 `R14_nested_ver_guard_bb0_task_poll_oob`（覆盖 `opt` 与 `--no-opt`）。

## Xu 0.18.0

- **破坏性变更 — `${name}` 字符串插值与纯 `$` 字面量**：
  - 字符串插值语法由 `$name` / `$$` 调整为 `${identifier}`（`src/xu/parser/parser.xu`、`src/xu/parser/expressions.xu`）。
  - 未紧跟 `{` 的 `$`（如 `$`、`$$`、`$1`、`$name`、`$(cmd)`、`CONOUT$`）现一律作为字面字符 `$` 保留；`\$` 仍可转义 `$`（`\${name}` 得到字面量 `${name}`），非法 `${...}` 将在解析期报错。
  - 原始反引号字符串、`const` 初始化器（`src/xu/parser/statements.xu`）、`match` 字符串模式与 `static_assert` 消息保持不插值语义。

- **借用检查精度、返回生命周期健全性与结构化诊断（`P0-1`、`P0-2`）**：
  - **路径敏感不相交字段借用与结构体引用字段重绑定**：在 `src/xu/borrow/path.xu` 新增 64 进制路径编码以支持同结构体不同字段的并发借用（`$&o.sub.x`、`$&o.sub.y`），在 `borrow_register_ref` 与 M162 字段重绑定路径按字段索引追踪结构体字面量引用借用（`src/xu/borrow/borrow.xu`、`src/xu/borrow/borrow_stmt.xu`），在 `borrow_hold_expr` 中按被调函数显式声明的 M156 返回生命周期过滤无关参数借用，并在 `src/xu/checker/scope_move.xu` 升级多引用参数 `expr_ref_origin` 溯源。
  - **引用载荷枚举与循环回边固定点借用分析（`P2-1`）**：支持 `Opt#&T` / `Opt#$&T` 引用载荷枚举返回与模式绑定（`src/xu/checker/`、`src/xu/parser/`），并在 `src/xu/borrow/loop.xu` 实现循环回边 Kleene 固定点与路径拓宽检查。
  - **结构化 JSON 诊断与错误码收口**：在 `src/xu/typeenv/diag_json.xu` 新增 `summary`、`related_spans`（含 `borrow_start`、`borrow_last_use`）、`notes` 与 `help` 字段，在 `src/xu/borrow/borrow.xu` 补充借用冲突时间线，并扩展所有权与语义错误分类（`XU020` / `XU099`）。

- **快编译开发档、Drop 引导缓冲复用与仿射重物质化（`P0-3`、`P1-3`）**：
  - **`--fast` / `XU_FAST_DEV=1` 快编译档**：新增单遍线性寄存器分配（`src/xu/codegen/regalloc_fast.xu`）、轻量中端 `opt.pm_run_fast`（`src/xu/opt/pipeline.xu`）及与常规构建隔离的 `fn_cache` 键（`src/xu/driver/`），支持 `xu run`、`xu build` 与 `xu test`。
  - **切片原地复用与仿射重物质化**：将 Perceus 启发式原地缓冲复用扩展至拥有型切片 `[]T`（`src/xu/opt/opt_drop_reuse.xu`），并在 `src/xu/codegen/regalloc_remat.xu` 新增 `base + imm` 仿射重物质化以缓解高寄存器压力循环溢出。

- **结构化并发、非拥有切片视图、编译期字段反射与 FFI 资源契约（`P1-1`、`P1-2`）**：
  - **`split_mut`（`[$]T`）、`xu.scope` 与 `sync.Shared#T`**：新增非拥有视图 `[$]T` 与零拷贝不相交可变切片拆分 `split_mut`、词法作用域结构化协程借用 `xu.scope { ... }` 以及 `src/sync/shared.xu` 不可变原子引用计数句柄（`src/xu/checker/concurrency.xu`、`src/xu/lower/lower_scope.xu`、`src/xu/lower/lower.xu`，并补全临时 `sync.Shared` 接收者及借用延迟释放）。
  - **编译期字段反射与 FFI 线性契约**：支持单态化期 `if const`、`for const`、`@fields(T)` 与类型安全字段访问原语（`field_get`、`field_get_mut`、`field_set`）及其无循环直线 MIR 展开（`src/xu/checker/comptime.xu`、`src/xu/borrow/comptime.xu`、`src/xu/lower/lower_comptime.xu`）；新增 `@acquire` / `@release` FFI 属性接入 `@obligation` 与 `xu cbind` C11 头属性生成（`src/xu/ffi/`、`src/xu/cbind/cbind.xu`）。

- **SMT 等价验证、XACP 协议增强与 CI 回归覆盖（`P2-2`）**：
  - **离线 Z3 MIR 验证器与优化器修复**：新增离线 `QF_BV` 等价验证器 `scripts/tools/mir_smt_verify.py`（核验 `--no-opt` 与默认 / `--fast` 等价性并校验候选程序无陷阱条件），修复 `opt_divc` 截断死指令链表及 `dc_propagate_temps` 中 `BIN_ADD`/`BIN_MUL` 未证明不溢出即标记非负导致的误编译（`src/xu/opt/opt_divc_slice.xu`、`src/xu/opt/opt_divc.xu`）。
  - **语言语义、降级与 Wasm 后端修复**：修复窄整数常量类型保持与回绕/类型不匹配检查（`src/xu/checker/const_eval.xu`）、`@arith(saturate)` `u32` 乘法跨越有符号位时的无符号钳位（`src/xu/lower/lower_arith.xu`）、`@noreturn` 正常返回检查（`src/xu/checker/fn_check.xu`）、`>>>` 块内控制流递归分析（`src/xu/checker/throw.xu`）、freestanding `wasm32` 移除 WASI 导入（`src/xu/driver/driver.xu`）以及 Wasm `f32`/`fsqrt` 指令发射（`src/xu/codegen/wasm_base.xu`）。
  - **标准库、LSP、结构化诊断与 `xu test` 修复**：补全 CSV 多字节 UTF-8 分隔符支持（`src/encoding/csv/mod.xu`）、修复 `unix_milli`/`unix_micro` 大年份乘法溢出（`src/time/mod.xu`）、为 `os.entries`、`os.dir_fs.read_dir` 与 `os.remove_all` 改用 NUL 分隔目录枚举以保留含换行符文件名（同时保持 `os.read_dir`/`os.listdir` 为 `\n` 分隔，`src/runtime/core/host_fs.xu`、`src/runtime/core/host_win.xu`、`src/os/mod.xu`）、同步流式 JSON `token()` 与 `decode_next()` 容器状态（`src/encoding/json/stream.xu`）、实现作用域敏感且跳过字符串/注释的 LSP 重命名（`src/cmd/lsp/main.xu`）、为 `--diag-format=json` 与常驻 `xu introspect --jsonl` 提供非致命词法/语法错误恢复（`src/xu/lexer/`、`src/xu/parser/`、`src/xu/driver/`），并接入 `xu test` 完整测试入口构建与执行（`src/xu/ast/program.xu`、`src/xu/driver/`）。
  - **XACP 控制协议与桌面打包**：新增非阻塞谓词等待 `ui.wait_for`（`src/xacp/wait.xu`）、面向 Windows 的纯 Xu 环形缓冲 `proc.output` / `xu xacp record` 回退（`src/xacp/output.xu`、`src/cmd/xacp/main.xu`）及 `--desktop --xacp [--xacp-port PORT]` 打包集成（`src/xu/driver/`、`src/cmd/desktop/`）。
  - **XuOS 运行时扩展、种子隔离与公开 v0.18 门禁**：扩展 XuOS 运行时原语（`src/runtime/core/`），将 XuOS `@naked` x64 内核按 `$xuos x64` / `$!xuos` / `$xuos !x64` 条件编译标签隔离（`src/runtime/core/host_xuos_naked_*.xu`、`src/xu/ffi/ffi.xu`、`src/xu/checker/checker.xu`）以恢复 `0.17.x` 种子直接自举 `0.18.0`，同步 `VERSION` 与各模块清单至 `0.18.0`，并新增公开 CI 回归门禁 `scripts/test_v018_features.py`（`make v018-test`、`.github/workflows/ci.yml`）。

## Xu 0.17.2

- **MIR 优化、SIMD 自动向量化与后端代码生成**：
  - **跳转表分发与频度加权寄存器分配**：新增有界循环跳转表分发降级及 ARM64/x64 跳转表代码生成、基于循环频度加权的寄存器分配与冷路径拆分放置（`src/xu/opt/`、`src/xu/codegen/`）。
  - **4x32 SIMD、`f64x2` SLP FMA 链与 128 位成对访存**：新增谓词化 4x32 SIMD 循环自动向量化、小向量辅助函数内联、4 字节聚合合并（byte gather combine）、ARM64 成对 128 位 `LDP`/`STP` 向量访存，以及面向并行窄整数转 `f64` FMA 链的 ARM64 NEON（`fmla.2d`）与 x64 SSE2/FMA3 `f64x2` SLP 向量化（`src/xu/opt/opt_loop_vec.xu`、`src/xu/opt/opt_slp.xu`、`src/xu/codegen/{arm64,x64}_vec32.xu`）。
  - **循环外提、窄化、GVN/LICM 与运行时快路径**：新增单调循环守卫外提（`src/xu/opt/opt_loop_full.xu`）、多阶段 Push 循环版本化、`divc` 魔数/切片与关系区间窄化、`gvn_compute_counted_push_lens` 同块常量长度跟踪（`src/xu/opt/opt_gvn_extra.xu`）、GVN/LICM/分支消除改进、SwissTable 每表缓存哈希种子（`M_SEED`）与 SWAR 空槽检测（`src/runtime/core/map.xu`），以及 HTTP 就绪态与分发快路径（`src/net/http/`）。
- **XuOS 运行时、代码生成与 32 位软浮点支持**：
  - 新增 `XexStartInfo` 快速单调/挂钟时钟与内核 RNG、直接 XuOS 系统调用（`src/runtime/core/host_xuos.xu`、`core.xu`、`host_fs.xu`、`host_proc.xu`、`sched.xu`），以及 ARM64/x64/ARM32 Thumb/RV32 XuOS 运行时桩（`src/xu/codegen/`）。
  - 在非 freestanding 目标的 32 位软浮点架构下补全 `softfloat.xu` 种子加载（`src/xu/checker/checker.xu`）。
- **标准库与图形/音频能力扩展**：
  - 新增 `audio/stream` 及 SDL 音频流后端（`src/audio/stream/mod.xu`、`src/internal/sdl/audio.xu`）、GPU 纹理数组与扩展采样器/渲染绑定（`src/gpu/`、`src/internal/sdl/render_ext.xu`）、`encoding/binary`、`ffi` 与 `os/mmap` 批量字节辅助接口（`src/encoding/binary/bytes.xu`、`src/ffi/mod.xu`、`src/os/mmap/mod.xu`）、扩展 `html` 命名实体支持（`src/html/mod.xu`）以及 `regexp` Unicode 属性与执行支持（`src/regexp/`）。
- **发布合规与常量时间审计验证**：
  - 在 `scripts/check_crypto_constant_time_codegen.py` 中识别常量时间 x64 `0xF7 /2`（`NOT`）与 `0xF7 /3`（`NEG`）指令，同时继续拒绝可变时间 `DIV`/`IDIV`（`0xF7 /6`、`/7`）。

## Xu 0.17.1

- **编译器吞吐、内存布局与标准库升级（`P0`–`P2`）**：
  - **紧凑 IR 与自适应并行代码生成**：将 `CodeBuffer` / `mc` / `obj` / `driver` 构建器迁移至 `[]u8`，将 `MInstr` 从 `88B` 压缩至 `72B`；在自适应并行代码生成（`-j <= 4`）中消除深拷贝并按流释放指令池，修复 Windows-x64 栈展开信息；非 `@repr("C")` 结构体按对齐度降序重排字段；惰性初始化 `MFn` 哈希/FFI 索引；优化 `SymTable` / `CoreLut` / `file_of` / `sval` 查询并新增双寄存器 error-union 返回 ABI（`opt_err_reg2`）。
  - **运行时、容器、字符串、`simd` 与硬件目标**：运行时分配器新增 `O(1)` `size_class_of`、将 `MEDIUM_LIMIT` 从 `8` 扩至 `32` 并支持批量 `free_owned_descs` 释放、Linux `try_mremap_big` 与默认 `TCP_NODELAY`；新增 `container/arena` 与 `container/soa`（含编译期结构体字段反射查询）；零分配 `strings` 迭代器/视图/缓冲与 SWAR 字节操作；向量化 `simd` 内核；新增 ESP32-P4 目标（`src/xu/target/chips/esp32_p4/`）及 `@arith` 降级支持。
- **后端寄存器分配、自动向量化与 FMA 调度**：
  - **优先级贪心寄存器分配**：新增带 ARM64 变址访存融合保持的优先级贪心寄存器分配器（`src/xu/codegen/regalloc*.xu`）。
  - **SIMD 自动向量化与 FMA 调度**：新增 ARM64 NEON `fmla.2d`/`fmls.2d` 与 `VF=4`/`VF=8` 128 位计数循环自动向量化（`src/xu/opt/opt_loop_vec.xu`）；在 `opt_slp.xu` 中启用 `MI_VSTORE128` 融合并禁止将单次使用的整型乘积打包进向量通道；实现基于关键路径深度的 FMA/MADD 选择（`opt_sink_mul_add`）。
- **MIR 循环、边界检查消除、窄化、除法与内联优化（Phases 1–8）**：
  - **外层 Unroll-and-Jam 与小循环展开**：新增 4 路外层循环 Unroll-and-Jam（`src/xu/opt/opt_loop_jam.xu`）、带内层循环与除法守卫的查表小循环完全展开（`src/xu/opt/opt_loop_p11.xu`）以及多 Push 循环预扩容（`src/xu/opt/opt_loop_push_slice.xu`、`src/xu/opt/opt_loop_full.xu`）。
  - **BCE、窄化、常量除法与常量折叠**：扩展二叉堆下沉/上浮 BCE（`src/xu/opt/opt_loop_heap_bce.xu`）、两级非缩放及前瞻 BCE（`src/xu/opt/opt_loop_bce.xu`）；扩展有符号/非负 `divc` 魔数乘法与 `< 2*d` 无分支 `MI_SELECT` 快路径（`src/xu/opt/opt_divc.xu`、`opt_divc_magic.xu`、`opt_divc_slice.xu`）；扩展跨过程 `[]u8` 窄化与只读常量切片折叠（`src/xu/opt/opt_local*.xu`）；放开有界小循环/panic 叶函数内联（`src/xu/opt/opt_inl*.xu`）与切片基址克隆消除（`src/xu/opt/opt_clone_elide.xu`）。
- **发布合规与验证修复**：
  - 按同包拆分超过 2000 行的编译器模块（`rv32_base*.xu`、`opt_divc*.xu`、`opt_local*.xu`）以通过 `scripts/check_compiler_layers.py`；在 `scripts/check_crypto_constant_time_codegen.py` 中补充识别 x64 `xchg`（`0x87`）指令；为 `scripts/test_debug_and_backtrace.py` 的探针函数补充 `@noinline`。

## Xu 0.17.0

- **编译器分层架构、代码生成演进（P0–P3）与并行代码生成**：
  - **强制 DAG 编译器分层与代码库模块化**：将编译器重构为显式 DAG 分层模块体系（`src/xu/{span,sym,token,rtabi,ast,lexer,parser,typeenv,types,borrow,checker,mir,lower,opt,mc,codegen,obj,driver}/`），新增函数级并行代码生成（`src/xu/driver/par_codegen.xu`），将编译器、标准库、运行时与 LSP 中全部超过 2000 行的文件拆分为同包模块，将 `Makefile` 拆分为 `mk/*.mk`，整理 `scripts/{bench,release,tests,tools}/`，并新增层级、等价性与编译器基准门禁（`scripts/check_compiler_layers.py`、`scripts/tools/equiv_oracle.py`、`scripts/bench/bench_compiler.py`）。
  - **证明驱动优化、线性资源义务、按需 Stub 裁剪与静态切面（P0–P3）**：新增证明驱动的守卫递推折叠（`src/xu/opt/opt_recurrence.xu`）、编译期 `@obligation` 线性资源履行检查（`src/xu/checker/scope_move.xu`）、按需裁剪 vec/atomic/symtab stub 与 8 后端 `validate_mir_target_constraints` 显式报错矩阵（`src/xu/driver/driver_build.xu`）、零开销静态 `@tap(enter, exit)` 切面钩子，以及基于结构体布局特化的 `encoding/json` 序列化路径（`src/xu/lower/lower_json_spec.xu`、`src/encoding/json/encode.xu`）。
- **诊断系统、静态分析与 `xu introspect` / `xu-lsp` 升级**：
  - **诊断错误码与错误矩阵**：新增注册诊断错误码体系（`XU001`–`XU099` / `XUW01`–`XUW99`）、机器可读 `xu check --diag-format=json` 输出以及错误矩阵生成器（`scripts/tools/generate_error_matrix.py`、`src/xu/typeenv/env.xu`、`src/xu/checker/`、`src/xu/driver/driver_cli.xu`）。
  - **调用图纯度、并发泛洪分析与 GVN ABI 守卫**：新增自底向上纯度与自顶向下单线程并发泛洪分析（`src/xu/checker/diag.xu`、`src/xu/opt/opt_gvn.xu`），并在纯调用 GVN 快速路径中增加 `.sret` 与非标量 ABI 写入守卫（`src/xu/opt/opt_gvn.xu`）。
  - **编译器前端 `xu introspect` 与 `xu-lsp` 升级**：新增 `xu introspect`（支持 `--hover`、`--def`、`--complete` 及常驻 `--jsonl` 模式，`src/xu/checker/typed_export.xu`、`src/xu/driver/driver_build.xu`），并将 `xu-lsp` 升级为接入 JSON 诊断及编译器语义悬停（保留源码注释文档）、跳转定义与补全（`src/cmd/lsp/`）。
- **XuOS 原生目标与安全/调试工具链**：
  - **XuOS 目标与运行时**：新增 `xuos-x64` / `xuos-arm64` 编译目标、`.xex` 可执行文件发射器（`src/xu/obj/xex.xu`）、XuCore VFS/`sleep`/`pread`/`pwrite`/`munmap` 系统调用（`src/runtime/core/host_xuos.xu`）及对应平台桩实现（`src/crypto/x509/system_xuos.xu`、`src/ui/host_open_xuos.xu`）。
  - **内存复用调试模式与 `@prototype` 发布门禁**：新增 `XU_DEBUG_FREE=reuse` 释放后复用风险调试模式（`src/runtime/core/core.xu`）以及模块级 `@prototype` 发布构建拦截门禁（`src/xu/parser/parser.xu`、`src/xu/ast/program.xu`、`src/xu/driver/driver.xu`）。
- **代码生成与标准库性能优化**：
  - **ARM64/x64 `f32` 浮点寄存器分配**：在 ARM64 与 x86-64 后端直接将 `f32` 值分配至浮点寄存器（`src/xu/codegen/regalloc.xu`、`src/xu/codegen/arm64_base*.xu`、`src/xu/codegen/x64_base*.xu`）。
  - **`net/http` `ServeMux` 前缀决策树预编译**：将 `ServeMux` 路由表预编译为段前缀决策树以加速路由分发（`src/net/http/mux.xu`）。

## Xu 0.16.8

- **GVN 过程间摘要持久化与 MIR 优化扩展**：
  - **`fn_cache` 持久化 GVN 调用摘要**：在 `fn_cache.xu`、`driver.xu` 与 `opt_gvn.xu` 中保存并压缩 `GvnFnSummary`（`gvn_summarize_call_effects_cached`、`gvn_extract_fn_summary`、`dfe_compact_gvn_summaries`），使启用函数缓存的构建仍能保留过程间副作用与无逃逸分析精度。
  - **窄化、`divc`、If-Conversion 与小循环完全展开**：扩展有界字节切片窄化与条件区间细化（`narrow_refine_cond_bounds`、`narrow_unscale_op`、`src/xu/mir/opt_local.xu`）、非负与除法强度削减（`opt_divc_fn_full`、`src/xu/mir/opt_divc.xu`）、共享存储/微三角形分支消除（`ifc_shared_store_arm_ok`、`ifc_arm_tiny_tri_ok`、`src/xu/mir/opt_ifconv.xu`）、带提前退出的小循环完全展开（`opt_full_unroll_small`、`src/xu/mir/opt_loop.xu`）以及单任务 DFE 特化路径（`opt_dfe_cfg`、`src/xu/mir/opt_dce.xu`）。
- **编译器正确性与发布溯源加固**：
  - **指令切片重分配与 M:N 调度入口修复**：在写回 `f.instrs[ii]` 前先求值 `narrow_unscale_op` 以消除插指扩容导致的悬空写入风险（`src/xu/mir/opt_local.xu`），并将 `_xu_runtime_core_sched_m0_entry` 与 `_xu_runtime_core_sched_worker_run` 加入 `inl_is_noinline_fn`（`src/xu/mir/opt_inl.xu`），确保类型化内联与 DFE 不会裁掉 M:N 多核调度入口。
  - **SDK 溯源元数据**：在 SDK `bundle.json` 中写入经校验的发布溯源元数据（`scripts/pack_release_bundle.py`、`scripts/verify_release_bundle.py`）。

## Xu 0.16.7

- **编译器、标准库与 CLI 工具的类型化只读 `const` 查找表优化**：
  - **只读 `const` 查找表降级与提升**：在 `const_eval.xu` 与 MIR `lower.xu`（`lower_const_fix_index_addr`、`collect_str_field_offs`）中完善类型化只读定长数组与字符串/结构体表支持，并将 `src/xu/`、标准库各模块及 `src/cmd/` 工具中的只读查找表统一提升为文件顶部 `UPPER_SNAKE_CASE` `const` 声明（`scripts/check_const_casing.py`）。
- **Regexp DFA、运行时及 MIR / 驱动优化**：
  - **Regexp DFA 与 Unicode 一致性**：新增 `regexp/dfa.xu`、Unicode 属性表、slab/切片快速路径以及降级与寄存器分配阶段的多项 SIMD/MIR 优化（`src/regexp/`、`src/runtime/core/`、`src/xu/mir/`、`src/xu/codegen/`）。
  - **标准库 AST / 函数缓存与内存安全回归加固**：新增标准库 AST 缓存（`ast_cache.xu`）、函数代码生成缓存（`fn_cache.xu`）、惰性检查与冷热 IPO 一致性，收紧限定方法调用检查（`src/xu/checker/method.xu`），新增 `scripts/memsafe_leak_audit_test.py`，并在包协议离线缓存测试中忽略编译器自身构建缓存文件（`scripts/test_package_protocol.py`）。

## Xu 0.16.6

- **MIR 降级与张量优化测试加固**：
  - **MIR 降级 `const_of` 重载槽位守卫**：在 `lower_addr`、`wants_clone`、`fresh_temp` 与 `transfer_safe` 中统一使用 `is_const_ref` 守卫，防止 `NK_CALL` / `NK_METHOD_CALL` / `NK_OR_CATCH` 等复用 `nconst` 槽位的节点越界访问 `const_tys`（`src/xu/mir/lower.xu`）。
  - **张量内核测试保持**：为 `scripts/test_tensor_opt.py` 中的 `fn kernel_*` 内核函数补充 `@noinline`，避免全局 DFE 消除独立内核后导致 MIR 检查缺失。

## Xu 0.16.5

- **只读 `const` 常量系统完善与表达式级临时对象延迟释放**：
  - **只读 `const` 类型声明与多态常量池**：parser、checker、MIR、`xu-doc` 与 8 字节对齐代码生成只读池完整支持显式类型标注、浮点/标量/字符串常量表达式、定长 `[N]T` 数组以及非联合/无 drop 常量结构体（`src/xu/parser/`、`src/xu/checker/`、`src/xu/mir/`、`src/xu/codegen/`、`src/cmd/doc/`）。
  - **表达式与块级临时对象延迟释放**：精确追踪借用、投影、方法接收者与 `foreach` 表达式产生的临时所有权，消除堆泄漏并避免双重释放或悬空引用（`src/xu/checker/`、`src/xu/mir/`）。
- **标准库 Phase 7 — Brotli、ESP32-C3 HAL 与调用栈剖析**：
  - **`compress/brotli`**：纯 Xu 实现 RFC 7932 Brotli 编解码器与流式 `StreamEncoder#W` / `StreamDecoder#R`（`src/compress/brotli/`）。
  - **`embedded/chips/esp32c3` / `runtime/pprof`**：RISC-V ESP32-C3 GPIO、IO_MUX、UART0 与 LEDC PWM HAL 驱动（`src/embedded/chips/esp32c3/`），以及确定性调用栈剖析器与 SVG FlameGraph 生成器（`src/runtime/pprof/`、`tests_stdlib_ext/test_phase7_brotli_pprof_esp32c3.xu`）。
- **常量时间与 CI / 发布门禁加固**：
  - **`crypto/subtle` `@noinline` / `@used` 与边界清理**：为 `crypto/subtle` `XU-CT-CONTRACT v1` 契约原语添加 `@noinline` 与 `@used`（`src/crypto/subtle/mod.xu`），防止调用点内联折叠、过程间特化与 DFE 改写或消除契约符号；通过 `inl_skip_entries` 统一驱动过程间优化跳过表（`src/xu/mir/opt_local.xu`、`src/xu/driver/driver.xu`），并在 DFE 下为 Windows PE unwind 探针函数保留独立栈帧（`scripts/test_windows_pe_unwind.py`）。

## Xu 0.16.4

- **标准库 Phase 6 — 后量子签名、HPKE、结构化编解码、文件系统与嵌入式 HAL**：
  - **`crypto/mldsa` / `crypto/hpke`**：NIST FIPS 204 ML-DSA-65 数字签名与 RFC 9180 HPKE（`src/crypto/mldsa/`、`src/crypto/hpke/`）。
  - **`encoding/cbor` / `encoding/yaml`**：RFC 8949 确定性 CBOR 与 YAML 1.2 Core Schema 编解码器（`src/encoding/cbor/`、`src/encoding/yaml/`）。
  - **`os/fsnotify`、`io/fs`、`testing`**：文件系统监听、`walk_dir` / `glob` 与 fuzz/bench 测试运行器，并完成 Phase 6 标准向量与完备性套件验证（`src/os/fsnotify/`、`src/io/fs/`、`src/testing/`）。
  - **`embedded/hal`**：芯片无关外设约束与事务封装（`src/embedded/hal/`）。
- **编译器、MIR 与寄存器分配优化（Wave 4–5）**：
  - **循环 BCE、规范 `.piv` 合并与缩放版本化**：循环 BCE 与版本化支持常量折叠切片长度；规范缩放不变量 `.piv` 合并解锁 stencil carry 转发；支持底测（`bottom_tested`）缩放仿射循环版本化、步长 16 强度削弱、移位/寻址重结合，以及含 panic 陷阱块的小循环全展开（`src/xu/mir/opt_loop.xu`、`src/xu/mir/opt_fold.xu`、`src/xu/mir/opt_addr.xu`）。
  - **过程间特化、零分配降级与 If-Conversion**：跨不逃逸标量局部变量的 demanded-bits 跟踪、旋转/菱形字节切片收窄、`__xu_vec_sum64 -> __xu_vec_sum8`、有界动态及局部零填充 reserve 降级为 `_xu_runtime_core_alloc`、过程间 `.sret`/统一常量实参/不可变引用常量字段传播、死分支感知内联、私有切片三角存储 if-conversion、GVN 同缓冲区分片不重叠与常量界传播，以及 64 位/可重物化常量溢出权重调整（`src/xu/mir/opt_local.xu`、`src/xu/mir/opt_gvn.xu`、`src/xu/mir/opt_ifconv.xu`、`src/xu/mir/opt_inl.xu`、`src/xu/mir/opt_licm.xu`、`src/xu/codegen/regalloc.xu`、`src/xu/driver/driver.xu`、`scripts/test_gap3_opt.py`、`scripts/test_p0_opt.py`）。
- **二进制体积裁剪、代码生成前全局 DFE 与 `XUSYMTB2` / `--strip`**：
  - 全编译单元代码生成前死函数消除（`mir.opt_dfe`）、单任务/无 FFI/无 XACP 路径特化与字符串表内联体积守卫（`src/xu/mir/opt_dce.xu`、`src/xu/mir/opt_inl.xu`、`src/xu/driver/driver.xu`）。
  - 全部 8 个代码生成后端接入 FNV-1a C 字符串字面量去重驻留，运行时回溯符号表升级为紧凑 `XUSYMTB2`（含共享下划线前缀字典），并新增 `xu build -s / --strip`（`src/xu/mc/code_buffer.xu`、`src/xu/codegen/`、`src/xu/driver/driver.xu`、`src/runtime/core/core.xu`）。
  - 去重 Unicode 大小写映射表并将 `unicode.is_space` 改为直接分支判断、压缩 `BUILTIN_PORTS_TABLE`、`strconv.atoi` 十进制快速路径、明文 HTTP 与 `crypto/tls` 解耦以及按系统守卫折叠原生 netpoll 回退分支（`src/unicode/`、`src/net/`、`src/strconv/`、`src/runtime/core/`）。
- **XACP v0.2.0-dev 与 CI 加固**：
  - `#xacp` 强制采用严格 XUN v0.2.0-dev `!f` 浮点 / `!b64` 二进制及控制字符线缆编码并加固 `xu xacp call`（`src/xacp/`、`src/cmd/xacp/`）；补充 `dev` PR CI 触发与 Fork 种子保存守卫（`.github/workflows/`）。

## Xu 0.16.3

- **OS 底座（阶段 0–3）— 用 Xu 编写裸机内核**：
  - **语言与工具链**：OS 属性、`@section` 自定义段、`@interrupt("machine" | "supervisor")` 中断处理与特权级返回、`cfg` 标签，以及带显式操作数的内联 `asm!` / `asm` 块（`src/xu/parser/ffi.xu`、`src/xu/parser/expressions.xu`、`src/xu/checker/expr.xu`、`src/xu/types/schema.xu`）；裸机目标的裸指针索引与算术，以及 freestanding 运行时钩子（`src/xu/checker/stmt.xu`、`src/xu/mir/lower.xu`）。
  - **内核库**：C-ABI 无字段枚举、ARM64 GICv3 SGI 与 distributor 访问、RISC-V 与通用缓存屏障（`cbo`）桩（`src/core/arch/gicv3_arm64.xu`、`src/core/arch/cbo_rv64.xu`）、ACPI SRAT/DMAR 表发现，以及 PCI MSI-X / BAR64 解码（`src/core/acpi/mod.xu`、`src/core/pci/mod.xu`）。
  - **健全性**：对齐与 GVN 屏障健全性修正，使内核代码路径保持优化器所依赖的保证（`src/xu/mir/opt_gvn.xu`、`src/xu/mir/opt_local.xu`）。
- **标准库 Phase 5 — 压缩、密码学、PKIX、Unicode 正则与图像编解码**：
  - **`compress/zstd`**：RFC 8878 压缩块编解码 —— 1-Stream / 4-Stream Huffman 字面量编解码、FSE 状态表（Predefined / RLE / FSE_Compressed / Repeat_Mode）序列解码、`rep[0..2]` 重复偏移状态机与跨块 `RingWindow` 滑动窗口；压缩等级 `0 / 1 / 3 / 9`，并提供流式 `StreamEncoder#W` / `StreamDecoder#R`，与系统 `zstd` CLI 双向零字节差异互操作验证（`src/compress/zstd/`）。
  - **`compress/bzip2`**：原生 Burrows–Wheeler 变换（16-bit 基数计数加循环倍增后缀排序，最坏 `O(N log N)`）、RLE1、MTF、双射 `RUNA`/`RUNB` 零游程编码，以及 17-bit 限长 2~6 表迭代 Canonical Huffman 编码与流级滚动 CRC-32；新增 `StreamEncoder#W`、`StreamDecoder#R`、`copy_stream` 与 `decompress_stream`，与系统 `/usr/bin/bzip2` 双向零字节差异对拍（`src/compress/bzip2/`）。
  - **`crypto/pbkdf2` / `crypto/password`**：为 SHA-1/SHA-256/SHA-384/SHA-512/SHA3-256/SM3 提供多哈希 Midstate 快速路径与泛型 `key_with_digests#H:Hash`；新增 `$pbkdf2-sha384$` 与 `$pbkdf2-sha512$` 密码哈希生成与常量时间校验（`src/crypto/pbkdf2/midstate.xu`、`src/crypto/password/`）。
  - **`crypto/x509/pkix`**：RFC 4514 / RFC 5280 编解码 —— `RDNSequence`、`AttributeTypeAndValue`、`AlgorithmIdentifier`、`Extension`、RFC 4514 字符串转义与解析，以及 UTF8String / PrintableString / IA5String / TeletexString / BMPString 的双向 DER 编解码；`crypto/x509` 的 DN 编解码与扩展封装收敛至 `pkix`，新增证书 `subject_rdns` / `issuer_rdns` / `extensions` 读取与自定义 `[]pkix.Extension` 签发接口（`src/crypto/x509/pkix/`）。
  - **`regexp` / `image`**：Unicode 属性类完整接入 PikeVM（`\p{...}` / `\P{...}`、POSIX 字符类、内联与局部作用域标志 `(?ims:...)`、非捕获组与命名捕获组、词边界、`{m,n}` 量词）；新增零循环依赖的 `image/codec` 统一 PNG / JPEG / GIF / BMP / WebP `decode`、`decode_config`、`encode` 分发器，底层为 `image.detect_format` 魔数识别（`src/regexp/`、`src/image/`）。
  - **清理**：`strconv`、`math/big`、`time`、`crypto/argon2`、`crypto/scrypt`、`image/*` 的全部 `possible division by zero` 静态告警清零，并加固自举与产品构建脚本（`src/`、`scripts/`）。
- **后量子与隐私友好密码学**：
  - **`crypto/ristretto255`**：RFC 9496 素数阶群，基于 10-limb GF(2^255-19)，零 `math/big` 分配；规范编码/解码、Elligator 2 双映射 `uniform_bytes`、`hash_to_element`、定形标量乘与 4-bit 窗口验证（`src/crypto/ristretto255/mod.xu`）。
  - **`crypto/ring`**：基于 ristretto255 的紧凑不可链接 SAG 与域隔离的 Scoped bLSAG，常量时间签名者索引查找、oblivious 环遍历，以及重复/身份成员拒绝（`src/crypto/ring/mod.xu`）。
  - **`crypto/mlkem` / `crypto/kem`**：NIST FIPS 203 ML-KEM-768 与 ML-KEM-1024（隐式拒绝），以及 X25519 + ML-KEM-768 混合后量子 KEM（`src/crypto/mlkem/mod.xu`、`src/crypto/kem/mod.xu`）。
  - **`crypto/subtle` / `crypto/sha3`**：无分支辅助函数按 `XU-CT-CONTRACT` v1 四函数集合同步，并新增 SHA3-384/512 与 SHAKE256 辅助函数（`src/crypto/subtle/`、`src/crypto/sha3/`）。
- **MIR 与代码生成优化（Wave 2–3）**：
  - **边界与 GVN**：`opt_gvn` 的局部与算术常量区间传播及切片元素边界（`src/xu/mir/opt_gvn.xu`）；`opt_divc` 跨不逃逸 int 切片与字节读取的非负性传播（`src/xu/mir/opt_divc.xu`）；`opt_loop` 在主检查位移下收紧支配版本化长度守卫，并将多切片 push reserve/fill 推广到结构体字段切片（`src/xu/mir/opt_loop.xu`）。
  - **循环与内联**：单调用点循环内联，以及带字节切片收窄的计数切片长度/元素边界（`src/xu/mir/opt_inl.xu`、`src/xu/mir/opt_local.xu`、`src/xu/driver/driver.xu`）。
  - **代码生成**：直接寄存器的无符号 `div`/`mod` 并消除冗余局部栈流量、SIB FP 载入折叠进 FMA、溢出临时量在内存中比较（`src/xu/codegen/x64_base.xu`）。
  - **运行时**：小通道环内联并引入 per-M 通道空闲链表、Windows 上非阻塞 `connect` 配合 netpoller/`select`，以及 `compress/lzw` 紧凑小输入 LSB-8 快速路径（`src/runtime/core/chan.xu`、`src/runtime/core/host_win.xu`、`src/net/runtime.xu`、`src/compress/lzw/mod.xu`）。
- **正确性与自举加固**：
  - 计数 push 长度 DP 放松为跨内层循环回边的定点算法，修复 Wave 3 回归（`src/xu/mir/lower.xu`）。
  - 环分析中区分别名的模块调用与接收者调用，消除 checker 与风险分析器的误报（`src/xu/checker/checker.xu`、`src/xu/risks/risks.xu`）。
  - 删除破坏自举链路的重复 `string_reserve` 定义（`src/runtime/core/core.xu`）。
- **UI 加固 — 密钥输入的渲染与复制**：
  - `secret_input` 现在启用 password 模式，屏幕渲染由明文改为掩码，并禁用复制其内容；XACP 的 `RAW` 权限仍按协议取回明文文本（`src/ui/widgets/screen_controls.xu`、`src/ui/widgets/screen_password.xu`）。
- **仓库布局 — companion examples 扁平化**：
  - `xulang-org/examples` 仓库扁平化（移除 `examples/` 前缀），并接收从核心仓库迁入的 `baremetal`、`esp32`、`llm_engine`、`phone` 与 `xacp` 示例；核心仓库不再携带 `examples/` 目录。companion 解析同时兼容扁平布局与旧布局（`scripts/companion_repos.py`）。

## Xu 0.16.2

- **编译器、MIR、代码生成与运行时优化批次（阶段 1–6）**：
  - **运行时与标准库**：MIR lowering 中的循环内切片赋值容量复用与空切片容量提升（`src/xu/mir/lower.xu`、`lower_chan.xu`、`lower_fnval.xu`）；`compress/lzw` 栈数组与 `string_reserve`（`src/compress/lzw/mod.xu`、`src/strings/storage.xu`）；512 字节 `copy_mem`/`zero_mem` 运行时调用阈值与 Tiny 栈默认值（`src/runtime/core/core.xu`）；Windows AFD/IOCP netpoller 与 M:N `os/signal` 唤醒联动（`host_win.xu`、`sched_netpoll.xu`）。
  - **代码生成**：`x86-64-v3`（`VEX`/`AVX2`/`FMA3`/`BMI2`）支持（`src/xu/codegen/x64_base.xu`、`bits.xu`）；ARM64 `fcmp dN, #0.0` 与溢出 FP `MI_SELECT` → `fcsel`（`arm64_base.xu`）；Wu-Larus 循环提前退出与回边布局（`arm64_base.xu`、`opt_cfg.xu`）；SLP `MI_VEXTRACT` 与 FP 寄存器分配提示（`regalloc.xu`、`opt_slp.xu`）。
  - **MIR 优化 Pass**：`opt_fold` 2 的幂 `FDIV` 与 FP 乘加下沉；`opt_addr` 索引指针重结合及 pair 数量守卫；批量切片追加循环版本化（`1B -> 8B` 并内联 `need > cap0` 快路径）与 if-conversion 之后的 push-loop Pass；GVN 嵌套 push-slice 长度事实；广义 if-conversion（嵌套 select 纯分支预算、多 select 与 FP 比较下沉、同地址指针存储菱形）及 GVN 之后的 `opt_ifconv_with` 重跑；`version_loop` / `clone_loop` 中条件感知的 BCE 上界（`hi_off`）钳制与常量索引 BCE；IV 常量替换全展开（最多 `trip=16` 并折叠 IV 分支）、等常量多前驱初始化与展开后 DSE 之前的 GVN；无环多主 `version_inv_len_dom` 与被覆盖的内层 `ver_guard` 消除（`src/xu/mir/opt_loop.xu`、`src/xu/driver/driver.xu`）。
- **编译器正确性 — GVN 对逃逸栈槽的别名分析**：
  - 跟踪地址发生逃逸（被传给调用、被间接写入或被取地址）的局部变量，并将 GVN 的栈槽不重叠推断与切片头事实限制在从不逃逸的栈槽上，避免 backing buffer 写入可能命中该栈槽自身时错误消除仍然有效的 load。
  - 修复一处 `x86-64` 误编译：它导致 `#crypto/ecdh` 的 X25519 握手报 `crypto/ecdh: bad input point`，并使 "Native macOS Intel SDK and platform seeds" 门禁失败（`src/xu/mir/opt_gvn.xu`）。

## Xu 0.16.1

- **运行时（`os/signal`）— 修复 M:N 多核调度器信号投递与优雅停机可靠性**：
  - 将 macOS `kqueue` 与 Linux `signalfd4` 的 `G_SIGNAL_EVENT` 持久化注册到 M:N `netpoll`（`NP_FD` 哨兵 `-2`），并在持有 `NP_POLLING` 互斥状态但释放 `NP_LOCK` 后排空 `rt_signal_poll(0)`（PR #320）。
  - 通过 `G_SIGNAL_ACTIVE_MASK` 实现无锁 `rt_signal_has_waiters()` 与 `netpoll_has_mt_sources(s)`，在无 socket/定时器等待者时也能及时响应系统信号，并在 `task_drain()` / `sched_stop_mt_and_join()` 时通过 `netpoll_wake(s)` 立即唤醒退出（PR #320）。
  - 在 Linux 平台通过 `MT_M_SIG_MASK` 与 `signal_sync_mt_after_hook` 跨 `sched_worker_run`、`sched_m_loop` 及 `task_poll` 同步所有工作线程的 `rt_sigprocmask`，补全 Windows/fallback `sched_poll_waiters_mt_fallback` 信号轮询，并在 `chan_close` 后刷新信号监听（PR #320）。
  - 在 `scripts/test_mn_scheduler.py` 与 `scripts/test_signal_step.py` 中补充 M:N 及 POSIX ST/MT 真实 `SIGTERM` 端到端与排空退出回归测试（PR #320）。

## Xu 0.16.0

- **破坏性语法变更 — 强制顶层 `const` 声明置于文件顶部**：
  - 在解析器中强制要求模块级 `const` 声明必须位于 `fn`、`struct`、`enum`、`interface`、`impl` 及模块级 `let` 声明之前，提供明确诊断提示、更新 `xu-lsp`、新增 `scripts/check_const_placement.py` 检查并同步完成伴随仓库（`xulang-org/packages`）迁移（PR #319）。
- **编译器、MIR 与运行时性能优化（Batches Q–T）**：
  - 引入无锁 MPMC 通道环形队列、ARM64 30 个浮点寄存器分配与 FP 溢出支持、扇出评分循环提升、模块化独立 M:N 调度器（无锁 `runq`/`gfree` 与常驻 netpoller）、Stage-3 M:N I/O 与唤醒/窃取调优（PR #313），以及 Windows 1 MiB 保护栈缓存上限控制。
  - 新增 SLP 多用 DAG 向量化与前向链攀爬、底测循环 BCE 与参数切片作用域 LICM/BCE、冷 `push` 循环辅助函数内联及 `opt_ptr_sr` 别名收敛加固（PR #315）；修复多线程定时器休眠、BCE GVN 与 `xuobj` 重定位问题（PR #314），隔离 FFI GOT 偏移（`2048 -> 2560`），并补齐 Loong64/RV64A 原子操作、POSIX `kqueue`/`signalfd` 信号及加盐 Map 哈希。
- **媒体、SIMD、零拷贝 Span 与无头 GPU 计算（U3–U11）**：
  - 新增 NEON/SSE2 SIMD 原语、零拷贝 `#span`、媒体管线组件与无头 GPU 计算支持（PR #309）。
- **嵌入式 ESP32 与 ESP32-C3（RV32）支持**：
  - 为 ESP32/ESP32-C3 新增 ELF32 `ET_REL` `--emit-obj` 目标文件输出、`c_call6`、`rom_callback` 与裸机堆计数器；扩展 `examples/esp32/idf_cyd` 支持 ESP32-C3 目标、Kconfig 面板接线、窄屏 UI 布局与 NFC NDEF 工具（PR #317），并新增 `examples/esp32/xu_flipper` ESP32-C3 示例项目（PR #318）。
- **独立裸机 `#core` 与内核代码生成**：
  - 新增 x86-64 裸机基线、ARM64/RV64 SMP 与 EL0/U-mode 陷阱跳板、RV64 嵌套陷阱、ARM64/RV64 浮点陷阱保存与 `--no-fp` 向量指令门控；完善 `#core/nvme`、`#core/ahci`、`#core/rtc`、`#core/xhci`、VirtIO-GPU 2D、`VirtioPciRng`、ECAM MSI-X、FAT32/ext2（含二次间接块）/USTAR tar 及 TCP 服务端/RST/重传/DNS 支持。
- **标准库安全加固、`#flag` 扩展与文档**：
  - 全面加固并优化 `#crypto`（TLS/X.509/GMTLS/JWT/RSA/Ed25519/SM9/SHA3/Poly1305/GCM/PBKDF2）、`#net`/`#http`/`#http2`/`#sql`、`#encoding`/`#compress`/`#archive`/`#image`/`#regexp`/`#text`（解压炸弹与 ReDoS 防护、高速浮点/JSON/PNG/JPEG/CRC）、`#os`/`#sync`/`#timer`/`#math`/`#tensor`、`#core`/`#embedded`/`#gpu`/`#ui`（WebView XSS、字体排版与 `ByteBuilder` 缓冲区预留）及 XACP XUN v0.2.0-dev 冒烟测试（PR #310、PR #316）。
  - 为 `#flag` 新增 `allow_unknown`、冒号回退、可重复字符串列表、有序事件与 `parse_from`（PR #312），并在多语言 `README*.md` 中补充学术论文参考与致谢章节。
- **平台与升级**：请一起更新编译器、标准库与 SDK 工具；若业务代码中存在位于 `fn`/`struct`/`enum`/`interface`/`impl` 或模块级 `let` 之后的顶层 `const` 声明，请将其移至文件顶部。另见[英文发行说明](https://github.com/xulang-org/xu/blob/v0.16.0/RELEASES.md#xu-0160)。

## Xu 0.15.0

- **破坏性语法变更 — 正式移除旧版 `or` 错误处理语法**：
  - 从词法关键字与 LSP 高亮/关键字表中移除 `or`（释放 `or` 为普通标识符），并在解析器中彻底禁用同行的 `or (err) { }` / `or >>` 旧写法，输出明确的迁移诊断提示至 `>>> (err) { }` / `>>>`（抛出错误统一使用 `>> expr`）（PR #306）。
  - 同步完成自举编译器、CLI 工具链、格式化器、标准库、全部多语言 `README.*.md`（PR #308）及伴随仓库（`packages`、`examples`、`vscode-xu`）的迁移。
- **编译器、MIR、代码生成与运行时优化（Batches A–P）**：
  - 集成面向 x86-64 与 ARM64 的系统性优化：过程间 ModRef 别名收敛、冷调用与 `.okp` 内联、`multi-push` 容量预留、完全循环展开、相关性/正数除法/堆边界检查消除（BCE）、ARM64 LFTR/后变址/NZCV 复用、x86-64 SSE2 `mem_copy`/`mem_zero`/Hex 解码/SHA-NI/浮点内存操作/`MULH`/双地址寄存器分配/`cmov`/`fcmp-jcc`、内联原子与 TLS 访问，以及 MIR 校验器（PR #307）。
  - 修复 M:N 调度器 `EventSet` 排空活锁，优化有界通道快路径，增加 M 缓存行隔离并扩展 NEON/SSE2 字符串原语（PR #307）。
- **v1.0 就绪度、工具链与诊断门禁**：
  - 新增符号化 panic 调用栈回溯、DWARF 复合类型信息生成、增强版 `xu-lsp`（工作区符号搜索及含旧 `or` 一键转 `>>>` 的 Code Action 修复）、编译器差分模糊测试门禁（`scripts/test_compiler_diff_fuzz.py`）、v1.0 语言一致性门禁（`scripts/test_conformance_v1.py`）并更新 `SECURITY.md` 与 `STABILITY.md`（PR #307）。
- **标准库（`#encoding/xun`）**：
  - 引入零切片 Span Arena 解析器、高速编码器并对齐 XUN v0.2.0-dev 规范（PR #305）。
- **独立裸机与操作系统内核原语（`#core`）**：
  - 新增 `#core/mmu`、`#core/backtrace`、`#core/net`（VirtIO PCI-Net、DHCP/TCP）、`#core/disk`、`#core/sync`（`Semaphore`）、GICv3、PSCI/SBI、`#core/elf` 的 PIE/RELRO 辅助与 `#core/pci` 的 BAR 大小/MSI-X 解析，并全面扩展 `mem`/`crc`/`ds`/`alloc`/`fdt`/`uart`/`uefi`。
  - 按芯片特性门控 x86-64/ARM64 `popcnt`/加密指令，修复 ARM64 `sti`，新增 ARM64 与 RV64 MMU+IRQ 裸机示例。
- **平台与升级**：请一起更新编译器、标准库与 SDK 工具；若业务代码仍残留旧版 `or (err) { }` 或 `or >>`，请统一迁移为 `>>> (err) { }` / `>>>`（抛出错误使用 `>> expr`）。另见[英文发行说明](https://github.com/xulang-org/xu/blob/v0.15.0/RELEASES.md#xu-0150)。

## Xu 0.14.4

- **运行时与多核调度器**：
  - 在 Linux 与 macOS 上默认启用多核 M:N 协程调度器（`#sync/pool`），配套每工作线程分配缓存、线程安全的堆/FFI/信号/I/O 同步锁，以及跨 `arm64`、`x64` 与 Windows 的系统线程/TLS/双返回值系统调用存根（PR #303）。
  - 修复 macOS `SYS_SYSCALL_R1`（`nr -14`）在 `x64` 与 `arm64` 存根中未清零第三个系统调用参数寄存器（`rdx`/`x2`）的问题，避免 `gettimeofday` 等双返回值系统调用触发 X.509 证书有效期校验异常。
  - 将 Windows M:N 工作线程 `CreateThread` 的初始栈提交大小设为 `G0_STACK`（64 KiB）并保留 PE 默认 16 MiB 保留空间，避免每个工作线程按 `SizeOfStackCommit` 预提交 4 MiB 私有内存。
  - 为 M:N 调度器的 `task_drain()` 补充 `task_yield()` 休眠统计（`PARK_DRAIN_YIELD`），使在 `main` 返回后仅等待外部定时器或 I/O 的后台任务可干净退出，同时不影响活跃 I/O 互助任务与 `task_poll()` 计算循环。
- **UI 组件与焦点语义**：
  - 为 `#ui/widgets` 非文本控件（`Button`、`Tabs`、`Select`、`ListBox`、`Slider`、`Stepper`、`Scroll` 及复合包装控件）引入 `:focus-visible`（`is_focus_visible()`）语义以区分指针与键盘 `ROUTE_FOCUS`，修复分段 `Tabs` 双焦点框问题并统一 `button`/`checkbox` 的 `focus_inset`（PR #304）。
- **平台与升级**：请一起更新编译器、标准库和 SDK 工具。另见[英文发行说明](https://github.com/xulang-org/xu/blob/v0.14.4/RELEASES.md#xu-0144)。

## Xu 0.14.3

- **语言与错误处理语法**：
  - 全面更新编译器、CLI 工具、标准库、示例与测试集的错误处理语法：使用 `>>` 抛出错误，使用 `>>>` 与 `>>> (err) { }` 进行错误传播与捕获处理，并在解析器中完善三重泛型闭合 `>>>` 消歧。
- **编译器优化、多错误诊断与后端对齐**：
  - 合并 Phase 5–7 通用优化：单调用点内联、单块与递减计数循环展开、面向 `div`/`mod`/受护减法的非负 GVN 值域传播、规范偏移标量提升、冷调用常量外提、ARM64 `CCMP`/`CCMN` 分支融合与移位加常量乘法，以及 x86-64 常量乘法/`imul`/`madd` 对齐。
  - 全面标准化与加固各平台二进制格式：Windows PE32+ W^X 严格分节（`.text` RX、`.rdata` R、`.data` RW）、`.reloc` 基址重定位、PE Load Config / Security Cookie 及 `windows-arm64` / `windows-x64` `.pdata`/`.xdata` 系统栈展开表；Linux ELF32/ELF64（`linux-x64`、`linux-arm64`、`linux-riscv64`、`linux-loongarch64`、`linux-riscv32`）严格 W^X、`ET_DYN` PIE、Full RELRO（`DF_BIND_NOW`）、`.note.gnu.build-id`、Intel CET IBT（`endbr64`）、CFI 栈展开与节头表；macOS Mach-O 标准化（`__DATA_CONST`、`LC_UUID`、`LC_BUILD_VERSION` 及发布/调试全模式内建 `LC_CODE_SIGNATURE`）；同步加固 COFF/ELF/Mach-O `.xuobj` 转换与 WASM，修复 3 个 x86-64 张量存根缺陷与 Windows 测试清理稳定性问题。
  - 实现编译器跨声明/跨函数多错误与借用恢复（上限 `MAX_DIAG_ERRORS = 25`，通过 `ERROR_TY`/`fn_failed()` 抑制单函数内级联误报），并新增 `scripts/test_checker_multi_error.py` 回归测试。
- **运行时、并发、OS 原语与标准库**：
  - 新增 `@interrupt`、`@weak`、`@naked`、`extern static`、严格 `--no-sse`、`--stack-size`、可重定位 DWARF、`x64-uefi` 与 `arm64-uefi`、参数化 x64 内联汇编、`arm64`/`rv64` 内联汇编操作数、`#core/acpi`、`#core/fdt`、`#core/pci`、`#core/uefi`、VirtIO 1.0 Modern MMIO、HPET、UEFI MemMap 以及内置 Mach-O Ad-hoc 签名。
  - 新增线程安全堆/FFI 锁、Linux/macOS M:N 多核协程调度器（`#sync/pool`）以及硬件原子内建指令，同时修复 `resize_zero` 堆清零与 `net/poller` 唤醒调度问题。
- **AI 推理、张量、UI、诊断工具与嵌入式**：
  - 扩展 `#tensor` 与 `examples/llm_engine`：支持 `Q4_K`/`Q6_K`/`Q4_1`/`Q5_1`/`Q2_K`/`Q3_K`/`Q5_0` 量化内核、`M=12` GEMM、分页 SIMD 注意力、`--threads N` 多线程推理、训练反向算子、GBNF Trie/Schema 与 `mmproj.gguf` VLM 视觉模型。
  - 增强 `#ui/widgets`：涵盖响应式布局、样式类、FLIP 动画、拖拽、快捷键、焦点域及第 12–14 轮生产力、虚拟列表、表单、Shell 与检查器能力（`screen_aria`、`screen_virtual`、`screen_forms`、`screen_commands`、`screen_canvas_tools` 等）。
  - 强化 `xu doctor` 对 SDK、桌面端与移动端环境的诊断能力，实施 `#ui/phone` 与 `xu phone` P0–P3 移动端运行时/网络/输入法/控件/CLI 与资源包加固，并更新 ESP32 BLE HID 与 ESP-IDF CYD 支持。
- **发布与种子自举策略**：
  - 改造 CI 与发布脚本（`release.yml`、`restore_product_seed.py`），使每次正式发布强制自动选用上一正式发布版本作为自举种子（而非静态版本号或缓存），并提供从 `v0.14.2` 升级所需的一次性 `>>>` 语法与运行时原子原语桥接（`seed_error_syntax_bridge.py`）。
- **平台与升级**：请一起更新编译器、标准库和 SDK 工具。另见[英文发行说明](https://github.com/xulang-org/xu/blob/v0.14.3/RELEASES.md#xu-0143)。

## Xu 0.14.2

- **编译器优化、自动向量化与代码布局**：
  - **128-bit 基本块内 SLP 自动向量化**（`opt_slp`，可通过 `XU_NO_SLP=1` 关闭）：将循环展开后的同构数组访存/算术树及 4 路关联整数归约打包为 128 位 SIMD 指令，分别面向 ARM64 NEON（`LDUR`/`LDR Q`、`.2D`/`.16B`、`ADDP`）与基线 x86-64 SSE2（`movupd`、`addpd`/`subpd`/`mulpd`/`divpd`、`paddq`、`punpck*`），配合非逃逸 `MI_ADDR` 别名分析并严格保持 IEEE-754 从左到右计算语义。
  - **Ext-TSP 基本块布局与相关跳跃线程化**：在 `opt_cfg` 中以 Wu–Larus 静态边权与 `cfg_exttsp_hot_order` 链合并取代原贪心 trace，并结合循环旋转改善指令局部性；新增基于支配树与符号值域的相关跳跃线程化（`opt_jump_thread`，可通过 `XU_NO_JT=1` 关闭）。
  - **寄存器分配与循环/标量流水线升级**：在线性扫描寄存器分配（`regalloc`）中引入空洞复用、Ball–Larus 调用点权重、冷调用优先 Caller-Save 以及常量/`MI_ADDR` 零溢出槽重物化；进一步增强 GVN 跨调用复用、作用域互斥 LICM 外提与标量提升、多因子循环展开、SROA（`opt_sroa`）、`float64_bits`/`float64_from_bits` MIR 降级与 ARM64 `f64` 变址移位发射。
- **运行时与标准库**：
  - 将运行时哈希表（`core/map`）重构为紧凑型 SwissTable 8 槽 SWAR（`CTRL_LANE_MUL`）分组探测结构（7/8 负载因子），并同步优化 `core/chan`、`compress/lzw` 与 `core/intrin` 机器字扫描路径。
- **裸机、内核与 `#core` 原语**：
  - 新增 `usize`/`isize`、紧缩/联合/位域 C 结构体、无宿主静态段（`.bss`/`.data`/`.rodata`/`@section`/`@align`/`@export`）、`[CONST]T`、`sizeof`/`alignof`/`offsetof`、通用常量求值、`static_assert`、`@noreturn`、`@panic_handler`、原子/中断/`GDT`/`IDT`/CR/MSR/端口 I/O/`cpuid`/`syscall4` 内建原语，以及面向 `x64-none`、`arm64-none`、`riscv64-none` 的多节 ELF `ET_EXEC`/`ET_REL`（`.rela.<sec>`）输出。
  - 新增 `#core/addr`、`#core/ds`、`#core/elf`、`#core/fmt`、`#core/mmio`，并扩展 `#core/arch`、`#core/alloc`、`#core/mem`、`#core/sync`、`#core/virtio`（含多扇区 `virtio-blk` 读取）。
- **AI 推理、张量与现代 GPU**：
  - 新增低精度张量存储与推理支持（`src/tensor`：`float`、`quant`、`view`）以及 P4K4 有符号 Q4/Q8 内核、`M=12` GEMM 与分页 SIMD 注意力内核（`src/xu/mir/ai`）。
  - 扩展 GPU/SDL 现代资源接口（`R32_UINT`、MRT `begin_render_targets`、存储纹理/缓冲绑定、间接绘制/派发），并为 `#ui/widgets` 新增无宿主 `Screen`/`Context` 支持以及 `TreeView` 多选与光标跟踪修复。
- **平台与升级**：请一起更新编译器、标准库和 SDK 工具。另见[英文发行说明](https://github.com/xulang-org/xu/blob/v0.14.2/RELEASES.md#xu-0142)。

## Xu 0.14.1

- **AI 推理**。纯 Xu LLM 示例将 GGUF Q4_0 和 Q8_0 权重转换为内部 P4K4 布局，用于分组矩阵向量乘和矩阵乘内核。分页 KV 缓存支持批量预填充和逐 token 解码。示例可加载 F32 Safetensors 以及受支持的 Llama、Qwen2 架构 GGUF 模型。
- **编译器**。可选的张量融合识别分页注意力打分、缩放 softmax 和 value 向量累加，根据目标选择可用的标量或 SIMD 内核。优化器继续改进循环不变量外提、循环展开、跨直接调用的全局值编号、寄存器合并及原生代码生成。
- **运行时与标准库**。短字符串操作使用更快的路径，X25519 和模幂使用优化后的算术，TLS 1.3 支持更多握手组合，JSON 解析器增加节点数量检查。
- **平台与升级**。macOS SDK 二进制和独立安装器附带 Ad-hoc 签名。 CLI 会为 Apple Silicon 本机运行和测试生成的临时程序签名。请一起更新编译器、标准库和 SDK 工具。GGUF 文件沿用原有格式，加载时在内存中完成权重打包。参见[版本发布文章](https://xulang.org/zh/blog/xu-0-14-1)和[英文发行说明](https://github.com/xulang-org/xu/blob/v0.14.1/RELEASES.md#xu-0141)。

## Xu 0.14.0

- **操作系统内核与裸机开发支持 (Freestanding & #core)**：
  - 新增无宿主运行环境配置：源码级 `$freestanding`、`xu.xun`（`profile: freestanding`）及命令行 `--profile=freestanding` / `--no-std`，阻断宿主 syscall、调度器与 libc 依赖。
  - 严格受控的底层硬件契约：引入裸指针 `*raw T` 与 `unsafe { ... }` 隔离块，提供 `volatile_read` / `volatile_write` 易失访存屏障，支持 `@repr("C", align: N)` 任意对齐与 `@repr("C", packed)` 紧凑结构体。
  - 交付纯静态无依赖核心库 `#core`：包含 `#core/arch`（CPU 中断、控制寄存器、8259A PIC、8254 PIT、IDT 门）、`#core/mem`（零分配内存原语）、`#core/alloc`（可插拔 `GlobalAlloc` 分配器契约）、`#core/sync`（中断安全自旋锁与 RAII 自动恢复守卫 `IrqSpinlock`/`Spinlock`）、`#core/task`（跨架构 192 字节原子上下文切换、`TrapFrame` 异常快照与系统调用入口）、`#core/virtio`（VirtIO MMIO 驱动、块设备与网络设备）。
  - 脚手架与工程化支持：新增 `xu init --baremetal <name>` 与 `xu new --baremetal <name>`，自动生成跨架构内核工程、链接脚本与 Makefile，编译产物仅 1.9 KB ~ 2.4 KB。
- **高级编译器与内存优化**：
  - GVN 可跨直接调用链复用载入，前提是整条调用链只读内存或写入各自的栈帧；递归环、间接调用和缺少可分析函数体的调用仍按可能写入保守处理。
  - GVN 可跨同一基址上字节区间不相交的写入复用载入，覆盖常量下标的切片元素写入。
  - 对每处可能写入均可映射到未被改写的入参及其固定字节区间的无环直接调用链，GVN 可跨调用复用不相交的加载。
  - 控制流汇合时，若所有传入路径的内存版本均与直接支配块的出口一致，GVN 可保留支配块上的载入事实。
  - 一次性读取并索引 PGO 性能剖析文件，支持制表符分隔基本块计数并精准定位数据错误行；PGO 函数重排保留 DWARF 调试信息范围与源码位置。
  - ARM64 与 x64 矩阵循环采用常规类型化降级；实验性 GEMM 改写在完善边界与依赖检查期间保持停用。
  - 构建时支持设置 `XU_TASK_POLL=1`，在主模块 `while` 与整数范围循环中启用协作式调度轮询（每 65,536 次循环回边轮询一次）。
- **安装器、工具链与平台健全性**：
  - 原生 Setup 安装向导严格采用纯英文字符集（ASCII），消除跨终端语言环境与编码差异导致的乱码或中断。
  - 安装流程自动为 macOS arm64 未签名工具链组件与执行产物实施 Ad-hoc 签名（`codesign --force --deep --sign -`），杜绝 Apple Silicon 上的 Gatekeeper 拦截与进程强杀。
- 升级时请一起更新编译器、标准库和 SDK 工具。

## Xu 0.13.3

- **所有权感知底层优化与别名消歧**：
  - 将借用检查排他性与独立所有权域（`scope_id`）贯穿透传至 SSA 内存读写指令。
  - 实现基于作用域互斥的循环不变量外提（`opt_licm`），当循环体内存储与载入属于互斥作用域时，允许安全外提载入指令。
  - GVN 单调全局 Epoch 健全性加固，消除跨别名写可能转发陈旧值的隐患。
- **微秒级调度与协程调用图有界栈分析**：
  - 增加静态跨过程调用图栈界分析，针对无递归/外部调用且深度 $\le 12$ KB 的轻量协程安全走 16KB 紧凑栈池（`task_spawn_tiny`），实现零系统调用回收。
  - 运行时就绪队列引入 `S_AFFINITY` L1/L2 缓存亲和唤醒槽，大幅降低长尾抖动与上下文切换损耗。
  - 严格保持桌面平台标准任务 1MB 虚拟保护栈及 8 任务空闲缓存池契约。
- **通道通信消除与零拷贝对接**：
  - 静态消除局部 1:1 SPSC 通道（`opt_chan_elide`），将通道分配、收发与释放转化为直接 SSA 寄存器移动。
  - 未消除无缓冲区通道实现直接栈-栈零拷贝交付（`C_RDST`、`C_DIRECT`）。
- **MEMOIR 矩阵分块向量化与局部 SROA 标量化**：
  - 局部聚合体全自动标量化拆解（`opt_sroa`），彻底消除结构体内部填充空洞。
  - GEMM 3 级循环分块（Tile）微内核转换与硬件原生向量化运行时（`opt_tile`）。
- **PGO 性能反馈驱动与二进制布局重排**：
  - 编译器驱动原生支持 `--pgo <file>` 与 `--pgo-file=<file>` 命令行选项。
  - 全架构后端统一引入 BOLT 级函数重排，热点函数紧凑排布在 `.text` 前端。
  - 冷块外置（Cold Block Out-of-Line）与条件跳转翻转（Fall-through Branch Reversal），确保主路径纯直落。
  - 交付独立的配套 Profile 生成与合并工具（`scripts/generate_pgo_profile.py`）。
- 升级时请一起更新编译器、标准库和 SDK 工具。

## Xu 0.13.2

- HTTP 限制服务端待处理请求与客户端接收缓冲区的增长，增量解码分块响应，并避免在处理静态文件 `HEAD` 和字节范围请求时读取整个文件。
- 文件 I/O 复用 `DirFS` 的缓冲区容量，整文件读取到达末尾时避免一次额外分配。Windows 目录枚举成功或失败后都会释放搜索缓冲区。
- 协作式调度器在没有可运行任务时批量等待套接字事件。运行时还减少了哈希表内存占用，并复用 AES 初始化表。
- ARM64 和 x64 上较短的字符串也可按机器字扫描，前缀和后缀判断增加单字节快速路径。分割结果的数组扩容后，仍持有各字符串的数据。
- 升级时请一起更新编译器、标准库和 SDK 工具。SDK 支持 Linux、macOS 和 Windows 的 ARM64 与 x64，另提供交叉构建的 Linux LoongArch64 与 RISC-V SDK。

## Xu 0.13.1

- 标准库全面加固与零桩审计（全量达成）：
  - `compress/zstd`：修正帧头长度编码与末块校验，拦截截断帧，并通过 `bsdtar` 外部参考实现交叉验证。
  - `sync.Cond`：重构登记队列精确唤醒机制，实现单通知精准唤醒与广播全量唤醒（覆盖 4097 协程边界），消除无等待者时的通知滞留。
  - `os/exec`：实现 Windows 与 Unix 跨平台标准流双向管道（`stdin_pipe`、`stdout_pipe`、`stderr_pipe`）与启动失败句柄回收。
  - `os/signal`：接入真实系统信号投递（Windows SRWLock+Event 及控制台信号），无效参数严格校验且保留通道所有权。
  - `net/http`：支持 HTTPS 连接复用、TLS 配置隔离、`Connection: close` 自动淘汰、`close_idle_connections` 连接池管理与幂等重试。
  - `net/poller`：兼容入口复用持久化 `EventSet` 后端，Windows 原生接入 `WSAPoll` 批量就绪检测，实现零延迟就绪分发。
  - `net/http2`：增加 RFC 7541 规范的 HPACK 哈夫曼解码器（`decode_huffman`），支持各大标准 HTTP/2 服务端响应头解析。
  - `net`：实现 real `SOCK_RAW` 原始套接字创建（`dial_ip`、`listen_ip`、`listen_packet`）与协议分发。
  - `crypto/cipher` 与 `encoding/json`：扩充 AES-CFB 与 AES-OFB 流密码加解密模式；JSON 缓冲区上限提升至 64 MiB 并支持 `parse_max` 动态容量。
  - `time`：消除 Windows 硬编码绕过，支持通过 `$env:ZONEINFO` 加载外部 IANA TZif 时区数据。
- WebAssembly 与移动端支持：
  - 支持通过 `--wasm-export` 向 WebAssembly 宿主导出顶层函数。
  - ARM64 移动端游戏构建在 iOS 与 Android 应用对象中支持原生导入与 C 桥接链接。
- 运行时与并发优化：
  - 协程栈保护页缓存加固、`strings.Reader` 借用优化，以及已发布种子的宿主套接字桥接。
- 升级时请一起更新编译器、标准库和 SDK 工具。

## Xu 0.12.6

- 完整 C FFI 与 `xu cbind`：补全跨 ARM64、x64、RISC-V、LoongArch 后端的对象/应用/原生库链接支持，新增 C union 与位域、`extern` 全局变量、C 闭包回调、FFI 诊断以及带布局断言的 `xu cbind` 头文件生成。
- 原生移动端游戏宿主与 `#app`：新增 `xu build --phone --phone-profile game` 原生 SDL GPU 移动应用打包、`#app` 标准库与资源打包（`examples/phone_game`）、ARM64 栈切换移动端游戏运行时，以及安全区/返回键/恢复事件支持。
- 内存安全与零 GC 加固：收紧跨容器、泛型、闭包、`match`/`select`/`or` 与 `xu` 协程的静态借用、移动和 `unsafe` 检查；新增字符串写时复制（COW）字节写入、零大小结构体装箱静态不朽头、16KB 协程栈保护页、运行时溢出检查，以及包含 67 项用例的 `memsafe-gate` 回归门禁。
- MIR 优化器与代码生成性能提升：新增 x64 XMM 寄存器分配与 SSE2 `f64` 直接降级、x64 `cmp+cmovcc` 融合与 `lea` 降级、ARM64 2 的幂奇偶/除法/`mul 2^k+1`/`cmp+csel` 融合、复合 `||`/`&&` 快速入口守卫、`opt_gvn` 支配树区间传播与除/比较折叠、`opt_bce` 闭区间 `<=` 循环版本化、`opt_ifconv` 小常量循环展开，以及本地开关查找表与零环境函数值去虚化。
- 运行时热路径优化：加速 `runtime/core` 中的 Base64、字符串热路径以及 MD5 块压缩与十六进制格式化。
- 升级时请一起更新编译器、标准库和 SDK 工具。

## Xu 0.12.5

- 纯 Xu `#internal/sdl` 后端与动态 FFI：使用基于动态 FFI 的纯 Xu 实现替代 `#internal/sdl` 原有的 C 驱动，消除窗口与 GPU 子系统的 C 原生构建依赖。
- 无宿主 `#ui/font` 字体栈：新增 `FontStack`、`GlyphAtlas`、文本排版、命中测试、光标导航、内置 ASCII 降级光栅化与独立 TrueType (TTF) 解析器。
- 无宿主 XDF1 导出：新增 `Frame.export_xdf()` 与 `phone.Canvas.export_xdf()`，将 UI 绘制命令序列化为封印的 XDF1 二进制缓冲区，便于无头回放、自动化测试与跨进程传输。
- `#gpu` SoftBlob 与 SoftBlobRef：提供具备所有权追踪与边界验证的 CPU 端网格与纹理载荷，用于软件渲染器与无头流水线；增加 `gpu.is_available()` 设备探测。
- 多点触控支持：在 `#window/events` 和 SDL 输入队列中增加 `Event.touch_id` 触点标识与 `EVENT_TOUCH_*` 事件类型。
- 软件帧缓冲区呈现：新增 `Window.present_rgba`，支持 CPU 光栅图像直接上屏与软件回退。
- 文本选择与复制：支持控件文本选择与剪贴板复制机制；修复移动端 `TextField.selected_text` 可变性。
- 升级时请一起更新编译器、标准库和 SDK 工具。

## Xu 0.12.4

- 扩展带类型 MIR 优化，增加全局值编号、循环不变量外提、循环边界检查消除，以及跨循环迭代的存储到加载转发。将 `XU_DUMP_MIR` 设为函数标签的子串或 `*` 可查看优化后的 MIR。
- 改进 ARM64 和 x64 上常量除法、条件选择、整数循环移位和浮点平方根的代码生成。
- 新增 `xu build --phone`，可生成 iOS 和 Android 项目，并提供 `#ui/phone` 组件库。原生宿主支持全屏边距、系统输入法、剪贴板和触觉反馈。移动端打包需要相应平台的工具链，真机与应用商店验收需另行验证。详见[手机宿主配置](src/ui/host/phone/README.md)。
- 将桌面和移动控件统一到 XUUI 设计令牌，并修复安装与卸载脚本中的非 ASCII 文本。
- 升级时请一起更新编译器、标准库和 SDK 工具。

## Xu 0.12.3

- 恢复带类型 MIR 的内联、整数尾递归和周期循环折叠。字符串重复只分配一次输出缓冲区。支持的平台使用原生指令加速 AES、ARM64 SHA-256、位运算和十六进制编解码。Linux 和 macOS 的多个 I/O 等待者共享每轮空闲轮询。
- 修复变量初始化和重新绑定时的隐式只读借用，恢复原生链接和资源清理，并限制 DEFLATE 压缩输出缓冲区的增长。
- 增加显式字节序的 binary32/binary64 存储和位转换，以及供编译器工具使用的 WASI 宿主。
- 标准库增加 GPU 渲染与计算通道、经过校验的非拥有资源引用、窗口呈现表面和逐窗口输入事件。原生 GPU 支持取决于平台后端。
- 升级时请一起更新编译器、标准库和 SDK 工具。

## Xu 0.12.3-dev.8（开发版）

增加纯 Xu `window/events` 数据和按窗口隔离的键盘、浮点鼠标/滚轮、独立 UTF-8 文本与 IME 编辑事件队列。支持文本启停/输入区域、相对鼠标和抓取请求。焦点丢失、队列/文本预算/分配失败会清空按下状态；显式重置事件报告输入丢失，并抑制没有新按下的重复键。事件包含窗口身份、物理/逻辑键与修饰键，不暴露 SDL 指针；动作映射和游戏行为仍在引擎。SDK 验收检查纯事件类型不依赖 C/SDL，并编译输入 API；其它系统真实 OS 输入、自绘 IME 候选、触摸和手柄仍待验收或实施。本版尚未发布，详见 [window](src/window/README.md)。

## Xu 0.12.3-dev.7（开发版）

增加独立窗口生命周期/状态和类型化 GPU Surface/Frame，支持 SDR 窗口呈现。渲染与计算共用获取帧的命令、资源保留和 fence；交换链图像不暴露为普通纹理，放弃帧按黑帧提交以遵守获取后不可取消的合同。Surface、窗口、设备关闭时安全失效子对象，并保留首个清理错误。两包共用私有 SDL 后端及 `XU_SDL_LIBRARY`，替换未发布的 GPU 专属环境变量。完整窗口输入流、HDR 呈现及 Vulkan/D3D12 真机执行仍待实施或验收。本版尚未发布。详见 [window](src/window/README.md) 与 [GPU 契约](src/gpu/README.md)。

## Xu 0.12.3-dev.6（开发版）

标准 GPU 增加缓冲区计算管线/Pass、显式读写绑定、uniform 与 dispatch；与渲染共用编码器、资源保留和 fence 提交，依赖前次结果的计算通过不同 Pass 同步。检查绑定数量、用途、别名、工作组维度与关闭/跨设备资源；着色器元数据及索引仍由作者负责。Metal 真机已验证精确串联结果、提前关闭、取消以及注入故障后的清理/重试；Vulkan/D3D12 执行、storage 纹理和窗口呈现仍待实施或验收。本版为尚未发布的开发构建。详见 [GPU 契约](src/gpu/README.md)。

## Xu 0.12.3-dev.5（开发版）

增加安全的 IEEE binary64 位重解释、舍入到最近偶数的 binary32 转换，以及紧密 u8 数组的显式大小端整数/浮点读写。修复 abs/copysign/signbit 的负零与 NaN 符号位处理；UI 传输共用标准转换，保留正零规范化和只允许有限值的解码规则。既有 []int 二进制接口不变，不引入 C/GPU 依赖或 binary32 数值类型。本版为尚未发布的开发构建。

## Xu 0.12.3-dev.4（开发版）

标准 GPU 增加纹理/mip、采样器、顶点/片元 Shader、可配置图形管线、命令编码器和渲染 Pass；支持命令资源保留、深度、索引/实例化绘制及像素读回。C2 在借用 span 之外支持既有 C1 标量签名，包括混合浮点参数和返回值。离屏真机验收覆盖 macOS arm64 Metal；Vulkan/D3D12 执行、窗口呈现、计算调度和高级渲染能力仍待实现或验证。详见 [GPU 契约](src/gpu/README.md)。本版为尚未发布的开发构建。

## Xu 0.12.2

产品编译器将类型检查后的程序降低为带类型的 MIR，并可使用已发布的 `v0.12.2-seed.1` 种子完成自举。升级时请一起更新编译器、标准库和 SDK 工具。

- Windows ARM64 支持原生可执行文件和 COFF 应用对象。Windows socket 就绪检查拒绝非 socket 句柄，环境变量查找支持大小写混用。
- Windows 安装器和更新器声明以当前用户权限执行，支持当前用户安装和重装。打包失败时会记录编译器输出和退出码。
- 项目构建可解析本地包依赖。构建默认开启优化，使用 `--no-opt` 关闭。数字形式的 `-O` 参数已移除。
- `xu get` 和 `xu install` 支持安装固定版本的依赖并校验锁文件和校验和。`--offline` 和 `--frozen` 使用本地依赖数据。
- Linux x64 和 ARM64 支持应用对象和原生桌面打包。
- `xu build` 和 `xu run` 支持显式启用 XACP 启动、发现和本地回环 TCP。Linux 和 macOS 上启用 XACP 的程序支持进程输出捕获。
- SDK 覆盖 macOS、Linux 和 Windows 的 ARM64 与 x64 平台。Linux LoongArch64 和 RISC-V SDK 通过交叉构建提供。

## Xu 0.12.2-seed.1（专用种子编译器预发布版）

在合入 PR #197 前冻结恢复后的可自举旧编译器，作为后续编译器构建时明确固定的种子版本。保留旧产品编译器及配套标准库和工具，不包含 PR #197 的新编译器实现。本版本用于引导构建，是预发布版本，不是稳定产品版本。平台验收结果和安装包校验值随 GitHub Release 一起记录。

## Xu 0.12.2-dev.1（开发版）

从 `0.12.0-dev.1` 恢复可自举的产品编译器（`src/cmd/compile`、`src/xu`）。0.12.1 发布的整洁架构编译器会错误编译常见程序（`for` 区间循环、结构体切片字段、字符串拼接与比较、返回结构体），也无法编译自身，导致托管 seed → Gen1 → Gen2 → Gen3 自举链中断。恢复后，自举链重新达到 Gen2/Gen3 逐字节一致的不动点。整洁架构编译器在独立分支继续开发，在它能够自举之前不进入产品自举链。`internal/modulepath` 的前缀匹配恢复为对任意前缀生效。

## Xu 0.12.1

- 编译器现代化整洁架构（Clean Architecture）：彻底清空历史遗留的单包大泥球巨石代码（累计净减 12.5 万行），从零建立起严格的无环模块化分层架构（L0 Span/Token/Lexer/AST/Parser -> L3 MIR -> L4 MC/Target/Codegen/Obj -> L5 Driver -> L6 CLI）。
- 芯片感知微架构优化与特异指令融合（Chip-Aware Optimization & Fusion）：
  - 芯片独立分包体系（`@xu/target/chips/*`），原生支持 Apple Silicon（M1/M2/M3/M4）、ARM Cortex-A76、Cortex-A53、Cortex-M4、x86-64-v3、ESP32-C3（RV32IMC）、ESP32-LX6 及通用回退包；
  - 集成 Apple Silicon 专属硬件加密与系统级指令集（AES、SHA-256、SHA-512、SHA-3、SM3/SM4 国密、标量 CRC32、LSE 硬件单指令原子并发）；
  - 发射前指令融合（`opt_fuse`）：自动识别乘累加/乘累减计算模式，直接发射单周期硬件乘加（`madd`）与乘减（`msub`），消灭中间临时变量与栈溢出开销；
  - 目标代价模型驱动管线：支持宿主芯片自动探测与 `--chip`/`-march` 命令行指定，自适应指导 If-Conversion 条件选择折叠（`MI_SELECT`）、循环展开系数与循环底部旋转（Loop Rotation）。
- 性能实测与正确性：
  - 全量 13 项经典性能基准输出与 Clang -O3 保持 100% 精确一致（Bit-exact Match），多项关键指标逼近 Clang（如 `gcd_sum` 达到 1.06x，`nested_loop` 彻底消除 6400 万条回跳指令）；
  - 8/8 跨平台横向对比测试在原生 macOS ARM64 与 x64 Linux ELF 上全部 100.0% 通过。

## Xu 0.11.4

- 编译器：满足条件的 ARM64 整数／布尔兄弟尾调用在跳转前恢复调用者栈帧；纯标量加法自递归可转为累加器循环。保留算术检查、有限只读字节扫描、字符串操作和已证明恰好八轮的 CRC 专用路径；所有权、取地址、ABI、调试和插桩限制继续使用普通回退。本版不声明普遍提速。
- XUN 与标准库：XUN duration 校验持续推进输入位置，集合嵌套受 `MAX_DEPTH`（64）约束，多行载荷保留缩进，带类型列表在解析与序列化时保留标签并检查继承的标量类型（带类型列表输出拼写更新，继续接受旧版非空 `!s[...]` 标量输入）。标准库新增 `sys_setsockopt` / `os.setsockopt` 与 IPv4 UDP 多播（`net.listen_multicast_udp`、`join_group`、`leave_group`）、TOML `[[array]]` 表数组解析及可恢复 `crypto/cipher` CTR 密钥流。
- 桌面与 UI：`ui.App.with_content` 新增跨 macOS、Windows、Linux 的宿主内容窗口支持；`xu desktop` 支持打包原生内容插件并合并 macOS `Info.plist.fragment` 与应用资源。
- ESP32：新增便携显示抽象（`embedded/display`）、MQTT/BLE 远程控制（`embedded/mqtt`、`embedded/wifi/tcp`）、16 位绝对 HID 指针报文（`0..32767`、5 字节控制载荷），以及用于链接官方 ESP-IDF 静态库的 Xtensa 可重定位 ELF 对象输出（`--emit-obj`）与 `c_call6` 外部 C 符号桥接（`examples/esp32/idf_cyd`，`0.5.0`）。固定 profile 的纯 Xu Wi-Fi/BLE 共存与状态演示仍作为实验源码提供，保留已记录的 WPA2-PSK/CCMP 与单 peer legacy SMP Just Works 限制。
- 品牌素材：保留原始 0.11.2 UI morph 源码快照、来源、署名及外部渲染依赖；历史宣传文案不代表当前 SDK 身份。

请一起升级编译器、标准库和产品工具。Desktop 为 `1.3.57`，setup 为 `1.2.48`，native 工具保持 `0.1.3`。SDK 发布不烧录或分发固件。原生验收覆盖 macOS、Linux、Windows 的 ARM64/x64；LoongArch64 和 RISC-V 安装包为交叉构建。横测保留各自实际测量的编译器版本与源码提交。

## Xu 0.11.4-dev.5（开发版）

## Xu 0.11.4-dev.4（开发版）

合并已验证的 ARM64 尾调用与字节处理优化、XUN duration/嵌套深度限制、多行缩进和带类型列表往返修复，新增固定 profile 的实验性 ESP32 Wi-Fi/BLE 状态应用，并保留原始 0.11.2 宣传片源码快照。编译器、标准库和工具须一起升级。Desktop 为 `1.3.55`，setup 为 `1.2.46`。

ESP32 共存仍受已记录的 WPA2-PSK/CCMP、单 peer Just Works 限制。主机局域网返回 `EHOSTUNREACH` 后，最终完整 MTU 外部应答验收仍待完成；之前的网关探针不能替代该验收。DHCP 续租、Group Rekey、DNS/TCP、SoftAP、WPA3/PMF 仍未实现。本次为开发集成，不代表硬件发布验收完成。

## Xu 0.11.4-dev.3（开发版）

整合有栈帧的 ARM64 兄弟尾调用，以及标量累加器、算术检查寄存器分配、只读字节扫描、字符串 SIMD 和 CRC 循环优化。在符合证明的模块内整数／布尔兄弟跳转前恢复保存寄存器与当前栈帧；涉及栈地址、拥有型值、引用、插桩、调试模式或协程栈检查时保留普通调用。两组优化联合验证。本版本为开发构建，请一起升级编译器、标准库和工具。desktop 为 `1.3.54`，setup 为 `1.2.45`。

## Xu 0.11.4-dev.2（开发版）

- 编译器：保留带内建算术错误分支的整数循环的寄存器分配；在 ARM64 上允许有界、无调用、只读共享字符串参数的字节扫描使用寄存器。
- 优化：将纯标量自递归中围绕单个递归结果的一次环绕整数加法转为累加器循环；非加法递归、所有权、引用和副作用继续走既有路径。CRC 位循环识别兼容公共加载消除，保留恰好八轮的证明。
- 字符串：为空串和单字节 `contains` 增加快速路径，前缀匹配使用借用扫描，向有边界检查的 SIMD 发射器提供字节替换不变量；保留完整字节值、独立结果所有权和标量尾部。

本版本为开发构建。性能测量仅适用于记录的负载、编译器和主机，不声明普遍提速或跨目标耗时一致。请一起升级编译器、标准库和工具。desktop 为 `1.3.53`，setup 为 `1.2.44`。

## Xu 0.11.4-dev.1（开发版）

ARM64 代码生成可在恢复当前函数的栈帧和被保存寄存器后，直接跳转到满足条件的兄弟函数。整数／布尔互递归尾调用即使参数占用栈槽，也可保持有界栈占用。仅接纳同编译单元内、最多六个寄存器参数、标量返回类型匹配的直接调用；含非标量局部变量或临时值、取地址或 drop 操作的函数继续使用普通调用。调试、覆盖率、测试、无优化和启用协程栈检查的构建保留既有的有栈帧调用路径。其他架构和自调用保持现有行为。

## Xu 0.11.3

- 编译器：SSA 重排和周期归约证明沿实际循环回边保持语义；窄整数归一化依据物理寄存器位宽；对初始化成本占主导的极小 GEMM 保留标量路径。
- 原生互操作：显式 `xu-c-2` 通过已检查的 `&[]int` / `$&[]int` 参数同步借用 i64 批量数据，调用期临时描述符仅暴露长度和数据。兼容既有 C1 库，旧产品明确拒绝 C2 对象；当前 C2 支持 64 位整数标量及 `int` / `void` 返回值，原生函数值须通过 Xu 包装函数使用。
- 正确性：binary64 舍入保留大整数值、带符号零及非有限输入；`log(±0)` 返回负无穷，`log(+Inf)` 和 `frexp` 特殊输入可以终止。全宽无符号乘除法使用所有输入位并诊断商溢出；拥有型字符串切片按完整描述符索引，保持独立所有权。
- ESP32：纯 Xu Xtensa ELF/镜像生成、ROM 调用与回调、BLE 基础组件，以及有界 WPA2/CCMP/DHCP/ARP/ICMP 原语。已验证板型为 ESP32-D0WD-V3 rev3.1、40 MHz XTAL、4 MiB Flash。标准 `WifiDevice` API 仍返回未接入；这些原语不提供持久站点运行、租约续期、DNS/TCP、互联网或 BLE/Wi-Fi 共存。Just Works 和明文绑定存储的限制见包内说明。
- Windows SDK：安装器内嵌 `asInvoker` 应用清单，可按当前用户权限启动；为所有用户安装仍须管理员权限。

请一起升级编译器、标准库和产品工具。desktop 为 `1.3.52`，setup 为 `1.2.43`，native 工具保持 `0.1.3`。发布验收覆盖 macOS、Linux、Windows 的 ARM64/x64 原生 SDK 构建、运行时协议及安装；LoongArch64 与 RISC-V SDK 为交叉构建。本版本不声明普遍性能提升，横测结果另行记录实际编译器提交及负载输入。

## Xu 0.11.3-dev.15（开发版）

集成 binary64 特殊值舍入、全宽无符号算术、拥有型字符串切片索引修复、Windows SDK 当前用户安装器清单，以及 ESP32 WPA2/CCMP/IPv4 协议原语。保留 i64 批量借用原生 ABI 和纯 Xu ESP32 后端。标准 `WifiDevice` API 仍等待持久硬件驱动接入；协议与板级探针不代表完整 Wi-Fi 应用。本次集成不声明普遍性能提升。

## Xu 0.11.3-dev.14（开发版）

修复字符串数组切片从第二个元素开始按字节偏移误读描述符的问题。源和目标索引现复用已有的元素缩放偏移，保持 24 字节描述符布局、独立切片所有权和越界终止行为，不增加每元素乘法。本版本为开发构建。

## Xu 0.11.3-dev.13（开发版）

修复 math/bits 无符号宽整数运算：mul64 对逻辑高位移加掩码，div64 计算完整 128 位被除数，报告商溢出并保留无符号商、余数位模式。高位为零时使用有界的无符号 64/64 快速分支，避免通用 64 步除法。仅 ARM64、x64 调用既有原生高乘 helper，其他目标保留语义实现。本批不新增 ISA 或常量时间保证。本版本为开发构建。

## Xu 0.11.3-dev.12（开发版）

Windows SDK 安装器现在内嵌 `asInvoker` 应用清单，使 ARM64 和使用原生 PE 回退构建的 x64 安装器可从普通终端启动当前用户安装。已有图形安装器的资源保持完整。SDK 安装检查通过 Windows 加载器核对内嵌执行策略，在管理员 CI runner 上也能发现声明缺失。本版本为开发构建。

修复 binary64 软件 floor、ceil、trunc 和舍入函数对非有限值、有符号零及大幅值整数的处理。round 通过比较尾数完成舍入，避免先加 0.5 在半整数及 2^52 边界附近产生错误。log 对正负零返回负无穷，并对正无穷及时返回；frexp 对零、无穷和 NaN 保留原值并返回指数零。保留既有硬件舍入路径。本批不改变有限 log 近似算法，也不新增 FMA 精度保证。本版本为开发构建。

## Xu 0.11.3-dev.10（开发版）

新增显式启用的 `xu-c-2` 原生 ABI，用于同步借用 i64 批量数据。参数 `i64_span`、`i64_span_mut` 分别生成 Xu `&[]int`、`$&[]int`；调用期临时 C 视图仅包含长度和连续数据指针，不转移数组所有权或容量。平台适配覆盖整数寄存器与栈参数及 Win64 shadow space；两套原生打包工具支持新版本格式，旧产品会明确拒绝，避免将借用误当整数。原有 `xu-c-1` 归档继续兼容。当前新协议支持 64 位 `int` 标量及 `void`/`int` 返回值；原生函数值须通过 Xu 包装函数使用。本版本为开发构建。

## Xu 0.11.3-dev.9（开发版）

集成 SSA 整数/掩码重排、SCCP、周期归约、浮点取负正确性与带成本准入的 Tile，保留已审查开发栈的全部优化和模块版本。周期归约证明现在沿实际回边值追踪偏置，兼容重排后的 (sum + masked) + bias，避免从未使用的旁支表达式推断偏置。 窄整数结果归一化同时依据物理 GPR 位宽：RV32 和 Thumb 上的 i32 已占满寄存器，不再执行 64 位移位符号扩展。macos-26 原生 ARM64 SDK 任务多次在分配 runner 前结束，现使用受支持的 macos-15 ARM64 runner，保留相同构建、安装与运行门禁。本版本为开发构建。

## Xu 0.11.3-dev.8（开发版）

整数 GEMM Tile 对 ARM64 下 M+N+K 小于五、x64 下小于四的微小正尺寸循环保留原标量路径，避免完整微内核守卫与寄存器保存成本。编译时已知微小尺寸时不生成整段守卫内核，已能证明达到规模下限时省去动态成本检查。原有边界、别名检查及标量越界行为保持。本版本为开发构建。

## Xu 0.11.3-dev.7（开发版）

整数 GEMM Tile 识别现在同时支持独立复制 latch，以及已证明位于合并自循环末尾的回边复制。别名守卫在重载描述符时保留 B 的元素数，继续执行边界与依赖证明，并按循环表示写回正确的最终归纳变量；提前复制、副作用与额外入口等形状保留标量路径。本版本为开发构建。

## Xu 0.11.3-dev.6 (development)

常量一元取负现在区分整数运算与 f64 位模式：浮点常量只翻转符号位，保持正负零、无穷和 NaN 载荷，不再对编码后的整数值取负。修复优化档下矩阵、平方和与归约代码中的负浮点字面量错误，保留整数回绕语义。本版本为开发构建。

## Xu 0.11.3-dev.5（开发版）

已验证的 SSA 窗口在 Phi 消除前新增有预算约束的稀疏条件常量传播。单调常量格与可执行边工作队列协同简化整数、布尔值、条件分支和 Phi 输入，清除已证明不可达的基本块；加载、调用、浮点值、暴露存储及异常算术保持保守。分析超出预算时保留原函数。本版本为开发构建。

## Xu 0.11.3-dev.4（开发版）

ARM64 周期整数归约在所有入口具有同一已证明的常量起点时，提前在 MIR 中折叠，再进行寄存器与栈帧规划。重写保留传入累加值和最终归纳变量，并复用 CFG 与死代码清理消除循环临时存储；动态起点、不同入口起点及涉及位宽转换的入口保留既有路径。本版本为开发构建。

## Xu 0.11.3-dev.3（开发版）

经完整循环证明的 ARM64 整数归约 `(i & mask) + bias`，在掩码为不大于 65535 的 `2^k - 1` 时使用常数步周期求和。栈槽与 SSA 路径共用同一发射逻辑，保持负数起点、回绕累加、零次循环保护及最终归纳变量值；其他掩码继续使用既有 SIMD 路径。本版本为开发构建。

## Xu 0.11.3-dev.2（开发版）

ARM64 移位与加减融合现在要求移位结果及被跳过的局部加载在全函数内只有一次使用，保留 CSE 跨基本块共享的值，避免后续读取未初始化存储。修复可变方法与命名函数值归约循环在优化编译时的越界，并保留对应 SIMD 路径。API 与 ABI 不变。本版本为开发构建。

## Xu 0.11.3-dev.1（开发版）

SSA 简化器在公共子表达式消除前，对同一基本块内、工作量有界的机器字整数加减及 AND/OR/XOR 表达式树进行操作数线性化。合并被变量隔开的常量与掩码，消去符号相反的算术项、成对的 XOR 项及重复的 AND/OR 操作数。保留共享中间值，浮点、窄整数、取址存储与 Phi 边继续遵循既有语义。API 与 ABI 不变。本版本为开发构建。

## Xu 0.11.2

- **事件驱动 HTTP 服务**：Linux 使用 epoll/eventfd，macOS 使用 kqueue，连接保持、accept 和 handler 调度均受边界约束。EventSet 后端可配置最高 110,000 个连接，实际容量仍取决于系统限制与资源。可选 `sync_handlers` 在事件线程执行短且不阻塞的 handler；其他平台保留 legacy 后端。
- **显式桌面构建**：`xu build` 不再因 UI 导入或 `www/` 目录自动启用桌面打包或 WebView。Draw 应用使用 `xu build App/ --desktop`；WebView 应用再显式加上 `--webview`。

- 将宿主凭据存储与 socket 就绪调用分派到专用代码生成路径，未知 MIR 调用明确报错。Darwin socket 就绪按正确的寄存器操作数、字段宽度和标志构造、解析 kevent。
- SQL 池在容量变化或数据库关闭时唤醒等待者，覆盖连接丢弃、过期和连接上限提高的情况；归还空闲连接与状态更新在同一锁内完成。
- HTTP 请求体限制正确处理零与其他十进制边界。内存 Pipe 将关闭状态通知双方，中断阻塞操作，并允许读取对端关闭前已缓冲的数据，再返回 EOF。

本正式版整合自 0.11.1 以来的架构解耦、自举可复现性恢复、优化尺度稳定性治理及目标寄存器约束统一。编译器、标准库与产品工具须一并升级。各平台二进制文件与校验和见发布附件。

- **模块拆分与架构解耦**：图表组件完全抽离为独立模块 `@ui/chart`，包含 30 种图表系列类型、动画状态与高阶渲染，与 `@ui/widgets` 和示例工程（如 `component_workshop`）彻底解耦，消除循环依赖与重复定义。
- **编译器健壮性与自举恢复**：修复 XUN 配置空字段死循环与块正文解析异常，补充非法输入诊断与空类型数组回归测试，恢复受支持 seed 上的稳定三代自举（`Gen2 == Gen3` 固定点）。
- **优化稳定性测试与准入治理**：建立跨函数规模的优化稳定性测试框架，对比同函数在不同规模编译单元下的分析与转换结果，消除全局死循环与门限误截断，保证各优化通行的一致性与正确性。
- **目标寄存器约束与分析摘要抽象**：统一目标机器寄存器占用约束（`td_extra_gpr_home`），避免局部寄存器分配与调用约定冲突；引入函数级只读分析结果摘要抽象 `mir_fn_summary_ro` / `MFn.summary()`，为后续增量分析与状态对象拆层奠定基石。
- **运行时与平台静态链接验证**：macOS 原生链接保留子进程中断处理符号 `___error`，`os/exec.command_context` 在多平台上准确支持取消与超时回收。
- **全量构建零 Warning 治理**：排查并彻底清除自举链、工具链及原生宿主层的所有 warning 告警（修复 8 处潜在除以零分支、Swift 废弃 API、Clang 指针比较告警、重构 UI 复杂模型降低大栈帧开销）。

## Xu 0.11.2-dev.3（开发版）

macOS 原生静态链接保留子进程等待中断处理使用的 `___error` 符号。编译器内置 Mach-O 对象转换器现与 UI 打包转换器保持一致，使用 `os/exec` 并链接原生归档的程序不再因缺少 `__error` 符号而失败。本版本为开发构建。

## Xu 0.11.2-dev.2（开发版）

移除优化器改动合入 dev 后重复声明的空基本块、操作数有效性和移位链辅助方法，保留既有 CFG 与保守移位链实现。条件分支恢复既有双路径发射，在重新验证新的顺序落地优化前保持自举参数解析与寄存器缓存边界状态正确。这是开发构建。

## Xu 0.11.2-dev.1（开发版）

`os/exec.command_context` 创建的命令现在会在运行中响应取消和单调时钟截止时间。`run`、输出捕获及 `start`/`wait` 在终止并等待直接子进程回收后才返回 context 错误。Unix 在关闭管道描述符时保留准确的子进程 PID，并重试被中断的等待；Windows 将进程句柄保留到终止完成。正常退出状态与公开命令 API 保持兼容；此契约不管理后代进程树。这是开发构建。

## Xu 0.11.1

本正式版整合自 0.10.12 以来的改动。编译器、标准库与产品工具须一并升级。各平台二进制文件与校验和见发布附件。

**源码迁移：**移除旧写法 `mut name :=`、`let mut name: T = ...`、`mut &value` 和 `&mut T`，解析器以 H38 诊断拒绝这些语法。可变绑定使用 `$name :=` 或 `let $name: T = ...`，可写借用使用 `$&value`，可写引用类型使用 `$&T`。LSP 补全与高亮同步使用当前语法。

- 编译器性能优化（[#84](https://github.com/xulang-org/xu/pull/84)）改进扫描/进位向量模式识别、小型单元 CFG 内联以及单字节字符串替换。
- 常量数组字面量使用独立的拥有所有权的存储，修复共享 SHA-256 工作区竞态导致 macOS x64 上 RSA-PSS 与 TLS 验证损坏的问题（[#78](https://github.com/xulang-org/xu/pull/78)）。优化后的接口调用同时保留协程上下文与 ARM64 存活标量，修复 SQL 连接池崩溃。
- UI 新增按控件 ID 注册的类型化动作分发，将 Screen 外观与事件处理分离，并在桌面构建中包含拆分的项目源码。Chart 扩展至 30 种图表类型；绘图新增仿射变换、几何与路径辅助、命中测试、文本/图像适配及色板。菜单悬停与激活项在暗色、亮色和高对比度主题下使用对比鲜明的主题色。
- HTTP/2 TCP 与 TLS 客户端要求响应完整，截断、复位、GOAWAY、无效帧与资源超限均返回错误并保留已接收的前缀。修正帧处理、SETTINGS/PING 确认与 HPACK 静态状态码索引；完整 HPACK 与流控仍不在已支持子集内。HTTP 新增 ServeMux、反向代理及转储辅助，扩展 WebSocket 与 HTTP 升级支持，并传播可失败操作的错误。
- 标准库新增 HKDF、X25519 ECDH、PBKDF2、ChaCha20-Poly1305、CFB/OFB 模式、`sync.Map`、`sync.Pool`、并行读 RWMutex、时区/DST 回退、JSON `parse_max`、正则字符类及子进程 stderr 管道。另加入基础 TOML 解析与 Zstandard 原始/RLE 块支持，并改进 tar 与信号处理。
- XACP `ui.record` 将已注册 Screen 的采样写入有界 XAR1 片段，限制字节数、记录数、时长与帧大小。帧模式捕获截图，事件模式提供当前状态观察而非输入历史。控制传输通过 `XU_XACP_WRITE_TIMEOUT_MS` 为每个出站帧设置单调写截止时间，超时后关闭停滞会话。

## Xu 0.10.13-dev.4（开发版）

HTTP/2 的 TCP、TLS 客户端仅在当前流结束且帧、头部块完整后报告成功。截断、复位、GOAWAY、无效帧及资源超限会返回错误、关闭连接，并保留已收到的响应前缀。读写检查实际进度，确认 SETTINGS、PING，处理头部续帧与填充，修正 HPACK 静态状态码索引。不支持的 HPACK 编码与超出单帧范围的请求会明确失败；完整 HPACK 和流控仍待后续完善。

XACP 控制会话为每个完整出站帧设置单调写截止时间（`XU_XACP_WRITE_TIMEOUT_MS`，默认 10000 ms，范围 1..600000）。POSIX stdio 与 TCP 等待写就绪并分块写入；超时按传输失败关闭会话。

`@ui/widgets` 通过 `styles.menu_style()` 优化 `Menu` 菜单项悬停与激活样式，在暗色、亮色及高对比度主题下均提供高对比度的 `palette.accent` 主题色背景以及 `palette.on_accent` 文字、指示符与快捷键反馈。这是开发构建。

## Xu 0.10.13-dev.3（开发版）

`@ui/widgets` 将 `Chart` 组件从 5 种扩展至 30 种图表类型（新增 `CHART_STEP_LINE`、`CHART_STACKED_AREA`、`CHART_STACKED_BAR`、`CHART_HORIZONTAL_BAR`、`CHART_PIE`、`CHART_ROSE`、`CHART_RADAR`、`CHART_GAUGE`、`CHART_BUBBLE`、`CHART_HISTOGRAM`、`CHART_BOXPLOT`、`CHART_HEATMAP`、`CHART_CANDLESTICK`、`CHART_WATERFALL`、`CHART_FUNNEL`、`CHART_SMOOTH_LINE`、`CHART_SMOOTH_AREA`、`CHART_POLAR_BAR`、`CHART_TREEMAP`、`CHART_SANKEY`、`CHART_VIOLIN`、`CHART_BULLET`、`CHART_LOLLIPOP`、`CHART_DUMBBELL` 与 `CHART_PARETO`），提供 `chart_bubble_point` 与 `chart_range_point` 构造函数、命中测试与过渡动画。`@ui/draw` 新增 2D 仿射变换矩阵（`Matrix2D`、`rotate_around`、`scale_around`、`Path.transform`、`Path.append`、`Path.bounds`）、几何命中检测与路径展平（`point_in_rect`、`point_in_circle`、`point_in_ellipse`、`point_in_round_rect`、`point_in_triangle`、`point_in_polygon`、`point_in_sector`、`distance_to_segment`、`point_near_polyline`、`Path.flatten`、`Path.contains`、`Path.hit_stroke`）、`Path` 与 `Frame` 高阶几何/曲线/图案构建器（`rect`、`round_rect`、`round_rect_corners`、`capsule`、`circle`、`ellipse`、`diamond`、`arc`、`ellipse_arc`、`sector`、`ring_sector`、`ring`、`polyline`、`polygon`、`rounded_polyline`、`rounded_polygon`、`regular_polygon`、`star`、`smooth_spline`、`smooth_curve`、`wave`、`cross`、`checkmark`、`chevron`、`callout`、`ribbon`、`heart`、`shield`、`gear`、`spiral`、`hatch_rect`、`cross_hatch_rect`、`dot_grid`、`quad_curve`、`cubic_curve`、`dashed_line`、`dashed_rect`、`arrow`、`double_arrow`、`grid`、`box_shadow` 及渐变填充）、文本与图像适配辅助（`measure_text`、`text_aligned`、`text_pill`、`image_fit`）以及颜色、科学色板与描边工具（`hex`、`hsl`、`hsla`、`lerp_color`、`with_opacity`、`opacity`、`lighten`、`darken`、`invert`、`grayscale`、`luminance`、`contrast_ratio`、`contrasting_ink`、`mix_palette`、`palette_colors`、`sample_palette`、`multi_stop_linear`、`multi_stop_radial`、`round_stroke`、`dashed_stroke`、`two_stop_linear`、`two_stop_radial`）。

接口方法调用进入用户代码前恢复协程栈检查标记。ARM64 寄存器缓存为该标记保留寄存器，不再用于固定局部值或调用结果，修复优化后 SQL 连接池操作的崩溃及存活标量被覆盖的问题。这是开发构建，尚未发布正式版本。

## Xu 0.10.12

0.10.12 正式版。Phase C 标记成为文档化写法：`$name :=` 声明可变绑定，`$&value` 取可写借用，`$&T` 表示其类型。产品源码、示例（含 `examples/xacp`）和编译器诊断均已使用这些标记；不可变赋值与可变借用的诊断现在建议 `$x := value` 和 `$&owner`。编译器、标准库和产品工具应一起升级。发布的二进制文件与校验和见发布附件。

同时包含 0.10.12-rc.2 与 rc.3 的修复：


Windows socket 就绪检查完整初始化 `WSAPOLLFD` 的事件字段，并拒绝零扩展的 `SOCKET_ERROR`。此前栈上的残留标志可能让非阻塞就绪检查返回一个错误的大正数，使 HTTP 请求接收循环在处理已连接客户端之前阻塞于 `accept`。公共 API 与 ABI 保持兼容。

Winsock 适配层统一符号扩展 32 位状态与字节数，覆盖 TCP/UDP 收发错误，同时保留指针宽度的 SOCKET 句柄。无效 I/O 不再变成成功字节数或长度异常的接收字符串。

## Xu 0.10.12-rc.1（预发布）

本候选版将已验证的开发分支提升以供更广泛测试。新增 Phase C 标记：可变绑定使用 `$name :=`，可写借用表达式与引用类型使用 `$&`；旧写法 `mut name :=`、`mut &value` 和 `&mut T` 仍兼容；类型为 `$&T` 的名称可用于期望共享 `&T` 的位置。XACP 冒烟测试将配套示例固定到当前 XACP API，并在慢速运行器上容忍 hello 截止时 stdin 关闭。

这是预发布版本，0.10.12 正式版前 API 与语法仍可能调整。编译器、标准库和产品工具应一起升级。发布的二进制文件与校验和见发布附件。

## Xu 0.10.11

本版将已合并的开发分支与 0.10.10 原生组件基线整合，包含 Phase B 共享重借用检查、XACP 帧传输与 Screen 编组、Windows UI 边界修复、WASM 冒烟检查，以及 SDK 安装和更新的终端进度显示。保留 main 中的原生密码输入和指针单调时钟修复。

**源码迁移：** 可将可写局部引用传给相同直接目标类型的共享引用参数；同一次调用中同时使用共享重借用与可写父引用时，无论参数顺序如何都会拒绝。请拆分操作，或在修改前结束共享借用。本版不引入容器递归转换，也不对任意普通值自动重借用。编译器、标准库和产品工具应一起升级。

XACP 客户端须使用帧化控制传输和对应的伙伴仓库示例。SDK 打包输入固定到完整的伙伴仓库提交。整合源码运行更严格的编译器、原生 UI、WASM 和 SDK 安装检查；各平台二进制可用性与校验摘要以发行附件为准，不把交叉编译等同于原生 GUI 验收。

## Xu 0.10.10

本版本提供 46 个入口的原生组件工作坊所需的公共组件 API，包括 Chart、RangeSlider、SplitView 与结构化菜单。随包工作坊保留 WebView 支持，工具操作随字号换行并参与预览滚动，修复 200% 字号下的文案截断。原生 WebView 仍使用自己的 CSS 和系统子表面。

原生 map 适配层在调用普通 Xu 哈希与扩容策略函数前恢复当前协程上下文。此前函数入口栈检查可能把 map 存储误认为协程，导致桌面工作线程启动崩溃。安装后的 SDK 验收在协程内操作整数与字符串 map，覆盖 `-O0`、`-O2`、`-O3`。

动态数组与 map 的多字结构体借用会转换为普通引用调用的内存布局，可变调用在成功或错误处理前回写；紧凑数组复制保留末尾字节。转换后的多字借用不能随调用结果逃逸为引用，编译器会给出诊断；此类调用请先将元素复制到局部变量。新增 `Screen.button_with_icon()`，展示图标＋文字并支持图标在左、右、上、下的位置，独立于纯图标按钮。`Screen.measure_button()` 根据当前文字、图标位置、样式与缩放返回内容尺寸，可用于按内容定宽和自动换行布局。

Tooltip 区分鼠标延迟悬停与键盘/显式焦点的立即提示，鼠标操作时收起，并根据滚动裁剪内可见的锚点定位。默认上方居中；`Tooltip.set_placement()` 与 `Screen.set_tooltip_placement()` 支持四方向和边缘翻转。SDK 安装验收覆盖延迟、收起、重新聚焦与定位逻辑，不冒充原生 GUI 验收。

新增 PasswordInput，支持按字素掩码、显隐切换、原生编辑与粘贴，并阻止复制、剪切和原生周围文字查询泄露密码。`Screen.password_input()`、`set_password_visible()` 与 `text_value()` 分别管理显示方式和应用值；掩码布局保留原文的 UTF-8 光标、选择与输入绑定位置。

原生指针时间戳现统一使用 Xu 的单调时钟。此前 macOS 的系统运行时间在验收机器上与之相差约 4.29 秒，使 500ms 提示延迟到近五秒；SDK 安装验收会调用真实的原生鼠标回调，并与运行时时钟对照。窗口尚未激活时也可接收普通悬停。

编译器整合借用流汇合修正、Thumb/裸机并发检查、栈检查及 LoongArch 远分支修正。**源码迁移：**禁止从借用结构体中移出拥有所有权的非字符串字段；生命周期允许时借用字段，临时测量与绘制快照则使用公共组件的 `clone()`。随包样式图库已显式克隆控件。编译器、标准库与工具须一并升级。XACP 控制示例迁至 examples 伙伴仓库。

桌面打包与 Doctor 优先从自身可执行文件定位安装后的宿主源码，支持 PATH 与符号链接启动，再考虑环境变量或源码目录回退。`xu build --desktop` 因而可以在仓库外使用，旧 `XU_ROOT` 也不会选中其他 SDK。Linux 与 Windows 宿主编译同时保留含空格的 SDK 头文件路径，所有桌面目标均在生成目标文件时选择 UI 协程栈配置。

Windows 原生桌面打包显式调用打包脚本所需的 Git Bash/MSYS2 `sh`，正确定位同目录 `.exe` 工具，并使用系统临时目录与规范化路径；Doctor 同时检查 shell 依赖。安装后验收从无关目录进入桌面打包器，核对其调用的同目录 Doctor 是否选择当前安装 SDK。

SDK 工作流固定修正后的示例提交，并对安装后的工作坊及既有 UI、服务示例执行检查。原生 SDK 安装验收覆盖 macOS、Linux、Windows 的 ARM64/x64，不代表全部平台均完成桌面 GUI 验收；工作坊 GUI 验收在 macOS ARM64 上完成。Canvas 系统无障碍桥接、编辑器撤销历史与触摸长按仍属已说明的限制。LoongArch64 与 RISC-V SDK 为交叉构建。

已发布二进制、源码提交及 SHA-256 摘要以 [GitHub Releases](https://github.com/xulang-org/xu/releases) 为准。

## Xu 0.10.7 正式版

本补丁修复已有 SDK 的覆盖重装，包括标准库只读的情况。Setup 与 `xu update` 会在目标目录旁准备完整 SDK，核验全部清单文件和十个工具，保留原目录备份，再替换目标；替换或校验失败会恢复原 SDK。SDK 管理范围以外的用户数据会保留，失效的旧组件文件会移除。

在线 Bash、PowerShell 安装脚本统一调用原生安装事务。未显式指定目录时优先更新 PATH 中已有的 SDK，并支持不修改终端配置。重复安装同一版本可修复完整内容。编译器另保留兼容横幅，使旧版 0.10.2 更新器能够识别新发行版本。

发行 SDK 在只读权限的 CI 作业中构建和验证，独立发布作业使用短期 GitHub Actions 令牌上传这些已经验证的原文件，不执行安装包中的工具或依赖。已发布的标签和附件保持不变。

[下载 Xu v0.10.7](https://github.com/xulang-org/xu/releases/tag/v0.10.7)。旧版或安装不完整的 SDK 请重新运行[下载页面](https://xulang.org/zh/download/)上的安装命令。

## Xu 0.10.6 正式版

本补丁版补齐发行示例的导入常量迁移：UI、WebSocket 与 DNS 示例改用编译器和配套 packages 导出的大写常量。发布、SDK 与核心 CI 工作流固定到修正示例提交 `854c7c3`；安装验收直接检查实际 UI 与服务示例，防止编译器可用却遗漏配套示例回归。

离线解压同时改为复用 DEFLATE 输出缓冲区，并避免 TAR 每读取一个条目就复制整个归档，消除导致 Intel macOS 独立安装器超时的重复大块复制；超时诊断会保留安装器已输出的信息。

完整发行流程还会构建并装入固定版本的 VS Code 插件 VSIX（插件版本保持 0.3.0）。明确指定插件源码目录但缺少已构建 VSIX 时，打包会直接报错，避免仅交付元数据却声称包含插件。

修正源码的全部 54 个官网引用示例已通过编译检查；SQLite 示例须按其 README 先构建原生桥接库。编译器、工具与 SDK 清单统一使用 0.10.6，请升级完整 SDK，保持组件版本一致。

[下载 Xu v0.10.6](https://github.com/xulang-org/xu/releases/tag/v0.10.6)。原有 v0.10.5 标签与归档保持原样。

## Xu 0.10.5 正式版

加入 `xu debug` 源码调试、编译器与标准库改进、原生 Setup 安装与标准库更新进度、大写常量命名、ARM32 整数/ABI 支持、保留文档 URI 的 LSP 诊断，以及简化后的版本横幅。最初的发行包中部分示例未完成导入常量迁移，完整修正版 SDK 请使用 0.10.6。

## Xu 0.10.2 正式版

本次正式发布彻底修复了编译器路径自感知与环境劫持问题，为所有支持的操作系统带来了原生的非阻塞 Socket 就绪等待能力，加入了有界的 RFC1951 DEFLATE 压缩实现，并集成了人体工学 UI 抽象：

- **CLI / 工具链自感知**：`xu env` 改为优先基于当前运行的可执行文件路径（`argv[0]`）推导 `XU_ROOT` 与 `XU_STDLIB_ROOT`，杜绝全局环境（如 `~/.xu`）劫持本地构建。增强了伴生标准库目录可读性校验，保证根路径与标准库路径的强一致性。
- **原生 Socket 就绪等待（epoll / kqueue / IOCP）**：新增原生非阻塞 Socket 等待原语（`sys_socket_wait` / `os.socket_wait`）。Linux 平台采用 `epoll`，macOS/BSD 采用 `kqueue`，Windows 平台基于 `IOCP` 重叠 I/O 完成队列。
- **RFC1951 DEFLATE 压缩**：完整的固定 Huffman LZ77 压缩实现，采用有界的 32 KiB 环形历史缓冲区与高效 3 字节哈希，支持不可压缩数据自动回退至存储块。
- **UI 屏幕抽象与控件硬化**：引入易用的 `Screen` 屏幕抽象，优化并硬化样式控件布局与槽位排布。
- **ARM32 / Thumb-2 代码生成**：合并了 Thumb-2 虚拟寄存器分配、T16 紧凑窄指令编码与分支跳转松弛优化。

下载请见 [Xu v0.10.2](https://github.com/xulang-org/xu/releases/tag/v0.10.2)。

## Xu 0.10.1 正式版

本次正式发布包含截至 `930f189` 的全部开发改动：样式控件与统一 StyleSwitcher、桌面异步请求、Thumb-2 代码生成、密码学修复，以及 HTTP、正则、JSON 与压缩改进。

**迁移要求：**正则匹配、查找、分割和替换 API 在工作预算耗尽时返回错误，调用方须处理错误。HTTP 处理器可以并发执行，共享可变状态须同步。Draw 相机平移须显式调用 `draw.set_pan_enabled(1)`。具体 API 与限制见下方开发记录。

先前的 `0.11.0-dev.3` 预览版作为历史发行保留。本源码及 SDK 使用明确选定的正式版本 **0.10.1**。下载请见 [Xu v0.10.1](https://github.com/xulang-org/xu/releases/tag/v0.10.1)。

## Xu 0.11.0-dev.2

本开发更新整合远程 `arm32` 编译器改进：Thumb-2 寄存器分配、紧凑的 16 位指令编码和分支跳转调整。下方标准库修正及迁移要求继续适用。

## Xu 0.11.0-dev.1 开发更新

开发分支已整合最新 `main` 与 `arm32`，并修复标准库的正确性与并发问题：

- HTTP 服务并发处理收齐的请求，对空闲和部分请求进行就绪检查，并限制连接数、缓冲和超时。处理器现在可能同时运行，共享可变状态需同步。`server_options()` 为 `serve_with_options` 提供默认值。
- 正则匹配改用显式堆栈和工作预算。**迁移要求：**匹配、查找、分割和替换调用需要处理错误，例如 `matched := re.match_string(&text) or (err) { << 1 }`。预算耗尽会报告错误，正常未匹配仍返回空结果或 `false`。表达式限 65,536 字节和 64 层分组。
- DEFLATE 写入增加有界 LZ77 匹配、固定 Huffman 编码，不可压缩数据回退到存储块。
- JSON 的 `as_int`、`as_f64` 传播数值转换错误。旧的 `number_int`、`number_f64` 保留返回零的兼容行为；需要确认转换成功时使用检查型接口。

这是开发源码版本，已发布安装包仍以发行页面为准。

## Xu 0.10.1-dev.3

UI 控件新增兼容的 `Styles` 样式体系；原有 `Theme` 与绘制接口继续可用。

- 深色、浅色和高对比度主题；全局字体、字重、行高、文字缩放与控件密度；每类控件可独立覆盖字体和调色板。
- 按钮支持圆角、边框、内边距、对齐、层叠阴影及图标的位置、尺寸和透明度；复选框支持标记尺寸、间距和线宽；进度条支持圆角、禁用和错误状态。
- Input / TextArea 支持选区及选中文字颜色、占位符、光标、预编辑下划线、悬停、错误及只读状态。只读控件保留选择和复制，并释放原生编辑会话。
- 可配置外观的滚动条支持滑块拖动、点击翻页、键盘和滚轮；绘制与命中使用同一份几何。
- `View.set_styles`、`set_style_scope` 和 `clear_style_scope` 自动失效相关子树的重绘边界；调色板变化复用文字排版，字体和尺寸变化重新测量。局部范围是完整主题快照，保留明确的局部覆盖。

使用 `StyledLabel`、`set_style_measure`、`layout_styled` / `present_styled` 接入保留场景。修改标签文字后调用 `mark_measure`；布局后使用 `place_editor` 同步原生输入法位置。`StyledPainter.overlay_styled` 用于在子节点之后绘制滚动条。阴影采用至多八层的有界近似。主题切换由应用显式控制；原生菜单、对话框与 WebView 内容分别由系统外观、CSS 管理。


`ControlStyle.states` 支持按声明顺序解析的 `StatePaint` 规则，可为悬停、按下、焦点、选中、禁用、错误和只读的组合状态覆盖前景、边框、选区、焦点及图标透明度。每条规则指定 `when` 条件、可选的 `unless` 排除条件和要覆盖的绘制字段。

UI 对象构建为原生字体库调用使用独立的协程栈容量。样式绘制借用主题，避免逐层复制；样式示例先处理完一批输入事件再提交帧。普通命令行程序保持原有任务栈大小。

## Xu 0.10.1-dev.2

macOS、Windows 和 Linux 的 Draw 画布默认保持固定。拖拽与滚轮事件仍正常传给应用；需要相机平移时，在画布就绪后显式调用 `draw.set_pan_enabled(1)` 开启。

本开发版本还加入：

- `widgets.input` / `widgets.text_area` 持久编辑控件：原生文字会话、排版选区与光标、键盘焦点、多行滚动、异步剪贴板编辑。保留布局完成后，先调用 `widgets.place_editor` 同步控件位置，再提交绘制。
- 每窗口的 `MenuEntry` 树：子菜单、分隔线、勾选、禁用与快捷键；`screens_async` 异步查询实际显示器，明确报告坐标单位及主屏、工作区信息是否可用。
- 有界 WebView 请求：独立 ID、取消、超时、窗口代次隔离和 UI 线程完成回调。`__XU__.invoke` 支持 `timeoutMs`、`AbortSignal` 和 `.cancel()`；Xu 侧通过 `bind_ipc_requests_www` 接收含窗口身份的请求。Eval、查找和 Cookie 请求通过 `ev_request` 返回。

WebView 最多保留 64 个派发额度，单次 Invoke 请求体上限 1 MiB，请求体与结果共享 8 MiB 容量。取消正在运行的回调会丢弃结果，额度保留到用户代码返回；原生查询结果上限 64 KiB。Windows 编辑控件需要真实 DirectWrite 命中查询，旧版 Wine 对该接口返回 `E_NOTIMPL`。

## Xu 0.10.0 源码更新

本次加入 UI 绘图与桌面能力基础，并保留 0.9.4 的编译器改进：

- 帧记录、可复用 DisplayList、路径、图片与文字资源、图层、渐变和有界缓存。
- 持久布局树、重绘边界、输入路由、焦点、滚动和基础控件。
- 动态多窗口，以及支持取消和超时的异步剪贴板、文件打开、保存路径和目录选择。
- `xu env`、项目初始化和更新检查统一使用运行中编译器的版本；安装前校验下载的编译器版本与请求一致。

以上为源码开发版本的变化。已发布安装包仍使用下方发行链接。

## Xu 0.9.4

当前源码同时保留以下编译器一致性与优化器改进：

- **借用检查完整性**：借用检查器现在遍历全部表达式种类（未知种类保守处理），像 `f($&v, &v)` 这样的别名即使嵌套在类型转换或算术表达式中也会被报告；循环内产生的借用在回边上保持存活。此前依赖这些漏洞才能通过编译的程序现在会收到诊断。
- **泛型与类型表上限**：泛型声明不再限制最多 4 个类型参数；类型号段溢出改为断言而非静默回绕；不支持所请求目标的后端会显式报错。
- **MIR 验证**：`XU_VERIFY=1` 在每个优化 pass 之后运行完整 MIR 验证器，并修复了验证器与降级、后端之间的不一致；`XU_DUMP_MIR=<函数名>` 可导出指定函数的 MIR。
- **SSA 循环优化**：标量 SSA 提升不再依赖按形状划分的白名单；ARM64 循环内核（scan、saxpy、CRC、二分查找、fill、stride、带谓词 scan）均有基于 SSA 的匹配器；以 `[]int` 长度为界的循环会被旋转以满足匹配条件。相对 0.9.3 实测：`bloom_filter` 约 12%、`chase_index` 9–11%、`f64_sum` 约 8%、`algorithm_search`（`-O3`）约 9% 的提速，无性能回退，自举编译也略快。
- **模式诊断**：`--timings` 输出 `pattern-hits:` 以及每个函数的寄存器分配模式；`XU_PATTERNS_OFF` 可关闭具名后端模式，用于差分测试（`scripts/pattern_diff.sh`）。

已发布的 SDK 与安装包请查看 [发布页面](https://github.com/xulang-org/xu/releases)。[基准页面](https://xulang.org/zh/benchmarks)保留每次实测的编译器版本与来源。

产品自举链使用经过验证的 hosted seed，对源码清单计算哈希，并要求相邻代际达到固定点。当前仓库不宣称仅凭已提交源码完成无种子自举。

协程调用是所有权边界：`xu` 传递拥有型值或使用信道，借用型 `&T` 与 `$&T` 不会跨入另一个协程。`<-` 按上下文区分语义：语句形式表示 `break`，表达式形式（例如 `<-ch`）表示从信道接收。
