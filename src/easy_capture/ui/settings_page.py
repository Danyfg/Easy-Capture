"""Ajustes, dentro de la ventana principal. Cada cambio se guarda al momento."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QKeySequence, QPainter
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import config, paths, sensitive, winapi
from ..hotkeys import parse_hotkey
from ..i18n import LANGUAGES, key_names, language, tr
from . import dialogs, theme
from .theme import head_font, qcolor
from .widgets import Segmented, ToggleRow, combo_text, make_button, make_label, repolish, set_prop

SECTIONS = (("capture", "Captura", "region", "region"), ("sensitive", "Datos sensibles", "shield", "sensitive"),
            ("keys", "Atajos", "keyboard", "keys"), ("start", "Inicio y aspecto", "screen", "tray"))
_EXAMPLES = {"email": "cliente@ejemplo.com", "phone": "600 000 000", "bank": "4000 0000 0000 0000", "id": "00000000T",
             "secret": "clave-de-ejemplo", "name": "Nombre y apellidos", "address": "Calle Ejemplo, 12",
             "birth": "01/01/1990", "ip": "192.0.2.10"}
_KEYS_HELP = "Haz clic en un atajo y pulsa la nueva combinación. Debe incluir Ctrl, Alt o Win."
INSET = 24


class HotkeyEdit(QLabel):
    """Etiqueta pulsable que captura una combinación de teclado."""

    changed = Signal(str)
    capturing_changed = Signal(bool)
    message = Signal(str)

    def __init__(self, combo: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("key")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(28)
        self.setMinimumWidth(104)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._capturing = False
        self._combo = ""
        self.set_combo(combo)

    def combo(self) -> str:
        return self._combo

    def set_combo(self, combo: str) -> None:
        self._combo = combo
        self._end()

    def set_invalid(self, invalid: bool) -> None:
        set_prop(self, "invalid", "true" if invalid else "false")

    def _end(self) -> None:
        self.setText(combo_text(self._combo) if self._combo else tr("Sin atajo"))
        set_prop(self, "capturing", "false")
        if self._capturing:
            self._capturing = False
            self.capturing_changed.emit(False)

    def start_capture(self) -> None:
        if not self.isEnabled() or self._capturing:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._capturing = True
        self.set_invalid(False)
        self.setText(tr("Pulsa las teclas"))
        set_prop(self, "capturing", "true")
        self.capturing_changed.emit(True)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_capture()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._end()
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if not self._capturing:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self.start_capture()
            else:
                super().keyPressEvent(event)
            return
        if key == Qt.Key.Key_Escape:
            self._end()
            return
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift, Qt.Key.Key_Meta,
                   Qt.Key.Key_AltGr, Qt.Key.Key_CapsLock, Qt.Key.Key_unknown):
            return
        mods = event.modifiers()
        parts = [name for flag, name in (
            (Qt.KeyboardModifier.ControlModifier, "Ctrl"), (Qt.KeyboardModifier.AltModifier, "Alt"),
            (Qt.KeyboardModifier.ShiftModifier, "Shift"), (Qt.KeyboardModifier.MetaModifier, "Win")) if mods & flag]
        name = QKeySequence(key).toString(QKeySequence.SequenceFormat.PortableText)
        if not name:
            return
        candidate = "+".join(parts + [name])
        if parse_hotkey(candidate) is None:
            self.message.emit(tr("Falta Ctrl, Alt o Win. Prueba otra vez."))
            return
        self.changed.emit(candidate)  # quien escucha decide si vale y llama a set_combo
        self._end()


class _HotkeyRow(QWidget):
    pointed = Signal(str)

    def __init__(self, action: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.action = action
        self.edit = HotkeyEdit(parent=self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 1, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(make_label(tr(config.HOTKEY_LABELS.get(action, action)), None, self), 1)
        lay.addWidget(self.edit)
        self.setFixedHeight(42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit.setAccessibleName(tr(config.HOTKEY_LABELS.get(action, action)))

    def enterEvent(self, _event) -> None:  # noqa: N802
        self.pointed.emit(self.action)

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self.pointed.emit("")

    def mousePressEvent(self, _event) -> None:  # noqa: N802
        self.edit.start_capture()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), 1, qcolor("line"))
        p.end()


class Keyboard(QWidget):
    """Teclado dibujado: las teclas con atajo llevan una raya amarilla y la señalada se enciende."""

    _ROWS = (("1234567890", 0), ("QWERTYUIOP", 4), ("ASDFGHJKLÑ", 9), ("ZXCVBNM,.-", 14))

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(332, 170)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._used: set[str] = set()
        self._lit: set[str] = set()

    def show_keys(self, combos: list[str], lit: str = "") -> None:
        self._used = {k.upper() for c in combos for k in c.split("+")}
        self._lit = {k.upper() for k in lit.split("+") if k}
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        keys = [(QRectF(pad + i * 32, row * 34, 28, 30), ch) for row, (text, pad) in enumerate(self._ROWS)
                for i, ch in enumerate(text)]
        x = 0
        for w, name in ((52, "Ctrl"), (44, "Win"), (44, "Alt"), (106, ""), (62, "Shift")):
            keys.append((QRectF(x, 136, w, 30), name))
            x += w + 4
        for r, name in keys:
            code = name.upper()
            lit, used = code in self._lit, code in self._used
            p.setPen(Qt.PenStyle.NoPen)
            if used and not lit:
                p.setBrush(qcolor("accent"))
                p.drawRoundedRect(r, 4, 4)
                p.setBrush(qcolor("sunk"))
                p.drawRoundedRect(r.adjusted(0, 0, 0, -3), 4, 4)
            else:
                p.setBrush(qcolor("accent" if lit else "panel"))
                p.drawRoundedRect(r, 4, 4)
            p.setFont(head_font(13, 500))
            p.setPen(qcolor("on_accent" if lit else "text" if used else "text2"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, key_names(name))
        p.end()


class SettingsPage(QStackedWidget):
    """Las secciones de los ajustes. `app` es la aplicación: guarda los cambios y prueba los atajos."""

    explained = Signal(str, bool)  # ajuste señalado, para enseñarlo en el escritorio en miniatura; ¿encendido?

    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent)
        self.app = app
        self._loading = self._passing = False
        self._build_capture()
        self._build_sensitive()
        self._build_keys()
        self._build_start()

    # --- construcción --------------------------------------------------------------
    def _section(self) -> QVBoxLayout:
        area = QScrollArea(self)
        area.setObjectName("plain")
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("plain")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 4, 0, 16)
        lay.setSpacing(0)
        area.setWidget(body)
        self.addWidget(area)
        return lay

    def _row(self, lay: QVBoxLayout, text: str, scene: str, field: str = "", tooltip: str = "", **options) -> ToggleRow:
        """Fila con interruptor. `field`: ajuste que cambia; `scene`: dibujo que lo explica."""
        row = ToggleRow(text, False, tooltip, inset=INSET, line=True, **{"height": 46, **options})
        row.hovered.connect(lambda: self.explained.emit(scene, scene == "sensitive" or row.isChecked()))
        row.toggled.connect(lambda on: self.explained.emit(scene, scene == "sensitive" or on))
        if field:
            row.toggled.connect(lambda on: self._change(**{field: on}))
        lay.addWidget(row)
        return row

    @staticmethod
    def _inset(lay: QVBoxLayout, *widgets, spacing: int = 8, top: int = 0, bottom: int = 0) -> QHBoxLayout:
        line = QHBoxLayout()
        line.setContentsMargins(INSET, top, INSET, bottom)
        line.setSpacing(spacing)
        for widget in widgets:
            line.addWidget(widget, 1 if isinstance(widget, QLineEdit) else 0)
        lay.addLayout(line)
        return line

    def _build_capture(self) -> None:
        lay = self._section()
        self._inset(lay, make_label(tr("Carpeta de destino"), "strong"))
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText(str(paths.default_output_dir()))
        self.folder_edit.editingFinished.connect(self._folder_edited)
        browse = make_button(tr("Examinar…"), "tinted", "folder")
        browse.clicked.connect(self._choose_folder)
        self._inset(lay, self.folder_edit, browse, top=6, bottom=4)
        self.folder_note = make_label("", "note", wrap=True)
        self.folder_note.hide()
        self._inset(lay, self.folder_note, bottom=6)
        self.sw_copy = self._row(lay, tr("Copiar al portapapeles"), "copy", "copy_to_clipboard")
        self.sw_sound = self._row(lay, tr("Reproducir sonido"), "sound", "play_sound")
        self.sw_toast = self._row(lay, tr("Mostrar notificación"), "toast", "show_toast")
        self.sw_allmon = self._row(lay, tr("Capturar todos los monitores"), "monitors", "all_monitors")
        self.sw_cursor = self._row(lay, tr("Incluir el puntero del ratón"), "cursor", "include_cursor")
        self.sw_adjust = self._row(lay, tr("Ajustar la región antes de guardar"), "adjust", "region_adjust")
        self.sw_loupe = self._row(lay, tr("Lupa al elegir la región"), "loupe", "region_loupe")
        lay.addStretch(1)

    def _build_sensitive(self) -> None:
        lay = self._section()
        note = make_label(tr("Lo que se tapa con «Ocultar datos» del editor."), "note")
        note.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.hide_style = Segmented([(tr("Tapar con color"), "redact"), (tr("Pixelar"), "pixelate")],
                                    tip=tr("Tapar con color es lo más seguro"))
        self.hide_style.currentIndexChanged.connect(self._style_changed)
        line = self._inset(lay, note, make_label(tr("Cómo ocultarlos")), self.hide_style, spacing=12, bottom=8)
        line.setStretch(0, 1)
        self.hide_switches: dict[str, ToggleRow] = {}
        tips = dict.fromkeys(("name", "address", "birth"), tr("Se reconocen por su etiqueta: «Nombre», «Dirección», «Fecha de nacimiento»…"))
        tips["secret"] = tr("Lo que va detrás de «Contraseña:», «Clave:», «Token:»… y claves de API.")
        for kind, names in sensitive.TYPES.items():
            row = self._row(lay, tr(names[0]), "sensitive", tooltip=tips.get(kind, ""), example=tr(_EXAMPLES.get(kind, "")), height=36)
            row.toggled.connect(lambda _on: self._change(
                hide_skip=[k for k, sw in self.hide_switches.items() if not sw.isChecked()]))
            self.hide_switches[kind] = row
        label = make_label(tr("Ocultar siempre estas palabras"))
        label.setFixedWidth(256)
        self.hide_words_edit = QLineEdit()
        self.hide_words_edit.setPlaceholderText(tr("Separadas por comas: tu nombre, tu calle, tu empresa…"))
        self.hide_words_edit.editingFinished.connect(self._words_edited)
        self._inset(lay, label, self.hide_words_edit, spacing=12, top=4, bottom=8)
        self.sw_hide_auto = self._row(lay, tr("Ocultarlos también al capturar"), "sensitive", "hide_auto",
                                      note=tr("(tarda unos segundos más y la original no se conserva)"))
        self.sw_hide_auto.setToolTip(tr("Se tapan antes de guardar y de copiar al portapapeles. No se aplica a los vídeos."))
        lay.addStretch(1)

    def _build_keys(self) -> None:
        lay = self._section()
        self.sw_hotkeys = self._row(lay, tr("Activar atajos globales"), "keys", "hotkeys_enabled")
        body = QHBoxLayout()
        body.setContentsMargins(INSET, 0, INSET, 0)
        body.setSpacing(28)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(0)
        self.hotkey_edits: dict[str, HotkeyEdit] = {}
        self._hotkey_rows: list[_HotkeyRow] = []
        for action in ("region", "freeform", "fullscreen", "window", "browser_page", "video", "color"):
            row = _HotkeyRow(action)
            row.pointed.connect(self._light)
            row.edit.changed.connect(lambda combo, a=action: self._hotkey_picked(a, combo))
            row.edit.message.connect(lambda text: self._say(text, passing=True))
            row.edit.capturing_changed.connect(lambda on, a=action: self._capturing(a, on))
            left.addWidget(row)
            self.hotkey_edits[action] = row.edit
            self._hotkey_rows.append(row)
        left.addStretch(1)
        self.keyboard = Keyboard()
        self.hotkey_note = make_label(tr(_KEYS_HELP), "note", wrap=True)
        self.hotkey_note.setMinimumHeight(60)
        self.hotkey_note.setAlignment(Qt.AlignmentFlag.AlignTop)
        right.setContentsMargins(0, 10, 0, 0)
        right.setSpacing(12)
        right.addWidget(self.keyboard)
        right.addWidget(self.hotkey_note)
        right.addStretch(1)
        body.addLayout(left, 1)
        body.addLayout(right)
        lay.addLayout(body)
        lay.addStretch(1)

    def _build_start(self) -> None:
        lay = self._section()
        self.sw_startup = self._row(lay, tr("Iniciar Easy Capture con Windows"), "tray")
        self.sw_startup.toggled.connect(self._startup_changed)
        row = QFrame()
        line = QHBoxLayout(row)
        line.setContentsMargins(INSET, 8, INSET, 8)
        line.addWidget(make_label(tr("Tema")), 1)
        self.theme_choice = Segmented([(tr(name), key) for key, name in theme.THEMES.items()], tip=tr("Tema de la aplicación"))
        self.theme_choice.currentIndexChanged.connect(self._theme_changed)
        line.addWidget(self.theme_choice)
        lay.addWidget(row)
        line = self._inset(lay, make_label(tr("Idioma")), top=8, bottom=8)
        line.addStretch(1)
        self.language_choice = Segmented([(name, code) for code, name in LANGUAGES.items()], tip=tr("Idioma de la aplicación"))
        self.language_choice.currentIndexChanged.connect(self._language_changed)
        line.addWidget(self.language_choice)
        lay.addStretch(1)

    # --- carga y guardado ---------------------------------------------------------------
    def load(self) -> None:
        """Enseña los ajustes en uso."""
        s: config.Settings = self.app.settings
        self._loading = True
        try:
            self.folder_edit.setText(s.output_dir)
            for row, value in ((self.sw_copy, s.copy_to_clipboard), (self.sw_sound, s.play_sound),
                               (self.sw_allmon, s.all_monitors), (self.sw_toast, s.show_toast),
                               (self.sw_cursor, s.include_cursor), (self.sw_adjust, s.region_adjust),
                               (self.sw_loupe, s.region_loupe), (self.sw_hotkeys, s.hotkeys_enabled),
                               (self.sw_hide_auto, s.hide_auto), (self.sw_startup, winapi.is_autostart_enabled())):
                row.setChecked(bool(value))
            for kind, row in self.hide_switches.items():
                row.setChecked(kind not in s.hide_skip)
            self.hide_words_edit.setText(", ".join(s.hide_words))
            self.hide_style.setCurrentIndex(max(0, self.hide_style.findData(s.hide_style)))
            self.theme_choice.setCurrentIndex(max(0, self.theme_choice.findData(s.theme)))
            self.language_choice.setCurrentIndex(max(0, self.language_choice.findData(language())))
            for action, edit in self.hotkey_edits.items():
                edit.set_combo(s.hotkeys.get(action, ""))
            self._style_changed()
        finally:
            self._loading = False
        self._hotkeys_state()

    def commit(self) -> None:
        """Lo que se esté escribiendo, al salir de los ajustes."""
        if self.folder_edit.isModified():
            self._folder_edited()
        if self.hide_words_edit.isModified():
            self._words_edited()

    def _change(self, **changes) -> None:
        if not self._loading:
            self.app.update_settings(**changes)
            if "hotkeys_enabled" in changes:
                self._hotkeys_state()

    # --- carpeta y palabras ----------------------------------------------------------------
    def _choose_folder(self) -> None:
        start = self.folder_edit.text().strip() or str(paths.default_output_dir())
        chosen = QFileDialog.getExistingDirectory(self, tr("Elegir carpeta de destino"), start)
        if chosen:
            self.folder_edit.setText(os.path.normpath(chosen))
            self._folder_edited()

    def _folder_edited(self) -> None:
        folder = self.folder_edit.text().strip() or str(paths.default_output_dir())
        self.folder_edit.setModified(False)
        note = ""
        if not os.path.isabs(folder):
            note = tr("Escribe la ruta completa, por ejemplo C:\\Capturas. De momento se sigue usando la carpeta anterior.")
        elif not os.path.isdir(folder):
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError:
                note = tr("No se puede crear esa carpeta. De momento se sigue usando la anterior.")
        set_prop(self.folder_edit, "invalid", "true" if note else "false")
        self.folder_note.setText(note)
        self.folder_note.setProperty("state", "error")
        repolish(self.folder_note)
        self.folder_note.setVisible(bool(note))
        if note:
            return
        self.folder_edit.setText(folder)
        if folder != self.app.settings.output_dir:
            self._change(output_dir=folder)

    def _words_edited(self) -> None:
        self.hide_words_edit.setModified(False)
        words = [w.strip() for w in self.hide_words_edit.text().split(",") if w.strip()]
        if words != self.app.settings.hide_words:
            self._change(hide_words=words)

    def _style_changed(self, *_args) -> None:
        style = self.hide_style.currentData()
        for row in self.hide_switches.values():
            row.pixelate = style == "pixelate"
            row.update()
        self._change(hide_style=style)

    # --- atajos ---------------------------------------------------------------------------------
    def _say(self, text: str, error: bool = True, passing: bool = False) -> None:
        """`passing`: solo vale mientras se elige un atajo."""
        self._passing = passing
        self.hotkey_note.setText(text)
        set_prop(self.hotkey_note, "state", "error" if error else "")

    def _light(self, action: str) -> None:
        if not any(edit.property("capturing") == "true" for edit in self.hotkey_edits.values()):
            self.keyboard.show_keys([e.combo() for e in self.hotkey_edits.values()],
                                    self.hotkey_edits[action].combo() if action else "")

    def _hotkeys_state(self) -> None:
        on = self.sw_hotkeys.isChecked()
        for row in self._hotkey_rows:
            row.setEnabled(on)
            row.edit.set_invalid(on and row.action in (getattr(self.app, "hotkey_failures", None) or {}))
        taken = [a for a in (getattr(self.app, "hotkey_failures", None) or {}) if a in self.hotkey_edits] if on else []
        if not on:
            self._say(tr("Los atajos están apagados. Puedes capturar desde esta ventana o desde el icono de la bandeja."), False)
        elif taken:
            self._say(tr("Otro programa ya usa los atajos en rojo. Elige otra combinación para poder usarlos."))
        else:
            self._say(tr(_KEYS_HELP), False)
        self._light("")

    def _capturing(self, action: str, on: bool) -> None:
        """Mientras se elige un atajo, los demás no deben lanzar capturas."""
        self.app.pause_hotkeys(on)
        if on:
            self._say(tr("Escuchando… Esc para dejarlo como estaba."), False, passing=True)
            self.keyboard.show_keys([e.combo() for e in self.hotkey_edits.values()], self.hotkey_edits[action].combo())
        else:
            if self._passing:
                self._say(tr(_KEYS_HELP), False)
            self._light("")

    def _hotkey_picked(self, action: str, combo: str) -> None:
        hotkeys = {a: e.combo() for a, e in self.hotkey_edits.items()}
        other = next((a for a, c in hotkeys.items() if a != action and c == combo), None)
        if other:
            self._say(tr("Ya lo usa «{action}». Prueba otra combinación.", action=tr(config.HOTKEY_LABELS.get(other, other))))
            return
        if combo == hotkeys[action]:
            return
        hotkeys[action] = combo
        if action in self.app.try_hotkeys(hotkeys):
            self._say(tr("{combo} ya lo usa otro programa. Prueba otra combinación.", combo=combo_text(combo)))
            return
        self.hotkey_edits[action]._combo = combo
        self.hotkey_edits[action].set_invalid(False)
        self._change(hotkeys=hotkeys)
        self._say(tr("Atajo cambiado."), False)

    # --- inicio y aspecto ----------------------------------------------------------------------------
    def _startup_changed(self, on: bool) -> None:
        if self._loading:
            return
        if not winapi.set_autostart(on, paths.startup_command()):
            self._loading = True
            self.sw_startup.setChecked(not on)
            self._loading = False
            dialogs.show_warning(self.window(), tr("Inicio con Windows"), tr("No se pudo cambiar el inicio automático con Windows."))

    def _theme_changed(self, *_args) -> None:
        self.explained.emit("theme", True)
        self._change(theme=self.theme_choice.currentData())

    def _language_changed(self, *_args) -> None:
        self._change(language=self.language_choice.currentData())
