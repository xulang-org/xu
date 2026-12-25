# Security Policy

## Supported Versions

The Xu Programming Language is preparing for the `1.x` release line while maintaining the current `0.20.x` pre-1.0 series (`VERSION` `0.20.27`). Security fixes are backported to the active supported branches listed below:

| Version Line | Status | Security Support |
| :--- | :--- | :--- |
| `1.x` | Upcoming v1.0 release line | Active security fixes and advisories upon release |
| `0.20.x` | Current pre-1.0 series (`0.20.27`) | Active security fixes until `1.0.0` stabilization |
| `< 0.20` | End of life | Unsupported; please upgrade to `0.20.x` |

See [SPEC.md](SPEC.md) for language/runtime safety contracts and [STABILITY.md](STABILITY.md) for compatibility guarantees and platform support tiers.

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub Issues or pull requests.**

- **Primary Reporting Channel**: Submit a private report via [GitHub Security Advisories](https://github.com/xulang-org/xu/security/advisories/new).
- **Alternative Maintainer Contact**: If you cannot use GitHub Security Advisories, reach the maintainers privately through the official project channels listed at [xulang.org](https://xulang.org) or [github.com/xulang-org/xu](https://github.com/xulang-org/xu).

Please include:
- A clear description of the vulnerability and affected component (compiler, runtime, standard library, package verification, or installer).
- Minimal reproduction steps, proof-of-concept source code, or build flags.
- Affected Xu version (`xu --version`) and target platform.

### Disclosure Timeline

- **Acknowledgment**: Within 3 business days (72 hours) of receipt.
- **Triage & Assessment**: Within 7 days, including severity evaluation and scope confirmation.
- **Coordinated Disclosure**: Fix development, release preparation, and advisory publication are targeted within 30 to 90 days depending on severity and complexity. Reporters will be credited in the advisory unless anonymity is requested.

## Security Scope & Guarantees

### 1. Compile-Time Memory Safety
- Safe Xu code enforces compile-time ownership tracking, borrow checking, and deterministic scope-exit resource cleanup without a runtime garbage collector (Zero-GC).
- Raw pointer dereferencing (`*raw T`) and direct low-level memory manipulation are isolated inside explicit `unsafe { ... }` blocks and FFI boundaries.

### 2. Binary Hardening
Compiled executables and SDK artifacts apply platform-native hardening defaults:
- **macOS**: `__DATA_CONST` read-only data segment, chained fixups, and ad-hoc/signed Mach-O binaries.
- **Linux**: Full RELRO, Position Independent Executables (PIE), and non-executable stack (`NX` / `PT_GNU_STACK`).
- **Windows**: `W^X` (Write XOR Execute) section protections and `.pdata` structured unwind metadata.

### 3. Supply Chain & Package Integrity
- **Deterministic Tree Hashing**: Module dependencies lock directory contents using `sha256-tree-v1` digests (`xu.lock`).
- **Signed Transparency Checkpoints**: Package checksum verification uses Ed25519-signed transparency log checkpoints with trusted-key verification and fork/conflict detection (`invalid checkpoint signature` / conflicting checkpoint rejection).

### 4. Constant-Time Cryptography Boundary (`XU-CT-CONTRACT v1`)
- The `#crypto/subtle` module defines the explicit **`XU-CT-CONTRACT v1`** boundary (`XU-CT-CLASS: constant-time-contracted`).
- **Contracted primitives**: `constant_time_compare`, `constant_time_byte_eq`, `constant_time_eq`, and `constant_time_select` are implemented with fixed iteration counts and branchless result selection for caller-provided public shapes. Note that a length mismatch in `constant_time_compare` is public-shape validation and may return early.
- **Zeroization verification**: `wipe_bytes` and `wipe_ints` are marked `@noinline @used` and verified by `scripts/check_crypto_constant_time_codegen.py` on both `linux-x64` and `linux-arm64` (default and `--no-opt`) to ensure non-stack memory store instructions remain emitted and are not eliminated by DSE/DCE.
- **Explicit exclusions**: `xor_bytes` is **not** in the contracted constant-time set.
- **Scope boundary & 1.0 production policy**: `XU-CT-CONTRACT v1` applies strictly to the contracted `#crypto/subtle` primitives; it does **not** make AES, `big.Int`, RSA, ECDSA/ECDH, SM2/SM3/SM4/SM9, or pure-Xu TLS/GMTLS constant-time. Higher-level pure-Xu cryptographic and TLS packages are **not constant-time-certified** until externally audited or backed by an audited system TLS/crypto provider.

### 5. Coroutine Stack Isolation & C FFI Safety
- Spawned coroutines default to **1 MiB** virtual stacks with **16 KiB** guard pages on Unix (`mprotect`) and `PAGE_GUARD` + TEB lazy-commit growth on Windows. Windows `16 KiB` tiny and `64 KiB` med coroutine slabs also reserve per-stack `4 KiB PAGE_NOACCESS` hardware guard pages via `VirtualAlloc(MEM_RESERVE)` and commit only the stack region above the guard page.
- With `-g`, ELF64, Mach-O, and Windows PE32+ (`windows-x64`, `windows-arm64`) emit DWARF v4 debug info; Windows PE32+ places `.debug_line`, `.debug_info`, `.debug_abbrev`, and `.debug_str` in read-only discardable sections (`0x42000040`) preserving strict `W^X`.
- The compiler's static tiny-stack analysis (`src/xu/lower/lower_chan.xu`) restricts `16 KiB` bounded slab allocation strictly to provably non-recursive, non-throwing, bounded-frame pure-Xu leaf/small-call graphs; any coroutine containing `unsafe { ... }`, `unsafe fn`, `extern` / C FFI declarations, `#ffi` calls, `runtime/core` OS/FFI bridges (`ffi_call`, `ffi_call2`, `ffi_open_lib`, `ffi_sym`, `ffi_sym_in`, `win_call`), indirect/interface calls, `xu.scope`, `select`, or `drop`-hooked types is statically excluded and runs on a full-tier guarded stack.
