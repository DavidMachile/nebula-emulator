"""实例数据模型与持久化（多开实例配置）。"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import string
import tempfile
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

from .paths import (
    AVD_HOME,
    DATA_DIR,
    SYSTEM_IMAGE_DIR,
    SYSTEM_IMAGE_API,
    SYSTEM_IMAGE_TAG,
    SYSTEM_IMAGE_ABI,
    ensure_dirs,
)

RESOLUTION_PRESETS = {
    "phone": [
        (2160, 3840, 720),
        (1440, 2560, 480),
        (1080, 1920, 420),
        (900, 1600, 300),
        (720, 1280, 240),
        (540, 960, 220),
    ],
    "tablet": [
        (3840, 2160, 540),
        (2560, 1440, 360),
        (1920, 1080, 280),
        (1600, 900, 240),
        (1280, 720, 240),
        (960, 540, 220),
    ],
}

PHONE_BRANDS = [
    {
        "name": "OPPO",
        "models": [
            ("Reno10 Pro+", "PHU110"),
            ("Find X6 Pro", "PGFM10"),
            ("Reno 9", "PHM110"),
        ],
    },
    {
        "name": "HUAWEI",
        "models": [
            ("Mate 60 Pro", "ALN-AL00"),
            ("Mate 60", "BRA-AL00"),
            ("P60 Pro", "MNA-AL00"),
        ],
    },
    {
        "name": "Samsung",
        "models": [
            ("Galaxy S23 Ultra", "SM-S9180"),
            ("Galaxy S23", "SM-S9110"),
            ("Galaxy Z Flip5", "SM-S7310"),
        ],
    },
    {
        "name": "Xiaomi",
        "models": [
            ("Xiaomi 13", "2211133C"),
            ("Xiaomi 13 Pro", "2210132C"),
            ("Redmi Note 12", "23054RA19C"),
        ],
    },
    {
        "name": "HONOR",
        "models": [
            ("Magic Vs2", "VER-AN00"),
            ("Magic5 Pro", "PGT-AN00"),
        ],
    },
]

GPU_MODELS = [
    ("Adreno (TM) 640", "高性能"),
    ("Adreno (TM) 730", "高性能"),
    ("Mali-G78 MP24", "中性能"),
    ("Mali-G710 MC10", "中性能"),
    ("PowerVR Rogue GE8320", "低性能"),
]

CUTOUT_STYLES = {
    "none": "无刘海",
    "center_hole": "居中圆孔",
    "center_dig": "居中挖孔",
    "center_water": "居中水滴",
    "left_hole": "左上圆孔",
    "right_hole": "右上圆孔",
}

PERF_TYPES = {
    1: ("low", "节能"),
    2: ("medium", "均衡"),
    3: ("high", "高性能"),
}

# 默认内置键位方案：
# type: tap / key / dpad / joystick / fire
DEFAULT_KEYMAP: list[dict[str, Any]] = [
    {"id": "k_back", "type": "key", "key": "Escape", "label": "返回",
     "android_key": "GoBack", "x": 0.08, "y": 0.5},
    {"id": "k_home", "type": "key", "key": "Home", "label": "主页",
     "android_key": "GoHome", "x": 0.08, "y": 0.43},
    {"id": "k_task", "type": "key", "key": "Tab", "label": "多任务",
     "android_key": "AppSwitch", "x": 0.08, "y": 0.57},
    {"id": "k_volup", "type": "key", "key": "F1", "label": "音量+",
     "android_key": "VolumeUp", "x": 0.08, "y": 0.64},
    {"id": "k_voldown", "type": "key", "key": "F2", "label": "音量-",
     "android_key": "VolumeDown", "x": 0.08, "y": 0.71},
    {"id": "k_power", "type": "key", "key": "F3", "label": "电源",
     "android_key": "Power", "x": 0.08, "y": 0.78},
    {"id": "k_up", "type": "key", "key": "Up", "label": "方向键 ↑",
     "android_key": "ArrowUp", "x": 0.92, "y": 0.43},
    {"id": "k_down", "type": "key", "key": "Down", "label": "方向键 ↓",
     "android_key": "ArrowDown", "x": 0.92, "y": 0.57},
    {"id": "k_left", "type": "key", "key": "Left", "label": "方向键 ←",
     "android_key": "ArrowLeft", "x": 0.86, "y": 0.5},
    {"id": "k_right", "type": "key", "key": "Right", "label": "方向键 →",
     "android_key": "ArrowRight", "x": 0.98, "y": 0.5},
    {"id": "k_space", "type": "key", "key": "Space", "label": "空格",
     "android_key": " ", "x": 0.92, "y": 0.68},
    {"id": "k_enter", "type": "key", "key": "Return", "label": "回车",
     "android_key": "Return", "x": 0.92, "y": 0.75},
    {"id": "k_shift", "type": "key", "key": "Shift", "label": "Shift",
     "android_key": "Shift", "x": 0.86, "y": 0.75},
    {"id": "k_ctrl", "type": "key", "key": "Control", "label": "Ctrl",
     "android_key": "Ctrl", "x": 0.86, "y": 0.82},
    {"id": "k_alt", "type": "key", "key": "Alt", "label": "Alt",
     "android_key": "Alt", "x": 0.86, "y": 0.89},
    {"id": "k_del", "type": "key", "key": "Backspace", "label": "退格",
     "android_key": "Backspace", "x": 0.92, "y": 0.89},
    {"id": "k_esc2", "type": "key", "key": "Delete", "label": "Delete",
     "android_key": "Delete", "x": 0.92, "y": 0.96},
    {"id": "k_home2", "type": "key", "key": "F4", "label": "主页",
     "android_key": "GoHome", "x": 0.08, "y": 0.89},
    {"id": "k_back2", "type": "key", "key": "`", "label": "返回",
     "android_key": "GoBack", "x": 0.08, "y": 0.96},
    {"id": "k_menu", "type": "key", "key": "m", "label": "菜单",
     "android_key": "Menu", "x": 0.02, "y": 0.96},
    {"id": "k_search", "type": "key", "key": "s", "label": "搜索",
     "android_key": "Search", "x": 0.02, "y": 0.89},
    {"id": "k_camera", "type": "key", "key": "c", "label": "相机",
     "android_key": "Camera", "x": 0.02, "y": 0.82},
    {"id": "k_apps", "type": "key", "key": "p", "label": "应用",
     "android_key": "AppSwitch", "x": 0.02, "y": 0.75},
]

_AVD_CONF_TEMPLATE = """avd.ini.encoding=UTF-8
path={avd_dir}
path.rel=avd/{name}.avd
target=android-{api}
"""

_CONFIG_TEMPLATE = """AvdId={avd_id}
PlayStore.enabled=false
abi.type={abi}
avd.ini.displayname={display_name}
avd.ini.encoding=UTF-8
disk.dataPartition.size={data_partition}
fastboot.forceColdBoot=no
hw.accelerometer=yes
hw.audioInput=yes
hw.battery=yes
hw.camera.back=emulated
hw.camera.front=emulated
hw.cpu.arch=arm64
hw.cpu.ncore={cores}
hw.dPad=yes
hw.gps=yes
hw.gpu.enabled=yes
hw.gpu.mode={gpu_mode}
hw.keyboard=yes
hw.lcd.density={dpi}
hw.lcd.height={height}
hw.lcd.width={width}
hw.mainKeys=no
hw.ramSize={ram}
hw.sdCard=yes
hw.sensors.orientation=yes
hw.sensors.proximity=yes
hw.trackBall=no
image.sysdir.1=system-images/android-{api}/{tag}/{abi}/
runtime.network.latency=none
runtime.network.speed=full
sdcard.size=2G
showDeviceFrame=no
skin.dynamic=yes
skin.name={width}x{height}
tag.display=Default Android System Image
tag.id={tag}
vm.heapSize=256
"""


def random_imei() -> str:
    # 15 digits, starts with 86 (common China IMEI TAC prefix)
    digits = ["8", "6"] + [str(random.randint(0, 9)) for _ in range(12)]
    return "".join(digits)


def random_mac() -> str:
    return ":".join(f"{random.randint(0, 255):02X}" for _ in range(6))


def _slugify(name: str) -> str:
    suffix = uuid.uuid4().hex[:6]
    return f"nebula_{suffix}"


@dataclass
class KeymapProfile:
    name: str = "默认方案"
    keys: list[dict[str, Any]] = field(default_factory=lambda: [dict(k) for k in DEFAULT_KEYMAP])


@dataclass
class Instance:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = "我的安卓设备"
    avd_name: str = ""
    width: int = 1080
    height: int = 1920
    dpi: int = 420
    resolution_type: str = "phone"
    ram_mb: int = 3072
    cpu_cores: int = 4
    performance_type: int = 2
    gpu_model: str = "Adreno (TM) 640"
    gpu_fast_math: bool = False
    root_enable: bool = False
    device_disk_writable: bool = False
    phone_brand: str = "OPPO"
    phone_model: str = "Reno10 Pro+"
    phone_miit: str = "PHU110"
    phone_imei: str = field(default_factory=random_imei)
    mac_address: str = field(default_factory=random_mac)
    cutout_style: str = "none"
    window_auto_rotation: bool = True
    dynamic_fps_enable: bool = False
    dynamic_fps_limit: int = 15
    max_fps_limit: int = 60
    mute_when_minimized: bool = False
    show_fps: bool = False
    auto_fullscreen_first: bool = False
    created_at: float = 0.0
    last_launched: float = 0.0
    adb_port: int = 0
    console_port: int = 0
    grpc_port: int = 0
    keymap_profile: str = "默认方案"

    def avd_dir(self) -> Path:
        return AVD_HOME / f"{self.avd_name}.avd"

    def ini_path(self) -> Path:
        return AVD_HOME / f"{self.avd_name}.ini"

    def lock_path(self) -> Path:
        return DATA_DIR / "locks" / f"{self.id}.lock"

    def keymap_path(self) -> Path:
        return DATA_DIR / "keymaps" / f"{self.id}.json"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Instance":
        known = {k for k in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        filtered = {k: v for k, v in data.items() if k in known}
        inst = cls(**filtered)
        if not inst.avd_name:
            inst.avd_name = _slugify(inst.name)
        return inst


class InstanceManager:
    def __init__(self, store_file: str | Path | None = None) -> None:
        ensure_dirs()
        (DATA_DIR / "locks").mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "keymaps").mkdir(parents=True, exist_ok=True)
        self.store_file = Path(store_file) if store_file else DATA_DIR / "instances.json"
        self.instances: list[Instance] = []
        self.load()

    # ---------- persistence ----------
    def load(self) -> None:
        try:
            with open(self.store_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self.instances = [Instance.from_dict(d) for d in raw.get("instances", [])]
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            self.instances = []

    def save(self) -> None:
        self.store_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store_file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"instances": [i.to_dict() for i in self.instances]}, f,
                      ensure_ascii=False, indent=2)
        os.replace(tmp, self.store_file)

    # ---------- CRUD ----------
    def get(self, inst_id: str) -> Instance | None:
        for inst in self.instances:
            if inst.id == inst_id:
                return inst
        return None

    def get_by_avd(self, avd_name: str) -> Instance | None:
        for inst in self.instances:
            if inst.avd_name == avd_name:
                return inst
        return None

    def create(self, **kwargs: Any) -> Instance:
        import time as _t

        inst = Instance(**kwargs)
        if not inst.avd_name:
            inst.avd_name = _slugify(inst.name)
        inst.created_at = _t.time()
        self.instances.append(inst)
        self.create_avd(inst)
        self.save()
        return inst

    def update(self, inst: Instance, **kwargs: Any) -> Instance:
        for k, v in kwargs.items():
            if hasattr(inst, k):
                setattr(inst, k, v)
        self.write_avd_config(inst)
        self.save()
        return inst

    def delete(self, inst_id: str) -> bool:
        inst = self.get(inst_id)
        if not inst:
            return False
        try:
            shutil.rmtree(inst.avd_dir(), ignore_errors=True)
            inst.ini_path().unlink(missing_ok=True)
            inst.keymap_path().unlink(missing_ok=True)
            inst.lock_path().unlink(missing_ok=True)
        except OSError:
            pass
        self.instances = [i for i in self.instances if i.id != inst_id]
        self.save()
        return True

    def dupe(self, inst_id: str) -> Instance | None:
        src = self.get(inst_id)
        if not src:
            return None
        data = src.to_dict()
        data.pop("id", None)
        data["avd_name"] = ""
        data["name"] = f"{src.name} - 副本"
        new = Instance.from_dict(data)
        new.avd_name = _slugify(new.name)
        new.phone_imei = random_imei()
        new.mac_address = random_mac()
        self.instances.append(new)
        # copy avd dir
        dst = new.avd_dir()
        try:
            if src.avd_dir().exists():
                shutil.copytree(src.avd_dir(), dst, ignore=shutil.ignore_patterns("*.lock", "snapshots", "tmp*"))
        except OSError:
            dst.mkdir(parents=True, exist_ok=True)
        self.write_avd_ini(new)
        self.write_avd_config(new)
        self.save()
        return new

    # ---------- AVD files ----------
    def create_avd(self, inst: Instance) -> None:
        avd_dir = inst.avd_dir()
        avd_dir.mkdir(parents=True, exist_ok=True)
        self.write_avd_ini(inst)
        self.write_avd_config(inst)

    def write_avd_ini(self, inst: Instance) -> None:
        content = _AVD_CONF_TEMPLATE.format(
            avd_dir=str(inst.avd_dir()), name=inst.avd_name, api=SYSTEM_IMAGE_API
        )
        inst.ini_path().write_text(content, encoding="utf-8")

    def write_avd_config(self, inst: Instance) -> None:
        if not inst.avd_dir().exists():
            return
        gpu_mode = "auto" if inst.gpu_fast_math is False else "auto"
        content = _CONFIG_TEMPLATE.format(
            avd_id=inst.avd_name,
            abi=SYSTEM_IMAGE_ABI,
            display_name=inst.name,
            data_partition="6G",
            cores=max(1, int(inst.cpu_cores)),
            gpu_mode=gpu_mode,
            dpi=inst.dpi,
            height=inst.height,
            width=inst.width,
            ram=int(inst.ram_mb),
            api=SYSTEM_IMAGE_API,
            tag=SYSTEM_IMAGE_TAG,
            name=inst.avd_name,
        )
        (inst.avd_dir() / "config.ini").write_text(content, encoding="utf-8")

    # ---------- keymap profile ----------
    def load_keymap(self, inst: Instance) -> KeymapProfile:
        try:
            raw = json.loads(inst.keymap_path().read_text(encoding="utf-8"))
            if raw.get("name") == inst.keymap_profile and isinstance(raw.get("keys"), list):
                return KeymapProfile(name=raw["name"], keys=raw["keys"])
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass
        return KeymapProfile(name=inst.keymap_profile,
                             keys=[dict(k) for k in DEFAULT_KEYMAP])

    def save_keymap(self, inst: Instance, profile: KeymapProfile) -> None:
        inst.keymap_path().parent.mkdir(parents=True, exist_ok=True)
        inst.keymap_path().write_text(
            json.dumps({"name": profile.name, "keys": profile.keys}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        inst.keymap_profile = profile.name
        self.save()
