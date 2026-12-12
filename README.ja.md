<p align="center">
  <a href="https://xulang.org/ja"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu プログラミング言語</h1>

<p align="center">
  <b>ゼロ GC のシステム性能、推論ベース所有権、ネイティブ並行性 —— ベアメタルカーネルから AI・ネイティブアプリまで</b><br>
  <sub>独自マルチアーキテクチャバックエンドを備えるセルフホスト AOT システム言語 —— LLVM 非依存、GC 停止なし、煩雑なライフタイム注釈なし。</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <b>日本語</b> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Measured%20%7C%20161%20Suite-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>オンライン Playground（インストール不要）</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>6 プラットフォームベンチマーク</b></a> &nbsp;•&nbsp;
  <a href="#-クイックスタート">🚀 <b>30 秒クイックスタート</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>リリースノート</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>インストーラ</b></a>
</p>

---

## ⚡ ひと目でわかる Xu

### 1. 構造化並行性・ゼロコピー分割ビュー・記号エラーフロー

GC 停止や `if err != nil` の羅列、明示的ライフタイム注釈なしでコンパイル時借用安全性と M:N マルチコア並列処理を実現します：

```xu
@main
#errors

// 記号フロー: << は return、>> はエラー送出、>>> (err) は呼び出し元での安全な捕捉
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
    // 構造化並行性 + ゼロコピー排他スライス分割（ゼロ GC）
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

### 2. 線形リソース契約（`@obligation`）と非重複フィールド借用

リース・ロック・FFI ハンドルの解放漏れを全制御フロー経路でコンパイル時検証（`XU024`）し、同一構造体の異なるフィールドを同時に可変借用できます：

```xu
@main

// コンパイル時線形契約: .release() を忘れると診断 XU024 でコンパイルエラー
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
    // 経路感応の非重複フィールド可変借用（ライフタイム注釈不要）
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

## 🎯 Xu の 6 つのコア強み

1. **ライフタイム地獄のないゼロ GC 静的安全性**：所有権・借用推論、64 進経路感応フィールド借用、`Opt#&T`、`split_mut`（`[$]T`）、`opt_drop_reuse` スライス再利用、`@obligation` / `@acquire` / `@release` 線形契約。
2. **ネイティブ M:N マルチコア並行性**：Linux / macOS / Windows 標準の M:N スケジューラ、16 KiB 有界スタック微コルーチン、ゼロコピーランデブーチャネル、`xu.scope`、`sync.Shared#T`。
3. **明快な記号制御・エラーフロー**：`<<` 戻り値、`>>` エラー送出、`>>>` 伝播 / `>>> (err) { ... }` 局所処理、`<-` break、`->` continue、`${name}` 文字列補間。
4. **LLVM 非依存のセルフホスト AOT コンパイラ**：Mach-O（ad-hoc 署名内蔵）、ELF（PIE/RELRO/CET）、PE32+、XuOS `.xex`、`wasm32-wasi`、UEFI、MCU ELF32（`thumbv7em`/`riscv32imac`/`xtensa-esp32`）へ直接機械語出力。標準バイナリ約 32–50 KiB、`--fast` / `-j N` / PGO / `--tensor-fusion` 対応。
5. **フルスタック対応**：`$freestanding` + 25 個の `#core/*` OS モジュール、C FFI（`xu cbind`）、`#simd`/`#tile`/`#tensor` + GPU（`Metal`/`CUDA`/`Vulkan`）、耐量子暗号（`ML-KEM`/`ML-DSA`/`BLAKE3`/`HPKE`）および `SM2/3/4/9`、ネイティブ Desktop (`--desktop`) / Mobile (`--phone`) UI、XACP 制御プロトコル。
6. **単一バイナリの統合ツールチェーン**：`build`/`run`/`check`（`--diag-format=json`）/`test`/`debug`/`introspect`/`cbind`/`init`/`get`/`install`（MVS + `xu.lock`）/`fmt`/`doc`/`map`/`doctor`/`native`/`xacp`/`lsp`/`setup`/`update`。

---

## ⚖️ システム言語比較

