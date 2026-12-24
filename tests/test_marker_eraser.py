"""Marcador fluorescente, borrador y deshacer, sin mostrar la ventana."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture.ui import editor
from easy_capture.ui.theme import build_qss


class MarkerEraserTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setStyleSheet(build_qss())
        style = patch.dict(editor._last_style)
        style.start()
        self.addCleanup(style.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "captura.png")
        Image.new("RGB", (800, 600), "white").save(path)
        self.ed = editor.EditorWindow(path)
        self.ed.setAttribute(Qt.WA_DontShowOnScreen)
        self.ed.setAttribute(Qt.WA_DeleteOnClose, False)
        self.ed.show()
        self.qt.processEvents()
        self.addCleanup(self.ed.close)
        self.cv = self.ed.canvas

    def point(self, x, y):
        cv = self.cv
        return QPoint(round(cv.offset.x() + x * cv.scale), round(cv.offset.y() + y * cv.scale))

    def move(self, x, y, buttons=Qt.NoButton, mods=Qt.NoModifier):
        # QTest.mouseMove movería el cursor real del escritorio
        pos = QPointF(self.point(x, y))
        event = QMouseEvent(QEvent.MouseMove, pos, QPointF(self.cv.mapToGlobal(pos)), Qt.NoButton, buttons, mods)
        self.qt.sendEvent(self.cv, event)

    def drag(self, *pts, mods=Qt.NoModifier):
        QTest.mousePress(self.cv, Qt.LeftButton, mods, self.point(*pts[0]))
        for pt in pts[1:]:
            self.move(*pt, Qt.LeftButton, mods)
        QTest.mouseRelease(self.cv, Qt.LeftButton, mods, self.point(*pts[-1]))

    def click(self, x, y):
        QTest.mouseClick(self.cv, Qt.LeftButton, pos=self.point(x, y))

    def types(self):
        return [a["type"] for a in self.cv.annotations]

    def pixel(self, x, y):
        flat = editor.render_flat(self.cv.image, self.cv.annotations)
        return flat.pixelColor(x, y).getRgb()[:3]

    def test_marker_is_translucent_even_when_crossing_itself(self):
        QTest.keyClick(self.ed, Qt.Key_M)
        self.assertTrue(self.ed.btn_marker.isChecked())
        self.drag((100, 200), (500, 200), (500, 205), (100, 205))
        once = self.pixel(300, 202)
        self.assertEqual(self.types(), ["marker"])
        self.assertGreater(once[0], 240)
        self.assertTrue(100 < once[2] < 220, once)  # amarillo claro, no opaco
        self.assertEqual(self.pixel(300, 400), (255, 255, 255))

    def test_marker_shift_is_straight(self):
        self.ed._select_tool("marker")
        self.drag((100, 200), (300, 215), (500, 220), mods=Qt.ShiftModifier)
        (x0, y0), (x1, y1) = self.cv.annotations[0]["points"]
        self.assertEqual(y0, y1)
        self.assertGreater(x1 - x0, 390)

    def test_marker_keeps_its_own_color(self):
        self.ed._select_tool("rect")
        self.ed._set_color("#0A84FF")
        self.ed._select_tool("marker")
        self.assertEqual(self.cv.color, editor.MARKER_COLOR)
        self.assertTrue(self.ed._swatch_buttons[2][1].isChecked())
        self.ed._set_color("#34C759")
        self.ed._select_tool("arrow")
        self.assertEqual(self.cv.color, "#0A84FF")
        self.assertTrue(self.ed._swatch_buttons[4][1].isChecked())
        self.ed._select_tool("marker")
        self.assertEqual(self.cv.color, "#34C759")

    def test_eraser_every_type(self):
        cases = {
            "rect": ((100, 100), (300, 250), (200, 100)), "ellipse": ((100, 100), (300, 250), (200, 100)),
            "arrow": ((100, 100), (300, 250), (200, 175)), "pen": ((100, 100), (300, 250), (200, 175)),
            "marker": ((100, 100), (300, 100), (200, 108)), "bubble": ((100, 100), (300, 250), (200, 175)),
            "textbox": ((100, 100), (300, 250), (200, 175)), "text": ((100, 100), (100, 100), (110, 100)),
        }
        for tool, (a, b, hit) in cases.items():
            with self.subTest(tool):
                self.ed._select_tool(tool)
                self.drag(a, b)
                if self.cv._editor is not None:
                    self.cv._editor.insertPlainText("Hola")
                    self.cv.finish_text()
                self.assertEqual(self.types(), [tool])
                self.ed._select_tool("eraser")
                self.click(600, 500)  # fuera: no borra
                self.assertEqual(self.types(), [tool])
                self.move(*hit)
                self.assertIs(self.cv._hover, self.cv.annotations[0])
                self.click(*hit)
                self.assertEqual(self.types(), [])
                self.cv.undo()
                self.assertEqual(self.types(), [tool])
                self.cv.undo()
                self.assertEqual(self.types(), [])
        self.assertFalse(self.ed.btn_undo.isEnabled())

    def test_eraser_takes_topmost_and_ignores_empty_inside(self):
        self.ed._select_tool("rect")
        self.drag((100, 100), (500, 400))
        self.ed._select_tool("arrow")
        self.drag((50, 250), (300, 250))
        self.ed._select_tool("eraser")
        self.click(400, 300)  # interior vacío del rectángulo
        self.assertEqual(self.types(), ["rect", "arrow"])
        self.click(100, 250)  # cruce: gana la flecha, que está encima
        self.assertEqual(self.types(), ["rect"])

    def test_fast_eraser_drag_is_one_undo_step(self):
        self.ed._select_tool("pen")
        for x in (150, 300, 450):
            self.drag((x, 100), (x, 400))
        self.ed._select_tool("eraser")
        self.drag((50, 250), (600, 250))
        self.assertEqual(self.types(), [])
        QTest.keyClick(self.ed, Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(self.types(), ["pen"] * 3)

    def test_undo_across_erase_and_crop(self):
        self.ed._select_tool("marker")
        self.drag((200, 200), (400, 200))
        self.ed._select_tool("crop")
        self.drag((100, 100), (600, 500))
        self.ed.btn_crop_apply.click()
        self.assertNotEqual(self.pixel(200, 100), (255, 255, 255))  # se movió con el recorte
        self.ed._select_tool("eraser")
        self.click(200, 100)
        self.assertEqual(self.types(), [])
        self.cv.undo()
        self.assertEqual((self.types(), self.cv.image.width()), (["marker"], self.cv.image.width()))
        self.assertLess(self.cv.image.width(), 800)
        self.cv.undo()
        self.assertEqual((self.types(), self.cv.image.width()), (["marker"], 800))
        self.assertNotEqual(self.pixel(300, 200), (255, 255, 255))


if __name__ == "__main__":
    unittest.main()
