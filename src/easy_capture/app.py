"""Aplicación Easy Capture: controlador principal (ventana, bandeja, atajos, capturas)."""
from __future__ import annotations

import getpass
import os
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QMimeData, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QImage
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu, QSystemTrayIcon
from shiboken6 import isValid

from . import APP_ID, APP_NAME, __version__, browser, capture_service, config, edits, exporter, framing, paths, sound, winapi
from .capture_service import CaptureOutcome
from .hotkeys import HotkeyManager
from .i18n import language, set_language, tr
from .ui import dialogs
from .ui import icons as ui_icons
from .ui import motion, theme
from .ui.color_picker import ColorOverlay, color_texts
from .ui.editor import (
    PICTURE_FILTER, EditorWindow, _send_to_recycle_bin, load_qimage, picture_from_mime, qimage_to_pil,
)
from .ui.join_dialog import JoinDialog
from .ui.main_window import MainWindow
from .ui.exporting import ExportManager
from .ui.overlay import RegionSelector
from .ui.pin import PinManager
from .ui.reading import QrDialog, ReadTask, TextDialog
from .ui.recording import RecordBar, RecordDialog, RegionFrame
from .ui.toast import ToastManager
from .ui.video_editor import VideoEditor
from .ui.widgets import combo_text, make_menu, menu_icon
from .video_edit import Cut, VideoError
from .video_recorder import Recorder, RecorderError, RecordingResult, preload

CAPTURE_KINDS = ("browser_page", "region", "freeform", "fullscreen", "window", "video", "color")
_CAPTURE_ALIASES = {
    "page": "browser_page", "pagina": "browser_page", "browser": "browser_page", "browser_page": "browser_page",
    "fullpage": "browser_page",
    "region": "region", "región": "region",
    "freeform": "freeform", "libre": "freeform",
    "screen": "fullscreen", "fullscreen": "fullscreen", "pantalla": "fullscreen",
    "window": "window", "ventana": "window",
    "video": "video", "vídeo": "video",
    "color": "color", "cuentagotas": "color",
}

_DEBUG_LOG = os.environ.get("EASY_CAPTURE_LOG", "")


def _log(*parts) -> None:
    if not _DEBUG_LOG:
        return
    try:
        with open(_DEBUG_LOG, "a", encoding="utf-8") as fh:
            fh.write(f"[{time.strftime('%H:%M:%S')}] " + " ".join(str(p) for p in parts) + "\n")
    except Exception:
        pass


def _server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in user)
    return f"{APP_ID}-{safe}"


