"""La línea de tiempo del editor de vídeo: los clips en fila, con su película y su sonido.

Debajo, una barra por cada zona oculta, que dice cuándo se tapa.
"""
from __future__ import annotations

import math
from bisect import bisect_right

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..i18n import language, tr
from ..video_edit import MIN_CLIP, Clip, Montage, Zone
from . import icons, theme
from .motion import STEP, Tween
from .theme import head_font, qcolor
from .video_player import PEAKS

SIDE = 18  # margen a cada lado
RULER = 28
FILM, WAVE = 56, 26
TOP = RULER + 6
BOTTOM = TOP + FILM + WAVE
LANE = 20  # alto de cada fila de zonas ocultas
LANES = 3
HANDLE = 11  # ancho de los tiradores del clip elegido
_TICKS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600)
MAX_SCALE = 400.0  # píxeles por segundo: cada imagen, unos 13


def speed_text(speed: float) -> str:
    text = f"{speed:g}"
    return "×" + (text if language() == "en" else text.replace(".", ","))


def clock_text(seconds: float, tenths: bool = True) -> str:
    """0:07,4 en español y 0:07.4 en inglés."""
    value = int(max(0.0, seconds) * 10 + 0.5)
    minutes, rest = divmod(value, 600)
    text = f"{minutes // 60}:{minutes % 60:02d}" if minutes >= 60 else str(minutes)
    text += f":{rest // 10:02d}"
    return text + ("." if language() == "en" else ",") + str(rest % 10) if tenths else text


