"""Tema visual: paletas clara y oscura, tipografías y hoja de estilos.

Tres superficies, una tinta y un amarillo. El amarillo solo señala lo que está elegido ahora.
Lo que flota sobre el escritorio (avisos, selección de zona, grabación) es siempre oscuro.
"""
from __future__ import annotations

import sys
from string import Template

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from .. import winapi

THEMES = {"system": "Como Windows", "light": "Claro", "dark": "Oscuro"}

LIGHT = {
    "bg": "#F5F6F4", "panel": "#E7EAE7", "sunk": "#D9DDDA", "canvas": "#CBD0CD", "line": "#CFD4D1",
    "text": "#161A18", "text2": "#4F5753", "off": "#9CA29F", "control": "#7C8580", "danger": "#B31F25",
    "frame": "#161A18",
}
DARK = {
    "bg": "#2B2F2D", "panel": "#232624", "sunk": "#3A3F3C", "canvas": "#1B1E1C", "line": "#434946",
    "text": "#F1F3F0", "text2": "#B3BBB6", "off": "#6F7773", "control": "#8B948F", "danger": "#FF938D",
    "frame": "#FFCF24",
}
_FIXED = {
    "accent": "#FFCF24", "accent_hi": "#FFDB57", "accent_lo": "#EDBB0A", "on_accent": "#161A18",
    "float": "#161A18", "float_text": "#F5F6F4", "float_text2": "#B9C0BC", "float_hi": "#2D3330",
    "float_off": "#6F7773", "float_danger": "#FF938D", "record": "#FF4A45",
}
COLORS = {**LIGHT, **_FIXED}  # la paleta en uso: cambia al cambiar de tema

