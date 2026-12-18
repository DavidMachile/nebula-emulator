"""应用级设置持久化。"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field, asdict
from typing import Any

from .paths import SETTINGS_FILE, ensure_dirs, SHARED_DIR, ensure_dirs as _ensure


DEFAULTS: dict[str, Any] = {
    "window_auto_rotation": True,
    "mute_when_minimized": False,
    "exit_confirm": True,
    "boss_key_enabled": True,
    "frame_rate_limit": 60,
    "background_fps": 15,
    "background_fps_enable": False,
    "fps_show": False,
    "adb_default_port": False,
    "shared_folder": str(SHARED_DIR),
    "theme": "dark",
    "gpu_mode": "auto",
    "render_scale": 1.0,
    "last_instances": [],
}


class Settings:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or str(SETTINGS_FILE)
        self._data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self._data.update(data)
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass

    def save(self) -> None:
        ensure_dirs()
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value

    def update(self, **kwargs: Any) -> None:
        self._data.update(kwargs)

    def as_dict(self) -> dict[str, Any]:
        return dict(self._data)
