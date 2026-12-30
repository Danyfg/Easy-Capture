"""Capturas fijadas: flotan encima de las demás ventanas."""
from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QMenu, QWidget

from ..i18n import tr
from . import theme
from .widgets import make_button, make_menu, menu_icon, round_menu

OPACITIES = (100, 80, 60, 40)
MIN_SIDE = 48


class PinWindow(QWidget):
    closed = Signal(object)
    copy_requested = Signal(object)
    edit_requested = Signal(str)
    close_all_requested = Signal()

    def __init__(self, image: QImage, path: str = ""):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(tr("Captura fijada — Easy Capture"))
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.image = image
        self.path = path
        self._grab: QPoint | None = None
        self._cache: QImage | None = None
        self.btn_close = make_button("", "icon", "close", self, tip=tr("Quitar"), color="float_text", size=16)
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_close.setStyleSheet(
            f"QPushButton {{ background-color: {theme.color('float')}; }}"
            f"QPushButton:hover {{ background-color: {theme.color('float_hi')}; }}")
        self.btn_close.clicked.connect(self.close)
        self.btn_close.hide()

        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self._dpr = screen.devicePixelRatio()
        room = screen.availableGeometry().size() * 0.6
        # A tamaño real, salvo que ocupe demasiado
        natural = self._size_at(1.0)
        self.zoom = min(1.0, room.width() / natural.width(), room.height() / natural.height())
        self.zoom = max(self.zoom, self._min_zoom())
        self.resize(self._size_at(self.zoom))

    def _size_at(self, zoom: float) -> QSize:
        return QSize(max(1, round(self.image.width() * zoom / self._dpr)),
                     max(1, round(self.image.height() * zoom / self._dpr)))

    def _min_zoom(self) -> float:
        """Que no se quede tan pequeña que no se pueda agarrar."""
        return min(1.0, MIN_SIDE * self._dpr / min(self.image.width(), self.image.height()))

    def set_zoom(self, zoom: float, anchor: QPoint | None = None) -> None:
        """Cambia el tamaño dejando quieto el punto `anchor` (de la ventana)."""
        side = 12000 * self._dpr / max(self.image.width(), self.image.height())
        zoom = max(self._min_zoom(), min(zoom, max(1.0, min(8.0, side))))
        anchor = anchor if anchor is not None else self.rect().center()
        fx, fy = anchor.x() / max(1, self.width()), anchor.y() / max(1, self.height())
        size = self._size_at(zoom)
        self.zoom = zoom
        self.setGeometry(self.x() + round(anchor.x() - fx * size.width()),
                         self.y() + round(anchor.y() - fy * size.height()), size.width(), size.height())
        self.update()

    def set_opacity(self, percent: int) -> None:
        self.setWindowOpacity(max(20, min(100, percent)) / 100)

    # --- eventos ----------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        target = self.size() * self.devicePixelRatioF()
        if self._cache is None or self._cache.size() != target:
            self._cache = self.image if self.image.size() == target else self.image.scaled(
                target, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p = QPainter(self)
        p.drawImage(QRectF(self.rect()), self._cache, QRectF(self._cache.rect()))
        if not self.image.hasAlphaChannel():
            p.setPen(QPen(theme.qcolor("accent"), 2))
            p.drawRect(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        p.end()

    def resizeEvent(self, event) -> None:  # noqa: N802
        self.btn_close.move(self.width() - self.btn_close.width() - 5, 5)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.setToolTip(tr("Arrastra para mover · Rueda: tamaño · Ctrl+rueda: transparencia · "
                           "Clic derecho: más opciones · Esc: cerrar"))
        self.btn_close.show()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.btn_close.hide()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._grab = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._grab is not None:
            self.move(event.globalPosition().toPoint() - self._grab)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._grab = None

    def wheelEvent(self, event) -> None:  # noqa: N802
        up = event.angleDelta().y() > 0
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_opacity(round(self.windowOpacity() * 100) + (10 if up else -10))
        elif event.angleDelta().y():
            self.set_zoom(self.zoom * (1.1 if up else 1 / 1.1), event.position().toPoint())
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() == Qt.Key.Key_C and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.copy_requested.emit(self.image)
        else:
            super().keyPressEvent(event)

    def build_menu(self) -> QMenu:
        menu = make_menu(self)
        menu.addAction(menu_icon("copy"), tr("Copiar imagen"), lambda: self.copy_requested.emit(self.image))
        if self.path:
            menu.addAction(menu_icon("pen"), tr("Abrir y editar"), lambda: self.edit_requested.emit(self.path))
        menu.addSeparator()
        menu.addAction(tr("Tamaño real"), lambda: self.set_zoom(1.0))
        sub = menu.addMenu(tr("Opacidad"))
        round_menu(sub)
        for percent in OPACITIES:
            sub.addAction(f"{percent} %", lambda v=percent: self.set_opacity(v))
        menu.addSeparator()
        menu.addAction(menu_icon("close"), tr("Quitar"), self.close)
        menu.addAction(tr("Quitar todas"), self.close_all_requested.emit)
        return menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.build_menu().exec(event.globalPos())

    def closeEvent(self, event) -> None:  # noqa: N802
        self.closed.emit(self)
        super().closeEvent(event)


class PinManager(QObject):
    copy_requested = Signal(object)
    edit_requested = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.pins: list[PinWindow] = []

    def pin(self, image: QImage, path: str = "") -> PinWindow:
        window = PinWindow(image, path)
        window.closed.connect(lambda w: w in self.pins and self.pins.remove(w))
        window.copy_requested.connect(self.copy_requested.emit)
        window.edit_requested.connect(self.edit_requested.emit)
        window.close_all_requested.connect(self.close_all)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area, step = screen.availableGeometry(), 30 * (len(self.pins) % 8)
        window.move(area.x() + (area.width() - window.width()) // 2 + step,
                    area.y() + (area.height() - window.height()) // 2 + step)
        self.pins.append(window)
        window.show()
        window.raise_()
        return window

    def set_visible(self, visible: bool) -> None:
        """Se esconden mientras se captura una ventana: saldrían encima."""
        for window in self.pins:
            window.setVisible(visible)

    def close_all(self) -> None:
        for window in list(self.pins):
            window.close()
