"""模拟器设备窗口：画面、工具栏、键鼠映射、状态显示与所有运行时操作。

设备窗口工具栏：
返回 / 主页 / 多任务 / 旋转屏幕 / 音量 / 安装APK / 摇一摇 / 虚拟定位 / 键鼠 /
操作录制 / 截图 / 共享文件夹 / ADB / 全屏 / 设备信息 / 更多。
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QTimer, QPointF, QRectF, Signal, QSize, QUrl
from PySide6.QtGui import (
    QAction, QDesktopServices, QFont, QIcon, QImage, QKeySequence, QPainter,
    QPixmap, QShortcut, QColor,
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMenu, QMessageBox, QPushButton, QSizePolicy, QSlider, QSpinBox,
    QVBoxLayout, QWidget, QListWidget, QListWidgetItem, QInputDialog, QProgressDialog,
    QToolButton, QDoubleSpinBox, QScrollArea, QGridLayout,
)

from ..config import Settings
from ..emulator import EmulatorManager, RuntimeState, console_command
from ..grpc_client import EmulatorClient
from ..input_map import build_key_lookup, qt_key_to_name, ANDROID_KEY_ALIASES
from ..instances import Instance, InstanceManager, KeymapProfile
from ..paths import SHARED_DIR, ensure_dirs
from .canvas import DeviceCanvas
from .worker import CallWorker, FrameWorker, TaskThread


TOOLBAR_STYLE = """
QPushButton#SideTool {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 2px 0px;
    font-size: 11px;
    font-weight: 500;
    color: #c9d0e6;
    text-align: center;
}
QPushButton#SideTool:hover { background-color: #262c3e; border-color: #3d4460; color: #ffffff; }
QPushButton#SideTool:checked { background-color: rgba(91,124,250,0.24); border-color: #5b7cfa; color: #cdd8ff; }
"""


class Toast(QLabel):
    """窗口内浮层提示，几秒后自动消失。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            "background-color: rgba(24,27,38,235); color:#e8eaf2; border:1px solid #3d4460;"
            "border-radius: 10px; padding: 8px 16px; font-size: 13px;"
        )
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, ms: int = 1800) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        self._timer.start(ms)

    def reposition(self) -> None:
        if self.parent() is None:
            return
        pw = self.parent().width()
        ph = self.parent().height()
        self.move(int((pw - self.width()) / 2), int(ph * 0.16))


