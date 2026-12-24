"""Lector de códigos QR y cuentagotas."""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import zxingcpp
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import app as app_module
from easy_capture import config, qr, winapi
from easy_capture.screen_capture import DesktopShot
from easy_capture.ui import reading
from easy_capture.ui.color_picker import ColorOverlay, color_texts
from easy_capture.ui.editor import EditorWindow
from easy_capture.ui.toast import ToastManager


def code(text, scale=4, kind=zxingcpp.BarcodeFormat.QRCode):
    made = memoryview(zxingcpp.create_barcode(text, kind).to_image(scale=scale))
    return Image.frombytes("L", (made.shape[1], made.shape[0]), bytes(made))


def screen(*codes, size=(1600, 900), bg="#F4F6FB"):
    im = Image.new("RGB", size, bg)
    for x, y, piece in codes:
        im.paste(piece, (x, y))
    return im


class QrTests(unittest.TestCase):
    def test_reads(self):
        text = "https://ejemplo.com/menú?mesa=4&año=2026"
        self.assertEqual(qr.read_codes(screen((900, 300, code(text)))), [text])
        for scale in (1, 2, 9):
            with self.subTest(scale=scale):
                self.assertEqual(qr.read_codes(screen((300, 100, code(text, scale)))), [text])

    def test_difficult(self):
        plain = code("hola", 5)
        inverted = plain.point(lambda v: 255 - v)
        self.assertEqual(qr.read_codes(screen((50, 60, inverted), bg="#000000")), ["hola"])
        turned = plain.convert("RGB").rotate(20, expand=True, fillcolor="#F4F6FB")
        self.assertEqual(qr.read_codes(screen((400, 300, turned))), ["hola"])
        clear = Image.new("RGBA", (400, 400), (255, 255, 255, 0))
        clear.paste(plain.convert("RGBA"), (90, 90))
        self.assertEqual(qr.read_codes(clear), ["hola"])
        tall = screen((700, 14000, code("abajo")), size=(1400, 15000))
        self.assertEqual(qr.read_codes(tall), ["abajo"])

    def test_several_in_order(self):
        im = screen((1000, 500, code("dos")), (100, 40, code("uno")), (100, 500, code("uno")))
        self.assertEqual(qr.read_codes(im), ["uno", "dos"])

    def test_nothing(self):
        self.assertEqual(qr.read_codes(screen()), [])
        barcode = code("5901234123457", 3, zxingcpp.BarcodeFormat.EAN13)
        self.assertEqual(qr.read_codes(screen((100, 100, barcode))), [])

    def test_links(self):
        self.assertEqual(qr.web_link("www.ejemplo.com/a"), "https://www.ejemplo.com/a")
        self.assertEqual(qr.web_link(" HTTP://ejemplo.com "), "HTTP://ejemplo.com")
        for text in ("hola", "file:///C:/Windows/system32/calc.exe", "javascript:alert(1)", "WIFI:S:casa;P:clave;;",
                     "ms-settings:", "https://", "https://a.com\\@b.com", "http://[mal", "https://a.com b"):
            with self.subTest(text=text):
                self.assertEqual(qr.web_link(text), "")
        self.assertEqual(qr.site("https://banco.es@malo.example:80/x"), "malo.example")
        self.assertTrue(qr.site("https://bаnco.es").startswith("xn--"))  # la «а» es cirílica

    def test_dialog(self):
        qt = QApplication.instance() or QApplication([])
        dlg = reading.QrDialog(["https://ejemplo.com/a", "clave del wifi"])
        self.addCleanup(dlg.deleteLater)
        with patch.object(reading.QDesktopServices, "openUrl") as opened:
            dlg.copy_buttons[1].click()
            self.assertEqual(qt.clipboard().text(), "clave del wifi")
            opened.assert_not_called()
            self.assertEqual(len(dlg.open_buttons), 1)
            dlg.open_buttons[0].click()
            self.assertEqual(opened.call_args.args[0].toString(), "https://ejemplo.com/a")

    def test_editor_button(self):
        qt = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "a.png")
            screen((200, 200, code("desde el editor"))).save(path)
            ed = EditorWindow(path, config.Settings(output_dir=folder))
            self.addCleanup(ed.deleteLater)
            with patch("easy_capture.ui.editor.QrDialog") as dialog:
                ed.btn_qr.click()
                self.assertFalse(ed.btn_qr.isEnabled())
                end = time.time() + 20
                while not ed.btn_qr.isEnabled() and time.time() < end:
                    qt.processEvents()
                    time.sleep(0.01)
            self.assertEqual(dialog.call_args.args[0], ["desde el editor"])


class ColorTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        self.monitor = m = winapi.monitor_at_point(0, 0)
        im = Image.new("RGB", (m.width, m.height), "#102030")
        im.putpixel((400, 300), (171, 205, 239))
        im.putpixel((401, 300), (1, 2, 3))
        self.shot = DesktopShot(im, m.left, m.top, m.width, m.height)

    def overlay(self):
        ov = ColorOverlay(self.shot, self.monitor)
        ov.setAttribute(Qt.WA_DontShowOnScreen)
        got = []
        ov.selected.connect(lambda rect, _pts: got.append(rect))
        ov.cancelled.connect(lambda: got.append(None))
        self.addCleanup(ov.deleteLater)
        return ov, got

    def mouse(self, ov, kind, px, py, button=Qt.NoButton):
        pos = QPointF((px + 0.5) / ov._rx, (py + 0.5) / ov._ry)
        self.qt.sendEvent(ov, QMouseEvent(kind, pos, pos, button, button, Qt.NoModifier))

    def test_exact_pixel(self):
        ov, got = self.overlay()
        self.mouse(ov, QEvent.MouseMove, 400, 300)
        self.assertEqual(color_texts(ov.color()), ("#ABCDEF", "rgb(171, 205, 239)"))
        QTest.keyClick(ov, Qt.Key_Right)
        self.assertEqual(ov.color().name(), "#010203")
        # El clic respeta lo afinado con las flechas
        self.mouse(ov, QEvent.MouseButtonPress, 400, 300, Qt.LeftButton)
        self.mouse(ov, QEvent.MouseButtonRelease, 400, 300, Qt.LeftButton)
        x, y = self.monitor.left + 401, self.monitor.top + 300
        self.assertEqual(got, [(x, y, x + 1, y + 1)])

    def test_edges_and_cancel(self):
        ov, got = self.overlay()
        last = self.monitor.width - 1, self.monitor.height - 1
        for corner in ((0, 0), last, (last[0], 0), (0, last[1])):
            self.mouse(ov, QEvent.MouseMove, *corner)
            QTest.keyClick(ov, Qt.Key_Left, Qt.ShiftModifier)
            self.assertEqual(ov.color().name(), "#102030")
            self.assertFalse(ov.grab().isNull())
        QTest.keyClick(ov, Qt.Key_Escape)
        self.assertEqual(got, [None])

    def test_app_copies(self):
        app = MagicMock()
        app.qapp = self.qt
        app._copy_color = lambda text: app_module.EasyCaptureApp._copy_color(app, text)
        app.toasts = ToastManager()
        app_module.EasyCaptureApp._pick_color(app)
        done = app.region_selector.start.call_args.args[0]
        self.assertIs(app.region_selector.start.call_args.kwargs["overlay"], ColorOverlay)
        x, y = self.monitor.left + 400, self.monitor.top + 300
        done((self.shot, (x, y, x + 1, y + 1), None))
        self.assertEqual(self.qt.clipboard().text(), "#ABCDEF")
        app._restore_main.assert_called_once()
        app.toasts.toast._actions.itemAt(1).widget().click()
        self.qt.processEvents()
        self.assertEqual(self.qt.clipboard().text(), "rgb(171, 205, 239)")
        app.toasts.dismiss()


if __name__ == "__main__":
    unittest.main()
