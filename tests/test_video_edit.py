"""Editor de vídeo: el montaje, el archivo que sale y la ventana."""
import math
import os
import shutil
import sys
import tempfile
import time
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import av
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from easy_capture import app as app_module
from easy_capture import capture_service, config, exporter, video_edit, video_recorder as vr
from easy_capture.ui import dialogs, theme, video_player
from easy_capture.ui.video_editor import VideoEditor
from easy_capture.video_edit import AudioReader, Clip, Cut, FrameReader, Montage, Zone, hide_zones, read_info

COLORS = [(200, 30, 30), (30, 160, 60), (40, 70, 200), (210, 180, 30), (150, 40, 170), (30, 170, 180)]
qapp = QApplication.instance() or QApplication([])


def make_video(path, seconds=6, audio=True, still=False):
    """Un color y un tono distintos cada segundo. Con `still`, solo hay imagen cuando cambia."""
    vr.preload()
    writer = vr.Mp4Writer(str(path), 160, 90, 30, audio)
    for i in range(seconds * 30):
        if not still or i % 30 == 0:
            writer.video(av.VideoFrame.from_image(Image.new("RGB", (160, 90), COLORS[i // 30])), i)
        if audio:
            tone = 2 * math.pi * 220 * (1 + i // 30) / 48000
            writer.audio(array("h", [v for n in range(i * 1600, (i + 1) * 1600)
                                     for v in (int(8000 * math.sin(tone * n)),) * 2]).tobytes())
    writer.close()
    return str(path)


def color_at(path, t):
    """Qué segundo del vídeo de prueba se ve en `t`."""
    reader = FrameReader(path)
    try:
        pixel = reader.at(t).to_image().getpixel((80, 45))
    finally:
        reader.close()
    return min(range(len(COLORS)), key=lambda i: sum(abs(a - b) for a, b in zip(pixel, COLORS[i])))


def tone_at(path, t):
    """El tono (en múltiplos de 220 Hz) que suena en el medio segundo que sigue a `t`; 0: silencio."""
    reader = AudioReader(path)
    try:
        data = array("h", b"".join(reader.blocks(t, 24000)))[::2]
    finally:
        reader.close()
    return round(sum(a < 0 <= b for a, b in zip(data, data[1:])) * 2 / 220) if max(data) > 200 else 0


class MontageTests(unittest.TestCase):
    def test_split_move_remove_and_undo(self):
        m = Montage(6.0)
        self.assertTrue(m.split(2.0))
        self.assertTrue(m.split(4.0))
        self.assertEqual(m.clips, (Clip(0, 2), Clip(2, 4), Clip(4, 6)))
        self.assertEqual(m.selected, 2)
        self.assertTrue(m.move(2, 0))
        self.assertEqual([c.start for c in m.clips], [4, 0, 2])
        self.assertEqual(m.locate(2.5), (1, 0.5))
        self.assertTrue(m.remove(1))
        self.assertEqual(m.total, 4)
        for _ in range(4):
            self.assertTrue(m.undo())
        self.assertFalse(m.undo())
        self.assertEqual(m.clips, (Clip(0, 6.0),))
        for _ in range(4):
            self.assertTrue(m.redo())
        self.assertEqual([c.start for c in m.clips], [4, 2])

    def test_limits(self):
        m = Montage(3.0)
        self.assertFalse(m.split(0.05))
        self.assertFalse(m.split(2.98))
        self.assertFalse(m.remove(0), "siempre queda un clip")
        self.assertFalse(m.move(0, 1))
        m.trim(0, -5, 99)
        self.assertEqual(m.clips, (Clip(0, 3.0),))
        m.trim(0, 2.99, 3.0)
        self.assertGreaterEqual(m.clips[0].length, video_edit.MIN_CLIP - 1e-6)
        m.trim(0, m.clips[0].start, 0.0)
        self.assertGreaterEqual(m.clips[0].length, video_edit.MIN_CLIP - 1e-6)

    def test_cuts_fall_between_frames(self):
        m = Montage(4.0, 30, 0.02)
        m.split(1.043)  # se ve la imagen que apareció en 0,02 + 30/30
        self.assertAlmostEqual(m.clips[1].start, 1.02)

    def test_mute_one_or_all(self):
        m = Montage(4.0)
        m.split(2.0)
        m.toggle_mute()
        self.assertEqual([c.muted for c in m.clips], [False, True])
        m.selected = -1
        m.toggle_mute()
        self.assertEqual([c.muted for c in m.clips], [True, True])
        m.toggle_mute()
        self.assertEqual([c.muted for c in m.clips], [False, False])

    def test_a_new_change_forgets_what_was_undone(self):
        m = Montage(4.0)
        m.split(2.0)
        m.undo()
        m.split(1.0)
        self.assertFalse(m.can_redo())


class SpeedAndZoneTests(unittest.TestCase):
    def test_speed_changes_the_length(self):
        m = Montage(6.0)
        m.split(2.0)
        self.assertTrue(m.set_speed(2.0))
        self.assertEqual((m.total, m.speed), (4, 2))
        self.assertEqual(m.locate(3.0), (1, 4.0))
        m.selected = -1
        self.assertEqual(m.speed, 0, "no coinciden")
        m.set_speed(0.5)
        self.assertEqual(m.total, 12)
        m.undo()
        m.undo()
        self.assertEqual(m.total, 6)

    def test_change_only_a_part(self):
        m = Montage(6.0)
        self.assertTrue(m.choose_part(4.0, 1.0))
        self.assertEqual((m.part, m.selected, len(m.clips)), ((1, 4), -1, 1), "elegir no corta")
        m.toggle_mute()
        self.assertEqual(m.clips, (Clip(0, 1), Clip(1, 4, True), Clip(4, 6)))
        self.assertEqual((m.selected, m.part), (1, None))
        m.undo()
        self.assertEqual(m.clips, (Clip(0, 6.0),), "se deshace de una vez")

    def test_a_part_over_several_clips(self):
        m = Montage(6.0)
        m.split(2.0)
        m.set_speed(2.0)  # 0-2, y 2-6 al doble: dura 4
        m.choose_part(1.0, 3.0)
        self.assertEqual((m.muted, m.speed), (False, 0))
        m.toggle_mute()
        self.assertEqual([(c.start, c.end, c.muted) for c in m.clips],
                         [(0, 1, False), (1, 2, True), (2, 4, True), (4, 6, False)])
        self.assertEqual(m.part, (1, 3))
        self.assertTrue(m.muted)
        m.set_speed(4.0)
        self.assertEqual(m.part, (1, 1.75))
        self.assertTrue(m.remove_part())
        self.assertEqual([(c.start, c.end) for c in m.clips], [(0, 1), (4, 6)])

    def test_part_limits(self):
        m = Montage(6.0)
        m.split(2.0)
        self.assertFalse(m.choose_part(3.0, 3.02))
        self.assertTrue(m.choose_part(2.03, 9.0))
        self.assertEqual((m.part, m.selected), (None, 1), "es justo un clip")
        m.choose_part(0, 6)
        self.assertFalse(m.remove_part(), "siempre queda algo")
        m.choose_part(1.0, 3.0)
        m.add_zone(0, 0, 50, 50, 0.0)
        self.assertEqual([(z.start, z.end) for z in m.zones], [(1, 3)], "una zona, sin cortar")
        self.assertEqual(len(m.clips), 2)

    def test_a_zone_lasts_as_long_as_its_clip(self):
        m = Montage(6.0)
        m.split(2.0)
        m.add_zone(10, 10, 40, 30, 3.0, "redact")
        self.assertEqual(m.zones, (Zone(10, 10, 40, 30, 2.0, 6.0, "redact"),))
        self.assertEqual((m.selected, m.zone), (-1, 0))
        self.assertEqual([m.zones[0].active(t) for t in (1.9, 2.0, 5.9)], [False, True, True])
        m.change_zone(0, m.zone_between(0, 3.0, 5.0))
        self.assertEqual((m.zones[0].start, m.zones[0].end), (3, 5))
        self.assertEqual(m.zone_shifted(0, 9).end, 6)
        self.assertEqual(m.zone_shifted(0, -9).start, 0)
        m.remove_zone(0)
        self.assertEqual((m.zones, m.zone), ((), -1))
        m.undo()
        self.assertEqual(len(m.zones), 1)

    def test_hidden_part_only(self):
        """Lo de dentro no se puede leer; lo de fuera y la imagen original no cambian."""
        vr.preload()
        picture = Image.new("RGB", (320, 180), "white")
        for x in range(0, 320, 4):
            picture.paste((0, 0, 0), (x, 0, x + 2, 180))
        frame = av.VideoFrame.from_image(picture).reformat(format="yuv420p")
        before = [bytes(p) for p in frame.planes]
        for style in ("blur", "pixelate", "redact"):
            out = hide_zones(frame, [Zone(101, 41, 99, 59, 0, 5, style)], 1.0)
            grey = out.to_image().convert("L")
            low, high = grey.crop((115, 41, 186, 100)).getextrema()  # junto al borde se aclara u oscurece
            self.assertLess(high - low, 40, style)
            plain = frame.to_image().convert("L")
            for box in ((0, 0, 320, 40), (0, 102, 320, 180), (0, 0, 100, 180), (202, 0, 320, 180)):
                self.assertEqual(grey.crop(box).tobytes(), plain.crop(box).tobytes(), style)
        self.assertEqual([bytes(p) for p in frame.planes], before)
        self.assertIs(hide_zones(frame, [Zone(0, 0, 50, 50, 2, 5)], 1.0), frame)


class VideoCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp())
        cls.video = make_video(cls.folder / "vídeo.mp4")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)


class RenderTests(VideoCase):
    def export(self, clips, name="salida.mp4", source=None, progress=None):
        return exporter.export(Cut(source or self.video, tuple(clips)), str(self.folder / name), progress)

    def test_order_colors_and_sound(self):
        out = self.export((Clip(4, 6), Clip(0, 1, True), Clip(2, 3)))
        info = read_info(out)
        self.assertAlmostEqual(info.duration, 4, delta=0.06)
        self.assertEqual((info.width, info.height, info.audio), (160, 90, True))
        self.assertEqual([color_at(out, t + 0.5) for t in range(4)], [4, 5, 0, 2])
        self.assertEqual([tone_at(out, t + 0.25) for t in range(4)], [5, 6, 0, 3])

    def test_no_frame_from_the_other_side_of_the_cut(self):
        info = read_info(self.video)
        m = Montage(info.duration, info.fps, info.phase)
        m.split(3 + info.phase + 0.01)
        out = self.export((m.clips[1],))
        self.assertEqual(color_at(out, 0.0), 3)

    def test_all_muted_has_no_sound_track(self):
        out = self.export((Clip(1, 2, True), Clip(3, 4, True)))
        self.assertFalse(read_info(out).audio)

    def test_muting_the_whole_video_keeps_the_same_images(self):
        info = read_info(self.video)
        with mock.patch.object(video_edit, "Mp4Writer", side_effect=AssertionError("no hacía falta recodificar")):
            out = self.export((Clip(0, info.duration, True),))
        self.assertFalse(read_info(out).audio)
        with av.open(self.video) as a, av.open(out) as b:
            self.assertEqual([bytes(p) for p in a.demux(video=0) if p.size], [bytes(p) for p in b.demux(video=0) if p.size])

    def test_still_screen_and_no_audio(self):
        source = make_video(self.folder / "quieto.mp4", 4, audio=False, still=True)
        out = self.export((Clip(1.5, 2.5), Clip(0.2, 0.9)), source=source)
        self.assertAlmostEqual(read_info(out).duration, 1.7, delta=0.06)
        self.assertEqual([color_at(out, t) for t in (0.0, 0.3, 0.8, 1.2, 1.6)], [1, 1, 2, 0, 0])

    def test_speed_keeps_the_pitch(self):
        out = self.export((Clip(1, 3, speed=2.0), Clip(4, 5, speed=0.5), Clip(0, 4, speed=4.0)))
        self.assertAlmostEqual(read_info(out).duration, 4, delta=0.06)
        self.assertEqual([color_at(out, t) for t in (0.2, 0.8, 1.5, 2.5, 3.1, 3.4, 3.9)], [1, 2, 4, 4, 0, 1, 3])
        self.assertEqual([tone_at(out, t) for t in (0.0, 0.5, 1.3, 2.2)], [2, 3, 5, 5])

    def zone_seen(self, path, t):
        reader = FrameReader(path)
        try:
            image = reader.at(t).to_image()
        finally:
            reader.close()
        return sum(image.getpixel((40, 40))) < 30, sum(image.getpixel((130, 70))) < 30

    def test_zone_follows_its_clip(self):
        """Tapada del segundo 2 al 3; el clip que lo contiene se pone delante y va al doble."""
        zone = Zone(20, 20, 40, 40, 2, 3, "redact")
        out = exporter.export(Cut(self.video, (Clip(2, 4, speed=2.0), Clip(0, 2)), (zone,)), str(self.folder / "zona.mp4"))
        self.assertEqual([self.zone_seen(out, t) for t in (0.0, 0.2, 0.45, 0.6, 1.5, 2.5)],
                         [(True, False)] * 3 + [(False, False)] * 3)

    def test_zone_starts_while_the_screen_is_still(self):
        source = make_video(self.folder / "quieto2.mp4", 3, audio=False, still=True)
        zone = Zone(20, 20, 40, 40, 0.5, 1.5, "redact")
        info = read_info(source)
        out = exporter.export(Cut(source, (Clip(0, info.duration),), (zone,)), str(self.folder / "zona2.mp4"))
        self.assertEqual([self.zone_seen(out, t)[0] for t in (0.3, 0.6, 0.9, 1.1, 1.4, 1.6, 1.9)],
                         [False, True, True, True, True, False, False])

    def test_gif(self):
        out = self.export((Clip(1, 2), Clip(4, 5)), "salida.gif")
        with Image.open(out) as gif:
            self.assertAlmostEqual(gif.n_frames, 25, delta=1)
        self.assertEqual([p.name for p in self.folder.iterdir() if p.name.startswith("~")], [])

    def test_cancel_leaves_nothing_behind(self):
        with self.assertRaises(exporter.ExportCancelled):
            self.export((Clip(0, 5),), "cancelado.mp4", progress=lambda v: v < 0.3)
        self.assertEqual([p.name for p in self.folder.iterdir() if "cancelado" in p.name], [])

    def test_never_over_the_original(self):
        with self.assertRaises(exporter.ExportError):
            self.export((Clip(0, 1),), "vídeo.mp4")

    def test_not_a_video(self):
        bad = self.folder / "malo.mp4"
        bad.write_bytes(b"esto no es un video" * 50)
        with self.assertRaises(video_edit.VideoError):
            read_info(str(bad))


def wait(until, seconds=8.0):
    end = time.time() + seconds
    while not until():
        if time.time() > end:
            raise AssertionError("no llegó a tiempo")
        qapp.processEvents()
        time.sleep(0.005)


class SilentAudio(video_player._Session):
    """Para las pruebas: el sonido no sale por los altavoces."""

    def __init__(self, path, clips, zones, start, size, _audio, log):
        super().__init__(path, clips, zones, start, size, False, log)


class WindowTests(VideoCase):
    def setUp(self):
        theme.apply(qapp, "light")
        patch = mock.patch.object(video_player, "_Session", SilentAudio)
        patch.start()
        self.addCleanup(patch.stop)
        self.editor = VideoEditor(self.video)
        self.editor.resize(1100, 700)
        self.editor.show()
        self.line, self.montage = self.editor.timeline, self.editor.montage
        self.addCleanup(self.close)

    def close(self):
        self.editor._dirty = False
        self.editor.close()

    def mouse(self, kind, x, y, buttons=Qt.MouseButton.LeftButton):
        button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
        pos = QPointF(x, y)
        QApplication.sendEvent(self.line, QMouseEvent(kind, pos, self.line.mapToGlobal(pos), button, buttons,
                                                      Qt.KeyboardModifier.NoModifier))

    def drag(self, x0, x1, y=80, release=True):
        self.mouse(QEvent.Type.MouseButtonPress, x0, y)
        for k in range(1, 9):
            self.mouse(QEvent.Type.MouseMove, x0 + (x1 - x0) * k / 8, y)
        if release:
            self.mouse(QEvent.Type.MouseButtonRelease, x1, y, Qt.MouseButton.NoButton)

    def key(self, key, mods=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.editor, key, mods)

    def split_in_three(self):
        for t in (2, 4):
            self.editor._go(t + 0.03)
            self.key(Qt.Key.Key_S)
        self.assertEqual(len(self.montage.clips), 3)

    def test_drag_a_clip_to_another_place(self):
        self.split_in_three()
        self.drag(self.line.x_of(5), self.line.x_of(0.3))
        self.assertEqual([round(c.start) for c in self.montage.clips], [4, 0, 2])
        self.assertEqual(self.montage.selected, 0)
        self.assertEqual(self.editor.position, 0)
        self.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual([round(c.start) for c in self.montage.clips], [0, 2, 4])

    def test_escape_cancels_the_drag(self):
        self.split_in_three()
        before = self.montage.clips
        self.drag(self.line.x_of(5), self.line.x_of(0.3), release=False)
        self.key(Qt.Key.Key_Escape)
        self.mouse(QEvent.Type.MouseButtonRelease, 30, 80, Qt.MouseButton.NoButton)
        self.assertEqual(self.montage.clips, before)

    def test_trim_with_the_handles(self):
        self.drag(self.line.x_of(0) + 3, self.line.x_of(1) + 3)
        self.assertAlmostEqual(self.montage.clips[0].start, 1, delta=0.05)
        self.assertEqual(self.editor.position, 0)
        self.drag(self.line.x_of(self.montage.total) - 3, self.line.x_of(self.montage.total - 2) - 3)
        self.assertAlmostEqual(self.montage.total, 3, delta=0.1)
        self.drag(self.line.x_of(0) + 3, self.line.x_of(0) - 2000)
        self.assertEqual(self.montage.clips[0].start, 0, "lo recortado se puede recuperar")

    def test_click_moves_the_cursor_and_chooses(self):
        self.split_in_three()
        self.drag(self.line.x_of(1), self.line.x_of(1))
        self.assertEqual(self.montage.selected, 0)
        self.assertAlmostEqual(self.editor.position, 1, delta=0.02)
        wait(lambda: self.editor.stage._image.width() > 10)

    def test_keys(self):
        self.split_in_three()
        self.key(Qt.Key.Key_M)
        self.assertEqual([c.muted for c in self.montage.clips], [False, False, True])
        self.key(Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
        self.assertEqual([c.muted for c in self.montage.clips], [False, True, False])
        self.key(Qt.Key.Key_Delete)
        self.assertEqual([c.muted for c in self.montage.clips], [False, False])
        self.key(Qt.Key.Key_End)
        self.assertAlmostEqual(self.editor.position, self.montage.total)
        self.key(Qt.Key.Key_Escape)
        self.assertEqual(self.montage.selected, -1)
        self.assertFalse(self.editor.btn_remove.isEnabled())

    def test_plays_across_a_cut_and_stops_at_the_end(self):
        self.editor._go(1.03)
        self.editor.split()
        self.editor._go(5.03)
        self.editor.split()
        self.montage.selected = 1
        self.editor.remove_clip()  # quedan los segundos 0 y 5
        self.editor._go(0.7)
        seen = []
        self.editor.player.frame.connect(lambda image: seen.append(image.pixelColor(20, 20)))
        self.key(Qt.Key.Key_Space)
        self.assertTrue(self.editor.player.playing)
        wait(lambda: not self.editor.player.playing)
        self.assertAlmostEqual(self.editor.position, self.montage.total, delta=0.05)
        near = [min(range(6), key=lambda i: abs(c.red() - COLORS[i][0]) + abs(c.green() - COLORS[i][1])
                    + abs(c.blue() - COLORS[i][2])) for c in seen]
        self.assertEqual(sorted(set(near), key=near.index), [0, 5])
        self.assertGreater(len(seen), 15)

    def stage_drag(self, a, b):
        """De un píxel del vídeo a otro."""
        stage = self.editor.stage
        area, k = stage.area(), stage._scale()
        points = [QPointF(area.x() + x * k, area.y() + y * k) for x, y in (a, b)]
        steps = [(QEvent.Type.MouseButtonPress, points[0]), (QEvent.Type.MouseMove, (points[0] + points[1]) / 2),
                 (QEvent.Type.MouseMove, points[1]), (QEvent.Type.MouseButtonRelease, points[1])]
        for kind, pos in steps:
            button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
            QApplication.sendEvent(stage, QMouseEvent(kind, pos, stage.mapToGlobal(pos), button, Qt.MouseButton.LeftButton,
                                                      Qt.KeyboardModifier.NoModifier))

    def test_draw_move_and_resize_a_zone(self):
        self.split_in_three()
        self.editor._go(3)
        self.key(Qt.Key.Key_D)
        self.assertTrue(self.editor.stage.drawing)
        self.stage_drag((20, 20), (70, 60))
        self.assertFalse(self.editor.stage.drawing)
        zone, = self.montage.zones
        self.assertEqual((zone.x, zone.y, zone.width, zone.height, zone.style), (20, 20, 50, 40, "blur"))
        self.assertEqual((round(zone.start), round(zone.end)), (2, 4))
        self.stage_drag((45, 40), (65, 50))
        self.assertEqual((self.montage.zones[0].x, self.montage.zones[0].y), (40, 30))
        self.stage_drag((90, 70), (110, 80))
        self.assertEqual((self.montage.zones[0].width, self.montage.zones[0].height), (70, 50))
        self.stage_drag((75, 55), (900, 900))
        self.assertEqual((self.montage.zones[0].x, self.montage.zones[0].y), (90, 40), "no se sale de la imagen")
        self.assertTrue(self.editor.style_choice.isVisible())
        self.editor.style_choice.setCurrentIndex(2)
        self.assertEqual(self.montage.zones[0].style, "redact")
        wait(lambda: self.editor.stage._image.pixelColor(120, 60).lightness() < 10)
        self.key(Qt.Key.Key_Delete)
        self.assertEqual((self.montage.zones, len(self.montage.clips)), ((), 3))
        self.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(self.montage.zones), 1)
        self.assertEqual(self.editor.cut().zones, self.montage.zones)

    def test_change_when_a_zone_starts_and_ends(self):
        self.montage.add_zone(20, 20, 40, 40, 1.0)
        self.editor._changed()
        y = self.line.height() - 15
        self.drag(self.line.x_of(0) + 4, self.line.x_of(2), y)
        self.assertAlmostEqual(self.montage.zones[0].start, 2, delta=0.05)
        self.drag(self.line.x_of(6) - 4, self.line.x_of(4), y)
        self.assertAlmostEqual(self.montage.zones[0].end, 4, delta=0.05)
        self.drag(self.line.x_of(3), self.line.x_of(4), y)
        self.assertAlmostEqual(self.montage.zones[0].start, 3, delta=0.06)
        self.assertAlmostEqual(self.montage.zones[0].end, 5, delta=0.06)
        self.assertEqual(len(self.montage.clips), 1)
        self.drag(self.line.x_of(1), self.line.x_of(1))
        self.assertEqual((self.montage.selected, self.montage.zone), (0, -1))

    def test_select_a_part_and_mute_it(self):
        self.key(Qt.Key.Key_P)
        self.assertTrue(self.line.selecting)
        self.drag(self.line.x_of(1), self.line.x_of(3))
        self.assertFalse(self.line.selecting)
        self.assertAlmostEqual(self.montage.part[0], 1, delta=0.05)
        self.assertAlmostEqual(self.editor.position, 1, delta=0.05)
        self.assertEqual(self.editor.btn_remove.text(), "Quitar parte")
        self.drag(self.line.x_of(3) - 4, self.line.x_of(4) - 4)
        self.assertAlmostEqual(self.montage.part[1], 4, delta=0.06)
        self.editor.grab()
        self.editor.btn_mute.click()
        self.assertEqual([(round(c.start), round(c.end), c.muted) for c in self.montage.clips],
                         [(0, 1, False), (1, 4, True), (4, 6, False)])
        self.assertEqual(self.montage.selected, 1)
        out = exporter.export(self.editor.cut(), str(self.folder / "parte.mp4"))
        self.assertEqual([tone_at(out, t + 0.25) for t in range(6)], [1, 0, 0, 0, 5, 6])

    def test_shift_drag_escape_and_remove_a_part(self):
        x0, x1 = self.line.x_of(2), self.line.x_of(5)
        for kind, x in ((QEvent.Type.MouseButtonPress, x0), (QEvent.Type.MouseMove, x1), (QEvent.Type.MouseButtonRelease, x1)):
            pos = QPointF(x, 80)
            QApplication.sendEvent(self.line, QMouseEvent(
                kind, pos, self.line.mapToGlobal(pos), Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier))
        part = self.montage.part
        self.assertAlmostEqual(part[1] - part[0], 3, delta=0.06)
        self.key(Qt.Key.Key_Escape)
        self.assertIsNone(self.montage.part)
        self.montage.choose_part(*part)
        self.key(Qt.Key.Key_Delete)
        self.assertAlmostEqual(self.montage.total, 3, delta=0.1)
        self.assertAlmostEqual(self.editor.position, 2, delta=0.05)

    def test_speed_keeps_the_same_image_under_the_cursor(self):
        self.editor._go(3)
        self.editor.set_speed(2.0)
        self.assertAlmostEqual(self.montage.total, 3, delta=0.05)
        self.assertAlmostEqual(self.editor.position, 1.5, delta=0.02)
        self.assertEqual(self.editor.btn_speed.text(), "×2")
        self.editor.toggle_play()
        start = time.time()
        wait(lambda: not self.editor.player.playing)
        self.assertLess(time.time() - start, 2.4)
        self.editor.grab()

    def test_save_a_frame(self):
        self.montage.add_zone(20, 20, 40, 40, 1.0, "redact")
        self.editor._go(4.5)
        got = []
        self.editor.frame_requested.connect(lambda image, when: got.append((image, when)))
        self.key(Qt.Key.Key_C)
        image, when = got[0]
        self.assertEqual((image.width(), image.height(), when), (160, 90, "0:04,5"))
        self.assertLess(image.pixelColor(40, 40).lightness(), 10)
        self.assertGreater(image.pixelColor(130, 70).red(), 120)

    def test_zoom_and_scroll(self):
        self.editor._go(3)
        x = self.line.x_of(3)
        for _ in range(4):
            self.editor.btn_zoom_in.click()
        self.assertAlmostEqual(self.line.x_of(3), x, delta=1.5)
        self.assertTrue(self.editor.bar.isVisible())
        self.editor.bar.setValue(self.editor.bar.maximum())
        self.assertAlmostEqual(self.line.x_of(self.montage.total), self.line.width() - 18, delta=2)
        self.editor.btn_fit.click()
        self.assertFalse(self.editor.bar.isVisible())

    def test_film_and_volume_arrive(self):
        wait(lambda: len(self.line._thumbs) >= 11 and self.line._peaks)
        self.assertGreater(max(self.line._peaks), 40)
        self.editor.grab()

    def test_unsaved_changes_are_asked_for(self):
        self.editor._go(2)
        self.editor.split()
        with mock.patch.object(dialogs, "ask_save", return_value=None) as ask:
            self.assertFalse(self.editor.close())
            ask.assert_called_once()
        cuts = []
        self.editor.save_requested.connect(cuts.append)
        with mock.patch.object(dialogs, "ask_save", return_value=True):
            self.assertFalse(self.editor.close(), "espera a que termine de guardarse")
        self.assertEqual(cuts, [Cut(self.video, self.montage.clips)])
        closed = []
        self.editor.closed.connect(closed.append)
        self.editor.save_finished("copia.mp4")
        self.assertEqual(closed, [self.video])

    def test_a_failed_save_keeps_the_changes(self):
        self.editor._go(2)
        self.editor.split()
        self.editor.save()
        self.assertFalse(self.editor.btn_save.isEnabled())
        self.editor.save_finished("")
        self.assertTrue(self.editor._dirty)
        self.assertTrue(self.editor.btn_save.isEnabled())

    def test_the_file_can_be_deleted_after_releasing(self):
        copy = str(self.folder / "borrar.mp4")
        shutil.copyfile(self.video, copy)
        editor = VideoEditor(copy)
        editor.show()
        editor._go(3)
        qapp.processEvents()
        editor.release()
        os.remove(copy)
        editor.close()


class AppTests(VideoCase):
    """Guardar desde el editor deja el vídeo nuevo entre las capturas."""

    def test_save_adds_a_capture(self):
        with mock.patch.object(config, "load_history", return_value=[]), \
                mock.patch.object(config, "add_history_entry") as add, \
                mock.patch.object(capture_service.paths, "data_dir", return_value=self.folder):
            app = SimpleNamespace(window=mock.Mock(), log=print, toasts=mock.Mock(), exports=None)
            from PySide6.QtCore import QObject

            class Owner(QObject):
                pass

            owner = Owner()
            owner.__dict__.update(vars(app))
            from easy_capture.ui.exporting import ExportManager

            owner.exports = ExportManager(owner)
            editor = VideoEditor(self.video)
            editor._go(2)
            editor.split()
            editor.montage.remove(0)
            editor._changed()
            editor.save_requested.connect(lambda cut: app_module.EasyCaptureApp._save_video(owner, cut, editor))
            editor.save()
            wait(lambda: editor._saving is None)
            self.assertFalse(editor._dirty)
            entry = add.call_args[0][0]
            self.assertEqual(os.path.basename(entry["path"]), "vídeo editado.mp4")
            self.assertAlmostEqual(entry["duration"], 4, delta=0.1)
            self.assertTrue(os.path.exists(entry["thumb"]))
            self.assertTrue(os.path.exists(self.video))
            editor.close()


if __name__ == "__main__":
    unittest.main()
