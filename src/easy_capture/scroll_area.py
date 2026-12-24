"""Averigua qué parte de una ventana se desplaza, comparando dos imágenes de ella.

Sirve para cualquier aplicación (Word, lectores de PDF, chats...) porque no
depende de cómo esté hecha: la zona buscada es la que, tras girar la rueda,
aparece igual pero más arriba. Los menús, reglas y barras no cumplen eso, y un
número de página o la propia barra de desplazamiento cambian, pero no se mueven
con el contenido.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from PIL import Image, ImageChops

from .scroll_stitch import _index_rows, _row_sigs, _vote

_CELL = 16
_JOIN_X, _JOIN_Y = 5, 16  # huecos (en celdas) que puede haber dentro de un documento
_MIN_W, _MIN_H = 120, 100


@dataclass
class ScrollArea:
    left: int
    top: int
    right: int
    bottom: int  # hasta aquí es seguro que se desplaza
    limit: int  # hasta aquí está vacío: puede ser parte del documento o no
    distance: int  # píxeles que se desplazó


def _differs(a: Image.Image, b: Image.Image) -> Image.Image:
    """Máscara (255) de los píxeles distintos."""
    red, green, blue = ImageChops.difference(a, b).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda v: 255 if v else 0)


def _distances(before: Image.Image, after: Image.Image) -> list[int]:
    """Desplazamientos más probables, midiendo por franjas: al lado puede haber otros paneles."""
    votes: Counter[int] = Counter()
    w, h = before.size
    for i in range(8):
        box = (w * i // 8, 0, w * (i + 1) // 8, h)
        sigs_a, info_a = _row_sigs(before.crop(box))
        sigs_b, info_b = _row_sigs(after.crop(box))
        votes.update(_vote(_index_rows(sigs_a, info_a), sigs_b, info_b, 1, h * 9 // 10))
    return [d for d, n in votes.most_common(4) if n >= 12]


def _largest_group(cells: set[tuple[int, int]]) -> set[tuple[int, int]]:
    best: set[tuple[int, int]] = set()
    left = set(cells)
    while left:
        start = left.pop()
        group, stack = {start}, [start]
        while stack:
            cx, cy = stack.pop()
            near = [(x, y) for x in range(cx - _JOIN_X, cx + _JOIN_X + 1) for y in range(cy - _JOIN_Y, cy + _JOIN_Y + 1)
                    if (x, y) in left]
            left.difference_update(near)
            group.update(near)
            stack.extend(near)
        if len(group) > len(best):
            best = group
    return best


def _trim(changed: Image.Image, moved: Image.Image) -> tuple[int, int]:
    """Quita por arriba y por abajo las filas que han cambiado sin moverse con el resto."""
    h = changed.height
    a = changed.convert("F").resize((1, h), Image.Resampling.BOX).getdata()
    b = moved.convert("F").resize((1, h), Image.Resampling.BOX).getdata()
    bad = [y for y in range(h) if b[y] < 0.9 * a[y]]
    edge = min(2 * _CELL, h // 2)  # solo el borde: dentro puede haber un cursor o una animación
    return (max((y + 1 for y in bad if y < edge), default=0),
            min((y for y in bad if y >= h - edge), default=h))


def _moved(before: Image.Image, after: Image.Image, d: int) -> tuple[int, int, int, int] | None:
    """Rectángulo de lo que se ha movido exactamente `d` píxeles hacia arriba."""
    w, h = before.size
    changed = _differs(before, after)
    # Lo que se ve ahora estaba antes más abajo; lo que se veía antes está ahora más arriba
    up = Image.new("RGB", (w, h))
    up.paste(before.crop((0, d, w, h)), (0, 0))
    down = Image.new("RGB", (w, h))
    down.paste(after.crop((0, 0, w, h - d)), (0, d))
    came, went = _differs(after, up), _differs(before, down)
    came.paste(255, (0, h - d, w, h))
    went.paste(255, (0, 0, w, d))
    # Un hueco liso encaja en cualquier parte: solo cuentan las celdas donde se ha movido algo
    # dibujado, es decir, un borde que encaja por sus dos lados
    drawn = []
    for im, wrong in ((after, came), (before, went)):
        edges = ImageChops.darker(changed, _differs(im, ImageChops.offset(im, 0, 1)))
        drawn.append(ImageChops.subtract(edges, ImageChops.lighter(wrong, ImageChops.offset(wrong, 0, 1))))
    came = ImageChops.subtract(changed, came)
    went = ImageChops.subtract(changed, went)
    total, a, b, ink_a, ink_b = (im.reduce(_CELL).tobytes() for im in (changed, came, went, *drawn))
    cols = -(-w // _CELL)
    cells = {(i % cols, i // cols) for i, t in enumerate(total)
             if t >= 2 and (ink_a[i] and a[i] >= 0.9 * t or ink_b[i] and b[i] >= 0.9 * t)}
    group = _largest_group(cells)
    if not group:
        return None
    xs, ys = [c[0] for c in group], [c[1] for c in group]
    box = (min(xs) * _CELL, min(ys) * _CELL, min(w, (max(xs) + 1) * _CELL), min(h, (max(ys) + 1) * _CELL))
    moved = ImageChops.lighter(came, went)
    first, last = _trim(changed.crop(box), moved.crop(box))
    if first >= last:
        return None
    box = (box[0], box[1] + first, box[2], box[1] + last)
    turned = Image.Transpose.ROTATE_270  # la izquierda pasa a ser la parte de arriba
    first, last = _trim(changed.crop(box).transpose(turned), moved.crop(box).transpose(turned))
    box = (box[0] + first, box[1], box[0] + last, box[3])
    inner = moved.crop(box).getbbox() if box[2] > box[0] else None
    if inner is None:
        return None
    return box[0] + inner[0], box[1] + inner[1], box[0] + inner[2], box[1] + inner[3]


def find_scroll_area(before: Image.Image, after: Image.Image) -> ScrollArea | None:
    """Zona que se desplaza, o None. `after` es la ventana tras bajar un poco."""
    if before.size != after.size or before == after:
        return None
    best, distance = None, 0
    for d in _distances(before, after):
        box = _moved(before, after, d)
        if box and (best is None or (box[2] - box[0]) * (box[3] - box[1]) > (best[2] - best[0]) * (best[3] - best[1])):
            best, distance = box, d
    if best is None or best[2] - best[0] < _MIN_W or best[3] - best[1] < _MIN_H:
        return None
    left, top, right, bottom = best
    d = distance
    if bottom - top < d + 40:
        return None  # casi no hay parte común: hay que probar con un desplazamiento menor

    # Se amplía a los lados mientras las columnas encajen al desplazarlas: así entran los
    # márgenes, pero no la barra de desplazamiento ni los paneles vecinos
    def column(x: int) -> tuple[bool, tuple | None]:
        """(¿encaja?, color si es lisa y no cambia)"""
        if not 0 <= x < before.width:
            return False, None
        old, new = before.crop((x, top, x + 1, bottom)), after.crop((x, top, x + 1, bottom))
        ranges = old.getextrema()
        plain = ranges if old == new and all(low == high for low, high in ranges) else None
        return old.crop((0, d, 1, bottom - top)) == new.crop((0, 0, 1, bottom - top - d)), plain

    def extend(x: int, step: int) -> int:
        """Primera columna que ya no pertenece a la zona. Tras un margen liso, otro color es el fondo de la ventana."""
        margin = None
        while True:
            fits, plain = column(x)
            if not fits or (margin and plain != margin):
                return x
            margin = plain
            x += step

    left, right = extend(left - 1, -1) + 1, extend(right, 1)
    rows_a, _ = _row_sigs(before.crop((left, 0, right, before.height)))
    rows_b, _ = _row_sigs(after.crop((left, 0, right, after.height)))
    while top > 0 and rows_b[top - 1] == rows_a[top - 1 + d]:
        top -= 1
    limit = bottom
    while limit < before.height and rows_a[limit] == rows_b[limit - d]:
        limit += 1
    return ScrollArea(left, top, right, bottom, limit, distance)
