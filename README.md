<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">The Xu Programming Language</h1>

<p align="center">
  <b>Zero-GC Systems Performance, Inferred Ownership, and Native Concurrency — From Bare-Metal Kernels to AI &amp; Native Apps</b><br>
  <sub>A self-hosted AOT systems language with its own multi-architecture backends — no LLVM dependency, no garbage collector, no lifetime annotation gymnastics.</sub>
</p>

<p align="center">
  <b>English</b> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Online Playground (No Install)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>6-Platform Benchmark Dashboard</b></a> &nbsp;•&nbsp;
  <a href="#-quick-start">🚀 <b>30s Quick Start</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Release Notes</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Download Installers</b></a>
</p>

---

> **Official SDK Downloads**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — See [Release Notes](RELEASES.md) for changelogs, platform coverage, and migration notes.

## ⚡ Xu at a Glance

### 1. Structured Concurrency, Zero-Copy Views & Symbolic Errors

Compile-time borrow safety and M:N multi-core parallelism — without a GC, `if err != nil` clutter, or explicit lifetime parameters:

```xu
@main
#errors

// Symbolic flow: `<<` returns, `>>` throws; no `if err != nil` or `unwrap()` panics
fn score_shard(tag string, view $&[$]int) int {
    if tag.len == 0 { >> errors.new("empty shard tag") }
    $sum := 0
    for i in 0:view.len {
        view[i] = view[i] * 2
        sum += view[i]
    }
    << sum
}

fn run_shard(tag string, view $&[$]int, out chan int) {
    total := score_shard(tag, view) >>> (err) {
        println("shard error: " + err.msg())
        out <- 0
        <<
    }
    out <- total
}

fn main() int {
    $batch := [10, 20, 30, 40]
    out := chan int{cap: 2}
    // Structured concurrency + zero-copy disjoint mutable views (zero GC)
    xu.scope {
        $sp := batch.split_mut(2)
        xu run_shard("west", $&sp.left, out)
        xu run_shard("east", $&sp.right, out)
    }
    total := <-out + <-out
    println("total=${total}") // total=200
    << 0
}
```

### 2. Linear Resource Obligations & Disjoint Field Borrows

Enforce that leases, locks, and FFI handles are discharged on every control-flow path at compile time (`@obligation` / diagnostic `XU024`), while borrowing disjoint struct subfields side by side:

```xu
@main

// Compile-time linear obligation: omitting `.release()` fails compilation (XU024)
@obligation
struct BusLock {
    channel int
}

fn (l BusLock) release() {
    ch := l.channel
    println("bus channel #${ch} released")
}

struct Counters {
    rx int
    tx int
}

fn main() int {
    // Path-sensitive disjoint mutable borrows of struct fields (no lifetime annotations)
    $c := Counters{rx: 12, tx: 4}
    rx := $&c.rx
    tx := $&c.tx
    *rx += 8
    *tx += 6
    r := c.rx
    t := c.tx
    println("rx=${r} tx=${t}") // rx=20 tx=10

    lock := BusLock{channel: 3}
    lock.release()
    << 0
}
```

