# 使用说明

[返回项目首页](../README.md)

将 THORN V2 用 USB 连接并保持正常 APP 固件运行，先用 CLI 读取状态。THORN 使用 `superlamzu cfg`，ORCUS 使用独立的 `ORCUS cfg`（见[ORCUS RC1 命令行](#orcus-rc1-命令行)），两者都只支持各自型号的有线 APP，不支持 MAYA X V2 或经接收器配置。设置命令会写设备配置，不会刷写固件；THORN / MAYA 安装 SUPER 或恢复原厂使用 [flasher/](../flasher/) 中对应型号的软件，ORCUS 使用单独生成的两个安装包，见[固件操作](flashing.md)。

以下 `python` 指已安装 [requirements.txt](../requirements.txt) 依赖的 Python；使用项目虚拟环境时可替换为 `.\.venv\Scripts\python.exe`。

```powershell
python -m superlamzu cfg --help
python -m superlamzu cfg list
python -m superlamzu cfg info
python -m superlamzu cfg show
```

## 应用与保存

高级设置的应用和保存不同：

| 操作 | 保存行为 |
| --- | --- |
| FPS、LOCK、tracking、path、ABS | 只修改运行期选择，需另行保存 |
| 应用 stock / reduced 平滑 | 同时保存设备当前全部高级选择 |
| `save-advanced` | 保存设备当前全部高级选择 |
| 原生 CPI、消抖、profile 等 | 沿原厂延迟保存路径 |

请求成功不等于传感器已完成应用。查看 requested / applied / pending 和新快照，确认完成后再进行体验测试。

## 命令行

下列读操作按需查看能力、时序和快照。`sensor-snapshot` 触发一次新的白名单 SPI 读取，不重放配方。

```powershell
python -m superlamzu cfg caps --json
python -m superlamzu cfg fps-list
python -m superlamzu cfg fps-status
python -m superlamzu cfg sensor-snapshot
```

`--profile` 等通用选项放在操作名之前。以下是独立的设置例子，请按需执行，不要整段当作初始化脚本。

```powershell
python -m superlamzu cfg fps-set 0
python -m superlamzu cfg fps-custom 47 1 1
python -m superlamzu cfg lock-set on 80
python -m superlamzu cfg lock-off
python -m superlamzu cfg tracking-set on
python -m superlamzu cfg path direct
python -m superlamzu cfg smoothing-set reduced
python -m superlamzu cfg save-advanced
python -m superlamzu cfg saved-advanced
```

FPS ID0 为原厂，ID1..37 为扩展预设，ID255 为自定义。自定义 U / slow / fast 均为 1..255，且 slow≥fast。LOCK lead 为 0..499µs，0 表示有效默认值 80µs；默认值和预设名称不代表实测最优。

启用 ABS 前，先安装对应的配套接收器固件：

```powershell
python -m superlamzu cfg abs on
python -m superlamzu cfg save-advanced
```

ABS 开启后，鼠标单独重启而接收器保留旧基线时，首份新累计报告可能产生一次位移跳变。有线 USB 报告仍使用原生增量格式。

原生四参数消抖按 `pre / post / plock / relock` 排列，每项 0..255ms。Speed Click 和左右主键继续使用原厂光学算法。

```powershell
python -m superlamzu cfg --profile 2 debounce-status
python -m superlamzu cfg --profile 2 set debounce 0 2 20 20
python -m superlamzu cfg dpi 800 1600 3200
python -m superlamzu cfg set lod 1.3
```

## 本地预设

预设保存设备当前值，属于当前目标，不能导入 hyperdrako 的原始设备预设。

```powershell
python -m superlamzu cfg preset save mine
python -m superlamzu cfg preset load mine --dry-run
python -m superlamzu cfg preset load mine --save
```

命名预设默认保存在本机 `.panel/presets/`，`SUPERLAMZU_PRESETS` 可指定其他目录。`preset load --dry-run` 只预览；`--save` 在应用后保存当前高级选择。FPS 的名义估算和寄存器读回不能当成物理测量。

无线测试时拔下鼠标本体 USB 线，保留接收器连接，并先完成设置。测量期间不要轮询配置、SPI 快照或稳定性查询，以免影响结果。

<a id="orcus-rc1-命令行"></a>

## ORCUS RC1 命令行

ORCUS 使用 `python -m ORCUS cfg`，命令语义与上表一致，但不支持 CPI、LOD 等原生参数设置命令。将 ORCUS 鼠标用 USB 数据线连接并运行正常 APP 固件：

```powershell
python -m ORCUS cfg list
python -m ORCUS cfg caps
python -m ORCUS cfg fps-list
python -m ORCUS cfg fps-set 0
python -m ORCUS cfg lock-set on
python -m ORCUS cfg path direct
python -m ORCUS cfg --profile 1 debounce-set 0 2 20 20
python -m ORCUS cfg preset save mine
python -m ORCUS cfg preset load mine --dry-run
python -m ORCUS cfg save-advanced
```

`--profile`（1..3）和 `--node` 放在操作名之前。消抖值按 `pre / post / plock / relock` 排列，单位毫秒，范围 0–255。命名预设保存在本机 `.panel/presets/orcus/`，可用 `SUPERLAMZU_PRESETS` 改变根目录；预设只对该目标有效。ABS 默认关闭，启用前需确认鼠标和配套接收器都已刷好，用 `cfg abs on` 打开。

RC1 已在一套 ORCUS 鼠标 + Crystal 8K 接收器上完成实机验收（用户自测），**端到端延迟测试仍待完成**；FPS 名义估算和寄存器读回不能当成物理测量。刷写与恢复步骤见 [ORCUS Windows 刷写](../ORCUS/windows-flashing.md)。