_QSS_TEMPLATE = Template(
    """
* { outline: 0; }
QWidget { color: $text; font-family: $text_font; font-size: 14px; }
QMainWindow, QDialog, QMessageBox, QWidget#root, QWidget#content, QScrollArea#plain, QWidget#plain { background-color: $bg; }
QWidget#side, QWidget#strip, QWidget#editorBar { background-color: $panel; }
QWidget#strip { border-top: 1px solid $line; }
QLabel { background: transparent; }
QLabel#title { font-family: $head_font; font-size: 21px; font-weight: 600; }
QLabel#heading { font-family: $head_font; font-size: 17px; font-weight: 600; }
QLabel#group { font-family: $head_font; font-size: 12px; font-weight: 500; color: $text2; }
QLabel#strong { font-weight: 600; }
QLabel#muted { color: $text2; }
QLabel#note { color: $text2; font-size: 13px; }
QLabel#note[state="error"] { color: $danger; }
QLabel#figure { font-family: $head_font; color: $text2; padding-top: 2px; }
QLabel#key {
    font-family: $head_font; font-weight: 500; background-color: $panel; border-radius: 4px; padding: 0 10px;
}
QLabel#key:hover { background-color: $sunk; }
QLabel#key:disabled { color: $off; }
QLabel#key[invalid="true"] { background-color: $danger; color: $bg; }
QLabel#key[capturing="true"] { background-color: $accent; color: $on_accent; }

QPushButton { border: 2px solid transparent; border-radius: 5px; padding: 5px 9px; background: transparent; }
QPushButton:hover { background-color: $sunk; }
QPushButton:pressed { background-color: $line; }
QPushButton:focus { border-color: $frame; }
QPushButton:disabled { color: $off; }
QPushButton#tinted { background-color: $sunk; }
QPushButton#tinted:hover { background-color: $line; }
QPushButton#primary { background-color: $accent; color: $on_accent; font-weight: 600; padding: 5px 13px; }
QPushButton#primary:hover { background-color: $accent_hi; }
QPushButton#primary:pressed { background-color: $accent_lo; }
QPushButton#primary:focus { border-color: $text; }
QPushButton#primary:disabled { background-color: $sunk; color: $off; }
QPushButton#danger { background-color: $sunk; color: $danger; font-weight: 600; padding: 5px 13px; }
QPushButton#danger:hover { background-color: $danger; color: $bg; }
QPushButton#warnFlat:hover { color: $danger; }
QPushButton#icon { padding: 0; }
QPushButton#tool { padding: 0; }
QPushButton#tool[wide="true"] { text-align: left; padding: 0 0 0 7px; font-size: 13px; }
QPushButton#tool:checked { background: transparent; color: $on_accent; }

/* --- Lo que flota sobre el escritorio --------------------------------- */
QWidget[floating="true"] { background-color: $float; border-radius: 7px; }
QWidget[floating="true"] QLabel { color: $float_text; }
QWidget[floating="true"] QLabel#muted, QWidget[floating="true"] QLabel#note { color: $float_text2; }
QWidget[floating="true"] QLabel#warn { color: $accent; font-size: 13px; }
QWidget[floating="true"] QLabel#error { color: $float_danger; font-size: 13px; }
QWidget[floating="true"] QPushButton { color: $float_text; }
QWidget[floating="true"] QPushButton:hover { background-color: $float_hi; }
QWidget[floating="true"] QPushButton:focus { border-color: $accent; }
QWidget[floating="true"] QPushButton:disabled { color: $float_off; }
QWidget[floating="true"] QPushButton#primary { color: $on_accent; }
QWidget[floating="true"] QPushButton#primary:hover { background-color: $accent_hi; }
QWidget[floating="true"] QPushButton#primary:disabled { background-color: $float_hi; color: $float_off; }

/* --- Entradas --------------------------------------------------------- */
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background-color: $panel; border: none; border-bottom: 2px solid $control; border-radius: 0;
    border-top-left-radius: 4px; border-top-right-radius: 4px; padding: 7px 12px;
    selection-background-color: $accent; selection-color: $on_accent;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus { border-bottom-color: $frame; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: $off; }
QLineEdit[invalid="true"] { border-bottom-color: $danger; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
QComboBox { padding-right: 28px; }
QComboBox:hover { background-color: $sunk; }
QComboBox::drop-down { border: none; width: 28px; }
QListView#options { background-color: $bg; border: 1px solid $line; padding: 4px; }
QListView#options::item { color: $text; height: 32px; padding: 0 8px; border-radius: 4px; }
QListView#options::item:hover, QListView#options::item:selected { background-color: $accent; color: $on_accent; }
QListWidget#shelf { background-color: $panel; border: none; border-radius: 5px; padding: 6px; }
QListWidget#shelf::item { border-radius: 4px; padding: 4px; color: $text2; }
QListWidget#shelf::item:hover { background-color: $sunk; }
QLabel#stage { background-color: $canvas; border-radius: 5px; color: $text2; padding: 8px; }

QSlider { min-height: 22px; }
QSlider::groove:horizontal { height: 22px; background: $sunk; border-radius: 4px; }
QSlider::sub-page:horizontal { background: $accent; border-top-left-radius: 4px; border-bottom-left-radius: 4px; }
QSlider::handle:horizontal { background: $text; width: 4px; border-radius: 2px; }
QProgressBar { background: $sunk; border: none; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { background: $accent; border-radius: 3px; }

QScrollArea { background: transparent; border: none; }
QScrollArea#mesa, QScrollArea#mesa > QWidget { background-color: $canvas; }
QScrollBar:horizontal { height: 10px; background: transparent; margin: 0; }
QScrollBar:vertical { width: 10px; background: transparent; margin: 0; }
QScrollBar::handle { background: $control; border-radius: 3px; margin: 2px; }
QScrollBar::handle:horizontal { min-width: 40px; }
QScrollBar::handle:vertical { min-height: 40px; }
QScrollBar::handle:hover { background: $text2; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* --- Menús y etiquetas emergentes ------------------------------------- */
QMenu { background-color: $bg; border: 1px solid $line; border-radius: 7px; padding: 5px; }
QMenu::item { padding: 8px 18px 8px 10px; border-radius: 4px; }
QMenu::icon { padding-left: 8px; }
QMenu::item:selected { background-color: $accent; color: $on_accent; }
QMenu::item:disabled { color: $off; background: transparent; }
QMenu::separator { height: 1px; background: $line; margin: 4px 8px; }
QToolTip { background-color: $float; color: $float_text; border: 1px solid $float_hi; padding: 5px 8px; font-size: 13px; }
"""
)


