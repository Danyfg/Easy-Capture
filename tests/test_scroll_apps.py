"""Scroll en aplicaciones que no son navegadores: ventanas simuladas, sin tocar el ratón real."""
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import browser, capture_service, config, scroll_stitch as scroll

FONT = ImageFont.truetype("segoeui.ttf", 15)
WORDS = "acta banco casa dado enero fecha gasto hoja índice junta lote mesa nota obra plazo queja renta".split()


def document(pages=4, width=560, height=700, blank=(), gap=14, border="#B0B0B0", seed=1, last_line=False):
    """Hojas blancas con texto sobre fondo gris, como en Word o en un lector de PDF."""
    rnd = random.Random(seed)
    im = Image.new("RGB", (width + 80, pages * (height + gap) + gap), "#D0D3D8")
    d = ImageDraw.Draw(im)
    for n in range(pages):
        y = gap + n * (height + gap)
        d.rectangle((40, y, 40 + width, y + height - 1), "white", border)
        if n not in blank:
            for i in range(rnd.randint(12, 26)):
                d.text((90, y + 50 + i * 24), " ".join(rnd.choices(WORDS, k=rnd.randint(3, 9))), "#202020", FONT)
        if last_line and n == pages - 1:
            d.text((90, y + height - 22), "última línea del documento", "#202020", FONT)
    return im


