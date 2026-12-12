<p align="center">
  <a href="https://xulang.org/ko"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu 프로그래밍 언어</h1>

<p align="center">
  <b>제로 GC 시스템 성능, 추론 기반 소유권, 네이티브 동시성 — 베어메탈 커널부터 AI 및 네이티브 앱까지</b><br>
  <sub>자체 멀티 아키텍처 백엔드를 내장한 셀프 호스트 AOT 시스템 언어 — LLVM 비의존, GC 정지 없음, 복잡한 라이프타임 표기 없음.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <b>한국어</b> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Measured%20%7C%20161%20Suite-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>온라인 Playground (설치 불필요)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>6개 플랫폼 벤치마크</b></a> &nbsp;•&nbsp;
  <a href="#-빠른-시작">🚀 <b>30초 빠른 시작</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>릴리스 노트</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>설치 프로그램</b></a>
</p>

---

## ⚡ 한눈에 보는 Xu

### 1. 구조적 동시성, 제로 카피 분할 뷰, 기호 기반 오류 흐름

GC 정지, 반복적인 `if err != nil`, 명시적 라이프타임 주석 없이 컴파일 타임 대여 안전성과 M:N 멀티코어 병렬 처리를 제공합니다:

```xu
@main
#errors

// 기호 흐름: << 반환, >> 오류 발생, >>> (err) 호출 지점 안전 처리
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
    // 구조적 동시성 + 제로 카피 비상호교차 가변 슬라이스 뷰 (제로 GC)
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

### 2. 컴파일 타임 선형 자원 계약 (`@obligation`) & 비상호교차 필드 대여

모든 제어 흐름 경로에서 락·리스·FFI 핸들이 해제되도록 컴파일 타임에 강제(`XU024`)하며, 같은 구조체의 서로 다른 필드를 동시에 가변 대여할 수 있습니다:

```xu
@main

// 컴파일 타임 선형 의무 계약: .release() 누락 시 진단 XU024로 컴파일 거부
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
    // 경로 민감 비상호교차 구조체 필드 가변 대여 (라이프타임 표기 불필요)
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

## 🎯 왜 Xu인가? 6가지 핵심 강점

1. **라이프타임 지옥 없는 제로 GC 정적 안전성**: 소유권·대여 추론, 64진 경로 민감 필드 대여, `Opt#&T`, `split_mut`(`[$]T`), `opt_drop_reuse`, `@obligation` / `@acquire` / `@release` 선형 계약.
2. **네이티브 M:N 멀티코어 동시성**: Linux/macOS/Windows 기본 M:N 스케줄러, 16 KiB 유계 스택 마이크로 코루틴, 제로 카피 랑데부 채널, `xu.scope`, `sync.Shared#T`.
3. **명확한 기호 제어 및 오류 흐름**: `<<` 반환, `>>` 오류 발생, `>>>` 전파 / `>>> (err) { ... }` 처리, `<-` break, `->` continue, `${name}` 문자열 보간.
4. **LLVM 비의존 셀프 호스트 AOT 컴파일러**: Mach-O(내장 ad-hoc 서명), ELF(PIE/RELRO/CET), PE32+, XuOS `.xex`, `wasm32-wasi`, UEFI, MCU ELF32(`thumbv7em`/`riscv32imac`/`xtensa-esp32`) 직접 출력. 대표 바이너리 ~32–50 KiB, `--fast`/`-j N`/PGO/`--tensor-fusion` 지원.
5. **하나의 언어로 풀스택 구현**: `$freestanding` + 25개 `#core/*` 커널 모듈, C FFI(`xu cbind`), `#simd`/`#tile`/`#tensor` + 멀티 백엔드 GPU(`Metal`/`CUDA`/`Vulkan`), 양자내성 암호(`ML-KEM`/`ML-DSA`/`BLAKE3`/`HPKE`) 및 `SM2/3/4/9`, 데스크톱(`--desktop`)/모바일(`--phone`) UI, XACP 프로토콜.
6. **단일 바이너리 통합 툴체인**: `build`/`run`/`check`(`--diag-format=json`)/`test`/`debug`/`introspect`/`cbind`/`init`/`get`/`install`(MVS + `xu.lock`)/`fmt`/`doc`/`map`/`doctor`/`native`/`xacp`/`lsp`/`setup`/`update`.

