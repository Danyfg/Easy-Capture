"""Ventana principal, ajustes, tutoriales, mosaico, retardo y temas claro y oscuro."""
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import config, paths, qr, winapi
from easy_capture.ui import theme
from easy_capture.ui.editor_tools import _RAIL, TOOLS
from easy_capture.ui.guide import rich
from easy_capture.ui.guide_text import TOPICS
from easy_capture.ui.main_window import MainWindow
from easy_capture.ui.mosaic import CAPTION, SIDE, arrange
from easy_capture.ui.nav import DELAYS
from easy_capture.ui.preview import SCENES
from easy_capture.ui.settings_page import SettingsPage


def fake_app(**settings):
    """La aplicación, solo con los ajustes."""
    app = Mock(settings=config.Settings(**settings), hotkey_failures={})
    app.try_hotkeys.return_value = {}
    app.update_settings.side_effect = lambda **changes: setattr(app, "settings", replace(app.settings, **changes))
    return app


def contrast(a: str, b: str) -> float:
    def light(name):
        parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in QColor(name).getRgbF()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Base(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        theme.apply(self.qt, "light")
        self.addCleanup(theme.apply, self.qt, "light")
        for name, value in (("is_autostart_enabled", False), ("set_autostart", True)):
            mock = patch.object(winapi, name, return_value=value)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def window(self, **settings):
        app = fake_app(**settings)
        window = MainWindow(app)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.refresh(app.settings)
        window.show()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.hide)
        return window, app


class ThemeTests(Base):
    def test_contrast(self):
        for name, palette in (("claro", theme.LIGHT), ("oscuro", theme.DARK)):
            for back in ("bg", "panel", "sunk"):
                for fore in ("text", "text2"):
                    self.assertGreaterEqual(contrast(palette[fore], palette[back]), 4.5, (name, fore, back))
            self.assertGreaterEqual(contrast(palette["danger"], palette["bg"]), 4.5, name)
        self.assertGreaterEqual(contrast(theme.COLORS["on_accent"], theme.COLORS["accent"]), 7)
        self.assertGreaterEqual(contrast(theme.COLORS["float_text2"], theme.COLORS["float"]), 7)

    def test_change_with_the_window_open(self):
        window, _app = self.window()
        light = window.grab().toImage()
        theme.apply(self.qt, "dark")
        self.assertTrue(theme.is_dark())
        dark = window.grab().toImage()
        x, y = window.width() - 8, window.height() // 2
        self.assertGreater(light.pixelColor(x, y).lightness(), 200)
        self.assertLess(dark.pixelColor(x, y).lightness(), 80)
        theme.apply(self.qt, "light")
        self.assertEqual(window.grab().toImage().pixelColor(x, y), light.pixelColor(x, y))

    def test_system_and_saved_choice(self):
        for system in (True, False):
            with patch.object(theme, "system_is_dark", return_value=system):
                theme.apply(self.qt, "system")
                self.assertEqual(theme.is_dark(), system)
        self.assertEqual(config.Settings().theme, "system")
        self.assertEqual(config.Settings(theme="dark").theme, "dark")
        self.assertEqual(config.Settings(theme="morado").theme, "system")

    def test_quick_button(self):
        window, app = self.window()
        window.btn_theme.click()
        self.assertEqual(app.settings.theme, "dark")


