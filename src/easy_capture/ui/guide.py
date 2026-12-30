"""Tutoriales, dentro de la ventana principal: cada lección se abre y va señalando sus pasos.

El texto está en guide_text.py. El escritorio en miniatura de la izquierda enseña el paso señalado.
"""
from __future__ import annotations

import html
import re

from PySide6.QtCore import QCoreApplication, QEvent, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout,
    QWidget,
)

from .. import config
from ..i18n import tr
from . import icons, theme
from .guide_text import Lesson, Topic, topics
from .motion import Glide, Tween, reduced, swap
from .theme import head_font, qcolor
from .widgets import KeyCaps, combo_text, make_button, make_label

INSET, WIDE = 24, 700  # margen y ancho máximo del texto: más largo cansa


def rich(text: str) -> str:
    """**negrita** y [[teclas]] como HTML, con los colores del tema."""
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(text))
    key = (f"<span style=\"background-color:{theme.COLORS['sunk']}; font-family:'{head_font(14).family()}';\">"
           "&nbsp;%s&nbsp;</span>")
    return re.sub(r"\[\[(.+?)\]\]", lambda m: key % combo_text(m[1]).replace(" ", "&nbsp;"), out)


def plain(text: str) -> str:
    return re.sub(r"\*\*|\[\[|\]\]", "", text)