class EasyCaptureApp(QObject):
    capture_finished = Signal(object)
    mode_launched = Signal(object, str, str)
    recording_finished = Signal(object)

    def __init__(self, qapp: QApplication, minimized: bool = False, capture_on_start: str = ""):
        super().__init__()
        self.qapp = qapp
        self.settings: config.Settings = config.load_settings()
        self.quitting = False
        self._busy = False
        self._main_was_visible = False
        self._tray_hint_shown = False
        self._editors: dict[str, EditorWindow | VideoEditor] = {}
        self._mode_loading = False
        self._pending_kind: str | None = None
        self._countdown_left = 0
        self._recorder: Recorder | None = None
        self.exports = ExportManager(self)
        self.pins = PinManager(self)
        self.pins.copy_requested.connect(self._copy_image)
        self.pins.edit_requested.connect(self.open_editor)
        self._record_bar: RecordBar | None = None
        self._record_dialog: RecordDialog | None = None
        self._record_frame: RegionFrame | None = None
        self._video_rect: tuple[int, int, int, int] | None = None
        self._main_after_video = False
        self._start_minimized = minimized
        self._capture_on_start = capture_on_start
        self.hotkey_failures: dict[str, str] = {}
        self._server: QLocalServer | None = None
        self._tray: QSystemTrayIcon | None = None
        self._tray_menu: QMenu | None = None
        self._tray_mode_action: QAction | None = None

        # Icono de la aplicación
        icon_path = paths.app_icon_path()
        if icon_path.is_file():
            self.app_icon = QIcon(str(icon_path))
        else:
            self.app_icon = QIcon(ui_icons.app_logo(64, 2.0))
        qapp.setWindowIcon(self.app_icon)

        # Componentes
        self.toasts = ToastManager(self)
        self.region_selector = RegionSelector(self)
        self.window = MainWindow(self)
        self.window.setWindowIcon(self.app_icon)
        self.window.closed_to_tray.connect(self._on_closed_to_tray)

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._countdown_tick)

        self._mode_timer = QTimer(self)
        self._mode_timer.setInterval(5000)
        self._mode_timer.timeout.connect(self._poll_mode_state)

        self._tray = self._build_tray()

        self.hotkeys = HotkeyManager(self)
        self.hotkeys.activated.connect(self._on_hotkey)
        self.capture_finished.connect(self._on_capture_finished)
        self.mode_launched.connect(self._on_mode_launched)
        self.recording_finished.connect(self._on_recording_finished)

        theme.notifier.changed.connect(self._theme_changed)
        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(lambda _scheme: self.settings.theme == "system" and self._apply_theme())

        self.register_hotkeys(update_ui=False)
        self.window.refresh(self.settings, self.hotkey_failures)
        self.window.set_recent(config.load_history())
        self._refresh_mode_state()
        self._mode_timer.start()
        threading.Thread(target=self._prune_edits, daemon=True, name="EasyCapturePrune").start()

    @staticmethod
    def _prune_edits() -> None:
        try:
            edits.prune()
        except OSError as exc:
            _log("prune failed", repr(exc))

    # --- bandeja del sistema ---------------------------------------------------
    def _build_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(self.app_icon, self)
        self._tray_menu = make_menu()
        self._fill_tray_menu()
        tray.setToolTip(tr("Easy Capture — capturas y páginas completas"))
        tray.setContextMenu(self._tray_menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        return tray

    def _fill_tray_menu(self) -> None:
        menu = self._tray_menu
        menu.clear()
        self._tray_icons: list[tuple[QAction, str]] = []

        def add(icon_name: str, text: str) -> QAction:
            action = menu.addAction(menu_icon(icon_name), text)
            self._tray_icons.append((action, icon_name))
            return action

        act_open = add("camera", tr("Abrir Easy Capture"))
        act_open.triggered.connect(self.show_window)
        menu.addSeparator()
        for kind, label, icon_name in (
            ("region", tr("Capturar región"), "region"),
            ("freeform", tr("Capturar forma libre"), "lasso"),
            ("fullscreen", tr("Capturar pantalla completa"), "screen"),
            ("window", tr("Capturar ventana activa"), "window"),
            ("scroll", tr("Pantalla con scroll"), "page"),
        ):
            act = add(icon_name, label)
            act.triggered.connect(lambda _=False, k=kind: self.request_capture(k))
        self._tray_video_action = add("video", tr("Grabar vídeo…"))
        self._tray_video_action.triggered.connect(self.toggle_recording)
        act_color = add("dropper", tr("Cuentagotas"))
        act_color.triggered.connect(lambda: self.request_capture("color"))
        menu.addSeparator()
        act_image = add("image", tr("Abrir una imagen…"))
        act_image.triggered.connect(self.open_image)
        act_paste = add("copy", tr("Editar la imagen copiada"))
        act_paste.triggered.connect(self.open_clipboard_image)
        menu.addSeparator()
        self._tray_mode_action = add("sparkle", tr("Abrir modo captura"))
        self._tray_mode_action.triggered.connect(self._toggle_capture_browser)
        act_folder = add("folder", tr("Abrir carpeta de capturas"))
        act_folder.triggered.connect(self.open_folder)
        act_guide = add("book", tr("Tutoriales"))
        act_guide.triggered.connect(self.open_guide)
        act_settings = add("settings", tr("Ajustes…"))
        act_settings.triggered.connect(self.open_settings)
        menu.addSeparator()
        act_quit = add("close", tr("Salir"))
        act_quit.triggered.connect(self.quit_app)

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.window.isVisible() and not self.window.isMinimized():
                self.window.hide()
            else:
                self.show_window()

    def _on_closed_to_tray(self) -> None:
        if self._tray is not None and not self._tray_hint_shown:
            self._tray_hint_shown = True
            try:
                self._tray.showMessage(
                    tr("Easy Capture sigue activo"),
                    tr("Puedes capturar en cualquier momento con los atajos de teclado o desde este icono."),
                    self.app_icon, 4000,
                )
            except Exception:
                pass

    # --- ventana principal -------------------------------------------------------
    def show_window(self) -> None:
        if self.window.isMinimized():
            self.window.showNormal()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self._refresh_mode_state()

    # --- ajustes y atajos ----------------------------------------------------------
    def save_settings(self) -> None:
        try:
            config.save_settings(self.settings)
        except Exception as exc:
            _log("save_settings failed", exc)

    def register_hotkeys(self, update_ui: bool = True) -> dict[str, str]:
        if self.settings.hotkeys_enabled:
            failures = self.hotkeys.register(self.settings.hotkeys)
        else:
            self.hotkeys.clear()
            failures = {}
        self.hotkey_failures = failures
        if failures:
            _log("hotkey registration failures", failures)
        if update_ui:
            self.window.refresh(self.settings, self.hotkey_failures)
        return failures

    def pause_hotkeys(self, paused: bool) -> None:
        """Mientras se elige un atajo nuevo, los que ya hay no capturan nada."""
        if paused:
            self.hotkeys.clear()
        else:
            self.register_hotkeys()

    def try_hotkeys(self, mapping: dict[str, str]) -> dict[str, str]:
        """Los que no se podrían usar porque otro programa los tiene ocupados."""
        failures = self.hotkeys.register(mapping)
        self.hotkeys.clear()
        return failures

    def _on_hotkey(self, action: str) -> None:
        if action not in CAPTURE_KINDS:
            return
        if QApplication.activeModalWidget() is not None:
            return
        self.request_capture(action)

    def open_settings(self) -> None:
        if self.region_selector.active:
            return
        self.show_window()
        self.window.show_settings()

    def open_guide(self) -> None:
        if self.region_selector.active:
            return
        self.show_window()
        self.window.show_guide()

    def update_settings(self, **changes) -> None:
        """Cambia y guarda los ajustes indicados."""
        self.settings = replace(self.settings, **changes)
        for editor in self._editors.values():
            editor.settings = self.settings
        self.save_settings()
        if "hotkeys" in changes or "hotkeys_enabled" in changes:
            self.register_hotkeys(update_ui=False)
        self.window.refresh(self.settings, self.hotkey_failures)
        if "theme" in changes:
            self._apply_theme()
        if "language" in changes:
            QTimer.singleShot(0, self._apply_language)  # lo pide un botón de la ventana que se va a rehacer

    def _apply_theme(self) -> None:
        motion.swap(self.window.root, lambda: theme.apply(self.qapp, self.settings.theme))

    def _apply_language(self) -> None:
        """Rehace lo que está a la vista con el idioma nuevo. Un editor con cambios sin guardar se deja como está."""
        if language() == set_language(self.settings.language):
            return
        install_qt_translations(self.qapp, language())
        self.toasts.dismiss()
        self.window.rebuild()
        self.window.set_capturing(self._busy)
        if self._tray is not None:
            self._fill_tray_menu()
            self._refresh_mode_state()
        self._sync_recording_ui(self._recorder is not None)
        for path, editor in list(self._editors.items()):
            if editor.untouched:
                place = editor.saveGeometry()
                editor.close()
                self.open_editor(path)
                if path in self._editors:
                    self._editors[path].restoreGeometry(place)
                self.window.activateWindow()

    def _theme_changed(self) -> None:
        self.window.sync_theme()
        if self._tray is not None:
            for action, icon_name in self._tray_icons:
                action.setIcon(menu_icon(icon_name))

    # --- navegador en modo captura -------------------------------------------------
    def _toggle_capture_browser(self) -> None:
        if browser.get_capture_browser_state():
            self.close_capture_browser()
        else:
            self.open_capture_browser()

    def _refresh_mode_state(self) -> None:
        state = browser.get_capture_browser_state()
        if self._tray_mode_action is not None:
            self._tray_mode_action.setText(tr("Cerrar modo captura") if state else tr("Abrir modo captura"))

    def _poll_mode_state(self) -> None:
        if self.window.isVisible():
            self._refresh_mode_state()

    def open_capture_browser(self) -> None:
        if self._mode_loading:
            return
        self._mode_loading = True
        self.window.set_status(tr("Abriendo el navegador en modo captura…"), "")
        self.toasts.show_info(
            tr("Abriendo modo captura…"),
            tr("Se abrirá un navegador aparte con su propio perfil. Navega a la página que quieras capturar."),
            timeout_ms=3000, icon_name="sparkle",
        )
        settings_snapshot = replace(self.settings)

        def work() -> None:
            state, msg, err = None, "", ""
            try:
                state, msg = browser.launch_capture_browser(
                    "", preferred="auto", base_port=settings_snapshot.debug_port
                )
            except browser.BrowserError as exc:
                err = str(exc)
            except Exception as exc:  # pragma: no cover
                err = tr("No se pudo abrir el navegador en modo captura: {error}", error=exc)
            self.mode_launched.emit(state, msg, err)

        threading.Thread(target=work, daemon=True, name="EasyCaptureMode").start()

    def _on_mode_launched(self, state, msg: str, err: str) -> None:
        self._mode_loading = False
        if err:
            _log("mode launch error", err)
            outcome = CaptureOutcome(ok=False, kind="browser_page", error=err, code="launch_failed")
            self.toasts.show_error(outcome)
            self.window.set_status(err, "error")
            return
        self._refresh_mode_state()
        self.window.set_status(msg, "ok")
        if state:
            self.toasts.show_info(
                tr("Modo captura listo"),
                tr("{browser} abierto (puerto {port}). Abre la web y usa el atajo de «Pantalla con scroll».",
                   browser=state.get("name", tr("Navegador")), port=state.get("port", "")),
                timeout_ms=4500, icon_name="sparkle",
            )

    def close_capture_browser(self) -> None:
        closed = browser.close_capture_browser()
        self._refresh_mode_state()
        self.window.set_status(tr("Navegador en modo captura cerrado.") if closed else tr("El modo captura ya estaba cerrado."), "")
        if closed:
            self.toasts.show_info(tr("Modo captura cerrado"), "", timeout_ms=1800, icon_name="check")

    # --- capturas ---------------------------------------------------------------------
    def request_capture(self, kind: str) -> None:
        if kind not in CAPTURE_KINDS and kind != "scroll":
            return
        if kind == "video" and self._recorder is not None:
            self.stop_recording()
            return
        if self._record_dialog is not None:
            if kind == "video":
                self._record_dialog.accept()  # el atajo equivale a «Empezar a grabar»
            return
        if self._busy or self.region_selector.active or self._countdown_timer.isActive() or self._pending_kind:
            return
        _log("request_capture", kind)
        self._main_was_visible = self.window.isVisible() and not self.window.isMinimized()
        if self._main_was_visible:
            self.window.hide()
        self.toasts.dismiss()
        delay = int(self.settings.delay_seconds or 0)
        if kind in ("scroll", "video"):
            delay = max(3, delay)
        if kind == "color":
            delay = 0  # no es una captura: se elige sobre lo que haya en pantalla
        if kind == "video":
            self._pending_kind = kind
            QTimer.singleShot(250, self._choose_video_area)
        elif delay > 0:
            self._pending_kind = kind
            self._countdown_left = delay
            QTimer.singleShot(250, self._start_countdown)
        else:
            # Pequeña pausa para que el escritorio se redibuje sin nuestra ventana
            QTimer.singleShot(230 if self._main_was_visible else 40, lambda: self._begin_capture(kind))

    def _start_countdown(self) -> None:
        if not self._pending_kind:
            return
        self._show_countdown()
        self._countdown_timer.start()

    def _show_countdown(self) -> None:
        self.toasts.show_info(
            tr("Grabando en {seconds} s…" if self._pending_kind == "video" else "Capturando en {seconds} s…",
               seconds=self._countdown_left),
            (tr("Deja delante la web o el documento y suelta el ratón. Se desplazará solo.")
             if self._pending_kind == "scroll" else
             self._stop_hint()
             if self._pending_kind == "video" else
             tr("Coloca la pantalla como quieras: la captura se hará automáticamente.")),
            timeout_ms=1500, icon_name="camera", animate=False,
        )

    def _countdown_tick(self) -> None:
        self._countdown_left -= 1
        if self._countdown_left <= 0:
            self._countdown_timer.stop()
            kind = self._pending_kind
            self._pending_kind = None
            self.toasts.dismiss()
            if kind:
                QTimer.singleShot(240, lambda: self._begin_capture(kind))
        else:
            self._show_countdown()

    def _begin_capture(self, kind: str) -> None:
        _log("begin_capture", kind)
        if kind in ("region", "freeform"):
            self._start_region(kind == "freeform")
            return
        if kind == "color":
            self._pick_color()
            return
        if kind == "video":
            self._start_recording()
            return
        self._set_busy(True)
        if kind in ("scroll", "browser_page", "window") and self.pins.pins:
            # Las capturas fijadas saldrían encima de la ventana
            self.pins.set_visible(False)
            QTimer.singleShot(200, lambda: self._run_worker(kind, {}))
            return
        self._run_worker(kind, {})

    def _start_region(self, freeform: bool = False) -> None:
        def done(result) -> None:
            if result is None:
                self._on_region_cancelled()
                return
            shot, rect, points = result
            if not points:
                self._remember_region(rect)
            self._set_busy(True)
            # En la propia selección se puede cambiar entre rectángulo y forma libre
            self._run_worker("freeform" if points else "region", {"shot": shot, "region": rect, "points": points,
                                                                "action": self.region_selector.action})

        self.region_selector.start(done, freeform=freeform, adjust=self.settings.region_adjust,
                                   loupe=self.settings.region_loupe, cursor=self.settings.include_cursor,
                                   last=self._last_region())

    def _last_region(self) -> tuple[int, int, int, int] | None:
        return tuple(self.settings.last_region) if self.settings.last_region else None

    def _remember_region(self, rect) -> None:
        self.settings.last_region = [int(v) for v in rect]
        self.save_settings()

    def _pick_color(self) -> None:
        def done(result) -> None:
            self._restore_main()
            if result is None:
                self.window.set_status("", "")
                return
            shot, (x, y, _r, _b), _points = result
            hex_text, rgb_text = color_texts(QColor(*shot.image.convert("RGB").getpixel((x - shot.left, y - shot.top))))
            self._copy_color(hex_text)
            # También sin avisos de captura: es la única forma de ver el color elegido
            self.toasts.show_color(hex_text, rgb_text, self._copy_color)

        self.region_selector.start(done, overlay=ColorOverlay)

    def _copy_color(self, text: str) -> None:
        self.qapp.clipboard().setText(text)
        self.window.set_status(tr("Color copiado: {text}", text=text), "ok")

    def _on_region_cancelled(self) -> None:
        self._restore_main()
        self.window.set_status(tr("Captura cancelada."), "")

    def _run_worker(self, kind: str, extra: dict) -> None:
        settings_snapshot = replace(self.settings)
        own_pids = {os.getpid()}

        def work() -> None:
            outcome: CaptureOutcome
            try:
                outcome = capture_service.capture_from_request(
                    kind, settings_snapshot, own_pids,
                    region=extra.get("region"), points=extra.get("points"), shot=extra.get("shot"),
                    action=extra.get("action", "save"), log=_log,
                )
            except Exception as exc:  # pragma: no cover
                _log("worker unexpected error", repr(exc))
                outcome = CaptureOutcome(
                    ok=False, kind=kind, label=config.kind_label(kind),
                    error=tr("Error inesperado al capturar: {error}", error=exc), code="unexpected",
                )
            _log("outcome", outcome.ok, outcome.code, outcome.path, f"{outcome.elapsed:.2f}s", outcome.method)
            self.capture_finished.emit(outcome)

        threading.Thread(target=work, daemon=True, name="EasyCaptureWorker").start()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.window.set_capturing(busy)

    def _restore_main(self) -> None:
        if self._main_was_visible:
            self._main_was_visible = False
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()

    def _on_capture_finished(self, outcome: CaptureOutcome) -> None:
        self._set_busy(False)
        self.pins.set_visible(True)
        self._main_was_visible_backup = self._main_was_visible
        if outcome.ok and outcome.action == "copy":
            if self.settings.play_sound:
                sound.play_capture_sound(True)
            note = " ".join(filter(None, (outcome.warning, outcome.hint)))
            self.window.set_status(" · ".join(filter(None, (tr("Captura copiada al portapapeles, sin guardar"), note))), "ok")
            if self.settings.show_toast or outcome.warning:
                self.toasts.show_info(tr("Copiada al portapapeles"), note or tr("Pégala con Ctrl+V. No se ha guardado archivo."),
                                      timeout_ms=5000 if note else 2500, icon_name="copy")
        elif outcome.ok:
            _log("capture ok", outcome.path)
            if self.settings.play_sound and outcome.kind != "joined":
                sound.play_capture_sound(True)
            self.window.set_recent(config.load_history())
            done = {"video": "«{label}» guardado: {name}", "joined": "«{label}» guardadas: {name}"}.get(
                outcome.kind, "«{label}» guardada: {name}")
            bits = [tr(done, label=outcome.label, name=outcome.filename)]
            if outcome.clip:
                bits.append(tr("copiadas al portapapeles") if outcome.kind == "joined" else tr("copiada al portapapeles"))
            bits += filter(None, (outcome.warning, outcome.hint))
            self.window.set_status(" · ".join(bits), "ok")
            if self.settings.show_toast and outcome.action != "edit":
                self.toasts.show_capture(
                    outcome,
                    on_open=lambda p=outcome.path: self.open_editor(p),
                    on_folder=lambda p=outcome.path: self.reveal_in_folder(p),
                    on_copy=lambda p=outcome.path: self.copy_file_to_clipboard(p),
                    on_pin=lambda p=outcome.path: self.pin_file(p),
                    on_play=lambda p=outcome.path: self.play_video(p),
                )
        else:
            _log("capture failed", outcome.code, outcome.error)
            self.window.set_status(outcome.error, "error")
            self.toasts.show_error(outcome)
        self._restore_main()
        if outcome.ok and outcome.action == "edit":
            self.open_editor(outcome.path)  # después, para que quede delante

    # --- vídeo ------------------------------------------------------------------------
    def _stop_hint(self) -> str:
        if not self.settings.hotkeys_enabled or "video" in self.hotkey_failures:
            return tr("Para terminar pulsa «Detener».")
        return tr("Para terminar pulsa «Detener» o {combo}.", combo=combo_text(self.settings.hotkeys.get("video", "")))

    def toggle_recording(self) -> None:
        """Botón y bandeja: pregunta las opciones, o detiene la grabación en curso."""
        if self._recorder is not None:
            self.stop_recording()
            return
        if self._busy or self.region_selector.active or self._pending_kind or QApplication.activeModalWidget():
            return
        dialog = RecordDialog(self.settings, self.window if self.window.isVisible() else None)
        self._record_dialog = dialog
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self._record_dialog = None
        dialog.deleteLater()
        if accepted:
            dialog.apply_to(self.settings)
            self.save_settings()
            self.request_capture("video")

    def _choose_video_area(self) -> None:
        # La primera carga tarda: se adelanta mientras corre la cuenta atrás
        threading.Thread(target=preload, daemon=True, name="EasyCapturePreload").start()

        def begin(rect) -> None:
            self._video_rect = rect
            self._countdown_left = max(3, int(self.settings.delay_seconds or 0))
            self._start_countdown()

        def chosen(result) -> None:
            if result is None:
                self._pending_kind = None
                self._restore_main()
                self.window.set_status(tr("Grabación cancelada."), "")
            else:
                self._remember_region(result[1])
                begin(result[1])

        if self.settings.video_area == "region":
            self.region_selector.start(chosen, shapes=False, adjust=self.settings.region_adjust,
                                       loupe=self.settings.region_loupe, last=self._last_region())
        else:
            begin(winapi.monitor_at_point(*winapi.get_cursor_pos()).rect)

    def _start_recording(self) -> None:
        rect, self._video_rect = self._video_rect, None
        self._main_after_video, self._main_was_visible = self._main_was_visible, False
        try:
            try:
                path = config.build_capture_path(Path(self.settings.output_dir), "video")
            except OSError:
                path = config.build_capture_path(paths.default_output_dir(), "video")
            recorder = Recorder(
                str(path), rect, system_audio=self.settings.video_system_audio,
                microphone=self.settings.video_microphone, on_finished=self.recording_finished.emit, log=_log,
            )
        except Exception as exc:
            _log("recording failed to start", repr(exc))
            text = str(exc) if isinstance(exc, RecorderError) else tr("No se pudo iniciar la grabación: {error}", error=exc)
            self._on_recording_finished(RecordingResult(error=text))
            return
        self._recorder = recorder
        if self.settings.video_area == "region":
            self._record_frame = RegionFrame(recorder.rect)
            self._record_frame.show()
        self._record_bar = RecordBar(recorder)
        self._record_bar.stop_requested.connect(self.stop_recording)
        self._record_bar.place(recorder.rect)
        self._record_bar.show()
        self._sync_recording_ui(True)
        recorder.start()

    def stop_recording(self) -> None:
        if self._recorder is not None:
            self._recorder.stop()
        if self._record_bar is not None:
            self._record_bar.set_saving()

    def _sync_recording_ui(self, recording: bool) -> None:
        self.window.set_recording(recording)
        if self._tray is not None:
            self._tray_video_action.setText(tr("Detener grabación") if recording else tr("Grabar vídeo…"))
            self._tray.setToolTip(tr("Easy Capture — grabando vídeo") if recording
                                  else tr("Easy Capture — capturas y páginas completas"))

    def _on_recording_finished(self, result: RecordingResult) -> None:
        self._recorder = None
        for widget in (self._record_bar, self._record_frame):
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._record_bar = self._record_frame = None
        self._sync_recording_ui(False)
        outcome = capture_service.finalize_video(result)
        self._main_was_visible = self._main_was_visible or self._main_after_video
        self._main_after_video = False
        if not self.quitting:
            self._on_capture_finished(outcome)

    # --- capturas: abrir, copiar, eliminar, carpeta -----------------------------------
    def open_editor(self, path: str) -> None:
        path = os.path.normpath(path)
        if not os.path.exists(path):
            self.toasts.show_error(
                CaptureOutcome(ok=False, kind="window", error=tr("La captura ya no existe en disco."), code="missing"),
            )
            self.window.set_recent(config.load_history())
            return
        if path.lower().endswith(".mp4"):
            if path not in self._editors:
                self._open_video_editor(path)
                return
        existing = self._editors.get(path)
        if existing is not None:
            try:
                existing.showNormal()
                existing.raise_()
                existing.activateWindow()
                return
            except RuntimeError:
                self._editors.pop(path, None)
        try:
            editor = EditorWindow(path, self.settings)
        except Exception as exc:
            _log("open_editor failed", repr(exc))
            return
        editor.setWindowIcon(self.app_icon)
        self._editors[path] = editor
        editor.closed.connect(lambda p=path: self._forget_editor(p))
        editor.export_requested.connect(lambda img, ext, e=editor: self.exports.export_image(img, e.path, ext, e))
        editor.print_requested.connect(lambda img, e=editor: self.exports.print_image(img, e.path, e))
        editor.pin_requested.connect(lambda img, p: self.pins.pin(img, p))
        editor.show()
        editor.raise_()
        editor.activateWindow()

    def _open_video_editor(self, path: str) -> None:
        try:
            editor = VideoEditor(path, self.settings, _log)
        except VideoError as exc:
            _log("open video failed", str(exc))
            dialogs.show_error(self.window if self.window.isVisible() else None, tr("No se pudo abrir el vídeo"), str(exc))
            return
        editor.setWindowIcon(self.app_icon)
        self._editors[path] = editor
        editor.closed.connect(self._forget_editor)
        editor.save_requested.connect(lambda cut, e=editor: self._save_video(cut, e))
        editor.export_requested.connect(lambda cut, ext, e=editor: self.exports.export_cut(cut, ext, e))
        editor.frame_requested.connect(lambda image, when, p=path: self._save_frame(image, p, when))
        editor.folder_requested.connect(self.reveal_in_folder)
        editor.delete_requested.connect(self.delete_capture)
        editor.show()
        editor.raise_()
        editor.activateWindow()

    def _save_video(self, cut: Cut, editor: VideoEditor) -> None:
        """Lo editado se guarda como otra captura, junto al vídeo original."""
        folder, name = os.path.split(cut.path)
        target = exporter.free_name(folder, tr("{name} editado", name=Path(name).stem), ".mp4")

        def done(path: str) -> None:
            if path:
                outcome = capture_service.add_edited_video(path)
                self.window.set_recent(config.load_history())
                self.window.set_status(tr("Vídeo guardado: {name}", name=outcome.filename), "ok")
            if isValid(editor):
                editor.save_finished(path)

        self.exports.start(cut, str(target), editor, done)

    def _save_frame(self, image: QImage, path: str, when: str) -> None:
        """Una imagen de un vídeo, como una captura más; se abre para poder señalar cosas."""
        outcome = capture_service.open_image(qimage_to_pil(image), f"{Path(path).stem} · {when}", self.settings, _log)
        if not outcome.ok:
            self.window.set_status(outcome.error, "error")
            self.toasts.show_error(outcome)
            return
        self.window.set_recent(config.load_history())
        self.window.set_status(tr("Imagen del vídeo guardada: {name}", name=outcome.filename), "ok")
        self.open_editor(outcome.path)

    def play_video(self, path: str) -> None:
        """Lo abre con el reproductor de vídeo de Windows."""
        try:
            os.startfile(os.path.normpath(path))  # type: ignore[attr-defined]
        except OSError as exc:
            _log("play failed", repr(exc))
            self.window.set_status(tr("No hay ninguna aplicación para reproducir el vídeo."), "error")

    def open_image(self) -> None:
        """Elige una imagen cualquiera del equipo y la abre en el editor."""
        path, _filter = QFileDialog.getOpenFileName(
            self.window if self.window.isVisible() else None, tr("Abrir una imagen"),
            os.path.expanduser("~\\Pictures"), tr(PICTURE_FILTER))
        if path:
            self.open_image_file(path)

    def open_image_file(self, path: str) -> None:
        path = os.path.normpath(path)
        if any(os.path.normcase(os.path.normpath(e["path"])) == os.path.normcase(path) for e in config.load_history()):
            self.open_editor(path)  # ya es una captura: se sigue con ella
            return
        try:
            image = load_qimage(path)
        except OSError:
            image = QImage()
        self._open_picture(image, os.path.basename(path), tr("No se pudo abrir «{name}» como imagen.", name=os.path.basename(path)))

    def open_practice(self) -> None:
        """La imagen inventada de los tutoriales; si ya se abrió, se sigue con esa copia."""
        title = tr("Imagen de práctica")
        used = next((e["path"] for e in config.load_history() if e.get("title") == title and os.path.exists(e["path"])), "")
        if used:
            self.open_editor(used)
        else:
            name = "practica_en.png" if language() == "en" else "practica.png"
            self._open_picture(QImage(str(paths.resource_path("assets", name))), title,
                               tr("No se encuentra la imagen de práctica."))

    def open_clipboard_image(self) -> None:
        image = picture_from_mime(self.qapp.clipboard().mimeData())
        self._open_picture(framing.flatten(image) if image is not None else QImage(), "",
                           tr("No hay ninguna imagen en el portapapeles."))

    def _open_picture(self, image: QImage, title: str, problem: str) -> None:
        """Se trabaja sobre una copia en la carpeta de capturas: el original no se toca."""
        if image.isNull():
            outcome = CaptureOutcome(ok=False, kind="opened", label=tr("Abrir imagen"), error=problem, code="bad_image")
        else:
            outcome = capture_service.open_image(qimage_to_pil(image), title, self.settings, _log)
        if not outcome.ok:
            self.window.set_status(outcome.error, "error")
            self.toasts.show_error(outcome)
            return
        self.window.set_recent(config.load_history())
        self.window.set_status(" ".join(filter(None, (
            tr("Abierta una copia: {name}. La imagen original no cambia.", name=outcome.filename), outcome.warning))), "ok")
        self.open_editor(outcome.path)

    def _forget_editor(self, path: str) -> None:
        self._editors.pop(path, None)
        self.window.set_recent(config.load_history())

    def pin_file(self, path: str) -> None:
        """Deja una captura guardada flotando encima de las demás ventanas."""
        path = os.path.normpath(path)
        image = QImage(path)
        if image.isNull():
            self.window.set_status(tr("No se pudo abrir la captura para fijarla."), "error")
            return
        self.pins.pin(image, path)

    def _copy_image(self, image: QImage) -> None:
        ok = winapi.set_clipboard_image(qimage_to_pil(image))
        self.window.set_status(tr("Imagen copiada al portapapeles") if ok else tr("No se pudo copiar la imagen al portapapeles."),
                               "ok" if ok else "error")

    def join_captures(self, chosen: str | list[str] = "", options: dict | None = None) -> None:
        """Ventana para elegir varias capturas, con todas las opciones, y unirlas en una nueva."""
        if self._busy:
            return
        dialog = JoinDialog(config.load_history(), chosen, self.window, options)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        files, options = list(dialog.chosen), dialog.options()
        dialog.deleteLater()
        if accepted:
            self.join_files(files, options)

    def join_files(self, files: list[str], options: dict) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.window.set_status(tr("Uniendo las capturas…"), "busy")
        settings = replace(self.settings)
        threading.Thread(
            target=lambda: self.capture_finished.emit(capture_service.join_captures(files, options, settings, _log)),
            daemon=True, name="EasyCaptureJoin",
        ).start()

    def read_text(self, path: str) -> None:
        """Lee el texto de una captura guardada y lo enseña para copiarlo."""
        from PIL import Image

        from . import ocr

        def work() -> str:
            with Image.open(path) as image:
                return ocr.read_text(image)

        def done(text, error: str) -> None:
            self.window.set_status("", "")
            if error:
                dialogs.show_error(self.window, tr("No se pudo leer el texto"), error)
            elif not text:
                dialogs.show_info(self.window, tr("Sin texto"), tr("No se ha encontrado texto en esta captura."))
            else:
                TextDialog(text, self.window).exec()

        self.window.set_status(tr("Leyendo el texto de la captura…"), "ok")
        ReadTask(work, done, self)

    def read_qr(self, path: str) -> None:
        """Lee los códigos QR de una captura guardada."""
        from PIL import Image

        from . import qr

        def work() -> list[str]:
            with Image.open(path) as image:
                return qr.read_codes(image)

        def done(codes, error: str) -> None:
            self.window.set_status("", "")
            if error:
                dialogs.show_error(self.window, tr("No se pudo leer el código"), error)
            elif not codes:
                dialogs.show_info(self.window, tr("Sin códigos QR"), tr("No se ha encontrado ningún código QR en esta captura."))
            else:
                QrDialog(codes, self.window).exec()

        self.window.set_status(tr("Buscando códigos QR…"), "ok")
        ReadTask(work, done, self)

    @staticmethod
    def log(*parts) -> None:
        _log(*parts)

    def copy_file_to_clipboard(self, path: str) -> None:
        if path.lower().endswith(".mp4"):
            # Se copia el archivo: se puede pegar en una carpeta, un correo o un chat
            data = QMimeData()
            data.setUrls([QUrl.fromLocalFile(path)])
            self.qapp.clipboard().setMimeData(data)
            self.window.set_status(tr("Vídeo copiado al portapapeles: {name}", name=os.path.basename(path)), "ok")
            return
        try:
            from PIL import Image

            with Image.open(path) as img:
                img.load()
                ok = winapi.set_clipboard_image(img if img.mode == "RGBA" else img.convert("RGB"))
        except Exception as exc:
            _log("copy failed", repr(exc))
            ok = False
        if ok:
            self.window.set_status(tr("Imagen copiada al portapapeles: {name}", name=os.path.basename(path)), "ok")
        else:
            self.window.set_status(tr("No se pudo copiar la imagen al portapapeles."), "error")

    def delete_capture(self, path: str, confirm: bool = True) -> None:
        path = os.path.normpath(path)
        parent = None
        editor = self._editors.get(path)
        if editor is not None:
            try:
                parent = editor
            except RuntimeError:
                editor = None
        elif self.window.isVisible():
            parent = self.window
        if confirm:
            if not dialogs.ask_delete(
                parent, tr("Eliminar captura"),
                tr("¿Eliminar esta captura?\n\n{name}\n\nEl archivo se enviará a la papelera de reciclaje.", name=os.path.basename(path)),
            ):
                return
        if isinstance(editor, VideoEditor):
            editor.release()  # tiene el archivo abierto
        ok = _send_to_recycle_bin(path)
        if not ok:
            try:
                os.remove(path)
                ok = True
            except FileNotFoundError:
                ok = True
            except OSError:
                ok = False
        if not ok:
            self.window.set_status(tr("No se pudo eliminar la captura."), "error")
            return
        capture_service.remove_capture(path, delete_file=False)
        if editor is not None:
            self._editors.pop(path, None)
            try:
                editor._dirty = False  # type: ignore[attr-defined]
                editor.close()
            except RuntimeError:
                pass
        self.window.set_recent(config.load_history())
        self.window.set_status(tr("Captura eliminada: {name}", name=os.path.basename(path)), "ok")

    def reveal_in_folder(self, path: str) -> None:
        norm = os.path.normpath(path)
        try:
            if os.path.exists(norm):
                subprocess.Popen(["explorer", "/select,", norm])
            else:
                folder = self.settings.output_dir
                Path(folder).mkdir(parents=True, exist_ok=True)
                os.startfile(folder)  # type: ignore[attr-defined]
        except Exception as exc:
            _log("reveal failed", repr(exc))

    def open_folder(self) -> None:
        folder = Path(self.settings.output_dir)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception as exc:
            _log("open_folder failed", repr(exc))
            self.window.set_status(tr("No se pudo abrir la carpeta: {folder}", folder=folder), "error")

    # --- salida -------------------------------------------------------------------------
    def quit_app(self) -> None:
        _log("quit_app")
        self.quitting = True
        self.save_settings()
        self._countdown_timer.stop()
        if self._recorder is not None:
            # No perder lo grabado: se cierra bien el archivo antes de salir
            self.recording_finished.disconnect(self._on_recording_finished)
            self._recorder.stop()
            result = self._recorder.wait(15)
            if result is not None:
                self._on_recording_finished(result)
        self.exports.cancel_all()
        self._mode_timer.stop()
        try:
            self.hotkeys.clear()
        except Exception:
            pass
        self.toasts.dismiss()
        for editor in list(self._editors.values()):
            try:
                editor._dirty = False
                editor.close()
            except Exception:
                pass
        self._editors.clear()
        self.pins.close_all()
        if self._tray is not None:
            self._tray.hide()
        self.window.close()
        self.qapp.quit()

    # --- instancia única / IPC ------------------------------------------------------------
    def _initial_command(self) -> str:
        if self._capture_on_start:
            return f"capture:{self._capture_on_start}"
        return "show"

    def run(self) -> int:
        name = _server_name()
        probe = QLocalSocket()
        probe.connectToServer(name)
        if probe.waitForConnected(250):
            cmd = self._initial_command()
            probe.write(cmd.encode("utf-8"))
            probe.flush()
            probe.waitForBytesWritten(500)
            probe.disconnectFromServer()
            _log("existing instance notified:", cmd)
            return 0
        QLocalServer.removeServer(name)
        server = QLocalServer(self)
        if server.listen(name):
            server.newConnection.connect(self._on_new_connection)
            self._server = server
        else:
            _log("could not listen for IPC:", server.errorString())

        if not self._start_minimized or self._tray is None:
            self.show_window()
        if self._capture_on_start:
            QTimer.singleShot(600, lambda: self.request_capture(self._capture_on_start))
        return self.qapp.exec()

    def _on_new_connection(self) -> None:
        server = self._server
        if server is None:
            return
        while server.hasPendingConnections():
            sock = server.nextPendingConnection()
            if sock is None:
                continue
            sock.waitForReadyRead(400)
            data = bytes(sock.readAll()).decode("utf-8", "replace").strip()
            sock.disconnectFromServer()
            sock.deleteLater()
            _log("ipc command:", data)
            self._handle_ipc(data)

    def _handle_ipc(self, cmd: str) -> None:
        if cmd == "show":
            self.show_window()
        elif cmd == "quit":
            self.quit_app()
        elif cmd.startswith("capture:"):
            kind = cmd.split(":", 1)[1].strip()
            if kind in CAPTURE_KINDS:
                self.request_capture(kind)


# --- punto de entrada -----------------------------------------------------------
_USAGE = """Easy Capture — capturas simples y páginas web completas

Uso: easy_capture [opciones]

Opciones:
  --minimized            Inicia minimizado en la bandeja del sistema
  --capture <tipo>       Captura al arrancar: page | region | freeform | fullscreen | window | video | color
  --selftest             Comprueba el funcionamiento interno y sale (diagnóstico)
  --version              Muestra la versión
  --help                 Muestra esta ayuda
"""


def parse_args(argv: list[str]) -> tuple[bool, str, bool]:
    """Devuelve (minimizado, tipo_captura, salir)."""
    minimized = False
    capture = ""
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help", "/?"):
            print(tr(_USAGE))
            return minimized, capture, True
        if arg == "--version":
            print(f"Easy Capture {__version__}")
            return minimized, capture, True
        if arg == "--minimized":
            minimized = True
        elif arg == "--capture":
            if i + 1 >= len(argv):
                print(tr(_USAGE))
                return minimized, capture, True
            kind = _CAPTURE_ALIASES.get(argv[i + 1].lower())
            if kind is None:
                print(tr("Tipo de captura desconocido: {kind}", kind=argv[i + 1]), tr(_USAGE), sep="\n\n")
                return minimized, capture, True
            capture = kind
            i += 1
        elif arg.startswith("--capture="):
            kind = _CAPTURE_ALIASES.get(arg.split("=", 1)[1].lower())
            if kind is None:
                print(tr("Tipo de captura desconocido: {kind}", kind=arg.split("=", 1)[1]), tr(_USAGE), sep="\n\n")
                return minimized, capture, True
            capture = kind
        elif arg.startswith("--"):
            print(tr("Opción desconocida: {option}", option=arg), tr(_USAGE), sep="\n\n")
            return minimized, capture, True
        i += 1
    return minimized, capture, False


def _attach_console_if_frozen() -> None:
    """En el .exe empaquetado (subsistema GUI) engancha la consola del proceso padre
    para que --help / --version / errores de argumentos se vean al lanzarlo desde una terminal."""
    if not getattr(sys, "frozen", False):
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        if not k32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
            return
        try:
            k32.SetConsoleOutputCP(65001)  # UTF-8 para que las tildes se vean bien en cualquier consola
        except Exception:
            pass
        for stream_name in ("stdout", "stderr"):
            try:
                setattr(sys, stream_name, open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1))
            except Exception:
                pass
        try:
            sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
        except Exception:
            pass
    except Exception:
        pass


