"""后台线程：画面帧拉取、后台一次性任务。"""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from ..grpc_client import EmulatorClient, Frame


class FrameWorker(QThread):
    """持续从模拟器拉取画面帧并转成 QImage。"""

    frame_ready = Signal(QImage)
    fps_updated = Signal(float)

    def __init__(self, client: EmulatorClient, max_side: int, max_fps: float = 60.0,
                 parent=None) -> None:
        super().__init__(parent)
        self.client = client
        self.max_side = max(360, int(max_side))
        self.max_fps = max_fps
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._last_seq = -1

    def stop(self) -> None:
        self._stop.set()

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._paused.set()
        else:
            self._paused.clear()

    def set_max_fps(self, fps: float) -> None:
        self.max_fps = max(1.0, fps)

    def run(self) -> None:
        frames_in_window = 0
        window_start = time.time()
        idle_rounds = 0
        min_interval = 1.0 / max(1.0, self.max_fps)
        while not self._stop.is_set():
            if self._paused.is_set():
                self._stop.wait(0.1)
                continue
            t0 = time.time()
            try:
                fr = self.client.get_screenshot_rgba(self.max_side, self.max_side, timeout=4.0)
            except Exception:
                self._stop.wait(0.3)
                continue
            if fr is None:
                self._stop.wait(0.1)
                continue
            if fr.seq != self._last_seq:
                pass
            img = QImage(fr.rgba, fr.width, fr.height, fr.width * 4,
                         QImage.Format.Format_RGBA8888).copy()
            self.frame_ready.emit(img)
            frames_in_window += 1
            now = time.time()
            if now - window_start >= 1.0:
                self.fps_updated.emit(frames_in_window / (now - window_start))
                frames_in_window = 0
                window_start = now
            elapsed = time.time() - t0
            if elapsed < min_interval:
                self._stop.wait(min_interval - elapsed)
            idle_rounds += 1


class TaskThread(QThread):
    """执行一次性阻塞任务（如安装 APK、摇一摇、ADB 命令）。"""

    done = Signal(bool, str)

    def __init__(self, fn: Callable[[], tuple[bool, str]], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        self.result_msg = ""

    def run(self) -> None:
        try:
            ok, msg = self._fn()
        except Exception as e:  # noqa: BLE001
            ok, msg = False, str(e)
        self.result_msg = msg
        self.done.emit(bool(ok), msg or "")


class CallWorker(QThread):
    """串行执行输入注入等调用，避免阻塞界面线程。"""

    def __init__(self, client: EmulatorClient, parent=None) -> None:
        super().__init__(parent)
        self.client = client
        self._queue: list[tuple] = []
        self._cond = threading.Condition()
        self._stop = False

    def post(self, fn, *args, **kwargs) -> None:
        with self._cond:
            self._queue.append((fn, args, kwargs))
            self._cond.notify()

    def clear(self) -> None:
        with self._cond:
            self._queue.clear()

    def stop(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify()
        self.wait(2000)

    def run(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._stop:
                    self._cond.wait(0.2)
                if self._stop:
                    return
                fn, args, kwargs = self._queue.pop(0)
            try:
                fn(*args, **kwargs)
            except Exception:
                pass