> **Memory & Hardware Contract**: Ordinary code uses inferred ownership (`&x` shared, `$&x` exclusive) with deterministic scope drops and zero GC. Only the bottom layer (OS kernels, MMIO drivers, C FFI) uses `*raw T` inside explicit `unsafe { ... }` blocks, `volatile_read` / `volatile_write`, `@repr("C", align: N)`, `@repr("C", packed)`, and `$freestanding`. See the [Memory Model Guide](https://xulang.org/docs/lang/memory/).

---

## 🎯 Why Xu? Six Core Capabilities

1. **Zero-GC Ownership Without Lifetime Annotation Hell**
   Compile-time ownership and borrow inference, 512-ary path-sensitive disjoint field borrows, `Opt#&T` ref-payload enums, non-owning `split_mut` (`[$]T`) views, Perceus-inspired slice drop-guided reuse (`opt_drop_reuse`), and compile-time `@obligation` / `@acquire` / `@release` linear contracts.
2. **Native M:N Multi-Core Concurrency & Structured Scopes**
   Built-in M:N scheduler across Linux, macOS, and Windows (x64 & ARM64), call-graph bounded 16 KiB micro-coroutines, stack-to-stack zero-copy channel rendezvous, lexical `xu.scope` borrowing, and `sync.Shared#T` atomic shared handles.
3. **Visible, Boilerplate-Free Control & Error Flow**
   `<<` returns, `>>` throws, `>>>` propagates, `>>> (err) { ... }` handles at the call site, `<-` breaks, `->` continues, `<<<` exits, and `${name}` interpolates identifiers while leaving bare `$` literal.
4. **Self-Hosted Multi-Target AOT Compiler (Zero LLVM Dependency)**
   Fixed-point self-hosted compiler emitting native machine code directly to Mach-O (with built-in ad-hoc signing), ELF (PIE/RELRO/CET), PE32+ (`.pdata`/`.xdata`), XuOS `.xex`, `wasm32-wasi`, UEFI, and bare-metal MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`). Typical standalone native binaries are ~32–50 KiB, with `--fast` dev builds, `-j N` parallel codegen, PGO, and `--tensor-fusion`.
5. **One Language Across the Entire Stack**
   From `$freestanding` + 25 `#core/*` OS/hardware modules (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3, PSCI, SBI) and C FFI (`xu cbind`), to `#simd` / `#tile` / `#tensor` + multi-backend GPU (`Metal`, `CUDA`, `Vulkan`), pure-Xu post-quantum & national cryptography (`ML-KEM`, `ML-DSA`, `BLAKE3`, `HPKE`, `SM2/3/4/9`), native desktop (`--desktop`) & mobile (`--phone`) UI, and the XACP agentic control protocol.
6. **Single-Binary Closed-Loop Toolchain**
   `build`, `run`, `check` (`--diag-format=json`), `test`, `debug` (DWARF + LLDB/GDB), `introspect`, `cbind`, `init` / `get` / `install` (MVS + `xu.lock` + `--frozen`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup`, and `update` in one unified toolchain.

---

## ⚖️ Systems Language Comparison

| Dimension | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Memory Model & Safety** | Manual `malloc`/`free`<br>*(UB & UAF risk)* | Manual + explicit `Allocator`<br>*(Runtime safety modes, no borrow checker)* | Compile-time ownership<br>*(Explicit `'a` lifetime annotations)* | Tracing GC<br>*(STW pauses & heap overhead)* | **Compile-time ownership + borrow inference**<br>*(Zero-GC, `@obligation` linear checks, no `'a` syntax)* |
| **Runtime & Binary Size** | Zero runtime (~16–50 KiB) | Zero hidden runtime (~50–500 KiB) | Minimal runtime (~400+ KiB) | Heavy GC + scheduler (~2+ MiB) | **Zero GC, compact native (~32–50 KiB typical)** |
| **Concurrency** | OS threads / libraries | OS threads / explicit I/O | OS threads / `async` runtimes *(colored functions)* | Native goroutines + channels | **Native M:N `xu` coroutines + `chan` + `xu.scope`** |
| **Error & Control Flow** | Error codes / exceptions | Error unions (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **Symbolic `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Compiler & Cross-Build** | GCC / Clang + external sysroots | Built-in cross-compilation (LLVM + self-hosted) | LLVM + target toolchains (`rustup`) | Built-in cross-compilation (no CGo) | **Self-hosted AOT, zero LLVM, all targets built in** |
| **Generics & Comptime** | Templates / macros | First-class `comptime` | Traits + proc macros | Generics (no specialization) | **Monomorphized `#T` generics + `if const` / `for const` / `@fields(T)`** |
| **Bare-Metal & Kernels** | Native (unsafe everywhere) | Native (freestanding + `@asm`) | `no_std` (heavy lifetimes/unsafe) | Not designed for kernels | **Native `$freestanding` + 25 `#core/*` modules + isolated `unsafe`** |
| **Toolchain & Packages** | Fragmented (CMake/Make/Conan) | `zig build` + package zon | Unified (`cargo`) | Unified (`go`) | **Single-binary toolchain + MVS `xu.xun` / `xu.lock`** |
| **Batteries Included** | Minimal libc/STL | Focused stdlib | Minimal std + crates.io | Rich networking stdlib | **Rich stdlib + PQC/SM crypto + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 Proof in the Wild: Built with Xu

Real systems and ecosystem repositories engineered in Xu today:

| Project | What It Proves |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Pure-Xu freestanding x86_64 hybrid microkernel with 60 hardware-verified XNU/Darwin + POSIX subsystems (SMP, VFS, TCP/IP, Mach IPC, `.xex` loader). |
| [**Official Packages (`packages`)**](https://github.com/xulang-org/packages) | **55 official packages (`v1.63.1`)**: MySQL, PostgreSQL, pure-Xu `dlopen` SQLite, Redis, Kafka, S3, OpenAI/Anthropic/Gemini, MCP, A2A, Agent, RAG, Guardrails, Eval, `voice_tts`, and multi-backend GPU (`gpu`, `metal`, `llm_metal`, `cuda_native`, `vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU-first pure-Xu multimedia, audio/video processing, and broadcast engine. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Pure-Xu 2D/3D game engine (`#gpu` + `#window`, PBR + CSM shadows, 3D collision & physics, GLB/OBJ/STL, native editor). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Federated Human + AI Agent post-quantum E2EE network (`ristretto255` ring signatures, hybrid `X25519 + ML-KEM-768` PQ-TreeKEM, pure-Xu TLS 1.3 + ACME v2). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 cross-language workloads** (0 Xu failures) measured across 6 OS × Arch CI platforms against C (Clang), Rust (`rustc`), and Go — e.g., `1.00x` C, `0.92x` Rust, and `0.59x` Go full-suite geomean wall time on `macos-arm64`. |
| [**Examples**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**Website**](https://github.com/xulang-org/xulang-org) | Runnable examples (including local GGUF LLM inference), `xu-lsp` editor integration, and the browser WebAssembly playground at [xulang.org](https://xulang.org). |

---

## 🚀 Quick Start

### 1. Instant Browser Playground (Zero Install)

Try Xu directly in the **[xulang.org Online Playground](https://xulang.org/playground/)**. The WebAssembly sandbox runs a subset of Xu (types, control flow, structs, borrow diagnostics, cooperative channels, and canvas UI demos); multi-core threads, native networking, C FFI, GPU, and desktop apps use the native SDK.

### 2. Install the Native SDK

- **macOS / Linux**:
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows (PowerShell or GUI Wizard)**:
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  Or download `xu-setup-windows-x64.exe` (self-rendered GUI wizard) or `xu-setup-windows-arm64.exe` (`--yes`) from [GitHub Releases](https://github.com/xulang-org/xu/releases).

### 3. Build, Run, Test & Cross-Compile in 30 Seconds

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # Compile & run immediately
xu test .                                          # Execute fn test_* suites
xu build . -o hello_xu                             # Optimized native AOT executable
xu build . --target linux-arm64 -o hello_arm64     # Zero-setup cross-compilation
xu build . --target wasm32-wasi -o hello.wasm      # WebAssembly WASI target
```

### 4. Desktop, Mobile & Bare-Metal Targets

```bash
# Native desktop bundle (macOS .app, Windows .exe, Linux ELF; combinable with --xacp)
xu build app/ --desktop -o MyApp

# Mobile projects (iOS device/simulator & Android ARM64; --phone-profile ui|game)
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# Freestanding bare-metal OS kernel scaffold (~2 KiB ELF image, QEMU ready)
xu init --baremetal my_os && cd my_os && make qemu
```

See [CLI Reference](https://xulang.org/docs/cli/), [Desktop UI Guide](https://xulang.org/docs/ui/), [Phone Guide](src/ui/host/phone/README.md), and [OS & Bare-Metal Guide](https://xulang.org/docs/os/).

---

## 🗺️ Roadmap

Baseline: published SDK releases. See [Status & Limitations](https://xulang.org/docs/status/) for exact per-platform boundaries.

- [x] **Self-Hosted Native AOT Compiler (Zero LLVM)**: Fixed-point self-hosting emitting ARM64, x86-64, LoongArch64, RISC-V 64, XuOS `.xex`, WASI, UEFI, and MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`)
- [x] **Precision Ownership, Borrows & Linear Obligations**: 512-ary path-sensitive field borrows, `Opt#&T` ref enums, `split_mut` (`[$]T`), `opt_drop_reuse`, `@obligation` / `@acquire` / `@release` contracts, and `XU_DEBUG_FREE` allocator verification
- [x] **Multi-Core M:N Concurrency & Structured Scopes**: Default M:N scheduler on Linux/macOS/Windows, 16 KiB bounded-stack micro-coroutines, zero-copy rendezvous channels, `xu.scope`, and `sync.Shared#T`
- [x] **Compiler & Optimizer Pipeline**: `--fast` dev mode, `-j N` parallel codegen, PGO, greedy regalloc, NEON/AVX2 vectorization, `--tensor-fusion`, jump tables, and offline Z3 MIR equivalence checks
- [x] **Freestanding OS & Hardware Substrate**: `$freestanding`, 25 `#core/*` modules (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3/PSCI/SBI), `@interrupt`, `@repr("C")`, inline `asm!`, and `xu init --baremetal`
- [x] **Modern & Post-Quantum Cryptography**: Pure-Xu `ML-KEM`, `ML-DSA`, `HPKE`, `BLAKE3`, `ristretto255`, `ring`, `X25519`, `Ed25519`, TLS 1.3, and `SM2/SM3/SM4/SM9/ZUC/GMTLS`
- [x] **Native UI, GPU, AI & XACP**: Desktop (`--desktop`), Mobile (`--phone`), `#gpu`/`#window`, `#simd`/`#tile`/`#tensor`, 55 official packages (`v1.63.1`), and XACP agentic control
- [x] **Developer Tooling & Benchmarks**: `xu debug` (DWARF + LLDB/GDB), `xu introspect` + `xu-lsp 0.4.0`, `--diag-format=json`, `xu cbind`, reproducible MVS packages, and 161-workload 6-platform cross-language benchmarks against C (Clang), Rust (`rustc`), and Go
- [ ] **Complete Target-Machine Runtime Validation**: Expand live hardware test matrices across all 6 hosted OS × Arch targets plus cross-built LoongArch64, RISC-V, and MCU boards
- [ ] **Public Package Registry & Witness Services**: Host public `XUPROXY` / `XUSUMDB` services and independent transparency witnesses (client verification is already implemented)

---

## 📚 Documentation & Policies

- **Docs & Tutorials**: [Getting Started](https://xulang.org/docs/start/) · [Syntax](https://xulang.org/docs/lang/syntax/) · [Memory Model](https://xulang.org/docs/lang/memory/) · [Concurrency](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [API Reference](https://xulang.org/api/) · [Native FFI](https://xulang.org/docs/native/)
- **Project Governance**: [Release Notes](RELEASES.md) · [Security Policy (`XU-CT-CONTRACT v1`)](SECURITY.md) · [Stability & SemVer Policy](STABILITY.md) · [Contributing](CONTRIBUTING.md)
- **Benchmarks**: [Live 6-Platform Dashboard](https://xulang.org/benchmarks) · [Benchmark Suite Source](https://github.com/xulang-org/bench)

## 📖 References & Acknowledgments

Xu's self-hosted compiler, ownership and borrow checker, MIR optimizer, register allocator, M:N runtime, cryptographic suite, compression/numeric libraries, and tensor/tile kernels stand on the shoulders of decades of foundational research across programming languages, compilers, systems, cryptography, algorithms, and machine learning. We extend sincere thanks to the authors of the papers, specifications, and technical reports below, as well as the broader research and standards communities (ACM PLDI / POPL / OOPSLA / SOSP / EuroSys / TOPLAS, IEEE CGO / MICRO / EuroS&P / TC, IACR, IETF, NIST, NeurIPS, ICLR, and beyond). In addition to the academic literature below, Xu's design and engineering practices also benefited from the [Rust RFCs](https://rust-lang.github.io/rfcs/) (ownership/NLL), the [Go Runtime & MVS](https://research.swtch.com/vgo) design, and [Abseil SwissTables](https://abseil.io/about/design/swisstables).

### Compiler Frontend, Ownership & Borrow Analysis

- **Non-Lexical Lifetimes & Two-Phase Borrows**: Niko Matsakis et al. (Rust RFC 2094 / RFC 2025), [*Non-Lexical Lifetimes*](https://rust-lang.github.io/rfcs/2094-nll.html) & [*Nested Method Calls*](https://rust-lang.github.io/rfcs/2025-nested-method-calls.html) — implemented in `src/xu/borrow/borrow.xu`, `src/xu/borrow/borrow_stmt.xu`, and `src/xu/checker/fn_check.xu`.
- **Abstract Interpretation Fixpoints & Place Capability Graphs (PCG)**: Patrick Cousot & Radhia Cousot (ACM POPL 1977), [*Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*](https://doi.org/10.1145/512950.512973); Zachary Grannan, Aurel Bílá, Jonáš Fiala, Jasper Geer, João Pereira de Medeiros, Peter Müller, Alexander J. Summers (ACM OOPSLA 2025), [*Place Capability Graphs: A General-Purpose Model of Rust's Ownership and Borrowing Guarantees*](https://doi.org/10.1145/3763122) ([arXiv:2503.21691](https://arxiv.org/abs/2503.21691)) — disjoint field-path projection and Kleene loop borrow fixpoints in `src/xu/borrow/path.xu` and `src/xu/borrow/loop.xu`, alongside linear `@obligation` types and compile-time const generics in `src/xu/checker/scope_move.xu`, `src/xu/checker/const_generic.xu`, and `src/xu/opt/opt_layout.xu`.

### MIR Optimization, Vectorization & Register Allocation

- **Dominator Tree Construction**: Keith D. Cooper, Timothy J. Harvey, Ken Kennedy (Rice University / SPE 2001), [*A Simple, Fast Dominance Algorithm*](https://hdl.handle.net/1911/96345) — implemented in `src/xu/opt/analysis.xu`.
- **Strength Reduction for Integer Division & Correlated Jump Threading**: Torbjörn Granlund & Peter L. Montgomery (ACM PLDI 1994), [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/178243.178249); Rastislav Bodík, Rajiv Gupta, Mary Lou Soffa (ACM PLDI 1997), [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929) — implemented in `src/xu/opt/opt_divc.xu` and `src/xu/opt/opt_jump_thread.xu`.
- **Superword-Level Parallelism (SLP) & Look-Ahead SLP**: Samuel Larsen & Saman Amarasinghe (ACM PLDI 2000), [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320); Vasileios Porpodas, Rodrigo C. O. Rocha, Luís F. W. Góes (IEEE/ACM CGO 2018), [*Look-Ahead SLP: Auto-vectorization in the Presence of Commutative Operations*](https://doi.org/10.1145/3168807) — implemented in `src/xu/opt/opt_slp.xu`, `src/xu/opt/opt_slp_la.xu`, and predicated SIMD loop vectorization in `src/xu/opt/opt_loop_vec.xu`.
- **Drop-Guided In-Place Memory Reuse (Perceus)**: Alex Reinking, Ningning Xie, Leonardo de Moura, Daan Leijen (ACM PLDI 2021), [*Perceus: Garbage Free Reference Counting with Reuse*](https://doi.org/10.1145/3453483.3454032) — ownership drop-to-reuse lowering in `src/xu/opt/opt_drop_reuse.xu`.
- **Static Branch Prediction & Ext-TSP Basic Block Layout**: Youfeng Wu & James R. Larus (IEEE/ACM MICRO 1994), [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725); Andy Newell & Sergey Pupyrev (IEEE Transactions on Computers, 2020), [*Improved Basic Block Reordering*](https://doi.org/10.1109/TC.2020.2982888) — implemented in `src/xu/opt/opt_cfg.xu`.
- **Linear-Scan & Single-Pass Fast Register Allocation**: Massimiliano Poletto & Vivek Sarkar (ACM TOPLAS, 1999), [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250); Christian Wimmer & Michael Franz (IEEE/ACM CGO 2010), [*Linear Scan Register Allocation on SSA Form*](https://doi.org/10.1145/1772954.1772979); Tobias Schwarz, Tobias Kamm, Alexis Engelke (2025), [*TPDE: A Fast Adaptable Compiler Back-End Framework*](https://arxiv.org/abs/2505.22610) — implemented in `src/xu/codegen/regalloc.xu`, `src/xu/codegen/regalloc_fast.xu`, and WASM local coloring in `src/xu/codegen/wasm_opt.xu`.
- **Transparency Logs & Verifiable Checksum Databases**: IETF [*RFC 6962 (Certificate Transparency)*](https://www.rfc-editor.org/rfc/rfc6962) — Merkle transparency log client verification in `src/internal/sumdb/mod.xu` and `src/xu/driver/dep_sumdb.xu`.

### Runtime, Concurrency, Memory & Hashing

- **M:N Concurrency, Lock-Free MPMC Channels & Open-Addressing Maps**: C. A. R. Hoare (CACM, 1978), [*Communicating Sequential Processes*](https://doi.org/10.1145/359576.359585); Dmitry Vyukov (2010), [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue); Matt Kulukundis (CppCon 2017 / Abseil), [*SwissTable*](https://abseil.io/about/design/swisstables) — implemented in `src/runtime/core/sched.xu`, `src/runtime/core/chan.xu`, and `src/runtime/core/map.xu`.
- **Segregated-Fit & Buddy Allocators**: Kenneth C. Knowlton (CACM, 1965), [*A Fast Storage Allocator*](https://doi.org/10.1145/365628.365655) — implemented in `src/runtime/core/core.xu` and `src/core/alloc/mod.xu`.
- **Slicing-by-8 CRC & Fast Non-Cryptographic Hashing**: Michael E. Kounavis & Frank L. Berry (IEEE ISCC 2005 / IEEE TC 2008), [*A Systematic Approach to Building High Performance Software-Based CRC Generators*](https://doi.org/10.1109/TC.2008.158) — implemented in `src/hash/crc32/mod.xu`, `src/hash/crc64/mod.xu`, alongside XXHash/XXH3 in `src/hash/xxhash/mod.xu`.

### Modern & Post-Quantum Cryptography & Network Protocols

- **Post-Quantum Lattice Cryptography & Hybrid KEM**: NIST [*FIPS 203 (ML-KEM)*](https://doi.org/10.6028/NIST.FIPS.203), NIST [*FIPS 204 (ML-DSA)*](https://doi.org/10.6028/NIST.FIPS.204), and Manuel Barbosa, Deirdre Connolly, João Diogo Duarte, Aaron Kaiser, Peter Schwabe, Karolin Varner, Bas Westerbaan (IACR ePrint 2024/039), [*X-Wing: The Hybrid KEM You've Been Looking For*](https://eprint.iacr.org/2024/039) — implemented in `src/crypto/mlkem/mod.xu`, `src/crypto/mldsa/mod.xu`, and `src/crypto/kem/mod.xu`.
- **Elliptic Curves, Ristretto255, Pairings & Ring Signatures**: Daniel J. Bernstein (PKC 2006), [*Curve25519: New Diffie-Hellman Speed Records*](https://doi.org/10.1007/11745853_14); Daniel J. Bernstein et al. (CHES 2011), [*High-speed high-security signatures*](https://doi.org/10.1007/978-3-642-23951-9_9); Daniel J. Bernstein, Mike Hamburg, Anna Krasnova, Tanja Lange (ACM CCS 2013), [*Elligator: Elliptic-curve points indistinguishable from uniform random strings*](https://doi.org/10.1145/2508859.2516734); Mike Hamburg (IACR ePrint 2015/625), [*Ed448-Goldilocks, a new elliptic curve*](https://eprint.iacr.org/2015/625); IETF [*RFC 7748*](https://www.rfc-editor.org/rfc/rfc7748), [*RFC 8032*](https://www.rfc-editor.org/rfc/rfc8032), [*RFC 9496 (Ristretto255)*](https://www.rfc-editor.org/rfc/rfc9496); Paulo S. L. M. Barreto & Michael Naehrig (SAC 2005), [*Pairing-Friendly Elliptic Curves of Prime Order*](https://doi.org/10.1007/11693383_22); Frederik Vercauteren (IEEE TIT, 2010), [*Optimal Pairings*](https://doi.org/10.1109/TIT.2009.2034912); Joseph K. Liu, Victor K. Wei, Duncan S. Wong (ACISP 2004), [*Linkable Spontaneous Anonymous Group Signature*](https://doi.org/10.1007/978-3-540-27800-9_28) — implemented in `src/crypto/ed25519/mod.xu`, `src/crypto/ed448/mod.xu`, `src/crypto/ecdh/mod.xu`, `src/crypto/ristretto255/mod.xu`, `src/crypto/sm9/pairing.xu`, and `src/crypto/ring/mod.xu`.
- **Symmetric Ciphers, Hashing, Memory-Hard KDFs & Transport Security**: NIST [*FIPS 197 (AES)*](https://doi.org/10.6028/NIST.FIPS.197), NIST [*FIPS 202 (SHA-3 / Keccak)*](https://doi.org/10.6028/NIST.FIPS.202), IETF [*RFC 8439 (ChaCha20-Poly1305)*](https://www.rfc-editor.org/rfc/rfc8439), [*RFC 8452 (AES-GCM-SIV)*](https://www.rfc-editor.org/rfc/rfc8452), [*RFC 7693 (BLAKE2)*](https://www.rfc-editor.org/rfc/rfc7693), [*BLAKE3*](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf), Alex Biryukov, Daniel Dinu, Dmitry Khovratovich (IEEE EuroS&P 2016 / [*RFC 9106*](https://www.rfc-editor.org/rfc/rfc9106)), [*Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications*](https://doi.org/10.1109/EuroSP.2016.31), IETF [*RFC 7914 (scrypt)*](https://www.rfc-editor.org/rfc/rfc7914), [*RFC 8446 (TLS 1.3)*](https://www.rfc-editor.org/rfc/rfc8446), [*RFC 9180 (HPKE)*](https://www.rfc-editor.org/rfc/rfc9180), [*RFC 9113 (HTTP/2)*](https://www.rfc-editor.org/rfc/rfc9113), and [*RFC 6455 (WebSocket)*](https://www.rfc-editor.org/rfc/rfc6455) — implemented in `src/crypto/aes/mod.xu`, `src/crypto/cipher/`, `src/crypto/chacha20poly1305/mod.xu`, `src/crypto/sha3/mod.xu`, `src/crypto/blake2b/mod.xu`, `src/crypto/blake3/mod.xu`, `src/crypto/argon2/mod.xu`, `src/crypto/scrypt/mod.xu`, `src/crypto/tls/mod.xu`, `src/crypto/hpke/mod.xu`, `src/net/http2/`, and `src/net/websocket/`.

### Compression, Numerics, Sorting, Text & Imaging

- **Lossless Compression (ANS / Zstandard, Brotli, DEFLATE & BWT)**: Jarek Duda (2013), [*Asymmetric Numeral Systems*](https://arxiv.org/abs/1311.2540); IETF [*RFC 8878 (Zstandard)*](https://www.rfc-editor.org/rfc/rfc8878), [*RFC 7932 (Brotli)*](https://www.rfc-editor.org/rfc/rfc7932), [*RFC 1951 (DEFLATE)*](https://www.rfc-editor.org/rfc/rfc1951); Lawrence L. Larmore & Daniel S. Hirschberg (JACM, 1990), [*A Fast Algorithm for Optimal Length-Limited Huffman Codes*](https://doi.org/10.1145/79147.79150); Udi Manber & Gene Myers (SIAM J. Comput., 1993), [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058) — implemented in `src/compress/zstd/`, `src/compress/brotli/`, `src/compress/flate/mod.xu`, and `src/compress/bzip2/`.
- **Floating-Point Conversion, PRNGs & Arbitrary-Precision Math**: Ulf Adams (ACM PLDI 2018), [*Ryū: Fast Float-to-String Conversion*](https://doi.org/10.1145/3192366.3192369); Daniel Lemire (SPE, 2021), [*Number Parsing at a Gigabyte per Second*](https://doi.org/10.1002/spe.2984); William D. Clinger (ACM PLDI 1990), [*How to Read Floating Point Numbers Accurately*](https://doi.org/10.1145/93548.93557); David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772); Guy L. Steele Jr., Doug Lea, Christine H. Flood (ACM OOPSLA 2014), [*Fast Splittable Pseudorandom Number Generators*](https://doi.org/10.1145/2714064.2660195); Peter L. Montgomery (Math. Comp., 1985), [*Modular Multiplication Without Trial Division*](https://doi.org/10.1090/S0025-5718-1985-0777282-X); Cornelius Lanczos (SIAM J. Numer. Anal., 1964), [*A Precision Approximation of the Gamma Function*](https://doi.org/10.1137/0701008) — implemented in `src/strconv/format_float.xu`, `src/strconv/parse_float.xu`, `src/strconv/fast_float.xu`, `src/math/rand/mod.xu`, `src/math/big/`, and `src/math/mod.xu`.
- **Sorting, Suffix Arrays, String Search & Regular Expressions**: Orson R. L. Peters (2021), [*Pattern-Defeating Quicksort*](https://arxiv.org/abs/2106.05123); Stefan Edelkamp & Armin Weiß (ESA 2016 / ACM JEA 2019), [*BlockQuicksort: Avoiding Branch Mispredictions in Quicksort*](https://doi.org/10.1145/3274660); David R. Musser (SPE, 1997), [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23); Ge Nong, Sen Zhang, Wai Hong Chan (IEEE TC, 2011), [*Two Efficient Algorithms for Linear Time Suffix Array Construction*](https://doi.org/10.1109/TC.2010.188); Maxime Crochemore & Dominique Perrin (JACM, 1991), [*Two-Way String-Matching*](https://doi.org/10.1145/116825.116845); Ken Thompson (CACM, 1968), [*Regular Expression Search Algorithm*](https://doi.org/10.1145/363347.363387); Russ Cox (2009), [*Regular Expression Matching: the Virtual Machine Approach*](https://swtch.com/~rsc/regexp/regexp2.html) — implemented in `src/sort/pdq.xu`, `src/sort/mod.xu`, `src/index/suffixarray/mod.xu`, `src/strings/view.xu`, `src/regexp/`, and elastic tabstops in `src/text/tabwriter/mod.xu`.
- **Image Codecs, Compositing & Color Quantization**: Yukihiro Arai, Takeshi Agui, Masayuki Nakajima (IEICE Trans., 1988), *A Fast DCT-SQ Scheme for Images*; Thomas K. Porter & Tom Duff (SIGGRAPH 1984), [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606); Paul S. Heckbert (SIGGRAPH 1982), [*Color Image Quantization for Frame Buffer Display*](https://doi.org/10.1145/965145.801294) — implemented in `src/image/jpeg/idct.xu`, `src/image/draw/mod.xu`, and `src/image/gif/mod.xu`.

### Tensor, Tile & AI Kernels

- **Low-Bit LUT-GEMM, Online Softmax & PagedAttention**: Jianyu Wei, Shijie Cao, Ting Cao, Lingxiao Ma, Lei Wang, Yanyong Zhang, Mao Yang (ACM EuroSys 2025), [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://doi.org/10.1145/3689031.3696099) ([arXiv:2407.00088](https://arxiv.org/abs/2407.00088)); Maxim Milakov & Natalia Gimelshein (2018), [*Online Normalizer Calculation for Softmax*](https://arxiv.org/abs/1805.02867); Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, et al. (ACM SOSP 2023), [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://doi.org/10.1145/3600006.3613165) — implemented in `src/tile/lut.xu`, `src/tile/pipe.xu`, and `src/xu/lower/lower_tensor_attn.xu`.
- **Modern Neural Architectures & Optimization Primitives**: Ashish Vaswani et al. (NeurIPS 2017), [*Attention Is All You Need*](https://arxiv.org/abs/1706.03762); Jianlin Su et al. (2021), [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864); Bowen Peng et al. (ICLR 2024), [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071); Biao Zhang & Rico Sennrich (NeurIPS 2019), [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467); Noam Shazeer (2020), [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202); Albert Gu & Tri Dao (2023), [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752); Angelos Katharopoulos et al. (ICML 2020), [*Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention*](https://arxiv.org/abs/2006.16236); Edward J. Hu et al. (ICLR 2022), [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685); Ilya Loshchilov & Frank Hutter (ICLR 2019), [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101); John Schulman et al. (2017), [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347); Rafael Rafailov et al. (NeurIPS 2023), [*Direct Preference Optimization*](https://arxiv.org/abs/2305.18290); Zhihong Shao et al. (2024), [*DeepSeekMath (GRPO)*](https://arxiv.org/abs/2402.03300) — implemented in `src/tensor/ops.xu`.

## 🤝 Community & License

- ⭐ **Star [xulang-org/xu](https://github.com/xulang-org/xu)** to follow releases and compiler milestones.
- 💬 **Report issues or propose ideas** on [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribute**: Fork the repository, branch from `dev`, and open a Pull Request following [CONTRIBUTING.md](CONTRIBUTING.md).

Licensed under the [MIT License](LICENSE).
