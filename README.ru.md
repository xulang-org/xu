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
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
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

Самохостящийся компилятор Xu, проверка владения и заимствования, оптимизатор MIR, распределитель регистров, среда выполнения M:N, криптографический набор, библиотеки сжатия/вычислений и тензорные ядра опираются на десятилетия фундаментальных исследований и открытых стандартов. Полный список работ и стандартов приведён в [REFERENCES.md](REFERENCES.md) (проверяется и обновляется перед каждым релизом).

## 🤝 Сообщество и лицензия

- ⭐ **Поставьте звезду [xulang-org/xu](https://github.com/xulang-org/xu)**, чтобы следить за релизами и вехами компилятора.
- 💬 **Сообщайте о багах и предлагайте идеи** в [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🛠️ **Участвуйте**: Сделайте форк репозитория, создайте ветку от `dev` и откройте Pull Request согласно [CONTRIBUTING.md](CONTRIBUTING.md).

Распространяется по [Xu Commercial License 1.0](LICENSE) (бесплатно для личного, некоммерческого и ознакомительного использования; коммерческое, промышленное использование и обучение ИИ/ML требуют отдельной письменной коммерческой лицензии — см. [xulang.org](https://xulang.org)).
