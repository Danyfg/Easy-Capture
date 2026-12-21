"""Ventana principal de Easy Capture."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMainWindow, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .. import config, winapi
from . import icons
from .theme import COLORS, hex_to_rgb
from .widgets import ClickableFrame, ComboBox, HotkeyChip, RecentCard, make_button, make_label, repolish

_DELAYS = [(0, "Sin retardo"), (1, "1 segundo"), (3, "3 segundos"), (5, "5 segundos"), (10, "10 segundos")]


def _badge_style(accent: str, radius: int = 11) -> str:
    r, g, b = hex_to_rgb(accent)
    return f"background-color: rgba({r}, {g}, {b}, 36); border-radius: {radius}px;"


class CaptureCard(ClickableFrame):
    """Tarjeta pulsable para un tipo de captura."""

    def __init__(self, kind: str, title: str, desc: str, icon_name: str, accent: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = kind
        self.setObjectName("captureCard")
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 14, 14)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        badge = QLabel(self)
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(icons.pixmap(icon_name, accent, 22, 1.8))
        badge.setStyleSheet(_badge_style(accent))
        top.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft)
        top.addStretch(1)
        self.chip = HotkeyChip("", self)
        top.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        lay.addSpacing(6)
        self.title_lbl = make_label(title, "cardTitle", self)
        lay.addWidget(self.title_lbl)
        self.desc_lbl = make_label(desc, "cardDesc", self, wrap=True)
        lay.addWidget(self.desc_lbl)
        lay.addStretch(1)

    def set_hotkey(self, combo: str, enabled: bool, failed: bool = False) -> None:
        if not enabled:
            self.chip.setText("Sin atajo")
            self.chip.set_enabled_state(False)
        elif failed:
            self.chip.setText("No disponible")
            self.chip.set_enabled_state(False)
        else:
            self.chip.set_combo(combo)
            self.chip.set_enabled_state(True)


class RecentScrollArea(QScrollArea):
    """Zona de capturas recientes: rueda vertical = desplazamiento horizontal."""

    def wheelEvent(self, event) -> None:  # noqa: N802
        bar = self.horizontalScrollBar()
        delta = event.angleDelta()
        if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier and abs(delta.y()) >= abs(delta.x()):
            if bar.maximum() > 0:
                bar.setValue(bar.value() - int(delta.y() / 120.0 * 90))
                event.accept()
                return
            event.ignore()
            return
        super().wheelEvent(event)


class MainWindow(QMainWindow):
    closed_to_tray = Signal()

    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent)
        self.app = app
        self._loading = False
        self._mode_active = False
        self.setWindowTitle("Easy Capture")
        self.setMinimumSize(900, 640)
        self.resize(1040, 830)

        self.page_scroll = QScrollArea(self)
        self.page_scroll.setObjectName("mainScroll")
        self.page_scroll.setWidgetResizable(True)
        self.page_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setCentralWidget(self.page_scroll)

        root = QWidget()
        root.setObjectName("root")
        self.page_scroll.setWidget(root)
        self.root = root
        lay = QVBoxLayout(root)
        lay.setContentsMargins(28, 18, 28, 12)
        lay.setSpacing(12)

        lay.addLayout(self._build_header())
        lay.addWidget(self._build_hero())
        lay.addLayout(self._build_cards())
        lay.addWidget(self._build_options())
        lay.addLayout(self._build_recent_header())
        self.recent_scroll = RecentScrollArea(self)
        self.recent_scroll.setWidgetResizable(True)
        self.recent_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.recent_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.recent_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent_scroll.setFixedHeight(190)
        self.recent_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        lay.addWidget(self.recent_scroll)
        lay.addStretch(1)
        self.status_label = make_label("", "statusLabel", root)
        lay.addWidget(self.status_label)

        self._center_on_screen()

    # --- construcción ---------------------------------------------------------
    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        w = min(self.width(), geo.width() - 60)
        h = min(self.height(), geo.height() - 60)
        self.resize(max(900, w), max(640, h))
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        logo = QLabel(self)
        logo.setFixedSize(44, 44)
        logo.setPixmap(icons.app_logo(40, 2.0))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(logo)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(make_label("Easy Capture", "appTitle", self))
        col.addWidget(make_label("Capturas simples y páginas web completas", "appSubtitle", self))
        row.addLayout(col)
        row.addStretch(1)
        self.btn_settings = make_button("Ajustes", "ghostBtn", "settings", "#B7C1D9", 18, self)
        self.btn_settings.clicked.connect(self.app.open_settings)
        row.addWidget(self.btn_settings)
        return row

    def _build_hero(self) -> QFrame:
        hero = QFrame(self)
        hero.setObjectName("heroCard")
        row = QHBoxLayout(hero)
        row.setContentsMargins(24, 16, 18, 16)
        row.setSpacing(12)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(3)
        left.addWidget(make_label("DESTACADO", "eyebrow", hero))
        left.addWidget(make_label("Página completa del navegador", "heroTitle", hero))
        desc = make_label(
            "Captura toda la página web, aunque tenga que desplazarse, con la sesión de tu navegador.",
            "heroDesc", hero, wrap=True,
        )
        left.addWidget(desc)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 10, 0, 0)
        btn_row.setSpacing(10)
        self.btn_page = make_button("Capturar página completa", "primaryBtn", "page", "#FFFFFF", 20, hero)
        self.btn_page.clicked.connect(lambda: self.app.request_capture("browser_page"))
        btn_row.addWidget(self.btn_page)
        self.btn_mode = make_button("Abrir modo captura", "secondaryBtn", "sparkle", "#C9D5FF", 18, hero)
        self.btn_mode.setToolTip(
            "Abre un navegador aparte con su propio perfil para capturar páginas completas al instante (CDP)."
        )
        self.btn_mode.clicked.connect(self.app.open_capture_browser)
        btn_row.addWidget(self.btn_mode)
        self.btn_close_mode = make_button("Cerrar modo captura", "secondaryBtn", "close", "#C9D5FF", 14, hero)
        self.btn_close_mode.setToolTip("Cerrar el navegador en modo captura")
        self.btn_close_mode.clicked.connect(self.app.close_capture_browser)
        self.btn_close_mode.hide()
        btn_row.addWidget(self.btn_close_mode)
        btn_row.addSpacing(4)
        self.hero_chip = HotkeyChip("", hero)
        self.hero_chip.setToolTip("Atajo global: deja el navegador en primer plano y pulsa esta combinación.")
        btn_row.addWidget(self.hero_chip)
        self.hero_chip_caption = make_label("Atajo global", "muted", hero)
        btn_row.addWidget(self.hero_chip_caption)
        btn_row.addStretch(1)
        left.addLayout(btn_row)

        self.mode_box = QFrame(hero)
        self.mode_box.setObjectName("heroModeBox")
        ml = QHBoxLayout(self.mode_box)
        ml.setContentsMargins(12, 7, 12, 7)
        ml.setSpacing(8)
        self.mode_state = make_label("", "modeState", self.mode_box, wrap=True)
        ml.addWidget(self.mode_state, 1)
        left.addSpacing(6)
        left.addWidget(self.mode_box)
        row.addLayout(left, 1)

        art = QLabel(hero)
        art.setObjectName("heroArt")
        art.setFixedSize(118, 118)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art.setPixmap(icons.pixmap("globe", "#8CA0FF", 92, 1.15, 2.0))
        fx = QGraphicsOpacityEffect(art)
        fx.setOpacity(0.42)
        art.setGraphicsEffect(fx)
        row.addWidget(art, 0, Qt.AlignmentFlag.AlignVCenter)
        return hero

    def _build_cards(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self.cards: dict[str, CaptureCard] = {}
        specs = [
            ("fullscreen", "Pantalla completa", "Todo el escritorio o el monitor actual", "screen", "#6FA8FF"),
            ("region", "Región", "Arrastra para elegir qué capturar", "region", "#3DDC97"),
            ("window", "Ventana activa", "La ventana que tengas en primer plano", "window", "#FFB454"),
        ]
        for kind, title, desc, icon_name, accent in specs:
            card = CaptureCard(kind, title, desc, icon_name, accent, self)
            card.clicked.connect(lambda k=kind: self.app.request_capture(k))
            self.cards[kind] = card
            row.addWidget(card, 1)
        return row

    def _build_options(self) -> QFrame:
        bar = QFrame(self)
        bar.setObjectName("optionsBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 8, 10, 8)
        row.setSpacing(10)
        row.addWidget(make_label("Retardo", "muted", bar))
        self.delay_combo = ComboBox(bar)
        for secs, text in _DELAYS:
            self.delay_combo.addItem(text, secs)
        self.delay_combo.setFixedWidth(136)
        self.delay_combo.setToolTip("Tiempo de espera antes de capturar (útil para abrir menús o colocar el ratón).")
        self.delay_combo.currentIndexChanged.connect(self._on_option_changed)
        row.addWidget(self.delay_combo)
        row.addSpacing(4)

        self.toggle_copy = make_button("Copiar al portapapeles", "toggleChip", "check", "#6C7896", 14, bar)
        self.toggle_copy.setCheckable(True)
        self.toggle_copy.setIconSize(QSize(14, 14))
        self.toggle_copy.toggled.connect(self._on_option_changed)
        row.addWidget(self.toggle_copy)

        self.toggle_sound = make_button("Sonido", "toggleChip", "check", "#6C7896", 14, bar)
        self.toggle_sound.setCheckable(True)
        self.toggle_sound.setIconSize(QSize(14, 14))
        self.toggle_sound.toggled.connect(self._on_option_changed)
        row.addWidget(self.toggle_sound)

        row.addStretch(1)
        self.btn_folder = make_button("Abrir carpeta", "ghostBtn", "folder", "#B7C1D9", 16, bar)
        self.btn_folder.clicked.connect(self.app.open_folder)
        row.addWidget(self.btn_folder)
        return bar

    def _build_recent_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(8)
        row.addWidget(make_label("Capturas recientes", "sectionTitle", self))
        row.addStretch(1)
        self.recent_count = make_label("", "dim", self)
        row.addWidget(self.recent_count)
        return row

    # --- opciones ---------------------------------------------------------------
    def _on_option_changed(self, *_args) -> None:
        if self._loading:
            return
        s: config.Settings = self.app.settings
        s.delay_seconds = int(self.delay_combo.currentData() or 0)
        s.copy_to_clipboard = self.toggle_copy.isChecked()
        s.play_sound = self.toggle_sound.isChecked()
        self.app.save_settings()
        self._update_toggle_icons()

    def _update_toggle_icons(self) -> None:
        self.toggle_copy.setIcon(icons.icon("check", "#C9D5FF" if self.toggle_copy.isChecked() else "#5E6A86", 14, 2.0))
        self.toggle_sound.setIcon(icons.icon("check", "#C9D5FF" if self.toggle_sound.isChecked() else "#5E6A86", 14, 2.0))

    # --- actualización de estado -------------------------------------------------
    def refresh(self, settings: config.Settings, hotkey_failures: dict[str, str] | None = None) -> None:
        self._loading = True
        try:
            idx = self.delay_combo.findData(int(settings.delay_seconds))
            self.delay_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.toggle_copy.setChecked(bool(settings.copy_to_clipboard))
            self.toggle_sound.setChecked(bool(settings.play_sound))
        finally:
            self._loading = False
        self._update_toggle_icons()
        failures = hotkey_failures or {}
        for kind, card in self.cards.items():
            card.set_hotkey(settings.hotkeys.get(kind, ""), settings.hotkeys_enabled, kind in failures)
        self.set_hero_hotkey(settings.hotkeys.get("browser_page", ""), settings.hotkeys_enabled, "browser_page" in failures)
        self.btn_folder.setToolTip(f"Abrir {settings.output_dir}")

    def set_hero_hotkey(self, combo: str, enabled: bool, failed: bool = False) -> None:
        if not enabled:
            self.hero_chip.setText("Atajos desactivados")
            self.hero_chip.set_enabled_state(False)
        elif failed:
            self.hero_chip.setText("Atajo no disponible")
            self.hero_chip.set_enabled_state(False)
        else:
            self.hero_chip.set_combo(combo)
            self.hero_chip.set_enabled_state(True)

    def set_mode_state(self, state: dict | None) -> None:
        self._mode_active = bool(state)
        if state:
            name = state.get("name") or "Navegador"
            port = state.get("port", "")
            self.mode_state.setText(
                f"● Modo captura activo: {name} (puerto {port}) · Abre ahí la página y pulsa «Capturar página completa»."
            )
            self.mode_state.setProperty("state", "on")
            self.btn_mode.hide()
            self.btn_close_mode.show()
        else:
            self.mode_state.setText(
                "○ Modo captura inactivo · Ábrelo para capturar la página al instante en un navegador aparte; "
                "si no, se abrirán las herramientas de desarrollo (F12) de tu navegador unos segundos."
            )
            self.mode_state.setProperty("state", "off")
            self.btn_mode.show()
            self.btn_close_mode.hide()
        repolish(self.mode_state)

    def set_capturing(self, busy: bool) -> None:
        self.btn_page.setEnabled(not busy)
        self.btn_page.setText("Capturando…" if busy else "Capturar página completa")
        for card in self.cards.values():
            card.setEnabledState(not busy)
        if busy:
            self.status_label.setProperty("state", "busy")
            self.set_status("Capturando…", "ok")
        else:
            if self.status_label.property("state") == "busy":
                self.set_status("", "")

    def set_status(self, text: str, state: str = "") -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("state", state)
        repolish(self.status_label)

    def set_recent(self, items: list[dict]) -> None:
        old = self.recent_scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        content = QWidget()
        lay = QHBoxLayout(content)
        lay.setContentsMargins(0, 0, 4, 2)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        shown = 0
        for entry in items[:10]:
            if not entry.get("path"):
                continue
            card = RecentCard(entry, content)
            card.open_requested.connect(self.app.open_editor)
            card.copy_requested.connect(self.app.copy_file_to_clipboard)
            card.folder_requested.connect(self.app.reveal_in_folder)
            card.delete_requested.connect(lambda p: self.app.delete_capture(p, confirm=True))
            lay.addWidget(card)
            shown += 1
        if shown == 0:
            empty = QFrame(content)
            empty.setObjectName("emptyState")
            empty.setMinimumHeight(96)
            el = QHBoxLayout(empty)
            el.setContentsMargins(18, 14, 18, 14)
            el.setSpacing(12)
            ic = QLabel(empty)
            ic.setPixmap(icons.pixmap("camera", "#6C7896", 30, 1.6))
            el.addWidget(ic, 0, Qt.AlignmentFlag.AlignVCenter)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(3)
            col.addWidget(make_label("Aún no hay capturas", "cardTitle", empty))
            col.addWidget(make_label("Haz tu primera captura con los botones de arriba o con un atajo de teclado.", "cardDesc", empty, wrap=True))
            el.addLayout(col, 1)
            lay.addWidget(empty, 1)
        self.recent_scroll.setWidget(content)
        self.recent_count.setText(f"{len(items)} guardada{'s' if len(items) != 1 else ''}" if items else "")

    # --- ventana ---------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        try:
            winapi.set_dark_titlebar(int(self.winId()))
        except Exception:
            pass

    def closeEvent(self, event) -> None:  # noqa: N802
        if getattr(self.app, "quitting", False):
            event.accept()
            return
        event.ignore()
        self.hide()
        self.closed_to_tray.emit()
