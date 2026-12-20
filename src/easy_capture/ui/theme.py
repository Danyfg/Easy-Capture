"""Tema visual de Easy Capture: paleta, tipografía y hoja de estilos QSS."""
from __future__ import annotations

import sys
from string import Template

from PySide6.QtGui import QFont, QFontDatabase

COLORS = {
    "bg": "#0E1118",
    "surface": "#151924",
    "surface2": "#1B2130",
    "surface3": "#232B3E",
    "border": "#283046",
    "border_hi": "#3B4763",
    "text": "#E9EDF7",
    "muted": "#8E98AF",
    "dim": "#657089",
    "accent": "#5D7CFF",
    "accent2": "#8B5CF6",
    "accent_soft": "#1F2A4C",
    "accent_text": "#C9D5FF",
    "success": "#3DDC97",
    "warning": "#FFB454",
    "danger": "#FF5F6D",
    "danger_soft": "#3A1D25",
}

_QSS_TEMPLATE = Template(
    """
* { outline: 0; }
QWidget {
    color: $text;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 10pt;
}
QMainWindow, QDialog { background-color: $bg; }
QWidget#root { background-color: $bg; }
QWidget#dialogBody { background-color: $bg; }
QLabel { background: transparent; }
QLabel#appTitle {
    font-family: "Segoe UI Variable Display", "Segoe UI";
    font-size: 19pt; font-weight: 700; color: #F5F7FD;
}
QLabel#appSubtitle { color: $muted; font-size: 9.5pt; }
QLabel#sectionTitle { font-size: 11.5pt; font-weight: 600; color: #F0F3FB; }
QLabel#muted { color: $muted; }
QLabel#dim { color: $dim; font-size: 9pt; }
QLabel#statusLabel { color: $muted; font-size: 9pt; padding: 2px 2px; }
QLabel#statusLabel[state="ok"] { color: $success; }
QLabel#statusLabel[state="error"] { color: $danger; }
QLabel#hotkeyChip {
    background-color: $surface3; border: 1px solid $border_hi; border-radius: 6px;
    padding: 3px 8px; color: #AFBCD8; font-size: 8.5pt; font-weight: 600;
    font-family: "Cascadia Mono", "Consolas", monospace;
}
QLabel#hotkeyChip[disabled="true"] { color: $dim; background-color: $surface2; border-color: $border; }
QLabel#eyebrow {
    color: #9FB4FF; font-size: 8.5pt; font-weight: 700; letter-spacing: 1.5px;
}

/* --- Tarjeta destacada ------------------------------------------------ */
QFrame#heroCard {
    border-radius: 18px;
    border: 1px solid #33406B;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #1B2444, stop:0.55 #1A1F3A, stop:1 #241C46);
}
QLabel#heroTitle { font-size: 17pt; font-weight: 700; color: #F7F8FE; }
QLabel#heroDesc { color: #AEB9D6; font-size: 10pt; }
QLabel#heroArt { background: transparent; }
QFrame#heroModeBox {
    background-color: rgba(13, 17, 32, 150);
    border: 1px solid rgba(93, 124, 255, 70);
    border-radius: 12px;
}
QLabel#modeState { color: #C7D1EA; font-size: 9.5pt; }
QLabel#modeState[state="on"] { color: $success; font-weight: 600; }

/* --- Botones ---------------------------------------------------------- */
QPushButton { border: none; }
QPushButton#primaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5D7CFF, stop:1 #7C6CFF);
    color: white; border-radius: 11px; padding: 13px 22px;
    font-size: 10.5pt; font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6E8AFF, stop:1 #8E7EFF);
}
QPushButton#primaryBtn:pressed {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4C68E0, stop:1 #6A5AE0);
}
QPushButton#primaryBtn:disabled { background: #2B3350; color: #7C87A6; }
QPushButton#primaryBtnSmall {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5D7CFF, stop:1 #7C6CFF);
    color: white; border-radius: 10px; padding: 9px 20px; font-weight: 600;
}
QPushButton#primaryBtnSmall:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6E8AFF, stop:1 #8E7EFF);
}
QPushButton#primaryBtnSmall:pressed {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4C68E0, stop:1 #6A5AE0);
}
QPushButton#secondaryBtn {
    background-color: $surface3; border: 1px solid $border_hi; border-radius: 10px;
    padding: 9px 16px; color: #DCE3F5; font-weight: 600;
}
QPushButton#secondaryBtn:hover { background-color: #2C354C; border-color: #4A5878; }
QPushButton#secondaryBtn:pressed { background-color: #242C40; }
QPushButton#secondaryBtn:disabled { color: $dim; background-color: $surface2; border-color: $border; }
QPushButton#ghostBtn {
    background-color: transparent; border: 1px solid transparent; border-radius: 10px;
    padding: 8px 14px; color: #B7C1D9; font-weight: 600;
}
QPushButton#ghostBtn:hover { background-color: $surface2; border-color: $border; color: #EDF1FB; }
QPushButton#ghostBtn:pressed { background-color: $surface3; }
QPushButton#ghostBtn:disabled { color: $dim; }
QPushButton#dangerBtn {
    background-color: $danger_soft; border: 1px solid #6B2E3C; border-radius: 10px;
    padding: 9px 16px; color: #FFB9C0; font-weight: 600;
}
QPushButton#dangerBtn:hover { background-color: #4A222D; border-color: #8A3A4B; }
QPushButton#iconBtn {
    background-color: $surface2; border: 1px solid $border; border-radius: 9px;
    padding: 7px 10px; color: #C9D2E6; font-weight: 600;
}
QPushButton#iconBtn:hover { background-color: $surface3; border-color: $border_hi; color: #F0F3FB; }
QPushButton#iconBtn:checked { background-color: $accent_soft; border-color: #4C63C7; color: $accent_text; }
QPushButton#toggleChip {
    background-color: $surface2; border: 1px solid $border; border-radius: 9px;
    padding: 7px 12px; color: #A9B3CA; font-weight: 600; font-size: 9.5pt;
}
QPushButton#toggleChip:hover { border-color: $border_hi; color: #DCE3F5; }
QPushButton#toggleChip:checked { background-color: $accent_soft; border-color: #4C63C7; color: $accent_text; }
QPushButton#linkBtn {
    background: transparent; color: #8FA6FF; padding: 4px 6px; font-weight: 600;
    border-radius: 6px;
}
QPushButton#linkBtn:hover { color: #B6C5FF; background-color: $surface2; }
QPushButton#linkBtn:disabled { color: $dim; }

/* --- Tarjetas de captura ---------------------------------------------- */
QFrame#captureCard {
    background-color: $surface; border: 1px solid $border; border-radius: 14px;
}
QFrame#captureCard:hover { background-color: #1B2131; border-color: #3E4B6E; }
QFrame#captureCard:pressed { background-color: #20283B; }
QFrame#captureCard[disabled="true"] { background-color: #12151F; border-color: #1E2434; }
QLabel#cardTitle { font-size: 11pt; font-weight: 600; color: #EEF1F9; }
QLabel#cardTitle[disabled="true"] { color: $dim; }
QLabel#cardDesc { color: $muted; font-size: 9pt; }

QFrame#optionsBar {
    background-color: $surface; border: 1px solid $border; border-radius: 12px;
}
QFrame#optionsBar QLabel { color: $muted; font-size: 9.5pt; }

/* --- Capturas recientes ----------------------------------------------- */
QFrame#recentCard {
    background-color: $surface; border: 1px solid $border; border-radius: 12px;
}
QFrame#recentCard:hover { border-color: #46547A; background-color: #1A2030; }
QLabel#recentMeta { color: $muted; font-size: 8.5pt; }
QLabel#recentName { color: #DDE3F2; font-size: 9pt; font-weight: 600; }
QFrame#emptyState {
    background-color: #121621; border: 1px dashed #2C3550; border-radius: 12px;
}
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:horizontal { height: 8px; background: transparent; margin: 4px 0 0 0; }
QScrollBar::handle:horizontal { background: #2A3349; border-radius: 4px; min-width: 40px; }
QScrollBar::handle:horizontal:hover { background: #3A4766; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
QScrollBar::handle:vertical { background: #2A3349; border-radius: 4px; min-height: 40px; }
QScrollBar::handle:vertical:hover { background: #3A4766; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

/* --- Entradas y selectores -------------------------------------------- */
QLineEdit, QSpinBox, QComboBox {
    background-color: $surface2; border: 1px solid $border; border-radius: 8px;
    padding: 7px 10px; color: #E6EBF6; selection-background-color: #3D55B8;
    selection-color: white;
}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover { border-color: $border_hi; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: #5D7CFF; }
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled { color: $dim; background-color: #161A25; }
QLineEdit[invalid="true"] { border-color: #B3455A; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox QAbstractItemView {
    background-color: #1B2130; border: 1px solid $border_hi; border-radius: 8px;
    selection-background-color: #26335C; selection-color: #FFFFFF; padding: 4px;
    outline: 0;
}
QComboBox QAbstractItemView::item { padding: 6px 10px; border-radius: 6px; min-height: 22px; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }

/* --- Varios ------------------------------------------------------------ */
QMenu {
    background-color: #1A1F2E; border: 1px solid $border_hi; border-radius: 10px; padding: 6px;
}
QMenu::item { padding: 7px 18px 7px 12px; border-radius: 6px; color: #DCE3F4; }
QMenu::item:selected { background-color: #26335C; color: white; }
QMenu::item:disabled { color: $dim; }
QMenu::separator { height: 1px; background: $border; margin: 5px 8px; }
QToolTip {
    background-color: #1D2436; color: #E6EBF6; border: 1px solid $border_hi;
    padding: 5px 8px; border-radius: 6px;
}
QMessageBox { background-color: #161B27; }
QMessageBox QLabel { color: $text; }

/* --- Ajustes ----------------------------------------------------------- */
QFrame#settingsGroup {
    background-color: $surface; border: 1px solid $border; border-radius: 14px;
}
QLabel#groupTitle { font-size: 10.5pt; font-weight: 700; color: #F0F3FB; }
QLabel#groupDesc { color: $muted; font-size: 9pt; }
QLabel#fieldLabel { color: #C4CDE1; font-size: 9.5pt; }
QFrame#settingsSeparator { background-color: $border; max-height: 1px; min-height: 1px; border: none; }
QLabel#keyBadge {
    background-color: $surface2; border: 1px solid $border_hi; border-radius: 7px;
    padding: 5px 10px; color: #C6D0E6; font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 9pt; font-weight: 600;
}
QLabel#keyBadge[invalid="true"] { border-color: #B3455A; color: #FFB0BA; background-color: $danger_soft; }
QLabel#keyBadge[capturing="true"] { border-color: #5D7CFF; color: #DCE5FF; background-color: $accent_soft; }
QLabel#hintBox {
    background-color: #141D33; border: 1px solid #26355C; border-radius: 10px;
    padding: 10px 12px; color: #A9B9DF; font-size: 9pt;
}

/* --- Visor / editor ---------------------------------------------------- */
QWidget#editorCanvas { background-color: #0A0D14; }
QWidget#editorBar {
    background-color: $surface; border: 1px solid $border; border-radius: 12px;
}
QPushButton#toolBtn {
    background-color: transparent; border: 1px solid transparent; border-radius: 8px;
    padding: 7px 10px; color: #B7C1D9; font-weight: 600; font-size: 9.5pt;
}
QPushButton#toolBtn:hover { background-color: $surface3; color: #EDF1FB; }
QPushButton#toolBtn:checked { background-color: $accent_soft; border-color: #4C63C7; color: $accent_text; }
QPushButton#toolBtn:disabled { color: #4E5770; }
"""
)


def build_qss() -> str:
    return _QSS_TEMPLATE.substitute(COLORS)


def preferred_font() -> str:
    """Familia de interfaz disponible en el sistema."""
    try:
        families = set(QFontDatabase.families())
        for name in ("Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans"):
            if name in families:
                return name
    except Exception:
        pass
    return "Segoe UI" if sys.platform == "win32" else "sans-serif"


def display_font(size_pt: float, weight: int = 700) -> QFont:
    f = QFont(preferred_font())
    f.setPointSizeF(size_pt)
    f.setWeight(QFont.Weight(weight))
    return f


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))
