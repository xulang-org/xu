<p align="center">
  <a href="https://xulang.org/zh"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu 编程语言</h1>

<p align="center">
  <b>零 GC 系统级性能、推导式所有权与原生并发 —— 从裸机操作系统内核到 AI 推理与原生应用</b><br>
  <sub>自研多架构后端的自举 AOT 系统编程语言 —— 无 LLVM 依赖、无垃圾回收停顿、无显式生命周期标注地狱。</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <b>简体中文</b> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Xu_Commercial_1.0-blue.svg" alt="License"></a>
  <a href="https://xulang.org/zh"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/zh/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-161%20Workloads%20%7C%206%20Platforms-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org/zh/playground">🌐 <b>在线演练场（免安装）</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/zh/benchmarks">⚡ <b>六平台跨语言横测看板</b></a> &nbsp;•&nbsp;
  <a href="#-快速上手">🚀 <b>30 秒快速上手</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.zh-CN.md">📋 <b>版本说明</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>下载安装包</b></a>
</p>

---

> **正式 SDK 下载**：[GitHub Releases](https://github.com/xulang-org/xu/releases) — 详细更新日志、平台边界与迁移指南见 [版本说明 (Release Notes)](RELEASES.zh-CN.md)。

## ⚡ 一眼看懂 Xu

### 1. 结构化并发、零拷贝不相交视图与符号化错误流

兼得编译期借用安全与多核 M:N 并行 —— 没有 GC 停顿，没有铺屏的 `if err != nil`，也无需手写生命周期参数：

```xu
@main
#errors

// 符号流控制：<< 返回，>> 抛错；告别 if err != nil 样板与 unwrap() 崩溃风险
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
    // 词法结构化并发 + 零拷贝不相交可变切片视图（零 GC）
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

### 2. 编译期线性资源契约（`@obligation`）与路径敏感字段借用

编译期强制验证锁、租约、FFI 句柄在每条控制流路径上均被显式释放（遗漏即报错 `XU024`），同时支持对同一结构体不同字段并发可变借用：

```xu
@main

// 编译期线性义务契约：任何分支忘记调用 .release() 将在编译期报错 (XU024)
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
    // 路径敏感不相交结构体字段并发可变借用（无需手写生命周期标注）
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

> **内存与硬件边界**：常规业务代码采用隐式所有权推导（`&x` 共享借用、`$x`/`$&x` 独占可变借用）与确定性作用域析构，零 GC。仅在最底层 5%（操作系统内核、MMIO 驱动、C FFI）通过显式 `unsafe { ... }` 隔离 `*raw T` 裸指针、`volatile_read` / `volatile_write`、`@repr("C", align: N)`、`@repr("C", packed)` 与 `$freestanding`。详见[内存模型指南](https://xulang.org/zh/docs/lang/memory/)。

---

## 🎯 为什么选择 Xu？六大核心差异化能力

1. **零 GC 静态所有权，无“显式生命周期标注地狱”**
   编译期所有权与借用推导、512 进制路径敏感不相交字段借用、`Opt#&T` 引用载荷枚举、非拥有 `split_mut`（`[$]T`）切片视图、Perceus 启发式切片原地复用（`opt_drop_reuse`），以及编译期 `@obligation` / `@acquire` / `@release` 线性资源契约。
2. **原生 M:N 多核并发与结构化作用域**
   Linux / macOS / Windows（x64 与 ARM64）默认启用多核 M:N 调度器，配合调用图有界 16 KiB 微协程、栈-栈零拷贝通道会合、`xu.scope` 词法作用域借用与 `sync.Shared#T` 原子引用计数共享句柄。
3. **直观清晰的符号化控制流与错误处理**
   `<<` 返回、`>>` 抛错、`>>>` 传播、`>>> (err) { ... }` 就地安全处理、`<-` 跳出、`->` 继续、`<<<` 退出；字符串采用 `${name}` 插值并保留裸 `$` 为字面量。
4. **零 LLVM 依赖的自举多架构 AOT 编译器**
   自举定点校验编译器直接发射原生机器码：Mach-O（内置 ad-hoc 签名）、ELF（PIE/RELRO/CET）、PE32+（`.pdata`/`.xdata`）、XuOS `.xex`、`wasm32-wasi`、UEFI 与裸机 MCU ELF32（`thumbv7em`、`riscv32imac`、`xtensa-esp32`）。常见独立原生可执行文件仅约 32–50 KiB，内置 `--fast` 快编译档、`-j N` 并行代码生成、PGO 与 `--tensor-fusion`。
5. **一门语言打通软硬件全栈**
   从 `$freestanding` 与 25 个 `#core/*` 内核/硬件模块（MMU、NVMe、AHCI、xHCI、VirtIO、GICv3、PSCI、SBI）和 C FFI（`xu cbind`），到 `#simd` / `#tile` / `#tensor` 与多后端 GPU（`Metal`、`CUDA`、`Vulkan`）、纯 Xu 后量子与国密密码学（`ML-KEM`、`ML-DSA`、`BLAKE3`、`HPKE`、`SM2/3/4/9`）、原生桌面（`--desktop`）与移动（`--phone`）UI 及 XACP 控制协议。
6. **单二进制闭环开发工具链**
   集成 `build`、`run`、`check`（`--diag-format=json`）、`test`、`debug`（DWARF + LLDB/GDB）、`introspect`、`cbind`、`init` / `get` / `install`（MVS + `xu.lock` + `--frozen`）、`fmt`、`doc`、`map`、`doctor`、`native`、`xacp`、`lsp`、`setup` 与 `update`。

---

## ⚖️ 主流系统语言硬核对比

| 维度 | C / C++ | Zig | Rust | Go | **Xu** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **内存模型与安全** | 手动 `malloc`/`free`<br>*(UB / UAF 风险)* | 手动 + 显式 `Allocator`<br>*(运行期安全模式，无借用检查器)* | 编译期所有权<br>*(需显式 `'a` 生命周期标注)* | 追踪式 GC<br>*(STW 停顿与内存开销)* | **编译期所有权 + 隐式借用推导**<br>*(零 GC、`@obligation` 线性校验、无 `'a` 语法)* |
| **运行时与二进制体积** | 零运行时（约 16–50 KiB） | 零隐式运行时（约 50–500 KiB） | 极小运行时（约 400+ KiB） | 较重 GC + 调度器（约 2+ MiB） | **零 GC，极简原生体积（典型约 32–50 KiB）** |
| **并发模型** | OS 线程 / 外部库 | OS 线程 / 显式 I/O | OS 线程 / `async` 运行时 *(函数染色)* | 原生 Goroutine + Channel | **原生多核 M:N `xu` 协程 + `chan` + `xu.scope`** |
| **错误与控制流** | 错误码 / 异常 | 错误联合 (`try` / `catch`) | `Result<T, E>` + `?` | `if err != nil` | **符号流 `<<` / `>>` / `>>> (err)` / `<-` / `->`** |
| **编译器与交叉编译** | GCC / Clang + 外部 sysroot | 内置交叉编译（LLVM + 自研后端） | LLVM + `rustup` 目标链 | 内置交叉编译（不含 CGo） | **自举 AOT，零 LLVM，全目标后端开箱内置** |
| **泛型与编译期计算** | 模板 / 宏 | 一等 `comptime` | Trait + 过程宏 | 泛型（非完全单态化） | **单态化 `#T` 泛型 + `if const` / `for const` / `@fields(T)`** |
| **裸机与内核开发** | 原生支持（全局 unsafe） | 原生支持（freestanding + `@asm`） | `no_std`（生命周期与 unsafe 较重） | 不适合内核开发 | **原生 `$freestanding` + 25 个 `#core/*` + 隔离 `unsafe`** |
| **工具链与包管理** | 分散（CMake/Make/Conan） | `zig build` + zon 包管理 | 统一（`cargo`） | 统一（`go`） | **单二进制工具链 + MVS `xu.xun` / `xu.lock`** |
| **内置生态与电池** | 极简 libc/STL | 精简标准库 | 精简标准库 + crates.io | 丰富网络标准库 | **丰富标准库 + 后量子/国密 + `#simd`/`#tensor` + UI/GPU/XACP** |

---

## 🌍 全栈实战：基于 Xu 构建的真实系统生态

以下是使用 Xu 真实构建并持续演进的核心项目矩阵：

| 项目 | 工程验证方向 |
| :--- | :--- |
| [**XuOS (`xuos`)**](https://github.com/xulang-org/xuos) | 纯 Xu 编写的独立 x86_64 混合微内核操作系统，完成 60 项硬件实测的 XNU/Darwin + POSIX 子系统（SMP、VFS、TCP/IP、Mach IPC、`.xex` 加载器）。 |
| [**官方扩展包 (`packages`)**](https://github.com/xulang-org/packages) | **55 个官方扩展包（`v1.63.1`）**：MySQL、PostgreSQL、纯 Xu `dlopen` SQLite、Redis、Kafka、S3、OpenAI/Anthropic/Gemini、MCP、A2A、Agent、RAG、Guardrails、Eval、`voice_tts` 及多后端 GPU（`gpu`、`metal`、`llm_metal`、`cuda_native`、`vulkan_native`）。 |
| [**XuMedia (`xum`)**](https://github.com/xulang-org/xum) | GPU 优先的纯 Xu 多媒体音视频处理与广电级播控引擎。 |
| [**Nexus (`nexus`)**](https://github.com/xulang-org/nexus) | 纯 Xu 2D/3D 游戏引擎（`#gpu` + `#window`，PBR + CSM 阴影、3D 碰撞物理、GLB/OBJ/STL 导入、原生编辑器）。 |
| [**Fatext (`fatext` / `fatext-cli`)**](https://fatext.com) | 面向人类与 AI Agent 的后量子端到端加密网络（`ristretto255` 环签名、混合 `X25519 + ML-KEM-768` PQ-TreeKEM、纯 Xu TLS 1.3 + ACME v2）。 |
| [**跨语言基准 (`bench`)**](https://github.com/xulang-org/bench) | **161 项跨语言工作负载**（Xu 零失败），覆盖六大 OS × 架构 CI 平台，与 C（Clang）、Rust（`rustc`）、Go 同台实测（`macos-arm64` 全套几何均值：`1.00x` C、`0.92x` Rust、`0.59x` Go）。 |
| [**官方示例**](https://github.com/xulang-org/examples) · [**VS Code / Cursor 插件**](https://github.com/xulang-org/vscode-xu) · [**官网**](https://github.com/xulang-org/xulang-org) | 可运行示例集（含本地 GGUF 大模型推理）、`xu-lsp` 编辑器集成与 [xulang.org](https://xulang.org/zh) WebAssembly 在线演练场。 |

---

## 🚀 快速上手

### 1. 浏览器免安装在线演练场

直接访问 **[xulang.org 在线演练场](https://xulang.org/zh/playground/)**。WebAssembly 沙箱支持核心语法、借用诊断、协作式通道与画布 UI 示例；多核并行、原生网络、C FFI、GPU 与桌面应用请使用原生 SDK。

### 2. 一键安装原生 SDK

- **macOS / Linux**：
  ```bash
  curl -fsSL https://xulang.org/install.sh | bash
  ```
- **Windows（PowerShell 或自绘图形向导）**：
  ```powershell
  irm https://xulang.org/install.ps1 | iex
  ```
  或前往 [GitHub Releases](https://github.com/xulang-org/xu/releases) 下载 `xu-setup-windows-x64.exe`（零依赖图形向导）或 `xu-setup-windows-arm64.exe`（`--yes`）。

### 3. 30 秒体验编译、测试与交叉编译

```bash
xu init hello_xu && cd hello_xu
xu run .                                           # 即时编译运行
xu test .                                          # 执行 fn test_* 测试套件
xu build . -o hello_xu                             # 默认优化原生 AOT 可执行文件
xu build . --target linux-arm64 -o hello_arm64     # 零外部配置交叉编译
xu build . --target wasm32-wasi -o hello.wasm      # WebAssembly WASI 目标
```

### 4. 桌面应用、移动应用与裸机内核

```bash
# 原生桌面应用打包（macOS .app、Windows .exe、Linux ELF；支持组合 --xacp）
xu build app/ --desktop -o MyApp

# 移动应用项目生成（iOS 真机/模拟器与 Android ARM64；--phone-profile ui|game）
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android

# 独立裸机操作系统内核脚手架（约 2 KiB ELF 镜像，一键 QEMU 启动）
xu init --baremetal my_os && cd my_os && make qemu
```

详见 [CLI 参考](https://xulang.org/zh/docs/cli/)、[桌面 UI 指南](https://xulang.org/zh/docs/ui/)、[移动应用说明](src/ui/host/phone/README.md) 与 [操作系统与裸机指南](https://xulang.org/zh/docs/os/)。

---

## 🗺️ 项目路线图

以正式发布 SDK 为基线；各目标平台运行边界见 [限制与现状](https://xulang.org/zh/docs/status/)。

- [x] **零 LLVM 自举原生 AOT 编译器**：自举定点校验，原生发射 ARM64、x86-64、LoongArch64、RISC-V 64、XuOS `.xex`、WASI、UEFI 及 MCU ELF32（`thumbv7em`、`riscv32imac`、`xtensa-esp32`）
- [x] **精确所有权、借用推导与线性义务契约**：512 进制路径敏感字段借用、`Opt#&T` 引用枚举、`split_mut`（`[$]T`）、`opt_drop_reuse`、`@obligation` / `@acquire` / `@release` 及 `XU_DEBUG_FREE` 分配器校验
- [x] **多核 M:N 并发与结构化作用域**：Linux / macOS / Windows 默认多核 M:N 调度器、16 KiB 有界栈微协程、零拷贝会合通道、`xu.scope` 与 `sync.Shared#T`
- [x] **编译器与优化器管线**：`--fast` 快编译档、`-j N` 并行代码生成、PGO、优先级贪心寄存器分配、NEON/AVX2 向量化、`--tensor-fusion`、跳转表与离线 Z3 MIR 等价校验
- [x] **裸机内核与硬件底座**：`$freestanding`、25 个 `#core/*` 模块（MMU、NVMe、AHCI、xHCI、VirtIO、GICv3/PSCI/SBI）、`@interrupt`、`@repr("C")`、内联 `asm!` 与 `xu init --baremetal`
- [x] **现代密码与后量子密码栈**：纯 Xu `ML-KEM`、`ML-DSA`、`HPKE`、`BLAKE3`、`ristretto255`、`ring`、`X25519`、`Ed25519`、TLS 1.3 及 `SM2/SM3/SM4/SM9/ZUC/GMTLS`
- [x] **原生 UI、GPU、AI 与 XACP**：桌面（`--desktop`）、移动端（`--phone`）、`#gpu`/`#window`、`#simd`/`#tile`/`#tensor`、55 个官方扩展包（`v1.63.1`）与 XACP 控制协议
- [x] **工程工具链与跨语言基准**：`xu debug`（DWARF + LLDB/GDB）、`xu introspect` + `xu-lsp 0.4.0`、`--diag-format=json`、`xu cbind`、MVS 可复现包管理及六平台 161 项跨语言横测（对比 C/Clang、Rust/`rustc` 与 Go）
- [ ] **全目标机运行验收**：持续扩展六大宿主 OS × 架构实机验收覆盖，以及交叉构建的 LoongArch64、RISC-V 与 MCU 开发板实测
- [ ] **公共包代理与透明校验基础设施**：部署公共 `XUPROXY` / `XUSUMDB` 服务与独立见证节点（客户端校验能力已内置）

---

## 📚 官方文档与治理策略

- **文档与教程**：[快速上手](https://xulang.org/zh/docs/start/) · [语法规范](https://xulang.org/zh/docs/lang/syntax/) · [内存模型](https://xulang.org/zh/docs/lang/memory/) · [并发模型](https://xulang.org/zh/docs/lang/concurrency/) · [CLI 与 XACP](https://xulang.org/zh/docs/cli/) · [API 文档](https://xulang.org/zh/api/) · [原生 FFI](https://xulang.org/zh/docs/native/)
- **项目规范**：[版本说明](RELEASES.zh-CN.md) · [安全策略 (`XU-CT-CONTRACT v1`)](SECURITY.md) · [稳定性与兼容性策略](STABILITY.md) · [贡献指南](CONTRIBUTING.md)
- **性能基准**：[六平台在线横测看板](https://xulang.org/zh/benchmarks) · [横测套件源码](https://github.com/xulang-org/bench)

## 📖 参考文献与致谢

Xu 的自举编译器、所有权与借用检查器、MIR 优化器、寄存器分配器、M:N 并发运行时、密码学套件、压缩与数值基础库以及张量/分块（Tile）内核站在程序设计语言、编译原理、系统软件、密码学、基础算法与机器学习数十年开创性研究之上。完整论文、技术规范与致谢清单见 [REFERENCES.md](REFERENCES.md)（每次正式发布前强制核对并更新）。

## 🤝 社区与许可

- ⭐ **点亮 Star**：关注 [xulang-org/xu](https://github.com/xulang-org/xu) 获取最新发布与编译器进展。
- 💬 **反馈与讨论**：欢迎在 [GitHub Issues](https://github.com/xulang-org/xu/issues) 提交缺陷报告或需求建议。
- 🛠️ **参与贡献**：欢迎外部开发者 Fork 仓库、从 `dev` 分支开发并按 [CONTRIBUTING.md](CONTRIBUTING.md) 提交 Pull Request。

本项目采用 [Xu Commercial License 1.0](LICENSE) 商业授权协议（个人学习、非商业与评估用途免费；任何商业、企业、生产环境使用及 AI/ML 训练与数据挖掘均需获取书面商业授权，详见 [xulang.org](https://xulang.org)）。
