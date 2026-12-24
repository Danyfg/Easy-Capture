"""Exportación a PDF, JPG, WebP, PNG, MP4 y GIF, y paginado para imprimir."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import exporter as E


def picture(w, h, color="#336699"):
    img = QImage(w, h, QImage.Format.Format_RGB888)
    img.fill(QColor(color))
    return img


def pages(path):
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", Path(path).read_bytes()))


class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def video(self, seconds=2, size=(1280, 720)):
        import av

        from easy_capture.video_recorder import Mp4Writer
        path = str(self.dir / "v.mp4")
        writer = Mp4Writer(path, *size, 30, False)
        for i in range(seconds * 30):
            if i in (10, 11, 12):
                continue  # las grabaciones reales saltan fotogramas
            color = (220, 30, 30) if i < seconds * 15 else (30, 60, 220)
            writer.video(av.VideoFrame.from_image(Image.new("RGB", size, color)), i)
        writer.close()
        return path

    def test_images_keep_size_and_color(self):
        for ext, fmt in ((".jpg", "JPEG"), (".jpeg", "JPEG"), (".webp", "WEBP"), (".png", "PNG")):
            out = E.export(picture(301, 200), str(self.dir / f"a{ext}"))
            with Image.open(out) as im:
                self.assertEqual((im.format, im.size), (fmt, (301, 200)))
                for got, want in zip(im.convert("RGB").getpixel((150, 100)), (0x33, 0x66, 0x99)):
                    self.assertLessEqual(abs(got - want), 3)

    def test_pdf_pages(self):
        for size, count in (((1920, 1080), 1), ((800, 1300), 1), ((1000, 6000), 5)):
            out = E.export(picture(*size), str(self.dir / "a.pdf"))
            self.assertEqual(pages(out), count, size)

    def test_split_covers_everything_without_cutting_text(self):
        img = picture(100, 1000, "#FFFFFF")
        p = QPainter(img)
        for y in range(0, 1000, 20):  # líneas de texto de 14 px separadas 6 px
            for x in range(0, 100, 4):
                p.fillRect(QRect(x, y, 2, 14), QColor("#000000"))
        p.end()
        parts = E.split_rows(img, 310)
        self.assertEqual([parts[0][0], parts[-1][1]], [0, 1000])
        for (_, end), (start, _) in zip(parts, parts[1:]):
            self.assertEqual(end, start)
            self.assertGreaterEqual(end % 20, 14)

    def test_too_long_for_webp(self):
        with self.assertRaisesRegex(E.ExportError, "JPG, PDF"):
            E.export(picture(10, 17000), str(self.dir / "a.webp"))
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_gif(self):
        out = E.export(self.video(), str(self.dir / "v.gif"))
        with Image.open(out) as gif:
            self.assertEqual(gif.size, (960, 540))
            self.assertEqual(gif.info.get("loop"), 0)
            total, colors = 0, []
            for i in range(gif.n_frames):
                gif.seek(i)
                total += gif.info["duration"]
                colors.append(gif.convert("RGB").getpixel((400, 300)))
        self.assertAlmostEqual(total / 1000, 2, delta=0.15)
        self.assertGreater(colors[0][0], 180)
        self.assertGreater(colors[-1][2], 180)

    def test_mp4_copy_and_same_file(self):
        src = self.video(1, (320, 240))
        out = E.export(src, str(self.dir / "copia.mp4"))
        self.assertEqual(Path(out).read_bytes(), Path(src).read_bytes())
        before = Path(src).read_bytes()
        with self.assertRaises(E.ExportError):
            E.export(src, src.upper())
        self.assertEqual(Path(src).read_bytes(), before)

    def test_cancel_keeps_previous_file(self):
        target = self.dir / "v.gif"
        target.write_bytes(b"anterior")
        with self.assertRaises(E.ExportCancelled):
            E.export(self.video(1, (320, 240)), str(target), lambda v: v < 0.5)
        self.assertEqual(target.read_bytes(), b"anterior")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["v.gif", "v.mp4"])

    def test_locked_target(self):
        target = self.dir / "a.jpg"
        with open(target, "wb"):
            with self.assertRaisesRegex(E.ExportError, "abierto"):
                E.export(picture(50, 50), str(target))

    def test_print_page_range(self):
        from PySide6.QtPrintSupport import QPrinter

        from easy_capture.ui.exporting import make_printer
        img = picture(1000, 6000)
        for args, count in (((), 5), ((2, 3), 2)):
            printer = make_printer(img, "prueba")
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(self.dir / "p.pdf"))
            self.assertEqual(E.paint_pages(printer, img, *args), count)
            self.assertEqual(pages(self.dir / "p.pdf"), count)


if __name__ == "__main__":
    unittest.main()
