"""Captura de página completa desplazando la página y uniendo capturas de pantalla.

Método alternativo al modo captura (CDP) y a las DevTools: no abre ninguna
herramienta del navegador. Sube al principio de la página, toma capturas de la
zona visible, la desplaza hacia abajo con la rueda del ratón, espera a que se
detenga, mide cuánto se ha desplazado comparando las filas de las imágenes y va
pegando solo los trozos nuevos. Al terminar deja la página donde estaba.

Detalles:
- Las cabeceras fijas (sticky) se detectan y se incluyen una sola vez; las
  barras fijas de abajo (avisos de cookies, botones de chat...) se descartan.
- La barra de desplazamiento (franja derecha) no se incluye en la captura.
- Todo el teclado/ratón enviado está protegido por un guard de foco: si el
  navegador deja de estar en primer plano, se aborta y se devuelve el cursor y
  el desplazamiento a su sitio en la medida de lo posible.
- Limitaciones: el contenido que cambia solo (vídeos, animaciones, carga
  perezosa) puede producir pequeños defectos; una zona totalmente lisa (sin
  texto ni imágenes) no permite medir el desplazamiento exacto y se estima a
  partir de las muescas de la rueda.
"""
from __future__ import annotations

import ctypes
import time

from PIL import Image

from . import input_sim, screen_capture, winapi
from .cdp import MAX_DIMENSION, CaptureResult

SCROLLBAR_CSS = 17          # franja derecha que se descarta (barra de desplazamiento)
MAX_STEPS = 90              # como máximo ~90 pantallas
SETTLE_TIMEOUT = 2.2        # s máximos esperando a que la página deje de moverse
SETTLE_POLLS = 3            # sondeos seguidos iguales = la página está quieta
POLL_INTERVAL = 0.07        # s entre sondeos
STEP_RATIO = 0.70           # fracción de la altura visible que se avanza por paso
FIRST_NOTCHES = 4           # muescas del primer desplazamiento (luego se ajusta)
DEFAULT_NOTCH_PX = 100.0    # píxeles CSS por muesca de rueda en Chrome/Edge



class ScrollStitchError(RuntimeError):
    """No se pudo completar la captura por desplazamiento."""

    def __init__(self, message: str, code: str = "scroll_failed"):
        super().__init__(message)
        self.code = code


# --- Utilidades de imagen ----------------------------------------------------
def _row_sigs(img: Image.Image) -> tuple[list[bytes], list[bool]]:
    """Firma de cada fila (bytes RGB) y si la fila tiene contenido (no es de un color liso)."""
    w, h = img.size
    stride = w * 3
    raw = img.tobytes()
    sigs: list[bytes] = []
    info: list[bool] = []
    for y in range(h):
        row = raw[y * stride:(y + 1) * stride]
        sigs.append(row)
        info.append(bool(row) and row != row[:3] * w)
    return sigs, info


def _content_rows(img: Image.Image, top: int, bottom: int) -> tuple[list[bytes], list[bool]]:
    """Firmas de las filas de la zona de contenido [top, height - bottom)."""
    if top or bottom:
        img = img.crop((0, top, img.width, max(top + 1, img.height - bottom)))
    return _row_sigs(img)


def _index_rows(sigs: list[bytes], info: list[bool]) -> dict[bytes, list[int]]:
    index: dict[bytes, list[int]] = {}
    for y, sig in enumerate(sigs):
        if info[y]:
            index.setdefault(sig, []).append(y)
    return index


def _vote(index: dict[bytes, list[int]], sigs: list[bytes], info: list[bool], d_min: int, d_max: int) -> dict[int, int]:
    """Cuenta, para cada desplazamiento, cuántas filas con contenido coinciden."""
    votes: dict[int, int] = {}
    for k, sig in enumerate(sigs):
        if not info[k]:
            continue
        ys = index.get(sig)
        if not ys or len(ys) > 12:
            continue
        for y in ys:
            d = y - k
            if d_min <= d <= d_max:
                votes[d] = votes.get(d, 0) + 1
    return votes


def _best_vote(votes: dict[int, int]) -> tuple[int, int]:
    best_d, best_v = 0, 0
    for d, v in votes.items():
        if v > best_v:
            best_d, best_v = d, v
        elif v == best_v and v > 0 and d < best_d:
            best_d, best_v = d, v
    return best_d, best_v