---

## ⚖️ 시스템 언어 비교

| 항목 | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **메모리 모델 및 안전성** | 수동 관리 *(UB/UAF 위험)* | 수동 + 명시적 `Allocator` | 소유권 *(명시적 `'a` 표기)* | 추적 GC *(STW 지연)* | **컴파일 타임 소유권 + 대여 추론 + `@obligation`** |
| **런타임 및 바이너리** | 제로 (~16–50 KiB) | 숨겨진 런타임 없음 (~50–500 KiB) | 극소 (~400+ KiB) | 무거운 GC (~2+ MiB) | **제로 GC, 초경량 네이티브 (대표 ~32–50 KiB)** |
| **동시성 모델** | OS 스레드 / 외부 라이브러리 | OS 스레드 / 명시적 I/O | OS 스레드 / `async` *(함수 색칠)* | Goroutine + Channel | **네이티브 M:N `xu` 코루틴 + `chan` + `xu.scope`** |
| **오류 및 제어 흐름** | 오류 코드 / 예외 | 오류 유니온 (`try`/`catch`) | `Result<T, E>` + `?` | `if err != nil` | **기호 흐름 `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **크로스 컴파일** | 외부 sysroot 필요 | 크로스 컴파일 내장 | LLVM + `rustup` | 크로스 컴파일 내장 | **셀프 호스트 AOT, LLVM 비의존, 전 타깃 내장** |
| **베어메탈 / 커널** | 네이티브 (전역 unsafe) | 네이티브 (freestanding) | `no_std` (라이프타임 부담) | 커널 비적합 | **네이티브 `$freestanding` + 25 `#core/*` + 격리 `unsafe`** |

---

## 🌍 Xu로 구축된 실전 생태계

| 프로젝트 | 검증 영역 |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | 순수 Xu 독립형 x86_64 하이브리드 마이크로커널 (하드웨어 검증 60개 XNU/Darwin + POSIX 서브시스템). |
| [**공식 패키지 (`packages`)**](https://github.com/xulang-org/packages) | **55개 공식 패키지 (`v1.63.0`)**: DB/캐시/MQ, OpenAI/Anthropic/Gemini, MCP/A2A/Agent/RAG/Guardrails/Eval, `voice_tts`, 멀티 백엔드 GPU(`gpu`/`metal`/`llm_metal`/`cuda_native`/`vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU 우선 순수 Xu 멀티미디어 및 방송 엔진. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 순수 Xu 2D/3D 게임 엔진 (`#gpu` + `#window`, PBR + CSM 그림자, 물리, GLB/OBJ/STL, 네이티브 에디터). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | 양자내성 E2EE 네트워크 (`ristretto255`, 하이브리드 `X25519 + ML-KEM-768` PQ-TreeKEM, 순수 Xu TLS 1.3 + ACME v2). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161개 크로스 언어 벤치마크** (6개 플랫폼 공개 153개 + Batch L로 161개 확장, 네이티브 **Zig `0.17.1`** 포함 6개 언어 비교). |

---

## 🚀 빠른 시작

- **브라우저 Playground**: [xulang.org/playground](https://xulang.org/playground/)
- **macOS / Linux**: `curl -fsSL https://xulang.org/install.sh | bash`
- **Windows PowerShell**: `irm https://xulang.org/install.ps1 | iex` ([GitHub Releases](https://github.com/xulang-org/xu/releases)에서 GUI 설치기 제공)

```bash
xu init hello_xu && cd hello_xu
xu run .
xu test .
xu build . -o hello_xu
xu build . --target linux-arm64 -o hello_arm64
xu build app/ --desktop -o MyApp
xu init --baremetal my_os && cd my_os && make qemu
```

## 📚 문서 및 라이선스

- [시작하기](https://xulang.org/docs/start/) · [메모리 모델](https://xulang.org/docs/lang/memory/) · [동시성](https://xulang.org/docs/lang/concurrency/) · [CLI & XACP](https://xulang.org/docs/cli/) · [API 레퍼런스](https://xulang.org/api/) · [현황 및 제한](https://xulang.org/docs/status/)
- [Release Notes](RELEASES.md) · [Security Policy](SECURITY.md) · [Stability](STABILITY.md) · [Contributing](CONTRIBUTING.md) · [MIT License](LICENSE)
