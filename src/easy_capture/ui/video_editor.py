"""Editor de vídeo: dividir, recortar, ordenar, quitar, acelerar y silenciar clips, y ocultar zonas.

El vídeo original no se toca nunca: al guardar se crea otro.
"""
from __future__ import annotations

import os
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollBar, QVBoxLayout, QWidget

from .. import config, exporter
from ..i18n import tr
from ..video_edit import MIN_ZONE, SPEEDS, Cut, FrameReader, Montage, Zone, hide_zones, read_info
from . import dialogs, theme
from .tape import paint_corners, paint_grips, size_text
from .timeline import Timeline, clock_text, speed_text
from .video_player import FilmLoader, Player, to_qimage
from .widgets import Segmented, format_when, make_button, make_label, make_menu, menu_icon, set_icon, tip_html


class _Stage(QWidget):
    """La imagen que toca, centrada y sin ampliarla, y encima las zonas ocultas."""

    clicked = Signal()
    zone_drawn = Signal(int, int, int, int)  # píxeles del vídeo
    zone_selected = Signal(int)  # -1: ninguna
    zone_dragged = Signal(int, object)
    zone_changed = Signal(int, object)
    resized = Signal()

    def __init__(self, video: QSize, parent: QWidget | None = None):
        super().__init__(parent)
        self._video = video
        self._image = QImage()
        self.drawing = False
        self._zones: list[tuple[int, Zone]] = []  # las que se ven ahora
        self._chosen = -1
        self._drag: tuple | None = None  # (zona o -1, qué lados se mueven, dónde se pulsó, cómo era)
        self._new = QRectF()  # la que se está dibujando
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(120)
        theme.notifier.changed.connect(self.update)

    def set_image(self, image: QImage) -> None:
        self._image = image
        self.update()

    def area(self) -> QRectF:
        room = QSize(max(1, self.width() - 32), max(1, self.height() - 32))
        natural = self._video / self.devicePixelRatioF()
        size = natural
        if natural.width() > room.width() or natural.height() > room.height():
            size = natural.scaled(room, Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width() - size.width()) // 2, (self.height() - size.height()) // 2, size.width(), size.height())

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), theme.qcolor("canvas"))
        if self._image.isNull():
            p.fillRect(self.area(), theme.qcolor("sunk"))
        else:
            p.drawImage(self.area(), self._image)
        for i, zone in self._zones:
            r = self._on_screen(zone)
            if i == self._chosen:
                paint_corners(p, r, "accent", 3, 12, edge=True)
                paint_grips(p, [point for _sides, point in self._grips(r)])
            else:
                p.setPen(QPen(theme.qcolor("float_text"), 1.5, Qt.PenStyle.DashLine))
                p.drawRect(r)
        if not self._new.isEmpty():
            paint_corners(p, self._new, "accent", 3, 12, edge=True)
        p.end()

    # --- zonas ocultas
    def set_zones(self, zones: list[tuple[int, Zone]], chosen: int) -> None:
        self._zones, self._chosen = zones, chosen
        self.update()

    def set_drawing(self, on: bool) -> None:
        self.drawing, self._new = on, QRectF()
        self._drag = None
        self.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        self.update()

    def _scale(self) -> float:
        """Lo que ocupa en pantalla un píxel del vídeo."""
        return self.area().width() / self._video.width()

    def _on_screen(self, zone: Zone) -> QRectF:
        area, k = self.area(), self._scale()
        return QRectF(area.x() + zone.x * k, area.y() + zone.y * k, zone.width * k, zone.height * k)

    @staticmethod
    def _grips(r: QRectF) -> list[tuple[str, QPointF]]:
        """Los tiradores y qué lados mueve cada uno: l, r, t y b."""
        x, y = r.center().x(), r.center().y()
        return [("lt", r.topLeft()), ("rt", r.topRight()), ("lb", r.bottomLeft()), ("rb", r.bottomRight()),
                ("l", QPointF(r.left(), y)), ("r", QPointF(r.right(), y)), ("t", QPointF(x, r.top())), ("b", QPointF(x, r.bottom()))]

    def _hit(self, pos: QPointF) -> tuple[int, str]:
        for i, zone in self._zones:
            if i == self._chosen:
                for sides, point in self._grips(self._on_screen(zone)):
                    if (point - pos).manhattanLength() <= 12:
                        return i, sides
        for i, zone in sorted(self._zones, key=lambda item: item[0] != self._chosen):
            if self._on_screen(zone).contains(pos):
                return i, "ltrb"
        return -1, ""

    def _dragged(self, pos: QPointF) -> Zone:
        _i, sides, start, zone = self._drag
        k, w, h = self._scale(), self._video.width(), self._video.height()
        dx, dy = round((pos.x() - start.x()) / k), round((pos.y() - start.y()) / k)
        if sides == "ltrb":
            return replace(zone, x=max(0, min(w - zone.width, zone.x + dx)), y=max(0, min(h - zone.height, zone.y + dy)))
        x0, y0, x1, y1 = zone.x, zone.y, zone.x + zone.width, zone.y + zone.height
        if "l" in sides:
            x0 = max(0, min(x1 - MIN_ZONE, x0 + dx))
        if "r" in sides:
            x1 = min(w, max(x0 + MIN_ZONE, x1 + dx))
        if "t" in sides:
            y0 = max(0, min(y1 - MIN_ZONE, y0 + dy))
        if "b" in sides:
            y1 = min(h, max(y0 + MIN_ZONE, y1 + dy))
        return replace(zone, x=x0, y=y0, width=x1 - x0, height=y1 - y0)

    def cancel_drag(self) -> bool:
        busy, self._drag, self._new = self._drag is not None, None, QRectF()
        self.update()
        return busy

    @property
    def busy(self) -> bool:
        return self._drag is not None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus()
        pos = event.position()
        if self.drawing:
            self._drag = -1, "", pos, None
            return
        i, sides = self._hit(pos)
        if i >= 0:
            self._drag = i, sides, pos, dict(self._zones)[i]
            self.zone_selected.emit(i)
        elif self._chosen >= 0:
            self.zone_selected.emit(-1)
        else:
            self.clicked.emit()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        if self._drag is None:
            if not self.drawing:
                sides = self._hit(pos)[1]
                shape = Qt.CursorShape
                self.setCursor({"": shape.ArrowCursor, "ltrb": shape.SizeAllCursor, "l": shape.SizeHorCursor, "r": shape.SizeHorCursor,
                                "t": shape.SizeVerCursor, "b": shape.SizeVerCursor, "lt": shape.SizeFDiagCursor,
                                "rb": shape.SizeFDiagCursor}.get(sides, shape.SizeBDiagCursor))
        elif self.drawing:
            self._new = QRectF(self._drag[2], pos).normalized().intersected(self.area())
            self.update()
        elif pos != self._drag[2]:
            self.zone_dragged.emit(self._drag[0], self._dragged(pos))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._drag is None:
            return
        i, _sides, _start, before = self._drag
        if self.drawing:
            new, area, k = self._new, self.area(), self._scale()
            self.cancel_drag()
            box = [round(v / k) for v in (new.x() - area.x(), new.y() - area.y(), new.width(), new.height())]
            if min(box[2:]) >= MIN_ZONE:
                self.zone_drawn.emit(*box)
            return
        zone = self._dragged(event.position())
        self._drag = None
        if zone != before:
            self.zone_changed.emit(i, zone)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.resized.emit()


