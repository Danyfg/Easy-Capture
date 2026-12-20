"""Sonido de obturador al realizar una captura."""
from __future__ import annotations

from . import paths

_SND_FILENAME = 0x00020000
_SND_ASYNC = 0x0001
_SND_NODEFAULT = 0x0002


def play_capture_sound(enabled: bool = True) -> None:
    if not enabled:
        return
    path = paths.resource_path("assets", "shutter.wav")
    try:
        if path.is_file():
            import ctypes

            winmm = ctypes.WinDLL("winmm")
            winmm.PlaySoundW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint]
            winmm.PlaySoundW.restype = ctypes.c_int
            if winmm.PlaySoundW(str(path), None, _SND_FILENAME | _SND_ASYNC | _SND_NODEFAULT):
                return
    except Exception:
        pass
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_OK)
    except Exception:
        pass
