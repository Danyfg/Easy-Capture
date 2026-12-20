"""Visor y editor de capturas: anotaciones (rectángulo, círculo, flecha, lápiz,
texto, bocadillo y caja de texto) con selección de color y grosor."""
from __future__ import annotations

import math
import os

from PIL import Image
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QButtonGroup, QColorDialog, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from PySide6.QtWidgets import QSizePolicy

from .. import capture_service, winapi
from . import icons
from .theme import COLORS, preferred_font
from .widgets import make_button, make_label, set_prop

ANNOT_COLOR = "#FF3B4E"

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

TEXT_TYPES = ("text", "bubble", "textbox")
BOX_TYPES = ("bubble", "textbox")
TEXT_FONT_FAMILY = "Segoe UI"

# Último estilo elegido (se recuerda entre ventanas del editor mientras la app está abierta)
_last_style: dict = {"color": ANNOT_COLOR, "wmul": 1.0}


# --- utilidades de imagen ---------------------------------------------------
def load_qimage(path: str) -> QImage:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    img = reader.read()
    if img.isNull():
        raise OSError(f"No se pudo leer la imagen: {path}")
    return img.convertToFormat(QImage.Format.Format_RGB888)


def qimage_to_pil(qimg: QImage) -> Image.Image:
    q = qimg.convertToFormat(QImage.Format.Format_RGB888)
    w, h = q.width(), q.height()
    buf = bytes(q.constBits())
    return Image.frombuffer("RGB", (w, h), buf, "raw", "RGB", q.bytesPerLine(), 1).copy()


def line_width_for(image_size: QSize) -> float:
    return max(3.0, min(10.0, min(image_size.width(), image_size.height()) * 0.004))


def font_px_for(image_size: QSize, wmul: float = 1.0) -> float:
    """Tamaño de letra (en píxeles de la imagen) según el tamaño de la captura."""
    base = max(16.0, min(44.0, min(image_size.width(), image_size.height()) * 0.03))
    return base * (0.5 + 0.5 * wmul)


def text_font(px: float) -> QFont:
    f = QFont(TEXT_FONT_FAMILY)
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(QFont.Weight.DemiBold)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def contrast_color(color: QColor) -> QColor:
    lum = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    return QColor("#111111") if lum > 150 else QColor("#FFFFFF")


_BOX_TEXT_FLAGS = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap)


def box_geometry(ann: dict) -> tuple[QRectF, QRectF]:
    """Rectángulo exterior e interior (zona de texto) de un bocadillo o caja de texto.

    Si el texto no cabe, la caja crece hacia abajo."""
    size = float(ann.get("size", 20.0))
    pad = size * 0.5
    r = QRectF(QPointF(ann["x1"], ann["y1"]), QPointF(ann["x2"], ann["y2"])).normalized()
    if r.width() < size * 3:
        r.setWidth(size * 3)
    if r.height() < size + 2 * pad:
        r.setHeight(size + 2 * pad)
    inner = r.adjusted(pad, pad, -pad, -pad)
    text = ann.get("text") or ""
    if text:
        fm = QFontMetricsF(text_font(size))
        need = fm.boundingRect(QRectF(0, 0, inner.width(), 1e7), _BOX_TEXT_FLAGS, text).height()
        if need > inner.height():
            extra = need - inner.height()
            r.setBottom(r.bottom() + extra)
            inner.setBottom(inner.bottom() + extra)
    return r, inner


def bubble_path(r: QRectF, size: float) -> QPainterPath:
    """Bocadillo: rectángulo redondeado con una cola hacia abajo a la izquierda
    (un único contorno, sin uniones)."""
    rad = max(0.5, min(size * 0.9, r.height() / 2.0, r.width() / 2.0))
    left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
    bw = r.width()
    tail_h = max(size * 1.3, min(r.height() * 0.5, size * 3.0))
    x0 = left + max(rad, bw * 0.16)
    x1 = max(x0 + 1.0, min(x0 + max(size * 1.1, bw * 0.14), right - rad))
    tip = QPointF(left + max(size * 0.2, bw * 0.06), bottom + tail_h)
    d = 2.0 * rad
    path = QPainterPath(QPointF(left + rad, top))
    path.lineTo(right - rad, top)
    path.arcTo(QRectF(right - d, top, d, d), 90, -90)
    path.lineTo(right, bottom - rad)
    path.arcTo(QRectF(right - d, bottom - d, d, d), 0, -90)
    path.lineTo(x1, bottom)
    path.lineTo(tip)
    path.lineTo(x0, bottom)
    path.lineTo(left + rad, bottom)
    path.arcTo(QRectF(left, bottom - d, d, d), 270, -90)
    path.lineTo(left, top + rad)
    path.arcTo(QRectF(left, top, d, d), 180, -90)
    path.closeSubpath()
    return path


