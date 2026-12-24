import re
import sqlite3

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from data.chat import reply, unpack_reply
from ui.styles import THEMES, text_primary_for

from .gemini_task import GeminiTask
from .pages import MarkMotion
from .widgets import divider, label


class Timeline(QWidget):
    def __init__(self, thread):
        super().__init__()
        self.thread = thread
        self.entries = []
        self.scroll = QPropertyAnimation(thread.verticalScrollBar(), b"value", self)
        self.scroll.setDuration(225)
        self.scroll.setEasingCurve(QEasingCurve.OutCubic)
        self.motion = MarkMotion(self)
        self.preview = label("", size=14)
        self.preview.setParent(thread.viewport())
        self.preview.setWordWrap(True)
        self.preview.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.preview.setMaximumWidth(320)
        self.preview.hide()
        self.hide()
        thread.verticalScrollBar().rangeChanged.connect(self._range)
        self.setMouseTracking(True)
        self.setFixedWidth(78)
        self.setCursor(Qt.PointingHandCursor)

    def _range(self, low, high):
        self.setVisible(high > low)
        if high <= low:
            self.preview.hide()

    def positions(self):
        step = min(14, (self.height() - 12) / max(1, len(self.entries)))
        top = (self.height() - step * (len(self.entries) - 1)) / 2
        return [round(top + i * step) for i in range(len(self.entries))]

    def nearest(self, pos):
        coords = self.positions()
        if coords:
            n = min(range(len(coords)), key=lambda i: abs(coords[i] - pos.y()))
            if abs(coords[n] - pos.y()) <= 16:
                return self.entries[n]
        return None

    def mouseMoveEvent(self, event):
        entry = self.nearest(event.position())
        coords = self.positions()
        spacing = (coords[-1] - coords[0]) / (len(coords) - 1) if len(coords) > 1 else 1
        self.motion.focus(
            (event.position().y() - coords[0]) / max(0.1, spacing)
            if entry and len(coords) > 1
            else 0
            if entry
            else None
        )
        if entry:
            theme = self.window().theme
            palette = THEMES[theme]
            self.preview.setStyleSheet(
                f"background:{palette['bg2']};color:{text_primary_for(theme)};"
                "border:1px solid rgba(132,150,170,85);padding:10px;border-radius:10px;font-size:14px"
            )
            self.preview.setText(entry[0])
            self.preview.adjustSize()
            self.preview.move(
                max(0, self.thread.viewport().width() - self.preview.width() - 4),
                max(
                    0,
                    min(
                        self.height() - self.preview.height(),
                        int(event.position().y()) - self.preview.height() // 2,
                    ),
                ),
            )
            self.preview.show()
            self.preview.raise_()
        else:
            self.preview.hide()
        self.update()

    def mousePressEvent(self, event):
        entry = self.nearest(event.position())
        if entry:
            bar = self.thread.verticalScrollBar()
            self.scroll.stop()
            self.scroll.setStartValue(bar.value())
            self.scroll.setEndValue(max(0, min(entry[1].y() - 8, bar.maximum())))
            self.scroll.start()

    def leaveEvent(self, event):
        self.motion.focus(None)
        self.preview.hide()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(Qt.NoPen)
        for i, y in enumerate(self.positions()):
            proximity = self.motion.values.get(i, 0)
            width = round(11 + 28 * proximity)
            accent = THEMES[getattr(self.window(), "theme", "navy")]["accent"]
            painter.setBrush(QColor(accent if proximity > 0.6 else "#83929e"))
            painter.drawRoundedRect(65 - width, y - 1, width, 2 + round(proximity), 1, 1)


