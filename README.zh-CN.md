<p align="center">
  <a href="https://xulang.org"><img src="brand/xu_classic.svg" alt="Xu Logo" width="100" height="100"></a>
</p>

<h1 align="center">Xu 编程语言</h1>

<p align="center">
  <b>兼具 Go 的直观并发与 C/Rust 的无 GC 极致性能</b><br>
  <sub>专为高性能低延迟系统、微服务底层与现代轻量级应用打造的编译期内存安全语言</sub>
</p>

<p align="center">
  <a href="README.md">English</a> | <b>简体中文</b> | <a href="README.zh-TW.md">繁體中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a> | <a href="README.es.md">Español</a> | <a href="README.fr.md">Français</a> | <a href="README.de.md">Deutsch</a> | <a href="README.ru.md">Русский</a> | <a href="README.pt-BR.md">Português</a>
</p>

<p align="center">
  <a href="https://github.com/xulang-org/xu/releases"><img src="https://img.shields.io/github/v/release/xulang-org/xu?label=Release&color=0284c7" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-emerald.svg" alt="License"></a>
  <a href="https://xulang.org"><img src="https://img.shields.io/badge/Docs-xulang.org-rose" alt="Docs"></a>
  <a href="https://xulang.org/benchmarks"><img src="https://img.shields.io/badge/Benchmarks-153%20Workloads-amber" alt="Benchmarks"></a>
  <a href="https://github.com/xulang-org/xu/actions/workflows/sdk.yml"><img src="https://github.com/xulang-org/xu/actions/workflows/sdk.yml/badge.svg" alt="SDK CI"></a>
</p>

<p align="center">
  <a href="https://xulang.org">🌐 <b>在线 Playground（免安装试玩）</b></a> &nbsp;•&nbsp;
  <a href="https://xulang.org/benchmarks">⚡ <b>153 项跨语言横测看板</b></a> &nbsp;•&nbsp;
  <a href="#-零阻力快速上手-quick-start">🚀 <b>30 秒上手</b></a> &nbsp;•&nbsp;
  <a href="RELEASES.zh-CN.md">📋 <b>版本说明</b></a> &nbsp;•&nbsp;
  <a href="https://github.com/xulang-org/xu/releases">📦 <b>下载安装包</b></a>
</p>

---

