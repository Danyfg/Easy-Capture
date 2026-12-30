"""HDR, proporciones de recorte, duplicar, ordenar, desenfocar y ocultar lo de fuera."""
import itertools
import struct
import unittest
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QContextMenuEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

import test_compose
import test_pictures
from easy_capture import edits, hdr, screen_capture, winapi
from easy_capture.ui import editor
from easy_capture.ui.editor_tools import CROP_RATIOS

ann = test_compose.ann


class CoverTests(test_pictures.Base):
    def setUp(self):
        super().setUp()
        self.ed.close()
        self.path = self.picture("rayas.png")  # con detalle que ocultar
        self.ed = self.open()
        self.cv = self.ed.canvas
        self.original = self.cv.image.copy()

    def test_blur(self):
        QTest.keyClick(self.ed, Qt.Key_D)
        self.assertTrue(self.ed._cover_bar.isVisible())
        self.drag((100, 100), (200, 200))
        flat, r = self.ed._flat(), editor.ann_rect(self.cv.annotations[0]).toAlignedRect()
        levels = [flat.pixelColor(x, 150).lightness() for x in range(r.left(), r.right())]
        before = [self.original.pixelColor(x, 150).lightness() for x in range(r.left(), r.right())]
        self.assertGreater(max(before) - min(before), 100)
        self.assertLess(max(levels) - min(levels), 25)  # las rayas ya no se distinguen
        outside = QRect(0, 0, r.left(), 300)
        self.assertEqual(flat.copy(outside), self.original.copy(outside))
        self.ed._save()
        self.ed.close()
        self.assertEqual(self.open()._flat(), flat)

    def test_outside(self):
        for tool in ("redact", "pixelate", "blur"):
            with self.subTest(tool):
                self.ed._select_tool(tool)
                self.ed._cover_bar.setCurrentIndex(1)
                self.drag((100, 100), (200, 200))
                self.drag((250, 100), (300, 150))
                keep = [editor.ann_rect(a).toAlignedRect() for a in self.cv.annotations]
                flat = self.ed._flat()
                for r in keep:  # las dos zonas se ven
                    self.assertEqual(flat.copy(r), self.original.copy(r))
                for r in (QRect(0, 0, 400, 95), QRect(210, 100, 30, 100), QRect(0, 210, 400, 90)):
                    self.assertNotEqual(flat.copy(r), self.original.copy(r))
                    if tool == "redact":
                        self.assertEqual({flat.pixelColor(x, y).name() for x in range(r.left(), r.right(), 7)
                                          for y in range(r.top(), r.bottom(), 7)}, {"#111111"})
                self.assertFalse(self.cv.grab().isNull())
                # Al guardar no queda lo de fuera en ningún sitio
                self.cv.frame = dict(test_compose.FRAME)
                self.ed._save()
                kept = edits.load(self.path)
                self.assertEqual(kept.image, flat)
                self.cv.frame = None
                self.assertEqual(editor.render_flat(kept.image, kept.annotations), flat)
                self.cv.undo()
                self.cv.undo()
                self.assertEqual(self.ed._flat(), self.original)
                self.ed._cover_bar.setCurrentIndex(0)

    def test_switch_side_of_selection(self):
        self.cv._add(ann("redact", 100, 100, 200, 200))
        QTest.mouseClick(self.cv, Qt.LeftButton, Qt.NoModifier, self.at(150, 150))
        self.assertTrue(self.ed._cover_bar.isVisible())
        self.ed._cover_bar.setCurrentIndex(1)
        self.assertEqual(self.pixel(10, 10), "#111111")
        self.assertNotEqual(self.pixel(151, 150), "#111111")
        self.cv.undo()
        self.assertNotEqual(self.pixel(11, 10), "#111111")
        self.assertFalse(self.ed._cover_bar.isVisible())
        # Por dentro no se selecciona: puede haber otras cosas. Por las esquinas del borde, sí
        for kind, more in (("redact", {"outside": True}), ("spot", {})):
            a = ann(kind, 0, 0, 100, 100, **more)
            self.assertFalse(editor.annotation_hit(a, 50, 50, 2, 1))
            self.assertTrue(editor.annotation_hit(a, 3, 0, 2, 1))

    def test_picture_outside_is_merged(self):
        self.cv.add_picture(self.block("#0000FF", 60, 40), QPointF(320, 250))
        self.cv._add(ann("redact", 250, 200, 390, 290, outside=True))
        self.assertEqual(len(self.cv.annotations), 2)  # entera a la vista
        self.cv.undo()
        self.cv._add(ann("redact", 50, 50, 150, 150, outside=True))
        self.assertEqual([a["type"] for a in self.cv.annotations], ["redact"])

    def test_spotlight_over_outside(self):
        self.cv._add({**ann("redact", 100, 100, 200, 200, outside=True), "color": "#FFFFFF"})
        self.cv._add(ann("spot", 120, 120, 180, 180))
        flat = self.ed._flat()
        self.assertEqual(flat.pixelColor(20, 20), flat.pixelColor(300, 250))
        self.assertLess(flat.pixelColor(20, 20).lightness(), 140)


