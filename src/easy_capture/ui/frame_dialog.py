"""Ventana para elegir fondo, margen, esquinas y sombra de una captura."""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QColorDialog, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from .. import framing, winapi
from . import icons
from .widgets import make_button, make_label

PREVIEW = QSize(560, 330)
_QSS = """
QSlider::groove:horizontal { height: 6px; background: #232B40; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #6C7BFF; border-radius: 3px; }
QSlider::handle:horizontal { background: #F0F3FB; width: 16px; margin: -5px 0; border-radius: 8px; }
QPushButton#tone { background: transparent; border: 2px solid transparent; border-radius: 10px; padding: 0; }
QPushButton#tone:hover { border-color: #46547A; }
QPushButton#tone:checked { border-color: #FFFFFF; }
"""

_last: dict = dict(framing.DEFAULT)  # lo último aplicado, para repetirlo en la siguiente captura


def _tone_pixmap(background: str, side: int = 32) -> QPixmap:
    pm = QPixmap(side * 2, side * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    r = QRectF(1, 1, side - 2, side - 2)
    tones = framing.colors(background)
    if tones:
        gradient = QLinearGradient(r.topLeft(), r.bottomRight())
        for i, tone in enumerate(tones):
            gradient.setColorAt(i / max(1, len(tones) - 1), QColor(tone))
        p.setBrush(QBrush(gradient))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.drawRoundedRect(r, 7, 7)
    else:
        p.setBrush(QColor("#F4F6FA"))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.drawRoundedRect(r, 7, 7)
        p.setPen(QPen(QColor("#FF5F6D"), 2.4))
        inner = r.adjusted(6, 6, -6, -6)
        p.drawLine(inner.bottomLeft(), inner.topRight())
    p.end()
    return pm


class FrameDialog(QDialog):
    def __init__(self, image: QImage, frame: dict | None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Fondo y sombra — Easy Capture")
        self.setStyleSheet(_QSS)
        self.removed = False
        self._frame = dict(frame or _last)
        self._sample = self._make_sample(image)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(14)
        self.preview = QLabel(self)
        self.preview.setFixedSize(PREVIEW)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet("background-color: #0A0D14; border-radius: 10px;")
        lay.addWidget(self.preview)

        tones = QHBoxLayout()
        tones.setSpacing(6)
        self.tones = QButtonGroup(self)
        self.tone_buttons: dict[str, QPushButton] = {}
        for key, (name, _colors) in framing.BACKGROUNDS.items():
            button = self._tone_button(name)
            button.setIcon(_tone_pixmap(key))
            button.clicked.connect(lambda _=False, k=key: self._set(background=k))
            self.tone_buttons[key] = button
            tones.addWidget(button)
        self.btn_custom = self._tone_button("Otro color…")
        self.btn_custom.clicked.connect(self._pick)
        tones.addWidget(self.btn_custom)
        tones.addStretch(1)
        lay.addLayout(tones)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.sliders: dict[str, QSlider] = {}
        for row, (key, name, top) in enumerate((
            ("padding", "Margen", framing.MAX_PADDING), ("radius", "Esquinas redondeadas", framing.MAX_RADIUS),
            ("shadow", "Sombra", 100),
        )):
            slider = QSlider(Qt.Orientation.Horizontal, self)
            slider.setRange(0, top)
            slider.setValue(int(self._frame[key]))
            slider.valueChanged.connect(lambda value, k=key: self._set(**{k: value}))
            self.sliders[key] = slider
            grid.addWidget(make_label(name, "fieldLabel", self), row, 0)
            grid.addWidget(slider, row, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        foot = QHBoxLayout()
        self.btn_remove = make_button("Quitar fondo", "ghostBtn", parent=self)
        self.btn_remove.setVisible(frame is not None)
        self.btn_remove.clicked.connect(self._remove)
        foot.addWidget(self.btn_remove)
        foot.addStretch(1)
        cancel = make_button("Cancelar", "secondaryBtn", parent=self)
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        self.btn_apply = make_button("Aplicar", "primaryBtnSmall", parent=self)
        self.btn_apply.setDefault(True)
        self.btn_apply.clicked.connect(self._apply)
        foot.addWidget(self.btn_apply)
        lay.addLayout(foot)
        self._sync()

    def _tone_button(self, tip: str) -> QPushButton:
        button = QPushButton(self)
        button.setObjectName("tone")
        button.setCheckable(True)
        button.setAutoDefault(False)
        button.setFixedSize(40, 40)
        button.setIconSize(QSize(32, 32))
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tones.addButton(button)
        return button

    @staticmethod
    def _make_sample(image: QImage) -> QImage:
        """Versión reducida para la vista previa. De una captura muy larga, solo el principio."""
        w, h = image.width(), image.height()
        short = min(w, h)
        part = image.copy(QRect(0, 0, min(w, int(short * 2.2) + 1), min(h, int(short * 1.4) + 1)))
        return part.scaled(PREVIEW * 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def frame_style(self) -> dict | None:
        """Lo elegido; None si no queda ningún efecto o se pulsó «Quitar fondo»."""
        return None if self.removed or framing.is_plain(self._frame) else dict(self._frame)

    def _set(self, **changes) -> None:
        self._frame.update(changes)
        self._sync()

    def _pick(self) -> None:
        current = self._frame["background"]
        color = QColorDialog.getColor(
            QColor(current if current.startswith("#") else "#5D7CFF"), self, "Elegir color de fondo")
        self._set(**({"background": color.name()} if color.isValid() else {}))

    def _sync(self) -> None:
        background = self._frame["background"]
        custom = background not in self.tone_buttons
        (self.btn_custom if custom else self.tone_buttons[background]).setChecked(True)
        self.btn_custom.setIcon(_tone_pixmap(background) if custom else icons.icon("palette", "#C7D1E6", 24))
        out = QImage(framing.framed_size(self._sample.size(), self._frame), QImage.Format.Format_RGB888)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        m = framing.margin(self._sample.size(), self._frame)
        p.translate(m, m)
        framing.paint_backdrop(p, self._sample.size(), {**self._frame, "shadow": 0}, checker=True)
        p.translate(-m, -m)
        p.drawImage(0, 0, framing.apply(self._sample, {**self._frame, "background": "transparent"}))
        p.end()
        pm = QPixmap.fromImage(out.scaled((PREVIEW - QSize(16, 16)) * 2, Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        pm.setDevicePixelRatio(2)
        self.preview.setPixmap(pm)

    def _remove(self) -> None:
        self.removed = True
        self.accept()

    def _apply(self) -> None:
        _last.update(self._frame)
        self.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        winapi.set_dark_titlebar(int(self.winId()))
