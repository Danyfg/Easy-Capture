"""Exportación de capturas (PDF, JPG, WebP, PNG) y vídeos (MP4, GIF) y paginado para imprimir."""
from __future__ import annotations

import os
import shutil
from fractions import Fraction
from pathlib import Path
from typing import Callable

from PIL import Image
from PySide6.QtCore import QMarginsF, QRectF
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter, QPdfWriter

from .framing import flatten
from .i18n import tr
from .video_edit import Cut, VideoError, render

IMAGE_FORMATS = {".pdf": "Documento PDF", ".jpg": "Imagen JPG", ".webp": "Imagen WebP", ".png": "Imagen PNG"}
VIDEO_FORMATS = {".mp4": "Vídeo MP4", ".gif": "GIF animado"}

MARGIN_MM = 10
_MAX_SIDE = {".jpg": 65535, ".webp": 16383}
GIF_FPS = Fraction(25, 2)  # 8 centésimas exactas por imagen, la unidad del formato GIF
GIF_WIDTH = 960

Progress = Callable[[float], bool]  # recibe 0-1; devuelve False para cancelar


class ExportError(Exception):
    """Mensaje pensado para enseñárselo al usuario."""


class ExportCancelled(Exception):
    pass


# --- páginas (PDF e impresora) ------------------------------------------------
def _uniform_row(image: QImage, y: int) -> bool:
    row = bytes(image.constScanLine(y))[: image.width() * 3]
    return row == row[:3] * image.width()


def split_rows(image: QImage, page_rows: int) -> list[tuple[int, int]]:
    """Trocea una captura larga; corta por una fila lisa para no partir el texto."""
    if image.format() != QImage.Format.Format_RGB888:
        image = image.convertToFormat(QImage.Format.Format_RGB888)
    page_rows = max(1, page_rows)
    top, height, parts = 0, image.height(), []
    while height - top > page_rows:
        limit = top + page_rows
        cut = next((y for y in range(limit, limit - page_rows // 6, -1) if _uniform_row(image, y)), limit)
        parts.append((top, cut))
        top = cut
    parts.append((top, height))
    return parts


def orientation_for(image: QImage) -> QPageLayout.Orientation:
    wide = image.width() > image.height()
    return QPageLayout.Orientation.Landscape if wide else QPageLayout.Orientation.Portrait


def paint_pages(device, image: QImage, first: int = 1, last: int = 0) -> int:
    """Dibuja la captura en un PDF o impresora, en las páginas que haga falta. Devuelve cuántas."""
    image = flatten(image)  # en papel, lo transparente es blanco
    dpi = device.resolution()
    area = device.pageLayout().paintRectPixels(dpi)
    # Ajustada al ancho, sin ampliar las capturas pequeñas por encima de su tamaño natural
    scale = min(area.width() / image.width(), dpi / 96)
    rows = int(area.height() / scale)
    if rows < image.height() <= rows * 1.25:
        scale, rows = area.height() / image.height(), image.height()  # mejor una página que un pico suelto
    parts = split_rows(image, rows)
    parts = parts[max(0, first - 1): last or None]
    if not parts:
        raise ExportError(tr("La captura no tiene tantas páginas."))
    painter = QPainter()
    if not painter.begin(device):
        raise ExportError(tr("No se pudo crear el documento."))
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.LosslessImageRendering, True)
        width = image.width() * scale
        for i, (top, bottom) in enumerate(parts):
            if i and not device.newPage():
                raise ExportError(tr("No se pudo añadir una página al documento."))
            painter.drawImage(QRectF((area.width() - width) / 2, 0, width, (bottom - top) * scale), image,
                              QRectF(0, top, image.width(), bottom - top))
    finally:
        painter.end()
    return len(parts)


def _write_pdf(image: QImage, target: str) -> None:
    writer = QPdfWriter(target)
    writer.setResolution(300)
    writer.setCreator("Easy Capture")
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), orientation_for(image),
                                     QMarginsF(*[MARGIN_MM] * 4), QPageLayout.Unit.Millimeter))
    paint_pages(writer, image)


# --- imágenes -----------------------------------------------------------------
def _to_pil(image: QImage) -> Image.Image:
    if image.hasAlphaChannel():
        q = image.convertToFormat(QImage.Format.Format_RGBA8888)
        return Image.frombuffer("RGBA", (q.width(), q.height()), bytes(q.constBits()), "raw", "RGBA", q.bytesPerLine(), 1)
    q = image.convertToFormat(QImage.Format.Format_RGB888)
    return Image.frombuffer("RGB", (q.width(), q.height()), bytes(q.constBits()), "raw", "RGB", q.bytesPerLine(), 1)


def _write_image(image: QImage, target: str, ext: str) -> None:
    if ext == ".pdf":
        _write_pdf(image, target)
        return
    limit = _MAX_SIDE.get(ext)
    if limit and max(image.width(), image.height()) > limit:
        other = "JPG, PDF o PNG" if ext == ".webp" and max(image.width(), image.height()) <= 65535 else "PDF o PNG"
        raise ExportError(tr("La captura es demasiado larga para {format} (máximo {limit} px). Usa {other}.", format=ext[1:].upper(), limit=limit, other=other))
    pil = _to_pil(flatten(image) if ext == ".jpg" else image)
    if ext == ".jpg":
        # Sin submuestreo de color: el texto de las capturas queda nítido
        pil.save(target, "JPEG", quality=92, subsampling=0, optimize=True)
    elif ext == ".webp":
        pil.save(target, "WEBP", quality=90, method=4)
    else:
        pil.save(target, "PNG")


