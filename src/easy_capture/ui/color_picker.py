"""Cuentagotas: elegir un píxel de la pantalla con una lupa."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter

from ..i18n import tr
from .overlay import ARROWS, RegionOverlay


def color_texts(color: QColor) -> tuple[str, str]:
    """(HEX, RGB)"""
    return color.name().upper(), f"rgb({color.red()}, {color.green()}, {color.blue()})"


class ColorOverlay(RegionOverlay):
    """Pantalla congelada con una lupa; entrega el píxel como un rectángulo de 1 × 1."""

    def __init__(self, shot, monitor, parent=None, **_options):
        super().__init__(shot, monitor, parent, shapes=False)
        self.setWindowTitle(tr("Easy Capture — cuentagotas"))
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
        elif event.key() in ARROWS and self._pixel:
            dx, dy = ARROWS[event.key()]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self._set_pixel(self._pixel[0] + dx * step, self._pixel[1] + dy * step)

    def _hint(self) -> str:
        return tr("Clic: copiar el color  ·  Flechas: afinar  ·  Mayús: de 10 en 10  ·  Esc: cancelar")

    # --- pintura ------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Sin oscurecer: los colores tienen que verse como son
        p.drawImage(QRectF(0, 0, self._logical_w, self._logical_h), self._qimg)
        self._paint_bar(p)
        if self._pixel:
            color = self.color()
            self._paint_loupe(p, *self._pixel, color, *color_texts(color))
        p.end()
