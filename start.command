#!/bin/bash
# Nebula 模拟器启动脚本（双击即可运行）
cd "$(dirname "$0")" || exit 1
if [ ! -x "runtime/emulator/emulator" ] || [ ! -f "runtime/system-images/android-33/default/arm64-v8a/system.img" ]; then
  echo "缺少运行时组件，正在执行 setup_runtime.sh 下载（约 1.1 GB）…"
  bash setup_runtime.sh || { echo "运行时下载失败，请检查网络后重试。"; read -r -p "按回车退出…"; exit 1; }
fi
PY=$(command -v python3)
if ! "$PY" -c "import PySide6, grpc" >/dev/null 2>&1; then
  echo "首次运行：正在安装依赖 (PySide6-Essentials / grpcio)…"
  "$PY" -m pip install --quiet -r requirements.txt || {
    echo "依赖安装失败，请检查网络后重试。"; read -r -p "按回车退出…"; exit 1; }
fi
exec "$PY" nebula_app.py "$@"
