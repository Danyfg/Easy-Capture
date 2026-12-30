"""Reproducción de un montaje de vídeo dentro de la ventana, con sonido.

Todo lo lento (descomprimir, sonar) va en hilos aparte; aquí solo se enseña cada imagen
cuando le toca. El programa no incluye QtMultimedia: se usa FFmpeg y la salida de Windows.
"""
from __future__ import annotations

import queue
import threading
import time
from array import array

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage

from ..video_edit import AudioReader, Clip, FrameReader, Zone, hide_zones, montage_audio
from ..video_recorder import RATE, SAMPLE_BYTES

THUMB_HEIGHT = 112  # las miniaturas se pintan a la mitad: nítidas también con la pantalla al 200 %
PEAKS = 50  # medidas de volumen por segundo


def to_qimage(frame, size: QSize) -> QImage:
    """La imagen, reducida para que quepa en `size` (nunca ampliada)."""
    k = min(1.0, size.width() / frame.width, size.height() / frame.height) if not size.isEmpty() else 1.0
    out = frame.reformat(max(2, round(frame.width * k)), max(2, round(frame.height * k)), "bgr0",
                         src_colorspace="ITU709")
    plane = out.planes[0]
    return QImage(bytes(plane), out.width, out.height, plane.line_size, QImage.Format.Format_RGB32).copy()


