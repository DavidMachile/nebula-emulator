# Nebula 模拟器

完全离线运行的 macOS Android 模拟器桌面端。基于开源 Android Emulator（QEMU）引擎与 Android 13（API 33）ARM64 系统镜像，自带实例管理、实时画面、键鼠映射、APK 安装、虚拟定位、操作录制、截图、ADB、摇一摇、旋转屏幕、共享文件夹等桌面功能。

**全程本地运行：无需登录账号，没有会员 / 付费墙。**

## 功能特性

### 设备管理（主窗口）
- 新建 / 编辑 / 复制 / 删除 多开设备实例
- 设备参数：名称、手机品牌 / 型号 / 入网型号 / IMEI / MAC、分辨率（手机 / 平板 / 自定义）、DPI、CPU 核心数、运行内存、GPU 型号、性能档位、帧率上限、后台自动降帧
- 显示选项：刘海屏样式、窗口自动旋转、帧率显示、自动全屏
- 系统选项：Root 权限（`adb root`）、只读 / 可写系统盘、最小化静音
- 实例卡片：状态徽标（运行中 / 启动中）、端口信息、启动 / 停止 / 显示窗口 / 更多菜单
- 全局设置：退出确认、帧率显示、共享文件夹路径

### 设备窗口
- **实时画面**：gRPC 拉取原始 RGBA 帧，缩放渲染，最高 60 FPS；静止画面自动降频省 CPU
- **触控**：鼠标左键 = 单指触控；右键 = 返回；滚轮 = 上下滑动
- **键鼠映射**：内置默认方案，支持方向键、空格、回车、Esc=返回、Home=主页、Tab=多任务、F1/F2 音量、F3 电源等；其余按键直接透传 Android
- **键位编辑**：增删按键、绑定键盘键 / Android 按键、设置屏幕点击坐标（归一化）、重置默认方案
- **键位提示浮层**：画面上显示按键位置，按键按下高亮
- **工具栏（右侧竖排）**：返回、主页、多任务、旋转屏幕、摇一摇、安装 APK、应用、虚拟定位、音量、键位、操作录制、截图、共享文件夹、ADB、设备信息、全屏
- **应用管理**：列出已安装的第三方应用，支持启动 / 应用信息 / 卸载 / 安装 APK
- **虚拟定位**：手动输入经纬度 / 海拔，内置常用城市预设
- **操作录制**：设备端 `screenrecord` 录制为 mp4，最长 3 分钟，自动拉回共享目录
- **截图**：设备原始分辨率 PNG，保存到共享目录 `screenshots/`
- **安装 APK**：支持多选、安装结果汇总，安装成功后可直接打开应用
- **ADB Shell**：打开指定实例的私有 ADB 会话（独立 ADB server，端口 5039）
- **设备信息**：Android 版本、屏幕、CPU / 内存、端口、IMEI、运行时间等
- **更多菜单**：重启设备、清除数据并重启、保存快照、打开日志 / 设备目录
- **快照**：退出自动保存 quickboot 快照，下次启动秒级恢复（约 3 秒加载）

### 多开隔离
- 每个实例独立 console / adb / gRPC 端口（console 5600 起、gRPC 8650 起）
- 每个实例独立的 AVD 目录（`data/avd/`）、配置、键位方案、日志
- 独立 ADB server（`ANDROID_ADB_SERVER_PORT=5039`），不与系统里其它模拟器的默认端口冲突

## 环境要求

- macOS 12+，Apple Silicon（arm64）
- Python 3.10+（依赖见 `requirements.txt`：PySide6-Essentials、grpcio、protobuf、Pillow）
- 首次使用需下载运行时组件（约 1.1 GB）：
  - Android Emulator 37.4.4（`darwin_aarch64`）
  - Android 13（API 33）Default ARM64 系统镜像
  - Android platform-tools（adb）

> 运行时二进制来自 Google Android SDK 官方仓库，不随仓库分发，请运行 `bash setup_runtime.sh` 下载。

## 快速开始

