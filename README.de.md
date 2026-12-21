<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Die Programmiersprache Xu</h1>

<p align="center">
  <b>Zero-GC-Systemleistung, inferierte Eigentümerschaft und native Nebenläufigkeit — Vom Bare-Metal-Kernel bis zu KI &amp; nativen Apps</b><br>
  <sub>Eine selbstgehostete AOT-Systemsprache mit eigenen Multi-Architektur-Backends — ohne LLVM-Abhängigkeit, ohne Garbage Collector, ohne manuelle Lifetime-Annotationen.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <b>Deutsch</b> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Online-Playground (Ohne Installation)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>6-Plattform-Benchmark-Dashboard</b></a> &nbsp;•&nbsp;
  <a href="#-schnellstart">🚀 <b>30s Schnellstart</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Release Notes</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Installer herunterladen</b></a>
</p>

---

> **Offizielle SDK-Downloads**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — Siehe [Release Notes](RELEASES.md) für Changelogs, Plattformabdeckung und Migrationshinweise.

## ⚡ Xu auf einen Blick

### 1. Strukturierte Nebenläufigkeit, Zero-Copy-Views & Symbolische Fehlerbehandlung

Borrow-Sicherheit zur Kompilierzeit und M:N-Multicore-Parallelität — ohne GC, ohne `if err != nil`-Ballast und ohne explizite Lifetime-Parameter:

```xu
@main
#errors

// Symbolischer Kontrollfluss: `<<` gibt zurück, `>>` wirft Fehler; kein `if err != nil` oder `unwrap()`-Panic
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
    // Strukturierte Nebenläufigkeit + disjunkte veränderbare Zero-Copy-Views (Zero-GC)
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

### 2. Lineare Ressourcenverträge & Disjunkte Feldausleihen

Erzwingen Sie zur Kompilierzeit, dass Leases, Locks und FFI-Handles auf jedem Kontrollflusspfad freigegeben werden (`@obligation` / Diagnose `XU024`), während disjunkte Struct-Felder nebeneinander ausgeliehen werden:

```xu
@main

// Lineare Kompilierzeit-Verpflichtung: Fehlendes `.release()` scheitert mit Diagnose XU024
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
    // Pfadsensitive disjunkte veränderbare Ausleihen von Struct-Feldern (ohne Lifetime-Annotationen)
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

