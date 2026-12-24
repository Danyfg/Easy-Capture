"""Numeración automática (círculos 1, 2, 3…), sin mostrar la ventana."""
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


class StepTests(unittest.TestCase):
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

    def numbers(self):
        return [a["n"] for a in self.cv.annotations]

    def place(self, *pts):
        self.ed._select_tool("step")
        for pt in pts:
            self.click(*pt)

    def test_counts_undo_and_paints(self):
        QTest.keyClick(self.ed, Qt.Key_N)
        self.assertEqual(self.cv.tool, "step")
        self.place((100, 100), (300, 100), (500, 100))
        self.assertEqual(self.numbers(), [1, 2, 3])
        self.cv.undo()
        self.click(500, 300)
        self.assertEqual(self.numbers(), [1, 2, 3])
        flat = editor.render_flat(self.cv.image, self.cv.annotations)
        r = editor.step_radius(self.cv.annotations[0])
        self.assertEqual(flat.pixelColor(100, int(100 - r * 0.75)).name(), editor.ANNOT_COLOR.lower())

    def test_erase_and_delete_renumber(self):
        self.place((100, 100), (300, 100), (500, 100), (700, 100))
        self.ed._select_tool("eraser")
        self.click(300, 100)
        self.assertEqual(self.numbers(), [1, 2, 3])
        self.cv.undo()
        self.assertEqual(self.numbers(), [1, 2, 3, 4])
        self.ed._select_tool(None)
        self.click(100, 100)
        self.assertTrue(self.cv.delete_selected())
        self.assertEqual(self.numbers(), [1, 2, 3])
        self.assertEqual(self.cv.next_step(), 4)

    def test_change_number_and_continue(self):
        self.place((100, 100))
        self.cv.set_step_number(self.cv.annotations[0], 7)
        self.place((300, 100))
        self.assertEqual(self.numbers(), [7, 8])
        self.cv.undo()
        self.cv.undo()
        self.assertEqual(self.numbers(), [1])

    def test_double_click_asks_number(self):
        self.place((100, 100))
        self.ed._select_tool(None)
        with patch.object(self.cv, "_ask_step_number") as ask:
            QTest.mouseDClick(self.cv, Qt.LeftButton, pos=self.point(100, 100))
        ask.assert_called_once()

    def test_move_resize_style_crop(self):
        self.place((200, 200))
        self.ed._select_tool(None)
        self.drag((200, 200), (300, 250))
        ann = self.cv.annotations[0]
        self.assertAlmostEqual(ann["x"], 300, delta=2)
        corner = editor.step_rect(ann).bottomRight()
        self.drag((corner.x(), corner.y()), (corner.x() + 30, corner.y() + 30))
        big = self.cv.annotations[0]
        self.assertAlmostEqual(editor.step_radius(big), editor.step_radius(ann) + 30, delta=3)
        self.assertEqual((big["x"], big["y"]), (ann["x"], ann["y"]))
        self.cv.set_style(color="#0A84FF", wmul=1.7)
        self.assertEqual(self.cv.annotations[0]["color"], "#0A84FF")
        self.assertGreater(self.cv.annotations[0]["size"], big["size"])
        self.ed._select_tool("crop")
        self.drag((100, 100), (700, 500))
        self.ed._apply_crop()
        self.assertAlmostEqual(self.cv.annotations[0]["x"], ann["x"] - 100, delta=2)

    def test_continues_after_saving(self):
        self.place((100, 100), (300, 100))
        self.ed._save()
        self.place((500, 100))
        self.assertEqual(self.numbers(), [1, 2, 3])  # siguen editables


if __name__ == "__main__":
    unittest.main()
