"""Captura de forma libre: selección, recorte y fondo transparente."""
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import capture_service, config, winapi
from easy_capture.screen_capture import DesktopShot
from easy_capture.ui.editor import load_qimage
from easy_capture.ui.overlay import RegionOverlay


class FreeformTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        monitor = winapi.monitor_at_point(0, 0)
        self.shot = DesktopShot(Image.new("RGB", (monitor.width, monitor.height), "#C81E1E"),
                                monitor.left, monitor.top, monitor.width, monitor.height)
        self.monitor = monitor

    def overlay(self, **kw):
        ov = RegionOverlay(self.shot, self.monitor, **kw)
        ov.setAttribute(Qt.WA_DontShowOnScreen)
        got = []
        ov.selected.connect(lambda rect, pts: got.append((rect, pts)))
        ov.shape_changed.connect(ov.set_freeform)
        self.addCleanup(ov.deleteLater)
        return ov, got

    def draw(self, ov, pts):
        def send(kind, pt, button, buttons):
            pos = QPointF(*pt)
            self.qt.sendEvent(ov, QMouseEvent(kind, pos, pos, button, buttons, Qt.NoModifier))
        send(QEvent.MouseButtonPress, pts[0], Qt.LeftButton, Qt.LeftButton)
        for pt in pts[1:]:
            send(QEvent.MouseMove, pt, Qt.NoButton, Qt.LeftButton)
        send(QEvent.MouseButtonRelease, pts[-1], Qt.LeftButton, Qt.NoButton)

    def test_draw_circle(self):
        ov, got = self.overlay(freeform=True)
        circle = [(200 + 80 * math.cos(a / 10), 300 + 80 * math.sin(a / 10)) for a in range(63)]
        self.draw(ov, [(5, 200)])  # un clic suelto no captura ni cierra
        self.assertEqual(got, [])
        self.draw(ov, circle)
        (rect, points), = got
        rx, ry = ov._rx, ov._ry
        self.assertAlmostEqual(rect[0], self.monitor.left + 120 * rx, delta=2)
        self.assertAlmostEqual(rect[3], self.monitor.top + 380 * ry, delta=2)
        self.assertGreater(len(points), 50)

    def test_switch_shape(self):
        ov, got = self.overlay()
        QTest.keyClick(ov, Qt.Key_Space)
        self.assertTrue(ov.freeform)
        rect_button = ov._shape_buttons()[0][0].center()
        self.draw(ov, [(rect_button.x(), rect_button.y())])
        self.assertFalse(ov.freeform)
        self.assertEqual(got, [])
        self.draw(ov, [(100, 200), (300, 400)])
        self.assertIsNone(got[0][1])

    def test_video_region_has_no_shapes(self):
        ov, _got = self.overlay(shapes=False)
        QTest.keyClick(ov, Qt.Key_Space)
        self.assertFalse(ov.freeform)
        self.assertEqual(ov._shape_buttons(), [])

    def test_saved_file(self):
        left, top = self.monitor.left + 50, self.monitor.top + 60
        triangle = [(left, top), (left + 200, top), (left, top + 200)]
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "add_history_entry"):
            settings = config.Settings(output_dir=folder, copy_to_clipboard=False)
            out = capture_service.capture_from_request(
                "freeform", settings, set(), region=(left, top, left + 200, top + 200), points=triangle, shot=self.shot)
            self.assertTrue(out.ok, out.error)
            self.assertTrue(out.filename.startswith("Captura_libre"))
            with Image.open(out.path) as im:
                self.assertEqual((im.mode, im.size), ("RGBA", (200, 200)))
                self.assertEqual(im.getpixel((30, 30)), (200, 30, 30, 255))
                # Fuera no queda rastro de lo que había en pantalla
                self.assertEqual(im.getpixel((180, 180)), (255, 255, 255, 0))
            self.assertEqual(load_qimage(out.path).pixelColor(180, 180).name(), "#ffffff")


if __name__ == "__main__":
    unittest.main()