class App:
    """Ventana de 1000 × 720 con menú, miniaturas, documento, barra de desplazamiento y estado."""
    size, view = (1000, 720), (230, 96, 870, 690)

    def __init__(self, doc, position=0, notch=57, sidebar=True):
        self.doc, self.position, self.notch, self.sidebar = doc, position, notch, sidebar
        self.cursor, self.window = (5, 6), 1

    @property
    def last(self):
        return max(0, self.doc.height - (self.view[3] - self.view[1]))

    def draw(self):
        im = Image.new("RGB", self.size, "#F3F3F3")
        d = ImageDraw.Draw(im)
        l, t, r, b = self.view
        d.text((12, 10), "Archivo   Inicio   Insertar   Vista   Ayuda", "black", FONT)
        page = 1 + self.position // 714
        d.text((480, 50), f"Página {page} de 9   {self.position} px", "black", FONT)
        if self.sidebar:
            for i in range(5):
                d.rectangle((40, 110 + i * 110, 110, 200 + i * 110), "white", "blue" if i + 1 == page else "grey")
                d.text((70, 140 + i * 110), str(i + 1), "black", FONT)
        im.paste(self.doc.crop((0, self.position, r - l, self.position + b - t)), (l, t))
        height = b - t
        thumb = max(24, height * height // self.doc.height)
        y = t + (height - thumb) * self.position // max(1, self.last)
        d.rectangle((r + 4, t, r + 16, b), "#E0E0E0")
        d.rectangle((r + 5, y, r + 15, y + thumb), "#909090")
        d.text((12, 696), f"Palabras: 1.204     Línea {self.position // 24}", "black", FONT)
        return im

    def grab(self, left, top, right, bottom):
        return self.draw().crop((left, top, right, bottom))

    def wheel(self, count, guard, **_kw):
        assert guard()
        l, t, r, b = self.view
        if l <= self.cursor[0] < r and t <= self.cursor[1] < b:
            self.position = max(0, min(self.last, self.position - count * self.notch))


class FloatingBars(App):
    """Como Acrobat: barras que asoman sobre el contenido un momento, y a veces no responde a la primera."""
    shown = 0
    turns = 0

    def wheel(self, count, guard, **kw):
        self.turns += 1
        if self.turns % 5 != 0:
            super().wheel(count, guard, **kw)
        self.shown = 9

    def draw(self):
        im = super().draw()
        l, t, r, b = self.view
        d = ImageDraw.Draw(im)
        d.rectangle((r + 1, t, self.size[0], b), "#F3F3F3")
        if self.shown:
            self.shown -= 1
            grey = "#C%dC%dC%d" % ((9 - self.shown,) * 3)  # se va desvaneciendo
            y = t + (b - t - 90) * self.position // max(1, self.last)
            d.rectangle((r - 11, y, r - 3, y + 90), grey)
            d.rectangle((l + 4, b - 11, r - 60, b - 3), grey)
        return im


class AppTests(unittest.TestCase):
    def run_app(self, app):
        api = scroll.winapi
        patches = [
            patch.object(scroll.time, "sleep"),
            patch.object(scroll.ctypes.windll.user32, "GetAsyncKeyState", return_value=0),
            patch.object(scroll.screen_capture, "capture_region", side_effect=app.grab),
            patch.object(scroll.input_sim, "set_cursor_pos", side_effect=lambda *xy: setattr(app, "cursor", xy)),
            patch.object(scroll.input_sim, "scroll_wheel", side_effect=app.wheel),
            patch.object(api, "get_cursor_pos", side_effect=lambda: app.cursor),
            patch.object(api, "get_foreground_window", side_effect=lambda: app.window),
            patch.object(api, "get_window_rect", return_value=(0, 0, *app.size)),
            patch.object(api, "get_window_pid", return_value=2),
            patch.object(api, "get_window_title", return_value="Informe"),
            patch.object(api, "window_pid_at_point", return_value=(1, 2)),
            patch.object(api, "virtual_screen_rect", return_value=(0, 0, 1920, 1080)),
        ]
        for p in patches:
            p.start()
        try:
            return scroll.capture_full_page_scroll(1, 2, any_app=True)
        finally:
            for p in patches:
                p.stop()

    def check(self, app, slack=0):
        """El resultado tiene que ser el documento, salvo márgenes vacíos en los bordes."""
        start = app.position
        out = self.run_app(app).image
        doc = app.doc
        # Arriba y a los lados puede quedar algo de fondo liso de la ventana, o faltar del documento
        ink = (91, 60, 400, 80)
        want = doc.crop(ink)
        spots = [(x, y) for y in range(0, 130) for x in range(0, 140)
                 if out.getpixel((x, y)) == want.getpixel((0, 0)) and out.crop((x, y, x + 309, y + 20)) == want]
        self.assertTrue(spots, "no está el principio")
        dx, dy = spots[0][0] - ink[0], spots[0][1] - ink[1]
        bottom = min(doc.height, out.height - dy)
        text = (80, 20, 560, bottom)
        self.assertEqual(out.crop((80 + dx, 20 + dy, 560 + dx, bottom + dy)).tobytes(), doc.crop(text).tobytes())
        lost = doc.crop((80, bottom, 590, doc.height))
        if lost.height:
            self.assertTrue(all(row[0] == row[1] for row in lost.crop((0, 0, 510, max(1, lost.height - 14 - 2))).getextrema()),
                            f"faltan {lost.height} px con texto")
        self.assertLessEqual(out.width, 660)  # ni miniaturas ni barra de desplazamiento
        self.assertLessEqual(abs(app.position - start), app.notch * 2 + slack)
        return out

    def test_positions_and_speeds(self):
        for notch, position in ((18, 0), (57, 900), (57, 10 ** 6), (100, 1600), (130, 0), (130, 10 ** 6)):
            with self.subTest(notch=notch, position=position):
                app = App(document(), notch=notch)
                app.position = min(app.last, position)
                self.check(app)

    def test_last_line(self):
        self.check(App(document(last_line=True, gap=2)))

    def test_floating_bars(self):
        out = self.check(FloatingBars(document(3), 400), slack=9999)  # si no atiende la rueda, no puede volver
        self.assertLessEqual(out.width, 640 - scroll.SCROLLBAR_CSS)

    def check_blank_page(self, position):
        def written(im, shift=0):
            """Filas con texto, sin contar las repetidas (los huecos)."""
            sigs, _ = scroll._row_sigs(im.crop((80 - shift, 0, 560 - shift, im.height)))
            return [sig for sig in sigs if sig.count(sig[:1]) != len(sig)]

        app = App(document(4, height=1500, blank=(1,)))
        app.position = min(app.last, position)
        out = self.run_app(app).image
        # Los huecos se miden con la rueda: puede variar su alto, pero no falta ni se repite texto
        text = written(app.doc)
        # Puede faltar parte del margen izquierdo, que está vacío
        self.assertTrue(any(written(out, shift) == text for shift in range(60)), "falta o se repite texto")
        self.assertLess(abs(out.height - app.doc.height), 480)

    def test_blank_page(self):
        self.check_blank_page(0)

    def test_blank_page_from_the_end(self):
        self.check_blank_page(10 ** 6)  # a la vista no hay nada escrito

    def test_plain_text(self):
        doc = document(3, border="white")
        doc = Image.eval(doc, lambda v: 255 if v > 0xCF else v)  # editor de texto: todo el fondo blanco
        self.check(App(doc, sidebar=False))

    def test_long_document(self):
        doc = document(20)
        with patch.object(scroll, "DOCUMENT_HEIGHT", 9000):
            result = self.run_app(App(doc, notch=110))
        self.assertTrue(result.truncated)
        self.assertEqual(result.image, doc.crop((0, 0, result.width, 9000)))
        self.assertGreater(result.width, 600)

    def test_panel_under_the_mouse(self):
        app = App(document(), position=0)
        app.size, app.view = (1400, 720), (40, 96, 680, 690)  # el centro de la ventana no se desplaza
        app.sidebar = False
        app.cursor = (300, 300)
        self.check(app)

    def test_nothing_to_scroll(self):
        app = App(document(1, height=400))
        with self.assertRaises(scroll.ScrollStitchError) as error:
            self.run_app(app)
        self.assertEqual(error.exception.code, "no_scroll")
        self.assertEqual(app.cursor, (5, 6))

    def test_cancel(self):
        app = App(document())
        moves = []

        def wheel(count, guard, **_kw):
            moves.append(count)
            app.window = 3
        app.wheel = wheel
        with self.assertRaises(scroll.ScrollStitchError) as error:
            self.run_app(app)
        self.assertEqual((error.exception.code, len(moves)), ("focus_lost", 1))


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(capture_service, "resolve_active_target", return_value=(1, 2)))
        self.enterContext(patch.object(capture_service.winapi, "get_window_title", return_value="Informe - Word"))
        self.finalize = self.enterContext(patch.object(
            capture_service, "_finalize", side_effect=lambda image, kind, *a, **kw: capture_service.CaptureOutcome(
                ok=True, kind=kind, title=kw["title"], method=kw["method"])))

    def test_other_app(self):
        with patch.object(browser, "get_browser_window", return_value=None), patch.object(
                scroll, "capture_full_page_scroll") as capture:
            capture.return_value.truncated = False
            capture.return_value.method = "scroll"
            for kind in ("scroll", "browser_page"):
                out = capture_service.capture_from_request(kind, config.Settings(), set())
                self.assertEqual((out.kind, out.title, out.warning), ("document", "Informe - Word", ""))
        self.assertTrue(capture.call_args.kwargs["any_app"])

    def test_nothing_to_scroll_captures_window(self):
        with patch.object(browser, "get_browser_window", return_value=None), patch.object(
                scroll, "capture_full_page_scroll", side_effect=scroll.ScrollStitchError("x", "no_scroll")), patch.object(
                capture_service.winapi, "get_foreground_window", return_value=1), patch.object(
                capture_service.screen_capture, "capture_desktop"), patch.object(
                capture_service.screen_capture, "capture_window"):
            out = capture_service.capture_from_request("scroll", config.Settings(), set())
        self.assertTrue(out.ok)
        self.assertIn("nada que desplazar", out.warning)

    def test_pdf_in_browser(self):
        for url, title, pdf in (("https://a.es/x.pdf#page=2", "", True), ("", "carta.pdf - Chrome", True),
                                ("https://a.es/pdf", "Convertir a PDF", False)):
            self.assertEqual(browser._is_pdf(url, title), pdf)


if __name__ == "__main__":
    unittest.main()
