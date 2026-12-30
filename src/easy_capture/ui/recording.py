"""Interfaz de la grabación de vídeo: opciones, barra de control y marco de la zona."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import config, winapi
from ..i18n import tr
from ..video_recorder import Recorder, format_duration
from . import icons, theme
from .widgets import Segmented, ToggleRow, make_button, make_label, set_icon

_FLOATING = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
             | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)


def hide_from_capture(widget: QWidget) -> bool:
    """La ventana se ve en pantalla pero no en las capturas (Windows 10 2004 o posterior)."""
    call = ctypes.windll.user32.SetWindowDisplayAffinity
    call.argtypes = [wt.HWND, wt.DWORD]
    return bool(call(int(widget.winId()), 0x11))  # WDA_EXCLUDEFROMCAPTURE


def to_logical(rect: tuple[int, int, int, int]) -> tuple[QRect, QRect]:
    """Píxeles físicos -> coordenadas de Qt. Devuelve (rectángulo, pantalla)."""
    left, top, right, bottom = rect
    monitor = winapi.monitor_at_point((left + right) // 2, (top + bottom) // 2)
    screens = QGuiApplication.screens()
    screen = next((s for s in screens if s.name().lower() == (monitor.device or "").lower()),
                  QGuiApplication.primaryScreen())
    geo = screen.geometry()
    fx, fy = geo.width() / monitor.width, geo.height() / monitor.height
    x, y = geo.x() + round((left - monitor.left) * fx), geo.y() + round((top - monitor.top) * fy)
    return QRect(x, y, round((right - left) * fx), round((bottom - top) * fy)), screen.availableGeometry()


class RecordDialog(QDialog):
    """Qué grabar y con qué sonido. Las opciones se recuerdan."""

    def __init__(self, settings: config.Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Grabar vídeo — Easy Capture"))
        self.setModal(True)
        self.setFixedWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(make_label(tr("Grabar vídeo"), "title", self))

        lay.addWidget(make_label(tr("Qué grabar"), "strong", self))
        self.area = Segmented([(tr("Pantalla completa"), "fullscreen"), (tr("Una región"), "region")], self, item_width=194,
                              tip=tr("Qué grabar"))
        self.area.setCurrentIndex(self.area.findData(settings.video_area))
        lay.addWidget(self.area)

        lay.addSpacing(4)
        lay.addWidget(make_label(tr("Audio"), "strong", self))
        self.sw_system = ToggleRow(tr("Sonido del equipo"), settings.video_system_audio,
                                   tr("Lo que suena por los altavoces: vídeos, llamadas, juegos…"))
        self.sw_mic = ToggleRow(tr("Micrófono"), settings.video_microphone, tr("Tu voz, con el micrófono predeterminado de Windows"))
        for sw in (self.sw_system, self.sw_mic):
            sw.toggled.connect(self._update_note)
            lay.addWidget(sw)
        self.note = make_label("", "note", self, wrap=True)
        lay.addWidget(self.note)

        lay.addSpacing(4)
        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = make_button(tr("Cancelar"), "flat", parent=self)
        cancel.clicked.connect(self.reject)
        self.btn_start = make_button(tr("Empezar a grabar"), "primary", "video", self)
        self.btn_start.setDefault(True)
        self.btn_start.clicked.connect(self.accept)
        foot.addWidget(cancel)
        foot.addWidget(self.btn_start)
        lay.addLayout(foot)
        self._update_note()

    def _update_note(self, *_args) -> None:
        system, mic = self.sw_system.isChecked(), self.sw_mic.isChecked()
        self.note.setText(
            tr("Se grabarán mezclados el sonido del equipo y tu voz. Usa auriculares para evitar eco.") if system and mic
            else tr("Se grabará lo que suene en el equipo, sin tu voz.") if system
            else tr("Se grabará solo tu voz.") if mic
            else tr("El vídeo se grabará sin audio."))

    def apply_to(self, settings: config.Settings) -> None:
        settings.video_area = self.area.currentData()
        settings.video_system_audio = self.sw_system.isChecked()
        settings.video_microphone = self.sw_mic.isChecked()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        theme.titlebar(self)


class RegionFrame(QWidget):
    """Línea y esquinas rojas alrededor de la zona grabada; no se puede pulsar ni sale en el vídeo."""

    THICK, LINE, CORNER = 5, 2, 26

    def __init__(self, rect: tuple[int, int, int, int]):
        super().__init__(None, _FLOATING | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        inner, _screen = to_logical(rect)
        t = self.THICK
        outer = inner.adjusted(-t, -t, t, t)
        self.setGeometry(outer)
        size = QRect(QPoint(0, 0), outer.size())
        ring = QRegion(size).subtracted(QRegion(size.adjusted(t, t, -t, -t)))
        inside = size.adjusted(t, t, -t, -t)
        thin = QRegion(inside.adjusted(-self.LINE, -self.LINE, self.LINE, self.LINE)).subtracted(QRegion(inside))
        corners, c = QRegion(), self.CORNER
        for x in (0, size.width() - c):
            for y in (0, size.height() - c):
                corners = corners.united(QRect(x, y, c, c))
        self.setMask(thin.united(ring.intersected(corners)))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), theme.qcolor("record"))
        p.end()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        hide_from_capture(self)


class RecordBar(QFrame):
    """Barra flotante: tiempo, pausa y detener. No sale en el vídeo."""

    stop_requested = Signal()

    def __init__(self, recorder: Recorder):
        super().__init__(None, _FLOATING)
        self.recorder = recorder
        self.setProperty("floating", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._grab: QPoint | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 8, 8)
        lay.setSpacing(8)
        self.dot = QLabel(self)
        self.dot.setFixedSize(12, 12)
        lay.addWidget(self.dot)
        self.time_label = make_label("00:00", "heading", self)
        self.time_label.setMinimumWidth(56)
        lay.addWidget(self.time_label)
        names = [t.name for t in recorder._audio.tracks] if recorder._audio else []
        for name, icon, tip in (("system", "speaker", tr("Grabando el sonido del equipo")),
                                ("microphone", "mic", tr("Grabando el micrófono"))):
            if name in names:
                lbl = QLabel(self)
                lbl.setPixmap(icons.pixmap(icon, "float_text2", 17))
                lbl.setToolTip(tip)
                lay.addWidget(lbl)
        if not names:
            lay.addWidget(make_label(tr("Sin audio"), "muted", self))
        if recorder.warnings:
            lay.addWidget(make_label(" ".join(recorder.warnings), "warn", self))
        self.btn_pause = make_button("", "icon", "pause", self, color="float_text", tip=tr("Pausar"))
        self.btn_pause.clicked.connect(self._toggle_pause)
        lay.addWidget(self.btn_pause)
        self.btn_stop = make_button(tr("Detener"), "flat", "stop", self, color="record")
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        lay.addWidget(self.btn_stop)
        for btn in (self.btn_pause, self.btn_stop):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)
        self._paused = False
        self._sync()

    def place(self, rect: tuple[int, int, int, int]) -> None:
        """Centrada bajo la zona grabada, siempre dentro de la pantalla."""
        self.adjustSize()
        zone, screen = to_logical(rect)
        x = zone.center().x() - self.width() // 2
        y = zone.bottom() + 12
        if y + self.height() > screen.bottom():
            y = screen.bottom() - self.height() - 12
        self.move(max(screen.left(), min(x, screen.right() - self.width())), max(screen.top(), y))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # Recortada y no transparente: así Windows puede dejarla fuera de las capturas
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 5, 5)
        self.setMask(QRegion(shape.toFillPolygon().toPolygon()))

    def _sync(self) -> None:
        self.dot.setStyleSheet(f"background-color: {theme.color('accent' if self._paused else 'record')}; border-radius: 6px;")
        set_icon(self.btn_pause, "play" if self._paused else "pause", color="float_text")
        self.btn_pause.setToolTip(tr("Continuar") if self._paused else tr("Pausar"))

    def _toggle_pause(self) -> None:
        self._paused = self.recorder.toggle_pause()
        self._sync()

    def _tick(self) -> None:
        self.time_label.setText(format_duration(self.recorder.clock.elapsed()))

    def set_saving(self) -> None:
        self._timer.stop()
        self.time_label.setText(tr("Guardando…"))
        self.btn_pause.setEnabled(False)
        self.btn_stop.setEnabled(False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        hide_from_capture(self)
        self._timer.start()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._grab = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._grab is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._grab)