class _Session:
    """Una reproducción, desde que empieza hasta que se para."""

    def __init__(self, path: str, clips: tuple[Clip, ...], zones: tuple[Zone, ...], start: float, size: QSize, audio: bool, log):
        self.start = start
        self.total = sum(c.length for c in clips)
        self.frames: queue.Queue = queue.Queue(10)
        self._path, self._clips, self._zones, self._size, self._log = path, clips, zones, size, log
        self._stop = threading.Event()
        self._ready = threading.Event()  # ya hay una imagen que enseñar
        self._zero: float | None = None  # instante real que corresponde a `start`
        self._sound = audio and not all(c.muted for c in clips)
        self._threads = [threading.Thread(target=self._decode, daemon=True, name="EasyCapturePlayVideo")]
        if self._sound:
            self._threads.append(threading.Thread(target=self._play, daemon=True, name="EasyCapturePlayAudio"))
        for thread in self._threads:
            thread.start()

    def now(self) -> float:
        """Segundo del montaje que toca enseñar."""
        if self._zero is None:
            return self.start
        return min(self.total, max(self.start, self.start + time.perf_counter() - self._zero))

    def stop(self) -> None:
        self._stop.set()

    def join(self) -> None:
        for thread in self._threads:
            thread.join(2)

    def _decode(self) -> None:
        try:
            reader = FrameReader(self._path)
        except Exception as exc:
            self._log("play video", repr(exc))
            self._begin()
            return
        try:
            begin, last = 0.0, -1.0
            for clip in self._clips:
                skip = max(0.0, self.start - begin)
                if skip < clip.length:
                    for t, frame in reader.hidden(clip.start + skip * clip.speed, clip.end, self._zones):
                        t = begin + (t - clip.start) / clip.speed
                        if 0 <= t - last < 1 / 70:
                            continue  # muy deprisa: no da tiempo a verlas todas
                        last, item = t, (t, to_qimage(frame, self._size))
                        while not self._stop.is_set():
                            try:
                                self.frames.put(item, timeout=0.1)
                                break
                            except queue.Full:
                                continue
                        if self._stop.is_set():
                            return
                        if not self._ready.is_set():
                            self._ready.set()
                            if not self._sound:
                                self._begin()
                begin += clip.length
        except Exception as exc:
            self._log("play video", repr(exc))
        finally:
            self._ready.set()
            if not self._sound:
                self._begin()
            reader.close()

    def _begin(self, delay: float = 0.0) -> None:
        if self._zero is None:
            self._zero = time.perf_counter() + delay

    def _play(self) -> None:
        reader = speaker = stream = None
        try:
            import pyaudiowpatch as pyaudio

            reader = AudioReader(self._path)
            blocks = montage_audio(reader, self._clips, self.start)
            first = next(blocks, b"")
            speaker = pyaudio.PyAudio()
            stream = speaker.open(format=pyaudio.paInt16, channels=2, rate=RATE, output=True, frames_per_buffer=RATE // 50)
            self._ready.wait(2)
            latency = stream.get_output_latency()
            self._begin(latency)
            written = 0
            data = first
            while data and not self._stop.is_set():
                stream.write(data)
                written += len(data) // SAMPLE_BYTES
                # Si el sonido se quedó atrás (equipo ocupado), la imagen lo espera
                late = time.perf_counter() + latency - self._zero - written / RATE
                if late > 0.12:
                    self._zero += late
                data = next(blocks, b"")
            if not self._stop.is_set():
                stream.write(bytes(int(latency * RATE) * SAMPLE_BYTES))  # que se oiga el final
        except Exception as exc:  # sin altavoces se ve igual, en silencio
            self._log("play audio", repr(exc))
        finally:
            self._begin()
            for close in (stream and stream.close, speaker and speaker.terminate, reader and reader.close):
                if close:
                    try:
                        close()
                    except Exception:
                        pass


class Player(QObject):
    """Enseña un segundo suelto o reproduce el montaje."""

    frame = Signal(QImage)
    moved = Signal(float)  # segundo del montaje, mientras se reproduce
    playing_changed = Signal(bool)
    _still = Signal(int, QImage)

    def __init__(self, path: str, audio: bool, log=lambda *_: None, parent: QObject | None = None):
        super().__init__(parent)
        self.path = path
        self.size = QSize(1280, 720)  # píxeles reales que hay para la imagen
        self._audio, self._log = audio, log
        self._session: _Session | None = None
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(10)
        self._timer.timeout.connect(self._tick)
        self._asks: queue.Queue = queue.Queue()
        self._asked = 0
        self._seeker: threading.Thread | None = None
        self._still.connect(self._show_still)

    @property
    def playing(self) -> bool:
        return self._session is not None

    # --- una imagen suelta
    def show_at(self, source_time: float, zones: tuple[Zone, ...] = ()) -> None:
        """Pide la imagen de ese segundo del original; si se piden muchas, solo importa la última."""
        self._asked += 1
        self._asks.put((self._asked, source_time, QSize(self.size), zones))
        if self._seeker is None:
            self._seeker = threading.Thread(target=self._seek, args=(self._asks,), daemon=True, name="EasyCaptureSeek")
            self._seeker.start()

    def _seek(self, asks: queue.Queue) -> None:
        reader = frame = at = None
        try:
            while True:
                ask = asks.get()
                while ask is not None and not asks.empty():
                    ask = asks.get()
                if ask is None:
                    return
                number, t, size, zones = ask
                try:
                    reader = reader or FrameReader(self.path)
                    if t != at:  # al mover una zona, la imagen es la misma
                        frame, at = reader.at(t), t
                    if frame is not None:
                        self._still.emit(number, to_qimage(hide_zones(frame, zones, t), size))
                except RuntimeError:
                    return  # se cerró la ventana mientras tanto
                except Exception as exc:
                    self._log("seek", repr(exc))
        finally:
            if reader is not None:
                reader.close()

    def _show_still(self, _number: int, image: QImage) -> None:
        if not self.playing:
            self.frame.emit(image)

    # --- reproducir
    def play(self, clips: tuple[Clip, ...], start: float, zones: tuple[Zone, ...] = ()) -> None:
        self.pause()
        self._session = _Session(self.path, clips, zones, start, QSize(self.size), self._audio, self._log)
        self._timer.start()
        self.playing_changed.emit(True)

    def pause(self) -> None:
        if self._session is None:
            return
        self._timer.stop()
        session, self._session = self._session, None
        session.stop()
        self.playing_changed.emit(False)

    def _tick(self) -> None:
        session = self._session
        if session is None:
            return
        now, image = session.now(), None
        while session.frames.queue and session.frames.queue[0][0] <= now + 0.004:
            image = session.frames.get_nowait()[1]
        if image is not None:
            self.frame.emit(image)
        self.moved.emit(now)
        if now >= session.total and self._session is session:
            self.pause()

    def release(self) -> None:
        """Suelta el archivo, para poder borrarlo. Si hace falta, se vuelve a abrir solo."""
        session = self._session
        self.pause()
        if session is not None:
            session.join()
        if self._seeker is not None:
            self._asks.put(None)
            self._seeker.join(3)
            self._seeker, self._asks = None, queue.Queue()


class FilmLoader(QObject):
    """Las miniaturas y el volumen de todo el vídeo, para la línea de tiempo."""

    thumb = Signal(float, QImage)
    peaks = Signal(object)  # bytes, `PEAKS` por segundo, de 0 a 255

    def __init__(self, path: str, duration: float, audio: bool, log=lambda *_: None, parent: QObject | None = None):
        super().__init__(parent)
        self._path, self._duration, self._log = path, duration, log
        self._stop = threading.Event()
        jobs = [self._thumbs] + ([self._volume] if audio else [])
        self._threads = [threading.Thread(target=self._run, args=(job,), daemon=True, name="EasyCaptureFilm") for job in jobs]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            if thread.is_alive():
                thread.join(3)

    def _run(self, job) -> None:
        try:
            job()
        except RuntimeError:
            pass  # se cerró la ventana mientras tanto
        except Exception as exc:
            self._log("film", repr(exc))

    def _thumbs(self) -> None:
        step = max(0.5, self._duration / 150)
        reader = FrameReader(self._path)
        try:
            if step >= 2:  # en los largos basta con las imágenes completas, que hay cada 2 s
                reader.stream.codec_context.skip_frame = "NONKEY"
            due = 0.0
            for t, frame in reader.frames(0.0, self._duration):
                if self._stop.is_set():
                    return
                if t + 0.01 >= due:
                    width = max(2, round(frame.width * THUMB_HEIGHT / frame.height))
                    self.thumb.emit(t, to_qimage(frame, QSize(width, THUMB_HEIGHT)))
                    due = t - t % step + step
        finally:
            reader.close()

    def _volume(self) -> None:
        reader, out, rest = AudioReader(self._path), bytearray(), b""
        size = RATE // PEAKS * SAMPLE_BYTES
        try:
            for data in reader.blocks(0.0, round(self._duration * RATE)):
                if self._stop.is_set():
                    return
                rest += data
                while len(rest) >= size:
                    block = array("h", rest[:size])
                    rest = rest[size:]
                    out.append(min(255, max(max(block), -min(block)) >> 7))
            self.peaks.emit(bytes(out))
        finally:
            reader.close()
