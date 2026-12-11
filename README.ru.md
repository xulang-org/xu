<p align="center">
  <a href="https://xulang.org/ru/"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Язык программирования Xu</h1>

<p align="center">
  <b>Конкурентность в стиле Go и производительность C/Rust без сборщика мусора (Zero-GC)</b><br>
  <sub>Системный язык с безопасностью памяти на этапе компиляции, созданный для высокой пропускной способности, минимальных задержек и современных приложений.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <b>Русский</b> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org/ru/"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/ru/benchmarks/"><img src="https://img.shields.io/badge/Benchmarks-153%20Workloads-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/ru/playground/">🌐 <b>Онлайн-песочница (без установки)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/ru/benchmarks/">⚡ <b>Панель бенчмарков (153 теста)</b></a> &nbsp;•&nbsp;
  <a href="#quick-start">🚀 <b>Быстрый старт за 30с</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>Заметки о релизах</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>Скачать установщики</b></a>
</p>

---

> **Официальные сборки SDK**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — Полный список изменений, критические изменения и руководства по миграции см. в [Заметках о релизах (RELEASES.md)](RELEASES.md).

## ⚡ Xu с первого взгляда (Показываем на деле)

Никакого громоздкого шаблонного кода. Никакой акробатики с явными аннотациями времён жизни. Оцените чистый современный синтаксис Xu в 15 строках:

```xu
@main
#errors

// Символьный поток управления: `<<` возвращает значение, `>>` выбрасывает ошибку; без вложенных Result/unwrap
fn fetch_metric(task string) int {
    if task.len == 0 { >> errors.new("empty task name") }
    << task.len * 42
}

fn worker(task string, ch chan int) {
    val := fetch_metric(task) >>> (err) { << } // Обязательная локальная обработка без `if err != nil`
    ch <- val                                 // Типобезопасный обмен сообщениями через каналы
}

fn main() int {
    ch := chan int{cap: 2}
    xu worker("latency", ch) // Нативное ключевое слово `xu` запускает легковесную корутину
    xu worker("memory", ch)
    println(<-ch + <-ch)     // Агрегация fan-in из каналов
    << 0                     // Детерминированное освобождение, ноль пауз GC, статическая AOT-компиляция
}
```

> **За что разработчики ценят Xu**:
> 1. **Символьный поток управления**: `<<` — возврат, `>>` — ошибка, `<<<` — выход. Прощайте многословные устаревшие ключевые слова.
> 2. **Эргономичная обработка ошибок**: Обрабатывается в месте вызова через `>>> (err) { ... }` (или пробрасывается через `>>>`). Избавляет от загромождающих экран `if err != nil` и внезапных паник `unwrap()` в рантайме.
> 3. **Нативная легковесная конкурентность**: Корутины `xu worker()` + каналы `chan` дают простоту конкурентности в духе Go.
> 4. **Статическая безопасность при компиляции**: Вывод владения и заимствований. **Без сборщика мусора (Zero-GC)**, без пауз и с предельно компактным детерминированным потреблением памяти.

Изменяемая ссылка с именем `r: $&T` может удовлетворять ожиданию `&T`: пишите `read(r)` или `let view: &T = r`. Разделяемое представление замораживает родительский объект от конфликтующих записей и перемещений вплоть до последнего использования, включая сохранённые представления и результаты вызовов. Конфликтующие разделяемые и изменяемые аргументы в одном вызове отклоняются. Неявное понижение сейчас требует локального имени ссылки и идентичного прямого целевого типа. Объявляйте изменяемую переменную один раз через `$x := value` (или `let $x: T = value`), а далее используйте обычное имя `x`. Обычным значениям требуется `&x` для разделяемого заимствования или `$&x` для изменяемого заимствования (тип ссылки `$&T`). Повторно используйте имена ссылок как `r` или пишите `&*r` для явного перезаимствования. Автоматическое заимствование от обычных значений не реализовано.
Низкоуровневые аппаратные и bare-metal контракты: ядра ОС и драйверы устройств работают через сырые указатели `*raw T`, разыменование которых требует явных блоков `unsafe { ... }` (например, `p := addr as *raw u32; unsafe { *p = val }`), полностью обходя вывод заимствований; MMIO использует встроенные барьеры `volatile_read` / `volatile_write`; разметка структур поддерживает выравнивание `@repr("C", align: N)` и плотную упаковку без выравнивающих байтов `@repr("C", packed)`; bare-metal исходники указывают `$freestanding`, полностью отключая системные вызовы хоста и libc.