class CropRatioTests(test_pictures.Base):
    def select(self, name):
        self.ed.ratio_combo.setCurrentIndex(self.ed.ratio_combo.findText(name))

    def test_proposed_and_applied(self):
        QTest.keyClick(self.ed, Qt.Key_X)
        self.assertTrue(self.ed._crop_bar.isVisible())
        self.assertFalse(self.ed.btn_crop_apply.isEnabled())
        for name, size in (("1:1", (300, 300)), ("16:9", (400, 225)), ("9:16", (169, 300))):
            self.select(name)
            r = self.cv.crop_rect()
            self.assertAlmostEqual(r.width(), size[0], delta=1, msg=name)
            self.assertAlmostEqual(r.height(), size[1], delta=1, msg=name)
        self.cv.clear_crop()
        self.select("1:1")
        self.ed.btn_crop_apply.click()
        self.assertEqual(self.cv.image.width(), self.cv.image.height())
        self.assertFalse(self.ed._crop_bar.isVisible())
        self.select("Libre")
        self.assertIsNone(self.cv.crop_ratio)

    def test_dragging_keeps_ratio_inside(self):
        QTest.keyClick(self.ed, Qt.Key_X)
        whole = QRectF(self.cv.image.rect()).adjusted(-0.01, -0.01, 0.01, 0.01)
        start = QRectF(150, 100, 80, 60)
        for (name, ratio), part, dx, dy in itertools.product(
                CROP_RATIOS[1:], ("l", "r", "t", "b", "lt", "rt", "lb", "rb"), (-500, -90, 5, 500), (-500, -70, 6, 500)):
            self.cv.crop_ratio = ratio
            box = QRectF(0, 0, start.height() * ratio, start.height())
            box.moveCenter(start.center())
            r = self.cv._ratio_crop(part, dx, dy, box)
            self.assertTrue(whole.contains(r) or r.isEmpty(), (name, part, dx, dy, r))
            if r.height() > 1:
                self.assertAlmostEqual(r.width() / r.height(), ratio, places=4)

    def test_drawn_by_hand(self):
        QTest.keyClick(self.ed, Qt.Key_X)
        self.select("1:1")
        self.cv.clear_crop()
        self.drag((50, 50), (150, 90))
        r = self.cv.crop_rect()
        self.assertEqual(r.width(), r.height())
        self.assertAlmostEqual(r.width(), 100, delta=2)
        for name, size in (("4:3", (100, 75)), ("9:16", (56, 100)), ("1:1", (100, 100))):  # parte de lo dibujado
            self.select(name)
            r = self.cv.crop_rect()
            self.assertAlmostEqual(r.width(), size[0], delta=2)
            self.assertAlmostEqual(r.height(), size[1], delta=2)


class ArrangeTests(test_pictures.Base):
    def test_duplicate(self):
        self.cv._add({**ann("rect", 50, 50, 100, 100, fill="same")})
        self.cv._add({"type": "step", "color": "#111111", "wmul": 1.0, "size": 18.0, "x": 390.0, "y": 290.0, "n": 1})
        for i in (0, 1):
            self.cv.select(self.cv.annotations[i])
            QTest.keyClick(self.ed, Qt.Key_D, Qt.ControlModifier)
            self.assertIs(self.cv._sel, self.cv.annotations[-1])
        copy, step = self.cv.annotations[2:]
        self.assertGreater(copy["x1"], 50)
        self.assertEqual(step["n"], 2)
        self.assertLess(step["x"], 390)  # no se sale de la imagen
        self.cv.undo()
        self.assertEqual(len(self.cv.annotations), 3)
        self.cv.select(None)
        self.assertFalse(self.cv.duplicate_selected())

    def test_order(self):
        for color in ("#FF0000", "#00FF00", "#0000FF"):
            self.cv._add({**ann("rect", 50, 50, 150, 150, fill="same"), "color": color})
        order = lambda: "".join({"#FF0000": "r", "#00FF00": "g", "#0000FF": "b"}[a["color"]] for a in self.cv.annotations)
        self.cv.select(self.cv.annotations[0])
        ctrl, both = Qt.ControlModifier, Qt.ControlModifier | Qt.ShiftModifier
        for key, mods, expected in ((Qt.Key_PageUp, ctrl, "grb"), (Qt.Key_PageUp, both, "gbr"), (Qt.Key_PageDown, ctrl, "grb"),
                                    (Qt.Key_PageDown, both, "rgb"), (Qt.Key_PageDown, ctrl, "rgb")):
            QTest.keyClick(self.ed, key, mods)
            self.assertEqual(order(), expected)
        self.assertEqual(self.pixel(100, 100), "#0000ff")
        self.cv.undo()
        self.assertEqual(order(), "grb")

    def test_picture_sent_under_a_cover(self):
        self.cv._add(ann("redact", 100, 100, 300, 200))
        self.cv.add_picture(self.block("#0000FF", 60, 40), QPointF(200, 150))
        self.cv.reorder_selected("back")
        self.assertEqual([a["type"] for a in self.cv.annotations], ["redact"])
        self.assertIsNone(self.cv._sel)

    def test_context_menu(self):
        self.cv._add({**ann("rect", 50, 50, 150, 150, fill="same")})
        opened = []

        class Menu(QMenu):
            def exec(self, _pos):
                opened.append([a.text().split("\t")[0] for a in self.actions() if a.text()])

        with patch.object(editor, "make_menu", Menu):
            for x, y in ((100, 100), (300, 250)):
                pos = self.cv.mapTo(self.ed, self.at(x, y))
                self.ed.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, pos))
        self.assertEqual(opened, [["Duplicar", "Traer al frente", "Subir", "Bajar", "Enviar al fondo", "Eliminar"]])


