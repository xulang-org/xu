<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu 프로그래밍 언어</h1>

<p align="center">
  <b>제로 GC 시스템 성능, 추론 기반 소유권, 네이티브 동시성 — 베어메탈 커널부터 AI 및 네이티브 앱까지</b><br>
  <sub>자체 멀티 아키텍처 백엔드를 내장한 셀프 호스트 AOT 시스템 언어 — LLVM 비의존, 가비지 컬렉터 없음, 수동 라이프타임 표기 없음.</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <b>한국어</b> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/playground">🌐 <b>온라인 Playground (설치 불필요)</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>6개 플랫폼 벤치마크 대시보드</b></a> &nbsp;•&nbsp;
  <a href="#-빠른-시작">🚀 <b>30초 빠른 시작</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.md">📋 <b>릴리스 노트</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>설치 프로그램 다운로드</b></a>
</p>

---

> **공식 SDK 다운로드**: [GitHub Releases](https://github.com/xulang-org/xu/releases) — 변경 내역, 플랫폼 지원 범위, 마이그레이션 안내는 [릴리스 노트](RELEASES.md)를 참조하세요.

## ⚡ 한눈에 보는 Xu

### 1. 구조적 동시성, 제로 카피 분할 뷰 & 기호 기반 오류 흐름

GC, 번거로운 `if err != nil` 반복, 명시적 라이프타임 매개변수 없이 컴파일 타임 대여 안전성과 M:N 멀티코어 병렬 처리를 제공합니다:

```xu
@main
#errors

// 기호 흐름: `<<` 반환, `>>` 오류 발생; `if err != nil`이나 `unwrap()` 패닉 없음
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
    // 구조적 동시성 + 제로 카피 비상호교차 가변 뷰 (제로 GC)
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

### 2. 선형 리소스 의무 계약 & 비상호교차 필드 대여

모든 제어 흐름 경로에서 리스, 락, FFI 핸들이 해제되도록 컴파일 타임에 강제(`@obligation` / 진단 `XU024`)하며, 동시에 구조체의 서로 다른 하위 필드를 나란히 대여할 수 있습니다:

```xu
@main

// 컴파일 타임 선형 의무: `.release()` 누락 시 컴파일 실패 (XU024)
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
    // 경로 민감 비상호교차 구조체 필드 가변 대여 (라이프타임 주석 불필요)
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

> **메모리 및 하드웨어 규약**: 일반 코드는 추론 기반 소유권(`&x` 공유, `$&x` 배타)과 결정적 스코프 해제를 사용하며 GC가 없습니다. 최하위 계층(OS 커널, MMIO 드라이버, C FFI)만 명시적인 `unsafe { ... }` 블록 내부에서 `*raw T`, `volatile_read` / `volatile_write`, `@repr("C", align: N)`, `@repr("C", packed)`, `$freestanding`을 사용합니다. [메모리 모델 가이드](https://xulang.org/docs/lang/memory/)를 참조하세요.

---

## 🎯 왜 Xu인가? 6가지 핵심 역량

1. **라이프타임 표기 지옥 없는 제로 GC 소유권**
   컴파일 타임 소유권·대여 추론, 512진 경로 민감 비상호교차 필드 대여, `Opt#&T` 참조 페이로드 열거형, 비소유 `split_mut`(`[$]T`) 뷰, Perceus 영감의 drop 기반 슬라이스 재사용(`opt_drop_reuse`), 컴파일 타임 `@obligation` / `@acquire` / `@release` 선형 계약.
2. **네이티브 M:N 멀티코어 동시성 & 구조적 스코프**
   Linux, macOS, Windows(x64 & ARM64)용 내장 M:N 스케줄러, 콜 그래프 유계 16 KiB 마이크로 코루틴, 스택 간 제로 카피 채널 랑데부, 어휘적 `xu.scope` 대여, `sync.Shared#T` 원자적 공유 핸들.
3. **보일러플레이트 없는 가시적 제어 및 오류 흐름**
   `<<` 반환, `>>` 오류 발생, `>>>` 전파, `>>> (err) { ... }` 호출 지점 처리, `<-` break, `->` continue, `<<<` 종료, 그리고 단독 `$`를 리터럴로 유지하면서 `${name}`으로 식별자를 보간합니다.
4. **셀프 호스트 멀티 타깃 AOT 컴파일러 (LLVM 비의존)**
   Mach-O(내장 ad-hoc 서명), ELF(PIE/RELRO/CET), PE32+(`.pdata`/`.xdata`), XuOS `.xex`, `wasm32-wasi`, UEFI, 베어메탈 MCU ELF32(`thumbv7em`, `riscv32imac`, `xtensa-esp32`)로 네이티브 기계어를 직접 출력하는 고정점 셀프 호스트 컴파일러. 대표 독립 네이티브 바이너리 크기는 ~32–50 KiB이며, `--fast` 개발 빌드, `-j N` 병렬 코드 생성, PGO, `--tensor-fusion`을 지원합니다.
5. **하나의 언어로 풀스택 아우르기**
   `$freestanding` + 25개 `#core/*` OS/하드웨어 모듈(MMU, NVMe, AHCI, xHCI, VirtIO, GICv3, PSCI, SBI) 및 C FFI(`xu cbind`)부터 `#simd` / `#tile` / `#tensor` + 멀티 백엔드 GPU(`Metal`, `CUDA`, `Vulkan`), 순수 Xu 양자내성 및 국가 표준 암호(`ML-KEM`, `ML-DSA`, `BLAKE3`, `HPKE`, `SM2/3/4/9`), 네이티브 데스크톱(`--desktop`) & 모바일(`--phone`) UI, XACP 에이전트 제어 프로토콜까지 하나로 제공합니다.
6. **단일 바이너리 폐쇄 루프 툴체인**
   `build`, `run`, `check`(`--diag-format=json`), `test`, `debug`(DWARF + LLDB/GDB), `introspect`, `cbind`, `init` / `get` / `install`(MVS + `xu.lock` + `--frozen`), `fmt`, `doc`, `map`, `doctor`, `native`, `xacp`, `lsp`, `setup`, `update`를 하나의 통합 툴체인에 담았습니다.

---

## ⚖️ 시스템 언어 비교

| 항목 | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **메모리 모델 및 안전성** | 수동 `malloc`/`free`<br>*(UB 및 UAF 위험)* | 수동 + 명시적 `Allocator`<br>*(런타임 안전 모드, 대여 검사기 없음)* | 컴파일 타임 소유권<br>*(명시적 `'a` 라이프타임 주석)* | 추적식 GC<br>*(STW 정지 및 힙 오버헤드)* | **컴파일 타임 소유권 + 대여 추론**<br>*(제로 GC, `@obligation` 선형 검증, `'a` 문법 없음)* |
| **런타임 및 바이너리 크기** | 런타임 없음 (~16–50 KiB) | 숨겨진 런타임 없음 (~50–500 KiB) | 최소 런타임 (~400+ KiB) | 무거운 GC + 스케줄러 (~2+ MiB) | **제로 GC, 초경량 네이티브 (대표 ~32–50 KiB)** |
| **동시성** | OS 스레드 / 라이브러리 | OS 스레드 / 명시적 I/O | OS 스레드 / `async` 런타임 *(함수 색칠)* | 네이티브 고루틴 + 채널 | **네이티브 M:N `xu` 코루틴 + `chan` + `xu.scope`** |
| **오류 및 제어 흐름** | 오류 코드 / 예외 | 오류 유니온 (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **기호 흐름 `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **컴파일러 및 크로스 빌드** | GCC / Clang + 외부 sysroot | 내장 크로스 컴파일 (LLVM + 셀프 호스트) | LLVM + 타깃 툴체인 (`rustup`) | 내장 크로스 컴파일 (CGo 제외) | **셀프 호스트 AOT, LLVM 비의존, 모든 타깃 내장** |
| **제네릭 및 Comptime** | 템플릿 / 매크로 | 일급 `comptime` | Trait + 절차적 매크로 | 제네릭 (특수화 없음) | **단형화 `#T` 제네릭 + `if const` / `for const` / `@fields(T)`** |
| **베어메탈 및 커널** | 네이티브 (전체 unsafe) | 네이티브 (`freestanding` + `@asm`) | `no_std` (무거운 라이프타임/unsafe) | 커널 용도 비적합 | **네이티브 `$freestanding` + 25개 `#core/*` 모듈 + 격리된 `unsafe`** |
| **툴체인 및 패키지** | 분산됨 (CMake/Make/Conan) | `zig build` + zon 패키지 | 통합 (`cargo`) | 통합 (`go`) | **단일 바이너리 툴체인 + MVS `xu.xun` / `xu.lock`** |
| **기본 제공 생태계** | 최소 libc/STL | 집중된 표준 라이브러리 | 최소 std + crates.io | 풍부한 네트워킹 stdlib | **풍부한 stdlib + PQC/SM 암호 + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 실전 검증: Xu로 구축된 시스템

오늘날 Xu로 직접 설계·구축되고 있는 실제 시스템과 생태계 저장소:

| 프로젝트 | 입증 영역 |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | 하드웨어 검증을 거친 60개 XNU/Darwin + POSIX 서브시스템(SMP, VFS, TCP/IP, Mach IPC, `.xex` 로더)을 갖춘 순수 Xu 독립형 x86_64 하이브리드 마이크로커널. |
| [**공식 패키지 (`packages`)**](https://github.com/xulang-org/packages) | **55개 공식 패키지 (`v1.63.1`)**: MySQL, PostgreSQL, 순수 Xu `dlopen` SQLite, Redis, Kafka, S3, OpenAI/Anthropic/Gemini, MCP, A2A, Agent, RAG, Guardrails, Eval, `voice_tts`, 멀티 백엔드 GPU(`gpu`, `metal`, `llm_metal`, `cuda_native`, `vulkan_native`). |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU 우선 순수 Xu 멀티미디어, 오디오/비디오 처리 및 방송 엔진. |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 순수 Xu 2D/3D 게임 엔진(`#gpu` + `#window`, PBR + CSM 그림자, 3D 충돌 및 물리, GLB/OBJ/STL, 네이티브 에디터). |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | 인간 + AI 에이전트를 위한 연합 양자내성 E2EE 네트워크(`ristretto255` 링 서명, 하이브리드 `X25519 + ML-KEM-768` PQ-TreeKEM, 순수 Xu TLS 1.3 + ACME v2). |
| [**Bench (`bench`)**](https://github.com/xulang-org/bench) | **161개 크로스 언어 워크로드** (Xu 실패 0건) — 6개 OS × Arch CI 플랫폼에서 C(Clang), Rust(`rustc`), Go 대비 측정 (예: `macos-arm64` 전체 스위트 기하평균 C `1.00x`, Rust `0.92x`, Go `0.59x`). |
| [**예제**](https://github.com/xulang-org/examples) · [**VS Code / Cursor**](https://github.com/xulang-org/vscode-xu) · [**웹사이트**](https://github.com/xulang-org/xulang-org) | 실행 가능한 예제(로컬 GGUF LLM 추론 포함), `xu-lsp` 에디터 통합, [xulang.org](https://xulang.org) 브라우저 WebAssembly Playground. |

---

## 🚀 빠른 시작

### 1. 설치 없는 즉시 브라우저 Playground

**[xulang.org 온라인 Playground](https://xulang.org/playground/)**에서 Xu를 바로 실행해 보세요. WebAssembly 샌드박스는 Xu의 부분 집합(타입, 제어 흐름, 구조체, 대여 진단, 협력 채널, 캔버스 UI 데모)을 실행하며, 멀티코어 스레드, 네이티브 네트워킹, C FFI, GPU, 데스크톱 앱은 네이티브 SDK를 사용합니다.

### 2. 네이티브 SDK 설치

- **macOS / Linux**:
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows (PowerShell 또는 GUI 마법사)**:
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  또는 [GitHub Releases](https://github.com/xulang-org/xu/releases)에서 `xu-setup-windows-x64.exe`(자체 렌더링 GUI 마법사) 또는 `xu-setup-windows-arm64.exe`(`--yes`)를 다운로드하세요.

### 3. 30초 만에 빌드, 실행, 테스트 및 크로스 컴파일

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # 즉시 컴파일 및 실행
xu test .                                          # fn test_* 테스트 스위트 실행
xu build . -o hello_xu                             # 최적화된 네이티브 AOT 실행 파일
xu build . --target linux-arm64 -o hello_arm64     # 별도 설정 없는 크로스 컴파일
xu build . --target wasm32-wasi -o hello.wasm      # WebAssembly WASI 타깃
```

### 4. 데스크톱, 모바일 및 베어메탈 타깃

```bash
# 네이티브 데스크톱 번들 (macOS .app, Windows .exe, Linux ELF; --xacp와 조합 가능)
xu build app/ --desktop -o MyApp

# 모바일 프로젝트 (iOS 기기/시뮬레이터 및 Android ARM64; --phone-profile ui|game)
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# 프리스탠딩 베어메탈 OS 커널 스캐폴드 (~2 KiB ELF 이미지, QEMU 실행 준비 완료)
xu init --baremetal my_os && cd my_os && make qemu
```

[CLI 레퍼런스](https://xulang.org/docs/cli/), [데스크톱 UI 가이드](https://xulang.org/docs/ui/), [모바일 가이드](src/ui/host/phone/README.md), [OS 및 베어메탈 가이드](https://xulang.org/docs/os/)를 참고하세요.

---

## 🗺️ 로드맵

기준: 공개된 SDK 릴리스. 플랫폼별 정확한 지원 경계는 [현황 및 제한사항](https://xulang.org/docs/status/)을 확인하세요.

- [x] **셀프 호스트 네이티브 AOT 컴파일러 (LLVM 비의존)**: ARM64, x86-64, LoongArch64, RISC-V 64, XuOS `.xex`, WASI, UEFI, MCU ELF32(`thumbv7em`, `riscv32imac`, `xtensa-esp32`)를 출력하는 고정점 셀프 호스팅
- [x] **정밀 소유권, 대여 및 선형 의무**: 512진 경로 민감 필드 대여, `Opt#&T` 참조 열거형, `split_mut`(`[$]T`), `opt_drop_reuse`, `@obligation` / `@acquire` / `@release` 계약 및 `XU_DEBUG_FREE` 할당기 검증
- [x] **멀티코어 M:N 동시성 및 구조적 스코프**: Linux/macOS/Windows 기본 M:N 스케줄러, 16 KiB 유계 스택 마이크로 코루틴, 제로 카피 랑데부 채널, `xu.scope`, `sync.Shared#T`
- [x] **컴파일러 및 최적화 파이프라인**: `--fast` 개발 모드, `-j N` 병렬 코드 생성, PGO, 탐욕 레지스터 할당, NEON/AVX2 벡터화, `--tensor-fusion`, 점프 테이블, 오프라인 Z3 MIR 등가성 검증
- [x] **프리스탠딩 OS 및 하드웨어 기반**: `$freestanding`, 25개 `#core/*` 모듈(MMU, NVMe, AHCI, xHCI, VirtIO, GICv3/PSCI/SBI), `@interrupt`, `@repr("C")`, 인라인 `asm!`, `xu init --baremetal`
- [x] **현대 및 양자내성 암호학**: 순수 Xu `ML-KEM`, `ML-DSA`, `HPKE`, `BLAKE3`, `ristretto255`, `ring`, `X25519`, `Ed25519`, TLS 1.3, `SM2/SM3/SM4/SM9/ZUC/GMTLS`
- [x] **네이티브 UI, GPU, AI 및 XACP**: 데스크톱(`--desktop`), 모바일(`--phone`), `#gpu`/`#window`, `#simd`/`#tile`/`#tensor`, 55개 공식 패키지(`v1.63.1`), XACP 에이전트 제어
- [x] **개발자 도구 및 벤치마크**: `xu debug`(DWARF + LLDB/GDB), `xu introspect` + `xu-lsp 0.4.0`, `--diag-format=json`, `xu cbind`, 재현 가능한 MVS 패키지, C(Clang)·Rust(`rustc`)·Go 대상 161개 워크로드 6개 플랫폼 크로스 언어 벤치마크
- [ ] **완전한 타깃 머신 런타임 검증**: 호스트된 6개 OS × Arch 타깃 전체와 크로스 빌드된 LoongArch64, RISC-V, MCU 보드까지 실기 테스트 매트릭스 확장
- [ ] **공개 패키지 레지스트리 및 Witness 서비스**: 공개 `XUPROXY` / `XUSUMDB` 서비스와 독립 투명성 Witness 호스팅 (클라이언트 검증은 이미 구현됨)

---

## 📚 문서 및 정책

- **문서 및 튜토리얼**: [시작하기](https://xulang.org/docs/start/) · [문법](https://xulang.org/docs/lang/syntax/) · [메모리 모델](https://xulang.org/docs/lang/memory/) · [동시성](https://xulang.org/docs/lang/concurrency/) · [CLI 및 XACP](https://xulang.org/docs/cli/) · [API 레퍼런스](https://xulang.org/api/) · [네이티브 FFI](https://xulang.org/docs/native/)
- **프로젝트 거버넌스**: [릴리스 노트](RELEASES.md) · [보안 정책 (`XU-CT-CONTRACT v1`)](SECURITY.md) · [안정성 및 SemVer 정책](STABILITY.md) · [기여 안내](CONTRIBUTING.md)
- **벤치마크**: [실시간 6개 플랫폼 대시보드](https://xulang.org/benchmarks) · [벤치마크 스위트 소스](https://github.com/xulang-org/bench)

## 📖 참고 문헌 및 감사의 글

Xu의 자체 호스팅 컴파일러, 소유권 및 대여 검사기, MIR 최적화기, 레지스터 할당기, M:N 런타임, 암호화 스위트, 압축/수치 라이브러리, 텐서/타일 커널은 프로그래밍 언어, 컴파일러, 시스템, 암호학, 알고리즘 및 머신러닝 분야의 수십 년에 걸친 선구적인 연구 성과 위에 세워졌습니다. 아래의 논문, 표준 명세 및 기술 보고서 저자들과 폭넓은 연구·표준 커뮤니티(ACM PLDI / POPL / OOPSLA / SOSP / EuroSys / TOPLAS, IEEE CGO / MICRO / EuroS&P / TC, IACR, IETF, NIST, NeurIPS, ICLR 등)에 진심으로 감사드립니다. 또한 아래의 학술 문헌과 더불어 Xu의 설계와 엔지니어링 실무는 [Rust RFCs](https://rust-lang.github.io/rfcs/)(소유권/NLL), [Go Runtime & MVS](https://research.swtch.com/vgo) 설계, 그리고 [Abseil SwissTables](https://abseil.io/about/design/swisstables)로부터도 많은 영감을 얻었습니다.

### 컴파일러 프런트엔드, 소유권 및 대여 분석

- **비어휘적 수명과 2단계 대여(NLL & Two-Phase Borrows)**: Niko Matsakis et al. (Rust RFC 2094 / RFC 2025), [*Non-Lexical Lifetimes*](https://rust-lang.github.io/rfcs/2094-nll.html) & [*Nested Method Calls*](https://rust-lang.github.io/rfcs/2025-nested-method-calls.html) — `src/xu/borrow/borrow.xu`, `src/xu/borrow/borrow_stmt.xu`, `src/xu/checker/fn_check.xu`에 구현.
- **추상 해석 고정점과 Place Capability Graphs(PCG)**: Patrick Cousot & Radhia Cousot (ACM POPL 1977), [*Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints*](https://doi.org/10.1145/512950.512973); Zachary Grannan, Aurel Bílá, Jonáš Fiala, Jasper Geer, João Pereira de Medeiros, Peter Müller, Alexander J. Summers (ACM OOPSLA 2025), [*Place Capability Graphs: A General-Purpose Model of Rust's Ownership and Borrowing Guarantees*](https://doi.org/10.1145/3763122) ([arXiv:2503.21691](https://arxiv.org/abs/2503.21691)) — `src/xu/borrow/path.xu` 및 `src/xu/borrow/loop.xu`의 서로소 필드 경로 투영과 Kleene 루프 대여 고정점, 그리고 `src/xu/checker/scope_move.xu`, `src/xu/checker/const_generic.xu`, `src/xu/opt/opt_layout.xu`의 선형 `@obligation` 타입과 컴파일 타임 상수 제네릭에 구현.

### MIR 최적화, 벡터화 및 레지스터 할당

- **지배자 트리(Dominator Tree) 구축**: Keith D. Cooper, Timothy J. Harvey, Ken Kennedy (Rice University / SPE 2001), [*A Simple, Fast Dominance Algorithm*](https://hdl.handle.net/1911/96345) — `src/xu/opt/analysis.xu`에 구현.
- **상수 정수 나눗셈 강도 절감 및 상관 점프 스레딩**: Torbjörn Granlund & Peter L. Montgomery (ACM PLDI 1994), [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/178243.178249); Rastislav Bodík, Rajiv Gupta, Mary Lou Soffa (ACM PLDI 1997), [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929) — `src/xu/opt/opt_divc.xu` 및 `src/xu/opt/opt_jump_thread.xu`에 구현.
- **슈퍼워드 수준 병렬성(SLP) 및 Look-Ahead SLP**: Samuel Larsen & Saman Amarasinghe (ACM PLDI 2000), [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320); Vasileios Porpodas, Rodrigo C. O. Rocha, Luís F. W. Góes (IEEE/ACM CGO 2018), [*Look-Ahead SLP: Auto-vectorization in the Presence of Commutative Operations*](https://doi.org/10.1145/3168807) — `src/xu/opt/opt_slp.xu`, `src/xu/opt/opt_slp_la.xu` 및 `src/xu/opt/opt_loop_vec.xu`의 술어 기반 SIMD 루프 자동 벡터화에 구현.
- **소멸자 기반 제자리 메모리 재사용(Perceus)**: Alex Reinking, Ningning Xie, Leonardo de Moura, Daan Leijen (ACM PLDI 2021), [*Perceus: Garbage Free Reference Counting with Reuse*](https://doi.org/10.1145/3453483.3454032) — `src/xu/opt/opt_drop_reuse.xu`의 소유권 해제-재사용 로워링에 구현.
- **정적 분기 예측 및 Ext-TSP 기본 블록 배치**: Youfeng Wu & James R. Larus (IEEE/ACM MICRO 1994), [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725); Andy Newell & Sergey Pupyrev (IEEE Transactions on Computers, 2020), [*Improved Basic Block Reordering*](https://doi.org/10.1109/TC.2020.2982888) — `src/xu/opt/opt_cfg.xu`에 구현.
- **선형 스캔 및 단일 패스 고속 레지스터 할당**: Massimiliano Poletto & Vivek Sarkar (ACM TOPLAS, 1999), [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250); Christian Wimmer & Michael Franz (IEEE/ACM CGO 2010), [*Linear Scan Register Allocation on SSA Form*](https://doi.org/10.1145/1772954.1772979); Tobias Schwarz, Tobias Kamm, Alexis Engelke (2025), [*TPDE: A Fast Adaptable Compiler Back-End Framework*](https://arxiv.org/abs/2505.22610) — `src/xu/codegen/regalloc.xu`, `src/xu/codegen/regalloc_fast.xu` 및 `src/xu/codegen/wasm_opt.xu`의 WASM 로컬 변수 컬러링에 구현.
- **투명성 로그 및 검증 가능한 체크섬 데이터베이스**: IETF [*RFC 6962 (Certificate Transparency)*](https://www.rfc-editor.org/rfc/rfc6962) — `src/internal/sumdb/mod.xu` 및 `src/xu/driver/dep_sumdb.xu`의 Merkle 투명성 로그 클라이언트 검증에 구현.

### 런타임, 동시성, 메모리 및 해싱

- **M:N 동시성, 락프리 MPMC 채널 및 개방 주소 해시 맵**: C. A. R. Hoare (CACM, 1978), [*Communicating Sequential Processes*](https://doi.org/10.1145/359576.359585); Dmitry Vyukov (2010), [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue); Matt Kulukundis (CppCon 2017 / Abseil), [*SwissTable*](https://abseil.io/about/design/swisstables) — `src/runtime/core/sched.xu`, `src/runtime/core/chan.xu`, `src/runtime/core/map.xu`에 구현.
- **분리 적합(Segregated-Fit) 및 버디 할당기**: Kenneth C. Knowlton (CACM, 1965), [*A Fast Storage Allocator*](https://doi.org/10.1145/365628.365655) — `src/runtime/core/core.xu` 및 `src/core/alloc/mod.xu`에 구현.
- **Slicing-by-8 CRC 및 고속 비암호화 해싱**: Michael E. Kounavis & Frank L. Berry (IEEE ISCC 2005 / IEEE TC 2008), [*A Systematic Approach to Building High Performance Software-Based CRC Generators*](https://doi.org/10.1109/TC.2008.158) — `src/hash/crc32/mod.xu`, `src/hash/crc64/mod.xu` 및 `src/hash/xxhash/mod.xu`의 XXHash/XXH3에 구현.

### 현대 및 양자 내성 암호학과 네트워크 프로토콜

- **양자 내성 격자 암호 및 하이브리드 KEM**: NIST [*FIPS 203 (ML-KEM)*](https://doi.org/10.6028/NIST.FIPS.203), NIST [*FIPS 204 (ML-DSA)*](https://doi.org/10.6028/NIST.FIPS.204), Manuel Barbosa, Deirdre Connolly, João Diogo Duarte, Aaron Kaiser, Peter Schwabe, Karolin Varner, Bas Westerbaan (IACR ePrint 2024/039), [*X-Wing: The Hybrid KEM You've Been Looking For*](https://eprint.iacr.org/2024/039) — `src/crypto/mlkem/mod.xu`, `src/crypto/mldsa/mod.xu`, `src/crypto/kem/mod.xu`에 구현.
- **타원 곡선, Ristretto255, 페어링 및 링 서명**: Daniel J. Bernstein (PKC 2006), [*Curve25519: New Diffie-Hellman Speed Records*](https://doi.org/10.1007/11745853_14); Daniel J. Bernstein et al. (CHES 2011), [*High-speed high-security signatures*](https://doi.org/10.1007/978-3-642-23951-9_9); Daniel J. Bernstein, Mike Hamburg, Anna Krasnova, Tanja Lange (ACM CCS 2013), [*Elligator: Elliptic-curve points indistinguishable from uniform random strings*](https://doi.org/10.1145/2508859.2516734); Mike Hamburg (IACR ePrint 2015/625), [*Ed448-Goldilocks, a new elliptic curve*](https://eprint.iacr.org/2015/625); IETF [*RFC 7748*](https://www.rfc-editor.org/rfc/rfc7748), [*RFC 8032*](https://www.rfc-editor.org/rfc/rfc8032), [*RFC 9496 (Ristretto255)*](https://www.rfc-editor.org/rfc/rfc9496); Paulo S. L. M. Barreto & Michael Naehrig (SAC 2005), [*Pairing-Friendly Elliptic Curves of Prime Order*](https://doi.org/10.1007/11693383_22); Frederik Vercauteren (IEEE TIT, 2010), [*Optimal Pairings*](https://doi.org/10.1109/TIT.2009.2034912); Joseph K. Liu, Victor K. Wei, Duncan S. Wong (ACISP 2004), [*Linkable Spontaneous Anonymous Group Signature*](https://doi.org/10.1007/978-3-540-27800-9_28) — `src/crypto/ed25519/mod.xu`, `src/crypto/ed448/mod.xu`, `src/crypto/ecdh/mod.xu`, `src/crypto/ristretto255/mod.xu`, `src/crypto/sm9/pairing.xu`, `src/crypto/ring/mod.xu`에 구현.
- **대칭 암호, 해시, 메모리 하드 KDF 및 전송 보안**: NIST [*FIPS 197 (AES)*](https://doi.org/10.6028/NIST.FIPS.197), NIST [*FIPS 202 (SHA-3 / Keccak)*](https://doi.org/10.6028/NIST.FIPS.202), IETF [*RFC 8439 (ChaCha20-Poly1305)*](https://www.rfc-editor.org/rfc/rfc8439), [*RFC 8452 (AES-GCM-SIV)*](https://www.rfc-editor.org/rfc/rfc8452), [*RFC 7693 (BLAKE2)*](https://www.rfc-editor.org/rfc/rfc7693), [*BLAKE3*](https://github.com/BLAKE3-team/BLAKE3-specs/blob/master/blake3.pdf), Alex Biryukov, Daniel Dinu, Dmitry Khovratovich (IEEE EuroS&P 2016 / [*RFC 9106*](https://www.rfc-editor.org/rfc/rfc9106)), [*Argon2: New Generation of Memory-Hard Functions for Password Hashing and Other Applications*](https://doi.org/10.1109/EuroSP.2016.31), IETF [*RFC 7914 (scrypt)*](https://www.rfc-editor.org/rfc/rfc7914), [*RFC 8446 (TLS 1.3)*](https://www.rfc-editor.org/rfc/rfc8446), [*RFC 9180 (HPKE)*](https://www.rfc-editor.org/rfc/rfc9180), [*RFC 9113 (HTTP/2)*](https://www.rfc-editor.org/rfc/rfc9113), [*RFC 6455 (WebSocket)*](https://www.rfc-editor.org/rfc/rfc6455) — `src/crypto/aes/mod.xu`, `src/crypto/cipher/`, `src/crypto/chacha20poly1305/mod.xu`, `src/crypto/sha3/mod.xu`, `src/crypto/blake2b/mod.xu`, `src/crypto/blake3/mod.xu`, `src/crypto/argon2/mod.xu`, `src/crypto/scrypt/mod.xu`, `src/crypto/tls/mod.xu`, `src/crypto/hpke/mod.xu`, `src/net/http2/`, `src/net/websocket/`에 구현.

### 압축, 수치 연산, 정렬, 텍스트 및 이미지 처리

- **무손실 압축(ANS / Zstandard, Brotli, DEFLATE 및 BWT)**: Jarek Duda (2013), [*Asymmetric Numeral Systems*](https://arxiv.org/abs/1311.2540); IETF [*RFC 8878 (Zstandard)*](https://www.rfc-editor.org/rfc/rfc8878), [*RFC 7932 (Brotli)*](https://www.rfc-editor.org/rfc/rfc7932), [*RFC 1951 (DEFLATE)*](https://www.rfc-editor.org/rfc/rfc1951); Lawrence L. Larmore & Daniel S. Hirschberg (JACM, 1990), [*A Fast Algorithm for Optimal Length-Limited Huffman Codes*](https://doi.org/10.1145/79147.79150); Udi Manber & Gene Myers (SIAM J. Comput., 1993), [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058) — `src/compress/zstd/`, `src/compress/brotli/`, `src/compress/flate/mod.xu`, `src/compress/bzip2/`에 구현.
- **부동소수점 변환, 의사난수 생성기 및 임의 정밀도 수학**: Ulf Adams (ACM PLDI 2018), [*Ryū: Fast Float-to-String Conversion*](https://doi.org/10.1145/3192366.3192369); Daniel Lemire (SPE, 2021), [*Number Parsing at a Gigabyte per Second*](https://doi.org/10.1002/spe.2984); William D. Clinger (ACM PLDI 1990), [*How to Read Floating Point Numbers Accurately*](https://doi.org/10.1145/93548.93557); David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772); Guy L. Steele Jr., Doug Lea, Christine H. Flood (ACM OOPSLA 2014), [*Fast Splittable Pseudorandom Number Generators*](https://doi.org/10.1145/2714064.2660195); Peter L. Montgomery (Math. Comp., 1985), [*Modular Multiplication Without Trial Division*](https://doi.org/10.1090/S0025-5718-1985-0777282-X); Cornelius Lanczos (SIAM J. Numer. Anal., 1964), [*A Precision Approximation of the Gamma Function*](https://doi.org/10.1137/0701008) — `src/strconv/format_float.xu`, `src/strconv/parse_float.xu`, `src/strconv/fast_float.xu`, `src/math/rand/mod.xu`, `src/math/big/`, `src/math/mod.xu`에 구현.
- **정렬, 접미사 배열, 문자열 검색 및 정규 표현식**: Orson R. L. Peters (2021), [*Pattern-Defeating Quicksort*](https://arxiv.org/abs/2106.05123); Stefan Edelkamp & Armin Weiß (ESA 2016 / ACM JEA 2019), [*BlockQuicksort: Avoiding Branch Mispredictions in Quicksort*](https://doi.org/10.1145/3274660); David R. Musser (SPE, 1997), [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23); Ge Nong, Sen Zhang, Wai Hong Chan (IEEE TC, 2011), [*Two Efficient Algorithms for Linear Time Suffix Array Construction*](https://doi.org/10.1109/TC.2010.188); Maxime Crochemore & Dominique Perrin (JACM, 1991), [*Two-Way String-Matching*](https://doi.org/10.1145/116825.116845); Ken Thompson (CACM, 1968), [*Regular Expression Search Algorithm*](https://doi.org/10.1145/363347.363387); Russ Cox (2009), [*Regular Expression Matching: the Virtual Machine Approach*](https://swtch.com/~rsc/regexp/regexp2.html) — `src/sort/pdq.xu`, `src/sort/mod.xu`, `src/index/suffixarray/mod.xu`, `src/strings/view.xu`, `src/regexp/`, 및 `src/text/tabwriter/mod.xu`의 Elastic Tabstops에 구현.
- **이미지 코덱, 합성 및 색상 양자화**: Yukihiro Arai, Takeshi Agui, Masayuki Nakajima (IEICE Trans., 1988), *A Fast DCT-SQ Scheme for Images*; Thomas K. Porter & Tom Duff (SIGGRAPH 1984), [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606); Paul S. Heckbert (SIGGRAPH 1982), [*Color Image Quantization for Frame Buffer Display*](https://doi.org/10.1145/965145.801294) — `src/image/jpeg/idct.xu`, `src/image/draw/mod.xu`, `src/image/gif/mod.xu`에 구현.

### 텐서, 타일 및 AI 커널

- **저비트 LUT-GEMM, 온라인 Softmax 및 PagedAttention**: Jianyu Wei, Shijie Cao, Ting Cao, Lingxiao Ma, Lei Wang, Yanyong Zhang, Mao Yang (ACM EuroSys 2025), [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://doi.org/10.1145/3689031.3696099) ([arXiv:2407.00088](https://arxiv.org/abs/2407.00088)); Maxim Milakov & Natalia Gimelshein (2018), [*Online Normalizer Calculation for Softmax*](https://arxiv.org/abs/1805.02867); Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, et al. (ACM SOSP 2023), [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://doi.org/10.1145/3600006.3613165) — `src/tile/lut.xu`, `src/tile/pipe.xu`, `src/xu/lower/lower_tensor_attn.xu`에 구현.
- **현대 신경망 아키텍처 및 최적화 프리미티브**: Ashish Vaswani et al. (NeurIPS 2017), [*Attention Is All You Need*](https://arxiv.org/abs/1706.03762); Jianlin Su et al. (2021), [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864); Bowen Peng et al. (ICLR 2024), [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071); Biao Zhang & Rico Sennrich (NeurIPS 2019), [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467); Noam Shazeer (2020), [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202); Albert Gu & Tri Dao (2023), [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752); Angelos Katharopoulos et al. (ICML 2020), [*Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention*](https://arxiv.org/abs/2006.16236); Edward J. Hu et al. (ICLR 2022), [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685); Ilya Loshchilov & Frank Hutter (ICLR 2019), [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101); John Schulman et al. (2017), [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347); Rafael Rafailov et al. (NeurIPS 2023), [*Direct Preference Optimization*](https://arxiv.org/abs/2305.18290); Zhihong Shao et al. (2024), [*DeepSeekMath (GRPO)*](https://arxiv.org/abs/2402.03300) — `src/tensor/ops.xu`에 구현.

## 🤝 커뮤니티 및 라이선스

- ⭐ **[xulang-org/xu](https://github.com/xulang-org/xu)에 스타를 눌러** 릴리스와 컴파일러 마일스톤을 팔로우하세요.
- 💬 **이슈 제보나 아이디어 제안**은 [GitHub Issues](https://github.com/xulang-org/xu/issues)에서 남길 수 있습니다.
- 🛠️ **기여하기**: 저장소를 포크하고 `dev` 브랜치에서 작업한 뒤 [CONTRIBUTING.md](CONTRIBUTING.md)에 따라 Pull Request를 열어 주세요.

[MIT 라이선스](LICENSE)에 따라 배포됩니다.
