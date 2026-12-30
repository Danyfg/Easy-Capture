"""Anotaciones que siguen editables tras guardar, fondos, unir capturas y fijarlas."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw
from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import capture_service, config, edits, exporter, framing, joiner
from easy_capture.ui import editor
from easy_capture.ui.join_dialog import JoinDialog
from easy_capture.ui.pin import PinManager
from easy_capture.ui.theme import build_qss

FRAME = {"background": "white", "padding": 10, "radius": 5, "shadow": 60}
RECT = {"type": "rect", "color": "#FF3B4E", "wmul": 1.0, "x1": 50.0, "y1": 50.0, "x2": 200.0, "y2": 150.0}


def ann(kind, x1, y1, x2, y2, **more):
    return {"type": kind, "color": "#111111", "wmul": 1.0, "x1": x1, "y1": y1, "x2": x2, "y2": y2, **more}


class Base(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        if not self.qt.styleSheet():  # repetirlo repinta todas las ventanas abiertas
            self.qt.setStyleSheet(build_qss())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.data = Path(tmp.name, "datos")
        self.data.mkdir()
        for name in ("data_dir", "config_dir"):
            p = patch(f"easy_capture.paths.{name}", return_value=self.data)
            p.start()
            self.addCleanup(p.stop)
        style = patch.dict(editor._last_style)
        style.start()
        self.addCleanup(style.stop)
        self.path = self.picture("captura.png")

    def picture(self, name, size=(400, 300), color="white", mode="RGB"):
        path = os.path.join(self.folder, name)
        image = Image.new(mode, size, color)
        if color == "white":
            draw = ImageDraw.Draw(image)
            for i in range(0, size[0], 7):  # algo que tapar
                draw.line([(i, 0), (i, size[1])], fill=(i % 255, 60, 140))
        image.save(path)
        return path

    def open(self):
        ed = editor.EditorWindow(self.path)
        ed.setAttribute(Qt.WA_DontShowOnScreen)
        ed.setAttribute(Qt.WA_DeleteOnClose, False)
        ed.show()
        self.qt.processEvents()
        self.addCleanup(ed.close)
        return ed

    def stored(self):
        return list((self.data / "edits").glob("*")) if (self.data / "edits").exists() else []


class EditableTests(Base):
    def test_reopen_edit_and_remove(self):
        original = editor.load_qimage(self.path)
        ed = self.open()
        for a in (dict(RECT), {**RECT, "type": "pen", "points": [(10.0, 10.0), (90.0, 200.0)]},
                  {"type": "text", "color": "#0A84FF", "wmul": 1.0, "x": 200.0, "y": 200.0, "text": "Año ñ", "size": 20.0},
                  {"type": "step", "color": "#0A84FF", "wmul": 1.0, "x": 300.0, "y": 100.0, "n": 4, "size": 16.0}):
            ed.canvas._add(a)
        kept = list(ed.canvas.annotations)
        ed._save()
        self.assertTrue(ed.canvas.can_undo())  # guardar no pierde el deshacer
        ed.close()
        saved = editor.load_qimage(self.path)
        self.assertNotEqual(saved, original)

        again = self.open()
        self.assertEqual(again.canvas.annotations, kept)
        self.assertEqual(again.canvas.image, original)
        self.assertEqual(again._flat(), saved)
        self.assertEqual(again.canvas.next_step(), 5)
        self.assertFalse(again.canvas.can_undo())
        again.canvas.annotations = []
        again._save()
        self.assertEqual(editor.load_qimage(self.path), original)
        self.assertEqual(self.stored(), [])

    def test_covered_data_is_not_kept(self):
        for kind in editor.COVER_TYPES:
            with self.subTest(kind):
                self.picture("captura.png")
                secret = editor.load_qimage(self.path).copy(100, 100, 120, 60)
                ed = self.open()
                ed.canvas._add(ann("arrow", 90.0, 90.0, 250.0, 180.0, color="#FF3B4E"))
                ed.canvas._add(ann(kind, 100.0, 100.0, 220.0, 160.0, size=14.0))
                ed.canvas._add(dict(RECT))
                ed._save()
                saved = editor.load_qimage(self.path)
                ed.canvas.undo()  # mientras no se cierre, se puede corregir
                ed.canvas.undo()
                self.assertEqual(ed.canvas.image.copy(100, 100, 120, 60), secret)
                ed.close()
                base = next(p for p in self.stored() if p.suffix == ".png")
                patch_ = QImage(str(base)).convertToFormat(QImage.Format.Format_RGB888).copy(100, 100, 120, 60)
                same = sum(patch_.pixel(x, y) == secret.pixel(x, y) for x in range(120) for y in range(60))
                self.assertLess(same, 120 * 60 * 0.1)
                again = self.open()
                self.assertEqual(again._flat(), saved)  # la flecha sigue debajo de lo tapado
                self.assertIsNone(again.canvas._annotation_at(160, 105) if kind == "redact" else None)
                again.canvas.annotations = [a for a in again.canvas.annotations if a["type"] != "arrow"]
                again._save()
                self.assertEqual(self.open()._flat(), again._flat())
                again.close()

    def test_only_covers_keep_nothing(self):
        ed = self.open()
        ed.canvas._add(ann("redact", 100.0, 100.0, 220.0, 160.0))
        ed._save()
        self.assertEqual(self.stored(), [])

    def test_crop_is_not_kept(self):
        ed = self.open()
        ed.canvas._add(dict(RECT))
        ed._select_tool("crop")
        ed.canvas.crop_sel = editor.QRectF(20, 20, 300, 200)
        ed._save()
        ed.close()
        self.assertEqual(self.open().canvas.image.size(), QSize(300, 200))

    def test_changed_elsewhere_deleted_and_broken(self):
        ed = self.open()
        ed.canvas._add(dict(RECT))
        ed._save()
        ed.close()
        good = Path(self.path).read_bytes()
        self.picture("captura.png", color="red")  # otro programa lo cambió
        self.assertEqual(self.open().canvas.annotations, [])
        Path(self.path).write_bytes(good)
        self.assertEqual(len(self.open().canvas.annotations), 1)
        for p in self.stored():
            if p.suffix == ".json":
                p.write_text("{roto")
        self.assertEqual(self.open().canvas.annotations, [])
        capture_service.remove_capture(self.path, delete_file=False)
        self.assertEqual(self.stored(), [])

    def test_prune(self):
        other = self.picture("otra.png")
        for path in (self.path, other):
            edits.save(path, edits.Edit(editor.load_qimage(path), [dict(RECT)]))
        os.remove(other)
        edits.prune()
        self.assertEqual(len(self.stored()), 2)
        self.assertIsNotNone(edits.load(self.path))

    def test_failure_keeps_the_saved_image(self):
        ed = self.open()
        ed.canvas._add(dict(RECT))
        with patch.object(edits, "save", side_effect=OSError("lleno")):
            ed._save()
        self.assertIn("no se podrán cambiar", ed._flash.text())
        self.assertEqual(editor.load_qimage(self.path), ed._flat())


class FrameTests(Base):
    def test_look(self):
        image = QImage(400, 300, QImage.Format.Format_RGB888)
        image.fill(Qt.red)
        out = framing.apply(image, FRAME)
        self.assertEqual(out.size(), QSize(460, 360))
        self.assertEqual(out.pixelColor(230, 180).name(), "#ff0000")
        self.assertNotEqual(out.pixelColor(31, 31).name(), "#ff0000")  # esquina redondeada
        self.assertLess(out.pixelColor(230, 335).red(), 250)  # sombra
        clear = framing.apply(image, {**FRAME, "background": "transparent", "shadow": 0})
        self.assertEqual(clear.pixelColor(5, 5).alpha(), 0)
        self.assertEqual(framing.flatten(clear).pixelColor(5, 5).name(), "#ffffff")
        self.assertIs(framing.apply(image, {**FRAME, "padding": 0, "radius": 0}), image)

    def test_long_capture_fits(self):
        image = QImage(3000, 32000, QImage.Format.Format_RGB888)
        image.fill(Qt.white)
        out = framing.apply(image, {**FRAME, "padding": 25})
        self.assertLessEqual(out.height(), 32767)
        self.assertEqual(out.pixelColor(out.width() // 2, 16000).name(), "#ffffff")

    def test_save_reopen_export(self):
        for background in ("ocean", "transparent", "#123456"):
            with self.subTest(background):
                self.picture("captura.png")
                ed = self.open()
                ed.canvas._add(dict(RECT))
                ed.set_frame({**FRAME, "background": background})
                self.assertEqual(ed.canvas.frame["background"], background)
                p = ed.canvas.offset  # la imagen queda dentro del margen y se dibuja donde toca
                self.assertEqual(ed.canvas._to_image(p), (0.0, 0.0))
                ed._save()
                with Image.open(self.path) as saved:
                    self.assertEqual((saved.size, saved.mode),
                                     ((460, 360), "RGBA" if background == "transparent" else "RGB"))
                ed.close()
                again = self.open()
                self.assertEqual(again.canvas.image.size(), QSize(400, 300))
                self.assertEqual(again.canvas.frame["background"], background)
                flat = again._flat()
                for ext in exporter.IMAGE_FORMATS:
                    target = exporter.export(flat, os.path.join(self.folder, f"x{ext}"))
                    if ext == ".jpg" and background == "transparent":
                        with Image.open(target) as jpg:
                            self.assertGreater(min(jpg.getpixel((3, 3))), 200)
                again.set_frame(None)
                again._save()
                with Image.open(self.path) as saved:
                    self.assertEqual(saved.size, (400, 300))
                again.close()

    def test_options(self):
        ed = self.open()
        ed._save()
        ed._select_tool("frame")  # se ve ya puesto
        self.assertIsNotNone(ed.canvas.frame)
        ed.options.tones["sunset"].click()
        ed.options.sliders["padding"].setValue(12)
        self.assertEqual((ed.canvas.frame["background"], ed.canvas.frame["padding"]), ("sunset", 12))
        self.assertTrue(ed.options.tones["sunset"].isChecked())
        slider, steps = ed.options.sliders["shadow"], len(ed.canvas._undo)
        slider.setSliderDown(True)
        for value in (10, 20, 30):
            slider.setValue(value)
        slider.setSliderDown(False)
        self.assertEqual(len(ed.canvas._undo), steps + 1)  # un arrastre, un paso
        ed.canvas.undo()
        self.assertEqual((ed.canvas.frame["shadow"], slider.value()), (50, 50))
        ed.options.sliders["padding"].setValue(0)
        ed.options.sliders["radius"].setValue(0)
        self.assertIsNone(ed.canvas.frame)
        ed.canvas.undo()
        self.assertIsNotNone(ed.canvas.frame)
        ed.options.frame_remove.click()
        self.assertIsNone(ed.canvas.frame)
        self.assertTrue(ed.btn_view.isChecked())


class JoinTests(Base):
    def test_layout_and_pixels(self):
        a = self.picture("a.png", (100, 50), "red")
        b = self.picture("b.png", (60, 40), "blue")
        out = joiner.join([a, b], gap=10)
        self.assertEqual(out.size, (100, 100))
        self.assertEqual([out.getpixel(p) for p in ((5, 5), (50, 55), (5, 80), (50, 80))],
                         [(255, 0, 0), (255, 255, 255), (255, 255, 255), (0, 0, 255)])
        out = joiner.join([b, a], vertical=False, background="transparent")
        self.assertEqual((out.size, out.getpixel((5, 0))[3], out.getpixel((5, 20))), ((160, 50), 0, (0, 0, 255, 255)))
        self.assertEqual(joiner.layout([(100, 50), (50, 40)], True, 0, True), ((100, 130), [(0, 0, 100, 50), (0, 50, 100, 80)]))
        self.assertEqual(joiner.layout([(50, 100), (40, 50)], False, 5, True)[0], (135, 100))

    def test_problems(self):
        with self.assertRaises(joiner.JoinError):
            joiner.join([self.path])
        with self.assertRaises(joiner.JoinError):
            joiner.join([self.path, os.path.join(self.folder, "nada.png")])
        tall = self.picture("alta.png", (10, 20000), "red")
        with self.assertRaises(joiner.JoinError):
            joiner.join([tall, tall])

    def test_dialog_and_save(self):
        b = self.picture("b.png", (200, 100), "blue")
        config.save_history([{"path": self.path, "kind": "region"}, {"path": b, "kind": "window"},
                             {"path": self.picture("v.png"), "kind": "video"}])
        dialog = JoinDialog(config.load_history(), b)
        self.assertEqual(dialog.list.count(), 2)
        self.assertFalse(dialog.btn_join.isEnabled())
        dialog.toggle(os.path.normpath(self.path))
        self.assertTrue(dialog.btn_join.isEnabled())
        while dialog._pending:
            dialog._load_next()
        self.assertEqual(dialog.chosen, [os.path.normpath(b), os.path.normpath(self.path)])
        dialog.combo_way.setCurrentIndex(1)
        settings = config.Settings(output_dir=self.folder, copy_to_clipboard=False)
        out = capture_service.join_captures(dialog.chosen, dialog.options(), settings)
        self.assertTrue(out.ok)
        self.assertEqual((out.width, out.height, out.kind), (600, 300, "joined"))
        self.assertEqual(config.load_history()[0]["path"], out.path)
        self.assertFalse(capture_service.join_captures([b], dialog.options(), settings).ok)


class PinTests(Base):
    def test_pin(self):
        pins = PinManager()
        copied, edited = Mock(), Mock()
        pins.copy_requested.connect(copied)
        pins.edit_requested.connect(edited)
        w = pins.pin(editor.load_qimage(self.path), self.path)
        self.assertTrue(w.windowFlags() & Qt.WindowStaysOnTopHint)
        self.assertAlmostEqual(w.width() / w.height(), 4 / 3, delta=0.02)
        w.set_zoom(0.5)
        width, center = w.width(), w.geometry().center()
        w.set_zoom(1.0)
        self.assertGreater(w.width(), width)
        self.assertLess((w.geometry().center() - center).manhattanLength(), 4)
        w.set_zoom(0.0001)
        self.assertGreaterEqual(min(w.width(), w.height()), 47)
        w.set_zoom(1.0)
        start = w.pos()
        QTest.mousePress(w, Qt.LeftButton, pos=QPoint(20, 20))
        event = editor.QEvent
        from PySide6.QtGui import QMouseEvent
        at = QPointF(60, 50)
        self.qt.sendEvent(w, QMouseEvent(event.MouseMove, at, QPointF(w.mapToGlobal(QPoint(60, 50))),
                                         Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        QTest.mouseRelease(w, Qt.LeftButton)
        self.assertEqual(w.pos() - start, QPoint(40, 30))
        w.grab()
        w.set_opacity(5)
        self.assertAlmostEqual(w.windowOpacity(), 0.2, delta=0.02)
        names = {a.text(): a for a in w.build_menu().actions()}
        names["Copiar imagen"].trigger()
        names["Abrir y editar"].trigger()
        copied.assert_called_once()
        edited.assert_called_once_with(self.path)
        pins.set_visible(False)
        self.assertFalse(w.isVisible())
        pins.set_visible(True)
        QTest.keyClick(w, Qt.Key_Escape)
        self.assertEqual(pins.pins, [])
        for size in ((20, 20), (900, 20000), (1, 5000)):
            image = QImage(*size, QImage.Format.Format_RGB888)
            image.fill(Qt.white)
            pins.pin(image).grab()
        pins.close_all()
        self.assertEqual(pins.pins, [])

    def test_app_wiring(self):
        from easy_capture.app import EasyCaptureApp
        app = Mock()
        EasyCaptureApp.pin_file(app, self.path)
        image, path = app.pins.pin.call_args.args
        self.assertEqual((image.size(), path), (QSize(400, 300), os.path.normpath(self.path)))
        EasyCaptureApp.pin_file(app, "no-existe.png")
        app.pins.pin.assert_called_once()
        with patch("easy_capture.app.QTimer.singleShot", lambda _ms, f: f()):
            for kind, hidden in (("scroll", True), ("window", True), ("fullscreen", False)):
                app.reset_mock()
                app.pins.pins = [1]
                EasyCaptureApp._begin_capture(app, kind)
                self.assertEqual(app.pins.set_visible.called, hidden)
                app._run_worker.assert_called_once_with(kind, {})
        app.reset_mock()
        app._main_was_visible = False
        outcome = capture_service.CaptureOutcome(ok=True, kind="joined", label="Capturas unidas", path=self.path)
        EasyCaptureApp._on_capture_finished(app, outcome)
        app.pins.set_visible.assert_called_once_with(True)
        app.toasts.show_capture.call_args.kwargs["on_pin"]()
        app.pin_file.assert_called_once_with(self.path)

    def test_app_join(self):
        from easy_capture.app import EasyCaptureApp
        other = self.picture("b.png", (100, 100), "blue")
        app = Mock(_busy=False, settings=config.Settings(output_dir=self.folder, copy_to_clipboard=False))
        app.join_files.side_effect = lambda *args: EasyCaptureApp.join_files(app, *args)
        dialog = Mock(chosen=[self.path, other])
        dialog.exec.return_value = QDialog.DialogCode.Accepted
        dialog.options.return_value = {"vertical": True}
        with patch("easy_capture.app.JoinDialog", return_value=dialog), \
                patch("easy_capture.app.threading.Thread") as thread:
            thread.return_value.start.side_effect = lambda: thread.call_args.kwargs["target"]()
            EasyCaptureApp.join_captures(app, self.path)
        outcome = app.capture_finished.emit.call_args.args[0]
        self.assertEqual((outcome.ok, outcome.width, outcome.height), (True, 400, 400))

    def test_editor_button(self):
        ed = self.open()
        got = Mock()
        ed.pin_requested.connect(got)
        ed.btn_pin.click()
        self.assertEqual(got.call_args.args[1], self.path)


if __name__ == "__main__":
    unittest.main()