class ChatPage(QWidget):
    saved = Signal()
    reflection = Signal(object, str, str)

    def __init__(self, history, key_loader, message, send):
        super().__init__()
        self.history = history
        self.key_loader = key_loader
        self.message = message
        self.send = send
        self.pending = None
        self.thread = QScrollArea(widgetResizable=True, accessibleName="Диалог с Gemini")
        self.body = QWidget()
        self.thread.setFrameShape(QScrollArea.NoFrame)
        self.thread.setWidget(self.body)
        self.thread.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bubbles = []
        self.thread.viewport().installEventFilter(self)
        self.typing = QTimer(self, interval=340)
        self.typing.timeout.connect(self._thinking)
        self.dots = 0
        self.rows = QVBoxLayout(self.body)
        self.rows.setSpacing(14)
        self.rows.addStretch()
        self.marks = Timeline(self.thread)
        self.status = label("", size=13, muted=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(34, 6, 34, 4)
        self.message.setToolTip(
            "Обсуждения идей сохраняются в блокнотах. Gemini получает вопрос, каталог и до 6 последних обменов. При чтении также передаются выделение и фрагменты книги."
        )
        pane = QHBoxLayout()
        pane.addWidget(self.thread, 1)
        pane.addWidget(self.marks)
        layout.addLayout(pane, 1)
        self.status.setAlignment(Qt.AlignCenter)
        layout.addWidget(divider())
        layout.addWidget(self.status)
        try:
            rows = history.messages(all_books=True, limit=50)
        except sqlite3.Error:
            self.status.setText("Не удалось открыть переписку.")
        else:
            for _, request, response, _, image in reversed(rows):
                self._append(request, response, image)
            if not rows:
                self.status.setText("Спросите, с какой книги начать или что почитать дальше.")

    def _thinking(self):
        self.dots = self.dots % 3 + 1
        self.status.setText("Gemini готовит ответ" + "." * self.dots)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            for bubble in self.bubbles:
                self._fit(bubble)
        return False

    def _fit(self, bubble):
        limit = max(180, min(850, self.thread.viewport().width() - 46))
        doc = bubble.document()
        doc.setTextWidth(limit)
        width = min(limit, max(76, int(doc.idealWidth()) + 3))
        bubble.setFixedWidth(width)
        doc.setTextWidth(width)
        bubble.setFixedHeight(int(doc.size().height()) + 3)

    def _bubble(self, text, mine):
        bubble = QTextBrowser()
        bubble.setFocusPolicy(Qt.NoFocus)
        bubble.setPlainText(text)
        bubble.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        bubble.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        bubble.document().setDocumentMargin(16)
        bubble.setObjectName("myMessage" if mine else "answer")
        self.rows.insertWidget(self.rows.count() - 1, bubble, 0, Qt.AlignRight if mine else Qt.AlignLeft)
        self.bubbles.append(bubble)
        bubble.ensurePolished()
        self._fit(bubble)
        return bubble

    def _question(self, request):
        request = re.sub(r"^[^\n]+ · \d+\n", "", request)
        target = self._bubble(request, True)
        self.marks.entries.append((" ".join(request.split())[:95], target))
        self.marks.update()
        self.follow()

    def _append(self, request, response, image=None):
        self._question(request)
        self._answer(response, image)

    def _answer(self, response, image=None):
        self._bubble(response, False)
        if image:
            pix = QPixmap()
            if pix.loadFromData(image):
                picture = QLabel()
                picture.setPixmap(pix.scaled(720, 460, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.rows.insertWidget(self.rows.count() - 1, picture, 0, Qt.AlignLeft)
        self.follow()

    def follow(self):
        self.marks.scroll.stop()
        for delay in (0, 55, 160):
            QTimer.singleShot(delay, self, self.scroll_end)

    def scroll_end(self):
        bar = self.thread.verticalScrollBar()
        bar.setValue(bar.maximum())

    def submit(self, books, book_id=None, source=None, topics=()):
        question = self.message.text().strip()
        if self.pending is not None:
            return
        if not question:
            self.status.setText("Введите вопрос.")
            self.message.setFocus()
            return
        try:
            key = self.key_loader()
            previous = [tuple(row)[:4] for row in self.history.messages(book_id)]
        except (sqlite3.Error, ValueError, OSError):
            self.status.setText("Не удалось загрузить ключ или историю чата.")
            return
        if not key:
            self.status.setText("Добавьте ключ Gemini в настройках.")
            return
        excerpt = ""
        if source:
            _, _, _, parts, index, start, end = source
            excerpt = parts[index][start:end]
        shown = f"«{excerpt}»\n{question}" if excerpt else question
        self.pending = (shown, book_id, question)
        self._question(shown)
        self.message.clear()
        self.typing.start()
        self.message.setEnabled(False)
        self.send.setEnabled(False)
        self.status.setText("Gemini готовит ответ…")
        if topics:
            task = GeminiTask(lambda: reply(question, books, previous, key, source, topics=topics))
        else:
            task = GeminiTask(reply, question, books, previous, key, source)
        task.signals.finished.connect(self._finished)
        QThreadPool.globalInstance().start(task)
        return True

    @Slot(object, str)
    def _finished(self, result, error):
        question, book_id, original = self.pending
        self.typing.stop()
        self.pending = None
        self.message.setEnabled(True)
        self.send.setEnabled(True)
        if error:
            self._answer(error)
            self.message.setText(original)
            self.status.setText("Не удалось получить ответ. Можно повторить вопрос.")
            return
        response, model, image, note = unpack_reply(result)
        self._answer(response, image)
        if note:
            self.reflection.emit(book_id, *note)
        self.status.setText("Размышление · " + note[0] if note else "")
        self.send.setToolTip(f"Отправить · последняя модель {model}")
        try:
            self.history.add("chat", question, response, book_id=book_id, image=image)
            self.saved.emit()
        except sqlite3.Error:
            self.status.setText("Ответ получен, но сохранить его в истории не удалось.")