class _Head(QAbstractButton):
    """Título de una lección: al pulsarlo se abre o se cierra."""

    def __init__(self, text: str, parent: QWidget):
        super().__init__(parent)
        self.setText(text)
        self.setAccessibleName(text)
        self.setCheckable(True)
        self.setFixedHeight(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.caps = KeyCaps("", back="panel", parent=self)
        self.caps.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._turn = Tween(self, lambda _v: self.update())
        self.toggled.connect(lambda on: self._turn.go(float(on)))

    def set_combo(self, combo: str) -> None:
        self.caps.set_combo(combo)
        self.caps.setVisible(bool(combo))
        self._place()

    def _place(self) -> None:
        self.caps.move(self.width() - INSET - 34 - self.caps.width(), (self.height() - self.caps.height()) // 2)

    def resizeEvent(self, _event) -> None:  # noqa: N802
        self._place()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect())
        if self.underMouse():
            p.fillRect(r, qcolor("panel"))
        p.fillRect(QRectF(INSET, 0, r.width() - 2 * INSET, 1), qcolor("line"))
        p.setFont(head_font(17, 600))
        p.setPen(qcolor("text"))
        p.drawText(r.adjusted(INSET, 1, -INSET - 30, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        p.save()
        p.translate(r.width() - INSET - 10, r.height() / 2)
        p.rotate(180 * self._turn.value)
        p.drawPixmap(-9, -9, icons.pixmap("chevron-down", "text2", 18))
        p.restore()
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(qcolor("frame"), 2))
            p.drawRoundedRect(r.adjusted(INSET - 10, 4, -INSET + 10, -4), 4, 4)
        p.end()


class _Steps(QWidget):
    """Pasos numerados. El bloque amarillo está en el que se enseña; avanza solo una vez, sin volver a empezar."""

    shown = Signal(str)  # escena del paso señalado

    def __init__(self, steps: tuple[tuple[str, str], ...], parent: QWidget | None = None):
        super().__init__(parent)
        self.steps = steps
        self.current = 0
        self._glide = Glide(self)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.labels: list[QLabel] = []
        for text, _scene in steps:
            label = make_label(rich(text), parent=self, wrap=True)
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setAccessibleName(plain(text))
            label.setContentsMargins(0, 6, 0, 6)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.labels.append(label)
        self.setMouseTracking(True)
        self._next = QTimer(self)
        self._next.setSingleShot(True)
        self._next.timeout.connect(self._advance)

    def recolor(self) -> None:
        for label, (text, _scene) in zip(self.labels, self.steps):
            label.setText(rich(text))

    def _rows(self, width: int) -> list[QRect]:
        """Sitio de cada paso: el alto que pida su texto con el ancho que hay."""
        out, y, room = [], 2, max(120, min(WIDE, width - 2 * INSET - 40))
        for label in self.labels:
            out.append(QRect(INSET + 40, y, room, max(36, label.heightForWidth(room))))
            y += out[-1].height()
        return out

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._rows(width)[-1].bottom() + 3

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(WIDE, self.heightForWidth(WIDE + 2 * INSET + 40))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, 36 * len(self.labels) + 4)

    def play(self) -> None:
        self.show_step(0)
        self._wait()

    def stop(self) -> None:
        self._next.stop()

    def _wait(self) -> None:
        self._next.stop()
        if self.current < len(self.steps) - 1 and not reduced():
            self._next.start(1500 + 50 * len(plain(self.steps[self.current][0])))  # lo que se tarda en leerlo

    def _advance(self) -> None:
        if self.isVisible():
            self.show_step(self.current + 1)
            self._wait()

    def show_step(self, index: int) -> None:
        self.current = index
        self._glide.to(self._badge(index))
        self.update()
        self.shown.emit(self.steps[index][1])

    def _badge(self, index: int) -> QRectF:
        return QRectF(INSET, self.labels[index].y() + 4, 26, 26)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        y = event.position().y()
        index = next((i for i, label in enumerate(self.labels) if label.y() <= y < label.y() + label.height()), None)
        if index is not None and index != self.current:
            self.stop()
            self.show_step(index)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        for label, rect in zip(self.labels, self._rows(self.width())):
            label.setGeometry(rect)
        self._glide.to(self._badge(self.current), animate=False)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(len(self.labels)):
            p.setBrush(qcolor("panel"))
            p.drawRoundedRect(self._badge(i), 4, 4)
        p.setBrush(qcolor("accent"))
        p.drawRoundedRect(self._glide.rect, 4, 4)
        for i in range(len(self.labels)):
            p.setFont(head_font(14, 600 if i == self.current else 500))
            p.setPen(qcolor("on_accent" if i == self.current else "text2"))
            p.drawText(self._badge(i).adjusted(0, 1, 0, 1), Qt.AlignmentFlag.AlignCenter, str(i + 1))
        p.end()


class _KeyTable(QWidget):
    """Qué hace cada tecla, en dos columnas."""

    def __init__(self, keys: tuple[tuple[str, str], ...], parent: QWidget | None = None):
        super().__init__(parent)
        self.caps: list[KeyCaps] = []
        grid = QGridLayout(self)
        grid.setContentsMargins(INSET, 4, INSET, 4)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        rows = (len(keys) + 1) // 2
        for i, (name, combo) in enumerate(keys):
            caps = KeyCaps(combo, back="panel")
            self.caps.append(caps)
            row, col = i % rows, 3 * (i // rows)
            grid.addWidget(make_label(name), row, col)
            grid.addWidget(caps, row, col + 1, Qt.AlignmentFlag.AlignLeft)
        for col, width in ((0, 190), (3, 190)):
            grid.setColumnMinimumWidth(col, width)
        grid.setColumnMinimumWidth(2, 24)
        grid.setColumnStretch(5, 1)


class _LessonBox(QWidget):
    opened = Signal(object)
    shown = Signal(str)
    action = Signal(str)

    def __init__(self, lesson: Lesson, parent: QWidget | None = None):
        super().__init__(parent)
        self.lesson = lesson
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.head = _Head(lesson.title, self)
        self.head.clicked.connect(lambda: self.opened.emit(self))
        lay.addWidget(self.head)
        self.body = QWidget(self)
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 16)
        bl.setSpacing(10)
        self.steps = self.table = None
        if lesson.steps:
            self.steps = _Steps(lesson.steps)
            self.steps.shown.connect(self.shown)
            bl.addWidget(self.steps)
        keys = tuple((tr(text), "") for text in config.HOTKEY_LABELS.values()) if lesson.all_hotkeys else lesson.keys
        if keys:
            self.table = _KeyTable(keys)
            bl.addWidget(self.table)
        self.buttons = []
        if lesson.actions:
            row = QHBoxLayout()
            row.setContentsMargins(INSET + (40 if lesson.steps else 0), 0, INSET, 0)
            row.setSpacing(8)
            for i, (text, order) in enumerate(lesson.actions):
                btn = make_button(text, "tinted" if i == 0 else "flat")
                btn.clicked.connect(lambda _=False, o=order: self.action.emit(o))
                self.buttons.append(btn)
                row.addWidget(btn)
            row.addStretch(1)
            bl.addLayout(row)
        self.body.hide()
        lay.addWidget(self.body)

    @property
    def is_open(self) -> bool:
        return not self.body.isHidden()

    def set_open(self, on: bool) -> None:
        self.head.setChecked(on)
        self.body.setVisible(on)
        if self.steps and not on:
            self.steps.stop()

    def play(self) -> None:
        if self.steps:
            self.steps.play()
        else:
            self.shown.emit("keys")


class _TopicPage(QScrollArea):
    shown = Signal(str)
    action = Signal(str)
    next_requested = Signal()

    def __init__(self, topic: Topic, following: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("plain")
        self.setProperty("ground", "bg")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("plain")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 4, 0, 16)
        lay.setSpacing(0)
        self.boxes = [_LessonBox(lesson) for lesson in topic.lessons]
        for box in self.boxes:
            box.opened.connect(self._toggle)
            box.shown.connect(self.shown)
            box.action.connect(self.action)
            lay.addWidget(box)
        lay.addSpacing(12)
        self.btn_next = None
        if following:
            row = QHBoxLayout()
            row.setContentsMargins(INSET - 9, 0, INSET, 0)
            self.btn_next = make_button(tr("Siguiente: {following}", following=following), "flat", "chevron-right")
            self.btn_next.clicked.connect(self.next_requested)
            row.addWidget(self.btn_next)
            row.addStretch(1)
            lay.addLayout(row)
        lay.addStretch(1)
        self.setWidget(body)
        self.boxes[0].set_open(True)

    def current(self) -> _LessonBox | None:
        return next((box for box in self.boxes if box.is_open), None)

    def _toggle(self, chosen: _LessonBox) -> None:
        on = not chosen.is_open

        def change() -> None:
            for box in self.boxes:
                box.set_open(on and box is chosen)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)  # para fundir ya con lo recolocado

        swap(self, change)
        if on:
            chosen.play()
            self.ensureWidgetVisible(chosen, 0, 8)

    def set_hotkeys(self, combos: dict[str, str]) -> None:
        for box in self.boxes:
            box.head.set_combo(combos.get(box.lesson.hotkey, ""))
            if box.lesson.all_hotkeys:
                for caps, action in zip(box.table.caps, config.HOTKEY_LABELS):
                    caps.set_combo(combos.get(action, ""))

    def play(self) -> None:
        box = self.current()
        if box:
            box.play()

    def stop(self) -> None:
        for box in self.boxes:
            if box.steps:
                box.steps.stop()


