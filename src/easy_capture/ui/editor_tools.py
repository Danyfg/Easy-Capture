"""Lo que rodea a la imagen en el editor: herramientas a la izquierda y opciones arriba."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

from .. import framing
from ..i18n import tr
from .motion import Glide, swap
from .theme import qcolor
from .widgets import ElidedLabel, Segmented, Swatch, make_button, make_label, set_icon, tip_html

# Paleta rápida del editor
SWATCHES: list[tuple[str, str]] = [
    ("#FF3B4E", "Rojo"),
    ("#FF9500", "Naranja"),
    ("#FFD60A", "Amarillo"),
    ("#34C759", "Verde"),
    ("#0A84FF", "Azul"),
    ("#AF52DE", "Morado"),
    ("#FFFFFF", "Blanco"),
    ("#111111", "Negro"),
]

# Grosor / tamaño: (etiqueta, multiplicador)
SIZES: list[tuple[str, float]] = [("Fino", 0.6), ("Medio", 1.0), ("Grueso", 1.7)]

# Relleno de rectángulos y círculos: "" (ninguno), "same", "soft" (deja ver lo de debajo) o un color
FILLS = (("", "Sin relleno"), ("same", "Del mismo color"), ("soft", "Del mismo color, transparente"),
         ("#FFFFFF", "Blanco"), ("#111111", "Negro"))
CROP_RATIOS = (("Libre", None), ("1:1", 1.0), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:9", 16 / 9), ("9:16", 9 / 16))

PANELS = ("frame", "picture")  # no dibujan: solo enseñan sus opciones
FILL_TYPES = ("rect", "ellipse")
COVER_TYPES = ("pixelate", "blur", "redact")  # ocultan lo que hay debajo
_SIZED = ("rect", "ellipse", "arrow", "line", "pen", "marker", "step", "text", "bubble", "textbox")
_COLORED = (*_SIZED, "redact")

# Herramienta: nombre y ayuda que se lee arriba al elegirla
TOOLS: dict[str | None, tuple[str, str]] = {
    None: ("Seleccionar", "Haz clic en una anotación para moverla o cambiarla. Con doble clic se corrige un texto."),
    "eraser": ("Borrador", "Haz clic o arrastra sobre lo que quieras quitar."),
    "arrow": ("Flecha", "Mayús: recta o en diagonal"),
    "rect": ("Rectángulo", "Mayús: cuadrado"),
    "ellipse": ("Elipse", "Mayús: círculo"),
    "line": ("Línea", "Mayús: recta o en diagonal"),
    "pen": ("Lápiz", ""),
    "marker": ("Marcador", "Mayús: recto"),
    "step": ("Numeración", "Cada clic pone el número siguiente."),
    "spot": ("Foco", "Arrastra sobre lo que quieras destacar; el resto se oscurece."),
    "text": ("Texto", "Haz clic donde quieras escribir."),
    "bubble": ("Bocadillo", "Arrastra para dibujarlo y escribe."),
    "textbox": ("Caja de texto", "Arrastra para dibujarla y escribe."),
    "pixelate": ("Pixelar", "Arrastra sobre lo que quieras ocultar."),
    "blur": ("Desenfocar", "Para contraseñas es mejor Tapar."),
    "redact": ("Tapar", "Lo más seguro para contraseñas."),
    "crop": ("Recortar", ""),
    "frame": ("Fondo", ""),
    "picture": ("Imagen", ""),
    "image": ("Imagen", "Tira de una esquina para cambiar su tamaño."),
}

# Filas de la izquierda. Un texto es un título; un botón es (atributo, herramienta, icono, tecla, aviso)
_RAIL = (
    (("btn_view", None, "cursor", "V", ""), ("btn_eraser", "eraser", "eraser", "E", "")),
    "Señalar",
    (("btn_arrow", "arrow", "arrow", "F", ""), ("btn_rect", "rect", "rect", "R", "")),
    (("btn_ellipse", "ellipse", "ellipse", "O", ""), ("btn_line", "line", "line", "I", "")),
    (("btn_pen", "pen", "pen", "L", ""), ("btn_marker", "marker", "marker", "M", "")),
    (("btn_step", "step", "step", "N", ""), ("btn_spot", "spot", "spot", "K", "")),
    "Escribir",
    (("btn_text", "text", "text", "T", ""),),
    (("btn_bubble", "bubble", "bubble", "B", ""), ("btn_textbox", "textbox", "textbox", "C", "")),
    "Ocultar",
    (("btn_pixelate", "pixelate", "pixelate", "P", ""), ("btn_blur", "blur", "blur", "D", "")),
    (("btn_redact", "redact", "redact", "S", ""),
     ("btn_hide", "", "shield", "", "Ocultar datos: busca correos, teléfonos, tarjetas… y los tapa. "
                                    "Qué se oculta se elige en Ajustes.")),
    "Encuadrar",
    (("btn_crop", "crop", "crop", "X", ""),),
    (("btn_frame", "frame", "frame", "", "Fondo, margen, esquinas redondeadas y sombra"),
     ("btn_picture", "picture", "image", "", "Girar, voltear o poner otra imagen encima")),
    "Leer",
    (("btn_ocr", "", "ocr", "", "Copiar texto: lee el texto de la imagen"),
     ("btn_qr", "", "qr", "", "Leer los códigos QR de la imagen")),
)
RAIL_WIDTH = 108


class ToolRail(QWidget):
    """Dos columnas de herramientas por grupos; el bloque amarillo se desliza hasta la elegida."""

    chosen = Signal(object)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("side")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(RAIL_WIDTH)
        self.buttons: dict[str, QPushButton] = {}  # por atributo
        self.tools: dict[str | None, QPushButton] = {}  # por herramienta
        self._rows: list = []
        self._glide = Glide(self)
        group = QButtonGroup(self)
        for row in _RAIL:
            if isinstance(row, str):
                self._rows.append(make_label(tr(row), "group", self))
                continue
            line = []
            for attr, tool, icon_name, key, tip in row:
                wide = len(row) == 1
                tip = tr(tip)
                name = tr(TOOLS[tool][0]) if tool != "" else tip.split(":")[0]
                btn = QPushButton(name if wide else "", self)
                btn.setObjectName("tool")
                btn.setProperty("wide", wide)
                btn.setToolTip(tip_html(tip or name, key))
                btn.setAccessibleName(name)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                set_icon(btn, icon_name, 18, checked="on_accent")
                if tool != "":
                    btn.setCheckable(True)
                    group.addButton(btn)
                    btn.clicked.connect(lambda _checked=False, t=tool: self.chosen.emit(t))
                    self.tools[tool] = btn
                self.buttons[attr] = btn
                line.append(btn)
            self._rows.append(line)
        self.setMinimumHeight(self._heights(0)[2])
        self.mark(None)

    def _heights(self, room: int) -> tuple[int, int, int]:
        """Alto de cada fila y de cada título (se estrechan si la ventana es baja) y del conjunto."""
        titles = sum(isinstance(row, QLabel) for row in self._rows)
        rows = len(self._rows) - titles
        for row, title in ((38, 26), (36, 24), (34, 22), (32, 20), (30, 18)):
            total = rows * row + titles * title + 8
            if total <= room:
                break
        return row, title, total

    def mark(self, tool: str | None) -> None:
        btn = self.tools.get(tool)
        if btn is not None:
            btn.setChecked(True)
            self._glide.to(QRectF(btn.geometry()), animate=self._glide.target.isValid())

    def resizeEvent(self, _event) -> None:  # noqa: N802
        row_h, title_h, _total = self._heights(self.height())
        y = 2
        for row in self._rows:
            if isinstance(row, QLabel):
                row.setGeometry(12, y + title_h - 18, RAIL_WIDTH - 14, 16)
                y += title_h
                continue
            for i, btn in enumerate(row):
                btn.setGeometry(10 + 44 * i, y, 44 if len(row) > 1 else 92, row_h)
            y += row_h
        checked = next((b for b in self.tools.values() if b.isChecked()), None)
        if checked is not None:
            self._glide.to(QRectF(checked.geometry()), animate=False)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("accent"))
        p.drawRoundedRect(self._glide.rect, 5, 5)
        p.end()


class SlideBar(QSlider):
    """Deslizador que salta a donde se pulsa."""

    def __init__(self, top: int, parent: QWidget | None = None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, top)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _follow(self, event) -> None:
        self.setValue(round(event.position().x() / max(1, self.width() - 1) * self.maximum()))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self._follow(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.isSliderDown():
            self._follow(event)

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self.setSliderDown(False)


def _tone_brush(background: str) -> QBrush:
    tones = framing.colors(background)
    if not tones:
        return QBrush(QColor("#AEB6B1"), Qt.BrushStyle.Dense4Pattern)
    if len(tones) == 1:
        return QBrush(QColor(tones[0]))
    gradient = QLinearGradient(0, 0, 1, 1)
    for i, tone in enumerate(tones):
        gradient.setColorAt(i / (len(tones) - 1), QColor(tone))
    return QBrush(gradient)


def _paint_size(p: QPainter, r: QRectF, index: int) -> None:
    """El grosor, dibujado."""
    height = (2.0, 4.0, 7.0)[index]
    line = QRectF(0, 0, 20, height)
    line.moveCenter(r.center())
    p.save()
    p.setBrush(p.pen().color())
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(line, min(3.0, height / 2), min(3.0, height / 2))
    p.restore()


class _Help(ElidedLabel):
    """Ayuda que, si no cabe entera, no se enseña."""

    def _fit(self) -> None:
        fits = self.fontMetrics().horizontalAdvance(self._full) <= self.width()
        QLabel.setText(self, self._full if fits else "")


class OptionsBar(QWidget):
    """Arriba: solo las opciones de la herramienta o de la anotación elegida."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("editorBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("ground", "panel")
        self.kind: str | None = ""
        self._selected = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        self.title = make_label("", "heading", self)
        lay.addWidget(self.title)

        self.colors, row = self._box(2)
        self.swatches = [(color, Swatch(tr(name), QBrush(QColor(color)), parent=self.colors)) for color, name in SWATCHES]
        self.custom = Swatch(tr("Otro color…"), parent=self.colors)
        for sw in (*(sw for _color, sw in self.swatches), self.custom):
            row.addWidget(sw)

        self.fills, row = self._box(2)
        self.fill_swatches = [
            (value, Swatch(tr("Relleno: {name}", name=tr(name)[0].lower() + tr(name)[1:]), QBrush(QColor("#FFFFFF" if not value.startswith("#") else value)),
                           round_=False, slash=not value, parent=self.fills)) for value, name in FILLS]
        self.custom_fill = Swatch(tr("Relleno de otro color…"), round_=False, parent=self.fills)
        for sw in (*(sw for _value, sw in self.fill_swatches), self.custom_fill):
            row.addWidget(sw)

        self.size = Segmented([(tr(name), wmul) for name, wmul in SIZES], self, draw=_paint_size, item_width=40, tip=tr("Grosor de las líneas y tamaño del texto"))
        lay.addWidget(self.size)
        self.cover = Segmented([(tr("Lo de dentro"), False), (tr("Lo de fuera"), True)], self, tip=tr("Qué lado de la zona se oculta"))
        lay.addWidget(self.cover)

        self.crop, row = self._box(10)
        self.ratio = Segmented([(tr(name), ratio) for name, ratio in CROP_RATIOS], self.crop, tip=tr("Proporción del recorte"))
        self.crop_label = make_label("", "figure", self.crop)
        self.crop_label.setMinimumWidth(104)
        self.crop_cancel = make_button(tr("Cancelar"), "flat", parent=self.crop, tip=tr("Cancelar el recorte"), key="Esc")
        self.crop_apply = make_button(tr("Aplicar recorte"), "tinted", "check", self.crop, key="Intro")
        for widget in (self.ratio, self.crop_label, self.crop_cancel, self.crop_apply):
            row.addWidget(widget)

        self.frame, row = self._box(8)
        tones = QHBoxLayout()
        tones.setSpacing(2)
        self.tones = {key: Swatch(tr(name), _tone_brush(key), round_=False, parent=self.frame)
                      for key, (name, _colors) in framing.BACKGROUNDS.items()}
        self.custom_tone = Swatch(tr("Otro color…"), round_=False, parent=self.frame)
        for sw in (*self.tones.values(), self.custom_tone):
            tones.addWidget(sw)
        row.addLayout(tones)
        self.sliders: dict[str, SlideBar] = {}
        for key, name, top in (("padding", tr("Margen"), framing.MAX_PADDING), ("radius", tr("Esquinas"), framing.MAX_RADIUS),
                               ("shadow", tr("Sombra"), 100)):
            slider = SlideBar(top, self.frame)
            slider.setMinimumWidth(36)
            slider.setMaximumWidth(110)
            slider.setAccessibleName(name)
            self.sliders[key] = slider
            pair = QHBoxLayout()
            pair.setSpacing(6)
            pair.addWidget(make_label(name, "note", self.frame))
            pair.addWidget(slider, 1)
            row.addLayout(pair, 1)
        self.frame_remove = make_button(tr("Quitar"), "flat", parent=self.frame, tip=tr("Quitar el fondo"))
        row.addWidget(self.frame_remove)
        row.addStretch(0)

        self.picture, row = self._box(0)
        self.turns: dict[str, QPushButton] = {}
        for how, icon_name, tip, key in (("left", "turn_left", tr("Girar a la izquierda"), "Ctrl + Mayús + R"),
                                         ("right", "turn_right", tr("Girar a la derecha"), "Ctrl + R"),
                                         ("horizontal", "flip", tr("Voltear en horizontal"), "Ctrl + H"),
                                         ("vertical", "flip_v", tr("Voltear en vertical"), "")):
            self.turns[how] = make_button("", "icon", icon_name, self.picture, tip=tip, key=key)
            row.addWidget(self.turns[how])
        row.addSpacing(10)
        self.insert = make_button(tr("Poner otra imagen encima…"), "flat", "plus", self.picture)
        self.paste = make_button(tr("Pegar imagen"), "flat", "copy", self.picture, key="Ctrl + V")
        row.addWidget(self.insert)
        row.addWidget(self.paste)

        self.arrange, row = self._box(2)
        self.duplicate = make_button("", "icon", "duplicate", self.arrange, tip=tr("Duplicar"), key="Ctrl + D")
        self.order = make_button("", "icon", "layers", self.arrange, tip=tr("Orden: delante o detrás de las demás"))
        self.remove = make_button("", "icon", "trash", self.arrange, tip=tr("Quitar anotación"), key="Supr")
        for btn in (self.duplicate, self.order, self.remove):
            row.addWidget(btn)
        self.help = _Help("note", self)
        lay.addWidget(self.help, 1)
        self._show("select", False)

    def _box(self, spacing: int) -> tuple[QWidget, QHBoxLayout]:
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(spacing)
        self.layout().addWidget(box)
        return box, row

    def show_for(self, kind: str | None, selected: bool) -> None:
        """`kind`: herramienta o tipo de la anotación. `selected`: hay una anotación elegida."""
        if (kind, selected) == (self.kind, self._selected):
            return
        if kind == self.kind:
            self._show(kind, selected)
        else:
            swap(self, lambda: self._show(kind, selected), 8)

    def _show(self, kind: str | None, selected: bool) -> None:
        self.kind, self._selected = kind, selected
        name, text = TOOLS.get(kind, TOOLS[None])
        self.title.setText(tr(name))
        for widget, on in (
            (self.colors, kind in _COLORED), (self.fills, kind in FILL_TYPES), (self.size, kind in _SIZED),
            (self.cover, kind in COVER_TYPES), (self.crop, kind == "crop"), (self.frame, kind == "frame"),
            (self.picture, kind == "picture"), (self.arrange, selected),
        ):
            widget.setVisible(on)
        self.help.setText("" if selected and kind != "image" else tr(text))
        self.help.setVisible(kind != "frame")  # los deslizadores aprovechan el sitio
        self.layout().activate()

    # --- lo elegido ------------------------------------------------------------
    @staticmethod
    def _mark(options, custom: Swatch, value: str) -> None:
        """Marca la muestra que coincide o, si ninguna, la de «otro color», que toma ese color."""
        found = False
        for option, sw in options:
            on = option.lower() == value.lower()
            sw.setChecked(on)
            found = found or on
        custom.set_brush(None if found else QBrush(QColor(value)))
        custom.setChecked(not found)

    def mark_color(self, color: str, fill: str) -> None:
        self._mark(self.swatches, self.custom, QColor(color).name())
        soft = QColor(color)
        soft.setAlphaF(0.4)
        for value, sw in self.fill_swatches:
            if value in ("same", "soft"):
                sw.set_brush(QBrush(QColor(color) if value == "same" else soft))
        self._mark(self.fill_swatches, self.custom_fill, fill)

    def mark_size(self, wmul: float) -> None:
        cur = min(range(len(SIZES)), key=lambda i: abs(SIZES[i][1] - wmul))
        self.size.blockSignals(True)
        self.size.setCurrentIndex(cur)
        self.size.blockSignals(False)

    def mark_cover(self, outside: bool) -> None:
        self.cover.blockSignals(True)
        self.cover.setCurrentIndex(int(outside))
        self.cover.blockSignals(False)

    def mark_frame(self, frame: dict) -> None:
        self._mark(self.tones.items(), self.custom_tone, frame["background"])
        for key, slider in self.sliders.items():
            slider.blockSignals(True)
            slider.setValue(int(frame[key]))
            slider.blockSignals(False)
