"""Foco, relleno, línea recta, imágenes encima, girar, voltear, abrir imágenes y repetir zona."""
import os
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

import test_compose
import test_region
from easy_capture import app as app_module, capture_service, config, edits
from easy_capture.ui import editor
from easy_capture.ui.main_window import MainWindow

ann = test_compose.ann


class Base(test_compose.Base):
    def setUp(self):
        super().setUp()
        self.path = self.picture("captura.png", color="#C0C0C0")
        self.ed = self.open()
        self.cv = self.ed.canvas

    def at(self, x, y):
        return QPointF(self.cv.offset.x() + x * self.cv.scale, self.cv.offset.y() + y * self.cv.scale).toPoint()

    def drag(self, start, end, mods=Qt.NoModifier):
        QTest.mousePress(self.cv, Qt.LeftButton, mods, self.at(*start))
        QTest.mouseMove(self.cv, self.at((start[0] + end[0]) / 2, (start[1] + end[1]) / 2))
        QTest.mouseMove(self.cv, self.at(*end))
        QTest.mouseRelease(self.cv, Qt.LeftButton, mods, self.at(*end))

    def pixel(self, x, y):
        return self.ed._flat().pixelColor(x, y).name()

    @staticmethod
    def block(color, w=100, h=60):
        image = QImage(w, h, QImage.Format.Format_RGB888)
        image.fill(QColor(color))
        return image


class ToolTests(Base):
    def test_line(self):
        QTest.keyClick(self.ed, Qt.Key_I)
        self.drag((50, 50), (250, 120))
        line = self.cv.annotations[0]
        self.assertEqual(line["type"], "line")
        self.drag((50, 200), (250, 215), Qt.ShiftModifier)
        flat = self.cv.annotations[1]
        self.assertAlmostEqual(flat["y1"], flat["y2"], places=3)
        self.drag((50, 100), (150, 205), Qt.ShiftModifier)
        diagonal = self.cv.annotations[2]
        self.assertAlmostEqual(diagonal["x2"] - diagonal["x1"], diagonal["y2"] - diagonal["y1"], places=3)
        QTest.keyClick(self.ed, Qt.Key_V)
        QTest.mouseClick(self.cv, Qt.LeftButton, Qt.NoModifier, self.at(150, 85))
        self.assertIs(self.cv._sel, line)
        self.drag((250, 120), (300, 60))  # tira de un extremo
        moved = self.cv.annotations[0]
        self.assertAlmostEqual(moved["x2"], 300, delta=2)
        self.assertEqual((moved["x1"], moved["y1"]), (line["x1"], line["y1"]))

    def test_fill(self):
        self.ed._set_color("#FF3B4E")
        self.ed._set_fill("same")
        self.assertEqual(self.cv.tool, "rect")
        self.drag((50, 50), (150, 150))
        self.assertEqual(self.pixel(100, 100), "#ff3b4e")
        QTest.keyClick(self.ed, Qt.Key_V)
        QTest.mouseClick(self.cv, Qt.LeftButton, Qt.NoModifier, self.at(100, 100))  # relleno: se coge por dentro
        self.assertIs(self.cv._sel, self.cv.annotations[0])
        for fill, expected in (("#ffffff", "#ffffff"), ("", "#c0c0c0")):
            self.ed._set_fill(fill)
            self.assertEqual(self.pixel(100, 100), expected)
        self.ed._set_fill("soft")
        self.assertNotIn(self.pixel(100, 100), ("#c0c0c0", "#ff3b4e"))
        self.cv.undo()
        self.assertEqual(self.pixel(100, 100), "#c0c0c0")
        self.assertFalse(editor.annotation_hit(ann("ellipse", 0, 0, 100, 100, fill="same"), 4, 4, 0, 1))
        self.assertTrue(editor.annotation_hit(ann("ellipse", 0, 0, 100, 100, fill="same"), 30, 30, 0, 1))

    def test_spotlight(self):
        QTest.keyClick(self.ed, Qt.Key_K)
        self.drag((50, 50), (200, 150))
        self.drag((150, 100), (300, 250))
        dark = self.pixel(10, 10)
        self.assertLess(QColor(dark).lightness(), 110)
        for pt in ((100, 80), (170, 120), (250, 200)):  # también donde se cruzan
            self.assertEqual(self.pixel(*pt), "#c0c0c0")
        self.assertEqual(self.pixel(320, 60), dark)
        # Lo tapado también se oscurece y los dibujos de encima no
        self.cv._add({**ann("redact", 5, 200, 40, 240), "color": "#FFFFFF"})
        self.cv._add({**ann("rect", 5, 260, 40, 290, fill="same"), "color": "#FFFFFF"})
        self.assertLess(QColor(self.pixel(20, 220)).lightness(), 140)
        self.assertEqual(self.pixel(20, 275), "#ffffff")
        self.assertFalse(self.cv.grab().isNull())
        clear = QImage(60, 40, QImage.Format.Format_ARGB32)
        clear.fill(Qt.transparent)
        clear.fill(QColor(0, 0, 0, 0))
        for x in range(30, 60):
            for y in range(40):
                clear.setPixelColor(x, y, QColor("#ffffff"))
        self.cv.add_picture(clear, QPointF(350, 200))
        self.assertEqual(self.pixel(330, 200), dark)  # su parte transparente no oscurece dos veces
        self.assertLess(QColor(self.pixel(365, 200)).lightness(), 140)
        self.assertEqual(self.pixel(20, 275), "#ffffff")  # lo dibujado antes sigue claro
        self.cv.undo()
        self.ed._save()
        self.ed.close()
        again = self.open()
        self.assertEqual([a["type"] for a in again.canvas.annotations], ["spot", "spot", "redact", "rect"])

    def test_reader_ignores_spotlight(self):
        self.cv._add(ann("spot", 50, 50, 100, 100))
        with patch.object(editor, "ReadTask") as task:
            seen = []
            self.ed._run_reader(seen.append, None)
            task.call_args.args[0]()
        self.assertEqual(seen[0].getpixel((10, 10)), (192, 192, 192))


