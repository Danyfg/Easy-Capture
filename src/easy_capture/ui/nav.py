"""Listas de la izquierda y regla del retardo: un bloque amarillo se desliza hasta lo elegido."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from ..i18n import tr
from . import icons
from .motion import Glide, Tween
from .theme import head_font, qcolor
from .widgets import paint_key


class NavRow(QAbstractButton):
    """Fila con una tecla o un icono y su nombre. `extra`: texto pequeño a la derecha."""

    pointed = Signal(str)

    def __init__(self, name: str, text: str, icon_name: str, height: int = 44, parent: QWidget | None = None):
        super().__init__(parent)
        self.name = name
        self.setText(text)
        self.setAccessibleName(text)
        self._icon_name = icon_name
        self.key = ""  # la tecla del atajo; si no hay, se ve el icono
        self.extra = ""
        self.marked = False
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_key(self, key: str, extra: str = "") -> None:
        self.key, self.extra = key, extra
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        for mini in self.findChildren(MiniKey):
            mini.move(self.width() - mini.width() - 6, (self.height() - mini.height()) // 2)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.pointed.emit(self.name)
        super().enterEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802
        self.pointed.emit(self.name)
        super().focusInEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.focusNextPrevChild(event.key() == Qt.Key.Key_Down)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        on = self.marked and self.isEnabled()
        tone = "on_accent" if on else "text" if self.isEnabled() else "off"
        h, x = self.height(), 10.0
        if self.key:
            p.setFont(head_font(14, 500))
            w = max(26.0, min(64.0, p.fontMetrics().horizontalAdvance(self.key) + 14.0))
            box = QRectF(x, h / 2 - 13 + (2 if self.isDown() else 0), w, 26)
            if on:
                paint_key(p, box, self.key, 14, "on_accent", "accent", "")
            else:
                paint_key(p, box, self.key, 14, "bg", tone, "" if self.isDown() else "line")
        else:
            w = 26.0
            p.drawPixmap(QPointF(x + 3, h / 2 - 10), icons.pixmap(self._icon_name, tone, 20))
        p.setFont(head_font(18, 500))
        p.setPen(qcolor(tone))
        left = x + w + 12
        p.drawText(QRectF(left, 1, self.width() - left, h), Qt.AlignmentFlag.AlignVCenter, self.text())
        if self.extra:
            taken = left + p.fontMetrics().horizontalAdvance(self.text()) + 10
            p.setFont(head_font(12, 400))
            p.setPen(qcolor("on_accent" if on else "text2"))
            text = p.fontMetrics().elidedText(self.extra, Qt.TextElideMode.ElideRight, int(self.width() - taken - 12))
            p.drawText(QRectF(taken, 1, self.width() - taken - 12, h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, text)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(qcolor("on_accent" if on else "frame"), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 4, 4)
        p.end()


class NavList(QWidget):
    """Filas una debajo de otra. `follow`: el bloque va detrás del ratón."""

    marked = Signal(str)

    def __init__(self, rows: list[NavRow], follow: bool, gaps: dict[str, int] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.rows = {row.name: row for row in rows}
        self.current = ""
        self._gaps = gaps or {}
        self._glide = Glide(self)
        for row in rows:
            row.setParent(self)
            if follow:
                row.pointed.connect(self.mark)
        self.setFixedHeight(sum(row.height() for row in rows) + sum(self._gaps.values()))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.mark(rows[0].name)

    def mark(self, name: str) -> None:
        if name != self.current:
            self.current = name
            for row in self.rows.values():
                row.marked = row.name == name
                row.update()
            self._glide.to(QRectF(self.rows[name].geometry()))
        self.marked.emit(name)

    def resizeEvent(self, _event) -> None:  # noqa: N802
        y = 0
        for row in self.rows.values():
            y += self._gaps.get(row.name, 0)
            row.setGeometry(0, y, self.width(), row.height())
            y += row.height()
        self._glide.to(QRectF(self.rows[self.current].geometry()), animate=False)

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self.isEnabled():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("accent"))
        p.drawRoundedRect(self._glide.rect, 5, 5)
        p.end()


class MiniKey(QAbstractButton):
    """Botón pequeño dentro de una fila: icono y tecla."""

    pointed = Signal()
    left = Signal()

    def __init__(self, icon_name: str, tip: str, row: NavRow):
        super().__init__(row)
        self._row, self._icon_name = row, icon_name
        self.key = ""
        self.setFixedSize(62, 32)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.pointed.emit()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.left.emit()
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802
        self.pointed.emit()
        super().focusInEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        on = self._row.marked and self.isEnabled()
        tone = "on_accent" if on else "text2" if self.isEnabled() else "off"
        if self.underMouse() or self.hasFocus():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor("on_accent", 0.14))
            p.drawRoundedRect(QRectF(self.rect()), 4, 4)
        x = 10 if self.key else 21
        p.drawPixmap(x, 6, icons.pixmap(self._icon_name, tone, 20))
        p.setFont(head_font(13, 400))
        p.setPen(qcolor(tone))
        p.drawText(QRectF(37, 1, 18, 32), Qt.AlignmentFlag.AlignCenter, self.key if len(self.key) == 1 else "")
        p.end()


DELAYS = {0: "Sin retardo", 1: "1 segundo", 3: "3 segundos", 5: "5 segundos", 10: "10 segundos"}


class DelayRuler(QWidget):
    """El retardo como una cinta métrica que se saca hasta los segundos."""

    changed = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._value = 0
        self._length = Tween(self, lambda _v: self.update(), value=self._end(0))
        self.setFixedSize(210, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(tr("Retardo"))
        self.setToolTip(tr("Tiempo de espera antes de capturar: útil para abrir menús o colocar el ratón."))

    @staticmethod
    def _x(seconds: float) -> float:
        return 14 + seconds * 17.6

    def _end(self, value: int) -> float:
        return self._x(value) + 12 if value else 26.0

    def value(self) -> int:
        return self._value

    def set_value(self, value: int) -> None:
        if value in DELAYS and value != self._value:
            self._value = value
            self._length.go(self._end(value))
            self.changed.emit(value)

    def _pick(self, x: float) -> None:
        self.set_value(min(DELAYS, key=lambda s: abs(self._x(s) - x)))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._pick(event.position().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event.position().x())

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Up: 1, Qt.Key.Key_Left: -1, Qt.Key.Key_Down: -1}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
            return
        values = list(DELAYS)
        self.set_value(values[max(0, min(len(values) - 1, values.index(self._value) + step))])

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        whole = QPainterPath()
        whole.addRoundedRect(QRectF(self.rect()), 4, 4)
        p.fillPath(whole, qcolor("sunk"))
        end = self._length.value
        p.save()
        p.setClipPath(whole)
        p.fillRect(QRectF(0, 0, end, 26), qcolor("accent"))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for half in range(21):
            x = self._x(half / 2)
            size = 3 if half % 2 else 7 if half // 2 in DELAYS else 5
            p.setPen(qcolor("on_accent" if x < end else "text2"))
            p.drawLine(QPointF(x, 26 - size), QPointF(x, 26))
        p.restore()
        for seconds in DELAYS:
            on = seconds == self._value
            p.setFont(head_font(13, 700 if on else 500))
            p.setPen(qcolor("on_accent" if self._x(seconds) < end else "text"))
            p.drawText(QRectF(self._x(seconds) - 12, 1, 24, 18), Qt.AlignmentFlag.AlignCenter, str(seconds))
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(qcolor("frame"), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4, 4)
        p.end()