class MainWindowTests(Base):
    def test_delay(self):
        window, app = self.window()
        ruler = window.delay
        for seconds in (1, 3, 5, 10, 0):
            QTest.mouseClick(ruler, Qt.LeftButton, Qt.NoModifier, QPoint(round(ruler._x(seconds)), 10))
            self.assertEqual(app.settings.delay_seconds, seconds)
            self.assertEqual(window.delay_text.text(), DELAYS[seconds])
        for seconds in (1, 3, 5, 10, 10):
            QTest.keyClick(ruler, Qt.Key_Right)
            self.assertEqual(app.settings.delay_seconds, seconds)
        QTest.keyClick(ruler, Qt.Key_Left)
        self.assertEqual(app.settings.delay_seconds, 5)

    def test_switches(self):
        window, app = self.window()
        for toggle, name in ((window.toggle_copy, "copy_to_clipboard"), (window.toggle_sound, "play_sound"),
                             (window.toggle_hide, "hide_auto")):
            before = getattr(app.settings, name)
            self.assertEqual(toggle.isChecked(), before)
            app.save_settings.reset_mock()
            QTest.mouseClick(toggle, Qt.LeftButton)
            self.assertEqual(getattr(app.settings, name), not before)
            app.save_settings.assert_called_once()
        # Es el mismo ajuste que el de la página de datos sensibles
        window.show_settings("sensitive")
        self.assertTrue(window.settings_page.sw_hide_auto.isChecked())
        app.settings.hide_auto = False
        window.refresh(app.settings)
        self.assertFalse(window.toggle_hide.isChecked())

    def test_modes(self):
        window, app = self.window()
        for kind, card in window.cards.items():
            card.click()
        asked = [call.args[0] for call in app.request_capture.call_args_list]
        self.assertIn("region", asked)
        self.assertIn("fullscreen", asked)
        window.btn_freeform.click()
        self.assertEqual(app.request_capture.call_args.args[0], "freeform")
        # El botón de forma libre queda a la derecha del nombre, sin taparlo
        self.assertGreater(window.btn_freeform.x(), window.cards["region"].width() // 2)

    def test_settings_open_in_place(self):
        window, _app = self.window()
        window.show_settings("keys")
        self.assertTrue(window.in_settings)
        self.assertFalse(window.grab().isNull())
        QTest.keyClick(window, Qt.Key_Escape)
        self.assertFalse(window.in_settings)

    def test_recent_and_join(self):
        window, app = self.window()
        with tempfile.TemporaryDirectory() as folder:
            items = []
            for i, size in enumerate(((400, 300), (200, 900), (900, 200))):
                path = os.path.join(folder, f"{i}.png")
                Image.new("RGB", size, "#8899AA").save(path)
                items.append({"path": path, "kind": "region", "label": "Región", "width": size[0], "height": size[1], "created": 1.0})
            window.set_recent(items)
            mosaic = window.recent_scroll
            self.assertEqual(len(mosaic.cards), 3)
            window.start_join(items[1]["path"])
            mosaic.toggle(items[0]["path"])
            self.assertEqual([os.path.basename(p) for p in mosaic.chosen], ["1.png", "0.png"])  # en el orden elegido
            mosaic.toggle(items[1]["path"])
            mosaic.toggle(items[2]["path"])
            window.join_bar.btn_join.click()
            files, options = app.join_files.call_args.args
            self.assertEqual([os.path.basename(p) for p in files], ["0.png", "2.png"])
            self.assertIn("vertical", options)
            window.end_join()
            self.assertFalse(mosaic.joining)
            window.set_recent([])
            self.assertFalse(mosaic.isVisibleTo(window))

    def test_arrange(self):
        for width in (500, 684, 1100, 1900):
            ratios = [1.7, 0.5, 1.3, 1.7, 3.0, 1.0, 0.6, 1.7, 1.7]
            rects = arrange(ratios, width)
            self.assertEqual(len(rects), len(ratios))
            for i, (r, ratio) in enumerate(zip(rects, ratios)):
                self.assertAlmostEqual(r.width() / (r.height() - CAPTION), ratio, delta=0.05)  # sin deformar
                for other in rects[i + 1:]:
                    self.assertFalse(r.intersects(other))
            self.assertLessEqual(max(r.right() for r in rects), width + SIDE + 2)


class GuideTests(Base):
    def test_content(self):
        keys = {topic.key for topic in TOPICS}
        self.assertEqual(len(keys), len(TOPICS))
        for topic in TOPICS:
            for lesson in topic.lessons:
                self.assertTrue(lesson.steps or lesson.keys or lesson.all_hotkeys, lesson.title)
                self.assertTrue(not lesson.hotkey or lesson.hotkey in config.DEFAULT_HOTKEYS, lesson.title)
                for text, scene in lesson.steps:
                    self.assertIn(scene, SCENES, lesson.title)
                    self.assertNotRegex(rich(text), r"\*\*|\[\[|\]\]")

    def test_editor_keys(self):
        """Las teclas de la tabla son las que enseña el propio editor."""
        rail = {TOOLS[button[1]][0]: button[3] for row in _RAIL if not isinstance(row, str) for button in row if button[3]}
        lesson = next(l for t in TOPICS for l in t.lessons if l.title == "Herramientas del editor")
        self.assertEqual(dict(lesson.keys), rail)

    def test_every_topic_opens(self):
        window, _app = self.window()
        QTest.keyClick(window, Qt.Key_F1)
        self.assertTrue(window.in_guide)
        for topic in TOPICS:
            window.topics.rows[topic.key].click()
            self.assertEqual(window.guide_title.text(), topic.name)
            page = window.guide.currentWidget()
            for box in page.boxes:
                if not box.is_open:
                    box.head.click()
                self.assertEqual([b for b in page.boxes if b.is_open], [box])
                for i in range(len(box.lesson.steps)):
                    box.steps.show_step(i)
                    self.assertEqual(window.preview.scene, box.lesson.steps[i][1])
                self.assertFalse(window.grab().isNull())
                for label in box.steps.labels if box.steps else ():  # ningún texto cortado
                    self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()), label.accessibleName())
        QTest.keyClick(window, Qt.Key_Escape)
        self.assertFalse(window.in_guide)

    def test_next_and_steps(self):
        window, _app = self.window()
        window.show_guide()
        steps = window.guide.currentWidget().boxes[0].steps
        with patch("easy_capture.ui.guide.reduced", return_value=False):
            steps.play()
            for i in range(1, len(steps.steps)):
                self.assertTrue(steps._next.isActive())
                steps._advance()
                self.assertEqual(steps.current, i)
        self.assertFalse(steps._next.isActive())  # al llegar al final se queda ahí
        window.guide.currentWidget().btn_next.click()
        self.assertEqual(window.topics.current, TOPICS[1].key)

    def test_buttons(self):
        window, app = self.window()
        orders = {order for t in TOPICS for l in t.lessons for _text, order in l.actions}
        for order in sorted(orders):
            window.show_guide()
            window._guide_action(order)
        asked = [call.args[0] for call in app.request_capture.call_args_list]
        self.assertEqual(sorted(asked), ["color", "freeform", "fullscreen", "region", "scroll", "window"])
        for name in ("toggle_recording", "open_practice", "open_image", "open_folder", "open_clipboard_image", "join_captures"):
            getattr(app, name).assert_called_once()
        self.assertTrue(window.in_settings)  # la última orden abre los ajustes

    def test_configured_hotkeys(self):
        window, app = self.window()
        window.show_guide("capture")
        caps = window.guide.currentWidget().boxes[0].head.caps
        self.assertEqual(caps.accessibleName(), "Ctrl + Alt + R")
        app.settings.hotkeys["region"] = "Ctrl+Shift+9"
        window.refresh(app.settings)
        self.assertEqual(caps.accessibleName(), "Ctrl + Mayús + 9")
        window.refresh(app.settings, {"region": "ocupado"})
        self.assertTrue(caps.isHidden())

    def test_practice_image(self):
        path = paths.resource_path("assets", "practica.png")
        with Image.open(path) as image:
            self.assertEqual(qr.read_codes(image), ["https://example.com/huerto"])


