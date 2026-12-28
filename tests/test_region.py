"""Selección de región: ventanas bajo el ratón, ajuste, botones, lupa y puntero."""
import ctypes
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageChops
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import app as app_module, capture_service, config, screen_capture, winapi
from easy_capture.screen_capture import DesktopShot
from easy_capture.ui.overlay import RegionOverlay, RegionSelector, target_chain
from easy_capture.ui.settings_dialog import SettingsDialog

W, H = 1600, 900
WINDOW, PANE, BEHIND = (100, 100, 900, 700), (120, 200, 600, 600), (50, 50, 1500, 850)
LAYERS = [(WINDOW, [PANE]), (BEHIND, [])]


class RegionTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])

    def overlay(self, left=0, top=0, **kw):
        # Pantalla de 1600 × 900 píxeles, sea cual sea la de verdad
        monitor = winapi.MonitorInfo(**{**vars(winapi.primary_monitor()), "left": left, "top": top,
                                        "right": left + W, "bottom": top + H})
        shot = DesktopShot(Image.new("RGB", (W, H), "#4060A0"), left, top, W, H)
        ov = RegionOverlay(shot, monitor, **{"adjust": True, "loupe": True, "layers": LAYERS, **kw})
        ov.setAttribute(Qt.WA_DontShowOnScreen)
        got = []
        ov.selected.connect(lambda rect, pts: got.append((ov.action, rect, pts)))
        ov.cancelled.connect(lambda: got.append(None))
        ov.shape_changed.connect(ov.set_freeform)
        self.addCleanup(ov.deleteLater)
        return ov, got

    def mouse(self, ov, kind, px, py):
        """Ratón sobre un píxel de la captura."""
        pos = QPointF((px + 0.5) / ov._rx, (py + 0.5) / ov._ry)
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        self.qt.sendEvent(ov, QMouseEvent(kind, pos, pos, button, button, Qt.NoModifier))

    def drag(self, ov, *pts):
        self.mouse(ov, QEvent.MouseMove, *pts[0])
        self.mouse(ov, QEvent.MouseButtonPress, *pts[0])
        for pt in pts[1:]:
            self.mouse(ov, QEvent.MouseMove, *pt)
        self.mouse(ov, QEvent.MouseButtonRelease, *pts[-1])
        self.assertFalse(ov.grab().isNull())

    def press(self, ov, action):
        center = next(rect.center() for rect, name, *_ in ov._action_buttons() if name == action)
        self.drag(ov, (int(center.x() * ov._rx), int(center.y() * ov._ry)))

    def wheel(self, ov, delta):
        self.qt.sendEvent(ov, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, delta), Qt.NoButton,
                                          Qt.NoModifier, Qt.NoScrollPhase, False))

    def test_target_chain(self):
        screen = (0, 0, W, H)
        self.assertEqual(target_chain(LAYERS, 300, 300, screen), [PANE, WINDOW, screen])
        self.assertEqual(target_chain(LAYERS, 700, 300, screen), [WINDOW, screen])
        self.assertEqual(target_chain(LAYERS, 1200, 300, screen), [BEHIND, screen])
        self.assertEqual(target_chain(LAYERS, 5, 5, screen), [screen])
        # Una ventana que se sale de la pantalla se recorta
        self.assertEqual(target_chain([((-50, -20, 400, 2000), [])], 5, 5, screen), [(0, 0, 400, H), screen])

    def test_click_picks_highlighted(self):
        for wheel, expected in ((0, PANE), (1, WINDOW), (2, (0, 0, W, H)), (9, (0, 0, W, H)), (-3, PANE)):
            ov, got = self.overlay(adjust=False)
            self.mouse(ov, QEvent.MouseMove, 300, 300)
            for _ in range(abs(wheel)):
                self.wheel(ov, 120 if wheel > 0 else -120)
            self.assertFalse(ov.grab().isNull())
            self.drag(ov, (301, 301))
            self.assertEqual(got, [("save", expected, None)])

    def test_level_is_kept_inside_the_window(self):
        ov, _got = self.overlay()
        self.mouse(ov, QEvent.MouseMove, 300, 300)
        self.wheel(ov, 120)
        self.mouse(ov, QEvent.MouseMove, 700, 300)
        self.mouse(ov, QEvent.MouseMove, 300, 300)
        self.assertEqual(ov._target(), WINDOW)
        self.mouse(ov, QEvent.MouseMove, 1200, 300)
        self.assertEqual(ov._target(), BEHIND)

    def test_drag_includes_both_ends(self):
        ov, got = self.overlay(left=-1600, top=40, adjust=False, layers=[])
        self.drag(ov, (1200, 600), (W - 1, H - 1))
        self.assertEqual(got, [("save", (-400, 640, 0, 940), None)])

    def test_adjust_with_keys(self):
        ov, got = self.overlay()
        self.drag(ov, (400, 300), (499, 399))
        self.assertEqual((ov._sel, got), ((400, 300, 500, 400), []))
        QTest.keyClick(ov, Qt.Key_Right)
        QTest.keyClick(ov, Qt.Key_Up, Qt.ControlModifier)
        self.assertEqual(ov._sel, (401, 290, 501, 390))
        QTest.keyClick(ov, Qt.Key_Down, Qt.ShiftModifier)
        QTest.keyClick(ov, Qt.Key_Left, Qt.ShiftModifier | Qt.ControlModifier)
        self.assertEqual(ov._sel, (401, 290, 491, 391))
        for _ in range(60):
            QTest.keyClick(ov, Qt.Key_Left, Qt.ControlModifier)
        self.assertEqual(ov._sel, (0, 290, 90, 391))  # no se sale ni encoge
        for _ in range(20):
            QTest.keyClick(ov, Qt.Key_Left, Qt.ShiftModifier | Qt.ControlModifier)
        self.assertEqual(ov._sel, (0, 290, 2, 391))
        QTest.keyClick(ov, Qt.Key_Return)
        self.assertEqual(got, [("save", (0, 290, 2, 391), None)])

    def test_adjust_with_mouse(self):
        ov, got = self.overlay()
        self.drag(ov, (400, 300), (799, 599))
        self.drag(ov, (600, 450), (610, 440))
        self.assertEqual(ov._sel, (410, 290, 810, 590))
        self.drag(ov, (809, 589), (829, 609))
        self.assertEqual(ov._sel, (410, 290, 830, 610))
        self.drag(ov, (410, 450), (510, 480))  # solo el lado izquierdo
        self.assertEqual(ov._sel, (510, 290, 830, 610))
        self.drag(ov, (1200, 100), (1299, 199))  # fuera: se empieza otra
        self.assertEqual(ov._sel, (1200, 100, 1300, 200))
        self.assertEqual(got, [])
        QTest.keyClick(ov, Qt.Key_Escape)
        self.assertEqual(got, [None])

    def test_buttons(self):
        for action in ("copy", "save", "edit"):
            ov, got = self.overlay()
            self.drag(ov, (400, 300), (799, 599))
            self.press(ov, action)
            self.assertEqual(got, [(action, (400, 300, 800, 600), None)])
        for key, action in ((Qt.Key_C, "copy"), (Qt.Key_S, "save"), (Qt.Key_E, "edit")):
            ov, got = self.overlay()
            self.drag(ov, (400, 300), (799, 599))
            QTest.keyClick(ov, key, Qt.ControlModifier)
            self.assertEqual(got[0][0], action)
        ov, got = self.overlay()
        self.drag(ov, (400, 300), (799, 599))
        self.press(ov, "cancel")
        self.assertEqual(got, [None])

    def test_buttons_always_on_screen(self):
        ov, _got = self.overlay()
        for box in ((0, 0, W, H), (0, 0, 30, 30), (W - 30, H - 30, W, H), (0, H - 40, W, H), (0, 0, W, H - 5)):
            ov._choose(box)
            for rect, *_ in ov._action_buttons():
                self.assertTrue(ov.rect().toRectF().contains(rect), (box, rect))
            self.assertFalse(ov.grab().isNull())

    def test_full_screen_can_be_redrawn(self):
        ov, _got = self.overlay(layers=[])
        self.drag(ov, (300, 300))
        self.assertEqual(ov._sel, (0, 0, W, H))
        self.drag(ov, (400, 300), (499, 399))
        self.assertEqual(ov._sel, (400, 300, 500, 400))

    def test_video_has_one_button(self):
        ov, got = self.overlay(shapes=False)
        self.drag(ov, (400, 300), (799, 599))
        self.assertEqual([b[1] for b in ov._action_buttons()], ["save", "cancel"])
        QTest.keyClick(ov, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(got, [])
        self.press(ov, "save")
        self.assertEqual(got[0][1], (400, 300, 800, 600))

    def test_freeform_can_be_moved(self):
        ov, got = self.overlay(freeform=True)
        self.drag(ov, (400, 300), (600, 300), (600, 500))
        before, box = list(ov._outline), ov._sel
        QTest.keyClick(ov, Qt.Key_Right, Qt.ControlModifier)
        QTest.keyClick(ov, Qt.Key_Right, Qt.ShiftModifier)  # no cambia de tamaño
        self.assertEqual(ov._sel, (box[0] + 10, box[1], box[2] + 10, box[3]))
        self.press(ov, "edit")
        action, _rect, points = got[0]
        self.assertEqual(action, "edit")
        self.assertAlmostEqual(points[0][0], before[0][0] + 10)

    def test_second_screen(self):
        one, _ = self.overlay()
        two, _ = self.overlay(left=W)
        one.peers = two.peers = [one, two]
        self.drag(one, (400, 300), (499, 399))
        self.drag(two, (10, 10), (59, 59))
        self.assertIsNone(one._sel)
        self.assertEqual(two._sel, (10, 10, 60, 60))

    def test_loupe(self):
        ov, _got = self.overlay()
        with patch.object(ov, "_paint_loupe") as loupe:
            self.mouse(ov, QEvent.MouseMove, 300, 301)
            ov.grab()
            self.assertEqual(loupe.call_args.args[1:3], (300, 301))
            self.assertEqual(loupe.call_args.args[4:], ("#4060A0", "X 300   Y 301"))
            self.drag(ov, (400, 300), (499, 399))
            loupe.reset_mock()
            ov.grab()
            loupe.assert_not_called()  # ya elegida, no estorba
            ov._loupe = False
            ov._drop_selection()
            ov.grab()
            loupe.assert_not_called()

    def test_selector_reports_the_action(self):
        selector, got = RegionSelector(), []
        with patch.object(RegionOverlay, "show"), patch.object(RegionOverlay, "grabKeyboard"), \
                patch.object(screen_capture, "capture_desktop") as desktop:
            m = winapi.primary_monitor()
            desktop.return_value = DesktopShot(Image.new("RGB", (m.width, m.height)), m.left, m.top, m.width, m.height)
            self.assertTrue(selector.start(got.append, adjust=True, loupe=True, cursor=True))
            desktop.assert_called_once_with(cursor=True)
            ov = selector._overlays[0]
            ov._choose((10, 10, 60, 60))
            ov._confirm("copy")
        self.assertEqual(selector.action, "copy")
        self.assertEqual(got[0][1][2] - got[0][1][0], 50)
        self.assertFalse(selector.active)


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.shot = DesktopShot(Image.new("RGB", (300, 200), "red"), 0, 0, 300, 200)

    def capture(self, action, kind="region", ok=True):
        settings = config.Settings(output_dir=self.folder, copy_to_clipboard=False)
        with patch.object(config, "add_history_entry") as history, \
                patch.object(winapi, "set_clipboard_image", return_value=ok) as clip:
            out = capture_service.capture_from_request(
                kind, settings, set(), region=(10, 10, 110, 60), points=[(10, 10), (110, 10), (10, 60)],
                shot=self.shot, action=action)
        return out, history, clip

    def test_copy_leaves_no_file(self):
        for kind in ("region", "freeform"):
            out, history, clip = self.capture("copy", kind)
            self.assertEqual((out.ok, out.action, out.path, out.clip), (True, "copy", "", True))
            self.assertEqual(clip.call_args.args[0].size, (100, 50))
            history.assert_not_called()
        self.assertEqual(list(Path(self.folder).iterdir()), [])
        self.assertEqual(self.capture("copy", ok=False)[0].code, "copy_failed")

    def test_edit_saves(self):
        out, history, clip = self.capture("edit")
        self.assertEqual((out.ok, out.action), (True, "edit"))
        self.assertTrue(Path(out.path).is_file())
        history.assert_called_once()
        clip.assert_not_called()

    def test_app(self):
        for action, opened, toast, info in (("copy", 0, 0, 1), ("edit", 1, 0, 0), ("save", 0, 1, 0)):
            app = Mock(settings=config.Settings(play_sound=False), _main_was_visible=False)
            out, *_ = self.capture(action)
            app_module.EasyCaptureApp._on_capture_finished(app, out)
            self.assertEqual((app.open_editor.call_count, app.toasts.show_capture.call_count,
                              app.toasts.show_info.call_count), (opened, toast, info), action)

    def test_settings(self):
        with patch.object(winapi, "is_autostart_enabled", return_value=False):
            dialog = SettingsDialog(config.Settings(hotkeys_enabled=False))
        self.addCleanup(dialog.deleteLater)
        self.assertFalse(dialog.sw_cursor.isChecked())
        dialog.sw_cursor.setChecked(True)
        dialog.sw_adjust.setChecked(False)
        dialog.sw_loupe.setChecked(False)
        dialog._on_save()
        s = dialog.result_settings()
        self.assertEqual((s.include_cursor, s.region_adjust, s.region_loupe), (True, False, False))


class WindowsTests(unittest.TestCase):
    def test_pointer(self):
        """El puntero solo aparece cuando se pide, y con la punta en su sitio."""
        user32, gdi32 = screen_capture.user32, screen_capture.gdi32
        user32.LoadCursorW.restype = ctypes.c_void_p
        arrow = user32.LoadCursorW(None, ctypes.c_void_p(32512))

        def info(ref):
            ref._obj.flags, ref._obj.hCursor = 1, arrow
            ref._obj.pt.x, ref._obj.pt.y = 60, 50
            return 1

        with patch.object(screen_capture, "user32", Mock(wraps=user32, GetCursorInfo=info)):
            draw = screen_capture.draw_cursor
            seen = []
            with patch.object(screen_capture, "draw_cursor", lambda *a: (seen.append(a[1:]), draw(*a))):
                try:
                    plain = screen_capture.capture_region(0, 0, 200, 200)
                except OSError:
                    self.skipTest("sin acceso a la pantalla")
                self.assertEqual(seen, [])
                pointed = screen_capture.capture_region(0, 0, 200, 200, cursor=True)
            self.assertEqual(seen, [(0, 0)])
            # Sobre un fondo liso, sin depender de lo que haya en pantalla
            with patch.object(gdi32, "BitBlt", return_value=1):
                blank = screen_capture.capture_region(0, 0, 200, 200)
                arrow_only = screen_capture.capture_region(0, 0, 200, 200, cursor=True)
        self.assertEqual((plain.size, pointed.size), ((200, 200), (200, 200)))
        left, top, right, bottom = ImageChops.difference(blank, arrow_only).getbbox()
        self.assertTrue(55 <= left <= 62 and 45 <= top <= 52, (left, top))
        self.assertTrue(right - left < 140 and bottom - top < 140)

    def test_window_layers(self):
        import tkinter

        root = tkinter.Tk()
        self.addCleanup(root.destroy)
        root.geometry("420x300+60+60")
        root.attributes("-topmost", True)
        pane = tkinter.Frame(root, width=200, height=120, bg="red")
        pane.place(x=30, y=40)
        root.update()
        hwnd = winapi.user32.GetAncestor(root.winfo_id(), 2)
        rect = winapi.get_window_rect(hwnd)
        x, y = pane.winfo_rootx(), pane.winfo_rooty()
        layers = winapi.window_layers()
        self.assertIn(rect, [window for window, _panes in layers])
        self.assertEqual(target_chain(layers, x + 20, y + 20, (0, 0, 5000, 5000))[0], (x, y, x + 200, y + 120))
        root.withdraw()
        root.update()
        self.assertNotIn(rect, [window for window, _panes in winapi.window_layers()])


if __name__ == "__main__":
    unittest.main()
