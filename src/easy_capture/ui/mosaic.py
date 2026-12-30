"""Capturas recientes en mosaico: proporciones reales y lo último, más grande."""
from __future__ import annotations

import os
import queue
import threading

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QScrollArea, QWidget

from ..exporter import IMAGE_FORMATS, VIDEO_FORMATS
from ..i18n import tr
from . import icons
from .motion import ENTER, FAST, Glide, Tween
from .tape import paint_corners
from .theme import head_font, qcolor, ui_font
from .widgets import format_when, make_button, make_menu, menu_icon, round_menu

GAP, CAPTION, SIDE = 14, 36, 24  # entre capturas, texto de debajo y margen lateral
ROWS = (160, 116, 98)  # alto que se busca en la primera fila, la segunda y las demás
NARROW, WIDE = 0.72, 1.8  # proporciones (ancho / alto) entre las que se enseña cada captura
SHORT_LABELS = {"browser_page": "Con scroll", "document": "Con scroll", "window": "Ventana activa", "joined": "Unidas",
                "opened": "Imagen"}


# --- miniaturas ---------------------------------------------------------------
class Thumbnails(QObject):
    """Lee las imágenes en otro hilo, a medida que hacen falta, y las recuerda."""

    ready = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._images: dict[str, tuple[tuple, QImage]] = {}  # archivo -> (versión, imagen)
        self._asked: set[tuple] = set()
        self._jobs: queue.Queue = queue.Queue()
        self._worker: threading.Thread | None = None

    @staticmethod
    def _version(path: str) -> tuple:
        try:
            info = os.stat(path)
            return path, info.st_mtime_ns, info.st_size
        except OSError:
            return path, 0, 0

    def get(self, path: str, size: QSize) -> QImage | None:
        """La miniatura, o la de antes (o nada) mientras se lee; entonces avisa con `ready`."""
        version = self._version(path)
        known = self._images.get(path)
        if (known is None or known[0] != version) and version not in self._asked:
            self._asked.add(version)
            self._jobs.put((version, QSize(size)))
            if self._worker is None:
                self._worker = threading.Thread(target=self._run, daemon=True, name="EasyCaptureThumbs")
                self._worker.start()
        return known[1] if known else None

    def forget(self, keep: set[str]) -> None:
        for path in [p for p in self._images if p not in keep]:
            del self._images[path]
        self._asked = {v for v in self._asked if v[0] in keep}

    def _run(self) -> None:
        while True:
            version, size = self._jobs.get()
            try:
                image = read_cover(version[0], size)
            except Exception:
                image = QImage()
            self._images[version[0]] = version, image
            try:
                self.ready.emit(version[0])
            except RuntimeError:
                return  # se cerró la aplicación mientras tanto


