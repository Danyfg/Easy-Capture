"""Notificación flotante (toast) que no roba el foco."""
from __future__ import annotations

import os

from typing import Callable

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPixmap
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ..video_recorder import format_duration
from . import icons
from .theme import COLORS
from .widgets import make_button, repolish, rounded_thumbnail

_TOAST_QSS = """
QFrame#toastCard {
    background-color: #151A28;
    border: 1px solid #2F3B57;
    border-radius: 14px;
}
QLabel#toastTitle { font-size: 10.5pt; font-weight: 700; color: #F2F5FD; }
QLabel#toastBody { color: #929DB8; font-size: 8.5pt; }
QLabel#toastWarn { color: #FFC06B; font-size: 8.5pt; }
QLabel#toastError { color: #FFB3BB; font-size: 9.5pt; }
QLabel#toastHint { color: #98A6C4; font-size: 8.5pt; }
QPushButton#toastBtn {
    background-color: #232B3E; border: 1px solid #34415F; border-radius: 8px;
    padding: 5px 10px; color: #DCE3F5; font-weight: 600; font-size: 8.5pt;
}
QPushButton#toastBtn:hover { background-color: #2F3952; border-color: #47567D; }
QPushButton#toastBtn:pressed { background-color: #273048; }
"""


class Toast(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setWindowTitle("Easy Capture")
        self.setStyleSheet(_TOAST_QSS)
        self.setFixedWidth(510)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        self.card = QFrame(self)
        self.card.setObjectName("toastCard")
        outer.addWidget(self.card)
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(38)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 170))
        self.card.setGraphicsEffect(shadow)

        root = QHBoxLayout(self.card)
        root.setContentsMargins(14, 12, 12, 12)
        root.setSpacing(12)
        self.thumb = QLabel(self.card)
        self.thumb.setFixedSize(112, 72)
        self.thumb.setStyleSheet("background: transparent;")
        root.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignTop)

        self.col = QWidget(self.card)
        self.col.setObjectName("toastCol")
        self.col.setStyleSheet("background: transparent;")
        self.col.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        col = QVBoxLayout(self.col)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self.title = QLabel(self.col)
        self.title.setObjectName("toastTitle")
        self.title.setWordWrap(True)
        col.addWidget(self.title)
        self.body = QLabel(self.col)
        self.body.setObjectName("toastBody")
        self.body.setWordWrap(True)
        col.addWidget(self.body)
        self.extra = QLabel(self.col)
        self.extra.setObjectName("toastHint")
        self.extra.setWordWrap(True)
        self.extra.hide()
        col.addWidget(self.extra)
        self._actions = QHBoxLayout()
        self._actions.setContentsMargins(0, 8, 0, 0)
        self._actions.setSpacing(6)
        col.addLayout(self._actions)
        root.addWidget(self.col, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(150)
        self._fade.finished.connect(self._on_fade_finished)
        self._closing = False
        self._last_timeout = 4000

    # --- contenido -----------------------------------------------------------
    def set_content(
        self,
        title: str,
        body: str = "",
        *,
        thumb_path: str | None = None,
        icon_name: str | None = None,
        icon_color: str = COLORS["accent"],
        extra: str = "",
        extra_object: str = "toastHint",
        body_object: str = "toastBody",
        actions: list[tuple[str, str | None, Callable[[], None]]] | None = None,
    ) -> None:
        # Imagen/insignia de la izquierda y ancho disponible para el texto
        if thumb_path:
            self.thumb.setPixmap(rounded_thumbnail(thumb_path, 112, 72, 8, 2.0))
            self.thumb.setFixedSize(112, 72)
            self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.thumb.setStyleSheet("background: transparent;")
            self.thumb.show()
            thumb_w = 112
        elif icon_name:
            pm = icons.pixmap(icon_name, icon_color, 30, 1.7)
            self.thumb.setPixmap(pm)
            self.thumb.setFixedSize(44, 44)
            self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.thumb.setStyleSheet("background-color: rgba(255,255,255,14); border-radius: 12px;")
            self.thumb.show()
            thumb_w = 44
        else:
            self.thumb.hide()
            thumb_w = 0
        col_w = 446 - (thumb_w + 12 if thumb_w else 0)

        # Texto: ancho fijo y altura calculada (evita las idas y vueltas de heightForWidth)
        self.col.setFixedWidth(col_w)
        self.title.setText(title)
        self._fit_label(self.title, col_w)
        self.body.setObjectName(body_object)
        repolish(self.body)
        self.body.setText(body)
        self.body.setVisible(bool(body))
        if body:
            self._fit_label(self.body, col_w)
        if extra:
            self.extra.setObjectName(extra_object)
            repolish(self.extra)
            self.extra.setText(extra)
            self._fit_label(self.extra, col_w)
            self.extra.show()
        else:
            self.extra.hide()

        while self._actions.count():
            item = self._actions.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for label, icon_name_btn, cb in actions or []:
            btn = make_button(label, "toastBtn", icon_name_btn, "#DCE3F5", 14, self.col)
            btn.clicked.connect(lambda _=False, f=cb: self._run_action(f))
            self._actions.addWidget(btn)
        self._actions.setContentsMargins(0, 8 if actions else 0, 0, 0)
        try:
            self.col.layout().activate()
            self.card.layout().activate()
            self.layout().activate()
        except Exception:
            pass

    @staticmethod
    def _fit_label(lbl: QLabel, width: int) -> None:
        lbl.setFixedWidth(width)
        h = lbl.heightForWidth(width)
        if h <= 0:
            h = lbl.sizeHint().height()
        lbl.setFixedHeight(max(1, h))

    def _run_action(self, cb: Callable[[], None]) -> None:
        self.dismiss(immediate=True)
        if cb is not None:
            QTimer.singleShot(0, cb)

    # --- mostrar / ocultar ---------------------------------------------------
    def popup(self, timeout_ms: int = 4200, animate: bool = True) -> None:
        self._closing = False
        self._last_timeout = timeout_ms
        was_visible = self.isVisible() and not self._closing
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen is not None else None
        self.adjustSize()
        if geo is not None:
            x = geo.x() + geo.width() - self.width() - 4
            y = geo.y() + geo.height() - self.height() - 4
            self.move(max(geo.x(), x), max(geo.y(), y))
        self._fade.stop()
        if not was_visible:
            self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        if was_visible and not animate:
            self.setWindowOpacity(1.0)
        else:
            self._fade.setStartValue(self.windowOpacity())
            self._fade.setEndValue(1.0)
            self._fade.setDuration(150)
            self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._fade.start()
        self._timer.start(max(800, timeout_ms))

    def dismiss(self, immediate: bool = False) -> None:
        if not self.isVisible() or self._closing:
            return
        self._timer.stop()
        if immediate:
            self._closing = False
            self.hide()
            return
        self._closing = True
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.setDuration(140)
        self._fade.start()

    def _on_fade_finished(self) -> None:
        if self._closing:
            self._closing = False
            self.hide()

    def enterEvent(self, event) -> None:  # noqa: N802
        if self._timer.isActive() and not self._closing:
            self._timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.isVisible() and not self._closing:
            self._timer.start(2200)
        super().leaveEvent(event)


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
    ) -> None:
        if not outcome.ok:
            self.show_error(outcome)
            return
        extra = ""
        extra_obj = "toastHint"
        if outcome.warning:
            extra = outcome.warning
            extra_obj = "toastWarn"
        elif outcome.hint:
            extra = outcome.hint
        body = f"{outcome.width} × {outcome.height} px  ·  {outcome.filename}"
        video = outcome.kind == "video"
        if video:
            body = f"{format_duration(outcome.duration)}  ·  {body}"
        if outcome.method in ("cdp", "scroll"):
            how = "Modo captura (CDP)" if outcome.method == "cdp" else "Desplazamiento automático"
            body += f"  ·  {how}"
        self.toast.set_content(
            "Vídeo guardado" if video else outcome.label if outcome.kind == "joined" else f"{outcome.label} capturada",
            body,
            thumb_path=outcome.thumb or outcome.path,
            extra=extra,
            extra_object=extra_obj,
            actions=[
                ("Copiar", "copy", on_copy),
                ("Reproducir", "play", on_open) if video else ("Abrir", "zoom", on_open),
                *([] if video else [("Fijar", "pin", on_pin)]),
                ("Carpeta", "folder", on_folder),
            ],
        )
        self._popup(5200)

    def show_exported(self, path: str, on_open: Callable[[], None], on_folder: Callable[[], None]) -> None:
        size = os.path.getsize(path) / 1024
        text = f"{size / 1024:.1f} MB".replace(".", ",") if size >= 1024 else f"{max(1, round(size))} KB"
        self.toast.set_content(
            "Exportado", f"{text}  ·  {os.path.basename(path)}", icon_name="export", icon_color="#9FB4FF",
            actions=[("Abrir", "open", on_open), ("Carpeta", "folder", on_folder)],
        )
        self._popup(5200)

    def show_color(self, hex_text: str, rgb_text: str, on_copy: Callable[[str], None]) -> None:
        self.toast.set_content(
            f"{hex_text} copiado", rgb_text, icon_name="dropper",
            actions=[("Copiar HEX", "copy", lambda: on_copy(hex_text)), ("Copiar RGB", "copy", lambda: on_copy(rgb_text))],
        )
        # En lugar del icono, una muestra del color
        self.toast.thumb.clear()
        self.toast.thumb.setStyleSheet(
            f"background-color: {hex_text}; border: 1px solid rgba(255,255,255,90); border-radius: 12px;")
        self._popup(5200)

    def show_error(self, outcome) -> None:
        self.toast.set_content(
            {"video": "No se pudo grabar", "joined": "No se pudieron unir"}.get(outcome.kind, "No se pudo capturar"),
            outcome.error or "Ha ocurrido un error inesperado.",
            icon_name="warning",
            icon_color=COLORS["warning"],
            extra=outcome.hint,
            extra_object="toastHint",
            body_object="toastError",
            actions=[],
        )
        self._popup(8500)

    def show_info(
        self, title: str, body: str = "", timeout_ms: int = 2000, icon_name: str | None = "camera", animate: bool = True
    ) -> None:
        self.toast.set_content(title, body, icon_name=icon_name, icon_color="#9FB4FF")
        self._popup(timeout_ms, animate=animate)
