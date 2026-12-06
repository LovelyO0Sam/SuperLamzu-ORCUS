# SuperLamzu

[English](README.md) | 简体中文

网站：[superlamzu.wtf](https://superlamzu.wtf)

基于 [hyperdrako](https://gitlab.jaceee.dev/open/hyperdrako) 的二次开发与 LAMZU 固件移植，提供 **SUPER 固件补丁构建器与命令行配置工具**。仅供学习与研究。

## 支持设备

| 鼠标 | 鼠标原厂输入版本 | 配套接收器及原厂输入版本 |
| --- | --- | --- |
| THORN V2 | `00.00.01.16` | H20 Receiver B，CPUAPP / CPURAD `0.0.1.16` |
| ORCUS H20 8K | `00.00.01.09` | Crystal 8K 接收器（54H20 双核），CPUAPP / CPURAD `0.0.1.9` |
| MAYA X V2 | `0.0.3.0` | LM20 三灯无屏接收器，`0.0.3.0` |
| MAYA S V2 | `0.0.3.0` | LM20 接收器，与 MAYA X V2 相同 |

只适用于上述目标和固定原厂版本。两类接收器不能互刷，不支持 MAYA 与 H20 接收器混配。

**ORCUS H20 8K / Crystal 8K 接收器（`0.0.1.9`）已有 Windows 刷写版 SUPER RC1。** 支持无线 1/2/4 kHz 原生 1 MHz LOCK、`thread` / `direct` 运动路径、四参数消抖、双端 ABS、37 个扩展 FPS 预设与自定义时序。有线配置 CLI 支持本地命名预设。RC1 已通过离线校验，并在一套 ORCUS 鼠标 + Crystal 8K 接收器上完成实机验收；**端到端延迟测试尚未完成**，延迟收益没有实测结论。[ORCUS 构建与刷写步骤](docs/flashing.md#orcus-status)

MAYA S V2 的 S 原厂基底 SUPER 版本为 `0.0.3.0`，实现和配套接收器固件与 MAYA X V2 一致。当前源码可离线生成并检查 THORN V2 和 MAYA X V2 配套候选。**THORN V2 / MAYA X V2 的最新候选尚未完成完整实机验收**，物理 FPS、功耗及端到端延迟收益没有完整实测结论。

## 安装与恢复原厂

THORN 与 MAYA 使用仓库 [flasher/](flasher/) 中对应型号的 Windows x64 程序：

- THORN V2：[SuperLAMZU THORN V2](flasher/SuperLAMZU%20THORN%20V2-0.1.0-windows-x64.exe)
- MAYA X V2：[SuperLAMZU MAYA X V2](flasher/SuperLAMZU%20MAYA%20X%20V2-0.1.0-windows-x64.exe)
- MAYA S V2：[SuperLAMZU MAYA S V2](flasher/SuperLAMZU%20MAYA%20S%20V2-0.1.0-windows-x64.exe)

每个程序包含该型号鼠标与配套接收器的 SUPER / 原厂固件，无需 Python 或旁置 HEX。需要 Windows 10/11 x64 和 Microsoft Edge WebView2 Runtime。连接与操作步骤见[固件操作](docs/flashing.md)。

ORCUS 不使用上述三个程序，而是由 `ORCUS package` 基于两份官方升级包生成两个独立安装包，产物不随仓库分发。见 [ORCUS Windows 刷写与恢复](ORCUS/windows-flashing.md) 和[固件操作中的 ORCUS 章节](docs/flashing.md#orcus-status)。

## 当前功能

- Downshift B、原厂传感器配方等价压缩。
- 原厂时序、37 个扩展 FPS 预设及自定义时序。
- 无线读取调相 LOCK、静止跟踪控制。
- thread / direct 运动路径、配套接收器 ABS 累计位移。
- stock / reduced 平滑、高级设置保存和版本迁移。
- 按需 SPI 配置快照、本地配置预设、原生参数设置。
- 保留原厂光学消抖、Speed Click、LOD、宏、配对和接收器三灯。

SUPER 在构建时移除 STATS / CHAN 遥测计数及专用钩子。功能机制和代码入口见[功能实现](docs/features.md)。

ORCUS RC1 覆盖上述多数功能，但不含 FULL 诊断 profile 与 STATS / CHAN 遥测、原生参数（CPI / LOD / Speed Click 等）设置命令和网页驱动；其有线 CLI 只作用于 ORCUS APP。ORCUS 与 THORN V2 的差异见[功能实现中的 ORCUS 章节](docs/features.md#orcus-rc1-适配)。

## 命令行配置

将 THORN V2 用 USB 连接并保持正常 APP 固件运行，安装 Python 3.10+ 后在项目目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m superlamzu cfg --help
.\.venv\Scripts\python.exe -m superlamzu cfg list
.\.venv\Scripts\python.exe -m superlamzu cfg info
.\.venv\Scripts\python.exe -m superlamzu cfg show
```

`superlamzu cfg` 对应 THORN V2；ORCUS 使用独立的 `ORCUS cfg`，例如：

```powershell
.\.venv\Scripts\python.exe -m ORCUS cfg list
.\.venv\Scripts\python.exe -m ORCUS cfg caps
.\.venv\Scripts\python.exe -m ORCUS cfg fps-list
.\.venv\Scripts\python.exe -m ORCUS cfg preset save mine
```

两套配置 CLI 都只支持各自型号的有线 APP，不支持 MAYA X V2 或经接收器配置；ORCUS 的原生参数设置和网页驱动尚未适配。配置命令和离线构建不会烧录固件。设置与保存示例见[使用说明](docs/usage.md)，各型号离线构建与刷机方式见[固件操作](docs/flashing.md)。

例如，将 CPI 档位设为三档：

```powershell
.\.venv\Scripts\python.exe -m superlamzu cfg dpi 800 1600 3200
```

## 风险与责任

刷写第三方固件可能导致设备无法启动、连接或输入异常、数据丢失，甚至无法通过 USB 恢复，并可能影响原厂保修。修改时序和无线行为也可能影响追踪、耗电及稳定性。请确认能够承担这些后果再操作。刷机软件不备份设备，也不自动回滚；“恢复原厂”是刷入内置原厂固件，不是恢复设备刷写前的精确状态。

本项目为独立研究项目，并非 LAMZU 官方产品，与 LAMZU 不存在开发、授权、认证或担保关系。LAMZU 不为本项目提供支持或担保；本项目的修改和使用后果不应归责于 LAMZU。项目按现状提供，使用者自行评估并承担操作风险；法律规定不能排除的责任不受本声明影响。

本项目拥有权利的代码采用 [MIT 许可证](LICENSE)，来源与范围见 [NOTICE.md](NOTICE.md)。
