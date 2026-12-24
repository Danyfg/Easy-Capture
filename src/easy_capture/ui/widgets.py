"""Componentes reutilizables de la interfaz."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImageReader, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QListView, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from ..exporter import IMAGE_FORMATS, VIDEO_FORMATS
from . import icons
from .theme import COLORS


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


def make_button(
    text: str,
    object_name: str = "secondaryBtn",
    icon_name: str | None = None,
    icon_color: str = "#DCE3F5",
    icon_size: int = 18,
    parent: QWidget | None = None,
) -> QPushButton:
    btn = QPushButton(text, parent)
    btn.setObjectName(object_name)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        btn.setIcon(icons.icon(icon_name, icon_color, icon_size))
        btn.setIconSize(QSize(icon_size, icon_size))
    return btn


def make_label(text: str, object_name: str | None = None, parent: QWidget | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    if object_name:
        lbl.setObjectName(object_name)
    if wrap:
        lbl.setWordWrap(True)
    return lbl


def elide(text: str, width: int, mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight) -> str:
    metrics = QFontMetrics(QLabel().font())
    return metrics.elidedText(text, mode, width)


def format_when(ts: float | None) -> str:
    """Fecha legible y relativa en español."""
    if not ts:
        return ""
    now = time.time()
    diff = now - ts
    if diff < 60:
        return "hace un momento"
    if diff < 3600:
        mins = int(diff // 60)
        return f"hace {mins} min"
    lt = time.localtime(ts)
    today = time.localtime(now)
    hm = time.strftime("%H:%M", lt)
    if (lt.tm_year, lt.tm_yday) == (today.tm_year, today.tm_yday):
        return f"hoy {hm}"
    if time.strftime("%Y", lt) == time.strftime("%Y", today):
        return time.strftime("%d/%m ", lt) + hm
    return time.strftime("%d/%m/%Y", lt)


# --- Interruptor ------------------------------------------------------------
class ToggleSwitch(QAbstractButton):
    """Interruptor deslizante moderno (en lugar de una casilla clásica)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(44, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._offset = 0.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = float(value)
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        self._anim.stop()
        self._offset = 1.0 if self.isChecked() else 0.0
        self.update()

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        r = h / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        if self.isEnabled() and self.isChecked():
            grad = QLinearGradient(0, 0, w, 0)
            grad.setColorAt(0.0, QColor("#5D7CFF"))
            grad.setColorAt(1.0, QColor("#8B5CF6"))
            p.setBrush(grad)
        else:
            p.setBrush(QColor("#3A445E") if self.isChecked() else QColor("#2B3349"))
        p.drawRoundedRect(QRectF(0, 0, w, h), r, r)
        kr = r - 3.0
        cx = r + self._offset * (w - 2 * r)
        p.setBrush(QColor("#FFFFFF") if self.isChecked() else QColor("#AEB8CF"))
        p.drawEllipse(QPointF(cx, h / 2.0), kr, kr)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor(93, 124, 255, 120))
            p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), r, r)
        p.end()


class ToggleRow(QWidget):
    """Fila con texto a la izquierda e interruptor a la derecha."""

    toggled = Signal(bool)

    def __init__(self, text: str, checked: bool = False, tooltip: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._label = QLabel(text, self)
        self._label.setObjectName("fieldLabel")
        self._label.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)
        self.switch = ToggleSwitch(self)
        self.switch.setChecked(checked)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._label, 1)
        lay.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignRight)
        self.switch.toggled.connect(self.toggled.emit)
        self._label.mouseReleaseEvent = self._label_clicked  # type: ignore[method-assign]

    def _label_clicked(self, event) -> None:
        if self.isEnabled():
            self.switch.toggle()

    def isChecked(self) -> bool:  # noqa: N802
        return self.switch.isChecked()

    def setChecked(self, value: bool) -> None:  # noqa: N802
        self.switch.setChecked(value)

    def text(self) -> str:
        return self._label.text()

    def setText(self, text: str) -> None:  # noqa: N802
        self._label.setText(text)


# --- Marco pulsable ---------------------------------------------------------
class ClickableFrame(QFrame):
    clicked = Signal()
    right_clicked = Signal(object)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._enabled_state = True

    def setEnabledState(self, enabled: bool) -> None:  # noqa: N802
        self._enabled_state = enabled
        self.setProperty("disabled", not enabled)
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
        repolish(self)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            if self._enabled_state:
                self.clicked.emit()
                event.accept()
                return
        if event.button() == Qt.MouseButton.RightButton and self.rect().contains(event.position().toPoint()):
            self.right_clicked.emit(event.globalPosition().toPoint())
        super().mouseReleaseEvent(event)


# --- Selector desplegable con flecha dibujada -------------------------------
class ComboBox(QComboBox):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMaxVisibleItems(12)
        view = QListView(self)
        view.setObjectName("delayOptions")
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
        pm = icons.pixmap("chevron-down", COLORS["muted"] if self.isEnabled() else COLORS["dim"], 14, 2.0)
        x = self.width() - 24
        y = (self.height() - 14) // 2
        p.drawPixmap(x, y, pm)
        p.end()


