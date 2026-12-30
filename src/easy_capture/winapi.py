"""Utilidades de la API de Windows (ventanas, monitores, portapapeles, DPI).

Todas las coordenadas que devuelve este módulo están en píxeles físicos de la
pantalla (el proceso se declara «per-monitor DPI aware» al arrancar).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import time
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
ole32 = ctypes.WinDLL("ole32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM
)

# --- Firmas -----------------------------------------------------------------
user32.GetForegroundWindow.restype = wt.HWND
user32.GetForegroundWindow.argtypes = []
user32.GetTopWindow.restype = wt.HWND
user32.GetTopWindow.argtypes = [wt.HWND]
user32.GetWindow.restype = wt.HWND
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumChildWindows.argtypes = [wt.HWND, WNDENUMPROC, wt.LPARAM]
user32.GetLayeredWindowAttributes.argtypes = [
    wt.HWND, ctypes.POINTER(wt.DWORD), ctypes.POINTER(ctypes.c_ubyte), ctypes.POINTER(wt.DWORD)]
user32.IsWindow.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.BringWindowToTop.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.WindowFromPoint.restype = wt.HWND
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.POINTER(wt.RECT), MONITORENUMPROC, wt.LPARAM]
user32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT]
dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
kernel32.GetCurrentThreadId.restype = wt.DWORD
ole32.CLSIDFromString.argtypes = [wt.LPCWSTR, ctypes.c_void_p]
shell32.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, wt.DWORD, wt.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_APPWINDOW = 0x00040000
GA_ROOT = 2
SW_RESTORE = 9
SW_SHOW = 5
SW_MINIMIZE = 6
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

_SKIP_CLASSES = {
    "progman", "workerw", "shell_traywnd", "shell_secondarytraywnd",
    "windows.ui.core.corewindow", "ime", "msctfime ui", "default ime",
    "tooltips_class32", "sysshadow", "#32768", "foregroundstaging",
}


# --- DPI --------------------------------------------------------------------
def set_dpi_awareness() -> None:
    """Declara el proceso como Per-Monitor DPI Aware v2 (antes de crear Qt)."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# --- Datos ------------------------------------------------------------------
@dataclass
class MonitorInfo:
    device: str
    left: int
    top: int
    right: int
    bottom: int
    primary: bool

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return (self.left, self.top, self.right, self.bottom)


def virtual_screen_rect() -> tuple[int, int, int, int]:
    """(izquierda, arriba, ancho, alto) del escritorio virtual en píxeles físicos."""
    return (
        user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
        max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)),
        max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)),
    )


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
        ("szDevice", wt.WCHAR * 32),
    ]


def monitors() -> list[MonitorInfo]:
    result: list[MonitorInfo] = []

    def _cb(hmon, hdc, lprect, lparam):
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            result.append(
                MonitorInfo(
                    device=info.szDevice,
                    left=r.left, top=r.top, right=r.right, bottom=r.bottom,
                    primary=bool(info.dwFlags & 1),
                )
            )
        return True

    try:
        user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(_cb), 0)
    except Exception:
        pass
    if not result:
        vx, vy, vw, vh = virtual_screen_rect()
        result.append(MonitorInfo("", vx, vy, vx + vw, vy + vh, True))
    return result


def primary_monitor() -> MonitorInfo:
    for m in monitors():
        if m.primary:
            return m
    return monitors()[0]


def monitor_at_point(x: int, y: int) -> MonitorInfo:
    for m in monitors():
        if m.left <= x < m.right and m.top <= y < m.bottom:
            return m
    return primary_monitor()


# --- Ventanas ---------------------------------------------------------------
def get_foreground_window() -> int:
    return int(user32.GetForegroundWindow() or 0)


def get_window_pid(hwnd: int) -> int:
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 2)
    user32.GetWindowTextW(hwnd, buf, length + 2)
    return buf.value


def get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def is_window_visible(hwnd: int) -> bool:
    return bool(user32.IsWindowVisible(hwnd))


def is_window_cloaked(hwnd: int) -> bool:
    cloaked = wt.DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return hr == 0 and cloaked.value != 0


