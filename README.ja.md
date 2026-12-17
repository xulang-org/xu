<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu プログラミング言語</h1>

<p align="center">
  <b>ゼロ GC のシステム性能、推論ベース所有権、ネイティブ並行性 —— ベアメタルカーネルから AI・ネイティブアプリまで</b><br>
  <sub>独自マルチアーキテクチャバックエンドを備えるセルフホスト AOT システム言語 —— LLVM 非依存、GC なし、煩雑なライフタイム注釈なし。</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <b>日本語</b> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>オンライン Playground（インストール不要）</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>6 プラットフォームベンチマーク看板</b></a> &nbsp;•&nbsp;
  <a href="#-クイックスタート">🚀 <b>30 秒クイックスタート</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>リリースノート</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>インストーラをダウンロード</b></a>
</p>

---

> **公式 SDK ダウンロード**：[GitHub Releases](https://github.com/xulang-org/xu/releases) — 変更履歴、プラットフォーム対応範囲、移行ガイドは [リリースノート](RELEASES.md) をご覧ください。

## ⚡ ひと目でわかる Xu

### 1. 構造化並行性・ゼロコピー分割ビュー・記号エラーフロー

GC、`if err != nil` の羅列、明示的ライフタイムパラメータなしでコンパイル時借用安全性と M:N マルチコア並列処理を実現します：

```xu
@main
#errors

// 記号フロー: `<<` は return、`>>` はエラー送出；`if err != nil` や `unwrap()` パニック不要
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
    // 構造化並行性 + ゼロコピー排他可変ビュー（ゼロ GC）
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

### 2. 線形リソース契約と非重複フィールド借用

すべての制御フロー経路でリース・ロック・FFI ハンドルが解放されることをコンパイル時に強制し（`@obligation` / 診断 `XU024`）、同時に同一構造体の非重複サブフィールドを並行借用できます：

```xu
@main

// コンパイル時線形義務: `.release()` を忘れるとコンパイル失敗 (XU024)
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
    // 経路感応の非重複構造体フィールド可変借用（ライフタイム注釈不要）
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

> **メモリとハードウェアの契約**：通常のコードは推論ベース所有権（`&x` 共有、`$x`/`$&x` 排他）と決定的なスコープ破棄を用い、GC はありません。最下層（OS カーネル、MMIO ドライバ、C FFI）のみが明示的な `unsafe { ... }` ブロック内で `*raw T`、`volatile_read` / `volatile_write`、`@repr("C", align: N)`、`@repr("C", packed)`、`$freestanding` を使用します。詳細は[メモリモデルガイド](https://xulang.org/docs/lang/memory/)を参照してください。

---

## 🎯 なぜ Xu なのか？6 つのコア能力

1. **ライフタイム注釈地獄のないゼロ GC 所有権**
   コンパイル時所有権・借用推論、512 進経路感応非重複フィールド借用、`Opt#&T` 参照ペイロード列挙型、非所有 `split_mut`（`[$]T`）ビュー、Perceus 着想の drop 駆動スライス再利用（`opt_drop_reuse`）、コンパイル時 `@obligation` / `@acquire` / `@release` 線形契約。
2. **ネイティブ M:N マルチコア並行性と構造化スコープ**
   Linux・macOS・Windows（x64 / ARM64）標準の M:N スケジューラ、コールグラフ有界の 16 KiB マイクロコルーチン、スタック間ゼロコピーチャネルランデブー、レキシカル `xu.scope` 借用、`sync.Shared#T` アトミック共有ハンドル。
3. **明快でボイラープレートのない制御・エラーフロー**
   `<<` で返却、`>>` で送出、`>>>` で伝播、`>>> (err) { ... }` で呼び出し元処理、`<-` で break、`->` で continue、`<<<` で終了、`${name}` で識別子補間しつつ単独の `$` はリテラルとして保持します。
4. **セルフホスト・マルチターゲット AOT コンパイラ（LLVM 非依存）**
   Mach-O（ad-hoc 署名内蔵）、ELF（PIE/RELRO/CET）、PE32+（`.pdata`/`.xdata`）、XuOS `.xex`、`wasm32-wasi`、UEFI、ベアメタル MCU ELF32（`thumbv7em`、`riscv32imac`、`xtensa-esp32`）へ直接ネイティブ機械語を出力する不動点セルフホストコンパイラ。標準的な独立ネイティブバイナリは約 32–50 KiB で、`--fast` 開発ビルド、`-j N` 並列コード生成、PGO、`--tensor-fusion` を備えます。
5. **1 つの言語でフルスタックをカバー**
   `$freestanding` + 25 個の `#core/*` OS/ハードウェアモジュール（MMU、NVMe、AHCI、xHCI、VirtIO、GICv3、PSCI、SBI）や C FFI（`xu cbind`）から、`#simd` / `#tile` / `#tensor` + マルチバックエンド GPU（`Metal`、`CUDA`、`Vulkan`）、純 Xu 製耐量子・国密暗号（`ML-KEM`、`ML-DSA`、`BLAKE3`、`HPKE`、`SM2/3/4/9`）、ネイティブデスクトップ（`--desktop`）& モバイル（`--phone`）UI、XACP エージェント制御プロトコルまで網羅。
6. **単一バイナリの閉ループツールチェーン**
   `build`、`run`、`check`（`--diag-format=json`）、`test`、`debug`（DWARF + LLDB/GDB）、`introspect`、`cbind`、`init` / `get` / `install`（MVS + `xu.lock` + `--frozen`）、`fmt`、`doc`、`map`、`doctor`、`native`、`xacp`、`lsp`、`setup`、`update` を 1 つの統合ツールチェーンに集約。

---

## ⚖️ システム言語比較

| 観点 | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **メモリモデルと安全性** | 手動 `malloc`/`free`<br>*(UB・UAF のリスク)* | 手動 + 明示的 `Allocator`<br>*(実行時安全モード、借用チェッカーなし)* | コンパイル時所有権<br>*(明示的 `'a` ライフタイム注釈)* | トレース式 GC<br>*(STW 停止とヒープ負荷)* | **コンパイル時所有権 + 借用推論**<br>*(ゼロ GC、`@obligation` 線形検査、`'a` 構文不要)* |
| **ランタイムとバイナリ** | ゼロ (~16–50 KiB) | 隠れランタイムなし (~50–500 KiB) | 最小 (~400+ KiB) | 重い GC + スケジューラ (~2+ MiB) | **ゼロ GC・超小型ネイティブ（代表値 ~32–50 KiB）** |
| **並行モデル** | OS スレッド / ライブラリ | OS スレッド / 明示的 I/O | OS スレッド / `async` *(関数色分け)* | ネイティブ Goroutine + Channel | **ネイティブ M:N `xu` コルーチン + `chan` + `xu.scope`** |
| **エラー・制御フロー** | エラーコード / 例外 | エラー共用体 (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **記号フロー `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **コンパイラ・クロスビルド** | GCC / Clang + 外部 sysroot | クロスコンパイル内蔵 (LLVM + セルフホスト) | LLVM + ターゲットツールチェーン (`rustup`) | クロスコンパイル内蔵 (CGo 除く) | **セルフホスト AOT・LLVM 非依存・全ターゲット内蔵** |
| **ジェネリクス・Comptime** | テンプレート / マクロ | 第一級 `comptime` | Trait + 手続きマクロ | ジェネリクス (特殊化なし) | **単相化 `#T` + `if const` / `for const` / `@fields(T)`** |
| **ベアメタル・カーネル** | ネイティブ (全体 unsafe) | ネイティブ (`freestanding` + `@asm`) | `no_std` (重いライフタイム/unsafe) | カーネル向けではない | **ネイティブ `$freestanding` + 25 `#core/*` + 局所 `unsafe`** |
| **ツールチェーン・パッケージ** | 分散 (CMake/Make/Conan) | `zig build` + zon | 統合 (`cargo`) | 統合 (`go`) | **単一バイナリツールチェーン + MVS `xu.xun` / `xu.lock`** |
| **標準・同梱エコシステム** | 最小 libc/STL | 精選標準ライブラリ | 最小 std + crates.io | 豊富なネットワーク標準ライブラリ | **豊富な標準ライブラリ + PQC/SM 暗号 + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 実戦での実証：Xu で構築されたプロジェクト

現在 Xu で開発・運用されている実システムとエコシステムリポジトリ：

| プロジェクト | 実証内容 |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | 実機検証済みの 60 の XNU/Darwin + POSIX サブシステム（SMP、VFS、TCP/IP、Mach IPC、`.xex` ローダ）を備えた純 Xu フリースタンディング x86_64 ハイブリッドマイクロカーネル。 |
| [**公式パッケージ (`packages`)**](https://github.com/xulang-org/packages) | **55 個の公式パッケージ（`v1.63.1`）**：MySQL、PostgreSQL、純 Xu `dlopen` SQLite、Redis、Kafka、S3、OpenAI/Anthropic/Gemini、MCP、A2A、Agent、RAG、Guardrails、Eval、`voice_tts`、マルチバックエンド GPU（`gpu`、`metal`、`llm_metal`、`cuda_native`、`vulkan_native`）。 |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU ファーストの純 Xu マルチメディア・音声/映像処理・放送エンジン。 |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 純 Xu 2D/3D ゲームエンジン（`#gpu` + `#window`、PBR + CSM シャドウ、3D 衝突・物理、GLB/OBJ/STL、ネイティブエディタ）。 |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | 人間 + AI エージェント向け連合型耐量子 E2EE ネットワーク（`ristretto255` リング署名、ハイブリッド `X25519 + ML-KEM-768` PQ-TreeKEM、純 Xu TLS 1.3 + ACME v2）。 |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 種のクロス言語ワークロード**（Xu 失敗 0 件）を 6 つの OS × Arch CI プラットフォーム上で C（Clang）、Rust（`rustc`）、Go と比較計測 —— `macos-arm64` フルスイート幾何平均で C 比 `1.00x`、Rust 比 `0.92x`、Go 比 `0.59x`。 |
| [**サンプル集**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**公式サイト**](https://github.com/xulang-org/xulang-org) | 実行可能なサンプル集（ローカル GGUF LLM 推論を含む）、`xu-lsp` エディタ連携、[xulang.org](https://xulang.org) のブラウザ WebAssembly Playground。 |

---

## 🚀 クイックスタート

### 1. インストール不要のブラウザ Playground

**[xulang.org オンライン Playground](https://xulang.org/playground/)** で今すぐ Xu を試せます。WebAssembly サンドボックスは Xu のサブセット（型、制御フロー、構造体、借用診断、協調チャネル、Canvas UI デモ）を実行します。マルチコア・スレッド、ネイティブネットワーク、C FFI、GPU、デスクトップアプリはネイティブ SDK をご利用ください。

### 2. ネイティブ SDK のインストール

- **macOS / Linux**：
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows（PowerShell または GUI ウィザード）**：
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  または [GitHub Releases](https://github.com/xulang-org/xu/releases) から `xu-setup-windows-x64.exe`（自己描画 GUI ウィザード）または `xu-setup-windows-arm64.exe`（`--yes`）をダウンロードしてください。

### 3. 30 秒でビルド・実行・テスト・クロスコンパイル

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # 即座にコンパイルして実行
xu test .                                          # fn test_* テストスイートを実行
xu build . -o hello_xu                             # 最適化されたネイティブ AOT 実行ファイル
xu build . --target linux-arm64 -o hello_arm64     # 追加設定不要のクロスコンパイル
xu build . --target wasm32-wasi -o hello.wasm      # WebAssembly WASI ターゲット
```

### 4. デスクトップ・モバイル・ベアメタルターゲット

```bash
# ネイティブデスクトップバンドル（macOS .app、Windows .exe、Linux ELF；--xacp と併用可）
xu build app/ --desktop -o MyApp

# モバイルプロジェクト（iOS 実機/シミュレータ & Android ARM64；--phone-profile ui|game）
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# フリースタンディング・ベアメタル OS カーネルひな形（約 2 KiB ELF イメージ、QEMU 対応）
xu init --baremetal my_os && cd my_os && make qemu
```

詳細は [CLI リファレンス](https://xulang.org/docs/cli/)、[デスクトップ UI ガイド](https://xulang.org/docs/ui/)、[モバイルガイド](src/ui/host/phone/README.md)、[OS & ベアメタルガイド](https://xulang.org/docs/os/)をご覧ください。

---

## 🗺️ ロードマップ

基準：公開済み SDK リリース。プラットフォームごとの正確な境界は [ステータスと制限事項](https://xulang.org/docs/status/) をご参照ください。

- [x] **セルフホスト・ネイティブ AOT コンパイラ（LLVM 非依存）**：ARM64、x86-64、LoongArch64、RISC-V 64、XuOS `.xex`、WASI、UEFI、MCU ELF32（`thumbv7em`、`riscv32imac`、`xtensa-esp32`）へ出力する不動点セルフホスト
- [x] **精密所有権・借用・線形義務**：512 進経路感応フィールド借用、`Opt#&T` 参照列挙型、`split_mut`（`[$]T`）、`opt_drop_reuse`、`@obligation` / `@acquire` / `@release` 契約、`XU_DEBUG_FREE` アロケータ検証
- [x] **マルチコア M:N 並行性と構造化スコープ**：Linux / macOS / Windows 標準の M:N スケジューラ、16 KiB 有界スタック微コルーチン、ゼロコピーランデブーチャネル、`xu.scope`、`sync.Shared#T`
- [x] **コンパイラと最適化パイプライン**：`--fast` 開発モード、`-j N` 並列コード生成、PGO、貪欲レジスタ割り当て、NEON/AVX2 ベクトル化、`--tensor-fusion`、ジャンプテーブル、オフライン Z3 MIR 等価性検査
- [x] **フリースタンディング OS とハードウェア基盤**：`$freestanding`、25 個の `#core/*` モジュール（MMU、NVMe、AHCI、xHCI、VirtIO、GICv3/PSCI/SBI）、`@interrupt`、`@repr("C")`、インライン `asm!`、`xu init --baremetal`
- [x] **現代暗号・耐量子暗号**：純 Xu 製 `ML-KEM`、`ML-DSA`、`HPKE`、`BLAKE3`、`ristretto255`、`ring`、`X25519`、`Ed25519`、TLS 1.3、`SM2/SM3/SM4/SM9/ZUC/GMTLS`
- [x] **ネイティブ UI・GPU・AI・XACP**：Desktop（`--desktop`）、Mobile（`--phone`）、`#gpu`/`#window`、`#simd`/`#tile`/`#tensor`、55 個の公式パッケージ（`v1.63.1`）、XACP エージェント制御
- [x] **開発者ツールとベンチマーク**：`xu debug`（DWARF + LLDB/GDB）、`xu introspect` + `xu-lsp 0.4.0`、`--diag-format=json`、`xu cbind`、再現可能な MVS パッケージ、C（Clang）・Rust（`rustc`）・Go に対する 161 ワークロード・6 プラットフォーム横断ベンチマーク
- [ ] **ターゲット実機ランタイム検証の完遂**：ホスト対象 6 つの OS × Arch 全ターゲットおよびクロスビルドされた LoongArch64・RISC-V・MCU ボードでの実機テストマトリックス拡大
- [ ] **公開パッケージレジストリ & Witness サービス**：公開 `XUPROXY` / `XUSUMDB` サービスおよび独立透明性 Witness のホスティング（クライアント検証は実装済み）

---

## 📚 ドキュメントとポリシー

- **ドキュメントとチュートリアル**：[はじめに](https://xulang.org/docs/start/) · [構文](https://xulang.org/docs/lang/syntax/) · [メモリモデル](https://xulang.org/docs/lang/memory/) · [並行性](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [API リファレンス](https://xulang.org/api/) · [ネイティブ FFI](https://xulang.org/docs/native/)
- **プロジェクトガバナンス**：[リリースノート](RELEASES.md) · [セキュリティポリシー (`XU-CT-CONTRACT v1`)](SECURITY.md) · [安定性・SemVer ポリシー](STABILITY.md) · [コントリビュートガイド](CONTRIBUTING.md)
- **ベンチマーク**：[ライブ 6 プラットフォームダッシュボード](https://xulang.org/benchmarks) · [ベンチマークスイートソース](https://github.com/xulang-org/bench)

## 📖 参考文献と謝辞

Xu のセルフホストコンパイラ、所有権・借用チェッカ、MIR 最適化器、レジスタ割り当て器、M:N ランタイム、暗号スイート、圧縮・数値計算ライブラリ、およびテンソル／タイルカーネルは、プログラミング言語、コンパイラ、システム、暗号学、アルゴリズム、機械学習における数十年の先駆的研究の上に築かれています。以下の論文・仕様・技術報告書の著者、ならびに研究・標準化コミュニティ（ACM PLDI / POPL / OOPSLA / SOSP / EuroSys / TOPLAS、IEEE CGO / MICRO / EuroS&P / TC、IACR、IETF、NIST、NeurIPS、ICLR ほか）に深く感謝いたします。また以下の学術文献に加え、Xu の設計と実装は [Rust RFCs](https://rust-lang.github.io/rfcs/)（所有権/NLL）、[Go Runtime & MVS](https://research.swtch.com/vgo) 設計、および [Abseil SwissTables](https://abseil.io/about/design/swisstables) からも多くを学んでいます。

### コンパイラフロントエンド・所有権と借用解析

- **非レキシカルライフタイムと二段階借用（NLL & Two-Phase Borrows）**：Niko Matsakis et al. (Rust RFC 2094 / RFC 2025), [*Non-Lexical Lifetimes*](https://rust-lang.github.io/rfcs/2094-nll.html) & [*Nested Method Calls*](https://rust-lang.github.io/rfcs/2025-nested-method-calls.html) — `src/xu/borrow/borrow.xu`、`src/xu/borrow/borrow_stmt.xu`、`src/xu/checker/fn_check.xu` に実装。
- **抽象解釈の不動点と Place Capability Graphs（PCG）**：Patrick Cousot & Radhia Cousot (ACM POPL 1977), [*Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*](https://doi.org/10.1145/512950.512973)；Zachary Grannan, Aurel Bílá, Jonáš Fiala, Jasper Geer, João Pereira de Medeiros, Peter Müller, Alexander J. Summers (ACM OOPSLA 2025), [*Place Capability Graphs: A General-Purpose Model of Rust's Ownership and Borrowing Guarantees*](https://doi.org/10.1145/3763122)（[arXiv:2503.21691](https://arxiv.org/abs/2503.21691)） — `src/xu/borrow/path.xu` と `src/xu/borrow/loop.xu` の非交差フィールドパス射影および Kleene ループ借用不動点、ならびに `src/xu/checker/scope_move.xu`、`src/xu/checker/const_generic.xu`、`src/xu/opt/opt_layout.xu` の線形 `@obligation` 型とコンパイル時定数ジェネリクスに実装。

### MIR 最適化・ベクトル化・レジスタ割り当て

- **支配木（Dominator Tree）構築**：Keith D. Cooper, Timothy J. Harvey, Ken Kennedy (Rice University / SPE 2001), [*A Simple, Fast Dominance Algorithm*](https://hdl.handle.net/1911/96345) — `src/xu/opt/analysis.xu` に実装。
- **定数整数除算の強度削減と相関ジャンプスレッディング**：Torbjörn Granlund & Peter L. Montgomery (ACM PLDI 1994), [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/178243.178249)；Rastislav Bodík, Rajiv Gupta, Mary Lou Soffa (ACM PLDI 1997), [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929) — `src/xu/opt/opt_divc.xu` と `src/xu/opt/opt_jump_thread.xu` に実装。
- **スーパーワード並列性（SLP）と Look-Ahead SLP**：Samuel Larsen & Saman Amarasinghe (ACM PLDI 2000), [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320)；Vasileios Porpodas, Rodrigo C. O. Rocha, Luís F. W. Góes (IEEE/ACM CGO 2018), [*Look-Ahead SLP: Auto-vectorization in the Presence of Commutative Operations*](https://doi.org/10.1145/3168807) — `src/xu/opt/opt_slp.xu`、`src/xu/opt/opt_slp_la.xu`、および `src/xu/opt/opt_loop_vec.xu` の述語付き SIMD ループ自動ベクトル化に実装。
- **ドロップ誘導型インプレースメモリ再利用（Perceus）**：Alex Reinking, Ningning Xie, Leonardo de Moura, Daan Leijen (ACM PLDI 2021), [*Perceus: Garbage Free Reference Counting with Reuse*](https://doi.org/10.1145/3453483.3454032) — `src/xu/opt/opt_drop_reuse.xu` の所有権破棄から再利用へのローワリングに実装。
- **静的ブランチ予測と Ext-TSP 基本ブロック配置**：Youfeng Wu & James R. Larus (IEEE/ACM MICRO 1994), [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725)；Andy Newell & Sergey Pupyrev (IEEE Transactions on Computers, 2020), [*Improved Basic Block Reordering*](https://doi.org/10.1109/TC.2020.2982888) — `src/xu/opt/opt_cfg.xu` に実装。
- **リニアスキャンおよび単一パス高速レジスタ割り当て**：Massimiliano Poletto & Vivek Sarkar (ACM TOPLAS, 1999), [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250)；Christian Wimmer & Michael Franz (IEEE/ACM CGO 2010), [*Linear Scan Register Allocation on SSA Form*](https://doi.org/10.1145/1772954.1772979)；Tobias Schwarz, Tobias Kamm, Alexis Engelke (2025), [*TPDE: A Fast Adaptable Compiler Back-End Framework*](https://arxiv.org/abs/2505.22610) — `src/xu/codegen/regalloc.xu`、`src/xu/codegen/regalloc_fast.xu`、および `src/xu/codegen/wasm_opt.xu` の WASM ローカル変数彩色に実装。
- **透明性ログと検証可能なチェックサムデータベース**：IETF [*RFC 6962 (Certificate Transparency)*](https://www.rfc-editor.org/rfc/rfc6962) — `src/internal/sumdb/mod.xu` と `src/xu/driver/dep_sumdb.xu` の Merkle 透明性ログクライアント検証に実装。

### ランタイム・並行性・メモリ・ハッシュ

- **M:N 並行性・ロックフリー MPMC チャネル・オープンアドレスマップ**：C. A. R. Hoare (CACM, 1978), [*Communicating Sequential Processes*](https://doi.org/10.1145/359576.359585)；Dmitry Vyukov (2010), [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue)；Matt Kulukundis (CppCon 2017 / Abseil), [*SwissTable*](https://abseil.io/about/design/swisstables) — `src/runtime/core/sched.xu`、`src/runtime/core/chan.xu`、`src/runtime/core/map.xu` に実装。
- **分離適合（Segregated-Fit）およびバディアロケータ**：Kenneth C. Knowlton (CACM, 1965), [*A Fast Storage Allocator*](https://doi.org/10.1145/365628.365655) — `src/runtime/core/core.xu` と `src/core/alloc/mod.xu` に実装。
- **Slicing-by-8 CRC と高速非暗号ハッシュ**：Michael E. Kounavis & Frank L. Berry (IEEE ISCC 2005 / IEEE TC 2008), [*A Systematic Approach to Building High Performance Software-Based CRC Generators*](https://doi.org/10.1109/TC.2008.158) — `src/hash/crc32/mod.xu`、`src/hash/crc64/mod.xu`、および `src/hash/xxhash/mod.xu` の XXHash/XXH3 に実装。

### 現代・耐量子暗号およびネットワークプロトコル

- **耐量子格子暗号とハイブリッド KEM**：NIST [*FIPS 203 (ML-KEM)*](https://doi.org/10.6028/NIST.FIPS.203)、NIST [*FIPS 204 (ML-DSA)*](https://doi.org/10.6028/NIST.FIPS.204)、および Manuel Barbosa, Deirdre Connolly, João Diogo Duarte, Aaron Kaiser, Peter Schwabe, Karolin Varner, Bas Westerbaan (IACR ePrint 2024/039), [*X-Wing: The Hybrid KEM You've Been Looking For*](https://eprint.iacr.org/2024/039) — `src/crypto/mlkem/mod.xu`、`src/crypto/mldsa/mod.xu`、`src/crypto/kem/mod.xu` に実装。
- **楕円曲線・Ristretto255・ペアリング・リング署名**：Daniel J. Bernstein (PKC 2006), [*Curve25519: New Diffie-Hellman Speed Records*](https://doi.org/10.1007/11745853_14)；Daniel J. Bernstein et al. (CHES 2011), [*High-speed high-security signatures*](https://doi.org/10.1007/978-3-642-23951-9_9)；Daniel J. Bernstein, Mike Hamburg, Anna Krasnova, Tanja Lange (ACM CCS 2013), [*Elligator: Elliptic-curve points indistinguishable from uniform random strings*](https://doi.org/10.1145/2508859.2516734)；Mike Hamburg (IACR ePrint 2015/625), [*Ed448-Goldilocks, a new elliptic curve*](https://eprint.iacr.org/2015/625)；IETF [*RFC 7748*](https://www.rfc-editor.org/rfc/rfc7748)、[*RFC 8032*](https://www.rfc-editor.org/rfc/rfc8032)、[*RFC 9496 (Ristretto255)*](https://www.rfc-editor.org/rfc/rfc9496)；Paulo S. L. M. Barreto & Michael Naehrig (SAC 2005), [*Pairing-Friendly Elliptic Curves of Prime Order*](https://doi.org/10.1007/11693383_22)；Frederik Vercauteren (IEEE TIT, 2010), [*Optimal Pairings*](https://doi.org/10.1109/TIT.2009.2034912)；Joseph K. Liu, Victor K. Wei, Duncan S. Wong (ACISP 2004), [*Linkable Spontaneous Anonymous Group Signature*](https://doi.org/10.1007/978-3-540-27800-9_28) — `src/crypto/ed25519/mod.xu`、`src/crypto/ed448/mod.xu`、`src/crypto/ecdh/mod.xu`、`src/crypto/ristretto255/mod.xu`、`src/crypto/sm9/pairing.xu`、`src/crypto/ring/mod.xu` に実装。
- **共通鍵暗号・ハッシュ・メモリハード KDF・トランスポートセキュリティ**：NIST [*FIPS 197 (AES)*](https://doi.org/10.6028/NIST.FIPS.197)、NIST [*FIPS 202 (SHA-3 / Keccak)*](https://doi.org/10.6028/NIST.FIPS.202)、IETF [*RFC 8439 (ChaCha20-Poly1305)*](https://www.rfc-editor.org/rfc/rfc8439)、[*RFC 8452 (AES-GCM-SIV)*](https://www.rfc-editor.org/rfc/rfc8452)、[*RFC 7693 (BLAKE2)*](https://www.rfc-editor.org/rfc/rfc7693)、[*BLAKE3*](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf)、Alex Biryukov, Daniel Dinu, Dmitry Khovratovich (IEEE EuroS&P 2016 / [*RFC 9106*](https://www.rfc-editor.org/rfc/rfc9106)), [*Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications*](https://doi.org/10.1109/EuroSP.2016.31)、IETF [*RFC 7914 (scrypt)*](https://www.rfc-editor.org/rfc/rfc7914)、[*RFC 8446 (TLS 1.3)*](https://www.rfc-editor.org/rfc/rfc8446)、[*RFC 9180 (HPKE)*](https://www.rfc-editor.org/rfc/rfc9180)、[*RFC 9113 (HTTP/2)*](https://www.rfc-editor.org/rfc/rfc9113)、[*RFC 6455 (WebSocket)*](https://www.rfc-editor.org/rfc/rfc6455) — `src/crypto/aes/mod.xu`、`src/crypto/cipher/`、`src/crypto/chacha20poly1305/mod.xu`、`src/crypto/sha3/mod.xu`、`src/crypto/blake2b/mod.xu`、`src/crypto/blake3/mod.xu`、`src/crypto/argon2/mod.xu`、`src/crypto/scrypt/mod.xu`、`src/crypto/tls/mod.xu`、`src/crypto/hpke/mod.xu`、`src/net/http2/`、`src/net/websocket/` に実装。

### 圧縮・数値計算・ソート・テキスト・画像処理

- **可逆圧縮（ANS / Zstandard・Brotli・DEFLATE・BWT）**：Jarek Duda (2013), [*Asymmetric Numeral Systems*](https://arxiv.org/abs/1311.2540)；IETF [*RFC 8878 (Zstandard)*](https://www.rfc-editor.org/rfc/rfc8878)、[*RFC 7932 (Brotli)*](https://www.rfc-editor.org/rfc/rfc7932)、[*RFC 1951 (DEFLATE)*](https://www.rfc-editor.org/rfc/rfc1951)；Lawrence L. Larmore & Daniel S. Hirschberg (JACM, 1990), [*A Fast Algorithm for Optimal Length-Limited Huffman Codes*](https://doi.org/10.1145/79147.79150)；Udi Manber & Gene Myers (SIAM J. Comput., 1993), [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058) — `src/compress/zstd/`、`src/compress/brotli/`、`src/compress/flate/mod.xu`、`src/compress/bzip2/` に実装。
- **浮動小数点変換・疑似乱数・多倍長演算**：Ulf Adams (ACM PLDI 2018), [*Ryū: Fast Float-to-String Conversion*](https://doi.org/10.1145/3192366.3192369)；Daniel Lemire (SPE, 2021), [*Number Parsing at a Gigabyte per Second*](https://doi.org/10.1002/spe.2984)；William D. Clinger (ACM PLDI 1990), [*How to Read Floating Point Numbers Accurately*](https://doi.org/10.1145/93548.93557)；David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772)；Guy L. Steele Jr., Doug Lea, Christine H. Flood (ACM OOPSLA 2014), [*Fast Splittable Pseudorandom Number Generators*](https://doi.org/10.1145/2714064.2660195)；Peter L. Montgomery (Math. Comp., 1985), [*Modular Multiplication Without Trial Division*](https://doi.org/10.1090/S0025-5718-1985-0777282-X)；Cornelius Lanczos (SIAM J. Numer. Anal., 1964), [*A Precision Approximation of the Gamma Function*](https://doi.org/10.1137/0701008) — `src/strconv/format_float.xu`、`src/strconv/parse_float.xu`、`src/strconv/fast_float.xu`、`src/math/rand/mod.xu`、`src/math/big/`、`src/math/mod.xu` に実装。
- **ソート・接尾辞配列・文字列検索・正規表現**：Orson R. L. Peters (2021), [*Pattern-Defeating Quicksort*](https://arxiv.org/abs/2106.05123)；Stefan Edelkamp & Armin Weiß (ESA 2016 / ACM JEA 2019), [*BlockQuicksort: Avoiding Branch Mispredictions in Quicksort*](https://doi.org/10.1145/3274660)；David R. Musser (SPE, 1997), [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23)；Ge Nong, Sen Zhang, Wai Hong Chan (IEEE TC, 2011), [*Two Efficient Algorithms for Linear Time Suffix Array Construction*](https://doi.org/10.1109/TC.2010.188)；Maxime Crochemore & Dominique Perrin (JACM, 1991), [*Two-Way String-Matching*](https://doi.org/10.1145/116825.116845)；Ken Thompson (CACM, 1968), [*Regular Expression Search Algorithm*](https://doi.org/10.1145/363347.363387)；Russ Cox (2009), [*Regular Expression Matching: the Virtual Machine Approach*](https://swtch.com/~rsc/regexp/regexp2.html) — `src/sort/pdq.xu`、`src/sort/mod.xu`、`src/index/suffixarray/mod.xu`、`src/strings/view.xu`、`src/regexp/`、および `src/text/tabwriter/mod.xu` の Elastic Tabstops に実装。
- **画像コーデック・合成・減色量子化**：Yukihiro Arai, Takeshi Agui, Masayuki Nakajima (IEICE Trans., 1988), *A Fast DCT-SQ Scheme for Images*；Thomas K. Porter & Tom Duff (SIGGRAPH 1984), [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606)；Paul S. Heckbert (SIGGRAPH 1982), [*Color Image Quantization for Frame Buffer Display*](https://doi.org/10.1145/965145.801294) — `src/image/jpeg/idct.xu`、`src/image/draw/mod.xu`、`src/image/gif/mod.xu` に実装。

### テンソル・タイル・AI カーネル

- **低ビット LUT-GEMM・オンライン Softmax・PagedAttention**：Jianyu Wei, Shijie Cao, Ting Cao, Lingxiao Ma, Lei Wang, Yanyong Zhang, Mao Yang (ACM EuroSys 2025), [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://doi.org/10.1145/3689031.3696099)（[arXiv:2407.00088](https://arxiv.org/abs/2407.00088)）；Maxim Milakov & Natalia Gimelshein (2018), [*Online Normalizer Calculation for Softmax*](https://arxiv.org/abs/1805.02867)；Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, et al. (ACM SOSP 2023), [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://doi.org/10.1145/3600006.3613165) — `src/tile/lut.xu`、`src/tile/pipe.xu`、`src/xu/lower/lower_tensor_attn.xu` に実装。
- **現代ニューラルネットワーク構造と最適化プリミティブ**：Ashish Vaswani et al. (NeurIPS 2017), [*Attention Is All You Need*](https://arxiv.org/abs/1706.03762)；Jianlin Su et al. (2021), [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864)；Bowen Peng et al. (ICLR 2024), [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071)；Biao Zhang & Rico Sennrich (NeurIPS 2019), [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467)；Noam Shazeer (2020), [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202)；Albert Gu & Tri Dao (2023), [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752)；Angelos Katharopoulos et al. (ICML 2020), [*Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention*](https://arxiv.org/abs/2006.16236)；Edward J. Hu et al. (ICLR 2022), [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685)；Ilya Loshchilov & Frank Hutter (ICLR 2019), [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101)；John Schulman et al. (2017), [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347)；Rafael Rafailov et al. (NeurIPS 2023), [*Direct Preference Optimization*](https://arxiv.org/abs/2305.18290)；Zhihong Shao et al. (2024), [*DeepSeekMath (GRPO)*](https://arxiv.org/abs/2402.03300) — `src/tensor/ops.xu` に実装。

## 🤝 コミュニティとライセンス

- ⭐ **[xulang-org/xu](https://github.com/xulang-org/xu) にスターを付けて**リリースやコンパイラのマイルストーンをフォローしましょう。
- 💬 **不具合報告やアイデアの提案**は [GitHub Issues](https://github.com/xulang-org/xu/issues) までお願いします。
- 🛠️ **コントリビュート**：リポジトリをフォークし、`dev` からブランチを作成して [CONTRIBUTING.md](CONTRIBUTING.md) に従い Pull Request を送信してください。

[MIT ライセンス](LICENSE)の下で公開されています。
