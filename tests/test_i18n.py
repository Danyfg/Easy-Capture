"""Español e inglés: que no falte ningún texto y que se pueda cambiar con la aplicación abierta."""
import ast
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QLineEdit, QWidget

from test_interface import Base

from easy_capture import app as app_module
from easy_capture import config, exporter, framing, i18n, joiner, paths, sensitive
from easy_capture.english import KEYS, TEXTS
from easy_capture.i18n import key_names, set_language, tr
from easy_capture.ui import (
    editor, editor_tools, guide_text, guide_text_en, join_dialog, main_window, mosaic, nav, overlay, preview,
    settings_page, theme,
)
from easy_capture.ui.widgets import format_when

SOURCES = Path(app_module.__file__).parent
NOT_SPANISH = {"Audio", "Video", "Vertical", "Color", "Error"}
FREE = re.compile(r"\{\w+\}")


def sources():
    for path in sorted(SOURCES.rglob("*.py")):
        if path.name != "english.py":
            yield path, ast.parse(path.read_bytes())


def shown_constants():
    """Textos de las constantes de los módulos, que se traducen al enseñarlos."""
    out = {settings_page._KEYS_HELP, editor.PICTURE_FILTER, app_module._USAGE}
    for table in (config.HOTKEY_LABELS, config.KIND_LABELS, config._KIND_PREFIX, exporter.IMAGE_FORMATS,
                  exporter.VIDEO_FORMATS, mosaic.SHORT_LABELS, nav.DELAYS, theme.THEMES, settings_page._EXAMPLES):
        out.update(table.values())
    for table in (framing.BACKGROUNDS, joiner.BACKGROUNDS):
        out.update(name for name, _color in table.values())
    for table in (sensitive.TYPES, editor_tools.TOOLS):
        out.update(text for row in table.values() for text in row)
    out.update(name for _value, name in (*editor_tools.SWATCHES, *editor_tools.FILLS))
    out.update(name for name, _value in (*editor_tools.SIZES, *editor_tools.CROP_RATIOS, *join_dialog.GAPS))
    out.update(row[1] for row in (*main_window.MODES, *settings_page.SECTIONS, *overlay.ACTIONS, *overlay.VIDEO_ACTIONS,
                                  *preview.SCENES.values()))
    for row in editor_tools._RAIL:
        out.update([row] if isinstance(row, str) else [button[4] for button in row])
    return {text for text in out if re.search("[a-záéíóú]{3}", text)} - set(sensitive_samples())


def sensitive_samples():
    """Datos de ejemplo que son iguales en los dos idiomas."""
    return [text for text in settings_page._EXAMPLES.values() if not re.search("[a-záéíóú]{3}", text)]