class Timeline(QWidget):
    seeked = Signal(float)  # segundo del montaje al que se lleva el cursor
    selected = Signal(int)  # clip elegido; -1: ninguno
    trimming = Signal(float)  # segundo del original que hay en el borde que se arrastra
    trimmed = Signal(int, float, float)  # clip, principio y final nuevos
    reordered = Signal(int, int)
    part_dragged = Signal(float, float, float)  # principio y final de la parte que se elige, y el borde que se mueve
    part_chosen = Signal(float, float)
    zone_selected = Signal(int)
    zone_dragged = Signal(int, object)  # la zona como va quedando, sin soltar todavía
    zone_changed = Signal(int, object)
    view_changed = Signal()  # zoom o desplazamiento

    def __init__(self, montage: Montage, aspect: float, audio: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self.montage = montage
        self.audio = audio
        self.position = 0.0
        self.zoom = 1.0  # 1: cabe todo
        self.offset = 0.0  # píxeles desplazados
        self._tile = max(24.0, FILM * aspect)
        self._times: list[float] = []
        self._thumbs: list[QImage] = []
        self._peaks = b""
        self._mode = ""  # seek, press, move, left, right, part, part_left, part_right, zone, zone_left o zone_right
        self.selecting = False  # arrastrar elige una parte
        self._part: tuple[float, float] | None = None  # la que se está eligiendo
        self._anchor = 0.0  # su borde fijo
        self._press = QPointF()
        self._grab = 0.0  # segundos entre el principio del clip y el ratón
        self._clip = -1
        self._to = -1
        self._preview: Clip | None = None
        self._zone: Zone | None = None  # como va quedando la que se arrastra
        self._held = 0.0  # escala fija mientras se arrastra
        self._shift: list[float] = []  # segundos que le faltan a cada clip para llegar a su sitio
        self._from: list[float] = []
        self._slide = Tween(self, self._slid, STEP, 1.0)
        self.setFixedHeight(BOTTOM + 8)
        self.setMinimumWidth(300)
        self.setMouseTracking(True)
        self.setAccessibleName(tr("Línea de tiempo"))
        theme.notifier.changed.connect(self.update)

    # --- datos
    def add_thumb(self, t: float, image: QImage) -> None:
        i = bisect_right(self._times, t)
        self._times.insert(i, t)
        self._thumbs.insert(i, image)
        self.update()

    def set_peaks(self, peaks: bytes) -> None:
        self._peaks = peaks
        self.update()

    def set_position(self, t: float, follow: bool = False) -> None:
        self.position = t
        if follow:
            x = self.x_of(t)
            if x > self.width() - SIDE or x < SIDE:
                self.set_offset(self.offset + x - SIDE - 40)
        self.update()

    def refresh(self) -> None:
        """Tras cambiar el montaje."""
        self.setFixedHeight(BOTTOM + 8 + LANE * (max(self._lanes(), default=-1) + 1))
        self.set_offset(self.offset)
        self.update()

    # --- medidas
    @property
    def scale(self) -> float:
        """Píxeles por segundo."""
        if self._held:
            return self._held
        fit = (self.width() - 2 * SIDE) / max(MIN_CLIP, self.montage.total)
        return min(max(fit, MAX_SCALE), fit * self.zoom)

    def x_of(self, t: float) -> float:
        return SIDE + t * self.scale - self.offset

    def time_at(self, x: float) -> float:
        return min(self.montage.total, max(0.0, (x - SIDE + self.offset) / self.scale))

    def overflow(self) -> int:
        """Píxeles que no caben a lo ancho."""
        return max(0, round(self.montage.total * self.scale - (self.width() - 2 * SIDE)))

    def set_offset(self, offset: float) -> None:
        self.offset = float(max(0, min(self.overflow(), offset)))
        self.view_changed.emit()
        self.update()

    def max_zoom(self) -> float:
        return max(1.0, MAX_SCALE * max(MIN_CLIP, self.montage.total) / (self.width() - 2 * SIDE))

    def set_zoom(self, zoom: float, x: float | None = None) -> None:
        """Acerca o aleja sin mover lo que hay bajo `x` (de serie, el cursor)."""
        x = self.x_of(self.position) if x is None else x
        t = self.time_at(x)
        self.zoom = max(1.0, min(self.max_zoom(), zoom))
        self.set_offset(SIDE + t * self.scale - x)

    def _rects(self) -> list[QRectF]:
        """Dónde está ahora mismo cada clip."""
        clips, scale = self.montage.clips, self.scale
        out, t = [], 0.0
        order = self._order()
        begin = {}
        for i in order:
            begin[i] = t
            t += clips[i].length
        for i, clip in enumerate(clips):
            at, length = begin[i], clip.length
            if self._preview is not None:
                if i == self._clip:
                    at += (self._preview.start - clip.start) / clip.speed
                    length = self._preview.length
                elif i > self._clip:
                    at += self._preview.length - clip.length
            if self._shift and i < len(self._shift):
                at += self._shift[i] * (1 - self._slide.value)
            out.append(QRectF(SIDE + at * scale - self.offset, TOP, length * scale, FILM + WAVE))
        if self._mode == "move":
            rect = out[self._clip]
            rect.moveLeft(self._mouse.x() - self._grab * scale)
            rect.translate(0, -5)
        return out

    def _lanes(self) -> list[int]:
        """En qué fila va cada zona: las que coinciden en el tiempo, en filas distintas."""
        free, out = [0.0] * LANES, [0] * len(self.montage.zones)
        for i, zone in sorted(enumerate(self.montage.zones), key=lambda item: item[1].start):
            lane = next((n for n, end in enumerate(free) if end <= zone.start + 1e-6), LANES - 1)
            out[i], free[lane] = lane, max(free[lane], zone.end)
        return out

    def _bars(self) -> list[tuple[int, int, QRectF, bool, bool]]:
        """(zona, clip, sitio, si empieza ahí, si acaba ahí): una zona sale en todos los clips que la tienen."""
        out, rects = [], self._rects()
        for z, lane in enumerate(self._lanes()):
            zone = self._zone if self._zone is not None and z == self._clip else self.montage.zones[z]
            for i, clip in enumerate(self.montage.clips):
                clip = self._preview if self._preview is not None and i == self._clip else clip
                a, b = max(zone.start, clip.start), min(zone.end, clip.end)
                if b - a > 1e-6:
                    k, left = self.scale / clip.speed, rects[i].left()
                    out.append((z, i, QRectF(left + (a - clip.start) * k + 1, BOTTOM + 5 + lane * LANE, (b - a) * k - 2, LANE - 4),
                                a == zone.start, b == zone.end))
        return out

    def _order(self) -> list[int]:
        order = list(range(len(self.montage.clips)))
        if self._mode == "move" and self._to >= 0:
            order.insert(self._to, order.pop(self._clip))
        return order

    def _slid(self, value: float) -> None:
        if value >= 1:
            self._shift = []
        self.update()

    def _glide(self, before: dict[int, float]) -> None:
        """Los clips van solos a su sitio desde `before` (clip → píxel)."""
        self._shift = []
        now = self._rects()
        self._shift = [(before.get(i, r.left()) - r.left()) / self.scale for i, r in enumerate(now)]
        self._slide.go(1.0, 0.0)

    # --- ratón
    def _hit(self, pos: QPointF) -> tuple[str, int]:
        if self.selecting:
            return "part", -1
        if pos.y() < TOP - 2:
            return "seek", -1
        if self.montage.part is not None and pos.y() <= BOTTOM + 2:
            for t, where, inward in zip(self.montage.part, ("part_left", "part_right"), (1, -1)):
                if -6 <= (pos.x() - self.x_of(t)) * inward <= HANDLE:
                    return where, -1
        if pos.y() > BOTTOM + 2:
            for z, i, r, starts, ends in sorted(self._bars(), key=lambda bar: bar[0] != self.montage.zone):
                if r.top() - 2 <= pos.y() <= r.bottom() + 2 and r.left() - 4 <= pos.x() <= r.right() + 4:
                    edge = min(9.0, r.width() / 3)
                    self._bar_clip = i
                    if z == self.montage.zone and starts and pos.x() <= r.left() + edge:
                        return "zone_left", z
                    if z == self.montage.zone and ends and pos.x() >= r.right() - edge:
                        return "zone_right", z
                    return "zone", z
            return "", -1
        rects = self._rects()
        i = self.montage.selected
        if 0 <= i < len(rects):
            r = rects[i]
            inside = min(HANDLE, r.width() / 3)
            if abs(pos.x() - r.left()) <= 5 or 0 <= pos.x() - r.left() <= inside:
                return "left", i
            if abs(pos.x() - r.right()) <= 5 or 0 <= r.right() - pos.x() <= inside:
                return "right", i
        for i, r in enumerate(rects):
            if r.left() <= pos.x() < r.right():
                return "press", i
        return "", -1

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        self._mouse = self._press = pos
        self._mode, self._clip = self._hit(pos)
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._mode, self._clip = "part", -1
        if self._mode.startswith("part"):
            a, b = self.montage.part or (0.0, 0.0)
            self._anchor = {"part_left": b, "part_right": a}.get(self._mode, self.time_at(pos.x()))
        elif self._mode == "seek":
            self.seeked.emit(self.time_at(pos.x()))
        elif self._mode == "press":
            self._grab = (pos.x() - self._rects()[self._clip].left()) / self.scale
            self.selected.emit(self._clip)
        elif self._mode in ("left", "right"):
            self._held = self.scale
            self._preview = self.montage.clips[self._clip]
        elif self._mode.startswith("zone"):
            self._zone = self.montage.zones[self._clip]
            self.zone_selected.emit(self._clip)
        else:
            self.selected.emit(-1)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = self._mouse = event.position()
        if self._mode == "seek":
            self.seeked.emit(self.time_at(pos.x()))
        elif self._mode.startswith("part"):
            if abs(pos.x() - self._press.x()) > 3 or self._part is not None:
                t = self.time_at(pos.x())
                self._part = min(t, self._anchor), max(t, self._anchor)
                self.part_dragged.emit(*self._part, t)
        elif self._mode in ("left", "right"):
            clip = self.montage.clips[self._clip]
            delta = (pos.x() - self._press.x()) / self.scale * clip.speed
            left = self._mode == "left"
            self._preview = self.montage.trimmed(self._clip, clip.start + delta if left else clip.start,
                                                 clip.end if left else clip.end + delta)
            self.trimming.emit(self._preview.start if left else self._preview.end - 0.02)
        elif self._mode.startswith("zone") and pos != self._press:
            self._drag_zone(pos)
        elif self._mode == "press" and abs(pos.x() - self._press.x()) > 6 and len(self.montage.clips) > 1:
            self._held = self.scale
            self._mode, self._to = "move", self._clip
        if self._mode == "move":
            self._drag(pos)
        if not self._mode:
            what = self._hit(pos)[0]
            if what.startswith("part"):
                what = "left"
            self.setCursor({"left": Qt.CursorShape.SizeHorCursor, "right": Qt.CursorShape.SizeHorCursor,
                            "zone_left": Qt.CursorShape.SizeHorCursor, "zone_right": Qt.CursorShape.SizeHorCursor,
                            "press": Qt.CursorShape.PointingHandCursor, "zone": Qt.CursorShape.PointingHandCursor}.get(what, Qt.CursorShape.ArrowCursor))
        self.update()

    def _drag_zone(self, pos: QPointF) -> None:
        zone, m = self.montage.zones[self._clip], self.montage
        if self._mode == "zone":
            if abs(pos.x() - self._press.x()) > 4 or self._zone != zone:
                delta = (pos.x() - self._press.x()) / self.scale * m.clips[self._bar_clip].speed
                self._zone = m.zone_shifted(self._clip, delta)
        else:
            at = m.locate(self.time_at(pos.x()))[1]
            left = self._mode == "zone_left"
            if (at < zone.end) if left else (at > zone.start):
                self._zone = m.zone_between(self._clip, at if left else zone.start, zone.end if left else at)
        self.zone_dragged.emit(self._clip, self._zone)

    def _drag(self, pos: QPointF) -> None:
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        clips = self.montage.clips
        center = (pos.x() - SIDE + self.offset) / self.scale - self._grab + clips[self._clip].length / 2
        to, t = 0, 0.0
        for i, clip in enumerate(clips):
            if i != self._clip:
                to += center > t + clip.length / 2
                t += clip.length
        if to != self._to:
            before = {i: r.left() for i, r in enumerate(self._rects())}
            self._to = to
            self._glide(before)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        mode, clip, preview, to, zone = self._mode, self._clip, self._preview, self._to, self._zone
        if mode.startswith("part"):
            part = self._part
            self._reset()
            if part is not None:
                self.part_chosen.emit(*part)
            else:
                self.seeked.emit(self.time_at(event.position().x()))
        elif mode == "move":
            before = {i: r.left() for i, r in enumerate(self._rects())}
            order = self._order()
            self._reset()
            self.reordered.emit(clip, to)
            self._glide({new: before[old] for new, old in enumerate(order)})
        elif mode in ("left", "right"):
            changed = preview != self.montage.clips[clip]
            self._reset()
            if changed:
                self.trimmed.emit(clip, preview.start, preview.end)
        elif mode.startswith("zone"):
            changed = zone != self.montage.zones[clip]
            self._reset()
            if changed:
                self.zone_changed.emit(clip, zone)
            else:
                self.seeked.emit(self.time_at(event.position().x()))
        elif mode == "press":
            self._reset()
            self.seeked.emit(self.time_at(event.position().x()))
        else:
            self._reset()
        self.mouseMoveEvent(event)

    def _reset(self) -> None:
        self._mode, self._clip, self._to = "", -1, -1
        self._preview, self._zone, self._part, self._held, self._shift = None, None, None, 0.0, []
        self.unsetCursor()
        self.update()

    def cancel_drag(self) -> bool:
        """Esc a mitad de un arrastre: todo se queda como estaba."""
        busy = self._mode in ("move", "left", "right") or self._mode.startswith(("zone", "part"))
        if busy:
            self._reset()
        return busy

    @property
    def busy(self) -> bool:
        return bool(self._mode)

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y() or event.angleDelta().x()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_zoom(self.zoom * 1.25 ** (delta / 120), event.position().x())
        else:
            self.set_offset(self.offset - delta)
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.set_zoom(self.zoom)

    # --- pintura
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self._paint_ruler(p)
        rects = self._rects()
        on_top = self._clip if self._mode in ("move", "left", "right") else self.montage.selected
        for i in sorted(range(len(rects)), key=lambda i: i == on_top):
            if rects[i].right() >= 0 and rects[i].left() <= self.width():
                clip = self._preview if self._preview is not None and i == self._clip else self.montage.clips[i]
                self._paint_clip(p, rects[i], clip, i == self.montage.selected, self._mode == "move" and i == self._clip)
        if self._mode != "move":
            self._paint_part(p)
            self._paint_zones(p)
        if self._mode not in ("move", "left", "right"):
            self._paint_cursor(p)
        p.end()

    def _paint_ruler(self, p: QPainter) -> None:
        scale, end = self.scale, self.montage.total
        step = next((s for s in _TICKS if s * scale >= 64), _TICKS[-1])
        p.setFont(head_font(12))
        first = max(0, int((self.offset - SIDE) / scale / step))
        for k in range(first, int(end / step + 1e-6) + 1):
            x = self.x_of(k * step)
            if x > self.width():
                break
            p.setPen(QPen(qcolor("control"), 1))
            p.drawLine(QPointF(x, RULER - 6), QPointF(x, RULER - 1))
            p.setPen(qcolor("text2"))
            p.drawText(QRectF(x - 40, 2, 80, RULER - 10), Qt.AlignmentFlag.AlignCenter, clock_text(k * step, step < 1))

    def _paint_clip(self, p: QPainter, rect: QRectF, clip: Clip, chosen: bool, lifted: bool) -> None:
        r = rect.adjusted(1, 0, -1, 0) if rect.width() > 6 else QRectF(rect)
        shape = QPainterPath()
        shape.addRoundedRect(r, 5, 5)
        p.save()
        if lifted:
            p.fillPath(shape.translated(0, 6), QColor(0, 0, 0, 70))
        p.setClipPath(shape)
        p.fillRect(r, qcolor("sunk"))
        # Dentro de un clip, los píxeles por segundo del original dependen de su velocidad
        self._paint_film(p, QRectF(r.left(), r.top(), r.width(), FILM), rect.left(), clip)
        self._paint_wave(p, QRectF(r.left(), r.top() + FILM, r.width(), WAVE), rect.left(), clip)
        self._paint_label(p, r, clip)
        p.restore()
        if chosen:
            self._paint_frame(p, r)

    @staticmethod
    def _paint_frame(p: QPainter, r: QRectF) -> None:
        """Lo elegido: marco amarillo con un tirador a cada lado."""
        shape = QPainterPath()
        shape.addRoundedRect(r, 5, 5)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(qcolor("accent"), 3))
        p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 4, 4)
        if r.width() > 3 * HANDLE:
            p.save()
            p.setClipPath(shape)
            for x in (r.left(), r.right() - HANDLE):
                p.fillRect(QRectF(x, r.top(), HANDLE, r.height()), qcolor("accent"))
                p.setPen(QPen(qcolor("on_accent"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(x + HANDLE / 2, r.center().y() - 8), QPointF(x + HANDLE / 2, r.center().y() + 8))
            p.restore()

    def _paint_part(self, p: QPainter) -> None:
        """La parte elegida, con lo demás apagado."""
        part = self._part or self.montage.part
        if part is None:
            return
        a, b = (self.x_of(t) for t in part)
        veil = qcolor("panel", 0.6)
        p.fillRect(QRectF(QPointF(0, TOP), QPointF(a, BOTTOM)), veil)
        p.fillRect(QRectF(QPointF(b, TOP), QPointF(self.width(), BOTTOM)), veil)
        self._paint_frame(p, QRectF(QPointF(a, TOP), QPointF(b, BOTTOM)))

    def _paint_film(self, p: QPainter, r: QRectF, left: float, clip: Clip) -> None:
        """Cuadros anclados al original: al recortar no se mueven, solo se tapan."""
        if not self._thumbs:
            return
        scale, tile = self.scale / clip.speed, self._tile
        zero = left - clip.start * scale  # donde caería el segundo 0 del original
        k = math.floor((max(0.0, r.left()) - zero) / tile)
        while (x := zero + k * tile) < min(r.right(), self.width()):
            t = max(clip.start, k * tile / scale)
            image = self._thumbs[max(0, bisect_right(self._times, t + 0.01) - 1)]
            p.drawImage(QRectF(x, r.top(), tile + 0.5, FILM), image)
            k += 1

    def _paint_wave(self, p: QPainter, r: QRectF, left: float, clip: Clip) -> None:
        middle = r.center().y()
        loud = self.audio and not clip.muted
        p.setPen(QPen(qcolor("control"), 1))
        p.drawLine(QPointF(r.left(), middle), QPointF(r.right(), middle))
        if not loud or not self._peaks:
            return
        p.setPen(QPen(qcolor("text2"), 2))
        scale = self.scale / clip.speed
        zero = left - clip.start * scale
        k = math.floor((max(0.0, r.left()) - zero) / 3)
        while (x := zero + k * 3) < min(r.right(), self.width()):
            i = max(0, int(k * 3 / scale * PEAKS))
            level = max(self._peaks[i: max(i + 1, int((k + 1) * 3 / scale * PEAKS))], default=0)
            half = min(1.0, (level / 255) ** 0.6) * (WAVE / 2 - 3)
            if half > 0.5:
                p.drawLine(QPointF(x, middle - half), QPointF(x, middle + half))
            k += 1

    def _paint_label(self, p: QPainter, r: QRectF, clip: Clip) -> None:
        silent = self.audio and clip.muted
        text = clock_text(clip.length) + (f"  {speed_text(clip.speed)}" if clip.speed != 1 else "")
        p.setFont(head_font(12))
        width = p.fontMetrics().horizontalAdvance(text) + 12 + (18 if silent else 0)
        if r.width() < width + 2 * HANDLE + 8:
            if not silent or r.width() < 46:
                return
            text, width = "", 24
        box = QRectF(r.left() + HANDLE + 4, r.top() + 6, width, 19)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("float"))
        p.drawRoundedRect(box, 3, 3)
        if silent:
            p.drawPixmap(box.topLeft() + QPointF(5, 2.5), icons.pixmap("mute", "float_text", 14))
        p.setPen(qcolor("float_text"))
        p.drawText(box.adjusted(23 if silent else 6, 1, 0, 0), Qt.AlignmentFlag.AlignVCenter, text)

    def _paint_zones(self, p: QPainter) -> None:
        for z, _i, r, starts, ends in self._bars():
            chosen = z == self.montage.zone
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor("accent" if chosen else "control"))
            p.drawRoundedRect(r, 4, 4)
            ink = "on_accent" if chosen else "bg"
            zone = self.montage.zones[z]
            if r.width() > 40:
                p.drawPixmap(r.topLeft() + QPointF(9, 1), icons.pixmap(zone.style, ink, 14))
            if chosen and r.width() > 24:
                p.setPen(QPen(qcolor(ink), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                for x, there in ((r.left() + 4, starts), (r.right() - 4, ends)):
                    if there:
                        p.drawLine(QPointF(x, r.top() + 4), QPointF(x, r.bottom() - 4))

    def _paint_cursor(self, p: QPainter) -> None:
        x, bottom = self.x_of(self.position), self.height() - 3
        p.setPen(QPen(qcolor("panel"), 5))
        p.drawLine(QPointF(x, RULER), QPointF(x, bottom))
        p.setPen(QPen(qcolor("text"), 2))
        p.drawLine(QPointF(x, RULER - 4), QPointF(x, bottom))
        head = QPainterPath()
        head.moveTo(x - 6.5, RULER - 13)
        for dx, y in ((6.5, RULER - 13), (6.5, RULER - 6), (0, RULER + 1), (-6.5, RULER - 6)):
            head.lineTo(x + dx, y)
        head.closeSubpath()
        p.fillPath(head, qcolor("text"))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(900, self.height())