def read_cover(path: str, size: QSize) -> QImage:
    """La imagen reducida para llenar `size`; de las que son muy largas, solo el principio."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    full = reader.size()
    if not full.isValid() or full.isEmpty():
        return QImage()
    k = max(size.width() / full.width(), size.height() / full.height())
    if k < 1:
        reader.setScaledSize(QSize(max(1, round(full.width() * k)), max(1, round(full.height() * k))))
    image = reader.read()
    if image.height() > size.height() * 1.5:
        image = image.copy(0, 0, image.width(), size.height())
    return image


# --- una captura -----------------------------------------------------------------
class RecentCard(QWidget):
    open_requested = Signal(str)
    copy_requested = Signal(str)
    folder_requested = Signal(str)
    export_requested = Signal(str, str)
    print_requested = Signal(str)
    text_requested = Signal(str)
    qr_requested = Signal(str)
    pin_requested = Signal(str)
    join_requested = Signal(str)
    delete_requested = Signal(str)
    toggled = Signal(str)  # se pulsa mientras se eligen capturas para unir
    pointed = Signal(object)  # el ratón o el teclado llegan a esta captura

    def __init__(self, entry: dict, thumbs: Thumbnails, parent: QWidget | None = None):
        super().__init__(parent)
        self._thumbs = thumbs
        self.path = str(entry.get("path", ""))
        self.is_video = entry.get("kind") == "video"
        self.order = 0  # puesto entre las elegidas para unir; 0: no elegida
        self.joining = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._appear = Tween(self, lambda _v: self.update(), ENTER, 1.0)
        self._badge = Tween(self, lambda _v: self.update())
        self._point = Tween(self, lambda _v: self.update(), FAST)
        verb = tr("Reproducir") if self.is_video else tr("Editar")
        self.btn_copy = make_button("", "icon", "copy", self, tip=tr("Copiar"), size=16)
        self.btn_open = make_button("", "icon", "play" if self.is_video else "pen", self, tip=verb, size=16)
        self.btn_more = make_button("", "icon", "more", self, tip=tr("Más acciones"), size=16)
        self.btn_copy.clicked.connect(lambda: self.copy_requested.emit(self.path))
        self.btn_open.clicked.connect(lambda: self.open_requested.emit(self.path))
        self.btn_more.clicked.connect(lambda: self.show_menu(self.btn_more.mapToGlobal(QPoint(0, self.btn_more.height() + 4))))
        for btn in self._buttons():
            btn.setFixedSize(28, 26)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.hide()
        self.set_entry(entry)

    def _buttons(self) -> tuple:
        return self.btn_copy, self.btn_open, self.btn_more

    def set_entry(self, entry: dict) -> None:
        self.entry = entry
        w, h = int(entry.get("width") or 0), int(entry.get("height") or 0)
        if not w or not h:
            size = QImageReader(str(entry.get("thumb") or self.path)).size()
            w, h = (size.width(), size.height()) if size.isValid() else (16, 9)
        self.ratio = max(NARROW, min(WIDE, w / max(1, h)))
        self.label = tr(SHORT_LABELS.get(entry.get("kind")) or str(entry.get("label") or "Captura"))
        title = str(entry.get("title") or "").strip()
        if title and entry.get("kind") in ("browser_page", "document"):
            self.label = title
        size_text = "" if self.is_video else f"{w} × {h} px\n"
        self.setToolTip(f"{size_text}{self.path}\n{title}".strip())
        self.setAccessibleName(f"{self.label}, {format_when(entry.get('created'))}")
        self.update()

    def appear(self) -> None:
        self._appear.go(1.0, 0.0)

    def set_pointed(self, on: bool) -> None:
        self._point.go(float(on))
        for btn in self._buttons():
            btn.setVisible(on and not self.joining)

    def set_joining(self, on: bool, order: int = 0) -> None:
        self.joining = on
        if bool(order) != bool(self.order):
            self._badge.go(float(bool(order)))
        self.order = order
        if on:
            for btn in self._buttons():
                btn.hide()
        self.update()

    def photo(self) -> QRectF:
        return QRectF(0, 0, self.width(), self.height() - CAPTION)

    # --- eventos --------------------------------------------------------------
    def resizeEvent(self, _event) -> None:  # noqa: N802
        x, y = -5, self.height() - CAPTION + 5
        for btn in self._buttons():
            btn.move(x, y)
            x += 29

    def enterEvent(self, event) -> None:  # noqa: N802
        self.pointed.emit(self)
        super().enterEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802
        self.pointed.emit(self)
        super().focusInEvent(event)

    def _activate(self) -> None:
        if not self.joining:
            self.open_requested.emit(self.path)
        elif not self.is_video:
            self.toggled.emit(self.path)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._activate()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if not self.joining:
            self.show_menu(event.globalPos())

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._activate()
        elif event.key() == Qt.Key.Key_Delete and not self.joining:
            self.delete_requested.emit(self.path)
        else:
            super().keyPressEvent(event)

    def show_menu(self, global_pos: QPoint) -> None:
        menu = make_menu(self)

        def add(icon_name: str, text: str, signal, color: str = "text") -> None:
            menu.addAction(menu_icon(icon_name, color), text, lambda: signal.emit(self.path))

        add("play" if self.is_video else "pen", tr("Reproducir") if self.is_video else tr("Abrir y editar"), self.open_requested)
        add("copy", tr("Copiar vídeo") if self.is_video else tr("Copiar imagen"), self.copy_requested)
        if not self.is_video:
            add("pin", tr("Fijar en pantalla"), self.pin_requested)
            add("join", tr("Unir con otras…"), self.join_requested)
            add("ocr", tr("Copiar texto…"), self.text_requested)
            add("qr", tr("Leer código QR…"), self.qr_requested)
        add("folder", tr("Abrir carpeta"), self.folder_requested)
        menu.addSeparator()
        sub = menu.addMenu(menu_icon("export"), tr("Exportar como"))
        round_menu(sub)
        for ext, name in (VIDEO_FORMATS if self.is_video else IMAGE_FORMATS).items():
            sub.addAction(f"{tr(name)} (*{ext})", lambda e=ext: self.export_requested.emit(self.path, e))
        if not self.is_video:
            add("print", tr("Imprimir…"), self.print_requested)
        menu.addSeparator()
        add("trash", tr("Eliminar"), self.delete_requested, "danger")
        menu.exec(global_pos)
        menu.deleteLater()

    # --- pintura ----------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setOpacity(self._appear.value)
        r = self.photo()
        clip = QPainterPath()
        clip.addRoundedRect(r, 3, 3)
        p.fillPath(clip, qcolor("sunk"))
        image = self._thumbs.get(str(self.entry.get("thumb") or self.path), QSize(480, 480) if self.ratio >= 1 else QSize(320, 440))
        p.save()
        p.setClipPath(clip)
        if self.joining and not self.order:
            p.setOpacity(p.opacity() * (0.25 if self.is_video else 0.6))
        if image is not None and not image.isNull():
            # Llena el hueco; lo que sobra se recorta por abajo o por los lados
            k = max(r.width() / image.width(), r.height() / image.height())
            w, h = r.width() / k, r.height() / k
            p.drawImage(r, image, QRectF((image.width() - w) / 2, 0, w, h))
        elif image is not None:
            p.drawPixmap(r.center().toPoint() - QPoint(13, 13), icons.pixmap("image", "control", 26))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 42), 1))
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)
        if self.is_video:
            self._paint_duration(p, r)
        if self._badge.value > 0 and self.order:
            t = self._badge.value
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor("accent"))
            p.drawEllipse(QRectF(22 - 14 * t, 22 - 14 * t, 28 * t, 28 * t))
            p.setPen(qcolor("on_accent"))
            p.setFont(head_font(15, 600))
            p.drawText(QRectF(8, 9, 28, 28), Qt.AlignmentFlag.AlignCenter, str(self.order))
        self._paint_caption(p, r)
        p.end()

    def _paint_duration(self, p: QPainter, r: QRectF) -> None:
        seconds = int(self.entry.get("duration") or 0)
        text = f"{seconds // 60}:{seconds % 60:02d}"
        p.setFont(head_font(12))
        w = p.fontMetrics().horizontalAdvance(text) + 28
        box = QRectF(r.right() - w - 6, r.bottom() - 26, w, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor("float"))
        p.drawRoundedRect(box, 3, 3)
        p.drawPixmap(box.topLeft() + QPoint(6, 4), icons.pixmap("play", "float_text", 12))
        p.setPen(qcolor("float_text"))
        p.drawText(box.adjusted(22, 1, 0, 0), Qt.AlignmentFlag.AlignVCenter, text)

    def _paint_caption(self, p: QPainter, r: QRectF) -> None:
        hidden = 0.0 if self.joining else self._point.value
        if hidden >= 1:
            return  # en su lugar están los botones
        p.setOpacity(p.opacity() * (1 - hidden))
        box = QRectF(0, r.bottom() + 5, r.width(), 24)
        when = format_when(self.entry.get("created"))
        p.setFont(ui_font(12, 600))
        full = p.fontMetrics().horizontalAdvance(self.label)
        p.setFont(ui_font(12))
        need = p.fontMetrics().horizontalAdvance(when) + 8
        if box.width() - need < min(full, 60):
            when, need = "", 0
        p.setFont(ui_font(12, 600))
        label = p.fontMetrics().elidedText(self.label, Qt.TextElideMode.ElideRight, int(box.width() - need))
        p.setPen(qcolor("text"))
        p.drawText(box, Qt.AlignmentFlag.AlignVCenter, label)
        x = p.fontMetrics().horizontalAdvance(label) + 8
        p.setFont(ui_font(12))
        p.setPen(qcolor("text2"))
        p.drawText(box.adjusted(x, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, when)


# --- mosaico -------------------------------------------------------------------------
def arrange(ratios: list[float], width: float) -> list[QRect]:
    """Filas que llenan el ancho sin deformar las capturas."""
    out: list[QRect] = []
    grow = 1 + min(0.6, max(0.0, width / 684 - 1) * 0.35)  # en ventanas anchas, algo más grandes
    i, row, y = 0, 0, 6
    while i < len(ratios):
        goal = ROWS[min(row, 2)] * grow
        total, n = 0.0, 0
        while i + n < len(ratios):
            a = ratios[i + n]
            if n and (total + a) * goal + GAP * n > width * 1.12:
                break
            total, n = total + a, n + 1
            if total * goal + GAP * (n - 1) >= width * 0.94:
                break
        full = (width - GAP * (n - 1)) / total
        height = round(goal if full > goal * 1.35 else full)
        x = float(SIDE)
        for a in ratios[i:i + n]:
            w = round(a * height)
            out.append(QRect(round(x), y, w, height + CAPTION))
            x += w + GAP
        i, row, y = i + n, row + 1, y + height + CAPTION
    return out


class Mosaic(QScrollArea):
    join_changed = Signal(list)  # capturas elegidas para unir, en orden

    def __init__(self, connect, parent: QWidget | None = None):
        """`connect(tarjeta)`: une las señales de cada captura nueva con la aplicación."""
        super().__init__(parent)
        self.setObjectName("plain")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._connect = connect
        self.thumbs = Thumbnails(self)
        self.thumbs.ready.connect(self._thumb_ready)
        self.board = _Board(self)
        self.setWidget(self.board)
        self.cards: list[RecentCard] = []
        self.joining = False
        self.chosen: list[str] = []
        self.room = 0  # hueco al final, para que la barra de unir no tape nada
        self._from: list[QRect] = []
        self._to: list[QRect] = []
        self._move = Tween(self, self._moved, ENTER)

    def set_items(self, items: list[dict]) -> None:
        old = {card.path: card for card in self.cards}
        first = not self.cards
        self.cards = []
        for entry in items:
            path = str(entry.get("path") or "")
            if not path or any(card.path == path for card in self.cards):
                continue
            card = old.pop(path, None)
            if card is None:
                card = RecentCard(entry, self.thumbs, self.board)
                card.pointed.connect(self.board.point)
                card.toggled.connect(self.toggle)
                self._connect(card)
                card.show()
                if not first:
                    card.appear()
            else:
                card.set_entry(entry)
            self.cards.append(card)
        for card in old.values():
            if self.board.pointed is card:
                self.board.point(None)
            card.hide()
            card.deleteLater()
        self.thumbs.forget({str(c.entry.get("thumb") or c.path) for c in self.cards})
        self.chosen = [p for p in self.chosen if any(c.path == p for c in self.cards)]
        self._sync_join()
        self.arrange(animate=not first)

    def arrange(self, animate: bool = False) -> None:
        width = self.viewport().width() - 2 * SIDE + 8
        self._to = arrange([card.ratio for card in self.cards], max(200, width))
        self.board.setFixedSize(self.viewport().width(), max([r.bottom() + 1 for r in self._to], default=0) + self.room)
        known = {card: card.geometry() for card in self.cards}
        # Las nuevas nacen ya en su sitio; las demás se deslizan
        self._from = [known[c] if known[c].width() > 100 and known[c].x() else to for c, to in zip(self.cards, self._to)]
        if animate and self._from != self._to:
            self._move.go(1.0, 0.0)
        else:
            self._move.jump(1.0)

    def _moved(self, t: float) -> None:
        for card, a, b in zip(self.cards, self._from, self._to):
            card.setGeometry(*(round(u + (v - u) * t) for u, v in zip(a.getRect(), b.getRect())))
        self.board.follow()

    def _thumb_ready(self, path: str) -> None:
        for card in self.cards:
            if str(card.entry.get("thumb") or card.path) == path:
                card.update()

    # --- elegir para unir -----------------------------------------------------------
    def start_join(self, first: str = "") -> None:
        self.joining = True
        first = os.path.normcase(os.path.normpath(first)) if first else ""
        self.chosen = [c.path for c in self.cards
                       if first and not c.is_video and os.path.normcase(os.path.normpath(c.path)) == first]
        self.room = 64
        self.arrange()
        self._sync_join()

    def end_join(self) -> None:
        self.joining, self.chosen, self.room = False, [], 0
        self.arrange()
        self._sync_join()

    def toggle(self, path: str) -> None:
        if path in self.chosen:
            self.chosen.remove(path)
        else:
            self.chosen.append(path)
        self._sync_join()

    def _sync_join(self) -> None:
        for card in self.cards:
            card.set_joining(self.joining, self.chosen.index(card.path) + 1 if card.path in self.chosen else 0)
        self.join_changed.emit(list(self.chosen))

    # --- eventos ----------------------------------------------------------------------
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.arrange()


class _Board(QWidget):
    """Donde están las capturas; pinta las esquinas que siguen al ratón."""

    def __init__(self, area: Mosaic):
        super().__init__()
        self.setObjectName("plain")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.pointed: RecentCard | None = None
        self._glide = Glide(self)

    def point(self, card: RecentCard | None) -> None:
        if card is self.pointed:
            return
        old, self.pointed = self.pointed, card
        if old is not None:
            old.set_pointed(False)
        if card is None:
            self._glide.to(QRectF(), animate=False)
        else:
            card.set_pointed(True)
            self._glide.to(self._around(card))

    @staticmethod
    def _around(card: RecentCard) -> QRectF:
        return card.photo().translated(card.pos()).adjusted(-4.5, -4.5, 4.5, 4.5)

    def follow(self) -> None:
        if self.pointed is not None:
            self._glide.to(self._around(self.pointed), animate=False)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.point(None)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.pointed is None or self._glide.rect.isEmpty():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        paint_corners(p, self._glide.rect, "frame", 3, 15)
        p.end()
