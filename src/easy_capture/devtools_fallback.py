"""Captura de página completa en un navegador Chromium SIN puerto de depuración.

Utiliza la función integrada de las DevTools («Capturar captura de pantalla de
tamaño completo» / «Capture full size screenshot») sobre la pestaña que el
usuario tiene abierta, por lo que conserva su sesión (inicios de sesión,
cookies, etc.). Todo el envío de teclas está protegido: si el foco cambia a
otra ventana en cualquier momento, la operación se aborta sin escribir nada.

Notas de robustez (comportamiento observado en Chrome basado en Chromium):
- El menú de comandos de DevTools (Ctrl+Shift+P) conserva el texto de la
  búsqueda anterior y no se puede vaciar de forma fiable (Supr/Retroceso con el
  campo vacío cambian al buscador «Abrir archivo»). Por eso se prueba una sola
  consulta por cada apertura de DevTools: si no acierta, se cierran, se reabren
  limpias y se prueba la siguiente.
- Recién creadas, las DevTools tardan en cargar su interfaz: se espera a que se
  aplique el acople y un margen extra antes de enviar atajos.
- Si no se consigue abrir DevTools, se aborta: pulsar Ctrl+Shift+P sin ellas
  abiertas abriría el diálogo de imprimir del navegador.
- La descarga del PNG puede tardar varios segundos en un equipo cargado: si se
  detecta una descarga en curso se espera a que termine.
"""
from __future__ import annotations

import ctypes
import io
import os
import time
from dataclasses import dataclass

from PIL import Image

from . import input_sim, winapi
from .cdp import CaptureResult, CdpError
from .i18n import tr

# Comandos de DevTools que capturan la página completa, por idioma.
_QUERIES_BY_LANG: dict[str, list[str]] = {
    "es": ["tamaño completo", "full size"],
    "pt": ["tamanho completo", "full size"],
    "fr": ["taille complète", "pleine taille", "full size"],
    "de": ["voller größe", "volle größe", "full size"],
    "it": ["dimensione completa", "dimensione intera", "full size"],
    "ru": ["полный размер", "full size"],
    "pl": ["pełny rozmiar", "full size"],
    "en": ["full size"],
}
_EXTRA_QUERIES = ["tamaño completo", "full size", "tamanho completo", "tamanho inteiro", "taille complète", "voller größe", "dimensione completa"]


class DevToolsError(CdpError):
    """Fallo en la captura mediante automatización de DevTools."""


def _primary_lang() -> str:
    try:
        lang = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return {0x0A: "es", 0x16: "pt", 0x0C: "fr", 0x07: "de", 0x10: "it", 0x19: "ru", 0x15: "pl"}.get(lang, "en")
    except Exception:
        return "en"


def query_candidates() -> list[str]:
    lang = _primary_lang()
    ordered: list[str] = []
    for q in _QUERIES_BY_LANG.get(lang, []) + _QUERIES_BY_LANG["en"] + _EXTRA_QUERIES:
        if q not in ordered:
            ordered.append(q)
    return ordered


