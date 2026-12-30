"""Reconocimiento de texto con el lector que trae Windows. Funciona sin internet.

Hay que llamarlo desde un hilo secundario: puede tardar unos segundos.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .i18n import tr

SCALE = 2.0  # la letra normal de pantalla se lee mucho mejor ampliada
_TILE = 2000  # alto de cada trozo (px de la captura); las páginas largas no caben enteras
_OVERLAP = 160

Box = tuple[float, float, float, float]  # izquierda, arriba, derecha, abajo


class OcrError(Exception):
    """Mensaje pensado para enseñárselo al usuario."""


@dataclass
class Word:
    text: str
    box: Box


@dataclass
class Line:
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def box(self) -> Box:
        ls, ts, rs, bs = zip(*(w.box for w in self.words))
        return min(ls), min(ts), max(rs), max(bs)


def _engine():
    try:
        from winrt.windows.media.ocr import OcrEngine

        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            languages = list(OcrEngine.available_recognizer_languages)
            engine = OcrEngine.try_create_from_language(languages[0]) if languages else None
    except Exception as exc:
        raise OcrError(tr("El lector de texto de Windows no está disponible: {error}", error=exc)) from exc
    if engine is None:
        raise OcrError(tr("Windows no tiene instalado el lector de texto. Añade tu idioma, con sus funciones "
                       "opcionales, en Configuración → Hora e idioma → Idioma."))
    return engine


def _read_tile(engine, image: Image.Image, scale: float) -> list[Line]:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    scale = min(scale, OcrEngine.max_image_dimension / max(image.size))
    # Con un tamaño mínimo: el lector rechaza imágenes diminutas
    size = max(48, int(image.width * scale)), max(48, int(image.height * scale))
    fx, fy = size[0] / image.width, size[1] / image.height
    big = image.resize(size, Image.Resampling.BICUBIC).convert("RGBA")
    writer = DataWriter()
    writer.write_bytes(big.tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, *size)
    result = engine.recognize_async(bitmap).get()
    # Si cree que el texto está inclinado lo endereza, y da las posiciones ya giradas: se deshace el giro
    angle = math.radians(result.text_angle or 0.0)
    cos, sin, cx, cy = math.cos(angle), math.sin(angle), size[0] / 2, size[1] / 2
    lines = []
    for line in result.lines:
        words = []
        for word in line.words:
            r = word.bounding_rect
            dx, dy = r.x + r.width / 2 - cx, r.y + r.height / 2 - cy
            x, y = cx + dx * cos - dy * sin - r.width / 2, cy + dx * sin + dy * cos - r.height / 2
            words.append(Word(word.text, (x / fx, y / fy, (x + r.width) / fx, (y + r.height) / fy)))
        if words:
            lines.append(Line(words))
    return lines


def read_lines(image: Image.Image, scale: float = SCALE) -> list[Line]:
    """Líneas de texto de la imagen, con la posición de cada palabra en píxeles."""
    # En un hilo nuevo: el lector se niega a esperar en los que ya usan COM (Qt, accesibilidad...)
    with ThreadPoolExecutor(1, "EasyCaptureOcrEngine") as pool:
        return pool.submit(_read_lines, image, scale).result()


def _read_lines(image: Image.Image, scale: float) -> list[Line]:
    engine = _engine()
    image = image.convert("RGB")
    out: list[Line] = []
    top = 0
    try:
        while True:
            bottom = min(image.height, top + _TILE)
            last = bottom == image.height
            # Los trozos se solapan; cada línea se queda en el trozo donde está su centro
            low = top + _OVERLAP / 2 if top else float("-inf")
            high = float("inf") if last else bottom - _OVERLAP / 2
            for line in _read_tile(engine, image.crop((0, top, image.width, bottom)), scale):
                words = [Word(w.text, (w.box[0], w.box[1] + top, w.box[2], w.box[3] + top)) for w in line.words]
                line = Line(words)
                _l, t, _r, b = line.box
                if low <= (t + b) / 2 < high:
                    out.append(line)
            if last:
                return out
            top = bottom - _OVERLAP
    except Exception as exc:
        raise OcrError(tr("No se pudo leer el texto de la imagen: {error}", error=exc)) from exc


def read_missed(image: Image.Image, seen: list[Line], scale: float = 3.0) -> list[Line]:
    """El lector se salta líneas sueltas: se borra lo ya leído (`seen`) y se lee lo que queda."""
    rest = image.convert("RGB")
    draw = ImageDraw.Draw(rest)
    for word in (w for line in seen for w in line.words):
        left, top, right, bottom = word.box
        pad = 0.2 * (bottom - top) + 1
        box = (max(0, int(left - pad)), max(0, int(top - pad)),
               min(rest.width, int(right + pad)), min(rest.height, int(bottom + pad)))
        if box[2] > box[0] and box[3] > box[1]:
            area = rest.crop(box)
            paper = max(area.getcolors(area.width * area.height))[1]
            draw.rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=paper)
    return read_lines(rest, scale)


def read_text(image: Image.Image) -> str:
    return "\n".join(line.text for line in read_lines(image))
