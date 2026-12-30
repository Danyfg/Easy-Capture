"""Edición sencilla de vídeos: dividir, recortar, ordenar, quitar, acelerar y silenciar clips, y ocultar zonas.

Un montaje es una lista de tramos del vídeo original, que nunca se modifica: el resultado
se escribe siempre en otro archivo.
"""
from __future__ import annotations

import shutil
from bisect import bisect_right
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import accumulate, islice, pairwise
from typing import Callable, Iterable, Iterator

from PIL import Image, ImageFilter

from .i18n import tr
from .video_recorder import FPS, RATE, SAMPLE_BYTES, Mp4Writer, preload

MIN_CLIP = 0.1  # segundos: lo mínimo que puede durar un clip
MIN_ZONE = 12  # píxeles: lo mínimo que mide una zona oculta
SPEEDS = (0.5, 1.0, 1.5, 2.0, 4.0)
_EPS = 0.002  # los tiempos del MP4 están redondeados
_BLOCK = RATE // 25  # muestras de audio que se leen de una vez


class VideoError(Exception):
    """Mensaje pensado para enseñárselo al usuario."""


@dataclass(frozen=True)
class Clip:
    start: float  # segundos del vídeo original
    end: float
    muted: bool = False
    speed: float = 1.0

    @property
    def length(self) -> float:
        """Lo que dura en el resultado."""
        return (self.end - self.start) / self.speed


@dataclass(frozen=True)
class Zone:
    """Una parte de la imagen que se oculta durante un tiempo del vídeo original.

    Va con el original y no con el resultado: si se mueve el clip, la zona va con él.
    """

    x: int
    y: int
    width: int
    height: int
    start: float
    end: float
    style: str = "blur"  # blur, pixelate o redact

    def active(self, t: float) -> bool:
        return self.start - _EPS <= t < self.end - _EPS


@dataclass(frozen=True)
class Cut:
    """Lo que se exporta: qué tramos del vídeo y en qué orden."""

    path: str
    clips: tuple[Clip, ...]
    zones: tuple[Zone, ...] = ()


@dataclass(frozen=True)
class VideoInfo:
    width: int
    height: int
    duration: float
    fps: int
    audio: bool
    phase: float = 0.0  # lo que se retrasan las imágenes respecto a 1/fps, 2/fps…: el sonido las desplaza un poco


def _open(path: str):
    preload()
    import av

    return av.open(path)


def read_info(path: str) -> VideoInfo:
    try:
        with _open(path) as video:
            if not video.streams.video:
                raise VideoError(tr("El vídeo no contiene imágenes."))
            stream = video.streams.video[0]
            duration = float(stream.duration * stream.time_base) if stream.duration else (video.duration or 0) / 1_000_000
            rate = float(stream.average_rate or 0)
            fps = min(60, round(rate)) if rate > FPS + 1 else FPS
            times = [float(p.pts * p.time_base) for p in islice(video.demux(stream), 2) if p.pts is not None]
            # La primera empieza siempre en 0; las demás, todas con el mismo retraso
            phase = times[-1] - int(times[-1] * fps + 0.06) / fps if times else 0.0
            info = VideoInfo(stream.codec_context.width, stream.codec_context.height, duration,
                             fps, bool(video.streams.audio), max(0.0, phase))
    except (OSError, ValueError) as exc:  # los errores de FFmpeg son de uno de estos dos tipos
        raise VideoError(tr("No se pudo abrir el vídeo:\n{error}", error=exc)) from exc
    if info.duration < MIN_CLIP:
        raise VideoError(tr("El vídeo es demasiado corto para editarlo."))
    return info


