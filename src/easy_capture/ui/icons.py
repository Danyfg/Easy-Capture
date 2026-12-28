"""Iconos vectoriales dibujados con QPainter (sin dependencias externas)."""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from .. import paths


def _rr(x: float, y: float, w: float, h: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def _poly(points: list[tuple[float, float]], close: bool = False) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(*points[0])
    for pt in points[1:]:
        path.lineTo(*pt)
    if close:
        path.closeSubpath()
    return path


def _circle(cx: float, cy: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), r, r)
    return path


def _draw(name: str, p: QPainter) -> None:
    """Dibuja el icono `name` en una cuadrícula de 24×24."""
    if name == "page":
        p.drawPath(_poly([(6.5, 3), (14, 3), (18.5, 7.5), (18.5, 21), (6.5, 21)], close=True))
        p.drawPath(_poly([(14, 3), (14, 7.5), (18.5, 7.5)]))
        p.drawPath(_poly([(9.5, 12), (15.5, 12)]))
        p.drawPath(_poly([(9.5, 15.8), (15.5, 15.8)]))
        p.drawPath(_poly([(9.5, 9.2), (11.5, 9.2)]))
    elif name == "screen":
        p.drawPath(_rr(3, 4.5, 18, 12, 2))
        p.drawPath(_poly([(8.5, 20.3), (15.5, 20.3)]))
        p.drawPath(_poly([(12, 16.5), (12, 20.3)]))
    elif name == "region":
        p.drawPath(_poly([(7.5, 3), (7.5, 16.5), (21, 16.5)]))
        p.drawPath(_poly([(3, 7.5), (16.5, 7.5), (16.5, 21)]))
        p.drawPath(_poly([(12, 11), (12, 13)]))
        p.drawPath(_poly([(11, 12), (13, 12)]))
    elif name == "crop":
        p.drawPath(_poly([(7.5, 3), (7.5, 16.5), (21, 16.5)]))
        p.drawPath(_poly([(3, 7.5), (16.5, 7.5), (16.5, 21)]))
    elif name == "window":
        p.drawPath(_rr(3, 4.5, 18, 15, 2.2))
        p.drawPath(_poly([(3, 9.2), (21, 9.2)]))
        col = p.pen().color()
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        for cx in (6.4, 8.9):
            p.drawEllipse(QPointF(cx, 6.85), 0.75, 0.75)
        p.restore()
    elif name == "settings":
        p.drawPath(_circle(12, 12, 3.1))
        p.drawPath(_circle(12, 12, 6.9))
        for i in range(8):
            ang = math.radians(i * 45 + 22.5)
            p.drawPath(
                _poly(
                    [
                        (12 + 6.9 * math.cos(ang), 12 + 6.9 * math.sin(ang)),
                        (12 + 9.4 * math.cos(ang), 12 + 9.4 * math.sin(ang)),
                    ]
                )
            )
    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3, 18.5)
        path.lineTo(3, 7)
        path.quadTo(3, 5.5, 4.5, 5.5)
        path.lineTo(9, 5.5)
        path.lineTo(11.2, 8.2)
        path.lineTo(19.5, 8.2)
        path.quadTo(21, 8.2, 21, 9.7)
        path.lineTo(21, 18.5)
        path.quadTo(21, 20, 19.5, 20)
        path.lineTo(4.5, 20)
        path.quadTo(3, 20, 3, 18.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "copy":
        p.drawPath(_rr(9, 9, 11.5, 11.5, 2.2))
        p.drawPath(_poly([(5.5, 15), (5.5, 6.5)]))
        q = QPainterPath()
        q.moveTo(5.5, 6.5)
        q.quadTo(5.5, 4.5, 7.5, 4.5)
        q.lineTo(16, 4.5)
        p.drawPath(q)
    elif name == "open":
        p.drawPath(_poly([(13.5, 4.5), (19.5, 4.5), (19.5, 10.5)]))
        p.drawPath(_poly([(19.5, 4.5), (11, 13)]))
        q = QPainterPath()
        q.moveTo(17.5, 13.5)
        q.lineTo(17.5, 19)
        q.quadTo(17.5, 20.5, 16, 20.5)
        q.lineTo(5, 20.5)
        q.quadTo(3.5, 20.5, 3.5, 19)
        q.lineTo(3.5, 8)
        q.quadTo(3.5, 6.5, 5, 6.5)
        q.lineTo(10.5, 6.5)
        p.drawPath(q)
    elif name == "trash":
        p.drawPath(_poly([(4, 7), (20, 7)]))
        p.drawPath(_poly([(9.5, 7), (9.5, 4.5), (14.5, 4.5), (14.5, 7)]))
        q = QPainterPath()
        q.moveTo(6.2, 7)
        q.lineTo(7.1, 19.3)
        q.quadTo(7.2, 20.5, 8.4, 20.5)
        q.lineTo(15.6, 20.5)
        q.quadTo(16.8, 20.5, 16.9, 19.3)
        q.lineTo(17.8, 7)
        p.drawPath(q)
        p.drawPath(_poly([(10.2, 11), (10.2, 16.5)]))
        p.drawPath(_poly([(13.8, 11), (13.8, 16.5)]))
    elif name == "globe":
        p.drawPath(_circle(12, 12, 8.8))
        p.save()
        p.translate(12, 12)
        p.scale(0.45, 1.0)
        p.drawPath(_circle(0, 0, 8.8))
        p.restore()
        p.drawPath(_poly([(3.2, 12), (20.8, 12)]))
        p.drawPath(_poly([(5, 7.6), (19, 7.6)]))
        p.drawPath(_poly([(5, 16.4), (19, 16.4)]))
    elif name == "bolt":
        p.drawPath(_poly([(13, 2.8), (5.2, 13.5), (11, 13.5), (10.2, 21.2), (18.8, 10.2), (13, 10.2)], close=True))
    elif name == "camera":
        q = QPainterPath()
        q.moveTo(4, 8.3)
        q.lineTo(7.2, 8.3)
        q.lineTo(8.8, 5.6)
        q.lineTo(15.2, 5.6)
        q.lineTo(16.8, 8.3)
        q.lineTo(20, 8.3)
        q.quadTo(21.5, 8.3, 21.5, 9.8)
        q.lineTo(21.5, 18.2)
        q.quadTo(21.5, 19.7, 20, 19.7)
        q.lineTo(4, 19.7)
        q.quadTo(2.5, 19.7, 2.5, 18.2)
        q.lineTo(2.5, 9.8)
        q.quadTo(2.5, 8.3, 4, 8.3)
        q.closeSubpath()
        p.drawPath(q)
        p.drawPath(_circle(12, 13.8, 3.4))
    elif name == "close":
        p.drawPath(_poly([(6.5, 6.5), (17.5, 17.5)]))
        p.drawPath(_poly([(17.5, 6.5), (6.5, 17.5)]))
    elif name == "check":
        p.drawPath(_poly([(5, 12.5), (10, 17.5), (19, 7.5)]))
    elif name == "chevron-down":
        p.drawPath(_poly([(6.5, 9.5), (12, 15), (17.5, 9.5)]))
    elif name == "rect":
        p.drawPath(_rr(4, 6.5, 16, 11, 1.8))
    elif name == "ellipse":
        q = QPainterPath()
        q.addEllipse(QRectF(3.5, 5.5, 17, 13))
        p.drawPath(q)
    elif name == "text":
        p.drawPath(_poly([(5.5, 7), (5.5, 4.5), (18.5, 4.5), (18.5, 7)]))
        p.drawPath(_poly([(12, 4.5), (12, 19.5)]))
        p.drawPath(_poly([(9, 19.5), (15, 19.5)]))
    elif name == "bubble":
        q = QPainterPath()
        q.moveTo(7, 16)
        q.lineTo(5.5, 20.5)
        q.lineTo(11, 16)
        q.lineTo(18, 16)
        q.quadTo(20.5, 16, 20.5, 13.5)
        q.lineTo(20.5, 6.5)
        q.quadTo(20.5, 4, 18, 4)
        q.lineTo(6, 4)
        q.quadTo(3.5, 4, 3.5, 6.5)
        q.lineTo(3.5, 13.5)
        q.quadTo(3.5, 16, 6, 16)
        q.closeSubpath()
        p.drawPath(q)
    elif name == "textbox":
        p.drawPath(_rr(3, 5, 18, 14, 2.2))
        p.drawPath(_poly([(7, 10), (17, 10)]))
        p.drawPath(_poly([(7, 14), (13.5, 14)]))
    elif name == "palette":
        p.drawPath(_circle(12, 12, 8.6))
        col = p.pen().color()
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        for cx, cy in ((8.3, 10), (12, 7.4), (15.7, 10), (15.2, 14.6)):
            p.drawEllipse(QPointF(cx, cy), 1.25, 1.25)
        p.restore()
    elif name == "arrow":
        p.drawPath(_poly([(5, 19), (19, 5)]))
        p.drawPath(_poly([(11, 5), (19, 5), (19, 13)]))
    elif name == "line":
        p.drawPath(_poly([(4.5, 19.5), (19.5, 4.5)]))
    elif name == "spot":
        p.drawPath(_circle(12, 12, 4.2))
        for x1, y1, x2, y2 in ((12, 2.8, 12, 5), (12, 19, 12, 21.2), (2.8, 12, 5, 12), (19, 12, 21.2, 12),
                               (5.5, 5.5, 7, 7), (17, 17, 18.5, 18.5), (18.5, 5.5, 17, 7), (7, 17, 5.5, 18.5)):
            p.drawPath(_poly([(x1, y1), (x2, y2)]))
    elif name == "fill":
        p.drawPath(_rr(3.5, 3.5, 17, 17, 2.5))
        p.fillPath(_rr(7, 7, 10, 10, 1), p.pen().color())
    elif name == "flip":
        p.drawPath(_poly([(9, 5), (9, 19), (3, 19)], close=True))
        p.drawPath(_poly([(15, 5), (15, 19), (21, 19)], close=True))
    elif name == "flip_v":
        p.drawPath(_poly([(5, 9), (19, 9), (19, 3)], close=True))
        p.drawPath(_poly([(5, 15), (19, 15), (19, 21)], close=True))
    elif name == "pen":
        p.drawPath(_poly([(4, 20), (4.8, 16), (16.5, 4.3), (19.7, 7.5), (8, 19.2)], close=True))
        p.drawPath(_poly([(14.5, 6.3), (17.7, 9.5)]))
    elif name == "marker":
        p.drawPath(_poly([(8.5, 12.5), (15.5, 3.5), (20.5, 7.5), (13.5, 16.5)], close=True))
        p.drawPath(_poly([(8.5, 12.5), (7.8, 16.6), (9.8, 18.2), (13.5, 16.5)]))
        p.drawPath(_poly([(3.5, 21), (14, 21)]))
    elif name == "eraser":
        p.drawPath(_poly([(3.8, 14), (13.5, 4.3), (20, 10.8), (11, 19.8), (9.2, 19.8)], close=True))
        p.drawPath(_poly([(8.6, 9.2), (15.1, 15.7)]))
        p.drawPath(_poly([(11, 19.8), (20.5, 19.8)]))
    elif name == "cursor":
        p.drawPath(_poly([(6, 3.5), (18.5, 12.2), (12.6, 13.2), (9.4, 18.8)], close=True))
        p.drawPath(_poly([(12.6, 13.2), (16, 20)]))
    elif name == "pixelate":
        p.drawPath(_rr(3.5, 3.5, 17, 17, 1.5))
        col = p.pen().color()
        for cx, cy in ((3.5, 3.5), (14.9, 3.5), (9.2, 9.2), (3.5, 14.9), (14.9, 14.9)):
            p.fillRect(QRectF(cx, cy, 5.6, 5.6), col)
    elif name == "blur":
        q = QPainterPath()
        q.moveTo(12, 3.5)
        q.cubicTo(16, 8.5, 18.5, 11.5, 18.5, 14.5)
        q.cubicTo(18.5, 18.3, 15.6, 20.8, 12, 20.8)
        q.cubicTo(8.4, 20.8, 5.5, 18.3, 5.5, 14.5)
        q.cubicTo(5.5, 11.5, 8, 8.5, 12, 3.5)
        p.drawPath(q)
    elif name == "outside":
        path = _rr(3, 3, 18, 18, 2)
        path.addPath(_rr(8, 8, 8, 8, 1))
        path.setFillRule(Qt.FillRule.OddEvenFill)
        p.fillPath(path, p.pen().color())
    elif name == "redact":
        path = _rr(3, 7, 18, 10, 1.5)
        p.fillPath(path, p.pen().color())
        p.drawPath(path)
    elif name == "redo":
        p.save()
        p.translate(24, 0)
        p.scale(-1, 1)
        _draw("undo", p)
        p.restore()
    elif name == "ocr":
        for x, y, dx, dy in ((3.5, 3.5, 1, 1), (20.5, 3.5, -1, 1), (3.5, 20.5, 1, -1), (20.5, 20.5, -1, -1)):
            p.drawPath(_poly([(x, y + 4 * dy), (x, y), (x + 4 * dx, y)]))
        p.drawPath(_poly([(8, 9), (8, 8), (16, 8), (16, 9)]))
        p.drawPath(_poly([(12, 8), (12, 16.5)]))
    elif name == "qr":
        for x, y in ((3.5, 3.5), (14, 3.5), (3.5, 14)):
            p.drawPath(_rr(x, y, 6.5, 6.5, 1))
        for x, y in ((14.5, 14.5), (20, 14.5), (17.2, 17.2), (14.5, 20), (20, 20)):
            p.drawPath(_poly([(x, y), (x + 0.3, y)]))
    elif name == "dropper":
        p.drawPath(_poly([(12.5, 7.5), (4.5, 15.5), (3.5, 20.5), (8.5, 19.5), (16.5, 11.5)]))
        p.drawPath(_poly([(10.8, 5.8), (18.2, 13.2)]))
        p.drawPath(_poly([(14, 9), (17.5, 4.5), (19.5, 4.5), (19.5, 6.5), (15, 10)]))
    elif name == "frame":
        p.drawPath(_rr(3, 3, 18, 18, 3))
        p.drawPath(_rr(7.5, 7.5, 9, 9, 2))
    elif name == "pin":
        p.drawPath(_poly([(9, 3.5), (15, 3.5), (14.5, 10), (17.5, 14), (6.5, 14), (9.5, 10)], close=True))
        p.drawPath(_poly([(12, 14), (12, 21)]))
    elif name == "join":
        p.drawPath(_rr(4, 3, 16, 7.5, 1.5))
        p.drawPath(_rr(4, 13.5, 16, 7.5, 1.5))
    elif name == "shield":
        q = QPainterPath()
        q.moveTo(12, 3)
        q.lineTo(19.5, 6)
        q.cubicTo(19.8, 13, 17.5, 18, 12, 21)
        q.cubicTo(6.5, 18, 4.2, 13, 4.5, 6)
        q.closeSubpath()
        p.drawPath(q)
        p.drawPath(_poly([(8.8, 12), (11.2, 14.4), (15.4, 9.6)]))
    elif name == "step":
        p.drawEllipse(QRectF(3.2, 3.2, 17.6, 17.6))
        p.drawPath(_poly([(10, 9.4), (12.6, 7.6), (12.6, 16.4)]))
    elif name == "lasso":
        q = QPainterPath()
        q.moveTo(8, 17.5)
        q.cubicTo(1.5, 15.5, 1.5, 6.5, 8.5, 5)
        q.cubicTo(14, 3.6, 22, 5, 21, 10.5)
        q.cubicTo(20.2, 15, 14, 14, 12.5, 17)
        q.cubicTo(11.4, 19.6, 10, 18.4, 8, 17.5)
        pen = p.pen()
        pen.setDashPattern([2.6, 2.0])
        p.setPen(pen)
        p.drawPath(q)
    elif name == "export":
        p.drawPath(_poly([(12, 14.5), (12, 3.5)]))
        p.drawPath(_poly([(7.8, 7.7), (12, 3.5), (16.2, 7.7)]))
        p.drawPath(_poly([(4, 13.5), (4, 20), (20, 20), (20, 13.5)]))
    elif name == "print":
        p.drawPath(_poly([(7, 8.5), (7, 3.5), (17, 3.5), (17, 8.5)]))
        p.drawPath(_poly([(7, 17), (3.5, 17), (3.5, 8.5), (20.5, 8.5), (20.5, 17), (17, 17)]))
        p.drawPath(_poly([(7, 13.5), (17, 13.5), (17, 20.5), (7, 20.5)], close=True))
    elif name == "video":
        p.drawPath(_rr(2.8, 6, 12.7, 12, 2.4))
        p.drawPath(_poly([(15.5, 10.6), (21, 7.4), (21, 16.6), (15.5, 13.4)], close=True))
    elif name in ("play", "pause", "stop"):
        col = p.pen().color()
        if name == "play":
            path = _poly([(7.5, 5), (19, 12), (7.5, 19)], close=True)
        elif name == "stop":
            path = _rr(6, 6, 12, 12, 1.5)
        else:
            path = _rr(6.5, 5, 3.6, 14, 1)
            path.addPath(_rr(13.9, 5, 3.6, 14, 1))
        p.fillPath(path, col)
    elif name == "mic":
        p.drawPath(_rr(9, 3, 6, 11, 3))
        q = QPainterPath()
        q.moveTo(5.8, 11)
        q.arcTo(QRectF(5.8, 5.2, 12.4, 12.4), 180, 180)
        p.drawPath(q)
        p.drawPath(_poly([(12, 17.6), (12, 21)]))
    elif name == "speaker":
        p.drawPath(_poly([(3.5, 9.3), (7.2, 9.3), (12, 5), (12, 19), (7.2, 14.7), (3.5, 14.7)], close=True))
        for r in (3.6, 7):
            q = QPainterPath()
            q.arcMoveTo(QRectF(12.5 - r, 12 - r, 2 * r, 2 * r), 45)
            q.arcTo(QRectF(12.5 - r, 12 - r, 2 * r, 2 * r), 45, -90)
            p.drawPath(q)
    elif name == "undo":
        p.drawPath(_poly([(4.5, 10.5), (14.5, 10.5)]))
        q = QPainterPath()
        q.moveTo(14.5, 10.5)
        q.arcTo(QRectF(9.7, 10.5, 9.6, 9.6), 90, -180)
        p.drawPath(q)
        p.drawPath(_poly([(4.5, 10.5), (8.8, 6.2)]))
        p.drawPath(_poly([(4.5, 10.5), (8.8, 14.8)]))
    elif name == "save":
        p.drawPath(_poly([(5, 3.5), (15.5, 3.5), (20.5, 8.5), (20.5, 19), (5, 19.5)], close=True))
        p.drawPath(_rr(7.5, 3.5, 8, 5.5, 0.6))
        p.drawPath(_rr(7, 13.5, 10, 6.5, 1))
    elif name == "info":
        p.drawPath(_circle(12, 12, 8.8))
        p.drawPath(_poly([(12, 11), (12, 16.5)]))
    elif name == "warning":
        p.drawPath(_poly([(12, 3.8), (21.3, 19.8), (2.7, 19.8)], close=True))
        p.drawPath(_poly([(12, 9.6), (12, 14.2)]))
    elif name == "image":
        p.drawPath(_rr(3, 4.5, 18, 15, 2.2))
        p.drawPath(_circle(8.3, 9.5, 1.6))
        p.drawPath(_poly([(3.8, 17), (9, 12), (13, 15.5), (16, 12.5), (20.3, 17)]))
    elif name == "sparkle":
        p.drawPath(
            _poly([(12, 2.8), (14.1, 9.1), (20.4, 11.2), (14.1, 13.3), (12, 19.6), (9.9, 13.3), (3.6, 11.2), (9.9, 9.1)], close=True)
        )
    elif name == "zoom":
        p.drawPath(_circle(10.5, 10.5, 6.3))
        p.drawPath(_poly([(15.2, 15.2), (20.5, 20.5)]))
    elif name == "plus":
        p.drawPath(_poly([(12, 5.5), (12, 18.5)]))
        p.drawPath(_poly([(5.5, 12), (18.5, 12)]))
    elif name == "minus":
        p.drawPath(_poly([(5.5, 12), (18.5, 12)]))
    else:
        p.drawPath(_circle(12, 12, 8.5))


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = "#E9EDF7", size: int = 20, stroke: float = 1.7, dpr: float = 2.0) -> QPixmap:
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(px / 24.0, px / 24.0)
    pen = QPen(QColor(color))
    pen.setWidthF(stroke)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    _draw(name, p)
    # pequeños puntos (i de información, «!» de aviso, etc.)
    if name == "info":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12, 7.9), 1.05, 1.05)
    elif name == "warning":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12, 16.9), 1.05, 1.05)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str = "#E9EDF7", size: int = 20, stroke: float = 1.7, disabled_color: str | None = None) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, stroke), QIcon.Mode.Normal, QIcon.State.Off)
    ic.addPixmap(pixmap(name, disabled_color or "#59637C", size, stroke), QIcon.Mode.Disabled, QIcon.State.Off)
    return ic


@lru_cache(maxsize=16)
def app_logo(size: int = 64, dpr: float = 2.0) -> QPixmap:
    """Logotipo de la aplicación: usa assets/icon.png o lo dibuja al vuelo."""
    px = int(round(size * dpr))
    path = paths.app_logo_path()
    try:
        if path.is_file():
            src = QPixmap(str(path))
            if not src.isNull():
                pm = src.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                pm.setDevicePixelRatio(dpr)
                return pm
    except Exception:
        pass
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(px / 100.0, px / 100.0)
    grad = QLinearGradient(0, 0, 100, 100)
    grad.setColorAt(0.0, QColor("#5D7CFF"))
    grad.setColorAt(1.0, QColor("#8B5CF6"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(2, 2, 96, 96), 24, 24)
    pen = QPen(QColor("white"))
    pen.setWidthF(7.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(_poly([(30, 34), (30, 28), (42, 28)]))
    p.drawPath(_poly([(58, 28), (70, 28), (70, 40)]))
    p.drawPath(_poly([(70, 60), (70, 72), (58, 72)]))
    p.drawPath(_poly([(42, 72), (30, 72), (30, 60)]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(40, 38, 20, 24), 4, 4)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm
