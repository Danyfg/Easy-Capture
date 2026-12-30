"""Presentación de una captura: fondo, margen, sombra y esquinas redondeadas."""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QTransform

from .i18n import tr

# Un color: liso. Varios: degradado en diagonal. Ninguno: transparente.
BACKGROUNDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "transparent": ("Transparente", ()),
    "white": ("Blanco", ("#FFFFFF",)),
    "gray": ("Gris claro", ("#E8EBF1",)),
    "dark": ("Oscuro", ("#161B28",)),
    "ocean": ("Océano", ("#2E6BFF", "#35D0E0")),
    "violet": ("Violeta", ("#5D5FEF", "#C869F0")),
    "sunset": ("Atardecer", ("#FF6A5B", "#FFB547")),
    "candy": ("Rosa", ("#FF7EB6", "#8F7BFF")),
    "forest": ("Bosque", ("#0F9D7A", "#9BD85A")),
    "night": ("Noche", ("#1B2145", "#5B3A8E")),
}
DEFAULT = {"background": "ocean", "padding": 8, "radius": 2, "shadow": 50}
MAX_PADDING, MAX_RADIUS = 25, 12  # % del lado corto de la captura
MAX_SIDE = 32767  # el límite de Qt


def colors(background: str) -> tuple[str, ...]:
    """Colores de un fondo de la lista o de uno propio (#rrggbb)."""
    if background in BACKGROUNDS:
        return BACKGROUNDS[background][1]
    return (background,) if QColor(background).isValid() else ("#FFFFFF",)


def is_plain(frame: dict | None) -> bool:
    return not frame or (frame["padding"] <= 0 and frame["radius"] <= 0)


def margin(size: QSize, frame: dict | None) -> int:
    if is_plain(frame):
        return 0
    wanted = round(min(size.width(), size.height()) * frame["padding"] / 100)
    return max(0, min(wanted, (MAX_SIDE - max(size.width(), size.height())) // 2))


def framed_size(size: QSize, frame: dict | None) -> QSize:
    m = margin(size, frame)
    return QSize(size.width() + 2 * m, size.height() + 2 * m)


def outline(size: QSize, frame: dict) -> QPainterPath:
    """Contorno de la captura, con su origen en (0, 0)."""
    r = min(size.width(), size.height()) * frame["radius"] / 100
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size.width(), size.height()), r, r)
    return path


@lru_cache(maxsize=6)
def _shadow(width: int, height: int, m: int, radius: float, strength: int) -> QImage:
    """Sombra del conjunto, a escala reducida: es borrosa y al ampliarla no se nota."""
    blur = m * 0.3
    k = max(1.0, blur / 5, max(width, height) / 4000)
    size = max(1, round((width + 2 * m) / k)), max(1, round((height + 2 * m) / k))
    mask = Image.new("L", size, 0)
    drop = m * 0.16
    ImageDraw.Draw(mask).rounded_rectangle(
        [m / k, (m + drop) / k, (m + width) / k, (m + drop + height) / k], radius / k, fill=round(255 * strength / 100 * 0.8))
    mask = mask.filter(ImageFilter.GaussianBlur(blur / k))
    data = mask.tobytes()
    return QImage(data, *size, size[0], QImage.Format.Format_Alpha8).convertToFormat(
        QImage.Format.Format_ARGB32_Premultiplied)


def paint_backdrop(p: QPainter, size: QSize, frame: dict, checker: bool = False) -> None:
    """Pinta fondo y sombra; la captura ocupa desde (0, 0) y el margen queda alrededor."""
    m = margin(size, frame)
    total = QRectF(-m, -m, size.width() + 2 * m, size.height() + 2 * m)
    tones = colors(frame["background"])
    if len(tones) == 1:
        p.fillRect(total, QColor(tones[0]))
    elif tones:
        gradient = QLinearGradient(total.topLeft(), total.bottomRight())
        for i, tone in enumerate(tones):
            gradient.setColorAt(i / (len(tones) - 1), QColor(tone))
        p.fillRect(total, QBrush(gradient))
    elif checker:
        # Damero, solo para que se note en pantalla que es transparente
        tile = QImage(2, 2, QImage.Format.Format_RGB888)
        tile.fill(QColor("#F4F6FA"))
        tile.setPixelColor(0, 0, QColor("#C3C9D6"))
        tile.setPixelColor(1, 1, QColor("#C3C9D6"))
        side = max(2.0, min(size.width(), size.height()) * 0.025)
        brush = QBrush(tile)
        brush.setTransform(QTransform.fromScale(side, side))
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.fillRect(total, brush)
        p.restore()
    if m and frame["shadow"] > 0:
        radius = min(size.width(), size.height()) * frame["radius"] / 100
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(total, _shadow(size.width(), size.height(), m, radius, int(frame["shadow"])))
        p.restore()


def apply(image: QImage, frame: dict | None) -> QImage:
    """La captura con su presentación. Con fondo transparente, el resultado tiene transparencia."""
    if is_plain(frame):
        return image
    size, m = image.size(), margin(image.size(), frame)
    clear = not colors(frame["background"])
    fmt = QImage.Format.Format_ARGB32_Premultiplied if clear else QImage.Format.Format_RGB888
    out = QImage(framed_size(size, frame), fmt)
    if out.isNull():
        raise MemoryError(tr("La imagen resultante es demasiado grande."))
    out.fill(Qt.GlobalColor.transparent if clear else Qt.GlobalColor.white)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.translate(m, m)
    paint_backdrop(p, size, frame)
    if frame["radius"] > 0:
        # Como textura: así el borde redondeado queda suave
        p.fillPath(outline(size, frame), QBrush(image))
    else:
        p.drawImage(QPointF(0, 0), image)
    p.end()
    return out


def flatten(image: QImage) -> QImage:
    """Sin transparencia: lo transparente pasa a blanco."""
    if not image.hasAlphaChannel():
        return image.convertToFormat(QImage.Format.Format_RGB888)
    out = QImage(image.size(), QImage.Format.Format_RGB888)
    out.fill(Qt.GlobalColor.white)
    p = QPainter(out)
    p.drawImage(0, 0, image)
    p.end()
    return out
