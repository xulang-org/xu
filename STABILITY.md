# Stability & Compatibility Policy

## v1.0.0 SemVer & Compatibility Promise

The Xu Programming Language adheres to [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`). While the current pre-1.0 series (`0.20.x`, `VERSION` `0.20.27`) finalizes v1.0 readiness, `v1.0.0` establishes a strict backwards-compatibility promise across all `1.x` minor and patch releases (`1.y.z`).

See [SPEC.md](SPEC.md) for the pre-1.0 language & runtime specification and [SECURITY.md](SECURITY.md) for supported security lines and hardening guarantees.

Across the `1.x` release line, backwards compatibility is guaranteed for:
- **Core Language Syntax & Semantics**: Existing valid core language constructs, type semantics, and control flow.
- **Error-Handling Semantics**: Symbolic return (`<<`), throw (`>>`), and mandatory local catch/propagate (`>>>`) behavior.
- **Ownership & Borrow Checking Rules**: Compile-time ownership tracking, borrow inference, and deterministic drop semantics (narrowing soundness fixes for demonstrably invalid memory usage remain permitted when required for safety).
- **CLI Subcommands & Core Flags**: Primary toolchain entrypoints (`xu build`, `xu run`, `xu test`, `xu fmt`, `xu doc`, `xu init`, `xu get`, `xu install`, `xu debug`, `xu lsp`, `xu up`/`xu update`) and stable CLI flags.
- **`xu.xun` Manifest Schema**: Existing manifest fields and module dependency resolution behavior.

See [SPEC.md](SPEC.md) and [SECURITY.md](SECURITY.md) for normative contracts and security boundaries.

## Platform Support Matrix

### Tier 1 — Fully Supported & Gate-Verified
Native CI execution, self-hosted compiler bootstrap, runtime validation, and SDK installation gates:
- `macos-arm64`
- `macos-x64`
- `linux-arm64`
- `linux-x64`
- `windows-x64`
- `windows-arm64`

### Tier 2 — Cross-Compiled & Packaged
Cross-compiled code generation, binary format verification, and SDK/project packaging:
- `linux-riscv64`
- `linux-loong64`
- `wasm32`
- `ios-arm64`
- `ios-simulator-arm64`
- `android-arm64`

### Tier 3 — Freestanding, Baremetal & Experimental
Un-hosted, freestanding, UEFI, embedded, and experimental target architectures:
- `none-x64`
- `none-arm64`
- `none-riscv64`
- `uefi-x64`
- `uefi-arm64`
- `none-riscv32`
- `none-thumb`
- `none-xtensa`

## API Stability Classification

### Stable Core Language & Standard Library
Covered by the `1.x` backwards-compatibility promise upon `1.0.0`:
- `runtime/core`
- `os`
- `io`
- `strings`
- `strconv`
- `bytes`
- `math`
- `sort`
- `time`
- `sync`
- `path/*`
- `errors`
- `ffi`
- `encoding/json`, `encoding/hex`, `encoding/base64`, `encoding/binary`, `encoding/csv`, `encoding/pem`, `encoding/asn1`
- `net`, `net/http` (core TCP/UDP/Unix/HTTP APIs)
- `crypto/subtle` (per `XU-CT-CONTRACT v1`), `crypto/sha256`, `crypto/sha512`, `crypto/hmac`, `crypto/rand`

### Evolving / Pre-1.0 Subsystems
The following specialized subsystems remain under active evolution and may introduce breaking changes across minor versions with documented migration notes until explicitly promoted to stable:
- `#ui/*`, `#window/*`, `#gpu/*` (desktop and mobile UI/graphics frameworks)
- `#tensor/*`, `#ai/*` (tensor runtime and inference layers)
- `#audio/*`, `#image/*`, `#media/*` (multimedia codecs and processing)
- `#script/*`, `#embedded/*`, `#xacp/*`, `#core/*` (scripting, freestanding/baremetal HAL, and protocol layers)
- Higher-level pure-Xu cryptographic and TLS protocol packages not yet externally audited (`#crypto/tls`, `#crypto/gmtls`, `#crypto/x509`, `#crypto/sm*`, `#crypto/rsa`, `#crypto/ecdsa`, `#crypto/ed25519`)

## Ecosystem Scope Boundary

**Xu `1.0.0` Core** consists of the self-hosted compiler, runtime, Stable Core standard library listed above, and integrated toolchain (`xu` CLI, `lsp`, `fmt`, `doc`, and package/checksum tooling).

Companion repositories in `xulang-org` (such as `xuos`, `nexus`, `xum`, `horizon`, `xllm`, `fatext`, and `xu-ui-design`) evolve independently under their own maturity labels and release cadences and are not covered by the Xu `1.0.0` core compatibility promise.

## Deprecation Policy

- **Advance Warning**: Any stable language construct, standard library API, CLI flag, or `xu.xun` manifest field slated for removal must first be marked deprecated and emit a deprecation warning for **at least one minor release** (`1.y`) prior to removal.
- **Removal Window**: Breaking removals of deprecated stable APIs or behaviors occur only at the **next major version** boundary (e.g., `2.0.0`).
- **Release Notes**: Deprecations, replacements, and migration guidance are documented in [RELEASES.md](RELEASES.md).
