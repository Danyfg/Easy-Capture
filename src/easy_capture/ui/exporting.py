"""Exportar e imprimir desde la interfaz: elegir destino, progreso y aviso final."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget
from shiboken6 import isValid

from .. import config, exporter
from ..i18n import tr
from ..video_edit import Cut
from . import dialogs, theme
from .widgets import make_button, make_label


class _ProgressDialog(QDialog):
    def __init__(self, name: str, cancel, parent: QWidget | None, saving: bool = False):
        super().__init__(parent)
        self.setWindowTitle(tr("Guardando — Easy Capture") if saving else tr("Exportando — Easy Capture"))
        self.setFixedWidth(400)
        self._cancel = cancel
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)
        lay.addWidget(make_label(tr("Guardando {name}…", name=name) if saving else tr("Exportando {name}…", name=name),
                                 None, self, wrap=True))
        self.bar = QProgressBar(self)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        lay.addWidget(self.bar)
        foot = QHBoxLayout()
        foot.addStretch(1)
        btn = make_button(tr("Cancelar"), "tinted", parent=self)
        btn.clicked.connect(self.reject)
        foot.addWidget(btn)
        lay.addLayout(foot)

    def reject(self) -> None:
        self._cancel()
        super().reject()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        theme.titlebar(self)


class _Job(QObject):
    progress = Signal(float)
    done = Signal(str, str)  # ruta, error ("" y "" si se canceló)

    def __init__(self, source, target: str, log, parent: QObject):
        super().__init__(parent)
        self.stop = threading.Event()
        self.dialog: _ProgressDialog | None = None
        self._last = -1

        def tick(value: float) -> bool:
            if int(value * 100) != self._last:
                self._last = int(value * 100)
                self.progress.emit(value)
            return not self.stop.is_set()

        def work() -> None:
            path = error = ""
            try:
                path = exporter.export(source, target, tick)
            except exporter.ExportCancelled:
                pass
            except exporter.ExportError as exc:
                error = str(exc)
            except Exception as exc:
                log("export failed", repr(exc))
                error = tr("No se pudo exportar: {error}", error=exc)
            self.done.emit(path, error)

        self.thread_ = threading.Thread(target=work, daemon=True, name="EasyCaptureExport")


class ExportManager(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self._jobs: list[_Job] = []

    # --- exportar
    def export_file(self, path: str, ext: str) -> None:
        """Desde una captura o vídeo guardado."""
        if not os.path.exists(path):
            dialogs.show_error(self.app.window, tr("No se pudo exportar"), tr("El archivo ya no existe en disco."))
            return
        if path.lower().endswith(".mp4"):
            self._export(path, path, ext, self.app.window)
            return
        image = self._load(path)
        if image is not None:
            self._export(image, path, ext, self.app.window)

    def export_image(self, image: QImage, path: str, ext: str, parent: QWidget) -> None:
        """Desde el editor, con las anotaciones ya incrustadas."""
        self._export(image, path, ext, parent)

    def export_cut(self, cut: Cut, ext: str, parent: QWidget) -> None:
        """Desde el editor de vídeo, con los clips como estén."""
        self._export(cut, cut.path, ext, parent)

    def _load(self, path: str) -> QImage | None:
        from .editor import load_qimage

        try:
            return load_qimage(path)
        except OSError as exc:
            dialogs.show_error(self.app.window, tr("No se pudo abrir la imagen"), str(exc))
            return None

    def _ask_target(self, path: str, ext: str, name: str, parent: QWidget) -> str:
        settings: config.Settings = self.app.settings
        folder = next((f for f in (settings.export_dir, settings.output_dir) if f and os.path.isdir(f)),
                      os.path.dirname(path))
        dialog = QFileDialog(parent, tr("Exportar como {format}", format=ext[1:].upper()), folder, f"{tr(name)} (*{ext})")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix(ext[1:])
        dialog.selectFile(str(exporter.free_name(folder, Path(path).stem, ext)))
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selectedFiles():
            return ""
        target = Path(dialog.selectedFiles()[0])
        if target.suffix.lower() != ext and not (ext == ".jpg" and target.suffix.lower() == ".jpeg"):
            # Escribió otra extensión: se añade la buena, sin pisar nada que no haya confirmado
            target = exporter.free_name(target.parent, target.name, ext)
        settings.export_dir = str(target.parent)
        self.app.save_settings()
        return str(target)

    def _export(self, source, path: str, ext: str, parent: QWidget) -> None:
        formats = exporter.IMAGE_FORMATS if isinstance(source, QImage) else exporter.VIDEO_FORMATS
        target = self._ask_target(path, ext, formats[ext], parent)
        if target:
            self.start(source, target, parent)

    def start(self, source, target: str, parent: QWidget, done=None) -> _Job:
        """Con `done`, en vez del aviso final se llama a `done(ruta)`; vacía si no se terminó."""
        job = _Job(source, target, self.app.log, self)
        self._jobs.append(job)
        job.dialog = _ProgressDialog(os.path.basename(target), job.stop.set, parent, done is not None)
        # La ventana de la que salió puede cerrarse antes de terminar, y con ella la de progreso
        job.progress.connect(lambda v: isValid(job.dialog) and job.dialog.bar.setValue(int(v * 100)))
        job.done.connect(lambda out, error: self._finished(job, out, error, done))
        # Lo rápido termina sin llegar a enseñar la ventana de progreso
        QTimer.singleShot(400, job, lambda: job in self._jobs and not job.stop.is_set() and isValid(job.dialog)
                          and job.dialog.show())
        job.thread_.start()
        return job

    def _finished(self, job: _Job, path: str, error: str, done=None) -> None:
        if job not in self._jobs:
            return
        self._jobs.remove(job)
        parent = None
        if isValid(job.dialog):
            parent = job.dialog.parentWidget()
            job.dialog.hide()
            job.dialog.deleteLater()
        job.deleteLater()
        if error:
            dialogs.show_error(parent, tr("No se pudo exportar") if done is None else tr("No se pudo guardar"), error)
        if done is not None:
            done(path)
        elif path:
            self.app.window.set_status(tr("Exportado: {name}", name=os.path.basename(path)), "ok")
            self.app.toasts.show_exported(path, lambda: self._open(path), lambda: self.app.reveal_in_folder(path))

    def _open(self, path: str) -> None:
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except OSError:
            self.app.window.set_status(tr("No hay ninguna aplicación para abrir ese archivo."), "error")

    def cancel_all(self) -> None:
        for job in self._jobs:
            job.stop.set()
        for job in self._jobs:
            job.thread_.join(5)
        self._jobs.clear()

    # --- imprimir
    def print_file(self, path: str) -> None:
        image = self._load(path)
        if image is not None:
            self.print_image(image, path, self.app.window)

    def print_image(self, image: QImage, path: str, parent: QWidget) -> None:
        from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter, QPrinterInfo

        if not QPrinterInfo.availablePrinterNames():
            dialogs.show_warning(parent, tr("No hay impresoras"),
                                 tr("Windows no tiene ninguna impresora instalada.\n"
                                 "Añade una en Configuración → Impresoras, o exporta la captura a PDF."))
            return
        printer = make_printer(image, os.path.basename(path))
        dialog = QPrintDialog(printer, parent)
        dialog.setOption(QAbstractPrintDialog.PrintDialogOption.PrintPageRange, True)
        dialog.setOption(QAbstractPrintDialog.PrintDialogOption.PrintToFile, False)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        ranged = printer.printRange() == QPrinter.PrintRange.PageRange
        try:
            pages = exporter.paint_pages(printer, image, printer.fromPage() if ranged else 1,
                                         printer.toPage() if ranged else 0)
        except exporter.ExportError as exc:
            # También ocurre al cancelar el «guardar como» de una impresora PDF
            if printer.printerState() != QPrinter.PrinterState.Aborted:
                dialogs.show_error(parent, tr("No se pudo imprimir"), str(exc))
            return
        self.app.window.set_status(
            tr("Enviado a {printer} (1 página).", printer=printer.printerName()) if pages == 1
            else tr("Enviado a {printer} ({pages} páginas).", printer=printer.printerName(), pages=pages), "ok")
        self.app.toasts.show_info(tr("Enviado a la impresora"), printer.printerName(), icon_name="print")


def make_printer(image: QImage, name: str):
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout
    from PySide6.QtPrintSupport import QPrinter

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setDocName(name)
    printer.setPageOrientation(exporter.orientation_for(image))
    printer.setPageMargins(QMarginsF(*[exporter.MARGIN_MM] * 4), QPageLayout.Unit.Millimeter)
    return printer
