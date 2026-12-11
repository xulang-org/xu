<p align="center">
  <a href="https://xulang.org/pt-br/"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">A Linguagem de Programação Xu</h1>

<p align="center">
  <b>Concorrência no estilo Go unida ao desempenho Zero-GC de C/Rust</b><br>
  <sub>Uma linguagem de sistemas com segurança de memória em tempo de compilação, projetada para alto throughput, baixa latência e aplicações modernas.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <b>Português</b>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org/pt-br/"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/pt-br/benchmarks/"><img src="https://img.shields.io/badge/Benchmarks-153%20Workloads-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/pt-br/playground/">🌐 <b>Playground Online (Sem Instalação)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/pt-br/benchmarks/">⚡ <b>Painel de Benchmarks (153 Cargas)</b></a> &nbsp;•&nbsp;
  <a href="#quick-start">🚀 <b>Início Rápido em 30s</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notas de Versão</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Baixar Instaladores</b></a>
</p>

---

> **Downloads oficiais do SDK**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — Consulte as [Notas de Versão (RELEASES.md)](RELEASES.md) para o histórico completo, mudanças incompatíveis e detalhes de migração.

## ⚡ Xu em um Olhar (Mostre, Não Apenas Conte)

Sem código repetitivo complexo. Sem malabarismos de anotações explícitas de tempo de vida. Experimente a sintaxe limpa e moderna de Xu em 15 linhas de código:

```xu
@main
#errors

// Controle de fluxo simbólico: `<<` retorna, `>>` lança erros; sem aninhamento de Result/unwrap
fn fetch_metric(task string) int {
    if task.len == 0 { >> errors.new("empty task name") }
    << task.len * 42
}

fn worker(task string, ch chan int) {
    val := fetch_metric(task) >>> (err) { << } // Tratamento local seguro obrigatório sem `if err != nil`
    ch <- val                                 // Troca de mensagens em canais com segurança de tipos
}

fn main() int {
    ch := chan int{cap: 2}
    xu worker("latency", ch) // A palavra-chave nativa `xu` inicia uma corrotina leve
    xu worker("memory", ch)
    println(<-ch + <-ch)     // Agregação fan-in via canais
    << 0                     // Liberação determinística, zero pausas de GC, compilação AOT nativa estática
}
```

> **Por que os desenvolvedores adoram**:
> 1. **Controle de fluxo simbólico**: `<<` retorna, `>>` lança erro, `<<<` encerra. Adeus às palavras-chave verbosas legadas.
> 2. **Fluxo de erros ergonômico**: Tratado no ponto de chamada com `>>> (err) { ... }` (ou propagado com `>>>`). Elimina a poluição visual de `if err != nil` e os pânicos catastróficos de `unwrap()` em tempo de execução.
> 3. **Concorrência leve nativa**: Corrotinas `xu worker()` + canais `chan` oferecem concorrência intuitiva no estilo Go.
> 4. **Segurança estática em compilação**: Rastreada por inferência de propriedade e empréstimo. **Sem coletor de lixo (Zero-GC)**, zero pausas e consumo determinístico ultraenxuto de memória.

Um nome de referência gravável `r: $&T` pode atender a uma expectativa `&T`: escreva `read(r)` ou `let view: &T = r`. A visão compartilhada mantém o proprietário congelado contra escritas e movimentações conflitantes até o último uso, incluindo visões armazenadas e retornos de chamada. Argumentos compartilhados e graváveis conflitantes em uma mesma chamada são rejeitados. O rebaixamento implícito exige atualmente um nome de referência local e o mesmo tipo direto apontado. Declare uma variável mutável uma única vez com `$x := value` (ou `let $x: T = value`) e use apenas `x` em seguida. Valores comuns exigem `&x` para empréstimo compartilhado ou `$&x` para empréstimo gravável, cujo tipo de referência é `$&T`. Reutilize nomes de referência como `r`, ou escreva `&*r` para um reempréstimo explícito. Empréstimo automático a partir de valores comuns não é implementado.
Contratos de hardware de baixo nível e bare-metal: núcleos de sistemas operacionais e drivers de dispositivos operam com ponteiros brutos `*raw T`, cuja desreferenciação exige blocos explícitos `unsafe { ... }` (ex.: `p := addr as *raw u32; unsafe { *p = val }`), completamente ignorados pela inferência de empréstimo; MMIO usa barreiras nativas `volatile_read` / `volatile_write`; o layout de structs aceita alinhamento `@repr("C", align: N)` e empacotamento sem preenchimento `@repr("C", packed)`; arquivos bare-metal especificam `$freestanding` para cortar vínculos com syscalls do host e com a libc.

