"""Componentes reutilizables de la interfaz."""
from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QComboBox, QLabel, QListView, QMenu, QPushButton, QSizePolicy, QWidget,
)

from ..i18n import key_names, language, tr
from . import icons, theme
from .motion import FAST, Glide, Tween
from .theme import head_font, qcolor, ui_font


def repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def set_prop(widget: QWidget, name: str, value) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    repolish(widget)


# --- Botones y textos ---------------------------------------------------------
_ICON_COLORS = {"primary": "on_accent", "danger": "danger"}


def tip_html(text: str, key: str = "") -> str:
    """Etiqueta emergente con el atajo en amarillo."""
    return f"{text}&nbsp;&nbsp;<span style='color:{theme.color('accent')}'>{key_names(key)}</span>" if key else text


def set_icon(btn: QPushButton, name: str, size: int = 18, color: str = "", checked: str = "") -> None:
    """Icono que se vuelve a pintar solo al cambiar de tema."""
    btn._icon = (name, size, color, checked)  # type: ignore[attr-defined]
    _paint_icon(btn)


def _paint_icon(btn: QPushButton) -> None:
    name, size, color, checked = btn._icon  # type: ignore[attr-defined]
    color = color or _ICON_COLORS.get(btn.objectName(), "text")
    off = "float_off" if color.startswith("float") else "off"
    pad = 5 if btn.text() else 0
    btn.setIcon(icons.icon(name, color, size, checked=checked, off=off, pad=pad))
    btn.setIconSize(QSize(size + pad, size))


def _repaint_icons() -> None:
    for widget in QApplication.allWidgets():
        if isinstance(widget, QPushButton) and hasattr(widget, "_icon"):
            _paint_icon(widget)


theme.notifier.changed.connect(_repaint_icons)


