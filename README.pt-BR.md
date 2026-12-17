<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">A Linguagem de Programação Xu</h1>

<p align="center">
  <b>Desempenho de Sistemas sem GC, Propriedade Inferida e Concorrência Nativa — De Kernels Bare-Metal a IA e Apps Nativos</b><br>
  <sub>Uma linguagem de sistemas AOT auto-hospedada com backends multiarquitetura próprios — sem dependência de LLVM, sem coletor de lixo e sem ginástica de anotações de lifetimes.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <b>Português</b>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Playground Online (Sem Instalação)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>Painel de Benchmarks em 6 Plataformas</b></a> &nbsp;•&nbsp;
  <a href="#-início-rápido">🚀 <b>Início Rápido (30s)</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notas de Versão</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Baixar Instaladores</b></a>
</p>

---

> **Downloads Oficiais do SDK**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — Consulte as [Notas de Versão](RELEASES.md) para changelogs, cobertura de plataformas e notas de migração.

## ⚡ Xu em um Relance

### 1. Concorrência Estruturada, Views Zero-Copy e Erros Simbólicos

Segurança de empréstimos em tempo de compilação e paralelismo multicore M:N — sem GC, sem poluição de `if err != nil` e sem parâmetros explícitos de lifetimes:

```xu
@main
#errors

// Fluxo simbólico: `<<` retorna, `>>` lança erro; sem `if err != nil` nem panics de `unwrap()`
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

### 2. Obrigações Lineares de Recursos e Empréstimos Disjuntos de Campos

Garanta em tempo de compilação que concessões, locks e handles FFI sejam liberados em todos os caminhos de controle de fluxo (`@obligation` / diagnóstico `XU024`), enquanto empresta subcampos disjuntos de uma struct lado a lado:

```xu
@main

// Obrigação linear em compilação: omitir `.release()` falha a compilação (XU024)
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
    // Empréstimos mutáveis disjuntos de campos sensíveis ao caminho (sem anotações de lifetimes)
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

