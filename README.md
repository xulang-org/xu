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
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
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

Xu's self-hosted compiler, ownership and borrow checker, MIR optimizer, register allocator, M:N runtime, cryptographic suite, compression/numeric libraries, and tensor/tile kernels build on decades of foundational research and open standards. See [REFERENCES.md](REFERENCES.md) for the full bibliography of papers, specifications, and technical reports (audited and updated before every release).

## 🤝 Community & License

- ⭐ **Star [xulang-org/xu](https://github.com/xulang-org/xu)** to follow releases and compiler milestones.
- 💬 **Report issues or propose ideas** on [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribute**: Fork the repository, branch from `dev`, and open a Pull Request following [CONTRIBUTING.md](CONTRIBUTING.md).

Licensed under the [Xu Commercial License 1.0](LICENSE) (free for personal, non-commercial, and evaluation use; commercial, production, and AI/ML training uses require a separate written commercial license — see [xulang.org](https://xulang.org)).
