# Security Policy

## Supported Versions

The Xu Programming Language is preparing for the `1.x` release line while maintaining the current `0.14.x` pre-1.0 series (`VERSION` `0.14.3`). Security fixes are backported to the active supported branches listed below:

| Version Line | Status | Security Support |
| :--- | :--- | :--- |
| `1.x` | Upcoming v1.0 release line | Active security fixes and advisories upon release |
| `0.14.x` | Current pre-1.0 series (`0.14.3`) | Active security fixes until `1.0.0` stabilization |
| `< 0.14` | End of life | Unsupported; please upgrade to `0.14.x` |

See [STABILITY.md](STABILITY.md) for compatibility guarantees and platform support tiers.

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
- **Explicit exclusions**: `xor_bytes` is **not** in the contracted constant-time set.
- **Scope boundary**: `XU-CT-CONTRACT v1` applies strictly to the contracted `#crypto/subtle` primitives; it does **not** make AES, `big.Int`, RSA, ECDSA/ECDH, or other higher-level cryptographic consumers constant-time.
