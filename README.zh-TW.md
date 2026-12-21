<p align="center">
  <a href="https://xulang.org/zh"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu 程式語言</h1>

<p align="center">
  <b>零 GC 系統級效能、推導式所有權與原生並行 —— 從裸機核心到 AI 與原生應用</b><br>
  <sub>自研多架構後端的自舉 AOT 系統程式語言 —— 無 LLVM 依賴、無垃圾回收器、無顯式生命週期標註地獄。</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <b>繁體中文</b> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
  <a href="https://xulang.org/zh"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/zh/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/zh/playground">🌐 <b>線上演練場（免安裝）</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/zh/benchmarks">⚡ <b>六平台跨語言基準看板</b></a> &nbsp;•&nbsp;
  <a href="#-快速上手">🚀 <b>30 秒快速上手</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.zh-CN.md">📋 <b>版本說明</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>下載安裝程式</b></a>
</p>

---

> **正式 SDK 下載**：[GitHub Releases](https://github.com/xulang-org/xu/releases) — 詳細更新日誌、平台支援邊界與遷移指南見 [版本說明 (Release Notes)](RELEASES.zh-CN.md)。

## ⚡ 一眼看懂 Xu

### 1. 結構化並行、零拷貝不相交視圖與符號化錯誤流

兼得編譯期借用安全與多核 M:N 並行 —— 沒有 GC 停頓、沒有鋪天蓋地的 `if err != nil`，也無須手寫生命週期參數：

```xu
@main
#errors

// 符號流控制：`<<` 返回，`>>` 拋錯；告別 `if err != nil` 樣板與 `unwrap()` 崩潰風險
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

### 2. 線性資源義務契約與不相交欄位借用

編譯期強制驗證租約、鎖與 FFI 控制代碼在每條控制流路徑上皆被顯式釋放（`@obligation` / 診斷 `XU024`），同時支援對同一結構體不同欄位並行可變借用：

```xu
@main

// 編譯期線性義務契約：遺漏 `.release()` 將在編譯期失敗 (XU024)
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
    // 路徑敏感不相交結構體欄位並行可變借用（無須生命週期標註）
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

> **記憶體與硬體契約**：一般業務程式碼採用推導式所有權（`&x` 共享、`$x`/`$&x` 獨占）與確定性作用域釋放，零 GC。僅最底層（作業系統核心、MMIO 驅動、C FFI）於顯式 `unsafe { ... }` 區塊內使用 `*raw T`、`volatile_read` / `volatile_write`、`@repr("C", align: N)`、`@repr("C", packed)` 與 `$freestanding`。詳見[記憶體模型指南](https://xulang.org/zh/docs/lang/memory/)。

---

## 🎯 為何選擇 Xu？六大核心能力

1. **零 GC 所有權，告別生命週期標註地獄**
   編譯期所有權與借用推導、512 進位路徑敏感不相交欄位借用、`Opt#&T` 引用載荷枚舉、非擁有 `split_mut`（`[$]T`）視圖、Perceus 啟發式切片原地複用（`opt_drop_reuse`）與編譯期 `@obligation` / `@acquire` / `@release` 線性契約。
2. **原生 M:N 多核並行與結構化作用域**
   跨 Linux、macOS 與 Windows（x64 與 ARM64）內建 M:N 排程器、呼叫圖有界 16 KiB 微協程、堆疊到堆疊零拷貝通道會合、詞法 `xu.scope` 借用與 `sync.Shared#T` 原子共享控制代碼。
3. **直覺清晰、無樣板的控制與錯誤流**
   `<<` 返回、`>>` 拋錯、`>>>` 傳播、`>>> (err) { ... }` 於呼叫點就地處理、`<-` 跳出、`->` 繼續、`<<<` 退出，並以 `${name}` 插值識別符同時保留裸 `$` 為字面量。
4. **零 LLVM 依賴的自舉多目標 AOT 編譯器**
   定點自舉編譯器直接發射原生機器碼至 Mach-O（內建 ad-hoc 簽章）、ELF（PIE/RELRO/CET）、PE32+（`.pdata`/`.xdata`）、XuOS `.xex`、`wasm32-wasi`、UEFI 與裸機 MCU ELF32（`thumbv7em`、`riscv32imac`、`xtensa-esp32`）。典型獨立原生二進位約 ~32–50 KiB，提供 `--fast` 快速建置、`-j N` 並行程式碼生成、PGO 與 `--tensor-fusion`。
5. **一門語言貫穿軟硬體全端**
   從 `$freestanding` + 25 個 `#core/*` OS/硬體模組（MMU、NVMe、AHCI、xHCI、VirtIO、GICv3、PSCI、SBI）與 C FFI（`xu cbind`），到 `#simd` / `#tile` / `#tensor` + 多後端 GPU（`Metal`、`CUDA`、`Vulkan`）、純 Xu 後量子與國密密碼學（`ML-KEM`、`ML-DSA`、`BLAKE3`、`HPKE`、`SM2/3/4/9`）、原生桌面（`--desktop`）與行動（`--phone`）UI 及 XACP 代理控制協定。
6. **單二進位閉環工具鏈**
   於同一統一工具鏈內整合 `build`、`run`、`check`（`--diag-format=json`）、`test`、`debug`（DWARF + LLDB/GDB）、`introspect`、`cbind`、`init` / `get` / `install`（MVS + `xu.lock` + `--frozen`）、`fmt`、`doc`、`map`、`doctor`、`native`、`xacp`、`lsp`、`setup` 與 `update`。

---

## ⚖️ 系統語言比較

| 維度 | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **記憶體模型與安全** | 手動 `malloc`/`free`<br>*(UB 與 UAF 風險)* | 手動 + 顯式 `Allocator`<br>*(執行期安全模式，無借用檢查器)* | 編譯期所有權<br>*(需顯式 `'a` 生命週期標註)* | 追蹤式 GC<br>*(STW 停頓與堆積開銷)* | **編譯期所有權 + 借用推導**<br>*(零 GC、`@obligation` 線性檢查、無 `'a` 語法)* |
| **執行期與二進位體積** | 零執行期（~16–50 KiB） | 無隱藏執行期（~50–500 KiB） | 極小執行期（~400+ KiB） | 較重 GC + 排程器（~2+ MiB） | **零 GC，精巧原生二進位（典型 ~32–50 KiB）** |
| **並行模型** | OS 執行緒 / 函式庫 | OS 執行緒 / 顯式 I/O | OS 執行緒 / `async` 執行期 *(函式染色)* | 原生 Goroutine + Channel | **原生 M:N `xu` 協程 + `chan` + `xu.scope`** |
| **錯誤與控制流** | 錯誤碼 / 例外 | 錯誤聯合 (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **符號流 `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **編譯器與交叉建置** | GCC / Clang + 外部 sysroot | 內建交叉編譯（LLVM + 自舉） | LLVM + 目標工具鏈 (`rustup`) | 內建交叉編譯（不含 CGo） | **自舉 AOT，零 LLVM，全目標內建** |
| **泛型與編譯期計算** | 模板 / 巨集 | 一等 `comptime` | Trait + 過程巨集 | 泛型（無特化） | **單態化 `#T` 泛型 + `if const` / `for const` / `@fields(T)`** |
| **裸機與核心開發** | 原生（全域 unsafe） | 原生（freestanding + `@asm`） | `no_std`（生命週期/unsafe 較重） | 不適合核心開發 | **原生 `$freestanding` + 25 個 `#core/*` 模組 + 隔離 `unsafe`** |
| **工具鏈與套件** | 分散（CMake/Make/Conan） | `zig build` + zon 套件 | 統一（`cargo`） | 統一（`go`） | **單二進位工具鏈 + MVS `xu.xun` / `xu.lock`** |
| **開箱即用生態** | 極簡 libc/STL | 精簡標準庫 | 極簡 std + crates.io | 豐富網路標準庫 | **豐富標準庫 + PQC/SM 密碼 + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 實戰驗證：以 Xu 建構的真實系統

今日使用 Xu 實際工程化並持續演進的系統與生態儲存庫：

| 專案 | 實證範圍 |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | 純 Xu 獨立 x86_64 混合微核心作業系統，具備 60 項硬體驗證的 XNU/Darwin + POSIX 子系統（SMP、VFS、TCP/IP、Mach IPC、`.xex` 載入器）。 |
| [**官方擴充套件 (`packages`)**](https://github.com/xulang-org/packages) | **55 個官方套件（`v1.63.1`）**：MySQL、PostgreSQL、純 Xu `dlopen` SQLite、Redis、Kafka、S3、OpenAI/Anthropic/Gemini、MCP、A2A、Agent、RAG、Guardrails、Eval、`voice_tts` 與多後端 GPU（`gpu`、`metal`、`llm_metal`、`cuda_native`、`vulkan_native`）。 |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU 優先的純 Xu 多媒體音視訊處理與廣播級播控引擎。 |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 純 Xu 2D/3D 遊戲引擎（`#gpu` + `#window`、PBR + CSM 陰影、3D 碰撞物理、GLB/OBJ/STL、原生編輯器）。 |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | 聯邦式人類 + AI Agent 後量子端到端加密網路（`ristretto255` 環簽章、混合 `X25519 + ML-KEM-768` PQ-TreeKEM、純 Xu TLS 1.3 + ACME v2）。 |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 項跨語言工作負載**（Xu 零失敗），跨六大 OS × 架構 CI 平台對比 C（Clang）、Rust（`rustc`）與 Go 實測（例如 `macos-arm64` 全套幾何均值：`1.00x` C、`0.92x` Rust、`0.59x` Go）。 |
| [**範例**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**官網**](https://github.com/xulang-org/xulang-org) | 可執行範例集（含本地 GGUF 大模型推理）、`xu-lsp` 編輯器整合與位於 [xulang.org](https://xulang.org) 的瀏覽器 WebAssembly 演練場。 |

---

## 🚀 快速上手

### 1. 免安裝即時瀏覽器演練場

直接在 **[xulang.org 線上演練場](https://xulang.org/zh/playground/)** 體驗 Xu。WebAssembly 沙箱執行 Xu 的子集（型別、控制流、結構體、借用診斷、協作式通道與畫布 UI 範例）；多核執行緒、原生網路、C FFI、GPU 與桌面應用請使用原生 SDK。

### 2. 安裝原生 SDK

- **macOS / Linux**：
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows（PowerShell 或圖形精靈）**：
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  或前往 [GitHub Releases](https://github.com/xulang-org/xu/releases) 下載 `xu-setup-windows-x64.exe`（自繪 GUI 精靈）或 `xu-setup-windows-arm64.exe`（`--yes`）。

### 3. 30 秒內建置、執行、測試與交叉編譯

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # 立即編譯並執行
xu test .                                          # 執行 fn test_* 測試套件
xu build . -o hello_xu                             # 最佳化原生 AOT 執行檔
xu build . --target linux-arm64 -o hello_arm64     # 免外部設定交叉編譯
xu build . --target wasm32-wasi -o hello.wasm      # WebAssembly WASI 目標
```

### 4. 桌面、行動與裸機目標

```bash
# 原生桌面封裝（macOS .app、Windows .exe、Linux ELF；可搭配 --xacp）
xu build app/ --desktop -o MyApp

# 行動專案（iOS 實機/模擬器與 Android ARM64；--phone-profile ui|game）
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# 獨立裸機 OS 核心鷹架（約 2 KiB ELF 映像檔，QEMU 就緒）
xu init --baremetal my_os && cd my_os && make qemu
```

詳見 [CLI 參考](https://xulang.org/zh/docs/cli/)、[桌面 UI 指南](https://xulang.org/zh/docs/ui/)、[行動應用指南](src/ui/host/phone/README.md) 與 [OS 與裸機指南](https://xulang.org/zh/docs/os/)。

---

## 🗺️ 發展藍圖

基線：已發布的 SDK 版本。各目標平台精確邊界請見 [限制與現狀](https://xulang.org/zh/docs/status/)。

- [x] **零 LLVM 自舉原生 AOT 編譯器**：定點自舉，直接發射 ARM64、x86-64、LoongArch64、RISC-V 64、XuOS `.xex`、WASI、UEFI 與 MCU ELF32（`thumbv7em`、`riscv32imac`、`xtensa-esp32`）
- [x] **精確所有權、借用與線性義務**：512 進位路徑敏感欄位借用、`Opt#&T` 引用枚舉、`split_mut`（`[$]T`）、`opt_drop_reuse`、`@obligation` / `@acquire` / `@release` 契約與 `XU_DEBUG_FREE` 配置器驗證
- [x] **多核 M:N 並行與結構化作用域**：Linux / macOS / Windows 預設 M:N 排程器、16 KiB 有界堆疊微協程、零拷貝會合通道、`xu.scope` 與 `sync.Shared#T`
- [x] **編譯器與最佳化器管線**：`--fast` 開發模式、`-j N` 並行程式碼生成、PGO、貪心暫存器配置、NEON/AVX2 向量化、`--tensor-fusion`、跳躍表與離線 Z3 MIR 等價檢查
- [x] **獨立 OS 與硬體基底**：`$freestanding`、25 個 `#core/*` 模組（MMU、NVMe、AHCI、xHCI、VirtIO、GICv3/PSCI/SBI）、`@interrupt`、`@repr("C")`、行內 `asm!` 與 `xu init --baremetal`
- [x] **現代與後量子密碼學**：純 Xu `ML-KEM`、`ML-DSA`、`HPKE`、`BLAKE3`、`ristretto255`、`ring`、`X25519`、`Ed25519`、TLS 1.3 與 `SM2/SM3/SM4/SM9/ZUC/GMTLS`
- [x] **原生 UI、GPU、AI 與 XACP**：桌面（`--desktop`）、行動（`--phone`）、`#gpu`/`#window`、`#simd`/`#tile`/`#tensor`、55 個官方套件（`v1.63.1`）與 XACP 代理控制
- [x] **開發工具與基準測試**：`xu debug`（DWARF + LLDB/GDB）、`xu introspect` + `xu-lsp 0.4.0`、`--diag-format=json`、`xu cbind`、可重現 MVS 套件，以及對比 C（Clang）、Rust（`rustc`）與 Go 的 161 項工作負載六平台跨語言基準測試
- [ ] **完整目標機執行期驗證**：擴大六大託管 OS × 架構目標以及交叉編譯 LoongArch64、RISC-V 與 MCU 開發板的實機測試矩陣
- [ ] **公開套件登錄庫與 Witness 服務**：託管公開 `XUPROXY` / `XUSUMDB` 服務與獨立透明度見證節點（用戶端驗證已實作）

---

## 📚 文件與治理政策

- **文件與教學**：[快速入門](https://xulang.org/zh/docs/start/) · [語法規範](https://xulang.org/zh/docs/lang/syntax/) · [記憶體模型](https://xulang.org/zh/docs/lang/memory/) · [並行模型](https://xulang.org/zh/docs/lang/concurrency/) · [CLI 與 XACP](https://xulang.org/zh/docs/cli/) · [API 參考](https://xulang.org/zh/api/) · [原生 FFI](https://xulang.org/zh/docs/native/)
- **專案治理**：[版本說明](RELEASES.zh-CN.md) · [安全策略 (`XU-CT-CONTRACT v1`)](SECURITY.md) · [穩定性與 SemVer 策略](STABILITY.md) · [參與貢獻](CONTRIBUTING.md)
- **效能基準**：[六平台即時基準看板](https://xulang.org/zh/benchmarks) · [基準套件原始碼](https://github.com/xulang-org/bench)

## 📖 參考文獻與致謝

Xu 的自舉編譯器、所有權與借用檢查器、MIR 最佳化器、暫存器分配器、M:N 並發執行期、密碼學套件、壓縮與數值基礎函式庫以及張量/分塊（Tile）核心建立在數十年基礎研究與開放標準之上。完整論文、技術規範與致謝清單請見 [REFERENCES.md](REFERENCES.md)（每次正式發布前強制核對並更新）。

## 🤝 社群與授權

- ⭐ **為 [xulang-org/xu](https://github.com/xulang-org/xu) 點亮 Star**，追蹤版本發布與編譯器里程碑。
- 💬 **回報問題或提出構想**，請前往 [GitHub Issues](https://github.com/xulang-org/xu/issues)。
- 🛠️ **參與貢獻**：Fork 本儲存庫、從 `dev` 建立分支，並依 [CONTRIBUTING.md](CONTRIBUTING.md) 提交 Pull Request。

採用 [Xu Commercial License 1.0](LICENSE) 商業授權協議（個人學習、非商業與評估用途免費；任何商業、企業、生產環境使用及 AI/ML 訓練與資料探勘均需取得書面商業授權，詳見 [xulang.org](https://xulang.org)）。
