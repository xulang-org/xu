# Xu Language & Runtime Specification (Pre-1.0 Freeze Draft)

> **Status**: Pre-1.0 Freeze Draft aligned with the `0.20.x` self-hosted compiler (`VERSION` `0.20.27`).  
> This document defines the normative language, memory-safety, concurrency, coroutine-stack, FFI, and error-handling contracts targeted for **Xu `1.0.0`**.  
> See [STABILITY.md](STABILITY.md) for compatibility tiers and [SECURITY.md](SECURITY.md) for hardening and constant-time boundaries.

---

## 1. Lexical & Structural Rules

- **Package & Module Header**: Every `.xu` source file begins with a package declaration `@<name>` (e.g., `@main`, `@crypto/subtle`). Imports use `#<module>` (and `core #runtime/core` where runtime primitives are explicitly required).
- **Constants Placement**: Module-level `const` declarations appear at the top of the file before type and function declarations.
- **Bindings & Mutability**:
  - `x := expr` declares an immutable local binding.
  - `$x := expr` declares a mutable local binding.
  - Function parameters and struct fields are immutable by default; mutation requires an exclusive borrow (`$&T`) or mutable owner.
- **Symbolic Control Flow**:
  - `<< expr` — return value (or bare `<<` for void return).
  - `>> err` — throw an error from a throwing function.
  - `call(...) >>> (err) { ... }` — handle a thrown error locally; bare `call(...) >>>` propagates the error to the caller.
  - `->` — continue the innermost loop.
  - `<-` — break out of the innermost loop (or receive from a channel in expression position).
  - `<<< code` — terminate the process with exit status `code`.
- **Statement Boundaries**: Newlines terminate statements; semicolons are not used as statement terminators.

---

## 2. Types, Value Representation & Deterministic Evaluation

- **Native Unboxed Layout**: `int` is signed 64-bit (`i64`), `f64` is IEEE-754 binary64, `bool` is 1 byte, fixed arrays and structs are laid out flat without object headers or GC tags. `string` and slices `[]T` carry pointer, length, and capacity metadata with deterministic ownership.
- **Generics & Interfaces**: Generic functions and types (`#T`) are monomorphized at compile time. Interfaces (`struct@`) support method dispatch with explicit type assertions (`is` / `as`).
- **Evaluation Order**: Function arguments and compound assignment operands follow deterministic left-to-right semantics (with two-phase receiver evaluation preventing aliasing clobbers on mutable method calls).
- **Deterministic Destruction (`drop`)**: Owned values with `drop()` hooks or heap buffers are destroyed deterministically at lexical scope exit, loop iteration exit, early return (`<<`), or error unwind (`>>`), in reverse declaration order. No tracing GC runs.

---

## 3. Ownership, Borrowing & Escape Rules

Xu achieves Zero-GC memory safety **without requiring explicit lifetime annotations** on ordinary code by enforcing strict structural borrowing and provenance rules at compile time:

1. **Single Ownership & Move Semantics**: Non-copy owning values (structs with `drop`, heap containers, channels, closures capturing owners) move on transfer unless explicitly cloned (`~expr`) or borrowed. Use-after-move is a compile-time error.
2. **Borrow Forms**:
   - `&T` — shared, read-only borrow. Multiple simultaneous shared borrows are permitted; mutation through `&T` or upgrading `&T` to `$&T` is forbidden.
   - `$&T` — exclusive, writable borrow. While live, the owner and overlapping paths cannot be read, moved, or borrowed again.
3. **Disjoint Field Projection**: Borrowing disjoint struct fields (`&s.a` and `$&s.b`) is permitted simultaneously; overlapping borrows are rejected.
4. **Return & Escape Provenance**:
   - Returning a reference to a local variable (`<< &local`) or returning a struct containing references to local data is rejected at compile time.
   - Returning a reference derived from multiple ambiguous reference parameters without explicit lifetime annotation is rejected (`lifetime` / `reference` error).
   - Storing references inside maps or escaping containers is forbidden.

---

## 4. Structured Concurrency vs Detached Coroutines

Xu provides M:N cooperative/multi-core goroutine-style tasks (`xu f(...)`) and typed channels (`chan T`) with `select`, partitioned into two statically enforced safety regimes:

1. **Detached Coroutines (`xu f(args)`) — Move-Only**:
   - Outside `xu.scope`, **reference arguments (`&T`, `$&T`) are rejected at compile time** (`xu argument cannot be a reference type`).
   - Detached tasks receive owned copies/moved values (or thread-safe handles such as channels). This prevents dangling stack pointers across exiting parent frames without a GC or `'static` annotations.
