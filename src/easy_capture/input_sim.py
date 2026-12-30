"""Envío de eventos de teclado/ratón con SendInput y protección de foco.

Todas las funciones aceptan un «guard» (callable sin argumentos). Si el guard
devuelve False justo antes de enviar los eventos, no se envía nada y se lanza
InputAborted. Así nunca escribimos en una ventana que no sea la objetivo.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from typing import Callable

from .i18n import tr

user32 = ctypes.WinDLL("user32", use_last_error=True)
ULONG_PTR = ctypes.c_size_t

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120

VK = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "back": 0x08, "del": 0x2E,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23,
    "f10": 0x79, "f11": 0x7A, "f12": 0x7B, "pagedown": 0x22, "pageup": 0x21,
}
for _c in "abcdefghijklmnopqrstuvwxyz0123456789":
    VK[_c] = ord(_c.upper())
del _c


class InputAborted(Exception):
    """El foco cambió antes de poder enviar la entrada: se aborta sin escribir."""


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT
user32.MapVirtualKeyW.argtypes = [wt.UINT, wt.UINT]
user32.MapVirtualKeyW.restype = wt.UINT
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]

Guard = Callable[[], bool] | None


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    inp = _INPUT()
    inp.type = INPUT_KEYBOARD
    inp.u.ki = _KEYBDINPUT(vk, scan, flags, 0, 0)
    return inp


def _send(inputs: list[_INPUT]) -> bool:
    arr = (_INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))
    return sent == len(inputs)


def _vk_for(key: str) -> int:
    k = key.lower()
    if k in VK:
        return VK[k]
    if len(key) == 1:
        return ord(key.upper())
    raise ValueError(tr("Tecla desconocida: {key}", key=key))


def send_tap(key: str, guard: Guard = None, hold: float = 0.03) -> None:
    vk = _vk_for(key)
    scan = user32.MapVirtualKeyW(vk, 0)
    if guard is not None and not guard():
        raise InputAborted()
    _send([_key(vk, scan, 0), _key(vk, scan, KEYEVENTF_KEYUP)])
    time.sleep(hold)


def send_combo(*keys: str, guard: Guard = None, hold: float = 0.04) -> None:
    """Envía una combinación (p. ej. 'ctrl','shift','i') de forma atómica."""
    vks = [_vk_for(k) for k in keys]
    events = [_key(vk, user32.MapVirtualKeyW(vk, 0), 0) for vk in vks]
    events += [_key(vk, user32.MapVirtualKeyW(vk, 0), KEYEVENTF_KEYUP) for vk in reversed(vks)]
    if guard is not None and not guard():
        raise InputAborted()
    if not _send(events):
        raise OSError(tr("SendInput no pudo enviar la combinación de teclas"))
    time.sleep(hold)


def type_text(text: str, guard: Guard = None, delay: float = 0.035) -> None:
    """Escribe texto carácter a carácter (independiente del idioma del teclado)."""
    for ch in text:
        if guard is not None and not guard():
            raise InputAborted()
        units = ch.encode("utf-16-le")
        events: list[_INPUT] = []
        for i in range(0, len(units), 2):
            code = units[i] | (units[i + 1] << 8)
            events.append(_key(0, code, KEYEVENTF_UNICODE))
            events.append(_key(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
        if not _send(events):
            raise OSError(tr("SendInput no pudo enviar el texto"))
        time.sleep(delay)


def set_cursor_pos(x: int, y: int) -> None:
    """Mueve el cursor a coordenadas físicas de pantalla."""
    user32.SetCursorPos(int(x), int(y))


def scroll_wheel(notches: int, guard: Guard = None, pause: float = 0.03) -> None:
    """Gira la rueda del ratón en la posición actual del cursor.

    `notches` > 0 gira hacia arriba (alejarse del usuario); negativo, hacia abajo
    (desplazar la página hacia el final). Se envía una muesca cada vez y se
    comprueba el guard antes de cada envío.
    """
    n = int(notches)
    if n == 0:
        return
    delta = (WHEEL_DELTA if n > 0 else -WHEEL_DELTA) & 0xFFFFFFFF
    inp = _INPUT()
    inp.type = INPUT_MOUSE
    inp.u.mi = _MOUSEINPUT(0, 0, delta, MOUSEEVENTF_WHEEL, 0, 0)
    for _ in range(abs(n)):
        if guard is not None and not guard():
            raise InputAborted()
        if not _send([inp]):
            raise OSError(tr("SendInput no pudo enviar la rueda del ratón"))
        time.sleep(pause)


def click_at(x: int, y: int, guard: Guard = None) -> None:
    """Hace clic izquierdo en coordenadas físicas de pantalla."""
    if guard is not None and not guard():
        raise InputAborted()
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    if guard is not None and not guard():
        raise InputAborted()
    down = _INPUT()
    down.type = INPUT_MOUSE
    down.u.mi = _MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, 0)
    up = _INPUT()
    up.type = INPUT_MOUSE
    up.u.mi = _MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, 0)
    _send([down])
    time.sleep(0.03)
    _send([up])
    time.sleep(0.05)