class PictureTests(Base):
    def paste(self, image):
        self.qt.clipboard().setImage(image)
        QTest.keyClick(self.ed, Qt.Key_V, Qt.ControlModifier)

    def test_paste_move_resize_save(self):
        self.paste(self.block("#0000FF"))
        picture = self.cv.annotations[0]
        self.assertIs(self.cv._sel, picture)
        self.assertEqual((picture["x2"] - picture["x1"], picture["y2"] - picture["y1"]), (100, 60))
        self.assertAlmostEqual(picture["x1"], 150, delta=2)
        self.assertEqual(self.pixel(200, 150), "#0000ff")
        self.drag((200, 150), (100, 80))
        self.assertEqual(self.pixel(200, 150), "#c0c0c0")
        self.assertEqual(self.pixel(100, 80), "#0000ff")
        corner = editor.handles(self.cv._sel)["rb"]
        self.drag((corner.x(), corner.y()), (corner.x() + 100, corner.y()))
        r = editor.ann_rect(self.cv._sel)
        self.assertAlmostEqual(r.width() / r.height(), 100 / 60, places=2)  # no se deforma
        self.assertGreater(r.width(), 180)
        self.ed._set_color("#34C759")  # no le afecta ni cuenta como cambio
        steps = len(self.cv._undo)
        self.cv.set_style(wmul=1.7)
        self.assertEqual(len(self.cv._undo), steps)
        flat = self.ed._flat()
        self.ed._save()
        self.ed.close()
        again = self.open()
        self.assertEqual(again.canvas.annotations[0]["type"], "image")
        self.assertEqual(again._flat(), flat)
        for _ in range(9):
            self.cv.undo()
        self.assertEqual(self.cv.annotations, [])

    def test_large_and_nothing(self):
        self.paste(self.block("#0000FF", 2000, 500))
        r = editor.ann_rect(self.cv.annotations[0])
        self.assertTrue(self.cv.image.rect().toRectF().contains(r))
        self.assertAlmostEqual(r.width() / r.height(), 4, delta=0.1)
        self.qt.clipboard().setText("hola")
        QTest.keyClick(self.ed, Qt.Key_V, Qt.ControlModifier)
        self.assertEqual(len(self.cv.annotations), 1)
        self.assertIn("ninguna imagen", self.ed._flash.text())

    def test_drop_file(self):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(self.picture("otra.png", (40, 40), "blue"))])
        event = Mock(mimeData=lambda: mime)
        event.position.return_value = QPointF(self.cv.mapTo(self.ed, self.at(300, 200)))
        self.ed.dropEvent(event)
        self.assertEqual(self.pixel(300, 200), "#0000ff")

    def test_hidden_picture_is_not_kept(self):
        """Lo que se tapa de una imagen pegada no queda en ningún sitio."""
        for kind in ("redact", "pixelate"):
            with self.subTest(kind):
                self.paste(self.block("#0000FF"))
                self.assertEqual(len(self.cv.annotations), 1)
                self.cv._add({**ann(kind, 140, 110, 260, 190), "size": 20.0})
                self.assertEqual([a["type"] for a in self.cv.annotations], [kind])
                self.assertIsNone(self.cv._sel)
                if kind == "pixelate":  # pixela la imagen pegada, no lo que hay debajo
                    self.assertGreater(QColor(self.pixel(200, 150)).blue(), 220)
                self.ed._save()
                kept = edits.load(self.path)
                self.assertIsNone(kept)  # todo quedó incrustado: no hay nada aparte
                if kind == "redact":
                    self.assertEqual(editor.load_qimage(self.path).pixelColor(200, 150).name(), "#111111")
                self.cv.undo()
                self.assertEqual([a["type"] for a in self.cv.annotations], ["image"])
                self.cv.undo()
                self.assertEqual(self.cv.annotations, [])

    def test_moving_a_cover_over_a_picture(self):
        self.paste(self.block("#0000FF", 60, 40))
        self.cv._add(ann("redact", 10, 10, 60, 60))
        self.assertEqual(len(self.cv.annotations), 2)
        self.drag((35, 35), (200, 150))
        self.assertEqual([a["type"] for a in self.cv.annotations], ["redact"])
        self.cv.undo()
        self.assertEqual(len(self.cv.annotations), 2)


