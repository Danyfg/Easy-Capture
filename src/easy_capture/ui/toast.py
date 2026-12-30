"""Notificación flotante (toast) que no roba el foco."""
from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import QElapsedTimer, QObject, QPoint, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..i18n import language, tr
from ..video_recorder import format_duration
from . import icons
from .motion import ENTER, Tween
from .mosaic import read_cover
from .tape import size_text
from .theme import qcolor
from .widgets import make_button, make_label, repolish

WIDTH, SHADOW = 404, 22
THUMB = (140, 92)


def _cover_pixmap(path: str) -> QPixmap:
    """La captura, desde su esquina superior izquierda, llenando la miniatura."""
    w, h = THUMB
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), 4, 4)
    p.setClipPath(clip)
    p.fillRect(0, 0, w, h, qcolor("float_hi"))
    image = read_cover(path, pm.size())
    if image.isNull():
        p.drawPixmap((w - 28) // 2, (h - 28) // 2, icons.pixmap("image", "float_text2", 28))
    else:
        k = max(w / image.width(), h / image.height())
        p.drawImage(QRectF(0, 0, w, h), image, QRectF(0, 0, w / k, h / k))
    p.end()
    return pm


class _TimeBar(QWidget):
    """Lo que falta para que se cierre."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.left = 1.0

    def set_left(self, left: float) -> None:
        self.left = max(0.0, min(1.0, left))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()  # el borde de abajo de la tarjeta, con sus esquinas
        clip.addRoundedRect(QRectF(0, self.height() - 40, self.width(), 40), 7, 7)
        p.setClipPath(clip)
        p.fillRect(QRectF(0, self.height() - 3, self.width() * self.left, 3), qcolor("accent"))
        p.end()


class Toast(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Easy Capture")
        self.setFixedWidth(WIDTH + 2 * SHADOW)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW, SHADOW, SHADOW, SHADOW)
        self.card = QFrame(self)
        self.card.setProperty("floating", True)
        outer.addWidget(self.card)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.thumb = QLabel(self.card)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignTop)
        self.col = QWidget(self.card)
        col = QVBoxLayout(self.col)
        col.setContentsMargins(0, 4, 0, 0)
        col.setSpacing(3)
        self.title = make_label("", "heading", self.col, wrap=True)
        self.body = make_label("", "note", self.col, wrap=True)
        self.extra = make_label("", "note", self.col, wrap=True)
        for label in (self.title, self.body, self.extra):
            col.addWidget(label)
        col.addStretch(1)
        top.addWidget(self.col, 1)
        root.addLayout(top)
        self._actions = QHBoxLayout()
        self._actions.setContentsMargins(0, 0, 0, 0)
        self._actions.setSpacing(2)
        root.addLayout(self._actions)
        self.btn_close = make_button("", "icon", "close", self.card, tip=tr("Cerrar aviso"), color="float_text", size=16)
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.clicked.connect(lambda: self.dismiss())
        self.bar = _TimeBar(self.card)

        self._clock = QElapsedTimer()
        self._total = self._remaining = 0  # ms
        self._tick = QTimer(self)
        self._tick.setInterval(33)
        self._tick.timeout.connect(self._ticked)
        self._place = QPoint()
        self._show = Tween(self, self._shown, ENTER)
        self._show.finished.connect(self._settled)
        self._closing = False

    # --- contenido -----------------------------------------------------------
    def set_content(
        self,
        title: str,
        body: str = "",
        *,
        thumb_path: str | None = None,
        icon_name: str | None = None,
        icon_color: str = "accent",
        extra: str = "",
        extra_object: str = "note",
        body_object: str = "note",
        actions: list[tuple[str, str | None, Callable[[], None]]] | None = None,
    ) -> None:
        self.thumb.setStyleSheet("")
        if thumb_path:
            self.thumb.setPixmap(_cover_pixmap(thumb_path))
            self.thumb.setFixedSize(*THUMB)
        elif icon_name:
            self.thumb.setPixmap(icons.pixmap(icon_name, icon_color, 26))
            self.thumb.setFixedSize(48, 48)
            self.set_tile(qcolor("float_hi").name())
        self.thumb.setVisible(bool(thumb_path or icon_name))
        room = WIDTH - 24 - (self.thumb.width() + 14 if thumb_path or icon_name else 0)

        # Ancho fijo y altura calculada (evita las idas y vueltas de heightForWidth)
        self.col.setFixedWidth(room)
        for label, text, name in ((self.title, title, "heading"), (self.body, body, body_object), (self.extra, extra, extra_object)):
            if label.objectName() != name:
                label.setObjectName(name)
                repolish(label)
            label.setText(text)
            label.setVisible(bool(text))
            self._fit_label(label, room - (26 if label is self.title else 0))

        while self._actions.count():
            w = self._actions.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        actions = actions or []
        for label, icon, cb in actions:
            btn = make_button(label, "flat", icon or "", self.card, color="float_text", size=17)
            btn.clicked.connect(lambda _=False, f=cb: self._run_action(f))
            self._actions.addWidget(btn)
        if 0 < len(actions) < 4:
            self._actions.addStretch(1)
        for layout in (self.col.layout(), self.card.layout(), self.layout()):
            layout.activate()

    def set_tile(self, color: str) -> None:
        """Cuadro de color detrás del icono (o en su lugar)."""
        self.thumb.setStyleSheet(f"background-color: {color}; border-radius: 6px;")

    @staticmethod
    def _fit_label(lbl: QLabel, width: int) -> None:
        lbl.setFixedWidth(width)
        h = lbl.heightForWidth(width)
        lbl.setFixedHeight(max(1, h if h > 0 else lbl.sizeHint().height()))

    def _run_action(self, cb: Callable[[], None]) -> None:
        self.dismiss(immediate=True)
        if cb is not None:
            QTimer.singleShot(0, cb)

    # --- mostrar / ocultar ---------------------------------------------------
    def popup(self, timeout_ms: int = 4200, animate: bool = True) -> None:
        was_visible = self.isVisible() and not self._closing
        self._closing = False
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self._place = QPoint(max(geo.x(), geo.right() - self.width() + SHADOW - 15),
                                 max(geo.y(), geo.bottom() - self.height() + SHADOW - 11))
        if not was_visible:
            self.setWindowOpacity(0.0)
            self.move(self._place)
        self.show()
        self.raise_()
        if was_visible and not animate:
            self._show.jump(1.0)
        else:
            self._show.go(1.0, 0.0 if not was_visible else None)
        self._total = self._remaining = max(800, timeout_ms)
        self.bar.set_left(1.0)
        self._clock.start()
        self._tick.start()

    def _shown(self, t: float) -> None:
        self.setWindowOpacity(t)
        self.move(self._place + QPoint(round(24 * (1 - t)), 0) if self._closing else self._place + QPoint(0, round(18 * (1 - t))))

    def _settled(self) -> None:
        if self._closing:
            self._closing = False
            self.hide()

    def _ticked(self) -> None:
        self._remaining -= self._clock.restart()
        self.bar.set_left(self._remaining / max(1, self._total))
        if self._remaining <= 0:
            self.dismiss()

    def dismiss(self, immediate: bool = False) -> None:
        if not self.isVisible() or (self._closing and not immediate):
            return
        self._tick.stop()
        self._closing = not immediate
        if immediate:
            self._show.stop()
            self.hide()
        else:
            self._show.go(0.0)
            if self._show.value == 0:
                self._settled()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._tick.stop()  # mientras el ratón está encima, no se cierra
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.isVisible() and not self._closing:
            self._remaining = max(self._remaining, 1500)
            self._clock.restart()
            self._tick.start()
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self._place_children)
        self._place_children()

    def _place_children(self) -> None:
        w, h = WIDTH, self.height() - 2 * SHADOW
        self.btn_close.move(w - 34, 6)
        self.btn_close.raise_()
        self.bar.setGeometry(0, h - 40, w, 40)
        self.bar.raise_()

    def paintEvent(self, _event) -> None:  # noqa: N802
        # Sombra pintada a mano: un efecto de Qt obligaría a recalcularla con cada paso del tiempo
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        card = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        for i in range(SHADOW, 0, -2):
            p.setBrush(QColor(0, 0, 0, round(3 + 9 * (1 - i / SHADOW))))
            p.drawRoundedRect(card.adjusted(-i, -i + 6, i, min(i + 6, SHADOW)), 7 + i, 7 + i)
        p.end()


class ToastManager(QObject):
    """Gestiona el toast único de la aplicación."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.toast = Toast()

    def _popup(self, timeout_ms: int, animate: bool = True) -> None:
        self.toast.popup(timeout_ms, animate=animate)

    def dismiss(self) -> None:
        self.toast.dismiss(immediate=True)

    def show_capture(
        self,
        outcome,
        on_open: Callable[[], None],
        on_folder: Callable[[], None],
        on_copy: Callable[[], None],
        on_pin: Callable[[], None],
        on_play: Callable[[], None],
    ) -> None:
        if not outcome.ok:
            self.show_error(outcome)
            return
        video = outcome.kind == "video"
        body = f"{size_text(outcome.width, outcome.height)} px"
        if video:
            body = f"{format_duration(outcome.duration)} · {body}"
        body += "\n" + tr("Lista para pegar con Ctrl+V") if outcome.clip and not video else f"\n{outcome.filename}"
        self.toast.set_content(
            tr("Vídeo guardado") if video else outcome.label if outcome.kind == "joined" else tr("{label} capturada", label=outcome.label),
            body,
            thumb_path=outcome.thumb or outcome.path,
            extra=outcome.warning or outcome.hint or "",
            extra_object="warn" if outcome.warning else "note",
            actions=[
                (tr("Copiar"), "copy", on_copy),
                (tr("Editar"), "pen", on_open),
                (tr("Ver"), "play", on_play) if video else (tr("Fijar"), "pin", on_pin),
                (tr("Abrir carpeta"), "folder", on_folder),
            ],
        )
        self._popup(7000)

    def show_exported(self, path: str, on_open: Callable[[], None], on_folder: Callable[[], None]) -> None:
        size = os.path.getsize(path) / 1024
        text = (f"{size / 1024:.1f}" if language() == "en" else f"{size / 1024:.1f}".replace(".", ",")) + " MB" if size >= 1024 else f"{max(1, round(size))} KB"
        self.toast.set_content(
            tr("Exportado"), f"{text} · {os.path.basename(path)}", icon_name="export",
            actions=[(tr("Abrir"), "open", on_open), (tr("Abrir carpeta"), "folder", on_folder)],
        )
        self._popup(5200)

    def show_color(self, hex_text: str, rgb_text: str, on_copy: Callable[[str], None]) -> None:
        self.toast.set_content(
            tr("{color} copiado", color=hex_text), rgb_text, icon_name="dropper",
            actions=[(tr("Copiar HEX"), "copy", lambda: on_copy(hex_text)), (tr("Copiar RGB"), "copy", lambda: on_copy(rgb_text))],
        )
        # En lugar del icono, una muestra del color
        self.toast.thumb.clear()
        self.toast.set_tile(f"{hex_text}; border: 1px solid rgba(255,255,255,90)")
        self._popup(5200)

    def show_error(self, outcome) -> None:
        self.toast.set_content(
            {"video": tr("No se pudo grabar"), "joined": tr("No se pudieron unir")}.get(outcome.kind, tr("No se pudo capturar")),
            outcome.error or tr("Ha ocurrido un error inesperado."),
            icon_name="warning",
            icon_color="float_danger",
            extra=outcome.hint,
            body_object="error",
        )
        self._popup(8500)

    def show_info(
        self, title: str, body: str = "", timeout_ms: int = 2000, icon_name: str | None = "camera", animate: bool = True
    ) -> None:
        self.toast.set_content(title, body, icon_name=icon_name)
        self._popup(timeout_ms, animate=animate)
