<p align="center">
  <a href="https://xulang.org/zh-tw"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu 程式語言</h1>

<p align="center">
  <b>零 GC 系統級效能、推導式所有權與原生並行 —— 從裸機作業系統核心到 AI 推理與原生應用</b><br>
  <sub>自研多架構後端的自舉 AOT 系統程式語言 —— 無 LLVM 依賴、無垃圾回收停頓、無顯式生命週期標註地獄。</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <b>繁體中文</b> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Measured%20%7C%20161%20Suite-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>線上演練場（免安裝）</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>六平台跨語言基準看板</b></a> &nbsp;•&nbsp;
  <a href="#-快速開始">🚀 <b>30 秒快速開始</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.zh-CN.md">📋 <b>版本說明</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>下載安裝程式</b></a>
</p>

---

> **正式 SDK 下載**：[GitHub Releases](https://github.com/xulang-org/xu/releases) — 詳細更新日誌與遷移指南見 [版本說明 (Release Notes)](RELEASES.zh-CN.md)。

## ⚡ 一眼看懂 Xu

### 1. 結構化並行、零拷貝不相交視圖與符號化錯誤流

兼具編譯期借用安全與多核 M:N 並行 —— 沒有 GC 停頓、沒有鋪天蓋地的 `if err != nil`，也無須手寫生命週期標註：

```xu
@main
#errors

// 符號流控制：<< 返回，>> 拋錯；告別 if err != nil 樣板與 unwrap() 崩潰風險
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
    // 詞法結構化並行 + 零拷貝不相交可變切片視圖（零 GC）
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

### 2. 編譯期線性資源契約（`@obligation`）與路徑敏感欄位借用

編譯期強制驗證鎖、租約與 FFI 控制代碼在每條控制流路徑上皆被顯式釋放（遺漏即報錯 `XU024`），同時支援對同一結構體不同欄位並行可變借用：

```xu
@main

// 編譯期線性義務契約：任何分支遺漏 .release() 將在編譯期報錯 (XU024)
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
    // 路徑敏感不相交結構體欄位並行可變借用（無須手寫生命週期標註）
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

> **記憶體與硬體邊界**：一般業務程式碼採用隱式所有權推導（`&x` 共享借用、`$&x` 獨占可變借用）與確定性作用域釋放，零 GC。僅在最底層（作業系統核心、MMIO 驅動、C FFI）透過顯式 `unsafe { ... }` 隔離 `*raw T` 裸指標、`volatile_read` / `volatile_write`、`@repr("C", align: N)`、`@repr("C", packed)` 與 `$freestanding`。詳見[記憶體模型指南](https://xulang.org/zh/docs/lang/memory/)。

---

## 🎯 為何選擇 Xu？六大核心能力

1. **零 GC 靜態所有權，無「顯式生命週期標註地獄」**：編譯期所有權與借用推導、64 進位路徑敏感不相交欄位借用、`Opt#&T` 引用載荷枚舉、非擁有 `split_mut`（`[$]T`）視圖、`opt_drop_reuse` 原地切片複用與 `@obligation` / `@acquire` / `@release` 線性契約。
2. **原生 M:N 多核並行與結構化作用域**：Linux / macOS / Windows（x64 與 ARM64）預設啟用多核 M:N 排程器，搭配 16 KiB 有界堆疊微協程、零拷貝通道會合、`xu.scope` 與 `sync.Shared#T`。
3. **清晰直覺的符號化控制流與錯誤處理**：`<<` 返回、`>>` 拋錯、`>>>` 傳播、`>>> (err) { ... }` 就地處理、`<-` 跳出、`->` 繼續、`<<<` 退出，以及 `${name}` 字串插值。
4. **零 LLVM 依賴的自舉多架構 AOT 編譯器**：直接發射 Mach-O（內建 ad-hoc 簽章）、ELF（PIE/RELRO/CET）、PE32+、XuOS `.xex`、`wasm32-wasi`、UEFI 與裸機 MCU ELF32（`thumbv7em`、`riscv32imac`、`xtensa-esp32`），獨立二進位典型僅約 32–50 KiB，支援 `--fast`、`-j N`、PGO 與 `--tensor-fusion`。
5. **一門語言貫穿軟硬體全端**：涵蓋 `$freestanding` + 25 個 `#core/*` 核心模組、C FFI（`xu cbind`）、`#simd` / `#tile` / `#tensor` + 多後端 GPU（`Metal`/`CUDA`/`Vulkan`）、純 Xu 後量子與國密密碼學（`ML-KEM`、`ML-DSA`、`BLAKE3`、`HPKE`、`SM2/3/4/9`）、原生桌面（`--desktop`）與行動（`--phone`）UI 及 XACP 協定。
6. **單二進位閉環開發工具鏈**：整合 `build`、`run`、`check`（`--diag-format=json`）、`test`、`debug`、`introspect`、`cbind`、`init`/`get`/`install`（MVS + `xu.lock` + `--frozen`）、`fmt`、`doc`、`map`、`doctor`、`native`、`xacp`、`lsp`、`setup` 與 `update`。

---

## ⚖️ 主流系統語言比較

| 維度 | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **記憶體模型與安全** | 手動 `malloc`/`free` *(UB/UAF 風險)* | 手動 + 顯式 `Allocator` *(執行期安全模式)* | 編譯期所有權 *(需顯式 `'a` 標註)* | 追蹤式 GC *(STW 停頓)* | **編譯期所有權 + 隱式借用推導 + `@obligation`** |
| **執行期與二進位體積** | 零執行期（~16–50 KiB） | 零隱式執行期（~50–500 KiB） | 極小執行期（~400+ KiB） | 較重 GC + 排程器（~2+ MiB） | **零 GC，精巧原生二進位（典型 ~32–50 KiB）** |
| **並行模型** | OS 執行緒 / 外部函式庫 | OS 執行緒 / 顯式 I/O | OS 執行緒 / `async` *(函式染色)* | 原生 Goroutine + Channel | **原生多核 M:N `xu` 協程 + `chan` + `xu.scope`** |
| **錯誤與控制流** | 錯誤碼 / 例外 | 錯誤聯合 (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **符號流 `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **編譯器與交叉編譯** | GCC / Clang + 外部 sysroot | 內建交叉編譯（LLVM + 自研） | LLVM + `rustup` | 內建交叉編譯（不含 CGo） | **自舉 AOT，零 LLVM，全目標後端開箱內建** |
| **泛型與編譯期計算** | 模板 / 巨集 | 一等 `comptime` | Trait + 過程巨集 | 泛型 | **單態化 `#T` 泛型 + `if const` / `for const` / `@fields(T)`** |
| **裸機與核心開發** | 原生支援（全域 unsafe） | 原生支援（freestanding） | `no_std`（生命週期負擔較重） | 不適合核心開發 | **原生 `$freestanding` + 25 個 `#core/*` + 隔離 `unsafe`** |
| **工具鏈與套件管理** | 分散（CMake/Make/Conan） | `zig build` + zon | 統一（`cargo`） | 統一（`go`） | **單二進位工具鏈 + MVS `xu.xun` / `xu.lock`** |
| **內建生態** | 極簡 libc/STL | 精簡標準庫 | 精簡標準庫 + crates.io | 豐富網路標準庫 | **豐富標準庫 + 後量子/國密 + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 全端實戰：以 Xu 建構的真實生態

| 專案 | 驗證範圍 |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | 純 Xu 獨立 x86_64 混合微核心作業系統，涵蓋 60 項硬體驗證的 XNU/Darwin + POSIX 子系統（SMP、VFS、TCP/IP、Mach IPC、`.xex` 載入器）。 |
| [**官方擴充套件 (`packages`)**](https://github.com/xulang-org/packages) | **55 個官方套件（`v1.63.0`）**：資料庫/快取/佇列驅動、OpenAI/Anthropic/Gemini、MCP/A2A/Agent/RAG/Guardrails/Eval、`voice_tts` 與多後端 GPU（`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`）。 |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU 優先的純 Xu 多媒體音視訊處理與廣播級播控引擎。 |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 純 Xu 2D/3D 遊戲引擎（`#gpu` + `#window`、PBR + CSM 陰影、3D 碰撞物理、GLB/OBJ/STL、原生編輯器）。 |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | 人類與 AI Agent 後量子端到端加密網路（`ristretto255` 環簽章、`X25519 + ML-KEM-768` PQ-TreeKEM、純 Xu TLS 1.3 + ACME v2）。 |
| [**跨語言基準 (`bench`)**](https://github.com/xulang-org/bench) | **161 項跨語言負載**（官網已公開 153 項六大 OS × 架構 CI 實測；Batch L 擴充至 161 項並引入原生 **Zig `0.17.1`** 六語言同台評測）。 |
| [**範例**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**官網**](https://github.com/xulang-org/xulang-org) | 可執行範例集（含本地 GGUF 大模型推理）、`xu-lsp` 編輯器整合與 [xulang.org](https://xulang.org) 線上演練場。 |

---

## 🚀 快速開始

- **線上免安裝**：[xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux 一行安裝**：`curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell**：`irm https://xulang.org/install.ps1 | iex`（或於 [Releases](https://github.com/xulang-org/xu/releases) 下載安裝程式）

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # 即時編譯執行
xu test .                                          # 執行 fn test_* 測試
xu build . -o hello_xu                             # 原生 AOT 最佳化編譯
xu build . --target linux-arm64 -o hello_arm64     # 零外部配置交叉編譯
xu build app/ --desktop -o MyApp                   # 跨平台原生桌面打包（可搭配 --xacp）
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu init --baremetal my_os && cd my_os && make qemu # 裸機作業系統核心腳手架
```

## 📚 文件、路線圖與社群

- **文件與規範**：[快速入門](https://xulang.org/zh/docs/start/) · [語法](https://xulang.org/zh/docs/lang/syntax/) · [記憶體模型](https://xulang.org/zh/docs/lang/memory/) · [並行](https://xulang.org/zh/docs/lang/concurrency/) · [CLI 與 XACP](https://xulang.org/zh/docs/cli/) · [API 參考](https://xulang.org/zh/api/) · [限制與現狀](https://xulang.org/zh/docs/status/)
- **政策與貢獻**：[版本說明](RELEASES.zh-CN.md) · [安全策略](SECURITY.md) · [穩定性策略](STABILITY.md) · [貢獻指南](CONTRIBUTING.md) · [MIT 授權條款](LICENSE)
