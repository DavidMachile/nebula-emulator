"""主窗口：设备管理器（实例列表、创建/编辑/复制/删除、设置）。"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QTimer, Signal, QSize, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap, QPainter, QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QTabWidget, QVBoxLayout,
    QWidget, QButtonGroup, QRadioButton, QTextEdit, QApplication,
)

from .. import APP_DISPLAY_NAME, __version__
from ..config import Settings
from ..emulator import EmulatorManager, RuntimeState, run_adb, ADB_SERVER_PORT_BASE, ensure_adb_server
from ..instances import (
    CUTOUT_STYLES, GPU_MODELS, PERF_TYPES, PHONE_BRANDS, RESOLUTION_PRESETS, Instance,
    InstanceManager, random_imei, random_mac,
)
from ..paths import SHARED_DIR, ensure_dirs
from .device_window import DeviceWindow, _app_icon


class MainWindow(QMainWindow):
    state_changed_sig = Signal()

    def __init__(self, manager: InstanceManager, settings: Settings,
                 emu_manager: EmulatorManager) -> None:
        super().__init__()
        self.manager = manager
        self.settings = settings
        self.emu_manager = emu_manager
        self.windows: dict[str, DeviceWindow] = {}
        self.setWindowTitle(f"{APP_DISPLAY_NAME}  ·  v{__version__}")
        self.setWindowIcon(_app_icon())
        self.resize(1000, 680)
        self.setMinimumSize(820, 560)

        self._build_ui()
        self.state_changed_sig.connect(self._refresh_cards)
        self.emu_manager.add_listener(self._on_emulator_event)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_cards)
        self._refresh_timer.start(1000)
        self._refresh_cards()
        ensure_adb_server(ADB_SERVER_PORT_BASE)

    # ---------- ui ----------
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        # header
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t = QLabel(APP_DISPLAY_NAME)
        t.setObjectName("Title")
        sub = QLabel(f"离线 Android 模拟器 · 无需登录与会员 · v{__version__}")
        sub.setObjectName("Subtitle")
        title_box.addWidget(t)
        title_box.addWidget(sub)
        header.addLayout(title_box)
        header.addStretch(1)

        btn_shared = QPushButton("共享文件夹")
        btn_shared.clicked.connect(self._open_shared_folder)
        btn_settings = QPushButton("设置")
        btn_settings.clicked.connect(self._open_settings)
        btn_new = QPushButton("＋ 新建设备")
        btn_new.setObjectName("Primary")
        btn_new.clicked.connect(self._create_instance)
        header.addWidget(btn_shared)
        header.addWidget(btn_settings)
        header.addWidget(btn_new)
        lay.addLayout(header)

        # summary strip
        self.summary_lbl = QLabel("")
        self.summary_lbl.setObjectName("Hint")
        lay.addWidget(self.summary_lbl)

        # scroll area with cards
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_host = QWidget()
        self.cards_host.setObjectName("CardsHost")
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 8, 0)
        self.cards_layout.setSpacing(12)
        self.cards_layout.addStretch(1)
        self.scroll.setWidget(self.cards_host)
        lay.addWidget(self.scroll, 1)

        # empty state
        self.empty_lbl = QLabel("还没有安卓设备\n点击右上角「新建设备」创建一个离线模拟器实例")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setStyleSheet("color:#6c738a; font-size:14px; line-height:180%;")
        lay.addWidget(self.empty_lbl, 1)

        # footer
        footer = QHBoxLayout()
        self.footer_lbl = QLabel("全部功能本地离线运行")
        self.footer_lbl.setObjectName("Hint")
        footer.addWidget(self.footer_lbl)
        footer.addStretch(1)
        about = QPushButton("关于")
        about.setObjectName("Ghost")
        about.clicked.connect(self._show_about)
        footer.addWidget(about)
        lay.addLayout(footer)

    # ---------- cards ----------
    def _refresh_cards(self) -> None:
        # 重新构建卡片列表（实例数量少，构造成本低）
        existing_ids = [i.id for i in self.manager.instances]
        running = sum(1 for i in self.manager.instances if self.emu_manager.is_running(i.id))
        self.summary_lbl.setText(
            f"共 {len(self.manager.instances)} 台设备 · 运行中 {running} 台 · 系统镜像 Android 13 (API 33) · ARM64")
        self.empty_lbl.setVisible(len(existing_ids) == 0)
        self.scroll.setVisible(len(existing_ids) > 0)

        # remove old card widgets
        while self.cards_layout.count() > 1:
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for inst in self.manager.instances:
            card = self._build_card(inst)
            self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)

    def _build_card(self, inst: Instance) -> QWidget:
        card = QFrame()
        card.setObjectName("Panel")
        card.setStyleSheet("QFrame#Panel { background-color:#1a1d26; border:1px solid #2c3145; border-radius:12px; }")
        h = QHBoxLayout(card)
        h.setContentsMargins(16, 14, 16, 14)
        h.setSpacing(14)

        # icon tile
        icon = QLabel()
        icon.setFixedSize(54, 54)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet(
            "background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #5b7cfa, stop:1 #8a5bfa);"
            "border-radius: 12px; color: white; font-size: 22px; font-weight: 700;")
        icon.setText(inst.name[:1].upper() if inst.name else "N")
        h.addWidget(icon)

        info = QVBoxLayout()
        info.setSpacing(4)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        n = QLabel(inst.name)
        n.setStyleSheet("font-size: 15px; font-weight: 600;")
        name_row.addWidget(n)
        st = self.emu_manager.state(inst.id)
        is_running = self.emu_manager.is_running(inst.id)
        if is_running:
            if st and st.state == "starting":
                badge = QLabel("启动中")
                badge.setStyleSheet(_badge_css("#f0b04c"))
            else:
                badge = QLabel("运行中")
                badge.setStyleSheet(_badge_css("#35c48f"))
            name_row.addWidget(badge)
        name_row.addStretch(1)
        info.addLayout(name_row)

        meta = QLabel(
            f"Android 13 · {inst.width}×{inst.height} ({inst.dpi} DPI) · {inst.cpu_cores} 核 / {inst.ram_mb // 1024 if inst.ram_mb >= 1024 else inst.ram_mb}{'GB' if inst.ram_mb >= 1024 else 'MB'} · {inst.phone_brand} {inst.phone_model}")
        meta.setStyleSheet("color:#8b92a8; font-size:12px;")
        info.addWidget(meta)

        sub = QLabel(f"ADB 端口 {inst.adb_port or '-'} · gRPC 端口 {inst.grpc_port or '-'} · 配置 {inst.avd_name}")
        sub.setStyleSheet("color:#6c738a; font-size:11px;")
        info.addWidget(sub)
        h.addLayout(info, 1)

        # actions
        acts = QHBoxLayout()
        acts.setSpacing(6)
        if is_running:
            stop_btn = QPushButton("停止")
            stop_btn.setObjectName("Danger")
            stop_btn.clicked.connect(lambda: self._stop_instance(inst))
            acts.addWidget(stop_btn)
            view_btn = QPushButton("显示窗口")
            view_btn.setObjectName("Primary")
            view_btn.clicked.connect(lambda: self._launch_instance(inst))
            acts.addWidget(view_btn)
        else:
            start_btn = QPushButton("启动")
            start_btn.setObjectName("Primary")
            start_btn.clicked.connect(lambda: self._launch_instance(inst))
            acts.addWidget(start_btn)

        more = QPushButton("⋯")
        more.setFixedWidth(36)
        more.setToolTip("更多操作")
        more.clicked.connect(lambda: self._show_card_menu(inst, more))
        acts.addWidget(more)
        h.addLayout(acts)
        return card

    def _show_card_menu(self, inst: Instance, button: QPushButton) -> None:
        menu = QMenu(self)
        is_running = self.emu_manager.is_running(inst.id)
        if not is_running:
            a_edit = menu.addAction("编辑设备")
            a_edit.triggered.connect(lambda: self._edit_instance(inst))
            a_cold = menu.addAction("冷启动（完整开机）")
            a_cold.triggered.connect(lambda: self._launch_instance(inst, cold_boot=True))
            a_wipe = menu.addAction("清除数据启动")
            a_wipe.triggered.connect(lambda: self._launch_instance(inst, wipe_data=True))
            menu.addSeparator()
            a_dup = menu.addAction("复制设备")
            a_dup.triggered.connect(lambda: self._dupe_instance(inst))
            menu.addSeparator()
        a_adb = menu.addAction("打开 ADB Shell")
        a_adb.triggered.connect(lambda: self._open_adb_for(inst))
        a_dir = menu.addAction("在访达中显示设备目录")
        a_dir.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(inst.avd_dir()))))
        menu.addSeparator()
        a_del = menu.addAction("删除设备")
        a_del.triggered.connect(lambda: self._delete_instance(inst))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    # ---------- instance lifecycle ----------
    def _launch_instance(self, inst: Instance, cold_boot: bool = False, wipe_data: bool = False) -> None:
        if not self._check_runtime():
            return
        win = self.windows.get(inst.id)
        if self.emu_manager.is_running(inst.id):
            if win:
                win.showNormal()
                win.raise_()
                win.activateWindow()
            return
        if win is not None:
            try:
                win.force_close()
            except Exception:
                pass
            self.windows.pop(inst.id, None)
        try:
            self.emu_manager.launch(inst, wipe_data=wipe_data, cold_boot=cold_boot)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "启动失败", str(e))
            return
        self._open_device_window(inst)

    def _open_device_window(self, inst: Instance) -> DeviceWindow:
        win = self.windows.get(inst.id)
        if win is None:
            win = DeviceWindow(inst, self.manager, self.settings, self.emu_manager)
            win.closed.connect(self._on_window_closed)
            self.windows[inst.id] = win
        win.show()
        win.raise_()
        win.activateWindow()
        self._refresh_cards()
        return win

    def _on_window_closed(self, inst_id: str) -> None:
        self.windows.pop(inst_id, None)
        self.state_changed_sig.emit()

    def _stop_instance(self, inst: Instance) -> None:
        import threading
        # 在后台线程关闭模拟器并保存快照，避免阻塞界面
        threading.Thread(target=self._stop_worker, args=(inst.id,), daemon=True).start()
        win = self.windows.get(inst.id)
        if win:
            win.force_close()
        self._refresh_cards()

    def _stop_worker(self, inst_id: str) -> None:
        try:
            self.emu_manager.stop(inst_id, timeout=40)
        except Exception:
            pass

    def _on_emulator_event(self, inst_id: str, event: str, st: Optional[RuntimeState]) -> None:
        self.state_changed_sig.emit()

    def _create_instance(self) -> None:
        dlg = InstanceDialog(self.manager, self.settings, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            inst = dlg.result_instance
            if inst:
                self._refresh_cards()

    def _edit_instance(self, inst: Instance) -> None:
        if self.emu_manager.is_running(inst.id):
            QMessageBox.information(self, "编辑设备", "请先关闭设备再编辑配置。")
            return
        dlg = InstanceDialog(self.manager, self.settings, inst=inst, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh_cards()

    def _dupe_instance(self, inst: Instance) -> None:
        new = self.manager.dupe(inst.id)
        if new:
            self._refresh_cards()

    def _delete_instance(self, inst: Instance) -> None:
        if self.emu_manager.is_running(inst.id):
            QMessageBox.information(self, "删除设备", "请先关闭设备再删除。")
            return
        box = QMessageBox(self)
        box.setWindowTitle("删除设备")
        box.setText(f"确定要删除「{inst.name}」吗？\n设备内所有应用和数据都会被一并删除。")
        box.setIcon(QMessageBox.Icon.Warning)
        b_del = box.addButton("删除", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not b_del:
            return
        self.manager.delete(inst.id)
        self._refresh_cards()

    # ---------- misc ----------
    def _check_runtime(self) -> bool:
        from ..paths import EMULATOR_BIN, SYSTEM_IMAGE_DIR
        if not EMULATOR_BIN.exists():
            QMessageBox.critical(self, "缺少组件", f"找不到模拟器引擎：\n{EMULATOR_BIN}")
            return False
        if not SYSTEM_IMAGE_DIR.exists():
            QMessageBox.critical(self, "缺少组件", f"找不到安卓系统镜像：\n{SYSTEM_IMAGE_DIR}")
            return False
        return True

    def _open_shared_folder(self) -> None:
        folder = Path(self.settings.get("shared_folder") or SHARED_DIR)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _open_adb_for(self, inst: Instance) -> None:
        st = self.emu_manager.state(inst.id)
        if not st:
            QMessageBox.information(self, "ADB", "设备未运行。")
            return
        from ..paths import ADB_BIN
        adb = str(ADB_BIN)
        script = f'''#!/bin/bash
export ANDROID_ADB_SERVER_PORT={ADB_SERVER_PORT_BASE}
"{adb}" connect 127.0.0.1:{st.adb_port} >/dev/null 2>&1
echo "Nebula ADB Shell — {inst.name} (127.0.0.1:{st.adb_port})"
"{adb}" -s 127.0.0.1:{st.adb_port} shell
'''
        tmp = Path("/tmp") / f"nebula_adb_{inst.id}.command"
        tmp.write_text(script, encoding="utf-8")
        tmp.chmod(0o755)
        subprocess.Popen(["open", "-a", "Terminal", str(tmp)])

    def _open_settings(self) -> None:
        SettingsDialog(self.settings, self).exec()

    def _show_about(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("关于")
        box.setIcon(QMessageBox.Icon.Information)
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(
            f"<b>{APP_DISPLAY_NAME} v{__version__}</b><br><br>"
            "一个完全离线运行的 Android 模拟器桌面端。<br>"
            "引擎：Android Emulator (QEMU) 37.4.4 · Android 13 (API 33) ARM64<br>"
            "功能：多开实例、画面渲染、键鼠映射、APK 安装、虚拟定位、操作录制、截图、ADB、"
            "虚拟定位、摇一摇、屏幕旋转、共享文件夹等。<br><br>"
            "所有数据与配置均保存在本地，无需登录任何账号，也没有会员/付费墙。"
        )
        box.exec()

    def closeEvent(self, event) -> None:  # noqa: N802
        running = [i for i in self.manager.instances if self.emu_manager.is_running(i.id)]
        if running and self.settings.get("exit_confirm", True):
            box = QMessageBox(self)
            box.setWindowTitle("退出 Nebula 模拟器")
            box.setText(f"有 {len(running)} 台安卓设备正在运行，退出将同时关闭它们。")
            b_exit = box.addButton("退出并关闭设备", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is not b_exit:
                event.ignore()
                return
        for win in list(self.windows.values()):
            try:
                win.force_close()
            except Exception:
                pass
        self.windows.clear()
        self._refresh_timer.stop()
        self.settings.save()
        event.accept()


def _badge_css(color: str) -> str:
    return (f"color:{color}; border:1px solid {color}; border-radius:6px;"
            f"padding:1px 6px; font-size:10px;")


# ---------------------------------------------------------------------------
# Instance create / edit dialog
# ---------------------------------------------------------------------------

class InstanceDialog(QDialog):
    def __init__(self, manager: InstanceManager, settings: Settings,
                 inst: Optional[Instance] = None, parent=None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.settings = settings
        self.is_edit = inst is not None
        self.inst = inst
        self.result_instance: Optional[Instance] = None
        self.setWindowTitle("编辑设备" if self.is_edit else "新建安卓设备")
        self.resize(620, 600)
        self._build_ui()
        if inst:
            self._load(inst)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        # --- device tab ---
        tab_dev = QWidget()
        d = QVBoxLayout(tab_dev)
        d.setContentsMargins(16, 16, 16, 16)
        d.setSpacing(10)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("请输入30字以内的名称")
        self.name_edit.setMaxLength(30)
        form.addWidget(QLabel("设备名称"), 0, 0)
        form.addWidget(self.name_edit, 0, 1, 1, 3)

        self.phone_combo = QComboBox()
        self.phone_combo.currentIndexChanged.connect(self._on_phone_combo)
        form.addWidget(QLabel("手机型号"), 1, 0)
        form.addWidget(self.phone_combo, 1, 1)

        self.brand_edit = QLineEdit()
        self.brand_edit.setPlaceholderText("例如：HUAWEI")
        form.addWidget(QLabel("手机品牌"), 1, 2)
        form.addWidget(self.brand_edit, 1, 3)

        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("例如：Mate 60")
        self.miit_edit = QLineEdit()
        self.miit_edit.setPlaceholderText("例如：BRA-AL00")
        form.addWidget(QLabel("型号"), 2, 0)
        form.addWidget(self.model_edit, 2, 1)
        form.addWidget(QLabel("入网型号"), 2, 2)
        form.addWidget(self.miit_edit, 2, 3)

        self.imei_edit = QLineEdit()
        self.imei_edit.setPlaceholderText("15位数字")
        imei_row = QHBoxLayout()
        imei_row.addWidget(self.imei_edit, 1)
        rand_btn = QPushButton("随机")
        rand_btn.clicked.connect(lambda: self.imei_edit.setText(random_imei()))
        imei_row.addWidget(rand_btn)
        form.addWidget(QLabel("IMEI 编码"), 3, 0)
        form.addLayout(imei_row, 3, 1, 1, 3)
        d.addLayout(form)

        d.addWidget(_section("屏幕与分辨率"))
        res_row = QHBoxLayout()
        self.res_type = QComboBox()
        self.res_type.addItem("手机", "phone")
        self.res_type.addItem("平板", "tablet")
        self.res_type.addItem("自定义", "custom")
        self.res_type.currentIndexChanged.connect(self._on_res_type)
        self.res_combo = QComboBox()
        self.res_combo.currentIndexChanged.connect(self._on_res_preset)
        res_row.addWidget(self.res_type)
        res_row.addWidget(self.res_combo, 1)
        d.addLayout(res_row)

        custom = QHBoxLayout()
        self.w_spin = QSpinBox()
        self.w_spin.setRange(320, 3840)
        self.w_spin.setSingleStep(10)
        self.h_spin = QSpinBox()
        self.h_spin.setRange(320, 3840)
        self.h_spin.setSingleStep(10)
        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(120, 720)
        self.dpi_spin.setSingleStep(10)
        custom.addWidget(QLabel("宽"))
        custom.addWidget(self.w_spin)
        custom.addWidget(QLabel("高"))
        custom.addWidget(self.h_spin)
        custom.addWidget(QLabel("DPI"))
        custom.addWidget(self.dpi_spin)
        custom.addStretch(1)
        d.addLayout(custom)
        d.addStretch(1)
        self.tabs.addTab(tab_dev, "设备")

        # --- performance tab ---
        tab_perf = QWidget()
        p = QVBoxLayout(tab_perf)
        p.setContentsMargins(16, 16, 16, 16)
        p.setSpacing(10)
        p.addWidget(_section("性能配置"))
        perf_row = QHBoxLayout()
        self.perf_buttons: dict[int, QPushButton] = {}
        for key, (code, label) in PERF_TYPES.items():
            b = QPushButton(label)
            b.setCheckable(True)
            b.setMinimumHeight(38)
            b.clicked.connect(lambda checked, k=key: self._set_perf(k))
            perf_row.addWidget(b)
            self.perf_buttons[key] = b
        p.addLayout(perf_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.cpu_spin = QSpinBox()
        self.cpu_spin.setRange(1, 8)
        self.ram_spin = QSpinBox()
        self.ram_spin.setRange(1024, 12288)
        self.ram_spin.setSingleStep(512)
        self.ram_spin.setSuffix(" MB")
        grid.addWidget(QLabel("处理器核心"), 0, 0)
        grid.addWidget(self.cpu_spin, 0, 1)
        grid.addWidget(QLabel("运行内存"), 0, 2)
        grid.addWidget(self.ram_spin, 0, 3)
        p.addLayout(grid)

        p.addWidget(_section("GPU"))
        gpu_row = QHBoxLayout()
        self.gpu_combo = QComboBox()
        for model, level in GPU_MODELS:
            self.gpu_combo.addItem(f"{model}  ({level})", model)
        self.gpu_combo.setEditable(True)
        gpu_row.addWidget(self.gpu_combo, 1)
        p.addLayout(gpu_row)
        self.gpu_fast_cb = QCheckBox("开启 GPU 快速计算")
        self.gpu_fast_cb.setToolTip("开启 GPU 快速计算可降低 GPU 资源占用；如遇画面闪烁、黑屏可尝试关闭。")
        p.addWidget(self.gpu_fast_cb)

        p.addWidget(_section("帧率"))
        fps_row = QHBoxLayout()
        fps_row.addWidget(QLabel("帧率上限"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(15, 120)
        self.fps_spin.setSingleStep(15)
        self.fps_spin.setSuffix(" FPS")
        fps_row.addWidget(self.fps_spin)
        fps_row.addStretch(1)
        p.addLayout(fps_row)
        self.dynfps_cb = QCheckBox("后台自动降帧（窗口进入后台时降低帧率）")
        self.dynfps_cb.toggled.connect(lambda v: self.dynfps_spin.setEnabled(v))
        p.addWidget(self.dynfps_cb)
        dyn_row = QHBoxLayout()
        dyn_row.addWidget(QLabel("降帧至"))
        self.dynfps_spin = QSpinBox()
        self.dynfps_spin.setRange(1, 60)
        self.dynfps_spin.setSuffix(" FPS")
        dyn_row.addWidget(self.dynfps_spin)
        dyn_row.addStretch(1)
        p.addLayout(dyn_row)
        p.addStretch(1)
        self.tabs.addTab(tab_perf, "性能")

        # --- display tab ---
        tab_disp = QWidget()
        dp = QVBoxLayout(tab_disp)
        dp.setContentsMargins(16, 16, 16, 16)
        dp.setSpacing(10)
        dp.addWidget(_section("刘海屏"))
        self.cutout_combo = QComboBox()
        for key, label in CUTOUT_STYLES.items():
            self.cutout_combo.addItem(label, key)
        dp.addWidget(self.cutout_combo)
        self.auto_rot_cb = QCheckBox("窗口跟随画面方向自动旋转")
        dp.addWidget(self.auto_rot_cb)
        self.show_fps_cb = QCheckBox("显示实时帧率")
        dp.addWidget(self.show_fps_cb)
        self.fullscreen_cb = QCheckBox("首次启动时自动全屏")
        dp.addWidget(self.fullscreen_cb)
        dp.addStretch(1)
        self.tabs.addTab(tab_disp, "显示")

        # --- other tab ---
        tab_other = QWidget()
        o = QVBoxLayout(tab_other)
        o.setContentsMargins(16, 16, 16, 16)
        o.setSpacing(10)
        o.addWidget(_section("系统"))
        self.root_cb = QCheckBox("开启手机 Root 权限")
        self.root_cb.setToolTip("开启后允许应用获取 Root 权限（通过 adb root 实现）。")
        o.addWidget(self.root_cb)
        self.disk_combo = QComboBox()
        self.disk_combo.addItem("只读系统盘（推荐多开，节省空间）", False)
        self.disk_combo.addItem("可写系统盘（需要修改系统盘时开启）", True)
        o.addWidget(QLabel("系统盘模式"))
        o.addWidget(self.disk_combo)
        self.mute_cb = QCheckBox("最小化窗口时静音")
        o.addWidget(self.mute_cb)
        o.addWidget(_section("存储"))
        self.path_lbl = QLabel(str(self.manager.store_file.parent))
        self.path_lbl.setObjectName("Hint")
        self.path_lbl.setWordWrap(True)
        o.addWidget(self.path_lbl)
        o.addStretch(1)
        self.tabs.addTab(tab_other, "其他")

        # bottom buttons
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("创建" if not self.is_edit else "保存")
        ok.setObjectName("Primary")
        bottom.addWidget(cancel)
        bottom.addWidget(ok)
        root.addLayout(bottom)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._on_ok)

        # defaults
        for brand in PHONE_BRANDS:
            for model, miit in brand["models"]:
                self.phone_combo.addItem(f"{brand['name']} {model}", (brand["name"], model, miit))
        self._on_phone_combo(0)
        self.name_edit.setText(f"我的安卓设备")
        self._set_perf(2)
        self._on_res_type()
        self.auto_rot_cb.setChecked(True)
        self.fps_spin.setValue(60)
        self.dynfps_spin.setValue(15)
        self.dynfps_spin.setEnabled(False)
        self.imei_edit.setText(random_imei())

    def _load(self, inst: Instance) -> None:
        self.name_edit.setText(inst.name)
        self.brand_edit.setText(inst.phone_brand)
        self.model_edit.setText(inst.phone_model)
        self.miit_edit.setText(inst.phone_miit)
        self.imei_edit.setText(inst.phone_imei)
        # resolution
        idx = self.res_type.findData(inst.resolution_type)
        self.res_type.setCurrentIndex(max(0, idx))
        self._on_res_type()
        self.w_spin.setValue(inst.width)
        self.h_spin.setValue(inst.height)
        self.dpi_spin.setValue(inst.dpi)
        if inst.resolution_type in ("phone", "tablet"):
            for i in range(self.res_combo.count()):
                if self.res_combo.itemData(i) == (inst.width, inst.height, inst.dpi):
                    self.res_combo.setCurrentIndex(i)
                    break
        self.cpu_spin.setValue(inst.cpu_cores)
        self.ram_spin.setValue(inst.ram_mb)
        self._set_perf(inst.performance_type)
        gi = self.gpu_combo.findData(inst.gpu_model)
        if gi >= 0:
            self.gpu_combo.setCurrentIndex(gi)
        else:
            self.gpu_combo.setCurrentText(inst.gpu_model)
        self.gpu_fast_cb.setChecked(inst.gpu_fast_math)
        self.fps_spin.setValue(inst.max_fps_limit)
        self.dynfps_cb.setChecked(inst.dynamic_fps_enable)
        self.dynfps_spin.setValue(inst.dynamic_fps_limit)
        self.dynfps_spin.setEnabled(inst.dynamic_fps_enable)
        ci = self.cutout_combo.findData(inst.cutout_style)
        self.cutout_combo.setCurrentIndex(max(0, ci))
        self.auto_rot_cb.setChecked(inst.window_auto_rotation)
        self.show_fps_cb.setChecked(inst.show_fps)
        self.fullscreen_cb.setChecked(inst.auto_fullscreen_first)
        self.root_cb.setChecked(inst.root_enable)
        di = self.disk_combo.findData(inst.device_disk_writable)
        self.disk_combo.setCurrentIndex(max(0, di))
        self.mute_cb.setChecked(inst.mute_when_minimized)

    def _on_phone_combo(self, idx: int) -> None:
        data = self.phone_combo.itemData(idx)
        if not data:
            return
        brand, model, miit = data
        self.brand_edit.setText(brand)
        self.model_edit.setText(model)
        self.miit_edit.setText(miit)

    def _set_perf(self, key: int) -> None:
        for k, b in self.perf_buttons.items():
            b.setChecked(k == key)
        self._perf_type = key
        presets = {
            1: (2, 1536),
            2: (4, 3072),
            3: (6, 6144),
        }
        cpu, ram = presets.get(key, (4, 3072))
        self.cpu_spin.setValue(cpu)
        self.ram_spin.setValue(ram)

    def _on_res_type(self, *args) -> None:
        typ = self.res_type.currentData()
        self.res_combo.blockSignals(True)
        self.res_combo.clear()
        if typ in ("phone", "tablet"):
            for w, h, dpi in RESOLUTION_PRESETS[typ]:
                self.res_combo.addItem(f"{w} × {h}  ({dpi} DPI)", (w, h, dpi))
            self.res_combo.setEnabled(True)
            self.res_combo.blockSignals(False)
            # 默认选 1080×1920（手机）/ 1920×1080（平板），避免默认 4K 过重
            default_target = (1080, 1920) if typ == "phone" else (1920, 1080)
            default_idx = 0
            for i in range(self.res_combo.count()):
                w, h, _dpi = self.res_combo.itemData(i)
                if (w, h) == default_target:
                    default_idx = i
                    break
            self.res_combo.setCurrentIndex(default_idx)
            self._on_res_preset(default_idx)
        else:
            self.res_combo.setEnabled(False)
            self.res_combo.blockSignals(False)
            self.w_spin.setEnabled(True)
            self.h_spin.setEnabled(True)
            self.dpi_spin.setEnabled(True)
            if self.w_spin.value() <= 320:
                self.w_spin.setValue(1080)
                self.h_spin.setValue(1920)
                self.dpi_spin.setValue(420)
        self.w_spin.setEnabled(typ == "custom")
        self.h_spin.setEnabled(typ == "custom")
        self.dpi_spin.setEnabled(typ == "custom")

    def _on_res_preset(self, idx: int) -> None:
        data = self.res_combo.itemData(idx)
        if not data:
            return
        w, h, dpi = data
        self.w_spin.setValue(w)
        self.h_spin.setValue(h)
        self.dpi_spin.setValue(dpi)
        self._on_res_type_changed()

    def _on_res_type_changed(self) -> None:
        pass

    def _on_ok(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "新建设备", "请输入设备名称。")
            return
        imei = self.imei_edit.text().strip()
        if imei and (not imei.isdigit() or len(imei) != 15):
            QMessageBox.warning(self, "新建设备", "IMEI 需为 15 位数字。")
            return
        w, h, dpi = self.w_spin.value(), self.h_spin.value(), self.dpi_spin.value()
        if w > h and self.res_type.currentData() == "phone":
            pass  # 允许，用户明确选择
        brand = self.brand_edit.text().strip() or "Android"
        model = self.model_edit.text().strip() or "Device"
        miit = self.miit_edit.text().strip() or model
        data = dict(
            name=name,
            width=w, height=h, dpi=dpi,
            resolution_type=self.res_type.currentData() or "phone",
            ram_mb=self.ram_spin.value(),
            cpu_cores=self.cpu_spin.value(),
            performance_type=getattr(self, "_perf_type", 2),
            gpu_model=self.gpu_combo.currentData() or self.gpu_combo.currentText(),
            gpu_fast_math=self.gpu_fast_cb.isChecked(),
            root_enable=self.root_cb.isChecked(),
            device_disk_writable=bool(self.disk_combo.currentData()),
            phone_brand=brand, phone_model=model, phone_miit=miit,
            phone_imei=imei or random_imei(),
            max_fps_limit=self.fps_spin.value(),
            dynamic_fps_enable=self.dynfps_cb.isChecked(),
            dynamic_fps_limit=self.dynfps_spin.value(),
            cutout_style=self.cutout_combo.currentData() or "none",
            window_auto_rotation=self.auto_rot_cb.isChecked(),
            show_fps=self.show_fps_cb.isChecked(),
            auto_fullscreen_first=self.fullscreen_cb.isChecked(),
            mute_when_minimized=self.mute_cb.isChecked(),
        )
        if self.is_edit and self.inst:
            self.manager.update(self.inst, **data)
            self.result_instance = self.inst
        else:
            self.result_instance = self.manager.create(**data)
        self.accept()


# ---------------------------------------------------------------------------
# Global settings dialog
# ---------------------------------------------------------------------------

class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("设置")
        self.resize(520, 520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        lay.addWidget(_section("常规"))
        self.exit_confirm_cb = QCheckBox("关闭设备时弹窗确认（避免误操作）")
        lay.addWidget(self.exit_confirm_cb)
        self.exit_confirm_cb.setChecked(bool(settings.get("exit_confirm", True)))

        self.fps_show_cb = QCheckBox("在设备窗口显示实时帧率")
        lay.addWidget(self.fps_show_cb)
        self.fps_show_cb.setChecked(bool(settings.get("fps_show", False)))

        lay.addWidget(_section("共享文件夹"))
        row = QHBoxLayout()
        self.shared_edit = QLineEdit(str(settings.get("shared_folder", SHARED_DIR)))
        browse = QPushButton("选择…")
        browse.clicked.connect(self._choose_folder)
        row.addWidget(self.shared_edit, 1)
        row.addWidget(browse)
        lay.addLayout(row)
        hint = QLabel("截图、录屏会保存到该目录下的 screenshots / recordings 子目录。")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        lay.addWidget(_section("默认配置"))
        self.gpu_combo = QComboBox()
        self.gpu_combo.addItem("自动（推荐）", "auto")
        lay.addWidget(QLabel("渲染模式"))
        lay.addWidget(self.gpu_combo)
        lay.addStretch(1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        cancel = QPushButton("取消")
        save = QPushButton("保存")
        save.setObjectName("Primary")
        bottom.addWidget(cancel)
        bottom.addWidget(save)
        lay.addLayout(bottom)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择共享文件夹", self.shared_edit.text())
        if folder:
            self.shared_edit.setText(folder)

    def _save(self) -> None:
        self.settings.set("exit_confirm", self.exit_confirm_cb.isChecked())
        self.settings.set("fps_show", self.fps_show_cb.isChecked())
        shared = self.shared_edit.text().strip() or str(SHARED_DIR)
        try:
            Path(shared).mkdir(parents=True, exist_ok=True)
        except OSError:
            QMessageBox.warning(self, "设置", "共享文件夹路径无效。")
            return
        self.settings.set("shared_folder", shared)
        self.settings.set("gpu_mode", self.gpu_combo.currentData())
        self.settings.save()
        self.accept()


def _section(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet("font-size:13px; font-weight:600; color:#c9d0e6; margin-top:4px;")
    return lbl