def _overlap_stats(
    sigs_a: list[bytes], info_a: list[bool], sigs_b: list[bytes], info_b: list[bool], d: int
) -> tuple[int, int]:
    """(filas con contenido solapadas, filas coincidentes) para cur[k] == prev[k + d]."""
    n = len(sigs_a)
    inf = 0
    matched = 0
    k0 = max(0, -d)
    k1 = min(len(sigs_b), n - d)
    for k in range(k0, k1):
        if info_b[k] and info_a[k + d]:
            inf += 1
            if sigs_b[k] == sigs_a[k + d]:
                matched += 1
    return inf, matched


def _match_rows(prev: Image.Image, cur: Image.Image, top: int, bottom: int) -> int | None:
    """Desplazamiento en px físicos entre dos capturas: la fila k de cur es la k+d de prev.

    Devuelve 0 si son idénticas y None si no se puede medir (zona casi lisa).
    """
    if prev.size != cur.size:
        return None
    if prev == cur:
        return 0
    sa, ia = _content_rows(prev, top, bottom)
    sb, ib = _content_rows(cur, top, bottom)
    n = len(sa)
    if n < 8:
        return None
    index = _index_rows(sa, ia)
    votes = _vote(index, sb, ib, 1, n - 2)
    if not votes:
        return None
    d, matched = _best_vote(votes)
    if d <= 0 or matched < 4:
        return None
    inf, m2 = _overlap_stats(sa, ia, sb, ib, d)
    matched = max(matched, m2)
    if inf >= 8 and matched < 0.25 * inf:
        return None
    return d