class TextTests(unittest.TestCase):
    def test_nothing_missing(self):
        missing = shown_constants() - TEXTS.keys()
        for path, tree in sources():
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr"):
                    continue
                self.assertNotIsInstance(node.args[0], ast.JoinedStr, f"{path.name}:{node.lineno}")
                choices = [node.args[0]]
                if isinstance(node.args[0], ast.IfExp):
                    choices = [node.args[0].body, node.args[0].orelse]
                missing.update(c.value for c in choices if isinstance(c, ast.Constant) and c.value and c.value not in TEXTS)
        self.assertEqual(missing, set())

    def test_nothing_left_over(self):
        used = {node.value for _path, tree in sources() for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        self.assertEqual(TEXTS.keys() - used, set())

    def test_nothing_untranslated(self):
        """Un texto con tildes que llega a la pantalla sin pasar por tr."""
        quiet = {"_log", "log", "print", "tr"}
        found = []
        for path, tree in sources():
            if path.name in ("selftest.py", "guide_text.py", "guide_text_en.py", "i18n.py"):
                continue
            parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search("[áéíóúñ¿¡«…]", node.value)):
                    continue
                if isinstance(parents[node], ast.Expr) or node.value in TEXTS or node.value.startswith("Ctrl + "):
                    continue
                above, inside, silent = node, False, False
                while above in parents:
                    above = parents[above]
                    inside = inside or isinstance(above, ast.FunctionDef)
                    silent = silent or isinstance(above, ast.Call) and getattr(above.func, "id", "") in quiet
                if inside and not silent:
                    found.append((path.name, node.lineno, node.value[:60]))
        # devtools_fallback: nombres de menús del navegador; sensitive: lo que se busca en las capturas
        self.assertEqual([f for f in found if f[0] not in ("devtools_fallback.py", "sensitive.py", "video_recorder.py")], [])

    def test_same_gaps(self):
        for spanish, english in TEXTS.items():
            self.assertEqual(sorted(FREE.findall(spanish)), sorted(FREE.findall(english)), spanish)
            self.assertTrue(english.strip() or not spanish.strip(), spanish)
            self.assertNotRegex(english, "[áéíóúñ¿¡«»]", spanish)

    def test_guide_is_the_same(self):
        def shape(topics):
            return [(t.key, t.icon, [([scene for _text, scene in l.steps], l.hotkey, [order for _text, order in l.actions],
                                      len(l.keys), l.all_hotkeys) for l in t.lessons]) for t in topics]

        self.assertEqual(shape(guide_text.TOPICS), shape(guide_text_en.TOPICS))
        for ours, theirs in zip(guide_text.TOPICS, guide_text_en.TOPICS):
            for a, b in zip(ours.lessons, theirs.lessons):
                for (text, _s), (english, _t) in zip(a.steps, b.steps):
                    keys = [KEYS.get(k, k) for combo in re.findall(r"\[\[(.+?)\]\]", text) for k in combo.split("+")]
                    self.assertEqual(sorted(keys), sorted(k for c in re.findall(r"\[\[(.+?)\]\]", english) for k in c.split("+")), text)
                    self.assertNotRegex(english, "[áéíóúñ¿¡«»]")
                    for name in re.findall(r"\*\*(.+?)\*\*", english):  # los botones se llaman como en la ventana
                        self.assertTrue(name.endswith(":") or name in TEXTS.values(), name)
                self.assertEqual([[KEYS.get(k, k) for k in keys.split("+")] for _what, keys in a.keys],
                                 [keys.split("+") for _what, keys in b.keys])

    def test_editor_keys_in_english(self):
        rail = {TEXTS[editor_tools.TOOLS[b[1]][0]]: b[3] for row in editor_tools._RAIL if not isinstance(row, str) for b in row if b[3]}
        lesson = next(l for t in guide_text_en.TOPICS for l in t.lessons if l.title == "Editor tools")
        self.assertEqual(dict(lesson.keys), rail)


