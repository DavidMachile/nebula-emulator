#!/bin/bash
# 下载并解压 Nebula 模拟器运行时：
#   - Android Emulator 37.4.4 (darwin-aarch64)
#   - Android 13 (API 33) Default ARM64 system image
#   - Android platform-tools (adb)
#
# 用法： bash setup_runtime.sh
# 网络需要代理时可先设置： export https_proxy=http://127.0.0.1:7897

set -euo pipefail
cd "$(dirname "$0")"

RUNTIME="runtime"
CACHE="$RUNTIME/.cache"
EMULATOR_URL="https://dl.google.com/android/repository/emulator-darwin_aarch64-17187113.zip"
SYSIMG_URL="https://dl.google.com/android/repository/sys-img/android/arm64-v8a-33_r02.zip"
PLATFORM_TOOLS_URL="https://dl.google.com/android/repository/platform-tools-latest-darwin.zip"

mkdir -p "$CACHE" "$RUNTIME/system-images/android-33/default"

fetch() {
    local url="$1" out="$2"
    if [ -s "$out" ]; then
        echo "  [已缓存] $(basename "$out")"
        return
    fi
    echo "  下载: $url"
    curl -L --fail --retry 3 --progress-bar -o "$out.part" "$url"
    mv "$out.part" "$out"
}

echo "=== 1. Android Emulator ==="
if [ -x "$RUNTIME/emulator/emulator" ]; then
    echo "  已存在，跳过"
else
    fetch "$EMULATOR_URL" "$CACHE/emulator-darwin_aarch64.zip"
    unzip -q -o "$CACHE/emulator-darwin_aarch64.zip" -d "$RUNTIME"
    xattr -dr com.apple.quarantine "$RUNTIME/emulator" 2>/dev/null || true
fi

echo "=== 2. Android 13 ARM64 system image ==="
if [ -f "$RUNTIME/system-images/android-33/default/arm64-v8a/system.img" ]; then
    echo "  已存在，跳过"
else
    fetch "$SYSIMG_URL" "$CACHE/arm64-v8a-33_r02.zip"
    unzip -q -o "$CACHE/arm64-v8a-33_r02.zip" -d "$RUNTIME/system-images/android-33/default"
fi

echo "=== 3. platform-tools (adb) ==="
if [ -x "$RUNTIME/platform-tools/adb" ]; then
    echo "  已存在，跳过"
else
    fetch "$PLATFORM_TOOLS_URL" "$CACHE/platform-tools-latest-darwin.zip"
    unzip -q -o "$CACHE/platform-tools-latest-darwin.zip" -d "$RUNTIME"
fi

echo
echo "=== 完成 ==="
ls -d "$RUNTIME/emulator" "$RUNTIME/system-images/android-33/default/arm64-v8a" "$RUNTIME/platform-tools"
echo "接下来运行: bash start.command"
