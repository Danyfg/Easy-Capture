"""Movimiento de la interfaz: corto, y ninguno si Windows tiene las animaciones apagadas."""
from __future__ import annotations

import ctypes
from typing import Callable

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

FAST, STEP, ENTER = 110, 170, 230  # ms: pasar por encima, deslizar lo elegido, cambiar de vista


def curve() -> QEasingCurve:
    out = QEasingCurve(QEasingCurve.Type.BezierSpline)
    out.addCubicBezierSegment(QPointF(0.2, 0.8), QPointF(0.2, 1.0), QPointF(1.0, 1.0))
    return out


def reduced() -> bool:
    """¿Están apagadas las animaciones en Windows?"""
    on = ctypes.c_int(1)
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
    except Exception:
        pass
    return not on.value


class Tween(QVariantAnimation):
    """Va de un número a otro llamando a `step` por el camino."""

    def __init__(self, owner: QObject, step: Callable[[float], None], ms: int = STEP, value: float = 0.0):
        super().__init__(owner)
        self._ms = ms
        self.value = value
        self._step = step
        self.setEasingCurve(curve())
        self.valueChanged.connect(self._moved)

    def _moved(self, value) -> None:
        self.value = float(value)
        self._step(self.value)

    def jump(self, value: float) -> None:
        self.stop()
        self._moved(value)

    def go(self, end: float, start: float | None = None) -> None:
        self.stop()
        owner = self.parent()
        if reduced() or (isinstance(owner, QWidget) and not owner.isVisible()):
            self._moved(end)
            return
        self.setDuration(self._ms)
        self.setStartValue(float(self.value if start is None else start))
        self.setEndValue(float(end))
        self.start()


def between(a: QRectF, b: QRectF, t: float) -> QRectF:
    def mix(u: float, v: float) -> float:
        return u + (v - u) * t
    return QRectF(mix(a.x(), b.x()), mix(a.y(), b.y()), mix(a.width(), b.width()), mix(a.height(), b.height()))


class Glide(QObject):
    """Un rectángulo que se desliza hasta el elemento elegido; lo pinta el widget."""

    def __init__(self, widget: QWidget, ms: int = STEP):
        super().__init__(widget)
        self._widget = widget
        self.rect = QRectF()
        self.target = QRectF()
        self._from = QRectF()
        self._tween = Tween(widget, self._moved, ms)

    def _moved(self, t: float) -> None:
        self.rect = between(self._from, self.target, t)
        self._widget.update()

    def to(self, rect: QRectF, animate: bool = True) -> None:
        if rect == self.target:
            return
        self._from, self.target = QRectF(self.rect), QRectF(rect)
        if animate and not self._from.isEmpty() and not rect.isEmpty():
            self._tween.go(1.0, 0.0)
        else:
            self._tween.jump(1.0)


class _Swap(QWidget):
    """Tapa un momento el widget mientras lo de antes deja sitio a lo de ahora."""

    def __init__(self, widget: QWidget, before, after, dx: int):
        super().__init__(widget)
        self.setObjectName("swap")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._before, self._after, self._dx = before, after, dx
        self.setGeometry(widget.rect())
        self.show()
        self.raise_()
        self.tween = Tween(self, self._moved, ENTER)
        self.tween.finished.connect(self.deleteLater)
        self.tween.go(1.0, 0.0)

    def _moved(self, _t: float) -> None:
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = self.tween.value if hasattr(self, "tween") else 0.0
        p = QPainter(self)
        if self._dx:
            from .theme import qcolor
            p.fillRect(self.rect(), qcolor(self.parent().property("ground") or "bg"))
            p.setOpacity(1 - t)
            p.drawPixmap(QPointF(-self._dx * t, 0), self._before)
            p.setOpacity(t)
            p.drawPixmap(QPointF(self._dx * (1 - t), 0), self._after)
        else:
            p.drawPixmap(0, 0, self._before)
            p.setOpacity(t)
            p.drawPixmap(0, 0, self._after)
        p.end()


def swap(widget: QWidget, change: Callable[[], None], dx: int = 0) -> None:
    """Hace el cambio y lo enseña como un fundido, desplazado `dx` píxeles."""
    for old in widget.findChildren(_Swap, options=Qt.FindChildOption.FindDirectChildrenOnly):
        old.hide()
        old.deleteLater()
    if reduced() or not widget.isVisible():
        change()
        return
    before = widget.grab()
    change()
    _Swap(widget, before, widget.grab(), dx)