class DeviceWindow(QWidget):
    closed = Signal(str)
    emulator_event_sig = Signal(str, object)
    toast_sig = Signal(str)
    record_saved_sig = Signal(str)
    screenshot_saved_sig = Signal(str)

    def __init__(self, inst: Instance, manager: InstanceManager, settings: Settings,
                 emu_manager: EmulatorManager, parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.inst = inst
        self.manager = manager
        self.settings = settings
        self.emu_manager = emu_manager
        self.setWindowTitle(f"{inst.name}  ·  Nebula 模拟器")
        self.setWindowIcon(_app_icon())
        self.resize(480, 860)
        self.setMinimumSize(360, 560)

        self.client: Optional[EmulatorClient] = None
        self.frame_worker: Optional[FrameWorker] = None
        self.call_worker: Optional[CallWorker] = None
        self.state: Optional[RuntimeState] = None
        self._fps = 0.0
        self._frame_size = (inst.width, inst.height)
        self._keymap_lookup = build_key_lookup(self.manager.load_keymap(inst).keys)
        self._active_keys: set[int] = set()
        self._pressed_items: dict[int, dict[str, Any]] = {}
        self._item_pressed_counts: dict[str, int] = {}
        self._overlay_keys = False
        self._record_proc: Optional[subprocess.Popen] = None
        self._record_remote = ""
        self._record_local = ""
        self._recording_started = 0.0
        self._shutting_down = False
        self._restarting = False
        self._minimized = False
        self._last_rotate_check = 0.0
        self._volume = 50
        self._volume_device_step = 7
        self._ready = False

        self._build_ui()
        self._toast = Toast(self)
        self._install_shortcuts()

        # 状态指示刷新定时器
        self._fps_timer = QTimer(self)
        self._fps_timer.timeout.connect(self._refresh_status)
        self._fps_timer.start(500)

        # 绑定模拟器状态回调
        self.emu_manager.add_listener(self._on_emulator_event)
        self.emulator_event_sig.connect(self._handle_emulator_event)
        self.toast_sig.connect(self._do_toast)
        self.record_saved_sig.connect(self._on_record_saved)
        self.screenshot_saved_sig.connect(self._on_screenshot_saved)
        self.state = self.emu_manager.state(inst.id)

    # ---------- ui ----------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.topbar = QFrame()
        self.topbar.setObjectName("Toolbar")
        self.topbar.setStyleSheet(
            "QFrame#Toolbar { background-color:#151821; border-bottom:1px solid #262b3c; }")
        top = QHBoxLayout(self.topbar)
        top.setContentsMargins(10, 6, 10, 6)
        top.setSpacing(6)

        self.title_lbl = QLabel(self.inst.name)
        self.title_lbl.setStyleSheet("font-weight:600; font-size:13px;")
        self.state_lbl = QLabel("启动中…")
        self.state_lbl.setStyleSheet("color:#8b92a8; font-size:12px;")
        self.fps_lbl = QLabel("")
        self.fps_lbl.setStyleSheet("color:#8b92a8; font-size:12px;")
        top.addWidget(self.title_lbl)
        top.addWidget(self.state_lbl)
        top.addStretch(1)
        top.addWidget(self.fps_lbl)

        self.btn_theme = QPushButton("预置键位")
        self.btn_theme.setObjectName("Ghost")
        self.btn_theme.setToolTip("显示/隐藏键位提示")
        self.btn_theme.setCheckable(True)
        self.btn_theme.clicked.connect(self._toggle_keymap_overlay)
        top.addWidget(self.btn_theme)

        self.btn_menu = QPushButton("≡ 更多")
        self.btn_menu.setObjectName("Ghost")
        self.btn_menu.clicked.connect(self._show_more_menu)
        top.addWidget(self.btn_menu)

        root.addWidget(self.topbar)

        # body: canvas + right vertical toolbar
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.canvas = DeviceCanvas(self)
        self.canvas.touch_down.connect(self._on_touch_down)
        self.canvas.touch_move.connect(self._on_touch_move)
        self.canvas.touch_up.connect(self._on_touch_up)
        self.canvas.back_requested.connect(lambda: self._send_android_key("GoBack"))
        self.canvas.wheel_swipe.connect(self._on_wheel)
        body.addWidget(self.canvas, 1)

        self.toolbar = QFrame()
        self.toolbar.setObjectName("SideToolbar")
        self.toolbar.setStyleSheet(
            "QFrame#SideToolbar { background-color:#151821; border-left:1px solid #262b3c; }")
        self.toolbar.setFixedWidth(78)
        tb = QVBoxLayout(self.toolbar)
        tb.setContentsMargins(5, 8, 5, 8)
        tb.setSpacing(4)

        def tool(text: str, tip: str, slot, checkable: bool = False, danger: bool = False) -> QPushButton:
            b = QPushButton(text)
            b.setObjectName("SideTool")
            b.setToolTip(tip)
            b.setCheckable(checkable)
            b.setFixedHeight(44)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(slot)
            tb.addWidget(b)
            return b

        self.btn_back = tool("◁\n返回", "返回上一级 (Esc)", lambda: self._send_android_key("GoBack"))
        self.btn_home = tool("⌂\n主页", "返回主页 (Home)", lambda: self._send_android_key("GoHome"))
        self.btn_task = tool("▢\n多任务", "打开最近应用 (Tab)", lambda: self._send_android_key("AppSwitch"))
        self.btn_rotate = tool("⟳\n旋转", "旋转屏幕 (Ctrl+Shift+R)", self._rotate_screen)
        tool("∿\n摇一摇", "模拟设备晃动", self._shake)
        self.btn_apk = tool("＋\n安装APK", "安装 APK 到设备", self._install_apk)
        self.btn_apps = tool("▦\n应用", "管理已安装的应用", self._open_app_list)
        tool("◎\n定位", "虚拟定位", self._open_gps_dialog)
        self.btn_voice = tool("♪\n音量", "调整音量", self._open_volume_dialog)
        self.btn_keymap = tool("⌨\n键位", "键位编辑（键鼠方案）", self._open_keymap_editor)
        self.btn_record = tool("●\n录制", "操作录制", self._toggle_record, checkable=True)
        tool("▤\n截图", "截取当前画面 (Ctrl+Shift+S)", self._screenshot)
        self.btn_shared = tool("▣\n共享", "打开共享文件夹", self._open_shared_folder)
        self.btn_adb = tool(">_\nADB", "在终端打开 ADB Shell", self._open_adb_shell)
        tool("ⓘ\n信息", "设备信息", self._show_device_info)
        tool("⛶\n全屏", "全屏显示 (F11)", self._toggle_fullscreen)
        tb.addStretch(1)
        body.addWidget(self.toolbar)

        root.addLayout(body, 1)

        # loading overlay (child of canvas)
        self.loading = QLabel(self.canvas)
        self.loading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading.setStyleSheet(
            "color:#c9d0e6; font-size:15px; background:rgba(10,12,18,180); border-radius:10px;")
        self.loading.setText("正在启动安卓设备…\n首次启动约需 15~60 秒")
        self.loading.show()

    def _install_shortcuts(self) -> None:
        QShortcut(QKeySequence("F11"), self, activated=self._toggle_fullscreen)
        QShortcut(QKeySequence("Ctrl+Shift+R"), self, activated=self._rotate_screen)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self, activated=self._screenshot)

    # ---------- lifecycle ----------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._layout_overlays()
        self.canvas.setFocus()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_overlays()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            minimized = self.isMinimized()
            if minimized != self._minimized:
                self._minimized = minimized
                if self.frame_worker:
                    self.frame_worker.set_paused(minimized)
                if minimized and self.inst.mute_when_minimized:
                    self._volume_set(0)
                elif not minimized:
                    self._volume_set(self._volume)

    def _layout_overlays(self) -> None:
        if not hasattr(self, "loading"):
            return
        cr = self.canvas.content_rect()
        w = min(360, max(220, int(cr.width() * 0.75)))
        h = 96
        self.loading.setGeometry(int(cr.x() + (cr.width() - w) / 2),
                                 int(cr.y() + (cr.height() - h) / 2), w, h)
        if hasattr(self, "_toast"):
            self._toast.reposition()

    def _on_emulator_event(self, inst_id: str, event: str, st: Optional[RuntimeState]) -> None:
        if inst_id != self.inst.id:
            return
        # 回调可能在任意线程，通过 Qt 信号切回 UI 线程
        self.emulator_event_sig.emit(event, st)

    def _do_toast(self, text: str) -> None:
        self._toast.show_message(text)

    def _handle_emulator_event(self, event: str, st: Optional[RuntimeState]) -> None:
        if self._shutting_down:
            return
        self.state = st
        if event == "launching":
            self.state_lbl.setText("启动中…")
            self.loading.setText("正在启动安卓设备…\n首次启动约需 15~60 秒")
            self.loading.show()
        elif event == "ready":
            self._restarting = False
            self.state_lbl.setText("")
            self.loading.hide()
            self._attach_runtime()
        elif event == "error":
            if self._restarting:
                return
            self.state_lbl.setText("启动失败")
            self.loading.setText(f"启动失败：{st.last_error if st else '未知错误'}\n请查看日志或在“更多”中重启设备")
            self.loading.show()
        elif event in ("stopping", "stopped"):
            if self._restarting:
                return
            self._detach_runtime()
            self.state_lbl.setText("已停止")
            self.loading.setText("设备已停止")
            self.loading.show()
            if event == "stopped" and not self._shutting_down:
                self.close()

    def _attach_runtime(self) -> None:
        if self._ready or self.state is None:
            return
        self._ready = True
        self.client = EmulatorClient("127.0.0.1", self.state.grpc_port)
        self.call_worker = CallWorker(self.client, self)
        self.call_worker.start()
        self.frame_worker = FrameWorker(self.client, 720, max_fps=float(self.inst.max_fps_limit or 60), parent=self)
        self.frame_worker.frame_ready.connect(self._on_frame)
        self.frame_worker.fps_updated.connect(self._on_fps)
        self.frame_worker.start()
        # 初始化音量与显示
        self.call_worker.post(self._sync_volume_on_attach)

    def _sync_volume_on_attach(self) -> None:
        # 设备启动后音量档位回到默认（约 7/15）
        self._volume_device_step = int(round(self._volume * 15 / 100))

    def _detach_runtime(self) -> None:
        self._ready = False
        fw, self.frame_worker = self.frame_worker, None
        if fw:
            fw.stop()
            fw.wait(1500)
        cw, self.call_worker = self.call_worker, None
        if cw:
            cw.stop()
        cl, self.client = self.client, None
        if cl:
            cl.close()
        self._stop_record(keep_file=True)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._shutting_down and self.inst and self.emu_manager.is_running(self.inst.id):
            if self.settings.get("exit_confirm", True):
                box = QMessageBox(self)
                box.setWindowTitle("退出安卓设备")
                box.setText(f"确定要关闭「{self.inst.name}」吗？")
                box.setIcon(QMessageBox.Icon.Question)
                b_close = box.addButton("关闭设备", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is not b_close:
                    event.ignore()
                    return
        self._shutting_down = True
        self._detach_runtime()
        self._fps_timer.stop()
        self.closed.emit(self.inst.id)
        iid = self.inst.id
        if self.emu_manager.is_running(iid):
            threading.Thread(target=self._close_stop_worker, args=(iid,), daemon=True).start()
        event.accept()

    def _close_stop_worker(self, iid: str) -> None:
        try:
            self.emu_manager.stop(iid, timeout=40)
        except Exception:
            pass

    def force_close(self) -> None:
        self._shutting_down = True
        self._detach_runtime()
        self._fps_timer.stop()
        self.close()

    # ---------- frames & status ----------
    def _on_frame(self, img: QImage) -> None:
        self.canvas.set_image(img)
        w, h = img.width(), img.height()
        prev = self._frame_size
        self._frame_size = (w, h)
        self._layout_overlays()
        if self.inst.window_auto_rotation and prev != (w, h) and prev[0] > 0:
            self._sync_window_orientation(w, h)

    def _sync_window_orientation(self, fw: int, fh: int) -> None:
        """画面横竖屏变化时，若开启“窗口自动旋转”，同步调整窗口长宽比。"""
        if self.isFullScreen() or self.isMaximized():
            return
        frame_landscape = fw > fh
        win_landscape = self.width() > self.height()
        if frame_landscape == win_landscape:
            return
        # 以当前窗口短边作为新宽度，按画面比例计算高度
        short = min(self.width(), self.height())
        long = min(max(short * max(fw, fh) / max(1, min(fw, fh)), 480), 1100)
        new_w, new_h = (int(long), int(short)) if frame_landscape else (int(short), int(long))
        self.resize(new_w, new_h)
        self._layout_overlays()

    def _on_fps(self, fps: float) -> None:
        self._fps = fps

    def _refresh_status(self) -> None:
        if self.inst.show_fps or self.settings.get("fps_show", False):
            self.fps_lbl.setText(f"{self._fps:.0f} FPS")
        else:
            self.fps_lbl.setText("")
        if self._recording_started:
            secs = int(time.time() - self._recording_started)
            self.btn_record.setText(f"● {secs // 60:02d}:{secs % 60:02d}")
        # 初始化时可能状态已是 running（窗口晚于启动）
        if not self._ready and self.state is not None and self.state.state == "running":
            self.state_lbl.setText("")
            self.loading.hide()
            self._attach_runtime()

    # ---------- touch ----------
    def _to_dev(self, x: int, y: int) -> tuple[int, int]:
        """帧像素坐标（当前帧缩放后）换算到设备当前方向的像素坐标。"""
        cw, ch = self._frame_size
        dw, dh = self.inst.width, self.inst.height
        if cw <= 0 or ch <= 0:
            return x, y
        if cw > ch:
            # 横屏：gRPC 返回的帧与触控坐标系均为 (max, min)
            base_w, base_h = max(dw, dh), min(dw, dh)
        else:
            base_w, base_h = min(dw, dh), max(dw, dh)
        return int(round(x * base_w / cw)), int(round(y * base_h / ch))

    def _on_touch_down(self, x: int, y: int) -> None:
        if not self.call_worker:
            return
        dx, dy = self._to_dev(x, y)
        self.call_worker.post(self.client.send_touch, dx, dy, True, 1)

    def _on_touch_move(self, x: int, y: int) -> None:
        if not self.call_worker:
            return
        dx, dy = self._to_dev(x, y)
        self.call_worker.post(self.client.send_touch, dx, dy, True, 1)

    def _on_touch_up(self, x: int, y: int) -> None:
        if not self.call_worker:
            return
        dx, dy = self._to_dev(x, y)
        self.call_worker.post(self.client.send_touch, dx, dy, False, 1)

    def _on_wheel(self, direction: float) -> None:
        # 滚轮 -> 垂直滑动
        if not self.call_worker:
            return
        dw, dh = self.inst.width, self.inst.height

        def swipe() -> None:
            c = self.client
            cx = dw // 2
            start = int(dh * (0.35 if direction > 0 else 0.65))
            end = int(dh * (0.65 if direction > 0 else 0.35))
            c.send_touch(cx, start, True, 1)
            steps = 8
            for i in range(1, steps + 1):
                y = start + (end - start) * i // steps
                c.send_touch(cx, y, True, 1)
                time.sleep(0.012)
            c.send_touch(cx, end, False, 1)

        self.call_worker.post(swipe)

    # ---------- keyboard (keymap) ----------
    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.isAutoRepeat():
            return
        key = event.key()
        modifiers = event.modifiers()
        # 组合键（Ctrl/Alt/Meta）不拦截，留给窗口快捷键
        if modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
                        | Qt.KeyboardModifier.MetaModifier):
            super().keyPressEvent(event)
            return
        # 优先使用键位方案中的映射
        matched = self._match_keymap(key)
        if matched:
            self._activate_keymap_item(matched, down=True)
            return
        # 否则把物理键直接转给 Android
        android_key = self._qt_key_to_android(key)
        if android_key and self.call_worker:
            self.call_worker.post(self.client.send_key, android_key)
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.isAutoRepeat():
            return
        key = event.key()
        matched = self._match_keymap(key)
        if matched:
            self._activate_keymap_item(matched, down=False)
            return
        super().keyReleaseEvent(event)

    def _qt_key_to_android(self, key: int) -> Optional[str]:
        name = qt_key_to_name(key)
        if name is None:
            return None
        name = ANDROID_KEY_ALIASES.get(name, name)
        if len(name) == 1:
            return name
        return name

    def _match_keymap(self, qt_key: int) -> Optional[dict[str, Any]]:
        items = self._keymap_lookup.get(qt_key)
        if not items:
            return None
        return items[0]

    def _activate_keymap_item(self, item: dict[str, Any], down: bool) -> None:
        if not self.call_worker:
            return
        item_id = str(item.get("id", ""))
        typ = item.get("type", "key")
        if typ == "key":
            android_key = item.get("android_key") or ANDROID_KEY_ALIASES.get(item.get("key", ""), item.get("key", ""))
            if down:
                self._mark_item(item_id, item, True)
                self.call_worker.post(self.client.send_key, android_key)
            else:
                self._mark_item(item_id, item, False)
        elif typ in ("tap", "dpad", "fire") or "x" in item:
            # 点击/方向/开火 -> 以归一化坐标在画布上点按
            if down:
                self._mark_item(item_id, item, True)
                cw, ch = self._frame_size
                nx, ny = float(item.get("x", 0.5)), float(item.get("y", 0.5))
                dx, dy = int(nx * cw), int(ny * ch)
                dx, dy = self._to_dev(dx, dy)
                ident = 2 + (hash(item_id) % 8)
                self.call_worker.post(self.client.send_touch, dx, dy, True, ident)
            else:
                self._mark_item(item_id, item, False)
                cw, ch = self._frame_size
                nx, ny = float(item.get("x", 0.5)), float(item.get("y", 0.5))
                dx, dy = int(nx * cw), int(ny * ch)
                dx, dy = self._to_dev(dx, dy)
                ident = 2 + (hash(item_id) % 8)
                self.call_worker.post(self.client.send_touch, dx, dy, False, ident)

    def _mark_item(self, item_id: str, item: dict[str, Any], down: bool) -> None:
        count = self._item_pressed_counts.get(item_id, 0)
        if down:
            self._item_pressed_counts[item_id] = count + 1
        else:
            count = max(0, count - 1)
            if count == 0:
                self._item_pressed_counts.pop(item_id, None)
            else:
                self._item_pressed_counts[item_id] = count
        if self._overlay_keys:
            self.canvas.flash_pressed_items(set(self._item_pressed_counts.keys()))

    def _toggle_keymap_overlay(self, checked: bool) -> None:
        self._overlay_keys = checked
        self.canvas.show_keymap_overlay = checked
        profile = self.manager.load_keymap(self.inst)
        self.canvas.keymap_items = profile.keys
        self.canvas.update()

    # ---------- device actions ----------
    def _send_android_key(self, key: str) -> None:
        if self.call_worker:
            self.call_worker.post(self.client.send_key, key)

    def _rotate_screen(self) -> None:
        if not self.state:
            return
        port = self.state.console_port
        threading.Thread(target=lambda: console_command(port, "rotate", timeout=2), daemon=True).start()
        self._toast.show_message("已旋转屏幕")

    def _shake(self) -> None:
        if self.call_worker:
            self.call_worker.post(self.client.shake, 20.0, 0.5)
            self._toast.show_message("摇一摇")

    def _volume_set(self, level: int) -> None:
        if self.call_worker:
            self.call_worker.post(self._apply_volume, level)

    def _apply_volume(self, level: int) -> None:
        if not self.state or not self.client:
            return
        # Android 媒体音量共 15 档，按目标档位与当前档位的差值发送音量键
        target_step = int(round(max(0, min(100, level)) * 15 / 100))
        current = getattr(self, "_volume_device_step", 7)
        delta = target_step - current
        if delta == 0:
            return
        key = "VolumeUp" if delta > 0 else "VolumeDown"
        for _ in range(abs(delta)):
            try:
                self.client.send_key(key)
                time.sleep(0.04)
            except Exception:
                break
        self._volume_device_step = target_step

    def _open_volume_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("调整音量")
        dlg.setFixedWidth(320)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        lbl = QLabel("媒体音量")
        lbl.setFixedWidth(64)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(getattr(self, "_volume", 50))
        val = QLabel(str(slider.value()))
        val.setFixedWidth(32)
        row.addWidget(lbl)
        row.addWidget(slider, 1)
        row.addWidget(val)
        lay.addLayout(row)

        btns = QHBoxLayout()
        btns.addStretch(1)
        apply_btn = QPushButton("应用")
        apply_btn.setObjectName("Primary")
        cancel_btn = QPushButton("取消")
        btns.addWidget(cancel_btn)
        btns.addWidget(apply_btn)
        lay.addLayout(btns)

        def on_change(v: int) -> None:
            val.setText(str(v))

        slider.valueChanged.connect(on_change)

        def apply() -> None:
            level = slider.value()
            self._volume = level
            self._volume_set(level)
            dlg.accept()

        apply_btn.clicked.connect(apply)
        cancel_btn.clicked.connect(dlg.reject)
        dlg.exec()

    def _install_apk(self) -> None:
        if not self.state:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "选择 APK 文件", str(Path.home() / "Downloads"),
                                                "Android 应用 (*.apk);;所有文件 (*)")
        if not paths:
            return
        self._install_apk_paths(paths)

    def _install_apk_paths(self, paths: list[str]) -> None:
        prog = QProgressDialog("正在安装 APK…", "", 0, 0, self)
        prog.setWindowTitle("安装 APK")
        prog.setCancelButton(None)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        prog.show()

        results: list[tuple[str, bool, str]] = []

        def worker() -> tuple[bool, str]:
            ok_all = True
            for p in paths:
                ok, msg = self.emu_manager.install_apk(self.inst.id, p, timeout=240)
                results.append((os.path.basename(p), ok, msg))
                if ok:
                    try:
                        installed_meta.append(self.emu_manager.parse_apk(p))
                    except Exception:
                        installed_meta.append({})
                if not ok:
                    ok_all = False
            return ok_all, ""

        t = TaskThread(worker, self)

        def finished(ok: bool, _msg: str) -> None:
            prog.close()
            if ok:
                # 安装成功：尝试解析首个已安装应用的名称/包名，并询问是否立即打开
                first = installed_meta[0] if installed_meta else {}
                app_label = first.get("label") or "应用"
                pkg = first.get("package") or ""
                self._toast.show_message(f"已安装 {app_label}")
                box = QMessageBox(self)
                box.setWindowTitle("安装成功")
                box.setIcon(QMessageBox.Icon.Information)
                if len(paths) == 1 and pkg:
                    box.setText(f"已安装：{app_label}\n包名：{pkg}\n\n是否立即打开？")
                    b_open = box.addButton("立即打开", QMessageBox.ButtonRole.AcceptRole)
                    box.addButton("完成", QMessageBox.ButtonRole.RejectRole)
                    box.exec()
                    if box.clickedButton() is b_open:
                        self._launch_app(pkg, first.get("launchable", ""))
                else:
                    names = "\n".join(f"✓ {m.get('label') or os.path.basename(p)}  ({m.get('package', '')})"
                                      for p, m in zip(paths, installed_meta))
                    box.setText(f"已安装 {len(paths)} 个应用：\n{names}\n\n可在右侧「应用」列表中查看和启动。")
                    box.exec()
                return
            lines = []
            for name, iok, imsg in results:
                if iok:
                    lines.append(f"✓ {name}")
                else:
                    lines.append(f"✗ {name}：{imsg.splitlines()[-1] if imsg else '失败'}")
            box = QMessageBox(self)
            box.setWindowTitle("安装结果")
            box.setText("\n".join(lines) if lines else "安装失败")
            box.setIcon(QMessageBox.Icon.Warning)
            box.exec()

        installed_meta: list[dict[str, str]] = []
        t.done.connect(finished)
        t.start()
        self._install_task = t

    def _launch_app(self, package: str, activity: str = "") -> None:
        ok, msg = self.emu_manager.launch_app(self.inst.id, package, activity)
        if ok:
            self._toast.show_message("已启动应用")
        else:
            self._toast.show_message(f"启动失败：{msg[:60]}")

    def _open_app_list(self) -> None:
        AppManagerDialog(self, self.inst, self.emu_manager).exec()

    def _open_gps_dialog(self) -> None:
        if not self.client:
            return
        GpsDialog(self.client, self.inst, self).exec()

    def _open_keymap_editor(self) -> None:
        KeymapEditorDialog(self, self.inst, self.manager).exec()
        profile = self.manager.load_keymap(self.inst)
        self._keymap_lookup = build_key_lookup(profile.keys)
        self.canvas.keymap_items = profile.keys
        self.canvas.update()

    # ---------- recording ----------
    def _toggle_record(self, checked: bool) -> None:
        if checked:
            self._start_record()
        else:
            self._stop_record(keep_file=True)

    def _start_record(self) -> None:
        if not self.state:
            self.btn_record.setChecked(False)
            return
        if self._recording_started:
            return
        out_dir = Path(self.settings.get("shared_folder") or SHARED_DIR) / "recordings"
        out_dir.mkdir(parents=True, exist_ok=True)
        name = time.strftime("record_%Y%m%d_%H%M%S")
        local = out_dir / f"{name}.mp4"
        remote = f"/data/local/tmp/{name}.mp4"
        self._record_remote = remote
        self._record_local = str(local)
        self._recording_started = time.time()
        iid = self.inst.id

        def run_record() -> None:
            # 设备端 screenrecord 录制为 mp4，停止时用 SIGINT 让文件正常收尾
            self.emu_manager.adb(iid, ["shell", "rm", "-f", remote], timeout=5)
            proc = subprocess.Popen(
                [str(self._adb_path()), "-s", f"127.0.0.1:{self.state.adb_port}",
                 "shell", "screenrecord", "--bit-rate", "8000000",
                 "--time-limit", "180", remote],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env={**os.environ, "ANDROID_ADB_SERVER_PORT": str(self._adb_port())},
            )
            self._record_proc = proc
            try:
                proc.wait()
            except Exception:
                pass

        self._record_thread = threading.Thread(target=run_record, daemon=True)
        self._record_thread.start()
        self.btn_record.setText("● 00:00")
        self._toast.show_message("开始录制（最长 3 分钟）")

    def _stop_record(self, keep_file: bool = True) -> None:
        if not self._recording_started:
            return
        self._recording_started = 0.0
        if hasattr(self, "btn_record"):
            self.btn_record.setChecked(False)
            self.btn_record.setText("录制")
        iid = self.inst.id
        remote = self._record_remote
        if not remote:
            return
        # 直接向设备端 screenrecord 发 SIGINT 停止录制（不依赖本地 adb 子进程句柄）
        self.emu_manager.adb(iid, ["shell", "pkill", "-INT", "screenrecord"], timeout=5)
        # 本地 adb 子进程会随设备端命令结束而退出
        self._record_proc = None
        if keep_file:
            def do_pull() -> None:
                time.sleep(1.2)
                for _ in range(15):
                    rc, out, _ = self.emu_manager.adb(
                        iid, ["shell", "ls", "-l", remote], timeout=5)
                    if rc == 0 and " 0 " not in out:
                        break
                    time.sleep(0.5)
                self.emu_manager.adb(iid, ["pull", remote, self._record_local], timeout=60)
                self.emu_manager.adb(iid, ["shell", "rm", "-f", remote], timeout=5)
                self.record_saved_sig.emit(self._record_local)

            threading.Thread(target=do_pull, daemon=True).start()

    def _on_record_saved(self, path: str) -> None:
        path = path or self._record_local
        self._toast.show_message("录制已保存")
        if path and Path(path).exists():
            box = QMessageBox(self)
            box.setWindowTitle("录制完成")
            box.setText(f"录制文件已保存到：\n{path}")
            open_btn = box.addButton("打开文件夹", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is open_btn:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    def _adb_path(self):
        from ..paths import ADB_BIN
        import shutil
        return ADB_BIN if ADB_BIN.exists() else (shutil.which("adb") or "adb")

    def _adb_port(self):
        from ..paths import ADB_SERVER_PORT_BASE
        return ADB_SERVER_PORT_BASE

    # ---------- screenshot ----------
    def _screenshot(self) -> None:
        if not self.client:
            return
        out_dir = Path(self.settings.get("shared_folder") or SHARED_DIR) / "screenshots"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / time.strftime("screenshot_%Y%m%d_%H%M%S.png")

        def grab() -> None:
            try:
                data = self.client.get_screenshot_png(0, 0, timeout=10)
                if data:
                    path.write_bytes(data)
                    self.screenshot_saved_sig.emit(str(path))
            except Exception:
                pass

        threading.Thread(target=grab, daemon=True).start()

    def _on_screenshot_saved(self, path: str) -> None:
        self._toast.show_message(f"截图已保存：{Path(path).name}")
        box = QMessageBox(self)
        box.setWindowTitle("截图完成")
        box.setText(f"已保存到：\n{path}")
        open_btn = box.addButton("在访达中显示", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    # ---------- shared folder ----------
    def _open_shared_folder(self) -> None:
        folder = Path(self.settings.get("shared_folder") or SHARED_DIR)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self._toast.show_message("已打开共享文件夹")

    # ---------- adb ----------
    def _open_adb_shell(self) -> None:
        if not self.state:
            return
        adb = str(self._adb_path())
        script = f'''#!/bin/bash
export ANDROID_ADB_SERVER_PORT={self._adb_port()}
"{adb}" connect 127.0.0.1:{self.state.adb_port} >/dev/null 2>&1
echo "Nebula ADB Shell — 设备: {self.inst.name} (127.0.0.1:{self.state.adb_port})"
echo "输入 exit 退出。"
"{adb}" -s 127.0.0.1:{self.state.adb_port} shell
'''
        tmp = Path("/tmp") / f"nebula_adb_{self.inst.id}.command"
        tmp.write_text(script, encoding="utf-8")
        tmp.chmod(0o755)
        # 用 Terminal 打开
        subprocess.Popen(["open", "-a", "Terminal", str(tmp)])

    # ---------- device info ----------
    def _show_device_info(self) -> None:
        st = self.state
        if not st:
            QMessageBox.information(self, "设备信息", "设备未运行")
            return
        info_lines: list[str] = []
        try:
            props = {}
            for key in ("ro.product.model", "ro.product.brand", "ro.product.device",
                        "ro.build.version.release", "ro.build.version.sdk", "ro.product.cpu.abi"):
                rc, out, _ = self.emu_manager.adb(self.inst.id, ["shell", "getprop", key], timeout=5)
                props[key] = out.strip()
            rc, uptime, _ = self.emu_manager.adb(self.inst.id, ["shell", "cat", "/proc/uptime"], timeout=5)
            rc, ip, _ = self.emu_manager.adb(self.inst.id, ["shell", "ip", "route"], timeout=5)
            info_lines = [
                f"实例名称：{self.inst.name}",
                f"模拟器版本：Nebula 1.0.0 (Android Emulator 37.4.4)",
                f"安卓版本：Android {props.get('ro.build.version.release', '?')} (API {props.get('ro.build.version.sdk', '?')})",
                f"CPU 架构：{props.get('ro.product.cpu.abi', '?')}",
                f"手机品牌：{self.inst.phone_brand}",
                f"手机型号：{self.inst.phone_model}",
                f"入网型号：{self.inst.phone_miit}",
                f"IMEI：{self.inst.phone_imei}",
                f"MAC 地址：{self.inst.mac_address}",
                f"屏幕尺寸：{self.inst.width} × {self.inst.height} ({self.inst.dpi} DPI)",
                f"处理器：{self.inst.cpu_cores} 核",
                f"运行内存：{self.inst.ram_mb / 1024:.1f} GB",
                f"GPU 型号：{self.inst.gpu_model}",
                f"Root 权限：{'开启' if self.inst.root_enable else '关闭'}",
                f"ADB 调试端口：{st.adb_port}",
                f"gRPC 控制端口：{st.grpc_port}",
                f"运行时间：{st and int(time.time() - st.started_at)} 秒",
                f"配置文件：{self.inst.avd_dir() / 'config.ini'}",
            ]
        except Exception as e:  # noqa: BLE001
            info_lines = [f"获取设备信息失败：{e}"]

        dlg = QDialog(self)
        dlg.setWindowTitle("设备信息")
        dlg.resize(480, 460)
        lay = QVBoxLayout(dlg)
        title = QLabel(self.inst.name)
        title.setObjectName("Title")
        lay.addWidget(title)
        txt = QLabel("\n".join(info_lines))
        txt.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        txt.setWordWrap(True)
        txt.setStyleSheet(
            "background-color:#161923; border:1px solid #2c3145; border-radius:10px; padding:14px 16px; line-height:160%;")
        lay.addWidget(txt, 1)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        copy_btn = QPushButton("复制信息")
        close_btn = QPushButton("关闭")
        close_btn.setObjectName("Primary")
        btn_row.addWidget(copy_btn)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)
        copy_btn.clicked.connect(
            lambda: (QApplication.clipboard().setText("\n".join(info_lines)), self._toast.show_message("已复制")))
        close_btn.clicked.connect(dlg.accept)
        dlg.exec()

    # ---------- fullscreen ----------
    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.toolbar.show()
        else:
            self.toolbar.hide()
            self.showFullScreen()
        QTimer.singleShot(80, self._layout_overlays)

    # ---------- more menu ----------
    def _show_more_menu(self) -> None:
        menu = QMenu(self)
        a_fs = menu.addAction("全屏显示 (F11)")
        a_fs.triggered.connect(self._toggle_fullscreen)
        menu.addSeparator()
        a_wipe = menu.addAction("清除数据并重启")
        a_wipe.triggered.connect(self._wipe_and_restart)
        a_restart = menu.addAction("重启安卓设备")
        a_restart.triggered.connect(self._restart_device)
        a_stop = menu.addAction("关闭安卓设备")
        a_stop.triggered.connect(self._stop_device)
        menu.addSeparator()
        a_keymap_mgr = menu.addAction("键位编辑…")
        a_keymap_mgr.triggered.connect(self._open_keymap_editor)
        a_snap = menu.addAction("立即保存快照")
        a_snap.triggered.connect(self._take_snapshot)
        a_logs = menu.addAction("打开日志目录")
        a_logs.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.settings.get("shared_folder") or SHARED_DIR).parent / "logs"))))
        menu.addSeparator()
        a_info = menu.addAction("设备信息…")
        a_info.triggered.connect(self._show_device_info)
        pos = self.btn_menu.mapToGlobal(self.btn_menu.rect().bottomLeft())
        menu.exec(pos)

    def _restart_device(self) -> None:
        if not self.state:
            return
        self._restarting = True
        self._detach_runtime()
        threading.Thread(target=self._restart_worker, daemon=True).start()
        self.state_lbl.setText("重启中…")
        self.loading.setText("正在重启安卓设备…")
        self.loading.show()

    def _wipe_and_restart(self) -> None:
        if not self.state:
            return
        box = QMessageBox(self)
        box.setWindowTitle("清除数据并重启")
        box.setText("将清除设备内所有应用和数据，恢复到初始状态，确定继续吗？")
        b_yes = box.addButton("清除并重启", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not b_yes:
            return
        self._restarting = True
        self._detach_runtime()
        threading.Thread(target=self._restart_worker, args=(True,), daemon=True).start()
        self.state_lbl.setText("重启中…")
        self.loading.setText("正在清除数据并重启…")
        self.loading.show()

    def _restart_worker(self, wipe: bool = False) -> None:
        iid = self.inst.id
        self.emu_manager.stop(iid, timeout=40, save_snapshot=not wipe)
        # 停止完成后再启动
        for _ in range(80):
            if not self.emu_manager.is_running(iid):
                break
            time.sleep(0.25)
        time.sleep(0.5)
        try:
            self.emu_manager.launch(self.inst, wipe_data=wipe, cold_boot=True)
        except Exception:  # noqa: BLE001
            self.emu_manager.states.pop(iid, None)
            st_err = RuntimeState(instance_id=iid, state="error", last_error="重启失败")
            self.emu_manager.states[iid] = st_err
            self.emulator_event_sig.emit("error", st_err)

    def _stop_device(self) -> None:
        if not self.state:
            return
        self._shutting_down = True
        self._detach_runtime()
        threading.Thread(target=self.emu_manager.stop, args=(self.inst.id,), daemon=True).start()
        self.close()

    def _take_snapshot(self) -> None:
        if not self.state:
            return
        port = self.state.console_port
        self._toast.show_message("正在保存快照…")
        threading.Thread(target=self._snapshot_worker, args=(port,), daemon=True).start()

    def _snapshot_worker(self, port: int) -> None:
        out = console_command(port, "avd snapshot save default_boot", timeout=5)
        ok = "OK" in out
        self.toast_sig.emit("快照已保存" if ok else "快照保存失败")


def _app_icon() -> QIcon:
    pm = QPixmap(128, 128)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(QColor("#5b7cfa"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(8, 8, 112, 112, 28, 28)
    p.setPen(QColor("white"))
    f = QFont()
    f.setPointSize(54)
    f.setBold(True)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "N")
    p.end()
    return QIcon(pm)


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------

class GpsDialog(QDialog):
    """虚拟定位对话框。"""

    def __init__(self, client: EmulatorClient, inst: Instance, parent=None) -> None:
        super().__init__(parent)
        self.client = client
        self.inst = inst
        self.setWindowTitle("虚拟定位")
        self.setFixedWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        tip = QLabel("输入经纬度并点击“定位”，设备将立即切换到该位置。")
        tip.setObjectName("Hint")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.lat_edit = QLineEdit("31.2304")
        self.lon_edit = QLineEdit("121.4737")
        self.alt_edit = QLineEdit("10")
        grid.addWidget(QLabel("纬度"), 0, 0)
        grid.addWidget(self.lat_edit, 0, 1)
        grid.addWidget(QLabel("经度"), 1, 0)
        grid.addWidget(self.lon_edit, 1, 1)
        grid.addWidget(QLabel("海拔 (m)"), 2, 0)
        grid.addWidget(self.alt_edit, 2, 1)
        lay.addLayout(grid)

        presets = QHBoxLayout()
        presets.addWidget(QLabel("常用位置"))
        self.city_combo = QComboBox()
        self.cities = [
            ("北京 天安门", 39.9087, 116.3975),
            ("上海 外滩", 31.2304, 121.4737),
            ("广州 塔", 23.1065, 113.3246),
            ("深圳 市民中心", 22.5431, 114.0579),
            ("杭州 西湖", 30.2460, 120.1551),
            ("成都 天府广场", 30.6570, 104.0657),
            ("纽约", 40.7128, -74.0060),
            ("东京", 35.6762, 139.6503),
            ("伦敦", 51.5074, -0.1278),
        ]
        for name, _, _ in self.cities:
            self.city_combo.addItem(name)
        self.city_combo.currentIndexChanged.connect(self._pick_city)
        presets.addWidget(self.city_combo, 1)
        lay.addLayout(presets)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("关闭")
        apply = QPushButton("定位")
        apply.setObjectName("Primary")
        btns.addWidget(cancel)
        btns.addWidget(apply)
        lay.addLayout(btns)
        cancel.clicked.connect(self.reject)
        apply.clicked.connect(self._apply)

    def _pick_city(self, idx: int) -> None:
        _name, lat, lon = self.cities[idx]
        self.lat_edit.setText(f"{lat:.4f}")
        self.lon_edit.setText(f"{lon:.4f}")

    def _apply(self) -> None:
        try:
            lat = float(self.lat_edit.text().strip())
            lon = float(self.lon_edit.text().strip())
            alt = float(self.alt_edit.text().strip() or "0")
            if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "虚拟定位", "请输入有效的经纬度（纬度 -90~90，经度 -180~180）")
            return
        try:
            self.client.set_gps(lat, lon, alt)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "虚拟定位", f"设置失败：{e}")
            return
        QMessageBox.information(self, "虚拟定位", f"已定位到\n纬度 {lat:.4f}，经度 {lon:.4f}")


