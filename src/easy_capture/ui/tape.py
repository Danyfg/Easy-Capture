"""La cinta métrica y las cuatro esquinas del logotipo: se usan al elegir zona, recortar y seleccionar."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen

from ..i18n import language
from .theme import head_font, qcolor

TAPE = 18.0  # ancho de la cinta


def corner_path(r: QRectF, length: float = 22.0, radius: float = 6.0) -> QPainterPath:
    length = max(0.0, min(length, r.width() / 2.5, r.height() / 2.5))
    q = min(radius, length / 2)
    path = QPainterPath()
    for x, y, dx, dy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                         (r.right(), r.bottom(), -1, -1), (r.left(), r.bottom(), 1, -1)):
        path.moveTo(x, y + dy * length)
        path.lineTo(x, y + dy * q)
        path.quadTo(x, y, x + dx * q, y)
        path.lineTo(x + dx * length, y)
    return path


def paint_corners(p: QPainter, r: QRectF, color: str = "frame", width: float = 3.0, length: float = 15.0,
                  radius: float = 6.0, edge: bool = False) -> None:
    """Solo las esquinas. Con `edge`, ribete oscuro y línea fina: se ven sobre cualquier imagen."""
    path = corner_path(r, length, radius)
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    if edge:
        p.setPen(QPen(qcolor("float"), 1.0))
        p.drawRect(r)
        p.setPen(QPen(qcolor("float"), width + 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
    cap = Qt.PenCapStyle.RoundCap if edge else Qt.PenCapStyle.FlatCap
    p.setPen(QPen(qcolor(color), width, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(path)
    p.restore()


def paint_tapes(p: QPainter, r: QRectF, scale: float, area: QRectF) -> None:
    """Dos cintas junto a la zona: una marca cada 10 píxeles de la imagen y un número cada 100.

    `scale`: lo que ocupa en pantalla un píxel de la imagen. `area`: donde se puede pintar."""
    if scale <= 0:
        return
    step = next((s for s in (10, 20, 50, 100, 200, 500, 1000, 2000) if s * scale >= 5), 5000)
    number = next((s for s in (100, 200, 500, 1000, 2000, 5000) if s * scale >= 46), 10000)
    room = TAPE + 4
    above, below = r.top() - area.top() >= room, area.bottom() - r.bottom() >= room
    before, after = r.left() - area.left() >= room, area.right() - r.right() >= room

    def tape(length: float, outward: bool) -> None:
        """Pinta una cinta en (0, 0); el lado que toca la zona es el de abajo si `outward`."""
        p.fillRect(QRectF(0, 0, length, TAPE), qcolor("accent"))
        marks = QPainterPath()
        u = step
        while u * scale < length - 1:
            size = TAPE if u % number == 0 else 8.0 if u % (step * 5) == 0 else 5.0
            x = u * scale
            marks.moveTo(x, TAPE if outward else 0)
            marks.lineTo(x, TAPE - size if outward else size)
            u += step
        p.setPen(QPen(qcolor("on_accent", 0.8), 1.0))
        p.drawPath(marks)
        p.setPen(qcolor("on_accent"))
        u = number
        while u * scale < length - 4:
            box = QRectF(u * scale - 63, 0 if outward else TAPE - 12, 60, 12)
            p.drawText(box, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(u))
            u += number

    p.save()
    p.setFont(head_font(11, 400))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if above or below:
        p.save()
        p.translate(r.left(), r.top() - TAPE - 3 if above else r.bottom() + 3)
        tape(r.width(), above)
        p.restore()
    if before or after:
        # La misma cinta, girada: hay que espejarla para que los números crezcan hacia abajo
        p.save()
        x = r.left() - TAPE - 3 if before else r.right() + 3
        p.fillRect(QRectF(x, r.top(), TAPE, r.height()), qcolor("accent"))
        marks = QPainterPath()
        u = step
        inner = x + TAPE if before else x
        side = -1 if before else 1
        while u * scale < r.height() - 1:
            size = TAPE if u % number == 0 else 8.0 if u % (step * 5) == 0 else 5.0
            y = r.top() + u * scale
            marks.moveTo(inner, y)
            marks.lineTo(inner + side * size, y)
            u += step
        p.setPen(QPen(qcolor("on_accent", 0.8), 1.0))
        p.drawPath(marks)
        p.setPen(qcolor("on_accent"))
        u = number
        while u * scale < r.height() - 4:
            p.save()
            p.translate(x + (0 if before else TAPE - 12), r.top() + u * scale - 3)
            p.rotate(-90)
            p.drawText(QRectF(0, 0, 60, 12), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(u))
            p.restore()
            u += number
        p.restore()
    p.restore()


def paint_size(p: QPainter, r: QRectF, text: str, area: QRectF) -> QRectF:
    """Etiqueta con la medida, encima de la esquina superior izquierda (o dentro, si no cabe)."""
    p.save()
    p.setFont(head_font(15, 500))
    w, h = p.fontMetrics().horizontalAdvance(text) + 22.0, 27.0
    x, y = r.left() - 21, r.top() - 52
    if y < area.top() + 4:
        x, y = r.left() + 10, r.top() + 10
    box = QRectF(max(area.left() + 4, min(x, area.right() - w - 4)), y, w, h)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(qcolor("float"))
    p.drawRoundedRect(box, 5, 5)
    p.setPen(qcolor("accent"))
    p.drawText(box.translated(0, 1), Qt.AlignmentFlag.AlignCenter, text)
    p.restore()
    return box


def paint_grips(p: QPainter, points: list[QPointF]) -> None:
    """Tiradores redondos: blancos con borde oscuro."""
    p.save()
    p.setPen(QPen(qcolor("float"), 1.8))
    p.setBrush(qcolor("float_text"))
    for pt in points:
        p.drawEllipse(pt, 4.8, 4.8)
    p.restore()


def thousands(n: int) -> str:
    if n < 10000:
        return str(n)
    return f"{n:,}" if language() == "en" else f"{n:,}".replace(",", ".")


def size_text(w: int, h: int) -> str:
    return f"{thousands(w)} × {thousands(h)}"