class English(Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(set_language, "es")
        set_language("en")

    def assert_english(self, root: QWidget) -> int:
        """Ningún texto en español, ni a la vista ni en los avisos emergentes."""
        same = {k for k, v in TEXTS.items() if k == v} | NOT_SPANISH | set(TEXTS.values())
        seen = 0
        for widget in (root, *root.findChildren(QWidget)):
            texts = [widget.toolTip(), widget.accessibleName(), widget.windowTitle()]
            if isinstance(widget, (QLabel, QAbstractButton)):
                texts.append(widget.text())
            if isinstance(widget, QLineEdit):
                texts.append(widget.placeholderText())
            for text in filter(None, texts):
                seen += 1
                if text == "Español":
                    continue
                self.assertNotRegex(text, "[áéíóúñ¿¡«»]")
                self.assertTrue(text in same or text not in TEXTS, text)
        return seen


class LanguageTests(English):
    def test_setting(self):
        self.assertEqual(config.Settings(language="fr").language, "")
        self.assertEqual(config.Settings(language="en").language, "en")
        with patch.object(i18n, "system_language", return_value="en"):
            self.assertEqual(set_language(""), "en")
        self.assertEqual(set_language("es"), "es")

    def test_words(self):
        self.assertEqual(key_names("Ctrl + Mayús + R"), "Ctrl + Shift + R")
        self.assertEqual(tr("hace {mins} min", mins=3), "3 min ago")
        now = time.time()
        self.assertEqual(format_when(now), "just now")
        self.assertRegex(format_when(now - 3 * 366 * 86400), r"^[A-Z][a-z]{2} \d+, \d{4}$")
        set_language("es")
        self.assertEqual(key_names("Ctrl+Shift+R"), "Ctrl+Mayús+R")
        self.assertEqual(format_when(now), "hace un momento")

    def test_file_names(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(config.build_capture_path(Path(folder), "region").name.startswith("Screenshot_region_"))

    def test_hidden_data(self):
        match = sensitive.Match
        fields = {name: None for name in match.__dataclass_fields__}
        found = [match(**{**fields, "kind": kind}) for kind in ("email", "email", "phone")]
        self.assertEqual(sensitive.summary(found), "2 email addresses and 1 phone number")

    def test_qt_texts(self):
        def cancel():
            return QCoreApplication.translate("QPlatformTheme", "Cancel")

        self.addCleanup(app_module.install_qt_translations, self.qt, "en")
        self.assertTrue(app_module.install_qt_translations(self.qt, "es"))
        self.assertEqual(cancel(), "Cancelar")
        app_module.install_qt_translations(self.qt, "en")
        self.assertEqual(cancel(), "Cancel")

    def test_practice_image(self):
        with Image.open(paths.resource_path("assets", "practica_en.png")) as english, \
                Image.open(paths.resource_path("assets", "practica.png")) as spanish:
            self.assertEqual(english.size, spanish.size)


class WindowTests(English):
    def fits(self, root: QWidget) -> None:
        """Nada cortado con la ventana en su tamaño mínimo. Sin pantalla la letra es otra, más ancha, y no dice nada."""
        if self.qt.platformName() == "offscreen":
            return
        for widget in root.findChildren(QWidget):
            if not widget.isVisible():
                continue
            if isinstance(widget, QLabel) and widget.wordWrap():
                self.assertGreaterEqual(widget.height(), widget.heightForWidth(widget.width()), widget.text())
            elif isinstance(widget, (QLabel, QAbstractButton)) and widget.text() and type(widget).__name__ != "ElidedLabel":
                self.assertGreaterEqual(widget.width() + 1, widget.minimumSizeHint().width(), widget.text())

    def test_every_view(self):
        for code in ("en", "es"):
            set_language(code)
            window, _app = self.window()
            window.resize(window.minimumSize())
            for name in window.cards:
                window._show_scene(name)
                self.qt.processEvents()
                self.fits(window)
            window.show_settings()
            for section in window.sections.rows:
                window.show_section(section)
                self.qt.processEvents()
                self.fits(window)
            for topic in window.topics.rows:
                window.show_guide(topic)
                for box in window.guide.currentWidget().boxes:
                    if not box.is_open:
                        box.head.click()
                    self.qt.processEvents()
                    self.fits(window)
            if code == "en":
                self.assertGreater(self.assert_english(window), 300)

    def test_change_from_settings(self):
        set_language("es")
        window, app = self.window()
        window.show_settings("start")
        page = window.settings_page
        self.assertEqual(page.language_choice.currentData(), "es")
        app.update_settings.assert_not_called()
        page.language_choice.setCurrentIndex(page.language_choice.findData("en"))
        app.update_settings.assert_called_once_with(language="en")

        set_language("en")
        with patch.object(config, "load_history", return_value=[]):
            window.rebuild()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertTrue(window.in_settings)
        self.assertEqual((window.sections.current, window.settings_title.text()), ("start", "Startup and appearance"))
        self.assertEqual(window.settings_page.language_choice.currentData(), "en")
        app.update_settings.assert_called_once()
        self.assert_english(window)
        window.go_home()
        window.set_recording(True)
        self.assertEqual(window.cards["video"].text(), "Stop recording")

    def test_editor(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "a.png")
            Image.new("RGB", (400, 300), "white").save(path)
            with patch.object(config, "load_history", return_value=[]):
                window = editor.EditorWindow(path, config.Settings())
            self.addCleanup(window.close)
            self.assertTrue(window.untouched)
            for tool in editor_tools.TOOLS:
                window.options._show(tool, False)
                self.assert_english(window)
            window.canvas.changed.emit()
            self.assertFalse(window.untouched)


if __name__ == "__main__":
    unittest.main()