class HdrTests(unittest.TestCase):
    @staticmethod
    def frame(colors, white, width=100, height=20, pad=0):
        """Pantalla HDR de ejemplo: colores normales, con el blanco subido a `white` nits."""
        def linear(v):
            v /= 255
            return (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) * white / 80
        rows = b""
        for color in colors:
            rows += (struct.pack("<4e", *map(linear, color), 1.0) * width + b"\x55" * pad) * (height // len(colors))
        return rows, width, height, width * 8 + pad

    def test_normal_content_is_exact(self):
        colors = [(255, 255, 255), (0, 0, 0), (200, 30, 90), (17, 128, 240)]
        for white, pad in ((80, 0), (200, 24), (480, 0)):
            image = hdr.to_sdr(*self.frame(colors, white, pad=pad), white)
            self.assertEqual((image.mode, image.size), ("RGB", (100, 20)))
            for i, color in enumerate(colors):
                for got, wanted in zip(image.getpixel((50, i * 5 + 2)), color):
                    self.assertAlmostEqual(got, wanted, delta=1)

    def test_highlights(self):
        pack = lambda *v: struct.pack("<4e", *v, 1.0)
        # Casi todo normal: el blanco sigue siendo blanco y el destello no lo cambia
        few = pack(2.5, 2.5, 2.5) * 9990 + pack(12, 12, 12) * 10
        self.assertEqual(hdr.to_sdr(few, 100, 100, 800, 200).getpixel((0, 0)), (255, 255, 255))
        # Mucho brillo: se distinguen las luces en vez de quemarse
        many = pack(1.5, 1.5, 1.5) * 5000 + pack(2.6, 2.6, 2.6) * 2500 + pack(4, 4, 4) * 2500
        image = hdr.to_sdr(many, 100, 100, 800, 200)
        dim, mid, high = (image.getpixel((0, y))[0] for y in (0, 60, 90))
        self.assertTrue(dim < mid < high <= 255, (dim, mid, high))
        odd = pack(float("nan"), -0.5, float("inf"))
        self.assertEqual(hdr.to_sdr(odd, 1, 1, 8, 80).getpixel((0, 0))[:2], (0, 0))

    def test_patch_replaces_only_its_monitor(self):
        with patch.object(screen_capture.gdi32, "BitBlt", return_value=1):  # fondo negro
            image = screen_capture.capture_region(-50, 0, 150, 80, patches=[((50, 20, 250, 120), Image.new("RGB", (200, 100), "#FF8000"))])
        for x in range(0, 200, 9):
            for y in range(0, 80, 7):
                self.assertEqual(image.getpixel((x, y)), (255, 128, 0) if x >= 100 and y >= 20 else (0, 0, 0), (x, y))

    def test_falls_back(self):
        monitor = winapi.primary_monitor()
        with patch.object(hdr, "white_levels", return_value={}), patch.object(hdr, "_grab") as grab:
            self.assertEqual(hdr.grab_monitors(), [])
            grab.assert_not_called()
        with patch.object(hdr, "white_levels", return_value={monitor.device.lower(): 200.0}):
            with patch.object(hdr, "_grab", side_effect=OSError):
                self.assertEqual(hdr.grab_monitors(), [])
            with patch.object(hdr, "_grab", return_value="imagen") as grab:
                self.assertEqual(hdr.grab_monitors(), [(monitor.rect, "imagen")])
        with patch.object(hdr, "white_levels", side_effect=OSError):
            self.assertEqual(hdr.grab_monitors(), [])
        self.assertIsInstance(hdr.white_levels(), dict)  # la consulta de verdad a Windows


if __name__ == "__main__":
    unittest.main()
