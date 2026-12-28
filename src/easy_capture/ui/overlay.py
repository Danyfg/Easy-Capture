"""Selector de región: superposición a pantalla completa sobre una captura congelada."""
from __future__ import annotations

from typing import Callable

from PIL import Image
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .. import screen_capture, winapi
from ..screen_capture import DesktopShot
from . import icons
from .theme import COLORS, preferred_font

DIM = QColor(7, 9, 16, 135)
ACCENT = QColor(93, 124, 255)
ACCENT_LIGHT = QColor(168, 186, 255)

LOUPE_SIDE = 15  # píxeles que se ven en la lupa (impar: el elegido queda en el centro)
LOUPE_CELL = 11.0  # tamaño de cada uno en la lupa
ARROWS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
Box = tuple[int, int, int, int]  # izquierda, arriba, derecha, abajo

ACTIONS = (("copy", "Copiar", "copy"), ("save", "Guardar", "save"), ("edit", "Editar", "pen"))
VIDEO_ACTIONS = (("save", "Usar esta zona", "check"),)
_EDGE_CURSORS = {
    "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
    "lt": Qt.CursorShape.SizeFDiagCursor, "rb": Qt.CursorShape.SizeFDiagCursor,
    "rt": Qt.CursorShape.SizeBDiagCursor, "lb": Qt.CursorShape.SizeBDiagCursor,
    "move": Qt.CursorShape.SizeAllCursor,
}


