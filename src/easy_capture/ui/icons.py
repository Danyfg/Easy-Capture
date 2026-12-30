"""Iconos vectoriales dibujados con QPainter (sin dependencias externas)."""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from .. import paths
from . import theme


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
    # Cada tramo indica su extremo y, en las curvas, los puntos de control.
    color = p.pen().color()

    def trazo(inicio, *tramos, cerrar=False, solido=False):
        q = QPainterPath()
        q.moveTo(*inicio)
        for tramo in tramos:
            if len(tramo) == 2:
                q.lineTo(*tramo)
            elif len(tramo) == 4:
                q.quadTo(*tramo)
            else:
                q.cubicTo(*tramo)
        if cerrar:
            q.closeSubpath()
        if solido:
            p.fillPath(q, color)
        else:
            p.drawPath(q)

    def punto(x, y, r):
        p.fillPath(_circle(x, y, r), color)

    def caja(x, y, ancho, alto, radio=2):
        p.drawPath(_rr(x, y, ancho, alto, radio))

    if name == "page":
        trazo((5, 19), (5, 5), (5, 3, 7, 3), (13.5, 3), (19, 8.5),
              (19, 19), (19, 21, 17, 21), (7, 21), (5, 21, 5, 19), cerrar=True)
        trazo((13, 3), (13, 8), (13, 9, 14, 9), (19, 9))
        trazo((8.5, 12.5), (15.5, 12.5))
        trazo((8.5, 16.5), (13, 16.5))
    elif name == "screen":
        caja(2.5, 4, 19, 12.5)
        trazo((12, 16.5), (12, 20.25))
        trazo((7.5, 20.25), (16.5, 20.25))
    elif name in ("region", "ocr"):
        for x, y, dx, dy in ((3, 3, 1, 1), (21, 3, -1, 1), (3, 21, 1, -1), (21, 21, -1, -1)):
            trazo((x, y + 5 * dy), (x, y + 2 * dy), (x, y, x + 2 * dx, y), (x + 5 * dx, y))
        if name == "region":
            trazo((8, 12), (16, 12))
            trazo((12, 8), (12, 16))
        else:
            trazo((7.75, 9), (7.75, 7.5), (16.25, 7.5), (16.25, 9))
            trazo((12, 7.5), (12, 16.5))
            trazo((10, 16.5), (14, 16.5))
    elif name == "crop":
        trazo((6.75, 2.5), (6.75, 16), (6.75, 17.25, 8, 17.25), (21.5, 17.25))
        trazo((2.5, 6.75), (16, 6.75), (17.25, 6.75, 17.25, 8), (17.25, 21.5))
    elif name == "window":
        caja(2.5, 4, 19, 16, 2.5)
        trazo((2.5, 9.5), (21.5, 9.5))
        for x in (6, 9):
            punto(x, 6.75, 0.9)
    elif name == "settings":
        # Seis dientes anchos con valles separados incluso a 16 px.
        dientes = []
        for i in range(6):
            for angulo, radio in ((-30, 7.35), (-16, 7.6), (-11, 9.75), (11, 9.75), (16, 7.6)):
                a = math.radians(60 * i + 30 + angulo)
                dientes.append((12 + radio * math.cos(a), 12 + radio * math.sin(a)))
        p.drawPath(_poly(dientes, close=True))
        p.drawPath(_circle(12, 12, 3.25))
    elif name == "folder":
        trazo((2.5, 17.75), (2.5, 6.5), (2.5, 4.5, 4.5, 4.5), (9, 4.5), (12, 7.5),
              (19.5, 7.5), (21.5, 7.5, 21.5, 9.5), (21.5, 17.75),
              (21.5, 20, 19.25, 20), (4.75, 20), (2.5, 20, 2.5, 17.75), cerrar=True)
        trazo((2.5, 10.75), (21.5, 10.75))
    elif name == "copy":
        caja(8, 8, 13, 13, 2.5)
        trazo((4.5, 16), (3, 15.75, 3, 13.75), (3, 5.5), (3, 3, 5.5, 3),
              (13.75, 3), (15.75, 3, 16, 4.5))
    elif name == "open":
        trazo((13.5, 3.75), (20.25, 3.75), (20.25, 10.5))
        trazo((20.25, 3.75), (10.25, 13.75))
        trazo((9, 5.75), (5.75, 5.75), (3.75, 5.75, 3.75, 7.75), (3.75, 18.25),
              (3.75, 20.25, 5.75, 20.25), (16.25, 20.25), (18.25, 20.25, 18.25, 18.25), (18.25, 15))
    elif name == "trash":
        trazo((3.5, 6.75), (20.5, 6.75))
        trazo((9, 6.75), (9, 4), (9, 3, 10, 3), (14, 3), (15, 3, 15, 4), (15, 6.75))
        trazo((5.5, 6.75), (6.4, 19), (6.5, 21, 8.5, 21), (15.5, 21),
              (17.5, 21, 17.6, 19), (18.5, 6.75))
        for x in (10, 14):
            trazo((x, 10.75), (x, 17))
    elif name == "globe":
        p.drawPath(_circle(12, 12, 9.25))
        p.drawEllipse(QRectF(8, 2.75, 8, 18.5))
        trazo((2.75, 12), (21.25, 12))
    elif name == "bolt":
        trazo((14, 2.5), (4.5, 14), (11, 14), (10, 21.5), (19.5, 10), (13, 10), cerrar=True)
    elif name == "camera":
        trazo((2.5, 17.5), (2.5, 9.5), (2.5, 7, 5, 7), (7, 7), (9, 4), (15, 4),
              (17, 7), (19, 7), (21.5, 7, 21.5, 9.5), (21.5, 17.5),
              (21.5, 20, 19, 20), (5, 20), (2.5, 20, 2.5, 17.5), cerrar=True)
        p.drawPath(_circle(12, 13, 3.75))
    elif name == "close":
        trazo((5.75, 5.75), (18.25, 18.25))
        trazo((18.25, 5.75), (5.75, 18.25))
    elif name == "check":
        trazo((4, 12), (9.5, 17.5), (20, 6.5))
    elif name == "chevron-right":
        trazo((9, 5.75), (15.25, 12), (9, 18.25))
    elif name == "book":
        trazo((12, 6.75), (9.5, 4.75, 6.5, 4.5, 2.75, 4.75), (2.75, 18), (6.5, 17.75, 9.5, 18, 12, 20),
              (14.5, 18, 17.5, 17.75, 21.25, 18), (21.25, 4.75), (17.5, 4.5, 14.5, 4.75, 12, 6.75), cerrar=True)
        trazo((12, 6.75), (12, 20))
    elif name == "chevron-down":
        trazo((5.75, 9), (12, 15.25), (18.25, 9))
    elif name == "rect":
        caja(3, 5.25, 18, 13.5, 1.5)
    elif name == "ellipse":
        p.drawEllipse(QRectF(2.75, 4.75, 18.5, 14.5))
    elif name == "text":
        trazo((5, 7.5), (5, 4), (19, 4), (19, 7.5))
        trazo((12, 4), (12, 20))
        trazo((8.5, 20), (15.5, 20))
    elif name == "bubble":
        trazo((6, 16.5), (3, 16.5, 3, 13.5), (3, 7), (3, 4, 6, 4), (18, 4),
              (21, 4, 21, 7), (21, 13.5), (21, 16.5, 18, 16.5), (11.5, 16.5),
              (6, 21), cerrar=True)
        for x in (8, 12, 16):
            punto(x, 10.25, 1.1)
    elif name == "textbox":
        caja(2.5, 4, 19, 16)
        trazo((8, 8.25), (16, 8.25))
        trazo((12, 8.25), (12, 16))
    elif name == "palette":
        trazo((12, 21.25), (6.75, 21.25, 2.75, 17.25, 2.75, 12),
              (2.75, 6.75, 7, 2.75, 12, 2.75), (17.5, 2.75, 21.5, 6.5, 21.5, 11),
              (21.5, 14, 19.5, 15, 17, 15), (13, 15, 13, 16.5, 14.25, 18.25),
              (15.5, 20, 14.5, 21.25, 12, 21.25), cerrar=True)
        for x, y in ((7, 13.5), (8, 9), (12.5, 7), (17, 9.5)):
            punto(x, y, 1.35)
    elif name == "arrow":
        trazo((4.5, 19.5), (19.5, 4.5))
        trazo((10.5, 4.5), (19.5, 4.5), (19.5, 13.5))
    elif name == "line":
        trazo((4, 20), (20, 4))
    elif name == "spot":
        p.drawPath(_circle(12, 12, 5))
        for i in range(8):
            a = math.pi * i / 4
            trazo(*[(12 + r * math.cos(a), 12 + r * math.sin(a)) for r in (8.25, 10)])
    elif name == "fill":
        trazo((2.5, 12), (10.5, 4), (18.5, 12), (11.75, 18.75),
              (10.5, 20, 9.25, 18.75), cerrar=True)
        trazo((5, 2.75), (11.25, 9))
        trazo((2.5, 12), (18.5, 12), (10.5, 20), solido=True)
        trazo((20, 14.5), (21, 16, 22.25, 17.75, 22.25, 19), (22.25, 22, 17.75, 22, 17.75, 19),
              (17.75, 17.75, 19, 16, 20, 14.5), solido=True)
    elif name in ("flip", "flip_v"):
        p.save()
        if name == "flip_v":
            p.translate(0, 24)
            p.rotate(-90)
        trazo((9, 4), (9, 20), (2.5, 20), cerrar=True)
        trazo((15, 4), (15, 20), (21.5, 20), cerrar=True)
        p.restore()
    elif name == "pen":
        trazo((3, 21), (4.25, 15.5), (16, 3.75), (17.5, 2.25, 19, 3.75),
              (20.25, 5), (21.75, 6.5, 20.25, 8), (8.5, 19.75), cerrar=True)
        trazo((13.75, 6), (18, 10.25))
    elif name == "marker":
        trazo((7.5, 11.5), (16.5, 2.5), (21.5, 7.5), (12.5, 16.5), cerrar=True)
        trazo((8, 12), (4, 18), (9, 18), (12, 16), solido=True)
        trazo((3, 21), (15, 21))
    elif name == "eraser":
        trazo((7.5, 20), (3.5, 16), (2.25, 14.75, 3.5, 13.5), (13, 4),
              (14.25, 2.75, 15.5, 4), (20, 8.5), (21.25, 9.75, 20, 11), (11, 20), cerrar=True)
        trazo((8, 9), (15, 16))
        trazo((11, 20), (21, 20))
    elif name == "cursor":
        trazo((4.5, 3), (20, 11), (13.25, 13.25), (10, 20.5), cerrar=True)
        trazo((13.25, 13.25), (18.75, 20.5))
    elif name == "pixelate":
        for x, y, lado in ((3, 3, 7.5), (13, 3, 4), (18.5, 3, 3),
                           (13, 8.5, 3), (18, 8, 3.5), (3, 13, 4),
                           (8.5, 13, 3), (3, 18.5, 3), (8, 18, 3.5), (13.5, 13.5, 7.5)):
            p.fillPath(_rr(x, y, lado, lado, 0.6), color)
    elif name == "blur":
        # El tamaño de los puntos se desvanece hacia el borde.
        for i in range(-2, 3):
            for j in range(-2, 3):
                distancia = i * i + j * j
                if distancia <= 5:
                    punto(12 + i * 4.25, 12 + j * 4.25, 2.05 - 0.26 * distancia)
    elif name == "outside":
        q = _rr(2, 3.5, 20, 17, 2.5)
        q.addEllipse(QPointF(12, 12), 5.75, 5.75)
        p.fillPath(q, color)
    elif name == "redact":
        trazo((4, 5), (15, 5))
        p.fillPath(_rr(2.5, 8.75, 19, 6.5, 1.25), color)
        trazo((4, 19), (11, 19))
        trazo((15, 19), (20, 19))
    elif name == "qr":
        for x, y in ((3, 3), (14, 3), (3, 14)):
            caja(x, y, 7, 7, 1)
        for x, y in ((13, 13), (19, 13), (16, 16), (13, 19), (19, 19)):
            p.fillPath(_rr(x, y, 2.75, 2.75, 0.3), color)
    elif name == "dropper":
        trazo((12, 7.5), (4, 15.5), (3, 21), (8.5, 20), (16.5, 12))
        trazo((10, 5.5), (18.5, 14))
        trazo((11.75, 7.75), (16, 3.5), (19.75, -0.25, 24.25, 4.25, 20.5, 8),
              (16.25, 12.25), solido=True)
    elif name == "frame":
        caja(2.5, 3.75, 19, 16.5, 2.5)
        caja(6.75, 8, 10.5, 8, 0.75)
    elif name == "pin":
        trazo((8, 3), (16, 3), (15.25, 10), (18.5, 14.5), (5.5, 14.5), (8.75, 10), cerrar=True)
        trazo((12, 14.5), (12, 21.5))
    elif name == "join":
        caja(3.75, 3, 16.5, 6.75, 1.5)
        caja(3.75, 14.25, 16.5, 6.75, 1.5)
        trazo((12, 9.75), (12, 14.25))
    elif name == "shield":
        trazo((12, 2.5), (20, 5.75), (20, 14.5, 18, 18, 12, 21.5),
              (6, 18, 4, 14.5, 4, 5.75), cerrar=True)
        trazo((8, 11.75), (10.75, 14.5), (16, 9))
    elif name == "step":
        p.drawPath(_circle(12, 12, 9.25))
        trazo((9.5, 9.5), (12.5, 7.25), (12.5, 16.75))
        trazo((9.75, 16.75), (15.25, 16.75))
    elif name == "lasso":
        trazo((6, 15.5), (0, 12, 2, 4, 12, 4), (24, 4, 25, 16.5, 11, 16.5))
        p.drawPath(_circle(8.5, 16.5, 2.5))
        trazo((10.25, 18.25), (12, 21.5, 17, 20.5))
    elif name == "export":
        trazo((12, 14.75), (12, 3))
        trazo((6.75, 8.25), (12, 3), (17.25, 8.25))
        trazo((3.75, 13.5), (3.75, 18.25), (3.75, 20.25, 5.75, 20.25),
              (18.25, 20.25), (20.25, 20.25, 20.25, 18.25), (20.25, 13.5))
    elif name == "print":
        trazo((6.75, 8), (6.75, 3), (17.25, 3), (17.25, 8))
        trazo((6.75, 17), (4.5, 17), (2.5, 17, 2.5, 15), (2.5, 10),
              (2.5, 8, 4.5, 8), (19.5, 8), (21.5, 8, 21.5, 10),
              (21.5, 15), (21.5, 17, 19.5, 17), (17.25, 17))
        caja(6.75, 13, 10.5, 8, 0.75)
    elif name == "video":
        caja(2.5, 5.25, 12.75, 13.5, 2.75)
        trazo((15.25, 10), (21.5, 6.5), (21.5, 17.5), (15.25, 14))
    elif name == "play":
        trazo((6.5, 5.5), (6.5, 3.5, 8.25, 4.5), (19.25, 11),
              (21, 12, 19.25, 13), (8.25, 19.5), (6.5, 20.5, 6.5, 18.5), solido=True)
    elif name == "pause":
        for x in (5.75, 14):
            p.fillPath(_rr(x, 4.5, 4.25, 15, 1.25), color)
    elif name == "stop":
        p.fillPath(_rr(5.25, 5.25, 13.5, 13.5, 2), color)
    elif name == "mic":
        caja(8.75, 2.5, 6.5, 11, 3.25)
        trazo((5, 10.5), (5, 20, 19, 20, 19, 10.5))
        trazo((12, 17.625), (12, 21.5))
    elif name == "speaker":
        trazo((2.75, 9), (6.5, 9), (11.5, 4.75), (11.5, 19.25), (6.5, 15), (2.75, 15), cerrar=True)
        trazo((15.5, 9), (18, 12, 15.5, 15))
        trazo((18.75, 5.75), (22.5, 9, 22.5, 15, 18.75, 18.25))
    elif name == "range":
        for x, dx in ((3.5, 1), (20.5, -1)):
            trazo((x + 3.5 * dx, 4.5), (x, 4.5), (x, 19.5), (x + 3.5 * dx, 19.5))
        trazo((8, 12), (16, 12))
        trazo((10, 9.5), (7.5, 12), (10, 14.5))
        trazo((14, 9.5), (16.5, 12), (14, 14.5))
    elif name == "speed":
        trazo((4.9, 18.5), (2.75, 16.25, 2.75, 13.25), (2.75, 8, 7, 4, 12, 4), (17, 4, 21.25, 8, 21.25, 13.25),
              (21.25, 16.25, 19.1, 18.5))
        trazo((12, 13.75), (16.25, 9.25))
        punto(12, 13.75, 1.75)
    elif name == "mute":
        trazo((2.75, 9), (6.5, 9), (11.5, 4.75), (11.5, 19.25), (6.5, 15), (2.75, 15), cerrar=True)
        trazo((15.75, 9.25), (21.25, 14.75))
        trazo((21.25, 9.25), (15.75, 14.75))
    elif name == "split":
        for y in (6, 18):
            p.drawPath(_circle(5.5, y, 2.75))
        trazo((7.75, 7.75), (20.5, 18.25))
        trazo((7.75, 16.25), (20.5, 5.75))
    elif name in ("before", "after"):
        p.save()
        if name == "after":
            p.translate(24, 0)
            p.scale(-1, 1)
        p.fillPath(_rr(13.5, 4.5, 8, 15, 1.75), color)
        trazo((10, 12), (2.75, 12))
        trazo((6.25, 8.25), (2.5, 12), (6.25, 15.75))
        p.restore()
    elif name in ("prev", "next"):
        p.save()
        if name == "next":
            p.translate(24, 0)
            p.scale(-1, 1)
        trazo((6, 5.5), (6, 18.5))
        trazo((18, 6), (18, 5, 17, 5.6), (9.75, 11.2), (9, 12, 9.75, 12.8), (17, 18.4), (18, 19, 18, 18), cerrar=True, solido=True)
        p.restore()
    elif name in ("undo", "redo"):
        p.save()
        if name == "redo":
            p.translate(24, 0)
            p.scale(-1, 1)
        trazo((8.5, 4.5), (3.25, 9.75), (8.5, 15))
        trazo((3.25, 9.75), (15.5, 9.75), (22.5, 9.75, 22.5, 19.5, 15.5, 19.5), (11, 19.5))
        p.restore()
    elif name in ("turn_left", "turn_right"):
        p.save()
        if name == "turn_right":
            p.translate(24, 0)
            p.scale(-1, 1)
        caja(8.5, 10.5, 12.5, 10.5, 1.75)
        trazo((15.5, 6.5), (15.5, 4, 13, 3.75), (7, 3.75), (3.75, 3.75, 3.75, 7), (3.75, 12.5))
        trazo((0.75, 9.75), (3.75, 12.75), (6.75, 9.75))
        p.restore()
    elif name == "save":
        trazo((3.75, 18.25), (3.75, 5.75), (3.75, 3.75, 5.75, 3.75),
              (15.75, 3.75), (20.25, 8.25), (20.25, 18.25), (20.25, 20.25, 18.25, 20.25),
              (5.75, 20.25), (3.75, 20.25, 3.75, 18.25), cerrar=True)
        trazo((8, 3.75), (8, 9), (14, 9), (14, 3.75))
        trazo((8, 20.25), (8, 13.5), (16, 13.5), (16, 20.25))
    elif name == "info":
        p.drawPath(_circle(12, 12, 9.25))
        trazo((10.5, 11.5), (12, 11.5), (12, 16.5), (13.5, 16.5))
    elif name == "warning":
        trazo((10.5, 4.5), (12, 2, 13.5, 4.5), (21.25, 18),
              (22.5, 20.25, 20, 20.25), (4, 20.25), (1.5, 20.25, 2.75, 18), cerrar=True)
        trazo((12, 9), (12, 13.25))
    elif name == "image":
        caja(2.5, 4, 19, 16, 2.5)
        punto(8, 9, 1.75)
        trazo((3, 18), (8, 13.5), (11, 16), (16.5, 10), (21.5, 15))
    elif name == "sparkle":
        trazo((10.5, 4), (12, 11.5, 19, 13), (12, 14.5, 10.5, 21.5),
              (9, 14.5, 2, 13), (9, 11.5, 10.5, 4), cerrar=True)
        trazo((19, 2.5), (19, 7.5))
        trazo((16.5, 5), (21.5, 5))
    elif name == "zoom":
        p.drawPath(_circle(10.25, 10.25, 7.25))
        trazo((15.5, 15.5), (21, 21))
    elif name in ("plus", "minus"):
        trazo((4.5, 12), (19.5, 12))
        if name == "plus":
            trazo((12, 4.5), (12, 19.5))
    elif name == "sun":
        p.drawPath(_circle(12, 12, 4.25))
        for i in range(8):
            a = math.pi * i / 4
            trazo(*[(12 + r * math.cos(a), 12 + r * math.sin(a)) for r in (7.5, 9.75)])
    elif name == "moon":
        trazo((20, 14.5), (15.5, 16.5, 9, 14, 9, 8.5), (9, 6.5, 9.5, 5, 10.25, 3.5),
              (6, 4.25, 3.25, 8, 3.25, 12), (3.25, 17, 7.25, 20.75, 12, 20.75), (15.75, 20.75, 18.75, 18.25, 20, 14.5), cerrar=True)
    elif name == "keyboard":
        caja(2.5, 5.75, 19, 12.5)
        for x in (6.25, 10, 14, 17.75):
            punto(x, 10, 1.05)
        trazo((8, 14.25), (16, 14.25))
    elif name == "back":
        trazo((10.5, 5.5), (4, 12), (10.5, 18.5))
        trazo((4.5, 12), (20, 12))
    elif name == "more":
        for x in (5.5, 12, 18.5):
            punto(x, 12, 1.7)
    elif name == "duplicate":
        caja(4, 4, 11, 11, 1.75)
        trazo((9, 19.75), (18, 19.75), (19.75, 19.75, 19.75, 18), (19.75, 9))
    elif name == "layers":
        trazo((12, 4), (20.5, 8.5), (12, 13), (3.5, 8.5), cerrar=True)
        trazo((3.5, 13), (12, 17.5), (20.5, 13))
    elif name == "fit":
        for x, y, dx, dy in ((4, 4, 1, 1), (20, 4, -1, 1), (4, 20, 1, -1), (20, 20, -1, -1)):
            trazo((x, y + 5 * dy), (x, y), (x + 5 * dx, y))
    else:
        p.drawPath(_circle(12, 12, 8.5))