def get_window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Rectángulo visible (sin sombras) de la ventana en píxeles físicos."""
    rect = wt.RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
    )
    if hr != 0:
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
    if rect.right <= rect.left or rect.bottom <= rect.top:
        return None
    return (rect.left, rect.top, rect.right, rect.bottom)


def get_cursor_pos() -> tuple[int, int]:
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return (pt.x, pt.y)


def window_pid_at_point(x: int, y: int) -> tuple[int, int]:
    """Devuelve (hwnd_raiz, pid) de la ventana que hay en el punto indicado."""
    hwnd = int(user32.WindowFromPoint(wt.POINT(x, y)) or 0)
    if not hwnd:
        return 0, 0
    root = int(user32.GetAncestor(hwnd, GA_ROOT) or hwnd)
    return root, get_window_pid(root)


def _is_candidate_window(hwnd: int, exclude_pids: set[int], exclude_hwnds: set[int]) -> bool:
    if not hwnd or hwnd in exclude_hwnds:
        return False
    if not is_window_visible(hwnd) or user32.IsIconic(hwnd):
        return False
    pid = get_window_pid(hwnd)
    if pid in exclude_pids:
        return False
    title = get_window_title(hwnd).strip()
    if not title:
        return False
    cls = get_class_name(hwnd).lower()
    if cls in _SKIP_CLASSES:
        return False
    exstyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
    if exstyle & WS_EX_TOOLWINDOW and not (exstyle & WS_EX_APPWINDOW):
        return False
    if is_window_cloaked(hwnd):
        return False
    rect = get_window_rect(hwnd)
    if not rect:
        return False
    if rect[2] - rect[0] < 120 or rect[3] - rect[1] < 80:
        return False
    return True


def find_target_window(exclude_pids: set[int], exclude_hwnds: set[int] | None = None) -> tuple[int, int] | None:
    """Ventana «activa» real: la primera ventana de otra aplicación en el orden Z."""
    exclude_hwnds = exclude_hwnds or set()
    hwnd = user32.GetTopWindow(None)
    guard = 0
    while hwnd and guard < 4000:
        guard += 1
        if _is_candidate_window(hwnd, exclude_pids, exclude_hwnds):
            return (hwnd, get_window_pid(hwnd))
        hwnd = user32.GetWindow(hwnd, 2)  # GW_HWNDNEXT
    return None


def _is_see_through(hwnd: int) -> bool:
    """Capas invisibles que algunos programas dejan encima de todo (controladores gráficos, juegos...)."""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
    if style & WS_EX_TRANSPARENT:
        return True
    alpha, flags = ctypes.c_ubyte(255), wt.DWORD(0)
    return bool(style & WS_EX_LAYERED and user32.GetLayeredWindowAttributes(
        hwnd, None, ctypes.byref(alpha), ctypes.byref(flags)) and flags.value & 2 and alpha.value == 0)


def window_layers() -> list[tuple[tuple[int, int, int, int], list[tuple[int, int, int, int]]]]:
    """Ventanas que se ven, de delante atrás, cada una con sus paneles: [(rectángulo, [paneles])]."""
    found: list[int] = []

    def add_window(hwnd, _):
        if is_window_visible(hwnd) and not user32.IsIconic(hwnd) \
                and get_class_name(hwnd).lower() not in ("progman", "workerw", "sysshadow", "foregroundstaging") \
                and not is_window_cloaked(hwnd) and not _is_see_through(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(add_window), 0)
    layers = []
    for hwnd in found:
        rect = get_window_rect(hwnd)
        if not rect or rect[2] - rect[0] < 8 or rect[3] - rect[1] < 8:
            continue
        panes: list[tuple[int, int, int, int]] = []

        def add_pane(child, _, rect=rect, panes=panes):
            r = wt.RECT()
            if is_window_visible(child) and user32.GetWindowRect(child, ctypes.byref(r)):
                box = max(r.left, rect[0]), max(r.top, rect[1]), min(r.right, rect[2]), min(r.bottom, rect[3])
                if box[2] - box[0] >= 16 and box[3] - box[1] >= 16 and box != rect and box not in panes:
                    panes.append(box)
            return True

        user32.EnumChildWindows(hwnd, WNDENUMPROC(add_pane), 0)
        layers.append((rect, panes))
    return layers


def find_app_window_for_pid(pid: int) -> int | None:
    """Primera ventana principal visible de un proceso (para traerla al frente)."""
    found: list[int] = []

    def _cb(hwnd, _):
        if is_window_visible(hwnd) and get_window_pid(hwnd) == pid:
            if get_class_name(hwnd).lower() not in _SKIP_CLASSES:
                rect = get_window_rect(hwnd)
                if rect and rect[2] - rect[0] >= 120 and rect[3] - rect[1] >= 80:
                    title = get_window_title(hwnd)
                    if title:
                        found.append(hwnd)
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(_cb), 0)
    except Exception:
        pass
    return found[0] if found else None


def force_foreground(hwnd: int, timeout: float = 0.9) -> bool:
    """Intenta poner una ventana en primer plano; devuelve si lo consiguió."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.15)
    if get_foreground_window() == hwnd:
        return True

    fg = get_foreground_window()
    cur_tid = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    tgt_tid = user32.GetWindowThreadProcessId(hwnd, None)

    # Un toque de la tecla Alt desbloquea SetForegroundWindow en la mayoría de casos.
    try:
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    except Exception:
        pass

    attached: list[int] = []
    for tid in (fg_tid, tgt_tid):
        if tid and tid != cur_tid and tid not in attached:
            if user32.AttachThreadInput(cur_tid, tid, True):
                attached.append(tid)
    try:
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        for tid in attached:
            user32.AttachThreadInput(cur_tid, tid, False)

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if get_foreground_window() == hwnd:
            return True
        time.sleep(0.05)
    return get_foreground_window() == hwnd


