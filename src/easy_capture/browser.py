"""Detección de navegadores, lectura de la pestaña activa y modo captura."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import config, cdp, paths, winapi
from .cdp import CaptureResult, CdpError


class BrowserError(RuntimeError):
    def __init__(self, message: str, code: str = "browser_error", hint: str = ""):
        super().__init__(message)
        self.code = code
        self.hint = hint


@dataclass(frozen=True)
class BrowserType:
    key: str
    name: str
    family: str  # "chromium" | "firefox"
    exes: tuple[str, ...]


BROWSER_TYPES: tuple[BrowserType, ...] = (
    BrowserType("chrome", "Google Chrome", "chromium", ("chrome.exe",)),
    BrowserType("edge", "Microsoft Edge", "chromium", ("msedge.exe",)),
    BrowserType("brave", "Brave", "chromium", ("brave.exe",)),
    BrowserType("vivaldi", "Vivaldi", "chromium", ("vivaldi.exe",)),
    BrowserType("opera", "Opera", "chromium", ("opera.exe", "launcher.exe")),
    BrowserType("chromium", "Chromium", "chromium", ("chromium.exe",)),
    BrowserType("firefox", "Mozilla Firefox", "firefox", ("firefox.exe",)),
)
_EXE_TO_TYPE: dict[str, BrowserType] = {exe: bt for bt in BROWSER_TYPES for exe in bt.exes}
_TYPE_BY_KEY: dict[str, BrowserType] = {bt.key: bt for bt in BROWSER_TYPES}


@dataclass
class BrowserWindow:
    hwnd: int
    pid: int
    btype: BrowserType
    exe: str
    title: str
    url: str = ""

    @property
    def is_capture_browser(self) -> bool:
        try:
            return "--remote-debugging-port=" in " ".join(_cmdline(self.pid))
        except Exception:
            return False


def _cmdline(pid: int) -> list[str]:
    try:
        import psutil

        return list(psutil.Process(pid).cmdline())
    except Exception:
        return []


def browser_from_pid(pid: int) -> BrowserType | None:
    try:
        import psutil

        name = (psutil.Process(pid).name() or "").lower()
        return _EXE_TO_TYPE.get(name)
    except Exception:
        return None


def process_exe(pid: int) -> str:
    try:
        import psutil

        return psutil.Process(pid).exe()
    except Exception:
        return ""


def get_browser_window(hwnd: int, pid: int) -> BrowserWindow | None:
    btype = browser_from_pid(pid)
    if btype is None:
        return None
    return BrowserWindow(hwnd=hwnd, pid=pid, btype=btype, exe=process_exe(pid), title=winapi.get_window_title(hwnd))


# --- Lectura de la URL activa ----------------------------------------------
_URL_PREFIXES = (
    "http://", "https://", "file://", "ftp://", "about:", "chrome://", "edge://", "brave://",
    "vivaldi://", "opera://", "view-source:", "chrome-extension://", "moz-extension://",
)
_DOMAIN_RE = re.compile(r"^[\w-]+(?:\.[\w-]+)*\.[a-zA-Z]{2,}[\w-]*(?::\d+)?(?:[/?#].*)?$", re.UNICODE)
_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?(?:[/?#].*)?$")
_LOCALHOST_RE = re.compile(r"^localhost(?::\d+)?(?:[/?#].*)?$", re.IGNORECASE)


def looks_like_url(value: str) -> bool:
    v = (value or "").strip()
    if not v or len(v) > 4096 or any(ch.isspace() for ch in v):
        return False
    low = v.lower()
    if low.startswith(_URL_PREFIXES):
        return True
    if low in ("about:blank", "about:newtab", "about:home"):
        return True
    return bool(_DOMAIN_RE.match(v) or _IPV4_RE.match(v) or _LOCALHOST_RE.match(v))


def normalize_browser_url(value: str) -> str:
    v = (value or "").strip().strip('"')
    if not v:
        return ""
    low = v.lower()
    if low.startswith(_URL_PREFIXES) or low in ("about:blank", "about:newtab", "about:home"):
        return v
    if _LOCALHOST_RE.match(v) or _IPV4_RE.match(v):
        return "http://" + v
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", v):
        return v
    return "https://" + v


def _read_url_uia(hwnd: int) -> str | None:
    """Lee la barra de direcciones con UI Automation (no usa teclado)."""
    try:
        import uiautomation as auto

        root = auto.ControlFromHandle(hwnd)
    except Exception:
        return None
    if root is None:
        return None
    win_rect = winapi.get_window_rect(hwnd)
    try:
        root_rect = root.BoundingRectangle
        wl, wt, wr, wb = root_rect.left, root_rect.top, root_rect.right, root_rect.bottom
    except Exception:
        wl, wt, wr, wb = (win_rect or (0, 0, 1920, 1080))
    win_h = max(1, wb - wt)
    max_top = wt + max(200, int(win_h * 0.28))

    candidates: list[tuple[int, int, str]] = []  # (top, -width, value)
    stack: list[tuple[object, int]] = [(root, 0)]
    visited = 0
    while stack and visited < 900:
        ctrl, depth = stack.pop()
        visited += 1
        try:
            ct = ctrl.ControlTypeName
        except Exception:
            continue
        if ct == "DocumentControl":
            # El contenido web puede ser enorme; la barra de direcciones no está dentro.
            continue
        try:
            if ct in ("EditControl", "ComboBoxControl"):
                pat = ctrl.GetValuePattern()
                if pat is not None:
                    val = (pat.Value or "").strip()
                    r = ctrl.BoundingRectangle
                    top = r.top
                    width = r.right - r.left
                    if (
                        val and looks_like_url(val)
                        and wl - 20 <= r.left <= wr
                        and r.right <= wr + 20
                        and wt - 10 <= top <= max_top
                        and width >= 100
                    ):
                        candidates.append((top, -width, val))
                continue
            if depth < 14:
                children = ctrl.GetChildren()
                for child in reversed(children):
                    stack.append((child, depth + 1))
        except Exception:
            continue
    if not candidates:
        return None
    candidates.sort()
    return normalize_browser_url(candidates[0][2])


def _read_url_clipboard(hwnd: int) -> str | None:
    """Respaldo: Ctrl+L, Ctrl+C en la barra de direcciones (con protección de foco)."""
    from . import input_sim

    if not winapi.force_foreground(hwnd, timeout=0.8):
        return None
    guard = lambda: winapi.get_foreground_window() == hwnd  # noqa: E731
    saved = winapi.get_clipboard_text()
    try:
        input_sim.send_combo("ctrl", "l", guard=guard)
        time.sleep(0.2)
        input_sim.send_combo("ctrl", "c", guard=guard)
        time.sleep(0.25)
        val = (winapi.get_clipboard_text() or "").strip()
        input_sim.send_tap("esc", guard=guard)
        time.sleep(0.1)
        if looks_like_url(val):
            return normalize_browser_url(val)
        return None
    except Exception:
        return None
    finally:
        if saved is not None:
            try:
                winapi.set_clipboard_text(saved)
            except Exception:
                pass


def read_active_url(hwnd: int, allow_clipboard_fallback: bool = False) -> str:
    url = _read_url_uia(hwnd)
    if url:
        return url
    if allow_clipboard_fallback:
        url = _read_url_clipboard(hwnd)
        if url:
            return url
    return ""


# --- Carpetas de descarga del navegador ------------------------------------
def _default_user_data_dir(bt: BrowserType) -> Path | None:
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    roam = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    return {
        "chrome": local / "Google" / "Chrome" / "User Data",
        "edge": local / "Microsoft" / "Edge" / "User Data",
        "brave": local / "BraveSoftware" / "Brave-Browser" / "User Data",
        "vivaldi": local / "Vivaldi" / "User Data",
        "chromium": local / "Chromium" / "User Data",
        "opera": roam / "Opera Software" / "Opera Stable",
    }.get(bt.key)


def browser_download_dirs(bt: BrowserType, pid: int) -> list[str]:
    """Carpetas donde el navegador puede guardar la captura de DevTools."""
    dirs: list[str] = []
    cmdline = _cmdline(pid)
    user_data: str | None = None
    profile_dir: str | None = None
    for arg in cmdline:
        if arg.startswith("--user-data-dir="):
            user_data = arg.split("=", 1)[1].strip('"')
        elif arg.startswith("--profile-directory="):
            profile_dir = arg.split("=", 1)[1].strip('"')
    if bt.family == "chromium" and bt.key != "opera":
        base = Path(user_data) if user_data else _default_user_data_dir(bt)
        if base:
            profile = base / (profile_dir or "Default") / "Preferences"
            try:
                prefs = json.loads(profile.read_text(encoding="utf-8"))
                dl = (prefs.get("download") or {}).get("default_directory")
                if dl and os.path.isdir(dl) and dl not in dirs:
                    dirs.append(dl)
            except Exception:
                pass
    default_dl = str(paths.downloads_dir())
    if default_dl not in dirs:
        dirs.append(default_dl)
    return dirs


# --- Navegadores instalados y modo captura ---------------------------------
def _registry_app_path(exe: str) -> str | None:
    try:
        import winreg

        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}", 0, winreg.KEY_READ | view) as key:
                        val, _ = winreg.QueryValueEx(key, "")
                        if val:
                            val = str(val).strip('"')
                            if os.path.isfile(val):
                                return val
                except OSError:
                    continue
    except Exception:
        pass
    return None


def _standard_browser_paths(bt: BrowserType) -> list[str]:
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
    out: list[str] = []
    if bt.key == "chrome":
        out = [
            os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pf86, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(local, r"Google\Chrome\Application\chrome.exe"),
        ]
    elif bt.key == "edge":
        out = [
            os.path.join(pf86, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
        ]
    elif bt.key == "brave":
        out = [
            os.path.join(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.join(pf86, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.join(local, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        ]
    elif bt.key == "vivaldi":
        out = [os.path.join(local, r"Vivaldi\Application\vivaldi.exe"), os.path.join(pf, r"Vivaldi\Application\vivaldi.exe")]
    elif bt.key == "opera":
        out = [os.path.join(local, r"Programs\Opera\opera.exe"), os.path.join(pf, r"Opera\launcher.exe"), os.path.join(local, r"Programs\Opera\launcher.exe")]
    elif bt.key == "firefox":
        out = [os.path.join(pf, r"Mozilla Firefox\firefox.exe"), os.path.join(pf86, r"Mozilla Firefox\firefox.exe")]
    return out


def find_browser_exe(bt: BrowserType) -> str | None:
    for exe_name in bt.exes:
        p = _registry_app_path(exe_name)
        if p:
            return p
    for p in _standard_browser_paths(bt):
        if os.path.isfile(p):
            return p
    return None


def installed_browsers() -> dict[str, str]:
    """Navegadores instalados: clave -> ruta del ejecutable."""
    found: dict[str, str] = {}
    for bt in BROWSER_TYPES:
        exe = find_browser_exe(bt)
        if exe:
            found[bt.key] = exe
    return found


def pick_capture_browser(preferred: str = "auto") -> tuple[BrowserType, str]:
    installed = installed_browsers()
    order = [preferred] if preferred and preferred != "auto" else ["chrome", "edge", "brave", "vivaldi", "opera", "chromium"]
    for key in order + ["chrome", "edge", "brave", "vivaldi", "opera", "chromium"]:
        bt = _TYPE_BY_KEY.get(key)
        if bt and bt.family == "chromium" and key in installed:
            return bt, installed[key]
    raise BrowserError(
        "No se encontró Chrome, Edge ni Brave instalado para abrir el navegador de captura.",
        "no_browser",
    )


def _profile_dir_for(bt: BrowserType) -> Path:
    return paths.data_dir() / f"capture-profile-{bt.key}"


def _pid_alive(pid: int) -> bool:
    try:
        import psutil

        return psutil.pid_exists(pid) and psutil.Process(pid).is_running()
    except Exception:
        return False


def _profile_in_use(profile: str) -> bool:
    """True si algún proceso del navegador sigue usando esa carpeta de perfil."""
    target = str(profile or "").lower()
    if not target:
        return False
    try:
        import psutil

        for proc in psutil.process_iter(["name"]):
            try:
                if (proc.info.get("name") or "").lower() in _BROWSER_EXES and target in " ".join(proc.cmdline()).lower():
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def get_capture_browser_state() -> dict | None:
    """Estado del navegador de captura abierto por la app (si sigue vivo)."""
    rt = config.load_runtime()
    state = rt.get("capture_browser")
    if not isinstance(state, dict):
        return None
    try:
        pid = int(state.get("pid", 0))
        port = int(state.get("port", 0))
    except Exception:
        return None
    if not port or not cdp.probe_port(port, timeout=0.4):
        return None
    if pid and _pid_alive(pid):
        return state
    # El proceso lanzador pudo delegar en otro proceso del mismo perfil
    if _profile_in_use(str(state.get("profile", ""))):
        return state
    return None


def _debug_port_for_pid(pid: int) -> int | None:
    for arg in _cmdline(pid):
        m = re.match(r"--remote-debugging-port=(\d+)", arg)
        if m:
            try:
                port = int(m.group(1))
                if port > 0 and cdp.probe_port(port, timeout=0.5):
                    return port
            except Exception:
                pass
    return None


def launch_capture_browser(open_url: str = "", preferred: str = "auto", base_port: int = 9222) -> tuple[dict, str]:
    """Abre el navegador en «modo captura» (perfil propio + puerto de depuración)."""
    bt, exe = pick_capture_browser(preferred)
    profile = _profile_dir_for(bt)
    profile.mkdir(parents=True, exist_ok=True)

    state = get_capture_browser_state()
    if state and state.get("key") == bt.key and cdp.probe_port(int(state["port"]), timeout=0.5):
        # Ya hay una instancia en modo captura: abrir la URL en una pestaña nueva
        port = int(state["port"])
        if open_url:
            _open_url_via_cdp(port, open_url)
        return state, "El navegador de captura ya estaba abierto."

    # Cerrar instancias antiguas nuestras que no respondan
    rt = config.load_runtime()
    old = rt.get("capture_browser")
    if isinstance(old, dict):
        try:
            old_pid = int(old.get("pid", 0))
            if old_pid and _pid_alive(old_pid) and old.get("key") == bt.key:
                port = _debug_port_for_pid(old_pid)
                if port:
                    if open_url:
                        _open_url_via_cdp(port, open_url)
                    return {**old, "port": port}, "El navegador de captura ya estaba abierto."
        except Exception:
            pass

    # Puerto: preferimos el configurado; si está ocupado, buscamos otro libre
    port = base_port
    if not cdp.is_port_free(port):
        port = cdp.find_free_port(base_port + 1)

    args = [
        exe,
        f"--user-data-dir={profile}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
        "--window-size=1440,920",
        "--new-window",
        open_url or "about:blank",
    ]
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    except Exception as exc:
        raise BrowserError(f"No se pudo abrir {bt.name}: {exc}", "launch_failed")

    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline:
        if cdp.probe_port(port, timeout=0.6):
            break
        if proc.poll() is not None and not cdp.probe_port(port, timeout=0.4):
            # El proceso lanzador pudo delegar en otra instancia; comprobamos de nuevo
            time.sleep(0.5)
            if not cdp.probe_port(port, timeout=0.4):
                raise BrowserError(f"{bt.name} se cerró antes de activar el modo captura.", "launch_failed")
        time.sleep(0.3)
    else:
        raise BrowserError(f"{bt.name} tardó demasiado en activar el modo captura.", "launch_timeout")

    state = {
        "pid": proc.pid,
        "port": port,
        "exe": exe,
        "key": bt.key,
        "name": bt.name,
        "profile": str(profile),
        "started": time.time(),
    }
    config.update_runtime(capture_browser=state)
    return state, f"{bt.name} abierto en modo captura."


def _open_url_via_cdp(port: int, url: str) -> None:
    import urllib.parse
    import urllib.request

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{urllib.parse.quote(url, safe=':/?&=%')}", method="PUT")
        opener.open(req, timeout=2.0).read()
    except Exception:
        pass


_BROWSER_EXES = {"chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe", "opera.exe", "launcher.exe", "chromium.exe"}


def close_capture_browser() -> bool:
    state = get_capture_browser_state()
    rt = config.load_runtime()
    stored = rt.get("capture_browser")
    if not state:
        # Puede quedar el proceso vivo aunque el puerto ya no responda: lo cerramos igualmente
        state = stored if isinstance(stored, dict) and stored.get("profile") else None
        if not state:
            config.update_runtime(capture_browser=None)
            return False
    profile = str(state.get("profile", "")).lower()
    killed = 0
    if profile:
        try:
            import psutil

            own_pid = os.getpid()
            # Solo procesos del navegador cuya línea de comandos use NUESTRO perfil de captura
            for proc in psutil.process_iter(["pid", "name"]):
                try:
                    if proc.info["pid"] == own_pid:
                        continue
                    if (proc.info.get("name") or "").lower() not in _BROWSER_EXES:
                        continue
                    cmd = " ".join(proc.cmdline()).lower()
                    if profile in cmd:
                        proc.kill()
                        killed += 1
                except Exception:
                    continue
            if killed:
                deadline = time.monotonic() + 4.0
                while time.monotonic() < deadline:
                    alive = False
                    for proc in psutil.process_iter(["name"]):
                        try:
                            if (proc.info.get("name") or "").lower() in _BROWSER_EXES and profile in " ".join(proc.cmdline()).lower():
                                alive = True
                                break
                        except Exception:
                            continue
                    if not alive:
                        break
                    time.sleep(0.15)
        except Exception:
            pass
    config.update_runtime(capture_browser=None)
    return True


# --- Captura de la página completa ------------------------------------------
def clean_window_title(window_title: str, btype: BrowserType) -> str:
    """«Título de la página - Google Chrome» -> «Título de la página»."""
    t = (window_title or "").strip()
    names = (btype.name, "Google Chrome", "Microsoft Edge", "Brave", "Vivaldi", "Opera", "Chromium")
    changed = True
    while changed:
        changed = False
        for name in names:
            for dash in (" - ", " – ", " — "):
                tail = f"{dash}{name}"
                if t.endswith(tail) and len(t) > len(tail):
                    t = t[: -len(tail)].rstrip()
                    changed = True
                    break
            if changed:
                break
    return t


def capture_browser_page(
    hwnd: int,
    pid: int,
    settings: config.Settings | None = None,
    log=None,
    allow_devtools: bool = True,
    on_devtools=None,
) -> tuple[CaptureResult, BrowserWindow]:
    """Captura la página completa de la pestaña activa del navegador indicado.

    Estrategia:
      1. Si la ventana pertenece a un navegador con puerto de depuración remota
         (modo captura o lanzado por el usuario con --remote-debugging-port),
         se usa CDP: es instantáneo y no toca el teclado.
      2. Si es un navegador Chromium normal, se usan las DevTools integradas
         (captura de tamaño completo) con protección de foco.
      3. Firefox u otros: error explicativo.
    """
    log = log or (lambda *_: None)
    bw = get_browser_window(hwnd, pid)
    if bw is None:
        raise BrowserError(
            "La ventana activa no es un navegador compatible.",
            "not_browser",
        )
    url = read_active_url(hwnd, allow_clipboard_fallback=False)
    bw.url = url
    log(f"browser={bw.btype.key} pid={pid} url={url!r}")

    port = _debug_port_for_pid(pid)
    if port:
        try:
            result = cdp.capture_full_page(port, url=url, window_title=bw.title)
            result.url = result.url or url
            log(f"captured via CDP port {port}: {result.width}x{result.height}")
            return result, bw
        except CdpError as exc:
            raise BrowserError(str(exc), exc.code) from exc

    if bw.btype.family == "chromium":
        if not allow_devtools:
            raise BrowserError("La captura automática de DevTools está desactivada.", "devtools_disabled")
        from . import devtools_fallback

        watch = browser_download_dirs(bw.btype, pid)
        log(f"using DevTools fallback, watch={watch}")
        if on_devtools is not None:
            try:
                on_devtools()
            except Exception:
                pass
        try:
            result = devtools_fallback.capture_full_page_devtools(
                hwnd=hwnd, pid=pid, watch_dirs=watch, window_title=bw.title, log=log
            )
            if not result.title:
                # Las DevTools no exponen el título de la página: se deduce del título de la ventana
                result.title = clean_window_title(bw.title, bw.btype)
            return result, bw
        except CdpError as exc:
            raise BrowserError(str(exc), exc.code) from exc

    raise BrowserError(
        f"{bw.btype.name} no permite capturar la página completa automáticamente. "
        "Abre la página en el navegador en modo captura (Chrome, Edge o Brave) para capturarla entera.",
        "firefox_unsupported",
        hint="capture_browser",
    )
