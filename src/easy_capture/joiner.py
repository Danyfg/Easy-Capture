"""Unir varias capturas en una sola imagen, en columna o en fila."""
from __future__ import annotations

from PIL import Image

from .i18n import tr

MAX_SIDE = 32000  # por encima, muchos programas (y Qt) no abren la imagen
MAX_PIXELS = 160_000_000
BACKGROUNDS = {"white": ("Blanco", "#FFFFFF"), "black": ("Negro", "#000000"), "transparent": ("Transparente", "")}


class JoinError(Exception):
    """Mensaje pensado para enseñárselo al usuario."""


Rect = tuple[int, int, int, int]  # x, y, ancho, alto


def layout(sizes: list[tuple[int, int]], vertical: bool, gap: int = 0, same: bool = False) -> tuple[tuple[int, int], list[Rect]]:
    """Tamaño final y sitio de cada captura. Con `same`, todas se igualan a la más ancha (o alta)."""
    if not sizes:
        return (0, 0), []
    if not vertical:
        # La fila es la columna con los ejes cambiados
        (h, w), rects = layout([(b, a) for a, b in sizes], True, gap, same)
        return (w, h), [(y, x, rh, rw) for x, y, rw, rh in rects]
    width = max(w for w, _h in sizes)
    rects, y = [], 0
    for w, h in sizes:
        if same:
            w, h = width, max(1, round(h * width / w))
        rects.append(((width - w) // 2, y, w, h))
        y += h + gap
    return (width, y - gap), rects


def check(size: tuple[int, int]) -> str:
    """Motivo por el que ese tamaño no se puede guardar, o «»."""
    w, h = size
    if max(w, h) > MAX_SIDE or w * h > MAX_PIXELS:
        return tr("El resultado sería demasiado grande ({w} × {h} px). Quita alguna captura.", w=w, h=h)
    return ""


def join(paths: list[str], vertical: bool = True, gap: int = 0, same: bool = False, background: str = "white") -> Image.Image:
    sizes = []
    for path in paths:
        try:
            with Image.open(path) as image:
                sizes.append(image.size)
        except OSError as exc:
            raise JoinError(tr("No se pudo abrir «{path}».", path=path)) from exc
    size, rects = layout(sizes, vertical, gap, same)
    if len(paths) < 2:
        raise JoinError(tr("Elige al menos dos capturas."))
    if check(size):
        raise JoinError(check(size))
    color = BACKGROUNDS[background][1]
    out = Image.new("RGB", size, color) if color else Image.new("RGBA", size, (255, 255, 255, 0))
    for path, (x, y, w, h) in zip(paths, rects):
        try:
            with Image.open(path) as source:
                image = source.convert("RGBA")
        except OSError as exc:
            raise JoinError(tr("No se pudo abrir «{path}».", path=path)) from exc
        if image.size != (w, h):
            image = image.resize((w, h), Image.Resampling.LANCZOS)
        if out.mode == "RGBA":
            out.paste(image, (x, y))
        else:
            out.paste(image, (x, y), image)
    return out
