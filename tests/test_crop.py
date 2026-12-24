"""Comprobaciones del recorte en el editor sin mostrar la ventana."""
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
from easy_capture import config
from easy_capture.ui.editor import EditorWindow, qimage_to_pil, render_flat
from easy_capture.ui.theme import build_qss


class CropTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setStyleSheet(build_qss())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "captura.png")
        # Cada píxel codifica su posición: permite comprobar el recorte exacto
        img = Image.new("RGB", (800, 600))
        img.putdata([(x % 256, y % 256, (x // 256) * 16 + y // 256) for y in range(600) for x in range(800)])
        img.save(self.path)
        self.original = img
        self.history = [{"path": self.path, "width": 800, "height": 600}]
        for name, fake in (("load_history", lambda: self.history),
                           ("save_history", lambda items: setattr(self, "history", items))):
            patcher = patch.object(config, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ed = EditorWindow(self.path)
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

    def drag(self, a, b):
        QTest.mousePress(self.cv, Qt.LeftButton, pos=self.point(*a))
        self.move(*b, Qt.LeftButton)
        QTest.mouseRelease(self.cv, Qt.LeftButton, pos=self.point(*b))

    def flat(self):
        return qimage_to_pil(render_flat(self.cv.image, self.cv.annotations))

    def test_crop_is_exact_and_undoable(self):
        self.ed.btn_crop.click()
        self.drag((500, 400), (100, 50))  # también de abajo arriba
        self.assertTrue(self.ed._crop_bar.isVisible())
        r = self.cv.crop_rect()
        self.assertAlmostEqual(r.width(), 400, delta=3)
        self.assertAlmostEqual(r.height(), 350, delta=3)
        QTest.keyClick(self.ed, Qt.Key_Return)
        box = (r.x(), r.y(), r.x() + r.width(), r.y() + r.height())
        self.assertEqual(self.flat(), self.original.crop(box))
        self.assertFalse(self.ed._crop_bar.isVisible())
        self.assertIsNone(self.cv.tool)
        with Image.open(self.path) as saved:
            self.assertEqual(saved.size, (800, 600))  # aún sin guardar
        QTest.keyClick(self.ed, Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(self.flat(), self.original)
        self.assertFalse(self.ed.btn_undo.isEnabled())

    def test_annotations_keep_place_and_undo_order(self):
        self.ed._select_tool("rect")
        self.drag((200, 150), (400, 300))
        before = self.flat()
        self.ed._select_tool("crop")
        self.drag((150, 100), (600, 500))
        r = self.cv.crop_rect()
        self.ed.btn_crop_apply.click()
        cropped = before.crop((r.x(), r.y(), r.x() + r.width(), r.y() + r.height()))
        self.assertEqual(self.flat(), cropped)
        self.ed._select_tool("arrow")
        self.drag((20, 20), (120, 120))
        self.cv.undo()  # flecha
        self.assertEqual(self.flat(), cropped)
        self.cv.undo()  # recorte
        self.assertEqual(self.flat(), before)
        self.cv.undo()  # rectángulo
        self.assertEqual(self.flat(), self.original)

    def test_adjust_move_and_cancel(self):
        self.ed._select_tool("crop")
        self.drag((100, 100), (400, 300))
        self.drag((400, 200), (500, 200))  # borde derecho
        self.assertAlmostEqual(self.cv.crop_rect().width(), 400, delta=4)
        self.drag((300, 200), (2000, 2000))  # mover: no se sale de la imagen
        r = self.cv.crop_rect()
        self.assertEqual((r.x() + r.width(), r.y() + r.height()), (800, 600))
        self.assertAlmostEqual(r.width(), 400, delta=4)
        QTest.keyClick(self.ed, Qt.Key_Escape)
        self.assertTrue(self.ed.isVisible())
        self.assertIsNone(self.cv.crop_sel)
        self.assertEqual(self.flat(), self.original)
        self.ed._select_tool("crop")
        QTest.mouseClick(self.cv, Qt.LeftButton, pos=self.point(300, 300))  # clic suelto
        self.assertIsNone(self.cv.crop_sel)

    def test_save_applies_crop_and_updates_history(self):
        self.ed._select_tool("crop")
        self.drag((100, 100), (400, 300))
        r = self.cv.crop_rect()
        self.ed._save()
        with Image.open(self.path) as saved:
            self.assertEqual(saved.size, (r.width(), r.height()))
        self.assertEqual((self.history[0]["width"], self.history[0]["height"]), (r.width(), r.height()))


if __name__ == "__main__":
    unittest.main()
