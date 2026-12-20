"""Widgets específicos del diálogo de ajustes."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QLabel, QWidget

from ..hotkeys import parse_hotkey
from .widgets import repolish


class HotkeyEdit(QLabel):
    """Etiqueta pulsable que captura una combinación de teclado."""

    changed = Signal(str)

    def __init__(self, combo: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("keyBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(32)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Haz clic y pulsa la nueva combinación de teclas (Esc para cancelar).")
        self._combo = combo
        self._capturing = False
        self._invalid = False
        self._combo = ""
        self.set_combo(combo)

    def combo(self) -> str:
        return self._combo

    def set_combo(self, combo: str) -> None:
        self._combo = combo
        self._capturing = False
        self.setText(combo.replace("+", " + ") if combo else "Sin atajo")
        self._refresh()

    def set_invalid(self, invalid: bool) -> None:
        self._invalid = invalid
        self._refresh()

    def _refresh(self) -> None:
        self.setProperty("capturing", "true" if self._capturing else "false")
        self.setProperty("invalid", "true" if self._invalid else "false")
        repolish(self)

    def start_capture(self) -> None:
        if not self.isEnabled():
            return
        self._capturing = True
        self._invalid = False
        self.setText("Pulsa la combinación…")
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._refresh()

    def cancel_capture(self) -> None:
        if not self._capturing:
            return
        self._capturing = False
        self.setText(self._combo.replace("+", " + ") if self._combo else "Sin atajo")
        self._refresh()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_capture()
            event.accept()
            return
        super().mousePressEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self.cancel_capture()
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self._capturing:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.cancel_capture()
            return
        if key in (
            Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift, Qt.Key.Key_Meta,
            Qt.Key.Key_AltGr, Qt.Key.Key_CapsLock, Qt.Key.Key_unknown,
        ):
            return
        mods = event.modifiers()
        parts: list[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")
        name = QKeySequence(key).toString(QKeySequence.SequenceFormat.PortableText)
        if not name:
            return
        candidate = "+".join(parts + [name])
        if parse_hotkey(candidate) is None:
            self._invalid = True
            self.setText("Añade Ctrl, Alt o Win")
            self._refresh()
            return
        self._combo = candidate
        self._capturing = False
        self._invalid = False
        self.setText(candidate.replace("+", " + "))
        self._refresh()
        self.changed.emit(candidate)
