"""Lector de texto y ocultación de datos sensibles (usa el lector real de Windows)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import capture_service, config, ocr, sensitive
from easy_capture.ui import editor
from easy_capture.ui.settings_dialog import SettingsDialog

ALL = list(sensitive.TYPES)
FAKE = [  # datos inventados
    ("Escribe a juan.perez_92@gmail.com hoy", ["email"]),
    ("Llama al 612 345 678 esta tarde", ["phone"]),
    ("Oficina: +34 912 34 56 78", ["phone"]),
    ("Tarjeta 4539 1488 0343 6467 caduca 12/27", ["bank"]),
    ("IBAN ES91 2100 0418 4502 0005 1332 titular", ["bank"]),
    ("Documento 12345678Z en regla", ["id"]),
    ("Contraseña: Gato#2024x", ["secret"]),
    ("Pedido 20261224-0045 del 24/12/2026", []),
    ("Total 1.250.000,50 € en 365 días", []),
]


def picture(lines, px=16, bg="#FFFFFF", fg="#222222", width=900):
    font = ImageFont.truetype("segoeui.ttf", px)
    im = Image.new("RGB", (width, len(lines) * px * 3 + px), bg)
    draw = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        draw.text((20, px + i * px * 3), line, fg, font)
    return im


class TextRules(unittest.TestCase):
    def kinds(self, text, types=ALL, words=()):
        return sorted({k for k, _a, _b in sensitive.find_in_text(text, types, words)})

    def test_each_kind(self):
        for text, want in FAKE:
            self.assertEqual(self.kinds(text), want, text)
        for text, want in (("NIE X1234567L", ["id"]), ("IP 192.168.1.35 activa", ["ip"]), ("Versión 3.12.2", []),
                           ("clave sk-proj-a8Fj29dKslQ0x7bZ1mN4", ["secret"]), ("password=hunter2!", ["secret"]),
                           ("clave de acceso: hola", ["secret"]), ("Contraseña incorrecta", []),
                           ("Ventas 612.345.678 €", []), ("699112233 / 655-443-322", ["phone"]),
                           ("6l2 345 678", ["phone"]), ("Referencia 1234567812345678", [])):
            self.assertEqual(self.kinds(text), want, text)

    def test_types_and_words(self):
        self.assertEqual(self.kinds("a@b.com y 612345678", ["phone"]), ["phone"])
        self.assertEqual(self.kinds("Firmado: Ana LÓPEZ", [], ["ana lopez"]), ["word"])
        self.assertEqual(self.kinds("Una banana", [], ["ana"]), [])
        self.assertEqual(self.kinds("a@b.com", [], []), [])

    def test_split_password(self):
        text = "clave de acceso: hola 1234 y entra"
        (_kind, start, end), = sensitive.find_in_text(text, ["secret"])
        self.assertEqual(text[start:end], "hola 1234")

    def test_iban_stops_before_next_word(self):
        text = "ES91 2100 0418 4502 0005 1332 DNI"
        spans = [text[a:b] for _kind, a, b in sensitive.find_in_text(text, ["bank"])]
        self.assertEqual(max(spans, key=len), text[:-4])


class RealReader(unittest.TestCase):
    def test_finds_and_covers(self):
        for px, bg, fg in ((12, "#FFFFFF", "#222222"), (13, "#151924", "#DCE3F5"), (18, "#FFFFFF", "#222222")):
            im = picture([t for t, _ in FAKE], px, bg, fg)
            found = sensitive.find(im, ALL)
            self.assertEqual([m.kind for m in found], [k for _t, ks in FAKE for k in ks], (px, bg))
            for style in sensitive.STYLES:
                clean = sensitive.cover(im, found, style)
                text = ocr.read_text(clean)
                for secret in ("perez", "345 678", "34 56", "0343", "0418", "12345678", "Gato"):
                    self.assertNotIn(secret, text, (px, bg, style))
                self.assertIn("Pedido", text)

    def test_long_page_has_no_gaps_or_repeats(self):
        im = picture([f"Renglon {i} del texto" for i in range(1, 121)], width=500)
        self.assertGreater(im.height, 2 * ocr._TILE)
        text = ocr.read_text(im)
        # El lector separa a veces los unos («1 1»): se comparan sin espacios
        self.assertEqual([line.replace(" ", "") for line in text.splitlines()],
                         [f"Renglon{i}deltexto" for i in range(1, 121)])

    def form(self, px, fg="#555555"):
        """Ficha con la etiqueta encima del valor, con datos inventados."""
        rows = [[("DOI", "11223344B"), ("Nombre", "LUCIA"), ("Primer apellido", "FERRANDO"), ("Segundo apellido", "PONS")],
                [("Nombre completo", "LUCIA FERRANDO PONS"), ("Fecha de nacimiento", "03/05/1991"),
                 ("Pasaporte", "XDA554433"), ("Seguridad social", "281234567840")],
                [("Dirección", "CALLE MAYOR, 12"), ("CP", "28013"), ("Municipio", "ALCORCON"), ("Provincia", "MADRID")],
                [("Nombre de usuario", "lucia_91"), ("Contraseña", "kT7mQ2xw"), ("Caducidad", "08/29"), ("CVV", "482")],
                [("BIC(SWIFT)", "CAIXESBBXXX"), ("Estado", "Activo"), ("Idioma", "Castellano"), ("Notas", "Ninguna")]]
        im = Image.new("RGB", (px * 90, len(rows) * px * 5 + px * 2), "white")
        draw, font = ImageDraw.Draw(im), ImageFont.truetype("segoeui.ttf", px)
        values = []
        for r, row in enumerate(rows):
            for c, (label, value) in enumerate(row):
                x, y = px * 2 + c * px * 22, px + r * px * 5
                draw.text((x, y), label, "#8A8FA0", font)
                draw.text((x + px * 0.7, y + px * 2.4), value, fg, font)
                values.append((label, x + px * 1.5, y + px * 3.1))
        return im, values

    def test_form_with_labels_above(self):
        for px in (13, 15, 18):
            im, values = self.form(px)
            boxes = [m.box for m in sensitive.find(im, ALL)]
            for label, x, y in values:
                hidden = any(a <= x <= c and b <= y <= d for a, b, c, d in boxes)
                self.assertEqual(hidden, label not in ("Estado", "Idioma", "Notas"), (px, label))
            self.assertEqual(len(boxes), 17, px)  # ninguna etiqueta tapada
            boxes = [m.box for m in sensitive.find(im, ["secret"])]
            self.assertEqual(len(boxes), 1)

    def test_labels_beside_and_inline(self):
        im = picture(["Nombre: Lucia Ferrando, clienta desde 2019", "Domicilio: Calle Mayor 12",
                      "Hola, Lucia Ferrando", "Nombre del archivo: informe final"], 18)
        found = sensitive.find(im, ALL)
        self.assertEqual([m.kind for m in found], ["name", "address", "name"])
        self.assertLess(found[0].box[2], 300)
        im = Image.new("RGB", (700, 210), "white")
        draw, font = ImageDraw.Draw(im), ImageFont.truetype("segoeui.ttf", 16)
        for i, (a, b) in enumerate((("Apellidos", "Ferrando Pons"), ("Localidad", "Alcorcon"), ("Pasaporte", "XDA554433"),
                                  ("Empresa", "Acme"))):
            draw.text((20, 20 + 45 * i), a, "black", font)
            draw.text((300, 20 + 45 * i), b, "black", font)
        found = sensitive.find(im, ALL)
        self.assertEqual([m.kind for m in found], ["name", "address", "id"])
        self.assertTrue(all(m.box[0] > 280 for m in found))

    def test_label_far_from_value(self):
        im = Image.new("RGB", (900, 80), "white")
        draw, font = ImageDraw.Draw(im), ImageFont.truetype("segoeui.ttf", 16)
        draw.text((20, 30), "Contraseña:", "black", font)
        draw.text((500, 30), "Zx9kLm2Qp", "black", font)
        (match,) = sensitive.find(im, ["secret"])
        self.assertGreater(match.box[0], 480)

    def test_auto_hide_on_capture(self):
        im = picture([FAKE[0][0]])
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "add_history_entry"):
            settings = config.Settings(output_dir=folder, copy_to_clipboard=False)
            plain = capture_service._finalize(im, "region", settings)
            self.assertEqual((plain.hint, plain.warning), ("", ""))
            settings.hide_auto = True
            out = capture_service._finalize(im, "region", settings)
            self.assertIn("1 correo", out.hint)
            with Image.open(out.path) as saved:
                self.assertNotIn("perez", ocr.read_text(saved))
            with patch.object(ocr, "_engine", side_effect=ocr.OcrError("sin lector")):
                failed = capture_service._finalize(im, "region", settings)
            self.assertTrue(failed.ok)
            self.assertIn("No se han ocultado", failed.warning)


class Interface(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])

    def wait(self, cond):
        end = time.time() + 15
        while not cond() and time.time() < end:
            self.qt.processEvents()
            time.sleep(0.01)
        self.assertTrue(cond())

    def test_editor(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "c.png")
            picture([t for t, _ in FAKE]).save(path)
            settings = config.Settings(output_dir=folder, hide_skip=[k for k in ALL if k not in ("email", "phone")], hide_words=["titular"])
            ed = editor.EditorWindow(path, settings)
            ed.setAttribute(Qt.WA_DontShowOnScreen)
            ed.setAttribute(Qt.WA_DeleteOnClose, False)
            self.addCleanup(ed.close)
            ed.show()
            ed.btn_hide.click()
            self.assertFalse(ed.btn_hide.isEnabled())
            self.wait(ed.btn_hide.isEnabled)
            self.assertEqual([a["type"] for a in ed.canvas.annotations], ["redact"] * 4)
            ed.btn_hide.click()  # lo ya tapado no se vuelve a tapar
            self.wait(ed.btn_hide.isEnabled)
            self.assertEqual(len(ed.canvas.annotations), 4)
            with patch.object(editor, "TextDialog") as dialog:
                ed.btn_ocr.click()
                self.wait(ed.btn_ocr.isEnabled)
            text = dialog.call_args.args[0]
            self.assertIn("Pedido", text)
            self.assertNotIn("perez", text)
            ed.canvas.undo()
            self.assertEqual(ed.canvas.annotations, [])
            settings.hide_style = "pixelate"
            ed.btn_hide.click()
            self.wait(ed.btn_hide.isEnabled)
            flat = editor.qimage_to_pil(editor.render_flat(ed.canvas.image, ed.canvas.annotations))
            self.assertNotIn("perez", ocr.read_text(flat))

    def test_settings_round_trip(self):
        start = config.Settings(output_dir=tempfile.gettempdir(), hotkeys_enabled=False, hide_skip=["bank"],
                                hide_words=["Ana López"], hide_style="pixelate")
        dialog = SettingsDialog(start)
        self.assertTrue(dialog.hide_switches["ip"].isChecked())
        self.assertFalse(dialog.hide_switches["bank"].isChecked())
        dialog.sw_hide_auto.setChecked(True)
        dialog.hide_switches["ip"].setChecked(False)
        dialog.hide_words_edit.setText("Ana López, , Calle Mayor ")
        dialog._on_save()
        s = dialog.result_settings()
        self.assertEqual((s.hide_auto, s.hide_skip, s.hide_words, s.hide_style),
                         (True, ["bank", "ip"], ["Ana López", "Calle Mayor"], "pixelate"))


if __name__ == "__main__":
    unittest.main()
