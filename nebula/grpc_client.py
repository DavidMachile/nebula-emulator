"""gRPC 控制客户端：封装 Android Emulator 的 EmulatorController 服务。

提供画面帧（RGBA/PNG）、触控、按键、剪贴板、传感器、GPS、电池、状态查询等接口。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import grpc
from google.protobuf import empty_pb2

from .proto import emulator_controller_pb2 as pb
from .proto import emulator_controller_pb2_grpc as pbg

MAX_MSG = 64 * 1024 * 1024


@dataclass
class Frame:
    width: int
    height: int
    rgba: bytes          # top-down RGBA8888 (matches PNG orientation)
    seq: int = 0


class EmulatorClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 8554) -> None:
        self.host = host
        self.port = port
        self.channel = grpc.insecure_channel(
            f"{host}:{port}",
            options=[
                ("grpc.max_receive_message_length", MAX_MSG),
                ("grpc.max_send_message_length", 16 * 1024 * 1024),
                ("grpc.keepalive_time_ms", 10000),
            ],
        )
        self.stub = pbg.EmulatorControllerStub(self.channel)
        self._lock = threading.Lock()

    def close(self) -> None:
        try:
            self.channel.close()
        except Exception:
            pass

    # ---------- status ----------
    def get_status(self, timeout: float = 3.0):
        return self.stub.getStatus(empty_pb2.Empty(), timeout=timeout)

    def is_booted(self, timeout: float = 2.0) -> bool:
        try:
            st = self.get_status(timeout)
            return bool(st.booted)
        except Exception:
            return False

    def uptime_ms(self) -> int:
        try:
            return int(self.get_status().uptime)
        except Exception:
            return 0

    # ---------- screenshot ----------
    def get_screenshot_png(self, width: int = 0, height: int = 0, timeout: float = 8.0) -> bytes:
        fmt = pb.ImageFormat(format=pb.ImageFormat.PNG, width=width, height=height)
        img = self.stub.getScreenshot(fmt, timeout=timeout)
        return img.image

    def get_screenshot_rgba(self, width: int = 0, height: int = 0, timeout: float = 6.0) -> Optional[Frame]:
        """抓一帧原始 RGBA。width/height 为期望尺寸（0 表示设备原始尺寸）。"""
        fmt = pb.ImageFormat(format=pb.ImageFormat.RGBA8888, width=width, height=height)
        img = self.stub.getScreenshot(fmt, timeout=timeout)
        w, h = int(img.format.width), int(img.format.height)
        if not img.image or w <= 0 or h <= 0:
            return None
        data = img.image
        expect = w * h * 4
        if len(data) < expect:
            return None
        return Frame(width=w, height=h, rgba=bytes(data[:expect]))

    def stream_frames(self, callback: Callable[[Frame], None], width: int = 0, height: int = 0,
                      stop_event: Optional[threading.Event] = None,
                      max_fps: float = 60.0) -> None:
        """持续拉取画面帧。用单次 getScreenshot 轮询，帧率/带宽更稳定。

        Android Emulator 的 streamScreenshot 在新版本 headless 模式下经常只出 1-4 帧，
        因此这里采用主动轮询方式，并在空闲时降低轮询频率以节省 CPU。
        """
        seq = 0
        last = None
        idle_rounds = 0
        min_interval = 1.0 / max(1.0, max_fps)
        while stop_event is None or not stop_event.is_set():
            t0 = time.time()
            try:
                fr = self.get_screenshot_rgba(width, height, timeout=4.0)
            except Exception:
                time.sleep(0.25)
                continue
            if fr is None:
                time.sleep(0.1)
                continue
            seq += 1
            fr.seq = seq
            changed = last is None or fr.rgba != last
            if changed:
                last = fr.rgba
                idle_rounds = 0
                callback(fr)
                elapsed = time.time() - t0
                if elapsed < min_interval:
                    time.sleep(min_interval - elapsed)
            else:
                idle_rounds += 1
                # 静止画面：逐步退避到约 12fps 的探测频率，既省 CPU 也能快速响应用户操作
                time.sleep(min(0.08, 0.012 * min(idle_rounds, 7)))

    def stream_frames_blocking(self, width: int = 0, height: int = 0,
                               stop_event: Optional[threading.Event] = None,
                               max_fps: float = 60.0):
        """生成器版本：yield Frame。"""
        frames: list[Frame] = []
        cond = threading.Condition()

        def cb(fr: Frame) -> None:
            with cond:
                frames.append(fr)
                cond.notify()

        def runner() -> None:
            try:
                self.stream_frames(cb, width, height, stop_event, max_fps)
            finally:
                with cond:
                    cond.notify_all()

        t = threading.Thread(target=runner, daemon=True)
        t.start()
        while True:
            with cond:
                while not frames and t.is_alive() and (stop_event is None or not stop_event.is_set()):
                    cond.wait(0.2)
                if frames:
                    fr = frames.pop(0)
                else:
                    break
            yield fr

    # ---------- input ----------
    def send_touch(self, x: int, y: int, down: bool, identifier: int = 1,
                   pressure: int = 100, timeout: float = 3.0) -> None:
        t = pb.Touch(x=int(x), y=int(y), identifier=int(identifier),
                     pressure=int(pressure) if down else 0,
                     touch_major=10, touch_minor=10)
        self.stub.sendTouch(pb.TouchEvent(touches=[t]), timeout=timeout)

    def send_touch_multi(self, points: list[tuple[int, int, int, bool]], timeout: float = 3.0) -> None:
        """points: [(x, y, identifier, down), ...]"""
        touches = [
            pb.Touch(x=int(x), y=int(y), identifier=int(i),
                     pressure=100 if down else 0, touch_major=10, touch_minor=10)
            for x, y, i, down in points
        ]
        self.stub.sendTouch(pb.TouchEvent(touches=touches), timeout=timeout)

    def send_key(self, android_key: str, timeout: float = 3.0) -> None:
        ev = pb.KeyboardEvent(key=android_key, eventType=pb.KeyboardEvent.keypress)
        self.stub.sendKey(ev, timeout=timeout)

    def send_text(self, text: str, timeout: float = 5.0) -> None:
        if not text:
            return
        self.stub.sendKey(pb.KeyboardEvent(text=text), timeout=timeout)

    def send_mouse(self, x: int, y: int, buttons: int = 0, timeout: float = 3.0) -> None:
        self.stub.sendMouse(pb.MouseEvent(x=int(x), y=int(y), buttons=int(buttons)), timeout=timeout)

    # ---------- clipboard ----------
    def set_clipboard(self, text: str, timeout: float = 3.0) -> None:
        self.stub.setClipboard(pb.ClipData(text=text), timeout=timeout)

    def get_clipboard(self, timeout: float = 3.0) -> str:
        try:
            return self.stub.getClipboard(empty_pb2.Empty(), timeout=timeout).text
        except Exception:
            return ""

    # ---------- sensors / geo / battery ----------
    def set_gps(self, latitude: float, longitude: float, altitude: float = 0.0,
                satellites: int = 12, velocity: float = 0.0, timeout: float = 3.0) -> None:
        state = pb.GpsState(
            latitude=float(latitude), longitude=float(longitude),
            altitude=float(altitude), satellites=int(satellites),
            speed=float(velocity), bearing=0.0, passiveUpdate=False)
        self.stub.setGps(state, timeout=timeout)

    def set_sensor(self, sensor_type: int, values: list[float], timeout: float = 3.0) -> None:
        """sensor_type: pb.SensorValue.SensorType 枚举值。"""
        val = pb.SensorValue(
            target=sensor_type,
            value=pb.ParameterValue(data=[float(v) for v in values]),
        )
        self.stub.setSensor(val, timeout=timeout)

    def shake(self, strength: float = 20.0, duration: float = 0.4) -> None:
        """模拟摇一摇：向加速度传感器注入交替冲击。"""
        end = time.time() + duration
        i = 0
        try:
            while time.time() < end:
                phase = i % 4
                ax = strength * (1 if phase == 0 else -1 if phase == 2 else 0)
                ay = strength * (1 if phase == 1 else -1 if phase == 3 else 0)
                self.set_sensor(pb.SensorValue.ACCELERATION, [ax, ay, 9.8], timeout=2.0)
                i += 1
                time.sleep(0.05)
            self.set_sensor(pb.SensorValue.ACCELERATION, [0.0, 0.0, 9.8], timeout=2.0)
        except Exception:
            pass

    def set_battery(self, percent: int, charging: bool = True) -> None:
        try:
            self.stub.setBattery(pb.BatteryState(
                target=pb.BatteryState.PERCENTAGE, percent=int(percent)), timeout=2.0)
            self.stub.setBattery(pb.BatteryState(
                target=pb.BatteryState.POWER, power=pb.BatteryState.AC if charging else pb.BatteryState.DISCHARGING), timeout=2.0)
        except Exception:
            pass

    # ---------- logcat ----------
    def get_logcat(self, start: int = 0, timeout: float = 5.0):
        """返回 (contents, next_position)。"""
        try:
            msg = self.stub.getLogcat(pb.LogMessage(start=start), timeout=timeout)
            return msg.contents, int(msg.next)
        except Exception:
            return "", start

    # ---------- phone actions ----------
    def send_phone(self, action: int, timeout: float = 3.0):
        return self.stub.sendPhone(pb.PhoneCall(operation=action), timeout=timeout)
