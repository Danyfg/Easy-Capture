"""Seleccionar, rehacer, pixelar y tapar en el editor, sin mostrar la ventana."""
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


class SelectRedoCoverTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setStyleSheet(build_qss())
        style = patch.dict(editor._last_style)
        style.start()
        self.addCleanup(style.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "captura.png")
        # Tablero fino: cualquier píxel sin ocultar es blanco o negro puro
        board = Image.new("RGB", (800, 600))
        board.putdata([(255, 255, 255) if (x // 3 + y // 3) % 2 else (0, 0, 0) for y in range(600) for x in range(800)])
        board.save(path)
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

    def key(self, key, mods=Qt.NoModifier):
        QTest.keyClick(self.ed, key, mods)

    def draw(self, tool, *pts):
        self.ed._select_tool(tool)
        self.drag(*pts)
        if self.cv._editor is not None:
            self.cv._editor.insertPlainText("Hola")
            self.cv.finish_text()
        self.ed._select_tool(None)

    def flat(self):
        return editor.render_flat(self.cv.image, self.cv.annotations)

    # --- rehacer
    def test_redo_walks_whole_history(self):
        states = [self.flat()]
        self.draw("rect", (100, 100), (300, 200))
        states.append(self.flat())
        self.ed._select_tool("crop")
        self.drag((50, 50), (600, 500))
        self.key(Qt.Key_Return)
        states.append(self.flat())
        self.draw("arrow", (20, 20), (200, 200))
        states.append(self.flat())
        self.ed._select_tool("eraser")
        self.click(110, 110)
        states.append(self.flat())
        self.assertFalse(self.ed.btn_redo.isEnabled())
        for state in reversed(states[:-1]):
            self.key(Qt.Key_Z, Qt.ControlModifier)
            self.assertEqual(self.flat(), state)
        self.assertFalse(self.ed.btn_undo.isEnabled())
        for i, state in enumerate(states[1:]):
            self.key(*((Qt.Key_Y, Qt.ControlModifier) if i % 2 else (Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)))
            self.assertEqual(self.flat(), state)
        self.assertFalse(self.ed.btn_redo.isEnabled())

    def test_new_change_discards_redo(self):
        self.draw("rect", (100, 100), (300, 200))
        self.cv.undo()
        self.assertTrue(self.ed.btn_redo.isEnabled())
        self.draw("arrow", (100, 100), (300, 200))
        self.assertFalse(self.ed.btn_redo.isEnabled())
        self.cv.redo()
        self.assertEqual(self.types(), ["arrow"])

    # --- ocultar
    def test_pixelate_and_redact_leave_no_original_pixels(self):
        for tool in ("pixelate", "redact"):
            with self.subTest(tool):
                self.draw(tool, (100, 100), (333, 251))
                r = editor.ann_rect(self.cv.annotations[0]).toAlignedRect()
                img = self.flat()
                inside = {img.pixelColor(x, y).getRgb()[:3]
                          for y in range(r.top(), r.bottom() + 1) for x in range(r.left(), r.right() + 1)}
                if tool == "redact":
                    self.assertEqual(inside, {(17, 17, 17)})
                else:
                    self.assertTrue(all(60 < v < 200 for c in inside for v in c), sorted(inside)[:3])
                self.assertIn(img.pixelColor(r.right() + 2, r.top() + 5).red(), (0, 255))
                self.cv.undo()

    def test_pixelate_survives_crop_through_it(self):
        self.draw("pixelate", (100, 100), (400, 300))
        self.ed._select_tool("crop")
        self.drag((200, 150), (300, 250))
        self.key(Qt.Key_Return)
        img = self.flat()
        self.assertTrue(all(60 < img.pixelColor(x, y).red() < 200
                            for x in range(img.width()) for y in range(img.height())))

    # --- seleccionar
    def test_move_every_type(self):
        for tool in ("rect", "ellipse", "arrow", "pen", "marker", "text", "bubble", "textbox", "pixelate", "redact"):
            with self.subTest(tool):
                self.draw(tool, (200, 200), (350, 300))
                before = self.cv.annotations[0]
                b0 = editor.annotation_bounds(before, 3)
                grab = {"rect": (275, 200), "ellipse": (275, 200), "text": (205, 205)}.get(tool, (275, 250))
                self.drag(grab, (grab[0] + 40, grab[1] + 30), (grab[0] + 100, grab[1] + 60))
                b1 = editor.annotation_bounds(self.cv.annotations[0], 3)
                self.assertAlmostEqual(b1.x() - b0.x(), 100, delta=2)
                self.assertAlmostEqual(b1.y() - b0.y(), 60, delta=2)
                self.assertAlmostEqual(b1.width(), b0.width(), delta=0.1)
                self.cv.undo()  # el arrastre entero es un paso
                self.assertEqual(self.cv.annotations, [before])
                self.cv.undo()
                self.assertEqual(self.types(), [])

    def test_resize_every_type(self):
        for tool in ("rect", "ellipse", "arrow", "pen", "marker", "text", "bubble", "textbox", "pixelate", "redact"):
            with self.subTest(tool):
                self.draw(tool, (200, 200), (350, 300))
                ann = self.cv.annotations[0]
                self.cv.select(ann)
                part = "p2" if tool == "arrow" else "rb"
                h = editor.handles(ann)[part]
                self.drag((h.x(), h.y()), (h.x() + 80, h.y() + 50))
                new = self.cv.annotations[0]
                b0, b1 = editor.edit_box(ann), editor.edit_box(new)
                self.assertGreater(b1.width(), b0.width() + 40)
                self.assertGreater(b1.height(), b0.height() + (10 if tool == "text" else 40))
                self.assertAlmostEqual(b1.x(), b0.x(), delta=0.5)
                self.cv.undo()
                self.assertEqual(self.cv.annotations, [ann])
                self.cv.undo()

    def test_straight_marker_and_extreme_resize(self):
        self.ed._select_tool("marker")
        self.drag((200, 200), (400, 200), mods=Qt.ShiftModifier)
        self.assertEqual(set(editor.handles(self.cv.annotations[0])), {"l", "r"})
        self.draw("rect", (300, 300), (400, 400))
        self.cv.select(self.cv.annotations[1])
        self.drag((400, 400), (50, 50))  # pasarse del borde contrario
        r = editor.edit_box(self.cv.annotations[1])
        self.assertGreaterEqual(min(r.width(), r.height()), 3.9)

    def test_click_selects_without_changing(self):
        self.draw("rect", (100, 100), (300, 200))
        self.click(200, 100)
        self.assertIs(self.cv._sel, self.cv.annotations[0])
        self.assertEqual(len(self.cv._undo), 1)
        self.assertEqual(self.flat(), editor.render_flat(self.cv.image, self.cv.annotations))
        self.key(Qt.Key_Escape)
        self.assertIsNone(self.cv._sel)
        self.assertTrue(self.ed.isVisible())
        self.click(200, 100)
        self.key(Qt.Key_Delete)
        self.assertEqual(self.types(), [])
        self.cv.undo()
        self.assertEqual(self.types(), ["rect"])

    def test_style_of_selection(self):
        self.draw("text", (200, 200), (200, 200))
        self.ed._set_color("#0A84FF")  # sin selección: pasa al rectángulo
        self.assertEqual(self.cv.tool, "rect")
        self.ed._select_tool(None)
        old = self.cv.annotations[0]
        self.click(205, 205)
        self.assertTrue(self.ed._swatch_buttons[0][1].isChecked())  # el color del texto
        self.ed._set_color("#34C759")
        self.ed.size_combo.setCurrentIndex(2)
        new = self.cv.annotations[0]
        self.assertEqual((new["color"], new["wmul"]), ("#34C759", 1.7))
        self.assertAlmostEqual(new["size"], editor.font_px_for(self.cv.image.size(), 1.7), places=3)
        self.cv.undo()
        self.cv.undo()
        self.assertEqual(self.cv.annotations, [old])

    def test_edit_existing_text(self):
        for tool in ("text", "bubble", "textbox"):
            with self.subTest(tool):
                self.draw(tool, (200, 200), (400, 300))
                spot = self.point(210, 212)
                QTest.mouseDClick(self.cv, Qt.LeftButton, pos=spot)
                self.assertTrue(self.cv.is_editing_text())
                self.cv._editor.insertPlainText("Adiós")  # sustituye lo seleccionado
                self.ed.btn_view.click()
                self.assertEqual([a["text"] for a in self.cv.annotations], ["Adiós"])
                self.cv.undo()
                self.assertEqual([a["text"] for a in self.cv.annotations], ["Hola"])
                steps = len(self.cv._undo)
                QTest.mouseDClick(self.cv, Qt.LeftButton, pos=spot)
                self.cv.finish_text()  # sin cambios: no crea un paso
                self.assertEqual(len(self.cv._undo), steps)
                QTest.mouseDClick(self.cv, Qt.LeftButton, pos=spot)
                self.cv._editor.clear()
                self.cv.finish_text()  # vaciarlo lo elimina
                self.assertEqual(self.types(), [])
                self.cv.undo()
                self.cv.undo()


if __name__ == "__main__":
    unittest.main()
