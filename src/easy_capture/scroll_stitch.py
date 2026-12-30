"""Captura de una página o documento completo desplazándolo y uniendo capturas de pantalla.

Método alternativo al modo captura (CDP) y a las DevTools: no abre ninguna
herramienta del navegador. Sube al principio de la página, toma capturas de la
zona visible, la desplaza hacia abajo con la rueda del ratón, espera a que se
detenga, mide cuánto se ha desplazado comparando las filas de las imágenes y va
pegando solo los trozos nuevos. Al terminar deja la página donde estaba.

Detalles:
- Las cabeceras fijas (sticky) se detectan y se incluyen una sola vez; las
  barras fijas de abajo (avisos de cookies, botones de chat...) se descartan.
- La barra de desplazamiento (franja derecha) no se incluye en la captura.
- En los navegadores se conoce la zona de la página. En las demás aplicaciones
  (`any_app`) se averigua con un giro de rueda de prueba (ver scroll_area).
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

from PIL import Image, ImageChops

from . import input_sim, screen_capture, winapi
from .cdp import MAX_DIMENSION, CaptureResult
from .i18n import tr

SCROLLBAR_CSS = 17          # franja derecha que se descarta (barra de desplazamiento)
MAX_STEPS = 90              # como máximo ~90 pantallas
SETTLE_TIMEOUT = 2.2        # s máximos esperando a que la página deje de moverse
SETTLE_POLLS = 3            # sondeos seguidos iguales = la página está quieta
POLL_INTERVAL = 0.07        # s entre sondeos
STEP_RATIO = 0.70           # fracción de la altura visible que se avanza por paso
FIRST_NOTCHES = 4           # muescas del primer desplazamiento (luego se ajusta)
DEFAULT_NOTCH_PX = 100.0    # píxeles CSS por muesca de rueda en Chrome/Edge
PROBE_NOTCHES = (3, 1)      # muescas de prueba para averiguar qué se desplaza
CLIMBS, CLIMB_NOTCHES = 5, 6  # si no hay nada escrito a la vista, cuántas veces y cuánto se sube
MAX_BLANK_STEPS = 6         # pasos seguidos sin nada escrito antes de dar por terminado el documento
DOCUMENT_HEIGHT = 30000     # alto máximo de un documento (Qt no admite más de 32767)
DOCUMENT_PIXELS = 60_000_000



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


def _is_blank(img: Image.Image) -> bool:
    """¿Todas las filas son iguales? (hueco de una página, con o sin sus bordes laterales)"""
    sigs, _ = _row_sigs(img)
    return all(sig == sigs[0] for sig in sigs)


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


def _measure_shift(prev: Image.Image, cur: Image.Image, bottom: int, expected: int) -> int | None:
    """Como `_estimate_shift`, pero para una zona donde se mueve todo: exige que encaje entera.

    `expected`: lo que debería haberse movido según la rueda. Basta con que encaje si hay
    algo reconocible, como el borde de una página."""
    if prev.size != cur.size:
        return None
    sa, ia = _content_rows(prev, 0, bottom)
    sb, ib = _content_rows(cur, 0, bottom)
    n = len(sa)
    votes = _vote(_index_rows(sa, ia), sb, ib, 1, n - 2)
    likely = sorted(votes, key=votes.get, reverse=True)[:5]
    near = [d for d in (expected, expected - 1, expected + 1) if 0 < d < n - 8]
    for d in likely + near:
        same = [row for row, old in zip(sb, sa[d:]) if row == old]
        if len(same) >= 0.95 * (n - d) and len(set(same)) >= (2 if d in near else 8):
            return d
    return None


def _unsure_rows(prev: Image.Image, cur: Image.Image, d: int, bottom: int) -> int:
    """De las `bottom` filas finales, cuántas siguen sin verse desplazarse con el resto."""
    old, new = (_content_rows(img, img.height - bottom - d, 0)[0] for img in (prev, cur))
    for y in range(len(old) - 1, d - 1, -1):
        if old[y] != new[y] and old[y] == new[y - d]:
            return len(old) - 1 - y
    return bottom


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


def _on_screen(rect: tuple[int, int, int, int] | None) -> tuple[int, int, int, int] | None:
    """Parte de la ventana que se ve en las pantallas."""
    if not rect:
        return None
    vx, vy, vw, vh = winapi.virtual_screen_rect()
    l, t, r, b = max(rect[0], vx), max(rect[1], vy), min(rect[2], vx + vw), min(rect[3], vy + vh)
    return (l, t, r, b) if r - l >= 160 and b - t >= 140 else None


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
    *, any_app: bool = False,
) -> CaptureResult:
    """Captura todo el contenido de la ventana desplazándolo y uniendo capturas.

    `any_app`: no es una página web; hay que averiguar qué parte de la ventana se desplaza."""
    from . import scroll_area

    log = log or (lambda *_: None)
    window_rect = winapi.get_window_rect(hwnd)
    if any_app:
        viewport = _on_screen(window_rect)
        name, where = tr("la ventana"), tr("la ventana maximizada")
    else:
        viewport = _find_viewport(hwnd)
        name, where = tr("el navegador"), tr("el navegador maximizado")
    if not viewport and any_app:
        raise ScrollStitchError(tr("La ventana tiene que verse en la pantalla."), "no_viewport")
    if not viewport:
        raise ScrollStitchError(tr("No se detectó el área de la web. Maximiza el navegador y deja la pestaña delante."), "no_viewport")
    l, t, r, b = viewport
    scale = _window_scale(hwnd)
    center = ((l + r) // 2, (t + b) // 2)
    original_cursor = winapi.get_cursor_pos()
    title = winapi.get_window_title(hwnd)
    strip = 0 if any_app else round(SCROLLBAR_CSS * scale)
    area = None
    # Muchas aplicaciones muestran la barra un momento, encima del contenido
    floating = round(SCROLLBAR_CSS * scale)

    def focused() -> bool:
        return (winapi.get_foreground_window() == hwnd
                and winapi.get_window_pid(hwnd) == pid
                # El título de otras aplicaciones puede cambiar solo («Guardado», mensajes sin leer...)
                and (any_app or winapi.get_window_title(hwnd) == title))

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
        img = screen_capture.capture_region(l, t, r - strip, b)
        if not guard():
            raise input_sim.InputAborted()
        return img

    def body(img: Image.Image) -> Image.Image:
        """Sin la franja donde puede asomar una barra de desplazamiento flotante."""
        return img.crop((0, 0, img.width - floating, img.height))

    def blank(img: Image.Image) -> bool:
        return _is_blank(img.crop((0, 0, img.width - floating, img.height - bottom)))

    def stationary(a: Image.Image, b: Image.Image) -> bool:
        # Un cursor de texto o un vídeo pequeño pueden seguir cambiando.
        if a == b:
            return True
        if any_app:
            if area:
                a, b = (body(im).crop((0, 0, im.width - floating, im.height - floating)) for im in (a, b))
            # En una página casi vacía, una sola línea que se va ya es movimiento: solo se perdona el cursor
            box = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()
            return box is None or box[2] - box[0] <= 4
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

    def drop(rows: int) -> None:
        """Quita las últimas filas de lo ya unido."""
        while rows and parts:
            last = parts.pop()
            if last.height > rows:
                parts.append(last.crop((0, 0, last.width, last.height - rows)))
            rows -= min(rows, last.height)

    def find_area() -> int:
        """Localiza la zona que se desplaza y ajusta `l, t, r, b`. Devuelve lo que se ha movido."""
        nonlocal area, center, pixels_per_tick, l, t, r, b
        points = [((l + r) // 2, t + (b - t) * 11 // 20)]
        if l < original_cursor[0] < r and t < original_cursor[1] < b:
            points.append(original_cursor)  # quizá se dejó el ratón sobre el panel que interesa
        for point in points:
            center = point
            input_sim.set_cursor_pos(*center)
            time.sleep(0.15)
            changed = False
            climbed = 0
            # Hacia abajo y, por si ya está al final, hacia arriba
            for trial, notches, direction in [
                    (n, m, way) for n in range(1 + CLIMBS) for m in PROBE_NOTCHES for way in (-1, 1)]:
                if not changed and (trial or notches != PROBE_NOTCHES[0]):
                    break  # no se mueve nada: no hace falta seguir probando
                if trial and notches == PROBE_NOTCHES[0] and direction < 0:
                    # Se mueve, pero lo que se ve está casi en blanco (el final de una hoja): más arriba habrá texto
                    changed = False
                    move(grab(), CLIMB_NOTCHES)
                    climbed += CLIMB_NOTCHES
                before = grab()
                after = move(before, direction * notches)
                changed = changed or before != after
                pair = (before, after) if direction < 0 else (after, before)
                area = scroll_area.find_scroll_area(*pair)
                if area:
                    pixels_per_tick = area.distance / notches
                    l, t, r, b = l + area.left, t + area.top, l + area.right, t + area.limit
                    log(f"scroll: zona {(l, t, r, b)}, avance {area.distance}")
                    return -direction * area.distance - round(climbed * pixels_per_tick)
        raise ScrollStitchError(tr("No se ha encontrado nada que desplazar en la ventana."), "no_scroll")

    # Esperar a que se suelte Ctrl+Alt+F para no modificar el zoom.
    deadline = time.monotonic() + 2
    while modifiers() and time.monotonic() < deadline and focused():
        time.sleep(0.04)
    if not focused() or modifiers():
        raise ScrollStitchError(tr("Suelta el atajo y deja {name} en primer plano.", name=name), "not_foreground")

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
        if any_app:
            offset = find_area()
            bottom = max(floating, area.limit - area.bottom)
            initial_step = max(1, min(12, int(STEP_RATIO * (area.bottom - area.top) / pixels_per_tick)))
            calibrated = True
            max_height = min(DOCUMENT_HEIGHT, DOCUMENT_PIXELS // (r - l))
        view = grab()
        width, height = view.size
        blank_rows = view.crop((0, height - bottom, width, height)) if bottom else None
        blanks = stops = 0
        # Usar solo la rueda evita enviar Ctrl+Inicio a un formulario con foco.
        for step in range(MAX_STEPS):
            above = move(view, initial_step)
            if stationary(above, view):
                if any_app and blanks < MAX_BLANK_STEPS and blank(view):
                    blanks += 1
                    offset -= round(initial_step * pixels_per_tick)
                    continue
                if any_app and stops == 0:
                    stops += 1  # puede que solo haya tardado en responder: se comprueba otra vez
                    continue
                offset += blanks * round(initial_step * pixels_per_tick)
                started_at_top = step == stops
                break
            blanks = stops = 0
            expected = round(initial_step * pixels_per_tick)
            distance = _measure_shift(body(above), body(view), bottom, expected) if any_app else _estimate_shift(above, view, 0, 0)
            if distance is None:
                if step == 0 and not any_app:
                    raise ScrollStitchError(tr("No se pudo identificar el inicio. Inténtalo con la página quieta y {where}.", where=where))
                distance = round(initial_step * pixels_per_tick)
            elif step == 0 and not any_app and distance >= initial_step * pixels_per_tick * 0.5:
                pixels_per_tick = distance / initial_step
            offset -= distance
            view = above
        else:
            raise ScrollStitchError(tr("No se encontró el inicio. Acércate al principio e inténtalo con la página quieta y {where}.", where=where))

        total = height - bottom
        estimated_last = False
        blanks = stops = 0
        count = initial_step
        for step in range(MAX_STEPS * (2 if any_app else 1)):  # puede repetir algún paso
            if total > max_height:
                truncated = True
                break
            below = move(view, -count)
            if stationary(below, view):
                # Una página casi vacía puede ocupar toda la vista: se sigue un poco por si hay más
                if any_app and blanks < MAX_BLANK_STEPS and blank(view):
                    blanks += 1
                    continue
                if any_app and stops == 0:
                    stops += 1
                    continue
                break
            stops = 0
            if blanks:
                gap = blanks * round(count * pixels_per_tick)
                if not parts:
                    parts.append(view.crop((0, 0, width, height - bottom)))
                parts.append(view.crop((0, 0, width, 1)).resize((width, gap)))
                total += gap
                offset += gap
                blanks = 0
            if any_app:
                expected = round(count * pixels_per_tick)
                distance = _measure_shift(body(view), body(below), bottom, expected)
                # Con una sola muesca, si no hay nada que comparar es que lo que queda está vacío
                if distance is None and (blank(view) or count == 1):
                    distance = min(expected, height - bottom - 1)
            else:
                distance = _estimate_shift(view, below, top, bottom)
            estimated = distance is None
            if estimated and any_app:
                # Lo que tienen en común está casi vacío: se vuelve atrás y se repite con un paso menor
                for _ in range(3):  # la aplicación puede no atender un giro
                    back = move(below, count)
                    if not stationary(back, below):
                        break
                excess = 0 if stationary(back, view) else _measure_shift(body(back), body(view), bottom, 0)
                if excess is not None:
                    drop(excess)
                    total -= excess
                    offset -= excess
                    view, count = back, max(1, count // 3)
                    continue
                raise ScrollStitchError(tr("No se pudieron alinear las imágenes. Inténtalo con la página quieta y {where}.", where=where))
            if distance is None:
                if not calibrated:
                    raise ScrollStitchError(tr("No se pudieron alinear las imágenes. Inténtalo con la página quieta y {where}.", where=where))
                distance = round(count * pixels_per_tick)
                if step >= 2 and estimated_last:
                    raise ScrollStitchError(tr("No se pudieron alinear las imágenes. Inténtalo con la página quieta y {where}.", where=where))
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
                raise ScrollStitchError(tr("El desplazamiento es demasiado grande. Inténtalo con la página quieta y {where}.", where=where))
            if not parts:
                parts.append(view.crop((0, 0, width, height - bottom)))
            end = height - bottom
            if bottom and any_app and not estimated and distance < height - bottom:
                bottom = max(floating, _unsure_rows(body(view), body(below), distance, bottom))
            parts.append(below.crop((0, end - distance, width, height - bottom)))
            total += parts[-1].height
            view = below
            log(f"scroll: paso {step + 1}, avance {distance}, alto {total}")
            count = max(1, min(12, int(STEP_RATIO * usable / max(1, pixels_per_tick))))
        else:
            truncated = True
        if not parts:
            parts.append(view)
            total = height
        elif blank_rows and bottom and not truncated:
            # El final del documento puede ocupar también la franja de abajo
            for _ in range(10):  # a que se esconda la barra flotante
                time.sleep(0.15)
                view = grab()
            tail = view.crop((0, height - bottom, width, height))
            blank_rows = blank_rows.crop((0, blank_rows.height - bottom, width, blank_rows.height))
            written = ImageChops.difference(tail.convert("RGB"), blank_rows.convert("RGB")).getbbox()
            if written:
                parts.append(tail.crop((0, 0, width, written[3])))
                total += written[3]
    except input_sim.InputAborted as exc:
        raise ScrollStitchError(tr("Captura cancelada al cambiar de ventana, pestaña o posición del ratón."),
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

    if any_app and area and width > 8 * floating:
        # Al borde derecho solo hay margen: se quita, por si salió la barra flotante
        edge = view.crop((width - 2 * floating, 0, width - floating, height - bottom))
        if all(sig == sig[:3] * floating for sig in _row_sigs(edge)[0]):
            width -= floating
    output = Image.new("RGB", (width, min(total, max_height)))
    y = 0
    for part in parts:
        output.paste(part, (0, y))
        y += part.height
    return CaptureResult(image=output, width=width, height=output.height,
                         truncated=truncated or total > max_height, method="scroll")