class KeymapEditorDialog(QDialog):
    """键位方案编辑器：增删按键、绑定键盘键、编辑悬浮位置。"""

    def __init__(self, parent: "DeviceWindow", inst: Instance, manager: InstanceManager) -> None:
        super().__init__(parent)
        self.parent_window = parent
        self.inst = inst
        self.manager = manager
        self.setWindowTitle("键位编辑")
        self.resize(760, 560)
        self._profile = manager.load_keymap(inst)
        self._dirty = False

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        # top row: profile name + actions
        top = QHBoxLayout()
        top.addWidget(QLabel("方案名称"))
        self.name_edit = QLineEdit(self._profile.name)
        self.name_edit.setMaximumWidth(220)
        top.addWidget(self.name_edit)
        top.addStretch(1)
        reset_btn = QPushButton("重置为默认")
        reset_btn.clicked.connect(self._reset)
        top.addWidget(reset_btn)
        root.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(12)

        # left list
        left = QVBoxLayout()
        left.addWidget(QLabel("按键列表"))
        self.list_widget = QListWidget()
        self.list_widget.currentRowChanged.connect(self._on_row)
        left.addWidget(self.list_widget, 1)
        row2 = QHBoxLayout()
        add_btn = QPushButton("新增按键")
        add_btn.clicked.connect(self._add_item)
        del_btn = QPushButton("删除")
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._del_item)
        row2.addWidget(add_btn)
        row2.addWidget(del_btn)
        left.addLayout(row2)
        body.addLayout(left, 3)

        # right editor
        right = QVBoxLayout()
        right.addWidget(QLabel("按键设置"))
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        self.type_combo = QComboBox()
        self.type_combo.addItem("按键（发送 Android 按键）", "key")
        self.type_combo.addItem("点击屏幕（映射到屏幕坐标）", "tap")
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        form.addWidget(QLabel("类型"), 0, 0)
        form.addWidget(self.type_combo, 0, 1)

        self.key_combo = QComboBox()
        self.key_combo.setEditable(True)
        self.key_combo.addItems([k for k, _ in _key_choices()])
        form.addWidget(QLabel("键盘按键"), 1, 0)
        form.addWidget(self.key_combo, 1, 1)

        self.android_combo = QComboBox()
        self.android_combo.setEditable(True)
        self.android_combo.addItems([
            "GoBack", "GoHome", "AppSwitch", "VolumeUp", "VolumeDown", "Power",
            "Menu", "Search", "Camera", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
            "Return", "Backspace", "Delete", "Tab", " ", "Shift", "Ctrl", "Alt",
        ])
        form.addWidget(QLabel("Android 按键"), 2, 0)
        form.addWidget(self.android_combo, 2, 1)

        self.label_edit = QLineEdit()
        form.addWidget(QLabel("备注/标签"), 3, 0)
        form.addWidget(self.label_edit, 3, 1)

        self.x_spin = QDoubleSpinBox()
        self.x_spin.setRange(0.0, 1.0)
        self.x_spin.setSingleStep(0.01)
        self.x_spin.setDecimals(2)
        self.y_spin = QDoubleSpinBox()
        self.y_spin.setRange(0.0, 1.0)
        self.y_spin.setSingleStep(0.01)
        self.y_spin.setDecimals(2)
        form.addWidget(QLabel("悬浮位置 X"), 4, 0)
        form.addWidget(self.x_spin, 4, 1)
        form.addWidget(QLabel("悬浮位置 Y"), 5, 0)
        form.addWidget(self.y_spin, 5, 1)

        self.apply_edit_btn = QPushButton("保存此项修改")
        self.apply_edit_btn.clicked.connect(self._apply_current)
        form.addWidget(self.apply_edit_btn, 6, 1)
        right.addLayout(form)
        right.addStretch(1)
        body.addLayout(right, 2)
        root.addLayout(body, 1)

        # bottom
        bottom = QHBoxLayout()
        hint = QLabel("提示：开启设备窗口的“预置键位”可在画面上看到按键位置。")
        hint.setObjectName("Hint")
        bottom.addWidget(hint, 1)
        cancel = QPushButton("取消")
        save = QPushButton("保存方案")
        save.setObjectName("Primary")
        bottom.addWidget(cancel)
        bottom.addWidget(save)
        root.addLayout(bottom)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)

        self._refresh_list()

    def _refresh_list(self) -> None:
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for item in self._profile.keys:
            label = f"[{item.get('key', '?')}]  {item.get('label', '')}"
            self.list_widget.addItem(label)
        self.list_widget.blockSignals(False)
        if self._profile.keys:
            self.list_widget.setCurrentRow(0)
        else:
            self._clear_editor()

    def _current_item(self) -> Optional[dict[str, Any]]:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._profile.keys):
            return self._profile.keys[row]
        return None

    def _on_row(self, row: int) -> None:
        item = self._current_item()
        if not item:
            self._clear_editor()
            return
        self.type_combo.blockSignals(True)
        typ = item.get("type", "key")
        idx = max(0, self.type_combo.findData(typ))
        self.type_combo.setCurrentIndex(idx)
        self.type_combo.blockSignals(False)
        self.key_combo.setCurrentText(str(item.get("key", "")))
        self.android_combo.setCurrentText(str(item.get("android_key", "")))
        self.label_edit.setText(str(item.get("label", "")))
        self.x_spin.setValue(float(item.get("x", 0.5)))
        self.y_spin.setValue(float(item.get("y", 0.5)))
        self._on_type_changed()

    def _clear_editor(self) -> None:
        self.key_combo.setCurrentText("")
        self.android_combo.setCurrentText("")
        self.label_edit.setText("")
        self.x_spin.setValue(0.5)
        self.y_spin.setValue(0.5)

    def _on_type_changed(self, *args) -> None:
        is_key = self.type_combo.currentData() == "key"
        self.android_combo.setEnabled(is_key)

    def _apply_current(self) -> None:
        item = self._current_item()
        if not item:
            return
        typ = self.type_combo.currentData() or "key"
        item["type"] = typ
        item["key"] = self.key_combo.currentText().strip() or "a"
        item["android_key"] = self.android_combo.currentText().strip()
        item["label"] = self.label_edit.text().strip()
        item["x"] = round(self.x_spin.value(), 3)
        item["y"] = round(self.y_spin.value(), 3)
        self._mark_dirty()
        row = self.list_widget.currentRow()
        self._refresh_list()
        self.list_widget.setCurrentRow(row)

    def _add_item(self) -> None:
        existing = {k.get("key") for k in self._profile.keys}
        key = "z"
        for cand in "abcdefghijklmnopqrstuvwxyz":
            if cand not in existing:
                key = cand
                break
        item = {
            "id": f"k_{int(time.time() * 1000) % 1000000}",
            "type": "tap", "key": key, "label": "点击",
            "android_key": "", "x": 0.5, "y": 0.5,
        }
        self._profile.keys.append(item)
        self._mark_dirty()
        self._refresh_list()
        self.list_widget.setCurrentRow(len(self._profile.keys) - 1)

    def _del_item(self) -> None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._profile.keys):
            self._profile.keys.pop(row)
            self._mark_dirty()
            self._refresh_list()

    def _mark_dirty(self) -> None:
        self._dirty = True

    def _reset(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("重置键位方案")
        box.setText("方案将恢复至初始状态，同时将清除所有您个人所做的修改。")
        box.setIcon(QMessageBox.Icon.Question)
        b_yes = box.addButton("重置", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not b_yes:
            return
        from ..instances import DEFAULT_KEYMAP
        self._profile.keys = [dict(k) for k in DEFAULT_KEYMAP]
        self._mark_dirty()
        self._refresh_list()

    def _save(self) -> None:
        if not self._profile.keys:
            QMessageBox.warning(self, "键位编辑", "方案未配置任何按键，无法保存。")
            return
        self._profile.name = self.name_edit.text().strip() or "自定义方案"
        self.manager.save_keymap(self.inst, self._profile)
        self.accept()

    def reject(self) -> None:
        if self._dirty:
            box = QMessageBox(self)
            box.setWindowTitle("离开而不保存？")
            box.setText("将会回到本次编辑前的方案。")
            box.setIcon(QMessageBox.Icon.Question)
            b_leave = box.addButton("离开", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("继续编辑", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is not b_leave:
                return
        super().reject()


class AppManagerDialog(QDialog):
    """已安装应用管理：列出应用、启动、打开详情、卸载。"""

    def __init__(self, parent: "DeviceWindow", inst: Instance, emu_manager) -> None:
        super().__init__(parent)
        self.parent_window = parent
        self.inst = inst
        self.emu_manager = emu_manager
        self.setWindowTitle("应用管理")
        self.resize(560, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel("已安装的第三方应用"))
        top.addStretch(1)
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self._reload)
        install_btn = QPushButton("安装 APK")
        install_btn.setObjectName("Primary")
        install_btn.clicked.connect(self._install)
        top.addWidget(refresh_btn)
        top.addWidget(install_btn)
        root.addLayout(top)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(lambda _i: self._launch_selected())
        root.addWidget(self.list_widget, 1)

        self.hint = QLabel("提示：Android 13 的 AOSP 桌面不会自动放置应用图标，可在桌面上滑打开「所有应用」抽屉，或在此列表中双击启动。")
        self.hint.setObjectName("Hint")
        self.hint.setWordWrap(True)
        root.addWidget(self.hint)

        btns = QHBoxLayout()
        self.launch_btn = QPushButton("启动")
        self.launch_btn.setObjectName("Primary")
        self.launch_btn.clicked.connect(self._launch_selected)
        detail_btn = QPushButton("应用信息")
        detail_btn.clicked.connect(self._open_details)
        self.uninstall_btn = QPushButton("卸载")
        self.uninstall_btn.setObjectName("Danger")
        self.uninstall_btn.clicked.connect(self._uninstall_selected)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(self.launch_btn)
        btns.addWidget(detail_btn)
        btns.addWidget(self.uninstall_btn)
        btns.addStretch(1)
        btns.addWidget(close_btn)
        root.addLayout(btns)
        self._reload()

    def _reload(self) -> None:
        self.list_widget.clear()
        apps = self.emu_manager.query_packages(self.inst.id)
        for app in apps:
            label = app.get("label") or app.get("package")
            text = f"{label}   ({app.get('package')})"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, app)
            self.list_widget.addItem(item)
        if not apps:
            self.list_widget.addItem("（暂无第三方应用，点击「安装 APK」添加）")

    def _selected(self) -> Optional[dict[str, str]]:
        item = self.list_widget.currentItem()
        if not item:
            return None
        data = item.data(Qt.ItemDataRole.UserRole)
        return data if isinstance(data, dict) else None

    def _launch_selected(self) -> None:
        app = self._selected()
        if not app:
            return
        self.parent_window._launch_app(app.get("package", ""), app.get("activity", ""))
        self.accept()

    def _open_details(self) -> None:
        app = self._selected()
        if not app:
            return
        pkg = app.get("package", "")
        self.emu_manager.adb(self.inst.id, [
            "shell", "am", "start", "-a", "android.settings.APPLICATION_DETAILS_SETTINGS",
            "-d", f"package:{pkg}"], timeout=10)

    def _uninstall_selected(self) -> None:
        app = self._selected()
        if not app:
            return
        pkg = app.get("package", "")
        label = app.get("label") or pkg
        box = QMessageBox(self)
        box.setWindowTitle("卸载应用")
        box.setText(f"确定要卸载「{label}」吗？")
        b_yes = box.addButton("卸载", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not b_yes:
            return
        ok, msg = self.emu_manager.uninstall_app(self.inst.id, pkg)
        if not ok:
            QMessageBox.warning(self, "卸载失败", msg)
        self._reload()

    def _install(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择 APK 文件", str(Path.home() / "Downloads"),
                                                "Android 应用 (*.apk);;所有文件 (*)")
        if not paths:
            return
        results = []
        for p in paths:
            ok, msg = self.emu_manager.install_apk(self.inst.id, p, timeout=240)
            results.append((os.path.basename(p), ok, msg))
        failed = [r for r in results if not r[1]]
        if failed:
            QMessageBox.warning(self, "安装失败", "\n".join(f"✗ {n}：{m.splitlines()[-1] if m else ''}" for n, _, m in failed))
        self._reload()


def _key_choices() -> list[tuple[str, str]]:
    from ..input_map import SPECIAL_KEYS
    return SPECIAL_KEYS
