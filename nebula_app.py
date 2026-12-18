#!/usr/bin/env python3
"""Nebula 模拟器启动入口。"""
from __future__ import annotations

import os
import sys
import signal
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from nebula.config import Settings
from nebula.emulator import EmulatorManager, ensure_adb_server, ADB_SERVER_PORT_BASE
from nebula.instances import InstanceManager
from nebula.paths import ensure_dirs
from nebula.ui.main_window import MainWindow
from nebula.ui.theme import QSS
from nebula import APP_DISPLAY_NAME


def main() -> int:
    ensure_dirs()
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")

    app = QApplication(sys.argv)
    app.setApplicationName("NebulaEmulator")
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setStyleSheet(QSS)

    settings = Settings()
    manager = InstanceManager()
    emu_manager = EmulatorManager(manager)

    # 启动时确保私有 adb server 就绪（不干扰系统其它 adb）
    ensure_adb_server(ADB_SERVER_PORT_BASE)

    win = MainWindow(manager, settings, emu_manager)
    win.show()

    # 支持 `nebula run <instance-id>` 直接拉起设备
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and args[0] in ("run", "launch") and len(args) > 1:
        inst = manager.get(args[1])
        if inst:
            win._launch_instance(inst)

    def _on_signal(*_args) -> None:
        app.quit()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    # 定期处理 Python 信号
    from PySide6.QtCore import QTimer
    timer = QTimer()
    timer.start(400)
    timer.timeout.connect(lambda: None)

    rc = app.exec()
    try:
        emu_manager.stop_all()
    except Exception:
        pass
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
