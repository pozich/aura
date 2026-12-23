import sqlite3

from PySide6.QtCore import QThreadPool, Signal, Slot
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLineEdit, QListWidget, QSplitter, QTextBrowser, QVBoxLayout, QWidget,
)

from data.chat import reply
from .gemini_task import GeminiTask
from .widgets import label


class ChatPage(QWidget):
    saved = Signal()

    def __init__(self, history, key_loader, message, send):
        super().__init__()
        self.history = history
        self.key_loader = key_loader
        self.message = message
        self.send = send
        self.pending = None
        self.thread = QTextBrowser(accessibleName="Диалог с Gemini")
        self.thread.document().setDocumentMargin(20)
        self.thread.setPlaceholderText("Спросите, с какой книги начать или что почитать дальше.")
        self.status = label("", muted=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(68, 24, 68, 16)
        layout.addWidget(label("Чат с Gemini", size=24, bold=True))
        layout.addWidget(label(
            "Gemini получит ваш вопрос, до 6 последних реплик с ответами и названия, авторов "
            "и категории первых 100 книг. История сохраняется в вашем аккаунте.", muted=True,
        ))
        layout.addWidget(self.thread, 1)
        layout.addWidget(self.status)
        try:
            rows = history.list("chat", limit=50)
        except sqlite3.Error:
            self.status.setText("Не удалось открыть переписку.")
        else:
            for _, request, response, _ in reversed(rows):
                self._append(request, response)

    def _append(self, request, response):
        cursor = self.thread.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(f"Вы\n{request}\n\nGemini\n{response}\n\n")
        self.thread.setTextCursor(cursor)
        self.thread.ensureCursorVisible()

    def submit(self, books):
        question = self.message.text().strip()
        if self.pending is not None:
            return
        if not question:
            self.status.setText("Введите вопрос.")
            self.message.setFocus()
            return
        try:
            key = self.key_loader()
            previous = self.history.list("chat", limit=6)
        except (sqlite3.Error, ValueError, OSError):
            self.status.setText("Не удалось загрузить ключ или историю чата.")
            return
        if not key:
            self.status.setText("Добавьте ключ Gemini в настройках.")
            return
        self.pending = question
        self.message.setEnabled(False)
        self.send.setEnabled(False)
        self.status.setText("Gemini готовит ответ…")
        task = GeminiTask(reply, question, books, previous, key)
        task.signals.finished.connect(self._finished)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _finished(self, result, error):
        question = self.pending
        self.pending = None
        self.message.setEnabled(True)
        self.send.setEnabled(True)
        if error:
            self.status.setText(error)
            return
        response, model = result
        self._append(question, response)
        self.message.clear()
        self.status.setText(model)
        try:
            self.history.add("chat", question, response)
            self.saved.emit()
        except sqlite3.Error:
            self.status.setText("Ответ получен, но сохранить его в истории не удалось.")


class AiHistoryPage(QWidget):
    def __init__(self, history):
        super().__init__()
        self.history = history
        self.kinds = {"chat": "Чат", "analysis": "Анализ", "selection": "Подбор"}
        self.search = QLineEdit(placeholderText="Поиск по запросу или ответу")
        self.filter = QComboBox(accessibleName="Тип запроса")
        self.filter.addItem("Все запросы", None)
        for kind, title in self.kinds.items():
            self.filter.addItem(title, kind)
        controls = QHBoxLayout()
        controls.addWidget(self.search, 1)
        controls.addWidget(self.filter)
        self.items = QListWidget(accessibleName="Запросы")
        self.output = QTextBrowser(accessibleName="Сохранённый ответ")
        self.output.document().setDocumentMargin(20)
        panes = QSplitter()
        panes.addWidget(self.items)
        panes.addWidget(self.output)
        panes.setSizes([420, 900])
        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(panes)
        self.search.textChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.items.currentRowChanged.connect(self._show)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        self.items.clear()
        self.output.clear()
        try:
            self.rows = self.history.list(self.filter.currentData(), self.search.text())
        except sqlite3.Error:
            self.output.setPlainText("Не удалось открыть историю запросов.")
            return
        for kind, request, _, created in self.rows:
            self.items.addItem(f"{created[:16]}   ·   {self.kinds[kind]}\n{request[:80]}")
        if self.rows:
            self.items.setCurrentRow(0)
        else:
            self.output.setPlainText("Запросов пока нет." if not self.search.text() else "Ничего не найдено.")

    def _show(self, index):
        if index >= 0:
            _, request, response, _ = self.rows[index]
            self.output.setPlainText(f"{request}\n\n{response}")