# --- el montaje ---------------------------------------------------------------
class Montage:
    """Los clips en orden, las zonas ocultas, lo elegido y lo que se puede deshacer."""

    def __init__(self, duration: float, fps: int = FPS, phase: float = 0.0):
        self.duration = duration
        self._fps, self._phase = fps, phase
        self.clips: tuple[Clip, ...] = (Clip(0.0, duration),)
        self.zones: tuple[Zone, ...] = ()
        self.selected = 0  # clip elegido; -1: ninguno
        self.zone = -1  # zona elegida; si hay una, no hay clip elegido
        self.part: tuple[float, float] | None = None  # o un trozo cualquiera del montaje, en segundos
        self._undo: list[tuple] = []
        self._redo: list[tuple] = []

    # --- consultas
    @property
    def state(self) -> tuple:
        return self.clips, self.zones

    @property
    def total(self) -> float:
        return sum(c.length for c in self.clips)

    def starts(self) -> list[float]:
        """Segundo del montaje en el que empieza cada clip."""
        return [0.0, *accumulate(c.length for c in self.clips)][:-1]

    def locate(self, t: float) -> tuple[int, float]:
        """El clip que suena en el segundo `t` y a qué segundo del original corresponde."""
        starts = self.starts()
        i = max(0, bisect_right(starts, t + 1e-9) - 1)
        clip = self.clips[i]
        return i, min(clip.end, clip.start + max(0.0, t - starts[i]) * clip.speed)

    def _pieces(self) -> tuple[list[Clip], list[int]]:
        """Los clips cortados por los bordes del trozo elegido, y cuáles quedan dentro."""
        a, b = self.part
        out, inside, begin = [], [], 0.0
        for clip in self.clips:
            end = begin + clip.length
            cuts = [clip.start + (t - begin) * clip.speed for t in (a, b) if begin + 1e-6 < t < end - 1e-6]
            for start, stop in pairwise([clip.start, *cuts, clip.end]):
                if a < begin + ((start + stop) / 2 - clip.start) / clip.speed < b:
                    inside.append(len(out))
                out.append(replace(clip, start=start, end=stop))
            begin = end
        return out, inside

    def _chosen(self) -> list[Clip]:
        """A lo que afectan los cambios: el trozo, el clip elegido o, si no hay nada elegido, todo."""
        if self.part is not None:
            pieces, inside = self._pieces()
            return [pieces[i] for i in inside]
        return [self.clips[self.selected]] if self.selected >= 0 else list(self.clips)

    @property
    def muted(self) -> bool:
        return all(c.muted for c in self._chosen())

    def _snap(self, t: float) -> float:
        """El momento en que aparece la imagen que se ve en `t`: así un corte no parte ninguna."""
        image = int((t - self._phase) * self._fps + 0.06)
        return min(self.duration, self._phase + image / self._fps) if image > 0 else 0.0

    def can_split(self, t: float) -> bool:
        i, at = self.locate(t)
        at = self._snap(at)
        clip = self.clips[i]
        least = MIN_CLIP * clip.speed - 1e-6
        return at - clip.start >= least and clip.end - at >= least

    @property
    def speed(self) -> float:
        """La de lo elegido; 0 si no coinciden."""
        speeds = {c.speed for c in self._chosen()}
        return speeds.pop() if len(speeds) == 1 else 0.0

    # --- cambios
    def _apply(self, clips, selected: int, zones: tuple[Zone, ...] | None = None, zone: int = -1) -> bool:
        clips, zones = tuple(clips), self.zones if zones is None else tuple(zones)
        changed = (clips, zones) != self.state
        if changed:
            self._undo.append((self.clips, self.zones, self.selected, self.zone))
            self._redo.clear()
        self.clips, self.zones, self.selected, self.zone, self.part = clips, zones, selected, zone, None
        return changed

    def choose(self, clip: int = -1, zone: int = -1) -> None:
        self.selected, self.zone = (-1, zone) if zone >= 0 else (clip, -1)
        self.part = None

    def _edge(self, t: float) -> float:
        """El sitio más cercano a `t` por donde se puede cortar."""
        t = max(0.0, min(self.total, t))
        i, at = self.locate(t)
        clip, begin = self.clips[i], self.starts()[i]
        if self.can_split(t):
            return begin + (self._snap(at) - clip.start) / clip.speed
        return begin if at - clip.start < clip.end - at else begin + clip.length

    def choose_part(self, a: float, b: float) -> bool:
        """Elige del segundo `a` al `b`. Aún no corta nada: eso pasa al cambiar algo."""
        a, b = sorted((self._edge(a), self._edge(b)))
        if b - a < MIN_CLIP - 1e-6:
            return False
        self.choose()
        self.part = a, b
        pieces, inside = self._pieces()
        if len(inside) == 1 and len(pieces) == len(self.clips):
            self.choose(clip=inside[0])  # es justo un clip
        return True

    def remove_part(self) -> bool:
        pieces, inside = self._pieces()
        rest = [c for i, c in enumerate(pieces) if i not in inside]
        return bool(rest) and self._apply(rest, -1)

    def split(self, t: float) -> bool:
        """Corta en el segundo `t`; queda elegido lo que sigue al corte."""
        if not self.can_split(t):
            return False
        i, at = self.locate(t)
        at, clip = self._snap(at), self.clips[i]
        parts = replace(clip, end=at), replace(clip, start=at)
        return self._apply((*self.clips[:i], *parts, *self.clips[i + 1:]), i + 1)

    def trim(self, i: int, start: float, end: float) -> bool:
        return self._apply((*self.clips[:i], self.trimmed(i, start, end), *self.clips[i + 1:]), i)

    def trimmed(self, i: int, start: float, end: float) -> Clip:
        """El clip con otros bordes, sin salirse del vídeo ni quedarse en nada."""
        clip = self.clips[i]
        start, end = self._range(clip, start, end, MIN_CLIP * clip.speed)
        return replace(clip, start=start, end=end)

    def _range(self, item: Clip | Zone, start: float, end: float, least: float) -> tuple[float, float]:
        if start != item.start:
            start = self._snap(max(0.0, min(start, item.end - least)))
        if end != item.end:
            end = max(end, item.start + least + 1 / self._fps)
            end = self._snap(end) if end < self.duration else self.duration
        return start, end

    def remove(self, i: int) -> bool:
        if not 0 <= i < len(self.clips) or len(self.clips) == 1:
            return False  # siempre queda alguno
        return self._apply(self.clips[:i] + self.clips[i + 1:], min(i, len(self.clips) - 2))

    def move(self, i: int, to: int) -> bool:
        """Lleva el clip `i` al puesto `to`."""
        if not 0 <= i < len(self.clips):
            return False
        rest = list(self.clips)
        clip = rest.pop(i)
        to = max(0, min(to, len(rest)))
        rest.insert(to, clip)
        if to == i:
            self.selected = i
            return False
        if tuple(rest) == self.clips:  # dos clips iguales: no hay nada que cambiar
            self.selected = to
            return False
        return self._apply(rest, to)

    def toggle_mute(self) -> bool:
        """Silencia lo elegido o le devuelve el sonido."""
        return self._change(muted=not self.muted)

    def set_speed(self, speed: float) -> bool:
        return speed != self.speed and self._change(speed=speed)

    def _change(self, **changes) -> bool:
        if self.part is None:
            return self._apply((replace(c, **changes) if self.selected in (-1, i) else c for i, c in enumerate(self.clips)),
                               self.selected)
        clips, inside = self._pieces()
        for i in inside:
            clips[i] = replace(clips[i], **changes)
        first, last = inside[0], inside[-1]
        changed = self._apply(clips, first if first == last else -1)
        if first != last:  # sigue elegido, por si se quiere cambiar algo más
            starts = self.starts()
            self.part = starts[first], starts[last] + clips[last].length
        return changed

    # --- zonas ocultas
    def add_zone(self, x: int, y: int, width: int, height: int, t: float, style: str = "blur") -> bool:
        """Oculta esa parte de la imagen durante el trozo elegido o, si no hay, todo el clip que se ve en `t`."""
        times: list[tuple[float, float]] = []
        for clip in self._chosen() if self.part is not None else [self.clips[self.locate(t)[0]]]:
            if times and abs(times[-1][1] - clip.start) < 1e-6:
                times[-1] = times[-1][0], clip.end  # seguidos en el original: basta una zona
            else:
                times.append((clip.start, clip.end))
        new = [Zone(x, y, width, height, start, end, style) for start, end in times]
        return self._apply(self.clips, -1, (*self.zones, *new), len(self.zones))

    def change_zone(self, i: int, zone: Zone) -> bool:
        return self._apply(self.clips, -1, (*self.zones[:i], zone, *self.zones[i + 1:]), i)

    def zone_between(self, i: int, start: float, end: float) -> Zone:
        """La zona con otro principio o final."""
        zone = self.zones[i]
        start, end = self._range(zone, start, end, MIN_CLIP)
        return replace(zone, start=start, end=end)

    def zone_shifted(self, i: int, seconds: float) -> Zone:
        """La zona, igual de larga, más tarde o más temprano."""
        zone = self.zones[i]
        length = zone.end - zone.start
        start = self._snap(max(0.0, min(self.duration - length, zone.start + seconds)))
        return replace(zone, start=start, end=min(self.duration, start + length))

    def remove_zone(self, i: int) -> bool:
        if not 0 <= i < len(self.zones):
            return False
        return self._apply(self.clips, -1, self.zones[:i] + self.zones[i + 1:])

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def _step(self, source: list, target: list) -> bool:
        if not source:
            return False
        target.append((self.clips, self.zones, self.selected, self.zone))
        self.clips, self.zones, self.selected, self.zone = source.pop()
        self.part = None
        return True

    def undo(self) -> bool:
        return self._step(self._undo, self._redo)

    def redo(self) -> bool:
        return self._step(self._redo, self._undo)


