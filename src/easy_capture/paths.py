"""Rutas de la aplicación (configuración, recursos, carpeta de salida)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_ID

_PICTURES_GUID = "{33E28130-4E1E-4676-835A-98395C3BC3BB}"
_DOWNLOADS_GUID = "{374DE290-123F-4565-9164-39C4925E467B}"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Carpeta que contiene los recursos empaquetados (assets)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    # src/easy_capture/paths.py -> raíz del proyecto
    return Path(__file__).resolve().parent.parent.parent


def resource_path(*parts: str) -> Path:
    return resource_dir().joinpath(*parts)


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def known_folder(guid: str) -> Path | None:
    """Obtiene una carpeta conocida de Windows (Pictures, Downloads...)."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        shell32 = ctypes.WinDLL("shell32")
        ole32 = ctypes.WinDLL("ole32")
        g = GUID()
        hr = ole32.CLSIDFromString(guid, ctypes.byref(g))
        if hr != 0:
            return None
        p = ctypes.c_wchar_p()
        hr = shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p))
        if hr != 0 or not p.value:
            return None
        value = p.value
        ole32.CoTaskMemFree(p)
        return Path(value)
    except Exception:
        return None


def pictures_dir() -> Path:
    p = known_folder(_PICTURES_GUID)
    if p and p.exists():
        return p
    return Path.home() / "Pictures"


def downloads_dir() -> Path:
    p = known_folder(_DOWNLOADS_GUID)
    if p and p.exists():
        return p
    return Path.home() / "Downloads"


def default_output_dir() -> Path:
    return pictures_dir() / "Easy Capture"


def app_icon_path() -> Path:
    return resource_path("assets", "icon.ico")


def app_logo_path() -> Path:
    return resource_path("assets", "icon.png")


def startup_command() -> str:
    """Comando que se registra para el inicio automático con Windows."""
    if is_frozen():
        return f'"{sys.executable}" --minimized'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else exe
    entry = resource_dir() / "run_easy_capture.py"
    return f'"{runner}" "{entry}" --minimized'