def target_chain(layers: list[tuple[Box, list[Box]]], x: int, y: int, screen: Box) -> list[Box]:
    """Lo que se puede elegir en un punto, de dentro afuera: panel, ventana y pantalla entera."""
    def clip(box: Box) -> Box:
        return max(box[0], screen[0]), max(box[1], screen[1]), min(box[2], screen[2]), min(box[3], screen[3])

    chain: list[Box] = []
    for window, panes in layers:
        if window[0] <= x < window[2] and window[1] <= y < window[3]:
            inside = [box for box in panes if box[0] <= x < box[2] and box[1] <= y < box[3]]
            inside.sort(key=lambda box: (box[2] - box[0]) * (box[3] - box[1]))
            chain = [clip(box) for box in (*inside, window)]
            break  # la primera es la que está delante
    return list(dict.fromkeys((*chain, screen)))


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
                 *, freeform: bool = False, shapes: bool = True, adjust: bool = False, loupe: bool = False,
                 layers: list[tuple[Box, list[Box]]] | None = None, last: Box | None = None):
        """`adjust`: la zona se puede retocar y se confirma con los botones; si no, se entrega al soltar.
        `layers`: ventanas y paneles que se resaltan bajo el ratón (winapi.window_layers).
        `last`: zona de la vez anterior (física, global), que se recupera con R."""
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
        self.action = "save"  # save | copy | edit
        self.peers: list[RegionOverlay] = [self]  # las de todas las pantallas
        self._adjust = adjust
        self._loupe = loupe
        self._layers = layers or []
        self._last = last
        self._chain: list[Box] = []  # lo que hay bajo el ratón, de dentro afuera
        self._level = 0
        self._kept: Box | None = None  # lo elegido con la rueda
        # Zona ya elegida, pendiente de confirmar. En píxeles físicos dentro de este monitor
        self._sel: Box | None = None
        self._outline: list[tuple[float, float]] | None = None  # contorno, si es de forma libre
        self._grip = ""  # parte que se está arrastrando: "move", "l", "rb"...
        self._grip_from: tuple[tuple[int, int], Box, list[tuple[float, float]] | None] | None = None
        self._pressed = ""  # botón pulsado
        self._hover_button = ""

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
        self._drop_selection()
        self._look_under(self._current)
        self.update()

    def _shape_buttons(self) -> list[tuple[QRectF, bool, str]]:
        """Botones para cambiar de forma: (zona, ¿libre?, texto)."""
        if not self._shapes or self._sel is not None:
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
        l, t, r, b = self._to_physical([(box.left(), box.top()), (box.right(), box.bottom())])
        left, top = self.monitor.left, self.monitor.top
        self._choose((l - left, t - top, r - left, b - top), [(pt.x() * self._rx, pt.y() * self._ry) for pt in self._path])
        return True

    # --- zona elegida -------------------------------------------------------
    def _pixel_at(self, pos: QPointF) -> tuple[int, int]:
        return (max(0, min(self.monitor.width - 1, int(pos.x() * self._rx))),
                max(0, min(self.monitor.height - 1, int(pos.y() * self._ry))))

    def _logical(self, box: Box) -> QRectF:
        return QRectF(QPointF(box[0] / self._rx, box[1] / self._ry), QPointF(box[2] / self._rx, box[3] / self._ry))

    def _drawn_box(self) -> Box | None:
        """Lo arrastrado hasta ahora, con los píxeles de los dos extremos; None si es solo un clic."""
        if self._start is None or self._current is None:
            return None
        delta = self._current - self._start
        if max(abs(delta.x()), abs(delta.y())) < 4:
            return None
        (x1, y1), (x2, y2) = self._pixel_at(self._start), self._pixel_at(self._current)
        return self._fit((min(x1, x2), min(y1, y2), max(x1, x2) + 1, max(y1, y2) + 1))

    def _fit(self, box: Box) -> Box:
        """Ordena los lados y deja al menos 2 píxeles, sin salir de la pantalla."""
        def side(a: int, b: int, limit: int) -> tuple[int, int]:
            a, b = max(0, min(a, b)), min(limit, max(a, b))
            a = min(a, limit - 2)
            return a, max(b, a + 2)

        l, r = side(box[0], box[2], self.monitor.width)
        t, b = side(box[1], box[3], self.monitor.height)
        return l, t, r, b

    def _target(self) -> Box | None:
        """Ventana, panel o pantalla que se elegiría con un clic."""
        return self._chain[self._level] if self._chain else None

    def _look_under(self, pos: QPointF | None) -> None:
        if pos is None or self.freeform or self._sel is not None:
            self._chain, self._level = [], 0
            return
        x, y = self._pixel_at(pos)
        left, top = self.monitor.left, self.monitor.top
        chain = target_chain(self._layers, x + left, y + top, self.monitor.rect)
        self._chain = [(l - left, t - top, r - left, b - top) for l, t, r, b in chain]
        # Si con la rueda se eligió la ventana entera, se mantiene al pasar por sus paneles
        if self._kept not in self._chain:
            self._kept = None
        self._level = self._chain.index(self._kept) if self._kept else 0

    def _drop_selection(self) -> None:
        self._sel = self._outline = None
        self._grip = self._pressed = self._hover_button = ""
        self._path = []
        self.update()

    def _choose(self, box: Box, outline: list[tuple[float, float]] | None = None) -> None:
        self._sel, self._outline = self._fit(box), outline
        self._chain = []
        if self._adjust:
            self.update()
        else:
            self._confirm("save")

    def _confirm(self, action: str) -> None:
        if self._sel is None:
            return
        self.action = action
        l, t, r, b = self._sel
        left, top = self.monitor.left, self.monitor.top
        points = None if self._outline is None else [(left + x, top + y) for x, y in self._outline]
        self._finish((left + l, top + t, left + r, top + b), points)

    def _last_box(self) -> Box | None:
        """La parte de la última zona que cae en esta pantalla."""
        if self._last is None:
            return None
        m, (l, t, r, b) = self.monitor, self._last
        box = (max(l, m.left) - m.left, max(t, m.top) - m.top, min(r, m.right) - m.left, min(b, m.bottom) - m.top)
        return box if box[2] - box[0] >= 2 and box[3] - box[1] >= 2 else None

    def _repeat(self) -> None:
        owner = next((ov for ov in self.peers if ov._last_box()), None)
        if owner is None:
            return
        for ov in self.peers:
            ov._drop_selection()
        owner.grabKeyboard()
        owner._choose(owner._last_box())

    def _covers_screen(self) -> bool:
        return self._sel == (0, 0, self.monitor.width, self.monitor.height)

    def _shift(self, box: Box, outline, dx: int, dy: int) -> None:
        """Mueve la zona sin cambiar su tamaño ni salir de la pantalla."""
        dx = max(-box[0], min(self.monitor.width - box[2], dx))
        dy = max(-box[1], min(self.monitor.height - box[3], dy))
        self._sel = box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy
        if outline is not None:
            self._outline = [(x + dx, y + dy) for x, y in outline]

    def _grip_at(self, pos: QPointF) -> str:
        """Parte de la zona que hay en un punto: un lado, una esquina, el interior o nada."""
        if self._sel is None:
            return ""
        r = self._logical(self._sel)
        if self._outline is None:
            reach = 8.0
            if r.adjusted(-reach, -reach, reach, reach).contains(pos):
                near_x = min(reach, r.width() / 3)  # por dentro, que quede sitio para moverla
                near_y = min(reach, r.height() / 3)
                part = ("l" if pos.x() < r.left() + near_x else "r" if pos.x() > r.right() - near_x else "")
                part += ("t" if pos.y() < r.top() + near_y else "b" if pos.y() > r.bottom() - near_y else "")
                if part:
                    return part
        return "move" if r.contains(pos) and not self._covers_screen() else ""

    def _drag_grip(self, pos: QPointF) -> None:
        (x0, y0), box, outline = self._grip_from
        x, y = self._pixel_at(pos)
        dx, dy = x - x0, y - y0
        if self._grip == "move":
            self._shift(box, outline, dx, dy)
            return
        l, t, r, b = box
        self._sel = self._fit((l + dx * ("l" in self._grip), t + dy * ("t" in self._grip),
                               r + dx * ("r" in self._grip), b + dy * ("b" in self._grip)))

    def _action_buttons(self) -> list[tuple[QRectF, str, str, str]]:
        """Botones junto a la zona elegida: (sitio, acción, texto, icono)."""
        if self._sel is None or self._grip:
            return []
        actions = (*(ACTIONS if self._shapes else VIDEO_ACTIONS), ("cancel", "", "close"))
        widths = [40.0 if not text else 150.0 if len(text) > 8 else 100.0 for _action, text, _icon in actions]
        total, height, gap = sum(widths), 38.0, 12.0
        r = self._logical(self._sel)
        x = max(8.0, min(r.right() - total, self._logical_w - total - 8))
        y = r.bottom() + gap
        if y + height > self._logical_h - 8:
            y = r.top() - height - 48  # por encima de la etiqueta del tamaño
        if y < 8:
            y = min(r.bottom(), self._logical_h) - height - 16
        out = []
        for (action, text, icon_name), width in zip(actions, widths):
            out.append((QRectF(x, y, width, height), action, text, icon_name))
            x += width
        return out

    def _button_at(self, pos: QPointF) -> str:
        return next((action for rect, action, *_rest in self._action_buttons() if rect.contains(pos)), "")

    # --- eventos ------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._set_cover_geometry()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        pos = QCursor.pos()
        if self._screen.geometry().contains(pos):
            self._current = QPointF(pos - self._screen.geometry().topLeft())
            self._look_under(self._current)

    def enterEvent(self, event) -> None:  # noqa: N802
        # Con una zona ya elegida, el teclado se queda en su pantalla
        if not self._dragging and not self._done and not any(ov._sel for ov in self.peers if ov is not self):
            self.grabKeyboard()
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.raise_()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if not self._dragging and not self._grip:
            self._current = None  # el ratón está en otra pantalla
            self._chain, self._level = [], 0
            self._hover_button = ""
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = self._clamp(event.position())
        event.accept()
        self._pressed = self._button_at(pos)
        if self._pressed:
            return
        grip = self._grip_at(pos)
        if grip:
            self._grip = grip
            self._grip_from = self._pixel_at(pos), self._sel, self._outline
            self._current = pos
            self.update()
            return
        shape = self._shape_at(pos)
        if shape is not None:
            self.shape_changed.emit(shape)
            return
        for ov in self.peers:
            ov._drop_selection()  # se empieza otra zona, quizá en otra pantalla
        self.grabKeyboard()
        self._dragging = True
        self._path = [pos]
        self._start = self._current = pos
        self._look_under(pos)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = self._clamp(event.position())
        self._current = pos
        if self._grip:
            self._drag_grip(pos)
        elif self._dragging:
            if self.freeform:
                self._add_point(pos)
        else:
            self._start = None
            self._hover_button = self._button_at(pos)
            self._look_under(pos)
            over = self._hover_button or self._shape_at(pos) is not None
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else
                           _EDGE_CURSORS.get(self._grip_at(pos), Qt.CursorShape.CrossCursor))
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = self._clamp(event.position())
        if self._pressed:
            action, self._pressed = self._pressed, ""
            if action == self._button_at(pos):
                self._cancel() if action == "cancel" else self._confirm(action)
            return
        if self._grip:
            self._drag_grip(pos)
            self._grip = ""
            self.update()
            return
        if not self._dragging:
            return
        self._dragging = False
        self._current = pos
        self.update()
        if self.freeform:
            self._add_point(pos)
            if not self._finish_freeform():
                self._path = []  # un clic suelto: se puede volver a dibujar
            return
        # Arrastrando se elige una zona; con un clic, lo que estaba resaltado
        box = self._drawn_box() or self._target()
        self._start = None
        if box is not None:
            self._choose(box)

    def wheelEvent(self, event) -> None:  # noqa: N802
        """La rueda pasa del panel a su ventana y a la pantalla entera, y al revés."""
        if self._chain and not self._dragging and event.angleDelta().y():
            step = 1 if event.angleDelta().y() > 0 else -1
            self._level = max(0, min(len(self._chain) - 1, self._level + step))
            self._kept = self._target() if self._level else None
            self.update()
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key, mods = event.key(), event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if key == Qt.Key.Key_Escape:
            self._cancel()
        elif self._dragging or self._grip:
            pass
        elif key == Qt.Key.Key_Space and self._shapes:
            self.shape_changed.emit(not self.freeform)
        elif key == Qt.Key.Key_R and not ctrl and not self.freeform:
            self._repeat()
        elif self._sel is None:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._target() is not None:
                self._choose(self._target())
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) or (ctrl and key == Qt.Key.Key_S):
            self._confirm("save")
        elif ctrl and self._shapes and key in (Qt.Key.Key_C, Qt.Key.Key_E):
            self._confirm("copy" if key == Qt.Key.Key_C else "edit")
        elif key in ARROWS:
            step = 10 if ctrl else 1
            dx, dy = (v * step for v in ARROWS[key])
            if not mods & Qt.KeyboardModifier.ShiftModifier:
                self._shift(self._sel, self._outline, dx, dy)
            elif self._outline is None:
                l, t, r, b = self._sel
                self._sel = self._fit((l, t, max(l + 2, r + dx), max(t + 2, b + dy)))
            self.update()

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

        full = QRectF(0, 0, self._logical_w, self._logical_h)
        if self.freeform and self._dragging and len(self._path) > 1:
            self._paint_freeform(p, full, self._path, closed=False)
            p.end()
            return
        drawn = self._drawn_box() if self._dragging and not self.freeform else None
        box = self._sel or drawn or self._target()
        if box is None:
            p.fillRect(full, DIM)
        elif self._outline is not None:
            self._paint_freeform(p, full, [QPointF(x / self._rx, y / self._ry) for x, y in self._outline], closed=True)
        else:
            self._paint_box(p, full, box, guides=self._sel is not None or drawn is not None)
        if self._sel is not None:
            self._paint_hint(p)
            self._paint_actions(p)
        elif drawn is None:
            self._paint_crosshair(p)
            self._paint_hint(p)
            self._paint_shape_buttons(p)
        resizing = self._grip and self._grip != "move"
        if self._loupe and not self.freeform and self._current is not None and (self._sel is None or resizing) \
                and self._shape_at(self._current) is None:
            px, py = self._pixel_at(self._current)
            color = self._qimg.pixelColor(min(px, self._qimg.width() - 1), min(py, self._qimg.height() - 1))
            self._paint_loupe(p, px, py, color, color.name().upper(),
                              f"X {self.monitor.left + px}   Y {self.monitor.top + py}")
        p.end()

    def _paint_box(self, p: QPainter, full: QRectF, box: Box, *, guides: bool) -> None:
        sel = self._logical(box)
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

        if not guides:  # solo resaltado: un clic lo elige
            self._paint_badge(p, sel, f"{box[2] - box[0]} × {box[3] - box[1]}")
            return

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
        self._paint_badge(p, sel, f"{box[2] - box[0]} × {box[3] - box[1]}")

    def _paint_actions(self, p: QPainter) -> None:
        buttons = self._action_buttons()
        if not buttons:
            return
        box = buttons[0][0].united(buttons[-1][0])
        p.setPen(QPen(QColor(255, 255, 255, 40), 1.0))
        p.setBrush(QColor(14, 17, 26, 240))
        p.drawRoundedRect(box.adjusted(-4, -4, 4, 4), 11, 11)
        font = QFont(preferred_font())
        font.setPointSizeF(10.0)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        for rect, action, text, icon_name in buttons:
            hover = action == self._hover_button
            if action == "save" or hover:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush((ACCENT.lighter(112) if hover else ACCENT) if action == "save" else QColor(255, 255, 255, 30))
                p.drawRoundedRect(rect, 8, 8)
            p.setPen(QColor("#FFFFFF" if action == "save" or hover else "#D5DCEE"))
            width = p.fontMetrics().horizontalAdvance(text) + 8 if text else 0
            x = rect.center().x() - (18 + width) / 2
            icons.icon(icon_name, "#FFFFFF", 18).paint(p, int(x), int(rect.center().y() - 9), 18, 18)
            if text:
                p.drawText(QRectF(x + 26, rect.top(), rect.right() - x - 26, rect.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def _paint_freeform(self, p: QPainter, full: QRectF, path: list[QPointF], *, closed: bool) -> None:
        shape = QPainterPath()
        shape.setFillRule(Qt.FillRule.OddEvenFill)  # igual que el recorte final
        shape.addPolygon(QPolygonF(path))
        shape.closeSubpath()
        dim = QPainterPath()
        dim.addRect(full)
        p.fillPath(dim.subtracted(shape), DIM)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if closed:
            path = [*path, path[0]]
        else:  # la línea que cerrará la forma, discontinua
            p.setPen(QPen(QColor(168, 186, 255, 150), 1.4, Qt.PenStyle.DashLine))
            p.drawLine(path[-1], path[0])
        p.setPen(QPen(ACCENT_LIGHT, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline(QPolygonF(path))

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
        text = "Arrastra para elegir una zona   ·   Clic: lo resaltado   ·   Rueda: ampliar o reducir lo resaltado   ·   Esc: cancelar"
        if self._last is not None:
            text = text.replace("Esc:", "R: última zona   ·   Esc:")
        if self._sel is not None:
            text = "Flechas: mover   ·   Mayús + flechas: tamaño   ·   Con Ctrl: de 10 en 10   ·   Intro: aceptar   ·   Esc: cancelar"
            if self._outline is not None:
                text = text.replace("Mayús + flechas: tamaño   ·   ", "")
        elif self.freeform:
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
        if self._sel is not None:
            # Que no tape lo elegido ni los botones; si no cabe en ningún sitio, no se enseña
            busy = [self._logical(self._sel), *(rect for rect, *_rest in self._action_buttons())]
            for top in (y, self._logical_h - th - 26):
                box.moveTop(top)
                if not any(box.intersects(rect) for rect in busy):
                    break
            else:
                return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(14, 17, 26, 215))
        p.drawRoundedRect(box, th / 2.0, th / 2.0)
        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), th / 2.0, th / 2.0)
        p.setPen(QColor("#E9EDF7"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_loupe(self, p: QPainter, px: int, py: int, color: QColor, title: str, detail: str) -> None:
        """Los píxeles de alrededor de (px, py), ampliados, con dos líneas de texto."""
        size, foot, gap = LOUPE_SIDE * LOUPE_CELL, 58.0, 22.0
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
        half = LOUPE_SIDE // 2
        for row in range(LOUPE_SIDE):
            for col in range(LOUPE_SIDE):
                sx, sy = px + col - half, py + row - half
                if self._qimg.valid(sx, sy):
                    p.fillRect(QRectF(x + col * LOUPE_CELL, y + row * LOUPE_CELL, LOUPE_CELL, LOUPE_CELL), self._qimg.pixelColor(sx, sy))
        p.setPen(QPen(QColor(128, 128, 128, 60), 1))
        for i in range(1, LOUPE_SIDE):
            p.drawLine(QPointF(x + i * LOUPE_CELL, y), QPointF(x + i * LOUPE_CELL, y + size))
            p.drawLine(QPointF(x, y + i * LOUPE_CELL), QPointF(x + size, y + i * LOUPE_CELL))
        p.restore()

        # El píxel elegido, con doble borde para que se vea sobre cualquier color
        cell = QRectF(x + half * LOUPE_CELL, y + half * LOUPE_CELL, LOUPE_CELL, LOUPE_CELL)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#000000"), 3.4))
        p.drawRect(cell)
        p.setPen(QPen(QColor("#FFFFFF"), 1.6))
        p.drawRect(cell)

        p.setPen(QPen(QColor(255, 255, 255, 90), 1.2))
        p.drawPath(shape)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(x + 11, y + size + 12, 34, 34), 7, 7)
        font = QFont(preferred_font())
        for text, top, points, tint in ((title, 9, 11.0, "#FFFFFF"), (detail, 30, 8.5, "#B9C3DA")):
            font.setPointSizeF(points)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(QColor(tint))
            p.drawText(QRectF(x + 54, y + size + top, size - 58, 20), Qt.AlignmentFlag.AlignVCenter, text)


class RegionSelector(QObject):
    """Controla las superposiciones de todas las pantallas y entrega la región elegida."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._overlays: list[RegionOverlay] = []
        self._shot: DesktopShot | None = None
        self._callback: Callable[[tuple | None], None] | None = None
        self.action = "save"  # qué hacer con la última selección: save | copy | edit

    @property
    def active(self) -> bool:
        return bool(self._overlays)

    def start(self, callback: Callable[[tuple | None], None], *, freeform: bool = False, shapes: bool = True,
              overlay: type[RegionOverlay] = RegionOverlay, adjust: bool = False, loupe: bool = False,
              cursor: bool = False, last: Box | None = None) -> bool:
        """Llama a `callback` con (captura, rectángulo, contorno o None), o con None si se cancela.

        `shapes`: permite cambiar entre rectángulo y forma libre.
        `overlay`: ventana con la que se elige (el cuentagotas tiene la suya).
        `adjust`, `loupe` y `last`: ver RegionOverlay. `cursor`: que salga el puntero del ratón."""
        self.action = "save"
        try:
            layers = winapi.window_layers()  # antes de poner nuestras ventanas encima
        except Exception:
            layers = []
        try:
            shot = screen_capture.capture_desktop(cursor=cursor)
        except Exception:
            callback(None)
            return False
        self._shot = shot
        self._callback = callback
        self._overlays = []
        for monitor in winapi.monitors():
            ov = overlay(shot, monitor, freeform=freeform, shapes=shapes, adjust=adjust, loupe=loupe,
                         layers=layers, last=last)
            ov.shape_changed.connect(self._on_shape_changed)
            ov.selected.connect(self._on_selected)
            ov.cancelled.connect(self._on_cancelled)
            self._overlays.append(ov)
        for ov in self._overlays:
            ov.peers = self._overlays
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
        self.action = getattr(self.sender(), "action", "save")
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