def make_button(text: str, kind: str = "tinted", icon: str = "", parent: QWidget | None = None, *, tip: str = "",
                key: str = "", size: int = 18, color: str = "") -> QPushButton:
    """`kind`: flat, tinted, primary, danger, warnFlat o icon (solo el icono, cuadrado)."""
    btn = QPushButton(text, parent)
    btn.setObjectName(kind)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # el borde de foco solo aparece con el teclado
    btn.setSizePolicy(QSizePolicy.Policy.Fixed if kind == "icon" else QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    if kind == "icon":
        btn.setFixedSize(34, 34)
    if icon:
        set_icon(btn, icon, size, color)
    if tip or key:
        btn.setToolTip(tip_html(tip or text, key))
    btn.setAccessibleName(text or tip)
    return btn


def make_label(text: str, object_name: str | None = None, parent: QWidget | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    if object_name:
        lbl.setObjectName(object_name)
    if wrap:
        lbl.setWordWrap(True)
    return lbl


def make_menu(parent: QWidget | None = None) -> QMenu:
    """Menú con las esquinas redondeadas de verdad."""
    menu = QMenu(parent)
    round_menu(menu)
    return menu


def round_menu(menu: QMenu) -> None:
    menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)


def menu_icon(name: str, color: str = "text"):
    return icons.icon(name, color, 17, active="on_accent")


class ElidedLabel(QLabel):
    """Texto de una línea que se acorta con puntos suspensivos si no cabe."""

    def __init__(self, object_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full = ""

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        self._fit()

    def text(self) -> str:
        return self._full

    def _fit(self) -> None:
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(0, self.width()))
        super().setText(shown)
        self.setToolTip(self._full if shown != self._full else "")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def format_when(ts: float | None) -> str:
    """Fecha legible y relativa."""
    if not ts:
        return ""
    now = time.time()
    diff = now - ts
    if diff < 60:
        return tr("hace un momento")
    if diff < 3600:
        mins = int(diff // 60)
        return tr("hace {mins} min", mins=mins)
    lt = time.localtime(ts)
    today = time.localtime(now)
    hm = time.strftime("%H:%M", lt)
    if (lt.tm_year, lt.tm_yday) == (today.tm_year, today.tm_yday):
        return tr("hoy {time}", time=hm)
    if language() == "en":  # el día y el mes en cifras se leen al revés según el país
        day = f"{_MONTHS[lt.tm_mon - 1]} {lt.tm_mday}"
        return f"{day}, {hm}" if lt.tm_year == today.tm_year else f"{day}, {lt.tm_year}"
    if time.strftime("%Y", lt) == time.strftime("%Y", today):
        return time.strftime("%d/%m ", lt) + hm
    return time.strftime("%d/%m/%Y", lt)


# --- Teclas dibujadas -----------------------------------------------------------
def combo_text(combo: str) -> str:
    """«Ctrl+Shift+R» como se lee en el teclado."""
    return key_names(combo).replace("+", " + ")


def paint_key(p: QPainter, r: QRectF, text: str, size: float = 14, back: str = "bg", fore: str = "text",
              shade: str = "line", radius: float = 4) -> None:
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    if shade:
        p.setBrush(qcolor(shade))
        p.drawRoundedRect(r, radius, radius)
    p.setBrush(qcolor(back))
    p.drawRoundedRect(r.adjusted(0, 0, 0, -2 if shade else 0), radius, radius)
    p.setFont(head_font(size, 500))
    p.setPen(qcolor(fore))
    p.drawText(r.adjusted(0, 0, 0, -1 if shade else 1), Qt.AlignmentFlag.AlignCenter, text)
    p.restore()


class KeyCaps(QWidget):
    """Una combinación dibujada como teclas: [Ctrl] + [Alt] + [R]"""

    def __init__(self, combo: str = "", height: int = 26, size: float = 14, joined: bool = True, back: str = "bg",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._size, self._joined, self._back = size, joined, back
        self.setFixedHeight(height)
        self._keys: list[str] = []
        self.trailing = False  # un «+» al final: falta la última tecla
        self.set_combo(combo)

    def set_combo(self, combo: str, trailing: bool = False) -> None:
        self._keys = [k for k in combo_text(combo).split(" + ") if k]
        self.trailing = trailing
        self.setAccessibleName(combo_text(combo))
        self.setFixedWidth(int(max((r.right() for r, _t in self._layout()), default=0) + 1))
        self.update()

    def _layout(self) -> list[tuple[QRectF, str]]:
        out, x, h = [], 0.0, float(self.height())
        metrics = QFontMetricsF(head_font(self._size, 500))
        for i, key in enumerate(self._keys):
            w = max(h, metrics.horizontalAdvance(key) + self._size)
            out.append((QRectF(x, 0, w, h), key))
            x += w
            if self._joined and (i < len(self._keys) - 1 or self.trailing):
                out.append((QRectF(x, 0, 18, h), "+"))
                x += 18
            elif not self._joined:
                x += 6
        return out

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for r, text in self._layout():
            if text == "+" and self._joined:
                p.setFont(head_font(12))
                p.setPen(qcolor("text2"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, "+")
            else:
                paint_key(p, r, text, self._size, self._back)
        p.end()


# --- Interruptores ----------------------------------------------------------------
SWITCH = QSize(36, 20)


def paint_switch(p: QPainter, r: QRectF, t: float, enabled: bool = True) -> None:
    """`t`: de 0 (apagado) a 1 (encendido)."""
    dark = theme.is_dark()
    p.save()
    p.setOpacity(p.opacity() * (1.0 if enabled else 0.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(qcolor("control"), 1.5))
    if t < 1:
        p.drawRoundedRect(r.adjusted(0.75, 0.75, -0.75, -0.75), r.height() / 2, r.height() / 2)
    p.setPen(Qt.PenStyle.NoPen)
    if t > 0:
        p.save()
        p.setOpacity(p.opacity() * t)
        p.setBrush(qcolor("accent" if dark else "float"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.restore()
    p.setBrush(qcolor(("on_accent" if dark else "accent") if t > 0.5 else "control"))
    p.drawEllipse(QPointF(r.left() + 10 + 16 * t, r.center().y()), 6, 6)
    p.restore()


class _Switch(QAbstractButton):
    """Base: se marca y se desmarca deslizando el botón."""

    def __init__(self, text: str, checked: bool, tooltip: str, parent: QWidget | None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(text)
        self.setToolTip(tooltip)
        self._slide = Tween(self, lambda _v: self.update())
        self.setChecked(checked)
        self._slide.jump(float(checked))
        self.toggled.connect(lambda on: self._slide.go(float(on)))

    def _paint_focus(self, p: QPainter, r: QRectF) -> None:
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(qcolor("frame"), 2))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 5, 5)


class ToggleSwitch(_Switch):
    """Interruptor con su texto detrás."""

    def __init__(self, text: str, checked: bool = False, tooltip: str = "", parent: QWidget | None = None):
        super().__init__(text, checked, tooltip, parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(int(QFontMetricsF(ui_font()).horizontalAdvance(self.text())) + SWITCH.width() + 18, 34)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(4, (self.height() - SWITCH.height()) / 2, SWITCH.width(), SWITCH.height())
        paint_switch(p, r, self._slide.value, self.isEnabled())
        p.setFont(ui_font())
        p.setPen(qcolor("text" if self.isEnabled() else "off"))
        p.drawText(QRectF(r.right() + 9, 0, self.width(), self.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        self._paint_focus(p, QRectF(self.rect()))
        p.end()


class ToggleRow(_Switch):
    """Fila entera pulsable: texto a la izquierda e interruptor a la derecha.

    `note`: aclaración detrás del texto. `example`: dato de muestra que se tapa al encenderlo.
    `inset`: margen lateral, donde sale la marca amarilla al pasar por encima."""

    hovered = Signal()

    def __init__(self, text: str, checked: bool = False, tooltip: str = "", parent: QWidget | None = None, *,
                 note: str = "", example: str = "", inset: int = 0, line: bool = False, height: int = 36):
        super().__init__(text, checked, tooltip, parent)
        self._note, self._example, self._inset, self._line = note, example, inset, line
        self.pixelate = False  # cómo se tapa el ejemplo
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        w = QFontMetricsF(ui_font()).horizontalAdvance(self.text() + self._note) + 2 * self._inset + 66
        return QSize(int(w), self.height())

    def enterEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit()
        super().enterEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit()
        super().focusInEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h, m = self.width(), self.height(), self._inset
        if self._line:
            p.fillRect(QRectF(m, 0, w - 2 * m, 1), qcolor("line"))
        if m and self.isEnabled() and (self.underMouse() or self.hasFocus()):
            p.setPen(QPen(QColor(0, 0, 0, 64), 1))
            p.setBrush(qcolor("accent"))
            p.drawRoundedRect(QRectF(m - 14, h / 2 - 10, 5, 20), 2.5, 2.5)
        elif not m:
            self._paint_focus(p, QRectF(self.rect()))
        p.setFont(ui_font())
        p.setPen(qcolor("text" if self.isEnabled() else "off"))
        p.drawText(QRectF(m, 0, w, h), Qt.AlignmentFlag.AlignVCenter, self.text())
        if self._note:
            x = m + p.fontMetrics().horizontalAdvance(self.text() + " ")
            p.setFont(ui_font(12))
            p.setPen(qcolor("text2"))
            p.drawText(QRectF(x, 1, w - x, h), Qt.AlignmentFlag.AlignVCenter, self._note)
        if self._example:
            self._paint_example(p, m + 268.0, h)
        paint_switch(p, QRectF(w - m - SWITCH.width(), (h - SWITCH.height()) / 2, SWITCH.width(), SWITCH.height()),
                     self._slide.value, self.isEnabled())
        p.end()

    def _paint_example(self, p: QPainter, x: float, h: float) -> None:
        p.setFont(ui_font())
        r = QRectF(x, h / 2 - 11, p.fontMetrics().horizontalAdvance(self._example) + 10, 22)
        p.setPen(qcolor("text2"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._example)
        cover = QRectF(r.x(), r.y(), r.width() * self._slide.value, r.height())
        if not self.pixelate:
            p.fillRect(cover, qcolor("text"))
            return
        p.save()
        p.setClipRect(cover)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for i in range(int(r.width() // 7) + 1):
            for j in range(4):
                p.fillRect(QRectF(r.x() + i * 7, r.y() + j * 7, 7, 7), QColor(("#9AA39E", "#6E7772", "#B9C0BC")[(i * 2 + j * j) % 3]))
        p.restore()


# --- Elegir una de varias ------------------------------------------------------------
class Segmented(QWidget):
    """Opciones en fila; un bloque amarillo se desliza hasta la elegida."""

    currentIndexChanged = Signal(int)

    def __init__(self, items: list[tuple[str, object]], parent: QWidget | None = None, *, floating: bool = False,
                 draw: Callable[[QPainter, QRectF, int], None] | None = None, item_width: int = 0, tip: str = ""):
        """`draw(p, sitio, índice)`: pinta cada opción en lugar de su texto."""
        super().__init__(parent)
        self._items, self._floating, self._draw, self._item_width = items, floating, draw, item_width
        self._index, self._hover = 0, -1
        self._glide = Glide(self)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(self.sizeHint())
        self.setAccessibleName(tip)
        self._tip = tip
        self._settle()

    def _widths(self) -> list[float]:
        if self._item_width:
            return [float(self._item_width)] * len(self._items)
        metrics = QFontMetricsF(ui_font(14, 600))
        return [metrics.horizontalAdvance(text) + 24 for text, _value in self._items]

    def _cells(self) -> list[QRectF]:
        out, x = [], 2.0
        for w in self._widths():
            out.append(QRectF(x, 2, w, 30))
            x += w
        return out

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(round(sum(self._widths()) + 4), 34)

    def count(self) -> int:
        return len(self._items)

    def currentIndex(self) -> int:  # noqa: N802
        return self._index

    def currentData(self):  # noqa: N802
        return self._items[self._index][1]

    def itemData(self, index: int):  # noqa: N802
        return self._items[index][1]

    def findText(self, text: str) -> int:  # noqa: N802
        return next((i for i, (t, _v) in enumerate(self._items) if t == text), -1)

    def findData(self, value) -> int:  # noqa: N802
        return next((i for i, (_t, v) in enumerate(self._items) if v == value), -1)

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if not 0 <= index < len(self._items) or index == self._index:
            return
        self._index = index
        self._settle()
        self.update()
        self.currentIndexChanged.emit(index)

    def _settle(self) -> None:
        self._glide.to(self._cells()[self._index])

    def _at(self, pos: QPointF) -> int:
        return next((i for i, r in enumerate(self._cells()) if r.left() <= pos.x() < r.right()), -1)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.setCurrentIndex(self._at(event.position()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        index = self._at(event.position())
        if index != self._hover:
            self._hover = index
            self.setToolTip(self._items[index][0] if index >= 0 and self._draw else self._tip)
            self.update()

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self._hover = -1
        self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Down: 1, Qt.Key.Key_Left: -1, Qt.Key.Key_Up: -1}.get(event.key())
        if step:
            self.setCurrentIndex((self._index + step) % len(self._items))
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("float_hi" if self._floating else "sunk"))
        p.drawRoundedRect(QRectF(self.rect()), 5, 5)
        p.setBrush(qcolor("accent"))
        p.drawRoundedRect(self._glide.rect, 4, 4)
        plain, soft = ("float_text", "float_text2") if self._floating else ("text", "text2")
        for i, r in enumerate(self._cells()):
            on = i == self._index
            p.setPen(qcolor("on_accent" if on else plain if i == self._hover or not self._floating else soft))
            if self._draw:
                self._draw(p, r, i)
            else:
                p.setFont(ui_font(14, 600 if on else 400))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._items[i][0])
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(qcolor("accent" if self._floating else "frame"), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 5, 5)
        p.end()


class Swatch(QAbstractButton):
    """Muestra de color. Al elegirla se encoge y aparece un anillo."""

    def __init__(self, tip: str, brush: QBrush | None = None, round_: bool = True, slash: bool = False,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._brush, self._round, self._slash = brush, round_, slash
        self.setCheckable(True)
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # no interrumpe el texto que se está escribiendo
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self._ring = Tween(self, lambda _v: self.update(), FAST)
        self.toggled.connect(lambda on: self._ring.go(float(on)))

    def set_brush(self, brush: QBrush | None) -> None:
        """Sin pincel: todos los colores («otro color»)."""
        self._brush = brush
        self.update()

    def _shape(self, p: QPainter, r: QRectF) -> None:
        if self._round:
            p.drawEllipse(r)
        else:
            p.drawRoundedRect(r, 4, 4)

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = self._ring.value
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = QPointF(14, 14)
        side = 20 * (1 - 0.28 * t)
        r = QRectF(0, 0, side, side)
        r.moveCenter(c)
        brush = self._brush
        if brush is None:
            wheel = QConicalGradient(c, 90)
            for i, tone in enumerate(("#FF3B4E", "#AF52DE", "#0A84FF", "#34C759", "#FFD60A", "#FF3B4E")):
                wheel.setColorAt(i / 5, QColor(tone))
            brush = QBrush(wheel)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        self._shape(p, r)
        if brush.gradient() is not None and self._brush is not None:
            p.save()
            p.translate(r.topLeft())
            p.scale(side, side)  # los degradados de las muestras van de 0 a 1
            p.setBrush(brush)
            p.drawRoundedRect(QRectF(0, 0, 1, 1), 4 / side, 4 / side)
            p.restore()
        else:
            p.setBrush(brush)
            self._shape(p, r)
        if self._slash:
            p.save()
            p.setPen(QPen(QColor("#C9252B"), 1.8))
            p.drawLine(r.bottomLeft() + QPointF(2.5, -2.5), r.topRight() + QPointF(-2.5, 2.5))
            p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 100) if theme.is_dark() else QColor(0, 0, 0, 90), 1))
        self._shape(p, r.adjusted(0.5, 0.5, -0.5, -0.5))
        if t > 0:
            p.setOpacity(t)
            p.setPen(QPen(qcolor("text"), 2.5))
            self._shape(p, QRectF(3.2, 3.2, 21.6, 21.6))
        elif self.underMouse():
            p.setPen(QPen(qcolor("control"), 1.5))
            self._shape(p, QRectF(2, 2, 24, 24))
        p.end()


# --- Desplegable ---------------------------------------------------------------------
class ComboBox(QComboBox):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMaxVisibleItems(12)
        view = QListView(self)
        view.setObjectName("options")
        view.setUniformItemSizes(True)
        view.setMouseTracking(True)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setView(view)

    def showPopup(self) -> None:  # noqa: N802
        # Evitar que Windows anime una copia del menú mientras Qt lo repinta.
        effect = Qt.UIEffect.UI_AnimateCombo
        animated = QApplication.isEffectEnabled(effect)
        try:
            if animated:
                QApplication.setEffectEnabled(effect, False)
            super().showPopup()
        finally:
            if animated:
                QApplication.setEffectEnabled(effect, True)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        pm = icons.pixmap("chevron-down", "text2" if self.isEnabled() else "off", 14, 2.0)
        p.drawPixmap(self.width() - 24, (self.height() - 14) // 2, pm)
        p.end()
