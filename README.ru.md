<p align="center">
  <a href="https://xulang.org/ru"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Язык программирования Xu</h1>

<p align="center">
  <b>Системная производительность без GC, выводимое владение и встроенная конкурентность — от bare-metal ядер до ИИ и нативных приложений</b><br>
  <sub>Самохостируемый AOT-компилятор с собственными мультиархитектурными бэкендами — без LLVM, без сборщика мусора и без ручных аннотаций времён жизни.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <b>Русский</b> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Measured%20%7C%20161%20Suite-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>Онлайн Playground</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>Бенчмарки на 6 платформах</b></a> &nbsp;•&nbsp;
  <a href="#-быстрый-старт">🚀 <b>Быстрый старт за 30с</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Релизы</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Загрузки</b></a>
</p>

---

## ⚡ Xu с первого взгляда

### 1. Структурированная конкурентность, zero-copy представления и символьная обработка ошибок

```xu
@main
#errors

// Символьный поток: << возврат, >> ошибка, >>> (err) локальная обработка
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
    // Структурированная конкурентность + непересекающиеся zero-copy срезы (без GC)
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

### 2. Линейные ресурсные контракты (`@obligation`) и раздельное заимствование полей

```xu
@main

// Проверка на этапе компиляции: пропуск .release() вызывает ошибку XU024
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

## 🎯 Шесть ключевых преимуществ Xu

1. **Статическая безопасность памяти без GC и аннотаций `'a`**: вывод владения и заимствований, раздельное заимствование полей структур, `Opt#&T`, `split_mut` (`[$]T`), переиспользование срезов (`opt_drop_reuse`) и линейные контракты `@obligation` / `@acquire` / `@release`.
2. **Нативная M:N многоядерная конкурентность**: планировщик M:N для Linux/macOS/Windows, микрокорутины 16 КиБ, каналы zero-copy rendezvous, `xu.scope` и `sync.Shared#T`.
3. **Наглядный символьный поток управления**: `<<` возврат, `>>` ошибка, `>>>` проброс / `>>> (err)` обработка, `<-` break, `->` continue и интерполяция `${name}`.
4. **Самохостируемый AOT-компилятор без LLVM**: прямая генерация Mach-O (с встроенной ad-hoc подписью), ELF (PIE/RELRO/CET), PE32+, XuOS `.xex`, `wasm32-wasi`, UEFI и MCU ELF32 (`thumbv7em`/`riscv32imac`/`xtensa-esp32`) с компактными бинарниками (~32–50 КиБ), `--fast`, `-j N`, PGO и `--tensor-fusion`.
5. **Один язык для всего стека**: `$freestanding` + 25 модулей `#core/*`, C FFI (`xu cbind`), `#simd`/`#tile`/`#tensor` + GPU (`Metal`/`CUDA`/`Vulkan`), постквантовая криптография (`ML-KEM`/`ML-DSA`/`BLAKE3`/`HPKE`) и `SM2/3/4/9`, нативный UI для десктопа (`--desktop`) и мобильных (`--phone`), протокол XACP.
6. **Единый инструментарий в одном бинарнике**: `build`, `run`, `check` (`--diag-format=json`), `test`, `debug`, `introspect`, `cbind`, `init`/`get`/`install` (MVS + `xu.lock`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup`, `update`.

---

## ⚖️ Сравнение системных языков

| Критерий | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Память и безопасность** | Ручное *(UB / UAF)* | Ручное + явный `Allocator` | Владение *(аннотации `'a`)* | GC *(паузы STW)* | **Выводимое владение + `@obligation` (без GC)** |
| **Рантайм и бинарник** | Нулевой (~16–50 КиБ) | Без скрытого рантайма (~50–500 КиБ) | Минимальный (~400+ КиБ) | Тяжёлый GC (~2+ МиБ) | **Без GC, компактный бинарник (~32–50 КиБ)** |
| **Конкурентность** | Потоки ОС / библиотеки | Потоки ОС / явный I/O | Потоки / `async` *(раскраска функций)* | Горутины + каналы | **M:N корутины `xu` + `chan` + `xu.scope`** |
| **Ошибки и управление** | Коды / исключения | Error unions (`try`/`catch`) | `Result<T, E>` + `?` | `if err != nil` | **Символы `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **Кросс-компиляция** | Внешние sysroot | Встроена | LLVM + `rustup` | Встроена (без CGo) | **Самохостируемый AOT без LLVM, все цели встроены** |
| **Bare-Metal / Ядра** | Нативно (unsafe везде) | Нативно (`freestanding`) | `no_std` (сложные lifetimes) | Не для ядер | **`$freestanding` + 25 `#core/*` + изолированный `unsafe`** |

---

## 🌍 Реальная экосистема на Xu

| Проект | Доказанная область |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | Гибридное микроядро x86_64 на чистом Xu с 60 проверенными на железе подсистемами XNU/Darwin + POSIX. |
| [**Официальные пакеты (`packages`)**](https://github.com/xulang-org/packages) | **55 пакетов (`v1.63.0`)**: БД/кэш/очереди, OpenAI/Anthropic/Gemini, MCP/A2A/Agent/RAG/Guardrails/Eval, `voice_tts` и мульти-GPU (`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU-first мультимедийный и вещательный движок на чистом Xu. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 2D/3D игровой движок на чистом Xu (`#gpu` + `#window`, PBR + тени CSM, 3D-физика, GLB/OBJ/STL). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | Постквантовая E2EE-сеть (`ristretto255`, гибрид `X25519 + ML-KEM-768` PQ-TreeKEM, TLS 1.3 + ACME v2 на чистом Xu). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 кросс-языковой бенчмарк** (153 опубликовано на 6 платформах; Batch L расширяет до 161 с нативным **Zig `0.17.1`** наряду с C, Rust, Go и Swift). |

---

## 🚀 Быстрый старт

- **Браузерный Playground**: [xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux**: `curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell**: `irm https://xulang.org/install.ps1 | iex` (установщики на [GitHub Releases](https://github.com/xulang-org/xu/releases))

```bash
xu init hello_xu && cd hello_xu
xu run .
xu test .
xu build . -o hello_xu
xu build . --target linux-arm64 -o hello_arm64
xu build app/ --desktop -o MyApp
xu init --baremetal my_os && cd my_os && make qemu
```

## 📚 Документация и лицензия

- [Начало работы](https://xulang.org/docs/start/) · [Модель памяти](https://xulang.org/docs/lang/memory/) · [Конкурентность](https://xulang.org/docs/lang/concurrency/) · [CLI и XACP](https://xulang.org/docs/cli/) · [Справочник API](https://xulang.org/api/) · [Статус](https://xulang.org/docs/status/)
- [Release Notes](RELEASES.md) · [Security Policy](SECURITY.md) · [Stability](STABILITY.md) · [Contributing](CONTRIBUTING.md) · [Лицензия MIT](LICENSE)
