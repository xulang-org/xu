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
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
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

O compilador auto-hospedado do Xu, o verificador de propriedade e empréstimo, o otimizador MIR, o alocador de registradores, o runtime M:N, a suíte criptográfica, as bibliotecas de compressão/cálculo numérico e os kernels tensoriais baseiam-se em décadas de pesquisa fundamental e padrões abertos. Veja [REFERENCES.md](REFERENCES.md) para a bibliografia completa (revisada e atualizada antes de cada lançamento).

## 🤝 Comunidade e Licença

- ⭐ **Dê uma estrela em [xulang-org/xu](https://github.com/xulang-org/xu)** para acompanhar lançamentos e marcos do compilador.
- 💬 **Relate problemas ou proponha ideias** no [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribua**: Faça um fork do repositório, crie uma branch a partir de `dev` e abra um Pull Request seguindo [CONTRIBUTING.md](CONTRIBUTING.md).

Licenciado sob a [Xu Commercial License 1.0](LICENSE) (gratuito para uso pessoal, não comercial e de avaliação; uso comercial, em produção e treinamento de IA/ML exigem licença comercial por escrito — veja [xulang.org](https://xulang.org)).
