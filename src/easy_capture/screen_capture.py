"""Captura de pantalla con GDI (todas las pantallas en píxeles físicos)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from dataclasses import dataclass

from PIL import Image

from . import winapi

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
DIB_RGB_COLORS = 0
BI_RGB = 0


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
KERNEL32.GlobalAlloc.restype = wt.HGLOBAL
KERNEL32.GlobalLock.argtypes = [wt.HGLOBAL]
KERNEL32.GlobalLock.restype = ctypes.c_void_p
KERNEL32.GlobalUnlock.argtypes = [wt.HGLOBAL]

user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
gdi32.GdiFlush.restype = wt.BOOL


@dataclass
class DesktopShot:
    """Imagen del escritorio virtual completo y su origen en píxeles físicos."""

    image: Image.Image
    left: int
    top: int
    width: int
    height: int

    def crop_physical(self, rect: tuple[int, int, int, int]) -> Image.Image:
        """Recorta un rectángulo en coordenadas físicas absolutas de pantalla."""
        l, t, r, b = rect
        x1 = max(0, min(self.width, l - self.left))
        y1 = max(0, min(self.height, t - self.top))
        x2 = max(0, min(self.width, r - self.left))
        y2 = max(0, min(self.height, b - self.top))
        if x2 <= x1 or y2 <= y1:
            return Image.new("RGB", (1, 1), (17, 20, 30))
        return self.image.crop((x1, y1, x2, y2))


def capture_desktop() -> DesktopShot:
    """Captura todo el escritorio virtual (todos los monitores) con BitBlt."""
    vx, vy, vw, vh = winapi.virtual_screen_rect()
    image = capture_region(vx, vy, vx + vw, vy + vh)
    return DesktopShot(image=image, left=vx, top=vy, width=vw, height=vh)


def capture_region(l: int, t: int, r: int, b: int) -> Image.Image:
    """Captura un rectángulo de la pantalla (coordenadas físicas) con BitBlt."""
    w, h = max(1, int(r - l)), max(1, int(b - t))
    hdc_screen = user32.GetDC(None)
    if not hdc_screen:
        raise OSError("No se pudo obtener el contexto de pantalla")
    hdc_mem = None
    hbmp = None
    old = None
    try:
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # negativo = filas de arriba a abajo
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        if not hbmp or not bits.value:
            raise OSError("No se pudo crear el mapa de bits de captura")
        old = gdi32.SelectObject(hdc_mem, hbmp)
        ok = gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, int(l), int(t), SRCCOPY | CAPTUREBLT)
        if not ok:
            ok = gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, int(l), int(t), SRCCOPY)
        gdi32.GdiFlush()
        if not ok:
            raise OSError("BitBlt falló al capturar la pantalla")
        buf = (ctypes.c_ubyte * (w * h * 4)).from_address(bits.value)
        return Image.frombuffer("RGB", (w, h), bytes(buf), "raw", "BGRX", 0, 1).copy()
    finally:
        if old and hdc_mem:
            gdi32.SelectObject(hdc_mem, old)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(None, hdc_screen)


def capture_screen_region(monitor: winapi.MonitorInfo | None = None) -> Image.Image:
    """Captura todas las pantallas o solo el monitor indicado."""
    shot = capture_desktop()
    if monitor is None:
        return shot.image
    return shot.crop_physical(monitor.rect)


def capture_window(shot: DesktopShot, hwnd: int) -> Image.Image | None:
    """Recorta la ventana (sin sombras) de una captura del escritorio."""
    rect = winapi.get_window_rect(hwnd)
    if not rect:
        return None
    l, t, r, b = rect
    vx, vy, vw, vh = shot.left, shot.top, shot.width, shot.height
    l, t = max(l, vx), max(t, vy)
    r, b = min(r, vx + vw), min(b, vy + vh)
    if r - l < 2 or b - t < 2:
        return None
    return shot.crop_physical((l, t, r, b))
