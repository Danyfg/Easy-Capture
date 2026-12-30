"""Escritorio en miniatura que enseña lo que hará cada forma de capturar y cada ajuste."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from . import icons
from .motion import ENTER, Glide, Tween, reduced
from .tape import paint_corners
from .theme import head_font, qcolor
from .widgets import paint_key

W, H = 260, 146

# Qué se encuadra (x, y, ancho, alto), qué se dice y qué se dibuja encima
SCENES: dict[str, tuple[tuple[int, int, int, int], str, str]] = {
    "fullscreen": ((4, 4, 252, 138), "Todo el escritorio o solo el monitor donde está el ratón.", ""),
    "region": ((58, 36, 114, 68), "Arrastra un rectángulo o haz clic en una ventana. También a mano alzada.", ""),
    "freeform": ((62, 34, 104, 74), "Dibuja el contorno. Lo de fuera queda transparente.", "lasso"),
    "window": ((156, 42, 88, 80), "La ventana que tengas delante.", ""),
    "scroll": ((12, 6, 170, 136), "", ""),  # el texto depende del retardo
    "video": ((4, 4, 252, 138), "Pantalla o región, con o sin audio.", "record"),
    "color": ((142, 54, 16, 16), "Copia el color de cualquier punto de la pantalla.", "color"),
    "copy": ((64, 18, 128, 108), "Cada captura queda lista para pegarla con Ctrl+V.", "clipboard"),
    "monitors": ((8, 40, 244, 66), "Si lo apagas, «Pantalla completa» captura solo el monitor donde está el ratón.", ""),
    "toast": ((159, 95, 98, 42), "Un aviso con la miniatura y las acciones, que no quita el foco.", "toast"),
    "sound": ((84, 30, 104, 86), "El clic del obturador al capturar.", "sound"),
    "audio": ((84, 30, 104, 86), "Lo que suena en el equipo, tu voz o las dos cosas.", "sound"),
    "cursor": ((58, 36, 114, 68), "Sale el puntero del ratón. En los vídeos sale siempre; con scroll, nunca.", "cursor"),
    "adjust": ((58, 36, 114, 68), "Mueve la zona y elige qué hacer. Si lo apagas, se captura al soltar.", "grips"),
    "loupe": ((58, 36, 114, 68), "Amplía los píxeles junto al ratón para afinar el borde.", "loupe"),
    "sensitive": ((12, 74, 164, 40), "Todo se analiza en tu equipo, sin internet. Revisa siempre la imagen.", "covers"),
    "keys": ((32, 44, 190, 60), "Funcionan desde cualquier programa.", "keys"),
    "tray": ((217, 115, 40, 30), "Se queda en la bandeja del sistema, lista para los atajos.", "tray"),
    "delay": ((94, 37, 72, 72), "Tiempo para abrir un menú o colocar el ratón.", "delay"),
    "recent": ((10, 8, 240, 124), "Todo lo que capturas queda aquí, a un clic.", "recent"),
    "timeline": ((108, 82, 84, 42), "Los clips van en fila, en el orden en que se verán.", "timeline"),
    "marks": ((148, 36, 100, 96), "Flechas, marcos, números y textos.", "marks"),
    "text": ((18, 63, 122, 52), "También se puede leer el texto de una imagen.", "text"),
    "backdrop": ((26, 10, 208, 126), "Margen, esquinas redondeadas y sombra.", "backdrop"),
    "pin": ((148, 12, 104, 74), "Siempre a la vista, aunque cambies de programa.", "pin"),
    "join": ((58, 8, 144, 126), "En columna o en fila, en el orden que elijas.", "join"),
    "export": ((46, 28, 168, 90), "PDF, JPG, WebP o PNG. Los vídeos, en MP4 o GIF.", "export"),
    "qr": ((86, 29, 88, 88), "Enseña a dónde lleva antes de abrirlo.", "qr"),
    "theme": ((4, 4, 252, 138), "Lo que flota sobre el escritorio es siempre oscuro.", ""),
}
_PAGE_STEPS = (0, -16, -32, -46, -46)
_ONE_MONITOR = (8, 40, 118, 66)


def _c(hex_: str) -> QColor:
    return QColor(hex_)


class DesktopPreview(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(W, H)
        self.scene = ""
        self._on = True
        self._extra = ""
        self._frame = Glide(self)
        self._fade = Tween(self, lambda _v: self.update())
        self._two = Tween(self, lambda _v: self.update(), ENTER)  # 1: dos monitores
        self._page = Tween(self, lambda _v: self.update(), ENTER)
        self._step = 0
        self._loop = QTimer(self)
        self._loop.setInterval(480)
        self._loop.timeout.connect(self._scroll)

    def show_scene(self, name: str, on: bool = True) -> None:
        """`on`: si el ajuste que se enseña está encendido."""
        if (name, on) == (self.scene, self._on) or name not in SCENES:
            return
        self.scene, self._on = name, on
        box, _text, extra = SCENES[name]
        self._frame.to(QRectF(*(_ONE_MONITOR if name == "monitors" and not on else box)))
        extra = extra if on else ""
        if extra != self._extra:
            self._extra = extra
            self._fade.go(1.0, 0.0)
        self._two.go(1.0 if name == "monitors" else 0.0)
        self._loop.stop()
        self._step = 0
        self._page.go(0.0)
        if name == "scroll":
            if reduced():
                self._page.jump(-30)
            else:
                self._loop.start()
        self.update()

    def _scroll(self) -> None:
        if not self.isVisible():
            return
        self._step = (self._step + 1) % len(_PAGE_STEPS)
        self._page.go(_PAGE_STEPS[self._step])

    # --- pintura --------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, W, H), 5, 5)
        p.setClipPath(clip)
        two = self._two.value
        if two > 0:
            p.fillRect(self.rect(), _c("#3A423E"))
            p.save()
            p.setOpacity(two)
            p.fillRect(QRectF(134, 42, 114, 62), _c("#5D8F8B"))
            p.restore()
        p.save()
        p.translate(10 * two, 42 * two)
        k = 1 - 0.56 * two
        p.scale(k, k)
        p.setClipRect(QRectF(0, 0, W, H), Qt.ClipOperation.IntersectClip)
        self._paint_world(p)
        p.restore()

        shown = self._on or self.scene == "monitors"
        if shown and self.scene:
            shade = QPainterPath()
            shade.setFillRule(Qt.FillRule.OddEvenFill)
            shade.addRect(QRectF(0, 0, W, H))
            shade.addRect(self._frame.rect)
            p.fillPath(shade, QColor(16, 22, 20, 128))
        if self._extra:
            p.save()
            p.setOpacity(self._fade.value)
            getattr(self, f"_paint_{self._extra}")(p)
            p.restore()
        if shown and self.scene:
            paint_corners(p, self._frame.rect.adjusted(1.5, 1.5, -1.5, -1.5), "accent", 3, 12)
        p.end()

    def _paint_world(self, p: QPainter) -> None:
        def box(x, y, w, h, tone, radius=0.0):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_c(tone))
            p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

        def dot(x, y, r, tone):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_c(tone))
            p.drawEllipse(QPointF(x, y), r, r)

        def hill(tone, y, *curves):
            path = QPainterPath(QPointF(0, y))
            for c in curves:
                path.cubicTo(*c)
            path.lineTo(W, H)
            path.lineTo(0, H)
            p.fillPath(path, _c(tone))

        box(0, 0, W, H, "#A9C6C6")
        dot(214, 26, 11, "#F6E3A6")
        hill("#7FA9A5", 84, (50, 66, 90, 88, 140, 76), (190, 64, 220, 64, W, 80))
        hill("#4A7C7B", 120, (60, 102, 120, 126, 180, 112), (240, 98, 240, 106, W, 114))
        # Navegador, con la página que se desplaza
        box(15, 9, 164, 122, "#FFFFFF", 3)
        p.save()
        p.setClipRect(QRectF(15, 24, 164, 107), Qt.ClipOperation.IntersectClip)
        p.translate(0, self._page.value)
        box(15, 24, 164, 150, "#FFFFFF")
        box(15, 24, 164, 38, "#CFE2C1")
        dot(52, 46, 11, "#3C8F6B")
        dot(96, 48, 9, "#C8643B")
        dot(140, 45, 12, "#5BA35A")
        box(25, 70, 104, 6, "#26332B")
        for y, w in ((84, 132), (92, 120), (100, 138), (108, 92)):
            box(25, y, w, 3, "#A6B0AA")
        box(25, 120, 144, 40, "#F3D9B0")
        dot(70, 142, 12, "#C8643B")
        dot(116, 142, 14, "#3C8F6B")
        p.restore()
        box(15, 9, 164, 15, "#DDE3E5", 3)
        dot(23, 16.5, 2.5, "#3C8F6B")
        # Nota
        if self.scene != "scroll":
            box(161, 47, 78, 70, "#FFF6DC", 3)
            box(161, 47, 78, 10, "#EFD98F", 3)
            for i, (y, w) in enumerate(((66, 44), (77, 50), (88, 36), (99, 48))):
                box(168, y, 6, 6, "#3C8F6B" if i < 2 else "#8C7C46", 1)
                if i >= 2:
                    box(168.8, y + 0.8, 4.4, 4.4, "#FFFFFF", 0.6)
                box(179, y + 1.5, w, 3, "#7D7246")
        box(0, 138, W, 8, "#1F2B2E")

    @staticmethod
    def _block(p: QPainter, x, y, w, h, tone, radius=0.0) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor(tone))
        p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

    def _paint_lasso(self, p: QPainter) -> None:
        path = QPainterPath(QPointF(70, 62))
        path.cubicTo(76, 40, 110, 34, 134, 44)
        path.cubicTo(158, 54, 168, 70, 158, 86)
        path.cubicTo(148, 102, 112, 108, 92, 100)
        path.cubicTo(72, 92, 64, 80, 70, 62)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(qcolor("accent"), 3, Qt.PenStyle.DashLine))
        p.drawPath(path)

    def _paint_record(self, p: QPainter) -> None:
        p.setPen(QPen(QColor("white"), 1.5))
        p.setBrush(qcolor("record"))
        p.drawEllipse(QPointF(24, 24), 6, 6)
        self._block(p, 36, 15, 44, 18, "float", 3)
        p.setFont(head_font(12))
        p.setPen(QColor("white"))
        p.drawText(QRectF(36, 16, 44, 18), Qt.AlignmentFlag.AlignCenter, "00:12")

    def _paint_color(self, p: QPainter) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("float"))
        p.drawEllipse(QPointF(150, 62), 34, 34)
        p.setBrush(_c("#3C8F6B"))
        p.drawEllipse(QPointF(150, 62), 30, 30)
        p.setPen(QPen(QColor(255, 255, 255, 76), 1))
        for v in (-15, 0, 15):
            reach = 30 if v == 0 else 26
            p.drawLine(QPointF(150 + v, 62 - reach), QPointF(150 + v, 62 + reach))
            p.drawLine(QPointF(150 - reach, 62 + v), QPointF(150 + reach, 62 + v))
        self._block(p, 120, 102, 60, 18, "float", 3)
        p.setFont(head_font(12))
        p.setPen(QColor("white"))
        p.drawText(QRectF(120, 103, 60, 18), Qt.AlignmentFlag.AlignCenter, "#3C8F6B")

    def _paint_cursor(self, p: QPainter) -> None:
        p.setPen(QPen(qcolor("float"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(QColor("white"))
        p.drawPolygon(QPolygonF([QPointF(*xy) for xy in (
            (112, 58), (112, 84), (118.5, 78), (123, 88), (128.2, 85.8), (123.7, 75.8), (132.2, 75))]))

    def _paint_loupe(self, p: QPainter) -> None:
        circle = QPainterPath()
        circle.addEllipse(QPointF(188, 104), 24, 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("float"))
        p.drawEllipse(QPointF(188, 104), 27, 27)
        p.save()
        p.setClipPath(circle, Qt.ClipOperation.IntersectClip)
        p.fillRect(QRectF(160, 76, 56, 56), QColor("white"))
        p.setPen(QPen(_c("#CFE2C1"), 12))
        p.drawLine(QPointF(188, 104), QPointF(214, 104))
        p.drawLine(QPointF(188, 104), QPointF(188, 130))
        p.setPen(QPen(qcolor("accent"), 7))
        p.drawPolyline(QPolygonF([QPointF(188, 78), QPointF(188, 104), QPointF(162, 104)]))
        p.restore()

    def _paint_grips(self, p: QPainter) -> None:
        p.setPen(QPen(qcolor("float"), 1.5))
        p.setBrush(QColor("white"))
        for x, y in ((115, 36), (115, 104), (58, 70), (172, 70)):
            p.drawEllipse(QPointF(x, y), 4, 4)

    def _paint_toast(self, p: QPainter) -> None:
        self._block(p, 164, 100, 88, 32, "float", 4)
        self._block(p, 169, 105, 30, 22, "#CFE2C1", 2)
        self._block(p, 205, 108, 38, 4, "float_text")
        self._block(p, 205, 117, 26, 3, "float_text2")

    def _paint_clipboard(self, p: QPainter) -> None:
        self._block(p, 70, 30, 116, 90, "float", 6)
        self._block(p, 102, 24, 52, 14, "accent", 4)
        self._block(p, 80, 46, 96, 64, "#CFE2C1")
        p.setBrush(_c("#C8643B"))
        p.drawEllipse(QPointF(110, 80), 13, 13)
        p.setBrush(_c("#3C8F6B"))
        p.drawEllipse(QPointF(146, 78), 16, 16)

    def _paint_sound(self, p: QPainter) -> None:
        p.drawPixmap(QPointF(100, 37), icons.pixmap("speaker", "accent", 72, 1.9))

    def _paint_covers(self, p: QPainter) -> None:
        for x, y, w in ((22, 82, 70), (100, 90, 62), (22, 98, 110)):
            self._block(p, x, y, w, 8, "float")

    def _paint_keys(self, p: QPainter) -> None:
        self._block(p, 37, 49, 180, 50, "#4A7C7B")
        for x, w, text in ((42, 60, "Ctrl"), (110, 52, "Alt"), (170, 42, "R")):
            last = text == "R"
            paint_key(p, QRectF(x, 54, w, 40), text, 17, "accent" if last else "float_text", "on_accent", "", 5)

    def _paint_delay(self, p: QPainter) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("float"))
        p.drawEllipse(QPointF(130, 73), 28, 28)
        p.setPen(QPen(qcolor("accent"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawArc(QRectF(107, 50, 46, 46), 90 * 16, -230 * 16)
        p.setFont(head_font(26, 600))
        p.setPen(qcolor("float_text"))
        p.drawText(QRectF(102, 46, 56, 56), Qt.AlignmentFlag.AlignCenter, "3")

    @staticmethod
    def _picture(p: QPainter, r: QRectF, back: str, *tones: str) -> None:
        """Una captura cualquiera: macetas sobre un color."""
        p.save()
        p.setClipRect(r, Qt.ClipOperation.IntersectClip)
        p.fillRect(r, _c(back))
        p.setPen(Qt.PenStyle.NoPen)
        for i, tone in enumerate(tones):
            p.setBrush(_c(tone))
            p.drawEllipse(QPointF(r.x() + r.width() * (i + 0.5) / len(tones), r.center().y() + 3), r.height() * 0.24, r.height() * 0.24)
        p.restore()

    def _paint_recent(self, p: QPainter) -> None:
        self._block(p, 15, 13, 230, 114, "bg", 4)
        for x, y, w, h, look in ((23, 21, 96, 56, ("#CFE2C1", "#3C8F6B", "#C8643B")), (125, 21, 60, 56, ("#FFF6DC", "#8C7C46")),
                                 (191, 21, 46, 56, ("#D6E4EC", "#3F6E8C")), (23, 85, 60, 34, ("#F3D9B0", "#C8643B", "#3C8F6B")),
                                 (89, 85, 76, 34, ("#E9DDEA", "#7A5C86", "#C8643B")), (171, 85, 66, 34, ("#CFE2C1", "#5BA35A"))):
            self._picture(p, QRectF(x, y, w, h), *look)

    def _paint_timeline(self, p: QPainter) -> None:
        self._block(p, 15, 13, 230, 114, "bg", 4)
        self._picture(p, QRectF(72, 18, 116, 58), "#CFE2C1", "#3C8F6B", "#C8643B")
        for x, w, look in ((23, 82, ("#CFE2C1", "#3C8F6B", "#C8643B")), (111, 78, ("#F3D9B0", "#C8643B", "#8C7C46")),
                           (195, 42, ("#D6E4EC", "#3F6E8C"))):
            self._picture(p, QRectF(x, 85, w, 24), *look)
            self._block(p, x, 109, w, 12, "sunk")
            for i in range(int(w / 5) - 1):
                h = 2 + (i * 7 + x) % 6
                self._block(p, x + 4 + i * 5, 115 - h / 2, 2, h, "text2")
        self._block(p, 62, 80, 2, 43, "text")

    def _paint_marks(self, p: QPainter) -> None:
        red = _c("#E5383B")
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(red, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawRoundedRect(QRectF(164, 83, 68, 26), 2, 2)
        p.drawLine(QPointF(118, 58), QPointF(156, 86))
        p.drawPolyline(QPolygonF([QPointF(143, 85), QPointF(157, 87), QPointF(153, 73)]))
        for x, y, n in ((168, 68, "1"), (232, 83, "2")):
            p.setPen(QPen(QColor("white"), 1.5))
            p.setBrush(red)
            p.drawEllipse(QPointF(x, y), 8.5, 8.5)
            p.setFont(head_font(12, 700))
            p.drawText(QRectF(x - 9, y - 8, 18, 18), Qt.AlignmentFlag.AlignCenter, n)

    def _paint_text(self, p: QPainter) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("accent", 0.55))
        for y, w in ((68, 108), (82, 136), (90, 124), (98, 142)):
            p.drawRect(QRectF(23, y, min(w, 112), 8 if y < 80 else 6))
        self._block(p, 146, 80, 44, 32, "float", 4)
        p.setFont(head_font(19, 600))
        p.setPen(qcolor("float_text"))
        p.drawText(QRectF(146, 81, 44, 32), Qt.AlignmentFlag.AlignCenter, "Aa")

    def _paint_backdrop(self, p: QPainter) -> None:
        shade = QLinearGradient(26, 10, 234, 136)
        shade.setColorAt(0, _c("#F2A65A"))
        shade.setColorAt(1, _c("#B9503F"))
        p.fillRect(QRectF(26, 10, 208, 126), shade)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(5):
            p.setBrush(QColor(0, 0, 0, 16))
            p.drawRoundedRect(QRectF(60 - i, 34 - i + 4, 140 + 2 * i, 78 + 2 * i), 9, 9)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(60, 34, 140, 78), 7, 7)
        p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
        p.fillRect(QRectF(60, 34, 140, 78), QColor("white"))
        self._picture(p, QRectF(60, 34, 140, 34), "#CFE2C1", "#3C8F6B", "#C8643B", "#5BA35A")
        for y, w in ((76, 90), (86, 116), (94, 104), (102, 70)):
            p.fillRect(QRectF(70, y, w, 5 if y < 80 else 3), _c("#26332B" if y < 80 else "#A6B0AA"))

    def _paint_pin(self, p: QPainter) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(5):
            p.setBrush(QColor(0, 0, 0, 18))
            p.drawRoundedRect(QRectF(155 - i, 21 - i, 90 + 2 * i, 60 + 2 * i), 5, 5)
        self._picture(p, QRectF(155, 19, 90, 60), "#CFE2C1", "#3C8F6B", "#C8643B")
        self._block(p, 159, 23, 22, 22, "accent", 4)
        p.drawPixmap(QPointF(162, 26), icons.pixmap("pin", "on_accent", 16))

    def _paint_join(self, p: QPainter) -> None:
        self._block(p, 60, 10, 140, 122, "float", 3)
        self._picture(p, QRectF(65, 15, 130, 54), "#CFE2C1", "#3C8F6B", "#C8643B", "#5BA35A")
        self._picture(p, QRectF(65, 73, 130, 54), "#FFF6DC", "#8C7C46", "#C8643B")
        for y, n in ((19, "1"), (77, "2")):
            paint_key(p, QRectF(69, y, 20, 20), n, 13, "accent", "on_accent", "")

    def _paint_export(self, p: QPainter) -> None:
        self._block(p, 48, 30, 164, 86, "#4A7C7B", 3)
        for x, name in ((54, "PDF"), (106, "JPG"), (158, "GIF")):
            sheet = QPolygonF([QPointF(x, 36), QPointF(x + 34, 36), QPointF(x + 48, 50), QPointF(x + 48, 110), QPointF(x, 110)])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("white"))
            p.drawPolygon(sheet)
            p.setBrush(_c("#C9CFCB"))
            p.drawPolygon(QPolygonF([QPointF(x + 34, 36), QPointF(x + 34, 50), QPointF(x + 48, 50)]))
            for y, w in ((58, 32), (65, 26), (72, 30)):
                p.fillRect(QRectF(x + 7, y, w, 3), _c("#C9CFCB"))
            paint_key(p, QRectF(x + 5, 84, 38, 20), name, 13, "float", "float_text", "")

    def _paint_qr(self, p: QPainter) -> None:
        self._block(p, 92, 35, 76, 76, "float_text", 2)
        ink = qcolor("float")
        k = 66 / 17
        for row in range(17):
            for col in range(17):
                corner = (row < 6 or row > 10) and col < 6 or row < 6 and col > 10
                if not corner and (row * 7 + col * 11 + row * col) % 5 < 2:
                    p.fillRect(QRectF(97 + col * k, 40 + row * k, k + 0.3, k + 0.3), ink)
        for col, row in ((0, 0), (12, 0), (0, 12)):
            x, y = 97 + col * k, 40 + row * k
            p.fillRect(QRectF(x, y, 5 * k, 5 * k), ink)
            p.fillRect(QRectF(x + k, y + k, 3 * k, 3 * k), qcolor("float_text"))
            p.fillRect(QRectF(x + 1.6 * k, y + 1.6 * k, 1.8 * k, 1.8 * k), ink)

    def _paint_tray(self, p: QPainter) -> None:
        self._block(p, 222, 120, 30, 24, "float", 3)
        p.drawPixmap(QPointF(229, 124), icons.app_logo(16, 3.0))