class VideoEditor(QWidget):
    closed = Signal(str)
    save_requested = Signal(object)  # Cut
    export_requested = Signal(object, str)  # Cut, extensión
    frame_requested = Signal(QImage, str)  # una imagen del vídeo y su momento
    folder_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, path: str, settings=None, log=lambda *_: None, parent: QWidget | None = None):
        super().__init__(parent)
        self.info = read_info(path)  # si no se puede abrir, no hay ventana
        self.path = path
        self.settings = settings
        self.montage = Montage(self.info.duration, self.info.fps, self.info.phase)
        self.position = 0.0
        self._saved = self.montage.state
        self._draft: tuple[int, Zone] | None = None  # la zona que se está arrastrando
        self._style = "blur"
        self._dirty = False
        self._saving: tuple | None = None  # lo que se está guardando
        self._close_after = False
        self.setWindowTitle(tr("Easy Capture — {name}", name=os.path.basename(path)))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("root")
        self.setMinimumSize(1100, 560)

        size = QSize(self.info.width, self.info.height)
        self.player = Player(path, self.info.audio, log, self)
        self.stage = _Stage(size, self)
        self.timeline = Timeline(self.montage, size.width() / size.height(), self.info.audio, self)
        self.film = FilmLoader(path, self.info.duration, self.info.audio, log, self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._build_bar())
        lay.addWidget(self.stage, 1)
        lay.addWidget(self._build_tray())
        lay.addWidget(self._build_status())

        self._flash = QLabel(self)
        self._flash.setStyleSheet(f"background-color: {theme.color('float')}; color: {theme.color('float_text')};"
                                  "border-radius: 6px; padding: 9px 16px;")
        self._flash.hide()
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._flash.hide)
        self._resume = QTimer(self)  # tras saltar a otro punto, sigue reproduciendo
        self._resume.setSingleShot(True)
        self._resume.setInterval(160)
        self._resume.timeout.connect(self._play)

        self.stage.clicked.connect(self.toggle_play)
        self.stage.resized.connect(self._fit_stage)
        self.player.frame.connect(self.stage.set_image)
        self.player.moved.connect(self._playing_at)
        self.player.playing_changed.connect(lambda _on: self._sync())
        self.film.thumb.connect(self.timeline.add_thumb)
        self.film.peaks.connect(self.timeline.set_peaks)
        self.timeline.seeked.connect(self._jump)
        self.timeline.selected.connect(self._select)
        self.timeline.trimming.connect(self._show_edge)
        self.timeline.part_dragged.connect(self._drag_part)
        self.timeline.part_chosen.connect(self._choose_part)
        self.timeline.trimmed.connect(self._trim)
        self.timeline.reordered.connect(self._move_to)
        for source in (self.stage, self.timeline):
            source.zone_selected.connect(self._select_zone)
            source.zone_dragged.connect(self._drag_zone)
            source.zone_changed.connect(self._change_zone)
        self.stage.zone_drawn.connect(self._add_zone)
        self.timeline.view_changed.connect(self._sync_view)

        geo = self.screen().availableGeometry()
        self.resize(max(1100, min(1280, geo.width() - 80)), max(560, min(860, geo.height() - 80)))
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)
        self._sync()
        self.film.start()

    # --- barras
    def _strip(self, height: int) -> tuple[QWidget, QHBoxLayout]:
        bar = QWidget(self)
        bar.setObjectName("editorBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(height)
        lay = QHBoxLayout(bar)
        lay.setSpacing(4)
        return bar, lay

    def _build_bar(self) -> QWidget:
        bar, lay = self._strip(52)
        lay.setContentsMargins(15, 4, 12, 4)
        self.btn_undo = make_button("", "icon", "undo", bar, tip=tr("Deshacer"), key="Ctrl + Z")
        self.btn_undo.clicked.connect(lambda: self._history(self.montage.undo))
        self.btn_redo = make_button("", "icon", "redo", bar, tip=tr("Rehacer"), key="Ctrl + Y")
        self.btn_redo.clicked.connect(lambda: self._history(self.montage.redo))
        self.btn_part = make_button(tr("Seleccionar"), "flat", "range", bar,
                                    tip=tr("Seleccionar una parte: arrastra sobre la línea de tiempo"), key="P")
        self.btn_part.clicked.connect(lambda: self.set_selecting(not self.timeline.selecting))
        self.btn_split = make_button(tr("Dividir"), "flat", "split", bar, tip=tr("Cortar por donde está el cursor"), key="S")
        self.btn_split.clicked.connect(self.split)
        self.btn_mute = make_button(tr("Silenciar"), "flat", "mute", bar)
        self.btn_mute.clicked.connect(self.toggle_mute)
        self.btn_speed = make_button("×1", "flat", "speed", bar)
        self.btn_speed.clicked.connect(self._show_speed_menu)
        self.btn_zone = make_button(tr("Desenfocar"), "flat", "blur", bar,
                                    tip=tr("Arrastra sobre la parte del vídeo que quieras ocultar"), key="D")
        self.btn_zone.clicked.connect(lambda: self.set_drawing(not self.stage.drawing))
        self.btn_before = make_button("", "icon", "before", bar, tip=tr("Mover el clip antes"), key="Alt + ←")
        self.btn_before.clicked.connect(lambda: self.move_clip(-1))
        self.btn_after = make_button("", "icon", "after", bar, tip=tr("Mover el clip después"), key="Alt + →")
        self.btn_after.clicked.connect(lambda: self.move_clip(1))
        self.btn_remove = make_button(tr("Quitar clip"), "warnFlat", "trash", bar)
        self.btn_remove.clicked.connect(self.remove_chosen)
        self.btn_export = make_button("", "icon", "export", bar, tip=tr("Exportar el resultado en MP4 o GIF"))
        self.btn_export.clicked.connect(self._show_export_menu)
        self.btn_save = make_button(tr("Guardar copia"), "primary", "save", bar,
                                    tip=tr("Guardar como un vídeo nuevo. El original no cambia."), key="Ctrl + S")
        self.btn_save.clicked.connect(self.save)
        lay.addWidget(self.btn_undo)
        lay.addSpacing(6)
        lay.addWidget(self.btn_redo)
        lay.addSpacing(21)
        for btn in (self.btn_part, self.btn_split, self.btn_mute, self.btn_speed, self.btn_zone, self.btn_before, self.btn_after, self.btn_remove):
            lay.addWidget(btn)
        lay.addStretch(1)
        lay.addWidget(self.btn_export)
        lay.addSpacing(6)
        lay.addWidget(self.btn_save)
        return bar

    def _build_tray(self) -> QWidget:
        """Debajo de la imagen: los mandos y la línea de tiempo."""
        tray = QWidget(self)
        tray.setObjectName("editorBar")
        tray.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(tray)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(4)
        row = QHBoxLayout()
        row.setContentsMargins(18, 0, 18, 0)
        row.setSpacing(4)
        self.time_label = make_label("", "figure", tray)
        self.time_label.setFixedWidth(330)
        self.btn_prev = make_button("", "icon", "prev", tray, tip=tr("Imagen anterior"), key="←", size=16)
        self.btn_prev.clicked.connect(lambda: self.step(-1))
        self.btn_play = make_button("", "tinted", "play", tray, tip=tr("Reproducir"), key="Espacio")
        self.btn_play.setFixedSize(46, 36)
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_next = make_button("", "icon", "next", tray, tip=tr("Imagen siguiente"), key="→", size=16)
        self.btn_next.clicked.connect(lambda: self.step(1))
        self.btn_frame = make_button("", "icon", "camera", tray, tip=tr("Guardar esta imagen como captura"), key="C", size=16)
        self.btn_frame.clicked.connect(self.save_frame)
        right = QWidget(tray)
        right.setFixedSize(330, 36)
        side = QHBoxLayout(right)
        side.setContentsMargins(0, 0, 0, 0)
        side.addStretch(1)
        self.clip_label = make_label("", "muted", right)
        self.style_choice = Segmented([(tr("Desenfocar"), "blur"), (tr("Pixelar"), "pixelate"), (tr("Tapar"), "redact")], right,
                                      tip=tr("Cómo se oculta la zona"))
        self.style_choice.currentIndexChanged.connect(lambda _i: self._set_style(self.style_choice.currentData()))
        side.addWidget(self.clip_label)
        side.addWidget(self.style_choice)
        self.clip_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.time_label)
        row.addStretch(1)
        row.addSpacing(38)  # lo que ocupa el botón de la cámara: el de reproducir queda en el centro
        for btn in (self.btn_prev, self.btn_play, self.btn_next, self.btn_frame):
            row.addWidget(btn)
        row.addStretch(1)
        row.addWidget(right)
        lay.addLayout(row)
        lay.addWidget(self.timeline)
        self.bar = QScrollBar(Qt.Orientation.Horizontal, tray)
        self.bar.setSingleStep(40)
        self.bar.valueChanged.connect(self.timeline.set_offset)
        policy = self.bar.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.bar.setSizePolicy(policy)
        lay.addWidget(self.bar)
        return tray

    def _build_status(self) -> QWidget:
        bar, lay = self._strip(36)
        lay.setContentsMargins(16, 0, 10, 2)
        lay.setSpacing(6)
        entry = next((e for e in config.load_history() if os.path.normcase(e.get("path", "")) == os.path.normcase(self.path)), {})
        kind = tr(config.KIND_LABELS.get(entry.get("kind", ""), ""))
        name = make_label(f"{kind} · {format_when(entry.get('created'))}" if kind else os.path.basename(self.path), "muted", bar)
        name.setToolTip(self.path)
        size = make_label(f"{size_text(self.info.width, self.info.height)} px", "figure", bar)
        self.btn_folder = make_button(tr("Abrir carpeta"), "flat", "folder", bar, size=16)
        self.btn_folder.clicked.connect(lambda: self.folder_requested.emit(self.path))
        self.btn_delete = make_button(tr("Eliminar"), "warnFlat", "trash", bar, tip=tr("Eliminar el vídeo original"), size=16)
        self.btn_delete.clicked.connect(lambda: self.delete_requested.emit(self.path))
        self.btn_fit = make_button(tr("Ver todo"), "flat", "fit", bar, tip=tr("Ver todos los clips a la vez"), size=16)
        self.btn_fit.clicked.connect(lambda: self.timeline.set_zoom(1.0))
        self.btn_zoom_out = make_button("", "icon", "minus", bar, tip=tr("Alejar la línea de tiempo"), key="Ctrl + rueda", size=16)
        self.btn_zoom_out.clicked.connect(lambda: self.timeline.set_zoom(self.timeline.zoom / 1.5))
        self.btn_zoom_in = make_button("", "icon", "plus", bar, tip=tr("Acercar la línea de tiempo"), key="Ctrl + rueda", size=16)
        self.btn_zoom_in.clicked.connect(lambda: self.timeline.set_zoom(self.timeline.zoom * 1.5))
        for widget in (name, size, self.btn_folder, self.btn_delete, None, self.btn_fit, self.btn_zoom_out, self.btn_zoom_in):
            if widget is None:
                lay.addStretch(1)
                continue
            if widget not in (name, size):
                widget.setFixedHeight(30)
            lay.addWidget(widget)
        lay.insertSpacing(1, 8)
        lay.insertSpacing(3, 10)
        return bar

    # --- estado
    def _sync(self) -> None:
        m = self.montage
        chosen, part = m.selected, m.part
        self._dirty = m.state != self._saved
        self.btn_undo.setEnabled(m.can_undo())
        self.btn_redo.setEnabled(m.can_redo())
        self.btn_split.setEnabled(m.can_split(self.position))
        self.btn_mute.setEnabled(self.info.audio)
        muted = m.muted and self.info.audio
        self.btn_mute.setText(tr("Activar sonido") if muted else tr("Silenciar"))
        set_icon(self.btn_mute, "speaker" if muted else "mute")
        if not self.info.audio:
            tip = tr("Este vídeo se grabó sin sonido")
        elif part is not None:
            tip = tr("Devolver el sonido a la parte elegida") if muted else tr("Quitar el sonido a la parte elegida")
        elif chosen < 0 or len(m.clips) == 1:
            tip = tr("Devolver el sonido a todo el vídeo") if muted else tr("Quitar el sonido a todo el vídeo")
        else:
            tip = tr("Devolver el sonido al clip elegido") if muted else tr("Quitar el sonido al clip elegido")
        self.btn_mute.setToolTip(tip_html(tip, "M"))
        self.btn_before.setEnabled(chosen > 0)
        self.btn_after.setEnabled(0 <= chosen < len(m.clips) - 1)
        speed = m.speed
        self.btn_speed.setText(speed_text(speed) if speed else tr("Varias"))
        self.btn_speed.setToolTip(tr("Velocidad de la parte elegida") if part is not None else tr("Velocidad de todo el vídeo") if chosen < 0 or len(m.clips) == 1 else tr("Velocidad del clip elegido"))
        in_zone = m.zone >= 0
        self.btn_remove.setText(tr("Quitar zona") if in_zone else tr("Quitar parte") if part is not None else tr("Quitar clip"))
        self.btn_remove.setToolTip(tip_html(tr("Quitar la zona elegida") if in_zone else tr("Quitar la parte elegida") if part is not None
                                             else tr("Quitar el clip elegido"), "Supr"))
        self.btn_remove.setEnabled(in_zone or (part is not None and part[1] - part[0] < m.total - 1e-6) or (chosen >= 0 and len(m.clips) > 1))
        self.clip_label.setVisible(not in_zone)
        self.style_choice.setVisible(in_zone)
        if in_zone:
            self.style_choice.blockSignals(True)
            self.style_choice.setCurrentIndex(self.style_choice.findData(m.zones[m.zone].style))
            self.style_choice.blockSignals(False)
        self.btn_save.setEnabled(self._dirty and self._saving is None)
        playing = self.player.playing
        set_icon(self.btn_play, "pause" if playing else "play")
        self.btn_play.setToolTip(tip_html(tr("Pausa") if playing else tr("Reproducir"), "Espacio"))
        self.clip_label.setText(
            tr("Arrastra sobre lo que quieras ocultar") if self.stage.drawing
            else tr("Arrastra de un punto a otro de la línea de tiempo") if self.timeline.selecting
            else self._part_text(*part) if part is not None
            else tr("{count} clips · ninguno elegido", count=len(m.clips)) if chosen < 0 and len(m.clips) > 1
            else tr("Clip {number} de {count}", number=chosen + 1, count=len(m.clips)) if len(m.clips) > 1
            else tr("Selecciona una parte o arrastra los bordes"))
        self._sync_time()
        self._sync_zones()

    def _sync_time(self) -> None:
        self.time_label.setText(f"{clock_text(self.position)}  /  {clock_text(self.montage.total)}")

    def _zones(self) -> tuple[Zone, ...]:
        """Las zonas, con la que se esté arrastrando como va quedando."""
        zones = self.montage.zones
        if self._draft is None:
            return zones
        i, zone = self._draft
        return (*zones[:i], zone, *zones[i + 1:])

    def _sync_zones(self) -> None:
        """Al reproducir se ven solo ocultas, sin marcos."""
        at = self.montage.locate(self.position)[1]
        shown = [] if self.player.playing or self.stage.drawing else [(i, z) for i, z in enumerate(self._zones()) if z.active(at)]
        self.stage.set_zones(shown, self.montage.zone)

    def _sync_view(self) -> None:
        line = self.timeline
        self.bar.blockSignals(True)
        self.bar.setRange(0, line.overflow())
        self.bar.setPageStep(line.width())
        self.bar.setValue(round(line.offset))
        self.bar.blockSignals(False)
        self.bar.setVisible(line.overflow() > 0)
        self.btn_fit.setEnabled(line.zoom > 1)
        self.btn_zoom_out.setEnabled(line.zoom > 1)
        self.btn_zoom_in.setEnabled(line.zoom < line.max_zoom())

    def _fit_stage(self) -> None:
        self.player.size = (self.stage.area().size() * self.devicePixelRatioF()).toSize()
        if not self.player.playing:
            self._show()

    def _show(self) -> None:
        self.player.show_at(self.montage.locate(self.position)[1], self._zones())
        self._sync_zones()

    def _show_edge(self, source_time: float) -> None:
        self._stop()
        self.player.show_at(source_time, self.montage.zones)
        self.stage.set_zones([], -1)

    def _go(self, t: float) -> None:
        """Lleva el cursor a ese segundo y enseña su imagen."""
        self.position = max(0.0, min(self.montage.total, t))
        self.timeline.set_position(self.position)
        self.btn_split.setEnabled(self.montage.can_split(self.position))
        self._sync_time()
        self._show()

    def _jump(self, t: float) -> None:
        going = self.player.playing or self._resume.isActive()
        self.player.pause()
        self._go(t)
        if going:
            self._resume.start()

    # --- elegir una parte
    @staticmethod
    def _part_text(start: float, end: float) -> str:
        return tr("Parte elegida: de {start} a {end}", start=clock_text(start), end=clock_text(end))

    def set_selecting(self, on: bool) -> None:
        """Con esto, arrastrar sobre la línea de tiempo elige de un punto a otro."""
        if on == self.timeline.selecting:
            return
        self.set_drawing(False)
        self._stop()
        self.timeline.selecting = on
        self.timeline.setCursor(Qt.CursorShape.SizeHorCursor if on else Qt.CursorShape.ArrowCursor)
        self._light(self.btn_part, on)
        if on:
            self.montage.choose()
        self._sync()
        self.timeline.update()

    def _drag_part(self, start: float, end: float, edge: float) -> None:
        self._stop()
        self._go(edge)
        self.clip_label.setVisible(True)
        self.style_choice.setVisible(False)
        self.clip_label.setText(self._part_text(start, end))

    def _choose_part(self, start: float, end: float) -> None:
        self.set_selecting(False)
        if self.montage.choose_part(start, end):
            i = self.montage.selected
            self._go(self._start_of(i) if i >= 0 else self.montage.part[0])
        self._sync()
        self.timeline.update()

    @staticmethod
    def _light(btn, on: bool) -> None:
        """Un modo encendido se ve en amarillo."""
        btn.setObjectName("primary" if on else "flat")
        btn.style().unpolish(btn)
        btn.style().polish(btn)
        set_icon(btn, btn._icon[0])

    def _select(self, i: int) -> None:
        self.set_drawing(False)
        self.set_selecting(False)
        self.montage.choose(clip=i)
        self._sync()

    # --- reproducir
    def toggle_play(self) -> None:
        if self.player.playing:
            self._stop()
        else:
            self._play()

    def _play(self) -> None:
        if self.position >= self.montage.total - 0.05:
            self.position = 0.0
        self.set_drawing(False)
        self.set_selecting(False)
        self.player.play(self.montage.clips, self.position, self.montage.zones)

    def _stop(self) -> None:
        self._resume.stop()
        self.player.pause()

    def _playing_at(self, t: float) -> None:
        self.position = t
        self.timeline.set_position(t, follow=not self.timeline.busy)
        self.btn_split.setEnabled(self.montage.can_split(t))
        self._sync_time()

    def step(self, images: int) -> None:
        self._stop()
        self._go(self.position + images / self.info.fps)

    # --- editar
    def _changed(self, at: float | None = None) -> None:
        self._draft = None
        self.timeline.refresh()
        self._go(self.position if at is None else at)
        self._sync()

    def _start_of(self, i: int) -> float:
        return self.montage.starts()[i]

    def split(self) -> None:
        self._stop()
        if self.montage.split(self.position):
            self._changed()

    def toggle_mute(self) -> None:
        if not self.info.audio:
            return
        going = self.player.playing
        self._stop()
        self.montage.toggle_mute()
        self._changed()
        if going:
            self._play()

    def _show_speed_menu(self) -> None:
        self._stop()
        menu = make_menu(self)
        for speed in SPEEDS:
            menu.addAction(menu_icon("check") if speed == self.montage.speed else QIcon(), speed_text(speed),
                           lambda s=speed: self.set_speed(s))
        menu.exec(self.btn_speed.mapToGlobal(self.btn_speed.rect().bottomLeft()))
        menu.deleteLater()

    def set_speed(self, speed: float) -> None:
        """El cursor se queda en la misma imagen."""
        self._stop()
        part = self.montage.part
        i, at = self.montage.locate(self.position)
        if not self.montage.set_speed(speed):
            return
        if part is not None:  # se ha cortado: los clips ya no son los mismos
            self._changed(part[0])
            return
        clip = self.montage.clips[i]
        self._changed(self._start_of(i) + (at - clip.start) / clip.speed)

    # --- ocultar zonas
    def set_drawing(self, on: bool) -> None:
        """Con esto, arrastrar sobre la imagen marca lo que se oculta."""
        if on == self.stage.drawing:
            return
        self.set_selecting(False)
        self._stop()
        self.stage.set_drawing(on)
        self._light(self.btn_zone, on)
        part = self.montage.part
        if on and part is None:
            self.montage.choose()
        elif on and not part[0] <= self.position < part[1]:
            self._go(part[0])
        self._sync()
        self.timeline.update()

    def _add_zone(self, x: int, y: int, width: int, height: int) -> None:
        self.set_drawing(False)
        self.montage.add_zone(x, y, width, height, self.position, self._style)
        self._changed()

    def _select_zone(self, i: int) -> None:
        self._stop()
        self.montage.choose(zone=i)
        self._sync()
        self.timeline.update()

    def _drag_zone(self, i: int, zone: Zone) -> None:
        self._draft = i, zone
        self._show()

    def _change_zone(self, i: int, zone: Zone) -> None:
        self.montage.change_zone(i, zone)
        self._changed()

    def _set_style(self, style: str) -> None:
        self._style = style
        i = self.montage.zone
        if i >= 0:
            self._change_zone(i, replace(self.montage.zones[i], style=style))

    def remove_chosen(self) -> None:
        part = self.montage.part
        if part is not None:
            self._stop()
            if self.montage.remove_part():
                self._changed(part[0])
                self._show_flash(tr("Parte quitada · Ctrl+Z para deshacer"), 2600)
            return
        if self.montage.zone < 0:
            self.remove_clip()
            return
        self._stop()
        self.montage.remove_zone(self.montage.zone)
        self._changed()

    def save_frame(self) -> None:
        """La imagen que se ve, a tamaño completo y con las zonas ocultas, como una captura más."""
        self._stop()
        at = self.montage.locate(self.position)[1]
        reader = FrameReader(self.path)
        try:
            frame = reader.at(at)
            if frame is not None:
                image = to_qimage(hide_zones(frame, self.montage.zones, at), QSize())
                self.frame_requested.emit(image, clock_text(self.position))
        finally:
            reader.close()

    def remove_clip(self) -> None:
        self._stop()
        if self.montage.remove(self.montage.selected):
            self._changed(self._start_of(self.montage.selected))
            self._show_flash(tr("Clip quitado · Ctrl+Z para deshacer"), 2600)

    def move_clip(self, by: int) -> None:
        to = self.montage.selected + by
        if self.montage.selected >= 0 and 0 <= to < len(self.montage.clips):
            self._move_to(self.montage.selected, to)

    def _move_to(self, i: int, to: int) -> None:
        self._stop()
        self.montage.move(i, to)
        self._changed(self._start_of(self.montage.selected))

    def _trim(self, i: int, start: float, end: float) -> None:
        left = start != self.montage.clips[i].start
        if self.montage.trim(i, start, end):
            begin = self._start_of(i)
            self._changed(begin if left else begin + self.montage.clips[i].length - 1 / self.info.fps)

    def _history(self, action) -> None:
        self._stop()
        if action():
            self._changed()

    # --- guardar
    def cut(self) -> Cut:
        return Cut(self.path, *self.montage.state)

    def save(self) -> None:
        if self._dirty and self._saving is None:
            self._stop()
            self._saving = self.montage.state
            self._sync()
            self.save_requested.emit(self.cut())

    def save_finished(self, path: str) -> None:
        """`path` vacío: no se guardó (se canceló o falló)."""
        state, self._saving = self._saving, None
        if path:
            self._saved = state
            self._show_flash(tr("Guardado como «{name}»", name=os.path.basename(path)), 3500)
        self._sync()
        close, self._close_after = self._close_after, False
        if close and path:
            self.close()

    def _show_export_menu(self) -> None:
        self._stop()
        menu = make_menu(self)
        for ext, name in exporter.VIDEO_FORMATS.items():
            menu.addAction(menu_icon("video" if ext == ".mp4" else "image"), f"{tr(name)} (*{ext})",
                           lambda e=ext: self.export_requested.emit(self.cut(), e))
        menu.exec(self.btn_export.mapToGlobal(self.btn_export.rect().bottomLeft()))
        menu.deleteLater()

    def _show_flash(self, text: str, ms: int = 1800) -> None:
        self._flash.setText(text)
        self._flash.adjustSize()
        area = self.stage.geometry()
        self._flash.move(area.center().x() - self._flash.width() // 2, area.bottom() - self._flash.height() - 18)
        self._flash.show()
        self._flash.raise_()
        self._flash_timer.start(ms)

    # --- ventana
    @property
    def untouched(self) -> bool:
        """No hay nada que perder si se cierra y se vuelve a abrir."""
        return not (self._dirty or self.montage.can_undo() or self._saving)

    def release(self) -> None:
        """Suelta el archivo del vídeo."""
        self._stop()
        self.player.release()
        self.film.stop()

    def closeEvent(self, event) -> None:  # noqa: N802
        dirty = self._dirty
        self._stop()
        if dirty and self._saving != self.montage.state:
            answer = dialogs.ask_save(self, tr("Cambios sin guardar"),
                                      tr("¿Guardar el vídeo editado como una copia antes de cerrar?"))
            if answer is None or (answer and self._saving is not None):
                event.ignore()
                return
            if answer:
                self._close_after = True
                self.save()
                event.ignore()
                return
        self.release()
        self.closed.emit(self.path)
        super().closeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        theme.titlebar(self)
        self.stage.setFocus()
        self._sync_view()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key, mods = event.key(), event.modifiers()
        control = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        k = Qt.Key
        if key == k.Key_Escape:
            busy = self.timeline.cancel_drag() or self.stage.cancel_drag()
            self._draft = None
            if self.stage.drawing:
                self.set_drawing(False)
            elif self.timeline.selecting:
                self.set_selecting(False)
            elif not busy:
                self._select(-1)
            else:
                self._sync()
            self._show()
        elif self.timeline.busy or self.stage.busy:
            return  # a mitad de un arrastre no se cambia nada más
        elif control and (key == k.Key_Y or (key == k.Key_Z and shift)):
            self._history(self.montage.redo)
        elif control and key == k.Key_Z:
            self._history(self.montage.undo)
        elif control and key == k.Key_S:
            self.save()
        elif control:
            super().keyPressEvent(event)
        elif key in (k.Key_Left, k.Key_Right):
            way = 1 if key == k.Key_Right else -1
            if alt:
                self.move_clip(way)
            else:
                self.step(way * (self.info.fps if shift else 1))
        elif key == k.Key_Space:
            self.toggle_play()
        elif key == k.Key_S:
            self.split()
        elif key == k.Key_M:
            self.toggle_mute()
        elif key == k.Key_P:
            self.set_selecting(not self.timeline.selecting)
        elif key == k.Key_D:
            self.set_drawing(not self.stage.drawing)
        elif key == k.Key_C:
            self.save_frame()
        elif key in (k.Key_Delete, k.Key_Backspace):
            self.remove_chosen()
        elif key in (k.Key_Home, k.Key_End):
            self._stop()
            self._go(0.0 if key == k.Key_Home else self.montage.total)
        else:
            super().keyPressEvent(event)
