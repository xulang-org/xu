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
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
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

El compilador autohospedado de Xu, el verificador de propiedad y préstamos, el optimizador MIR, el asignador de registros, el runtime M:N, la suite criptográfica, las bibliotecas de compresión/cálculo numérico y los kernels tensoriales se basan en décadas de investigación fundamental y estándares abiertos. Consulte [REFERENCES.md](REFERENCES.md) para ver la bibliografía completa (revisada y actualizada antes de cada lanzamiento).

## 🤝 Comunidad y Licencia

- ⭐ **Dale estrella a [xulang-org/xu](https://github.com/xulang-org/xu)** para seguir los lanzamientos e hitos del compilador.
- 💬 **Reporta incidencias o propón ideas** en [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Contribuye**: Haz fork del repositorio, crea una rama desde `dev` y abre un Pull Request siguiendo [CONTRIBUTING.md](CONTRIBUTING.md).

Distribuido bajo la [Xu Commercial License 1.0](LICENSE) (gratuito para uso personal, no comercial y de evaluación; el uso comercial, en producción y el entrenamiento de IA/ML requieren una licencia comercial por escrito — véase [xulang.org](https://xulang.org)).