class _Notifier(QObject):
    changed = Signal()


notifier = _Notifier()  # avisa cuando cambian los colores


def _families() -> set[str]:
    try:
        return set(QFontDatabase.families())
    except Exception:
        return set()


def preferred_font() -> str:
    """Familia de interfaz disponible en el sistema."""
    families = _families()
    for name in ("Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans"):
        if name in families:
            return name
    return "Segoe UI" if sys.platform == "win32" else "sans-serif"


def head_family() -> str:
    """Familia de títulos, teclas y medidas."""
    return "Bahnschrift" if "Bahnschrift" in _families() else preferred_font()


_head = ""


def head_font(px: float, weight: int = 500) -> QFont:
    global _head
    if not _head:
        _head = head_family()
    f = QFont(_head)
    f.setPixelSize(round(px))
    f.setWeight(QFont.Weight(weight))
    return f


def ui_font(px: float = 14, weight: int = 400) -> QFont:
    f = QFont(QApplication.font()) if QApplication.instance() else QFont(preferred_font())
    f.setPixelSize(round(px))
    f.setWeight(QFont.Weight(weight))
    return f


def color(name: str) -> str:
    """Color de la paleta en uso; lo que no sea un nombre se devuelve igual."""
    return COLORS.get(name, name)


def qcolor(name: str, alpha: float = 1.0) -> QColor:
    out = QColor(color(name))
    out.setAlphaF(alpha)
    return out


def is_dark() -> bool:
    return COLORS["bg"] == DARK["bg"]


def system_is_dark() -> bool:
    hints = QGuiApplication.styleHints() if QGuiApplication.instance() else None
    return hints is not None and hints.colorScheme() == Qt.ColorScheme.Dark


def build_qss() -> str:
    return _QSS_TEMPLATE.substitute(COLORS, text_font=f'"{preferred_font()}"', head_font=f'"{head_family()}"')


def _palette() -> QPalette:
    """Para lo que Qt pinta sin mirar la hoja de estilos."""
    pal = QPalette()
    role = QPalette.ColorRole
    for r, name in ((role.Window, "bg"), (role.Base, "panel"), (role.AlternateBase, "sunk"), (role.Button, "sunk"),
                    (role.WindowText, "text"), (role.Text, "text"), (role.ButtonText, "text"), (role.Highlight, "accent"),
                    (role.HighlightedText, "on_accent"), (role.PlaceholderText, "text2"), (role.ToolTipBase, "float"),
                    (role.ToolTipText, "float_text"), (role.Link, "text"), (role.Accent, "accent")):
        pal.setColor(r, QColor(COLORS[name]))
    for r in (role.WindowText, role.Text, role.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, r, QColor(COLORS["off"]))
    return pal


def apply(qapp: QApplication, choice: str = "system") -> None:
    """Pone el tema elegido en toda la aplicación, también en las ventanas abiertas."""
    dark = choice == "dark" or (choice != "light" and system_is_dark())
    if qapp.styleSheet() and dark == is_dark():
        return
    COLORS.update(DARK if dark else LIGHT)
    font = QFont(preferred_font())
    font.setPixelSize(14)
    qapp.setFont(font)
    qapp.setPalette(_palette())
    qapp.setStyleSheet(build_qss())
    for window in qapp.topLevelWidgets():
        if window.isVisible() and window.windowType() in (Qt.WindowType.Window, Qt.WindowType.Dialog):
            titlebar(window)
    notifier.changed.emit()


def titlebar(window: QWidget) -> None:
    """Barra de título a juego con el tema."""
    try:
        winapi.set_titlebar(int(window.winId()), is_dark(), COLORS["panel"], COLORS["text"])
    except Exception:
        pass