> **正式 SDK 下载**：[GitHub Releases](https://github.com/xulang-org/xu/releases) — 详细更新记录、变更与迁移指南请查阅 [版本说明 (Release Notes)](RELEASES.zh-CN.md)。

## ⚡ 一眼看懂 Xu（Show, Don't Tell）

不用繁杂的配置，也不用死记晦涩的生命周期标注。一段 15 行代码感受 Xu 的现代语法风格：

```xu
@main
#errors

// 符号化流控制：<< 代替 return，>> 抛错；告别 Result/unwrap 嵌套
fn fetch_metric(task string) int {
    if task.len == 0 { >> errors.new("empty task name") }
    << task.len * 42
}

fn worker(task string, ch chan int) {
    val := fetch_metric(task) >>> (err) { << } // >>> 强制安全捕获，无 if err != nil 铺屏
    ch <- val                                  // 管道安全传递计算结果
}

fn main() int {
    ch := chan int{cap: 2}
    xu worker("latency", ch) // xu 原生关键字启动轻量级协程
    xu worker("memory", ch)
    println(<-ch + <-ch)     // 管道汇聚输出
    << 0                     // 确定性退出，无 GC 停顿，全静态 AOT 编译
}
```

> **直观爽点**：
> 1. **符号化流控制**：`<<` 返回、`>>` 抛错、`<<<` 退出，彻底告别沉冗的关键字。
> 2. **轻量错误捕获**：调用处通过 `>>> (err) { ... }` 强制就地处理或直接 `>>>` 传播，杜绝到处充斥的 `if err != nil` 样板代码与 `unwrap()` 崩溃风险。
> 3. **原生极简并发**：`xu worker()` 启动协程配合 `chan` 管道通信，心智像 Go 一样平易近人。
> 4. **编译期全静态安全**：基于所有权与借用推导，**无垃圾回收器（Zero-GC）**，没有 GC 停顿，内存极度精炼。

可写引用名 `r: $&T` 可满足 `&T` 期望：写 `read(r)` 或 `let view: &T = r`。
共享 view 及其后代存活到最后一次使用之前，父引用的冲突写入和移动会被拒绝；存储的 view 和调用结果也保留借用约束。
同一调用中的冲突共享与可写参数会被拒绝。隐式降级目前只支持局部引用名，且直接 pointee 类型必须相同。
可变绑定在声明处标记一次：`$x := value` 或 `let $x: T = value`，随后使用普通名称 `x`。
普通值的共享借用写 `&x`，可写借用写 `$&x`，对应引用类型为 `$&T`。
复用引用直接写 `r`，显式再借用写 `&*r`；普通值自动借用尚未实现。
底层硬件与裸机契约：操作系统内核与设备驱动使用裸指针 `*raw T`，解引用必须置于显式 `unsafe { ... }` 块中（如 `p := addr as *raw u32; unsafe { *p = val }`），借用推导图完全跳过裸指针；MMIO 交互内建 `volatile_read` / `volatile_write` 访存屏障；结构体支持 `@repr("C", align: N)` 精确对齐与 `@repr("C", packed)` 紧凑排布；裸机内核源码标记 `$freestanding` 彻底阻断宿主 syscall 与 libc。

当前借用与底层契约规则见[借用与内存模型指南](https://xulang.org/zh/docs/lang/memory/)。

---

## 🎯 痛点与“Why Xu?”

作为开发者，我们在系统级与高并发开发中常遇到两难抉择：

### 1. 现有方案的真实痛点

- **痛点一：垃圾回收（GC）的延迟抖动与内存膨胀**
  - *现状*：Go、Java 虽然开发效率高，但 GC 的毫秒级停顿（STW）与不可预测的内存回收尖刺，在高并发低延迟网关、交易系统或嵌入式场景中往往是致命隐患。
  - *Xu 解法*：**零 GC 运行时**。全静态 AOT 编译，采用编译期所有权模型追踪生命周期，作用域结束即确定性释放，无停顿、无抖动、内存极低。
- **痛点二：内存安全与“显式生命周期标注地狱”的冲突**
  - *现状*：C/C++ 手动管理内存极易发生野指针、内存越界与 UAF；Rust 虽具备内存安全，但显式生命周期参数（`'a`, `'b`）与复杂的类型体操让心智负担极大、编译漫长。
  - *Xu 解法*：**隐式所有权推导与借用检查**。无需在业务代码中书写复杂的生命周期标记，切片天然值隔离，在保障内存安全的同时兼顾直观与极简。
- **痛点三：样板代码铺屏与沉重的错误包装**
  - *现状*：Go 代码中三分之一以上是 `if err != nil`；Rust 的 `Result<T, E>` / `map_err` / 泛型封装增加了不少阅读成本。
  - *Xu 解法*：**符号流 `>>` 配合 `>>> (err) { ... }`**，语言层面提供最轻量、直观且具备强制安全约束的错误流。
- **痛点四：工具链碎片化与安装繁重**
  - *现状*：构建系统需要 CMake / Make / 各种包管理器来回折腾；Windows 与交叉编译环境配置繁复。
  - *Xu 解法*：**单一二进制闭环**。内置编译器、测试运行器、格式化器与自绘原生 Setup 安装向导，零第三方依赖。

### 2. 横向硬核对比

| 核心维度 | C / C++ | Go | Rust | **Xu** |
| :--- | :--- | :--- | :--- | :--- |
| **内存管理机制** | 手动 malloc/free<br>*(易引发内存泄漏与野指针)* | 运行时垃圾回收 (GC)<br>*(存在 STW 停顿与内存膨胀)* | 编译期所有权模型<br>*(需显式生命周期标注)* | **编译期所有权<br>(零 GC / 自动确定性回收)** |
| **运行时开销** | 极低（零开销抽象） | 较重（GC 引擎 + 调度器协程栈） | 极低（零开销抽象） | **极低（零运行时 GC / 纯原生机器码）** |
| **开发心智负担** | 易产生内存越界与并发 UB | 语法平实，但 `nil` 隐患多 | 陡峭（生命周期 `'a` / 借用抗争） | **极低（无生命周期标记 / 直观符号流）** |
| **并发编程模型** | 原生线程 / 第三方库 | CSP 协程 (`go`) + 管道 (`chan`) | 线程 / Async 运行时 (引入函数染色) | **原生轻量协程 (`xu`) + 强类型管道 (`chan`)** |
| **错误处理语法** | 错误码 / 异常 *(破坏控制流)* | `if err != nil` *(样板代码冗余)* | `Result<T, E>` + `?` 运算符 | **符号流：`>>` 抛错 + `>>> (err)` 强制就地安全处理** |
| **控制流表达** | `return` / `break` / `continue` | `return` / `break` / `continue` | `return` / 隐式尾表达式 | **统一符号流：`<<` 返回 / `>>` 抛错 / `<-` 跳出** |
| **工具链集成度** | 分散 (CMake/Make/Conan 拼装) | 一体化开箱即用 | 一体化 (Cargo) | **单二进制闭环 (编译/测试/格式化/文档一体化)** |
| **跨平台安装** | 需配置繁杂编译器工具链 | 安装包 / 手动配置环境变量 | 依赖 rustup / 跨平台网络脚本 | **单文件原生自绘向导 / 一键全局免配置** |
| **裸机与内核开发** | 手动管理链接/汇编，无安全约束 | 不支持 (强绑定 GC 与调度运行时) | 支持 (`no_std`)，但生命周期标注沉重 | **原生支持 (`freestanding` / `#core`)<br>零 GC 确定性析构 + 隐式生命周期推导** |

---

## 🚀 零阻力快速上手 (Quick Start)

### 选项 1：浏览器免安装秒玩

无需在本地配置环境，直接访问 **[xulang.org 在线演练场](https://xulang.org/zh/playground/)**。纯客户端 WebAssembly 沙箱支持 Xu 的部分能力，包括基础类型、控制流、结构体、借用诊断和协作式信道调度。具体范围见演练场的能力说明；真实多线程、网络 I/O、原生 C FFI 和桌面 UI 需要安装原生 SDK。

### 选项 2：一行命令极速安装（推荐）

Xu 提供包含编译器、工具链与标准库的**单文件原生安装包**，自动持久化配置系统环境变量：

- **macOS / Linux**（终端一行命令）：
  ```bash
  # 自动检测平台下载并一键安装配置
  curl -fsSL https://xulang.org/install.sh | bash
  ```
  *或者直接在 [Releases](https://github.com/xulang-org/xu/releases) 下载独立程序执行：*
  ```bash
  chmod +x xu-setup-linux-x64 && ./xu-setup-linux-x64 -y
  ```

- **Windows**（命令行或双击自绘图形向导）：
  - **图形界面**：在 [Releases](https://github.com/xulang-org/xu/releases) 下载 `xu-setup-windows-x64.exe`，直接双击运行零依赖自绘向导，一键完成安装；
  - **ARM64 命令行安装器**：下载 `xu-setup-windows-arm64.exe`，在普通 PowerShell 终端执行 `.\xu-setup-windows-arm64.exe --yes`。SDK 安装器声明以当前用户权限启动；为所有用户安装仍需管理员权限。
  - **PowerShell 一行命令**：
    ```powershell
    irm https://xulang.org/install.ps1 | iex
    ```

> 打开新终端，输入 `xu --version`，即可在全局任意目录调用。

### 选项 3：30 秒运行 Hello World

```bash
# 1. 创建源文件
cat << 'EOF' > main.xu
@main

fn main() int {
    println("Hello, World! Welcome to Xu.")
    << 0
}
EOF

# 2. 极速即时运行
xu run main.xu

# 3. 静态 AOT 构建优化独立机器码二进制
xu build main.xu -o myapp
./myapp
```

### 官方文档

- [快速上手](https://xulang.org/zh/docs/start/)
- [CLI 参考](https://xulang.org/zh/docs/cli/)，包括优化、测试和 XACP
- [标准库与扩展包 API](https://xulang.org/zh/api/)
- [原生模块和借用 span](https://xulang.org/zh/docs/native/)
- [本地 LLM 推理示例](https://github.com/xulang-org/examples/blob/main/llm_engine/README.md)，适用于开发版编译器
- [安全策略](SECURITY.md) — 漏洞上报、二进制加固与 `XU-CT-CONTRACT v1` 边界说明
- [稳定性与兼容性策略](STABILITY.md) — v1.0 SemVer 承诺、平台支持分级与 API 稳定性分级

文档和 API 源码统一维护在 [xulang-org/xulang-org](https://github.com/xulang-org/xulang-org)。

---

## Phone 应用

Xu 可生成面向 ARM64 iOS 真机、iOS 模拟器与 Android 的应用项目。

```sh
xu build app/ --phone --target ios-simulator-arm64 --bundle-id org.example.app -o build/ios
xu build app/ --phone --target android-arm64 --bundle-id org.example.app -o build/android
```

生成目录包含平台构建脚本和已编译的 Xu 原生应用对象。`#ui/phone` 提供触摸热区、底部导航、
自适应页面骨架、卡片列表、深浅主题与底部弹层。UI 通过系统 WebView 中的
本地 Canvas 绘制 Draw 帧，并支持通过系统输入法输入文本。依赖、签名和能力范围见
[Phone 使用说明](src/ui/host/phone/README.md)及[手机界面示例](https://github.com/xulang-org/examples/blob/main/phone_gallery/README.md)。

---

## 🖥️ 操作系统内核与裸机开发 (Baremetal OS & Kernel Development)

Xu 原生支持**操作系统内核、嵌入式固件与裸机驱动开发**。通过严格隔离的分层架构，既能在常规业务代码中维持**零 GC 确定性析构**与**隐式所有权推导（无手写生命周期标注）**，又能在底层 5% 代码中通过受控的硬件契约直达底层微架构：

* **Freestanding 无宿主模式**：
  * 支持源码级指令 `$freestanding`、清单配置 `xu.xun`（`profile: freestanding`）或 CLI 参数 `--profile=freestanding` / `--no-std`，彻底阻断宿主操作系统 syscall、运行时调度器与 libc 依赖。
* **严格隔离的底层硬件契约**：
  * **裸指针类型 `*raw T`**：解引用必须置于显式 `unsafe { ... }` 块中，借用推导图完全跳过裸指针，零侵入常规应用开发；
  * **Volatile MMIO 屏障**：内建 `volatile_read` 与 `volatile_write`，严密防范死代码消除（DCE）与循环不变量外提（LICM）；
  * **精确内存排布控制**：`@repr("C", align: 4096)` 控制 4KB 对齐页表（PML4 / Page Directory），`@repr("C", packed)` 控制硬件网络帧与控制块无填充紧凑排布。
* **纯静态核心库（`#core`）**：
  * `#core/arch`：CPU 特权指令（`cli`、`sti`、`hlt`、`pause`、`wfi`）、控制寄存器读写（`read_cr2/cr3`、`write_cr3`、`invlpg`、`set_vbar`、`set_trap_vector`）、IDT 中断门管理（`load_idt`）、8259A PIC 重映射（`pic_remap`）与 8254 PIT 定时器初始化；
  * `#core/sync`：硬件中断安全自旋锁 `IrqSpinlock` 与 `Spinlock`，利用 RAII 守卫 `IrqGuard` / `SpinGuard` 在作用域退出时**确定性自动释放并恢复中断（零 GC）**；
  * `#core/task`：跨架构 192 字节 16 字节对齐的 `TaskContext`、原子上下文切换（`switch_context`）、全寄存器异常栈帧快照（`TrapFrame`）与系统调用入口（`syscall_entry`）；
  * `#core/virtio`：纯静态 VirtIO MMIO 驱动框架、VirtQueue 描述符环、`VirtioBlkDriver`（磁盘块设备）与 `VirtioNetDriver`（虚拟网卡）；
  * `#core/mem` & `#core/alloc`：零分配内存原语（`memset`/`memcpy`/`memcmp`）与可插拔全局分配器契约（`GlobalAlloc`）。
* **一键生成内核工程脚手架**：
  ```bash
  # 初始化全新的裸机内核工程（自动生成 xu.xun、main.xu、linker.ld 与跨架构 Makefile）
  xu init --baremetal my_os
  cd my_os

  # 一键构建多架构纯净裸机内核 ELF（镜像仅 1.9 KB ~ 2.4 KB）
  make
  # 或在 QEMU 模拟器中即刻启动
  make qemu
  ```

---

## 🗺️ 项目路线图 (Roadmap)

以下以已发布的正式 SDK 为基线，区分已交付能力与后续工作。各目标的运行边界见[限制与现状](https://xulang.org/zh/docs/status/)。

- [x] **纯 Xu 自举与原生 AOT**：以已发布 Xu SDK 为种子，验证自举固定点；直接生成原生机器码与 WebAssembly
- [x] **编译期所有权与借用推导**：确定性资源回收；0.9.4 补齐嵌套表达式与循环回边的借用检查
- [x] **原生协程与管道并发**：`xu` 关键字轻量调度 + 强类型 `chan` 信道机制；100/100 轮多任务并发 select 门禁收口
- [x] **国密算法完整性与工程收口**：SM2/SM3/SM4/SM9 算法全量通过；SM9 双线性对栈帧压降 71.5% 且零编译告警
- [x] **极简符号流控制**：`<<` 返回、`>>` 抛错与 `>>> (err) { ... }` 强制就地处理
- [x] **多平台代码生成**：Windows / macOS / Linux、ARM64 / x64 / LoongArch64 / RISC-V、WASM 及裸机目标
- [x] **操作系统内核与裸机开发支持**：Freestanding 编译配置、`#core` 纯静态子集（arch/mem/sync/task/alloc/virtio）、中断安全自旋锁、原子上下文切换、VirtIO 驱动以及一键裸机脚手架 (`xu init --baremetal`)
- [x] **SDK 安装与自更新**：Windows 安装向导、macOS PKG、跨平台单文件 Setup 与 `xu up/update`
- [x] **可复现模块依赖**：`init/get/install`、MVS、锁文件/vendor、代理、离线/冻结构建与固定公钥校验客户端
- [x] **LSP 与编辑器集成**：`xu-lsp`、VS Code/Cursor 扩展；诊断、成员补全、签名提示、悬停、定义、引用、文档/工作区符号、代码操作、内联提示、重命名与格式化
- [x] **泛型与 SSA 优化基础**：泛型单态化、移除 4 类型参数限制、标量 SSA 提升、ARM64 SSA 循环内核与循环旋转
- [x] **编译器诊断与验证**：逐 pass MIR 验证、MIR 导出、模式命中统计与具名模式开关
- [x] **主流基础设施生态包**：独立 packages 模块提供 MySQL、Postgres、Redis、ClickHouse、Kafka、SQLite 等 29 个扩展包
- [x] **可追溯的跨语言横测**：153 项负载、六个 ARM64/x86-64 平台，保留实际编译器版本、来源与输出校验
- [x] **集成交互式源代码调试器**：`xu debug` 支持 DWARF 源码断点、调用栈、LLDB/GDB 强类型局部与复合类型变量检视、自动化批处理模式及符号化 panic 回溯
- [x] **优化器进一步扩展**：结构体 Record SSA 标量提升准入证明闭环、TVM 风格 Tile 切块规划、低比特 LUT-GEMM 与算子流水线融合
- [ ] **完整目标机运行验收**：原生 SDK 安装门禁覆盖 macOS ARM64/x64、Linux ARM64/x64 与 Windows x64/ARM64；继续补齐各目标的库、网络、并发和桌面运行检查。LoongArch64 与 RISC-V SDK 通过交叉编译交付。
- [ ] **公共包基础设施**：固定公钥校验、MVS 与代理/vendor 客户端已实现；公共代理/校验服务及独立见证仍需单独部署与可用性验收。

---

## 🌟 加入社区与支持我们

Xu 是一门开放透明、面向未来的现代系统编程语言。如果你也认同“**无 GC 的极致性能 + 直观极简的心智体验**”，欢迎加入我们！

- ⭐ **Star 支持**：如果 Xu 给你带来了启发，请在 [GitHub 仓库](https://github.com/xulang-org/xu) 右上角点一颗 **Star**，这是对我们最大的激励！
- 💬 **反馈与讨论**：有任何特性建议或发现 Bug？欢迎提交 [GitHub Issues](https://github.com/xulang-org/xu/issues) 与核心开发团队直接交流。
- 🤝 **参与贡献与提交 PR**：欢迎社区开发者参与贡献！请 Fork 本仓库、从 `dev` 分支创建任务分支，并参照 [CONTRIBUTING.md](CONTRIBUTING.md) 提交 [Pull Request](https://github.com/xulang-org/xu/pulls)。
- 📊 **横测大看板**：了解更多关于 CPU 吞吐与内存占用的严苛对比，详见 [xulang.org/benchmarks](https://xulang.org/benchmarks)。
- 📚 **完整文档**：查阅详尽的语法手册与进阶示例，请访问 [xulang.org 官方网站](https://xulang.org)。

---

## 📚 参考论文与致谢

Xu 的编译器优化器、代码生成器、Tile 与张量算子内核、运行时、标准库以及纯 Xu LLM 引擎中的多项实现，均参考并借鉴了以下学术论文与技术设计，在此进行独立参考实现。衷心感谢各位作者与研究者的开源精神与卓越贡献，推动了编译器、系统软件与机器学习基础设施的持续演进。

### 编译器优化与代码生成

- **SLP 自动向量化**（`src/xu/mir/opt_slp.xu`）：Samuel Larsen & Saman Amarasinghe, [*Exploiting Superword Level Parallelism with Multimedia Instruction Sets*](https://doi.org/10.1145/349299.349320), PLDI 2000 — 128 位基本块内 SLP 自动向量化参考实现。
- **Ext-TSP 基本块布局**（`src/xu/mir/opt_cfg.xu`）：Andy Newell & Sergey Pupyrev, [*Improved Basic Block Reordering*](https://arxiv.org/abs/1809.04676), IEEE Transactions on Computers 2020（[DOI](https://doi.org/10.1109/TC.2020.2982888)）— Extended-TSP 热链合并基本块重排参考实现。
- **PGO 二进制函数布局重排**（`src/xu/driver/driver.xu`、`src/xu/driver/pgo.xu`、`src/xu/mir/opt_cfg.xu`）：Maksim Panchenko, Rafael Auler, Bill Nell & Guilherme Ottoni, [*BOLT: A Practical Binary Optimizer for Data Centers and Beyond*](https://arxiv.org/abs/1807.06735), CGO 2019（[DOI](https://doi.org/10.1109/CGO.2019.8661201)）— 基于 Profile 的函数聚类与冷块外置布局参考设计。
- **静态分支频率与边权估算**（`src/xu/mir/opt_cfg.xu`）：Youfeng Wu & James R. Larus, [*Static Branch Frequency and Program Profile Analysis*](https://doi.org/10.1145/192724.192725), MICRO 1994 — CFG 静态边权估算参考实现。
- **静态分支预测与调用点加权**（`src/xu/codegen/regalloc.xu`）：Thomas Ball & James R. Larus, [*Branch Prediction For Free*](https://doi.org/10.1145/155090.155119), PLDI 1993 — 寄存器分配调用点加权启发式参考实现。
- **关联跳跃线程化**（`src/xu/mir/opt_jump_thread.xu`）：Rastislav Bodík, Rajiv Gupta & Mary Lou Soffa, [*Interprocedural Conditional Branch Elimination*](https://doi.org/10.1145/258915.258929), PLDI 1997 — 基于支配关系与值域的关联跳跃线程化参考实现。
- **循环不变地址寄存器提升**（`src/xu/mir/opt_licm.xu`）：John Lu & Keith D. Cooper, [*Register Promotion in C Programs*](https://doi.org/10.1145/258915.258943), PLDI 1997 — 循环不变地址寄存器提升参考实现。
- **迭代式快速支配树算法**（`src/xu/mir/opt_gvn.xu`、`src/xu/mir/opt_jump_thread.xu`）：Keith D. Cooper, Timothy J. Harvey & Ken Kennedy, [*A Simple, Fast Dominance Algorithm*](https://scholarship.rice.edu/handle/1911/96345), Rice University TR-06-33870 (2001/2006) — 直接支配树计算参考实现。
- **支配树全局值编号（GVN）**（`src/xu/mir/opt_gvn.xu`）：Preston Briggs, Keith D. Cooper & L. Taylor Simpson, [*Value Numbering*](https://doi.org/10.1002/%28SICI%291097-024X%28199706%2927:6%3C701::AID-SPE104%3E3.0.CO;2-0), Software—Practice & Experience 1997 — 作用域支配树 GVN 参考实现。
- **线性扫描寄存器分配与生命周期空洞**（`src/xu/codegen/regalloc.xu`）：Massimiliano Poletto & Vivek Sarkar, [*Linear Scan Register Allocation*](https://doi.org/10.1145/330249.330250), ACM TOPLAS 1999；Christian Wimmer & Hanspeter Mössenböck, [*Optimized Interval Splitting in a Linear Scan Register Allocator*](https://doi.org/10.1145/1064979.1064998), VEE 2005 — 带生命周期空洞的线性扫描寄存器分配参考实现。
- **常量整数除法与取余优化**（`src/xu/mir/opt_divc.xu`）：Torbjörn Granlund & Peter L. Montgomery, [*Division by Invariant Integers using Multiplication*](https://doi.org/10.1145/773473.178249), PLDI 1994（配合 Henry S. Warren Jr., *Hacker's Delight* 第 10 章）— 有符号常量整数除余降级参考实现。

### Tile 编译、张量内核与 LLM 推理 / 后训练

- **张量编译与 Tile 切块规划**（`src/tile/mod.xu`、`src/tile/dlpack.xu`）：Tianqi Chen et al., [*TVM: An Automated End-to-End Optimizing Compiler for Deep Learning*](https://arxiv.org/abs/1802.04799), OSDI 2018 — Tile 切块规划与 DLPack 零拷贝张量互操作参考借鉴。
- **微架构感知的 Tile 调优画像**（`src/tile/profile.xu`）：Junru Shao et al., [*Tensor Program Optimization with Probabilistic Programs*](https://arxiv.org/abs/2205.13603)（MetaSchedule）, NeurIPS 2022；Perry Gibson & José Cano, [*Transfer-Tuning: Reusing Auto-Schedules for Efficient Tensor Program Code Generation*](https://arxiv.org/abs/2201.05587), PACT 2022 — 将缓存层次 Tile 参数与微内核发射解耦的参考设计。
- **低比特查表矩阵乘法（LUT-GEMM）**（`src/tile/lut.xu`）：Jianyu Wei et al., [*T-MAC: CPU Renaissance via Table Lookup for Low-Bit LLM Deployment on Edge*](https://arxiv.org/abs/2407.00088), EuroSys 2025 — 4-bit / 2-bit 查表矩阵乘法参考实现。
- **算子流水线融合与在线 Softmax 归约**（`src/tile/pipe.xu`、`examples/llm_engine/main.xu`）：Yifan Zhao, Egan Johnson, Prasanth Chatarasi, Vikram Adve & Sasa Misailovic, [*Neptune: Advanced ML Operator Fusion for Locality and Parallelism on GPUs*](https://arxiv.org/abs/2510.08726), arXiv 2025；Maxim Milakov & Natalia Gimelshein, [*Online normalizer calculation for softmax*](https://arxiv.org/abs/1805.02867), arXiv 2018 — 算子链融合与单遍在线 Softmax 归一化参考实现。
- **PagedAttention 分页 KV 缓存**（`examples/llm_engine/main.xu`、`src/xu/mir/lower_tensor_attn.xu`、`src/xu/mir/ai/attention.xu`）：Woosuk Kwon et al., [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://arxiv.org/abs/2309.06180), SOSP 2023 — 分页 KV 缓存与 SIMD 分页注意力内核参考实现。
- **Transformer、状态空间模型与低精度量化基础算子**（`src/tensor/ops.xu`、`src/tensor/float.xu`、`examples/llm_engine/main.xu`）：
  - Jianlin Su et al., [*RoFormer: Enhanced Transformer with Rotary Position Embedding*](https://arxiv.org/abs/2104.09864)（RoPE）, Neurocomputing 2024。
  - Bowen Peng et al., [*YaRN: Efficient Context Window Extension of Large Language Models*](https://arxiv.org/abs/2309.00071), ICLR 2024。
  - Biao Zhang & Rico Sennrich, [*Root Mean Square Layer Normalization*](https://arxiv.org/abs/1910.07467)（RMSNorm）, NeurIPS 2019。
  - Noam Shazeer, [*GLU Variants Improve Transformer*](https://arxiv.org/abs/2002.05202)（SwiGLU / GeGLU）, arXiv 2020。
  - Albert Gu & Tri Dao, [*Mamba: Linear-Time Sequence Modeling with Selective State Spaces*](https://arxiv.org/abs/2312.00752), COLM 2024。
  - DeepSeek-AI, [*DeepSeek-V2: A Strong, Economical, and Efficient Mixture-of-Experts Language Model*](https://arxiv.org/abs/2405.04434)（多头潜在注意力 MLA）, arXiv 2024。
  - Yaniv Leviathan, Matan Kalman & Yossi Matias, [*Fast Inference from Transformers via Speculative Decoding*](https://arxiv.org/abs/2211.17192)（投机解码）, ICML 2023。
  - Paulius Micikevicius et al., [*FP8 Formats for Deep Learning*](https://arxiv.org/abs/2209.05433)（E4M3 / E5M2）, arXiv 2022。
- **微调、对齐与优化器算法**（`src/tensor/ops.xu`、`examples/llm_engine/main.xu`）：
  - Edward J. Hu et al., [*LoRA: Low-Rank Adaptation of Large Language Models*](https://arxiv.org/abs/2106.09685), ICLR 2022。
  - Rafael Rafailov et al., [*Direct Preference Optimization: Your Language Model is Secretly a Reward Model*](https://arxiv.org/abs/2305.18290)（DPO）, NeurIPS 2023。
  - Zhihong Shao et al., [*DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models*](https://arxiv.org/abs/2402.03300)（GRPO）, arXiv 2024。
  - John Schulman et al., [*Proximal Policy Optimization Algorithms*](https://arxiv.org/abs/1707.06347)（PPO 裁剪）, arXiv 2017。
  - Ilya Loshchilov & Frank Hutter, [*Decoupled Weight Decay Regularization*](https://arxiv.org/abs/1711.05101)（AdamW）, ICLR 2019。

### 标准库、密码学与经典算法

- **排序算法**（`src/sort/mod.xu`）：David R. Musser, [*Introspective Sorting and Selection Algorithms*](https://doi.org/10.1002/%28SICI%291097-024X%28199708%2927:8%3C983::AID-SPE117%3E3.0.CO;2-%23)（Introsort）, Software—Practice & Experience 1997；Jon L. Bentley & M. Douglas McIlroy, [*Engineering a Sort Function*](https://doi.org/10.1002/spe.4380231105)（Tukey Ninther 枢轴选择）, Software—Practice & Experience 1993。
- **后缀数组构建**（`src/index/suffixarray/mod.xu`）：Udi Manber & Gene Myers, [*Suffix Arrays: A New Method for On-Line String Searches*](https://doi.org/10.1137/0222058), SIAM Journal on Computing 1993。
- **字符串搜索**（`src/strings/mod.xu`）：R. Nigel Horspool, [*Practical Fast Searching in Strings*](https://doi.org/10.1002/spe.4380100608)（Boyer–Moore–Horspool）, Software—Practice & Experience 1980。
- **图像 Alpha 合成**（`src/image/draw/mod.xu`）：Thomas Porter & Tom Duff, [*Compositing Digital Images*](https://doi.org/10.1145/800031.808606), ACM SIGGRAPH 1984。
- **伪随机数生成**（`src/math/rand/mod.xu`）：Sebastiano Vigna, [*An Experimental Exploration of Marsaglia's Xorshift Generators, Scrambled*](https://arxiv.org/abs/1402.6246)（`xorshift64*`）, ACM TOMS 2016（[DOI](https://doi.org/10.1145/2845077)）。
- **Galois/Counter Mode（GCM）**（`src/crypto/cipher/gcm.xu`）：David A. McGrew & John Viega, [*The Security and Performance of the Galois/Counter Mode (GCM) of Operation*](https://eprint.iacr.org/2004/193), INDOCRYPT 2004（[DOI](https://doi.org/10.1007/978-3-540-30556-9_27)）。

### 运行时数据结构、并发与依赖解析（技术设计与方案）

- **SwissTable 哈希表**（`src/runtime/core/map.xu`）：Matt Kulukundis（Google Abseil）, [*SwissTable — Designing a Fast, Efficient, Cache-friendly Hash Table*](https://abseil.io/about/design/swisstables), CppCon 2017 — 8 槽 SWAR 控制字节探测参考实现。
- **无锁有界通道环形队列**（`src/runtime/core/chan.xu`）：Dmitry Vyukov, [*Bounded MPMC Queue*](https://www.1024cores.net/home/lock-free-algorithms/queues/bounded-mpmc-queue), 1024cores — 无锁有界通道环形队列参考实现。
- **最小版本选择（MVS）**（`src/xu/driver/dep_graph.xu`）：Russ Cox, [*Minimal Version Selection (MVS)*](https://research.swtch.com/vgo-mvs), 2018 — 可复现模块依赖版本解析参考实现。

---

## 开源协议

Xu 编程语言基于 [MIT 许可证](LICENSE) 开源。