Актуальные правила см. в [Руководстве по заимствованию и модели памяти](https://xulang.org/ru/docs/lang/memory/).

---

## 🎯 Проблемы индустрии и «Почему Xu?»

При создании высокопроизводительных систем и сервисов инженеры постоянно вынуждены выбирать между несовершенными компромиссами:

### 1. Дилеммы, которые мы решаем

- **Проблема 1: Скачки задержек сборщика мусора и раздувание памяти**
  - *Сейчас*: Go и Java продуктивны, но паузы GC (STW) и непредсказуемый джиттер задержек критичны для шлюзов с низкой задержкой, торговых движков и встраиваемых систем.
  - *Решение Xu*: **Рантайм без GC (Zero-GC)**. Чистая AOT-компиляция. Владение отслеживает память при компиляции и детерминированно освобождает её при выходе из области видимости. Ноль пауз и скачков GC.
- **Проблема 2: Борьба с «адом явных аннотаций времён жизни»**
  - *Сейчас*: C/C++ подвержен висячим указателям, порче памяти и уязвимостям UAF. Rust безопасен, но явные параметры времён жизни (`'a`, `'b`) и сложная гимнастика типов резко замедляют разработку.
  - *Решение Xu*: **Неявный вывод владения и проверка заимствований**. В прикладном коде не нужны явные аннотации lifetime. Естественная семантика значений для срезов сочетает безопасность и скорость разработки.
- **Проблема 3: Заполняющий экран шаблонный код и многослойные обёртки ошибок**
  - *Сейчас*: Код на Go переполнен повторяющимися `if err != nil`. Rust оборачивает типы во множество слоёв `Result<T, E>` / `Option`.
  - *Решение Xu*: **Символ `>>` в паре с обязательным `>>> (err) { ... }`** обеспечивает лёгкое, чистое и безопасное распространение ошибок.
- **Проблема 4: Фрагментированный инструментарий и сложность настройки**
  - *Сейчас*: Связка из CMake, Make, пакетных менеджеров и платформенных линкеров печально известна своей хрупкостью.
  - *Решение Xu*: **Замкнутый цикл в одном бинарнике**. Всё — компилятор, раннер тестов, форматтер (`xu fmt`), генератор документации (`xu doc`) и собственные графические мастера установки — встроено из коробки.

### 2. Прямое техническое сравнение

| Ключевой параметр | C / C++ | Go | Rust | **Xu** |
| :--- | :--- | :--- | :--- | :--- |
| **Управление памятью** | Ручное `malloc`/`free`<br>*(Утечки и висячие указатели)* | Сборщик мусора (GC)<br>*(Паузы STW и раздувание памяти)* | Владение при компиляции<br>*(Явные аннотации `'a`)* | **Владение при компиляции<br>(Zero-GC / Детерминированный сброс)** |
| **Накладные расходы** | Абстракции с нулевой ценой | Высокие (движок GC + планировщик) | Абстракции с нулевой ценой | **Нулевые (Без GC / Чистый нативный машинный код)** |
| **Когнитивная нагрузка** | Уязвимость к UB и гонкам | Просто, но остаются паники `nil` | Крутая кривая (борьба с borrow checker) | **Минимальная (Без аннотаций lifetime / Чистый поток)** |
| **Модель конкурентности** | Потоки ОС / Внешние библиотеки | Корутины CSP (`go`) + каналы (`chan`) | Потоки / Async-рантаймы (окраска функций) | **Нативные легковесные корутины (`xu`) + типизированные `chan`** |
| **Обработка ошибок** | Коды ошибок / Исключения *(Неявно)* | `if err != nil` *(Громоздкий шаблон)* | `Result<T, E>` + оператор `?` | **Символьный поток: `>>` ошибка + обязательный `>>> (err)`** |
| **Поток управления** | `return` / `break` / `continue` | `return` / `break` / `continue` | `return` / Хвостовые выражения | **Символьный поток: `<<` возврат / `>>` ошибка / `<-` выход** |
| **Целостность инструментов** | Фрагментирован (CMake/Make/Conan) | Интегрирован из коробки | Интегрирован (Cargo) | **Единый бинарник (build/test/fmt/doc встроены)** |
| **Кроссплатформенная установка** | Сложные зависимости тулчейна и линкера | Официальный установщик / ручной PATH | Нужен rustup и внешние сетевые скрипты | **Автономные GUI-мастера / Установка в один клик** |
| **Bare-metal и ядра ОС** | Ручная линковка и inline asm, небезопасно | Не поддерживается (привязка к GC/рантайму) | Поддерживается (`no_std`), тяжёлые lifetime | **Нативная поддержка (`freestanding` / `#core`)<br>Zero-GC детерминированный сброс + Вывод времён жизни** |

---

<a id="quick-start"></a>
## 🚀 Быстрый старт без барьеров

### Вариант 1: Мгновенная песочница в браузере (Без установки)

Переходите сразу в **[Онлайн-песочницу xulang.org](https://xulang.org/ru/playground/)**. Клиентская WebAssembly-песочница поддерживает подмножество Xu: базовые типы, управление потоком, структуры, диагностику заимствований и кооперативное планирование каналов. Подробности охвата см. в руководстве песочницы; настоящая многопоточность, сетевой ввод-вывод, нативный C FFI и десктопный UI требуют нативного SDK.

### Вариант 2: Быстрая установка одной командой (Рекомендуется)

Xu поставляется в виде автономных установщиков со встроенным компилятором и исходниками стандартной библиотеки, которые автоматически настраивают системные переменные окружения:

- **macOS / Linux** (одна команда в терминале):
  ```bash
  # Автоматически определяет архитектуру, скачивает и настраивает окружение
  curl -fsSL https://xulang.org/install.sh | bash
  ```
  *Или скачайте автономные бинарники из [Releases](https://github.com/xulang-org/xu/releases):*
  ```bash
  chmod +x xu-setup-linux-x64 && ./xu-setup-linux-x64 -y
  ```

- **Windows** (GUI-мастер или PowerShell):
  - **GUI-мастер**: Скачайте `xu-setup-windows-x64.exe` из [Releases](https://github.com/xulang-org/xu/releases) и запустите двойным щелчком автономный графический мастер без зависимостей.
  - **Консольный установщик ARM64**: Скачайте `xu-setup-windows-arm64.exe` из [Releases](https://github.com/xulang-org/xu/releases) и выполните `.\xu-setup-windows-arm64.exe --yes` в PowerShell.
  - Установщики SDK настроены на запуск от текущего пользователя из обычного терминала. Установка для всех пользователей по-прежнему требует прав администратора.
  - **Одна команда в PowerShell**:
    ```powershell
    irm https://xulang.org/install.ps1 | iex
    ```

> Откройте новый терминал и введите `xu --version` для запуска из любой директории.

### Вариант 3: Hello World за 30 секунд

```bash
# 1. Создайте исходный файл
cat << 'EOF' > main.xu
@main

fn main() int {
    println("Hello, World! Welcome to Xu.")
    << 0
}
EOF

# 2. Запустите сразу
xu run main.xu

# 3. Скомпилируйте AOT в оптимизированный нативный бинарник
xu build main.xu -o myapp
./myapp
```

### Документация

- [Быстрый старт](https://xulang.org/ru/docs/start/)
- [Справочник CLI](https://xulang.org/ru/docs/cli/), включая оптимизацию, тестирование и XACP
- [API стандартной библиотеки и пакетов](https://xulang.org/api/)
- [Нативные модули и заимствованные span](https://xulang.org/ru/docs/native/)

Исходники документации и API ведутся в репозитории [xulang-org/xulang-org](https://github.com/xulang-org/xulang-org).

---

## Мобильные приложения (Phone)

Xu 0.12.4 генерирует проекты приложений ARM64 для устройств iOS, симулятора iOS и Android.

```sh
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android
```

Каждый каталог вывода содержит сборочный скрипт платформы и скомпилированный объектный файл приложения Xu. Слой дизайна `#ui/phone` включает сенсорные цели, нижнюю навигацию, адаптивные каркасы, карточки, сгруппированные строки и нижние шторки. Профиль UI рисует кадры Draw в локальном системном WebView Canvas и поддерживает ввод текста через системный IME.
См. [требования и границы Phone](src/ui/host/phone/README.md) и [галерею мобильного дизайна](https://github.com/xulang-org/examples/blob/main/phone_gallery/README.md).

---

## 🖥️ Разработка ядер ОС и Bare-Metal

Xu нативно поддерживает **ядра операционных систем, встроенные прошивки и bare-metal драйверы**. Благодаря строго изолированной многослойной архитектуре Xu сохраняет **детерминированное освобождение без GC** и **неявный вывод владения (без ручных аннотаций lifetime)** в обычном коде, изолируя работу с аппаратурой в нижних 5 % кодовой базы:

* **Автономный режим Freestanding**:
  * Исходная директива `$freestanding`, манифест проекта `xu.xun` (`profile: freestanding`) или флаги CLI `--profile=freestanding` / `--no-std` полностью отключают зависимости от системных вызовов ОС хоста, планировщика рантайма и libc.
* **Строго изолированные аппаратные контракты**:
  * **Сырые указатели (`*raw T`)**: Разыменование требует явного блока `unsafe { ... }`; вывод владения и заимствований полностью обходит сырые указатели, не создавая трения для обычного прикладного кода;
  * **Volatile MMIO-барьеры**: Встроенные примитивы `volatile_read` и `volatile_write` предотвращают удаление мёртвого кода (DCE) и вынос инвариантов цикла (LICM);
  * **Точный контроль разметки памяти**: `@repr("C", align: 4096)` для таблиц страниц с выравниванием 4 КБ (PML4 / Page Directory) и `@repr("C", packed)` для аппаратных сетевых пакетов и дескрипторов без выравнивания.
* **Чисто статическая базовая подсистема (`#core`)**:
  * `#core/arch`: Привилегированные инструкции CPU (`cli`, `sti`, `hlt`, `pause`, `wfi`), доступ к управляющим регистрам (`read_cr2/cr3`, `write_cr3`, `invlpg`, `set_vbar`, `set_trap_vector`), дескрипторы шлюзов прерываний IDT (`load_idt`), переназначение PIC 8259A (`pic_remap`) и инициализация таймера PIT 8254;
  * `#core/sync`: Безопасные при прерываниях спинлоки `IrqSpinlock` и `Spinlock` с RAII-охранниками `IrqGuard` и `SpinGuard` для **детерминированного снятия блокировки без GC и восстановления прерываний при выходе из области видимости**;
  * `#core/task`: Кросс-архитектурный 192-байтовый `TaskContext` с 16-байтным выравниванием, атомарное переключение контекста (`switch_context`), полные снимки регистров при ловушках (`TrapFrame`) и точки входа системных вызовов (`syscall_entry`);
  * `#core/virtio`: Чисто статический фреймворк драйверов VirtIO MMIO, кольца дескрипторов VirtQueue, `VirtioBlkDriver` (блочное дисковое устройство) и `VirtioNetDriver` (виртуальная сетевая карта);
  * `#core/mem` и `#core/alloc`: Встроенные функции памяти без аллокаций (`memset`/`memcpy`/`memcmp`) и подключаемый контракт аллокатора (`GlobalAlloc`).
* **Мгновенная генерация каркаса ядра**:
  ```bash
  # Инициализация нового bare-metal проекта ядра (создаёт xu.xun, main.xu, linker.ld и мультиархитектурный Makefile)
  xu init --baremetal my_os
  cd my_os

  # Сборка компактных ELF-образов bare-metal ядра под разные архитектуры (~1,9 КБ – 2,4 КБ)
  make
  # Или прямой запуск в эмуляторе QEMU
  make qemu
  ```

---

## 🗺️ Дорожная карта проекта

Опубликованный SDK является базовой точкой данной дорожной карты. Границы рантайма для конкретных платформ см. в разделе [Статус и ограничения](https://xulang.org/ru/docs/status/).

- [x] **Чистая самокомпиляция Xu и нативный AOT**: Начальная сборка из опубликованного Xu SDK, проверка неподвижной точки и прямая генерация нативного машинного кода и WebAssembly
- [x] **Владение и вывод заимствований на этапе компиляции**: Детерминированная очистка ресурсов; в 0.9.4 завершены проверки вложенных выражений и обратных рёбер циклов
- [x] **Нативные корутины и каналы**: Планирование через ключевое слово `xu` с типизированным обменом по `chan`; пройдена проверка многозадачной конкурентности `select` 100/100
- [x] **Полнота криптографического набора**: Полное соответствие SM2/SM3/SM4/SM9; стек спаривания SM9 уменьшен на 71,5 % при нуле предупреждений компилятора
- [x] **Символьный поток и обработка ошибок**: Возврат `<<`, выброс `>>` и обязательные локальные обработчики `>>> (err) { ... }`
- [x] **Кроссплатформенная кодогенерация**: Windows / macOS / Linux, ARM64 / x64 / LoongArch64 / RISC-V, WASM и bare-metal цели
- [x] **Поддержка ядер ОС и bare-metal**: Профиль freestanding, чисто статическая подсистема `#core` (arch/mem/sync/task/alloc/virtio), спинлоки с защитой от прерываний, атомарное переключение контекста, фреймворк драйверов VirtIO и генератор каркаса (`xu init --baremetal`)
- [x] **Установка и самообновление SDK**: Мастер Windows, macOS PKG, однофайловый кроссплатформенный Setup и `xu up/update`
- [x] **Воспроизводимые зависимости модулей**: `init/get/install`, MVS, lock-файлы/vendor, прокси, офлайн/замороженные сборки и клиент проверки контрольных сумм с доверенным ключом
- [x] **LSP и интеграция с редакторами**: `xu-lsp` и расширения VS Code/Cursor; диагностика, автодополнение, переход к определению, подсказки, символы, ссылки, переименование и форматирование
- [x] **Обобщения (Generics) и база SSA-оптимизаций**: Мономорфизация без ограничения на 4 параметра типа, скалярное продвижение SSA, ядра циклов ARM64 SSA и вращение циклов
- [x] **Диагностика и верификация компилятора**: Пошаговая верификация MIR, дампы MIR, счётчики совпадений шаблонов и именованные переключатели оптимизаций
- [x] **Инфраструктурные пакеты**: Отдельный модуль packages предоставляет 29 расширений, включая MySQL, Postgres, Redis, ClickHouse, Kafka и SQLite
- [x] **Воспроизводимые кросс-языковые бенчмарки**: 153 нагрузки и 14 детерминированных бенчмарков stdlib на шести платформах ARM64/x86-64 с фиксацией измеренных версий компиляторов, происхождения и проверкой вывода
- [x] **Встроенный интерактивный отладчик исходного кода**: `xu debug` управляет DWARF-точками останова, стеками вызовов и типизированным просмотром локальных переменных через LLDB/GDB с неинтерактивным пакетным режимом
- [x] **Дальнейшее расширение оптимизатора**: Глубокое скалярное SSA-продвижение с доказательствами допуска записей структур, планирование тайлинга в духе TVM, низкобитный LUT-GEMM и конвейерное слияние операторов
- [ ] **Полная рантайм-валидация на целевых машинах**: Шлюзы установки нативного SDK охватывают macOS ARM64/x64, Linux ARM64/x64 и Windows x64/ARM64. Расширение проверок библиотек, сети, конкурентности и десктопного UI на каждой цели; SDK для LoongArch64 и RISC-V собираются кросс-компиляцией.
- [ ] **Публичная инфраструктура пакетов**: Проверка контрольных сумм с доверенным ключом, MVS и клиенты proxy/vendor реализованы. Публичные сервисы proxy/checksum и независимые свидетели требуют отдельного развёртывания и проверки доступности.

---

## 🌟 Присоединяйтесь к сообществу и поддержите Xu

Xu — открытый, устремлённый в будущее язык системного программирования. Если вы разделяете идею **предельной производительности без GC в сочетании с эргономичным современным синтаксисом**, присоединяйтесь к нам!

- ⭐ **Поставьте звёздочку репозиторию**: Если Xu близок вашей инженерной философии, поставьте **Star** на [GitHub](https://github.com/xulang-org/xu) — это вдохновляет команду!
- 💬 **Отзывы и обсуждения**: Есть предложения или идеи новых возможностей? Откройте обсуждение или задачу в [GitHub Issues](https://github.com/xulang-org/xu/issues).
- 🤝 **Участие и Pull Requests**: Внешние вклады приветствуются! Сделайте форк репозитория, создайте ветку от `dev` и отправьте [Pull Request](https://github.com/xulang-org/xu/pulls), следуя [CONTRIBUTING.md](CONTRIBUTING.md).
- 📊 **Аналитика бенчмарков**: Изучите детальные замеры CPU и памяти на 153 нагрузках на [xulang.org/ru/benchmarks](https://xulang.org/ru/benchmarks/).
- 📚 **Полная документация**: Руководства, спецификации синтаксиса и учебники доступны на [xulang.org](https://xulang.org/ru/).

---

## 📚 Научные публикации и благодарности

Ряд компонентов оптимизатора компилятора, генератора кода, tile- и тензорных ядер, среды выполнения, стандартной библиотеки и чистого Xu LLM-движка представляет собой независимые эталонные реализации, вдохновлённые и адаптированные на основе перечисленных ниже научных статей и технических разработок. Мы искренне благодарим всех авторов и исследователей за открытую публикацию их работ и вклад в развитие системного программирования, компиляторов и машинного обучения.

### Оптимизация компилятора и генерация кода

- **Автовекторизация SLP** (`src/xu/mir/opt_slp.xu`): Samuel Larsen & Saman Amarasinghe, [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320), PLDI 2000 — эталонная реализация 128-битной внутриблочной SLP-автовекторизации.
- **Размещение базовых блоков Ext-TSP** (`src/xu/mir/opt_cfg.xu`): Andy Newell & Sergey Pupyrev, [*Improved Basic Block Reordering*](https://arxiv.org/abs/1809.04676), IEEE Transactions on Computers 2020 ([DOI](https://doi.org/10.1109/TC.2020.2982888)) — эталонная реализация размещения горячих цепочек блоков Extended-TSP.
- **PGO-переупорядочение функций в бинарном коде** (`src/xu/driver/driver.xu`, `src/xu/driver/pgo.xu`, `src/xu/mir/opt_cfg.xu`): Maksim Panchenko, Rafael Auler, Bill Nell & Guilherme Ottoni, [*BOLT: A Practical Binary Optimizer for Data Centers and Beyond*](https://arxiv.org/abs/1807.06735), CGO 2019 ([DOI](https://doi.org/10.1109/CGO.2019.8661201)) — эталонный подход к кластеризации функций на основе профиля и вынесению холодных блоков.
- **Статическая оценка частоты ветвлений** (`src/xu/mir/opt_cfg.xu`): Youfeng Wu & James R. Larus, [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725), MICRO 1994 — эталонная реализация статической оценки весов рёбер CFG.
- **Статическое предсказание переходов и взвешивание точек вызова** (`src/xu/codegen/regalloc.xu`): Thomas Ball & James R. Larus, [*Branch Prediction For Free*](https://doi.org/10.1145/155090.155119), PLDI 1993 — эталонные эвристики взвешивания точек вызова при распределении регистров.
- **Коррелированный Jump Threading** (`src/xu/mir/opt_jump_thread.xu`): Rastislav Bodík, Rajiv Gupta & Mary Lou Soffa, [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929), PLDI 1997 — эталонная реализация коррелированного jump threading на основе доминаторов и диапазонов.
- **Продвижение в регистры инвариантных к циклу адресов** (`src/xu/mir/opt_licm.xu`): John Lu & Keith D. Cooper, [*Register Promotion in C Programs*](https://doi.org/10.1145/258915.258943), PLDI 1997 — эталонная реализация регистрового продвижения адресов в циклах.
- **Итеративный алгоритм построения дерева доминаторов** (`src/xu/mir/opt_gvn.xu`, `src/xu/mir/opt_jump_thread.xu`): Keith D. Cooper, Timothy J. Harvey & Ken Kennedy, [*A Simple, Fast Dominance Algorithm*](https://scholarship.rice.edu/handle/1911/96345), Rice University TR-06-33870 (2001/2006) — эталонная реализация дерева непосредственных доминаторов.
- **Глобальная нумерация значений по дереву доминаторов (GVN)** (`src/xu/mir/opt_gvn.xu`): Preston Briggs, Keith D. Cooper & L. Taylor Simpson, [*Value Numbering*](https://doi.org/10.1002/%28SICI%291097-024X%28199706%2927:6%3C701::AID-SPE104%3E3.0.CO;2-0), Software—Practice & Experience 1997 — эталонная реализация GVN с областями видимости по дереву доминаторов.
- **Линейное сканирование регистров и «дыры» времени жизни** (`src/xu/codegen/regalloc.xu`): Massimiliano Poletto & Vivek Sarkar, [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250), ACM TOPLAS 1999; Christian Wimmer & Hanspeter Mössenböck, [*Optimized Interval Splitting in a Linear Scan Register Allocator*](https://doi.org/10.1145/1064979.1064998), VEE 2005 — эталонная реализация линейного распределения регистров с интервальными пропусками.
- **Целочисленное деление на инвариантные константы** (`src/xu/mir/opt_divc.xu`): Torbjörn Granlund & Peter L. Montgomery, [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/773473.178249), PLDI 1994 (совместно с Henry S. Warren Jr., *Hacker's Delight*, гл. 10) — эталонная реализация деления и остатка на знаковые константы.

### Компиляция Tile, тензорные ядра и инференс / дообучение LLM

- **Тензорная компиляция и планирование Tile** (`src/tile/mod.xu`, `src/tile/dlpack.xu`): Tianqi Chen et al., [*TVM: An Automated End-to-End Optimizing Compiler for Deep Learning*](https://arxiv.org/abs/1802.04799), OSDI 2018 — эталонное вдохновение для планирования блоков и zero-copy совместимости с DLPack.
- **Профили Tile с учётом микроархитектуры** (`src/tile/profile.xu`): Junru Shao et al., [*Tensor Program Optimization with Probabilistic Programs*](https://arxiv.org/abs/2205.13603) (MetaSchedule), NeurIPS 2022; Perry Gibson & José Cano, [*Transfer-Tuning: Reusing Auto-Schedules for Efficient Tensor Program Code Generation*](https://arxiv.org/abs/2201.05587), PACT 2022 — эталонный подход к отделению параметров иерархии кэшей от генераторов микроядер.
- **Табличное матричное умножение низкой разрядности (LUT-GEMM)** (`src/tile/lut.xu`): Jianyu Wei et al., [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://arxiv.org/abs/2407.00088), EuroSys 2025 — эталонная реализация 4-битного и 2-битного табличного GEMM.
- **Конвейерное слияние операторов и онлайн-Softmax** (`src/tile/pipe.xu`, `examples/llm_engine/main.xu`): Yifan Zhao, Egan Johnson, Prasanth Chatarasi, Vikram Adve & Sasa Misailovic, [*Neptune: Advanced ML Operator Fusion for Locality and Parallelism on GPUs*](https://arxiv.org/abs/2510.08726), arXiv 2025; Maxim Milakov & Natalia Gimelshein, [*Online normalizer calculation for softmax*](https://arxiv.org/abs/1805.02867), arXiv 2018 — эталонная реализация объединённых проходов редукции и однопроходной нормализации Softmax.
- **Постраничный KV-кэш PagedAttention** (`examples/llm_engine/main.xu`, `src/xu/mir/lower_tensor_attn.xu`, `src/xu/mir/ai/attention.xu`): Woosuk Kwon et al., [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://arxiv.org/abs/2309.06180), SOSP 2023 — эталонная реализация постраничного KV-кэша и SIMD-ядер внимания.
- **Базовые блоки Transformer, SSM и квантования** (`src/tensor/ops.xu`, `src/tensor/float.xu`, `examples/llm_engine/main.xu`):
  - Jianlin Su et al., [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864) (RoPE), Neurocomputing 2024.
  - Bowen Peng et al., [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071), ICLR 2024.
  - Biao Zhang & Rico Sennrich, [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467) (RMSNorm), NeurIPS 2019.
  - Noam Shazeer, [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202) (SwiGLU / GeGLU), arXiv 2020.
  - Albert Gu & Tri Dao, [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752), COLM 2024.
  - DeepSeek-AI, [*DeepSeek-V2: A Strong, Economical, and Efficient Mixture-of-Experts Language Model*](https://arxiv.org/abs/2405.04434) (Multi-head Latent Attention / MLA), arXiv 2024.
  - Yaniv Leviathan, Matan Kalman & Yossi Matias, [*Fast Inference from Transformers via Speculative Decoding*](https://arxiv.org/abs/2211.17192), ICML 2023.
  - Paulius Micikevicius et al., [*FP8 Formats for Deep Learning*](https://arxiv.org/abs/2209.05433) (E4M3 / E5M2), arXiv 2022.
- **Дообучение и выравнивание** (`src/tensor/ops.xu`, `examples/llm_engine/main.xu`):
  - Edward J. Hu et al., [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685), ICLR 2022.
  - Rafael Rafailov et al., [*Direct Preference Optimization: Your Language Model is Secretly a Reward Model*](https://arxiv.org/abs/2305.18290) (DPO), NeurIPS 2023.
  - Zhihong Shao et al., [*DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models*](https://arxiv.org/abs/2402.03300) (GRPO), arXiv 2024.
  - John Schulman et al., [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347) (PPO clipping), arXiv 2017.
  - Ilya Loshchilov & Frank Hutter, [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101) (AdamW), ICLR 2019.

### Стандартная библиотека, криптография и классические алгоритмы

- **Сортировка** (`src/sort/mod.xu`): David R. Musser, [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23) (Introsort), Software—Practice & Experience 1997; Jon L. Bentley & M. Douglas McIlroy, [*Engineering a Sort Function*](https://doi.org/10.1002/spe.4380231105) (выбор опорного элемента Tukey ninther), Software—Practice & Experience 1993.
- **Построение суффиксных массивов** (`src/index/suffixarray/mod.xu`): Udi Manber & Gene Myers, [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058), SIAM Journal on Computing 1993.
- **Поиск подстрок** (`src/strings/mod.xu`): R. Nigel Horspool, [*Practical Fast Searching in Strings*](https://doi.org/10.1002/spe.4380100608) (Boyer–Moore–Horspool), Software—Practice & Experience 1980.
- **Альфа-композиция** (`src/image/draw/mod.xu`): Thomas Porter & Tom Duff, [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606), ACM SIGGRAPH 1984.
- **Генерация псевдослучайных чисел** (`src/math/rand/mod.xu`): Sebastiano Vigna, [*An Experimental Exploration of Marsaglia's Xorshift Generators, Scrambled*](https://arxiv.org/abs/1402.6246) (`xorshift64*`), ACM TOMS 2016 ([DOI](https://doi.org/10.1145/2845077)).
- **Galois/Counter Mode (GCM)** (`src/crypto/cipher/gcm.xu`): David A. McGrew & John Viega, [*The Security and Performance of the Galois/Counter Mode (GCM) of Operation*](https://eprint.iacr.org/2004/193), INDOCRYPT 2004 ([DOI](https://doi.org/10.1007/978-3-540-30556-9_27)).

### Структуры данных среды выполнения, многопоточность и разрешение зависимостей (технические материалы)

- **Хеш-таблица SwissTable** (`src/runtime/core/map.xu`): Matt Kulukundis (Google Abseil), [*SwissTable — Designing a Fast, Efficient, Cache-friendly Hash Table*](https://abseil.io/about/design/swisstables), CppCon 2017 — эталонная реализация 8-слотового SWAR-пробирования по управляющим байтам.
- **Ограниченный кольцевой буфер без блокировок для каналов** (`src/runtime/core/chan.xu`): Dmitry Vyukov, [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue), 1024cores — эталонная реализация неблокирующих ограниченных кольцевых очередей каналов.
- **Минимальный выбор версий (MVS)** (`src/xu/driver/dep_graph.xu`): Russ Cox, [*Minimal Version Selection (MVS)*](https://research.swtch.com/vgo-mvs), 2018 — эталонная реализация воспроизводимого разрешения зависимостей модулей.

---

## Лицензия

Язык программирования Xu распространяется с открытым исходным кодом под [лицензией MIT](LICENSE).
