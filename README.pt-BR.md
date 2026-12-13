<p align="center">
  <a href="https://xulang.org/pt-br"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">A Linguagem de Programação Xu</h1>

<p align="center">
  <b>Desempenho de Sistemas sem GC, Propriedade Inferida e Concorrência Nativa — De Kernels Bare-Metal a IA e Apps Nativos</b><br>
  <sub>Compilador AOT auto-hospedado com backends multiarquitetura próprios — sem LLVM, sem coletor de lixo e sem anotações manuais de lifetimes.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <b>Português</b>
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
  <a href="https://xulang.org/benchmarks">⚡ <b>Benchmarks em 6 Plataformas</b></a> &nbsp;•&nbsp;
  <a href="#-início-rápido">🚀 <b>Início Rápido (30s)</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notas de Versão</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Downloads</b></a>
</p>

---

## ⚡ Xu em um Relance

### 1. Concorrência Estruturada, Views Zero-Copy e Erros Simbólicos

```xu
@main
#errors

// Fluxo simbólico: << retorna, >> lança erro, >>> (err) trata localmente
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
    // Concorrência estruturada + views mutáveis disjuntas sem cópia (zero GC)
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

### 2. Obrigações Lineares (`@obligation`) e Empréstimos Disjuntos de Campos

```xu
@main

// Contrato linear verificado na compilação: omitir .release() falha com XU024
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

## 🎯 Seis Diferenciais Principais

1. **Segurança Estática Zero-GC sem Inferno de Lifetimes**: Inferência de propriedade/empréstimos, empréstimos disjuntos por caminho de campo, `Opt#&T`, `split_mut` (`[$]T`), reutilização de slices (`opt_drop_reuse`) e contratos lineares `@obligation` / `@acquire` / `@release`.
2. **Concorrência Nativa M:N e `xu.scope`**: Escalonador multicore M:N em Linux/macOS/Windows, microcorrotinas de 16 KiB, canais rendezvous zero-copy e `sync.Shared#T`.
3. **Fluxo Simbólico Limpo**: `<<` retorno, `>>` erro, `>>>` propagação / `>>> (err)` tratamento local, `<-` break, `->` continue e interpolação `${name}`.
4. **Compilador AOT Auto-Hospedado sem LLVM**: Emite Mach-O (com assinatura ad-hoc embutida), ELF (PIE/RELRO/CET), PE32+, XuOS `.xex`, `wasm32-wasi`, UEFI e MCU ELF32 (`thumbv7em`/`riscv32imac`/`xtensa-esp32`) com binários compactos (~32–50 KiB), `--fast`, `-j N`, PGO e `--tensor-fusion`.
5. **Uma Linguagem para Toda a Pilha**: `$freestanding` + 25 módulos `#core/*`, C FFI (`xu cbind`), `#simd`/`#tile`/`#tensor` + GPU (`Metal`/`CUDA`/`Vulkan`), criptografia pós-quântica (`ML-KEM`/`ML-DSA`/`BLAKE3`/`HPKE`) e `SM2/3/4/9`, UI nativa desktop (`--desktop`) e mobile (`--phone`), protocolo XACP.
6. **Toolchain Unificada em Binário Único**: `build`, `run`, `check` (`--diag-format=json`), `test`, `debug`, `introspect`, `cbind`, `init`/`get`/`install` (MVS + `xu.lock`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup`, `update`.

---

## ⚖️ Comparação entre Linguagens de Sistemas

| Dimensão | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Memória e Segurança** | Manual *(UB / UAF)* | Manual + `Allocator` explícito | Propriedade *(lifetimes `'a`)* | GC *(pausas STW)* | **Propriedade inferida + `@obligation` (zero GC)** |
| **Runtime e Binário** | Zero (~16–50 KiB) | Sem runtime oculto (~50–500 KiB) | Mínimo (~400+ KiB) | GC pesado (~2+ MiB) | **Zero GC, binário compacto (~32–50 KiB)** |
| **Concorrência** | Threads OS / libs | Threads OS / E/S explícita | Threads / `async` *(colorido)* | Goroutines + canais | **Corrotinas M:N `xu` + `chan` + `xu.scope`** |
| **Erros e Controle** | Códigos / exceções | Error unions (`try`/`catch`) | `Result<T, E>` + `?` | `if err != nil` | **Simbólico `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Cross-Compilação** | Sysroots externos | Embutida | LLVM + `rustup` | Embutida (sem CGo) | **AOT auto-hospedado sem LLVM, alvos embutidos** |
| **Bare-Metal / Kernels** | Nativo (unsafe global) | Nativo (`freestanding`) | `no_std` (lifetimes pesados) | Não voltado a kernels | **`$freestanding` + 25 `#core/*` + `unsafe` isolado** |

---

## 🌍 Ecossistema Real Construído em Xu

| Projeto | Evidência Prática |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Microkernel híbrido x86_64 em Xu puro com 60 subsistemas XNU/Darwin + POSIX verificados em hardware. |
| [**Pacotes Oficiais (`packages`)**](https://github.com/xulang-org/packages) | **55 pacotes (`v1.63.0`)**: BD/cache/filas, OpenAI/Anthropic/Gemini, MCP/A2A/Agent/RAG/Guardrails/Eval, `voice_tts` e GPU multibackend (`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | Motor multimídia e broadcast GPU-first em Xu puro. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Motor de jogos 2D/3D em Xu puro (`#gpu` + `#window`, PBR + sombras CSM, física 3D, GLB/OBJ/STL). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Rede E2EE pós-quântica (`ristretto255`, híbrido `X25519 + ML-KEM-768` PQ-TreeKEM, TLS 1.3 + ACME v2 em Xu puro). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 cargas multilíngues** (153 publicadas em 6 plataformas; Batch L expande para 161 com **Zig `0.17.1`** nativo ao lado de C, Rust, Go e Swift). |

---

## 🚀 Início Rápido

- **Playground Web**: [xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux**: `curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell**: `irm https://xulang.org/install.ps1 | iex` (instaladores em [GitHub Releases](https://github.com/xulang-org/xu/releases))

```bash
xu init hello_xu && cd hello_xu
xu run .
xu test .
xu build . -o hello_xu
xu build . --target linux-arm64 -o hello_arm64
xu build app/ --desktop -o MyApp
xu init --baremetal my_os && cd my_os && make qemu
```

## 📚 Documentação e Licença

- [Guia Inicial](https://xulang.org/docs/start/) · [Modelo de Memória](https://xulang.org/docs/lang/memory/) · [Concorrência](https://xulang.org/docs/lang/concurrency/) · [CLI e XACP](https://xulang.org/docs/cli/) · [Referência API](https://xulang.org/api/) · [Status](https://xulang.org/docs/status/)
- [Release Notes](RELEASES.md) · [Security Policy](SECURITY.md) · [Stability](STABILITY.md) · [Contributing](CONTRIBUTING.md) · [Licença MIT](LICENSE)