```bash
# 1. 下载并解压运行时（约 1.1 GB，已存在会跳过）
bash setup_runtime.sh

# 2. 安装 Python 依赖
python3 -m pip install -r requirements.txt

# 3. 启动
bash start.command        # 或 python3 nebula_app.py
```

`start.command` 会在依赖缺失时自动安装，然后启动应用。

## 目录结构

```
NebulaEmulator/
├── start.command              # 双击启动脚本
├── setup_runtime.sh           # 下载 Android Emulator / 系统镜像 / platform-tools
├── nebula_app.py              # 应用入口
├── requirements.txt
├── nebula/
│   ├── paths.py               # 路径与常量
│   ├── config.py              # 全局设置持久化
│   ├── instances.py           # 实例模型 / AVD 生成 / 键位方案
│   ├── emulator.py            # 模拟器进程生命周期、端口分配、console 控制
│   ├── grpc_client.py         # gRPC 客户端（画面 / 触控 / 按键 / 传感器 / GPS / 电池）
│   ├── input_map.py           # Qt 按键 <-> Android 键值映射
│   ├── proto/                 # emulator_controller proto 生成代码
│   └── ui/
│       ├── theme.py           # 深色主题 QSS
│       ├── canvas.py          # 画面画布与触控换算
│       ├── worker.py          # 帧流线程 / 串行输入线程 / 任务线程
│       ├── device_window.py   # 设备窗口 + 虚拟定位 + 键位编辑
│       └── main_window.py     # 主窗口 + 新建设备/编辑 + 设置
├── runtime/                   # 由 setup_runtime.sh 生成（不纳入版本控制）
│   ├── emulator/              # Android Emulator 引擎
│   ├── system-images/         # Android 13 (API 33) default arm64-v8a 镜像
│   └── platform-tools/        # adb
└── data/                      # 运行数据（实例、AVD、日志、共享文件夹，不纳入版本控制）
```

## 技术说明

- 引擎：Android Emulator 37.4.4（QEMU）`darwin-aarch64`，HVF 硬件加速 + `-gpu host` 宿主 GPU 渲染
- GPU 不可用时自动回退到软件渲染（`-gpu auto`），不会启动失败
- 控制通道：EmulatorController gRPC（画面帧、触控、按键、剪贴板、GPS、传感器、电池、logcat）
- 控制台通道：模拟器 telnet console（旋转、快照、kill）
- 设备通道：私有 ADB server（安装 APK、screenrecord、shell、设备属性）
- 画面采集：轮询 `getScreenshot(RGBA8888)`，实测 405×720 下 40~55 FPS

## 常见问题

- **首次启动转圈很久？** 首次开机需要 15~60 秒初始化 Android 系统，之后有 quickboot 快照，约 3~13 秒进入系统。
- **画面卡顿？** 确认日志里有 `Graphics Adapter ...` 使用宿主 GPU（如 Apple M1）。若看到 `SwiftShader`，说明回退到了软件渲染；同时分辨率不要选 4K（2160×3840 软件渲染会严重卡顿，默认已改为 1080×1920）。
- **和系统里其它模拟器冲突吗？** 不冲突。本项目使用独立端口和独立 ADB server，不使用默认 5555 端口。
- **应用装在哪里？** 每个实例在 `data/avd/<avd_name>.avd/`，删除实例会一并删除。安装 APK 后可在设备窗口右侧「应用」列表中找到并启动。
- **共享文件夹**：默认 `data/shared/`，含 `screenshots/` 与 `recordings/`，可在“设置”中修改。
- **下载运行时网络慢 / 无法访问？** `setup_runtime.sh` 使用 `curl`，会自动读取 `https_proxy` 等环境变量；也可以手动下载脚本中的三个 zip 并按脚本内目录结构解压。

## 致谢

- [Android Emulator](https://developer.android.com/studio/run/emulator) 与 AOSP 系统镜像
- [Qt / PySide6](https://doc.qt.io/qtforpython-6/)、[gRPC](https://grpc.io/)、[FFmpeg](https://ffmpeg.org/) 等开源项目