def pixmap(name: str, color: str = "text", size: int = 20, stroke: float = 1.7, dpr: float = 2.0) -> QPixmap:
    """`color`: un nombre de la paleta (theme.COLORS) o #rrggbb."""
    return _pixmap(name, theme.color(color), size, stroke, dpr)


@lru_cache(maxsize=512)
def _pixmap(name: str, color: str, size: int, stroke: float, dpr: float) -> QPixmap:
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


@lru_cache(maxsize=256)
def _padded(name: str, color: str, size: int, stroke: float, pad: int) -> QPixmap:
    drawn = _pixmap(name, color, size, stroke, 2.0)
    if not pad:
        return drawn
    out = QPixmap((size + pad) * 2, size * 2)
    out.setDevicePixelRatio(2.0)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, drawn)
    p.end()
    return out


def icon(name: str, color: str = "text", size: int = 20, stroke: float = 1.7, checked: str = "", active: str = "",
         off: str = "off", pad: int = 0) -> QIcon:
    """`pad`: hueco a la derecha, para separarlo del texto de un botón. Otros colores: `checked`, botón marcado; `active`, opción de menú señalada; `off`, desactivado."""
    def pixmap(name: str, color: str, size: int, stroke: float) -> QPixmap:
        return _padded(name, theme.color(color), size, stroke, pad)

    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, stroke), QIcon.Mode.Normal, QIcon.State.Off)
    ic.addPixmap(pixmap(name, off, size, stroke), QIcon.Mode.Disabled, QIcon.State.Off)
    if checked:
        for mode in (QIcon.Mode.Normal, QIcon.Mode.Active):
            ic.addPixmap(pixmap(name, checked, size, stroke), mode, QIcon.State.On)
    if active:
        for mode in (QIcon.Mode.Active, QIcon.Mode.Selected):
            ic.addPixmap(pixmap(name, active, size, stroke), mode, QIcon.State.Off)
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
    p.setPen(QPen(QColor("#161A18"), 3))
    p.setBrush(QColor("#FFCF24"))
    p.drawRoundedRect(QRectF(3, 3, 94, 94), 21, 21)
    p.setPen(QPen(QColor("#161A18"), 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for x, y, dx, dy in ((21, 21, 16, 16), (79, 21, -16, 16), (21, 79, 16, -16), (79, 79, -16, -16)):
        p.drawPath(_poly([(x + dx, y), (x, y), (x, y + dy)]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#161A18"))
    p.drawPath(_poly([(35, 32), (69, 49), (55, 53), (64, 65), (56, 70), (47, 57), (39, 69)], close=True))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm
