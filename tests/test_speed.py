"""Guardado y trazos largos: más rápidos, con el mismo resultado."""
import io
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageChops, ImageFilter  # noqa: E402
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from easy_capture import capture_service, config, winapi  # noqa: E402
from easy_capture.ui import editor  # noqa: E402

app = QApplication.instance() or QApplication([])
SPIRAL = [(300 + i / 5 * math.cos(i / 20), 300 + i / 5 * math.sin(i / 20)) for i in range(1200)]
CROSSED = [(300 + 200 * math.sin(i / 40), 300 + 200 * math.sin(i / 27)) for i in range(1200)]


class StrokeTests(unittest.TestCase):
    def paint(self, ann, *, fast, scale=1.0, visible=None, dpr=1.0, alpha_back=False):
        image = QImage(600, 600, QImage.Format.Format_RGB888)
        out = QImage(round(600 * dpr), round(600 * dpr), QImage.Format.Format_RGB32)
        out.setDevicePixelRatio(dpr)
        out.fill(Qt.GlobalColor.white)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(7.5, 3.25)
        p.scale(scale, scale)
        seen = (visible or QRectF(-20, -20, 700 / scale, 700 / scale)) if fast else None
        editor.paint_annotations(p, [ann], scale, 4.0, image, seen)
        p.end()
        return editor.qimage_to_pil(out)

    def assert_alike(self, a, b):
        """Solo pueden cambiar un poco los bordes suavizados: nunca una mancha de 3×3 píxeles."""
        diff = ImageChops.difference(a, b).convert("L")
        self.assertLess(diff.getextrema()[1], 110)
        self.assertLess(diff.point(lambda v: 255 if v > 24 else 0).filter(ImageFilter.MinFilter(3)).getextrema()[1], 1)

    def test_same_look(self):
        for pts in (SPIRAL, CROSSED):
            for ann in (dict(type="pen", color="#FF3B4E", points=pts),
                        dict(type="marker", color="#FFD60A", size=24.0, points=pts)):
                for scale, dpr in ((1.0, 1.0), (0.7, 1.25), (1.6, 1.5)):
                    with self.subTest(kind=ann["type"], scale=scale, dpr=dpr):
                        self.assert_alike(self.paint(ann, fast=False, scale=scale, dpr=dpr),
                                          self.paint(ann, fast=True, scale=scale, dpr=dpr))

    def test_marker_does_not_build_up(self):
        out = self.paint(dict(type="marker", color="#0000FF", size=24.0, points=CROSSED), fast=True)
        red = out.getchannel("R").getextrema()[0]
        self.assertAlmostEqual(red, 255 - editor.MARKER_ALPHA, delta=2)

    def test_only_what_is_visible(self):
        ann = dict(type="marker", color="#FFD60A", size=24.0, points=SPIRAL)
        whole = self.paint(ann, fast=False)
        seen = QRectF(200, 200, 150, 150)
        part = self.paint(ann, fast=True, visible=seen)
        box = (215, 210, 350, 345)
        self.assert_alike(whole.crop(box), part.crop(box))
        self.paint(ann, fast=True, visible=QRectF(5000, 5000, 10, 10))  # nada a la vista

    def test_pieces_cover_every_point(self):
        for count in (2, 50, 51, 52, 101, 102, 121, 1200):
            pieces = editor.stroke_pieces(SPIRAL[:count])
            ends = [(path.elementAt(0), path.elementAt(path.elementCount() - 1)) for path in pieces]
            self.assertAlmostEqual(ends[0][0].x, SPIRAL[0][0])
            self.assertAlmostEqual(ends[-1][1].x, SPIRAL[count - 1][0])
            self.assertEqual(sum(path.elementCount() - 1 for path in pieces), count - 1 + len(pieces) - 1)

    def test_final_image_in_one_piece(self):
        image = QImage(600, 600, QImage.Format.Format_RGB888)
        image.fill(Qt.GlobalColor.white)
        with patch.object(editor, "stroke_pieces") as pieces:
            editor.render_flat(image, [dict(type="pen", color="#FF3B4E", points=SPIRAL)])
        pieces.assert_not_called()


class SaveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.settings = config.Settings()
        self.settings.output_dir = folder.name
        for target, name in ((config, "add_history_entry"),):
            mock = patch.object(target, name)
            mock.start()
            self.addCleanup(mock.stop)

    def test_lossless_and_encoded_once(self):
        for mode in ("RGB", "RGBA", "L"):
            image = Image.effect_noise((90, 70), 80).convert(mode)
            with patch.object(winapi, "set_clipboard_image", return_value=True) as clip, \
                    patch.object(winapi, "png_data", wraps=winapi.png_data) as encode:
                out = capture_service._finalize(image, "region", self.settings)
            self.assertTrue(out.ok and out.clip)
            encode.assert_called_once()
            data = Path(out.path).read_bytes()
            self.assertEqual(clip.call_args.args[1], data)
            saved = Image.open(io.BytesIO(data))
            want = image if mode != "L" else image.convert("RGB")
            self.assertEqual((saved.mode, saved.tobytes()), (want.mode, want.tobytes()))

    def test_opened_image_of_another_kind(self):
        out = capture_service.open_image(Image.new("CMYK", (30, 20), (0, 255, 255, 0)), "x", self.settings)
        self.assertEqual(Image.open(out.path).convert("RGB").getpixel((5, 5)), (255, 0, 0))

    def test_full_disk_leaves_nothing_behind(self):
        def broken(path, data):
            with open(path, "wb") as fh:
                fh.write(data[:10])
            raise OSError("disco lleno")

        with patch.object(Path, "write_bytes", broken), self.assertRaises(OSError):
            capture_service._write_new(self.folder / "x.png", b"0" * 100)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