class SettingsTests(Base):
    def page(self, **settings):
        app = fake_app(**settings)
        page = SettingsPage(app)
        self.addCleanup(page.deleteLater)
        page.load()
        return page, app

    def test_loading_changes_nothing(self):
        page, app = self.page(play_sound=False, hide_skip=["bank"], hide_style="pixelate", theme="dark", hide_words=["Ana"])
        app.update_settings.assert_not_called()
        self.set_autostart.assert_not_called()
        self.assertFalse(page.sw_sound.isChecked())
        self.assertTrue(page.hide_switches["ip"].isChecked())
        self.assertFalse(page.hide_switches["bank"].isChecked())
        self.assertEqual((page.theme_choice.currentData(), page.hide_style.currentData()), ("dark", "pixelate"))

    def test_every_change_is_saved(self):
        page, app = self.page(hide_skip=["bank"], hide_words=["Ana López"])
        page.sw_cursor.setChecked(True)
        page.sw_adjust.setChecked(False)
        page.sw_loupe.setChecked(False)
        page.sw_hide_auto.setChecked(True)
        page.hide_switches["ip"].setChecked(False)
        page.hide_style.setCurrentIndex(1)
        page.hide_words_edit.setText("Ana López, , Calle Mayor ")
        page.hide_words_edit.setModified(True)
        page.theme_choice.setCurrentIndex(page.theme_choice.findData("dark"))
        page.commit()  # lo escrito, aunque no se haya pulsado Intro
        s = app.settings
        self.assertEqual((s.include_cursor, s.region_adjust, s.region_loupe), (True, False, False))
        self.assertEqual((s.hide_auto, s.hide_skip, s.hide_words, s.hide_style),
                         (True, ["bank", "ip"], ["Ana López", "Calle Mayor"], "pixelate"))
        self.assertEqual(s.theme, "dark")
        page.sw_startup.setChecked(True)
        self.assertTrue(self.set_autostart.call_args.args[0])

    def test_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            page, app = self.page(output_dir=folder)
            page.folder_edit.setText("sin ruta")
            page._folder_edited()
            self.assertEqual(app.settings.output_dir, folder)
            self.assertIn("ruta completa", page.folder_note.text())
            new = os.path.join(folder, "nueva")
            page.folder_edit.setText(new)
            page._folder_edited()
            self.assertEqual(app.settings.output_dir, new)
            self.assertTrue(os.path.isdir(new))

    def test_hotkeys(self):
        page, app = self.page()
        before = dict(app.settings.hotkeys)
        page._hotkey_picked("region", before["window"])  # repetido
        self.assertEqual(app.settings.hotkeys, before)
        app.try_hotkeys.return_value = {"region": "ocupado"}
        page._hotkey_picked("region", "Ctrl+Alt+9")
        self.assertEqual(app.settings.hotkeys, before)
        self.assertIn("otro programa", page.hotkey_note.text())
        app.try_hotkeys.return_value = {}
        page._hotkey_picked("region", "Ctrl+Alt+9")
        self.assertEqual(app.settings.hotkeys["region"], "Ctrl+Alt+9")


if __name__ == "__main__":
    unittest.main()
