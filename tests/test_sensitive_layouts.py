"""La ocultación tiene que servir para cualquier pantalla, no para un diseño concreto.

Cada caso es una pantalla distinta con datos inventados. `S("texto")` marca lo que hay que
tapar; el resto tiene que quedar a la vista.
"""
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import sensitive

TYPES = sensitive.enabled(["ip"])


class S(str):
    """Texto sensible."""


class Either(str):
    """Da igual si se tapa: es la etiqueta pegada a un dato."""


def columns(xs, *rows, step=34, top=20):
    """Filas de casillas colocadas en las columnas `xs`."""
    return [(x, top + i * step, cell) for i, row in enumerate(rows) for x, cell in zip(xs, row) if cell]


def flow(*lines, step=34, x=20, top=20):
    """Líneas de texto corrido; cada una es una lista de trozos."""
    return [(x, top + i * step, line) for i, line in enumerate(lines)]


# nombre: (elementos, tipo de letra, tamaño, fondo, color)
SCREENS = {
    "tabla de contactos": (columns(
        (20, 260, 560, 760),
        ("Nombre", "Email", "Teléfono", "Estado"),
        (S("Carla Benito"), S("carla.benito@correo.es"), S("611 222 333"), "Activo"),
        (S("Hugo Santana"), S("hsantana@tienda.com"), S("622333444"), "Pendiente"),
        (S("Noa Villar"), S("noa@villar.net"), S("633-444-555"), "Activo"),
    ), "arial.ttf", 15, "#FFFFFF", "#333333"),
    "datos con etiqueta a la izquierda": (columns(
        (20, 260),
        ("Titular", S("Hugo Santana Ruiz")),
        ("NIF", S("55667788Z")),
        ("Domicilio", S("Avenida del Puerto 45, 3B")),
        ("Localidad", S("Gandia")),
        ("Producto", "Seguro de hogar"),
        ("Contraseña", S("perroverde")),
    ), "segoeui.ttf", 16, "#1E1E1E", "#E6E6E6"),
    "perfil en inglés": (columns(
        (30, 420),
        ("First name", "Last name"),
        (S("Olivia"), S("Bennett")),
        ("Date of birth", "Phone number"),
        (S("07/19/1988"), S("+44 7700 900123")),
        ("Address", "Postcode"),
        (S("22 Baker Street"), S("NW1 6XE")),
        ("Plan", "Language"),
        ("Premium", "English"),
        step=28,
    ), "calibri.ttf", 17, "#F4F6FA", "#30343F"),
    "factura": (flow(
        ["Factura 2026-0147"],
        ["Cliente: ", S("Nerea Campos Gil")],
        ["Dirección: ", S("Calle Olmo 8, 28004 Madrid")],
        ["Fecha: 14/11/2026"],
        ["Total: 1.482,30 €"],
        ["IBAN: ", S("ES79 2100 0813 6101 2345 6789")],
    ), "times.ttf", 18, "#FFFFFF", "#000000"),
    "conversación": (flow(
        ["Te paso el contacto del fontanero"],
        ["Su número es ", S("644 55 66 77"), " y contesta por la tarde"],
        ["Escríbele a ", S("fontaneria.lopez@gmail.com"), " si no lo coge"],
        ["Quedamos el martes a las 18:30 en el portal 12"],
    ), "segoeui.ttf", 15, "#0B141A", "#E9EDEF"),
    "configuración de un programa": (flow(
        ["DB_HOST=localhost"],
        [Either("DB_PASSWORD="), S("t0rtuga-Azul")],
        ["PORT=5432"],
        ["api_key: ", S("sk-live-8Hf72kLmQp39ZxTr41")],
        ["debug: true"],
    ), "consola.ttf", 16, "#1E1E1E", "#D4D4D4"),
    "formulario web con dos puntos": (columns(
        (40, 330),
        ("Nombre de usuario:", S("marcos.t")),
        ("Correo electrónico:", S("marcos@example.org")),
        ("Teléfono móvil:", S("+34 677 88 99 00")),
        ("PIN:", S("4821")),
        ("Fecha de nacimiento:", S("2 de mayo de 1979")),
        ("Boletín:", "Suscrito"),
    ), "verdana.ttf", 14, "#FFFFFF", "#111111"),
    "listado de empleados en inglés": (columns(
        (20, 180, 340, 640),
        ("First name", "Last name", "Address", "Role"),
        (S("Emma"), S("Clark"), S("5 Hill Road"), "Manager"),
        (S("Liam"), S("Foster"), S("81 Station Street"), "Designer"),
        (S("Ava"), S("Reed"), S("7 Church Lane"), "Support"),
        (S("Noah"), S("Price"), S("33 Mill Avenue"), "Engineer"),
        step=30,
    ), "tahoma.ttf", 15, "#202225", "#DCDDDE"),
    "ficha de paciente": (columns(
        (30, 330, 620),
        ("Paciente", "Fecha de nacimiento", "Grupo sanguíneo"),
        (S("Irene Lozano"), S("09/02/1964"), "A+"),
        ("Domicilio", "Código postal", "Turno"),
        (S("Plaza Nueva 3"), S("41001"), "Mañana"),
        ("Número de la seguridad social", "Pasaporte", "Seguro"),
        (S("411234567890"), S("PAB123987"), "Privado"),
        step=32,
    ), "trebuc.ttf", 16, "#FFFFFF", "#2B2B2B"),
    # --- pantallas sin nada que ocultar
    "tienda": (columns(
        (20, 380, 560),
        ("Nombre", "Precio", "Unidades"),
        ("Taza azul", "12,50 €", "3"),
        ("Lámpara de mesa", "39,90 €", "1"),
        ("Cojín", "18,00 €", "2"),
    ), "arial.ttf", 16, "#FFFFFF", "#333333"),
    "menú de una aplicación": (columns(
        (20, 180, 340, 500),
        ("Inicio", "Cliente", "Usuario", "Ayuda"),
        ("Bienvenido de nuevo", "", "", ""),
        ("Tienes 3 tareas pendientes", "", "", ""),
        step=44,
    ), "segoeui.ttf", 16, "#FFFFFF", "#333333"),
    "explorador de archivos": (columns(
        (20, 330, 540, 720),
        ("Nombre", "Fecha de modificación", "Tipo", "Tamaño"),
        ("Informes", "12/10/2026 9:41", "Carpeta", ""),
        ("presupuesto.xlsx", "03/11/2026 17:20", "Hoja de cálculo", "48 KB"),
        ("logo-final.png", "21/09/2026 11:02", "Imagen", "312 KB"),
        step=30,
    ), "segoeui.ttf", 14, "#FFFFFF", "#222222"),
    "artículo": (flow(
        ["El usuario medio cambia de contraseña cada dos años"],
        ["En 2026 se vendieron 1.250.000 unidades, un 12,5 % más"],
        ["La dirección del viento cambió en la provincia"],
        ["Capítulo 3: nombre y función de cada pieza"],
    ), "georgia.ttf", 16, "#FFFFFF", "#222222"),
    "código": (flow(
        ["def load(name, timeout=30):"],
        ["    version = 3.12"],
        ["    items = [100200300, 45, 7]"],
        ["    return parse(name.strip())"],
    ), "consola.ttf", 15, "#1E1E1E", "#D4D4D4"),
}


