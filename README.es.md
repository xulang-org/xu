<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">El Lenguaje de Programación Xu</h1>

<p align="center">
  <b>Rendimiento de Sistemas sin GC, Propiedad Inferida y Concurrencia Nativa — De Kernels Bare-Metal a IA y Apps Nativas</b><br>
  <sub>Un lenguaje de sistemas AOT autoalojado con backends multiarquitectura propios — sin dependencia de LLVM, sin recolector de basura y sin malabares de anotaciones de lifetimes.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <b>Español</b> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Playground Online (Sin Instalación)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>Panel de Benchmarks en 6 Plataformas</b></a> &nbsp;•&nbsp;
  <a href="#-inicio-rápido">🚀 <b>Inicio Rápido en 30s</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Notas de Versión</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Descargar Instaladores</b></a>
</p>

---

> **Descargas Oficiales del SDK**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — Consulta las [Notas de Versión](RELEASES.md) para ver el registro de cambios, cobertura por plataforma y guías de migración.

## ⚡ Xu de un Vistazo

### 1. Concurrencia Estructurada, Vistas Sin Copia y Errores Simbólicos

Seguridad de préstamos en tiempo de compilación y paralelismo multinúcleo M:N — sin GC, sin desorden de `if err != nil` ni parámetros explícitos de lifetimes:

```xu
@main
#errors

// Flujo simbólico: `<<` retorna, `>>` lanza error; sin `if err != nil` ni pánicos de `unwrap()`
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

### 2. Obligaciones Lineales de Recursos y Préstamos Disjuntos de Campos

Garantiza en compilación que concesiones, bloqueos y handles FFI se liberen en cada ruta de control de flujo (`@obligation` / diagnóstico `XU024`), mientras se prestan subcampos disjuntos de un struct en paralelo:

```xu
@main

// Obligación lineal en tiempo de compilación: omitir `.release()` falla la compilación (XU024)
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
    // Préstamos mutables disjuntos de campos sensibles a la ruta (sin anotaciones de lifetimes)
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

