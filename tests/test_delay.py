"""Comprobaciones del desplegable de retardo sin mostrar la ventana."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture.config import Settings
from easy_capture.ui.main_window import MainWindow
from easy_capture.ui.theme import build_qss


class DelayTests(unittest.TestCase):
    def test_select_and_cancel(self):
        qt = QApplication.instance() or QApplication([])
        qt.setStyleSheet(build_qss())
        app = Mock(settings=Settings())
        window = MainWindow(app)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.refresh(app.settings)
        window.show()
        self.addCleanup(window.hide)
        combo = window.delay_combo
        view = combo.view()
        popup = view.window()
        popup.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(combo.hidePopup)
        animated = qt.isEffectEnabled(Qt.UIEffect.UI_AnimateCombo)
        for index, seconds in [(1, 1), (2, 3), (3, 5), (4, 10), (0, 0)]:
            combo.showPopup()
            qt.processEvents()
            self.assertEqual(qt.isEffectEnabled(Qt.UIEffect.UI_AnimateCombo), animated)
            self.assertEqual(view.verticalScrollBar().maximum(), 0)
            row = view.visualRect(combo.model().index(index, 0))
            self.assertTrue(view.viewport().rect().contains(row))
            QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, row.center())
            self.assertFalse(popup.isVisible())
            self.assertEqual(app.settings.delay_seconds, seconds)
            combo.showPopup()
            QTest.keyClick(view, Qt.Key_Escape)
            self.assertFalse(popup.isVisible())
            self.assertEqual(combo.currentIndex(), index)