class TurnTests(Base):
    ALL = [ann("arrow", 50, 50, 200, 100), ann("line", 10, 20, 90, 20), ann("rect", 60, 60, 160, 120),
           ann("spot", 40, 40, 300, 200), ann("redact", 300, 200, 350, 250),
           {**ann("bubble", 100, 200, 220, 250), "size": 16.0, "text": "hola"},
           {"type": "text", "color": "#111111", "wmul": 1.0, "size": 18.0, "x": 200.0, "y": 40.0, "text": "hola"},
           {"type": "step", "color": "#111111", "wmul": 1.0, "size": 18.0, "x": 350.0, "y": 60.0, "n": 1},
           {"type": "pen", "color": "#111111", "wmul": 1.0, "points": [(10.0, 100.0), (30.0, 150.0)]}]

    def test_there_and_back(self):
        picture = self.block("#0000FF", 60, 40)
        picture.setPixelColor(0, 0, QColor("#ffffff"))
        self.cv.annotations = [dict(a) for a in self.ALL]
        self.cv.add_picture(picture, QPointF(300, 100))
        before, image = [dict(a) for a in self.cv.annotations], self.cv.image
        for turns in (("right",) * 4, ("left",) * 4, ("right", "left"), ("horizontal",) * 2, ("vertical",) * 2):
            for how in turns:
                self.ed._turn(how)
            self.assertEqual(self.cv.image, image, turns)
            for old, new in zip(before, self.cv.annotations):
                self.assertEqual(old["type"], new["type"])
                if old["type"] == "image":
                    self.assertEqual(editor.picture_image(old["png"]), editor.picture_image(new["png"]))
                a, b = editor.edit_box(old), editor.edit_box(new)
                for x, y in ((a.left(), b.left()), (a.top(), b.top()), (a.right(), b.right()), (a.bottom(), b.bottom())):
                    self.assertAlmostEqual(x, y, places=3, msg=(turns, old["type"]))

    def test_marks_follow_the_content(self):
        """Girar el resultado da lo mismo que girar la imagen con sus marcas."""
        self.cv.annotations = [{**ann("rect", 60, 60, 160, 120, fill="same"), "color": "#FF0000"},
                               {**ann("redact", 300, 200, 350, 250)}]
        for how in ("right", "left", "horizontal", "vertical"):
            flat = self.ed._flat()
            self.ed._turn(how)
            turned = flat.transformed(editor.TURNS[how])
            now = self.ed._flat()
            self.assertEqual(now.size(), turned.size())
            for x in range(5, now.width(), 23):
                for y in range(5, now.height(), 23):
                    self.assertEqual(now.pixelColor(x, y).name(), turned.pixelColor(x, y).name(), (how, x, y))

    def test_keys_undo_and_save(self):
        QTest.keyClick(self.ed, Qt.Key_R, Qt.ControlModifier)
        self.assertEqual(self.cv.image.size(), QSize(300, 400))
        self.ed._save()
        with Image.open(self.path) as im:
            self.assertEqual(im.size, (300, 400))
        self.cv.undo()
        self.assertEqual(self.cv.image.size(), QSize(400, 300))
        QTest.keyClick(self.ed, Qt.Key_R, Qt.ControlModifier | Qt.ShiftModifier)
        QTest.keyClick(self.ed, Qt.Key_H, Qt.ControlModifier)
        self.assertEqual(len(self.cv._undo), 2)

    def fits(self):
        # Sin pantalla la letra es otra y más ancha: no sirve para medir
        return self.qt.platformName() == "offscreen" or self.ed._bar.layout().minimumSize().width() <= self.ed.width()

    def test_options_fit(self):
        """Cada herramienta enseña lo suyo y todo cabe en el ancho mínimo."""
        self.ed.resize(self.ed.minimumSize())
        shown = {"rect": ("colors", "fills", "size"), "marker": ("colors", "size"), "redact": ("colors", "cover"),
                 "crop": ("crop",), "frame": ("frame",), "picture": ("picture",), None: (), "spot": (), "eraser": ()}
        for tool, names in shown.items():
            with self.subTest(tool):
                self.ed._select_tool(tool)
                visible = {name for name in ("colors", "fills", "size", "cover", "crop", "frame", "picture", "arrange")
                           if getattr(self.ed.options, name).isVisible()}
                self.assertEqual(visible, set(names))
                self.assertTrue(self.ed._tool_buttons[tool].isChecked())
                self.assertTrue(self.fits())
        self.cv.annotations.clear()
        a = ann("rect", 50, 50, 200, 150)
        self.cv._add(a)
        self.ed._select_tool("picture")
        self.cv.select(a)  # al elegir una anotación, sus opciones sustituyen a las de la imagen
        self.assertTrue(self.ed.options.arrange.isVisible())
        self.assertTrue(self.ed.options.fills.isVisible())
        self.assertTrue(self.ed.btn_view.isChecked())
        self.assertTrue(self.fits())
        self.ed.options.duplicate.click()
        self.assertEqual(len(self.cv.annotations), 2)
        self.ed.options.fill_swatches[3][1].click()
        self.assertEqual(self.cv._sel["fill"], "#FFFFFF")
        self.ed.options.remove.click()
        self.assertEqual(len(self.cv.annotations), 1)


