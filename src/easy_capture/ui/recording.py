"""Interfaz de la grabación de vídeo: opciones, barra de control y marco de la zona."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QRegion
from PySide6.QtWidgets import QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .. import config, winapi
from ..video_recorder import Recorder, format_duration
from . import icons
from .widgets import ToggleRow, make_button, make_label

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
        self.setWindowTitle("Grabar vídeo — Easy Capture")
        self.setModal(True)
        self.setFixedWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        title = make_label("Grabar vídeo", "appTitle", self)
        title.setStyleSheet("font-size: 16pt;")
        lay.addWidget(title)

        lay.addWidget(make_label("Qué grabar", "sectionTitle", self))
        row = QHBoxLayout()
        row.setSpacing(8)
        self._areas = QButtonGroup(self)
        self.btn_full = make_button("Pantalla completa", "toggleChip", "screen", "#C9D5FF", 16, self)
        self.btn_region = make_button("Una región", "toggleChip", "region", "#C9D5FF", 16, self)
        for btn in (self.btn_full, self.btn_region):
            btn.setCheckable(True)
            self._areas.addButton(btn)
            row.addWidget(btn, 1)
        (self.btn_region if settings.video_area == "region" else self.btn_full).setChecked(True)
        lay.addLayout(row)

        lay.addSpacing(4)
        lay.addWidget(make_label("Audio", "sectionTitle", self))
        self.sw_system = ToggleRow("Sonido del equipo", settings.video_system_audio,
                                   "Lo que suena por los altavoces: vídeos, llamadas, juegos…")
        self.sw_mic = ToggleRow("Micrófono", settings.video_microphone, "Tu voz, con el micrófono predeterminado de Windows")
        for sw in (self.sw_system, self.sw_mic):
            sw.toggled.connect(self._update_note)
            lay.addWidget(sw)
        self.note = make_label("", "groupDesc", self, wrap=True)
        lay.addWidget(self.note)

        lay.addSpacing(4)
        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = make_button("Cancelar", "ghostBtn", parent=self)
        cancel.clicked.connect(self.reject)
        self.btn_start = make_button("Empezar a grabar", "primaryBtnSmall", "video", "#FFFFFF", 16, self)
        self.btn_start.setDefault(True)
        self.btn_start.clicked.connect(self.accept)
        foot.addWidget(cancel)
        foot.addWidget(self.btn_start)
        lay.addLayout(foot)
        self._update_note()

    def _update_note(self, *_args) -> None:
        system, mic = self.sw_system.isChecked(), self.sw_mic.isChecked()
        self.note.setText(
            "Se grabarán mezclados el sonido del equipo y tu voz. Usa auriculares para evitar eco." if system and mic
            else "Se grabará lo que suene en el equipo, sin tu voz." if system
            else "Se grabará solo tu voz." if mic
            else "El vídeo se grabará sin audio.")

    def apply_to(self, settings: config.Settings) -> None:
        settings.video_area = "region" if self.btn_region.isChecked() else "fullscreen"
        settings.video_system_audio = self.sw_system.isChecked()
        settings.video_microphone = self.sw_mic.isChecked()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        winapi.set_dark_titlebar(int(self.winId()))


class RegionFrame(QWidget):
    """Marco rojo alrededor de la zona grabada; no se puede pulsar ni sale en el vídeo."""

    THICK = 3

    def __init__(self, rect: tuple[int, int, int, int]):
        super().__init__(None, _FLOATING | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        inner, _screen = to_logical(rect)
        t = self.THICK
        outer = inner.adjusted(-t, -t, t, t)
        self.setGeometry(outer)
        size = QRect(QPoint(0, 0), outer.size())
        self.setMask(QRegion(size).subtracted(QRegion(size.adjusted(t, t, -t, -t))))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#FF3B4E"))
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
        self.setObjectName("recordBar")
        self.setStyleSheet("QFrame#recordBar { background-color: #151924; border: 1px solid #3B4763; }")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._grab: QPoint | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 8, 8)
        lay.setSpacing(8)
        self.dot = QLabel(self)
        self.dot.setFixedSize(12, 12)
        lay.addWidget(self.dot)
        self.time_label = make_label("00:00", "cardTitle", self)
        self.time_label.setMinimumWidth(52)
        lay.addWidget(self.time_label)
        names = [t.name for t in recorder._audio.tracks] if recorder._audio else []
        for name, icon, tip in (("system", "speaker", "Grabando el sonido del equipo"),
                                ("microphone", "mic", "Grabando el micrófono")):
            if name in names:
                lbl = QLabel(self)
                lbl.setPixmap(icons.pixmap(icon, "#C9D5FF", 16))
                lbl.setToolTip(tip)
                lay.addWidget(lbl)
        if not names:
            lay.addWidget(make_label("Sin audio", "muted", self))
        if recorder.warnings:
            warn = make_label(" ".join(recorder.warnings), None, self)
            warn.setStyleSheet("color: #FFC06B; font-size: 9pt;")
            lay.addWidget(warn)
        self.btn_pause = make_button("", "secondaryBtn", "pause", "#DCE3F5", 16, self)
        self.btn_pause.clicked.connect(self._toggle_pause)
        lay.addWidget(self.btn_pause)
        self.btn_stop = make_button("Detener", "secondaryBtn", "stop", "#FF5F6D", 16, self)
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

    def _sync(self) -> None:
        self.dot.setStyleSheet(f"background-color: {'#FFB454' if self._paused else '#FF3B4E'}; border-radius: 6px;")
        self.btn_pause.setIcon(icons.icon("play" if self._paused else "pause", "#DCE3F5", 16))
        self.btn_pause.setToolTip("Continuar" if self._paused else "Pausar")

    def _toggle_pause(self) -> None:
        self._paused = self.recorder.toggle_pause()
        self._sync()

    def _tick(self) -> None:
        self.time_label.setText(format_duration(self.recorder.clock.elapsed()))

    def set_saving(self) -> None:
        self._timer.stop()
        self.time_label.setText("Guardando…")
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
