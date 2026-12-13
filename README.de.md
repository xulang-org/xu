<p align="center">
  <a href="https://xulang.org/de"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Die Programmiersprache Xu</h1>

<p align="center">
  <b>Zero-GC-Systemleistung, inferierte Eigentümerschaft und native Nebenläufigkeit — Vom Bare-Metal-Kernel bis zu KI &amp; nativen Apps</b><br>
  <sub>Selbstgehosteter AOT-Systemcompiler mit eigenen Multi-Architektur-Backends — ohne LLVM, ohne Garbage Collector, ohne manuelle Lifetime-Annotationen.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <b>Deutsch</b> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Measured%20%7C%20161%20Suite-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Online-Playground</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>6-Plattform-Benchmarks</b></a> &nbsp;•&nbsp;
  <a href="#-schnellstart">🚀 <b>30s Schnellstart</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Release Notes</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Downloads</b></a>
</p>

---

## ⚡ Xu auf einen Blick

### 1. Strukturierte Nebenläufigkeit, Zero-Copy-Views & Symbolische Fehlerbehandlung

```xu
@main
#errors

// Symbolischer Kontrollfluss: << return, >> Fehler werfen, >>> (err) lokal behandeln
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

### 2. Lineare Ressourcenverträge (`@obligation`) & Disjunkte Feldausleihen

```xu
@main

// Compilezeit-Vertrag: fehlendes .release() scheitert mit Diagnose XU024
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

---

## 🎯 Sechs Kernstärken von Xu

1. **Zero-GC-Speichersicherheit ohne Lifetime-Ballast**: Eigentümerschafts- & Borrow-Inferenz, pfadsensitive disjunkte Feldausleihen, `Opt#&T`, `split_mut` (`[$]T`), Slice-Wiederverwendung (`opt_drop_reuse`) und lineare `@obligation` / `@acquire` / `@release`-Verträge.
2. **Native M:N-Multicore-Nebenläufigkeit**: M:N-Scheduler unter Linux/macOS/Windows, 16-KiB-Mikrokoroutinen, Zero-Copy-Rendezvous-Kanäle, `xu.scope` und `sync.Shared#T`.
3. **Klarer symbolischer Kontrollfluss**: `<<` Rückgabe, `>>` Fehler, `>>>` Weiterleitung / `>>> (err)` lokale Behandlung, `<-` break, `->` continue und `${name}`-Interpolation.
4. **Selbstgehosteter AOT-Compiler ohne LLVM**: Direkte Ausgabe für Mach-O (integrierte Ad-hoc-Signatur), ELF (PIE/RELRO/CET), PE32+, XuOS `.xex`, `wasm32-wasi`, UEFI und MCU ELF32 (`thumbv7em`/`riscv32imac`/`xtensa-esp32`) mit kompakten Binaries (~32–50 KiB), `--fast`, `-j N`, PGO und `--tensor-fusion`.
5. **Eine Sprache für den gesamten Stack**: `$freestanding` + 25 `#core/*`-Module, C-FFI (`xu cbind`), `#simd`/`#tile`/`#tensor` + GPU (`Metal`/`CUDA`/`Vulkan`), Post-Quanten-Kryptographie (`ML-KEM`/`ML-DSA`/`BLAKE3`/`HPKE`) & `SM2/3/4/9`, native Desktop- (`--desktop`) & Mobile-UI (`--phone`), XACP-Protokoll.
6. **Integrierte Single-Binary-Toolchain**: `build`, `run`, `check` (`--diag-format=json`), `test`, `debug`, `introspect`, `cbind`, `init`/`get`/`install` (MVS + `xu.lock`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup`, `update`.

---

## ⚖️ Vergleich der Systemprogrammiersprachen

| Kriterium | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Speicher & Sicherheit** | Manuell *(UB / UAF)* | Manuell + expliziter `Allocator` | Ownership *(explizite `'a`-Lifetimes)* | Tracing-GC *(STW-Pausen)* | **Inferiertes Ownership + `@obligation` (Zero-GC)** |
| **Runtime & Binary** | Keine (~16–50 KiB) | Keine versteckte Runtime (~50–500 KiB) | Minimal (~400+ KiB) | GC-Runtime (~2+ MiB) | **Zero-GC, kompaktes Binary (~32–50 KiB)** |
| **Nebenläufigkeit** | OS-Threads / Libs | OS-Threads / explizites I/O | Threads / `async` *(Function Coloring)* | Goroutines + Kanäle | **Native M:N `xu`-Koroutinen + `chan` + `xu.scope`** |
| **Fehler & Kontrollfluss** | Fehlercodes / Exceptions | Error Unions (`try`/`catch`) | `Result<T, E>` + `?` | `if err != nil` | **Symbolisch `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Cross-Kompilierung** | Externe Sysroots | Eingebaut | LLVM + `rustup` | Eingebaut (ohne CGo) | **Selbstgehostetes AOT ohne LLVM, Targets eingebaut** |
| **Bare-Metal / Kernel** | Nativ (überall unsafe) | Nativ (`freestanding`) | `no_std` (hoher Lifetime-Aufwand) | Nicht für Kernel | **`$freestanding` + 25 `#core/*` + isoliertes `unsafe`** |

---

## 🌍 Reales Ökosystem in Xu

| Projekt | Nachweis |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Reiner Xu-Freestanding-x86_64-Hybrid-Mikrokernel mit 60 hardwareverifizierten XNU/Darwin- + POSIX-Subsystemen. |
| [**Offizielle Pakete (`packages`)**](https://github.com/xulang-org/packages) | **55 Pakete (`v1.63.0`)**: Datenbanken/Cache/MQ, OpenAI/Anthropic/Gemini, MCP/A2A/Agent/RAG/Guardrails/Eval, `voice_tts` und Multi-Backend-GPU (`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU-first Multimedia- und Broadcast-Engine in reinem Xu. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Reine Xu-2D/3D-Spiel-Engine (`#gpu` + `#window`, PBR + CSM-Schatten, 3D-Physik, GLB/OBJ/STL). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Post-Quanten-E2EE-Netzwerk (`ristretto255`, hybrides `X25519 + ML-KEM-768` PQ-TreeKEM, reines Xu TLS 1.3 + ACME v2). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 Cross-Language-Benchmarks** (153 auf 6 Plattformen veröffentlicht; Batch L erweitert auf 161 mit nativem **Zig `0.17.1`** neben C, Rust, Go und Swift). |

---

## 🚀 Schnellstart

- **Browser-Playground**: [xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux**: `curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell**: `irm https://xulang.org/install.ps1 | iex` (GUI-Installer unter [GitHub Releases](https://github.com/xulang-org/xu/releases))

```bash
xu init hello_xu && cd hello_xu
xu run .
xu test .
xu build . -o hello_xu
xu build . --target linux-arm64 -o hello_arm64
xu build app/ --desktop -o MyApp
xu init --baremetal my_os && cd my_os && make qemu
```

## 📚 Dokumentation & Lizenz

- [Erste Schritte](https://xulang.org/docs/start/) · [Speichermodell](https://xulang.org/docs/lang/memory/) · [Nebenläufigkeit](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [API-Referenz](https://xulang.org/api/) · [Status](https://xulang.org/docs/status/)
- [Release Notes](RELEASES.md) · [Security Policy](SECURITY.md) · [Stability](STABILITY.md) · [Contributing](CONTRIBUTING.md) · [MIT-Lizenz](LICENSE)