class GuidePage(QStackedWidget):
    """Un tema por página. Avisa de la escena que toca (`shown`) y de los botones pulsados (`action`)."""

    shown = Signal(str)
    action = Signal(str)
    topic_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setProperty("ground", "bg")
        self.pages: dict[str, _TopicPage] = {}  # se crean al abrirlas, para no retrasar el arranque
        self._combos: dict[str, str] = {}
        theme.notifier.changed.connect(self._recolor)

    def _recolor(self) -> None:
        for page in self.pages.values():
            for box in page.boxes:
                if box.steps:
                    box.steps.recolor()

    def _page(self, key: str) -> _TopicPage:
        if key not in self.pages:
            all_topics = topics()
            index = next(i for i, topic in enumerate(all_topics) if topic.key == key)
            following = all_topics[index + 1] if index + 1 < len(all_topics) else None
            page = _TopicPage(all_topics[index], following.name if following else "")
            page.shown.connect(self.shown)
            page.action.connect(self.action)
            if following:
                page.next_requested.connect(lambda: self.topic_changed.emit(following.key))
            page.set_hotkeys(self._combos)
            self.pages[key] = page
            self.addWidget(page)
        return self.pages[key]

    def show_topic(self, key: str) -> None:
        self.stop()
        page = self._page(key)
        if page is not self.currentWidget():
            swap(self, lambda: self.setCurrentWidget(page), 1)
        page.verticalScrollBar().setValue(0)

    def play(self) -> None:
        self.currentWidget().play()

    def stop(self) -> None:
        for page in self.pages.values():
            page.stop()

    def set_hotkeys(self, settings: config.Settings, failures: dict[str, str]) -> None:
        """Las teclas que funcionan ahora mismo; las apagadas u ocupadas no se enseñan."""
        self._combos = {action: combo for action, combo in settings.hotkeys.items()
                        if settings.hotkeys_enabled and action not in failures}
        for page in self.pages.values():
            page.set_hotkeys(self._combos)