def _text_lines_path(font: QFont, x: float, y: float, text: str) -> QPainterPath:
    fm = QFontMetricsF(font)
    path = QPainterPath()
    for i, line in enumerate(text.split("\n")):
        path.addText(QPointF(x, y + fm.ascent() + i * fm.lineSpacing()), font, line)
    return path


def free_text_rect(ann: dict) -> QRectF:
    font = text_font(float(ann.get("size", 20.0)))
    fm = QFontMetricsF(font)
    lines = (ann.get("text") or " ").split("\n")
    w = max(fm.horizontalAdvance(line) for line in lines)
    return QRectF(ann["x"], ann["y"], max(w, fm.averageCharWidth()), fm.lineSpacing() * len(lines))


def paint_annotation(p: QPainter, ann: dict, scale: float, line_w: float) -> None:
    """Pinta una anotación en coordenadas de imagen (el painter ya está escalado)."""
    color = QColor(ann.get("color", ANNOT_COLOR))
    wmul = float(ann.get("wmul", 1.0))
    w = max(line_w * wmul, 2.0 / max(scale, 0.01))
    kind = ann.get("type")
    editing = bool(ann.get("_editing"))
    if kind in ("rect", "ellipse"):
        pen = QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = QRectF(QPointF(ann["x1"], ann["y1"]), QPointF(ann["x2"], ann["y2"])).normalized()
        if kind == "rect":
            p.drawRect(r)
        else:
            p.drawEllipse(r)
    elif kind == "arrow":
        x1, y1, x2, y2 = ann["x1"], ann["y1"], ann["x2"], ann["y2"]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return
        ang = math.atan2(dy, dx)
        head = min(max(w * 4.2, 9.0 / max(scale, 0.01)), length * 0.55)
        bx, by = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
        pen = QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(x1, y1), QPointF(bx, by))
        perp = ang + math.pi / 2.0
        half = head * 0.48
        tip = QPointF(x2, y2)
        left = QPointF(bx + half * math.cos(perp), by + half * math.sin(perp))
        right = QPointF(bx - half * math.cos(perp), by - half * math.sin(perp))
        p.setPen(QPen(color, w * 0.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(color)
        path = QPainterPath(tip)
        path.lineTo(left)
        path.lineTo(right)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "pen":
        pts = ann.get("points") or []
        if not pts:
            return
        pen = QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if len(pts) == 1:
            p.setBrush(color)
            p.drawEllipse(QPointF(pts[0][0], pts[0][1]), w / 2.0, w / 2.0)
            return
        path = QPainterPath()
        path.moveTo(pts[0][0], pts[0][1])
        for x, y in pts[1:]:
            path.lineTo(x, y)
        p.drawPath(path)
    elif kind == "text":
        text = ann.get("text") or ""
        if editing or not text:
            return
        size = float(ann.get("size", 20.0))
        path = _text_lines_path(text_font(size), ann["x"], ann["y"], text)
        halo = QPen(contrast_color(color), max(size * 0.16, 1.0), Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.strokePath(path, halo)
        p.fillPath(path, color)
    elif kind in BOX_TYPES:
        size = float(ann.get("size", 20.0))
        r, inner = box_geometry(ann)
        if kind == "bubble":
            border_w = max(w * 0.8, 1.5 / max(scale, 0.01))
            p.setPen(QPen(color, border_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(QColor("#FFFFFF"))
            p.drawPath(bubble_path(r, size))
            text_color = QColor("#1B1B1F")
        else:
            rad = min(size * 0.35, r.height() / 2.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(r, rad, rad)
            text_color = contrast_color(color)
        text = ann.get("text") or ""
        if text and not editing:
            p.setFont(text_font(size))
            p.setPen(text_color)
            p.drawText(inner, _BOX_TEXT_FLAGS, text)


def text_color_for(ann: dict) -> QColor:
    """Color del texto de una anotación (para el editor de texto en línea)."""
    color = QColor(ann.get("color", ANNOT_COLOR))
    kind = ann.get("type")
    if kind == "bubble":
        return QColor("#1B1B1F")
    if kind == "textbox":
        return contrast_color(color)
    return color


def render_flat(image: QImage, annotations: list[dict]) -> QImage:
    """Imagen final con las anotaciones «quemadas»."""
    out = QImage(image.size(), QImage.Format.Format_RGB888)
    out.fill(QColor("#FFFFFF"))
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.drawImage(0, 0, image)
    lw = line_width_for(image.size())
    for ann in annotations:
        paint_annotation(p, ann, 1.0, lw)
    p.end()
    return out


# --- editor de texto en línea ------------------------------------------------
class InlineTextEdit(QPlainTextEdit):
    """Campo de texto que aparece sobre el lienzo al escribir una anotación.

    Esc o Ctrl+Intro terminan la edición; también al perder el foco."""

    finished = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContentsMargins(0, 0, 0, 0)
        self.setViewportMargins(0, 0, 0, 0)
        self.document().setDocumentMargin(0)
        self.setTabChangesFocus(True)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Escape:
            event.accept()
            self.finished.emit()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            event.accept()
            self.finished.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        # Abrir un menú o cambiar de ventana no termina la edición
        if event.reason() not in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
            self.finished.emit()


# --- lienzo -----------------------------------------------------------------
class EditorCanvas(QWidget):
    changed = Signal()

    def __init__(self, image: QImage, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("editorCanvas")
        self.image = image
        self.annotations: list[dict] = []
        self.tool: str | None = None
        self.color: str = _last_style["color"]
        self.wmul: float = _last_style["wmul"]
        self.scale = 1.0
        self.offset = QPointF(0, 0)
        self._origin: tuple[float, float] | None = None
        self._draft: dict | None = None
        self._editor: InlineTextEdit | None = None
        self._editing_ann: dict | None = None
        self.setMouseTracking(True)

    def set_view(self, scale: float, offset: QPointF) -> None:
        self.scale = max(0.001, scale)
        self.offset = QPointF(offset)
        self._place_editor()
        self.update()

    def set_tool(self, tool: str | None) -> None:
        self.finish_text()
        self.tool = tool
        if tool == "text":
            self.setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor if tool else Qt.CursorShape.ArrowCursor)

    def set_style(self, color: str | None = None, wmul: float | None = None) -> None:
        if color is not None:
            self.color = color
            _last_style["color"] = color
        if wmul is not None:
            self.wmul = float(wmul)
            _last_style["wmul"] = float(wmul)
        # Si se está escribiendo, el cambio se aplica a ese texto
        ann = self._editing_ann
        if ann is not None:
            ann["color"] = self.color
            ann["wmul"] = self.wmul
            ann["size"] = font_px_for(self.image.size(), self.wmul)
            self._style_editor()
            self._place_editor()
            self.update()

    def can_undo(self) -> bool:
        return bool(self.annotations)

    def undo(self) -> None:
        if self._editor is not None:
            self._cancel_text()
            return
        if self.annotations:
            self.annotations.pop()
            self.changed.emit()
            self.update()

    def is_editing_text(self) -> bool:
        return self._editor is not None

    def _to_image(self, pos: QPointF) -> tuple[float, float]:
        x = (pos.x() - self.offset.x()) / self.scale
        y = (pos.y() - self.offset.y()) / self.scale
        x = max(0.0, min(float(self.image.width()), x))
        y = max(0.0, min(float(self.image.height()), y))
        return x, y

    def _new_ann(self, kind: str, **fields) -> dict:
        ann = {"type": kind, "color": self.color, "wmul": self.wmul}
        if kind in TEXT_TYPES:
            ann["size"] = font_px_for(self.image.size(), self.wmul)
            ann["text"] = ""
        ann.update(fields)
        return ann

    # --- texto -----------------------------------------------------------------
    def _start_text(self, ann: dict) -> None:
        self.finish_text()
        ann["_editing"] = True
        self._editing_ann = ann
        ed = InlineTextEdit(self)
        ed.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.NoWrap if ann["type"] == "text" else QPlainTextEdit.LineWrapMode.WidgetWidth
        )
        ed.setPlainText(ann.get("text") or "")
        ed.textChanged.connect(self._editor_text_changed)
        ed.finished.connect(self.finish_text)
        self._editor = ed
        self._style_editor()
        self._place_editor()
        ed.show()
        ed.setFocus(Qt.FocusReason.OtherFocusReason)
        self.update()

    def _style_editor(self) -> None:
        ed, ann = self._editor, self._editing_ann
        if ed is None or ann is None:
            return
        tc = text_color_for(ann)
        sel_bg = "rgba(10,132,255,110)"
        px = max(1, int(round(float(ann.get("size", 20.0)) * self.scale)))
        # La hoja de estilos global define la fuente: hay que fijarla aquí también
        qss = (
            "QPlainTextEdit { background: transparent; border: none; padding: 0px; margin: 0px;"
            f" font-family: '{TEXT_FONT_FAMILY}'; font-size: {px}px; font-weight: 600;"
            f" color: {tc.name()}; selection-background-color: {sel_bg}; selection-color: {tc.name()}; }}"
        )
        if ed.styleSheet() != qss:
            ed.setStyleSheet(qss)

    def _editor_text_changed(self) -> None:
        if self._editor is None or self._editing_ann is None:
            return
        self._editing_ann["text"] = self._editor.toPlainText()
        self._place_editor()
        self.update()

    def _place_editor(self) -> None:
        ed, ann = self._editor, self._editing_ann
        if ed is None or ann is None:
            return
        s = self.scale
        size = float(ann.get("size", 20.0))
        self._style_editor()
        font = text_font(size * s)
        ed.setFont(font)
        fm = QFontMetricsF(font)
        if ann["type"] == "text":
            lines = (ed.toPlainText() or "").split("\n")
            w = max(fm.horizontalAdvance(line) for line in lines) + fm.averageCharWidth() * 3
            h = fm.lineSpacing() * len(lines) + 4
            x = self.offset.x() + ann["x"] * s
            y = self.offset.y() + ann["y"] * s
        else:
            _r, inner = box_geometry(ann)
            x = self.offset.x() + inner.left() * s
            y = self.offset.y() + inner.top() * s
            w = inner.width() * s
            h = inner.height() * s + fm.lineSpacing()
        ed.setGeometry(int(round(x)), int(round(y)), max(8, int(math.ceil(w)) + 2), max(8, int(math.ceil(h)) + 2))

    def finish_text(self) -> None:
        """Confirma el texto que se está escribiendo (si lo hay)."""
        ed, ann = self._editor, self._editing_ann
        if ed is None or ann is None:
            return
        self._editor = None
        self._editing_ann = None
        text = ed.toPlainText().rstrip()
        ann.pop("_editing", None)
        ed.hide()
        ed.deleteLater()
        if text.strip():
            ann["text"] = text
            self.annotations.append(ann)
            self.changed.emit()
        self.update()

    def _cancel_text(self) -> None:
        ed = self._editor
        if ed is None:
            return
        self._editor = None
        self._editing_ann = None
        ed.hide()
        ed.deleteLater()
        self.update()

    # --- eventos -------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self.tool:
            return
        if self._editor is not None:
            # Un clic fuera del texto termina la edición
            self.finish_text()
            return
        x, y = self._to_image(event.position())
        self._origin = (x, y)
        if self.tool == "pen":
            self._draft = self._new_ann("pen", points=[(x, y)])
        elif self.tool == "text":
            self._origin = None
            size = font_px_for(self.image.size(), self.wmul)
            self._start_text(self._new_ann("text", x=x, y=max(0.0, y - size * 0.6)))
            return
        else:
            self._draft = self._new_ann(self.tool, x1=x, y1=y, x2=x, y2=y)
        self.update()

    def _apply_drag(self, draft: dict, x: float, y: float, mods) -> None:
        if draft["type"] in ("rect", "ellipse", "textbox", "bubble") and (mods & Qt.KeyboardModifier.ShiftModifier):
            dx, dy = x - draft["x1"], y - draft["y1"]
            d = max(abs(dx), abs(dy))
            x = draft["x1"] + math.copysign(d, dx or 1.0)
            y = draft["y1"] + math.copysign(d, dy or 1.0)
        draft["x2"] = x
        draft["y2"] = y

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._draft is None:
            return
        x, y = self._to_image(event.position())
        if self._draft["type"] == "pen":
            pts = self._draft["points"]
            px, py = pts[-1]
            if math.hypot(x - px, y - py) * self.scale >= 2.0:
                pts.append((x, y))
        else:
            self._apply_drag(self._draft, x, y, event.modifiers())
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._draft is None:
            return
        draft = self._draft
        self._draft = None
        self._origin = None
        x, y = self._to_image(event.position())
        keep = False
        kind = draft["type"]
        if kind == "pen":
            pts = draft["points"]
            px, py = pts[-1]
            if math.hypot(x - px, y - py) * self.scale >= 2.0:
                pts.append((x, y))
            keep = True
        elif kind in BOX_TYPES:
            self._apply_drag(draft, x, y, event.modifiers())
            w = abs(draft["x2"] - draft["x1"]) * self.scale
            h = abs(draft["y2"] - draft["y1"]) * self.scale
            if w < 20 or h < 14:
                # Clic sin arrastrar: caja de tamaño predeterminado
                size = float(draft["size"])
                draft["x2"] = min(float(self.image.width()), draft["x1"] + size * 9)
                draft["y2"] = min(float(self.image.height()), draft["y1"] + size * 2.4)
                if draft["x2"] - draft["x1"] < size * 3:
                    draft["x1"] = max(0.0, draft["x2"] - size * 9)
                if draft["y2"] - draft["y1"] < size * 2:
                    draft["y1"] = max(0.0, draft["y2"] - size * 2.4)
            self._start_text(draft)
            return
        else:
            self._apply_drag(draft, x, y, event.modifiers())
            w = abs(draft["x2"] - draft["x1"]) * self.scale
            h = abs(draft["y2"] - draft["y1"]) * self.scale
            dist = math.hypot(draft["x2"] - draft["x1"], draft["y2"] - draft["y1"]) * self.scale
            keep = (w >= 5 and h >= 5) if kind in ("rect", "ellipse") else (dist >= 8)
        if keep:
            self.annotations.append(draft)
            self.changed.emit()
        self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and self._draft is not None:
            self._draft = None
            self.update()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0A0D14"))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        target = QRectF(self.offset.x(), self.offset.y(), self.image.width() * self.scale, self.image.height() * self.scale)
        p.drawImage(target, self.image)
        # borde sutil alrededor de la imagen
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(target.adjusted(0.5, 0.5, -0.5, -0.5))
        lw = line_width_for(self.image.size())
        p.save()
        p.translate(self.offset)
        p.scale(self.scale, self.scale)
        for ann in self.annotations:
            paint_annotation(p, ann, self.scale, lw)
        if self._draft is not None:
            paint_annotation(p, self._draft, self.scale, lw)
        if self._editing_ann is not None:
            paint_annotation(p, self._editing_ann, self.scale, lw)
        p.restore()
        # marco discontinuo alrededor del texto que se está escribiendo
        if self._editor is not None:
            g = QRectF(self._editor.geometry()).adjusted(-4, -3, 4, 3)
            pen = QPen(QColor(10, 132, 255, 220), 1.2, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(g, 3, 3)
        p.end()


# --- selector de color -------------------------------------------------------
def _swatch_qss(color: str, ring: str = "#2A3350") -> str:
    return (
        f"QPushButton {{ background-color: {color}; border: 2px solid {ring}; border-radius: 11px; }}"
        "QPushButton:hover { border-color: #8EA2E8; }"
        "QPushButton:checked { border: 3px solid #FFFFFF; }"
    )


# --- ventana visor/editor ---------------------------------------------------
class EditorWindow(QWidget):
    saved = Signal(str)
    deleted = Signal(str)
    closed = Signal(str)

    def __init__(self, path: str, settings=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.path = path
        self.settings = settings
        self.setWindowTitle(f"Easy Capture — {os.path.basename(path)}")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMinimumSize(860, 560)
        self.fit_mode = True
        self.zoom_factor = 1.0
        self.fit_scale = 1.0
        self._dirty = False
        self._annotations_saved = False

        try:
            self.image = load_qimage(path)
        except Exception as exc:
            QMessageBox.critical(self, "Easy Capture", f"No se pudo abrir la imagen:\n{exc}")
            QTimer.singleShot(0, self.close)
            self.image = QImage(10, 10, QImage.Format.Format_RGB888)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background-color: #0A0D14; border-radius: 10px; }")
        self.canvas = EditorCanvas(self.image, self)
        self.canvas.changed.connect(self._canvas_changed)
        self.scroll.setWidget(self.canvas)
        self.scroll.viewport().installEventFilter(self)
        outer.addWidget(self._build_bar())
        outer.addWidget(self._build_tools_bar())
        outer.addWidget(self.scroll, 1)

        self._flash = QLabel(self)
        self._flash.setStyleSheet(
            "background-color: rgba(20, 26, 42, 235); color: #EAF0FF; border: 1px solid #3B4A72;"
            "border-radius: 9px; padding: 8px 16px; font-weight: 600;"
        )
        self._flash.hide()
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._flash.hide)

        self._update_info()
        geo = self.screen().availableGeometry() if self.screen() is not None else None
        if geo is not None:
            w = min(1440, geo.width() - 60)
            h = min(940, geo.height() - 60)
            self.resize(max(900, w), max(600, h))
            self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)
        else:
            self.resize(1280, 820)

    # --- barras -----------------------------------------------------------------
    def _tool_btn(self, text: str, icon_name: str, checkable: bool = False, tooltip: str = "") -> QPushButton:
        btn = QPushButton(text, self)
        btn.setObjectName("toolBtn")
        btn.setIcon(icons.icon(icon_name, "#C7D1E6", 18))
        btn.setIconSize(QSize(18, 18))
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            btn.setToolTip(tooltip)
        return btn

    def _build_bar(self) -> QFrame:
        """Barra superior: zoom y acciones del archivo."""
        bar = QFrame(self)
        bar.setObjectName("editorBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(4)

        self.btn_zoom_out = self._tool_btn("", "minus", False, "Reducir zoom (Ctrl+rueda)")
        self.btn_zoom_out.setIconSize(QSize(16, 16))
        self.btn_zoom_out.clicked.connect(lambda: self.zoom_step(1 / 1.25))
        lay.addWidget(self.btn_zoom_out)
        self.info_label = make_label("", "muted", bar)
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_label.setMinimumWidth(150)
        lay.addWidget(self.info_label)
        self.btn_zoom_in = self._tool_btn("", "plus", False, "Ampliar zoom (Ctrl+rueda)")
        self.btn_zoom_in.setIconSize(QSize(16, 16))
        self.btn_zoom_in.clicked.connect(lambda: self.zoom_step(1.25))
        lay.addWidget(self.btn_zoom_in)
        self.btn_fit = self._tool_btn("Ajustar", "zoom", False, "Ajustar a la ventana")
        self.btn_fit.clicked.connect(self.zoom_fit)
        lay.addWidget(self.btn_fit)

        lay.addStretch(1)

        self.btn_copy = make_button("Copiar", "secondaryBtn", "copy", "#DCE3F5", 16, bar)
        self.btn_copy.clicked.connect(self._copy)
        lay.addWidget(self.btn_copy)
        self.btn_save = make_button("Guardar", "primaryBtnSmall", "save", "#FFFFFF", 16, bar)
        self.btn_save.clicked.connect(self._save)
        lay.addWidget(self.btn_save)
        self.btn_folder = self._tool_btn("", "folder", False, "Abrir carpeta")
        self.btn_folder.clicked.connect(self._open_folder)
        lay.addWidget(self.btn_folder)
        self.btn_delete = self._tool_btn("", "trash", False, "Eliminar captura")
        self.btn_delete.clicked.connect(self._delete)
        lay.addWidget(self.btn_delete)
        self.btn_close = self._tool_btn("", "close", False, "Cerrar (Esc)")
        self.btn_close.clicked.connect(self.close)
        lay.addWidget(self.btn_close)
        return bar

    def _build_tools_bar(self) -> QFrame:
        """Segunda barra: herramientas de dibujo, color y grosor."""
        bar = QFrame(self)
        bar.setObjectName("editorBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(3)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        specs = [
            ("btn_view", None, "zoom", "Ver la captura sin editar (V)"),
            ("btn_rect", "rect", "rect", "Rectángulo (R) · Mayús: cuadrado"),
            ("btn_ellipse", "ellipse", "ellipse", "Círculo / elipse (O) · Mayús: círculo perfecto"),
            ("btn_arrow", "arrow", "arrow", "Flecha (F)"),
            ("btn_pen", "pen", "pen", "Lápiz: dibujo a mano alzada (L)"),
            ("btn_text", "text", "text", "Texto (T) · clic donde quieras escribir"),
            ("btn_bubble", "bubble", "bubble", "Bocadillo (B) · arrastra para dibujarlo y escribe"),
            ("btn_textbox", "textbox", "textbox", "Caja de texto (C) · arrastra para dibujarla y escribe"),
        ]
        self._tool_buttons: dict[str | None, QPushButton] = {}
        for i, (attr, tool, icon_name, tip) in enumerate(specs):
            btn = self._tool_btn("", icon_name, True, tip)
            btn.setFixedSize(QSize(38, 34))
            setattr(self, attr, btn)
            self.tool_group.addButton(btn, i)
            btn.clicked.connect(lambda checked=False, t=tool: self.canvas.set_tool(t))
            self._tool_buttons[tool] = btn
            lay.addWidget(btn)
        self.btn_view.setChecked(True)

        lay.addSpacing(6)
        self.btn_undo = self._tool_btn("", "undo", False, "Deshacer (Ctrl+Z)")
        self.btn_undo.setFixedSize(QSize(38, 34))
        self.btn_undo.clicked.connect(self.canvas.undo)
        self.btn_undo.setEnabled(False)
        lay.addWidget(self.btn_undo)

        lay.addStretch(1)

        lay.addWidget(make_label("Color", "muted", bar))
        lay.addSpacing(4)
        self.color_group = QButtonGroup(self)
        self.color_group.setExclusive(True)
        self._swatch_buttons: list[tuple[str, QPushButton]] = []
        for color, name in SWATCHES:
            sw = QPushButton(bar)
            sw.setCheckable(True)
            sw.setFixedSize(QSize(22, 22))
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # no interrumpe el texto que se escribe
            sw.setToolTip(name)
            sw.setStyleSheet(_swatch_qss(color))
            sw.clicked.connect(lambda checked=False, c=color: self._set_color(c))
            self.color_group.addButton(sw)
            self._swatch_buttons.append((color, sw))
            lay.addWidget(sw)
        self.btn_custom_color = QPushButton(bar)
        self.btn_custom_color.setCheckable(True)
        self.btn_custom_color.setFixedSize(QSize(22, 22))
        self.btn_custom_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_custom_color.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_custom_color.setToolTip("Otro color…")
        self.btn_custom_color.clicked.connect(self._pick_custom_color)
        self.color_group.addButton(self.btn_custom_color)
        lay.addWidget(self.btn_custom_color)

        lay.addSpacing(12)
        lay.addWidget(make_label("Grosor", "muted", bar))
        self.size_combo = QComboBox(bar)
        for label, mul in SIZES:
            self.size_combo.addItem(label, mul)
        self.size_combo.setToolTip("Grosor de las líneas y tamaño del texto")
        self.size_combo.setFixedWidth(100)
        self.size_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cur = min(range(len(SIZES)), key=lambda i: abs(SIZES[i][1] - self.canvas.wmul))
        self.size_combo.setCurrentIndex(cur)
        self.size_combo.currentIndexChanged.connect(
            lambda i: self.canvas.set_style(wmul=float(self.size_combo.itemData(i)))
        )
        lay.addWidget(self.size_combo)

        self._sync_color_buttons()
        return bar

    def _sync_color_buttons(self) -> None:
        current = QColor(self.canvas.color).name().lower()
        for color, sw in self._swatch_buttons:
            if QColor(color).name().lower() == current:
                sw.setChecked(True)
                self._style_custom_button(None)
                return
        self._style_custom_button(current)
        self.btn_custom_color.setChecked(True)

    def _style_custom_button(self, color: str | None) -> None:
        if color:
            self.btn_custom_color.setIcon(QPixmap())
            self.btn_custom_color.setStyleSheet(_swatch_qss(color, "#8EA2E8"))
        else:
            self.btn_custom_color.setIcon(icons.icon("palette", "#C7D1E6", 16))
            self.btn_custom_color.setIconSize(QSize(16, 16))
            self.btn_custom_color.setStyleSheet(
                "QPushButton { background-color: transparent; border: 2px dashed #4A5578; border-radius: 11px; }"
                "QPushButton:hover { border-color: #8EA2E8; }"
            )

    def _set_color(self, color: str) -> None:
        self.canvas.set_style(color=color)
        self._sync_color_buttons()
        if self.canvas.tool is None:
            # Elegir un color sin herramienta activa: se pasa al rectángulo
            self._select_tool("rect")

    def _pick_custom_color(self) -> None:
        editing = self.canvas.is_editing_text()
        col = QColorDialog.getColor(QColor(self.canvas.color), self, "Elegir color")
        if col.isValid():
            self._set_color(col.name())
        else:
            self._sync_color_buttons()
        if editing and self.canvas._editor is not None:
            self.canvas._editor.setFocus()

    def _select_tool(self, tool: str | None) -> None:
        btn = self._tool_buttons.get(tool)
        if btn is not None:
            btn.setChecked(True)
        self.canvas.set_tool(tool)

    # --- zoom -----------------------------------------------------------------
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.scroll.viewport() and event.type() == QEvent.Type.Resize:
            self._apply_view()
        return super().eventFilter(obj, event)

    def _apply_view(self) -> None:
        vp = self.scroll.viewport().size()
        iw, ih = max(1, self.canvas.image.width()), max(1, self.canvas.image.height())
        fit = min(vp.width() / iw, vp.height() / ih)
        self.fit_scale = max(0.02, min(2.0, fit))
        if self.fit_mode:
            scale = self.fit_scale
        else:
            scale = self.fit_scale * self.zoom_factor
        if self.fit_mode:
            self.canvas.setFixedSize(max(1, vp.width()), max(1, vp.height()))
            ox = (vp.width() - iw * scale) / 2.0
            oy = (vp.height() - ih * scale) / 2.0
            self.canvas.set_view(scale, QPointF(ox, oy))
        else:
            cw, ch = max(1, int(math.ceil(iw * scale))), max(1, int(math.ceil(ih * scale)))
            self.canvas.setFixedSize(cw, ch)
            self.canvas.set_view(scale, QPointF(0, 0))
        self._update_info()

    def zoom_step(self, factor: float) -> None:
        base = 1.0 if self.fit_mode else self.zoom_factor
        new = base * factor
        if abs(new - 1.0) < 0.03:
            self.fit_mode = True
            self.zoom_factor = 1.0
        else:
            self.fit_mode = False
            self.zoom_factor = max(0.15, min(12.0, new))
        self._apply_view()

    def zoom_fit(self) -> None:
        self.fit_mode = True
        self.zoom_factor = 1.0
        self._apply_view()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_step(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
            event.accept()
            return
        super().wheelEvent(event)

    def _update_info(self) -> None:
        scale = self.fit_scale if self.fit_mode else self.fit_scale * self.zoom_factor
        self.info_label.setText(f"{self.canvas.image.width()} × {self.canvas.image.height()}  ·  {int(round(scale * 100))} %")

    def _canvas_changed(self) -> None:
        self._dirty = True
        self.btn_undo.setEnabled(self.canvas.can_undo())

    # --- acciones ---------------------------------------------------------------
    def _show_flash(self, text: str, ms: int = 1800) -> None:
        self._flash.setText(text)
        self._flash.adjustSize()
        self._flash.move((self.width() - self._flash.width()) // 2, self.height() - self._flash.height() - 26)
        self._flash.show()
        self._flash.raise_()
        self._flash_timer.start(ms)

    def _copy(self) -> None:
        self.canvas.finish_text()
        flat = render_flat(self.canvas.image, self.canvas.annotations)
        ok = winapi.set_clipboard_image(qimage_to_pil(flat))
        self._show_flash("Imagen copiada al portapapeles" if ok else "No se pudo copiar al portapapeles")

    def _save(self) -> None:
        self.canvas.finish_text()
        flat = render_flat(self.canvas.image, self.canvas.annotations)
        ok = flat.save(self.path, "PNG")
        if not ok:
            QMessageBox.warning(self, "Easy Capture", f"No se pudo guardar la imagen en:\n{self.path}")
            return
        self.canvas.image = flat
        self.canvas.annotations.clear()
        self.canvas._draft = None
        self._dirty = False
        self.btn_undo.setEnabled(False)
        self.saved.emit(self.path)
        self._apply_view()
        self._show_flash("Cambios guardados")

    def _open_folder(self) -> None:
        try:
            import subprocess

            subprocess.Popen(["explorer", "/select,", os.path.normpath(self.path)])
        except Exception:
            try:
                os.startfile(os.path.dirname(self.path))  # type: ignore[attr-defined]
            except Exception:
                pass

    def _delete(self) -> None:
        confirm = True
        if self.settings is not None:
            confirm = bool(getattr(self.settings, "confirm_delete", True))
        if confirm:
            resp = QMessageBox.question(
                self, "Eliminar captura",
                f"¿Eliminar esta captura?\n\n{os.path.basename(self.path)}\n\nEl archivo se enviará a la papelera de reciclaje.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if resp != QMessageBox.StandardButton.Yes:
                return
        ok = _send_to_recycle_bin(self.path)
        if not ok:
            try:
                os.remove(self.path)
                ok = True
            except OSError:
                ok = False
        if not ok:
            QMessageBox.warning(self, "Easy Capture", "No se pudo eliminar el archivo.")
            return
        capture_service.remove_capture(self.path, delete_file=False)
        self._dirty = False
        self.deleted.emit(self.path)
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.canvas.finish_text()
        self.closed.emit(self.path)
        super().closeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        try:
            winapi.set_dark_titlebar(int(self.winId()))
        except Exception:
            pass
        self._apply_view()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        mods = event.modifiers()
        if event.key() == Qt.Key.Key_Z and (mods & Qt.KeyboardModifier.ControlModifier):
            self.canvas.undo()
            return
        if event.key() == Qt.Key.Key_S and (mods & Qt.KeyboardModifier.ControlModifier):
            self._save()
            return
        if event.key() == Qt.Key.Key_C and (mods & Qt.KeyboardModifier.ControlModifier):
            self._copy()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        if not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)):
            tool_keys = {
                Qt.Key.Key_V: None, Qt.Key.Key_R: "rect", Qt.Key.Key_O: "ellipse", Qt.Key.Key_F: "arrow",
                Qt.Key.Key_L: "pen", Qt.Key.Key_T: "text", Qt.Key.Key_B: "bubble", Qt.Key.Key_C: "textbox",
            }
            if event.key() in tool_keys:
                self._select_tool(tool_keys[event.key()])
                return
        super().keyPressEvent(event)


def _send_to_recycle_bin(path: str) -> bool:
    """Envía un archivo a la papelera de reciclaje con SHFileOperationW."""
    try:
        import ctypes
        import ctypes.wintypes as wt

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wt.HWND),
                ("wFunc", wt.UINT),
                ("pFrom", wt.LPCWSTR),
                ("pTo", wt.LPCWSTR),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wt.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wt.LPCWSTR),
            ]

        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x0040
        FOF_NOCONFIRMATION = 0x0010
        FOF_NOERRORUI = 0x0400
        FOF_SILENT = 0x0004
        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = FO_DELETE
        op.pFrom = os.path.normpath(path) + "\0\0"
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0 and not op.fAnyOperationsAborted and not os.path.exists(path)
    except Exception:
        return False