> **Contrato de Memória e Hardware**: Código comum usa propriedade inferida (`&x` compartilhado, `$&x` exclusivo) com destruição determinística de escopo e zero GC. Apenas a camada inferior (kernels de SO, drivers MMIO, FFI em C) usa `*raw T` dentro de blocos explícitos `unsafe { ... }`, `volatile_read` / `volatile_write`, `@repr("C", align: N)`, `@repr("C", packed)` e `$freestanding`. Consulte o [Guia do Modelo de Memória](https://xulang.org/docs/lang/memory/).

---

## 🎯 Por Que Xu? Seis Capacidades Principais

1. **Propriedade Zero-GC sem o Inferno de Anotações de Lifetimes**
   Inferência de propriedade e empréstimos em tempo de compilação, empréstimos disjuntos de campos sensíveis ao caminho em base 512, enums com payload de referência `Opt#&T`, views não proprietárias `split_mut` (`[$]T`), reutilização de slices guiada por drop estilo Perceus (`opt_drop_reuse`) e contratos lineares `@obligation` / `@acquire` / `@release` em compilação.
2. **Concorrência Nativa Multicore M:N e Escopos Estruturados**
   Escalonador M:N integrado para Linux, macOS e Windows (x64 e ARM64), microcorrotinas de 16 KiB limitadas por grafo de chamadas, rendezvous de canais zero-copy pilha-a-pilha, empréstimo léxico `xu.scope` e handles compartilhados atômicos `sync.Shared#T`.
3. **Fluxo de Controle e Erros Visível e sem Boilerplate**
   `<<` retorna, `>>` lança erro, `>>>` propaga, `>>> (err) { ... }` trata no ponto de chamada, `<-` interrompe (`break`), `->` continua, `<<<` sai e `${name}` interpola identificadores mantendo o `$` isolado literal.
4. **Compilador AOT Multialvo Auto-Hospedado (Zero Dependência de LLVM)**
   Compilador auto-hospedado de ponto fixo que emite código de máquina nativo diretamente para Mach-O (com assinatura ad-hoc integrada), ELF (PIE/RELRO/CET), PE32+ (`.pdata`/`.xdata`), XuOS `.xex`, `wasm32-wasi`, UEFI e ELF32 para MCU bare-metal (`thumbv7em`, `riscv32imac`, `xtensa-esp32`). Binários nativos independentes típicos têm ~32–50 KiB, com builds rápidos `--fast`, codegen paralelo `-j N`, PGO e `--tensor-fusion`.
5. **Uma Linguagem para Toda a Pilha**
   De `$freestanding` + 25 módulos `#core/*` de SO/hardware (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3, PSCI, SBI) e FFI em C (`xu cbind`), até `#simd` / `#tile` / `#tensor` + GPU multibackend (`Metal`, `CUDA`, `Vulkan`), criptografia pós-quântica e nacional em Xu puro (`ML-KEM`, `ML-DSA`, `BLAKE3`, `HPKE`, `SM2/3/4/9`), UI nativa desktop (`--desktop`) e mobile (`--phone`) e o protocolo de controle agêntico XACP.
6. **Toolchain de Ciclo Fechado em Binário Único**
   `build`, `run`, `check` (`--diag-format=json`), `test`, `debug` (DWARF + LLDB/GDB), `introspect`, `cbind`, `init` / `get` / `install` (MVS + `xu.lock` + `--frozen`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup` e `update` em uma toolchain unificada.

---

## ⚖️ Comparação entre Linguagens de Sistemas

| Dimensão | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Modelo de Memória e Segurança** | `malloc`/`free` manual<br>*(Risco de UB e UAF)* | Manual + `Allocator` explícito<br>*(Modos de segurança em runtime, sem borrow checker)* | Propriedade em compilação<br>*(Anotações explícitas `'a` de lifetimes)* | GC por rastreamento<br>*(Pausas STW e sobrecarga de heap)* | **Propriedade em compilação + inferência de empréstimo**<br>*(Zero GC, checagens lineares `@obligation`, sem sintaxe `'a`)* |
| **Runtime e Tamanho do Binário** | Zero runtime (~16–50 KiB) | Sem runtime oculto (~50–500 KiB) | Runtime mínimo (~400+ KiB) | GC pesado + escalonador (~2+ MiB) | **Zero GC, binário nativo compacto (~32–50 KiB típico)** |
| **Concorrência** | Threads OS / bibliotecas | Threads OS / E/S explícita | Threads OS / runtimes `async` *(funções coloridas)* | Goroutines nativas + canais | **Corrotinas M:N `xu` nativas + `chan` + `xu.scope`** |
| **Fluxo de Erros e Controle** | Códigos de erro / exceções | Error unions (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **Simbólico `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Compilador e Cross-Build** | GCC / Clang + sysroots externos | Cross-compilação integrada (LLVM + auto-hospedado) | LLVM + toolchains alvo (`rustup`) | Cross-compilação integrada (sem CGo) | **AOT auto-hospedado, zero LLVM, todos os alvos integrados** |
| **Genéricos e Comptime** | Templates / macros | `comptime` de primeira classe | Traits + macros procedurais | Genéricos (sem especialização) | **Genéricos `#T` monomorfizados + `if const` / `for const` / `@fields(T)`** |
| **Bare-Metal e Kernels** | Nativo (unsafe em tudo) | Nativo (`freestanding` + `@asm`) | `no_std` (lifetimes/unsafe pesados) | Não projetado para kernels | **`$freestanding` nativo + 25 módulos `#core/*` + `unsafe` isolado** |
| **Toolchain e Pacotes** | Fragmentada (CMake/Make/Conan) | `zig build` + pacotes zon | Unificada (`cargo`) | Unificada (`go`) | **Toolchain em binário único + MVS `xu.xun` / `xu.lock`** |
| **Baterias Inclusas** | libc/STL mínima | Stdlib enxuta | Std mínima + crates.io | Rica stdlib de rede | **Stdlib rica + cripto PQC/SM + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 Prova em Produção: Construído com Xu

Sistemas reais e repositórios do ecossistema desenvolvidos em Xu hoje:

| Projeto | O Que Comprova |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Microkernel híbrido x86_64 freestanding em Xu puro com 60 subsistemas XNU/Darwin + POSIX verificados em hardware (SMP, VFS, TCP/IP, Mach IPC, carregador `.xex`). |
| [**Pacotes Oficiais (`packages`)**](https://github.com/xulang-org/packages) | **55 pacotes oficiais (`v1.63.1`)**: MySQL, PostgreSQL, SQLite `dlopen` em Xu puro, Redis, Kafka, S3, OpenAI/Anthropic/Gemini, MCP, A2A, Agent, RAG, Guardrails, Eval, `voice_tts` e GPU multibackend (`gpu`, `metal`, `llm_metal`, `cuda_native`, `vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | Motor multimídia, de processamento de áudio/vídeo e broadcast GPU-first em Xu puro. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Motor de jogos 2D/3D em Xu puro (`#gpu` + `#window`, PBR + sombras CSM, colisão e física 3D, GLB/OBJ/STL, editor nativo). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Rede federada E2EE pós-quântica para humanos e agentes de IA (assinaturas em anel `ristretto255`, PQ-TreeKEM híbrido `X25519 + ML-KEM-768`, TLS 1.3 + ACME v2 em Xu puro). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 cargas multilíngues** (0 falhas no Xu) medidas em 6 plataformas CI SO × Arquitetura contra C (Clang), Rust (`rustc`) e Go — ex.: média geométrica `1.00x` C, `0.92x` Rust e `0.59x` Go no `macos-arm64`. |
| [**Exemplos**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**Website**](https://github.com/xulang-org/xulang-org) | Exemplos executáveis (incluindo inferência local de LLM GGUF), integração de editor `xu-lsp` e o playground WebAssembly no navegador em [xulang.org](https://xulang.org). |

---

## 🚀 Início Rápido

### 1. Playground Instantâneo no Navegador (Zero Instalação)

Experimente Xu diretamente no **[Playground Online xulang.org](https://xulang.org/playground/)**. A sandbox WebAssembly executa um subconjunto de Xu (tipos, fluxo de controle, structs, diagnósticos de empréstimo, canais cooperativos e demos de UI em canvas); threads multicore, rede nativa, FFI em C, GPU e apps de desktop usam o SDK nativo.

### 2. Instalar o SDK Nativo

- **macOS / Linux**:
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows (PowerShell ou Assistente Gráfico)**:
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  Ou baixe `xu-setup-windows-x64.exe` (assistente GUI autodesenhado) ou `xu-setup-windows-arm64.exe` (`--yes`) em [GitHub Releases](https://github.com/xulang-org/xu/releases).

### 3. Compilar, Executar, Testar e Cross-Compilar em 30 Segundos

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # Compilar e executar imediatamente
xu test .                                          # Executar suítes fn test_*
xu build . -o hello_xu                             # Executável AOT nativo otimizado
xu build . --target linux-arm64 -o hello_arm64     # Cross-compilação sem configuração extra
xu build . --target wasm32-wasi -o hello.wasm      # Alvo WebAssembly WASI
```

### 4. Alvos Desktop, Mobile e Bare-Metal

```bash
# Pacote nativo desktop (macOS .app, Windows .exe, Linux ELF; combinável com --xacp)
xu build app/ --desktop -o MyApp

# Projetos mobile (dispositivo/simulador iOS e Android ARM64; --phone-profile ui|game)
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# Esqueleto de kernel de SO bare-metal freestanding (imagem ELF ~2 KiB, pronta para QEMU)
xu init --baremetal my_os && cd my_os && make qemu
```

Consulte a [Referência CLI](https://xulang.org/docs/cli/), o [Guia de UI Desktop](https://xulang.org/docs/ui/), o [Guia Mobile](src/ui/host/phone/README.md) e o [Guia de SO e Bare-Metal](https://xulang.org/docs/os/).

---

## 🗺️ Roteiro (Roadmap)

Linha de base: versões publicadas do SDK. Consulte [Status e Limitações](https://xulang.org/docs/status/) para os limites exatos por plataforma.

- [x] **Compilador AOT Nativo Auto-Hospedado (Sem LLVM)**: Auto-hospedagem de ponto fixo emitindo ARM64, x86-64, LoongArch64, RISC-V 64, XuOS `.xex`, WASI, UEFI e MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`)
- [x] **Propriedade de Precisão, Empréstimos e Obrigações Lineares**: Empréstimos de campos sensíveis ao caminho em base 512, enums de referência `Opt#&T`, `split_mut` (`[$]T`), `opt_drop_reuse`, contratos `@obligation` / `@acquire` / `@release` e verificação de alocador `XU_DEBUG_FREE`
- [x] **Concorrência M:N Multicore e Escopos Estruturados**: Escalonador M:N padrão no Linux/macOS/Windows, microcorrotinas de pilha limitada de 16 KiB, canais rendezvous zero-copy, `xu.scope` e `sync.Shared#T`
- [x] **Pipeline de Compilador e Otimizador**: Modo dev `--fast`, geração paralela de código `-j N`, PGO, regalloc guloso, vetorização NEON/AVX2, `--tensor-fusion`, tabelas de salto e verificações de equivalência MIR offline com Z3
- [x] **SO Freestanding e Substrato de Hardware**: `$freestanding`, 25 módulos `#core/*` (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3/PSCI/SBI), `@interrupt`, `@repr("C")`, `asm!` inline e `xu init --baremetal`
- [x] **Criptografia Moderna e Pós-Quântica**: `ML-KEM`, `ML-DSA`, `HPKE`, `BLAKE3`, `ristretto255`, `ring`, `X25519`, `Ed25519`, TLS 1.3 e `SM2/SM3/SM4/SM9/ZUC/GMTLS` em Xu puro
- [x] **UI Nativa, GPU, IA e XACP**: Desktop (`--desktop`), Mobile (`--phone`), `#gpu`/`#window`, `#simd`/`#tile`/`#tensor`, 55 pacotes oficiais (`v1.63.1`) e controle agêntico XACP
- [x] **Ferramentas de Desenvolvimento e Benchmarks**: `xu debug` (DWARF + LLDB/GDB), `xu introspect` + `xu-lsp 0.4.0`, `--diag-format=json`, `xu cbind`, pacotes MVS reproduzíveis e benchmarks multilíngues de 161 cargas em 6 plataformas contra C (Clang), Rust (`rustc`) e Go
- [ ] **Validação Completa de Runtime nas Máquinas-Alvo**: Expandir matrizes de testes em hardware real nos 6 alvos hospedados SO × Arquitetura, além de placas LoongArch64, RISC-V e MCU compiladas de forma cruzada
- [ ] **Registro Público de Pacotes e Serviços Witness**: Hospedar serviços públicos `XUPROXY` / `XUSUMDB` e testemunhas independentes de transparência (a verificação no cliente já está implementada)

---

## 📚 Documentação e Políticas

- **Documentação e Tutoriais**: [Primeiros Passos](https://xulang.org/docs/start/) · [Sintaxe](https://xulang.org/docs/lang/syntax/) · [Modelo de Memória](https://xulang.org/docs/lang/memory/) · [Concorrência](https://xulang.org/docs/lang/concurrency/) · [CLI e XACP](https://xulang.org/docs/cli/) · [Referência da API](https://xulang.org/api/) · [FFI Nativo](https://xulang.org/docs/native/)
- **Governança do Projeto**: [Notas de Versão](RELEASES.md) · [Política de Segurança (`XU-CT-CONTRACT v1`)](SECURITY.md) · [Política de Estabilidade e SemVer](STABILITY.md) · [Como Contribuir](CONTRIBUTING.md)
- **Benchmarks**: [Painel ao Vivo de 6 Plataformas](https://xulang.org/benchmarks) · [Código-Fonte da Suíte](https://github.com/xulang-org/bench)

## 📖 Referências e Agradecimentos

O compilador auto-hospedado da Xu, o verificador de propriedade e empréstimos, o otimizador MIR, o alocador de registradores, o runtime M:N, a suíte criptográfica, as bibliotecas de compressão/computação numérica e os kernels de tensores e tiles apoiam-se em décadas de pesquisa fundamental em linguagens de programação, compiladores, sistemas, criptografia, algoritmos e aprendizado de máquina. Agradecemos sinceramente aos autores dos artigos, especificações e relatórios técnicos abaixo, bem como às comunidades científicas e de padronização (ACM PLDI / POPL / OOPSLA / SOSP / EuroSys / TOPLAS, IEEE CGO / MICRO / EuroS&P / TC, IACR, IETF, NIST, NeurIPS, ICLR e além). Além da literatura acadêmica listada a seguir, o design e as práticas de engenharia da Xu também se beneficiaram dos [Rust RFCs](https://rust-lang.github.io/rfcs/) (propriedade/NLL), do design do [Go Runtime & MVS](https://research.swtch.com/vgo) e de [Abseil SwissTables](https://abseil.io/about/design/swisstables).

### Frontend do Compilador, Propriedade e Análise de Empréstimos

- **Tempos de Vida Não Léxicos e Empréstimos em Duas Fases (NLL & Two-Phase Borrows)**: Niko Matsakis et al. (Rust RFC 2094 / RFC 2025), [*Non-Lexical Lifetimes*](https://rust-lang.github.io/rfcs/2094-nll.html) & [*Nested Method Calls*](https://rust-lang.github.io/rfcs/2025-nested-method-calls.html) — implementado em `src/xu/borrow/borrow.xu`, `src/xu/borrow/borrow_stmt.xu` e `src/xu/checker/fn_check.xu`.
- **Pontos Fixos de Interpretação Abstrata e Place Capability Graphs (PCG)**: Patrick Cousot & Radhia Cousot (ACM POPL 1977), [*Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*](https://doi.org/10.1145/512950.512973); Zachary Grannan, Aurel Bílá, Jonáš Fiala, Jasper Geer, João Pereira de Medeiros, Peter Müller, Alexander J. Summers (ACM OOPSLA 2025), [*Place Capability Graphs: A General-Purpose Model of Rust's Ownership and Borrowing Guarantees*](https://doi.org/10.1145/3763122) ([arXiv:2503.21691](https://arxiv.org/abs/2503.21691)) — projeção disjunta de caminhos de campos e pontos fixos de Kleene em laços em `src/xu/borrow/path.xu` e `src/xu/borrow/loop.xu`, além de tipos lineares `@obligation` e genéricos constantes em tempo de compilação em `src/xu/checker/scope_move.xu`, `src/xu/checker/const_generic.xu` e `src/xu/opt/opt_layout.xu`.

### Otimização MIR, Vetorização e Alocação de Registradores

- **Construção da Árvore de Dominadores**: Keith D. Cooper, Timothy J. Harvey, Ken Kennedy (Rice University / SPE 2001), [*A Simple, Fast Dominance Algorithm*](https://hdl.handle.net/1911/96345) — implementado em `src/xu/opt/analysis.xu`.
- **Redução de Força para Divisão Inteira e Jump Threading Correlacionado**: Torbjörn Granlund & Peter L. Montgomery (ACM PLDI 1994), [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/178243.178249); Rastislav Bodík, Rajiv Gupta, Mary Lou Soffa (ACM PLDI 1997), [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929) — implementado em `src/xu/opt/opt_divc.xu` e `src/xu/opt/opt_jump_thread.xu`.
- **Paralelismo em Nível de Superpalavra (SLP) e Look-Ahead SLP**: Samuel Larsen & Saman Amarasinghe (ACM PLDI 2000), [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320); Vasileios Porpodas, Rodrigo C. O. Rocha, Luís F. W. Góes (IEEE/ACM CGO 2018), [*Look-Ahead SLP: Auto-vectorization in the Presence of Commutative Operations*](https://doi.org/10.1145/3168807) — implementado em `src/xu/opt/opt_slp.xu`, `src/xu/opt/opt_slp_la.xu` e vetorização SIMD predicada de laços em `src/xu/opt/opt_loop_vec.xu`.
- **Reutilização de Memória In-Place Guiada por Liberação (Perceus)**: Alex Reinking, Ningning Xie, Leonardo de Moura, Daan Leijen (ACM PLDI 2021), [*Perceus: Garbage Free Reference Counting with Reuse*](https://doi.org/10.1145/3453483.3454032) — redução de liberação de propriedade para reutilização em `src/xu/opt/opt_drop_reuse.xu`.
- **Predição Estática de Desvios e Layout Ext-TSP de Blocos Básicos**: Youfeng Wu & James R. Larus (IEEE/ACM MICRO 1994), [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725); Andy Newell & Sergey Pupyrev (IEEE Transactions on Computers, 2020), [*Improved Basic Block Reordering*](https://doi.org/10.1109/TC.2020.2982888) — implementado em `src/xu/opt/opt_cfg.xu`.
- **Alocação de Registradores Linear-Scan e Rápida de Passo Único**: Massimiliano Poletto & Vivek Sarkar (ACM TOPLAS, 1999), [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250); Christian Wimmer & Michael Franz (IEEE/ACM CGO 2010), [*Linear Scan Register Allocation on SSA Form*](https://doi.org/10.1145/1772954.1772979); Tobias Schwarz, Tobias Kamm, Alexis Engelke (2025), [*TPDE: A Fast Adaptable Compiler Back-End Framework*](https://arxiv.org/abs/2505.22610) — implementado em `src/xu/codegen/regalloc.xu`, `src/xu/codegen/regalloc_fast.xu` e coloração de variáveis locais WASM em `src/xu/codegen/wasm_opt.xu`.
- **Logs de Transparência e Bancos de Somas Verificáveis**: IETF [*RFC 6962 (Certificate Transparency)*](https://www.rfc-editor.org/rfc/rfc6962) — verificação de cliente para logs de transparência Merkle em `src/internal/sumdb/mod.xu` e `src/xu/driver/dep_sumdb.xu`.

### Runtime, Concorrência, Memória e Hashing

- **Concorrência M:N, Canais MPMC Sem Bloqueios e Mapas de Endereçamento Aberto**: C. A. R. Hoare (CACM, 1978), [*Communicating Sequential Processes*](https://doi.org/10.1145/359576.359585); Dmitry Vyukov (2010), [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue); Matt Kulukundis (CppCon 2017 / Abseil), [*SwissTable*](https://abseil.io/about/design/swisstables) — implementado em `src/runtime/core/sched.xu`, `src/runtime/core/chan.xu` e `src/runtime/core/map.xu`.
- **Alocadores Segregated-Fit e Buddy**: Kenneth C. Knowlton (CACM, 1965), [*A Fast Storage Allocator*](https://doi.org/10.1145/365628.365655) — implementado em `src/runtime/core/core.xu` e `src/core/alloc/mod.xu`.
- **CRC Slicing-by-8 e Hashing Rápido Não Criptográfico**: Michael E. Kounavis & Frank L. Berry (IEEE ISCC 2005 / IEEE TC 2008), [*A Systematic Approach to Building High Performance Software-Based CRC Generators*](https://doi.org/10.1109/TC.2008.158) — implementado em `src/hash/crc32/mod.xu`, `src/hash/crc64/mod.xu`, além de XXHash/XXH3 em `src/hash/xxhash/mod.xu`.

### Criptografia Moderna, Pós-Quântica e Protocolos de Rede

- **Criptografia Pós-Quântica em Reticulados e KEM Híbrido**: NIST [*FIPS 203 (ML-KEM)*](https://doi.org/10.6028/NIST.FIPS.203), NIST [*FIPS 204 (ML-DSA)*](https://doi.org/10.6028/NIST.FIPS.204) e Manuel Barbosa, Deirdre Connolly, João Diogo Duarte, Aaron Kaiser, Peter Schwabe, Karolin Varner, Bas Westerbaan (IACR ePrint 2024/039), [*X-Wing: The Hybrid KEM You've Been Looking For*](https://eprint.iacr.org/2024/039) — implementado em `src/crypto/mlkem/mod.xu`, `src/crypto/mldsa/mod.xu` e `src/crypto/kem/mod.xu`.
- **Curvas Elípticas, Ristretto255, Emparelhamentos e Assinaturas em Anel**: Daniel J. Bernstein (PKC 2006), [*Curve25519: New Diffie-Hellman Speed Records*](https://doi.org/10.1007/11745853_14); Daniel J. Bernstein et al. (CHES 2011), [*High-speed high-security signatures*](https://doi.org/10.1007/978-3-642-23951-9_9); Daniel J. Bernstein, Mike Hamburg, Anna Krasnova, Tanja Lange (ACM CCS 2013), [*Elligator: Elliptic-curve points indistinguishable from uniform random strings*](https://doi.org/10.1145/2508859.2516734); Mike Hamburg (IACR ePrint 2015/625), [*Ed448-Goldilocks, a new elliptic curve*](https://eprint.iacr.org/2015/625); IETF [*RFC 7748*](https://www.rfc-editor.org/rfc/rfc7748), [*RFC 8032*](https://www.rfc-editor.org/rfc/rfc8032), [*RFC 9496 (Ristretto255)*](https://www.rfc-editor.org/rfc/rfc9496); Paulo S. L. M. Barreto & Michael Naehrig (SAC 2005), [*Pairing-Friendly Elliptic Curves of Prime Order*](https://doi.org/10.1007/11693383_22); Frederik Vercauteren (IEEE TIT, 2010), [*Optimal Pairings*](https://doi.org/10.1109/TIT.2009.2034912); Joseph K. Liu, Victor K. Wei, Duncan S. Wong (ACISP 2004), [*Linkable Spontaneous Anonymous Group Signature*](https://doi.org/10.1007/978-3-540-27800-9_28) — implementado em `src/crypto/ed25519/mod.xu`, `src/crypto/ed448/mod.xu`, `src/crypto/ecdh/mod.xu`, `src/crypto/ristretto255/mod.xu`, `src/crypto/sm9/pairing.xu` e `src/crypto/ring/mod.xu`.
- **Cifras Simétricas, Hashing, KDFs Memory-Hard e Segurança de Transporte**: NIST [*FIPS 197 (AES)*](https://doi.org/10.6028/NIST.FIPS.197), NIST [*FIPS 202 (SHA-3 / Keccak)*](https://doi.org/10.6028/NIST.FIPS.202), IETF [*RFC 8439 (ChaCha20-Poly1305)*](https://www.rfc-editor.org/rfc/rfc8439), [*RFC 8452 (AES-GCM-SIV)*](https://www.rfc-editor.org/rfc/rfc8452), [*RFC 7693 (BLAKE2)*](https://www.rfc-editor.org/rfc/rfc7693), [*BLAKE3*](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf), Alex Biryukov, Daniel Dinu, Dmitry Khovratovich (IEEE EuroS&P 2016 / [*RFC 9106*](https://www.rfc-editor.org/rfc/rfc9106)), [*Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications*](https://doi.org/10.1109/EuroSP.2016.31), IETF [*RFC 7914 (scrypt)*](https://www.rfc-editor.org/rfc/rfc7914), [*RFC 8446 (TLS 1.3)*](https://www.rfc-editor.org/rfc/rfc8446), [*RFC 9180 (HPKE)*](https://www.rfc-editor.org/rfc/rfc9180), [*RFC 9113 (HTTP/2)*](https://www.rfc-editor.org/rfc/rfc9113) e [*RFC 6455 (WebSocket)*](https://www.rfc-editor.org/rfc/rfc6455) — implementado em `src/crypto/aes/mod.xu`, `src/crypto/cipher/`, `src/crypto/chacha20poly1305/mod.xu`, `src/crypto/sha3/mod.xu`, `src/crypto/blake2b/mod.xu`, `src/crypto/blake3/mod.xu`, `src/crypto/argon2/mod.xu`, `src/crypto/scrypt/mod.xu`, `src/crypto/tls/mod.xu`, `src/crypto/hpke/mod.xu`, `src/net/http2/` e `src/net/websocket/`.

### Compressão, Numérica, Ordenação, Texto e Imagem

- **Compressão Sem Perdas (ANS / Zstandard, Brotli, DEFLATE e BWT)**: Jarek Duda (2013), [*Asymmetric Numeral Systems*](https://arxiv.org/abs/1311.2540); IETF [*RFC 8878 (Zstandard)*](https://www.rfc-editor.org/rfc/rfc8878), [*RFC 7932 (Brotli)*](https://www.rfc-editor.org/rfc/rfc7932), [*RFC 1951 (DEFLATE)*](https://www.rfc-editor.org/rfc/rfc1951); Lawrence L. Larmore & Daniel S. Hirschberg (JACM, 1990), [*A Fast Algorithm for Optimal Length-Limited Huffman Codes*](https://doi.org/10.1145/79147.79150); Udi Manber & Gene Myers (SIAM J. Comput., 1993), [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058) — implementado em `src/compress/zstd/`, `src/compress/brotli/`, `src/compress/flate/mod.xu` e `src/compress/bzip2/`.
- **Conversão de Ponto Flutuante, PRNGs e Matemática de Precisão Arbitrária**: Ulf Adams (ACM PLDI 2018), [*Ryū: Fast Float-to-String Conversion*](https://doi.org/10.1145/3192366.3192369); Daniel Lemire (SPE, 2021), [*Number Parsing at a Gigabyte per Second*](https://doi.org/10.1002/spe.2984); William D. Clinger (ACM PLDI 1990), [*How to Read Floating Point Numbers Accurately*](https://doi.org/10.1145/93548.93557); David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772); Guy L. Steele Jr., Doug Lea, Christine H. Flood (ACM OOPSLA 2014), [*Fast Splittable Pseudorandom Number Generators*](https://doi.org/10.1145/2714064.2660195); Peter L. Montgomery (Math. Comp., 1985), [*Modular Multiplication Without Trial Division*](https://doi.org/10.1090/S0025-5718-1985-0777282-X); Cornelius Lanczos (SIAM J. Numer. Anal., 1964), [*A Precision Approximation of the Gamma Function*](https://doi.org/10.1137/0701008) — implementado em `src/strconv/format_float.xu`, `src/strconv/parse_float.xu`, `src/strconv/fast_float.xu`, `src/math/rand/mod.xu`, `src/math/big/` e `src/math/mod.xu`.
- **Ordenação, Arrays de Sufixos, Busca de Strings e Expressões Regulares**: Orson R. L. Peters (2021), [*Pattern-Defeating Quicksort*](https://arxiv.org/abs/2106.05123); Stefan Edelkamp & Armin Weiß (ESA 2016 / ACM JEA 2019), [*BlockQuicksort: Avoiding Branch Mispredictions in Quicksort*](https://doi.org/10.1145/3274660); David R. Musser (SPE, 1997), [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23); Ge Nong, Sen Zhang, Wai Hong Chan (IEEE TC, 2011), [*Two Efficient Algorithms for Linear Time Suffix Array Construction*](https://doi.org/10.1109/TC.2010.188); Maxime Crochemore & Dominique Perrin (JACM, 1991), [*Two-Way String-Matching*](https://doi.org/10.1145/116825.116845); Ken Thompson (CACM, 1968), [*Regular Expression Search Algorithm*](https://doi.org/10.1145/363347.363387); Russ Cox (2009), [*Regular Expression Matching: the Virtual Machine Approach*](https://swtch.com/~rsc/regexp/regexp2.html) — implementado em `src/sort/pdq.xu`, `src/sort/mod.xu`, `src/index/suffixarray/mod.xu`, `src/strings/view.xu`, `src/regexp/` e elastic tabstops em `src/text/tabwriter/mod.xu`.
- **Codecs de Imagem, Composição e Quantização de Cores**: Yukihiro Arai, Takeshi Agui, Masayuki Nakajima (IEICE Trans., 1988), *A Fast DCT-SQ Scheme for Images*; Thomas K. Porter & Tom Duff (SIGGRAPH 1984), [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606); Paul S. Heckbert (SIGGRAPH 1982), [*Color Image Quantization for Frame Buffer Display*](https://doi.org/10.1145/965145.801294) — implementado em `src/image/jpeg/idct.xu`, `src/image/draw/mod.xu` e `src/image/gif/mod.xu`.

### Kernels de Tensores, Tiles e IA

- **LUT-GEMM de Baixos Bits, Softmax Online e PagedAttention**: Jianyu Wei, Shijie Cao, Ting Cao, Lingxiao Ma, Lei Wang, Yanyong Zhang, Mao Yang (ACM EuroSys 2025), [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://doi.org/10.1145/3689031.3696099) ([arXiv:2407.00088](https://arxiv.org/abs/2407.00088)); Maxim Milakov & Natalia Gimelshein (2018), [*Online Normalizer Calculation for Softmax*](https://arxiv.org/abs/1805.02867); Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, et al. (ACM SOSP 2023), [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://doi.org/10.1145/3600006.3613165) — implementado em `src/tile/lut.xu`, `src/tile/pipe.xu` e `src/xu/lower/lower_tensor_attn.xu`.
- **Arquiteturas Neurais Modernas e Primitivas de Otimização**: Ashish Vaswani et al. (NeurIPS 2017), [*Attention Is All You Need*](https://arxiv.org/abs/1706.03762); Jianlin Su et al. (2021), [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864); Bowen Peng et al. (ICLR 2024), [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071); Biao Zhang & Rico Sennrich (NeurIPS 2019), [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467); Noam Shazeer (2020), [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202); Albert Gu & Tri Dao (2023), [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752); Angelos Katharopoulos et al. (ICML 2020), [*Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention*](https://arxiv.org/abs/2006.16236); Edward J. Hu et al. (ICLR 2022), [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685); Ilya Loshchilov & Frank Hutter (ICLR 2019), [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101); John Schulman et al. (2017), [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347); Rafael Rafailov et al. (NeurIPS 2023), [*Direct Preference Optimization*](https://arxiv.org/abs/2305.18290); Zhihong Shao et al. (2024), [*DeepSeekMath (GRPO)*](https://arxiv.org/abs/2402.03300) — implementado em `src/tensor/ops.xu`.

## 🤝 Comunidade e Licença

- ⭐ **Dê uma estrela em [xulang-org/xu](https://github.com/xulang-org/xu)** para acompanhar lançamentos e marcos do compilador.
- 💬 **Relate problemas ou proponha ideias** no [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribua**: Faça um fork do repositório, crie uma branch a partir de `dev` e abra um Pull Request seguindo [CONTRIBUTING.md](CONTRIBUTING.md).

Licenciado sob a [Licença MIT](LICENSE).