# --- GIF ----------------------------------------------------------------------
def _gif_frames(source: str, progress: Callable[[float], None], palette=None):
    """Una pasada por el vídeo: sin `palette` calcula la paleta; con ella, da las imágenes."""
    import av
    from av.error import BlockingIOError as Again
    from av.error import EOFError as Finished
    from av.filter import Graph

    with av.open(source) as video:
        stream = video.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        length = float(stream.duration * stream.time_base) if stream.duration else 0
        graph = Graph()
        src = graph.add_buffer(template=stream)
        width = min(GIF_WIDTH, stream.codec_context.width)
        fps = graph.add("fps", str(GIF_FPS))
        scale = graph.add("scale", f"{width}:-1:flags=lanczos")
        sink = graph.add("buffersink")
        src.link_to(fps)
        fps.link_to(scale)
        if palette is None:
            last = graph.add("palettegen", "stats_mode=full")
            scale.link_to(last)
        else:
            colors = graph.add_buffer(width=palette.width, height=palette.height, format=palette.format,
                                      time_base=Fraction(1, 25))
            last = graph.add("paletteuse", "dither=bayer:bayer_scale=4:diff_mode=rectangle")
            scale.link_to(last, 0, 0)
            colors.link_to(last, 0, 1)
        last.link_to(sink)
        graph.configure()
        if palette is not None:
            palette.pts = 0
            colors.push(palette)
            colors.push(None)

        def ready():
            while True:
                try:
                    yield sink.pull()
                except (Again, Finished):
                    return

        for frame in video.decode(stream):
            if length and frame.time is not None:
                progress(min(1.0, frame.time / length))
            src.push(frame)
            yield from ready()
        src.push(None)
        yield from ready()


def _write_gif(source: str, target: str, progress: Callable[[float], None]) -> None:
    import av

    # Dos pasadas: así no hay que tener el vídeo entero en memoria
    palette = None
    for palette in _gif_frames(source, lambda v: progress(v * 0.4)):
        pass
    if palette is None:
        raise ExportError(tr("El vídeo no contiene imágenes."))
    with av.open(target, "w", format="gif", options={"loop": "0"}) as out:
        stream = None
        for index, frame in enumerate(_gif_frames(source, lambda v: progress(0.4 + v * 0.6), palette)):
            if stream is None:
                stream = out.add_stream("gif", rate=GIF_FPS)
                ctx = stream.codec_context
                ctx.width, ctx.height, ctx.pix_fmt = frame.width, frame.height, "pal8"
            frame.pts, frame.time_base = index, 1 / GIF_FPS
            out.mux(stream.encode(frame))
        if stream is None:
            raise ExportError(tr("El vídeo no contiene imágenes."))
        out.mux(stream.encode(None))


# --- entrada común --------------------------------------------------------------
def export(source: QImage | str | Cut, target: str, progress: Progress | None = None) -> str:
    """Exporta una imagen, la ruta de un vídeo o un vídeo editado; el formato lo decide la extensión.

    Se escribe en un archivo temporal y se cambia de nombre al final: si algo falla o se
    cancela, no queda un archivo a medias ni se pierde el que hubiera.
    """
    path = Path(target)
    ext = {".jpeg": ".jpg"}.get(path.suffix.lower(), path.suffix.lower())
    if ext not in (IMAGE_FORMATS if isinstance(source, QImage) else VIDEO_FORMATS):
        raise ExportError(tr("Formato no compatible: {suffix}", suffix=path.suffix))
    original = source.path if isinstance(source, Cut) else source
    if isinstance(original, str) and os.path.normcase(os.path.abspath(original)) == os.path.normcase(path.absolute()):
        raise ExportError(tr("Ese archivo es el propio vídeo original. Elige otro nombre o carpeta."))

    def step(value: float) -> None:
        if progress is not None and not progress(value):
            raise ExportCancelled

    temp = path.with_name(f"~{path.stem}.{os.getpid()}.tmp")
    middle = path.with_name(f"~{path.stem}.{os.getpid()}.mp4.tmp")
    try:
        step(0.0)
        try:
            if isinstance(source, QImage):
                _write_image(source, str(temp), ext)
            elif isinstance(source, Cut) and ext == ".mp4":
                render(source, str(temp), step)
            elif isinstance(source, Cut):
                render(source, str(middle), lambda v: step(v * 0.4))
                _write_gif(str(middle), str(temp), lambda v: step(0.4 + v * 0.6))
            elif ext == ".mp4":
                shutil.copyfile(source, temp)
            else:
                _write_gif(source, str(temp), step)
            step(1.0)
            os.replace(temp, path)
        except VideoError as exc:
            raise ExportError(str(exc)) from exc
        except PermissionError as exc:
            raise ExportError(tr("No se puede escribir ahí. Puede que el archivo esté abierto en otro programa "
                              "o que la carpeta esté protegida.")) from exc
    finally:
        temp.unlink(missing_ok=True)
        middle.unlink(missing_ok=True)
    return str(path)


def free_name(folder: str | Path, stem: str, ext: str) -> Path:
    """Nombre propuesto que no pisa ningún archivo."""
    target, n = Path(folder) / f"{stem}{ext}", 2
    while target.exists():
        target, n = Path(folder) / f"{stem} ({n}){ext}", n + 1
    return target