def set_window_topmost(hwnd: int) -> None:
    HWND_TOPMOST = -1
    SWP_NOMOVE = 0x0002
    SWP_NOSIZE = 0x0001
    SWP_NOACTIVATE = 0x0010
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


def set_titlebar(hwnd: int, dark: bool, back: str = "", text: str = "") -> None:
    """Barra de título clara u oscura (Windows 10 1809+). En Windows 11, además, con esos colores."""
    try:
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (nuevo y antiguo)
            dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass
    try:
        corner = ctypes.c_int(2)  # DWMWCP_ROUND (Windows 11)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
        for attr, color in ((35, back), (36, text)):  # DWMWA_CAPTION_COLOR y DWMWA_TEXT_COLOR (Windows 11)
            if color:
                bgr = ctypes.c_uint(int(color[5:7] + color[3:5] + color[1:3], 16))
                dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(bgr), ctypes.sizeof(bgr))
        if user32.IsWindowVisible(hwnd):  # Windows 10 no la repinta hasta que cambia de activa a inactiva
            active = user32.GetForegroundWindow() == hwnd
            for state in (not active, active):
                user32.SendMessageW(hwnd, 0x0086, int(state), 0)  # WM_NCACTIVATE
    except Exception:
        pass


# --- Portapapeles -----------------------------------------------------------
def png_data(img) -> bytes:
    """Imagen PIL como PNG. Poco comprimido: no pierde calidad y tarda hasta tres veces menos."""
    import io

    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    out = io.BytesIO()
    img.save(out, "PNG", compress_level=2)
    return out.getvalue()


def set_clipboard_image(img, png: bytes | None = None) -> bool:
    """Copia una imagen PIL al portapapeles de forma persistente (CF_DIB + PNG).

    `png`: la misma imagen ya convertida con png_data, para no repetirlo."""
    import io

    import win32clipboard

    rgb = img.convert("RGB")
    if img.mode == "RGBA":
        # Los programas que no entienden la transparencia ven un fondo blanco
        rgb.paste((255, 255, 255), (0, 0, *img.size))
        rgb.paste(img, (0, 0), img)
    buf = io.BytesIO()
    rgb.save(buf, "BMP")
    dib = buf.getvalue()[14:]  # sin la cabecera BITMAPFILEHEADER
    png = png or png_data(img)

    opened = False
    for _ in range(25):
        try:
            win32clipboard.OpenClipboard()
            opened = True
            break
        except Exception:
            time.sleep(0.04)
    if not opened:
        return False
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, dib)
        fmt = win32clipboard.RegisterClipboardFormat("PNG")
        if fmt:
            try:
                win32clipboard.SetClipboardData(fmt, png)
            except Exception:
                pass
        return True
    except Exception:
        return False
    finally:
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass


def get_clipboard_text() -> str | None:
    import win32clipboard

    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            break
        except Exception:
            time.sleep(0.04)
    else:
        return None
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            return str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT))
        return None
    except Exception:
        return None
    finally:
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass


def set_clipboard_text(text: str) -> bool:
    import win32clipboard

    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            break
        except Exception:
            time.sleep(0.04)
    else:
        return False
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, text)
        return True
    except Exception:
        return False
    finally:
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass


# --- Inicio con Windows -----------------------------------------------------
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "EasyCapture"


def is_autostart_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, _RUN_VALUE)
            return bool(value)
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_autostart(enabled: bool, command: str) -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, _RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


# --- Utilidades -------------------------------------------------------------
def is_window_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def own_pid() -> int:
    return os.getpid()
