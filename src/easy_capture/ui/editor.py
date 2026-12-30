"""Visor y editor de capturas: anotaciones (formas, líneas, textos, foco, imágenes pegadas...)
con color, relleno y grosor; recortar, girar y voltear."""
from __future__ import annotations

import base64
import math
import os
from functools import lru_cache

from PIL import Image, ImageFilter
from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF, QRegion, QTransform,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QColorDialog, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu,
    QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from PySide6.QtWidgets import QSizePolicy

from .. import capture_service, config, edits, framing, ocr, qr, sensitive, winapi
from ..exporter import IMAGE_FORMATS
from . import dialogs, icons
from .frame_dialog import FrameDialog
from .reading import QrDialog, ReadTask, TextDialog
from .theme import COLORS, preferred_font
from .widgets import make_button, make_label, set_prop

ANNOT_COLOR = "#FF3B4E"

# Paleta rápida del editor
SWATCHES: list[tuple[str, str]] = [
    ("#FF3B4E", "Rojo"),
    ("#FF9500", "Naranja"),
    ("#FFD60A", "Amarillo"),
    ("#34C759", "Verde"),
    ("#0A84FF", "Azul"),
    ("#AF52DE", "Morado"),
    ("#FFFFFF", "Blanco"),
    ("#111111", "Negro"),
]

# Grosor / tamaño: (etiqueta, multiplicador)
SIZES: list[tuple[str, float]] = [("Fino", 0.6), ("Medio", 1.0), ("Grueso", 1.7)]

