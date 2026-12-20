"""Atajos de teclado globales mediante RegisterHotKey (Windows)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.RegisterHotKey.restype = wt.BOOL
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wt.BOOL

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

_MOD_NAMES = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN, "windows": MOD_WIN}

_NAMED_VK: dict[str, int] = {
    "space": 0x20, "printscreen": 0x2C, "prtsc": 0x2C, "insert": 0x2D, "ins": 0x2D,
    "delete": 0x2E, "del": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "backspace": 0x08, "tab": 0x09,
}
for _i in range(1, 13):
    _NAMED_VK[f"f{_i}"] = 0x6F + _i
for _c in "abcdefghijklmnopqrstuvwxyz0123456789":
    _NAMED_VK[_c] = ord(_c.upper())

_VK_NAMES: dict[int, str] = {}
for _k, _v in _NAMED_VK.items():
    if _v not in _VK_NAMES:
        _VK_NAMES[_v] = _k.upper() if len(_k) == 1 else _k.capitalize()


def parse_hotkey(text: str) -> tuple[int, int] | None:
    """«Ctrl+Alt+F» -> (modificadores, código virtual). None si no es válido."""
    if not text:
        return None
    parts = [p.strip().lower() for p in str(text).split("+") if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in _MOD_NAMES:
            return None
        mods |= _MOD_NAMES[p]
    vk = _NAMED_VK.get(parts[-1])
    if vk is None:
        return None
    if not (mods & (MOD_CONTROL | MOD_ALT | MOD_WIN)):
        # Solo Shift + tecla es poco fiable como atajo global; permitimos F1-F12 solas
        if not (0x70 <= vk <= 0x7B):
            return None
    return mods, vk


def format_hotkey(mods: int, vk: int) -> str:
    parts: list[str] = []
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_ALT:
        parts.append("Alt")
    if mods & MOD_SHIFT:
        parts.append("Shift")
    if mods & MOD_WIN:
        parts.append("Win")
    parts.append(_VK_NAMES.get(vk, "?"))
    return "+".join(parts)


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        try:
            if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                msg = wt.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._callback(int(msg.wParam))
        except Exception:
            pass
        return (False, 0)


class HotkeyManager(QObject):
    """Registra atajos globales y emite `activated(accion)` al pulsarlos."""

    activated = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._actions: dict[int, str] = {}
        self._next_id = 1
        self._filter = _HotkeyFilter(self._on_hotkey)
        app = QCoreApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._filter)

    def _on_hotkey(self, hotkey_id: int) -> None:
        action = self._actions.get(hotkey_id)
        if action:
            self.activated.emit(action)

    def clear(self) -> None:
        for hid in list(self._actions):
            try:
                user32.UnregisterHotKey(None, hid)
            except Exception:
                pass
        self._actions.clear()

    def register(self, mapping: dict[str, str]) -> dict[str, str]:
        """Registra los atajos indicados. Devuelve {accion: combinación} de los que fallaron."""
        self.clear()
        failures: dict[str, str] = {}
        seen: set[tuple[int, int]] = set()
        for action, combo in mapping.items():
            parsed = parse_hotkey(combo)
            if not parsed:
                failures[action] = combo
                continue
            if parsed in seen:
                failures[action] = combo
                continue
            mods, vk = parsed
            hid = self._next_id
            self._next_id = self._next_id + 1 if self._next_id < 0xBFFF else 1
            if user32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
                self._actions[hid] = action
                seen.add(parsed)
            else:
                failures[action] = combo
        return failures