# --- zonas ocultas --------------------------------------------------------------
def hide_zones(frame, zones: Iterable[Zone], t: float):
    """La imagen con las zonas que toquen en el segundo `t` ya ocultas. La original no se cambia."""
    zones = [z for z in zones if z.active(t)]
    if not zones:
        return frame
    import av

    if frame.format.name != "yuv420p":
        frame = frame.reformat(format="yuv420p", dst_colorspace="ITU709")
    out = av.VideoFrame(frame.width, frame.height, "yuv420p")
    out.colorspace, out.color_range = frame.colorspace, frame.color_range
    out.pts, out.time_base = frame.pts, frame.time_base
    strength = max(8.0, min(frame.width, frame.height) / 50)
    for n, (source, target) in enumerate(zip(frame.planes, out.planes)):
        half = 2 if n else 1  # el color va a la mitad de tamaño
        width, height, line, out_line = source.width, source.height, source.line_size, target.line_size
        data, room = memoryview(source), memoryview(target)
        if line == out_line:
            target.update(data)
        else:
            for y in range(height):
                room[y * out_line: y * out_line + width] = data[y * line: y * line + width]
        plane = Image.frombuffer("L", (width, height), data, "raw", "L", line, 1)
        for z in zones:
            # Hacia fuera, para que no asome nada en el borde
            box = (max(0, z.x // half), max(0, z.y // half),
                   min(width, -(-(z.x + z.width) // half)), min(height, -(-(z.y + z.height) // half)))
            if box[0] < box[2] and box[1] < box[3]:
                wide = box[2] - box[0]
                part = _hidden(plane.crop(box), z.style, strength / half, 128 if n else 16).tobytes()
                for row in range(box[3] - box[1]):
                    at = (box[1] + row) * out_line + box[0]
                    room[at: at + wide] = part[row * wide: (row + 1) * wide]
    return out


def _hidden(part: Image.Image, style: str, strength: float, black: int) -> Image.Image:
    if style == "redact":
        return Image.new("L", part.size, black)
    if style == "pixelate":
        small = max(1, round(part.width / strength)), max(1, round(part.height / strength))
        return part.resize(small, Image.Resampling.BOX).resize(part.size, Image.Resampling.NEAREST)
    return part.filter(ImageFilter.GaussianBlur(strength * 0.8))


# --- lectura ------------------------------------------------------------------
class FrameReader:
    """Las imágenes del vídeo, desde cualquier punto."""

    def __init__(self, path: str):
        self._file = _open(path)
        self.stream = self._file.streams.video[0]
        self.stream.codec_context.thread_type = "AUTO"

    def frames(self, start: float, end: float) -> Iterator[tuple[float, object]]:
        """(segundo, imagen) de lo que se ve entre `start` y `end`.

        La primera es la que ya estaba en pantalla en `start`, aunque empezara antes.
        """
        self._file.seek(max(0, int(start / self.stream.time_base)), stream=self.stream)
        held, begun = None, False
        for frame in self._file.decode(self.stream):
            if frame.time is None:
                continue
            if frame.time <= start + _EPS:
                held = frame
                continue
            if held is not None:
                yield start, held
                held, begun = None, True
            if frame.time >= end - _EPS:
                return
            yield frame.time if begun else start, frame
            begun = True
        if held is not None:
            yield start, held

    def hidden(self, start: float, end: float, zones: Iterable[Zone]) -> Iterator[tuple[float, object]]:
        """Como `frames`, con las zonas ocultas. Si una empieza o acaba con la pantalla quieta, repite la imagen."""
        zones = tuple(zones)
        marks = sorted({t for z in zones for t in (z.start, z.end) if start + _EPS < t < end - _EPS})
        before = None
        for t, frame in self.frames(start, end):
            while marks and marks[0] <= t + _EPS:
                mark = marks.pop(0)
                if before is not None and mark < t - _EPS:
                    yield mark, hide_zones(before, zones, mark)
            yield t, hide_zones(frame, zones, t)
            before = frame
        for mark in marks:
            if before is not None:
                yield mark, hide_zones(before, zones, mark)

    def at(self, t: float):
        """La imagen que se ve en el segundo `t` (o la primera que haya)."""
        for _t, frame in self.frames(t, t + 5):
            return frame
        for _t, frame in self.frames(max(0.0, t - 1), t + 5):
            return frame
        return None

    def close(self) -> None:
        self._file.close()


class AudioReader:
    """El sonido del vídeo en 48 kHz, 16 bits y estéreo."""

    def __init__(self, path: str):
        import av

        self._av = av
        self._file = _open(path)
        self._stream = self._file.streams.audio[0]

    def blocks(self, start: float, samples: int) -> Iterator[bytes]:
        """Exactamente `samples` muestras desde el segundo `start`; donde no hay sonido, silencio."""
        first, done = round(start * RATE), 0
        # Un poco antes: el primer bloque que se descomprime tras saltar no sale bien
        self._file.seek(max(0, int((start - 0.1) / self._stream.time_base)), stream=self._stream)
        resampler = self._av.AudioResampler(format="s16", layout="stereo", rate=RATE)
        for frame in self._file.decode(self._stream):
            for out in resampler.resample(frame):
                at = round(float(out.pts * out.time_base) * RATE) - first
                data = bytes(out.planes[0])[: out.samples * SAMPLE_BYTES]
                if at > done:  # hueco
                    gap = min(at, samples) - done
                    yield from silence(gap)
                    done += gap
                data = data[(done - at) * SAMPLE_BYTES: (samples - at) * SAMPLE_BYTES] if samples > at else b""
                if data:
                    yield data
                    done += len(data) // SAMPLE_BYTES
                if done >= samples:
                    return
        yield from silence(samples - done)

    def close(self) -> None:
        self._file.close()


def _stretched(blocks: Iterator[bytes], speed: float, samples: int) -> Iterator[bytes]:
    """El sonido más deprisa o más despacio, con el mismo tono, en exactamente `samples` muestras."""
    import av
    from av.error import BlockingIOError as Again
    from av.error import EOFError as Finished
    from av.filter import Graph

    graph = Graph()
    source = graph.add_abuffer(format="s16", sample_rate=RATE, layout="stereo", time_base=Fraction(1, RATE))
    last = source
    while speed > 2:  # por encima de 2 pierde trozos: mejor en dos pasos
        step = graph.add("atempo", "2")
        last.link_to(step)
        last, speed = step, speed / 2
    for name, options in (("atempo", f"{speed}"), ("aformat", "sample_fmts=s16:channel_layouts=stereo"), ("abuffersink", "")):
        step = graph.add(name, options) if options else graph.add(name)
        last.link_to(step)
        last = step
    graph.configure()
    done = given = 0

    def ready() -> Iterator[bytes]:
        nonlocal done
        while done < samples:
            try:
                out = last.pull()
            except (Again, Finished):
                return
            data = bytes(out.planes[0])[: min(out.samples, samples - done) * SAMPLE_BYTES]
            done += len(data) // SAMPLE_BYTES
            yield data

    for data in blocks:
        frame = av.AudioFrame(format="s16", layout="stereo", samples=len(data) // SAMPLE_BYTES)
        frame.planes[0].update(data)
        frame.sample_rate, frame.pts, frame.time_base = RATE, given, Fraction(1, RATE)
        given += frame.samples
        source.push(frame)
        yield from ready()
        if done >= samples:
            return
    source.push(None)
    yield from ready()
    yield from silence(samples - done)


def silence(samples: int) -> Iterator[bytes]:
    while samples > 0:
        n = min(samples, _BLOCK)
        yield bytes(n * SAMPLE_BYTES)
        samples -= n


def montage_audio(reader: AudioReader | None, clips, start: float = 0.0) -> Iterator[bytes]:
    """El sonido de todo el montaje desde el segundo `start`, sin perder el paso entre clips."""
    at = 0.0
    for clip in clips:
        begin, at = at, at + clip.length
        if at <= start:
            continue
        skip = max(0.0, start - begin)
        samples = round(at * RATE) - round((begin + skip) * RATE)
        if clip.muted or reader is None:
            yield from silence(samples)
        else:
            at_source = clip.start + skip * clip.speed
            if clip.speed == 1:
                yield from reader.blocks(at_source, samples)
            else:
                yield from _stretched(reader.blocks(at_source, round(samples * clip.speed)), clip.speed, samples)


# --- resultado ----------------------------------------------------------------
def _without_sound(path: str, target: str, progress: Callable[[float], None], duration: float) -> None:
    """Quita el sonido copiando las imágenes tal cual: al instante y sin perder calidad."""
    import av

    with _open(path) as source, av.open(target, "w", format="mp4") as out:
        stream = source.streams.video[0]
        copy = out.add_stream_from_template(stream)
        for packet in source.demux(stream):
            if packet.dts is None:
                continue
            progress(min(1.0, float(packet.dts * packet.time_base) / duration))
            packet.stream = copy
            out.mux(packet)


def render(cut: Cut, target: str, progress: Callable[[float], None]) -> None:
    """Escribe el montaje en un MP4 nuevo. Para cancelar, `progress` lanza una excepción."""
    info = read_info(cut.path)
    clips = cut.clips
    total = sum(c.length for c in clips)
    muted = not info.audio or all(c.muted for c in clips)
    if len(clips) == 1 and clips[0].start <= 0 and clips[0].end >= info.duration and clips[0].speed == 1 and not cut.zones:
        if muted and info.audio:
            _without_sound(cut.path, target, progress, info.duration)
        else:
            shutil.copyfile(cut.path, target)
        return
    images = FrameReader(cut.path)
    sound = None if muted else AudioReader(cut.path)
    writer = None
    try:
        writer = Mp4Writer(target, info.width // 2 * 2, info.height // 2 * 2, info.fps, not muted, live=False)
        audio = iter(()) if muted else montage_audio(sound, clips)
        heard = 0  # muestras escritas
        begin, last, shown = 0.0, -1, None

        def hold(until: int) -> None:
            """Repite la última imagen mientras la pantalla no cambió: el vídeo sale sin huecos."""
            nonlocal last
            while shown is not None and last < until:
                last += 1
                writer.video(shown, last)
                progress(min(1.0, last / info.fps / total))

        for clip in clips:
            for t, frame in images.hidden(clip.start, clip.end, cut.zones):
                now = begin + (t - clip.start) / clip.speed
                progress(min(1.0, now / total))
                index = int(now * info.fps + 0.06)
                hold(index - 1)
                if index > last:
                    writer.video(frame, index)
                    last = index
                shown = frame
                while heard < now * RATE:
                    data = next(audio, b"")
                    if not data:
                        break
                    writer.audio(data)
                    heard += len(data) // SAMPLE_BYTES
            begin += clip.length
        if shown is None:
            raise VideoError(tr("El vídeo no contiene imágenes."))
        hold(round(total * info.fps) - 1)
        for data in audio:
            writer.audio(data)
    finally:
        if writer is not None:
            writer.close()
        images.close()
        if sound is not None:
            sound.close()