2. **Structured Concurrency (`xu.scope { ... }`) — Scoped Borrow Pinning**:
   - Inside `xu.scope`, borrows passed to spawned tasks are statically pinned until the scope joins at exit; overlapping conflicting uses in the parent are rejected.
   - Passing a mutable borrow (`$&T`) to a scoped `xu` task inside a loop within `xu.scope` is rejected at compile time (`cannot pass mutable borrow to scoped xu task inside a loop inside xu.scope`).
   - `xu.scope` guarantees all child tasks spawned within the block complete before the pinned parent bindings drop or leave scope.

---

## 5. Coroutine Stack Tiers & C FFI Safety Contract

- **Default Full Stack**: Spawned coroutines default to a **1 MiB** virtual stack protected by a **16 KiB** guard page on Unix (`mprotect`) and `PAGE_GUARD` + TEB lazy-commit growth on Windows (`XU_CORO_STACK_SIZE` configures full stack size within runtime bounds `[64 KiB, 64 MiB]`). Windows tiny (`16 KiB`) and med (`64 KiB`) slabs likewise reserve per-stack `4 KiB PAGE_NOACCESS` guard pages underneath each committed stack slot.
- **Tiny Stack Opt-In (Compiler-Proven Only)**: The compiler may assign a coroutine to a `16 KiB` bounded slab (`task_spawn_tiny`) **only** when static call-graph analysis proves all of the following hold (`src/xu/lower/lower_chan.xu`):
  - No recursion or unknown/indirect/interface/function-value call targets;
  - Estimated transitive frame + local aggregate + channel headroom bound `<= 6,144 B` (leaving `> 10 KiB` margin inside `16 KiB`);
  - No `may_throw` / generic instance / `OR_CATCH` / `THROW` / `SELECT` / `CLONE` / `SLICE` / `MAP_INIT` / `INLINE_ASM` / `TYPE_AS` / `COALESCE`;
  - No `xu_scope` or `unsafe { ... }` blocks anywhere in the transitive body;
  - No `unsafe fn`, `extern` / FFI declaration (`types.ffi_node_of`), `#ffi` module function, or `runtime/core` OS/FFI bridge (`ffi_call`, `ffi_call2`, `ffi_open_lib`, `ffi_sym`, `ffi_sym_in`, `win_call`);
  - No `drop`-hooked types, maps, interfaces, closures, or dynamic boxes.
- **Unproven / FFI / `unsafe` Tasks**: Any coroutine violating any condition above **always** runs on a full-tier stack (default `1 MiB` guarded).

---

## 6. `unsafe` Contract & Undefined Behavior Boundaries

- Safe Xu code forbids raw pointer dereferencing (`*raw T`), direct unsafe memory loads/stores, calling `unsafe fn`, and spawning `unsafe fn` as a coroutine outside an explicit `unsafe { ... }` block or `unsafe fn`.
- Calling into C FFI (`extern "C"`) requires matching the foreign ABI exactly; violating aliasing, validity, alignment, lifetime, or thread-safety invariants inside `unsafe` or across FFI is **undefined behavior (UB)**.
- `unsafe` blocks do not disable borrow checking for ordinary safe bindings outside raw pointer operations.

---

## 7. Error Handling (`>>` / `>>>`) & Unwind Semantics

- Functions that can throw via `>>` are tracked statically (`may_throw`). Callers **must** either catch locally with `>>> (err) { ... }` or explicitly propagate with `>>>`.
- Uncaught throwing calls are a compile-time error.
- On throw propagation (`>>`), owned locals already initialized in the active scope execute deterministic `drop()` hooks before returning the error to the caller; fallback branches in `>>>` cannot revive values already moved before the call.

---

## 8. Pre-1.0 Freeze Checklist (Open Maintainer Decisions)

Before tagging `v1.0.0`, the following items must be finalized explicitly by the maintainers:

1. **License Model**: Confirm whether the core compiler, runtime, and Stable Core stdlib remain under `Xu Commercial License 1.0` (with published commercial licensing/SLA terms) or transition to an OSI-approved open-source license.
2. **Production TLS & Cryptography Provider**: Decide whether `1.0.0` defaults production TLS/asymmetric crypto to an audited system/native provider (e.g., OS TLS stacks / audited library bindings) while keeping pure-Xu protocols experimental, or completes full constant-time implementation + external audit.
3. **Tier-1 Debug & Diagnostics Completeness**: Windows PE32+ (`windows-x64`, `windows-arm64`) discardable W^X-safe DWARF v4 debug sections under `-g` and hardened `backtrace` frame-pointer guards are implemented; native Windows PDB/CodeView output and unified OS signal/SEH crash handlers remain tracked prior to `1.0.0`.
4. **Tier-1 Full Native CI Matrix**: Complete language, stdlib, concurrency, FFI, and self-host bootstrap verification across all six Tier-1 native runners (`macos`/`linux`/`windows` × `arm64`/`x64`).
