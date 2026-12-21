"""Cuadros de diálogo propios de Easy Capture.

Los botones se crean con textos en español fijos (no dependen de que Qt tenga
cargado su archivo de traducción) y la barra de título usa el mismo tema oscuro
que el resto de la aplicación.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

from .. import winapi
from . import icons

_BADGE = 46
_GLYPH = 26


def _badge(icon_name: str, color: str) -> QPixmap:
    """Icono vectorial de la app dentro de una insignia redondeada."""
    size = _BADGE
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 20))
    p.drawRoundedRect(0, 0, size, size, 13, 13)
    p.drawPixmap((size - _GLYPH) / 2.0, (size - _GLYPH) / 2.0, icons.pixmap(icon_name, color, _GLYPH, 1.8))
    p.end()
    return pm


def _make_box(parent: QWidget | None, title: str, text: str, icon_name: str, color: str) -> QMessageBox:
    mb = QMessageBox(parent)
    mb.setWindowTitle(title)
    mb.setTextFormat(Qt.TextFormat.PlainText)
    mb.setText(text)
    mb.setIconPixmap(_badge(icon_name, color))
    return mb


def _add_button(
    mb: QMessageBox, text: str, role: QMessageBox.ButtonRole, object_name: str, *, default: bool = False, escape: bool = False
) -> QPushButton:
    btn = QPushButton(text, mb)
    btn.setObjectName(object_name)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    mb.addButton(btn, role)
    if default:
        btn.setDefault(True)
    if escape:
        mb.setEscapeButton(btn)
    return btn


def _apply_dark(mb: QMessageBox) -> None:
    try:
        winapi.set_dark_titlebar(int(mb.winId()))
    except Exception:
        pass


def _run(mb: QMessageBox, default: QPushButton | None = None) -> QPushButton | None:
    _apply_dark(mb)
    # Repetir cuando la ventana ya está visible (por si el gestor de ventanas la recreó)
    QTimer.singleShot(30, lambda: _apply_dark(mb))
    if default is not None:
        mb.setDefaultButton(default)
    mb.exec()
    btn = mb.clickedButton()
    return btn if isinstance(btn, QPushButton) else None


def notify(parent: QWidget | None, title: str, text: str, icon_name: str = "info", color: str = "#9FB4FF") -> None:
    """Aviso con un único botón «Aceptar»."""
    mb = _make_box(parent, title, text, icon_name, color)
    ok = _add_button(mb, "Aceptar", QMessageBox.ButtonRole.AcceptRole, "primaryBtnSmall", default=True, escape=True)
    _run(mb, ok)


def show_info(parent: QWidget | None, title: str, text: str) -> None:
    notify(parent, title, text, "info", "#9FB4FF")


def show_warning(parent: QWidget | None, title: str, text: str) -> None:
    notify(parent, title, text, "warning", "#FFB454")


def show_error(parent: QWidget | None, title: str, text: str) -> None:
    notify(parent, title, text, "warning", "#FF6B78")


def ask_delete(parent: QWidget | None, title: str, text: str) -> bool:
    """Confirmación para enviar una captura a la papelera: botones «Cancelar» y «Eliminar»."""
    mb = _make_box(parent, title, text, "trash", "#FFB454")
    cancel = _add_button(mb, "Cancelar", QMessageBox.ButtonRole.RejectRole, "secondaryBtn", default=True, escape=True)
    delete = _add_button(mb, "Eliminar", QMessageBox.ButtonRole.DestructiveRole, "dangerBtn")
    return _run(mb, cancel) is delete
