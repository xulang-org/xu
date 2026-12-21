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
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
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

Xu のセルフホストコンパイラ、所有権・借用チェッカ、MIR 最適化器、レジスタアロケータ、M:N ランタイム、暗号スイート、圧縮/数値ライブラリ、およびテンソル/タイルカーネルは長年の基礎研究とオープン標準に基づいています。論文・仕様書・技術レポートの一覧は [REFERENCES.md](REFERENCES.md) をご覧ください（各リリース前に必ず監査・更新されます）。

## 🤝 コミュニティとライセンス

- ⭐ **[xulang-org/xu](https://github.com/xulang-org/xu) にスターを付けて**リリースやコンパイラのマイルストーンをフォローしましょう。
- 💬 **不具合報告やアイデアの提案**は [GitHub Issues](https://github.com/xulang-org/xu/issues) までお願いします。
- 🛠️ **コントリビュート**：リポジトリをフォークし、`dev` からブランチを作成して [CONTRIBUTING.md](CONTRIBUTING.md) に従い Pull Request を送信してください。

[Xu Commercial License 1.0](LICENSE) の下で提供されています（個人・非商用・評価目的は無料。商用・本番利用および AI/ML 学習・データマイニングには書面による商用ライセンスが必要です。詳細は [xulang.org](https://xulang.org) をご覧ください）。