> **Speicher- & Hardware-Vertrag**: Regulärer Code nutzt inferierte Eigentümerschaft (`&x` geteilt, `$&x` exklusiv) mit deterministischem Scope-Drop und Zero-GC. Nur die unterste Schicht (OS-Kernel, MMIO-Treiber, C-FFI) verwendet `*raw T` innerhalb expliziter `unsafe { ... }`-Blöcke, `volatile_read` / `volatile_write`, `@repr("C", align: N)`, `@repr("C", packed)` und `$freestanding`. Siehe den [Speichermodell-Leitfaden](https://xulang.org/docs/lang/memory/).

---

## 🎯 Warum Xu? Sechs Kernfähigkeiten

1. **Zero-GC-Eigentümerschaft ohne Lifetime-Annotations-Hölle**
   Eigentümerschafts- & Borrow-Inferenz zur Kompilierzeit, 512-äre pfadsensitive disjunkte Feldausleihen, `Opt#&T`-Referenz-Payload-Enums, nicht-besitzende `split_mut` (`[$]T`)-Views, Perceus-inspirierte Slice-Wiederverwendung (`opt_drop_reuse`) und lineare `@obligation` / `@acquire` / `@release`-Verträge.
2. **Native M:N-Multicore-Nebenläufigkeit & Strukturierte Scopes**
   Integrierter M:N-Scheduler für Linux, macOS und Windows (x64 & ARM64), Call-Graph-begrenzte 16-KiB-Mikrokoroutinen, Stack-zu-Stack-Zero-Copy-Kanal-Rendezvous, lexikalisches `xu.scope`-Borrowing und atomare geteilte Handles `sync.Shared#T`.
3. **Sichtbarer Kontroll- & Fehlerfluss ohne Boilerplate**
   `<<` gibt zurück, `>>` wirft Fehler, `>>>` propagiert, `>>> (err) { ... }` behandelt am Aufrufort, `<-` bricht ab (`break`), `->` fährt fort (`continue`), `<<<` beendet und `${name}` interpoliert Bezeichner, während ein alleinstehendes `$` wörtlich bleibt.
4. **Selbstgehosteter Multi-Target-AOT-Compiler (Ohne LLVM)**
   Fixpunkt-selbstgehosteter Compiler, der nativen Maschinencode direkt für Mach-O (mit integrierter Ad-hoc-Signierung), ELF (PIE/RELRO/CET), PE32+ (`.pdata`/`.xdata`), XuOS `.xex`, `wasm32-wasi`, UEFI und Bare-Metal-MCU-ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`) erzeugt. Typische eigenständige Binaries sind ~32–50 KiB groß, mit `--fast`-Dev-Builds, parallelem Codegen `-j N`, PGO und `--tensor-fusion`.
5. **Eine Sprache für den gesamten Stack**
   Von `$freestanding` + 25 `#core/*`-OS-/Hardware-Modulen (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3, PSCI, SBI) und C-FFI (`xu cbind`) bis zu `#simd` / `#tile` / `#tensor` + Multi-Backend-GPU (`Metal`, `CUDA`, `Vulkan`), reiner Xu-Post-Quanten- & nationaler Kryptographie (`ML-KEM`, `ML-DSA`, `BLAKE3`, `HPKE`, `SM2/3/4/9`), nativer Desktop- (`--desktop`) & Mobile-UI (`--phone`) sowie dem agentischen Steuerungsprotokoll XACP.
6. **Single-Binary-Closed-Loop-Toolchain**
   `build`, `run`, `check` (`--diag-format=json`), `test`, `debug` (DWARF + LLDB/GDB), `introspect`, `cbind`, `init` / `get` / `install` (MVS + `xu.lock` + `--frozen`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup` und `update` in einer einheitlichen Toolchain.

---

## ⚖️ Vergleich der Systemprogrammiersprachen

| Dimension | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Speichermodell & Sicherheit** | Manuelles `malloc`/`free`<br>*(UB- & UAF-Risiko)* | Manuell + expliziter `Allocator`<br>*(Laufzeit-Sicherheitsmodi, kein Borrow-Checker)* | Compilezeit-Eigentümerschaft<br>*(Explizite `'a`-Lifetime-Annotationen)* | Tracing-GC<br>*(STW-Pausen & Heap-Overhead)* | **Compilezeit-Eigentümerschaft + Borrow-Inferenz**<br>*(Zero-GC, lineare `@obligation`-Prüfungen, keine `'a`-Syntax)* |
| **Runtime & Binary-Größe** | Keine Runtime (~16–50 KiB) | Keine versteckte Runtime (~50–500 KiB) | Minimale Runtime (~400+ KiB) | Schwerer GC + Scheduler (~2+ MiB) | **Zero-GC, kompakte native Binaries (~32–50 KiB typisch)** |
| **Nebenläufigkeit** | OS-Threads / Bibliotheken | OS-Threads / explizites I/O | OS-Threads / `async`-Runtimes *(gefärbte Funktionen)* | Native Goroutines + Kanäle | **Native M:N-`xu`-Koroutinen + `chan` + `xu.scope`** |
| **Fehler- & Kontrollfluss** | Fehlercodes / Exceptions | Error Unions (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **Symbolisch `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Compiler & Cross-Build** | GCC / Clang + externe Sysroots | Integrierte Cross-Kompilierung (LLVM + selbstgehostet) | LLVM + Ziel-Toolchains (`rustup`) | Integrierte Cross-Kompilierung (ohne CGo) | **Selbstgehostetes AOT, ohne LLVM, alle Targets eingebaut** |
| **Generics & Comptime** | Templates / Makros | Erstklassiges `comptime` | Traits + Proc-Makros | Generics (ohne Spezialisierung) | **Monomorphisierte `#T`-Generics + `if const` / `for const` / `@fields(T)`** |
| **Bare-Metal & Kernel** | Nativ (überall unsafe) | Nativ (`freestanding` + `@asm`) | `no_std` (schwere Lifetimes/unsafe) | Nicht für Kernel konzipiert | **Natives `$freestanding` + 25 `#core/*`-Module + isoliertes `unsafe`** |
| **Toolchain & Pakete** | Fragmentiert (CMake/Make/Conan) | `zig build` + Paket-ZON | Einheitlich (`cargo`) | Einheitlich (`go`) | **Single-Binary-Toolchain + MVS `xu.xun` / `xu.lock`** |
| **Integriertes Ökosystem** | Minimale libc/STL | Fokussierte Stdlib | Minimale Std + crates.io | Umfangreiche Netzwerk-Stdlib | **Umfangreiche Stdlib + PQC/SM-Krypto + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 Praxiserprobt: Mit Xu gebaut

Reale Systeme und Ökosystem-Repositories, die heute in Xu entwickelt werden:

| Projekt | Was es beweist |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Reiner Xu-Freestanding-x86_64-Hybrid-Mikrokernel mit 60 hardwareverifizierten XNU/Darwin- + POSIX-Subsystemen (SMP, VFS, TCP/IP, Mach IPC, `.xex`-Loader). |
| [**Offizielle Pakete (`packages`)**](https://github.com/xulang-org/packages) | **55 offizielle Pakete (`v1.63.1`)**: MySQL, PostgreSQL, reines Xu-`dlopen`-SQLite, Redis, Kafka, S3, OpenAI/Anthropic/Gemini, MCP, A2A, Agent, RAG, Guardrails, Eval, `voice_tts` und Multi-Backend-GPU (`gpu`, `metal`, `llm_metal`, `cuda_native`, `vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU-first Multimedia-, Audio/Video-Verarbeitungs- und Broadcast-Engine in reinem Xu. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Reine Xu-2D/3D-Spiel-Engine (`#gpu` + `#window`, PBR + CSM-Schatten, 3D-Kollision & -Physik, GLB/OBJ/STL, nativer Editor). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Föderiertes post-quantensicheres E2EE-Netzwerk für Menschen & KI-Agenten (`ristretto255`-Ringsignaturen, hybrides `X25519 + ML-KEM-768` PQ-TreeKEM, reines Xu TLS 1.3 + ACME v2). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 Cross-Language-Workloads** (0 Xu-Fehler), gemessen auf 6 OS × Arch CI-Plattformen gegen C (Clang), Rust (`rustc`) und Go — z. B. `1.00x` C, `0.92x` Rust und `0.59x` Go im Full-Suite-Geomean auf `macos-arm64`. |
| [**Beispiele**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**Website**](https://github.com/xulang-org/xulang-org) | Ausführbare Beispiele (inkl. lokaler GGUF-LLM-Inferenz), `xu-lsp`-Editor-Integration und der Browser-WebAssembly-Playground unter [xulang.org](https://xulang.org). |

---

## 🚀 Schnellstart

### 1. Sofortiger Browser-Playground (Ohne Installation)

Testen Sie Xu direkt im **[xulang.org Online-Playground](https://xulang.org/playground/)**. Die WebAssembly-Sandbox führt ein Subset von Xu aus (Typen, Kontrollfluss, Structs, Borrow-Diagnosen, kooperative Kanäle und Canvas-UI-Demos); Multicore-Threads, natives Networking, C-FFI, GPU und Desktop-Apps nutzen das native SDK.

### 2. Natives SDK installieren

- **macOS / Linux**:
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows (PowerShell oder GUI-Assistent)**:
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  Oder laden Sie `xu-setup-windows-x64.exe` (selbstgezeichneter GUI-Assistent) oder `xu-setup-windows-arm64.exe` (`--yes`) von [GitHub Releases](https://github.com/xulang-org/xu/releases) herunter.

### 3. Bauen, Ausführen, Testen & Cross-Kompilieren in 30 Sekunden

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # Sofort kompilieren & ausführen
xu test .                                          # fn test_* Test-Suites ausführen
xu build . -o hello_xu                             # Optimiertes natives AOT-Executable
xu build . --target linux-arm64 -o hello_arm64     # Cross-Kompilierung ohne externes Setup
xu build . --target wasm32-wasi -o hello.wasm      # WebAssembly-WASI-Target
```

### 4. Desktop-, Mobile- & Bare-Metal-Targets

```bash
# Natives Desktop-Bundle (macOS .app, Windows .exe, Linux ELF; kombinierbar mit --xacp)
xu build app/ --desktop -o MyApp

# Mobile-Projekte (iOS Gerät/Simulator & Android ARM64; --phone-profile ui|game)
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# Freestanding Bare-Metal-OS-Kernel-Grundgerüst (~2 KiB ELF-Image, QEMU-bereit)
xu init --baremetal my_os && cd my_os && make qemu
```

Siehe [CLI-Referenz](https://xulang.org/docs/cli/), [Desktop-UI-Leitfaden](https://xulang.org/docs/ui/), [Phone-Leitfaden](src/ui/host/phone/README.md) und [OS- & Bare-Metal-Leitfaden](https://xulang.org/docs/os/).

---

## 🗺️ Roadmap

Basislinie: veröffentlichte SDK-Releases. Siehe [Status & Einschränkungen](https://xulang.org/docs/status/) für genaue Grenzen je Plattform.

- [x] **Selbstgehosteter nativer AOT-Compiler (Ohne LLVM)**: Fixpunkt-Self-Hosting für ARM64, x86-64, LoongArch64, RISC-V 64, XuOS `.xex`, WASI, UEFI und MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`)
- [x] **Präzise Eigentümerschaft, Borrows & Lineare Verpflichtungen**: 512-äre pfadsensitive Feldausleihen, `Opt#&T`-Ref-Enums, `split_mut` (`[$]T`), `opt_drop_reuse`, `@obligation` / `@acquire` / `@release`-Verträge und `XU_DEBUG_FREE`-Allocator-Verifikation
- [x] **Multicore-M:N-Nebenläufigkeit & Strukturierte Scopes**: Standard-M:N-Scheduler unter Linux/macOS/Windows, 16-KiB-Mikrokoroutinen mit begrenztem Stack, Zero-Copy-Rendezvous-Kanäle, `xu.scope` und `sync.Shared#T`
- [x] **Compiler- & Optimierer-Pipeline**: `--fast`-Dev-Modus, paralleles `-j N`-Codegen, PGO, Greedy-Regalloc, NEON/AVX2-Vektorisierung, `--tensor-fusion`, Sprungtabellen und Offline-Z3-MIR-Äquivalenzprüfungen
- [x] **Freestanding-OS & Hardware-Substrat**: `$freestanding`, 25 `#core/*`-Module (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3/PSCI/SBI), `@interrupt`, `@repr("C")`, Inline-`asm!` und `xu init --baremetal`
- [x] **Moderne & Post-Quanten-Kryptographie**: Reines Xu `ML-KEM`, `ML-DSA`, `HPKE`, `BLAKE3`, `ristretto255`, `ring`, `X25519`, `Ed25519`, TLS 1.3 und `SM2/SM3/SM4/SM9/ZUC/GMTLS`
- [x] **Native UI, GPU, KI & XACP**: Desktop (`--desktop`), Mobile (`--phone`), `#gpu`/`#window`, `#simd`/`#tile`/`#tensor`, 55 offizielle Pakete (`v1.63.1`) und agentische XACP-Steuerung
- [x] **Entwickler-Tooling & Benchmarks**: `xu debug` (DWARF + LLDB/GDB), `xu introspect` + `xu-lsp 0.4.0`, `--diag-format=json`, `xu cbind`, reproduzierbare MVS-Pakete und 161-Workload-6-Plattform-Benchmarks gegen C (Clang), Rust (`rustc`) und Go
- [ ] **Vollständige Zielmaschinen-Laufzeitvalidierung**: Erweiterung der Live-Hardware-Testmatrizen über alle 6 gehosteten OS × Arch-Targets sowie cross-kompilierte LoongArch64-, RISC-V- und MCU-Boards
- [ ] **Öffentliche Paket-Registry & Witness-Dienste**: Hosting öffentlicher `XUPROXY`- / `XUSUMDB`-Dienste und unabhängiger Transparenz-Witnesses (Client-Verifikation ist bereits implementiert)

---

## 📚 Dokumentation & Richtlinien

- **Dokumentation & Tutorials**: [Erste Schritte](https://xulang.org/docs/start/) · [Syntax](https://xulang.org/docs/lang/syntax/) · [Speichermodell](https://xulang.org/docs/lang/memory/) · [Nebenläufigkeit](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [API-Referenz](https://xulang.org/api/) · [Native FFI](https://xulang.org/docs/native/)
- **Projekt-Governance**: [Release Notes](RELEASES.md) · [Sicherheitsrichtlinie (`XU-CT-CONTRACT v1`)](SECURITY.md) · [Stabilitäts- & SemVer-Richtlinie](STABILITY.md) · [Mitwirken](CONTRIBUTING.md)
- **Benchmarks**: [Live-6-Plattform-Dashboard](https://xulang.org/benchmarks) · [Benchmark-Suite-Quellcode](https://github.com/xulang-org/bench)

## 📖 Referenzen & Danksagungen

Xus selbstgehosteter Compiler, der Ownership- und Borrow-Checker, der MIR-Optimierer, der Registerallokator, die M:N-Laufzeit, die Kryptografie-Suite, Kompressions-/Numerikbibliotheken und Tensor-/Tile-Kernel basieren auf jahrzehntelanger Grundlagenforschung und offenen Standards. Die vollständige Bibliografie finden Sie in [REFERENCES.md](REFERENCES.md) (wird vor jedem Release geprüft und aktualisiert).

## 🤝 Community & Lizenz

- ⭐ **Geben Sie [xulang-org/xu](https://github.com/xulang-org/xu) einen Stern**, um Releases und Compiler-Meilensteine zu verfolgen.
- 💬 **Melden Sie Fehler oder schlagen Sie Ideen vor** in den [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Mitwirken**: Forken Sie das Repository, erstellen Sie einen Branch von `dev` und öffnen Sie einen Pull Request gemäß [CONTRIBUTING.md](CONTRIBUTING.md).

Lizenziert unter der [Xu Commercial License 1.0](LICENSE) (kostenlos für persönliche, nicht-kommerzielle und Evaluierungszwecke; kommerzielle Nutzung, Produktiveinsatz sowie KI/ML-Training erfordern eine schriftliche kommerzielle Lizenz — siehe [xulang.org](https://xulang.org)).