class OpenTests(test_compose.Base):
    def app(self):
        app = Mock(settings=config.Settings(output_dir=os.path.join(self.folder, "capturas")), qapp=self.qt)
        for name in ("_open_picture", "open_image_file"):
            setattr(app, name, getattr(app_module.EasyCaptureApp, name).__get__(app))
        return app

    def test_original_is_not_touched(self):
        source = os.path.join(self.folder, "foto.jpg")
        Image.new("RGB", (120, 80), "blue").save(source)
        with open(source, "rb") as fh:
            data = fh.read()
        app = self.app()
        app.open_image_file(source)
        copy = app.open_editor.call_args.args[0]
        self.assertTrue(copy.endswith(".png"))
        self.assertEqual(config.load_history()[0]["kind"], "opened")
        self.path = copy
        ed = self.open()
        ed._turn("right")
        ed._save()
        with open(source, "rb") as fh:
            self.assertEqual(fh.read(), data)
        app.open_image_file(copy)  # una captura se abre tal cual
        self.assertEqual(app.open_editor.call_args.args[0], os.path.normpath(copy))
        self.assertEqual(len(config.load_history()), 1)

    def test_not_an_image(self):
        bad = os.path.join(self.folder, "nota.png")
        with open(bad, "w") as fh:
            fh.write("hola")
        app = self.app()
        app.open_image_file(bad)
        app.open_editor.assert_not_called()
        app.toasts.show_error.assert_called_once()

    def test_clipboard(self):
        app = self.app()
        self.qt.clipboard().setText("hola")
        app_module.EasyCaptureApp.open_clipboard_image(app)
        app.open_editor.assert_not_called()
        self.qt.clipboard().setImage(Base.block("#0000FF"))
        app_module.EasyCaptureApp.open_clipboard_image(app)
        with Image.open(app.open_editor.call_args.args[0]) as im:
            self.assertEqual((im.size, im.getpixel((5, 5))), ((100, 60), (0, 0, 255)))

    def test_drop_on_main_window(self):
        app = Mock(settings=config.Settings())
        window = MainWindow(app)
        self.addCleanup(window.deleteLater)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(self.path)])
        window.dropEvent(Mock(mimeData=lambda: mime))
        self.assertEqual(os.path.normpath(app.open_image_file.call_args.args[0]), os.path.normpath(self.path))