TEXT_TYPES = ("text", "bubble", "textbox")
BOX_TYPES = ("bubble", "textbox")
COVER_TYPES = ("pixelate", "blur", "redact")  # ocultan lo que hay debajo
FILL_TYPES = ("rect", "ellipse")
LINE_TYPES = ("arrow", "line")
PLAIN_TYPES = ("spot", "image")  # sin color ni grosor
SPOT_DIM = QColor(8, 11, 20, 155)  # lo que queda fuera del foco
CROP_RATIOS = (("Libre", None), ("1:1", 1.0), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:9", 16 / 9), ("9:16", 9 / 16))
PICTURE_FILTER = "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff)"

# Relleno de rectángulos y círculos: "" (ninguno), "same", "soft" (deja ver lo de debajo) o un color
FILLS = (("", "Sin relleno"), ("same", "Del mismo color"), ("soft", "Del mismo color, transparente"),
         ("#FFFFFF", "Blanco"), ("#111111", "Negro"))
TEXT_FONT_FAMILY = "Segoe UI"

# Último estilo elegido (se recuerda entre ventanas del editor mientras la app está abierta)
# El marcador recuerda su propio color, para no resaltar en el rojo de las flechas
MARKER_COLOR = "#FFD60A"
MARKER_ALPHA = 105  # 0-255: deja leer lo que hay debajo
_last_style: dict = {
    "color": ANNOT_COLOR, "marker_color": MARKER_COLOR, "redact_color": "#111111", "wmul": 1.0,
    "fill": "", "outside": False,  # outside: ocultar lo de fuera de la zona, no lo de dentro
}
_COLOR_KEYS = {"marker": "marker_color", "redact": "redact_color"}


# --- utilidades de imagen ---------------------------------------------------
def load_qimage(path: str) -> QImage:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    img = reader.read()
    if img.isNull():
        raise OSError(f"No se pudo leer la imagen: {path}")
    return framing.flatten(img)


def qimage_to_pil(qimg: QImage) -> Image.Image:
    if qimg.hasAlphaChannel():
        q = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
        return Image.frombuffer("RGBA", (q.width(), q.height()), bytes(q.constBits()), "raw", "RGBA", q.bytesPerLine(), 1).copy()
    q = qimg.convertToFormat(QImage.Format.Format_RGB888)
    w, h = q.width(), q.height()
    buf = bytes(q.constBits())
    return Image.frombuffer("RGB", (w, h), buf, "raw", "RGB", q.bytesPerLine(), 1).copy()


# --- imágenes pegadas ---------------------------------------------------------
def picture_data(image: QImage) -> str:
    """Imagen como texto, para guardarla junto a las demás anotaciones."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG", 80):
        raise OSError("No se pudo preparar la imagen.")
    return base64.b64encode(data.data()).decode("ascii")


@lru_cache(maxsize=12)
def picture_image(data: str) -> QImage:
    return QImage.fromData(base64.b64decode(data), "PNG").convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


@lru_cache(maxsize=12)
def dimmed_picture(data: str) -> QImage:
    """La imagen pegada, oscurecida como lo que queda fuera del foco; lo transparente sigue igual."""
    out = picture_image(data).copy()
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    p.fillRect(out.rect(), SPOT_DIM)
    p.end()
    return out


def picture_from_mime(mime) -> QImage | None:
    """Imagen que viene del portapapeles o arrastrada: la propia imagen o un archivo."""
    for url in mime.urls() if mime.hasUrls() else ():
        if url.isLocalFile():
            reader = QImageReader(url.toLocalFile())
            reader.setAutoTransform(True)
            image = reader.read()
            if not image.isNull():
                return image
    if mime.hasImage():
        image = QImage(mime.imageData())
        if not image.isNull():
            return image
    return None


def line_width_for(image_size: QSize) -> float:
    return max(3.0, min(10.0, min(image_size.width(), image_size.height()) * 0.004))


def font_px_for(image_size: QSize, wmul: float = 1.0) -> float:
    """Tamaño de letra (en píxeles de la imagen) según el tamaño de la captura."""
    base = max(16.0, min(44.0, min(image_size.width(), image_size.height()) * 0.03))
    return base * (0.5 + 0.5 * wmul)


def resize_factor(old_wmul: float, new_wmul: float) -> float:
    """Cuánto cambia «size» al pasar de un grosor a otro (ver font_px_for)."""
    return (0.5 + 0.5 * new_wmul) / (0.5 + 0.5 * old_wmul)


LONG_STROKE = 120  # puntos a partir de los que un trazo se pinta por tramos
STROKE_PIECE = 50

_pixel_cache: dict[tuple, QImage] = {}


def pixelated(image: QImage, rect: QRect, block: float) -> QImage:
    """Zona de la imagen reducida a bloques de color medio."""
    key = (image.cacheKey(), rect.getRect(), round(block))
    patch = _pixel_cache.get(key)
    if patch is None:
        cols, rows = max(1, int(rect.width() / block)), max(1, int(rect.height() / block))
        small = image.copy(rect).scaled(
            cols, rows, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        patch = small.scaled(
            rect.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
        while len(_pixel_cache) >= 24:
            _pixel_cache.pop(next(iter(_pixel_cache)))
        _pixel_cache[key] = patch
    return patch


def blurred(image: QImage, rect: QRect, size: float) -> QImage:
    """Zona desenfocada. Se reduce antes: es más rápido y borra de verdad el detalle."""
    key = ("blur", image.cacheKey(), rect.getRect(), round(size))
    patch = _pixel_cache.get(key)
    if patch is None:
        k = max(1.0, size / 5)
        small = image.copy(rect).scaled(
            max(1, round(rect.width() / k)), max(1, round(rect.height() / k)),
            Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        soft = qimage_to_pil(small).convert("RGB").filter(ImageFilter.GaussianBlur(size * 0.6 / k))
        patch = QImage(soft.tobytes(), soft.width, soft.height, soft.width * 3, QImage.Format.Format_RGB888).scaled(
            rect.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        while len(_pixel_cache) >= 24:
            _pixel_cache.pop(next(iter(_pixel_cache)))
        _pixel_cache[key] = patch
    return patch


def text_font(px: float) -> QFont:
    f = QFont(TEXT_FONT_FAMILY)
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(QFont.Weight.DemiBold)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def contrast_color(color: QColor) -> QColor:
    lum = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    return QColor("#111111") if lum > 150 else QColor("#FFFFFF")


_BOX_TEXT_FLAGS = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)


def box_geometry(ann: dict) -> tuple[QRectF, QRectF]:
    """Rectángulo exterior e interior (zona de texto) de un bocadillo o caja de texto.

    Si el texto no cabe, la caja crece hacia abajo."""
    size = float(ann.get("size", 20.0))
    pad = size * 0.5
    r = QRectF(QPointF(ann["x1"], ann["y1"]), QPointF(ann["x2"], ann["y2"])).normalized()
    if r.width() < size * 3:
        r.setWidth(size * 3)
    if r.height() < size + 2 * pad:
        r.setHeight(size + 2 * pad)
    inner = r.adjusted(pad, pad, -pad, -pad)
    text = ann.get("text") or ""
    if text:
        fm = QFontMetricsF(text_font(size))
        need = fm.boundingRect(QRectF(0, 0, inner.width(), 1e7), _BOX_TEXT_FLAGS, text).height()
        if need > inner.height():
            extra = need - inner.height()
            r.setBottom(r.bottom() + extra)
            inner.setBottom(inner.bottom() + extra)
    return r, inner


def bubble_path(r: QRectF, size: float) -> QPainterPath:
    """Bocadillo: rectángulo redondeado con una cola hacia abajo a la izquierda
    (un único contorno, sin uniones)."""
    rad = max(0.5, min(size * 0.9, r.height() / 2.0, r.width() / 2.0))
    left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
    bw = r.width()
    tail_h = max(size * 1.3, min(r.height() * 0.5, size * 3.0))
    x0 = left + max(rad, bw * 0.16)
    x1 = max(x0 + 1.0, min(x0 + max(size * 1.1, bw * 0.14), right - rad))
    tip = QPointF(left + max(size * 0.2, bw * 0.06), bottom + tail_h)
    d = 2.0 * rad
    path = QPainterPath(QPointF(left + rad, top))
    path.lineTo(right - rad, top)
    path.arcTo(QRectF(right - d, top, d, d), 90, -90)
    path.lineTo(right, bottom - rad)
    path.arcTo(QRectF(right - d, bottom - d, d, d), 0, -90)
    path.lineTo(x1, bottom)
    path.lineTo(tip)
    path.lineTo(x0, bottom)
    path.lineTo(left + rad, bottom)
    path.arcTo(QRectF(left, bottom - d, d, d), 270, -90)
    path.lineTo(left, top + rad)
    path.arcTo(QRectF(left, top, d, d), 180, -90)
    path.closeSubpath()
    return path


def _text_lines_path(font: QFont, x: float, y: float, text: str) -> QPainterPath:
    fm = QFontMetricsF(font)
    path = QPainterPath()
    for i, line in enumerate(text.split("\n")):
        path.addText(QPointF(x, y + fm.ascent() + i * fm.lineSpacing()), font, line)
    return path


def free_text_rect(ann: dict) -> QRectF:
    font = text_font(float(ann.get("size", 20.0)))
    fm = QFontMetricsF(font)
    lines = (ann.get("text") or " ").split("\n")
    w = max(fm.horizontalAdvance(line) for line in lines)
    return QRectF(ann["x"], ann["y"], max(w, fm.averageCharWidth()), fm.lineSpacing() * len(lines))


def step_radius(ann: dict) -> float:
    return float(ann["size"]) * 0.95


def step_rect(ann: dict) -> QRectF:
    r = step_radius(ann)
    return QRectF(ann["x"] - r, ann["y"] - r, 2 * r, 2 * r)


def paint_step(p: QPainter, ann: dict, color: QColor) -> None:
    """Círculo con un número, para explicar procedimientos paso a paso."""
    r, center = step_radius(ann), QPointF(ann["x"], ann["y"])
    ink = contrast_color(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ink)  # reborde: se distingue sobre cualquier fondo
    p.drawEllipse(center, r, r)
    p.setBrush(color)
    p.drawEllipse(center, r * 0.9, r * 0.9)
    path = QPainterPath()
    path.addText(QPointF(0, 0), text_font(100), str(ann["n"]))
    box = path.boundingRect()
    # El número se ajusta al círculo aunque tenga varias cifras
    scale = min(r * 0.92 / box.height(), r * 1.3 / box.width())
    p.save()
    p.translate(center)
    p.scale(scale, scale)
    p.translate(-box.center())
    p.fillPath(path, ink)
    p.restore()


def ann_rect(ann: dict) -> QRectF:
    return QRectF(QPointF(ann["x1"], ann["y1"]), QPointF(ann["x2"], ann["y2"])).normalized()


def fill_color(ann: dict) -> QColor | None:
    fill = ann.get("fill")
    if not fill:
        return None
    color = QColor(ann["color"] if fill in ("same", "soft") else fill)
    if fill == "soft":
        color.setAlpha(70)
    return color


def kept_region(annotations: list[dict]) -> QRegion:
    """Lo que dejan a la vista las zonas que ocultan lo de fuera; si hay varias, todas se ven."""
    region = QRegion()
    for ann in annotations:
        if ann.get("outside"):
            region += ann_rect(ann).toAlignedRect()
    return region


def cover_region(ann: dict, image: QImage, kept: QRegion) -> QRegion:
    """Píxeles que oculta una anotación. Son enteros: un borde suavizado dejaría entrever lo de debajo."""
    whole = QRegion(image.rect())
    return whole - kept if ann.get("outside") else whole & ann_rect(ann).toAlignedRect()


def stroke_pieces(pts: list[tuple[float, float]]) -> list[QPainterPath]:
    """Un trazo largo en tramos. De una pieza, Qt tarda muchísimo más cuando se cruza consigo mismo.

    Cada tramo repite el último segmento del anterior, para que la unión quede redondeada."""
    pieces = []
    for start in range(0, max(1, len(pts) - 1), STROKE_PIECE):
        part = pts[max(0, start - 1):start + STROKE_PIECE + 1]
        path = QPainterPath(QPointF(*part[0]))
        for x, y in part[1:]:
            path.lineTo(x, y)
        pieces.append(path)
    return pieces


def paint_long_marker(p: QPainter, pts: list[tuple[float, float]], pen: QPen, visible: QRectF) -> None:
    """Marcador por tramos. Se pinta opaco en una capa y la transparencia se aplica al final,
    para que no se acumule donde se cruza. `visible`: parte de la imagen que se ve."""
    m = pen.widthF()
    area = QPolygonF([QPointF(*pt) for pt in pts]).boundingRect().adjusted(-m, -m, m, m) & visible
    if area.isEmpty():
        return
    to_screen = p.transform()
    box = to_screen.mapRect(area).toAlignedRect()
    # Múltiplos de 4: con cualquier escala de Windows (125 %, 150 %…) coincide con píxeles enteros
    box.setTopLeft(QPoint(box.left() // 4 * 4, box.top() // 4 * 4))
    dpr = p.device().devicePixelRatioF()
    layer = QImage(math.ceil(box.width() * dpr), math.ceil(box.height() * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    layer.setDevicePixelRatio(dpr)
    layer.fill(0)
    alpha = pen.color().alphaF()
    solid = QPen(pen)
    solid.setColor(QColor(pen.color().rgb()))
    q = QPainter(layer)
    q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    q.translate(-box.topLeft())
    q.setTransform(to_screen, True)
    q.setPen(solid)
    for path in stroke_pieces(pts):
        q.drawPath(path)
    q.end()
    p.save()
    p.resetTransform()
    p.setOpacity(p.opacity() * alpha)
    p.drawImage(box.topLeft(), layer)
    p.restore()


def paint_annotations(p: QPainter, annotations: list[dict], scale: float, line_w: float, image: QImage,
                      visible: QRectF | None = None) -> None:
    """Pinta todas las anotaciones en su orden, con el foco si lo hay.

    `visible`: al pintar en pantalla, parte de la imagen que se ve; los trazos largos van
    entonces por tramos, mucho más rápido. Sin él (imagen final), de una pieza."""
    spots = [ann_rect(a) for a in annotations if a["type"] == "spot"]
    kept = kept_region(annotations)
    if not spots:
        for ann in annotations:
            paint_annotation(p, ann, scale, line_w, image, kept, visible)
        return
    lit = QPainterPath()
    for r in spots:
        one = QPainterPath()
        one.addRoundedRect(r, line_w * 2, line_w * 2)
        lit = lit.united(one)  # así, donde se cruzan dos focos no se acumula
    shade = QPainterPath()
    shade.addRect(QRectF(image.rect()))
    shade = shade.subtracted(lit)
    p.fillPath(shade, SPOT_DIM)
    # Flechas, formas y textos no se oscurecen; lo tapado y las imágenes pegadas, sí
    for ann in annotations:
        paint_annotation(p, ann, scale, line_w, image, kept, visible)
        if ann["type"] in (*COVER_TYPES, "image"):
            p.save()
            p.setClipPath(shade, Qt.ClipOperation.IntersectClip)
            if ann["type"] == "image":
                p.drawImage(ann_rect(ann), dimmed_picture(ann["png"]))
            else:
                area = QPainterPath()
                area.addRegion(cover_region(ann, image, kept))
                p.fillPath(area, SPOT_DIM)
            p.restore()


def paint_annotation(p: QPainter, ann: dict, scale: float, line_w: float, image: QImage,
                     kept: QRegion | None = None, visible: QRectF | None = None) -> None:
    """Pinta una anotación en coordenadas de imagen (el painter ya está escalado)."""
    color = QColor(ann.get("color", ANNOT_COLOR))
    wmul = float(ann.get("wmul", 1.0))
    line_w = float(ann.get("line_w", line_w))  # fijado al recortar la imagen
    w = max(line_w * wmul, 2.0 / max(scale, 0.01))
    kind = ann.get("type")
    editing = bool(ann.get("_editing"))
    if kind in ("rect", "ellipse"):
        pen = QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        fill = fill_color(ann)
        p.setBrush(Qt.BrushStyle.NoBrush if fill is None else fill)
        r = QRectF(QPointF(ann["x1"], ann["y1"]), QPointF(ann["x2"], ann["y2"])).normalized()
        if kind == "rect":
            p.drawRect(r)
        else:
            p.drawEllipse(r)
    elif kind == "line":
        p.setPen(QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(ann["x1"], ann["y1"]), QPointF(ann["x2"], ann["y2"]))
    elif kind == "image":
        p.drawImage(ann_rect(ann), picture_image(ann["png"]))
    elif kind == "arrow":
        x1, y1, x2, y2 = ann["x1"], ann["y1"], ann["x2"], ann["y2"]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return
        ang = math.atan2(dy, dx)
        head = min(max(w * 4.2, 9.0 / max(scale, 0.01)), length * 0.55)
        bx, by = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
        pen = QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(x1, y1), QPointF(bx, by))
        perp = ang + math.pi / 2.0
        half = head * 0.48
        tip = QPointF(x2, y2)
        left = QPointF(bx + half * math.cos(perp), by + half * math.sin(perp))
        right = QPointF(bx - half * math.cos(perp), by - half * math.sin(perp))
        p.setPen(QPen(color, w * 0.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(color)
        path = QPainterPath(tip)
        path.lineTo(left)
        path.lineTo(right)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "pen":
        pts = ann.get("points") or []
        if not pts:
            return
        pen = QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if len(pts) == 1:
            p.setBrush(color)
            p.drawEllipse(QPointF(pts[0][0], pts[0][1]), w / 2.0, w / 2.0)
            return
        if visible is not None and len(pts) > LONG_STROKE:
            seen = visible.adjusted(-w, -w, w, w)
            for path in stroke_pieces(pts):
                if path.controlPointRect().adjusted(-w, -w, w, w).intersects(seen):
                    p.drawPath(path)
            return
        path = QPainterPath()
        path.moveTo(pts[0][0], pts[0][1])
        for x, y in pts[1:]:
            path.lineTo(x, y)
        p.drawPath(path)
    elif kind == "step":
        paint_step(p, ann, color)
    elif kind in COVER_TYPES:
        region = cover_region(ann, image, kept_region([ann]) if kept is None else kept)
        r = region.boundingRect()
        if r.isEmpty():
            return
        p.save()
        if ann.get("outside"):
            area = QPainterPath()
            area.addRegion(region)
            p.setClipPath(area, Qt.ClipOperation.IntersectClip)
        if ann.get("fixed"):
            p.drawImage(r, image, r)  # ya está incrustado: se repite para tapar lo que haya debajo
        elif kind == "redact":
            p.fillRect(r, color)
        else:
            p.drawImage(r, (blurred if kind == "blur" else pixelated)(image, r, float(ann["size"])))
        p.restore()
    elif kind == "marker":
        pts = ann.get("points") or []
        if not pts:
            return
        w = float(ann["size"])
        color.setAlpha(MARKER_ALPHA)
        if len(pts) == 1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(*pts[0]), w / 2.0, w / 2.0)
            return
        pen = QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin)
        if visible is not None and len(pts) > LONG_STROKE:
            paint_long_marker(p, pts, pen, visible)
            return
        # Un solo trazo: la transparencia no se acumula donde se cruza consigo mismo
        path = QPainterPath(QPointF(*pts[0]))
        for x, y in pts[1:]:
            path.lineTo(x, y)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
    elif kind == "text":
        text = ann.get("text") or ""
        if editing or not text:
            return
        size = float(ann.get("size", 20.0))
        path = _text_lines_path(text_font(size), ann["x"], ann["y"], text)
        halo = QPen(contrast_color(color), max(size * 0.16, 1.0), Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.strokePath(path, halo)
        p.fillPath(path, color)
    elif kind in BOX_TYPES:
        size = float(ann.get("size", 20.0))
        r, inner = box_geometry(ann)
        if kind == "bubble":
            border_w = max(w * 0.8, 1.5 / max(scale, 0.01))
            p.setPen(QPen(color, border_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(QColor("#FFFFFF"))
            p.drawPath(bubble_path(r, size))
            text_color = QColor("#1B1B1F")
        else:
            rad = min(size * 0.35, r.height() / 2.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(r, rad, rad)
            text_color = contrast_color(color)
        text = ann.get("text") or ""
        if text and not editing:
            p.setFont(text_font(size))
            p.setPen(text_color)
            p.drawText(inner, _BOX_TEXT_FLAGS, text)


def text_color_for(ann: dict) -> QColor:
    """Color del texto de una anotación (para el editor de texto en línea)."""
    color = QColor(ann.get("color", ANNOT_COLOR))
    kind = ann.get("type")
    if kind == "bubble":
        return QColor("#1B1B1F")
    if kind == "textbox":
        return contrast_color(color)
    return color


def render_flat(image: QImage, annotations: list[dict]) -> QImage:
    """Imagen final con las anotaciones «quemadas»."""
    out = QImage(image.size(), QImage.Format.Format_RGB888)
    out.fill(QColor("#FFFFFF"))
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.drawImage(0, 0, image)
    lw = line_width_for(image.size())
    paint_annotations(p, annotations, 1.0, lw, image)
    p.end()
    return out


def merge_pictures(image: QImage, annotations: list[dict]) -> tuple[QImage, list[dict]]:
    """Incrusta las imágenes pegadas que se tapan o pixelan: si siguieran aparte, lo ocultado se conservaría."""
    kept = kept_region(annotations)
    hidden = [
        a for i, a in enumerate(annotations) if a["type"] == "image" and any(
            c["type"] in COVER_TYPES and cover_region(c, image, kept).intersects(ann_rect(a).toAlignedRect())
            for c in annotations[i + 1:])
    ]
    if not hidden:
        return image, annotations
    out = image.copy()
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for ann in hidden:
        p.drawImage(ann_rect(ann), picture_image(ann["png"]))
    p.end()
    return out, [a for a in annotations if not any(a is h for h in hidden)]


def fix_covers(image: QImage, annotations: list[dict]) -> tuple[QImage, list[dict]]:
    """Incrusta en la imagen lo pixelado y lo tapado, para poder conservarla sin guardar
    lo que se quiso ocultar. Esas anotaciones ya no se pueden mover ni quitar."""
    image, annotations = merge_pictures(image, annotations)
    if not any(a["type"] in COVER_TYPES and not a.get("fixed") for a in annotations):
        return image, annotations
    out = image.copy()
    p = QPainter(out)
    lw = line_width_for(image.size())
    kept = kept_region(annotations)
    for ann in annotations:
        if ann["type"] in COVER_TYPES and not ann.get("fixed"):
            paint_annotation(p, ann, 1.0, lw, image, kept)
    p.end()
    return out, [{**a, "fixed": True} if a["type"] in COVER_TYPES else a for a in annotations]


# --- editor de texto en línea ------------------------------------------------
class InlineTextEdit(QPlainTextEdit):
    """Campo de texto que aparece sobre el lienzo al escribir una anotación.

    Esc o Ctrl+Intro terminan la edición; también al perder el foco."""

    finished = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContentsMargins(0, 0, 0, 0)
        self.setViewportMargins(0, 0, 0, 0)
        self.document().setDocumentMargin(0)
        self.setTabChangesFocus(True)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Escape:
            event.accept()
            self.finished.emit()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            event.accept()
            self.finished.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        # Abrir un menú o cambiar de ventana no termina la edición
        if event.reason() not in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
            self.finished.emit()


# --- recorte ------------------------------------------------------------------
CROP_GRIP = 9.0  # distancia (px de pantalla) para agarrar un borde de la selección
CROP_CURSORS = {
    "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
    "lt": Qt.CursorShape.SizeFDiagCursor, "rb": Qt.CursorShape.SizeFDiagCursor,
    "rt": Qt.CursorShape.SizeBDiagCursor, "lb": Qt.CursorShape.SizeBDiagCursor,
    "move": Qt.CursorShape.SizeAllCursor,
}


def shift_annotation(ann: dict, dx: float, dy: float) -> dict:
    """Copia de la anotación desplazada (dx, dy) píxeles de imagen."""
    out = dict(ann)
    for key in ("x", "x1", "x2"):
        if key in out:
            out[key] += dx
    for key in ("y", "y1", "y2"):
        if key in out:
            out[key] += dy
    if "points" in out:
        out["points"] = [(x + dx, y + dy) for x, y in out["points"]]
    return out


TURNS = {"right": QTransform().rotate(90), "left": QTransform().rotate(-90),
         "horizontal": QTransform().scale(-1, 1), "vertical": QTransform().scale(1, -1)}


def turn_annotation(ann: dict, turn: str, width: int, height: int) -> dict:
    """Copia de la anotación tras girar o voltear una imagen de ese tamaño. Los textos no se tumban."""
    spot = {"right": lambda x, y: (height - y, x), "left": lambda x, y: (y, width - x),
            "horizontal": lambda x, y: (width - x, y), "vertical": lambda x, y: (x, height - y)}[turn]
    out, kind = dict(ann), ann["type"]
    if "points" in ann:
        out["points"] = [spot(x, y) for x, y in ann["points"]]
    elif kind == "step":
        out["x"], out["y"] = spot(ann["x"], ann["y"])
    elif kind in TEXT_TYPES:
        r = edit_box(ann)
        cx, cy = spot(r.center().x(), r.center().y())
        left, top = cx - r.width() / 2, cy - r.height() / 2
        out.update({"x": left, "y": top} if kind == "text" else
                   {"x1": left, "y1": top, "x2": left + r.width(), "y2": top + r.height()})
    else:
        out["x1"], out["y1"] = spot(ann["x1"], ann["y1"])
        out["x2"], out["y2"] = spot(ann["x2"], ann["y2"])
        if kind == "image":
            out["png"] = picture_data(picture_image(ann["png"]).transformed(TURNS[turn]))
    return out


# --- borrador -----------------------------------------------------------------
ERASER_REACH = 7.0  # margen (px de pantalla) para acertar en líneas finas


def _polyline(ann: dict) -> list[tuple[float, float]]:
    """Contorno de una anotación de línea, como lista de puntos unidos."""
    kind = ann["type"]
    if kind in ("pen", "marker"):
        return ann["points"]
    x1, y1, x2, y2 = ann["x1"], ann["y1"], ann["x2"], ann["y2"]
    if kind in LINE_TYPES:
        return [(x1, y1), (x2, y2)]
    if kind != "ellipse":
        return [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]
    cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) / 2, abs(y2 - y1) / 2
    return [(cx + rx * math.cos(i * math.pi / 32), cy + ry * math.sin(i * math.pi / 32)) for i in range(65)]


def _segment_distance(x: float, y: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / length2)) if length2 else 0.0
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)


def annotation_hit(ann: dict, x: float, y: float, reach: float, line_w: float) -> bool:
    """¿Está el punto sobre la anotación? (coordenadas de imagen)

    Rectángulos y círculos sin relleno, y los focos, solo cuentan por su borde: dentro puede haber otras cosas."""
    if ann.get("fixed"):
        return False
    kind = ann["type"]
    pt = QPointF(x, y)
    if kind == "text":
        return free_text_rect(ann).adjusted(-reach, -reach, reach, reach).contains(pt)
    if kind in BOX_TYPES:
        r, _inner = box_geometry(ann)
        return r.contains(pt) or (kind == "bubble" and bubble_path(r, float(ann["size"])).contains(pt))
    if ann.get("fill"):
        shape = QPainterPath()
        (shape.addRect if kind == "rect" else shape.addEllipse)(ann_rect(ann))
        if shape.contains(pt):
            return True
    if (kind in COVER_TYPES and not ann.get("outside")) or kind == "image":
        return ann_rect(ann).adjusted(-reach, -reach, reach, reach).contains(pt)
    if kind == "step":
        return math.hypot(x - ann["x"], y - ann["y"]) <= step_radius(ann) + reach
    w = float(ann["size"]) if kind == "marker" else float(ann.get("line_w", line_w)) * float(ann.get("wmul", 1.0))
    if kind == "arrow" and math.hypot(x - ann["x2"], y - ann["y2"]) <= w * 3 + reach:
        return True  # punta
    pts = _polyline(ann)
    return any(_segment_distance(x, y, a, b) <= w / 2 + reach for a, b in zip(pts, pts[1:] or pts))


def annotation_bounds(ann: dict, line_w: float) -> QRectF:
    kind = ann["type"]
    if kind == "text":
        return free_text_rect(ann)
    if kind in BOX_TYPES:
        r, _inner = box_geometry(ann)
        return bubble_path(r, float(ann["size"])).boundingRect() if kind == "bubble" else r
    if kind in (*COVER_TYPES, *PLAIN_TYPES):
        return ann_rect(ann)
    if kind == "step":
        return step_rect(ann)
    xs, ys = zip(*_polyline(ann))
    m = float(ann["size"]) / 2 if kind == "marker" else line_w
    return QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys))).adjusted(-m, -m, m, m)


# --- seleccionar y redimensionar -----------------------------------------------
def edit_box(ann: dict) -> QRectF:
    """Caja que se redimensiona al arrastrar los tiradores."""
    kind = ann["type"]
    if kind == "text":
        return free_text_rect(ann)
    if kind == "step":
        return step_rect(ann)
    if kind in BOX_TYPES:
        return box_geometry(ann)[0]
    if "points" in ann:
        xs, ys = zip(*ann["points"])
        return QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))
    return ann_rect(ann)


def handles(ann: dict) -> dict[str, QPointF]:
    """Tiradores de una anotación: nombre de la parte -> posición."""
    if ann["type"] in LINE_TYPES:
        return {"p1": QPointF(ann["x1"], ann["y1"]), "p2": QPointF(ann["x2"], ann["y2"])}
    r = edit_box(ann)
    if ann["type"] in ("text", "step"):
        return {"rb": r.bottomRight()}  # cambia el tamaño de la letra o del círculo
    if "points" in ann and len(ann["points"]) < 2:
        return {}
    cx, cy = r.center().x(), r.center().y()
    out = {"l": QPointF(r.left(), cy), "r": QPointF(r.right(), cy),
           "t": QPointF(cx, r.top()), "b": QPointF(cx, r.bottom()),
           "lt": r.topLeft(), "rt": r.topRight(), "lb": r.bottomLeft(), "rb": r.bottomRight()}
    if "points" in ann and min(r.width(), r.height()) < 2:
        # Trazo recto: solo se puede alargar
        return {k: out[k] for k in (("l", "r") if r.width() >= r.height() else ("t", "b"))}
    return out


def resize_annotation(ann: dict, part: str, dx: float, dy: float) -> dict:
    """Copia de la anotación con el tirador `part` desplazado (dx, dy)."""
    out = dict(ann)
    if part in ("p1", "p2"):
        out["x" + part[1]] += dx
        out["y" + part[1]] += dy
        return out
    r = edit_box(ann)
    if ann["type"] == "text":
        ratio = max((r.width() + dx) / r.width(), (r.height() + dy) / r.height())
        out["size"] = max(8.0, min(400.0, ann["size"] * ratio))
        return out
    if ann["type"] == "step":
        # El centro no se mueve: sigue señalando al mismo sitio
        ratio = (r.width() + 2 * max(dx, dy)) / r.width()
        out["size"] = max(8.0, min(400.0, ann["size"] * ratio))
        return out
    left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
    if "l" in part:
        left = min(left + dx, right - 4)
    if "r" in part:
        right = max(right + dx, left + 4)
    if "t" in part:
        top = min(top + dy, bottom - 4)
    if "b" in part:
        bottom = max(bottom + dy, top + 4)
    if ann["type"] == "image" and len(part) == 2 and r.width() and r.height():
        # Por las esquinas no se deforma
        ratio = max((right - left) / r.width(), (bottom - top) / r.height())
        w, h = r.width() * ratio, r.height() * ratio
        left, right = (right - w, right) if "l" in part else (left, left + w)
        top, bottom = (bottom - h, bottom) if "t" in part else (top, top + h)
    if "points" in ann:
        fx = (right - left) / r.width() if r.width() else 1.0
        fy = (bottom - top) / r.height() if r.height() else 1.0
        out["points"] = [(left + (x - r.left()) * fx, top + (y - r.top()) * fy) for x, y in ann["points"]]
    else:
        out.update(x1=left, y1=top, x2=right, y2=bottom)
    return out


# --- lienzo -----------------------------------------------------------------
class EditorCanvas(QWidget):
    changed = Signal()
    image_replaced = Signal()  # la imagen cambió de tamaño (recorte o deshacer recorte)
    crop_changed = Signal()  # cambió la selección de recorte
    style_changed = Signal()  # cambió la anotación cuyo color y grosor se muestran

    def __init__(self, image: QImage, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("editorCanvas")
        self.image = image
        self.annotations: list[dict] = []
        self.tool: str | None = None
        self.scale = 1.0
        self.offset = QPointF(0, 0)
        self._origin: tuple[float, float] | None = None
        self._draft: dict | None = None
        self._editor: InlineTextEdit | None = None
        self._editing_ann: dict | None = None
        self.crop_sel: QRectF | None = None  # selección pendiente, en píxeles de imagen
        self._crop_drag: tuple[str, float, float, QRectF] | None = None
        self.crop_ratio: float | None = None  # ancho / alto; None: libre
        self._crop_base: QRectF | None = None  # lo elegido a mano, de donde parten las proporciones
        # Estados anteriores: (imagen, anotaciones). Qt y las listas comparten los
        # datos sin cambios, así que cada paso ocupa muy poco.
        self._undo: list[tuple[QImage, list[dict]]] = []
        self._redo: list[tuple[QImage, list[dict]]] = []
        self._sel: dict | None = None  # anotación seleccionada
        # Arrastre de la selección: (parte, x, y, anotación original, ¿ya se movió?)
        self._sel_drag: tuple[str, float, float, dict, bool] | None = None
        self._edit_orig: dict | None = None  # anotación existente cuyo texto se corrige
        self._hover: dict | None = None  # anotación bajo el cursor
        self._erase_from: tuple[float, float] | None = None
        self._erased = False
        self.frame: dict | None = None  # fondo, margen, esquinas y sombra (ver framing.py)
        self.setMouseTracking(True)

    @property
    def _active(self) -> dict | None:
        """Anotación que recibe los cambios de color y grosor, si hay alguna."""
        return self._editing_ann or self._sel

    @property
    def _color_key(self) -> str:
        return _COLOR_KEYS.get(self._active["type"] if self._active else self.tool, "color")

    @property
    def color(self) -> str:
        """Color de la selección o, si no hay, de la herramienta activa."""
        return self._active["color"] if self._active else _last_style[self._color_key]

    @property
    def wmul(self) -> float:
        return self._active["wmul"] if self._active else _last_style["wmul"]

    @property
    def fill(self) -> str:
        return self._active.get("fill", "") if self._active else _last_style["fill"]

    def set_fill(self, fill: str) -> None:
        """Relleno de la forma seleccionada y de las siguientes."""
        _last_style["fill"] = fill
        ann = self._sel
        if ann is not None and ann["type"] in FILL_TYPES and ann.get("fill", "") != fill:
            self._push_undo()
            self._replace(ann, {**ann, "fill": fill})
            self.changed.emit()

    @property
    def outside(self) -> bool:
        return bool(self._sel.get("outside")) if self._sel else _last_style["outside"]

    def set_outside(self, on: bool) -> None:
        """Ocultar lo de fuera de la zona en vez de lo de dentro."""
        _last_style["outside"] = on
        ann = self._sel
        if ann is not None and ann["type"] in COVER_TYPES and bool(ann.get("outside")) != on:
            self._push_undo()
            self._replace(ann, {**ann, "outside": on})
            self._merge_hidden()
            self.changed.emit()

    def set_view(self, scale: float, offset: QPointF) -> None:
        self.scale = max(0.001, scale)
        self.offset = QPointF(offset)
        self._place_editor()
        self.update()

    def set_tool(self, tool: str | None) -> None:
        self.finish_text()
        self.clear_crop()
        self.select(None)
        self._draft = None
        self._hover = None
        self._erase_from = None
        self.tool = tool
        self.update()
        if tool == "text":
            self.setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor if tool else Qt.CursorShape.ArrowCursor)

    def set_style(self, color: str | None = None, wmul: float | None = None) -> None:
        ann = self._active
        if color is not None:
            _last_style[self._color_key] = color
        if wmul is not None:
            _last_style["wmul"] = float(wmul)
        if ann is None or ann["type"] in PLAIN_TYPES:
            return
        # Hay un texto a medias o una anotación seleccionada: se le aplica el cambio
        new = dict(ann)
        if color is not None and ann["type"] not in ("pixelate", "blur"):
            new["color"] = color
        if wmul is not None:
            new["wmul"] = float(wmul)
            if "size" in new:
                new["size"] *= resize_factor(ann["wmul"], new["wmul"])
        if new == ann:
            return
        if ann is self._editing_ann:
            ann.update(new)
            self._style_editor()
            self._place_editor()
            self.update()
        else:
            self._push_undo()
            self._replace(ann, new)
            self.changed.emit()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def _push_undo(self) -> None:
        """Guarda el estado actual; se llama antes de cada cambio."""
        self._undo.append((self.image, list(self.annotations)))
        self._redo.clear()

    def _replace(self, old: dict, new: dict | None) -> None:
        """Sustituye una anotación (o la quita) sin modificar la original,
        que puede formar parte del historial de deshacer."""
        items = [new if a is old else a for a in self.annotations]
        self.annotations = [a for a in items if a is not None]
        self._hover = None
        if self._sel is old:
            self._sel = new
        self.update()

    def _add(self, ann: dict) -> None:
        self._push_undo()
        self.annotations.append(ann)
        self._merge_hidden()
        self.changed.emit()

    def _merge_hidden(self) -> None:
        """Dentro del mismo paso de deshacer que el cambio que lo provoca."""
        self.image, self.annotations = merge_pictures(self.image, self.annotations)
        if self._sel is not None and not any(a is self._sel for a in self.annotations):
            self.select(None)
        self.update()

    def add_picture(self, picture: QImage, center: QPointF | None = None) -> None:
        """Pone otra imagen encima, seleccionada para moverla o cambiar su tamaño."""
        size, limit = picture.size(), self.image.size()
        if size.width() > limit.width() or size.height() > limit.height():
            picture = picture.scaled(limit * 0.8, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
        w, h = float(picture.width()), float(picture.height())
        at = center or QPointF(limit.width() / 2, limit.height() / 2)
        x = max(0.0, min(limit.width() - w, at.x() - w / 2))
        y = max(0.0, min(limit.height() - h, at.y() - h / 2))
        ann = {"type": "image", "color": ANNOT_COLOR, "wmul": 1.0, "png": picture_data(picture),
               "x1": x, "y1": y, "x2": x + w, "y2": y + h}
        self._add(ann)
        self.select(ann)

    def turn(self, how: str) -> None:
        """Gira ("right", "left") o voltea ("horizontal", "vertical") la imagen con sus anotaciones."""
        self.finish_text()
        self.clear_crop()
        self.select(None)
        width, height = self.image.width(), self.image.height()
        self._push_undo()
        self.image = self.image.transformed(TURNS[how]).convertToFormat(QImage.Format.Format_RGB888)
        self.annotations = [turn_annotation(ann, how, width, height) for ann in self.annotations]
        self._hover = None
        self.changed.emit()
        self.image_replaced.emit()
        self.update()

    def add_covers(self, boxes: list[tuple[int, int, int, int]], style: str) -> None:
        """Tapa varias zonas de una vez; se deshace en un solo paso y cada una se puede retocar."""
        self._push_undo()
        for left, top, right, bottom in boxes:
            ann = {"type": style, "color": _last_style["redact_color"], "wmul": 1.0,
                   "x1": float(left), "y1": float(top), "x2": float(right), "y2": float(bottom)}
            if style == "pixelate":
                # Bloques casi tan altos como la letra: no se puede adivinar el texto
                ann["size"] = max(8.0, (bottom - top) * 0.7)
            self.annotations.append(ann)
        self._merge_hidden()
        self.changed.emit()

    def undo(self) -> None:
        if self._editor is not None:
            self._cancel_text()
            return
        if self.crop_sel is not None:
            self.clear_crop()
            return
        self._travel(self._undo, self._redo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def redo(self) -> None:
        if self._editor is None and self.crop_sel is None:
            self._travel(self._redo, self._undo)

    def _travel(self, source: list, target: list) -> None:
        """Pasa al estado de `source` y deja el actual en `target`."""
        # A mitad de un arrastre se perdería el estado de partida
        if not source or self._sel_drag or self._draft or self._erase_from:
            return
        size = self.image.size()
        target.append((self.image, self.annotations))
        self.image, self.annotations = source.pop()
        self._hover = None
        self.select(None)
        self.changed.emit()
        if self.image.size() != size:
            self.image_replaced.emit()
        self.update()

    def is_editing_text(self) -> bool:
        return self._editor is not None

    def _to_image(self, pos: QPointF) -> tuple[float, float]:
        x = (pos.x() - self.offset.x()) / self.scale
        y = (pos.y() - self.offset.y()) / self.scale
        x = max(0.0, min(float(self.image.width()), x))
        y = max(0.0, min(float(self.image.height()), y))
        return x, y

    def _new_ann(self, kind: str, **fields) -> dict:
        ann = {"type": kind, "color": self.color, "wmul": self.wmul}
        if kind in (*TEXT_TYPES, "pixelate", "blur", "step"):
            ann["size"] = font_px_for(self.image.size(), self.wmul)
        if kind in TEXT_TYPES:
            ann["text"] = ""
        if kind in FILL_TYPES and self.fill:
            ann["fill"] = self.fill
        if kind in COVER_TYPES and _last_style["outside"]:
            ann["outside"] = True
        ann.update(fields)
        return ann

    # --- duplicar y ordenar ---------------------------------------------------------
    def duplicate_selected(self) -> bool:
        ann = self._sel
        if ann is None or self._sel_drag is not None:
            return False
        step = 16 / self.scale
        r = edit_box(ann)
        # Hacia abajo y a la derecha; si se saldría de la imagen, hacia el otro lado
        dx = step if r.right() + step <= self.image.width() else -step
        dy = step if r.bottom() + step <= self.image.height() else -step
        new = shift_annotation(ann, dx, dy)
        if ann["type"] == "step":
            new["n"] = self.next_step()
        self._add(new)
        self.select(new if any(a is new for a in self.annotations) else None)
        return True

    def reorder_selected(self, where: str) -> bool:
        """Sube o baja la anotación: "up", "down", "front" o "back"."""
        ann = self._sel
        if ann is None or self._sel_drag is not None:
            return False
        at = next(i for i, a in enumerate(self.annotations) if a is ann)
        last = len(self.annotations) - 1
        to = {"up": min(last, at + 1), "down": max(0, at - 1), "front": last, "back": 0}[where]
        if to == at:
            return False
        self._push_undo()
        items = [a for a in self.annotations if a is not ann]
        items.insert(to, ann)
        self.annotations = items
        self._merge_hidden()
        self.changed.emit()
        return True

    # --- numeración ----------------------------------------------------------------
    def next_step(self) -> int:
        return max((a["n"] + 1 for a in self.annotations if a["type"] == "step"), default=1)

    def set_step_number(self, ann: dict, number: int) -> None:
        """Cambia el número de un círculo; los siguientes que se pongan continúan desde el mayor."""
        if number != ann["n"]:
            self._push_undo()
            self._replace(ann, {**ann, "n": number})
            self.changed.emit()

    def _close_step_gap(self, removed: dict) -> None:
        """Al quitar un círculo, los posteriores bajan un número para no dejar un hueco."""
        steps = [a["n"] for a in self.annotations if a["type"] == "step"]
        if removed["type"] == "step" and removed["n"] not in steps:
            self.annotations = [
                {**a, "n": a["n"] - 1} if a["type"] == "step" and a["n"] > removed["n"] else a
                for a in self.annotations
            ]

    def _ask_step_number(self, ann: dict) -> None:
        dialog = QInputDialog(self.window())
        dialog.setWindowTitle("Numeración")
        dialog.setLabelText("Número del círculo:")
        dialog.setInputMode(QInputDialog.InputMode.IntInput)
        dialog.setIntRange(1, 999)
        dialog.setIntValue(ann["n"])
        dialog.setOkButtonText("Aceptar")
        dialog.setCancelButtonText("Cancelar")
        winapi.set_dark_titlebar(int(dialog.winId()))
        if dialog.exec():
            self.set_step_number(ann, dialog.intValue())

    # --- recorte -----------------------------------------------------------------
    def crop_rect(self) -> QRect | None:
        """Selección de recorte en píxeles enteros de la imagen."""
        if self.crop_sel is None:
            return None
        s = self.crop_sel
        left, top = int(round(s.left())), int(round(s.top()))
        right, bottom = int(round(s.right())), int(round(s.bottom()))
        if self.crop_ratio:  # que el redondeo no estropee la proporción
            width = max(1, min(right - left, int((self.image.height() - top) * self.crop_ratio)))
            right, bottom = left + width, top + max(1, round(width / self.crop_ratio))
        return QRect(left, top, max(1, right - left), max(1, bottom - top)).intersected(self.image.rect())

    def set_crop_ratio(self, ratio: float | None) -> None:
        """Fija la proporción; la selección (o la imagen entera) se ajusta a ella por dentro."""
        self.crop_ratio = ratio
        if ratio:
            box = self._crop_base or QRectF(self.image.rect())
            w = min(box.width(), box.height() * ratio)
            sel = QRectF(0, 0, w, w / ratio)
            sel.moveCenter(box.center())
            self.crop_sel = sel
        self.crop_changed.emit()
        self.update()

    def _ratio_crop(self, part: str, dx: float, dy: float, start: QRectF) -> QRectF:
        """Selección con proporción fija al arrastrar un borde o una esquina."""
        ratio, iw, ih = self.crop_ratio, float(self.image.width()), float(self.image.height())
        cx, cy = start.center().x(), start.center().y()
        if len(part) == 2:
            # La esquina contraria no se mueve
            ax, ay = (start.right() if "l" in part else start.left()), (start.bottom() if "t" in part else start.top())
            px, py = (start.left() if "l" in part else start.right()) + dx, (start.top() if "t" in part else start.bottom()) + dy
            right, down = px >= ax, py >= ay
            w = min(max(abs(px - ax), abs(py - ay) * ratio), iw - ax if right else ax, (ih - ay if down else ay) * ratio)
            h = w / ratio
            return QRectF(ax if right else ax - w, ay if down else ay - h, w, h)
        if part in ("l", "r"):
            ax = start.right() if part == "l" else start.left()
            px = (start.left() if part == "l" else start.right()) + dx
            right = px >= ax
            w = min(abs(px - ax), iw - ax if right else ax, 2 * min(cy, ih - cy) * ratio)
            return QRectF(ax if right else ax - w, cy - w / ratio / 2, w, w / ratio)
        ay = start.bottom() if part == "t" else start.top()
        py = (start.top() if part == "t" else start.bottom()) + dy
        down = py >= ay
        h = min(abs(py - ay), ih - ay if down else ay, 2 * min(cx, iw - cx) / ratio)
        return QRectF(cx - h * ratio / 2, ay if down else ay - h, h * ratio, h)

    def clear_crop(self) -> None:
        self._crop_drag = self._crop_base = None
        if self.crop_sel is not None:
            self.crop_sel = None
            self.crop_changed.emit()
            self.update()

    def apply_crop(self) -> bool:
        rect = self.crop_rect()
        self.clear_crop()
        self.select(None)
        if rect is None or rect.isEmpty() or rect == self.image.rect():
            return False
        line_w = line_width_for(self.image.size())
        self._push_undo()
        self.image = self.image.copy(rect)
        # Las anotaciones siguen siendo editables y mantienen posición y grosor
        self.annotations = [
            shift_annotation({"line_w": line_w, **ann}, -rect.x(), -rect.y()) for ann in self.annotations
        ]
        self.changed.emit()
        self.image_replaced.emit()
        self.update()
        return True

    def _crop_hit(self, x: float, y: float) -> str:
        """Parte de la selección bajo el punto: borde/esquina, «move» o «» (fuera)."""
        s = self.crop_sel
        if s is None:
            return ""
        grip = CROP_GRIP / self.scale
        if not s.adjusted(-grip, -grip, grip, grip).contains(QPointF(x, y)):
            return ""
        dl, dr, dt, db = abs(x - s.left()), abs(x - s.right()), abs(y - s.top()), abs(y - s.bottom())
        horizontal = ("l" if dl <= dr else "r") if min(dl, dr) <= grip else ""
        vertical = ("t" if dt <= db else "b") if min(dt, db) <= grip else ""
        return horizontal + vertical or "move"

    def _crop_press(self, x: float, y: float) -> None:
        hit = self._crop_hit(x, y)
        if not hit:
            hit = "rb"
            self.crop_sel = QRectF(x, y, 0, 0)
        self._crop_drag = (hit, x, y, QRectF(self.crop_sel))
        self.crop_changed.emit()
        self.update()

    def _crop_move(self, x: float, y: float) -> None:
        if self._crop_drag is None:
            hit = self._crop_hit(x, y)
            self.setCursor(CROP_CURSORS.get(hit, Qt.CursorShape.CrossCursor))
            return
        part, x0, y0, start = self._crop_drag
        dx, dy = x - x0, y - y0
        iw, ih = float(self.image.width()), float(self.image.height())
        if part == "move":
            dx = max(-start.left(), min(iw - start.right(), dx))
            dy = max(-start.top(), min(ih - start.bottom(), dy))
            self.crop_sel = start.translated(dx, dy)
        elif self.crop_ratio:
            self.crop_sel = self._ratio_crop(part, dx, dy, start)
        else:
            left, top, right, bottom = start.left(), start.top(), start.right(), start.bottom()
            if "l" in part:
                left += dx
            if "r" in part:
                right += dx
            if "t" in part:
                top += dy
            if "b" in part:
                bottom += dy
            sel = QRectF(QPointF(left, top), QPointF(right, bottom)).normalized()
            self.crop_sel = sel.intersected(QRectF(0, 0, iw, ih))
        self.crop_changed.emit()
        self.update()

    def _crop_release(self) -> None:
        self._crop_drag = None
        s = self.crop_sel
        if s is not None and (min(s.width(), s.height()) * self.scale < 5 or min(s.width(), s.height()) < 1):
            self.clear_crop()  # clic suelto
        self._crop_base = self.crop_sel
        self.crop_changed.emit()

    def _paint_crop(self, p: QPainter, target: QRectF) -> None:
        if self.crop_sel is None:
            return
        s = self.crop_sel
        r = QRectF(
            self.offset.x() + s.x() * self.scale, self.offset.y() + s.y() * self.scale,
            s.width() * self.scale, s.height() * self.scale,
        )
        shade = QPainterPath()
        shade.setFillRule(Qt.FillRule.OddEvenFill)
        shade.addRect(target)
        shade.addRect(r)
        p.fillPath(shade, QColor(5, 8, 16, 165))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#FFFFFF"), 1.5))
        p.drawRect(r)
        if min(r.width(), r.height()) < 24:
            return
        p.setPen(QPen(QColor("#5D7CFF"), 1.5))
        p.setBrush(QColor("#FFFFFF"))
        for x in (r.left(), r.center().x(), r.right()):
            for y in (r.top(), r.center().y(), r.bottom()):
                if (x, y) != (r.center().x(), r.center().y()):
                    p.drawRect(QRectF(x - 4, y - 4, 8, 8))

    # --- selección ---------------------------------------------------------------
    def select(self, ann: dict | None) -> None:
        self._sel_drag = None
        if ann is not self._sel:
            self._sel = ann
            self.style_changed.emit()
            self.update()

    def delete_selected(self) -> bool:
        ann = self._sel
        if ann is None or self._sel_drag is not None:
            return False
        self._push_undo()
        self._replace(ann, None)
        self._close_step_gap(ann)
        self.style_changed.emit()
        self.changed.emit()
        return True

    def _handle_at(self, x: float, y: float) -> str:
        if self._sel is None:
            return ""
        near = [(math.hypot(x - pt.x(), y - pt.y()) * self.scale, part) for part, pt in handles(self._sel).items()]
        dist, part = min(near, default=(math.inf, ""))
        return part if dist <= CROP_GRIP else ""

    def _select_target(self, x: float, y: float) -> dict | None:
        ann = self._annotation_at(x, y)
        if ann is None and self._sel is not None and edit_box(self._sel).contains(QPointF(x, y)):
            return self._sel  # la selección se arrastra también por su interior
        return ann

    def _select_press(self, x: float, y: float) -> None:
        part = self._handle_at(x, y)
        if not part:
            self.select(self._select_target(x, y))
            part = "move"
        if self._sel is not None:
            self._sel_drag = (part, x, y, self._sel, False)

    def _select_move(self, x: float, y: float) -> None:
        if self._sel_drag is None:
            part, ann = self._handle_at(x, y), self._select_target(x, y)
            self._set_hover(ann if ann is not self._sel else None)
            if part in ("p1", "p2"):
                self.setCursor(Qt.CursorShape.CrossCursor)
            else:
                part = part or ("move" if ann else "")
                self.setCursor(CROP_CURSORS.get(part, Qt.CursorShape.ArrowCursor))
            return
        part, x0, y0, orig, moved = self._sel_drag
        dx, dy = x - x0, y - y0
        if not moved:
            if math.hypot(dx, dy) * self.scale < 3:
                return  # un clic no debe mover nada
            self._push_undo()
            self._sel_drag = (part, x0, y0, orig, True)
        new = shift_annotation(orig, dx, dy) if part == "move" else resize_annotation(orig, part, dx, dy)
        self._replace(self._sel, new)
        self.changed.emit()

    def _paint_selection(self, p: QPainter) -> None:
        if self._sel is None:
            return
        def to_screen(pt: QPointF) -> QPointF:
            return QPointF(self.offset.x() + pt.x() * self.scale, self.offset.y() + pt.y() * self.scale)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self._sel["type"] not in LINE_TYPES:
            r = edit_box(self._sel)
            p.setPen(QPen(QColor("#5D7CFF"), 1.3, Qt.PenStyle.DashLine))
            p.drawRect(QRectF(to_screen(r.topLeft()), to_screen(r.bottomRight())))
        p.setPen(QPen(QColor("#5D7CFF"), 1.5))
        p.setBrush(QColor("#FFFFFF"))
        for pt in handles(self._sel).values():
            c = to_screen(pt)
            p.drawRect(QRectF(c.x() - 4, c.y() - 4, 8, 8))

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.tool is None and self._editor is None:
            ann = self._select_target(*self._to_image(event.position()))
            if ann is not None and ann["type"] in TEXT_TYPES:
                self._edit_text(ann)
                return
            if ann is not None and ann["type"] == "step":
                self.select(ann)
                self._ask_step_number(ann)
                return
        self.mousePressEvent(event)

    # --- borrador ----------------------------------------------------------------
    def _annotation_at(self, x: float, y: float) -> dict | None:
        """Anotación visible (la de más arriba) bajo el punto."""
        reach, lw = ERASER_REACH / self.scale, line_width_for(self.image.size())
        for ann in reversed(self.annotations):
            if annotation_hit(ann, x, y, reach, lw):
                return ann
        return None

    def _set_hover(self, ann: dict | None) -> None:
        if ann is not self._hover:
            self._hover = ann
            if self.tool == "eraser":
                self.setCursor(Qt.CursorShape.PointingHandCursor if ann else Qt.CursorShape.CrossCursor)
            self.update()

    def _erase_at(self, x: float, y: float) -> None:
        ann = self._annotation_at(x, y)
        if ann is None:
            return
        if not self._erased:
            self._push_undo()  # un arrastre entero se deshace de una vez
            self._erased = True
        self.annotations = [a for a in self.annotations if a is not ann]
        self._close_step_gap(ann)
        self._set_hover(None)
        self.changed.emit()
        self.update()

    def _erase_move(self, x: float, y: float) -> None:
        if self._erase_from is None:
            self._set_hover(self._annotation_at(x, y))
            return
        # Recorrer el camino completo: un movimiento rápido no debe saltarse nada
        x0, y0 = self._erase_from
        steps = int(math.hypot(x - x0, y - y0) * self.scale / ERASER_REACH)
        if steps < 1:
            return  # un clic borra solo una anotación, aunque tiemble el ratón
        for i in range(1, steps + 1):
            self._erase_at(x0 + (x - x0) * i / steps, y0 + (y - y0) * i / steps)
        self._erase_from = (x, y)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(None)
        super().leaveEvent(event)

    # --- texto -----------------------------------------------------------------
    def _edit_text(self, ann: dict) -> None:
        """Corregir el texto de una anotación ya hecha."""
        self.select(None)
        self._start_text(dict(ann))
        self._edit_orig = ann
        self._editor.selectAll()
        self.style_changed.emit()
        self.update()

    def _start_text(self, ann: dict) -> None:
        self.finish_text()
        ann["_editing"] = True
        self._editing_ann = ann
        ed = InlineTextEdit(self)
        ed.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.NoWrap if ann["type"] == "text" else QPlainTextEdit.LineWrapMode.WidgetWidth
        )
        ed.setPlainText(ann.get("text") or "")
        ed.textChanged.connect(self._editor_text_changed)
        ed.finished.connect(self.finish_text)
        self._editor = ed
        self._style_editor()
        self._place_editor()
        ed.show()
        ed.setFocus(Qt.FocusReason.OtherFocusReason)
        self.update()

    def _style_editor(self) -> None:
        ed, ann = self._editor, self._editing_ann
        if ed is None or ann is None:
            return
        tc = text_color_for(ann)
        sel_bg = "rgba(10,132,255,110)"
        px = max(1, int(round(float(ann.get("size", 20.0)) * self.scale)))
        # La hoja de estilos global define la fuente: hay que fijarla aquí también
        qss = (
            "QPlainTextEdit { background: transparent; border: none; padding: 0px; margin: 0px;"
            f" font-family: '{TEXT_FONT_FAMILY}'; font-size: {px}px; font-weight: 600;"
            f" color: {tc.name()}; selection-background-color: {sel_bg}; selection-color: {tc.name()}; }}"
        )
        if ed.styleSheet() != qss:
            ed.setStyleSheet(qss)

    def _editor_text_changed(self) -> None:
        if self._editor is None or self._editing_ann is None:
            return
        self._editing_ann["text"] = self._editor.toPlainText()
        self._place_editor()
        self.update()

    def _place_editor(self) -> None:
        ed, ann = self._editor, self._editing_ann
        if ed is None or ann is None:
            return
        s = self.scale
        size = float(ann.get("size", 20.0))
        self._style_editor()
        font = text_font(size * s)
        ed.setFont(font)
        fm = QFontMetricsF(font)
        if ann["type"] == "text":
            lines = (ed.toPlainText() or "").split("\n")
            w = max(fm.horizontalAdvance(line) for line in lines) + fm.averageCharWidth() * 3
            h = fm.lineSpacing() * len(lines) + 4
            x = self.offset.x() + ann["x"] * s
            y = self.offset.y() + ann["y"] * s
        else:
            _r, inner = box_geometry(ann)
            x = self.offset.x() + inner.left() * s
            y = self.offset.y() + inner.top() * s
            w = inner.width() * s
            h = inner.height() * s + fm.lineSpacing()
        ed.setGeometry(int(round(x)), int(round(y)), max(8, int(math.ceil(w)) + 2), max(8, int(math.ceil(h)) + 2))

    def finish_text(self) -> None:
        """Confirma el texto que se está escribiendo (si lo hay)."""
        ed, ann = self._editor, self._editing_ann
        if ed is None or ann is None:
            return
        orig, self._edit_orig = self._edit_orig, None
        self._editor = None
        self._editing_ann = None
        text = ed.toPlainText().rstrip()
        ann.pop("_editing", None)
        ed.hide()
        ed.deleteLater()
        if orig is not None:
            ann["text"] = text
            if ann != orig:
                self._push_undo()
                self._replace(orig, ann if text.strip() else None)
                self.changed.emit()
        elif text.strip():
            ann["text"] = text
            self._add(ann)
        self.style_changed.emit()
        self.update()

    def _cancel_text(self) -> None:
        ed = self._editor
        if ed is None:
            return
        self._editor = None
        self._editing_ann = None
        self._edit_orig = None
        ed.hide()
        ed.deleteLater()
        self.style_changed.emit()
        self.update()

    # --- eventos -------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._editor is not None:
            # Un clic fuera del texto termina la edición
            self.finish_text()
            return
        x, y = self._to_image(event.position())
        if self.tool is None:
            self._select_press(x, y)
            return
        if self.tool == "crop":
            self._crop_press(x, y)
            return
        if self.tool == "eraser":
            self._erase_from = (x, y)
            self._erased = False
            self._erase_at(x, y)
            return
        self._origin = (x, y)
        if self.tool == "marker":
            size = font_px_for(self.image.size(), self.wmul) * 1.15
            self._draft = self._new_ann("marker", points=[(x, y)], size=size)
        elif self.tool == "step":
            self._draft = self._new_ann("step", x=x, y=y, n=self.next_step())
        elif self.tool == "pen":
            self._draft = self._new_ann("pen", points=[(x, y)])
        elif self.tool == "text":
            self._origin = None
            existing = self._annotation_at(x, y)
            if existing is not None and existing["type"] in TEXT_TYPES:
                self._edit_text(existing)
                return
            size = font_px_for(self.image.size(), self.wmul)
            self._start_text(self._new_ann("text", x=x, y=max(0.0, y - size * 0.6)))
            return
        else:
            self._draft = self._new_ann(self.tool, x1=x, y1=y, x2=x, y2=y)
        self.update()

    def _apply_drag(self, draft: dict, x: float, y: float, mods) -> None:
        if draft["type"] in LINE_TYPES and (mods & Qt.KeyboardModifier.ShiftModifier):
            # Horizontal, vertical o en diagonal
            dx, dy = x - draft["x1"], y - draft["y1"]
            angle = round(math.atan2(dy, dx) / (math.pi / 4)) * math.pi / 4
            length = dx * math.cos(angle) + dy * math.sin(angle)
            x, y = draft["x1"] + length * math.cos(angle), draft["y1"] + length * math.sin(angle)
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            dx, dy = x - draft["x1"], y - draft["y1"]
            d = max(abs(dx), abs(dy))
            x = draft["x1"] + math.copysign(d, dx or 1.0)
            y = draft["y1"] + math.copysign(d, dy or 1.0)
        draft["x2"] = x
        draft["y2"] = y

    @staticmethod
    def _straighten(draft: dict, x: float, y: float) -> None:
        """Trazo recto horizontal o vertical desde el punto inicial."""
        x0, y0 = draft["points"][0]
        end = (x, y0) if abs(x - x0) >= abs(y - y0) else (x0, y)
        draft["points"] = [(x0, y0), end]

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.tool is None:
            self._select_move(*self._to_image(event.position()))
            return
        if self.tool == "crop":
            self._crop_move(*self._to_image(event.position()))
            return
        if self.tool == "eraser":
            self._erase_move(*self._to_image(event.position()))
            return
        if self._draft is None:
            return
        x, y = self._to_image(event.position())
        if self._draft["type"] == "marker" and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._straighten(self._draft, x, y)
        elif self._draft["type"] in ("pen", "marker"):
            pts = self._draft["points"]
            px, py = pts[-1]
            if math.hypot(x - px, y - py) * self.scale >= 2.0:
                pts.append((x, y))
        elif self._draft["type"] == "step":
            self._draft.update(x=x, y=y)  # se coloca al soltar
        else:
            self._apply_drag(self._draft, x, y, event.modifiers())
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._sel_drag is not None:
            self._select_move(*self._to_image(event.position()))
            moved = self._sel_drag[4]
            self._sel_drag = None
            if moved:
                self._merge_hidden()  # quizá se ha puesto algo que tapa sobre una imagen pegada
            return
        if event.button() == Qt.MouseButton.LeftButton and self._crop_drag is not None:
            self._crop_move(*self._to_image(event.position()))
            self._crop_release()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._erase_from is not None:
            self._erase_move(*self._to_image(event.position()))
            self._erase_from = None
            return
        if event.button() != Qt.MouseButton.LeftButton or self._draft is None:
            return
        draft = self._draft
        self._draft = None
        self._origin = None
        x, y = self._to_image(event.position())
        keep = False
        kind = draft["type"]
        if kind == "marker" and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._straighten(draft, x, y)
            keep = True
        elif kind in ("pen", "marker"):
            pts = draft["points"]
            px, py = pts[-1]
            if math.hypot(x - px, y - py) * self.scale >= 2.0:
                pts.append((x, y))
            keep = True
        elif kind == "step":
            draft.update(x=x, y=y)
            keep = True
        elif kind in BOX_TYPES:
            self._apply_drag(draft, x, y, event.modifiers())
            w = abs(draft["x2"] - draft["x1"]) * self.scale
            h = abs(draft["y2"] - draft["y1"]) * self.scale
            if w < 20 or h < 14:
                # Clic sin arrastrar: caja de tamaño predeterminado
                size = float(draft["size"])
                draft["x2"] = min(float(self.image.width()), draft["x1"] + size * 9)
                draft["y2"] = min(float(self.image.height()), draft["y1"] + size * 2.4)
                if draft["x2"] - draft["x1"] < size * 3:
                    draft["x1"] = max(0.0, draft["x2"] - size * 9)
                if draft["y2"] - draft["y1"] < size * 2:
                    draft["y1"] = max(0.0, draft["y2"] - size * 2.4)
            self._start_text(draft)
            return
        else:
            self._apply_drag(draft, x, y, event.modifiers())
            w = abs(draft["x2"] - draft["x1"]) * self.scale
            h = abs(draft["y2"] - draft["y1"]) * self.scale
            dist = math.hypot(draft["x2"] - draft["x1"], draft["y2"] - draft["y1"]) * self.scale
            keep = (w >= 5 and h >= 5) if kind in ("rect", "ellipse", "spot", *COVER_TYPES) else (dist >= 8)
        if keep:
            self._add(draft)
        self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self._draft is not None:
            self._draft = None
            self.update()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0A0D14"))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        target = QRectF(self.offset.x(), self.offset.y(), self.image.width() * self.scale, self.image.height() * self.scale)
        lw = line_width_for(self.image.size())
        p.save()
        if self.frame:
            p.translate(self.offset)
            p.scale(self.scale, self.scale)
            framing.paint_backdrop(p, self.image.size(), self.frame, checker=True)
            p.setClipPath(framing.outline(self.image.size(), self.frame))
            p.resetTransform()
        p.drawImage(target, self.image)
        if not self.frame:
            # borde sutil alrededor de la imagen
            p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(target.adjusted(0.5, 0.5, -0.5, -0.5))
        p.translate(self.offset)
        p.scale(self.scale, self.scale)
        # Un texto que se corrige se pinta en su sitio, sin cambiar de orden
        shown = [self._editing_ann if ann is self._edit_orig else ann for ann in self.annotations]
        if self._draft is not None:
            shown.append(self._draft)
        if self._editing_ann is not None and self._edit_orig is None:
            shown.append(self._editing_ann)
        area = QRectF(event.rect()).translated(-self.offset)
        visible = QRectF(area.topLeft() / self.scale, area.size() / self.scale)
        paint_annotations(p, shown, self.scale, lw, self.image, visible)
        if self._hover is not None:
            erasing = self.tool == "eraser"
            pen = QPen(QColor("#FF5F6D" if erasing else "#5D7CFF"), 1.6, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(255, 95, 109, 40) if erasing else Qt.BrushStyle.NoBrush)
            m = 4 / self.scale
            p.drawRect(annotation_bounds(self._hover, lw).adjusted(-m, -m, m, m))
        p.restore()
        self._paint_selection(p)
        self._paint_crop(p, target)
        # marco discontinuo alrededor del texto que se está escribiendo
        if self._editor is not None:
            g = QRectF(self._editor.geometry()).adjusted(-4, -3, 4, 3)
            pen = QPen(QColor(10, 132, 255, 220), 1.2, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(g, 3, 3)
        p.end()


# --- selector de color -------------------------------------------------------
def _swatch_qss(color: str, ring: str = "#2A3350") -> str:
    return (
        f"QPushButton {{ background-color: {color}; border: 2px solid {ring}; border-radius: 11px; }}"
        "QPushButton:hover { border-color: #8EA2E8; }"
        "QPushButton:checked { border: 3px solid #FFFFFF; }"
    )


# --- ventana visor/editor ---------------------------------------------------
class EditorWindow(QWidget):
    saved = Signal(str)
    deleted = Signal(str)
    closed = Signal(str)
    export_requested = Signal(object, str)  # imagen con anotaciones, extensión
    print_requested = Signal(object)
    pin_requested = Signal(object, str)

    def __init__(self, path: str, settings=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.path = path
        self.settings = settings
        self.setWindowTitle(f"Easy Capture — {os.path.basename(path)}")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMinimumSize(860, 560)
        self.setAcceptDrops(True)
        self.fit_mode = True
        self.zoom_factor = 1.0
        self.fit_scale = 1.0
        self._dirty = False
        self._annotations_saved = False

        saved = None
        try:
            saved = edits.load(path)
            self.image = saved.image if saved else load_qimage(path)
        except Exception as exc:
            dialogs.show_error(self, "No se pudo abrir la imagen", f"No se pudo abrir la imagen:\n{exc}")
            QTimer.singleShot(0, self.close)
            self.image = QImage(10, 10, QImage.Format.Format_RGB888)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background-color: #0A0D14; border-radius: 10px; }")
        self.canvas = EditorCanvas(self.image, self)
        if saved is not None:
            self.canvas.annotations, self.canvas.frame = saved.annotations, saved.frame
        self.canvas.changed.connect(self._canvas_changed)
        self.canvas.image_replaced.connect(self.zoom_fit)
        self.canvas.crop_changed.connect(self._sync_crop_bar)
        self.canvas.style_changed.connect(self._sync_style)
        self.scroll.setWidget(self.canvas)
        self.scroll.viewport().installEventFilter(self)
        top_bar = self._build_bar()
        outer.addWidget(top_bar)
        tools_bar = self._build_tools_bar()
        outer.addWidget(tools_bar)
        self.setMinimumWidth(max(860, *(bar.minimumSizeHint().width() + 24 for bar in (top_bar, tools_bar))))
        outer.addWidget(self.scroll, 1)

        self._flash = QLabel(self)
        self._flash.setStyleSheet(
            "background-color: rgba(20, 26, 42, 235); color: #EAF0FF; border: 1px solid #3B4A72;"
            "border-radius: 9px; padding: 8px 16px; font-weight: 600;"
        )
        self._flash.hide()
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._flash.hide)

        self._crop_bar = self._build_crop_bar()
        self._crop_bar.hide()
        self._cover_bar = self._build_cover_bar()
        self._cover_bar.hide()

        self._update_info()
        geo = self.screen().availableGeometry() if self.screen() is not None else None
        if geo is not None:
            w = min(1440, geo.width() - 60)
            h = min(940, geo.height() - 60)
            self.resize(max(900, w), max(600, h))
            self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)
        else:
            self.resize(1280, 820)

    # --- barras -----------------------------------------------------------------
    def _tool_btn(self, text: str, icon_name: str, checkable: bool = False, tooltip: str = "") -> QPushButton:
        btn = QPushButton(text, self)
        btn.setObjectName("toolBtn")
        btn.setIcon(icons.icon(icon_name, "#C7D1E6", 18))
        btn.setIconSize(QSize(18, 18))
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            btn.setToolTip(tooltip)
        return btn

    def _build_bar(self) -> QFrame:
        """Barra superior: zoom y acciones del archivo."""
        bar = QFrame(self)
        bar.setObjectName("editorBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(4)

        self.btn_zoom_out = self._tool_btn("", "minus", False, "Reducir zoom (Ctrl+rueda)")
        self.btn_zoom_out.setIconSize(QSize(16, 16))
        self.btn_zoom_out.clicked.connect(lambda: self.zoom_step(1 / 1.25))
        lay.addWidget(self.btn_zoom_out)
        self.info_label = make_label("", "muted", bar)
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_label.setMinimumWidth(150)
        lay.addWidget(self.info_label)
        self.btn_zoom_in = self._tool_btn("", "plus", False, "Ampliar zoom (Ctrl+rueda)")
        self.btn_zoom_in.setIconSize(QSize(16, 16))
        self.btn_zoom_in.clicked.connect(lambda: self.zoom_step(1.25))
        lay.addWidget(self.btn_zoom_in)
        self.btn_fit = self._tool_btn("", "zoom", False, "Ajustar a la ventana")
        self.btn_fit.clicked.connect(self.zoom_fit)
        lay.addWidget(self.btn_fit)

        lay.addStretch(1)

        self.btn_ocr = make_button("Copiar texto", "secondaryBtn", "ocr", "#DCE3F5", 16, bar)
        self.btn_ocr.setToolTip("Leer el texto de la imagen para copiarlo")
        self.btn_ocr.clicked.connect(self._read_text)
        lay.addWidget(self.btn_ocr)
        self.btn_qr = self._tool_btn("", "qr", False, "Leer los códigos QR de la imagen")
        self.btn_qr.clicked.connect(self._read_qr)
        lay.addWidget(self.btn_qr)
        self.btn_hide = make_button("Ocultar datos", "secondaryBtn", "shield", "#DCE3F5", 16, bar)
        self.btn_hide.setToolTip("Buscar correos, teléfonos, tarjetas… y taparlos. Qué se oculta se elige en Ajustes.")
        self.btn_hide.clicked.connect(self._hide_sensitive)
        lay.addWidget(self.btn_hide)
        self.btn_copy = make_button("Copiar", "secondaryBtn", "copy", "#DCE3F5", 16, bar)
        self.btn_copy.clicked.connect(self._copy)
        lay.addWidget(self.btn_copy)
        self.btn_export = make_button("Exportar", "secondaryBtn", "export", "#DCE3F5", 16, bar)
        self.btn_export.setToolTip("Guardar una copia en PDF, JPG, WebP o PNG")
        self.btn_export.clicked.connect(self._show_export_menu)
        lay.addWidget(self.btn_export)
        self.btn_pin = self._tool_btn("", "pin", False, "Fijar: dejarla flotando encima de las demás ventanas")
        self.btn_pin.clicked.connect(lambda: self.pin_requested.emit(self._flat(), self.path))
        lay.addWidget(self.btn_pin)
        self.btn_print = self._tool_btn("", "print", False, "")
        self.btn_print.setToolTip("Imprimir (Ctrl+P)")
        self.btn_print.clicked.connect(self._print)
        lay.addWidget(self.btn_print)
        self.btn_save = make_button("Guardar", "primaryBtnSmall", "save", "#FFFFFF", 16, bar)
        self.btn_save.clicked.connect(self._save)
        lay.addWidget(self.btn_save)
        self.btn_folder = self._tool_btn("", "folder", False, "Abrir carpeta")
        self.btn_folder.clicked.connect(self._open_folder)
        lay.addWidget(self.btn_folder)
        self.btn_delete = self._tool_btn("", "trash", False, "Eliminar captura")
        self.btn_delete.clicked.connect(self._delete)
        lay.addWidget(self.btn_delete)
        self.btn_close = self._tool_btn("", "close", False, "Cerrar (Esc)")
        self.btn_close.clicked.connect(self.close)
        lay.addWidget(self.btn_close)
        return bar

    def _build_crop_bar(self) -> QFrame:
        """Barra flotante para confirmar o cancelar el recorte."""
        bar = QFrame(self)
        bar.setObjectName("editorBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 8, 8, 8)
        lay.setSpacing(8)
        self.ratio_combo = QComboBox(bar)
        for name, ratio in CROP_RATIOS:
            self.ratio_combo.addItem(name, ratio)
        self.ratio_combo.setToolTip("Proporción del recorte")
        self.ratio_combo.setFixedWidth(92)
        self.ratio_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ratio_combo.currentIndexChanged.connect(
            lambda i: self.canvas.set_crop_ratio(self.ratio_combo.itemData(i)))
        lay.addWidget(self.ratio_combo)
        self.crop_label = make_label("", "muted", bar)
        self.crop_label.setMinimumWidth(150)
        lay.addWidget(self.crop_label)
        self.btn_crop_cancel = make_button("Cancelar", "secondaryBtn", None, "#DCE3F5", 16, bar)
        self.btn_crop_cancel.setToolTip("Cancelar el recorte (Esc)")
        self.btn_crop_cancel.clicked.connect(lambda: self._select_tool(None))
        lay.addWidget(self.btn_crop_cancel)
        self.btn_crop_apply = make_button("Recortar", "primaryBtnSmall", "crop", "#FFFFFF", 16, bar)
        self.btn_crop_apply.setToolTip("Aplicar el recorte (Intro)")
        self.btn_crop_apply.clicked.connect(self._apply_crop)
        lay.addWidget(self.btn_crop_apply)
        return bar

    def _sync_crop_bar(self) -> None:
        rect = self.canvas.crop_rect()
        # Oculta mientras se arrastra para no tapar la imagen
        if self.canvas.tool != "crop" or self.canvas._crop_drag is not None:
            self._crop_bar.hide()
            return
        self.crop_label.setText("Arrastra la zona" if rect is None else f"{rect.width()} × {rect.height()} px")
        self.btn_crop_apply.setEnabled(rect is not None)
        self._float_bar(self._crop_bar)

    def _float_bar(self, bar: QFrame) -> None:
        """Abajo en el centro, encima de la imagen."""
        bar.adjustSize()
        bar.move((self.width() - bar.width()) // 2, self.height() - bar.height() - 26)
        bar.show()
        bar.raise_()

    def _build_cover_bar(self) -> QFrame:
        """Barra flotante de Pixelar, Desenfocar y Tapar: qué lado de la zona se oculta."""
        bar = QFrame(self)
        bar.setObjectName("editorBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 8, 8, 8)
        lay.setSpacing(6)
        lay.addWidget(make_label("Ocultar", "muted", bar))
        self.cover_group = QButtonGroup(self)
        for outside, text in ((False, "Lo de dentro"), (True, "Lo de fuera")):
            btn = self._tool_btn(text, "outside" if outside else "redact", True)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda _checked=False, o=outside: self.canvas.set_outside(o))
            self.cover_group.addButton(btn, int(outside))
            lay.addWidget(btn)
        return bar

    def _sync_cover_bar(self) -> None:
        kind = self.canvas._sel["type"] if self.canvas._sel else self.canvas.tool
        if kind not in COVER_TYPES:
            self._cover_bar.hide()
            return
        self.cover_group.button(int(self.canvas.outside)).setChecked(True)
        self._float_bar(self._cover_bar)

    def _apply_crop(self) -> None:
        if self.canvas.apply_crop():
            size = self.canvas.image.size()
            self._show_flash(f"Recortada a {size.width()} × {size.height()} px · Ctrl+Z para deshacer", 2600)
        self._select_tool(None)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_crop_bar()
        self._sync_cover_bar()

    def _build_tools_bar(self) -> QFrame:
        """Segunda barra: herramientas de dibujo, color y grosor."""
        bar = QFrame(self)
        bar.setObjectName("editorBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(3)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        specs = [
            ("btn_view", None, "cursor",
             "Seleccionar (V) · arrastra para mover, tira de los bordes para cambiar el tamaño, "
             "doble clic para corregir un texto, Supr para eliminar"),
            ("btn_crop", "crop", "crop", "Recortar (X) · arrastra la zona que quieres conservar"),
            ("btn_rect", "rect", "rect", "Rectángulo (R) · Mayús: cuadrado"),
            ("btn_ellipse", "ellipse", "ellipse", "Círculo / elipse (O) · Mayús: círculo perfecto"),
            ("btn_arrow", "arrow", "arrow", "Flecha (F) · Mayús: recta o en diagonal"),
            ("btn_line", "line", "line", "Línea recta (I) · Mayús: horizontal, vertical o en diagonal"),
            ("btn_pen", "pen", "pen", "Lápiz: dibujo a mano alzada (L)"),
            ("btn_marker", "marker", "marker", "Marcador fluorescente (M) · Mayús: línea recta"),
            ("btn_step", "step", "step",
             "Numeración (N) · cada clic pone el número siguiente; "
             "con Seleccionar, doble clic en un círculo para cambiarlo"),
            ("btn_text", "text", "text", "Texto (T) · clic donde quieras escribir"),
            ("btn_bubble", "bubble", "bubble", "Bocadillo (B) · arrastra para dibujarlo y escribe"),
            ("btn_textbox", "textbox", "textbox", "Caja de texto (C) · arrastra para dibujarla y escribe"),
            ("btn_spot", "spot", "spot", "Foco (K) · arrastra sobre lo que quieras destacar; el resto se oscurece"),
            ("btn_pixelate", "pixelate", "pixelate", "Pixelar (P) · arrastra sobre lo que quieras ocultar"),
            ("btn_blur", "blur", "blur", "Desenfocar (D) · más suave a la vista; para contraseñas usa Tapar"),
            ("btn_redact", "redact", "redact", "Tapar con color sólido (S) · lo más seguro para contraseñas"),
            ("btn_eraser", "eraser", "eraser", "Borrador (E) · clic o arrastra sobre lo que quieras quitar"),
        ]
        self._tool_buttons: dict[str | None, QPushButton] = {}
        for i, (attr, tool, icon_name, tip) in enumerate(specs):
            btn = self._tool_btn("", icon_name, True, tip)
            btn.setFixedSize(QSize(34, 34))
            btn.setStyleSheet("padding: 0px;")
            setattr(self, attr, btn)
            self.tool_group.addButton(btn, i)
            btn.clicked.connect(lambda checked=False, t=tool: self._select_tool(t))
            self._tool_buttons[tool] = btn
            lay.addWidget(btn)
        self.btn_view.setChecked(True)

        lay.addSpacing(6)
        self.btn_undo = self._tool_btn("", "undo", False, "Deshacer (Ctrl+Z)")
        self.btn_undo.setFixedSize(QSize(34, 34))
        self.btn_undo.setStyleSheet("padding: 0px;")
        self.btn_undo.clicked.connect(self.canvas.undo)
        self.btn_undo.setEnabled(False)
        lay.addWidget(self.btn_undo)
        self.btn_redo = self._tool_btn("", "redo", False, "Rehacer (Ctrl+Y)")
        self.btn_redo.setFixedSize(QSize(34, 34))
        self.btn_redo.setStyleSheet("padding: 0px;")
        self.btn_redo.clicked.connect(self.canvas.redo)
        self.btn_redo.setEnabled(False)
        lay.addWidget(self.btn_redo)
        self.btn_frame = self._tool_btn("Fondo", "frame", True, "Fondo, margen, sombra y esquinas redondeadas")
        self.btn_frame.setChecked(self.canvas.frame is not None)
        self.btn_frame.clicked.connect(self._choose_frame)
        lay.addWidget(self.btn_frame)
        self.btn_picture = self._tool_btn("Imagen", "image", False, "Girar, voltear o poner otra imagen encima")
        self.btn_picture.clicked.connect(self._show_picture_menu)
        lay.addWidget(self.btn_picture)

        lay.addStretch(1)

        self.color_group = QButtonGroup(self)
        self.color_group.setExclusive(True)
        self._swatch_buttons: list[tuple[str, QPushButton]] = []
        for color, name in SWATCHES:
            sw = QPushButton(bar)
            sw.setCheckable(True)
            sw.setFixedSize(QSize(22, 22))
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # no interrumpe el texto que se escribe
            sw.setToolTip(name)
            sw.setStyleSheet(_swatch_qss(color))
            sw.clicked.connect(lambda checked=False, c=color: self._set_color(c))
            self.color_group.addButton(sw)
            self._swatch_buttons.append((color, sw))
            lay.addWidget(sw)
        self.btn_custom_color = QPushButton(bar)
        self.btn_custom_color.setCheckable(True)
        self.btn_custom_color.setFixedSize(QSize(22, 22))
        self.btn_custom_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_custom_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_custom_color.setToolTip("Otro color…")
        self.btn_custom_color.clicked.connect(self._pick_custom_color)
        self.color_group.addButton(self.btn_custom_color)
        lay.addWidget(self.btn_custom_color)

        self.btn_fill = self._tool_btn("", "fill", False, "Relleno de rectángulos y círculos. "
                                       "Para ocultar datos usa Pixelar o Tapar: lo de debajo de un relleno se conserva")
        self.btn_fill.setFixedSize(QSize(34, 34))
        self.btn_fill.setStyleSheet("padding: 0px;")
        self.btn_fill.clicked.connect(self._show_fill_menu)
        lay.addWidget(self.btn_fill)
        lay.addSpacing(4)
        self.size_combo = QComboBox(bar)
        for label, mul in SIZES:
            self.size_combo.addItem(label, mul)
        self.size_combo.setToolTip("Grosor de las líneas y tamaño del texto")
        self.size_combo.setFixedWidth(100)
        self.size_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.size_combo.currentIndexChanged.connect(
            lambda i: self.canvas.set_style(wmul=float(self.size_combo.itemData(i)))
        )
        lay.addWidget(self.size_combo)

        self._sync_style()
        return bar

    def _sync_style(self) -> None:
        """Muestra el color y el grosor de la selección o de la herramienta."""
        self._sync_color_buttons()
        if hasattr(self, "_cover_bar"):  # aún no existe al montar la ventana
            self._sync_cover_bar()
        cur = min(range(len(SIZES)), key=lambda i: abs(SIZES[i][1] - self.canvas.wmul))
        self.size_combo.blockSignals(True)
        self.size_combo.setCurrentIndex(cur)
        self.size_combo.blockSignals(False)
        self.btn_fill.setIcon(icons.icon("fill", "#8FA6FF" if self.canvas.fill else "#C7D1E6", 18))

    def _sync_color_buttons(self) -> None:
        current = QColor(self.canvas.color).name().lower()
        for color, sw in self._swatch_buttons:
            if QColor(color).name().lower() == current:
                sw.setChecked(True)
                self._style_custom_button(None)
                return
        self._style_custom_button(current)
        self.btn_custom_color.setChecked(True)

    def _style_custom_button(self, color: str | None) -> None:
        if color:
            self.btn_custom_color.setIcon(QPixmap())
            self.btn_custom_color.setStyleSheet(_swatch_qss(color, "#8EA2E8"))
        else:
            self.btn_custom_color.setIcon(icons.icon("palette", "#C7D1E6", 16))
            self.btn_custom_color.setIconSize(QSize(16, 16))
            self.btn_custom_color.setStyleSheet(
                "QPushButton { background-color: transparent; border: 2px dashed #4A5578; border-radius: 11px; }"
                "QPushButton:hover { border-color: #8EA2E8; }"
            )

    def _set_color(self, color: str) -> None:
        self.canvas.set_style(color=color)
        self._sync_color_buttons()
        if self.canvas.tool is None and self.canvas._active is None:
            # Elegir un color sin herramienta activa: se pasa al rectángulo
            self._select_tool("rect")

    def _pick_custom_color(self) -> None:
        editing = self.canvas.is_editing_text()
        col = QColorDialog.getColor(QColor(self.canvas.color), self, "Elegir color")
        if col.isValid():
            self._set_color(col.name())
        else:
            self._sync_color_buttons()
        if editing and self.canvas._editor is not None:
            self.canvas._editor.setFocus()

    def _select_tool(self, tool: str | None) -> None:
        btn = self._tool_buttons.get(tool)
        if btn is not None:
            btn.setChecked(True)
        self.canvas.set_tool(tool)
        if tool == "crop" and self.canvas.crop_ratio:
            self.canvas.set_crop_ratio(self.canvas.crop_ratio)  # propone ya una zona
        self._sync_style()  # algunas herramientas tienen su propio color
        self._sync_crop_bar()

    # --- duplicar y ordenar ---------------------------------------------------------
    def contextMenuEvent(self, event) -> None:  # noqa: N802
        """Clic derecho en una anotación."""
        canvas = self.canvas
        pos = QPointF(canvas.mapFrom(self, event.pos()))
        if canvas.tool is not None or canvas.is_editing_text() or not canvas.rect().toRectF().contains(pos):
            return
        canvas.select(canvas._select_target(*canvas._to_image(pos)))
        if canvas._sel is None:
            return
        menu = QMenu(self)
        menu.addAction("Duplicar\tCtrl+D", canvas.duplicate_selected)
        menu.addSeparator()
        for where, name in (("front", "Traer al frente\tCtrl+Mayús+RePág"), ("up", "Subir\tCtrl+RePág"),
                            ("down", "Bajar\tCtrl+AvPág"), ("back", "Enviar al fondo\tCtrl+Mayús+AvPág")):
            menu.addAction(name, lambda w=where: canvas.reorder_selected(w))
        menu.addSeparator()
        menu.addAction("Eliminar\tSupr", canvas.delete_selected)
        menu.exec(event.globalPos())
        menu.deleteLater()

    # --- relleno, girar e imágenes encima -----------------------------------------
    def _show_fill_menu(self) -> None:
        menu = QMenu(self)
        current = self.canvas.fill
        known = [value for value, _name in FILLS]
        for value, name in FILLS:
            act = menu.addAction(name, lambda v=value: self._set_fill(v))
            act.setCheckable(True)
            act.setChecked(value == current)
        act = menu.addAction("Otro color…", self._pick_fill)
        act.setCheckable(True)
        act.setChecked(current not in known)
        menu.exec(self.btn_fill.mapToGlobal(self.btn_fill.rect().bottomLeft()))
        menu.deleteLater()

    def _pick_fill(self) -> None:
        current = self.canvas.fill
        col = QColorDialog.getColor(QColor(current if current.startswith("#") else self.canvas.color), self, "Color del relleno")
        if col.isValid():
            self._set_fill(col.name())

    def _set_fill(self, fill: str) -> None:
        self.canvas.set_fill(fill)
        selected = self.canvas._sel
        if fill and self.canvas.tool not in FILL_TYPES and (selected is None or selected["type"] not in FILL_TYPES):
            self._select_tool("rect")  # como al elegir un color: ya se puede dibujar
        self._sync_style()

    def _show_picture_menu(self) -> None:
        menu = QMenu(self)
        for how, name, icon_name in (("right", "Girar a la derecha\tCtrl+R", "redo"), ("left", "Girar a la izquierda\tCtrl+Mayús+R", "undo"),
                                     ("horizontal", "Voltear en horizontal\tCtrl+H", "flip"), ("vertical", "Voltear en vertical", "flip_v")):
            menu.addAction(icons.icon(icon_name, "#DCE3F5", 16), name, lambda h=how: self._turn(h))
        menu.addSeparator()
        menu.addAction(icons.icon("folder", "#DCE3F5", 16), "Poner otra imagen encima…", self._insert_picture)
        menu.addAction(icons.icon("copy", "#DCE3F5", 16), "Pegar imagen\tCtrl+V", self._paste_picture)
        menu.exec(self.btn_picture.mapToGlobal(self.btn_picture.rect().bottomLeft()))
        menu.deleteLater()

    def _turn(self, how: str) -> None:
        self._select_tool(None)
        self.canvas.turn(how)

    def _add_picture(self, picture: QImage | None, center: QPointF | None = None, missing: str = "") -> None:
        if picture is None or picture.isNull():
            self._show_flash(missing or "No se pudo leer la imagen", 3000)
            return
        self._select_tool(None)
        if center is None:  # en el centro de lo que se ve
            view = self.scroll.viewport()
            center = QPointF(*self.canvas._to_image(QPointF(self.canvas.mapFrom(view, view.rect().center()))))
        try:
            self.canvas.add_picture(picture, center)
        except OSError as exc:
            self._show_flash(str(exc), 3000)
            return
        self._show_flash("Arrástrala para moverla y tira de una esquina para cambiar su tamaño", 3000)

    def _insert_picture(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(self, "Poner otra imagen encima", os.path.dirname(self.path), PICTURE_FILTER)
        if path:
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            self._add_picture(reader.read())

    def _paste_picture(self) -> None:
        self._add_picture(picture_from_mime(QApplication.clipboard().mimeData()), missing="No hay ninguna imagen copiada")

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        pos = QPointF(self.canvas.mapFrom(self, event.position().toPoint()))
        self._add_picture(picture_from_mime(event.mimeData()), QPointF(*self.canvas._to_image(pos)))
        event.acceptProposedAction()

    # --- zoom -----------------------------------------------------------------
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._apply_view()
        return super().eventFilter(obj, event)

    def _apply_view(self) -> None:
        vp = self.scroll.viewport().size()
        total, margin = self._out_size(), framing.margin(self.canvas.image.size(), self.canvas.frame)
        iw, ih = max(1, total.width()), max(1, total.height())
        fit = min(vp.width() / iw, vp.height() / ih)
        self.fit_scale = max(0.02, min(2.0, fit))
        if self.fit_mode:
            scale = self.fit_scale
        else:
            scale = self.fit_scale * self.zoom_factor
        if self.fit_mode:
            self.canvas.setFixedSize(max(1, vp.width()), max(1, vp.height()))
            ox = (vp.width() - iw * scale) / 2.0
            oy = (vp.height() - ih * scale) / 2.0
            self.canvas.set_view(scale, QPointF(ox + margin * scale, oy + margin * scale))
        else:
            cw, ch = max(1, int(math.ceil(iw * scale))), max(1, int(math.ceil(ih * scale)))
            self.canvas.setFixedSize(cw, ch)
            self.canvas.set_view(scale, QPointF(margin * scale, margin * scale))
        self._update_info()

    def zoom_step(self, factor: float) -> None:
        base = 1.0 if self.fit_mode else self.zoom_factor
        new = base * factor
        if abs(new - 1.0) < 0.03:
            self.fit_mode = True
            self.zoom_factor = 1.0
        else:
            self.fit_mode = False
            self.zoom_factor = max(0.15, min(12.0, new))
        self._apply_view()

    def zoom_fit(self) -> None:
        self.fit_mode = True
        self.zoom_factor = 1.0
        self._apply_view()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_step(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
            event.accept()
            return
        super().wheelEvent(event)

    def _out_size(self) -> QSize:
        """Tamaño con el que se guarda, con el margen del fondo."""
        return framing.framed_size(self.canvas.image.size(), self.canvas.frame)

    def _update_info(self) -> None:
        scale = self.fit_scale if self.fit_mode else self.fit_scale * self.zoom_factor
        self.info_label.setText(f"{self._out_size().width()} × {self._out_size().height()}  ·  {int(round(scale * 100))} %")

    def _canvas_changed(self) -> None:
        self._dirty = True
        self.btn_undo.setEnabled(self.canvas.can_undo())
        self.btn_redo.setEnabled(self.canvas.can_redo())
        self._sync_cover_bar()

    # --- acciones ---------------------------------------------------------------
    def _show_flash(self, text: str, ms: int = 1800) -> None:
        self._flash.setText(text)
        self._flash.adjustSize()
        self._flash.move((self.width() - self._flash.width()) // 2, self.height() - self._flash.height() - 26)
        self._flash.show()
        self._flash.raise_()
        self._flash_timer.start(ms)

    def _flat(self) -> QImage:
        """La imagen tal como se ve, con recorte, anotaciones y fondo."""
        self.canvas.finish_text()
        if self.canvas.crop_sel is not None:
            self._apply_crop()
        return framing.apply(render_flat(self.canvas.image, self.canvas.annotations), self.canvas.frame)

    def _choose_frame(self) -> None:
        self.canvas.finish_text()
        if self.canvas.crop_sel is not None:
            self._apply_crop()
        dialog = FrameDialog(render_flat(self.canvas.image, self.canvas.annotations), self.canvas.frame, self)
        if dialog.exec():
            self.set_frame(dialog.frame_style())
        self.btn_frame.setChecked(self.canvas.frame is not None)
        dialog.deleteLater()

    def set_frame(self, frame: dict | None) -> None:
        self.canvas.frame = frame
        self.btn_frame.setChecked(frame is not None)
        self._dirty = True
        self.zoom_fit()
        self.canvas.update()

    # --- leer texto y ocultar datos ------------------------------------------------
    def _run_reader(self, work, on_done) -> None:
        """Lee la imagen tal como se ve ahora, sin bloquear la ventana."""
        self.canvas.finish_text()
        image = self.canvas.image
        # Sin el foco: lo oscurecido se lee peor
        pil = qimage_to_pil(render_flat(image, [a for a in self.canvas.annotations if a["type"] != "spot"]))

        readers = self.btn_ocr, self.btn_qr, self.btn_hide

        def finished(result, error: str) -> None:
            self._flash.hide()
            for button in readers:
                button.setEnabled(True)
            if error:
                dialogs.show_error(self, "No se pudo leer la imagen", error)
            elif self.canvas.image.cacheKey() != image.cacheKey():
                self._show_flash("La imagen ha cambiado mientras se leía. Vuelve a intentarlo.", 3500)
            else:
                on_done(result)

        for button in readers:
            button.setEnabled(False)
        self._show_flash("Leyendo la imagen…", 60000)
        ReadTask(lambda: work(pil), finished, self)

    def _read_text(self) -> None:
        def done(text: str) -> None:
            if text:
                TextDialog(text, self).exec()
            else:
                self._show_flash("No se ha encontrado texto en la imagen", 3000)

        self._run_reader(ocr.read_text, done)

    def _read_qr(self) -> None:
        def done(codes: list[str]) -> None:
            if codes:
                QrDialog(codes, self).exec()
            else:
                self._show_flash("No se ha encontrado ningún código QR en la imagen", 3000)

        self._run_reader(qr.read_codes, done)

    def _hide_sensitive(self) -> None:
        s = self.settings or config.Settings()
        types, words, style = sensitive.enabled(s.hide_skip), list(s.hide_words), s.hide_style
        if not types and not words:
            dialogs.show_info(self, "Nada que ocultar",
                              "No hay ningún tipo de dato elegido.\n\nActívalos en Ajustes → Ocultar datos sensibles.")
            return

        def done(matches: list) -> None:
            if not matches:
                self._show_flash("No se han detectado datos sensibles. Repásalo tú también: puede escaparse alguno.", 5000)
                return
            self._select_tool(None)
            self.canvas.add_covers([m.box for m in matches], style)
            self._show_flash(f"Ocultado: {sensitive.summary(matches)}. Revisa que no falte nada y pulsa Guardar.", 7000)

        self._run_reader(lambda image: sensitive.find(image, types, words), done)

    def _show_export_menu(self) -> None:
        menu = QMenu(self)
        for ext, name in IMAGE_FORMATS.items():
            menu.addAction(f"{name} (*{ext})", lambda e=ext: self.export_requested.emit(self._flat(), e))
        menu.exec(self.btn_export.mapToGlobal(self.btn_export.rect().bottomLeft()))

    def _print(self) -> None:
        self.print_requested.emit(self._flat())

    def _copy(self) -> None:
        flat = self._flat()
        ok = winapi.set_clipboard_image(qimage_to_pil(flat))
        self._show_flash("Imagen copiada al portapapeles" if ok else "No se pudo copiar al portapapeles")

    def _save(self) -> None:
        flat = self._flat()
        ok = flat.save(self.path, "PNG", 80)  # 80: poca compresión, sin perder calidad
        if not ok:
            dialogs.show_warning(self, "No se pudo guardar", f"No se pudo guardar la imagen en:\n{self.path}")
            return
        self._dirty = False
        editable = self._keep_editable()
        try:
            capture_service.update_capture_size(self.path, flat.width(), flat.height())
        except Exception:
            pass
        self.saved.emit(self.path)
        self._apply_view()
        if editable:
            self._show_flash("Cambios guardados")
        else:
            self._show_flash("Imagen guardada, pero las anotaciones no se podrán cambiar cuando la cierres.", 5000)

    def _keep_editable(self) -> bool:
        """Conserva aparte la imagen sin anotaciones, para poder cambiarlas otro día."""
        try:
            image, annotations = fix_covers(self.canvas.image, self.canvas.annotations)
            if self.canvas.frame or any(not a.get("fixed") for a in annotations):
                edits.save(self.path, edits.Edit(image, annotations, self.canvas.frame))
            else:
                edits.remove(self.path)  # el archivo ya tiene todo lo que hay
            return True
        except Exception:
            edits.remove(self.path)
            return False

    def _open_folder(self) -> None:
        try:
            import subprocess

            subprocess.Popen(["explorer", "/select,", os.path.normpath(self.path)])
        except Exception:
            try:
                os.startfile(os.path.dirname(self.path))  # type: ignore[attr-defined]
            except Exception:
                pass

    def _delete(self) -> None:
        confirm = True
        if self.settings is not None:
            confirm = bool(getattr(self.settings, "confirm_delete", True))
        if confirm:
            if not dialogs.ask_delete(
                self, "Eliminar captura",
                f"¿Eliminar esta captura?\n\n{os.path.basename(self.path)}\n\nEl archivo se enviará a la papelera de reciclaje.",
            ):
                return
        ok = _send_to_recycle_bin(self.path)
        if not ok:
            try:
                os.remove(self.path)
                ok = True
            except OSError:
                ok = False
        if not ok:
            dialogs.show_error(self, "No se pudo eliminar", "No se pudo eliminar el archivo.")
            return
        capture_service.remove_capture(self.path, delete_file=False)
        self._dirty = False
        self.deleted.emit(self.path)
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.canvas.finish_text()
        self.closed.emit(self.path)
        super().closeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        try:
            winapi.set_dark_titlebar(int(self.winId()))
        except Exception:
            pass
        self._apply_view()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        mods = event.modifiers()
        if (mods & Qt.KeyboardModifier.ControlModifier) and (
            event.key() == Qt.Key.Key_Y
            or (event.key() == Qt.Key.Key_Z and (mods & Qt.KeyboardModifier.ShiftModifier))
        ):
            self.canvas.redo()
            return
        if event.key() == Qt.Key.Key_Z and (mods & Qt.KeyboardModifier.ControlModifier):
            self.canvas.undo()
            return
        if event.key() == Qt.Key.Key_S and (mods & Qt.KeyboardModifier.ControlModifier):
            self._save()
            return
        if event.key() == Qt.Key.Key_P and (mods & Qt.KeyboardModifier.ControlModifier):
            self._print()
            return
        if event.key() == Qt.Key.Key_C and (mods & Qt.KeyboardModifier.ControlModifier):
            self._copy()
            return
        if event.key() == Qt.Key.Key_V and (mods & Qt.KeyboardModifier.ControlModifier):
            self._paste_picture()
            return
        if event.key() == Qt.Key.Key_R and (mods & Qt.KeyboardModifier.ControlModifier):
            self._turn("left" if mods & Qt.KeyboardModifier.ShiftModifier else "right")
            return
        if event.key() == Qt.Key.Key_H and (mods & Qt.KeyboardModifier.ControlModifier):
            self._turn("horizontal")
            return
        if event.key() == Qt.Key.Key_D and (mods & Qt.KeyboardModifier.ControlModifier):
            self.canvas.duplicate_selected()
            return
        if event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and (mods & Qt.KeyboardModifier.ControlModifier):
            up, whole = event.key() == Qt.Key.Key_PageUp, bool(mods & Qt.KeyboardModifier.ShiftModifier)
            self.canvas.reorder_selected(("front" if whole else "up") if up else ("back" if whole else "down"))
            return
        if self.canvas.tool == "crop":
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.canvas.crop_sel is not None:
                    self._apply_crop()
                return
            if event.key() == Qt.Key.Key_Escape:
                self._select_tool(None)
                return
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.canvas.delete_selected():
            return
        if event.key() == Qt.Key.Key_Escape and self.canvas._sel is not None:
            self.canvas.select(None)
            return
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        if not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)):
            tool_keys = {
                Qt.Key.Key_V: None, Qt.Key.Key_R: "rect", Qt.Key.Key_O: "ellipse", Qt.Key.Key_F: "arrow",
                Qt.Key.Key_L: "pen", Qt.Key.Key_T: "text", Qt.Key.Key_B: "bubble", Qt.Key.Key_C: "textbox",
                Qt.Key.Key_X: "crop", Qt.Key.Key_M: "marker", Qt.Key.Key_E: "eraser",
                Qt.Key.Key_P: "pixelate", Qt.Key.Key_N: "step", Qt.Key.Key_S: "redact",
                Qt.Key.Key_I: "line", Qt.Key.Key_K: "spot", Qt.Key.Key_D: "blur",
            }
            if event.key() in tool_keys:
                self._select_tool(tool_keys[event.key()])
                return
        super().keyPressEvent(event)


def _send_to_recycle_bin(path: str) -> bool:
    """Envía un archivo a la papelera de reciclaje con SHFileOperationW."""
    try:
        import ctypes
        import ctypes.wintypes as wt

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wt.HWND),
                ("wFunc", wt.UINT),
                ("pFrom", wt.LPCWSTR),
                ("pTo", wt.LPCWSTR),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wt.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wt.LPCWSTR),
            ]

        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x0040
        FOF_NOCONFIRMATION = 0x0010
        FOF_NOERRORUI = 0x0400
        FOF_SILENT = 0x0004
        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = FO_DELETE
        op.pFrom = os.path.normpath(path) + "\0\0"
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)
    except Exception:
        return False