def install_qt_translations(qapp: QApplication, code: str) -> bool:
    """Pone los textos propios de Qt (botones estándar, menús contextuales de los campos de texto, diálogos...)
    en ese idioma. En inglés no hacen falta archivos. Devuelve True si se cargaron."""
    try:
        from PySide6.QtCore import QLibraryInfo, QTranslator

        for old in getattr(qapp, "_easy_capture_translators", []):
            qapp.removeTranslator(old)
        folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        loaded: list[QTranslator] = []
        for name in ("qtbase_es.qm", "qt_es.qm") if code == "es" else ():
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            translator = QTranslator(qapp)
            if translator.load(path):
                qapp.installTranslator(translator)
                loaded.append(translator)
        # Los traductores deben seguir vivos mientras viva la aplicación
        qapp._easy_capture_translators = loaded  # type: ignore[attr-defined]
        return bool(loaded and any(not t.isEmpty() for t in loaded))
    except Exception as exc:  # pragma: no cover
        _log("install_qt_translations failed", repr(exc))
        return False


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    _attach_console_if_frozen()
    if any(a in ("--selftest", "--diagnostico") for a in argv):
        from .selftest import run_selftest

        return run_selftest()
    set_language(config.load_settings().language)
    minimized, capture_on_start, should_exit = parse_args(list(argv))
    if should_exit:
        return 0

    # Debe llamarse antes de crear QApplication
    winapi.set_dpi_awareness()
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass

    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName(APP_NAME)
    qapp.setApplicationDisplayName(APP_NAME)
    qapp.setOrganizationName(APP_ID)
    qapp.setApplicationVersion(__version__)
    qapp.setQuitOnLastWindowClosed(False)
    install_qt_translations(qapp, language())
    try:
        theme.apply(qapp, config.load_settings().theme)
    except Exception:
        pass

    controller = EasyCaptureApp(qapp, minimized=minimized, capture_on_start=capture_on_start)
    return controller.run()
