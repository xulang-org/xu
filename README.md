<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">The Xu Programming Language</h1>

<p align="center">
  <b>Go-like Concurrency Meets C/Rust Zero-GC Performance</b><br>
  <sub>A compile-time memory-safe systems language engineered for high-throughput, low-latency, and modern applications.</sub>
</p>

<p align="center">
  <b>English</b> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Workloads-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org">🌐 <b>Online Playground (No Install)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>153-Workload Benchmark Dashboard</b></a> &nbsp;•&nbsp;
  <a href="#-zero-friction-quick-start">🚀 <b>30s Quick Start</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Release Notes</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Download Installers</b></a>
</p>

---

> **Official SDK Downloads**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — See [Release Notes](RELEASES.md) for full changelog, breaking changes, and migration details.

## ⚡ Xu at a Glance (Show, Don't Tell)

No complex boilerplate. No convoluted lifetime annotation gymnastics. Experience Xu's clean modern syntax in 15 lines of code:

```xu
@main
#errors

// Symbolic flow control: `<<` returns, `>>` throws; no nested Result/unwrap boilerplate
fn fetch_metric(task string) int {
    if task.len == 0 { >> errors.new("empty task name") }
    << task.len * 42
}

fn worker(task string, ch chan int) {
    val := fetch_metric(task) >>> (err) { << } // Mandatory safe local handling without `if err != nil`
    ch <- val                                  // Type-safe channel messaging
}

fn main() int {
    ch := chan int{cap: 2}
    xu worker("latency", ch) // Native `xu` keyword spawns lightweight coroutine
    xu worker("memory", ch)
    println(<-ch + <-ch)     // Fan-in channel aggregation
    << 0                     // Deterministic teardown, zero GC pauses, static AOT native build
}
```

> **Why Developers Love It**:
> 1. **Symbolic Flow Control**: `<<` returns, `>>` throws, `<<<` exits. Goodbye verbose legacy keywords.
> 2. **Ergonomic Error Flow**: Handled at the call site with `>>> (err) { ... }` (or propagated with `>>>`). Eliminates screen-cluttering `if err != nil` and catastrophic runtime `unwrap()` panics.
> 3. **Native Lightweight Concurrency**: `xu worker()` coroutines + `chan` channels provide effortless Go-like concurrency.
> 4. **Compile-time Static Safety**: Tracked via ownership & borrow inference. **Zero garbage collection (Zero-GC)**, zero pauses, and ultra-lean deterministic memory consumption.

A writable reference name `r: $&T` can satisfy an `&T` expectation: write
`read(r)` or `let view: &T = r`. The shared view keeps the parent frozen against
conflicting writes and moves through its last use, including stored views and
call results. Conflicting shared and writable arguments in one call are rejected.
Implicit downgrade currently requires a local reference name and the identical
direct pointee type. Declare a mutable binding once with `$x := value` (or
`let $x: T = value`); use plain `x` afterward. Ordinary values need `&x` for a
shared borrow or `$&x` for a writable borrow, whose reference type is `$&T`.
Reuse reference names as `r`, or write `&*r` for an explicit reborrow.
Automatic borrowing from ordinary values is not implemented.
Low-level hardware & baremetal contracts: OS kernels and device drivers operate via raw pointers `*raw T`, whose dereferencing requires explicit `unsafe { ... }` blocks (e.g. `p := addr as *raw u32; unsafe { *p = val }`), completely bypassed by borrow inference; MMIO uses built-in `volatile_read` / `volatile_write` barriers; struct layouts accept `@repr("C", align: N)` alignment and `@repr("C", packed)` zero-padding; baremetal sources specify `$freestanding` to sever host syscall and libc ties.

