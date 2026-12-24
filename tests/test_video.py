"""Grabación de vídeo con una pantalla y un audio simulados."""
import math
import os
import sys
import tempfile
import threading
import time
import unittest
from array import array
from pathlib import Path

import av

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from easy_capture import video_recorder as vr

RATE = vr.RATE


def solid(width, height, bgr):
    frame = av.VideoFrame(width, height, "bgr0")
    plane = frame.planes[0]
    plane.update((bytes((*bgr, 0)) * (plane.line_size // 4)) * height)
    return frame


class FakeScreen:
    """Negra; blanca en cada segundo exacto durante 0,2 s."""

    recorder = None

    def __init__(self, rect, fps, log=None):
        self.size = rect[2] - rect[0], rect[3] - rect[1]

    def grab(self):
        time.sleep(1 / 60)
        now = FakeScreen.recorder.clock.elapsed()
        return solid(*self.size, (255, 255, 255) if now % 1 < 0.2 else (0, 0, 0))

    def close(self):
        pass


class FakeAudio:
    """Un pitido en cada segundo exacto, a la vez que la imagen blanca."""

    def __init__(self, clock, system, microphone, log=None, rate=44100):
        self.warnings = []
        self.tracks = [vr.AudioTrack(n, rate, 1) for n, on in (("system", system), ("microphone", microphone)) if on]
        self.closed = threading.Event()

        def run():
            n, position = rate // 50, 0
            while not self.closed.wait(0.005):
                while clock.running and position + n <= clock.elapsed() * rate:
                    data = array("h", [
                        int(9000 * math.sin(i)) if (position + i) / rate % 1 < 0.2 else 0 for i in range(n)])
                    position += n
                    for track in self.tracks:
                        track.push(clock.elapsed(), data.tobytes())
        threading.Thread(target=run, daemon=True).start()

    def close(self):
        self.closed.set()


def record(path, seconds, system=True, mic=False, during=None, screen=FakeScreen, audio=FakeAudio, size=(321, 200)):
    done = []
    rec = vr.Recorder(path, (0, 0, *size), system_audio=system, microphone=mic, on_finished=done.append,
                      source_factory=screen, audio_factory=audio)
    FakeScreen.recorder = rec
    rec.start()
    if during:
        during(rec)
    while rec._write_thread.is_alive() and rec.clock.elapsed() < seconds:
        time.sleep(0.01)
    rec.stop()
    result = rec.wait(10)
    assert done == [result]
    return result


def onsets(times_values, threshold):
    out, on = [], False
    for t, v in times_values:
        if v > threshold and not on:
            out.append(t)
        on = v > threshold
    return out


def decode(path):
    with av.open(path) as f:
        video = [(float(x.pts * x.time_base), bytes(x.planes[0])[x.planes[0].line_size * 50 + 50]) for x in f.decode(video=0)]
        stream = f.streams.video[0].codec_context
        info = {"size": (stream.width, stream.height), "audio": len(f.streams.audio)}
    sound = []
    if info["audio"]:
        with av.open(path) as f:
            for x in f.decode(audio=0):
                data = array("f", bytes(x.planes[0])[: x.samples * 4])
                start = float(x.pts * x.time_base)
                step = 96
                sound += [(start + i / RATE, max(map(abs, data[i:i + step]))) for i in range(0, len(data), step)]
    return info, video, sound


class VideoTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "v.mp4")

    def assert_synced(self, video, sound, count):
        seen, heard = onsets(video, 120), onsets(sound, 0.05)
        self.assertGreaterEqual(len(seen), count)
        for second in range(1, count):
            v = min(seen, key=lambda t: abs(t - second))
            a = min(heard, key=lambda t: abs(t - second))
            self.assertAlmostEqual(v, second, delta=0.1)
            self.assertAlmostEqual(a, v, delta=0.12)

    def test_with_audio_is_synced(self):
        result = record(self.path, 3.3, system=True, mic=True)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.warnings, [])
        info, video, sound = decode(self.path)
        self.assertEqual(info, {"size": (320, 200), "audio": 1})  # ancho impar -> par
        self.assertAlmostEqual(video[-1][0], 3.3, delta=0.15)
        self.assertAlmostEqual(sound[-1][0], video[-1][0], delta=0.1)
        self.assert_synced(video, sound, 4)
        self.assertEqual(result.thumb.size, (320, 200))

    def test_without_audio(self):
        def forbidden(*_a):
            raise AssertionError("no debe abrirse ningún dispositivo de audio")
        result = record(self.path, 0.5, system=False, audio=forbidden)
        self.assertTrue(result.ok)
        self.assertEqual(decode(self.path)[0]["audio"], 0)

    def test_pause_is_cut_out_and_stays_synced(self):
        def pause(rec):
            while rec.clock.elapsed() < 1.4:
                time.sleep(0.01)
            self.assertTrue(rec.toggle_pause())
            time.sleep(0.8)
            self.assertFalse(rec.toggle_pause())
        result = record(self.path, 3.3, during=pause)
        self.assertAlmostEqual(result.duration, 3.3, delta=0.15)
        _info, video, sound = decode(self.path)
        self.assert_synced(video, sound, 4)

    def test_stop_while_paused(self):
        def pause(rec):
            while rec.clock.elapsed() < 0.5:
                time.sleep(0.01)
            rec.toggle_pause()
            rec.stop()
        self.assertAlmostEqual(record(self.path, 0, during=pause).duration, 0.5, delta=0.1)

    def test_screen_unavailable_for_a_while(self):
        class Flaky(FakeScreen):
            def grab(self):
                if 0.5 < FakeScreen.recorder.clock.elapsed() < 1.0:
                    raise OSError("pantalla bloqueada")
                return super().grab()
        result = record(self.path, 1.6, screen=Flaky)
        self.assertTrue(result.ok)
        self.assertEqual(result.error, "")
        self.assertAlmostEqual(decode(self.path)[1][-1][0], 1.6, delta=0.15)

    def test_failures_leave_no_file(self):
        class Broken(FakeScreen):
            def __init__(self, *_a):
                raise OSError("sin pantalla")
        result = record(self.path, 0.01 + 99, screen=Broken, system=False)
        self.assertFalse(result.ok)
        self.assertIn("capturar la pantalla", result.error)
        self.assertFalse(os.path.exists(self.path))
        result = record(os.path.join(self.path, "no", "existe.mp4"), 99)
        self.assertFalse(result.ok)
        self.assertTrue(result.error)
        with self.assertRaises(vr.RecorderError):
            vr.Recorder(self.path, (0, 0, 10, 300), system_audio=False, microphone=False)

    def test_silent_microphone_warns(self):
        class Silent(FakeAudio):
            def __init__(self, clock, *_a):
                self.warnings, self.tracks = [], [vr.AudioTrack("microphone")]
            def close(self):
                pass
        result = record(self.path, 0.6, system=False, mic=True, audio=Silent)
        self.assertIn("micrófono", result.warnings[0])
        _info, video, sound = decode(self.path)
        self.assertAlmostEqual(sound[-1][0], video[-1][0], delta=0.1)

    def test_track_fills_gaps_and_mix_clips(self):
        track = vr.AudioTrack("system")
        block = array("h", [5] * 960 * 2).tobytes()  # 20 ms
        track.push(0.02, block)
        track.push(1.02, block)  # un segundo sin datos
        track.drain(1.02)
        self.assertEqual(track.available, int(1.02 * RATE))
        data = array("h", track.take(track.available))
        self.assertEqual((data[0], data[RATE], data[-1]), (5, 0, 5))
        loud = array("h", [30000, -30000]).tobytes()
        self.assertEqual(list(array("h", vr.mix([loud, loud]))), [32767, -32768])

    def test_interrupted_file_is_playable(self):
        writer = vr.Mp4Writer(self.path, 320, 200, 30, False)
        for i in range(200):
            writer.video(solid(320, 200, (i, i, i)), i)
        copy = self.path + ".corte.mp4"
        Path(copy).write_bytes(Path(self.path).read_bytes())  # como si se fuera la luz
        writer.close()
        with av.open(copy) as f:
            self.assertGreater(sum(1 for _ in f.decode(video=0)), 50)


if __name__ == "__main__":
    unittest.main()
