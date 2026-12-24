"""Selector de región: superposición a pantalla completa sobre una captura congelada."""
from __future__ import annotations

from typing import Callable

from PIL import Image
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .. import screen_capture, winapi
from ..screen_capture import DesktopShot
from .theme import COLORS, preferred_font

DIM = QColor(7, 9, 16, 135)
ACCENT = QColor(93, 124, 255)
ACCENT_LIGHT = QColor(168, 186, 255)


def pil_to_qimage(img: Image.Image) -> QImage:
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return qimg.copy()


class RegionOverlay(QWidget):
    """Ventana de selección de una pantalla concreta."""

    selected = Signal(object, object)  # (l, t, r, b) y contorno (o None), físicos globales
    cancelled = Signal()
    shape_changed = Signal(bool)  # True: forma libre

    def __init__(self, shot: DesktopShot, monitor: winapi.MonitorInfo, parent: QWidget | None = None,
                 *, freeform: bool = False, shapes: bool = True):
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.shot = shot
        self.monitor = monitor
        self.setWindowTitle("Easy Capture — seleccionar región")
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        # Buscar la pantalla Qt que corresponde a este monitor de GDI
        target_screen = None
        for sc in QGuiApplication.screens():
            if sc.name().lower() == (monitor.device or "").lower():
                target_screen = sc
                break
        if target_screen is None:
            cx = (monitor.left + monitor.right) // 2
            cy = (monitor.top + monitor.bottom) // 2
            for sc in QGuiApplication.screens():
                g = sc.geometry()
                if g.left() <= cx < g.left() + g.width() and g.top() <= cy < g.top() + g.height():
                    target_screen = sc
                    break
        if target_screen is None:
            target_screen = QGuiApplication.primaryScreen()
        self._screen = target_screen
        self._set_cover_geometry()

        crop = shot.crop_physical(monitor.rect).convert("RGB")
        self._qimg = pil_to_qimage(crop)

        self.freeform = freeform
        self._shapes = shapes  # ¿se ofrece cambiar de forma?
        self._path: list[QPointF] = []
        self._dragging = False
        self._start: QPointF | None = None
        self._current: QPointF | None = None
        self._done = False

    def _set_cover_geometry(self) -> None:
        geo = self._screen.geometry()
        self.setGeometry(geo)
        self._logical_w = max(1, geo.width())
        self._logical_h = max(1, geo.height())
        self._rx = self.monitor.width / self._logical_w
        self._ry = self.monitor.height / self._logical_h

    # --- mapeo lógico -> físico -------------------------------------------
    def _to_physical(self, pts: list[tuple[float, float]]) -> tuple[int, int, int, int]:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        l = self.monitor.left + int(round(min(xs) * self._rx))
        t = self.monitor.top + int(round(min(ys) * self._ry))
        r = self.monitor.left + int(round(max(xs) * self._rx))
        b = self.monitor.top + int(round(max(ys) * self._ry))
        l = max(self.monitor.left, min(self.monitor.right, l))
        r = max(self.monitor.left, min(self.monitor.right, r))
        t = max(self.monitor.top, min(self.monitor.bottom, t))
        b = max(self.monitor.top, min(self.monitor.bottom, b))
        return l, t, r, b

    def _clamp(self, pos: QPointF) -> QPointF:
        return QPointF(max(0.0, min(float(self._logical_w), pos.x())), max(0.0, min(float(self._logical_h), pos.y())))

    # --- forma: rectángulo o libre
    def set_freeform(self, on: bool) -> None:
        self.freeform = on
        self.update()

    def _shape_buttons(self) -> list[tuple[QRectF, bool, str]]:
        """Botones para cambiar de forma: (zona, ¿libre?, texto)."""
        if not self._shapes:
            return []
        w, h, y = 124.0, 34.0, 74.0
        x = self._logical_w / 2.0 - w
        return [(QRectF(x, y, w, h), False, "Rectángulo"), (QRectF(x + w, y, w, h), True, "Forma libre")]

    def _shape_at(self, pos: QPointF) -> bool | None:
        return next((free for rect, free, _text in self._shape_buttons() if rect.contains(pos)), None)

    def _add_point(self, pos: QPointF) -> None:
        if not self._path or (pos - self._path[-1]).manhattanLength() >= 2:
            self._path.append(pos)

    def _finish_freeform(self) -> bool:
        """Entrega el contorno; False si es demasiado pequeño para ser una forma."""
        box = QPolygonF(self._path).boundingRect()
        if len(self._path) < 3 or box.width() < 4 or box.height() < 4:
            return False
        rect = self._to_physical([(box.left(), box.top()), (box.right(), box.bottom())])
        self._finish(rect, [(self.monitor.left + pt.x() * self._rx, self.monitor.top + pt.y() * self._ry)
                            for pt in self._path])
        return True

    def _selection_rect(self) -> QRectF | None:
        if not (self._dragging and self._start is not None and self._current is not None):
            return None
        r = QRectF(self._start, self._current).normalized()
        return r

    # --- eventos ------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._set_cover_geometry()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def enterEvent(self, event) -> None:  # noqa: N802
        if not self._dragging and not self._done:
            self.grabKeyboard()
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.raise_()
        super().enterEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            shape = self._shape_at(event.position())
            if shape is not None:
                self.shape_changed.emit(shape)
                return
            self._dragging = True
            self._path = [self._clamp(event.position())]
            self._start = event.position()
            self._current = event.position()
            self.update()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = self._clamp(event.position())
        self._current = pos
        if not self._dragging:
            self._start = None
            over = self._shape_at(pos) is not None
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.CrossCursor)
        elif self.freeform:
            self._add_point(pos)
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._dragging:
            return
        self._dragging = False
        self._current = self._clamp(event.position())
        if self.freeform:
            self._add_point(self._current)
            if not self._finish_freeform():
                self._path = []  # un clic suelto: se puede volver a dibujar
                self.update()
            return
        rect = QRectF(self._start, self._current).normalized() if self._start is not None else None
        self.update()
        if rect is not None and rect.width() >= 4 and rect.height() >= 4:
            self._finish(self._to_physical([(rect.left(), rect.top()), (rect.right(), rect.bottom())]))
        else:
            # Un clic sencillo captura toda la pantalla pulsada
            self._finish((self.monitor.left, self.monitor.top, self.monitor.right, self.monitor.bottom))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
        elif event.key() == Qt.Key.Key_Space and self._shapes:
            if not self._dragging:
                self.shape_changed.emit(not self.freeform)
        elif self.freeform:
            super().keyPressEvent(event)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            rect = self._selection_rect()
            if rect is not None and rect.width() >= 4 and rect.height() >= 4:
                self._finish(self._to_physical([(rect.left(), rect.top()), (rect.right(), rect.bottom())]))
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._done:
            self._done = True
            self.cancelled.emit()
        super().closeEvent(event)

    def _finish(self, rect: tuple[int, int, int, int], points: list[tuple[float, float]] | None = None) -> None:
        if self._done:
            return
        self._done = True
        self.selected.emit(rect, points)

    def _cancel(self) -> None:
        if self._done:
            return
        self._done = True
        self.cancelled.emit()

    # --- pintura ------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        # Fondo: captura congelada de esta pantalla
        p.drawImage(QRectF(0, 0, self._logical_w, self._logical_h), self._qimg)

        sel = self._selection_rect()
        full = QRectF(0, 0, self._logical_w, self._logical_h)
        if self.freeform and self._dragging and len(self._path) > 1:
            self._paint_freeform(p, full)
            p.end()
            return
        if sel is None or sel.width() < 1 or sel.height() < 1:
            p.fillRect(full, DIM)
            self._paint_crosshair(p)
            self._paint_hint(p)
            self._paint_shape_buttons(p)
            p.end()
            return

        # Oscurecer todo menos la selección
        clip = QPainterPath()
        clip.addRect(full)
        hole = QPainterPath()
        hole.addRect(sel)
        p.fillPath(clip.subtracted(hole), DIM)

        # Marco de selección
        pen = QPen(ACCENT_LIGHT, 1.6)
        pen.setCosmetic(False)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(sel.adjusted(0.5, 0.5, -0.5, -0.5))

        # Guías exteriores
        guide = QPen(QColor(168, 186, 255, 70), 1.0)
        p.setPen(guide)
        p.drawLine(QPointF(0, sel.top()), QPointF(sel.left(), sel.top()))
        p.drawLine(QPointF(sel.right(), sel.top()), QPointF(self._logical_w, sel.top()))
        p.drawLine(QPointF(0, sel.bottom()), QPointF(sel.left(), sel.bottom()))
        p.drawLine(QPointF(sel.right(), sel.bottom()), QPointF(self._logical_w, sel.bottom()))
        p.drawLine(QPointF(sel.left(), 0), QPointF(sel.left(), sel.top()))
        p.drawLine(QPointF(sel.left(), sel.bottom()), QPointF(sel.left(), self._logical_h))
        p.drawLine(QPointF(sel.right(), 0), QPointF(sel.right(), sel.top()))
        p.drawLine(QPointF(sel.right(), sel.bottom()), QPointF(sel.right(), self._logical_h))

        # Esquinas resaltadas
        p.setPen(QPen(QColor("#FFFFFF"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        L = 10.0
        for cx, cy, dx, dy in (
            (sel.left(), sel.top(), 1, 1),
            (sel.right(), sel.top(), -1, 1),
            (sel.left(), sel.bottom(), 1, -1),
            (sel.right(), sel.bottom(), -1, -1),
        ):
            p.drawLine(QPointF(cx, cy), QPointF(cx + dx * L, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * L))

        # Etiqueta con el tamaño en píxeles físicos
        phys = self._to_physical([(sel.left(), sel.top()), (sel.right(), sel.bottom())])
        label = f"{phys[2] - phys[0]} × {phys[3] - phys[1]}"
        self._paint_badge(p, sel, label)
        p.end()

    def _paint_freeform(self, p: QPainter, full: QRectF) -> None:
        shape = QPainterPath()
        shape.setFillRule(Qt.FillRule.OddEvenFill)  # igual que el recorte final
        shape.addPolygon(QPolygonF(self._path))
        shape.closeSubpath()
        dim = QPainterPath()
        dim.addRect(full)
        p.fillPath(dim.subtracted(shape), DIM)
        p.setBrush(Qt.BrushStyle.NoBrush)
        # La línea que cerrará la forma, discontinua
        p.setPen(QPen(QColor(168, 186, 255, 150), 1.4, Qt.PenStyle.DashLine))
        p.drawLine(self._path[-1], self._path[0])
        p.setPen(QPen(ACCENT_LIGHT, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline(QPolygonF(self._path))

    def _paint_shape_buttons(self, p: QPainter) -> None:
        buttons = self._shape_buttons()
        if not buttons:
            return
        box = buttons[0][0].united(buttons[1][0])
        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.setBrush(QColor(14, 17, 26, 225))
        p.drawRoundedRect(box.adjusted(-3, -3, 3, 3), 10, 10)
        for rect, free, text in buttons:
            active = free == self.freeform
            if active:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(ACCENT)
                p.drawRoundedRect(rect, 8, 8)
            p.setPen(QColor("#FFFFFF" if active else "#B9C3DA"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_badge(self, p: QPainter, sel: QRectF, text: str) -> None:
        font = QFont(preferred_font())
        font.setPointSizeF(10.0)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 20
        th = fm.height() + 10
        x = sel.left()
        y = sel.top() - th - 8
        if y < 8:
            y = sel.top() + 8
        if x + tw > self._logical_w - 6:
            x = max(6.0, self._logical_w - tw - 6)
        if x < sel.left():
            x = sel.left() + 6
        if x + tw > sel.right() - 4:
            x = max(4.0, min(x, sel.right() - tw - 4))
        box = QRectF(x, y, tw, th)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(17, 22, 38, 235))
        p.drawRoundedRect(box, 7, 7)
        p.setPen(QPen(QColor(93, 124, 255, 170), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        p.setPen(QColor("#F2F5FF"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_crosshair(self, p: QPainter) -> None:
        if self._current is None:
            return
        p.setPen(QPen(QColor(255, 255, 255, 60), 1.0))
        p.drawLine(QPointF(self._current.x(), 0), QPointF(self._current.x(), self._logical_h))
        p.drawLine(QPointF(0, self._current.y()), QPointF(self._logical_w, self._current.y()))

    def _paint_hint(self, p: QPainter) -> None:
        text = "Arrastra para seleccionar la región   ·   Clic para capturar esta pantalla   ·   Esc para cancelar"
        if self.freeform:
            text = "Dibuja el contorno de lo que quieras capturar y suelta   ·   Esc para cancelar"
        self._paint_pill(p, text)

    def _paint_pill(self, p: QPainter, text: str) -> None:
        """Instrucciones, arriba en el centro."""
        font = QFont(preferred_font())
        font.setPointSizeF(10.0)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 36
        th = fm.height() + 18
        x = (self._logical_w - tw) / 2.0
        y = 26.0
        box = QRectF(x, y, tw, th)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(14, 17, 26, 215))
        p.drawRoundedRect(box, th / 2.0, th / 2.0)
        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), th / 2.0, th / 2.0)
        p.setPen(QColor("#E9EDF7"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class RegionSelector(QObject):
    """Controla las superposiciones de todas las pantallas y entrega la región elegida."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._overlays: list[RegionOverlay] = []
        self._shot: DesktopShot | None = None
        self._callback: Callable[[tuple | None], None] | None = None

    @property
    def active(self) -> bool:
        return bool(self._overlays)

    def start(self, callback: Callable[[tuple | None], None], *, freeform: bool = False, shapes: bool = True,
              overlay: type[RegionOverlay] = RegionOverlay) -> bool:
        """Llama a `callback` con (captura, rectángulo, contorno o None), o con None si se cancela.

        `shapes`: permite cambiar entre rectángulo y forma libre.
        `overlay`: ventana con la que se elige (el cuentagotas tiene la suya)."""
        try:
            shot = screen_capture.capture_desktop()
        except Exception:
            callback(None)
            return False
        self._shot = shot
        self._callback = callback
        self._overlays = []
        for monitor in winapi.monitors():
            ov = overlay(shot, monitor, freeform=freeform, shapes=shapes)
            ov.shape_changed.connect(self._on_shape_changed)
            ov.selected.connect(self._on_selected)
            ov.cancelled.connect(self._on_cancelled)
            self._overlays.append(ov)
        for ov in self._overlays:
            ov.show()
        cx, cy = winapi.get_cursor_pos()
        active = self._overlays[0]
        for ov in self._overlays:
            if ov.monitor.left <= cx < ov.monitor.right and ov.monitor.top <= cy < ov.monitor.bottom:
                active = ov
                break
        for ov in self._overlays:
            if ov is not active:
                ov.raise_()
        active.raise_()
        active.activateWindow()
        active.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        active.grabKeyboard()
        return True

    def _on_shape_changed(self, freeform: bool) -> None:
        for ov in self._overlays:
            ov.set_freeform(freeform)

    def _close_all(self) -> None:
        overlays = self._overlays
        self._overlays = []
        for ov in overlays:
            try:
                ov.releaseKeyboard()
            except Exception:
                pass
            ov.hide()
            ov.deleteLater()

    def _on_selected(self, rect, points=None) -> None:
        shot, cb = self._shot, self._callback
        self._shot = None
        self._callback = None
        self._close_all()
        if cb is not None and shot is not None:
            cb((shot, tuple(int(v) for v in rect), points))

    def _on_cancelled(self) -> None:
        cb = self._callback
        self._shot = None
        self._callback = None
        self._close_all()
        if cb is not None:
            cb(None)
