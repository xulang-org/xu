<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Язык программирования Xu</h1>

<p align="center">
  <b>Системная производительность без GC, выводимое владение и нативная конкурентность — от bare-metal ядер до ИИ и нативных приложений</b><br>
  <sub>Самохостируемый AOT-язык системного программирования с собственными мультиархитектурными бэкендами — без зависимости от LLVM, без сборщика мусора и без ручной возни с аннотациями времён жизни.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <b>Русский</b> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Онлайн Playground (Без установки)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>Дашборд бенчмарков на 6 платформах</b></a> &nbsp;•&nbsp;
  <a href="#-быстрый-старт">🚀 <b>Быстрый старт за 30с</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Заметки о релизах</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Скачать установщики</b></a>
</p>

---

> **Официальные загрузки SDK**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — См. [Заметки о релизах](RELEASES.md) для списка изменений, покрытия платформ и рекомендаций по миграции.

## ⚡ Xu с первого взгляда

### 1. Структурированная конкурентность, zero-copy представления и символьные ошибки

Безопасность заимствований на этапе компиляции и многоядерный M:N-параллелизм — без GC, без однообразного `if err != nil` и без явных параметров времени жизни:

```xu
@main
#errors

// Символьный поток: `<<` возвращает, `>>` бросает ошибку; без `if err != nil` и паник `unwrap()`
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
    // Структурированная конкурентность + непересекающиеся zero-copy изменяемые представления (без GC)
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

### 2. Линейные ресурсные обязательства и раздельное заимствование полей

Контролируйте на этапе компиляции, что блокировки, аренды и FFI-дескрипторы освобождаются на каждом пути выполнения (`@obligation` / диагностика `XU024`), одновременно заимствуя непересекающиеся подполя структуры:

```xu
@main

// Линейное обязательство на этапе компиляции: пропуск `.release()` вызывает ошибку (XU024)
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
    // Чувствительное к путям раздельное изменяемое заимствование полей (без аннотаций `'a`)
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