See [Borrowing and memory model guide](https://xulang.org/docs/lang/memory/) for the current rules.

---

## 🎯 Pain Points & "Why Xu?"

As software engineers building high-performance systems and services, we are constantly forced to choose between flawed trade-offs:

### 1. The Dilemmas We Solve

- **Pain Point 1: Garbage Collection Latency Spikes & Memory Bloat**
  - *Status Quo*: Go and Java are productive, but GC pauses (STW) and unpredictable latency jitter are deal-breakers in low-latency gateways, trading engines, and embedded targets.
  - *The Xu Fix*: **Zero GC Runtime**. Pure AOT compilation. Ownership tracks memory at compile time and frees it deterministically on scope exit. Zero pauses, zero GC spikes.
- **Pain Point 2: The Battle with "Explicit Lifetime Annotation Hell"**
  - *Status Quo*: C/C++ leaves you vulnerable to dangling pointers, memory corruption, and UAF bugs. Rust is safe, but explicit lifetime parameters (`'a`, `'b`) and complex type gymnastics drastically slow down development speed.
  - *The Xu Fix*: **Implicit Ownership Inference & Borrow Checking**. No explicit lifetime annotations in application code. Natural value semantics for slices give you both safety and velocity.
- **Pain Point 3: Screen-Filling Boilerplate & Nested Error Wrappers**
  - *Status Quo*: Go codebases are flooded with repetitive `if err != nil`. Rust wraps types inside multiple `Result<T, E>` / `Option` layers.
  - *The Xu Fix*: **Symbolic `>>` combined with mandatory `>>> (err) { ... }`**, providing lightweight, clean, and safe error propagation.
- **Pain Point 4: Fragmented Toolchains & Setup Friction**
  - *Status Quo*: Stitching together CMake, Make, package managers, and platform linkers is notoriously fragile.
  - *The Xu Fix*: **Single-Binary Closed Loop**. Everything—compiler, test runner, formatter (`xu fmt`), documentation generator (`xu doc`), and self-rendered GUI setup wizards—is built right in.

### 2. Hardcore Technical Comparison

| Key Dimension | C / C++ | Go | Rust | **Xu** |
| :--- | :--- | :--- | :--- | :--- |
| **Memory Management** | Manual malloc/free<br>*(Leaks & dangling pointers)* | Runtime GC<br>*(STW latency pauses & memory bloat)* | Compile-time ownership<br>*(Explicit lifetime `'a` annotations)* | **Compile-time ownership<br>(Zero-GC / Deterministic drops)** |
| **Runtime Overhead** | Zero-cost abstractions | Heavy (GC engine + scheduler runtime) | Zero-cost abstractions | **Zero-cost (No GC engine / Pure native machine code)** |
| **Cognitive Load** | Vulnerable to UB & race conditions | Simple, but `nil` panics persist | Steep learning curve (Borrow checker fights) | **Minimal (No lifetime annotations / Clean symbolic flow)** |
| **Concurrency Model** | OS threads / External libraries | CSP coroutines (`go`) + channels (`chan`) | Threads / Async runtimes (Function coloring) | **Native lightweight coroutines (`xu`) + typed `chan`** |
| **Error Handling** | Error codes / Exceptions *(Implicit)* | `if err != nil` *(Cluttered boilerplate)* | `Result<T, E>` + `?` operator | **Symbolic flow: `>>` throw + `>>> (err)` mandatory handling** |
| **Flow Control** | `return` / `break` / `continue` | `return` / `break` / `continue` | `return` / Tail expressions | **Symbolic flow: `<<` return / `>>` throw / `<-` break** |
| **Toolchain Cohesion**| Fragmented (CMake/Make/Conan) | Integrated out-of-the-box | Integrated (Cargo) | **Single-binary loop (Built-in build/test/fmt/doc)** |
| **Cross-Platform Setup**| Complex toolchain & linker dependencies | Official installer / manual PATH config | Requires rustup & external network scripts | **Standalone GUI Setup wizards / One-click setup** |
| **Baremetal & Kernel Dev**| Manual linkage & inline asm, unsafe | Unsupported (Tied to GC & runtime) | Supported (`no_std`), but heavy lifetimes | **Native support (`freestanding` / `#core`)<br>Zero-GC deterministic drops + Inferred lifetimes** |

---

## 🚀 Zero-Friction Quick Start

### Option 1: Instant Browser Sandbox (Zero Install)

Jump directly into the **[xulang.org Online Playground](https://xulang.org/playground/)**. The client-side WebAssembly sandbox supports a subset of Xu, including basic types, control flow, structs, borrow diagnostics, and cooperative channel scheduling. See the playground's capability guide for its scope; real multithreading, network I/O, native C FFI, and desktop UI require the native SDK.

### Option 2: One-Liner Fast Install (Recommended)

Xu provides standalone installers with embedded compilers and standard library sources that automatically register persistent system environment variables:

- **macOS / Linux** (One command in terminal):
  ```bash
  # Detects architecture, downloads, and configures environment automatically
  curl -fsSL https://xulang.org/install.sh | bash
  ```
  *Or download standalone binaries from [Releases](https://github.com/xulang-org/xu/releases):*
  ```bash
  chmod +x xu-setup-linux-x64 && ./xu-setup-linux-x64 -y
  ```

- **Windows** (GUI Wizard or PowerShell):
  - **GUI Wizard**: Download `xu-setup-windows-x64.exe` from [Releases](https://github.com/xulang-org/xu/releases) and double-click to run the zero-dependency self-rendered wizard.
  - **ARM64 console installer**: Download `xu-setup-windows-arm64.exe` from [Releases](https://github.com/xulang-org/xu/releases) and run `.\xu-setup-windows-arm64.exe --yes` in PowerShell.
  - SDK installers declare current-user execution and can start from a normal terminal. Installing for all users still requires administrator privileges.
  - **PowerShell One-Liner**:
    ```powershell
    irm https://xulang.org/install.ps1 | iex
    ```

> Open a new terminal and type `xu --version` to run from anywhere.

### Option 3: 30-Second Hello World

```bash
# 1. Create source file
cat << 'EOF' > main.xu
@main

fn main() int {
    println("Hello, World! Welcome to Xu.")
    << 0
}
EOF

# 2. Run immediately
xu run main.xu

# 3. Compile ahead-of-time to an optimized native binary
xu build main.xu -o myapp
./myapp
```

### Documentation

- [Getting started](https://xulang.org/docs/start/)
- [CLI reference](https://xulang.org/docs/cli/), including optimization, testing, and XACP
- [Standard library and package API](https://xulang.org/api/)
- [Native modules and borrowed spans](https://xulang.org/docs/native/)
- [Local LLM inference example](https://github.com/xulang-org/examples/blob/main/llm_engine/README.md) for the development compiler
- [Security Policy](SECURITY.md) — Vulnerability reporting, hardening, and `XU-CT-CONTRACT v1`
- [Stability & Compatibility](STABILITY.md) — v1.0 SemVer promise, platform tiers, and API guarantees

The documentation and API source live in [xulang-org/xulang-org](https://github.com/xulang-org/xulang-org).

---

## Phone applications

Xu generates ARM64 application projects for iOS devices, the iOS
Simulator and Android.

```sh
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android
```

Each output contains a platform build script and a compiled Xu application object.
The `#ui/phone` design layer includes touch targets, bottom navigation, adaptive
scaffolds, cards, grouped rows and bottom sheets. The UI profile renders Draw
frames in a local system WebView Canvas and supports text input through the
system IME.
See [Phone prerequisites and boundaries](src/ui/host/phone/README.md) and the
[mobile design gallery](https://github.com/xulang-org/examples/blob/main/phone_gallery/README.md).

---

## 🖥️ Baremetal OS & Kernel Development

Xu natively supports **operating system kernels, embedded firmware, and bare-metal driver development**. Through a strictly isolated layered architecture, Xu preserves **zero-GC deterministic destruction** and **implicit ownership inference (no manual lifetime annotations)** in normal code, while isolating hardware-level manipulation to the bottom 5% of code:

* **Freestanding Unhosted Mode**:
  * Source directive `$freestanding`, project manifest `xu.xun` (`profile: freestanding`), or CLI flags `--profile=freestanding` / `--no-std` completely sever dependencies on host OS syscalls, runtime schedulers, and libc.
* **Strictly Isolated Hardware Contracts**:
  * **Raw Pointers (`*raw T`)**: Dereferencing requires explicit `unsafe { ... }` blocks; ownership and borrow inference skips raw pointers entirely, preserving zero friction for standard application code;
  * **Volatile MMIO Barriers**: Built-in `volatile_read` and `volatile_write` primitives prevent dead-code elimination (DCE) and loop-invariant code motion (LICM);
  * **Precise Memory Layout Controls**: `@repr("C", align: 4096)` for 4KB page directory tables (PML4 / Page Directory), and `@repr("C", packed)` for zero-padding hardware network packets and control descriptors.
* **Pure Core Subsystem Library (`#core`)**:
  * `#core/arch`: CPU privileged instructions (`cli`, `sti`, `hlt`, `pause`, `wfi`), control register access (`read_cr2/cr3`, `write_cr3`, `invlpg`, `set_vbar`, `set_trap_vector`), IDT interrupt gate descriptors (`load_idt`), 8259A PIC remapping (`pic_remap`), and 8254 PIT timer initialization;
  * `#core/sync`: Interrupt-safe spinlocks `IrqSpinlock` and `Spinlock` paired with RAII guards `IrqGuard` and `SpinGuard` for **zero-GC deterministic lock release and interrupt restoration upon scope exit**;
  * `#core/task`: Cross-architecture 192-byte 16-byte aligned `TaskContext`, atomic context switching (`switch_context`), full register trap snapshot structures (`TrapFrame`), and syscall dispatch entries (`syscall_entry`);
  * `#core/virtio`: Pure static VirtIO MMIO driver framework, VirtQueue descriptor rings, `VirtioBlkDriver` (disk block device), and `VirtioNetDriver` (virtual network card);
  * `#core/mem` & `#core/alloc`: Zero-allocation memory intrinsics (`memset`/`memcpy`/`memcmp`) and pluggable allocator contracts (`GlobalAlloc`).
* **Instant Kernel Project Scaffolding**:
  ```bash
  # Initialize a fresh baremetal kernel project (scaffolds xu.xun, main.xu, linker.ld, and multi-arch Makefile)
  xu init --baremetal my_os
  cd my_os

  # Build lean baremetal kernel ELF binaries across architectures (~1.9 KB to 2.4 KB image size)
  make
  # Or run directly in the QEMU emulator
  make qemu
  ```

---

## 🗺️ Project Roadmap

The published SDK is the baseline for this roadmap. See [Status & Limitations](https://xulang.org/docs/status/) for target-specific runtime boundaries.

- [x] **Pure Xu Self-Hosting and Native AOT**: Bootstrap from a published Xu SDK, verify a fixed point, and directly emit native machine code and WebAssembly
- [x] **Compile-Time Ownership and Borrow Inference**: Deterministic resource cleanup; 0.9.4 completes checking for nested expressions and loop back edges
- [x] **Native Coroutines & Channels**: `xu` keyword scheduling paired with typed `chan` communication; 100/100 multi-task select concurrency gate closed
- [x] **Cryptographic Suite Completeness**: SM2/SM3/SM4/SM9 full-suite conformance; SM9 pairing stack frame reduced by 71.5% with zero compile warnings
- [x] **Symbolic Flow & Error Handling**: `<<` return, `>>` throw, and mandatory local `>>> (err) { ... }` guards
- [x] **Multi-Platform Code Generation**: Windows / macOS / Linux, ARM64 / x64 / LoongArch64 / RISC-V, WASM, and bare-metal targets
- [x] **Operating System Kernel & Bare-Metal Support**: Freestanding compilation profile, `#core` pure static subsystem (arch/mem/sync/task/alloc/virtio), interrupt-safe spinlocks, atomic context switching, VirtIO driver framework, and one-command scaffolding (`xu init --baremetal`)
- [x] **SDK Installation and Self-Updates**: Windows wizard, macOS PKG, cross-platform single-file Setup, and `xu up/update`
- [x] **Reproducible Module Dependencies**: `init/get/install`, MVS, locks/vendor, proxies, offline/frozen builds, and a trusted-key checksum client
- [x] **LSP and Editor Integration**: `xu-lsp` and VS Code/Cursor extensions; diagnostics, member completion, signature help, hover, definitions, references, document/workspace symbols, code actions, inlay hints, rename, and formatting
- [x] **Generics and SSA Optimization Foundations**: Monomorphization without the four-type-parameter cap, scalar SSA promotion, ARM64 SSA loop kernels, and loop rotation
- [x] **Compiler Diagnostics and Verification**: Per-pass MIR verification, MIR dumps, pattern-hit counters, and named-pattern controls
- [x] **Infrastructure Packages**: The separate packages module provides 29 extensions including MySQL, Postgres, Redis, ClickHouse, Kafka, and SQLite
- [x] **Traceable Cross-Language Benchmarks**: 153 workloads on six ARM64/x86-64 platforms, retaining measured compiler versions, provenance, and output verification
- [x] **Integrated Interactive Source Debugger**: `xu debug` drives DWARF source breakpoints, call stacks, typed local and compound-type variable inspection via LLDB/GDB with non-interactive batch mode, and symbolized panic backtraces
- [x] **Further Optimizer Expansion**: Deeper SSA scalar promotion with struct-record admission proofs, TVM-inspired tile planning, low-bit LUT-GEMM, and pipelined operator fusion
- [ ] **Complete Target-Machine Runtime Validation**: Native SDK installation gates cover macOS ARM64/x64, Linux ARM64/x64, and Windows x64/ARM64. Extend library, networking, concurrency, and desktop runtime checks on each target; LoongArch64 and RISC-V SDKs are cross-built.
- [ ] **Public Package Infrastructure**: Trusted-key checksum verification, MVS, and proxy/vendor clients are implemented. Public proxy/checksum services and independent witnesses require separate deployment and availability validation.

---

## 🌟 Join the Community & Support Xu

Xu is an open-source, forward-looking systems programming language. If you believe in **Zero-GC extreme performance combined with ergonomic modern syntax**, we invite you to join us!

- ⭐ **Star the Repo**: If Xu resonates with your engineering philosophy, give us a **Star** on [GitHub](https://github.com/xulang-org/xu)—it fuels our development!
- 💬 **Feedback & Discussions**: Have feature requests or suggestions? Open a discussion or ticket on [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🤝 **Contribute & Pull Requests**: External contributions are welcome! Fork the repo, branch from `dev`, and submit a [Pull Request](https://github.com/xulang-org/xu/pulls) following [CONTRIBUTING.md](CONTRIBUTING.md).
- 📊 **Benchmark Insights**: Explore deep CPU and memory benchmarks across 153 workloads at [xulang.org/benchmarks](https://xulang.org/benchmarks).
- 📚 **Comprehensive Documentation**: Read guides, syntax specifications, and tutorials at [xulang.org](https://xulang.org).

---

## 📚 Academic References & Acknowledgments

Parts of Xu's compiler optimizer, code generator, tile and tensor kernels, runtime, standard library, and pure-Xu LLM engine are independent reference implementations inspired by and adapted from the following research papers and technical designs. We sincerely thank all authors and researchers for publishing their work openly and advancing systems, compiler, and machine learning engineering.

### Compiler Optimization & Code Generation

- **SLP Auto-Vectorization** (`src/xu/mir/opt_slp.xu`): Samuel Larsen & Saman Amarasinghe, [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320), PLDI 2000 — reference implementation of 128-bit intra-block SLP auto-vectorization.
- **Ext-TSP Basic Block Layout** (`src/xu/mir/opt_cfg.xu`): Andy Newell & Sergey Pupyrev, [*Improved Basic Block Reordering*](https://arxiv.org/abs/1809.04676), IEEE Transactions on Computers 2020 ([DOI](https://doi.org/10.1109/TC.2020.2982888)) — reference implementation of Extended-TSP hot-chain block layout.
- **PGO Binary Function Reordering** (`src/xu/driver/driver.xu`, `src/xu/driver/pgo.xu`, `src/xu/mir/opt_cfg.xu`): Maksim Panchenko, Rafael Auler, Bill Nell & Guilherme Ottoni, [*BOLT: A Practical Binary Optimizer for Data Centers and Beyond*](https://arxiv.org/abs/1807.06735), CGO 2019 ([DOI](https://doi.org/10.1109/CGO.2019.8661201)) — reference design for profile-guided function clustering and cold-block out-of-lining.
- **Static Branch Frequency Estimation** (`src/xu/mir/opt_cfg.xu`): Youfeng Wu & James R. Larus, [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725), MICRO 1994 — reference implementation of static CFG edge-weight estimation.
- **Static Branch Prediction & Call-Site Weighting** (`src/xu/codegen/regalloc.xu`): Thomas Ball & James R. Larus, [*Branch Prediction For Free*](https://doi.org/10.1145/155090.155119), PLDI 1993 — reference heuristics for call-site weighting in register allocation.
- **Correlated Jump Threading** (`src/xu/mir/opt_jump_thread.xu`): Rastislav Bodík, Rajiv Gupta & Mary Lou Soffa, [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929), PLDI 1997 — reference implementation of dominator- and range-based correlated jump threading.
- **Loop Invariant-Address Register Promotion** (`src/xu/mir/opt_licm.xu`): John Lu & Keith D. Cooper, [*Register Promotion in C Programs*](https://doi.org/10.1145/258915.258943), PLDI 1997 — reference implementation of loop invariant-address register promotion.
- **Iterative Dominance Computation** (`src/xu/mir/opt_gvn.xu`, `src/xu/mir/opt_jump_thread.xu`): Keith D. Cooper, Timothy J. Harvey & Ken Kennedy, [*A Simple, Fast Dominance Algorithm*](https://scholarship.rice.edu/handle/1911/96345), Rice University TR-06-33870 (2001/2006) — reference implementation of immediate dominator trees.
- **Dominator-Tree Global Value Numbering** (`src/xu/mir/opt_gvn.xu`): Preston Briggs, Keith D. Cooper & L. Taylor Simpson, [*Value Numbering*](https://doi.org/10.1002/%28SICI%291097-024X%28199706%2927:6%3C701::AID-SPE104%3E3.0.CO;2-0), Software—Practice & Experience 1997 — reference implementation of scoped dominator-tree GVN.
- **Linear Scan Register Allocation & Lifetime Holes** (`src/xu/codegen/regalloc.xu`): Massimiliano Poletto & Vivek Sarkar, [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250), ACM TOPLAS 1999; Christian Wimmer & Hanspeter Mössenböck, [*Optimized Interval Splitting in a Linear Scan Register Allocator*](https://doi.org/10.1145/1064979.1064998), VEE 2005 — reference implementation of linear-scan allocation with interval holes.
- **Integer Division by Invariant Constants** (`src/xu/mir/opt_divc.xu`): Torbjörn Granlund & Peter L. Montgomery, [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/773473.178249), PLDI 1994 (alongside Henry S. Warren Jr., *Hacker's Delight*, Ch. 10) — reference implementation of constant signed integer division/remainder lowering.

### Tile Compilation, Tensor Kernels & LLM Inference / Post-Training

- **Tensor Compilation & Tile Planning** (`src/tile/mod.xu`, `src/tile/dlpack.xu`): Tianqi Chen et al., [*TVM: An Automated End-to-End Optimizing Compiler for Deep Learning*](https://arxiv.org/abs/1802.04799), OSDI 2018 — reference inspiration for tile planning and DLPack zero-copy tensor interop.
- **Microarchitecture-Aware Tile Profiles** (`src/tile/profile.xu`): Junru Shao et al., [*Tensor Program Optimization with Probabilistic Programs*](https://arxiv.org/abs/2205.13603) (MetaSchedule), NeurIPS 2022; Perry Gibson & José Cano, [*Transfer-Tuning: Reusing Auto-Schedules for Efficient Tensor Program Code Generation*](https://arxiv.org/abs/2201.05587), PACT 2022 — reference inspiration for decoupling cache-hierarchy tile profiles from micro-kernel emitters.
- **Low-Bit Table-Lookup GEMM (LUT-GEMM)** (`src/tile/lut.xu`): Jianyu Wei et al., [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://arxiv.org/abs/2407.00088), EuroSys 2025 — reference implementation of 4-bit/2-bit lookup-table matrix multiplication.
- **Pipelined Operator Fusion & Online Softmax** (`src/tile/pipe.xu`, `examples/llm_engine/main.xu`): Yifan Zhao, Egan Johnson, Prasanth Chatarasi, Vikram Adve & Sasa Misailovic, [*Neptune: Advanced ML Operator Fusion for Locality and Parallelism on GPUs*](https://arxiv.org/abs/2510.08726), arXiv 2025; Maxim Milakov & Natalia Gimelshein, [*Online normalizer calculation for softmax*](https://arxiv.org/abs/1805.02867), arXiv 2018 — reference implementation of fused reduction passes and online softmax normalization.
- **PagedAttention KV Cache** (`examples/llm_engine/main.xu`, `src/xu/mir/lower_tensor_attn.xu`, `src/xu/mir/ai/attention.xu`): Woosuk Kwon et al., [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://arxiv.org/abs/2309.06180), SOSP 2023 — reference implementation of paged KV caching and SIMD paged attention kernels.
- **Transformer, SSM & Quantization Building Blocks** (`src/tensor/ops.xu`, `src/tensor/float.xu`, `examples/llm_engine/main.xu`):
  - Jianlin Su et al., [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864) (RoPE), Neurocomputing 2024.
  - Bowen Peng et al., [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071), ICLR 2024.
  - Biao Zhang & Rico Sennrich, [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467) (RMSNorm), NeurIPS 2019.
  - Noam Shazeer, [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202) (SwiGLU / GeGLU), arXiv 2020.
  - Albert Gu & Tri Dao, [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752), COLM 2024.
  - DeepSeek-AI, [*DeepSeek-V2: A Strong, Economical, and Efficient Mixture-of-Experts Language Model*](https://arxiv.org/abs/2405.04434) (Multi-head Latent Attention / MLA), arXiv 2024.
  - Yaniv Leviathan, Matan Kalman & Yossi Matias, [*Fast Inference from Transformers via Speculative Decoding*](https://arxiv.org/abs/2211.17192), ICML 2023.
  - Paulius Micikevicius et al., [*FP8 Formats for Deep Learning*](https://arxiv.org/abs/2209.05433) (E4M3 / E5M2), arXiv 2022.
- **Post-Training & Optimization** (`src/tensor/ops.xu`, `examples/llm_engine/main.xu`):
  - Edward J. Hu et al., [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685), ICLR 2022.
  - Rafael Rafailov et al., [*Direct Preference Optimization: Your Language Model is Secretly a Reward Model*](https://arxiv.org/abs/2305.18290) (DPO), NeurIPS 2023.
  - Zhihong Shao et al., [*DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models*](https://arxiv.org/abs/2402.03300) (GRPO), arXiv 2024.
  - John Schulman et al., [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347) (PPO clipping), arXiv 2017.
  - Ilya Loshchilov & Frank Hutter, [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101) (AdamW), ICLR 2019.

### Standard Library, Cryptography & Core Algorithms

- **Sorting** (`src/sort/mod.xu`): David R. Musser, [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23) (Introsort), Software—Practice & Experience 1997; Jon L. Bentley & M. Douglas McIlroy, [*Engineering a Sort Function*](https://doi.org/10.1002/spe.4380231105) (Tukey ninther pivot selection), Software—Practice & Experience 1993.
- **Suffix Array Construction** (`src/index/suffixarray/mod.xu`): Udi Manber & Gene Myers, [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058), SIAM Journal on Computing 1993.
- **String Searching** (`src/strings/mod.xu`): R. Nigel Horspool, [*Practical Fast Searching in Strings*](https://doi.org/10.1002/spe.4380100608) (Boyer–Moore–Horspool), Software—Practice & Experience 1980.
- **Alpha Compositing** (`src/image/draw/mod.xu`): Thomas Porter & Tom Duff, [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606), ACM SIGGRAPH 1984.
- **Pseudo-Random Number Generation** (`src/math/rand/mod.xu`): Sebastiano Vigna, [*An Experimental Exploration of Marsaglia's Xorshift Generators, Scrambled*](https://arxiv.org/abs/1402.6246) (`xorshift64*`), ACM TOMS 2016 ([DOI](https://doi.org/10.1145/2845077)).
- **Galois/Counter Mode** (`src/crypto/cipher/gcm.xu`): David A. McGrew & John Viega, [*The Security and Performance of the Galois/Counter Mode (GCM) of Operation*](https://eprint.iacr.org/2004/193), INDOCRYPT 2004 ([DOI](https://doi.org/10.1007/978-3-540-30556-9_27)).

### Runtime Data Structures, Concurrency & Package Resolution (Technical Notes)

- **SwissTable Hash Map** (`src/runtime/core/map.xu`): Matt Kulukundis (Google Abseil), [*SwissTable — Designing a Fast, Efficient, Cache-friendly Hash Table*](https://abseil.io/about/design/swisstables), CppCon 2017 — reference implementation of 8-slot SWAR control-byte probing.
- **Lock-Free Bounded Channel Ring** (`src/runtime/core/chan.xu`): Dmitry Vyukov, [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue), 1024cores — reference implementation of lock-free bounded channel ring buffers.
- **Minimal Version Selection** (`src/xu/driver/dep_graph.xu`): Russ Cox, [*Minimal Version Selection (MVS)*](https://research.swtch.com/vgo-mvs), 2018 — reference implementation of reproducible module dependency resolution.

---

## License

The Xu programming language is open source under the [MIT License](LICENSE).
