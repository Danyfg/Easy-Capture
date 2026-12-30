"""Busca datos personales en una captura (a partir del texto leído) y los tapa."""
from __future__ import annotations

import difflib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Iterator

from PIL import Image, ImageChops, ImageDraw

from . import ocr
from .i18n import tr
from .ocr import Box, Line, Word

# tipo -> (nombre en Ajustes, singular, plural)
TYPES: dict[str, tuple[str, str, str]] = {
    "email": ("Correos electrónicos", "correo", "correos"),
    "phone": ("Teléfonos", "teléfono", "teléfonos"),
    "bank": ("Tarjetas y cuentas bancarias", "dato bancario", "datos bancarios"),
    "id": ("DNI, pasaporte y Seguridad Social", "documento", "documentos"),
    "secret": ("Contraseñas y claves", "contraseña o clave", "contraseñas o claves"),
    "name": ("Nombres y usuarios", "nombre", "nombres"),
    "address": ("Direcciones", "dato de dirección", "datos de dirección"),
    "birth": ("Fechas de nacimiento", "fecha de nacimiento", "fechas de nacimiento"),
    "ip": ("Direcciones IP", "dirección IP", "direcciones IP"),
}
STYLES = {"redact": "Tapar con color (más seguro)", "pixelate": "Pixelar"}

_IBAN_LENGTH = {"ES": 24, "AD": 24, "PT": 25, "FR": 27, "IT": 27, "DE": 22, "GB": 22, "IE": 22, "NL": 18,
                "BE": 16, "AT": 20, "CH": 21, "LU": 20, "PL": 28, "RO": 24, "MC": 27}
_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"

# El dominio puede llegar sin el punto; el lector también confunde @ con © o ®
_EMAIL = re.compile(r"[\w.+\-]+ ?@ ?[\w\-]+(?: ?\.[\w\-]{2,})*|[\w.+\-]{2,}[©®][\w\-]+(?:\.[\w\-]{2,})+")
# Móviles y fijos de España, con cualquier separación, y números con prefijo internacional
_PHONE = re.compile(r"(?<!\d)[6-9](?:[ .\-]?\d){8}(?!\d)(?!,\d)(?! ?[€$])"
                    r"|(?<![\d+])(?:\+|00) ?[1-9](?:[ .()\-]{0,2}\d){7,14}(?!\d)")
_CARD = re.compile(r"(?<!\d)\d(?:[ \-]?\d){12,18}(?!\d)")
_CARD_GROUPS = re.compile(r"\d{4}([ \-])\d{4}\1\d{4}\1\d{4}")
_IBAN = re.compile(rf"(?<![A-Z])({'|'.join(_IBAN_LENGTH)}) ?\d\d")
_DNI = re.compile(r"(?<![\w.])(\d{2}\.?\d{3}\.?\d{3})([ \-]{0,2})([A-HJ-NP-TV-Z])(?!\w)")
_NIE = re.compile(r"(?<!\w)(?:NIE ?)?[XYZ][ \-]?\d{7}[ \-]?[A-HJ-NP-TV-Z](?!\w)")
_IP = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"
                 r"|(?<![\d.])(?:192\.168|10\.\d{1,3})\.\d{1,3}(?![\d.])")  # el lector pierde algún punto
_LABELLED = re.compile(r"(?i)(?<![^\W_])(?:contrase[ñn]as?|claves?|password|passwd|passphrase|pwd|pass|pin|token|"
                       r"api[ _\-]?key|secret(?:o|[ _\-]?key)?)(?: \w+){0,3} *[:=] *"
                       # El lector puede partir la clave: se incluyen los trozos con cifras o símbolos
                       r"(\S+(?: [^\s:=]*[\d#$%!*@&?][^\s:=]*(?!\S))*)")
