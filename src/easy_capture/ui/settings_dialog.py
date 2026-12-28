"""Diálogo de ajustes de Easy Capture."""
from __future__ import annotations

import os
from dataclasses import replace
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .. import config, paths, sensitive, winapi
from ..hotkeys import parse_hotkey
from . import dialogs
from .settings_widgets import HotkeyEdit
from .widgets import ComboBox, ToggleRow, make_button, make_label, repolish


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: config.Settings,
        hotkey_tester: Callable[[dict[str, str]], dict[str, str]] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Ajustes — Easy Capture")
        self.setModal(True)
        self._original = settings
        self._hotkey_tester = hotkey_tester
        self._startup_initial = winapi.is_autostart_enabled()
        self._result_settings: config.Settings | None = None
        self._build()
        self._load(settings)

    # --- construcción --------------------------------------------------------
    def _build(self) -> None:
        self.setMinimumWidth(700)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget(self)
        hl = QVBoxLayout(header)
        hl.setContentsMargins(26, 22, 26, 10)
        hl.setSpacing(2)
        t = make_label("Ajustes", "appTitle", header)
        t.setStyleSheet("font-size: 17pt;")
        hl.addWidget(t)
        subtitle = make_label(
            "Personaliza dónde se guardan las capturas y los atajos de teclado.",
            "appSubtitle", header, wrap=True,
        )
        hl.addWidget(subtitle)
        outer.addWidget(header)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("dialogBody")
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(26, 10, 26, 12)
        self.body_layout.setSpacing(14)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self._build_capture_group()
        self._build_sensitive_group()
        self._build_hotkeys_group()
        self._build_startup_group()
        self.body_layout.addStretch(1)

        footer = QWidget(self)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(26, 10, 26, 20)
        fl.setSpacing(10)
        fl.addStretch(1)
        cancel = make_button("Cancelar", "ghostBtn")
        cancel.clicked.connect(self.reject)
        save = make_button("Guardar cambios", "primaryBtnSmall")
        save.clicked.connect(self._on_save)
        save.setDefault(True)
        fl.addWidget(cancel)
        fl.addWidget(save)
        outer.addWidget(footer)

        avail = self.screen().availableGeometry() if self.screen() is not None else None
        height = 780 if avail is None else min(800, avail.height() - 70)
        self.resize(740, max(520, height))

    def _group(self, title: str, desc: str = "") -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("settingsGroup")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(make_label(title, "groupTitle"))
        if desc:
            d = make_label(desc, "groupDesc")
            d.setWordWrap(True)
            lay.addWidget(d)
        self.body_layout.addWidget(frame)
        return frame, lay

    @staticmethod
    def _separator() -> QFrame:
        sep = QFrame()
        sep.setObjectName("settingsSeparator")
        sep.setFixedHeight(1)
        return sep

    def _build_capture_group(self) -> None:
        frame, lay = self._group("Captura", "Dónde y cómo se guardan tus capturas.")
        lay.addWidget(make_label("Carpeta de destino", "fieldLabel"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText(str(paths.default_output_dir()))
        row.addWidget(self.folder_edit, 1)
        browse = make_button("Examinar…", "secondaryBtn", "folder", "#C9D2E6", 16)
        browse.clicked.connect(self._choose_folder)
        row.addWidget(browse)
        lay.addLayout(row)
        self.folder_note = make_label("", "groupDesc")
        self.folder_note.setWordWrap(True)
        lay.addWidget(self.folder_note)
        self.folder_edit.textChanged.connect(self._update_folder_note)

        lay.addWidget(self._separator())
        grid = QGridLayout()
        grid.setHorizontalSpacing(26)
        grid.setVerticalSpacing(10)
        self.sw_copy = ToggleRow("Copiar al portapapeles", True)
        self.sw_copy.setToolTip("Cada captura se copia automáticamente para pegarla con Ctrl+V.")
        self.sw_sound = ToggleRow("Reproducir sonido", True)
        self.sw_allmon = ToggleRow("Capturar todos los monitores", True)
        self.sw_allmon.setToolTip("Si está desactivado, «Pantalla completa» captura solo el monitor donde está el cursor.")
        self.sw_toast = ToggleRow("Mostrar notificación", True)
        grid.addWidget(self.sw_copy, 0, 0)
        grid.addWidget(self.sw_sound, 0, 1)
        grid.addWidget(self.sw_allmon, 1, 0)
        grid.addWidget(self.sw_toast, 1, 1)
        self.sw_cursor = ToggleRow("Incluir el puntero del ratón", False)
        self.sw_cursor.setToolTip("En pantalla completa, región, forma libre y ventana activa. "
                                  "En los vídeos sale siempre y en las capturas con scroll, nunca.")
        self.sw_adjust = ToggleRow("Ajustar la región antes de guardar", True)
        self.sw_adjust.setToolTip("Permite moverla, cambiar su tamaño y elegir entre copiar, guardar o editar. "
                                  "Si está desactivado, se captura al soltar el ratón.")
        self.sw_loupe = ToggleRow("Lupa al elegir la región", True)
        grid.addWidget(self.sw_cursor, 2, 0)
        grid.addWidget(self.sw_adjust, 2, 1)
        grid.addWidget(self.sw_loupe, 3, 0)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

    def _build_sensitive_group(self) -> None:
        _frame, lay = self._group(
            "Ocultar datos sensibles",
            "Se usa con el botón «Ocultar datos» del editor. Todo se analiza en tu equipo, sin internet. "
            "Puede escaparse algún dato: revisa la imagen antes de compartirla.",
        )
        self.sw_hide_auto = ToggleRow("Ocultarlos también al capturar", False)
        self.sw_hide_auto.setToolTip("Se tapan antes de guardar y de copiar al portapapeles.")
        lay.addWidget(self.sw_hide_auto)
        self.hide_auto_note = make_label(
            "Cada captura tardará unos segundos más y se guardará ya tapada: no se conserva la original. "
            "No se aplica a los vídeos.", "groupDesc", wrap=True)
        self.sw_hide_auto.toggled.connect(self.hide_auto_note.setVisible)
        self.hide_auto_note.hide()
        lay.addWidget(self.hide_auto_note)
        lay.addWidget(self._separator())
        grid = QGridLayout()
        grid.setHorizontalSpacing(26)
        grid.setVerticalSpacing(10)
        self.hide_switches: dict[str, ToggleRow] = {}
        for i, (kind, names) in enumerate(sensitive.TYPES.items()):
            self.hide_switches[kind] = ToggleRow(names[0], True)
            grid.addWidget(self.hide_switches[kind], i // 2, i % 2)
        for kind in ("name", "address", "birth"):
            self.hide_switches[kind].setToolTip("Se reconocen por su etiqueta: «Nombre», «Dirección», «Fecha de nacimiento»…")
        self.hide_switches["secret"].setToolTip("Lo que va detrás de «Contraseña:», «Clave:», «Token:»… y claves de API.")
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        lay.addWidget(make_label("Palabras o nombres que ocultar siempre", "fieldLabel"))
        self.hide_words_edit = QLineEdit()
        self.hide_words_edit.setPlaceholderText("Separados por comas: tu nombre, tu calle, tu empresa…")
        lay.addWidget(self.hide_words_edit)
        row = QHBoxLayout()
        row.addWidget(make_label("Cómo ocultarlos", "fieldLabel"), 1)
        self.hide_style_combo = ComboBox()
        for style, name in sensitive.STYLES.items():
            self.hide_style_combo.addItem(name, style)
        self.hide_style_combo.setFixedWidth(260)
        row.addWidget(self.hide_style_combo)
        lay.addLayout(row)

    def _build_hotkeys_group(self) -> None:
        frame, lay = self._group(
            "Atajos de teclado globales",
            "Funcionan desde cualquier aplicación. Haz clic en un atajo y pulsa la nueva combinación "
            "(debe incluir Ctrl, Alt o Win).",
        )
        self.sw_hotkeys = ToggleRow("Activar atajos globales", True)
        self.sw_hotkeys.toggled.connect(self._hotkeys_enabled_changed)
        lay.addWidget(self.sw_hotkeys)
        lay.addWidget(self._separator())
        self.hotkey_edits: dict[str, HotkeyEdit] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        order = ("browser_page", "region", "freeform", "fullscreen", "window", "video", "color")
        for i, action in enumerate(order):
            lbl = make_label(config.HOTKEY_LABELS.get(action, action), "fieldLabel")
            edit = HotkeyEdit("")
            edit.changed.connect(self._hotkey_changed)
            edit.setMinimumWidth(230)
            edit.setMaximumWidth(260)
            edit.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            grid.addWidget(lbl, i, 0)
            grid.addWidget(edit, i, 1, Qt.AlignmentFlag.AlignRight)
            self.hotkey_edits[action] = edit
        grid.setColumnStretch(0, 1)
        lay.addLayout(grid)
        self.hotkey_note = make_label("", "groupDesc")
        self.hotkey_note.setWordWrap(True)
        self.hotkey_note.hide()
        lay.addWidget(self.hotkey_note)

    def _build_startup_group(self) -> None:
        frame, lay = self._group("Inicio")
        self.sw_startup = ToggleRow("Iniciar Easy Capture con Windows", False)
        lay.addWidget(self.sw_startup)
        note = make_label("Se inicia minimizado en la bandeja del sistema, lista para capturar con los atajos.", "groupDesc")
        note.setWordWrap(True)
        lay.addWidget(note)

    # --- carga / guardado ----------------------------------------------------
    def _load(self, s: config.Settings) -> None:
        self.folder_edit.setText(s.output_dir)
        self.sw_copy.setChecked(s.copy_to_clipboard)
        self.sw_sound.setChecked(s.play_sound)
        self.sw_allmon.setChecked(s.all_monitors)
        self.sw_toast.setChecked(s.show_toast)
        self.sw_cursor.setChecked(s.include_cursor)
        self.sw_adjust.setChecked(s.region_adjust)
        self.sw_loupe.setChecked(s.region_loupe)
        self.sw_hotkeys.setChecked(s.hotkeys_enabled)
        self.sw_hide_auto.setChecked(s.hide_auto)
        for kind, switch in self.hide_switches.items():
            switch.setChecked(kind not in s.hide_skip)
        self.hide_words_edit.setText(", ".join(s.hide_words))
        self.hide_style_combo.setCurrentIndex(max(0, self.hide_style_combo.findData(s.hide_style)))
        for action, edit in self.hotkey_edits.items():
            edit.set_combo(s.hotkeys.get(action, ""))
        self._hotkeys_enabled_changed(s.hotkeys_enabled)

        self.sw_startup.setChecked(self._startup_initial)
        self._update_folder_note(self.folder_edit.text())

    def _update_folder_note(self, text: str) -> None:
        p = text.strip()
        if not p:
            self.folder_note.setText("Vacío: se usará la carpeta predeterminada (Imágenes\\Easy Capture).")
        elif not os.path.isdir(p):
            self.folder_note.setText("La carpeta aún no existe; se creará automáticamente al guardar la primera captura.")
        else:
            self.folder_note.setText("")

    def _choose_folder(self) -> None:
        start = self.folder_edit.text().strip() or str(paths.default_output_dir())
        chosen = QFileDialog.getExistingDirectory(self, "Elegir carpeta de destino", start)
        if chosen:
            self.folder_edit.setText(chosen)

    def _hotkeys_enabled_changed(self, enabled: bool) -> None:
        for edit in self.hotkey_edits.values():
            edit.setEnabled(enabled)
        if not enabled:
            self.hotkey_note.setText("Los atajos globales están desactivados; podrás capturar desde la ventana principal, la bandeja del sistema o el menú contextual.")
            self.hotkey_note.show()
        else:
            self.hotkey_note.hide()
        repolish(self.hotkey_note)

    def _hotkey_changed(self, _combo: str) -> None:
        self.hotkey_note.hide()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        try:
            winapi.set_dark_titlebar(int(self.winId()))
        except Exception:
            pass

    def _on_save(self) -> None:
        folder = self.folder_edit.text().strip() or str(paths.default_output_dir())
        hotkeys = {action: edit.combo() for action, edit in self.hotkey_edits.items()}
        enabled = self.sw_hotkeys.isChecked()
        if enabled:
            # duplicados
            dups = [a for a in hotkeys if list(hotkeys.values()).count(hotkeys[a]) > 1]
            bad = [a for a, c in hotkeys.items() if parse_hotkey(c) is None]
            for action, edit in self.hotkey_edits.items():
                edit.set_invalid(action in dups or action in bad)
            if dups:
                dialogs.show_warning(self, "Atajos duplicados", "Dos acciones no pueden usar el mismo atajo. Cambia los atajos marcados en rojo.")
                return
            if bad:
                dialogs.show_warning(self, "Atajo no válido", "Alguno de los atajos marcados en rojo no es válido. Debe incluir Ctrl, Alt o Win y una tecla.")
                return
            if self._hotkey_tester is not None:
                failures = self._hotkey_tester(hotkeys)
                if failures:
                    for action, edit in self.hotkey_edits.items():
                        edit.set_invalid(action in failures)
                    names = "\n".join(f"  • {config.HOTKEY_LABELS.get(a, a)}: {c}" for a, c in failures.items())
                    dialogs.show_warning(
                        self,
                        "Atajo no disponible",
                        "Otra aplicación ya está usando estos atajos:\n\n" + names + "\n\nElige otra combinación o desactiva los atajos.",
                    )
                    return

        startup_changed = self.sw_startup.isChecked() != self._startup_initial
        startup_error = ""
        if startup_changed:
            ok = winapi.set_autostart(self.sw_startup.isChecked(), paths.startup_command())
            if not ok:
                startup_error = "No se pudo cambiar el inicio automático con Windows."

        self._result_settings = replace(
            self._original,
            output_dir=folder,
            copy_to_clipboard=self.sw_copy.isChecked(),
            play_sound=self.sw_sound.isChecked(),
            all_monitors=self.sw_allmon.isChecked(),
            show_toast=self.sw_toast.isChecked(),
            include_cursor=self.sw_cursor.isChecked(),
            region_adjust=self.sw_adjust.isChecked(),
            region_loupe=self.sw_loupe.isChecked(),
            hide_auto=self.sw_hide_auto.isChecked(),
            hide_skip=[kind for kind, switch in self.hide_switches.items() if not switch.isChecked()],
            hide_words=[w.strip() for w in self.hide_words_edit.text().split(",") if w.strip()],
            hide_style=self.hide_style_combo.currentData(),
            hotkeys_enabled=enabled,
            hotkeys=hotkeys,
        )
        self._startup_error = startup_error
        self.accept()

    def result_settings(self) -> config.Settings | None:
        return self._result_settings

    def startup_error(self) -> str:
        return getattr(self, "_startup_error", "")
