import sqlite3

from PySide6.QtCore import QThreadPool, Signal, Slot
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QTextBrowser, QVBoxLayout, QWidget

from data.book_analysis import analyze_book

from .gemini_task import GeminiTask
from .widgets import button, label


class BookAnalysisPage(QWidget):
    saved = Signal()

    def __init__(self, repository, key_loader, history):
        super().__init__()
        self.history = history
        self.repository = repository
        self.key_loader = key_loader
        self.books = {}
        self.pending = None
        self.choice = QComboBox(accessibleName="Книга для анализа")
        self.choice.currentIndexChanged.connect(self._show_saved)
        self.analyze = button("Анализировать", self._analyze)
        self.status = label("", muted=True)
        self.output = QTextBrowser(accessibleName="Результат анализа книги")
        row = QHBoxLayout()
        row.addWidget(self.choice, 1)
        row.addWidget(self.analyze)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.status)
        layout.addWidget(self.output, 1)
        self.set_books([])

    def set_books(self, books):
        selected = self.choice.currentData()
        self.books = {book.id: book for book in books}
        self.choice.blockSignals(True)
        self.choice.clear()
        for book in books:
            self.choice.addItem(f"{book.title} — {book.author}", book.id)
        if selected in self.books:
            self.choice.setCurrentIndex(self.choice.findData(selected))
        self.choice.blockSignals(False)
        if self.pending is None:
            self._show_saved()

    def _show_saved(self):
        self.output.clear()
        self.status.clear()
        self.analyze.setEnabled(bool(self.books) and self.pending is None)
        if not self.books:
            self.status.setText("Добавьте книгу в библиотеку.")
            return
        try:
            profile = self.repository.list().get(self.choice.currentData())
        except (sqlite3.Error, ValueError):
            self.status.setText("Не удалось загрузить сохранённый анализ.")
            return
        if profile:
            self.output.setPlainText(self._format(profile))

    def _analyze(self):
        book = self.books.get(self.choice.currentData())
        if book is None or self.pending is not None:
            return
        try:
            key = self.key_loader()
        except (OSError, sqlite3.Error, ValueError):
            self.status.setText("Не удалось прочитать ключ Gemini.")
            return
        if not key:
            self.status.setText("Добавьте ключ Gemini в настройках.")
            return
        self.pending = (book.id, book.file_path, f"{book.title} — {book.author}")
        self.choice.setEnabled(False)
        self.analyze.setEnabled(False)
        self.status.setText("Gemini анализирует отрывки…")
        task = GeminiTask(analyze_book, book, key)
        task.signals.finished.connect(self._finished)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _finished(self, profile, error):
        book_id, path, request = self.pending
        self.pending = None
        self.choice.setEnabled(True)
        self.analyze.setEnabled(bool(self.books))
        if error:
            self.status.setText(error)
            return
        try:
            saved = self.repository.save(book_id, profile, path)
        except sqlite3.Error:
            self.status.setText("Не удалось сохранить анализ книги.")
            return
        if not saved:
            self._show_saved()
            self.status.setText("У книги изменился файл или она была удалена. Запустите анализ заново.")
            return
        self.status.setText(f"Анализ сохранён. Модель — {profile['model']}.")
        if self.choice.currentData() == book_id:
            self.output.setPlainText(self._format(profile))

        try:
            self.history.add("analysis", request, self._format(profile))
            self.saved.emit()
        except sqlite3.Error:
            self.status.setText("Анализ сохранён в книге. Записать запрос в историю не удалось.")

    @staticmethod
    def _format(profile):
        evidence = [
            f"«{item['quote']}» ({item['location']})\n{item['reason']}"
            for item in profile["evidence"]
        ]
        return "\n\n".join([
            profile["summary"], "Темы — " + ", ".join(profile["topics"]),
            "Сложность чтения — " + profile["difficulty"], "Основания", *evidence,
            f"Ограничения\nВыборка из {profile['fragment_count']} фрагментов. {profile['limitations']}",
        ])