# Etiquetas de formularios y fichas (sin acentos): el dato va a continuación, a la derecha o debajo.
# Así se encuentra lo que no tiene un formato propio, como un nombre o una contraseña.
_LABELS = {
    "email": "email|e-mail|mail|correo|correo electronico|direccion de correo|email address",
    "phone": "telefono|telefono movil|telefono fijo|movil|tel|tlf|tfno|fax|phone|phone number|mobile",
    "bank": "tarjeta|numero de tarjeta|n tarjeta|caducidad|fecha de caducidad|vencimiento|cvv|cw|cvc|cvv2|iban|bic|swift"
            "|bic swift|cuenta|cuenta bancaria|numero de cuenta|card number|expiry|expiry date|expiration date",
    "id": "doi|dni|nie|nif|cif|dni nie|dni nif|nif nie|numero de documento|documento de identidad|pasaporte|passport"
          "|numero de pasaporte|passport number|seguridad social|numero de seguridad social|nss|naf"
          "|numero de la seguridad social|n seguridad social|ssn|tarjeta sanitaria",
    "secret": "contrasena|clave|clave de acceso|password|passwd|pwd|passphrase|pin|puk|token|api key|secret|secret key",
    "name": "nombre|nombre completo|nombre y apellidos|apellido|apellidos|primer apellido|segundo apellido|titular"
            "|nombre de usuario|usuario|user|username|user name|login|alias|nick|name|full name|first name|last name"
            "|surname|cliente|paciente|destinatario|remitente|contacto|empleado|alumno|propietario|firmado"
            "|a nombre de|customer|client|patient|recipient|sender|contact|employee|student|owner|cardholder",
    "address": "direccion|direccion completa|direccion postal|domicilio|calle|cp|codigo postal|municipio|localidad"
               "|poblacion|ciudad|provincia|address|street|city|zip|zip code|postal code|postcode",
    "birth": "fecha de nacimiento|nacimiento|f nacimiento|fecha nacimiento|lugar de nacimiento|date of birth"
             "|birth date|birthdate|birthday|dob",
}
_LABEL_KIND = {label: kind for kind, labels in _LABELS.items() for label in labels.split("|")}
_JOINED = {label.replace(" ", ""): label for label in _LABEL_KIND}  # el lector parte palabras: «Tel éfono»
# Palabras que también son botones, menús o columnas corrientes: piden más pruebas
_WEAK_LABELS = {"usuario", "user", "name", "mail", "login", "clave", "token", "cuenta", "calle", "tarjeta", "cliente",
                "contacto", "empleado", "alumno", "propietario", "customer", "client", "contact", "employee",
                "student", "owner", "city", "ciudad", "address", "direccion", "secret", "pin", "phone", "nacimiento"}
# Con una de estas columnas, «Nombre» es el de un archivo o un producto, no el de una persona
_THING_COLUMNS = re.compile(r"(?:tamano|size|precio|price|version|fecha de modificacion|date modified|stock"
                            r"|ultima modificacion|last modified|unidades|importe)")
_INLINE = re.compile(r"(?<![\w])(" + "|".join(sorted(_LABEL_KIND, key=len, reverse=True)) + r") *: *")
_KEY = re.compile(r"\b(?:[srp]k[-_][\w\-]{12,}|gh[pousr]_\w{16,}|github_pat_\w{16,}|xox[abpr]-[\w\-]{10,}"
                  r"|AKIA[A-Z0-9]{12,}|AIza[\w\-]{20,}|eyJ[\w\-.]{16,})")
_LONG_TOKEN = re.compile(r"[\w\-]{24,}")


def enabled(skipped: Iterable[str]) -> list[str]:
    return [kind for kind in TYPES if kind not in skipped]