> **Contrato de Memoria y Hardware**: El código ordinario usa propiedad inferida (`&x` compartido, `$&x` exclusivo) con liberación determinista por ámbito y sin GC. Solo la capa inferior (kernels de SO, drivers MMIO, FFI de C) usa `*raw T` dentro de bloques explícitos `unsafe { ... }`, `volatile_read` / `volatile_write`, `@repr("C", align: N)`, `@repr("C", packed)` y `$freestanding`. Consulta la [Guía del Modelo de Memoria](https://xulang.org/docs/lang/memory/).

---

## 🎯 ¿Por Qué Xu? Seis Capacidades Fundamentales

1. **Propiedad sin GC y sin el Infierno de Anotaciones de Lifetimes**
   Inferencia de propiedad y préstamos en compilación, préstamos disjuntos de campos sensibles a la ruta en base 512, enums con carga de referencia `Opt#&T`, vistas sin propiedad `split_mut` (`[$]T`), reutilización de slices guiada por drop al estilo Perceus (`opt_drop_reuse`) y contratos lineales `@obligation` / `@acquire` / `@release` en compilación.
2. **Concurrencia Nativa Multinúcleo M:N y Ámbitos Estructurados**
   Planificador M:N integrado en Linux, macOS y Windows (x64 y ARM64), microcorutinas de 16 KiB acotadas por grafo de llamadas, rendezvous de canales sin copia pila a pila, préstamo léxico `xu.scope` y handles compartidos atómicos `sync.Shared#T`.
3. **Flujo de Control y Errores Visible y sin Repetición**
   `<<` retorna, `>>` lanza error, `>>>` propaga, `>>> (err) { ... }` maneja en el punto de llamada, `<-` hace break, `->` hace continue, `<<<` sale y `${name}` interpola identificadores dejando literal el `$` suelto.
4. **Compilador AOT Multidestino Autoalojado (Cero Dependencia de LLVM)**
   Compilador autoalojado de punto fijo que emite código máquina nativo directamente a Mach-O (con firma ad-hoc integrada), ELF (PIE/RELRO/CET), PE32+ (`.pdata`/`.xdata`), XuOS `.xex`, `wasm32-wasi`, UEFI y ELF32 para MCU bare-metal (`thumbv7em`, `riscv32imac`, `xtensa-esp32`). Los binarios nativos independientes típicos ocupan ~32–50 KiB, con compilaciones rápidas `--fast`, generación de código en paralelo `-j N`, PGO y `--tensor-fusion`.
5. **Un Solo Lenguaje en Todo el Stack**
   Desde `$freestanding` + 25 módulos `#core/*` de SO/hardware (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3, PSCI, SBI) y FFI de C (`xu cbind`), hasta `#simd` / `#tile` / `#tensor` + GPU multibackend (`Metal`, `CUDA`, `Vulkan`), criptografía poscuántica y nacional en Xu puro (`ML-KEM`, `ML-DSA`, `BLAKE3`, `HPKE`, `SM2/3/4/9`), UI nativa de escritorio (`--desktop`) y móvil (`--phone`) y el protocolo de control agéntico XACP.
6. **Cadena de Herramientas de Ciclo Cerrado en un Solo Binario**
   `build`, `run`, `check` (`--diag-format=json`), `test`, `debug` (DWARF + LLDB/GDB), `introspect`, `cbind`, `init` / `get` / `install` (MVS + `xu.lock` + `--frozen`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup` y `update` en una toolchain unificada.

---

## ⚖️ Comparativa de Lenguajes de Sistemas

| Dimensión | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Modelo de Memoria y Seguridad** | `malloc`/`free` manual<br>*(Riesgo de UB y UAF)* | Manual + `Allocator` explícito<br>*(Modos de seguridad en ejecución, sin borrow checker)* | Propiedad en compilación<br>*(Anotaciones explícitas `'a` de lifetimes)* | GC por rastreo<br>*(Pausas STW y sobrecarga de heap)* | **Propiedad en compilación + inferencia de préstamos**<br>*(Sin GC, verificaciones lineales `@obligation`, sin sintaxis `'a`)* |
| **Runtime y Tamaño de Binario** | Sin runtime (~16–50 KiB) | Sin runtime oculto (~50–500 KiB) | Runtime mínimo (~400+ KiB) | GC pesado + planificador (~2+ MiB) | **Sin GC, binario nativo compacto (~32–50 KiB típico)** |
| **Concurrencia** | Hilos del SO / librerías | Hilos del SO / E/S explícita | Hilos del SO / runtimes `async` *(funciones coloreadas)* | Goroutines nativas + canales | **Corutinas M:N `xu` nativas + `chan` + `xu.scope`** |
| **Flujo de Errores y Control** | Códigos de error / excepciones | Uniones de error (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **Simbólico `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Compilador y Cross-Build** | GCC / Clang + sysroots externos | Compilación cruzada integrada (LLVM + autoalojado) | LLVM + toolchains destino (`rustup`) | Compilación cruzada integrada (sin CGo) | **AOT autoalojado, sin LLVM, todos los destinos integrados** |
| **Genéricos y Comptime** | Plantillas / macros | `comptime` de primera clase | Traits + macros procedimentales | Genéricos (sin especialización) | **Genéricos `#T` monomorfizados + `if const` / `for const` / `@fields(T)`** |
| **Bare-Metal y Kernels** | Nativo (unsafe en todo) | Nativo (`freestanding` + `@asm`) | `no_std` (lifetimes/unsafe pesados) | No diseñado para kernels | **`$freestanding` nativo + 25 módulos `#core/*` + `unsafe` aislado** |
| **Toolchain y Paquetes** | Fragmentado (CMake/Make/Conan) | `zig build` + paquetes zon | Unificado (`cargo`) | Unificado (`go`) | **Toolchain en un binario + MVS `xu.xun` / `xu.lock`** |
| **Baterías Incluidas** | libc/STL mínima | Stdlib enfocada | Std mínima + crates.io | Rica stdlib de red | **Stdlib rica + cripto PQC/SM + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 Prueba Real: Construido con Xu

Sistemas reales y repositorios del ecosistema desarrollados hoy en Xu:

| Proyecto | Qué Demuestra |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Microkernel híbrido x86_64 freestanding en Xu puro con 60 subsistemas XNU/Darwin + POSIX verificados en hardware (SMP, VFS, TCP/IP, Mach IPC, cargador `.xex`). |
| [**Paquetes Oficiales (`packages`)**](https://github.com/xulang-org/packages) | **55 paquetes oficiales (`v1.63.1`)**: MySQL, PostgreSQL, SQLite `dlopen` en Xu puro, Redis, Kafka, S3, OpenAI/Anthropic/Gemini, MCP, A2A, Agent, RAG, Guardrails, Eval, `voice_tts` y GPU multibackend (`gpu`, `metal`, `llm_metal`, `cuda_native`, `vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | Motor multimedia, de procesamiento de audio/vídeo y broadcast GPU-first en Xu puro. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | Motor de videojuegos 2D/3D en Xu puro (`#gpu` + `#window`, PBR + sombras CSM, colisión y física 3D, GLB/OBJ/STL, editor nativo). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Red federada E2EE poscuántica para humanos y agentes de IA (firmas de anillo `ristretto255`, PQ-TreeKEM híbrido `X25519 + ML-KEM-768`, TLS 1.3 + ACME v2 en Xu puro). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 cargas multilenguaje** (0 fallos en Xu) medidas en 6 plataformas CI SO × Arquitectura frente a C (Clang), Rust (`rustc`) y Go — p. ej. media geométrica `1.00x` C, `0.92x` Rust y `0.59x` Go en `macos-arm64`. |
| [**Ejemplos**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**Sitio Web**](https://github.com/xulang-org/xulang-org) | Ejemplos ejecutables (incluida inferencia local de LLM GGUF), integración de editor `xu-lsp` y el playground WebAssembly en el navegador en [xulang.org](https://xulang.org). |

---

## 🚀 Inicio Rápido

### 1. Playground Instantáneo en el Navegador (Sin Instalación)

Prueba Xu directamente en el **[Playground Online de xulang.org](https://xulang.org/playground/)**. El sandbox WebAssembly ejecuta un subconjunto de Xu (tipos, flujo de control, structs, diagnósticos de préstamos, canales cooperativos y demos de UI en canvas); los hilos multinúcleo, redes nativas, FFI de C, GPU y apps de escritorio usan el SDK nativo.

### 2. Instalar el SDK Nativo

- **macOS / Linux**:
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows (PowerShell o Asistente Gráfico)**:
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  O descarga `xu-setup-windows-x64.exe` (asistente GUI autoredibujado) o `xu-setup-windows-arm64.exe` (`--yes`) desde [GitHub Releases](https://github.com/xulang-org/xu/releases).

### 3. Compilar, Ejecutar, Probar y Compilación Cruzada en 30 Segundos

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # Compilar y ejecutar al instante
xu test .                                          # Ejecutar suites fn test_*
xu build . -o hello_xu                             # Ejecutable AOT nativo optimizado
xu build . --target linux-arm64 -o hello_arm64     # Compilación cruzada sin configuración externa
xu build . --target wasm32-wasi -o hello.wasm      # Destino WebAssembly WASI
```

### 4. Destinos de Escritorio, Móvil y Bare-Metal

```bash
# Paquete nativo de escritorio (macOS .app, Windows .exe, Linux ELF; combinable con --xacp)
xu build app/ --desktop -o MyApp

# Proyectos móviles (dispositivo/simulador iOS y Android ARM64; --phone-profile ui|game)
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# Esqueleto de kernel de SO bare-metal freestanding (imagen ELF ~2 KiB, lista para QEMU)
xu init --baremetal my_os && cd my_os && make qemu
```

Consulta la [Referencia CLI](https://xulang.org/docs/cli/), la [Guía de UI de Escritorio](https://xulang.org/docs/ui/), la [Guía Móvil](src/ui/host/phone/README.md) y la [Guía de SO y Bare-Metal](https://xulang.org/docs/os/).

---

## 🗺️ Hoja de Ruta

Línea base: lanzamientos publicados del SDK. Consulta [Estado y Limitaciones](https://xulang.org/docs/status/) para conocer los límites exactos por plataforma.

- [x] **Compilador AOT Nativo Autoalojado (Sin LLVM)**: Autoalojamiento de punto fijo emitiendo ARM64, x86-64, LoongArch64, RISC-V 64, XuOS `.xex`, WASI, UEFI y MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`)
- [x] **Propiedad de Precisión, Préstamos y Obligaciones Lineales**: Préstamos de campos sensibles a la ruta en base 512, enums de referencia `Opt#&T`, `split_mut` (`[$]T`), `opt_drop_reuse`, contratos `@obligation` / `@acquire` / `@release` y verificación de asignador `XU_DEBUG_FREE`
- [x] **Concurrencia M:N Multinúcleo y Ámbitos Estructurados**: Planificador M:N predeterminado en Linux/macOS/Windows, microcorutinas de pila acotada de 16 KiB, canales rendezvous sin copia, `xu.scope` y `sync.Shared#T`
- [x] **Pipeline de Compilador y Optimizador**: Modo rápido `--fast`, generación de código paralela `-j N`, PGO, regalloc voraz, vectorización NEON/AVX2, `--tensor-fusion`, tablas de salto y comprobaciones de equivalencia MIR offline con Z3
- [x] **SO Freestanding y Sustrato Hardware**: `$freestanding`, 25 módulos `#core/*` (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3/PSCI/SBI), `@interrupt`, `@repr("C")`, `asm!` en línea y `xu init --baremetal`
- [x] **Criptografía Moderna y Poscuántica**: `ML-KEM`, `ML-DSA`, `HPKE`, `BLAKE3`, `ristretto255`, `ring`, `X25519`, `Ed25519`, TLS 1.3 y `SM2/SM3/SM4/SM9/ZUC/GMTLS` en Xu puro
- [x] **UI Nativa, GPU, IA y XACP**: Escritorio (`--desktop`), Móvil (`--phone`), `#gpu`/`#window`, `#simd`/`#tile`/`#tensor`, 55 paquetes oficiales (`v1.63.1`) y control agéntico XACP
- [x] **Herramientas de Desarrollo y Benchmarks**: `xu debug` (DWARF + LLDB/GDB), `xu introspect` + `xu-lsp 0.4.0`, `--diag-format=json`, `xu cbind`, paquetes MVS reproducibles y benchmarks multilenguaje de 161 cargas en 6 plataformas frente a C (Clang), Rust (`rustc`) y Go
- [ ] **Validación Completa en Máquinas Destino**: Ampliar matrices de pruebas en hardware real en los 6 destinos alojados SO × Arquitectura más placas LoongArch64, RISC-V y MCU compiladas de forma cruzada
- [ ] **Registro Público de Paquetes y Servicios Witness**: Alojar servicios públicos `XUPROXY` / `XUSUMDB` y testigos de transparencia independientes (la verificación en cliente ya está implementada)

---

## 📚 Documentación y Políticas

- **Documentación y Tutoriales**: [Primeros Pasos](https://xulang.org/docs/start/) · [Sintaxis](https://xulang.org/docs/lang/syntax/) · [Modelo de Memoria](https://xulang.org/docs/lang/memory/) · [Concurrencia](https://xulang.org/docs/lang/concurrency/) · [CLI y XACP](https://xulang.org/docs/cli/) · [Referencia API](https://xulang.org/api/) · [FFI Nativo](https://xulang.org/docs/native/)
- **Gobernanza del Proyecto**: [Notas de Versión](RELEASES.md) · [Política de Seguridad (`XU-CT-CONTRACT v1`)](SECURITY.md) · [Política de Estabilidad y SemVer](STABILITY.md) · [Contribuir](CONTRIBUTING.md)
- **Benchmarks**: [Panel en Vivo de 6 Plataformas](https://xulang.org/benchmarks) · [Código Fuente de la Suite](https://github.com/xulang-org/bench)

## 📖 Referencias y Agradecimientos

El compilador autoalojado de Xu, el verificador de propiedad y préstamos, el optimizador MIR, el asignador de registros, el runtime M:N, la suite criptográfica, las bibliotecas de compresión/cálculo numérico y los kernels de tensores y tiles se apoyan en décadas de investigación fundamental en lenguajes de programación, compiladores, sistemas, criptografía, algoritmos y aprendizaje automático. Expresamos nuestro sincero agradecimiento a los autores de los artículos, especificaciones e informes técnicos que figuran a continuación, así como a las comunidades científicas y de estandarización (ACM PLDI / POPL / OOPSLA / SOSP / EuroSys / TOPLAS, IEEE CGO / MICRO / EuroS&P / TC, IACR, IETF, NIST, NeurIPS, ICLR y más). Además de la literatura académica citada, el diseño y las prácticas de ingeniería de Xu también se beneficiaron de los [Rust RFCs](https://rust-lang.github.io/rfcs/) (propiedad/NLL), del diseño de [Go Runtime & MVS](https://research.swtch.com/vgo) y de [Abseil SwissTables](https://abseil.io/about/design/swisstables).

### Frontend del Compilador, Propiedad y Análisis de Préstamos

- **Tiempos de Vida No Léxicos y Préstamos en Dos Fases (NLL & Two-Phase Borrows)**: Niko Matsakis et al. (Rust RFC 2094 / RFC 2025), [*Non-Lexical Lifetimes*](https://rust-lang.github.io/rfcs/2094-nll.html) & [*Nested Method Calls*](https://rust-lang.github.io/rfcs/2025-nested-method-calls.html) — implementado en `src/xu/borrow/borrow.xu`, `src/xu/borrow/borrow_stmt.xu` y `src/xu/checker/fn_check.xu`.
- **Puntos Fijos de Interpretación Abstracta y Place Capability Graphs (PCG)**: Patrick Cousot & Radhia Cousot (ACM POPL 1977), [*Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*](https://doi.org/10.1145/512950.512973); Zachary Grannan, Aurel Bílá, Jonáš Fiala, Jasper Geer, João Pereira de Medeiros, Peter Müller, Alexander J. Summers (ACM OOPSLA 2025), [*Place Capability Graphs: A General-Purpose Model of Rust's Ownership and Borrowing Guarantees*](https://doi.org/10.1145/3763122) ([arXiv:2503.21691](https://arxiv.org/abs/2503.21691)) — proyección disjunta de rutas de campos y puntos fijos de Kleene en bucles en `src/xu/borrow/path.xu` y `src/xu/borrow/loop.xu`, junto con tipos lineales `@obligation` y genéricos constantes en tiempo de compilación en `src/xu/checker/scope_move.xu`, `src/xu/checker/const_generic.xu` y `src/xu/opt/opt_layout.xu`.

### Optimización MIR, Vectorización y Asignación de Registros

- **Construcción del Árbol de Dominadores**: Keith D. Cooper, Timothy J. Harvey, Ken Kennedy (Rice University / SPE 2001), [*A Simple, Fast Dominance Algorithm*](https://hdl.handle.net/1911/96345) — implementado en `src/xu/opt/analysis.xu`.
- **Reducción de Fuerza para División Entera y Jump Threading Correlacionado**: Torbjörn Granlund & Peter L. Montgomery (ACM PLDI 1994), [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/178243.178249); Rastislav Bodík, Rajiv Gupta, Mary Lou Soffa (ACM PLDI 1997), [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929) — implementado en `src/xu/opt/opt_divc.xu` y `src/xu/opt/opt_jump_thread.xu`.
- **Paralelismo a Nivel de Superpalabra (SLP) y Look-Ahead SLP**: Samuel Larsen & Saman Amarasinghe (ACM PLDI 2000), [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320); Vasileios Porpodas, Rodrigo C. O. Rocha, Luís F. W. Góes (IEEE/ACM CGO 2018), [*Look-Ahead SLP: Auto-vectorization in the Presence of Commutative Operations*](https://doi.org/10.1145/3168807) — implementado en `src/xu/opt/opt_slp.xu`, `src/xu/opt/opt_slp_la.xu` y vectorización SIMD predicada de bucles en `src/xu/opt/opt_loop_vec.xu`.
- **Reutilización de Memoria In Situ Guiada por Liberación (Perceus)**: Alex Reinking, Ningning Xie, Leonardo de Moura, Daan Leijen (ACM PLDI 2021), [*Perceus: Garbage Free Reference Counting with Reuse*](https://doi.org/10.1145/3453483.3454032) — reducción de liberación de propiedad a reutilización en `src/xu/opt/opt_drop_reuse.xu`.
- **Predicción Estática de Saltos y Disposición Ext-TSP de Bloques Básicos**: Youfeng Wu & James R. Larus (IEEE/ACM MICRO 1994), [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725); Andy Newell & Sergey Pupyrev (IEEE Transactions on Computers, 2020), [*Improved Basic Block Reordering*](https://doi.org/10.1109/TC.2020.2982888) — implementado en `src/xu/opt/opt_cfg.xu`.
- **Asignación de Registros Linear-Scan y Rápida de Un Solo Paso**: Massimiliano Poletto & Vivek Sarkar (ACM TOPLAS, 1999), [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250); Christian Wimmer & Michael Franz (IEEE/ACM CGO 2010), [*Linear Scan Register Allocation on SSA Form*](https://doi.org/10.1145/1772954.1772979); Tobias Schwarz, Tobias Kamm, Alexis Engelke (2025), [*TPDE: A Fast Adaptable Compiler Back-End Framework*](https://arxiv.org/abs/2505.22610) — implementado en `src/xu/codegen/regalloc.xu`, `src/xu/codegen/regalloc_fast.xu` y coloreado de locales WASM en `src/xu/codegen/wasm_opt.xu`.
- **Registros de Transparencia y Bases de Datos de Sumas de Comprobación Verificables**: IETF [*RFC 6962 (Certificate Transparency)*](https://www.rfc-editor.org/rfc/rfc6962) — verificación de cliente para registros de transparencia Merkle en `src/internal/sumdb/mod.xu` y `src/xu/driver/dep_sumdb.xu`.

### Runtime, Concurrencia, Memoria y Hashing

- **Concurrencia M:N, Canales MPMC Sin Bloqueos y Mapas de Direccionamiento Abierto**: C. A. R. Hoare (CACM, 1978), [*Communicating Sequential Processes*](https://doi.org/10.1145/359576.359585); Dmitry Vyukov (2010), [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue); Matt Kulukundis (CppCon 2017 / Abseil), [*SwissTable*](https://abseil.io/about/design/swisstables) — implementado en `src/runtime/core/sched.xu`, `src/runtime/core/chan.xu` y `src/runtime/core/map.xu`.
- **Asignadores Segregated-Fit y Buddy**: Kenneth C. Knowlton (CACM, 1965), [*A Fast Storage Allocator*](https://doi.org/10.1145/365628.365655) — implementado en `src/runtime/core/core.xu` y `src/core/alloc/mod.xu`.
- **CRC Slicing-by-8 y Hashing Rápido No Criptográfico**: Michael E. Kounavis & Frank L. Berry (IEEE ISCC 2005 / IEEE TC 2008), [*A Systematic Approach to Building High Performance Software-Based CRC Generators*](https://doi.org/10.1109/TC.2008.158) — implementado en `src/hash/crc32/mod.xu`, `src/hash/crc64/mod.xu`, junto con XXHash/XXH3 en `src/hash/xxhash/mod.xu`.

### Criptografía Moderna, Poscuántica y Protocolos de Red

- **Criptografía de Retículos Poscuántica y KEM Híbrido**: NIST [*FIPS 203 (ML-KEM)*](https://doi.org/10.6028/NIST.FIPS.203), NIST [*FIPS 204 (ML-DSA)*](https://doi.org/10.6028/NIST.FIPS.204) y Manuel Barbosa, Deirdre Connolly, João Diogo Duarte, Aaron Kaiser, Peter Schwabe, Karolin Varner, Bas Westerbaan (IACR ePrint 2024/039), [*X-Wing: The Hybrid KEM You've Been Looking For*](https://eprint.iacr.org/2024/039) — implementado en `src/crypto/mlkem/mod.xu`, `src/crypto/mldsa/mod.xu` y `src/crypto/kem/mod.xu`.
- **Curvas Elípticas, Ristretto255, Emparejamientos y Firmas en Anillo**: Daniel J. Bernstein (PKC 2006), [*Curve25519: New Diffie-Hellman Speed Records*](https://doi.org/10.1007/11745853_14); Daniel J. Bernstein et al. (CHES 2011), [*High-speed high-security signatures*](https://doi.org/10.1007/978-3-642-23951-9_9); Daniel J. Bernstein, Mike Hamburg, Anna Krasnova, Tanja Lange (ACM CCS 2013), [*Elligator: Elliptic-curve points indistinguishable from uniform random strings*](https://doi.org/10.1145/2508859.2516734); Mike Hamburg (IACR ePrint 2015/625), [*Ed448-Goldilocks, a new elliptic curve*](https://eprint.iacr.org/2015/625); IETF [*RFC 7748*](https://www.rfc-editor.org/rfc/rfc7748), [*RFC 8032*](https://www.rfc-editor.org/rfc/rfc8032), [*RFC 9496 (Ristretto255)*](https://www.rfc-editor.org/rfc/rfc9496); Paulo S. L. M. Barreto & Michael Naehrig (SAC 2005), [*Pairing-Friendly Elliptic Curves of Prime Order*](https://doi.org/10.1007/11693383_22); Frederik Vercauteren (IEEE TIT, 2010), [*Optimal Pairings*](https://doi.org/10.1109/TIT.2009.2034912); Joseph K. Liu, Victor K. Wei, Duncan S. Wong (ACISP 2004), [*Linkable Spontaneous Anonymous Group Signature*](https://doi.org/10.1007/978-3-540-27800-9_28) — implementado en `src/crypto/ed25519/mod.xu`, `src/crypto/ed448/mod.xu`, `src/crypto/ecdh/mod.xu`, `src/crypto/ristretto255/mod.xu`, `src/crypto/sm9/pairing.xu` y `src/crypto/ring/mod.xu`.
- **Cifradores Simétricos, Hashing, KDFs Duras en Memoria y Seguridad de Transporte**: NIST [*FIPS 197 (AES)*](https://doi.org/10.6028/NIST.FIPS.197), NIST [*FIPS 202 (SHA-3 / Keccak)*](https://doi.org/10.6028/NIST.FIPS.202), IETF [*RFC 8439 (ChaCha20-Poly1305)*](https://www.rfc-editor.org/rfc/rfc8439), [*RFC 8452 (AES-GCM-SIV)*](https://www.rfc-editor.org/rfc/rfc8452), [*RFC 7693 (BLAKE2)*](https://www.rfc-editor.org/rfc/rfc7693), [*BLAKE3*](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf), Alex Biryukov, Daniel Dinu, Dmitry Khovratovich (IEEE EuroS&P 2016 / [*RFC 9106*](https://www.rfc-editor.org/rfc/rfc9106)), [*Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications*](https://doi.org/10.1109/EuroSP.2016.31), IETF [*RFC 7914 (scrypt)*](https://www.rfc-editor.org/rfc/rfc7914), [*RFC 8446 (TLS 1.3)*](https://www.rfc-editor.org/rfc/rfc8446), [*RFC 9180 (HPKE)*](https://www.rfc-editor.org/rfc/rfc9180), [*RFC 9113 (HTTP/2)*](https://www.rfc-editor.org/rfc/rfc9113) y [*RFC 6455 (WebSocket)*](https://www.rfc-editor.org/rfc/rfc6455) — implementado en `src/crypto/aes/mod.xu`, `src/crypto/cipher/`, `src/crypto/chacha20poly1305/mod.xu`, `src/crypto/sha3/mod.xu`, `src/crypto/blake2b/mod.xu`, `src/crypto/blake3/mod.xu`, `src/crypto/argon2/mod.xu`, `src/crypto/scrypt/mod.xu`, `src/crypto/tls/mod.xu`, `src/crypto/hpke/mod.xu`, `src/net/http2/` y `src/net/websocket/`.

### Compresión, Cálculo Numérico, Ordenación, Texto e Imagen

- **Compresión Sin Pérdida (ANS / Zstandard, Brotli, DEFLATE y BWT)**: Jarek Duda (2013), [*Asymmetric Numeral Systems*](https://arxiv.org/abs/1311.2540); IETF [*RFC 8878 (Zstandard)*](https://www.rfc-editor.org/rfc/rfc8878), [*RFC 7932 (Brotli)*](https://www.rfc-editor.org/rfc/rfc7932), [*RFC 1951 (DEFLATE)*](https://www.rfc-editor.org/rfc/rfc1951); Lawrence L. Larmore & Daniel S. Hirschberg (JACM, 1990), [*A Fast Algorithm for Optimal Length-Limited Huffman Codes*](https://doi.org/10.1145/79147.79150); Udi Manber & Gene Myers (SIAM J. Comput., 1993), [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058) — implementado en `src/compress/zstd/`, `src/compress/brotli/`, `src/compress/flate/mod.xu` y `src/compress/bzip2/`.
- **Conversión de Punto Flotante, PRNGs y Matemática de Precisión Arbitraria**: Ulf Adams (ACM PLDI 2018), [*Ryū: Fast Float-to-String Conversion*](https://doi.org/10.1145/3192366.3192369); Daniel Lemire (SPE, 2021), [*Number Parsing at a Gigabyte per Second*](https://doi.org/10.1002/spe.2984); William D. Clinger (ACM PLDI 1990), [*How to Read Floating Point Numbers Accurately*](https://doi.org/10.1145/93548.93557); David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772); Guy L. Steele Jr., Doug Lea, Christine H. Flood (ACM OOPSLA 2014), [*Fast Splittable Pseudorandom Number Generators*](https://doi.org/10.1145/2714064.2660195); Peter L. Montgomery (Math. Comp., 1985), [*Modular Multiplication Without Trial Division*](https://doi.org/10.1090/S0025-5718-1985-0777282-X); Cornelius Lanczos (SIAM J. Numer. Anal., 1964), [*A Precision Approximation of the Gamma Function*](https://doi.org/10.1137/0701008) — implementado en `src/strconv/format_float.xu`, `src/strconv/parse_float.xu`, `src/strconv/fast_float.xu`, `src/math/rand/mod.xu`, `src/math/big/` y `src/math/mod.xu`.
- **Ordenación, Arreglos de Sufijos, Búsqueda de Cadenas y Expresiones Regulares**: Orson R. L. Peters (2021), [*Pattern-Defeating Quicksort*](https://arxiv.org/abs/2106.05123); Stefan Edelkamp & Armin Weiß (ESA 2016 / ACM JEA 2019), [*BlockQuicksort: Avoiding Branch Mispredictions in Quicksort*](https://doi.org/10.1145/3274660); David R. Musser (SPE, 1997), [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23); Ge Nong, Sen Zhang, Wai Hong Chan (IEEE TC, 2011), [*Two Efficient Algorithms for Linear Time Suffix Array Construction*](https://doi.org/10.1109/TC.2010.188); Maxime Crochemore & Dominique Perrin (JACM, 1991), [*Two-Way String-Matching*](https://doi.org/10.1145/116825.116845); Ken Thompson (CACM, 1968), [*Regular Expression Search Algorithm*](https://doi.org/10.1145/363347.363387); Russ Cox (2009), [*Regular Expression Matching: the Virtual Machine Approach*](https://swtch.com/~rsc/regexp/regexp2.html) — implementado en `src/sort/pdq.xu`, `src/sort/mod.xu`, `src/index/suffixarray/mod.xu`, `src/strings/view.xu`, `src/regexp/` y tabulaciones elásticas en `src/text/tabwriter/mod.xu`.
- **Códecs de Imagen, Composición y Cuantización de Color**: Yukihiro Arai, Takeshi Agui, Masayuki Nakajima (IEICE Trans., 1988), *A Fast DCT-SQ Scheme for Images*; Thomas K. Porter & Tom Duff (SIGGRAPH 1984), [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606); Paul S. Heckbert (SIGGRAPH 1982), [*Color Image Quantization for Frame Buffer Display*](https://doi.org/10.1145/965145.801294) — implementado en `src/image/jpeg/idct.xu`, `src/image/draw/mod.xu` y `src/image/gif/mod.xu`.

### Kernels de Tensores, Tiles e IA

- **LUT-GEMM de Bajos Bits, Softmax en Línea y PagedAttention**: Jianyu Wei, Shijie Cao, Ting Cao, Lingxiao Ma, Lei Wang, Yanyong Zhang, Mao Yang (ACM EuroSys 2025), [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://doi.org/10.1145/3689031.3696099) ([arXiv:2407.00088](https://arxiv.org/abs/2407.00088)); Maxim Milakov & Natalia Gimelshein (2018), [*Online Normalizer Calculation for Softmax*](https://arxiv.org/abs/1805.02867); Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, et al. (ACM SOSP 2023), [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://doi.org/10.1145/3600006.3613165) — implementado en `src/tile/lut.xu`, `src/tile/pipe.xu` y `src/xu/lower/lower_tensor_attn.xu`.
- **Arquitecturas Neuronales Modernas y Primitivas de Optimización**: Ashish Vaswani et al. (NeurIPS 2017), [*Attention Is All You Need*](https://arxiv.org/abs/1706.03762); Jianlin Su et al. (2021), [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864); Bowen Peng et al. (ICLR 2024), [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071); Biao Zhang & Rico Sennrich (NeurIPS 2019), [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467); Noam Shazeer (2020), [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202); Albert Gu & Tri Dao (2023), [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752); Angelos Katharopoulos et al. (ICML 2020), [*Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention*](https://arxiv.org/abs/2006.16236); Edward J. Hu et al. (ICLR 2022), [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685); Ilya Loshchilov & Frank Hutter (ICLR 2019), [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101); John Schulman et al. (2017), [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347); Rafael Rafailov et al. (NeurIPS 2023), [*Direct Preference Optimization*](https://arxiv.org/abs/2305.18290); Zhihong Shao et al. (2024), [*DeepSeekMath (GRPO)*](https://arxiv.org/abs/2402.03300) — implementado en `src/tensor/ops.xu`.

## 🤝 Comunidad y Licencia

- ⭐ **Dale estrella a [xulang-org/xu](https://github.com/xulang-org/xu)** para seguir los lanzamientos e hitos del compilador.
- 💬 **Reporta incidencias o propón ideas** en [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribuye**: Haz fork del repositorio, crea una rama desde `dev` y abre un Pull Request siguiendo [CONTRIBUTING.md](CONTRIBUTING.md).

Licenciado bajo la [Licencia MIT](LICENSE).
