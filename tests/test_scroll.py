"""Pruebas sin enviar eventos reales al escritorio de Windows."""
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import browser, capture_service, config, scroll_stitch as scroll


class ScrollTests(unittest.TestCase):
    def setUp(self):
        self.cursor = (5, 6)
        self.position = 0
        self.window = 1
        self.header = 0
        self.page = Image.frombytes("RGB", (200, 2017), random.Random(42).randbytes(200 * 2017 * 3))
        self.start = self.enterContext
        self.start(patch.object(scroll, "_find_viewport", return_value=(0, 0, 217, 400)))
        self.start(patch.object(scroll, "_window_scale", return_value=1))
        self.start(patch.object(scroll.time, "sleep"))
        self.start(patch.object(scroll.ctypes.windll.user32, "GetAsyncKeyState", return_value=0))
        self.start(patch.object(scroll.screen_capture, "capture_region", side_effect=self.grab))
        self.start(patch.object(scroll.input_sim, "set_cursor_pos",
                                side_effect=lambda *xy: setattr(self, "cursor", xy)))
        self.wheel = self.start(patch.object(scroll.input_sim, "scroll_wheel", side_effect=self.move))
        self.start(patch.object(scroll.winapi, "get_cursor_pos", side_effect=lambda: self.cursor))
        self.start(patch.object(scroll.winapi, "get_foreground_window", side_effect=lambda: self.window))
        self.start(patch.object(scroll.winapi, "get_window_rect", return_value=(0, 0, 217, 400)))
        self.start(patch.object(scroll.winapi, "get_window_pid", return_value=2))
        self.start(patch.object(scroll.winapi, "get_window_title", return_value="Prueba"))
        self.start(patch.object(scroll.winapi, "window_pid_at_point", return_value=(1, 2)))

    def grab(self, *args):
        frame = self.page.crop((0, self.position, 200, self.position + 400))
        if self.header:
            frame.paste(self.page.crop((0, 0, 200, self.header)))
        return frame

    def move(self, count, guard, **kwargs):
        self.assertTrue(guard())
        self.position = max(0, min(self.position - count * 70, self.page.height - 400))

    def test_chrome(self):
        bw = browser.BrowserWindow(1, 2, browser.BROWSER_TYPES[0], "chrome.exe", "Prueba - Google Chrome")
        with patch.object(browser, "get_browser_window", return_value=bw), \
             patch.object(browser, "read_active_url", return_value="https://example.org"), \
             patch.object(browser, "_debug_port_for_pid", return_value=None):
            result, _ = browser.capture_browser_page(1, 2)
        self.assertEqual((result.method, result.title), ("scroll", "Prueba"))
        self.assertEqual(result.image, self.page)
        self.assertEqual(self.cursor, (5, 6))
        self.assertEqual(self.position, 0)

    def test_scroll_button_forces_wheel_even_in_capture_mode(self):
        bw = browser.BrowserWindow(1, 2, browser.BROWSER_TYPES[0], "chrome.exe", "Prueba")
        with patch.object(capture_service, "resolve_active_target", return_value=(1, 2)), \
             patch.object(browser, "get_browser_window", return_value=bw), \
             patch.object(browser, "read_active_url", return_value=""), \
             patch.object(browser, "_debug_port_for_pid", return_value=9222) as port, \
             patch.object(capture_service, "_finalize") as finalize:
            capture_service.capture_from_request("scroll", config.Settings(), set())
        port.assert_not_called()
        self.assertEqual(finalize.call_args.kwargs["method"], "scroll")
        self.assertEqual(finalize.call_args.args[0], self.page)

    def test_sticky_and_restore(self):
        self.header = 50
        self.position = 420
        self.assertEqual(scroll.capture_full_page_scroll(1, 2).image, self.page)
        self.assertLessEqual(abs(self.position - 420), 35)

    def test_short(self):
        self.page = self.page.crop((0, 0, 200, 400))
        self.assertEqual(scroll.capture_full_page_scroll(1, 2).image, self.page)

    def test_limit(self):
        result = scroll.capture_full_page_scroll(1, 2, max_height=805)
        self.assertTrue(result.truncated)
        self.assertEqual(result.image, self.page.crop((0, 0, 200, 805)))

    def test_cancel(self):
        self.wheel.side_effect = lambda *a, **kw: setattr(self, "window", 3)
        with self.assertRaises(scroll.ScrollStitchError) as error:
            scroll.capture_full_page_scroll(1, 2)
        self.assertEqual(error.exception.code, "focus_lost")
        self.assertEqual(self.wheel.call_count, 1)
        self.assertEqual(self.cursor, (5, 6))

    def test_browser_detection(self):
        for exe in ("firefox.exe", "chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe"):
            with self.subTest(exe=exe), patch("psutil.Process") as process, patch.object(
                browser, "read_active_url", return_value="https://example.org"
            ):
                process.return_value.name.return_value = exe
                process.return_value.cmdline.return_value = []
                result, bw = browser.capture_browser_page(1, 2, force_scroll=True)
                self.assertIn(exe, bw.btype.exes)
                self.assertEqual(result.image, self.page)

    def test_unknown_browser_with_address_bar(self):
        with patch.object(browser, "browser_from_pid", return_value=None), patch.object(
            browser.winapi, "get_class_name", return_value="MozillaWindowClass"
        ), patch.object(browser, "process_exe", return_value="other.exe"), patch.object(
            browser, "read_active_url", return_value="https://example.org"
        ):
            result, bw = browser.capture_browser_page(1, 2)
            self.assertEqual(bw.btype.family, "firefox")
            self.assertEqual(result.image, self.page)

    def test_non_browser_is_ignored(self):
        with patch.object(browser, "browser_from_pid", return_value=None), patch.object(
            browser.winapi, "get_class_name", return_value="Notepad"
        ), self.assertRaises(browser.BrowserError):
            browser.capture_browser_page(1, 2)
        self.wheel.assert_not_called()


class ViewportTests(unittest.TestCase):
    def test_firefox_document(self):
        root = Mock(ControlTypeName="WindowControl")
        root.BoundingRectangle = Mock(left=0, top=0, right=900, bottom=700)
        page = Mock(ControlTypeName="DocumentControl", IsOffscreen=False)
        page.BoundingRectangle = Mock(left=0, top=100, right=900, bottom=700)
        hidden = Mock(ControlTypeName="DocumentControl", IsOffscreen=True)
        hidden.BoundingRectangle = root.BoundingRectangle
        root.GetChildren.return_value = [page, hidden]
        with patch("win32gui.EnumChildWindows"), patch("uiautomation.ControlFromHandle", return_value=root), patch.object(
            scroll.winapi, "virtual_screen_rect", return_value=(0, 0, 1920, 1080)
        ):
            self.assertEqual(scroll._find_viewport(1), (0, 100, 900, 700))
            page.GetChildren.assert_not_called()
