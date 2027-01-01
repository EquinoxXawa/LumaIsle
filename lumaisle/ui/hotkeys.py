"""设置录制与 Win32 RegisterHotKey 共用的键名和虚拟键码。"""
from __future__ import annotations

from PySide6.QtCore import Qt


_MODS = {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "win": 8}
_MOD_NOREPEAT = 0x4000
_KEYS = {
    Qt.Key.Key_Space: ("Space", 0x20), Qt.Key.Key_Tab: ("Tab", 0x09),
    Qt.Key.Key_Return: ("Enter", 0x0D), Qt.Key.Key_Enter: ("Enter", 0x0D),
    Qt.Key.Key_Backspace: ("Backspace", 0x08), Qt.Key.Key_Delete: ("Delete", 0x2E),
    Qt.Key.Key_Insert: ("Insert", 0x2D), Qt.Key.Key_Home: ("Home", 0x24),
    Qt.Key.Key_End: ("End", 0x23), Qt.Key.Key_PageUp: ("PageUp", 0x21),
    Qt.Key.Key_PageDown: ("PageDown", 0x22),
}
_KEYS.update({int(Qt.Key.Key_F1) + i: (f"F{i + 1}", 0x70 + i) for i in range(24)})
_KEYS.update({ord(c): (c, ord(c)) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"})
_VK = {name.lower(): vk for name, vk in _KEYS.values()}


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    if not isinstance(spec, str):
        return None
    *parts, key = [part.strip().lower() for part in spec.split("+")]
    if not parts or key not in _VK:
        return None
    mask = _MOD_NOREPEAT
    for part in parts:
        if part not in _MODS or mask & _MODS[part]:
            return None
        mask |= _MODS[part]
    return mask, _VK[key]


def chord_from_event(event) -> str:
    # Ctrl+字母时 event.text() 可能是控制字符，使用 Qt 键值而非输入文本。
    if event.key() not in _KEYS:
        return ""
    flags = Qt.KeyboardModifier
    mods = [(flags.ControlModifier, "Ctrl"), (flags.AltModifier, "Alt"),
            (flags.ShiftModifier, "Shift"), (flags.MetaModifier, "Win")]
    parts = [name for flag, name in mods if event.modifiers() & flag]
    return "+".join([*parts, _KEYS[event.key()][0]]) if parts else ""