Consulte o [Guia de empréstimo e modelo de memória](https://xulang.org/pt-br/docs/lang/memory/) para as regras atuais.

---

## 🎯 Dores Reais e "Por que Xu?"

Como engenheiros de software construindo sistemas e serviços de alto desempenho, somos constantemente forçados a escolher entre concessões imperfeitas:

### 1. Os dilemas que resolvemos

- **Dor 1: Picos de latência do Garbage Collector e inchaço de memória**
  - *Situação atual*: Go e Java são produtivos, mas pausas STW do GC e variação imprevisível de latência são inviáveis em gateways de baixa latência, motores de negociação e sistemas embarcados.
  - *A solução Xu*: **Runtime Zero-GC**. Compilação AOT pura. A propriedade rastreia a memória em tempo de compilação e a libera deterministicamente ao sair do escopo. Zero pausas, zero picos de GC.
- **Dor 2: A batalha contra o "inferno de anotações explícitas de lifetime"**
  - *Situação atual*: C/C++ expõe você a ponteiros pendentes, corrupção de memória e falhas UAF. Rust é seguro, mas parâmetros explícitos de tempo de vida (`'a`, `'b`) e ginástica de tipos desaceleram drasticamente o desenvolvimento.
  - *A solução Xu*: **Inferência implícita de propriedade e verificação de empréstimos**. Nenhuma anotação explícita de lifetime no código de aplicação. Semântica natural por valor para slices entrega segurança e velocidade juntas.
- **Dor 3: Código repetitivo tomando a tela e camadas de wrappers de erro**
  - *Situação atual*: Bases de código Go ficam tomadas por `if err != nil` repetitivos. Rust envolve tipos em múltiplas camadas de `Result<T, E>` / `Option`.
  - *A solução Xu*: **Símbolo `>>` combinado com `>>> (err) { ... }` obrigatório**, oferecendo propagação de erros leve, limpa e segura.
- **Dor 4: Toolchains fragmentadas e atrito na instalação**
  - *Situação atual*: Costurar CMake, Make, gerenciadores de pacotes e linkers de cada plataforma é notoriamente frágil.
  - *A solução Xu*: **Ciclo fechado em binário único**. Tudo — compilador, executor de testes, formatador (`xu fmt`), gerador de documentação (`xu doc`) e assistentes gráficos GUI autorrenderizados — já vem embutido.

### 2. Comparação técnica direta

| Dimensão chave | C / C++ | Go | Rust | **Xu** |
| :--- | :--- | :--- | :--- | :--- |
| **Gestão de memória** | `malloc`/`free` manual<br>*(Vazamentos e ponteiros pendentes)* | GC em execução<br>*(Pausas STW e inchaço de memória)* | Propriedade em compilação<br>*(Anotações explícitas `'a`)* | **Propriedade em compilação<br>(Zero-GC / Liberação determinística)** |
| **Sobrecarga de runtime** | Abstrações de custo zero | Pesada (motor GC + agendador) | Abstrações de custo zero | **Custo zero (Sem motor GC / Código de máquina nativo puro)** |
| **Carga cognitiva** | Vulnerável a UB e condições de corrida | Simples, mas pânicos de `nil` persistem | Curva íngreme (lutas com o borrow checker) | **Mínima (Sem anotações de lifetime / Fluxo simbólico limpo)** |
| **Modelo de concorrência** | Threads do SO / Bibliotecas externas | Corrotinas CSP (`go`) + canais (`chan`) | Threads / Runtimes Async (coloração de funções) | **Corrotinas leves nativas (`xu`) + `chan` tipados** |
| **Tratamento de erros** | Códigos de erro / Exceções *(Implícito)* | `if err != nil` *(Boilerplate repetitivo)* | `Result<T, E>` + operador `?` | **Fluxo simbólico: `>>` lança + `>>> (err)` obrigatório** |
| **Controle de fluxo** | `return` / `break` / `continue` | `return` / `break` / `continue` | `return` / Expressões finais | **Fluxo simbólico: `<<` retorno / `>>` erro / `<-` quebra** |
| **Coesão da toolchain** | Fragmentada (CMake/Make/Conan) | Integrada de fábrica | Integrada (Cargo) | **Binário único (build/test/fmt/doc embutidos)** |
| **Instalação multiplataforma** | Dependências complexas de toolchain e linker | Instalador oficial / PATH manual | Exige rustup e scripts externos de rede | **Assistentes GUI autônomos / Instalação em um clique** |
| **Bare-metal e kernels** | Linkagem manual e asm inline, inseguro | Não suportado (preso a GC e runtime) | Suportado (`no_std`), mas lifetimes pesados | **Suporte nativo (`freestanding` / `#core`)<br>Destruição determinística Zero-GC + Lifetimes inferidos** |

---

<a id="quick-start"></a>
## 🚀 Início Rápido Sem Atrito

### Opção 1: Sandbox instantâneo no navegador (Sem instalação)

Acesse diretamente o **[Playground Online xulang.org](https://xulang.org/pt-br/playground/)**. O sandbox WebAssembly do lado do cliente oferece suporte a um subconjunto de Xu, incluindo tipos básicos, controle de fluxo, structs, diagnósticos de empréstimo e agendamento cooperativo de canais. Consulte o guia de recursos do playground para o escopo completo; multithreading real, E/S de rede, FFI C nativa e interface desktop requerem o SDK nativo.

### Opção 2: Instalação rápida em uma linha (Recomendado)

Xu oferece instaladores autônomos com compilador e código-fonte da biblioteca padrão embutidos, registrando automaticamente variáveis de ambiente persistentes do sistema:

- **macOS / Linux** (um comando no terminal):
  ```bash
  # Detecta a arquitetura, baixa e configura o ambiente automaticamente
  curl -fsSL https://xulang.org/install.sh | bash
  ```
  *Ou baixe os binários autônomos em [Releases](https://github.com/xulang-org/xu/releases):*
  ```bash
  chmod +x xu-setup-linux-x64 && ./xu-setup-linux-x64 -y
  ```

- **Windows** (Assistente GUI ou PowerShell):
  - **Assistente GUI**: Baixe `xu-setup-windows-x64.exe` em [Releases](https://github.com/xulang-org/xu/releases) e dê um duplo clique para executar o assistente gráfico sem dependências.
  - **Instalador de console ARM64**: Baixe `xu-setup-windows-arm64.exe` em [Releases](https://github.com/xulang-org/xu/releases) e execute `.\xu-setup-windows-arm64.exe --yes` no PowerShell.
  - Os instaladores do SDK declaram execução para o usuário atual e podem ser iniciados em um terminal comum. A instalação para todos os usuários ainda exige privilégios de administrador.
  - **Uma linha no PowerShell**:
    ```powershell
    irm https://xulang.org/install.ps1 | iex
    ```

> Abra um novo terminal e digite `xu --version` para executar de qualquer diretório.

### Opção 3: Hello World em 30 segundos

```bash
# 1. Crie o arquivo-fonte
cat << 'EOF' > main.xu
@main

fn main() int {
    println("Hello, World! Welcome to Xu.")
    << 0
}
EOF

# 2. Execute imediatamente
xu run main.xu

# 3. Compile AOT para um binário nativo otimizado
xu build main.xu -o myapp
./myapp
```

### Documentação

- [Primeiros passos](https://xulang.org/pt-br/docs/start/)
- [Referência CLI](https://xulang.org/pt-br/docs/cli/), incluindo otimização, testes e XACP
- [API da biblioteca padrão e pacotes](https://xulang.org/api/)
- [Módulos nativos e spans emprestados](https://xulang.org/pt-br/docs/native/)

A documentação e o código-fonte da API vivem em [xulang-org/xulang-org](https://github.com/xulang-org/xulang-org).

---

## Aplicações móveis (Phone)

O Xu 0.12.4 gera projetos de aplicativos ARM64 para dispositivos iOS, Simulador iOS e Android.

```sh
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android
```

Cada saída contém um script de compilação da plataforma e um objeto de aplicativo Xu compilado. A camada de design `#ui/phone` inclui alvos de toque, navegação inferior, scaffolds adaptativos, cartões, linhas agrupadas e bottom sheets. O perfil de UI renderiza quadros Draw em um Canvas local do WebView do sistema e oferece suporte à entrada de texto via IME do sistema.
Consulte [Pré-requisitos e limites de Phone](src/ui/host/phone/README.md) e a [galeria de design móvel](https://github.com/xulang-org/examples/blob/main/phone_gallery/README.md).

---

## 🖥️ Desenvolvimento de Kernels e Sistemas Operacionais Bare-Metal

Xu oferece suporte nativo a **kernels de sistemas operacionais, firmware embarcado e drivers bare-metal**. Por meio de uma arquitetura em camadas estritamente isolada, Xu preserva **destruição determinística Zero-GC** e **inferência implícita de propriedade (sem anotações manuais de lifetime)** no código normal, isolando a manipulação de hardware nos 5% inferiores do código:

* **Modo Freestanding sem host**:
  * A diretiva de código `$freestanding`, o manifesto de projeto `xu.xun` (`profile: freestanding`) ou as flags CLI `--profile=freestanding` / `--no-std` eliminam completamente dependências de syscalls do SO anfitrião, agendadores de runtime e libc.
* **Contratos de hardware estritamente isolados**:
  * **Ponteiros brutos (`*raw T`)**: A desreferenciação exige blocos explícitos `unsafe { ... }`; a inferência de propriedade e empréstimo ignora ponteiros brutos inteiramente, mantendo zero atrito no código de aplicação comum;
  * **Barreiras Volatile MMIO**: As primitivas integradas `volatile_read` e `volatile_write` evitam eliminação de código morto (DCE) e movimentação de invariantes de laço (LICM);
  * **Controle preciso de layout de memória**: `@repr("C", align: 4096)` para tabelas de diretório de páginas alinhadas em 4 KB (PML4 / Page Directory) e `@repr("C", packed)` para pacotes de rede de hardware e descritores de controle sem preenchimento.
* **Biblioteca de subsistema núcleo puramente estática (`#core`)**:
  * `#core/arch`: Instruções privilegiadas de CPU (`cli`, `sti`, `hlt`, `pause`, `wfi`), acesso a registradores de controle (`read_cr2/cr3`, `write_cr3`, `invlpg`, `set_vbar`, `set_trap_vector`), descritores de portas de interrupção IDT (`load_idt`), remapeamento do PIC 8259A (`pic_remap`) e inicialização do temporizador PIT 8254;
  * `#core/sync`: Spinlocks seguros contra interrupções `IrqSpinlock` e `Spinlock` acompanhados de guardas RAII `IrqGuard` e `SpinGuard` para **liberação determinística Zero-GC e restauração de interrupções ao sair do escopo**;
  * `#core/task`: `TaskContext` multiarquitetura de 192 bytes alinhado em 16 bytes, troca de contexto atômica (`switch_context`), snapshots completos de registradores (`TrapFrame`) e entradas de despacho de syscalls (`syscall_entry`);
  * `#core/virtio`: Framework de drivers VirtIO MMIO puramente estático, anéis de descritores VirtQueue, `VirtioBlkDriver` (dispositivo de bloco de disco) e `VirtioNetDriver` (placa de rede virtual);
  * `#core/mem` e `#core/alloc`: Intrínsecos de memória sem alocação (`memset`/`memcpy`/`memcmp`) e contratos de alocador conectável (`GlobalAlloc`).
* **Scaffolding instantâneo de projeto de kernel**:
  ```bash
  # Inicialize um novo projeto de kernel bare-metal (gera xu.xun, main.xu, linker.ld e Makefile multiarquitetura)
  xu init --baremetal my_os
  cd my_os

  # Compile binários ELF enxutos de kernel bare-metal entre arquiteturas (~1,9 KB a 2,4 KB)
  make
  # Ou execute diretamente no emulador QEMU
  make qemu
  ```

---

## 🗺️ Roadmap do Projeto

O SDK publicado é a linha de base deste roadmap. Consulte [Status e Limitações](https://xulang.org/pt-br/docs/status/) para os limites de runtime por plataforma alvo.

- [x] **Auto-hospedagem em Xu puro e AOT nativo**: Bootstrap a partir de um SDK Xu publicado, verificação de ponto fixo e emissão direta de código de máquina nativo e WebAssembly
- [x] **Propriedade e inferência de empréstimos em tempo de compilação**: Limpeza determinística de recursos; 0.9.4 conclui verificações para expressões aninhadas e arestas de retorno de laço
- [x] **Corrotinas e canais nativos**: Agendamento via palavra-chave `xu` aliado à comunicação `chan` tipada; portão de concorrência `select` multitarefa 100/100 aprovado
- [x] **Completude da suíte criptográfica**: Conformidade completa SM2/SM3/SM4/SM9; quadro de pilha do emparelhamento SM9 reduzido em 71,5% com zero avisos de compilação
- [x] **Fluxo simbólico e tratamento de erros**: Retorno `<<`, lançamento `>>` e guardas locais obrigatórias `>>> (err) { ... }`
- [x] **Geração de código multiplataforma**: Windows / macOS / Linux, ARM64 / x64 / LoongArch64 / RISC-V, WASM e alvos bare-metal
- [x] **Suporte a kernels de SO e bare-metal**: Perfil freestanding, subsistema puramente estático `#core` (arch/mem/sync/task/alloc/virtio), spinlocks seguros a interrupções, troca de contexto atômica, framework VirtIO e scaffolding em um comando (`xu init --baremetal`)
- [x] **Instalação e autoatualização do SDK**: Assistente Windows, PKG macOS, instalador multiplataforma em arquivo único e `xu up/update`
- [x] **Dependências de módulos reproduzíveis**: `init/get/install`, MVS, arquivos de lock/vendor, proxies, compilações offline/congeladas e cliente de checksum com chave confiável
- [x] **LSP e integração com editores**: `xu-lsp` e extensões VS Code/Cursor; diagnósticos, autocompletar, definições, hover, símbolos, referências, renomeação e formatação
- [x] **Genéricos e bases de otimização SSA**: Monomorfização sem o limite de quatro parâmetros de tipo, promoção escalar SSA, núcleos de laço SSA ARM64 e rotação de laços
- [x] **Diagnósticos e verificação do compilador**: Verificação MIR por passagem, dumps MIR, contadores de acerto de padrões e controles de padrões nomeados
- [x] **Pacotes de infraestrutura**: O módulo separado packages fornece 29 extensões incluindo MySQL, Postgres, Redis, ClickHouse, Kafka e SQLite
- [x] **Benchmarks multilíngues rastreáveis**: 153 cargas de trabalho e 14 benchmarks determinísticos de stdlib em seis plataformas ARM64/x86-64, mantendo versões medidas de compiladores, procedência e verificação de saída
- [x] **Depurador interativo de código-fonte integrado**: `xu debug` controla breakpoints DWARF, pilhas de chamada e inspeção tipada de variáveis locais via LLDB/GDB com modo em lote não interativo
- [x] **Expansão avançada do otimizador**: Promoção escalar SSA mais profunda com provas de admissão de registros de structs, planejamento de tiles inspirado em TVM, LUT-GEMM de baixos bits e fusão em pipeline de operadores
- [ ] **Validação completa de runtime em máquinas alvo**: Portões de instalação do SDK nativo cobrem macOS ARM64/x64, Linux ARM64/x64 e Windows x64/ARM64. Ampliação contínua de verificações de biblioteca, rede, concorrência e UI desktop em cada alvo; SDKs LoongArch64 e RISC-V são compilados de forma cruzada.
- [ ] **Infraestrutura pública de pacotes**: Verificação de checksum com chave confiável, MVS e clientes proxy/vendor estão implementados. Serviços públicos de proxy/checksum e testemunhas independentes exigem implantação e validação de disponibilidade separadas.

---

## 🌟 Junte-se à Comunidade e Apoie o Xu

Xu é uma linguagem de programação de sistemas open source voltada para o futuro. Se você acredita em **desempenho extremo Zero-GC aliado a uma sintaxe moderna e ergonômica**, convidamos você a se juntar a nós!

- ⭐ **Dê uma Estrela ao repositório**: Se o Xu dialoga com a sua filosofia de engenharia, dê uma **Star** no [GitHub](https://github.com/xulang-org/xu) — isso impulsiona o nosso desenvolvimento!
- 💬 **Feedback e discussões**: Tem solicitações de recursos ou sugestões? Abra uma discussão ou issue no [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🤝 **Contribuir e Pull Requests**: Contribuições externas são bem-vindas! Faça um fork do repositório, crie uma branch a partir de `dev` e envie um [Pull Request](https://github.com/xulang-org/xu/pulls) seguindo [CONTRIBUTING.md](CONTRIBUTING.md).
- 📊 **Insights de benchmarks**: Explore benchmarks profundos de CPU e memória em 153 cargas de trabalho em [xulang.org/pt-br/benchmarks](https://xulang.org/pt-br/benchmarks/).
- 📚 **Documentação completa**: Leia guias, especificações de sintaxe e tutoriais em [xulang.org](https://xulang.org/pt-br/).

---

## 📚 Referências Acadêmicas e Agradecimentos

Partes do otimizador do compilador, gerador de código, kernels de tile e tensor, runtime, biblioteca padrão e motor LLM em Xu puro são implementações de referência independentes inspiradas e adaptadas dos seguintes artigos científicos e projetos técnicos. Agradecemos sinceramente a todos os autores e pesquisadores por publicarem seus trabalhos abertamente e impulsionarem a engenharia de sistemas, compiladores e aprendizado de máquina.

### Otimização de Compiladores e Geração de Código

- **Auto-Vetorização SLP** (`src/xu/mir/opt_slp.xu`): Samuel Larsen & Saman Amarasinghe, [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320), PLDI 2000 — implementação de referência de auto-vetorização SLP intrabloco de 128 bits.
- **Layout de Blocos Básicos Ext-TSP** (`src/xu/mir/opt_cfg.xu`): Andy Newell & Sergey Pupyrev, [*Improved Basic Block Reordering*](https://arxiv.org/abs/1809.04676), IEEE Transactions on Computers 2020 ([DOI](https://doi.org/10.1109/TC.2020.2982888)) — implementação de referência de layout de cadeias quentes Extended-TSP.
- **Reordenação PGO de Funções Binárias** (`src/xu/driver/driver.xu`, `src/xu/driver/pgo.xu`, `src/xu/mir/opt_cfg.xu`): Maksim Panchenko, Rafael Auler, Bill Nell & Guilherme Ottoni, [*BOLT: A Practical Binary Optimizer for Data Centers and Beyond*](https://arxiv.org/abs/1807.06735), CGO 2019 ([DOI](https://doi.org/10.1109/CGO.2019.8661201)) — design de referência para agrupamento de funções guiado por perfil e isolamento de blocos frios.
- **Estimativa Estática de Frequência de Ramos** (`src/xu/mir/opt_cfg.xu`): Youfeng Wu & James R. Larus, [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725), MICRO 1994 — implementação de referência de estimativa estática de pesos de arestas no CFG.
- **Previsão Estática de Ramos e Ponderação de Chamadas** (`src/xu/codegen/regalloc.xu`): Thomas Ball & James R. Larus, [*Branch Prediction For Free*](https://doi.org/10.1145/155090.155119), PLDI 1993 — heurísticas de referência para ponderação de pontos de chamada na alocação de registradores.
- **Jump Threading Correlacionado** (`src/xu/mir/opt_jump_thread.xu`): Rastislav Bodík, Rajiv Gupta & Mary Lou Soffa, [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929), PLDI 1997 — implementação de referência de jump threading correlacionado baseado em dominadores e intervalos.
- **Promoção em Registradores de Endereços Invariantes de Laço** (`src/xu/mir/opt_licm.xu`): John Lu & Keith D. Cooper, [*Register Promotion in C Programs*](https://doi.org/10.1145/258915.258943), PLDI 1997 — implementação de referência de promoção em registradores em laços.
- **Cálculo Iterativo de Dominância** (`src/xu/mir/opt_gvn.xu`, `src/xu/mir/opt_jump_thread.xu`): Keith D. Cooper, Timothy J. Harvey & Ken Kennedy, [*A Simple, Fast Dominance Algorithm*](https://scholarship.rice.edu/handle/1911/96345), Rice University TR-06-33870 (2001/2006) — implementação de referência de árvores de dominadores imediatos.
- **Numeração Global de Valores em Árvore de Dominadores (GVN)** (`src/xu/mir/opt_gvn.xu`): Preston Briggs, Keith D. Cooper & L. Taylor Simpson, [*Value Numbering*](https://doi.org/10.1002/%28SICI%291097-024X%28199706%2927:6%3C701::AID-SPE104%3E3.0.CO;2-0), Software—Practice & Experience 1997 — implementação de referência de GVN com escopo em árvore de dominadores.
- **Alocação de Registradores por Varredura Linear e Lacunas de Vida** (`src/xu/codegen/regalloc.xu`): Massimiliano Poletto & Vivek Sarkar, [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250), ACM TOPLAS 1999; Christian Wimmer & Hanspeter Mössenböck, [*Optimized Interval Splitting in a Linear Scan Register Allocator*](https://doi.org/10.1145/1064979.1064998), VEE 2005 — implementação de referência de alocação linear com lacunas de intervalo.
- **Divisão Inteira por Constantes Invariantes** (`src/xu/mir/opt_divc.xu`): Torbjörn Granlund & Peter L. Montgomery, [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/773473.178249), PLDI 1994 (junto a Henry S. Warren Jr., *Hacker's Delight*, Cap. 10) — implementação de referência para divisão e resto inteiro com sinal por constante.

### Compilação de Tiles, Kernels Tensoriais e Inferência / Pós-Treinamento de LLM

- **Compilação Tensorial e Planejamento de Tiles** (`src/tile/mod.xu`, `src/tile/dlpack.xu`): Tianqi Chen et al., [*TVM: An Automated End-to-End Optimizing Compiler for Deep Learning*](https://arxiv.org/abs/1802.04799), OSDI 2018 — inspiração de referência para planejamento de tiles e interoperabilidade zero-copy DLPack.
- **Perfis de Tiles Conscientes de Microarquitetura** (`src/tile/profile.xu`): Junru Shao et al., [*Tensor Program Optimization with Probabilistic Programs*](https://arxiv.org/abs/2205.13603) (MetaSchedule), NeurIPS 2022; Perry Gibson & José Cano, [*Transfer-Tuning: Reusing Auto-Schedules for Efficient Tensor Program Code Generation*](https://arxiv.org/abs/2201.05587), PACT 2022 — design de referência para desacoplar perfis de hierarquia de cache dos emissores de micro-kernels.
- **GEMM por Tabela de Consulta de Baixos Bits (LUT-GEMM)** (`src/tile/lut.xu`): Jianyu Wei et al., [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://arxiv.org/abs/2407.00088), EuroSys 2025 — implementação de referência de multiplicação matricial por tabela de consulta de 4 bits e 2 bits.
- **Fusão em Pipeline de Operadores e Softmax Online** (`src/tile/pipe.xu`, `examples/llm_engine/main.xu`): Yifan Zhao, Egan Johnson, Prasanth Chatarasi, Vikram Adve & Sasa Misailovic, [*Neptune: Advanced ML Operator Fusion for Locality and Parallelism on GPUs*](https://arxiv.org/abs/2510.08726), arXiv 2025; Maxim Milakov & Natalia Gimelshein, [*Online normalizer calculation for softmax*](https://arxiv.org/abs/1805.02867), arXiv 2018 — implementação de referência de passagens de redução fusionadas e normalização Softmax online.
- **Cache KV PagedAttention** (`examples/llm_engine/main.xu`, `src/xu/mir/lower_tensor_attn.xu`, `src/xu/mir/ai/attention.xu`): Woosuk Kwon et al., [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://arxiv.org/abs/2309.06180), SOSP 2023 — implementação de referência de cache KV paginado e kernels SIMD de atenção paginada.
- **Blocos Fundamentais de Transformer, SSM e Quantização** (`src/tensor/ops.xu`, `src/tensor/float.xu`, `examples/llm_engine/main.xu`):
  - Jianlin Su et al., [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864) (RoPE), Neurocomputing 2024.
  - Bowen Peng et al., [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071), ICLR 2024.
  - Biao Zhang & Rico Sennrich, [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467) (RMSNorm), NeurIPS 2019.
  - Noam Shazeer, [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202) (SwiGLU / GeGLU), arXiv 2020.
  - Albert Gu & Tri Dao, [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752), COLM 2024.
  - DeepSeek-AI, [*DeepSeek-V2: A Strong, Economical, and Efficient Mixture-of-Experts Language Model*](https://arxiv.org/abs/2405.04434) (Multi-head Latent Attention / MLA), arXiv 2024.
  - Yaniv Leviathan, Matan Kalman & Yossi Matias, [*Fast Inference from Transformers via Speculative Decoding*](https://arxiv.org/abs/2211.17192), ICML 2023.
  - Paulius Micikevicius et al., [*FP8 Formats for Deep Learning*](https://arxiv.org/abs/2209.05433) (E4M3 / E5M2), arXiv 2022.
- **Pós-Treinamento e Otimização** (`src/tensor/ops.xu`, `examples/llm_engine/main.xu`):
  - Edward J. Hu et al., [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685), ICLR 2022.
  - Rafael Rafailov et al., [*Direct Preference Optimization: Your Language Model is Secretly a Reward Model*](https://arxiv.org/abs/2305.18290) (DPO), NeurIPS 2023.
  - Zhihong Shao et al., [*DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models*](https://arxiv.org/abs/2402.03300) (GRPO), arXiv 2024.
  - John Schulman et al., [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347) (recorte PPO), arXiv 2017.
  - Ilya Loshchilov & Frank Hutter, [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101) (AdamW), ICLR 2019.

### Biblioteca Padrão, Criptografia e Algoritmos Clássicos

- **Ordenação** (`src/sort/mod.xu`): David R. Musser, [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23) (Introsort), Software—Practice & Experience 1997; Jon L. Bentley & M. Douglas McIlroy, [*Engineering a Sort Function*](https://doi.org/10.1002/spe.4380231105) (seleção de pivô Tukey ninther), Software—Practice & Experience 1993.
- **Construção de Arrays de Sufixos** (`src/index/suffixarray/mod.xu`): Udi Manber & Gene Myers, [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058), SIAM Journal on Computing 1993.
- **Busca em Strings** (`src/strings/mod.xu`): R. Nigel Horspool, [*Practical Fast Searching in Strings*](https://doi.org/10.1002/spe.4380100608) (Boyer–Moore–Horspool), Software—Practice & Experience 1980.
- **Composição Alfa** (`src/image/draw/mod.xu`): Thomas Porter & Tom Duff, [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606), ACM SIGGRAPH 1984.
- **Geração de Números Pseudoaleatórios** (`src/math/rand/mod.xu`): Sebastiano Vigna, [*An Experimental Exploration of Marsaglia's Xorshift Generators, Scrambled*](https://arxiv.org/abs/1402.6246) (`xorshift64*`), ACM TOMS 2016 ([DOI](https://doi.org/10.1145/2845077)).
- **Galois/Counter Mode (GCM)** (`src/crypto/cipher/gcm.xu`): David A. McGrew & John Viega, [*The Security and Performance of the Galois/Counter Mode (GCM) of Operation*](https://eprint.iacr.org/2004/193), INDOCRYPT 2004 ([DOI](https://doi.org/10.1007/978-3-540-30556-9_27)).

### Estruturas de Dados de Runtime, Concorrência e Resolução de Pacotes (Notas Técnicas)

- **Tabela Hash SwissTable** (`src/runtime/core/map.xu`): Matt Kulukundis (Google Abseil), [*SwissTable — Designing a Fast, Efficient, Cache-friendly Hash Table*](https://abseil.io/about/design/swisstables), CppCon 2017 — implementação de referência de sondagem SWAR de bytes de controle de 8 slots.
- **Anel Limitado sem Bloqueios para Canais** (`src/runtime/core/chan.xu`): Dmitry Vyukov, [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue), 1024cores — implementação de referência de buffers circulares sem bloqueios para canais limitados.
- **Seleção Mínima de Versões (MVS)** (`src/xu/driver/dep_graph.xu`): Russ Cox, [*Minimal Version Selection (MVS)*](https://research.swtch.com/vgo-mvs), 2018 — implementação de referência para resolução reproduzível de dependências de módulos.

---

## Licença

A linguagem de programação Xu é software livre sob a [Licença MIT](LICENSE).
