"""Cuentagotas: elegir un píxel de la pantalla con una lupa."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPainterPath, QPen

from .overlay import RegionOverlay
from .theme import preferred_font

_SIDE = 15  # píxeles que se ven en la lupa (impar: el elegido queda en el centro)
_CELL = 11.0  # tamaño de cada uno en la lupa
_ARROWS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}


def color_texts(color: QColor) -> tuple[str, str]:
    """(HEX, RGB)"""
    return color.name().upper(), f"rgb({color.red()}, {color.green()}, {color.blue()})"


class ColorOverlay(RegionOverlay):
    """Pantalla congelada con una lupa; entrega el píxel como un rectángulo de 1 × 1."""

    def __init__(self, shot, monitor, parent=None, **_options):
        super().__init__(shot, monitor, parent, shapes=False)
        self.setWindowTitle("Easy Capture — cuentagotas")
        self._pixel: tuple[int, int] | None = None  # dentro de este monitor
        pos = QCursor.pos()
        if self._screen.geometry().contains(pos):
            self._point_at(QPointF(pos - self._screen.geometry().topLeft()))

    def _point_at(self, pos: QPointF) -> None:
        self._set_pixel(int(pos.x() * self._rx), int(pos.y() * self._ry))

    def _set_pixel(self, x: int, y: int) -> None:
        self._pixel = max(0, min(self._qimg.width() - 1, x)), max(0, min(self._qimg.height() - 1, y))
        self.update()

    def color(self) -> QColor | None:
        return self._qimg.pixelColor(*self._pixel) if self._pixel else None

    def _choose(self) -> None:
        if self._pixel:
            x, y = self.monitor.left + self._pixel[0], self.monitor.top + self._pixel[1]
            self._finish((x, y, x + 1, y + 1))

    # --- eventos ------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._point_at(event.position())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            # Sin mover la lupa: puede haberse afinado con las flechas
            if self._pixel is None:
                self._point_at(event.position())
            self._choose()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._pixel = None  # el ratón está en otra pantalla
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._choose()
        elif event.key() in _ARROWS and self._pixel:
            dx, dy = _ARROWS[event.key()]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self._set_pixel(self._pixel[0] + dx * step, self._pixel[1] + dy * step)

    # --- pintura ------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Sin oscurecer: los colores tienen que verse como son
        p.drawImage(QRectF(0, 0, self._logical_w, self._logical_h), self._qimg)
        self._paint_pill(p, "Clic para copiar el color   ·   Flechas para afinar   ·   Esc para cancelar")
        if self._pixel:
            self._paint_loupe(p)
        p.end()

    def _paint_loupe(self, p: QPainter) -> None:
        px, py = self._pixel
        color = self.color()
        size, foot, gap = _SIDE * _CELL, 58.0, 22.0
        x, y = (px + 0.5) / self._rx + gap, (py + 0.5) / self._ry + gap
        if x + size > self._logical_w - 6:
            x -= size + 2 * gap
        if y + size + foot > self._logical_h - 6:
            y -= size + foot + 2 * gap
        box = QRectF(x, y, size, size + foot)
        shape = QPainterPath()
        shape.addRoundedRect(box, 12, 12)
        p.save()
        p.setClipPath(shape)
        p.fillRect(box, QColor(14, 17, 26))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        half = _SIDE // 2
        for row in range(_SIDE):
            for col in range(_SIDE):
                sx, sy = px + col - half, py + row - half
                if self._qimg.valid(sx, sy):
                    p.fillRect(QRectF(x + col * _CELL, y + row * _CELL, _CELL, _CELL), self._qimg.pixelColor(sx, sy))
        p.setPen(QPen(QColor(128, 128, 128, 60), 1))
        for i in range(1, _SIDE):
            p.drawLine(QPointF(x + i * _CELL, y), QPointF(x + i * _CELL, y + size))
            p.drawLine(QPointF(x, y + i * _CELL), QPointF(x + size, y + i * _CELL))
        p.restore()

        # El píxel elegido, con doble borde para que se vea sobre cualquier color
        cell = QRectF(x + half * _CELL, y + half * _CELL, _CELL, _CELL)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#000000"), 3.4))
        p.drawRect(cell)
        p.setPen(QPen(QColor("#FFFFFF"), 1.6))
        p.drawRect(cell)

        p.setPen(QPen(QColor(255, 255, 255, 90), 1.2))
        p.drawPath(shape)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(x + 11, y + size + 12, 34, 34), 7, 7)
        hex_text, rgb_text = color_texts(color)
        font = QFont(preferred_font())
        for text, top, points, tint in ((hex_text, 9, 11.0, "#FFFFFF"), (rgb_text, 30, 8.5, "#B9C3DA")):
            font.setPointSizeF(points)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor(tint))
            p.drawText(QRectF(x + 54, y + size + top, size - 58, 20), Qt.AlignmentFlag.AlignVCenter, text)