> **Контракт памяти и оборудования**: Обычный код использует выводимое владение (`&x` разделяемое, `$&x` эксклюзивное) с детерминированным освобождением по области видимости и без GC. Только нижний слой (ядра ОС, драйверы MMIO, C FFI) использует `*raw T` внутри явных блоков `unsafe { ... }`, `volatile_read` / `volatile_write`, `@repr("C", align: N)`, `@repr("C", packed)` и `$freestanding`. Подробнее в [Руководстве по модели памяти](https://xulang.org/docs/lang/memory/).

---

## 🎯 Почему Xu? Шесть ключевых возможностей

1. **Владение без GC и ада аннотаций времён жизни**
   Вывод владения и заимствований на этапе компиляции, 512-ричное чувствительное к путям раздельное заимствование полей, перечисления со ссылочной нагрузкой `Opt#&T`, невладеющие представления `split_mut` (`[$]T`), переиспользование срезов по мотивам Perceus (`opt_drop_reuse`) и линейные контракты `@obligation` / `@acquire` / `@release` на этапе компиляции.
2. **Нативная M:N многоядерная конкурентность и структурированные области**
   Встроенный M:N-планировщик для Linux, macOS и Windows (x64 и ARM64), ограниченные по графу вызовов микрокорутины 16 КиБ, zero-copy рандеву-каналы стек-в-стек, лексическое заимствование `xu.scope` и атомарные разделяемые дескрипторы `sync.Shared#T`.
3. **Наглядный поток управления и ошибок без шаблонного кода**
   `<<` возвращает, `>>` бросает ошибку, `>>>` пробрасывает, `>>> (err) { ... }` обрабатывает в месте вызова, `<-` прерывает (`break`), `->` продолжает (`continue`), `<<<` завершает, а `${name}` интерполирует идентификаторы, оставляя одиночный `$` литералом.
4. **Самохостируемый мультитаргетный AOT-компилятор (без LLVM)**
   Неподвижно-точечный самохостируемый компилятор, напрямую генерирующий машинный код для Mach-O (со встроенной ad-hoc подписью), ELF (PIE/RELRO/CET), PE32+ (`.pdata`/`.xdata`), XuOS `.xex`, `wasm32-wasi`, UEFI и bare-metal MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`). Типичные автономные нативные бинарники занимают ~32–50 КиБ, поддерживаются быстрые сборки `--fast`, параллельный кодоген `-j N`, PGO и `--tensor-fusion`.
5. **Один язык на весь стек**
   От `$freestanding` + 25 модулей `#core/*` для ОС и железа (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3, PSCI, SBI) и C FFI (`xu cbind`) до `#simd` / `#tile` / `#tensor` + мультибэкендного GPU (`Metal`, `CUDA`, `Vulkan`), постквантовой и национальной криптографии на чистом Xu (`ML-KEM`, `ML-DSA`, `BLAKE3`, `HPKE`, `SM2/3/4/9`), нативного десктопного (`--desktop`) и мобильного (`--phone`) UI, а также протокола агентного управления XACP.
6. **Замкнутый инструментарий в одном бинарнике**
   `build`, `run`, `check` (`--diag-format=json`), `test`, `debug` (DWARF + LLDB/GDB), `introspect`, `cbind`, `init` / `get` / `install` (MVS + `xu.lock` + `--frozen`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup` и `update` в единой цепочке инструментов.

---

## ⚖️ Сравнение системных языков

| Измерение | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Модель памяти и безопасность** | Ручной `malloc`/`free`<br>*(Риск UB и UAF)* | Ручное + явный `Allocator`<br>*(Режимы защиты в рантайме, без borrow checker)* | Владение при компиляции<br>*(Явные аннотации `'a`)* | Трассирующий GC<br>*(Паузы STW и накладные расходы кучи)* | **Владение при компиляции + вывод заимствований**<br>*(Без GC, линейные проверки `@obligation`, без синтаксиса `'a`)* |
| **Рантайм и размер бинарника** | Без рантайма (~16–50 КиБ) | Без скрытого рантайма (~50–500 КиБ) | Минимальный рантайм (~400+ КиБ) | Тяжёлый GC + планировщик (~2+ МиБ) | **Без GC, компактный нативный бинарник (~32–50 КиБ типично)** |
| **Конкурентность** | Потоки ОС / библиотеки | Потоки ОС / явный I/O | Потоки ОС / `async`-рантаймы *(окраска функций)* | Нативные горутины + каналы | **Нативные M:N корутины `xu` + `chan` + `xu.scope`** |
| **Ошибки и поток управления** | Коды ошибок / исключения | Error unions (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **Символьный `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Компилятор и кросс-сборка** | GCC / Clang + внешние sysroot | Встроенная кросс-компиляция (LLVM + самохостинг) | LLVM + тулчейны целей (`rustup`) | Встроенная кросс-компиляция (без CGo) | **Самохостируемый AOT, без LLVM, все цели встроены** |
| **Дженерики и Comptime** | Шаблоны / макросы | Первоклассный `comptime` | Трейты + процедурные макросы | Дженерики (без специализации) | **Мономорфизованные `#T` + `if const` / `for const` / `@fields(T)`** |
| **Bare-Metal и ядра** | Нативно (unsafe везде) | Нативно (`freestanding` + `@asm`) | `no_std` (тяжёлые lifetimes/unsafe) | Не создан для ядер | **Нативный `$freestanding` + 25 `#core/*` + изолированный `unsafe`** |
| **Инструменты и пакеты** | Разрозненно (CMake/Make/Conan) | `zig build` + пакеты zon | Единый (`cargo`) | Единый (`go`) | **Однобинарный тулчейн + MVS `xu.xun` / `xu.lock`** |
| **Батарейки в комплекте** | Минимальный libc/STL | Фокусированная stdlib | Минимальная std + crates.io | Богатая сетевая stdlib | **Богатая stdlib + PQC/SM крипто + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 Проверка практикой: построено на Xu

Реальные системы и репозитории экосистемы, разрабатываемые на Xu сегодня:

| Проект | Что доказывает |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Гибридное микроядро x86_64 в режиме freestanding на чистом Xu с 60 проверенными на железе подсистемами XNU/Darwin + POSIX (SMP, VFS, TCP/IP, Mach IPC, загрузчик `.xex`). |
| [**Официальные пакеты (`packages`)**](https://github.com/xulang-org/packages) | **55 официальных пакетов (`v1.63.1`)**: MySQL, PostgreSQL, `dlopen` SQLite на чистом Xu, Redis, Kafka, S3, OpenAI/Anthropic/Gemini, MCP, A2A, Agent, RAG, Guardrails, Eval, `voice_tts` и мультибэкендный GPU (`gpu`, `metal`, `llm_metal`, `cuda_native`, `vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU-first мультимедийный движок для обработки аудио/видео и вещания на чистом Xu. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 2D/3D игровой движок на чистом Xu (`#gpu` + `#window`, PBR + тени CSM, 3D-физика и коллизии, GLB/OBJ/STL, нативный редактор). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Федеративная постквантовая E2EE-сеть для людей и ИИ-агентов (кольцевые подписи `ristretto255`, гибридный `X25519 + ML-KEM-768` PQ-TreeKEM, TLS 1.3 + ACME v2 на чистом Xu). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 кросс-языковая нагрузка** (0 сбоев Xu), измеренная на 6 CI-платформах ОС × Архитектура против C (Clang), Rust (`rustc`) и Go — например, геом. среднее на `macos-arm64`: `1.00x` C, `0.92x` Rust и `0.59x` Go. |
| [**Примеры**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**Сайт**](https://github.com/xulang-org/xulang-org) | Запускаемые примеры (включая локальный инференс GGUF LLM), интеграция с редактором `xu-lsp` и браузерная WebAssembly-песочница на [xulang.org](https://xulang.org). |

---

## 🚀 Быстрый старт

### 1. Мгновенный Playground в браузере (Без установки)

Попробуйте Xu прямо в **[онлайн-песочнице xulang.org](https://xulang.org/playground/)**. WebAssembly-песочница выполняет подмножество Xu (типы, поток управления, структуры, диагностика заимствований, кооперативные каналы и демо Canvas UI); многоядерные потоки, нативная сеть, C FFI, GPU и десктопные приложения используют нативный SDK.

### 2. Установка нативного SDK

- **macOS / Linux**:
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows (PowerShell или GUI-мастер)**:
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  Либо скачайте `xu-setup-windows-x64.exe` (самоотрисовывающийся GUI-мастер) или `xu-setup-windows-arm64.exe` (`--yes`) со страницы [GitHub Releases](https://github.com/xulang-org/xu/releases).

### 3. Сборка, запуск, тесты и кросс-компиляция за 30 секунд

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # Мгновенная компиляция и запуск
xu test .                                          # Запуск наборов тестов fn test_*
xu build . -o hello_xu                             # Оптимизированный нативный AOT-бинарник
xu build . --target linux-arm64 -o hello_arm64     # Кросс-компиляция без настройки окружения
xu build . --target wasm32-wasi -o hello.wasm      # Цель WebAssembly WASI
```

### 4. Десктопные, мобильные и bare-metal цели

```bash
# Нативный десктопный пакет (macOS .app, Windows .exe, Linux ELF; совместим с --xacp)
xu build app/ --desktop -o MyApp

# Мобильные проекты (устройство/симулятор iOS и Android ARM64; --phone-profile ui|game)
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# Каркас freestanding bare-metal ядра ОС (ELF-образ ~2 КиБ, готов к запуску в QEMU)
xu init --baremetal my_os && cd my_os && make qemu
```

См. [Справочник CLI](https://xulang.org/docs/cli/), [Руководство по Desktop UI](https://xulang.org/docs/ui/), [Руководство по Mobile](src/ui/host/phone/README.md) и [Руководство по ОС и Bare-Metal](https://xulang.org/docs/os/).

---

## 🗺️ Дорожная карта

Базовая линия: опубликованные релизы SDK. Точные границы по каждой платформе см. в [Статусе и ограничениях](https://xulang.org/docs/status/).

- [x] **Самохостируемый нативный AOT-компилятор (без LLVM)**: Неподвижно-точечный самохостинг с генерацией кода для ARM64, x86-64, LoongArch64, RISC-V 64, XuOS `.xex`, WASI, UEFI и MCU ELF32 (`thumbv7em`, `riscv32imac`, `xtensa-esp32`)
- [x] **Точное владение, заимствования и линейные обязательства**: 512-ричное чувствительное к путям заимствование полей, ссылочные перечисления `Opt#&T`, `split_mut` (`[$]T`), `opt_drop_reuse`, контракты `@obligation` / `@acquire` / `@release` и проверка аллокатора `XU_DEBUG_FREE`
- [x] **Многоядерная M:N конкурентность и структурированные области**: M:N-планировщик по умолчанию для Linux/macOS/Windows, микрокорутины с ограниченным стеком 16 КиБ, zero-copy рандеву-каналы, `xu.scope` и `sync.Shared#T`
- [x] **Конвейер компилятора и оптимизатора**: Быстрый режим `--fast`, параллельный кодоген `-j N`, PGO, жадный regalloc, векторизация NEON/AVX2, `--tensor-fusion`, таблицы переходов и офлайн-проверки эквивалентности MIR в Z3
- [x] **Freestanding ОС и аппаратный субстрат**: `$freestanding`, 25 модулей `#core/*` (MMU, NVMe, AHCI, xHCI, VirtIO, GICv3/PSCI/SBI), `@interrupt`, `@repr("C")`, встроенный `asm!` и `xu init --baremetal`
- [x] **Современная и постквантовая криптография**: Чистый Xu `ML-KEM`, `ML-DSA`, `HPKE`, `BLAKE3`, `ristretto255`, `ring`, `X25519`, `Ed25519`, TLS 1.3 и `SM2/SM3/SM4/SM9/ZUC/GMTLS`
- [x] **Нативный UI, GPU, ИИ и XACP**: Десктоп (`--desktop`), мобильные (`--phone`), `#gpu`/`#window`, `#simd`/`#tile`/`#tensor`, 55 официальных пакетов (`v1.63.1`) и агентное управление XACP
- [x] **Инструментарий разработчика и бенчмарки**: `xu debug` (DWARF + LLDB/GDB), `xu introspect` + `xu-lsp 0.4.0`, `--diag-format=json`, `xu cbind`, воспроизводимые MVS-пакеты и кросс-языковые бенчмарки (161 нагрузка на 6 платформах против C (Clang), Rust (`rustc`) и Go)
- [ ] **Полная валидация выполнения на целевых машинах**: Расширение матриц тестирования на реальном железе для всех 6 хостовых целей ОС × Архитектура, а также кросс-собранных плат LoongArch64, RISC-V и MCU
- [ ] **Публичный реестр пакетов и сервисы Witness**: Развёртывание публичных сервисов `XUPROXY` / `XUSUMDB` и независимых свидетелей прозрачности (клиентская проверка уже реализована)

---

## 📚 Документация и политики

- **Документация и руководства**: [Начало работы](https://xulang.org/docs/start/) · [Синтаксис](https://xulang.org/docs/lang/syntax/) · [Модель памяти](https://xulang.org/docs/lang/memory/) · [Конкурентность](https://xulang.org/docs/lang/concurrency/) · [CLI и XACP](https://xulang.org/docs/cli/) · [Справочник API](https://xulang.org/api/) · [Нативный FFI](https://xulang.org/docs/native/)
- **Управление проектом**: [Заметки о релизах](RELEASES.md) · [Политика безопасности (`XU-CT-CONTRACT v1`)](SECURITY.md) · [Политика стабильности и SemVer](STABILITY.md) · [Участие в разработке](CONTRIBUTING.md)
- **Бенчмарки**: [Живой дашборд на 6 платформах](https://xulang.org/benchmarks) · [Исходный код набора тестов](https://github.com/xulang-org/bench)

## 📖 Ссылки и благодарности

Самонастраиваемый компилятор Xu, анализатор владения и заимствований, оптимизатор MIR, распределитель регистров, среда выполнения M:N, криптографический стек, библиотеки сжатия и численных методов, а также тензорные и тайловые ядра опираются на десятилетия фундаментальных исследований в области языков программирования, компиляторов, системного ПО, криптографии, алгоритмов и машинного обучения. Мы выражаем искреннюю благодарность авторам перечисленных ниже статей, спецификаций и технических отчётов, а также научным и стандартизирующим сообществам (ACM PLDI / POPL / OOPSLA / SOSP / EuroSys / TOPLAS, IEEE CGO / MICRO / EuroS&P / TC, IACR, IETF, NIST, NeurIPS, ICLR и др.). Помимо приведённой ниже научной литературы, на архитектуру и инженерную практику Xu также оказали значимое влияние [Rust RFCs](https://rust-lang.github.io/rfcs/) (владение/NLL), дизайн [Go Runtime & MVS](https://research.swtch.com/vgo) и [Abseil SwissTables](https://abseil.io/about/design/swisstables).

### Фронтенд компилятора, владение и анализ заимствований

- **Нелексические времена жизни и двухфазные заимствования (NLL & Two-Phase Borrows)**: Niko Matsakis et al. (Rust RFC 2094 / RFC 2025), [*Non-Lexical Lifetimes*](https://rust-lang.github.io/rfcs/2094-nll.html) & [*Nested Method Calls*](https://rust-lang.github.io/rfcs/2025-nested-method-calls.html) — реализовано в `src/xu/borrow/borrow.xu`, `src/xu/borrow/borrow_stmt.xu` и `src/xu/checker/fn_check.xu`.
- **Неподвижные точки абстрактной интерпретации и Place Capability Graphs (PCG)**: Patrick Cousot & Radhia Cousot (ACM POPL 1977), [*Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*](https://doi.org/10.1145/512950.512973); Zachary Grannan, Aurel Bílá, Jonáš Fiala, Jasper Geer, João Pereira de Medeiros, Peter Müller, Alexander J. Summers (ACM OOPSLA 2025), [*Place Capability Graphs: A General-Purpose Model of Rust's Ownership and Borrowing Guarantees*](https://doi.org/10.1145/3763122) ([arXiv:2503.21691](https://arxiv.org/abs/2503.21691)) — проекция непересекающихся путей полей и неподвижные точки Клини в циклах в `src/xu/borrow/path.xu` и `src/xu/borrow/loop.xu`, а также линейные типы `@obligation` и константные обобщения времени компиляции в `src/xu/checker/scope_move.xu`, `src/xu/checker/const_generic.xu` и `src/xu/opt/opt_layout.xu`.

### Оптимизация MIR, векторизация и распределение регистров

- **Построение дерева доминаторов**: Keith D. Cooper, Timothy J. Harvey, Ken Kennedy (Rice University / SPE 2001), [*A Simple, Fast Dominance Algorithm*](https://hdl.handle.net/1911/96345) — реализовано в `src/xu/opt/analysis.xu`.
- **Снижение стоимости целочисленного деления и коррелированный Jump Threading**: Torbjörn Granlund & Peter L. Montgomery (ACM PLDI 1994), [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/178243.178249); Rastislav Bodík, Rajiv Gupta, Mary Lou Soffa (ACM PLDI 1997), [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929) — реализовано в `src/xu/opt/opt_divc.xu` и `src/xu/opt/opt_jump_thread.xu`.
- **Параллелизм уровня суперслов (SLP) и Look-Ahead SLP**: Samuel Larsen & Saman Amarasinghe (ACM PLDI 2000), [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320); Vasileios Porpodas, Rodrigo C. O. Rocha, Luís F. W. Góes (IEEE/ACM CGO 2018), [*Look-Ahead SLP: Auto-vectorization in the Presence of Commutative Operations*](https://doi.org/10.1145/3168807) — реализовано в `src/xu/opt/opt_slp.xu`, `src/xu/opt/opt_slp_la.xu`, а также предикатная SIMD-векторизация циклов в `src/xu/opt/opt_loop_vec.xu`.
- **Повторное использование памяти на месте при освобождении (Perceus)**: Alex Reinking, Ningning Xie, Leonardo de Moura, Daan Leijen (ACM PLDI 2021), [*Perceus: Garbage Free Reference Counting with Reuse*](https://doi.org/10.1145/3453483.3454032) — преобразование освобождения владения в повторное использование в `src/xu/opt/opt_drop_reuse.xu`.
- **Статическое предсказание переходов и размещение базовых блоков Ext-TSP**: Youfeng Wu & James R. Larus (IEEE/ACM MICRO 1994), [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725); Andy Newell & Sergey Pupyrev (IEEE Transactions on Computers, 2020), [*Improved Basic Block Reordering*](https://doi.org/10.1109/TC.2020.2982888) — реализовано в `src/xu/opt/opt_cfg.xu`.
- **Линейное сканирование и однопроходное быстрое распределение регистров**: Massimiliano Poletto & Vivek Sarkar (ACM TOPLAS, 1999), [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250); Christian Wimmer & Michael Franz (IEEE/ACM CGO 2010), [*Linear Scan Register Allocation on SSA Form*](https://doi.org/10.1145/1772954.1772979); Tobias Schwarz, Tobias Kamm, Alexis Engelke (2025), [*TPDE: A Fast Adaptable Compiler Back-End Framework*](https://arxiv.org/abs/2505.22610) — реализовано в `src/xu/codegen/regalloc.xu`, `src/xu/codegen/regalloc_fast.xu`, а также раскраска локальных переменных WASM в `src/xu/codegen/wasm_opt.xu`.
- **Журналы прозрачности и проверяемые базы контрольных сумм**: IETF [*RFC 6962 (Certificate Transparency)*](https://www.rfc-editor.org/rfc/rfc6962) — клиентская верификация журналов прозрачности Меркла в `src/internal/sumdb/mod.xu` и `src/xu/driver/dep_sumdb.xu`.

### Среда выполнения, конкурентность, память и хеширование

- **M:N-конкурентность, неблокирующие MPMC-каналы и таблицы с открытой адресацией**: C. A. R. Hoare (CACM, 1978), [*Communicating Sequential Processes*](https://doi.org/10.1145/359576.359585); Dmitry Vyukov (2010), [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue); Matt Kulukundis (CppCon 2017 / Abseil), [*SwissTable*](https://abseil.io/about/design/swisstables) — реализовано в `src/runtime/core/sched.xu`, `src/runtime/core/chan.xu` и `src/runtime/core/map.xu`.
- **Аллокаторы Segregated-Fit и Buddy**: Kenneth C. Knowlton (CACM, 1965), [*A Fast Storage Allocator*](https://doi.org/10.1145/365628.365655) — реализовано в `src/runtime/core/core.xu` и `src/core/alloc/mod.xu`.
- **Slicing-by-8 CRC и быстрое некриптографическое хеширование**: Michael E. Kounavis & Frank L. Berry (IEEE ISCC 2005 / IEEE TC 2008), [*A Systematic Approach to Building High Performance Software-Based CRC Generators*](https://doi.org/10.1109/TC.2008.158) — реализовано в `src/hash/crc32/mod.xu`, `src/hash/crc64/mod.xu`, а также XXHash/XXH3 в `src/hash/xxhash/mod.xu`.

### Современная и постквантовая криптография и сетевые протоколы

- **Постквантовая решёточная криптография и гибридный KEM**: NIST [*FIPS 203 (ML-KEM)*](https://doi.org/10.6028/NIST.FIPS.203), NIST [*FIPS 204 (ML-DSA)*](https://doi.org/10.6028/NIST.FIPS.204) и Manuel Barbosa, Deirdre Connolly, João Diogo Duarte, Aaron Kaiser, Peter Schwabe, Karolin Varner, Bas Westerbaan (IACR ePrint 2024/039), [*X-Wing: The Hybrid KEM You've Been Looking For*](https://eprint.iacr.org/2024/039) — реализовано в `src/crypto/mlkem/mod.xu`, `src/crypto/mldsa/mod.xu` и `src/crypto/kem/mod.xu`.
- **Эллиптические кривые, Ristretto255, спаривания и кольцевые подписи**: Daniel J. Bernstein (PKC 2006), [*Curve25519: New Diffie-Hellman Speed Records*](https://doi.org/10.1007/11745853_14); Daniel J. Bernstein et al. (CHES 2011), [*High-speed high-security signatures*](https://doi.org/10.1007/978-3-642-23951-9_9); Daniel J. Bernstein, Mike Hamburg, Anna Krasnova, Tanja Lange (ACM CCS 2013), [*Elligator: Elliptic-curve points indistinguishable from uniform random strings*](https://doi.org/10.1145/2508859.2516734); Mike Hamburg (IACR ePrint 2015/625), [*Ed448-Goldilocks, a new elliptic curve*](https://eprint.iacr.org/2015/625); IETF [*RFC 7748*](https://www.rfc-editor.org/rfc/rfc7748), [*RFC 8032*](https://www.rfc-editor.org/rfc/rfc8032), [*RFC 9496 (Ristretto255)*](https://www.rfc-editor.org/rfc/rfc9496); Paulo S. L. M. Barreto & Michael Naehrig (SAC 2005), [*Pairing-Friendly Elliptic Curves of Prime Order*](https://doi.org/10.1007/11693383_22); Frederik Vercauteren (IEEE TIT, 2010), [*Optimal Pairings*](https://doi.org/10.1109/TIT.2009.2034912); Joseph K. Liu, Victor K. Wei, Duncan S. Wong (ACISP 2004), [*Linkable Spontaneous Anonymous Group Signature*](https://doi.org/10.1007/978-3-540-27800-9_28) — реализовано в `src/crypto/ed25519/mod.xu`, `src/crypto/ed448/mod.xu`, `src/crypto/ecdh/mod.xu`, `src/crypto/ristretto255/mod.xu`, `src/crypto/sm9/pairing.xu` и `src/crypto/ring/mod.xu`.
- **Симметричные шифры, хеши, KDF с высокой трудоёмкостью по памяти и безопасность транспорта**: NIST [*FIPS 197 (AES)*](https://doi.org/10.6028/NIST.FIPS.197), NIST [*FIPS 202 (SHA-3 / Keccak)*](https://doi.org/10.6028/NIST.FIPS.202), IETF [*RFC 8439 (ChaCha20-Poly1305)*](https://www.rfc-editor.org/rfc/rfc8439), [*RFC 8452 (AES-GCM-SIV)*](https://www.rfc-editor.org/rfc/rfc8452), [*RFC 7693 (BLAKE2)*](https://www.rfc-editor.org/rfc/rfc7693), [*BLAKE3*](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf), Alex Biryukov, Daniel Dinu, Dmitry Khovratovich (IEEE EuroS&P 2016 / [*RFC 9106*](https://www.rfc-editor.org/rfc/rfc9106)), [*Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications*](https://doi.org/10.1109/EuroSP.2016.31), IETF [*RFC 7914 (scrypt)*](https://www.rfc-editor.org/rfc/rfc7914), [*RFC 8446 (TLS 1.3)*](https://www.rfc-editor.org/rfc/rfc8446), [*RFC 9180 (HPKE)*](https://www.rfc-editor.org/rfc/rfc9180), [*RFC 9113 (HTTP/2)*](https://www.rfc-editor.org/rfc/rfc9113) и [*RFC 6455 (WebSocket)*](https://www.rfc-editor.org/rfc/rfc6455) — реализовано в `src/crypto/aes/mod.xu`, `src/crypto/cipher/`, `src/crypto/chacha20poly1305/mod.xu`, `src/crypto/sha3/mod.xu`, `src/crypto/blake2b/mod.xu`, `src/crypto/blake3/mod.xu`, `src/crypto/argon2/mod.xu`, `src/crypto/scrypt/mod.xu`, `src/crypto/tls/mod.xu`, `src/crypto/hpke/mod.xu`, `src/net/http2/` и `src/net/websocket/`.

### Сжатие, численные методы, сортировка, текст и изображения

- **Сжатие без потерь (ANS / Zstandard, Brotli, DEFLATE и BWT)**: Jarek Duda (2013), [*Asymmetric Numeral Systems*](https://arxiv.org/abs/1311.2540); IETF [*RFC 8878 (Zstandard)*](https://www.rfc-editor.org/rfc/rfc8878), [*RFC 7932 (Brotli)*](https://www.rfc-editor.org/rfc/rfc7932), [*RFC 1951 (DEFLATE)*](https://www.rfc-editor.org/rfc/rfc1951); Lawrence L. Larmore & Daniel S. Hirschberg (JACM, 1990), [*A Fast Algorithm for Optimal Length-Limited Huffman Codes*](https://doi.org/10.1145/79147.79150); Udi Manber & Gene Myers (SIAM J. Comput., 1993), [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058) — реализовано в `src/compress/zstd/`, `src/compress/brotli/`, `src/compress/flate/mod.xu` и `src/compress/bzip2/`.
- **Преобразование чисел с плавающей точкой, ГПСЧ и длинная арифметика**: Ulf Adams (ACM PLDI 2018), [*Ryū: Fast Float-to-String Conversion*](https://doi.org/10.1145/3192366.3192369); Daniel Lemire (SPE, 2021), [*Number Parsing at a Gigabyte per Second*](https://doi.org/10.1002/spe.2984); William D. Clinger (ACM PLDI 1990), [*How to Read Floating Point Numbers Accurately*](https://doi.org/10.1145/93548.93557); David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772); Guy L. Steele Jr., Doug Lea, Christine H. Flood (ACM OOPSLA 2014), [*Fast Splittable Pseudorandom Number Generators*](https://doi.org/10.1145/2714064.2660195); Peter L. Montgomery (Math. Comp., 1985), [*Modular Multiplication Without Trial Division*](https://doi.org/10.1090/S0025-5718-1985-0777282-X); Cornelius Lanczos (SIAM J. Numer. Anal., 1964), [*A Precision Approximation of the Gamma Function*](https://doi.org/10.1137/0701008) — реализовано в `src/strconv/format_float.xu`, `src/strconv/parse_float.xu`, `src/strconv/fast_float.xu`, `src/math/rand/mod.xu`, `src/math/big/` и `src/math/mod.xu`.
- **Сортировка, суффиксные массивы, поиск подстрок и регулярные выражения**: Orson R. L. Peters (2021), [*Pattern-Defeating Quicksort*](https://arxiv.org/abs/2106.05123); Stefan Edelkamp & Armin Weiß (ESA 2016 / ACM JEA 2019), [*BlockQuicksort: Avoiding Branch Mispredictions in Quicksort*](https://doi.org/10.1145/3274660); David R. Musser (SPE, 1997), [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23); Ge Nong, Sen Zhang, Wai Hong Chan (IEEE TC, 2011), [*Two Efficient Algorithms for Linear Time Suffix Array Construction*](https://doi.org/10.1109/TC.2010.188); Maxime Crochemore & Dominique Perrin (JACM, 1991), [*Two-Way String-Matching*](https://doi.org/10.1145/116825.116845); Ken Thompson (CACM, 1968), [*Regular Expression Search Algorithm*](https://doi.org/10.1145/363347.363387); Russ Cox (2009), [*Regular Expression Matching: the Virtual Machine Approach*](https://swtch.com/~rsc/regexp/regexp2.html) — реализовано в `src/sort/pdq.xu`, `src/sort/mod.xu`, `src/index/suffixarray/mod.xu`, `src/strings/view.xu`, `src/regexp/` и эластичные табуляции в `src/text/tabwriter/mod.xu`.
- **Кодеки изображений, композитинг и квантование цвета**: Yukihiro Arai, Takeshi Agui, Masayuki Nakajima (IEICE Trans., 1988), *A Fast DCT-SQ Scheme for Images*; Thomas K. Porter & Tom Duff (SIGGRAPH 1984), [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606); Paul S. Heckbert (SIGGRAPH 1982), [*Color Image Quantization for Frame Buffer Display*](https://doi.org/10.1145/965145.801294) — реализовано в `src/image/jpeg/idct.xu`, `src/image/draw/mod.xu` и `src/image/gif/mod.xu`.

### Тензорные, тайловые и ИИ-ядра

- **Низкобитный LUT-GEMM, онлайн-Softmax и PagedAttention**: Jianyu Wei, Shijie Cao, Ting Cao, Lingxiao Ma, Lei Wang, Yanyong Zhang, Mao Yang (ACM EuroSys 2025), [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://doi.org/10.1145/3689031.3696099) ([arXiv:2407.00088](https://arxiv.org/abs/2407.00088)); Maxim Milakov & Natalia Gimelshein (2018), [*Online Normalizer Calculation for Softmax*](https://arxiv.org/abs/1805.02867); Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, et al. (ACM SOSP 2023), [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://doi.org/10.1145/3600006.3613165) — реализовано в `src/tile/lut.xu`, `src/tile/pipe.xu` и `src/xu/lower/lower_tensor_attn.xu`.
- **Современные нейронные архитектуры и примитивы оптимизации**: Ashish Vaswani et al. (NeurIPS 2017), [*Attention Is All You Need*](https://arxiv.org/abs/1706.03762); Jianlin Su et al. (2021), [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864); Bowen Peng et al. (ICLR 2024), [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071); Biao Zhang & Rico Sennrich (NeurIPS 2019), [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467); Noam Shazeer (2020), [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202); Albert Gu & Tri Dao (2023), [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752); Angelos Katharopoulos et al. (ICML 2020), [*Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention*](https://arxiv.org/abs/2006.16236); Edward J. Hu et al. (ICLR 2022), [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685); Ilya Loshchilov & Frank Hutter (ICLR 2019), [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101); John Schulman et al. (2017), [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347); Rafael Rafailov et al. (NeurIPS 2023), [*Direct Preference Optimization*](https://arxiv.org/abs/2305.18290); Zhihong Shao et al. (2024), [*DeepSeekMath (GRPO)*](https://arxiv.org/abs/2402.03300) — реализовано в `src/tensor/ops.xu`.

## 🤝 Сообщество и лицензия

- ⭐ **Поставьте звезду [xulang-org/xu](https://github.com/xulang-org/xu)**, чтобы следить за релизами и вехами компилятора.
- 💬 **Сообщайте о багах и предлагайте идеи** в [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Участвуйте**: Сделайте форк репозитория, создайте ветку от `dev` и откройте Pull Request согласно [CONTRIBUTING.md](CONTRIBUTING.md).

Распространяется по [лицензии MIT](LICENSE).