@dataclass
class Match:
    kind: str
    box: Box
    cell: bool = False  # ocupa una casilla entera, no parte de una frase
    unread: bool = False  # sitio donde debería haber un dato, aunque el lector no vio nada


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _luhn(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        n = int(ch) * (1 + i % 2)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _fix_digits(text: str) -> str:
    """Corrige letras que el lector confunde con cifras, solo en palabras que son casi todo números."""
    def fix(m: re.Match) -> str:
        token = m.group()
        if sum(c.isdigit() for c in token) * 2 < len(token):
            return token
        return token.translate(str.maketrans("OoIl|", "00111"))  # ninguna es letra de DNI
    return re.sub(r"[\w|]+", fix, text)


def _plain(text: str) -> str:
    """Sin mayúsculas ni acentos, conservando la longitud."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in text)


def find_in_text(text: str, types: Iterable[str], words: Iterable[str] = ()) -> Iterator[tuple[str, int, int]]:
    """(tipo, inicio, fin) de cada dato encontrado en una línea de texto."""
    types = set(types)
    fixed = _fix_digits(text)
    if "email" in types:
        yield from (("email", *m.span()) for m in _EMAIL.finditer(text))
    if "bank" in types:
        for m in _IBAN.finditer(fixed):
            left, end = _IBAN_LENGTH[m.group(1)], m.start()
            while end < len(fixed) and left:
                if fixed[end].isalnum():
                    left -= 1
                elif fixed[end] not in " -":
                    break
                end += 1
            if len(_digits(fixed[m.start():end])) >= 12:
                yield "bank", m.start(), end
        for m in _CARD.finditer(fixed):
            if _CARD_GROUPS.search(m.group()) or _luhn(_digits(m.group())):
                yield "bank", *m.span()
    if "phone" in types:
        yield from (("phone", *m.span()) for m in _PHONE.finditer(fixed))
    if "id" in types:
        for m in _DNI.finditer(fixed):
            # Separada por un espacio, la letra tiene que cuadrar: podría ser otra palabra
            if m.group(2) in ("", "-") or _DNI_LETTERS[int(_digits(m.group(1))) % 23] == m.group(3):
                yield "id", *m.span()
        yield from (("id", *m.span()) for m in _NIE.finditer(fixed))
    if "secret" in types:
        yield from (("secret", *m.span(1)) for m in _LABELLED.finditer(text))
        yield from (("secret", *m.span()) for m in _KEY.finditer(text))
        for m in _LONG_TOKEN.finditer(text):
            t = m.group()
            if sum(c.isdigit() for c in t) >= 3 and any(c.islower() for c in t) and any(c.isupper() for c in t):
                yield "secret", *m.span()
    if "ip" in types:
        for m in _IP.finditer(fixed):
            if all(int(part) <= 255 for part in m.group().split(".")):
                yield "ip", *m.span()
    plain = _plain(text)
    for word in words:
        parts = [re.escape(p) for p in _plain(word).split()]
        if parts:
            yield from (("word", *m.span()) for m in re.finditer(rf"(?<!\w){' {1,2}'.join(parts)}(?!\w)", plain))


def _rows(lines: list[Line]) -> list[list[Word]]:
    """Une lo que está a la misma altura: «Clave:» y su valor pueden venir como líneas separadas."""
    rows: list[tuple[float, float, list[Word]]] = []
    for line in sorted(lines, key=lambda item: item.box[1]):
        _l, t, _r, b = line.box
        for i, (rt, rb, words) in enumerate(rows):
            if min(b, rb) - max(t, rt) > 0.6 * min(b - t, rb - rt):
                rows[i] = (rt, rb, words + line.words)
                break
        else:
            rows.append((t, b, list(line.words)))
    return [sorted(words, key=lambda w: w.box[0]) for _t, _b, words in rows]


def _glued(a: Box, b: Box) -> bool:
    """¿El lector partió en dos una sola palabra? El hueco es casi nulo."""
    return b[0] - a[2] < 0.2 * min(a[3] - a[1], b[3] - b[1])


def _padded(kind: str, box: Box, cell: bool = False) -> Match:
    pad = 0.18 * (box[3] - box[1]) + 1
    return Match(kind, (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad), cell)


def _segments(row: list[Word]) -> list[Line]:
    """Trozos de una fila separados por huecos anchos: las casillas de un formulario."""
    out: list[Line] = []
    for word in row:
        if out and word.box[0] - out[-1].words[-1].box[2] <= 2.5 * (word.box[3] - word.box[1]):
            out[-1].words.append(word)
        else:
            out.append(Line([word]))
    return out


def _label(segment: Line) -> str:
    """Etiqueta conocida, o "" si el trozo es otra cosa. Tolera algún fallo del lector."""
    text = " ".join(re.sub(r"[^\w\-]+", " ", _plain(segment.text)).split())
    if text in _LABEL_KIND:
        return text
    text = text.replace(" ", "")
    if text in _JOINED:
        return _JOINED[text]
    close = difflib.get_close_matches(text, _JOINED, 1, 0.88) if len(text) >= 7 else []
    return _JOINED[close[0]] if close else ""


def _table_columns(rows: list[list[Line]], top: int) -> dict[int, list[Line]]:
    """Si la fila `top` es la cabecera de una tabla, las celdas que hay bajo cada columna.

    Una ficha con las etiquetas encima también tiene columnas, pero en ella vuelven a salir
    etiquetas cada dos filas; en una tabla solo las hay en la cabecera."""
    header = rows[top]
    if len(header) < 2:
        return {}

    def aligned(row: list[Line]) -> dict[int, Line]:
        found = {}
        for i, head in enumerate(header):
            h = head.box[3] - head.box[1]
            for seg in row:
                if -1.5 * h <= seg.box[0] - head.box[0] <= 5 * h or abs(seg.box[2] - head.box[2]) <= h:
                    found[i] = seg
                    break
        return found

    if any(_label(seg) for row in rows[max(0, top - 2):top] for seg in aligned(row).values()):
        return {}
    columns: dict[int, list[Line]] = {i: [] for i in range(len(header))}
    last, pitch, count = header[0].box[1], 0.0, 0
    for row in rows[top + 1:]:
        cells = aligned(row)
        if any(_label(seg) for seg in cells.values()):
            break
        if not cells:
            continue  # texto de otra parte de la pantalla
        step = row[0].box[1] - last
        if (pitch and step > 1.8 * pitch) or (count == 0 and len(cells) < 2):
            break
        pitch, last, count = max(pitch, step), row[0].box[1], count + 1
        for i, head in enumerate(header):
            if i in cells:
                columns[i].append(cells[i])
            else:  # puede estar vacía o que el lector no la viera: se comprobará en la imagen
                _l, t, _r, b = row[0].box
                columns[i].append(Line([Word("", (head.box[0], t, head.box[0] + 2 * (b - t), b))]))
    return columns if count >= 2 else {}


def _labelled_values(lines: list[Line], types: set[str]) -> tuple[list[tuple[str, Line]], list[tuple[str, Line]]]:
    """(tipo, valor) de cada dato con una etiqueta conocida: los de casillas y los de «Etiqueta: valor»."""
    rows = [_segments(row) for row in _rows(lines)]
    everything = [seg for row in rows for seg in row]
    out: list[tuple[str, Line]] = []
    inline: list[tuple[str, Line]] = []

    def below(box: Box, near: float) -> Line | None:
        h = box[3] - box[1]
        options = [s for s in everything if 0 <= s.box[1] - box[3] + 0.3 * h <= near * h
                   and -1.5 * h <= s.box[0] - box[0] <= 5 * h]
        return min(options, key=lambda s: s.box[1], default=None)

    def beside(row: list[Line], i: int) -> Line | None:
        """Lo que hay a la derecha, si está cerca y no es otra etiqueta."""
        if i + 1 == len(row) or _label(row[i + 1]):
            return None
        a, b = row[i].box, row[i + 1].box
        return row[i + 1] if b[0] - a[2] < 45 * (a[3] - a[1]) else None

    # ¿Esta página pone los datos debajo de la etiqueta o al lado? Lo dicen los casos claros
    stacked = side = 0
    for row in rows:
        for i, seg in enumerate(row):
            if _label(seg) and _label(seg) not in _WEAK_LABELS:
                under, right = below(seg.box, 3.5), beside(row, i)
                under = None if under is not None and _label(under) else under
                stacked += under is not None and right is None
                side += right is not None and under is None

    for top, row in enumerate(rows):
        table = _table_columns(rows, top) if any(_label(seg) for seg in row) else {}
        things = any(_THING_COLUMNS.fullmatch(_plain(seg.text)) for seg in row)
        for i, seg in enumerate(row):
            # «Nombre: Ana» en el mismo trozo, quizá con varias etiquetas seguidas
            plain = _plain(seg.text)
            found = list(_INLINE.finditer(plain))
            for m, following in zip(found, [*found[1:], None]):
                kind, end = _LABEL_KIND[m.group(1)], following.start() if following else len(plain)
                if kind == "name" and "," in plain[m.end():end]:
                    end = plain.index(",", m.end())
                pos, value = 0, []
                for word in seg.words:
                    if pos < end and pos + len(word.text) > m.end():
                        value.append(word)
                    pos += len(word.text) + 1
                # Las contraseñas en una frase tienen su propia regla, más precisa
                if value and kind in types and kind != "secret":
                    inline.append((kind, Line(value)))
            label = _label(seg)
            if not label or _LABEL_KIND[label] not in types:
                continue
            kind = _LABEL_KIND[label]
            if kind == "name" and things:
                continue
            if table:
                out += [(kind, cell) for cell in table[i]]
                continue
            under, right = below(seg.box, 3.5), beside(row, i)
            if under is not None and _label(under):
                under = None
            if label in _WEAK_LABELS and ":" not in seg.text:
                # Sin dos puntos, solo si el resto de la página tiene pinta de formulario
                under, right = under if stacked else None, right if side else None
            if under is not None and right is not None and stacked != side:
                under, right = (under, None) if stacked > side else (None, right)
            if under is not None:
                out.append((kind, under))
                # Una dirección larga puede ocupar varios renglones
                while (more := below(out[-1][1].box, 0.9)) is not None and not _label(more):
                    out.append((kind, more))
            if right is not None:
                out.append((kind, right))
    for row in rows:
        # Las etiquetas muy cortas (CP, CVV) a veces no se leen: se deducen por las casillas de al lado
        if any(s is value for kind, value in out if kind == "address" for s in row):
            out += [("address", s) for s in row if re.fullmatch(r"\d{5}", _fix_digits(s.text))]
        if "bank" in types and any(re.fullmatch(r"\D{0,2}\d\d ?/ ?\d{2,4}", s.text) for s in row):
            if any(s is value for kind, value in out if kind == "bank" for s in row):
                out += [("bank", s) for s in row if re.fullmatch(r"\d{3,4}", _fix_digits(s.text))]
    return out, inline


def find_in_lines(lines: list[Line], types: Iterable[str], words: Iterable[str] = ()) -> list[Match]:
    types, words = list(types), list(words)
    out: list[Match] = []
    known = []
    cells, inline = _labelled_values(lines, set(types))
    for i, (kind, value) in enumerate(cells + inline):
        out.append(_padded(kind, value.box, cell=i < len(cells)))
        out[-1].unread = not value.text
        # Un nombre visto en su casilla se tapa también donde vuelva a salir
        text = value.text.strip(" .,;:")
        if kind == "name" and len(text) >= 4 and re.fullmatch(r"[^\W\d_][^\d:/\\]*", text):
            known.append(text)
    for row in _rows(lines):
        text, spans = "", []
        for i, word in enumerate(row):
            if i:
                gap = word.box[0] - row[i - 1].box[2]
                text += "   " if gap > 2.5 * (word.box[3] - word.box[1]) else " "
            spans.append((len(text), len(text) + len(word.text)))
            text += word.text
        hits = list(find_in_text(text, types, words))
        hits += [("name", a, b) for _kind, a, b in find_in_text(text, (), known)]
        for kind, start, end in hits:
            hit = [i for i, (a, b) in enumerate(spans) if a < end and b > start]
            if not hit:
                continue
            first, last = hit[0], hit[-1]
            while first > 0 and _glued(row[first - 1].box, row[first].box):
                first -= 1
            while last < len(row) - 1 and _glued(row[last].box, row[last + 1].box):
                last += 1
            ls, ts, rs, bs = zip(*(w.box for w in row[first:last + 1]))
            out.append(_padded(kind, (min(ls), min(ts), max(rs), max(bs))))
    return out


def _same_spot(a: Box, b: Box) -> bool:
    """¿Se pisan en la misma línea? Dos renglones pegados siguen separados."""
    height = min(a[3], b[3]) - max(a[1], b[1])
    return min(a[2], b[2]) > max(a[0], b[0]) and height > 0.5 * min(a[3] - a[1], b[3] - b[1])


def _merge(matches: list[Match]) -> list[Match]:
    """Junta en un solo recuadro el mismo dato visto dos veces."""
    out: list[Match] = []
    for m in matches:
        while (other := next((o for o in out if _same_spot(o.box, m.box)), None)) is not None:
            out.remove(other)
            a, b = other.box, m.box
            m = Match(other.kind, (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])),
                      other.cell or m.cell, other.unread and m.unread)
        out.append(m)
    return out


def _blank(image: Image.Image, box: Box) -> bool:
    """¿No hay nada escrito ahí?"""
    left, top, right, bottom = (int(v) for v in box)
    area = image.convert("RGB").crop((max(0, left), max(0, top), min(image.width, right), min(image.height, bottom)))
    return max(high - low for low, high in area.getextrema()) < 45


def _grow_over_ink(image: Image.Image, box: Box) -> Box:
    """Amplía una casilla a los lados mientras haya letras pegadas que el lector no vio."""
    left, top, right, bottom = (int(v) for v in box)
    h = max(4, bottom - top)
    x0, y0 = max(0, left - 12 * h), max(0, top - h // 2)
    area = image.crop((x0, y0, min(image.width, right + 12 * h), min(image.height, bottom + h // 2))).convert("RGB")
    inner = area.crop((max(0, left - x0), top - y0, right - x0, bottom - y0))
    paper = Counter(inner.getdata()).most_common(1)[0][0]
    ink = ImageChops.difference(area, Image.new("RGB", area.size, paper)).convert("L").point(lambda v: 255 * (v > 45))
    a, b, t, u = left - x0, right - x0, top - y0, bottom - y0
    gap = max(3, int(0.6 * h))

    def edge(x1: int, x2: int) -> tuple[int, int] | None:
        """Tinta entre x1 y x2, salvo líneas o bordes, que siguen por encima y por debajo."""
        found = ink.crop((max(0, x1), t, max(0, x2), u)).getbbox() if x2 > max(0, x1) else None
        if found is None:
            return None
        p, q = max(0, x1) + found[0], max(0, x1) + found[2]
        over, under = ink.crop((p, 0, q, max(1, t - 1))), ink.crop((p, min(area.height - 1, u + 1), q, area.height))
        return None if over.getbbox() and under.getbbox() else (p, q)

    while a > 0 and (hit := edge(a - gap, a)) is not None:
        a = hit[0]
    while b < area.width and (hit := edge(b, b + gap)) is not None:
        b = hit[1]
    return min(left, a + x0 - 1), top, max(right, b + x0 + 1), bottom


def find(image: Image.Image, types: Iterable[str], words: Iterable[str] = ()) -> list[Match]:
    """Datos sensibles de la imagen. Se lee a varios tamaños: lo que uno falla, lo suele ver otro."""
    types, words = list(types), list(words)
    if not types and not words:
        return []
    found: list[Match] = []
    readings = [ocr.read_lines(image, scale) for scale in (ocr.SCALE, 1.5)]
    missed: list[Line] = []
    for scale in (3.0, 2.0):
        missed += ocr.read_missed(image, readings[0] + readings[1] + missed, scale)
    for lines in readings:
        found += find_in_lines(lines + missed, types, words)
    out = []
    for m in _merge(found):
        if m.unread and _blank(image, m.box):
            continue
        left, top, right, bottom = _grow_over_ink(image, m.box) if m.cell else m.box
        box = max(0, int(left)), max(0, int(top)), min(image.width, int(right) + 1), min(image.height, int(bottom) + 1)
        if box[2] > box[0] and box[3] > box[1]:
            out.append(Match(m.kind, box))
    return sorted(out, key=lambda m: (m.box[1], m.box[0]))


def cover(image: Image.Image, matches: list[Match], style: str) -> Image.Image:
    """Copia de la imagen con los datos tapados."""
    out = image.convert("RGB")
    draw = ImageDraw.Draw(out)
    for m in matches:
        left, top, right, bottom = m.box
        if style == "pixelate":
            # Bloques casi tan altos como la letra: no se puede adivinar el texto
            patch, block = out.crop(m.box), max(8.0, (bottom - top) * 0.7)
            small = patch.resize((max(1, int(patch.width / block)), max(1, int(patch.height / block))),
                                 Image.Resampling.BOX)
            out.paste(small.resize(patch.size, Image.Resampling.NEAREST), m.box)
        else:
            draw.rectangle((left, top, right - 1, bottom - 1), fill="#111111")
    if image.mode == "RGBA":
        out.putalpha(image.getchannel("A"))  # forma libre: lo de fuera sigue transparente
    return out


def summary(matches: list[Match]) -> str:
    """«2 correos y 1 teléfono»"""
    parts = []
    for kind in (*TYPES, "word"):
        n = sum(m.kind == kind for m in matches)
        if n:
            one, many = TYPES[kind][1:] if kind in TYPES else ("palabra tuya", "palabras tuyas")
            parts.append(f"{n} {tr(one if n == 1 else many)}")
    return tr(" y ").join(filter(None, (", ".join(parts[:-1]), parts[-1]))) if parts else ""
