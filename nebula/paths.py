"""基础路径与全局常量。"""
from __future__ import annotations

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
RUNTIME_DIR = APP_DIR / "runtime"
EMULATOR_DIR = RUNTIME_DIR / "emulator"
EMULATOR_BIN = EMULATOR_DIR / "emulator"
SYSTEM_IMAGES_DIR = RUNTIME_DIR / "system-images"
PLATFORM_TOOLS_DIR = RUNTIME_DIR / "platform-tools"
ADB_BIN = PLATFORM_TOOLS_DIR / "adb"
SDK_ROOT = RUNTIME_DIR

DATA_DIR = APP_DIR / "data"
AVD_HOME = DATA_DIR / "avd"
SETTINGS_FILE = DATA_DIR / "settings.json"
SHARED_DIR = DATA_DIR / "shared"
ICON_DIR = DATA_DIR / "icons"
LOG_DIR = DATA_DIR / "logs"

# 每个实例使用独立 ADB server 端口，避免与系统里其它模拟器的默认端口冲突
ADB_SERVER_PORT_BASE = 5039

# 系统镜像信息（目前随包提供 Android 13 ARM64）
SYSTEM_IMAGE_API = 33
SYSTEM_IMAGE_TAG = "default"
SYSTEM_IMAGE_ABI = "arm64-v8a"
SYSTEM_IMAGE_LABEL = "Android 13 (API 33)"
SYSTEM_IMAGE_DIR = SYSTEM_IMAGES_DIR / f"android-{SYSTEM_IMAGE_API}" / SYSTEM_IMAGE_TAG / SYSTEM_IMAGE_ABI


def ensure_dirs() -> None:
    for d in (DATA_DIR, AVD_HOME, SHARED_DIR, ICON_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def is_apple_silicon() -> bool:
    return os.uname().machine == "arm64"
