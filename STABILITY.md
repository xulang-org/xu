# Stability & Compatibility Policy

## v1.0.0 SemVer & Compatibility Promise

The Xu Programming Language adheres to [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`). While the current pre-1.0 series (`0.14.x`, `VERSION` `0.14.3`) finalizes v1.0 readiness, `v1.0.0` establishes a strict backwards-compatibility promise across all `1.x` minor and patch releases (`1.y.z`).

Across the `1.x` release line, backwards compatibility is guaranteed for:
- **Core Language Syntax & Semantics**: Existing valid core language constructs, type semantics, and control flow.
- **Error-Handling Semantics**: Symbolic return (`<<`), throw (`>>`), and mandatory local catch/propagate (`>>>`) behavior.
- **Ownership & Borrow Checking Rules**: Compile-time ownership tracking, borrow inference, and deterministic drop semantics (narrowing soundness fixes for demonstrably invalid memory usage remain permitted when required for safety).
- **CLI Subcommands & Core Flags**: Primary toolchain entrypoints (`xu build`, `xu run`, `xu test`, `xu fmt`, `xu doc`, `xu init`, `xu get`, `xu install`, `xu debug`, `xu lsp`, `xu up`/`xu update`) and stable CLI flags.
- **`xu.xun` Manifest Schema**: Existing manifest fields and module dependency resolution behavior.

See [SECURITY.md](SECURITY.md) for supported security lines and hardening guarantees.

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
- `net/*`
- `encoding/*`
- `crypto/*`
- `path/*`
- `ffi`
- `errors`

### Evolving / Pre-1.0 Subsystems
The following specialized subsystems remain under active evolution and may introduce breaking changes across minor versions with documented migration notes until explicitly promoted to stable:
- `#ui/*` (desktop and mobile UI framework)
- `#tensor/*` (tensor runtime and kernel primitives)
- `#ai/*` (AI and inference layers)
- `#core/*` (freestanding / baremetal hardware abstraction layer)

## Deprecation Policy

- **Advance Warning**: Any stable language construct, standard library API, CLI flag, or `xu.xun` manifest field slated for removal must first be marked deprecated and emit a deprecation warning for **at least one minor release** (`1.y`) prior to removal.
- **Removal Window**: Breaking removals of deprecated stable APIs or behaviors occur only at the **next major version** boundary (e.g., `2.0.0`).
- **Release Notes**: Deprecations, replacements, and migration guidance are documented in [RELEASES.md](RELEASES.md).
