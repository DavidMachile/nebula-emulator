"""设备画面画布：负责画面渲染、鼠标/触控换算、缩放与键位提示浮层。"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QRect, QRectF, QPointF, Signal, QEvent
from PySide6.QtGui import QImage, QPainter, QColor, QFont, QPen, QBrush, QPainterPath
from PySide6.QtWidgets import QWidget


class DeviceCanvas(QWidget):
    """渲染模拟器画面并把鼠标事件换算成设备像素坐标。

    信号坐标 (x, y) 均为设备原始像素坐标系：
      - down/move/up  : 单指触控
      - tap           : 点击（按下+抬起）
      - swipe         : 快速滑动
      - back_requested: 鼠标右键 -> 返回
    """

    touch_down = Signal(int, int)
    touch_move = Signal(int, int)
    touch_up = Signal(int, int)
    wheel_swipe = Signal(float)          # >0 向上滑动，<0 向下滑动
    back_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setMinimumSize(240, 360)

        self.image: Optional[QImage] = None
        self._content_rect = QRectF()
        self._pressed = False
        self._press_pos = QPointF()
        self._last_dev = (0, 0)

        self.show_keymap_overlay = False
        self.keymap_items: list[dict] = []
        self.pressed_item_ids: set[str] = set()

    # ---------- geometry ----------
    def _compute_content_rect(self) -> QRectF:
        w, h = self.width(), self.height()
        if self.image is None or self.image.width() <= 0 or self.image.height() <= 0:
            return QRectF(0, 0, w, h)
        iw, ih = self.image.width(), self.image.height()
        scale = min(w / iw, h / ih)
        tw, th = iw * scale, ih * scale
        return QRectF((w - tw) / 2.0, (h - th) / 2.0, tw, th)

    def content_rect(self) -> QRectF:
        return self._compute_content_rect()

    def widget_to_device(self, pos: QPointF) -> tuple[int, int]:
        r = self._compute_content_rect()
        if self.image is None or r.width() <= 0 or r.height() <= 0:
            return 0, 0
        rx = (pos.x() - r.x()) / r.width()
        ry = (pos.y() - r.y()) / r.height()
        rx = min(1.0, max(0.0, rx))
        ry = min(1.0, max(0.0, ry))
        iw, ih = self.image.width(), self.image.height()
        return int(rx * iw), int(ry * ih)

    def device_size(self) -> tuple[int, int]:
        if self.image is None:
            return 0, 0
        return self.image.width(), self.image.height()

    # ---------- painting ----------
    def set_image(self, img: QImage) -> None:
        self.image = img
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0b0c10"))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self.image is not None:
            r = self._compute_content_rect()
            p.drawImage(r, self.image)
            self._content_rect = r
            if self.show_keymap_overlay:
                self._paint_keymap_overlay(p)
        p.end()

    def _paint_keymap_overlay(self, p: QPainter) -> None:
        r = self._compute_content_rect()
        for item in self.keymap_items:
            cx = r.x() + float(item.get("x", 0.5)) * r.width()
            cy = r.y() + float(item.get("y", 0.5)) * r.height()
            radius = 20.0
            active = item.get("id") in self.pressed_item_ids
            p.setPen(QPen(QColor(255, 255, 255, 230), 1.4))
            p.setBrush(QColor(91, 124, 250, 235) if active else QColor(30, 34, 48, 210))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
            p.setPen(QColor(255, 255, 255))
            f = QFont()
            f.setPointSize(10)
            f.setBold(True)
            p.setFont(f)
            label = str(item.get("key") or item.get("label") or "")
            if len(label) > 5:
                label = label[:5]
            p.drawText(QRectF(cx - radius, cy - radius, radius * 2, radius * 2),
                       Qt.AlignmentFlag.AlignCenter, label)

    # ---------- mouse ----------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.image is None:
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.back_requested.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self._pressed = True
            self._press_pos = event.position()
            x, y = self.widget_to_device(event.position())
            self._last_dev = (x, y)
            self.touch_down.emit(x, y)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._pressed or self.image is None:
            return
        x, y = self.widget_to_device(event.position())
        if (x, y) != self._last_dev:
            self._last_dev = (x, y)
            self.touch_move.emit(x, y)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._pressed:
            return
        self._pressed = False
        x, y = self.widget_to_device(event.position())
        self._last_dev = (x, y)
        self.touch_up.emit(x, y)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.image is None:
            return
        delta = event.angleDelta().y()
        if delta != 0:
            self.wheel_swipe.emit(1.0 if delta > 0 else -1.0)
            event.accept()
            return
        super().wheelEvent(event)

    # ---------- helpers ----------
    def flash_pressed_items(self, ids: set[str]) -> None:
        if ids == self.pressed_item_ids:
            return
        self.pressed_item_ids = set(ids)
        if self.show_keymap_overlay:
            self.update()

    def tap_device(self, nx: float, ny: float) -> None:
        """以归一化坐标 (0..1) 在设备屏幕上模拟一次点击（供键位方案使用）。"""
        if self.image is None:
            return
        w, h = self.device_size()
        x, y = int(nx * w), int(ny * h)
        self.touch_down.emit(x, y)
        self.touch_up.emit(int(x), int(y))