class HotkeyChip(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("hotkeyChip")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_combo(self, combo: str) -> None:
        self.setText(combo.replace("+", " + "))

    def set_enabled_state(self, enabled: bool) -> None:
        self.setProperty("disabled", "false" if enabled else "true")
        repolish(self)


# --- Miniaturas -------------------------------------------------------------
def rounded_thumbnail(path: str, w: int, h: int, radius: int = 8, dpr: float = 2.0) -> QPixmap:
    """Miniatura «cover» (parte superior) con esquinas redondeadas."""
    tw, th = int(round(w * dpr)), int(round(h * dpr))
    out = QPixmap(tw, th)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, tw, th), radius * dpr, radius * dpr)
    p.setClipPath(clip)
    p.fillRect(0, 0, tw, th, QColor("#0B0E15"))
    drawn = False
    try:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and size.width() > 0 and size.height() > 0:
            scale = max(tw / size.width(), th / size.height())
            sw = max(tw, int(math.ceil(size.width() * scale)))
            sh = max(th, int(math.ceil(size.height() * scale)))
            reader.setScaledSize(QSize(sw, sh))
            img = reader.read()
            if not img.isNull():
                x = (img.width() - tw) // 2
                p.drawImage(QRectF(0, 0, tw, th), img, QRectF(x, 0, tw, th))
                drawn = True
    except Exception:
        drawn = False
    if not drawn:
        # Marcador de posición con el icono de imagen
        pm = icons.pixmap("image", COLORS["dim"], 28, 1.7)
        p.drawPixmap(int((tw - pm.width()) / 2), int((th - pm.height()) / 2), pm)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class RecentCard(ClickableFrame):
    """Tarjeta de una captura reciente."""

    open_requested = Signal(str)
    copy_requested = Signal(str)
    folder_requested = Signal(str)
    export_requested = Signal(str, str)
    print_requested = Signal(str)
    text_requested = Signal(str)
    qr_requested = Signal(str)
    pin_requested = Signal(str)
    join_requested = Signal(str)
    delete_requested = Signal(str)

    THUMB_W, THUMB_H = 168, 98

    def __init__(self, entry: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.entry = entry
        self.path = str(entry.get("path", ""))
        self.setObjectName("recentCard")
        self.setFixedWidth(self.THUMB_W + 16)
        self.setFixedHeight(self.THUMB_H + 72)
        self.setToolTip(f"{self.path}\n{entry.get('title') or ''}".strip())
        self.clicked.connect(lambda: self.open_requested.emit(self.path))
        self.right_clicked.connect(self._show_menu)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(5)
        thumb = QLabel(self)
        thumb.setFixedSize(self.THUMB_W, self.THUMB_H)
        self.is_video = entry.get("kind") == "video"
        pixmap = rounded_thumbnail(str(entry.get("thumb") or self.path), self.THUMB_W, self.THUMB_H, 8, 2.0)
        if self.is_video:
            p = QPainter(pixmap)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 13, 20, 190))
            p.drawEllipse(QPointF(self.THUMB_W / 2, self.THUMB_H / 2), 19, 19)
            p.drawPixmap(self.THUMB_W // 2 - 10, self.THUMB_H // 2 - 10, icons.pixmap("play", "#FFFFFF", 20))
            p.end()
        thumb.setPixmap(pixmap)
        thumb.setStyleSheet("background: transparent;")
        lay.addWidget(thumb)

        label = str(entry.get("label") or "Captura")
        title = str(entry.get("title") or "").strip()
        if title and entry.get("kind") in ("browser_page", "document"):
            label = title
        name = make_label("", "recentName", self)
        name.setText(name.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, self.THUMB_W))
        lay.addWidget(name)

        w, h = entry.get("width", 0), entry.get("height", 0)
        meta_bits = []
        if self.is_video:
            seconds = int(entry.get("duration") or 0)
            meta_bits.append(f"{seconds // 60:02d}:{seconds % 60:02d}")
            w = h = 0
        if w and h:
            meta_bits.append(f"{w} × {h}")
        when = format_when(entry.get("created"))
        if when:
            meta_bits.append(when)
        meta = make_label(" · ".join(meta_bits), "recentMeta", self)
        lay.addWidget(meta)

    def _show_menu(self, global_pos) -> None:
        menu = QMenu(self)
        menu.addAction(icons.icon("zoom", "#DCE3F5", 16), "Reproducir" if self.is_video else "Abrir y editar", lambda: self.open_requested.emit(self.path))
        menu.addAction(icons.icon("copy", "#DCE3F5", 16), "Copiar vídeo" if self.is_video else "Copiar imagen", lambda: self.copy_requested.emit(self.path))
        if not self.is_video:
            menu.addAction(icons.icon("pin", "#DCE3F5", 16), "Fijar en pantalla", lambda: self.pin_requested.emit(self.path))
            menu.addAction(icons.icon("join", "#DCE3F5", 16), "Unir con otras…", lambda: self.join_requested.emit(self.path))
            menu.addAction(icons.icon("ocr", "#DCE3F5", 16), "Copiar texto…", lambda: self.text_requested.emit(self.path))
            menu.addAction(icons.icon("qr", "#DCE3F5", 16), "Leer código QR…", lambda: self.qr_requested.emit(self.path))
        menu.addAction(icons.icon("folder", "#DCE3F5", 16), "Abrir carpeta", lambda: self.folder_requested.emit(self.path))
        menu.addSeparator()
        sub = menu.addMenu(icons.icon("export", "#DCE3F5", 16), "Exportar como")
        for ext, name in (VIDEO_FORMATS if self.is_video else IMAGE_FORMATS).items():
            sub.addAction(f"{name} (*{ext})", lambda e=ext: self.export_requested.emit(self.path, e))
        if not self.is_video:
            menu.addAction(icons.icon("print", "#DCE3F5", 16), "Imprimir…", lambda: self.print_requested.emit(self.path))
        menu.addSeparator()
        menu.addAction(icons.icon("trash", "#FFB0BA", 16), "Eliminar", lambda: self.delete_requested.emit(self.path))
        menu.exec(global_pos)
