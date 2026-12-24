"""Grabación de la pantalla en MP4 (H.264 + AAC), con o sin audio.

Tres hilos:
  * captura: obtiene fotogramas de la pantalla y los deja en una cola corta;
  * audio: PortAudio (WASAPI) entrega bloques desde su propio hilo;
  * escritura: el único que toca el archivo; codifica vídeo y audio.

Vídeo y audio se colocan según un mismo reloj, que se detiene en las pausas.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import gc
import os
import queue
import threading
import time
from array import array
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Callable

from . import screen_capture, winapi

FPS = 30
RATE = 48000
SAMPLE_BYTES = 4  # estéreo de 16 bits
BLOCK = 1024
MIN_SIZE = 32
Rect = tuple[int, int, int, int]


class RecorderError(Exception):
    pass


@dataclass
class RecordingResult:
    path: str = ""
    width: int = 0
    height: int = 0
    duration: float = 0.0
    dropped: int = 0
    thumb: object = None  # PIL.Image del primer fotograma
    error: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.path)


class Clock:
    """Tiempo grabado: avanza salvo en las pausas."""

    def __init__(self, now: Callable[[], float] = time.perf_counter):
        self._now = now
        self._lock = threading.Lock()
        self._base = 0.0
        self._since: float | None = None

    def start(self) -> None:
        with self._lock:
            if self._since is None:
                self._since = self._now()

    def pause(self) -> None:
        with self._lock:
            if self._since is not None:
                self._base += self._now() - self._since
                self._since = None

    @property
    def running(self) -> bool:
        return self._since is not None

    def elapsed(self) -> float:
        with self._lock:
            return self._base + (self._now() - self._since if self._since is not None else 0.0)


# --- Pantalla ---------------------------------------------------------------
class _GUID(ctypes.Structure):
    _fields_ = [("a", wt.DWORD), ("b", wt.WORD), ("c", wt.WORD), ("d", ctypes.c_ubyte * 8)]


class _DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [("DeviceName", wt.WCHAR * 32), ("DesktopCoordinates", wt.RECT),
                ("AttachedToDesktop", wt.BOOL), ("Rotation", ctypes.c_int), ("Monitor", wt.HMONITOR)]


def _com_call(obj: ctypes.c_void_p, index: int, *args, types=()) -> int:
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[index])(obj, *args)


def _duplication_output(device: str) -> int | None:
    """Índice DXGI de un monitor de la tarjeta principal; None si no se puede duplicar."""
    factory, adapter = ctypes.c_void_p(), ctypes.c_void_p()
    iid = _GUID(0x770AAE78, 0xF26F, 0x4DBA, (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))
    out_type = (wt.UINT, ctypes.POINTER(ctypes.c_void_p))
    if ctypes.WinDLL("dxgi").CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory)) < 0:
        return None
    try:
        if _com_call(factory, 7, 0, ctypes.byref(adapter), types=out_type) < 0:  # EnumAdapters
            return None
        for index in range(16):
            output = ctypes.c_void_p()
            if _com_call(adapter, 7, index, ctypes.byref(output), types=out_type) < 0:  # EnumOutputs
                return None
            desc = _DXGI_OUTPUT_DESC()
            result = _com_call(output, 7, ctypes.byref(desc), types=(ctypes.c_void_p,))  # GetDesc
            _com_call(output, 2)
            if result >= 0 and desc.DeviceName.lower() == device.lower():
                # Los monitores girados llegan sin girar: se dejan para GDI
                return index if desc.Rotation <= 1 else None
        return None
    finally:
        for obj in (adapter, factory):
            if obj:
                _com_call(obj, 2)


class DuplicationSource:
    """Captura por GPU (Desktop Duplication). Apenas consume CPU."""

    def __init__(self, rect: Rect, fps: int):
        from av.filter import Graph

        left, top, right, bottom = rect
        monitor = winapi.monitor_at_point((left + right) // 2, (top + bottom) // 2)
        index = _duplication_output(monitor.device)
        if index is None:
            raise RecorderError("monitor no compatible con Desktop Duplication")
        graph = Graph()
        nodes = [
            graph.add("ddagrab", f"output_idx={index}:framerate={fps}:draw_mouse=1"
                                 f":offset_x={left - monitor.left}:offset_y={top - monitor.top}"
                                 f":video_size={right - left}x{bottom - top}"),
            graph.add("hwdownload"), graph.add("format", "bgra"), graph.add("buffersink"),
        ]
        for a, b in zip(nodes, nodes[1:]):
            a.link_to(b)
        self._graph = graph
        graph.configure()

    def grab(self):
        return self._graph.pull()  # espera al siguiente fotograma

    def close(self) -> None:
        # Windows admite una sola duplicación por monitor y proceso; el grafo forma
        # ciclos de referencias y sin esto seguiría ocupada.
        self._graph = None
        gc.collect()


class _CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hCursor", wt.HANDLE), ("pt", wt.POINT)]


class _ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]


class GdiSource:
    """Captura clásica, para cuando la GPU no permite duplicar el monitor."""

    def __init__(self, rect: Rect, fps: int):
        self._rect = rect
        self._interval = 1.0 / fps
        self._next = time.perf_counter()
        g, u = screen_capture.gdi32, screen_capture.user32
        self._w, self._h = rect[2] - rect[0], rect[3] - rect[1]
        self._screen = u.GetDC(None)
        self._mem = g.CreateCompatibleDC(self._screen)
        info = screen_capture._BITMAPINFO()
        head = info.bmiHeader
        head.biSize = ctypes.sizeof(head)
        head.biWidth, head.biHeight = self._w, -self._h
        head.biPlanes, head.biBitCount = 1, 32
        bits = ctypes.c_void_p()
        self._bitmap = g.CreateDIBSection(self._mem, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if not self._bitmap:
            raise RecorderError("No se pudo preparar la captura de pantalla.")
        self._old = g.SelectObject(self._mem, self._bitmap)
        self._bits = memoryview((ctypes.c_ubyte * (self._w * self._h * 4)).from_address(bits.value)).cast("B")

    def grab(self):
        import av

        wait = self._next - time.perf_counter()
        if wait > 0:
            time.sleep(wait)
        self._next = max(self._next + self._interval, time.perf_counter() - self._interval)
        # Sin CAPTUREBLT: haría parpadear el cursor en cada fotograma
        if not screen_capture.gdi32.BitBlt(self._mem, 0, 0, self._w, self._h, self._screen,
                                           self._rect[0], self._rect[1], screen_capture.SRCCOPY):
            raise OSError("BitBlt")
        self._draw_cursor()
        screen_capture.gdi32.GdiFlush()
        frame = av.VideoFrame(self._w, self._h, "bgr0")
        plane = frame.planes[0]
        row = self._w * 4
        if plane.line_size == row:
            plane.update(self._bits)
        else:
            pad = bytes(plane.line_size - row)
            plane.update(b"".join(bytes(self._bits[y * row:(y + 1) * row]) + pad for y in range(self._h)))
        return frame

    def _draw_cursor(self) -> None:
        user32 = ctypes.windll.user32
        info = _CURSORINFO(cbSize=ctypes.sizeof(_CURSORINFO))
        if not user32.GetCursorInfo(ctypes.byref(info)) or not info.flags & 1:
            return
        icon = _ICONINFO()
        handle = wt.HANDLE(info.hCursor)
        if not user32.GetIconInfo(handle, ctypes.byref(icon)):
            return
        x = info.pt.x - self._rect[0] - icon.xHotspot
        y = info.pt.y - self._rect[1] - icon.yHotspot
        user32.DrawIconEx(wt.HDC(self._mem), int(x), int(y), handle, 0, 0, 0, None, 3)
        for bitmap in (icon.hbmMask, icon.hbmColor):
            if bitmap:
                screen_capture.gdi32.DeleteObject(bitmap)

    def close(self) -> None:
        g = screen_capture.gdi32
        self._bits.release()
        g.SelectObject(self._mem, self._old)
        g.DeleteObject(self._bitmap)
        g.DeleteDC(self._mem)
        screen_capture.user32.ReleaseDC(None, self._screen)


def open_source(rect: Rect, fps: int, log=None):
    try:
        return DuplicationSource(rect, fps)
    except Exception as exc:
        log and log("Desktop Duplication no disponible, se usa GDI:", repr(exc))
        gc.collect()
        return GdiSource(rect, fps)


# --- Audio --------------------------------------------------------------------
class AudioTrack:
    """Flujo continuo de muestras (48 kHz, estéreo, 16 bits) de una fuente.

    Rellena con silencio los huecos: así el audio no se adelanta a la imagen
    aunque la fuente deje de entregar datos."""

    TOLERANCE = int(RATE * 0.12)

    def __init__(self, name: str, rate: int = RATE, channels: int = 2):
        import av

        self.name = name
        self.heard = False  # ¿ha llegado algo que no sea silencio?
        self._rate = rate
        self._layout = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}.get(channels, f"{channels}c")
        self._channels = channels
        self._resampler = None
        if (rate, channels) != (RATE, 2):
            self._resampler = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._buffer = bytearray()
        self._total = 0  # muestras puestas en la línea de tiempo

    def push(self, end: float, data: bytes) -> None:
        """Desde el hilo de audio: bloque que termina en el instante `end`."""
        self._queue.put((end, data))

    def _convert(self, data: bytes) -> bytes:
        if self._resampler is None:
            return data
        import av

        frame = av.AudioFrame(format="s16", layout=self._layout, samples=len(data) // (2 * self._channels))
        frame.sample_rate = self._rate
        frame.planes[0].update(data)
        return b"".join(bytes(out.planes[0])[: out.samples * SAMPLE_BYTES] for out in self._resampler.resample(frame))

    def _append(self, data: bytes) -> None:
        self._buffer += data
        self._total += len(data) // SAMPLE_BYTES

    def drain(self, elapsed: float) -> None:
        """Coloca en la línea de tiempo lo recibido hasta ahora."""
        while not self._queue.empty():
            end, data = self._queue.get()
            self.heard = self.heard or any(data)
            data = self._convert(data)
            gap = int(end * RATE) - len(data) // SAMPLE_BYTES - self._total
            if gap > self.TOLERANCE or (self._total == 0 and gap > 0):
                self._append(bytes(gap * SAMPLE_BYTES))
            elif gap < -self.TOLERANCE:
                data = data[-gap * SAMPLE_BYTES:]
            self._append(data)
        # Sin datos desde hace rato (dispositivo desconectado o en silencio)
        if elapsed * RATE - self._total > RATE:
            self._append(bytes((int(elapsed * RATE) - RATE // 2 - self._total) * SAMPLE_BYTES))

    def finish(self, elapsed: float) -> None:
        self.drain(elapsed)
        missing = int(elapsed * RATE) - self._total
        if missing > 0:
            self._append(bytes(missing * SAMPLE_BYTES))

    @property
    def available(self) -> int:
        return len(self._buffer) // SAMPLE_BYTES

    def take(self, samples: int) -> bytes:
        size = samples * SAMPLE_BYTES
        data = bytes(self._buffer[:size])
        del self._buffer[:size]
        return data


def mix(blocks: list[bytes]) -> bytes:
    if len(blocks) == 1:
        return blocks[0]
    sums = map(sum, zip(*(array("h", b) for b in blocks)))
    return array("h", [32767 if v > 32767 else -32768 if v < -32768 else v for v in sums]).tobytes()


class AudioInput:
    """Micrófono y sonido del equipo mediante WASAPI."""

    def __init__(self, clock: Clock, system: bool, microphone: bool, log=None):
        self.tracks: list[AudioTrack] = []
        self.warnings: list[str] = []
        self._clock = clock
        self._streams: list = []
        self._pa = None
        try:
            import pyaudiowpatch as pyaudio

            self._pa = pyaudio.PyAudio()
        except Exception as exc:
            log and log("audio no disponible", repr(exc))
            self.warnings.append("El audio no está disponible en este equipo.")
            return
        self._module = pyaudio
        if system:
            try:
                self._open("system", self._pa.get_default_wasapi_loopback())
                self._keep_output_alive()
            except Exception as exc:
                log and log("loopback", repr(exc))
                self.warnings.append("No se pudo grabar el sonido del equipo.")
        if microphone:
            try:
                api = self._pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                self._open("microphone", self._pa.get_device_info_by_index(api["defaultInputDevice"]))
            except Exception as exc:
                log and log("micrófono", repr(exc))
                self.warnings.append("No se encontró ningún micrófono.")

    def _open(self, name: str, device: dict) -> None:
        rate, channels = int(device["defaultSampleRate"]), max(1, int(device["maxInputChannels"]))
        track = AudioTrack(name, rate, channels)
        clock, code = self._clock, self._module.paContinue

        def received(data, _count, _info, _status):
            if clock.running:
                track.push(clock.elapsed(), data)
            return None, code

        self._streams.append(self._pa.open(
            format=self._module.paInt16, channels=channels, rate=rate, input=True,
            input_device_index=device["index"], frames_per_buffer=rate // 50, stream_callback=received))
        self.tracks.append(track)

    def _keep_output_alive(self) -> None:
        """Windows no entrega el sonido del equipo mientras no suena nada: se
        reproduce silencio para que el flujo sea continuo."""
        try:
            api = self._pa.get_host_api_info_by_type(self._module.paWASAPI)
            device = self._pa.get_device_info_by_index(api["defaultOutputDevice"])
            rate, channels = int(device["defaultSampleRate"]), int(device["maxOutputChannels"])
            code = self._module.paContinue
            self._streams.append(self._pa.open(
                format=self._module.paInt16, channels=channels, rate=rate, output=True,
                output_device_index=device["index"], frames_per_buffer=rate // 20,
                stream_callback=lambda _d, count, _i, _s: (bytes(count * channels * 2), code)))
        except Exception:
            pass  # AudioTrack rellena los huecos igualmente

    def close(self) -> None:
        for stream in self._streams:
            try:
                stream.stop_stream()
                stream.close()
            except Exception:
                pass
        self._streams.clear()
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None


# --- Archivo --------------------------------------------------------------------
class Mp4Writer:
    def __init__(self, path: str, width: int, height: int, fps: int, audio: bool):
        import av

        self._av = av
        self._fps = fps
        # Por fragmentos mientras se graba: si el equipo se apaga, lo grabado se conserva.
        # Al terminar queda como un MP4 normal.
        self._file = av.open(path, "w", format="mp4",
                             options={"movflags": "hybrid_fragmented+frag_keyframe", "flush_packets": "1"})
        self._video = self._file.add_stream("libx264", rate=fps, options={"preset": "ultrafast", "crf": "21"})
        ctx = self._video.codec_context
        ctx.width, ctx.height, ctx.pix_fmt = width, height, "yuv420p"
        ctx.time_base = Fraction(1, fps)
        ctx.gop_size = fps * 2
        ctx.colorspace = ctx.color_primaries = ctx.color_trc = 1  # BT.709
        ctx.color_range = 1
        self._reformat = av.video.reformatter.VideoReformatter()
        self._audio = None
        if audio:
            self._audio = self._file.add_stream("aac", rate=RATE, options={"b": "160000"})
            self._audio.codec_context.layout = "stereo"
        self._samples = 0

    def video(self, frame, index: int) -> None:
        out = self._reformat.reformat(frame, format="yuv420p", dst_colorspace="ITU709")
        out.pts, out.time_base = index, Fraction(1, self._fps)
        self._file.mux(self._video.encode(out))

    def audio(self, data: bytes) -> None:
        frame = self._av.AudioFrame(format="s16", layout="stereo", samples=len(data) // SAMPLE_BYTES)
        frame.planes[0].update(data)
        frame.sample_rate = RATE
        frame.pts, frame.time_base = self._samples, Fraction(1, RATE)
        self._samples += frame.samples
        self._file.mux(self._audio.encode(frame))

    def close(self) -> None:
        try:
            self._file.mux(self._video.encode(None))
            if self._audio is not None:
                self._file.mux(self._audio.encode(None))
        finally:
            self._file.close()


def preload() -> None:
    """Carga FFmpeg entero en un solo hilo; a medias desde dos a la vez, falla."""
    import av  # noqa: F401
    import av.filter  # noqa: F401


# --- Grabador ---------------------------------------------------------------------
class Recorder:
    """Una grabación. `on_finished(resultado)` se llama desde un hilo secundario."""

    def __init__(self, path: str, rect: Rect, *, system_audio: bool, microphone: bool,
                 on_finished: Callable[[RecordingResult], None] | None = None, log=None,
                 fps: int = FPS, source_factory=open_source, audio_factory=AudioInput):
        left, top, right, bottom = rect
        preload()
        # H.264 (4:2:0) necesita dimensiones pares
        self.width, self.height = (right - left) // 2 * 2, (bottom - top) // 2 * 2
        if min(self.width, self.height) < MIN_SIZE:
            raise RecorderError("La zona elegida es demasiado pequeña para grabarla.")
        self.rect: Rect = (left, top, left + self.width, top + self.height)
        self.path = path
        self.clock = Clock()
        self._fps = fps
        self._log = log
        self._on_finished = on_finished
        self._source_factory = source_factory
        self._frames: queue.Queue = queue.Queue(8)
        self._stop = threading.Event()
        self._error = ""
        self._dropped = 0
        self._thumb = None
        self.result: RecordingResult | None = None
        self._audio = audio_factory(self.clock, system_audio, microphone, log) if system_audio or microphone else None
        self.warnings: list[str] = list(self._audio.warnings) if self._audio else []
        self._capture_thread = threading.Thread(target=self._capture, daemon=True, name="EasyCaptureVideo")
        self._write_thread = threading.Thread(target=self._write, daemon=True, name="EasyCaptureEncoder")

    def start(self) -> None:
        self._write_thread.start()
        self._capture_thread.start()

    def toggle_pause(self) -> bool:
        """Devuelve True si queda en pausa."""
        if self.clock.running:
            self.clock.pause()
            return True
        self.clock.start()
        return False

    def stop(self) -> None:
        self.clock.pause()
        self._stop.set()

    def wait(self, timeout: float | None = None) -> RecordingResult | None:
        self._write_thread.join(timeout)
        return self.result

    # --- hilo de captura
    def _capture(self) -> None:
        source = None
        try:
            last, failing_since = -1, None
            while not self._stop.is_set():
                try:
                    if source is None:
                        source = self._source_factory(self.rect, self._fps, self._log)
                    frame = source.grab()
                    failing_since = None
                except Exception as exc:
                    # Pantalla bloqueada, aviso de administrador, cambio de resolución...
                    self._log and self._log("captura de vídeo", repr(exc))
                    if source is not None:
                        source.close()
                        source = None
                    if last < 0:
                        failing_since = failing_since or time.monotonic()
                        if time.monotonic() - failing_since > 3:
                            raise RecorderError("No se pudo capturar la pantalla.") from exc
                    self._stop.wait(0.3)
                    continue
                if last < 0:
                    self._thumb = frame.to_image()
                    if self._stop.is_set():
                        break
                    self.clock.start()  # el tiempo cuenta desde la primera imagen
                elif not self.clock.running:
                    continue
                index = int(self.clock.elapsed() * self._fps)
                if index <= last:
                    continue
                last = index
                try:
                    self._frames.put_nowait((index, frame))
                except queue.Full:
                    self._dropped += 1  # el equipo no da abasto: se repite la imagen anterior
        except Exception as exc:
            self._fail(exc)
        finally:
            if source is not None:
                source.close()
            self._stop.set()
            self._frames.put(None)

    def _fail(self, exc: Exception) -> None:
        self._log and self._log("error al grabar", repr(exc))
        if not self._error:
            self._error = str(exc) if isinstance(exc, RecorderError) else f"La grabación se interrumpió: {exc}"
        self.stop()

    # --- hilo de escritura
    def _write_audio(self, writer: Mp4Writer, everything: bool = False) -> None:
        tracks = self._audio.tracks if self._audio else []
        while tracks:
            size = min(track.available for track in tracks)
            if size < BLOCK and not (everything and size):
                return
            size = min(size, BLOCK)
            writer.audio(mix([track.take(size) for track in tracks]))

    def _write(self) -> None:
        writer = None
        last = -1
        tracks = self._audio.tracks if self._audio else []
        try:
            writer = Mp4Writer(self.path, self.width, self.height, self._fps, bool(tracks))
            while True:
                try:
                    item = self._frames.get(timeout=0.1)
                except queue.Empty:
                    item = ()
                if item is None:
                    break
                if item:
                    writer.video(item[1], item[0])
                    last = item[0]
                for track in tracks:
                    track.drain(self.clock.elapsed())
                self._write_audio(writer)
            if last >= 0:
                # El sonido termina con la última imagen
                end = (last + 1) / self._fps
                for track in tracks:
                    track.finish(end)
                written = writer._samples
                limit = max(0, int(end * RATE) - written)
                while tracks and limit:
                    size = min(limit, BLOCK, *(t.available for t in tracks))
                    if not size:
                        break
                    writer.audio(mix([t.take(size) for t in tracks]))
                    limit -= size
        except Exception as exc:
            self._fail(exc)
            self._discard_frames()
        finally:
            if self._audio is not None:
                self._audio.close()
            if writer is not None:
                try:
                    writer.close()
                except Exception as exc:
                    self._fail(exc)
            self._finish(last)

    def _discard_frames(self) -> None:
        """Libera al hilo de captura, que puede estar esperando sitio en la cola."""
        while self._capture_thread.is_alive():
            try:
                if self._frames.get(timeout=0.2) is None:
                    return
            except queue.Empty:
                pass

    def _finish(self, last: int) -> None:
        result = RecordingResult(width=self.width, height=self.height, dropped=self._dropped,
                                 duration=(last + 1) / self._fps, thumb=self._thumb,
                                 error=self._error, warnings=list(self.warnings))
        if last >= 0 and os.path.isfile(self.path) and os.path.getsize(self.path):
            result.path = self.path
            if self._error:
                result.warnings.append(self._error + " Se ha guardado lo grabado hasta ese momento.")
            if any(t.name == "microphone" and not t.heard for t in (self._audio.tracks if self._audio else [])):
                result.warnings.append("El micrófono no recogió ningún sonido. Revisa si está silenciado o si "
                                       "Windows permite usarlo (Configuración → Privacidad → Micrófono).")
        else:
            result.error = self._error or "No se grabó ninguna imagen."
            try:
                os.remove(self.path)
            except OSError:
                pass
        self.result = result
        if self._on_finished is not None:
            self._on_finished(result)


def format_duration(seconds: float) -> str:
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    return (f"{hours}:" if hours else "") + f"{rest // 60:02d}:{rest % 60:02d}"
