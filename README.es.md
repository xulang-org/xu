<p align="center">
  <a href="https://xulang.org/es"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">El Lenguaje de Programación Xu</h1>

<p align="center">
  <b>Rendimiento de Sistemas sin GC, Propiedad Inferida y Concurrencia Nativa — De Kernels Bare-Metal a IA y Apps Nativas</b><br>
  <sub>Compilador AOT autoalojado con backends propios multiarquitectura — sin LLVM, sin recolector de basura y sin anotaciones manuales de lifetimes.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <b>Español</b> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Measured%20%7C%20161%20Suite-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Playground Online</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>Benchmarks en 6 Plataformas</b></a> &nbsp;•&nbsp;
  <a href="#-inicio-rápido">🚀 <b>Inicio Rápido (30s)</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notas de Versión</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Descargas</b></a>
</p>

---

## ⚡ Xu de un Vistazo

### 1. Concurrencia Estructurada, Vistas Sin Copia y Errores Simbólicos

```xu
@main
#errors

// Flujo simbólico: << retorna, >> lanza error, >>> (err) maneja localmente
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
    // Concurrencia estructurada + vistas mutables disjuntas sin copia (sin GC)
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

### 2. Obligaciones Lineales (`@obligation`) y Préstamos Disjuntos de Campos

```xu
@main

// Obligación lineal verificada en compilación: omitir .release() falla con XU024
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

## 🎯 Seis Ventajas Clave

1. **Seguridad Estática sin GC ni Infierno de Lifetimes**: Inferencia de propiedad/préstamos, préstamos disjuntos por ruta de campo, `Opt#&T`, `split_mut` (`[$]T`), reutilización de slices (`opt_drop_reuse`) y contratos lineales `@obligation` / `@acquire` / `@release`.
2. **Concurrencia Nativa M:N y `xu.scope`**: Planificador multinúcleo M:N en Linux/macOS/Windows, microcorutinas de 16 KiB, canales rendezvous sin copia y `sync.Shared#T`.
3. **Flujo Simbólico sin Repetición**: `<<` retorno, `>>` error, `>>>` propagación / `>>> (err)` manejo local, `<-` break, `->` continue e interpolación `${name}`.
4. **Compilador AOT Autoalojado sin LLVM**: Emite Mach-O (con firma ad-hoc integrada), ELF (PIE/RELRO/CET), PE32+, XuOS `.xex`, `wasm32-wasi`, UEFI y MCU ELF32 (`thumbv7em`/`riscv32imac`/`xtensa-esp32`) con binarios compactos (~32–50 KiB), `--fast`, `-j N`, PGO y `--tensor-fusion`.
5. **Un Lenguaje para Todo el Stack**: `$freestanding` + 25 módulos `#core/*`, C FFI (`xu cbind`), `#simd`/`#tile`/`#tensor` + GPU (`Metal`/`CUDA`/`Vulkan`), criptografía poscuántica (`ML-KEM`/`ML-DSA`/`BLAKE3`/`HPKE`) y `SM2/3/4/9`, UI nativa escritorio (`--desktop`) y móvil (`--phone`), y protocolo XACP.
6. **Toolchain Unificado en un Solo Binario**: `build`, `run`, `check` (`--diag-format=json`), `test`, `debug`, `introspect`, `cbind`, `init`/`get`/`install` (MVS + `xu.lock`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup`, `update`.

---

## ⚖️ Comparativa de Lenguajes de Sistemas

| Dimensión | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Memoria y Seguridad** | Manual *(UB / UAF)* | Manual + `Allocator` explícito | Propiedad *(lifetimes `'a`)* | GC *(pausas STW)* | **Propiedad inferida + `@obligation` (sin GC)** |
| **Runtime y Binario** | Cero (~16–50 KiB) | Sin runtime oculto (~50–500 KiB) | Mínimo (~400+ KiB) | GC pesado (~2+ MiB) | **Sin GC, binario compacto (~32–50 KiB)** |
| **Concurrencia** | Hilos OS / librerías | Hilos OS / E/S explícita | Hilos / `async` *(coloreado)* | Goroutines + canales | **Corutinas M:N `xu` + `chan` + `xu.scope`** |
| **Errores y Flujo** | Códigos / excepciones | Uniones de error (`try`/`catch`) | `Result<T, E>` + `?` | `if err != nil` | **Simbólico `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Compilación Cruzada** | Sysroots externos | Integrada | LLVM + `rustup` | Integrada (sin CGo) | **AOT autoalojado sin LLVM, targets integrados** |
| **Bare-Metal / Kernels** | Nativo (unsafe global) | Nativo (`freestanding`) | `no_std` (lifetimes complejos) | No orientado a kernels | **`$freestanding` + 25 `#core/*` + `unsafe` aislado** |

---

## 🌍 Ecosistema Real Construido en Xu

| Proyecto | Alcance Comprobado |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Microkernel híbrido x86_64 en Xu puro con 60 subsistemas XNU/Darwin + POSIX verificados en hardware. |
| [**Paquetes Oficiales (`packages`)**](https://github.com/xulang-org/packages) | **55 paquetes (`v1.63.0`)**: BD/caché/colas, OpenAI/Anthropic/Gemini, MCP/A2A/Agent/RAG/Guardrails/Eval, `voice_tts` y GPU multibackend (`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | Motor multimedia y broadcast GPU-first en Xu puro. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Motor de videojuegos 2D/3D en Xu puro (`#gpu` + `#window`, PBR + sombras CSM, física 3D, GLB/OBJ/STL). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Red E2EE poscuántica (`ristretto255`, `X25519 + ML-KEM-768` PQ-TreeKEM, TLS 1.3 + ACME v2 en Xu puro). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 cargas multilenguaje** (153 publicadas en 6 plataformas; Batch L amplía a 161 con **Zig `0.17.1`** nativo junto a C, Rust, Go y Swift). |

---

## 🚀 Inicio Rápido

- **Playground Web**: [xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux**: `curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell**: `irm https://xulang.org/install.ps1 | iex` (o instaladores en [GitHub Releases](https://github.com/xulang-org/xu/releases))

```bash
xu init hello_xu && cd hello_xu
xu run .
xu test .
xu build . -o hello_xu
xu build . --target linux-arm64 -o hello_arm64
xu build app/ --desktop -o MyApp
xu init --baremetal my_os && cd my_os && make qemu
```

## 📚 Documentación y Licencia

- [Guía de Inicio](https://xulang.org/docs/start/) · [Modelo de Memoria](https://xulang.org/docs/lang/memory/) · [Concurrencia](https://xulang.org/docs/lang/concurrency/) · [CLI y XACP](https://xulang.org/docs/cli/) · [API](https://xulang.org/api/) · [Estado](https://xulang.org/docs/status/)
- [Release Notes](RELEASES.md) · [Security Policy](SECURITY.md) · [Stability](STABILITY.md) · [Contributing](CONTRIBUTING.md) · [Licencia MIT](LICENSE)