class RepeatTests(test_region.RegionTests):
    # Solo se heredan las utilidades
    for _name in [n for n in dir(test_region.RegionTests) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def test_repeat(self):
        ov, got = self.overlay(last=(100, 120, 300, 260))
        QTest.keyClick(ov, Qt.Key_R)
        self.assertEqual((ov._sel, got), ((100, 120, 300, 260), []))
        self.drag(ov, (900, 700), (999, 799))
        QTest.keyClick(ov, Qt.Key_R)
        QTest.keyClick(ov, Qt.Key_Return)
        self.assertEqual(got, [("save", (100, 120, 300, 260), None)])
        ov, got = self.overlay(last=(100, 120, 300, 260), adjust=False)
        QTest.keyClick(ov, Qt.Key_R)
        self.assertEqual(got[0][1], (100, 120, 300, 260))

    def test_other_screen_and_none(self):
        one, _ = self.overlay(last=(1700, 100, 1800, 200))
        two, _ = self.overlay(left=1600, last=(1700, 100, 1800, 200))
        one.peers = two.peers = [one, two]
        QTest.keyClick(one, Qt.Key_R)
        self.assertIsNone(one._sel)
        self.assertEqual(two._sel, (100, 100, 200, 200))
        for last in (None, (9000, 9000, 9100, 9100)):  # nunca hubo, o la pantalla ya no está
            ov, got = self.overlay(last=last)
            QTest.keyClick(ov, Qt.Key_R)
            self.assertEqual((ov._sel, got), (None, []))

    def test_app_remembers(self):
        app = Mock(settings=config.Settings())
        app_module.EasyCaptureApp._remember_region(app, (1, 2, 30, 40))
        self.assertEqual(app_module.EasyCaptureApp._last_region(app), (1, 2, 30, 40))
        app.save_settings.assert_called_once()
        self.assertIsNone(config.Settings(last_region=["x"]).last_region)


if __name__ == "__main__":
    unittest.main()
