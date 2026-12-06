# ORCUS H20 8K 与 Crystal 8K 接收器 SUPER RC1

这两份 Windows 安装包以 LAMZU 原厂 `00.00.01.09` 升级器为基础，内置 SuperLamzu 固件。双击对应 EXE 打开升级器。外层自解压包未签名，内置升级器的原始数字签名有效。RC1 已通过离线验证，并在一套 ORCUS 鼠标 + Crystal 8K 接收器上完成实机验收与恢复演练（使用者自测）；**端到端延迟测试仍待完成**，延迟收益无实测结论。

刷写仍可能导致设备无法启动或无法通过 USB 恢复。仓库 `flasher/` 下 THORN V2 / MAYA X V2 / MAYA S V2 的程序绝不能用于 ORCUS；升级器不备份设备、不自动回滚，恢复原厂不等于还原刷写前的精确状态。

如果鼠标和接收器已经刷过上一版 Preview，只需更新鼠标。RC1 的接收器镜像和上一版完全相同。

1. 准备另一只鼠标或可用的触控板。退出 LAMZU 配置程序。
2. 首次安装时插入 Crystal 8K 接收器。运行 `01-SuperLamzu-Crystal-8K-Receiver-0.0.1.9-SUPER-RC1.exe`，确认窗口标题和设备对应后点击 **Update**。等待 **PASS**，再关闭窗口。
3. 用 USB 数据线连接 ORCUS 鼠标。运行 `02-SuperLamzu-ORCUS-H20-8K-Mouse-0.0.1.9-SUPER-RC1.exe`，点击 **Update**，等待 **PASS**。
4. 双端返回正常运行模式后检查有线和无线输入。默认使用相对位移，确认双端都已安装后再启用 ABS。

接收器包先写原厂 CPUAPP，再写适配过的 CPURAD。两次写入都由原厂升级器逐段校验。刷写期间保持 USB 连接，避免设备休眠或强制关闭升级器。

如果界面报错，记下失败阶段。设备仍能以 APP 或 Bootloader 枚举时，使用自行准备的官方升级包中对应型号的原厂 EXE 恢复（本地目录，不随仓库分发）。用官方 EXE 恢复原厂的流程已完成实机演练。原厂升级包中的工厂模式可能在识别到设备后直接开始。

## 刷写后配置

将鼠标用 USB 数据线连接。在项目根目录打开 PowerShell（以下命令假设已用 `requirements.txt` 建好 `.venv`）。

```powershell
.\.venv\Scripts\python.exe -B -m ORCUS cfg caps
.\.venv\Scripts\python.exe -B -m ORCUS cfg fps-list
.\.venv\Scripts\python.exe -B -m ORCUS cfg lock-set on
.\.venv\Scripts\python.exe -B -m ORCUS cfg path direct
.\.venv\Scripts\python.exe -B -m ORCUS cfg --profile 1 debounce-status
.\.venv\Scripts\python.exe -B -m ORCUS cfg --profile 1 debounce-set 0 2 20 20
.\.venv\Scripts\python.exe -B -m ORCUS cfg preset save my-orcus
.\.venv\Scripts\python.exe -B -m ORCUS cfg preset load my-orcus --dry-run
.\.venv\Scripts\python.exe -B -m ORCUS cfg preset load my-orcus --save
```

原生 1 MHz LOCK 用于无线 1 / 2 / 4 kHz，按时钟就绪和提前量自动选择。运动路径默认为 `thread`，`direct` 在无线运动队列空闲时运行，其他情况走原厂线程。消抖值按 `pre / post / plock / relock` 排列，单位毫秒，范围 0–255。命名预设记录消抖配置档和当前高级设置。加载时可用 `--profile` 指定消抖写入档。

用 `cfg fps-set` 加预设编号切换 FPS。确认鼠标和接收器都已刷好后，可用 `cfg abs on` 启用 ABS。用 `cfg save-advanced` 保存当前高级设置。
