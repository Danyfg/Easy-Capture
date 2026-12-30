"""Texto y códigos QR de una captura: tarea en segundo plano y ventanas para copiarlos."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget,
)

from .. import qr
from ..i18n import tr
from ..ocr import OcrError
from . import theme
from .widgets import make_button, make_label


class ReadTask(QObject):
    """Ejecuta `work` en otro hilo; `done(resultado, error)` llega al hilo de la interfaz."""

    done = Signal(object, str)

    def __init__(self, work, on_done, parent: QObject):
        super().__init__(parent)
        self._on_done = on_done

        def run() -> None:
            result, error = None, ""
            try:
                result = work()
            except OcrError as exc:
                error = str(exc)
            except Exception as exc:
                error = tr("No se pudo leer la captura: {error}", error=exc)
            try:
                self.done.emit(result, error)
            except RuntimeError:
                pass  # se cerró la ventana mientras tanto

        self.done.connect(self._finish)
        threading.Thread(target=run, daemon=True, name="EasyCaptureOcr").start()

    def _finish(self, result, error: str) -> None:
        self.deleteLater()
        self._on_done(result, error)


class TextDialog(QDialog):
    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Texto de la captura — Easy Capture"))
        self.resize(620, 460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(make_label(tr("Copia todo o selecciona solo la parte que necesites. "
                                 "Conviene repasarlo: el lector puede confundir alguna letra."),
                                 "note", self, wrap=True))
        self.edit = QPlainTextEdit(text, self)
        lay.addWidget(self.edit, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        close = make_button(tr("Cerrar"), "flat", parent=self)
        close.clicked.connect(self.reject)
        self.btn_copy = make_button(tr("Copiar todo"), "primary", "copy", self)
        self.btn_copy.setDefault(True)
        self.btn_copy.clicked.connect(self._copy)
        self.edit.selectionChanged.connect(self._selection_changed)
        foot.addWidget(close)
        foot.addWidget(self.btn_copy)
        lay.addLayout(foot)

    def _selection_changed(self) -> None:
        self.btn_copy.setText(tr("Copiar selección") if self.edit.textCursor().hasSelection() else tr("Copiar todo"))

    def _copy(self) -> None:
        cursor = self.edit.textCursor()
        text = cursor.selection().toPlainText() if cursor.hasSelection() else self.edit.toPlainText()
        QGuiApplication.clipboard().setText(text)
        self.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        theme.titlebar(self)


class QrDialog(QDialog):
    """Contenido de los códigos encontrados. Nunca abre un enlace sin que se pulse el botón."""

    def __init__(self, codes: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        many = len(codes) > 1
        self.setWindowTitle(tr("Códigos QR — Easy Capture" if many else "Código QR — Easy Capture"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(make_label(tr("{n} códigos encontrados", n=len(codes)) if many else tr("Contenido del código"),
                                 "heading", self))
        area = QScrollArea(self)
        area.setWidgetResizable(True)
        area.setObjectName("plain")
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        inside.setObjectName("plain")
        rows = QVBoxLayout(inside)
        rows.setContentsMargins(0, 0, 6, 0)
        rows.setSpacing(16)
        self.copy_buttons, self.open_buttons = [], []
        for code in codes:
            rows.addLayout(self._row(code))
        rows.addStretch(1)
        area.setWidget(inside)
        lay.addWidget(area, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        close = make_button(tr("Cerrar"), "flat", parent=self)
        close.clicked.connect(self.reject)
        foot.addWidget(close)
        lay.addLayout(foot)
        self.resize(560, min(620, 130 + 150 * len(codes)))

    def _row(self, code: str) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        text = QPlainTextEdit(code, self)
        text.setReadOnly(True)
        text.setFixedHeight(78)
        col.addWidget(text)
        line = QHBoxLayout()
        link = qr.web_link(code)
        line.addWidget(make_label(tr("Lleva a {site}", site=qr.site(link)) if link else tr("No es un enlace web"), "note", self))
        line.addStretch(1)
        copy = make_button(tr("Copiar"), "tinted", "copy", self)
        copy.clicked.connect(lambda: self._copy(code, copy))
        line.addWidget(copy)
        self.copy_buttons.append(copy)
        if link:
            button = make_button(tr("Abrir enlace"), "primary", "open", self)
            button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(link)))
            line.addWidget(button)
            self.open_buttons.append(button)
        col.addLayout(line)
        return col

    @staticmethod
    def _copy(code: str, button) -> None:
        QGuiApplication.clipboard().setText(code)
        button.setText(tr("Copiado"))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        theme.titlebar(self)
