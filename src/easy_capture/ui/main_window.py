"""Ventana principal de Easy Capture: formas de capturar, capturas recientes, ajustes y tutoriales."""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import QRect, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QStackedWidget, QVBoxLayout, QWidget

from .. import config
from ..i18n import tr
from . import theme
from .guide import GuidePage
from .guide_text import topics
from .mosaic import Mosaic, RecentCard
from .motion import ENTER, Tween, swap
from .nav import DELAYS, DelayRuler, MiniKey, NavList, NavRow
from .preview import SCENES, DesktopPreview
from .settings_page import SECTIONS, SettingsPage
from .tape import paint_corners
from .widgets import ElidedLabel, KeyCaps, Segmented, ToggleSwitch, combo_text, make_button, make_label, set_icon, set_prop, tip_html

MODES = (("region", "Región", "region"), ("fullscreen", "Pantalla completa", "screen"), ("window", "Ventana activa", "window"),
         ("scroll", "Pantalla con scroll", "page"), ("video", "Grabar vídeo", "video"), ("color", "Cuentagotas", "dropper"))
_ACTIONS = {"scroll": "browser_page"}  # los demás se llaman igual que su atajo


class EmptyState(QWidget):
    """Sin capturas todavía: qué teclas pulsar."""

    capture_requested = Signal()
    guide_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        middle = Qt.AlignmentFlag.AlignHCenter
        lay.addWidget(make_label(tr("Aquí irán tus capturas"), "title"), 0, middle)
        lay.addSpacing(10)
        self.keys = KeyCaps("", 42, 17, joined=False, back="panel")
        lay.addWidget(self.keys, 0, middle)
        self.text = make_label("", "muted", wrap=True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setFixedWidth(360)
        lay.addWidget(self.text, 0, middle)
        self.btn = make_button(tr("Capturar una región"), "tinted", "region")
        self.btn.clicked.connect(self.capture_requested.emit)
        lay.addWidget(self.btn, 0, middle)
        self.btn_guide = make_button(tr("Ver los tutoriales"), "flat", "book")
        self.btn_guide.clicked.connect(self.guide_requested.emit)
        lay.addWidget(self.btn_guide, 0, middle)

    def set_combo(self, combo: str) -> None:
        self.keys.set_combo(combo)
        self.keys.setVisible(bool(combo))
        self.text.setText(tr("Pulsa estas teclas desde cualquier programa y arrastra sobre lo que quieras guardar.") if combo
                          else tr("Elige una forma de capturar a la izquierda. Lo que guardes aparecerá aquí."))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        box = QRectF(0, 0, min(560, self.width() - 60), min(330, self.height() - 40))
        box.moveCenter(QRectF(self.rect()).center())
        paint_corners(p, box, "frame", 5, 34, 14)
        p.end()


class JoinBar(QWidget):
    """Barra para unir las capturas elegidas en el mosaico."""

    HEIGHT = 54

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setProperty("floating", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 9, 0)
        lay.setSpacing(8)
        self.label = ElidedLabel("strong", self)
        lay.addWidget(self.label, 1)
        self.way = Segmented([(tr("En columna"), True), (tr("En fila"), False)], self, floating=True, tip=tr("Cómo se colocan"))
        self.gap = Segmented([(tr("Juntas"), 0), (tr("Separadas"), 12)], self, floating=True, tip=tr("Separación"))
        self.btn_more = make_button("", "icon", "more", self, color="float_text",
                                    tip=tr("Más opciones: añadir archivos, igualar el tamaño, separación y fondo"))
        self.btn_cancel = make_button(tr("Cancelar"), "flat", "", self)
        self.btn_join = make_button(tr("Unir"), "primary", "", self)
        for widget in (self.way, self.gap, self.btn_more, self.btn_cancel, self.btn_join):
            lay.addWidget(widget)
        self._slide = Tween(self, lambda _v: self.place(), ENTER)
        self._slide.finished.connect(lambda: self.setVisible(self._slide.value > 0))
        self.hide()

    def set_count(self, n: int) -> None:
        self.label.setText(tr("Elige al menos dos, en orden") if n < 2 else tr("{n} elegidas", n=n))
        self.btn_join.setEnabled(n >= 2)

    def options(self) -> dict:
        return {"vertical": self.way.currentData(), "gap": self.gap.currentData(), "same": False, "background": "white"}

    def place(self) -> None:
        area = self.parentWidget().rect()
        y = area.height() - round((self.HEIGHT + 10) * self._slide.value)
        self.setGeometry(QRect(12, y, area.width() - 24, self.HEIGHT))

    def open(self) -> None:
        self.show()
        self.raise_()
        self._slide.go(1.0)

    def close_bar(self) -> None:
        self._slide.go(0.0)
        if self._slide.value == 0:
            self.hide()


class MainWindow(QMainWindow):
    closed_to_tray = Signal()

    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent)
        self.app = app
        self._loading = False
        self._scroll_text = ""
        self.setAcceptDrops(True)
        self.setWindowTitle("Easy Capture")
        self.setMinimumSize(1136, 600)
        self.resize(1136, 612)

        self._build()
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.setInterval(12000)
        self._status_timer.timeout.connect(lambda: self.set_status("", ""))
        self._center_on_screen()

    # --- construcción ---------------------------------------------------------
    def _build(self) -> None:
        self.root = QWidget()
        self.root.setObjectName("root")
        self.setCentralWidget(self.root)
        lay = QVBoxLayout(self.root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self._build_side())
        body.addWidget(self._build_content(), 1)
        lay.addLayout(body, 1)
        lay.addWidget(self._build_strip())
        self.modes.mark("region")

    def rebuild(self) -> None:
        """Con el idioma nuevo, y se queda donde estaba: en los ajustes, que es donde se cambia."""
        section = self.sections.current

        def change() -> None:
            self.setUpdatesEnabled(False)
            self._build()
            self.refresh(self.app.settings, self.app.hotkey_failures)
            self.set_recent(config.load_history())
            self.views.setCurrentIndex(1)
            self.side_views.setCurrentIndex(1)
            self.strip_views.setCurrentIndex(1)
            self.settings_page.load()
            self.show_section(section)
            self.setUpdatesEnabled(True)

        swap(self, change)

    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        w = min(self.width(), geo.width() - 60)
        h = min(self.height(), geo.height() - 60)
        self.resize(max(1136, w), max(600, h))
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)

    @staticmethod
    def _ground(name: str, color: str) -> QWidget:
        """Superficie de color; `ground` es el fondo con el que se funden los cambios de vista."""
        out = QWidget()
        out.setObjectName(name)
        out.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        out.setProperty("ground", color)
        return out

    def _build_side(self) -> QWidget:
        side = self._ground("side", "panel")
        side.setFixedWidth(300)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(0)
        self.preview = DesktopPreview(side)
        top = QHBoxLayout()
        top.addWidget(self.preview)
        lay.addLayout(top)
        self.explain = make_label("", "note", side, wrap=True)
        self.explain.setFixedSize(262, 40)
        self.explain.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        line = QHBoxLayout()
        line.setContentsMargins(20, 8, 0, 6)
        line.addWidget(self.explain)
        line.addStretch(1)
        lay.addLayout(line)

        self.side_views = QStackedWidget(side)
        self.side_views.setProperty("ground", "panel")
        modes = QWidget()
        ml = QVBoxLayout(modes)
        ml.setContentsMargins(10, 0, 10, 0)
        ml.setSpacing(8)
        caps = QHBoxLayout()
        caps.setContentsMargins(10, 0, 0, 0)
        self.combo_caps = KeyCaps()
        self.combo_note = make_label(tr("Atajos apagados"), "group")
        self.combo_note.setFixedHeight(26)
        caps.addWidget(self.combo_caps)
        caps.addWidget(self.combo_note)
        caps.addStretch(1)
        ml.addLayout(caps)
        self.modes = NavList([NavRow(kind, tr(text), icon) for kind, text, icon in MODES], follow=True, gaps={"color": 8})
        self.cards = self.modes.rows
        for kind, row in self.cards.items():
            row.clicked.connect(self.app.toggle_recording if kind == "video" else lambda _=False, k=kind: self.app.request_capture(k))
        self.btn_freeform = MiniKey("lasso", tr("Forma libre"), self.cards["region"])
        self.btn_freeform.clicked.connect(lambda: self.app.request_capture("freeform"))
        self.btn_freeform.pointed.connect(lambda: (self.modes.mark("region"), self._show_scene("freeform")))
        self.btn_freeform.left.connect(lambda: self._show_scene("region"))
        self.modes.marked.connect(self._show_scene)
        ml.addWidget(self.modes)
        ml.addStretch(1)
        self.side_views.addWidget(modes)

        settings = QWidget()
        sl = QVBoxLayout(settings)
        sl.setContentsMargins(10, 0, 10, 0)
        self.sections = NavList([NavRow(name, tr(text), icon, 46) for name, text, icon, _scene in SECTIONS], follow=False)
        for name, row in self.sections.rows.items():
            row.clicked.connect(lambda _=False, n=name: self.show_section(n))
        sl.addWidget(self.sections)
        sl.addStretch(1)
        self.side_views.addWidget(settings)

        guide = QWidget()
        gl = QVBoxLayout(guide)
        gl.setContentsMargins(10, 0, 10, 0)
        self.topics = NavList([NavRow(t.key, t.name, t.icon, 33) for t in topics()], follow=False)
        for name, row in self.topics.rows.items():
            row.clicked.connect(lambda _=False, n=name: self.show_topic(n))
        gl.addWidget(self.topics)
        gl.addStretch(1)
        self.side_views.addWidget(guide)
        lay.addWidget(self.side_views, 1)
        return side

    def _header(self, *widgets) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(24, 8, 14, 8)
        row.setSpacing(4)
        for widget in widgets:
            row.addWidget(widget, 1 if isinstance(widget, ElidedLabel) else 0)
        return row

    def _build_content(self) -> QWidget:
        content = self._ground("content", "bg")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 0, 0)
        self.views = QStackedWidget(content)
        self.views.setProperty("ground", "bg")
        lay.addWidget(self.views)

        self.recent_view = QWidget()
        rl = QVBoxLayout(self.recent_view)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.status_label = ElidedLabel("note", self.recent_view)
        self.btn_folder = make_button(tr("Abrir carpeta"), "flat", "folder")
        self.btn_folder.clicked.connect(self.app.open_folder)
        self.btn_image = make_button(tr("Abrir imagen"), "flat", "image",
                                     tip=tr("Editar cualquier imagen del equipo. También puedes arrastrarla a esta ventana."))
        self.btn_image.clicked.connect(self.app.open_image)
        self.btn_join = make_button(tr("Unir capturas"), "flat", "join", tip=tr("Juntar varias capturas en una sola imagen"))
        self.btn_join.clicked.connect(lambda: self.start_join())
        title = make_label(tr("Capturas recientes"), "title")
        head = self._header(title, self.status_label, self.btn_folder, self.btn_image, self.btn_join)
        head.insertSpacing(1, 14)
        rl.addLayout(head)
        self.recent_scroll = Mosaic(self._connect_card)
        self.recent_scroll.join_changed.connect(lambda chosen: self.join_bar.set_count(len(chosen)))
        self.empty = EmptyState()
        self.empty.capture_requested.connect(lambda: self.app.request_capture("region"))
        self.empty.guide_requested.connect(lambda: self.show_guide())
        rl.addWidget(self.recent_scroll, 1)
        rl.addWidget(self.empty, 1)
        self.recent_scroll.hide()
        self.join_bar = JoinBar(self.recent_view)
        self.join_bar.btn_cancel.clicked.connect(self.end_join)
        self.join_bar.btn_join.clicked.connect(self._join)
        self.join_bar.btn_more.clicked.connect(self._join_more)
        self.recent_view.resizeEvent = lambda _event: self.join_bar.place()  # type: ignore[method-assign]
        self.views.addWidget(self.recent_view)

        settings = QWidget()
        sl = QVBoxLayout(settings)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self.settings_title, self.btn_back = self._page_header(sl)
        self.settings_page = SettingsPage(self.app)
        self.settings_page.setProperty("ground", "bg")
        self.settings_page.explained.connect(self._show_scene)
        sl.addWidget(self.settings_page, 1)
        self.views.addWidget(settings)

        guide = QWidget()
        gl = QVBoxLayout(guide)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(0)
        self.guide_title, self.btn_guide_back = self._page_header(gl)
        self.guide = GuidePage()
        self.guide.shown.connect(self._show_scene)
        self.guide.topic_changed.connect(self.show_topic)
        self.guide.action.connect(self._guide_action)
        gl.addWidget(self.guide, 1)
        self.views.addWidget(guide)
        return content

    def _page_header(self, lay: QVBoxLayout) -> tuple[QLabel, QWidget]:
        """Título de una sección y botón para volver a las capturas."""
        title = make_label("", "title")
        back = make_button(tr("Volver"), "flat", "back", tip=tr("Volver a las capturas"), key="Esc")
        back.clicked.connect(self.go_home)
        head = self._header(title, back)
        head.insertStretch(1, 1)
        lay.addLayout(head)
        return title, back

    def _build_strip(self) -> QWidget:
        strip = self._ground("strip", "panel")
        strip.setFixedHeight(48)
        lay = QHBoxLayout(strip)
        lay.setContentsMargins(0, 0, 0, 0)
        self.strip_views = QStackedWidget(strip)
        lay.addWidget(self.strip_views)

        options = QWidget()
        row = QHBoxLayout(options)
        row.setContentsMargins(20, 0, 12, 0)
        row.setSpacing(12)
        row.addWidget(make_label(tr("Retardo"), None))
        self.delay = DelayRuler()
        self.delay.changed.connect(self._on_option_changed)
        row.addWidget(self.delay)
        self.delay_text = make_label(tr(DELAYS[0]), "strong")
        self.delay_text.setFixedWidth(84)
        row.addWidget(self.delay_text)
        self.toggle_copy = ToggleSwitch(tr("Copiar al portapapeles"))
        self.toggle_sound = ToggleSwitch(tr("Sonido"))
        self.toggle_hide = ToggleSwitch(tr("Ocultar datos"), tooltip=(
            tr("Tapa los datos personales de cada captura antes de guardarla y copiarla. Tarda unos segundos más "
            "y la original no se conserva.<br>Qué se tapa se elige en Ajustes → Datos sensibles. No se aplica a los vídeos.")))
        for toggle in (self.toggle_copy, self.toggle_sound, self.toggle_hide):
            toggle.toggled.connect(self._on_option_changed)
            row.addWidget(toggle)
        row.addStretch(1)
        self.btn_theme = make_button("", "icon", "moon", tip=tr("Tema oscuro"))
        self.btn_theme.clicked.connect(self._flip_theme)
        self.btn_guide = make_button(tr("Tutoriales"), "flat", "book", tip=tr("Aprende a usar Easy Capture paso a paso"), key="F1")
        self.btn_guide.clicked.connect(lambda: self.show_guide())
        self.btn_settings = make_button(tr("Ajustes"), "flat", "settings")
        self.btn_settings.clicked.connect(self.app.open_settings)
        ends = QHBoxLayout()
        ends.setSpacing(2)
        for btn in (self.btn_theme, self.btn_guide, self.btn_settings):
            ends.addWidget(btn)
        row.addLayout(ends)
        self.strip_views.addWidget(options)

        saved = QLabel(tr("Los cambios se guardan al momento."))
        saved.setObjectName("note")
        saved.setContentsMargins(20, 0, 0, 0)
        self.strip_views.addWidget(saved)
        self.sync_theme()
        return strip

    # --- escritorio en miniatura -------------------------------------------------
    def _show_scene(self, name: str, on: bool = True) -> None:
        self.preview.show_scene(name, on)
        self.explain.setText(self._scroll_text if name == "scroll" else tr(SCENES[name][1]))

    # --- opciones ---------------------------------------------------------------
    def _on_option_changed(self, *_args) -> None:
        self.delay_text.setText(tr(DELAYS[self.delay.value()]))
        if self._loading:
            return
        s: config.Settings = self.app.settings
        s.delay_seconds = self.delay.value()
        s.copy_to_clipboard = self.toggle_copy.isChecked()
        s.play_sound = self.toggle_sound.isChecked()
        s.hide_auto = self.toggle_hide.isChecked()
        self._update_scroll_delay(s.delay_seconds)
        self.app.save_settings()

    def _update_scroll_delay(self, seconds: int) -> None:
        self._scroll_text = tr("Deja delante la web o el documento en {seconds} s. Baja solo: no muevas el ratón.",
                               seconds=max(3, seconds))
        if self.preview.scene == "scroll":
            self.explain.setText(self._scroll_text)

    def _flip_theme(self) -> None:
        self.app.update_settings(theme="light" if theme.is_dark() else "dark")

    def sync_theme(self) -> None:
        dark = theme.is_dark()
        set_icon(self.btn_theme, "sun" if dark else "moon")
        self.btn_theme.setToolTip(tr("Tema claro") if dark else tr("Tema oscuro"))

    # --- actualización de estado -------------------------------------------------
    def refresh(self, settings: config.Settings, hotkey_failures: dict[str, str] | None = None) -> None:
        self._loading = True
        try:
            self.delay.set_value(int(settings.delay_seconds))
            self.toggle_copy.setChecked(bool(settings.copy_to_clipboard))
            self.toggle_sound.setChecked(bool(settings.play_sound))
            self.toggle_hide.setChecked(bool(settings.hide_auto))
        finally:
            self._loading = False
        self._update_scroll_delay(settings.delay_seconds)
        self._sync_keys(settings, hotkey_failures or {})
        self.btn_folder.setToolTip(tr("Abrir {folder}", folder=settings.output_dir))

    def _sync_keys(self, settings: config.Settings, failures: dict[str, str]) -> None:
        """Arriba, las teclas comunes; en cada fila, la suya."""
        combos = {kind: settings.hotkeys.get(_ACTIONS.get(kind, kind), "") for kind in (*self.cards, "freeform")}
        shared = Counter(c.rpartition("+")[0] for c in combos.values() if "+" in c).most_common(1)
        prefix = shared[0][0] if shared else ""
        on = settings.hotkeys_enabled and bool(prefix)
        self.combo_caps.set_combo(prefix, trailing=True)
        self.combo_caps.setVisible(on)
        self.combo_note.setVisible(not on)
        for kind, combo in combos.items():
            action = _ACTIONS.get(kind, kind)
            mods, _sep, key = combo.rpartition("+")
            works = settings.hotkeys_enabled and combo and action not in failures
            if kind == "freeform":
                self.btn_freeform.key = key if works and mods == prefix else ""
                self.btn_freeform.setToolTip(tip_html(tr("Forma libre"), combo_text(combo) if works else ""))
                self.btn_freeform.update()
                continue
            if works:
                self.cards[kind].set_key(key, "" if mods == prefix else combo_text(mods))
            else:
                self.cards[kind].set_key("", tr("Atajo ocupado") if settings.hotkeys_enabled and action in failures else "")
        self.guide.set_hotkeys(settings, failures)
        works = settings.hotkeys_enabled and "region" not in failures
        self.empty.set_combo(combos["region"] if works else "")

    def set_capturing(self, busy: bool) -> None:
        self.modes.setEnabled(not busy)
        if busy:
            self.set_status(tr("Capturando…"), "busy")
        elif self.status_label.property("state") == "busy":
            self.set_status("", "")

    def set_recording(self, recording: bool) -> None:
        self.cards["video"].setText(tr("Detener grabación") if recording else tr("Grabar vídeo"))

    def set_status(self, text: str, state: str = "") -> None:
        self.status_label.setText(text)
        set_prop(self.status_label, "state", state)
        self._status_timer.stop()
        if text and state == "ok":
            self._status_timer.start()

    def _connect_card(self, card: RecentCard) -> None:
        card.open_requested.connect(self.app.open_editor)
        card.play_requested.connect(self.app.play_video)
        card.copy_requested.connect(self.app.copy_file_to_clipboard)
        card.folder_requested.connect(self.app.reveal_in_folder)
        card.export_requested.connect(self.app.exports.export_file)
        card.print_requested.connect(self.app.exports.print_file)
        card.text_requested.connect(self.app.read_text)
        card.qr_requested.connect(self.app.read_qr)
        card.pin_requested.connect(self.app.pin_file)
        card.join_requested.connect(self.start_join)
        card.delete_requested.connect(lambda p: self.app.delete_capture(p, confirm=True))

    def set_recent(self, items: list[dict]) -> None:
        self.recent_scroll.set_items(items)
        some = bool(self.recent_scroll.cards)
        self.recent_scroll.setVisible(some)
        self.empty.setVisible(not some)

    # --- unir ---------------------------------------------------------------------
    def start_join(self, first: str = "") -> None:
        """Se eligen sobre el propio mosaico; si no hay suficientes, en la ventana que deja añadir archivos."""
        if sum(not card.is_video for card in self.recent_scroll.cards) < 2:
            self.app.join_captures(first)
            return
        self.recent_scroll.start_join(first)
        self.btn_join.setEnabled(False)
        self.join_bar.open()

    def end_join(self) -> None:
        if self.recent_scroll.joining:
            self.recent_scroll.end_join()
            self.btn_join.setEnabled(True)
            self.join_bar.close_bar()

    def _join(self) -> None:
        files, options = list(self.recent_scroll.chosen), self.join_bar.options()
        self.end_join()
        self.app.join_files(files, options)

    def _join_more(self) -> None:
        files, options = list(self.recent_scroll.chosen), self.join_bar.options()
        self.end_join()
        self.app.join_captures(files, options)

    # --- ajustes --------------------------------------------------------------------
    @property
    def in_settings(self) -> bool:
        return self.views.currentIndex() == 1

    @property
    def in_guide(self) -> bool:
        return self.views.currentIndex() == 2

    def _go(self, index: int, scene: str) -> None:
        dx = 18 if index else -18

        def change(view: QStackedWidget) -> None:
            swap(view, lambda: view.setCurrentIndex(index), dx)

        change(self.views)
        change(self.side_views)
        self.strip_views.setCurrentIndex(1 if index == 1 else 0)
        self._show_scene(scene)

    def show_settings(self, section: str = "capture") -> None:
        self.end_join()
        self.guide.stop()
        self.settings_page.load()
        self.show_section(section)
        if not self.in_settings:
            self._go(1, self.preview.scene)

    def show_section(self, name: str) -> None:
        index = next(i for i, s in enumerate(SECTIONS) if s[0] == name)
        self.settings_page.commit()
        self.sections.mark(name)
        if index != self.settings_page.currentIndex():
            swap(self.settings_page, lambda: self.settings_page.setCurrentIndex(index), 1)
        self.settings_title.setText(tr(SECTIONS[index][1]))
        self._show_scene(SECTIONS[index][3])

    def go_home(self) -> None:
        """De los ajustes o los tutoriales, a las capturas."""
        if self.views.currentIndex():
            self.settings_page.commit()
            self.guide.stop()
            self._go(0, self.modes.current)

    # --- tutoriales -----------------------------------------------------------------
    def show_guide(self, topic: str = "") -> None:
        self.end_join()
        self.settings_page.commit()
        if not self.in_guide:
            self._go(2, self.preview.scene)
        self.show_topic(topic or self.topics.current)

    def show_topic(self, key: str) -> None:
        self.topics.mark(key)
        self.guide_title.setText(self.topics.rows[key].text())
        self.guide.show_topic(key)
        self.guide.play()

    def _guide_action(self, order: str) -> None:
        """Botones de los tutoriales: «orden» u «orden:detalle»."""
        self.guide.stop()
        order, _sep, detail = order.partition(":")
        if order == "settings":
            self.show_settings(detail)
        elif order == "join":
            self.go_home()
            self.start_join()
        else:
            {"capture": lambda: self.app.request_capture(detail), "record": self.app.toggle_recording,
             "practice": self.app.open_practice, "image": self.app.open_image, "folder": self.app.open_folder,
             "clipboard": self.app.open_clipboard_image}[order]()

    # --- ventana ---------------------------------------------------------------
    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and (self.recent_scroll.joining or self.views.currentIndex()):
            self.end_join()
            self.go_home()
        elif event.key() == Qt.Key.Key_F1:
            self.show_guide()
        else:
            super().keyPressEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        files = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        event.acceptProposedAction()
        for path in files[:5]:
            self.app.open_image_file(path)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        theme.titlebar(self)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.settings_page.commit()
        if getattr(self.app, "quitting", False):
            event.accept()
            return
        event.ignore()
        self.hide()
        self.closed_to_tray.emit()