def _estimate_shift(prev: Image.Image, cur: Image.Image, top: int, bottom: int) -> int | None:
    distance = _match_rows(prev, cur, top, bottom)
    if distance is not None:
        return distance
    # Los botones flotantes y barras laterales pueden tapar parte de las filas.
    votes = {}
    for i in range(3):
        box = (prev.width * i // 3, 0, prev.width * (i + 1) // 3, prev.height)
        shift = _match_rows(prev.crop(box), cur.crop(box), top, bottom)
        if shift:
            votes[shift] = votes.get(shift, 0) + 1
    return max(votes, key=votes.get, default=None)


def _detect_fixed_bands(a: Image.Image, b: Image.Image, d: int) -> tuple[int, int]:
    """Detecta (banda fija superior, banda fija inferior) entre dos capturas separadas d px.

    - Superior: filas del principio de `b` que no son contenido desplazado de `a`
      (p. ej. una cabecera «sticky» pegada arriba).
    - Inferior: sufijo de filas que siguen en la misma posición en ambas capturas
      y tienen contenido (p. ej. aviso de cookies o botón de chat flotante).
    """
    h = a.height
    if d <= 0 or d >= h - 2:
        return 0, 0
    sa, _ = _row_sigs(a)
    sb, ib = _row_sigs(b)
    top = 0
    limit_top = int(h * 0.35)
    while top < limit_top and top < h - d and sb[top] != sa[d + top]:
        top += 1
    bottom = 0
    limit_bottom = int(h * 0.30)
    while bottom < limit_bottom and sb[h - 1 - bottom] == sa[h - 1 - bottom]:
        bottom += 1
    if bottom and not any(ib[h - bottom:h]):
        bottom = 0  # sólo filas lisas: es el fondo de la página, no una barra fija
    return top, bottom


# --- Localización de la zona de página ------------------------------------------
def _document_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Busca el documento web visible por accesibilidad, sin recorrer su contenido."""
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            root = auto.ControlFromHandle(hwnd)
            bounds = root.BoundingRectangle
            stack = [(root, 0)]
            candidates = []
            for _ in range(600):
                if not stack:
                    break
                node, depth = stack.pop()
                try:
                    if node.ControlTypeName == "DocumentControl":
                        rect = node.BoundingRectangle
                        if (not node.IsOffscreen and rect.left >= bounds.left and rect.top >= bounds.top
                                and rect.right <= bounds.right and rect.bottom <= bounds.bottom
                                and rect.right - rect.left >= 160 and rect.bottom - rect.top >= 100):
                            candidates.append((rect.left, rect.top, rect.right, rect.bottom))
                    elif depth < 24:
                        stack.extend((child, depth + 1) for child in node.GetChildren())
                except Exception:
                    continue
            return max(candidates, key=lambda rc: (rc[2] - rc[0]) * (rc[3] - rc[1]), default=None)
    except Exception:
        return None


def _find_viewport(hwnd: int) -> tuple[int, int, int, int] | None:
    """Rectángulo (físico, pantalla) de la zona de página del navegador."""
    try:
        import win32gui
    except Exception:
        return None
    found: list[tuple[int, int, int, int]] = []

    def _cb(h, _):
        try:
            # El widget de la página no lleva el estilo WS_VISIBLE (Chrome lo pinta él mismo),
            # así que no se filtra por IsWindowVisible: basta con que tenga tamaño.
            if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND":
                rc = win32gui.GetWindowRect(h)
                if rc[2] - rc[0] > 0 and rc[3] - rc[1] > 0:
                    found.append(rc)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumChildWindows(hwnd, _cb, None)
    except Exception:
        pass
    if not found:
        document = _document_rect(hwnd)
        if not document:
            return None
        found.append(document)
    # Si hay varias vistas (p. ej. DevTools acopladas), la página es la más grande
    l, t, r, b = max(found, key=lambda rc: max(0, rc[2] - rc[0]) * max(0, rc[3] - rc[1]))
    vx, vy, vw, vh = winapi.virtual_screen_rect()
    if l < vx or t < vy or r > vx + vw or b > vy + vh:
        return None
    if r - l < 160 or b - t < 100:
        return None
    return (l, t, r, b)


def _window_scale(hwnd: int) -> float:
    try:
        dpi = int(ctypes.windll.user32.GetDpiForWindow(hwnd))
        if dpi > 0:
            return max(1.0, dpi / 96.0)
    except Exception:
        pass
    return 1.0


# --- Captura ---------------------------------------------------------------------
def capture_full_page_scroll(
    hwnd: int,
    pid: int,
    log=None,
    max_height: int = MAX_DIMENSION,
) -> CaptureResult:
    """Captura la página completa de la ventana del navegador desplazándola y uniendo capturas."""
    log = log or (lambda *_: None)

    window_rect = winapi.get_window_rect(hwnd)
    viewport = _find_viewport(hwnd)
    if not viewport:
        raise ScrollStitchError("No se detectó el área de la web. Maximiza el navegador y deja la pestaña delante.", "no_viewport")
    l, t, r, b = viewport
    scale = _window_scale(hwnd)
    center = ((l + r) // 2, (t + b) // 2)
    original_cursor = winapi.get_cursor_pos()
    title = winapi.get_window_title(hwnd)

    def focused() -> bool:
        return (winapi.get_foreground_window() == hwnd
                and winapi.get_window_pid(hwnd) == pid
                and winapi.get_window_title(hwnd) == title)

    def modifiers() -> bool:
        return any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000
                   for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def guard() -> bool:
        return (focused() and not modifiers() and winapi.get_cursor_pos() == center
                and winapi.window_pid_at_point(*center)[0] == hwnd
                and winapi.get_window_rect(hwnd) == window_rect)

    def grab() -> Image.Image:
        if not guard():
            raise input_sim.InputAborted()
        img = screen_capture.capture_region(l, t, r - round(SCROLLBAR_CSS * scale), b)
        if not guard():
            raise input_sim.InputAborted()
        return img

    def stationary(a: Image.Image, b: Image.Image) -> bool:
        # Un cursor de texto o un vídeo pequeño pueden seguir cambiando.
        if a == b:
            return True
        rows_a, useful = _row_sigs(a)
        rows_b, _ = _row_sigs(b)
        indices = [i for i in range(top, a.height - bottom) if useful[i]]
        return len(indices) >= 20 and sum(rows_a[i] == rows_b[i] for i in indices) >= 0.95 * len(indices)

    def move(base: Image.Image, count: int) -> Image.Image:
        input_sim.scroll_wheel(count, guard=guard)
        deadline = time.monotonic() + SETTLE_TIMEOUT
        time.sleep(0.10)
        previous = base
        stable = 0
        while True:
            time.sleep(POLL_INTERVAL)
            current = grab()
            stable = stable + 1 if stationary(previous, current) else 0
            if stable >= SETTLE_POLLS or time.monotonic() >= deadline:
                return current
            previous = current

    # Esperar a que se suelte Ctrl+Alt+F para no modificar el zoom.
    deadline = time.monotonic() + 2
    while modifiers() and time.monotonic() < deadline and focused():
        time.sleep(0.04)
    if not focused() or modifiers():
        raise ScrollStitchError("Suelta el atajo y deja el navegador en primer plano.", "not_foreground")

    pixels_per_tick = DEFAULT_NOTCH_PX * scale
    initial_step = max(1, min(FIRST_NOTCHES, int((b - t) * 0.5 / pixels_per_tick)))
    top = bottom = 0
    truncated = False
    parts = []
    # Distancia recorrida desde la vista original, en píxeles físicos.
    offset = 0
    calibrated = False
    started_at_top = False
    try:
        input_sim.set_cursor_pos(*center)
        time.sleep(0.10)
        view = grab()
        width, height = view.size
        # Usar solo la rueda evita enviar Ctrl+Inicio a un formulario con foco.
        for step in range(MAX_STEPS):
            above = move(view, initial_step)
            if stationary(above, view):
                started_at_top = step == 0
                break
            distance = _estimate_shift(above, view, 0, 0)
            if distance is None:
                if step == 0:
                    raise ScrollStitchError("No se pudo identificar el inicio. Inténtalo con la página quieta y el navegador maximizado.")
                distance = round(initial_step * pixels_per_tick)
            elif step == 0 and distance >= initial_step * pixels_per_tick * 0.5:
                pixels_per_tick = distance / initial_step
            offset -= distance
            view = above
        else:
            raise ScrollStitchError("No se encontró el inicio de la página. Inténtalo con la página quieta y el navegador maximizado.")

        total = height
        estimated_last = False
        count = initial_step
        for step in range(MAX_STEPS):
            if total > max_height:
                truncated = True
                break
            below = move(view, -count)
            if stationary(below, view):
                break
            distance = _estimate_shift(view, below, top, bottom)
            estimated = distance is None
            if distance is None:
                if not calibrated:
                    raise ScrollStitchError("No se pudieron alinear las imágenes. Inténtalo con la página quieta y el navegador maximizado.")
                distance = round(count * pixels_per_tick)
                if step >= 2 and estimated_last:
                    raise ScrollStitchError("No se pudieron alinear las imágenes. Inténtalo con la página quieta y el navegador maximizado.")
                log(f"scroll: desplazamiento estimado de {distance} px")
            elif not calibrated:
                top, bottom = _detect_fixed_bands(view, below, distance)
                pixels_per_tick = distance / count
                calibrated = True
                total -= bottom
            estimated_last = estimated
            offset += distance
            usable = height - top - bottom
            if distance >= usable:
                raise ScrollStitchError("El desplazamiento es demasiado grande. Inténtalo con la página quieta y el navegador maximizado.")
            if not parts:
                parts.append(view.crop((0, 0, width, height - bottom)))
            end = height - bottom
            parts.append(below.crop((0, end - distance, width, end)))
            total += distance
            view = below
            log(f"scroll: paso {step + 1}, avance {distance}, alto {total}")
            count = max(1, min(12, int(STEP_RATIO * usable / max(1, pixels_per_tick))))
        else:
            truncated = True
        if not parts:
            parts.append(view)
    except input_sim.InputAborted as exc:
        raise ScrollStitchError("Captura cancelada al cambiar de ventana, pestaña o posición del ratón.",
                                "focus_lost") from exc
    finally:
        try:
            if guard() and offset:
                # Una última muesca parcial puede dejar un pequeño desfase.
                ticks = round(abs(offset) / max(1, pixels_per_tick))
                if started_at_top:
                    ticks += 2
                if ticks:
                    input_sim.scroll_wheel(min(ticks, MAX_STEPS * 12) * (1 if offset > 0 else -1),
                                           guard=guard, pause=0.005)
                    time.sleep(0.25)
        except (input_sim.InputAborted, OSError) as exc:
            log(f"scroll: no se pudo restaurar la posición: {exc}")
        finally:
            if winapi.get_cursor_pos() == center:
                input_sim.set_cursor_pos(*original_cursor)

    output = Image.new("RGB", (width, min(total, max_height)))
    y = 0
    for part in parts:
        output.paste(part, (0, y))
        y += part.height
    return CaptureResult(image=output, width=width, height=output.height,
                         truncated=truncated or total > max_height, method="scroll")
