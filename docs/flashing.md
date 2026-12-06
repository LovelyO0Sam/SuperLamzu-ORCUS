# 固件操作

[返回项目首页](../README.md)

THORN 与 MAYA 使用仓库 [flasher/](../flasher/) 中的型号专用软件安装 SUPER 或恢复原厂。操作会写入鼠标与配套接收器，请先阅读首页的风险说明。ORCUS 使用单独的 [Windows 刷写流程](#orcus-status)。

## 选择软件

| 程序 | 配套设备 |
| --- | --- |
| [SuperLAMZU THORN V2](../flasher/SuperLAMZU%20THORN%20V2-0.1.0-windows-x64.exe) | THORN V2 + H20 Receiver B，原厂输入版本 `0.0.1.16` |
| [SuperLAMZU MAYA X V2](../flasher/SuperLAMZU%20MAYA%20X%20V2-0.1.0-windows-x64.exe) | MAYA X V2 + LM20 / Orbital 8K Receiver，原厂输入版本 `0.0.3.0` |
| [SuperLAMZU MAYA S V2](../flasher/SuperLAMZU%20MAYA%20S%20V2-0.1.0-windows-x64.exe) | MAYA S V2 + LM20 接收器，S原厂基底 SUPER `0.0.3.0` |

每个 EXE 都包含对应鼠标与接收器的 SUPER 和原厂固件，只处理自己的型号，没有任意固件加载器。运行需要 Windows 10/11 x64 和 Microsoft Edge WebView2 Runtime，无需 Python、Node.js 或旁置固件。

THORN 的 H20 接收器与 MAYA 的 LM20 接收器不能互刷，不支持混配。
MAYA S V2 的实现及配套接收器固件与 MAYA X V2 一致。

## 安装 SUPER

1. 关闭占用同一设备的厂商软件，结束对该设备的配置访问，插入对应接收器，用数据线连接鼠标。
2. 打开对应型号的 EXE，点击“安装 SUPER”进入确认页。
3. 核对鼠标、接收器的当前固件和目标固件，点击“确认并安装”，再在风险确认窗中确认。
4. 保持原设备、原 USB 接口连接，不要拔线、休眠、合盖或强制退出。程序依次处理接收器与鼠标，显示写入、完整读回和 APP 返回状态；双端通过后才完成。

程序不会因插入设备自动刷写。失败时按界面显示的失败阶段和下一步处理，可复制诊断；不要把单端完成当成双端完成。如果程序提供“只读检查设备返回”，该操作只检查设备返回，不重写固件。

THORN / MAYA 当前候选已经过离线检查，尚未完成完整实机验收；ORCUS 的实机状态见[实机验证](#实机验证)。开启 ABS 后，若鼠标单独重启而接收器保留旧累计基线，首份新报告可能产生一次指针跳变。

## 恢复原厂

在同一型号软件中点击“恢复原厂”，核对双端与目标固件后点击“确认并恢复”。连接条件与操作期间的注意事项同上。

**恢复原厂是刷入软件内置的对应原厂固件，不要求设备备份，也不等于恢复刷写前的精确状态。** 软件不提供实时固件备份、备份导出或自动回滚。原厂固件不能补回已经丢失的启动区、身份或配对数据；APP 与 Bootloader 均无法枚举时，不能保证通过 USB 恢复。

## 离线构建

以下命令仅生成与检查本地固件，不操作设备。构建结果用于源码研究；刷机软件使用自身内置的固定固件，不加载本地生成的 HEX。

```powershell
# THORN 鼠标与 H20 Receiver B 两核
python -B -m superlamzu patch SUPER --target all

# MAYA X V2 鼠标与 LM20 接收器
python -B -m MAYA_X_V2 build --profile SUPER
python -B -m MAYA_X_V2 verify --profile SUPER
```

THORN 输出位于 `build/`，MAYA 配套输出位于 `build/MAYA_X_V2/SUPER/`。每份 HEX 配同名 JSON；MAYA 另有配套清单。不要使用 `--skip-check` 生成交付候选，也不要用 `-O` 或 `PYTHONOPTIMIZE` 关闭检查断言。

```powershell
python -B -m unittest discover -s tests -v
```

<a id="orcus-status"></a>

## ORCUS H20 8K / Crystal 8K 接收器 SUPER RC1

RC1 基于 `0.0.1.9` 原厂固件。鼠标支持无线 1/2/4 kHz 原生 1 MHz LOCK 与软件回退、`thread` / `direct` 运动路径、四参数消抖、Downshift B、7 套传感器配方压缩、37 个扩展 FPS 预设与自定义时序、原厂与低平滑模式、SPI 快照和静止跟踪。接收器 CPURAD 支持单笔、双笔无线 ABS 位移和 USB SOF 中断捕获。CPUAPP 使用原厂 HEX。

`package` 将已校验的 HEX 封装进原厂 Windows 升级器，默认输出到 `build/orcus/windows-super/`。首次安装先刷 Crystal 8K 接收器，再刷鼠标。上一版 Preview 已安装的用户只需更新鼠标。RC1 已在一套 ORCUS 鼠标 + Crystal 8K 接收器上完成实机验收与恢复演练（用户自测），**端到端延迟测试仍待完成**；详见[实机验证](#实机验证)。[Windows 刷写与恢复步骤](../ORCUS/windows-flashing.md)

刷写第三方固件仍可能导致设备无法启动、连接或输入异常，甚至无法通过 USB 恢复。**`flasher/` 中的 THORN V2 / MAYA X V2 / MAYA S V2 程序绝不能用于 ORCUS**：它们内置的固件和 PID 属于其它型号。ORCUS 只使用 `package` 生成的鼠标 / 接收器安装包；恢复原厂请分别使用对应的官方 EXE。升级器不备份设备、不自动回滚，恢复原厂不等于回到刷写前的精确状态；APP 与 Bootloader 均无法枚举时，不能保证通过 USB 恢复。

### 来源与归档

两份官方升级包由使用者自行准备（本地目录，不随仓库分发）。静态解包得到的三份 Intel HEX 和两份 `Config.ini` 已归档到 `firmware/ORCUS/`。

| 角色 | 文件 | 地址范围 | SP / RESET | SHA256（前 12 位） |
| --- | --- | --- | --- | --- |
| 鼠标 | `mouse/DM198_8K_Mouse_54H20_capurad_code_v0.0.1.9_20261018.hex` | `0x0E067000..0x0E091EA3` | `0x2301B9E0` / `0x0E075651` | `a79c4593c4ba` |
| 接收器 CPUAPP | `receiver/DM198_8K_Dongle_54H20_capuapp_code_v0.0.1.9_20261018.hex` | `0x0E03A800..0x0E045043` | `0x2F043230` / `0x0E03CD35` | `d4745dbdb501` |
| 接收器 CPURAD | `receiver/DM198_8K_Dongle_54H20_capurad_code_v0.0.1.9_20261018.hex` | `0x0E0B1000..0x0E0C7D83` | `0x230130C0` / `0x0E0B5585` | `3c78ed550e27` |

两份配置均使用 VID `37B0`。鼠标 APP / Bootloader PID 分别为 `0042` / `0043`，接收器为 `0036` / `0037`。升级器配置登记 `ChipName=00052840`、65 字节 Feature Report 和 32 字节数据块。镜像文件名标明 54H20，接收器包包含两个独立内核的镜像。

### 离线命令

```powershell
python -B -m ORCUS inspect
python -B -m ORCUS relocate --output build/orcus/ORCUS_relocation.json
python -B -m ORCUS patch
python -B -m ORCUS verify
python -B -m ORCUS package --source-dir <官方升级包目录>
```

`patch` 和 `verify` 默认使用 `build/orcus/super/`，也可通过 `--output-dir` 指定目录。构建核对三个原厂镜像后执行 Thumb 指令仿真，输出三份 HEX 和 SHA-256 清单。`package` 需要两份 `0.0.1.9` 原厂升级包与 7-Zip，可用 `--firmware-dir` 指定 HEX 目录，用 `--7zip` 指定 `7z.exe`。

`python -B -m ORCUS cfg list` 可枚举有线鼠标。安装固件后，可用 `cfg caps` 查看功能，用 `cfg path` 切换运动路径，用 `cfg debounce-status` 和 `cfg debounce-set` 读写当前或指定档的消抖参数。`cfg preset save/load` 保存和导入本地命名预设，`cfg save-advanced` 显式保存鼠标上的高级设置。ABS 默认关闭，需要配套接收器的 CPURAD 固件。

### 实机验证

ORCUS 与 THORN V2 的三个镜像基址相同，固件中的函数和 RAM 布局存在大量差异。`relocate` 提供字节匹配结果，适合辅助查找其它功能的候选地址。

上一版 Preview 已有用户确认实机刷写后可正常使用。RC1 在一套 ORCUS 鼠标 + Crystal 8K 接收器上由使用者完成了实机自测，除端到端延迟测试外，离线检查列出的验收项目均已覆盖：

| 项目 | 状态 |
| --- | --- |
| 双端刷写、返回正常 APP、有线与无线输入 | 已自测 |
| 报告率（1 / 2 / 4 kHz）、FPS 预设与自定义时序 | 已自测 |
| LOCK、`thread` / `direct` 运动路径、四参数消抖、平滑、SPI 快照 | 已自测 |
| 双端 ABS、配对、长时间稳定性与功耗 | 已自测 |
| 原厂特性保留（光学消抖、Speed Click、LOD、宏、接收器三灯） | 已自测 |
| 用对应官方 EXE 分别恢复原厂的演练 | 已自测 |
| **端到端延迟测试** | **未完成，无实测结论** |

以上为单机自测结论，文档未收录量化数据或跨设备对照，不代表跨批次、跨硬件的完整验收，也不能推出延迟收益。离线仿真、寄存器读回和单机自测不能代替物理 FPS、功耗和延迟测量。恢复原厂固件请使用与鼠标、接收器分别对应的官方 EXE。

构建清单中的 `hardware_validated` / `flash_available` 仍是离线构建器自身的能力标记（不执行实机验收、不随仓库分发刷机程序），与本节记录的使用者实机自测不是同一口径，向上游提交前应统一字段语义。
