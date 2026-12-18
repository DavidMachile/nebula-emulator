"""键鼠输入映射：Qt 按键 -> Android 按键，以及键位方案中的按键/点击点换算。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt

# Qt.Key -> Android emulator KeyboardEvent.key (W3C key values)
QT_TO_ANDROID: dict[int, str] = {
    Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Tab: "Tab",
    Qt.Key.Key_Return: "Return",
    Qt.Key.Key_Enter: "Enter",
    Qt.Key.Key_Escape: "Escape",
    Qt.Key.Key_Delete: "Delete",
    Qt.Key.Key_Insert: "Insert",
    Qt.Key.Key_Home: "Home",
    Qt.Key.Key_End: "End",
    Qt.Key.Key_PageUp: "PageUp",
    Qt.Key.Key_PageDown: "PageDown",
    Qt.Key.Key_Up: "ArrowUp",
    Qt.Key.Key_Down: "ArrowDown",
    Qt.Key.Key_Left: "ArrowLeft",
    Qt.Key.Key_Right: "ArrowRight",
    Qt.Key.Key_Space: " ",
    Qt.Key.Key_CapsLock: "CapsLock",
    Qt.Key.Key_Meta: "Meta",
    Qt.Key.Key_Alt: "Alt",
    Qt.Key.Key_Shift: "Shift",
    Qt.Key.Key_Control: "Control",
    Qt.Key.Key_F1: "F1",
    Qt.Key.Key_F2: "F2",
    Qt.Key.Key_F3: "F3",
    Qt.Key.Key_F4: "F4",
    Qt.Key.Key_F5: "F5",
    Qt.Key.Key_F6: "F6",
    Qt.Key.Key_F7: "F7",
    Qt.Key.Key_F8: "F8",
    Qt.Key.Key_F9: "F9",
    Qt.Key.Key_F10: "F10",
    Qt.Key.Key_F11: "F11",
    Qt.Key.Key_F12: "F12",
}

ANDROID_KEY_ALIASES: dict[str, str] = {
    "Esc": "Escape",
    "Enter": "Return",
    "Return": "Return",
    "Space": " ",
    "Backspace": "Backspace",
    "Delete": "Delete",
    "Tab": "Tab",
}

DIRECTION_KEYS = {
    "Up": Qt.Key.Key_Up,
    "Down": Qt.Key.Key_Down,
    "Left": Qt.Key.Key_Left,
    "Right": Qt.Key.Key_Right,
}

# 键位编辑器中可选的特殊键（键位名 -> Android key）
SPECIAL_KEYS: list[tuple[str, str]] = [
    ("Escape", "GoBack"),
    ("Home", "GoHome"),
    ("Tab", "AppSwitch"),
    ("F1", "VolumeUp"),
    ("F2", "VolumeDown"),
    ("F3", "Power"),
    ("F4", "GoHome"),
    ("Space", " "),
    ("Return", "Return"),
    ("Backspace", "Backspace"),
    ("Up", "ArrowUp"),
    ("Down", "ArrowDown"),
    ("Left", "ArrowLeft"),
    ("Right", "ArrowRight"),
    ("a", " "),
    ("b", " "),
    ("c", " "),
    ("d", " "),
    ("e", " "),
    ("f", " "),
    ("g", " "),
    ("h", " "),
    ("i", " "),
    ("j", " "),
    ("k", " "),
    ("l", " "),
    ("m", " "),
    ("n", " "),
    ("o", " "),
    ("p", " "),
    ("q", " "),
    ("r", " "),
    ("s", " "),
    ("t", " "),
    ("u", " "),
    ("v", " "),
    ("w", " "),
    ("x", " "),
    ("y", " "),
    ("z", " "),
]


def qt_key_to_name(key: int) -> str | None:
    """把 Qt.Key 转成键位方案里保存的键名（如 'Escape'、'F1'、'a'）。"""
    mapping = {
        Qt.Key.Key_Escape: "Escape",
        Qt.Key.Key_Home: "Home",
        Qt.Key.Key_Tab: "Tab",
        Qt.Key.Key_F1: "F1",
        Qt.Key.Key_F2: "F2",
        Qt.Key.Key_F3: "F3",
        Qt.Key.Key_F4: "F4",
        Qt.Key.Key_F5: "F5",
        Qt.Key.Key_F6: "F6",
        Qt.Key.Key_F7: "F7",
        Qt.Key.Key_F8: "F8",
        Qt.Key.Key_F9: "F9",
        Qt.Key.Key_F10: "F10",
        Qt.Key.Key_F11: "F11",
        Qt.Key.Key_F12: "F12",
        Qt.Key.Key_Up: "Up",
        Qt.Key.Key_Down: "Down",
        Qt.Key.Key_Left: "Left",
        Qt.Key.Key_Right: "Right",
        Qt.Key.Key_Space: "Space",
        Qt.Key.Key_Return: "Return",
        Qt.Key.Key_Enter: "Return",
        Qt.Key.Key_Backspace: "Backspace",
        Qt.Key.Key_Delete: "Delete",
        Qt.Key.Key_Shift: "Shift",
        Qt.Key.Key_Control: "Control",
        Qt.Key.Key_Alt: "Alt",
        Qt.Key.Key_QuoteLeft: "`",
        Qt.Key.Key_Minus: "-",
        Qt.Key.Key_Equal: "=",
        Qt.Key.Key_BracketLeft: "[",
        Qt.Key.Key_BracketRight: "]",
        Qt.Key.Key_Backslash: "\\",
        Qt.Key.Key_Semicolon: ";",
        Qt.Key.Key_Apostrophe: "'",
        Qt.Key.Key_Comma: ",",
        Qt.Key.Key_Period: ".",
        Qt.Key.Key_Slash: "/",
    }
    if key in mapping:
        return mapping[key]
    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        return chr(ord("a") + (key - Qt.Key.Key_A))
    if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
        return chr(ord("0") + (key - Qt.Key.Key_0))
    return None


def key_name_to_qt(name: str) -> int | None:
    if len(name) == 1:
        ch = name.lower()
        if "a" <= ch <= "z":
            return Qt.Key.Key_A + (ord(ch) - ord("a"))
        if "0" <= ch <= "9":
            return Qt.Key.Key_0 + (ord(ch) - ord("0"))
    table = {
        "Escape": Qt.Key.Key_Escape, "Esc": Qt.Key.Key_Escape,
        "Home": Qt.Key.Key_Home, "Tab": Qt.Key.Key_Tab,
        "F1": Qt.Key.Key_F1, "F2": Qt.Key.Key_F2, "F3": Qt.Key.Key_F3,
        "F4": Qt.Key.Key_F4, "F5": Qt.Key.Key_F5, "F6": Qt.Key.Key_F6,
        "F7": Qt.Key.Key_F7, "F8": Qt.Key.Key_F8, "F9": Qt.Key.Key_F9,
        "F10": Qt.Key.Key_F10, "F11": Qt.Key.Key_F11, "F12": Qt.Key.Key_F12,
        "Up": Qt.Key.Key_Up, "Down": Qt.Key.Key_Down,
        "Left": Qt.Key.Key_Left, "Right": Qt.Key.Key_Right,
        "Space": Qt.Key.Key_Space, "Return": Qt.Key.Key_Return,
        "Enter": Qt.Key.Key_Enter, "Backspace": Qt.Key.Key_Backspace,
        "Delete": Qt.Key.Key_Delete, "Shift": Qt.Key.Key_Shift,
        "Control": Qt.Key.Key_Control, "Alt": Qt.Key.Key_Alt,
        "`": Qt.Key.Key_QuoteLeft, "-": Qt.Key.Key_Minus, "=": Qt.Key.Key_Equal,
        "[": Qt.Key.Key_BracketLeft, "]": Qt.Key.Key_BracketRight,
        "\\": Qt.Key.Key_Backslash, ";": Qt.Key.Key_Semicolon,
        "'": Qt.Key.Key_Apostrophe, ",": Qt.Key.Key_Comma,
        ".": Qt.Key.Key_Period, "/": Qt.Key.Key_Slash,
    }
    return table.get(name)


def build_key_lookup(keys: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    """建立 Qt key code -> 键位项列表 的索引。"""
    lookup: dict[int, list[dict[str, Any]]] = {}
    for item in keys:
        name = item.get("key", "")
        qt_key = key_name_to_qt(name)
        if qt_key is None:
            continue
        lookup.setdefault(qt_key, []).append(item)
    return lookup
