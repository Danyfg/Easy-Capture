"""Ventana para unir varias capturas: se eligen en orden y se ve cómo quedan."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QVBoxLayout, QWidget,
)

from .. import joiner, winapi
from . import dialogs, icons
from .widgets import ComboBox, ToggleRow, make_button, make_label

THUMB = QSize(132, 88)
PREVIEW = QSize(360, 400)
GAPS = (("Sin separación", 0), ("Pequeña", 12), ("Mediana", 32), ("Grande", 64))
_QSS = """
QListWidget { background-color: #0A0D14; border: 1px solid #283046; border-radius: 10px; padding: 6px; }
QListWidget::item { border: none; border-radius: 8px; padding: 4px; color: #8E98AF; }
QListWidget::item:hover { background-color: #1B2130; }
"""


class JoinDialog(QDialog):
    def __init__(self, entries: list[dict], selected: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Unir capturas — Easy Capture")
        self.setStyleSheet(_QSS)
        self.chosen: list[str] = []  # en el orden en que se unirán
        self._images: dict[str, QImage] = {}  # reducidas, para enseñarlas
        self._sizes: dict[str, tuple[int, int]] = {}
        self._items: dict[str, QListWidgetItem] = {}
        self._pending: list[str] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(make_label("Haz clic en las capturas en el orden en que quieres unirlas.", "muted", self))
        body = QHBoxLayout()
        body.setSpacing(14)
        self.list = QListWidget(self)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setIconSize(THUMB)
        self.list.setGridSize(QSize(THUMB.width() + 16, THUMB.height() + 36))
        self.list.setMinimumWidth(3 * (THUMB.width() + 16) + 34)
        self.list.itemClicked.connect(lambda item: self.toggle(item.data(Qt.ItemDataRole.UserRole)))
        body.addWidget(self.list, 1)
        side = QVBoxLayout()
        side.setSpacing(8)
        self.preview = QLabel(self)
        self.preview.setFixedSize(PREVIEW)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet("background-color: #0A0D14; border-radius: 10px; color: #8E98AF; padding: 8px;")
        side.addWidget(self.preview)
        self.info = make_label("", "groupDesc", self, wrap=True)
        self.info.setFixedWidth(PREVIEW.width())
        side.addWidget(self.info)
        side.addStretch(1)
        body.addLayout(side)
        lay.addLayout(body, 1)

        options = QHBoxLayout()
        options.setSpacing(10)
        self.combo_way = self._combo((("Una debajo de otra", True), ("Una al lado de otra", False)), 190)
        self.combo_gap = self._combo(GAPS, 160)
        self.combo_back = self._combo([(name, key) for key, (name, _c) in joiner.BACKGROUNDS.items()], 150)
        for text, combo in (("Colocar", self.combo_way), ("Separación", self.combo_gap), ("Fondo", self.combo_back)):
            options.addWidget(make_label(text, "fieldLabel", self))
            options.addWidget(combo)
            options.addSpacing(6)
        self.same = ToggleRow("Igualar tamaño", False, "Amplía las más estrechas (o bajas) hasta igualar a la mayor.")
        self.same.toggled.connect(lambda _on: self._refresh())
        options.addWidget(self.same)
        options.addStretch(1)
        lay.addLayout(options)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        add = make_button("Añadir archivos…", "secondaryBtn", "folder", "#DCE3F5", 16, self)
        add.setAutoDefault(False)
        add.clicked.connect(self._add_files)
        foot.addWidget(add)
        foot.addStretch(1)
        cancel = make_button("Cancelar", "secondaryBtn", parent=self)
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        self.btn_join = make_button("Unir", "primaryBtnSmall", "join", "#FFFFFF", 16, self)
        self.btn_join.setDefault(True)
        self.btn_join.clicked.connect(self.accept)
        foot.addWidget(self.btn_join)
        lay.addLayout(foot)

        # Leer cada miniatura tarda un poco: la ventana sale ya y se van llenando
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._load_next)
        for entry in entries:
            if entry.get("kind") != "video" and entry.get("path"):
                self._add(os.path.normpath(entry["path"]))
        if selected:
            self.toggle(os.path.normpath(selected))
        self._refresh()
        self.resize(self.sizeHint().width(), 620)

    def _combo(self, options, width: int) -> ComboBox:
        combo = ComboBox(self)
        for name, value in options:
            combo.addItem(name, value)
        combo.setFixedWidth(width)
        combo.currentIndexChanged.connect(lambda _i: self._refresh())
        return combo

    # --- capturas disponibles ------------------------------------------------------
    def _add(self, path: str) -> bool:
        if path in self._items:
            return True
        size = QImageReader(path).size()
        if not size.isValid() or size.isEmpty():
            return False
        self._sizes[path] = size.width(), size.height()
        item = QListWidgetItem(f"{size.width()} × {size.height()}")
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setToolTip(os.path.basename(path))
        item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._items[path] = item
        self.list.addItem(item)
        self._draw_item(path)
        self._pending.append(path)
        self._timer.start(0)
        return True

    def _load_next(self) -> None:
        if not self._pending:
            self._timer.stop()
            return
        # Las elegidas, primero: son las que salen en la vista previa
        path = next((p for p in self._pending if p in self.chosen), self._pending[0])
        self._pending.remove(path)
        reader = QImageReader(path)
        w, h = self._sizes[path]
        # Suficiente para la vista previa sin guardar en memoria todas las capturas enteras
        if max(w, h) > 800:
            reader.setScaledSize(QSize(w, h).scaled(800, 800, Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1)))
        image = reader.read()
        if not image.isNull():
            self._images[path] = image
        self._draw_item(path)
        if path in self.chosen:
            self._refresh()

    def _draw_item(self, path: str) -> None:
        pm = QPixmap(THUMB * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(QColor("#151924"))
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        box = QRectF(0, 0, THUMB.width(), THUMB.height())
        image = self._images.get(path)
        if image is None:
            p.drawPixmap(box.center() - QRectF(0, 0, 24, 24).center(), icons.pixmap("image", "#657089", 24, 1.7))
        else:
            size = image.size().scaled(THUMB, Qt.AspectRatioMode.KeepAspectRatio)
            r = QRectF(0, 0, size.width(), size.height())
            r.moveCenter(box.center())
            p.drawImage(r, image)
        if path in self.chosen:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(93, 124, 255, 60))
            p.drawRect(box)
            badge = QRectF(6, 6, 26, 26)
            p.setBrush(QColor("#5D7CFF"))
            p.drawEllipse(badge)
            p.setPen(QColor("#FFFFFF"))
            font = p.font()
            font.setBold(True)
            p.setFont(font)
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(self.chosen.index(path) + 1))
        p.end()
        self._items[path].setIcon(QIcon(pm))

    def _add_files(self) -> None:
        files, _filter = QFileDialog.getOpenFileNames(
            self, "Añadir imágenes", "", "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp)")
        bad = []
        for path in map(os.path.normpath, files):
            if not self._add(path):
                bad.append(os.path.basename(path))
            elif path not in self.chosen:
                self.toggle(path)
        if bad:
            dialogs.show_warning(self, "No se pudo abrir", "No se han podido leer estas imágenes:\n\n" + "\n".join(bad))

    # --- elección y vista previa ---------------------------------------------------
    def toggle(self, path: str) -> None:
        if path not in self._items:
            return
        if path in self.chosen:
            self.chosen.remove(path)
            self._draw_item(path)
        else:
            self.chosen.append(path)
        for other in self.chosen:
            self._draw_item(other)  # los números han podido cambiar
        self._refresh()

    def options(self) -> dict:
        return {"vertical": self.combo_way.currentData(), "gap": self.combo_gap.currentData(),
                "same": self.same.isChecked(), "background": self.combo_back.currentData()}

    def _refresh(self) -> None:
        o = self.options()
        size, rects = joiner.layout([self._sizes[p] for p in self.chosen], o["vertical"], o["gap"], o["same"])
        problem = joiner.check(size)
        self.btn_join.setEnabled(len(self.chosen) >= 2 and not problem)
        self.info.setStyleSheet("color: #FFB454;" if problem else "")
        if len(self.chosen) < 2:
            self.info.setText("Elige al menos dos capturas.")
        else:
            self.info.setText(problem or f"{len(self.chosen)} capturas · {size[0]} × {size[1]} px")
        if not self.chosen:
            self.preview.setText("Aquí verás el resultado")
            return
        fit = QSize(*size).scaled(PREVIEW - QSize(16, 16), Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1))
        pm = QPixmap(fit * 2)
        color = joiner.BACKGROUNDS[o["background"]][1]
        pm.fill(QColor(color) if color else Qt.GlobalColor.transparent)
        k = pm.width() / size[0], pm.height() / size[1]
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for path, (x, y, w, h) in zip(self.chosen, rects):
            r = QRectF(x * k[0], y * k[1], w * k[0], h * k[1])
            if path in self._images:
                p.drawImage(r, self._images[path])
            else:
                p.fillRect(r, QColor("#232B3E"))
        p.end()
        pm.setDevicePixelRatio(2)
        self.preview.setPixmap(pm)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        winapi.set_dark_titlebar(int(self.winId()))
