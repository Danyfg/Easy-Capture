"""Capturas con los colores correctos en monitores HDR.

En HDR, Windows compone la pantalla en scRGB lineal de 16 bits y sube el brillo de las
ventanas normales según el control «Brillo del contenido SDR». BitBlt corta lo que pasa de
1.0 y la captura sale quemada. Aquí se lee la imagen de 16 bits (Desktop Duplication, por
ffmpeg) y se convierte dividiendo por ese brillo. En los monitores normales no interviene.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import gc
import math
import struct
from array import array
from functools import lru_cache

from PIL import Image

from . import winapi

SCRGB_WHITE = 80.0  # nits que representa el 1.0 de scRGB
_KNEE = 0.8


class _LUID(ctypes.Structure):
    _fields_ = [("low", wt.DWORD), ("high", wt.LONG)]


class _PATH(ctypes.Structure):  # DISPLAYCONFIG_PATH_INFO
    _fields_ = [("source_adapter", _LUID), ("source_id", wt.UINT), ("source_mode", wt.UINT), ("source_flags", wt.UINT),
                ("target_adapter", _LUID), ("target_id", wt.UINT), ("target_rest", wt.UINT * 9), ("flags", wt.UINT)]


class _MODE(ctypes.Structure):  # DISPLAYCONFIG_MODE_INFO
    _fields_ = [("data", ctypes.c_uint64 * 8)]


class _HEADER(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("size", wt.UINT), ("adapter", _LUID), ("id", wt.UINT)]


class _SOURCE_NAME(ctypes.Structure):
    _fields_ = [("header", _HEADER), ("device", wt.WCHAR * 32)]


class _COLOR_INFO(ctypes.Structure):
    _fields_ = [("header", _HEADER), ("value", wt.UINT), ("encoding", ctypes.c_int), ("bits", wt.UINT)]


class _COLOR_INFO_2(ctypes.Structure):  # Windows 11 24H2
    _fields_ = [*_COLOR_INFO._fields_, ("mode", wt.UINT)]


class _WHITE_LEVEL(ctypes.Structure):
    _fields_ = [("header", _HEADER), ("level", wt.ULONG)]


def _paths() -> list[_PATH]:
    user32 = ctypes.WinDLL("user32")
    for _ in range(3):  # la configuración puede cambiar entre las dos llamadas
        paths, modes = wt.UINT(), wt.UINT()
        if user32.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes)):  # solo los activos
            return []
        path_list, mode_list = (_PATH * paths.value)(), (_MODE * modes.value)()
        if user32.QueryDisplayConfig(2, ctypes.byref(paths), path_list, ctypes.byref(modes), mode_list, None) == 0:
            return list(path_list[:paths.value])
    return []


def _ask(kind: int, info, adapter: _LUID, ident: int) -> bool:
    info.header.type, info.header.size = kind, ctypes.sizeof(info)
    info.header.adapter, info.header.id = adapter, ident
    return ctypes.WinDLL("user32").DisplayConfigGetDeviceInfo(ctypes.byref(info)) == 0


def _is_hdr(path: _PATH) -> bool:
    new = _COLOR_INFO_2()
    if _ask(15, new, path.target_adapter, path.target_id):
        return new.mode == 2
    old = _COLOR_INFO()
    # bit 1: color avanzado activo; bit 2: solo gestión de color, sin HDR
    return _ask(9, old, path.target_adapter, path.target_id) and old.value & 0b110 == 0b010


def white_levels() -> dict[str, float]:
    """Monitores con HDR activo y el brillo (en nits) del blanco de las ventanas normales."""
    result = {}
    for path in _paths():
        name, white = _SOURCE_NAME(), _WHITE_LEVEL()
        if _is_hdr(path) and _ask(1, name, path.source_adapter, path.source_id):
            known = _ask(11, white, path.target_adapter, path.target_id) and white.level
            result[name.device.lower()] = white.level * SCRGB_WHITE / 1000 if known else 200.0
    return result


@lru_cache(maxsize=1)
def _halves() -> tuple[float, ...]:
    """Valor de cada uno de los 65536 números de 16 bits en coma flotante."""
    return struct.unpack("<65536e", array("H", range(65536)).tobytes())


@lru_cache(maxsize=4)
def _table(white: float, soft: bool) -> list[int]:
    """De número de 16 bits a color de 8 bits (sRGB)."""
    out, scale = [], SCRGB_WHITE / white
    for value in _halves():
        x = value * scale
        if not x > 0:  # también lo que no es un número y los colores fuera de sRGB
            out.append(0)
            continue
        if soft and x > _KNEE:  # las luces HDR se comprimen en vez de cortarse
            x = _KNEE + (1 - _KNEE) * (1 - math.exp(-(x - _KNEE) / (1 - _KNEE)))
        x = min(x, 1.0)
        out.append(round(255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055)))
    return out


@lru_cache(maxsize=4)
def _bright(white: float) -> list[int]:
    return [255 if value * SCRGB_WHITE / white > 1.05 else 0 for value in _halves()]


def to_sdr(data: bytes, width: int, height: int, stride: int, white: float) -> Image.Image:
    """Convierte una imagen RGBA de 16 bits en coma flotante (scRGB lineal) a RGB normal.

    Lo que no pasa del blanco de las ventanas sale idéntico a como se ve sin HDR. Solo si una
    parte apreciable de la pantalla brilla más (un vídeo o un juego HDR) se suavizan las luces."""
    if stride != width * 8:
        data = b"".join(data[y * stride:y * stride + width * 8] for y in range(height))
    raw = array("H", data[:width * height * 8])
    channels = [Image.frombytes("I;16", (width, height), raw[c::4].tobytes()).convert("I") for c in range(3)]
    over = max(ch.point(_bright(white), "L").histogram()[255] for ch in channels)
    table = _table(white, over > width * height * 0.005)
    return Image.merge("RGB", [ch.point(table, "L") for ch in channels])


def _grab(monitor: winapi.MonitorInfo, white: float) -> Image.Image | None:
    from av.filter import Graph

    from .video_recorder import _duplication_output

    index = _duplication_output(monitor.device)
    if index is None:
        return None
    graph = Graph()
    try:
        nodes = [graph.add("ddagrab", f"output_idx={index}:draw_mouse=0:output_fmt=rgbaf16"), graph.add("hwdownload"),
                 graph.add("format", "rgbaf16le"), graph.add("buffersink")]
        for a, b in zip(nodes, nodes[1:]):
            a.link_to(b)
        graph.configure()
        frame = graph.pull()
        if (frame.width, frame.height) != (monitor.width, monitor.height):
            return None
        plane = frame.planes[0]
        return to_sdr(bytes(plane), frame.width, frame.height, plane.line_size, white)
    finally:
        nodes = graph = None
        gc.collect()  # libera el monitor: solo admite un lector por programa


def grab_monitors() -> list[tuple[tuple[int, int, int, int], Image.Image]]:
    """Imagen correcta de cada monitor con HDR: [(rectángulo, imagen)]. Vacío si no hay ninguno."""
    try:
        levels = white_levels()
    except Exception:
        return []
    out = []
    for monitor in winapi.monitors() if levels else ():
        white = levels.get(monitor.device.lower())
        if white:
            try:
                image = _grab(monitor, white)
            except Exception:
                image = None  # p. ej. se está grabando ese monitor: queda la captura clásica
            if image is not None:
                out.append((monitor.rect, image))
    return out