def _top_windows(pid: int) -> list[tuple[int, str, str, tuple[int, int, int, int]]]:
    out: list[tuple[int, str, str, tuple[int, int, int, int]]] = []
    try:
        import win32gui

        def _cb(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and winapi.get_window_pid(hwnd) == pid:
                out.append((hwnd, win32gui.GetClassName(hwnd), win32gui.GetWindowText(hwnd), win32gui.GetWindowRect(hwnd)))
            return True

        win32gui.EnumWindows(_cb, None)
    except Exception:
        pass
    return out


def _render_widgets(hwnd: int) -> list[tuple[int, tuple[int, int, int, int]]]:
    out: list[tuple[int, tuple[int, int, int, int]]] = []
    try:
        import win32gui

        def _cb(h, _):
            try:
                if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND":
                    out.append((h, win32gui.GetWindowRect(h)))
            except Exception:
                pass
            return True

        win32gui.EnumChildWindows(hwnd, _cb, None)
    except Exception:
        pass
    return out


@dataclass
class _WatchDir:
    paths: list[str]

    def snapshot(self) -> dict[str, tuple[int, int]]:
        snap: dict[str, tuple[int, int]] = {}
        for d in self.paths:
            try:
                for name in os.listdir(d):
                    if not name.lower().endswith(".png") or name.startswith("."):
                        continue
                    fp = os.path.join(d, name)
                    try:
                        st = os.stat(fp)
                        snap[fp] = (st.st_mtime_ns, st.st_size)
                    except OSError:
                        pass
            except OSError:
                pass
        return snap

    def names(self) -> set[str]:
        """Nombres de todos los archivos presentes (para distinguir descargas nuevas)."""
        out: set[str] = set()
        for d in self.paths:
            try:
                out.update(os.listdir(d))
            except OSError:
                pass
        return out

    def pending_download(self, before_names: set[str]) -> bool:
        """True si hay una descarga recién iniciada (archivo temporal) en las carpetas vigiladas."""
        for d in self.paths:
            try:
                for name in os.listdir(d):
                    low = name.lower()
                    if name in before_names or not low.endswith((".crdownload", ".tmp", ".partial")):
                        continue
                    try:
                        st = os.stat(os.path.join(d, name))
                    except OSError:
                        continue
                    if st.st_size > 0 and time.time() - st.st_mtime < 120:
                        return True
            except OSError:
                pass
        return False


class _Flow:
    def __init__(self, hwnd: int, pid: int, log=None):
        self.hwnd = hwnd
        self.pid = pid
        self.log = log or (lambda *_: None)
        self.aborted_reason = ""

    # --- protección de foco ---------------------------------------------
    def guard(self) -> bool:
        fg = winapi.get_foreground_window()
        if not fg:
            return False
        if fg == self.hwnd:
            return True
        try:
            if winapi.get_window_pid(fg) == self.pid:
                cls = winapi.get_class_name(fg)
                # DevTools desacoplado u otra ventana del propio navegador
                return cls in ("Chrome_WidgetWin_1", "Chrome_WidgetWin_0")
        except Exception:
            pass
        return False

    def require_foreground(self) -> None:
        if not winapi.force_foreground(self.hwnd, timeout=1.0):
            raise DevToolsError(tr("No se pudo poner el navegador en primer plano."), "not_foreground")
        time.sleep(0.15)
        if not self.guard():
            raise DevToolsError(tr("El navegador perdió el foco antes de empezar."), "not_foreground")

    def wait(self, seconds: float, keep_guard: bool = True) -> None:
        """Espera comprobando el foco; si se pierde, aborta."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if keep_guard and not self.guard():
                raise input_sim.InputAborted()
            time.sleep(min(0.08, max(0.0, deadline - time.monotonic())))

    def combo(self, *keys: str) -> None:
        self.log("combo", keys)
        input_sim.send_combo(*keys, guard=self.guard)

    def tap(self, key: str) -> None:
        self.log("tap", key)
        input_sim.send_tap(key, guard=self.guard)

    def type(self, text: str) -> None:
        self.log("type", text)
        input_sim.type_text(text, guard=self.guard, delay=0.03)

    # --- utilidades -----------------------------------------------------
    def dialogs(self, before: set[int]) -> list[int]:
        out = []
        for h, cls, title, rect in _top_windows(self.pid):
            if h not in before and cls == "#32770":
                out.append(h)
        return out

    def escape_dialog(self, hwnd: int) -> None:
        try:
            if winapi.force_foreground(hwnd, timeout=0.4):
                input_sim.send_tap("esc", guard=lambda: winapi.get_foreground_window() == hwnd)
                time.sleep(0.2)
        except Exception:
            pass


def _read_new_png(before: dict[str, tuple[int, int]], watch: _WatchDir, started: float) -> str | None:
    """Busca un PNG nuevo o modificado tras iniciar la captura."""
    candidates: dict[str, tuple[int, int]] = {}
    for fp, sig in watch.snapshot().items():
        if before.get(fp) != sig and sig[1] > 500:
            candidates[fp] = sig
    if not candidates:
        return None
    # Esperar a que el archivo deje de crecer
    time.sleep(0.3)
    for fp, sig in candidates.items():
        try:
            st = os.stat(fp)
            if (st.st_mtime_ns, st.st_size) == sig and st.st_size > 500:
                return fp
        except OSError:
            pass
    return None


def capture_full_page_devtools(
    hwnd: int,
    pid: int,
    watch_dirs: list[str],
    window_title: str = "",
    log=None,
    per_query_timeout: float = 5.0,
) -> CaptureResult:
    """Captura la página completa de la pestaña activa usando las DevTools integradas."""
    flow = _Flow(hwnd, pid, log=log)
    flow.require_foreground()

    widgets_before = _render_widgets(hwnd)
    tops_before = {h for h, *_ in _top_windows(pid)}
    page_widget = None
    page_rect0 = None
    if widgets_before:
        # El widget de la página es el más grande (los de DevTools son contenedores)
        page_widget, page_rect0 = max(
            widgets_before, key=lambda it: (it[1][2] - it[1][0]) * (it[1][3] - it[1][1])
        )

    devtools_was_open = len(widgets_before) >= 2  # ¿el usuario ya las tenía abiertas?
    devtools_opened_by_us = not devtools_was_open
    watch = _WatchDir(paths=watch_dirs)
    before = watch.snapshot()
    before_names = watch.names()

    def wait_until_devtools_visible(base_count: int, timeout: float) -> bool:
        """Sondea hasta ver un widget de render nuevo (o una ventana nueva de DevTools)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            flow.wait(0.3)
            w = _render_widgets(hwnd)
            tops = {h for h, *_ in _top_windows(pid)}
            new_tops = [h for h in (tops - tops_before) if winapi.get_class_name(h) == "Chrome_WidgetWin_1"]
            if len(w) > base_count or new_tops:
                return True
        return False

    def open_devtools_and_menu(first_round: bool) -> None:
        """Deja las DevTools abiertas, cargadas y acopladas abajo, y abre el menú de comandos."""
        if first_round and devtools_was_open:
            # Ya estaban abiertas: Ctrl+Shift+C activa el modo inspección sin cerrarlas
            flow.combo("ctrl", "shift", "c")
            flow.wait(1.4)
            flow.log("devtools already open")
        else:
            base_count = len(_render_widgets(hwnd))
            opened = False
            for attempt in range(4):
                flow.combo("ctrl", "shift", "c")
                if wait_until_devtools_visible(base_count, 2.6 if attempt == 0 else 2.4):
                    opened = True
                    break
                flow.log("devtools not detected yet; retrying Ctrl+Shift+C (attempt %d)" % (attempt + 1))
            if not opened:
                raise DevToolsError(
                    tr("No se pudieron abrir las DevTools del navegador. Espera a que la página termine de cargar "
                    "e inténtalo de nuevo, o usa el modo captura."),
                    "devtools_open_failed",
                )
            flow.log("devtools opened (render widgets %d -> %d)" % (base_count, len(_render_widgets(hwnd))))
            # Margen para que la interfaz de DevTools termine de cargar antes de usar sus
            # atajos (recién creada, Ctrl+Shift+P aún no abre el menú de comandos).
            settle_until = time.monotonic() + 2.6
            while time.monotonic() < settle_until:
                flow.wait(0.25)

            # Si están acopladas a un lado, moverlas abajo para que la página ocupe todo el ancho
            if page_widget is not None and page_rect0 is not None:
                pr = dict(_render_widgets(hwnd)).get(page_widget)
                if pr:
                    w0 = max(1, page_rect0[2] - page_rect0[0])
                    h0 = max(1, page_rect0[3] - page_rect0[1])
                    rw = (pr[2] - pr[0]) / w0
                    rh = (pr[3] - pr[1]) / h0
                    flow.log("page widget ratio w=%.2f h=%.2f" % (rw, rh))
                    if rw < 0.85 and rh >= 0.85:
                        flow.combo("ctrl", "shift", "d")
                        flow.wait(0.9)
                        flow.log("docked bottom; widgets=%s" % (
                            [(r[2] - r[0], r[3] - r[1]) for _, r in _render_widgets(hwnd)],))

        # Menú de comandos de DevTools
        tops_before_cmd = {h for h, *_ in _top_windows(pid)}
        flow.combo("ctrl", "shift", "p")
        flow.wait(0.9)
        unexpected = flow.dialogs(tops_before_cmd)
        if unexpected:
            for d in unexpected:
                flow.escape_dialog(d)
            raise DevToolsError(
                tr("No se pudo abrir el menú de comandos de DevTools. Ciérralo e inténtalo de nuevo."),
                "devtools_menu_failed",
            )

    def close_devtools_toggle() -> None:
        """Cierra las DevTools (Ctrl+Shift+I alterna) para poder reabrirlas limpias."""
        base_count = len(_render_widgets(hwnd))
        flow.combo("ctrl", "shift", "i")
        deadline = time.monotonic() + 1.6
        while time.monotonic() < deadline:
            flow.wait(0.25)
            if len(_render_widgets(hwnd)) < base_count:
                return

    try:
        for idx, query in enumerate(query_candidates()):
            if idx == 0:
                open_devtools_and_menu(first_round=True)
            else:
                # El menú de comandos conserva el texto de la búsqueda anterior y no se puede
                # limpiar de forma fiable: cada consulta se prueba en DevTools recién abiertas.
                close_devtools_toggle()
                flow.wait(0.4)
                open_devtools_and_menu(first_round=False)
            flow.type(query)
            flow.wait(0.45, keep_guard=False)
            if not flow.guard():
                raise input_sim.InputAborted()
            flow.tap("enter")
            deadline = time.monotonic() + per_query_timeout
            in_flight_until: float | None = None  # si la descarga ya empezó, esperar a que termine
            found: str | None = None
            dialog_handled = False
            while time.monotonic() < (in_flight_until or deadline):
                time.sleep(0.25)
                # ¿Diálogo «Guardar como» del navegador?
                if not dialog_handled:
                    dlg = [h for h, *_ in _top_windows(pid) if winapi.get_class_name(h) == "#32770"]
                    if dlg and winapi.get_foreground_window() == dlg[0]:
                        try:
                            input_sim.send_tap("enter", guard=lambda h=dlg[0]: winapi.get_foreground_window() == h)
                        except Exception:
                            pass
                        dialog_handled = True
                        continue
                found = _read_new_png(before, watch, started=0.0)
                if found:
                    break
                if in_flight_until is None and watch.pending_download(before_names):
                    flow.log("download in progress; waiting for it to finish")
                    in_flight_until = time.monotonic() + 25.0
            if found:
                flow.log("captured via query %r -> %s" % (query, found))
                image = _load_and_remove(found)
                if image is not None:
                    return CaptureResult(image=image, width=image.width, height=image.height, method="devtools")  # type: ignore[call-arg]
        raise DevToolsError(
            tr("No se pudo completar la captura de la página. Prueba con el navegador en modo captura."),
            "devtools_command_failed",
        )
    except input_sim.InputAborted:
        raise DevToolsError(
            tr("La ventana del navegador perdió el foco durante la captura. No se envió ninguna tecla a otra aplicación."),
            "focus_lost",
        )
    finally:
        # Cerrar DevTools solo si las abrimos nosotros y el foco sigue en el navegador
        if devtools_opened_by_us and flow.guard():
            try:
                input_sim.send_combo("ctrl", "shift", "i", guard=flow.guard)
                time.sleep(0.35)
            except Exception:
                pass


def _load_and_remove(path: str) -> Image.Image | None:
    """Carga el PNG descargado por el navegador y borra el archivo temporal."""
    image: Image.Image | None = None
    for _ in range(12):
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            img = Image.open(io.BytesIO(raw))
            img.load()
            if img.mode == "RGBA":
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[-1])
                image = bg
            else:
                image = img.convert("RGB")
            break
        except Exception:
            time.sleep(0.2)
    if image is None:
        return None
    for _ in range(10):
        try:
            os.remove(path)
            break
        except OSError:
            time.sleep(0.2)
    return image