def render(items, font_name, px, bg, fg):
    """Dibuja la pantalla; devuelve la imagen y [(texto, sensible, caja)]."""
    font = ImageFont.truetype(font_name, px)
    im = Image.new("RGB", (900, max(y for _x, y, _c in items) + 60), bg)
    draw, pieces = ImageDraw.Draw(im), []
    for x, y, cell in items:
        for part in cell if isinstance(cell, list) else [cell]:
            draw.text((x, y), part, fg, font)
            if part.strip() and not isinstance(part, Either):
                pieces.append((part, isinstance(part, S), draw.textbbox((x, y), part.rstrip(), font)))
            x += draw.textlength(part, font)
    return im, pieces


def covered(box, boxes):
    """Parte del ancho del texto que queda tapada."""
    left, top, right, bottom = box
    middle = (top + bottom) / 2
    xs = range(int(left), max(int(left) + 1, int(right)))
    return sum(any(a <= x < c and b <= middle < d for a, b, c, d in boxes) for x in xs) / len(xs)


class Layouts(unittest.TestCase):
    def check(self, name, *style):
        items, *usual = SCREENS[name]
        if style:  # la misma pantalla con otra letra y más ancha
            items = [(int(x * 1.45), int(y * 1.15), cell) for x, y, cell in items]
        im, pieces = render(items, *(style or usual))
        boxes = [m.box for m in sensitive.find(im, TYPES)]
        for text, secret, box in pieces:
            part = covered(box, boxes)
            with self.subTest(text=text):
                self.assertTrue(part > 0.97 if secret else part < 0.2, f"{name}: tapado el {part:.0%} de «{text}»")


# Casos en los que el lector de Windows se salta líneas o cree que el texto está inclinado
HARD = [("perfil en inglés", "times.ttf", 14, "#121212", "#CCCCCC"),
        ("perfil en inglés", "calibri.ttf", 12, "#FFFFFF", "#444444"),
        ("configuración de un programa", "times.ttf", 14, "#121212", "#CCCCCC"),
        ("listado de empleados en inglés", "times.ttf", 14, "#121212", "#CCCCCC"),
        ("datos con etiqueta a la izquierda", "arial.ttf", 12, "#FFFFFF", "#444444")]
for _i, _case in enumerate(HARD):
    setattr(Layouts, f"test_dificil_{_i}", lambda self, c=_case: self.check(*c))
for _name in SCREENS:
    setattr(Layouts, "test_" + _name.replace(" ", "_"), lambda self, n=_name: self.check(n))


if __name__ == "__main__":
    unittest.main()