| 観点 | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **メモリモデルと安全性** | 手動管理 *(UB/UAF リスク)* | 手動 + 明示的 `Allocator` *(実行時安全モード)* | 所有権 *(明示的 `'a` 注釈)* | トレース GC *(STW 停止)* | **コンパイル時所有権 + 借用推論 + `@obligation`** |
| **ランタイムとバイナリ** | ゼロ (~16–50 KiB) | 隠れランタイムなし (~50–500 KiB) | 極小 (~400+ KiB) | 重い GC (~2+ MiB) | **ゼロ GC・超小型バイナリ（代表値 ~32–50 KiB）** |
| **並行モデル** | OS スレッド / ライブラリ | OS スレッド / 明示 I/O | OS スレッド / `async` *(関数色分け)* | Goroutine + Channel | **ネイティブ M:N `xu` コルーチン + `chan` + `xu.scope`** |
| **エラー・制御フロー** | エラーコード / 例外 | エラー共用体 (`try`/`catch`) | `Result<T, E>` + `?` | `if err != nil` | **記号フロー `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **クロスコンパイル** | 外部 sysroot 必須 | クロスビルド内蔵 | LLVM + `rustup` | クロスビルド内蔵 | **セルフホスト AOT、LLVM 非依存、全ターゲット内蔵** |
| **ジェネリクス・メタ** | テンプレート / マクロ | 第一級 `comptime` | Trait + 手続きマクロ | ジェネリクス | **単相化 `#T` + `if const` / `for const` / `@fields(T)`** |
| **ベアメタル / OS 開発** | ネイティブ (全体 unsafe) | ネイティブ (freestanding) | `no_std` (注釈負荷高) | カーネル非推奨 | **ネイティブ `$freestanding` + 25 `#core/*` + 局所 `unsafe`** |

---

## 🌍 Xu で構築された実戦エコシステム

| プロジェクト | 実証領域 |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | 純 Xu 独立 x86_64 ハイブリッドマイクロカーネル（実機検証済み 60 の XNU/Darwin + POSIX サブシステム）。 |
| [**公式パッケージ (`packages`)**](https://github.com/xulang-org/packages) | **55 パッケージ (`v1.63.0`)**：DB/Cache/MQ、OpenAI/Anthropic/Gemini、MCP/A2A/Agent/RAG/Guardrails/Eval、`voice_tts`、マルチバックエンド GPU（`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`）。 |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU ファーストの純 Xu マルチメディア・放送処理エンジン。 |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 純 Xu 2D/3D ゲームエンジン（`#gpu` + `#window`、PBR + CSM 影、物理、GLB/OBJ/STL、ネイティブエディタ）。 |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | 耐量子 E2EE ネットワーク（`ristretto255`、ハイブリッド `X25519 + ML-KEM-768` PQ-TreeKEM、純 Xu TLS 1.3 + ACME v2）。 |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161 種のクロス言語ベンチマーク**（6 プラットフォーム公開 153 種 + Batch L で 161 種へ拡張、ネイティブ **Zig `0.17.1`** を含む 6 言語比較）。 |

---

## 🚀 クイックスタート

- **ブラウザ Playground**：[xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux**：`curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell**：`irm https://xulang.org/install.ps1 | iex`（[GitHub Releases](https://github.com/xulang-org/xu/releases) に GUI インストーラあり）

```bash
xu init hello_xu && cd hello_xu
xu run .
xu test .
xu build . -o hello_xu
xu build . --target linux-arm64 -o hello_arm64
xu build app/ --desktop -o MyApp
xu init --baremetal my_os && cd my_os && make qemu
```

## 📚 ドキュメント・ライセンス

- [入門ガイド](https://xulang.org/docs/start/) · [メモリモデル](https://xulang.org/docs/lang/memory/) · [並行性](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [API リファレンス](https://xulang.org/api/) · [ステータス](https://xulang.org/docs/status/)
- [Release Notes](RELEASES.md) · [Security Policy](SECURITY.md) · [Stability](STABILITY.md) · [Contributing](CONTRIBUTING.md) · [MIT License](LICENSE)
