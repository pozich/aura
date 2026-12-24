import re
import sqlite3
from collections import deque
from html import escape

from PySide6.QtCore import QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QTextBrowser, QVBoxLayout, QWidget

from data.book_analysis import analyze_book, needs_translation, russian_profile

from .gemini_task import GeminiTask
from .icons import symbol
from .widgets import divider, label


class BookAnalysisPage(QWidget):
    saved = Signal()

    def __init__(self, repository, key_loader, history):
        super().__init__()
        self.history = history
        self.repository = repository
        self.key_loader = key_loader
        self.books = {}
        self.pending = None
        self.loading = QTimer(self, interval=350)
        self.loading.timeout.connect(self._pulse)
        self.queue = deque()
        self.choice = QComboBox(accessibleName="Книга для анализа")
        self.choice.currentIndexChanged.connect(self._show_saved)
        self.status = label("", muted=True)
        self.output = QTextBrowser(accessibleName="Результат анализа книги")
        row = QHBoxLayout()
        row.addWidget(self.choice, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 24, 38, 22)
        layout.addWidget(label("О чём эта книга?", size=24, bold=True))
        layout.addWidget(
            label(
                "После импорта Aura разбирает текст. Gemini получает частые слова и до 20 отрывков из разных частей книги.",
                muted=True,
            )
        )
        self.output.setPlaceholderText(
            "Здесь появятся разбор и цитаты. Сохранённый разбор открывается при выборе книги."
        )
        self.output.document().setDocumentMargin(24)
        layout.addWidget(divider())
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
        if self.pending is None:
            self.status.clear()
        if not self.books:
            self.status.setText("Добавьте книгу в библиотеку.")
            return
        try:
            profile = self.repository.list().get(self.choice.currentData())
        except (sqlite3.Error, ValueError):
            self.status.setText("Не удалось загрузить сохранённый анализ.")
            return
        self.render(profile)
        if self.isVisible() and self.pending is None:
            if not profile:
                self.enqueue(self.choice.currentData())
            elif needs_translation(profile):
                self._analyze(profile)

    def showEvent(self, event):
        super().showEvent(event)
        if self.pending is None:
            self._show_saved()

    def render(self, profile):
        identity = self.choice.currentData()
        messages = self.history.messages(identity, limit=100) if identity else []
        thoughts = [
            row[1].split("\n")[-1]
            for row in messages
            if re.search(
                r"нрав|люблю|не люблю|думаю|кажется|задум|чувствую|впечатл|зацеп|считаю|мне близ|бесит",
                row[1].split("\n")[-1],
                re.I,
            )
        ]
        sections = []
        if thoughts:
            sections.append("<h2>Мои впечатления</h2>" + "".join(f"<p>«{escape(t)}»</p>" for t in thoughts[:6]))
        if profile:
            theme = getattr(self.window(), "theme", "navy")
            for name in ("author", "topics", "Чтение", "Блокноты"):
                self.output.document().addResource(
                    QTextDocument.ImageResource,
                    QUrl("aura:" + name),
                    symbol(name, theme).pixmap(18, 18).toImage(),
                )
            difficulty = profile["difficulty"].strip()
            for prefix, description in (
                ("высок", "Сложное чтение"),
                ("средн", "Средняя сложность"),
                ("низк", "Лёгкое чтение"),
            ):
                if re.fullmatch(prefix + r"[а-яё]+[.!]?", difficulty.lower()):
                    difficulty = description
                    break
            sections.extend(
                [
                    f"<h2>{escape(self.books[identity].title)}</h2><p><img src='aura:author'> &nbsp;{escape(self.books[identity].author)}</p><p>{escape(profile['summary'])}</p>",
                    "<h3><img src='aura:topics'> &nbsp;Главные темы</h3>"
                    + escape(" · ".join(profile["topics"])),
                    "<h3><img src='aura:Чтение'> &nbsp;Как читается</h3>" + escape(difficulty),
                    "<h3><img src='aura:Блокноты'> &nbsp;Фрагменты книги</h3>",
                ]
            )
            for item in profile["evidence"]:
                sections.append(
                    f"<p><i>«{escape(item['quote'])}»</i> · {escape(item['location'])}</p><p>{escape(item['reason'])}</p>"
                )
            sections.append(
                f"<p>Фрагментов в разборе — {profile['fragment_count']}. {escape(profile['limitations'])}</p>"
            )
        self.output.setHtml("".join(sections))

    def enqueue(self, book_id):
        if book_id in self.queue or (self.pending and self.pending[0] == book_id):
            return
        self.queue.append(book_id)
        self._next()

    def _next(self):
        if self.pending is not None or not self.queue:
            return
        book_id = self.queue.popleft()
        if book_id in self.books:
            self.choice.blockSignals(True)
            self.choice.setCurrentIndex(self.choice.findData(book_id))
            self.choice.blockSignals(False)
            self._analyze()
        if self.pending is None and self.queue:
            QTimer.singleShot(0, self, self._next)

    def _pulse(self):
        self.status.setText(self.status.text().rstrip(".…") + "." * (self.status.text().count(".") % 3 + 1))

    def _analyze(self, translate=None):
        book = self.books.get(self.choice.currentData())
        if book is None or self.pending is not None:
            return
        if not book.file_path:
            self.status.setText("Для разбора нужен файл книги.")
            return
        try:
            key = self.key_loader()
        except (OSError, sqlite3.Error, ValueError):
            self.status.setText("Не удалось прочитать ключ Gemini.")
            return
        if not key:
            self.status.setText("Добавьте ключ Gemini в настройках.")
            return
        self.output.clear()
        self.pending = (book.id, book.file_path, f"{book.title} — {book.author}")
        self.choice.setEnabled(False)
        self.status.setText("Gemini анализирует отрывки…")
        if translate:
            self.status.setText("Переводим сохранённый разбор на русский…")
            task = GeminiTask(russian_profile, translate, key)
        else:
            task = GeminiTask(analyze_book, book, key)
        task.signals.finished.connect(self._finished)
        self.loading.start()
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _finished(self, profile, error):
        QTimer.singleShot(0, self, self._next)
        self.loading.stop()
        book_id, path, request = self.pending
        self.pending = None
        self.choice.setEnabled(True)
        if error:
            self.status.setText(error)
            return
        try:
            saved = self.repository.save(book_id, profile, path)
        except sqlite3.Error:
            self.status.setText("Не удалось сохранить анализ книги.")
            return
        if not saved:
            self.output.clear()
            self.status.setText("У книги изменился файл или она была удалена. Выберите книгу ещё раз.")
            return
        self.status.setText("Разбор сохранён.")
        if self.choice.currentData() == book_id:
            self.render(profile)

        try:
            self.history.add("analysis", request, self._format(profile))
            self.saved.emit()
        except sqlite3.Error:
            self.status.setText("Анализ сохранён в книге. Записать запрос в историю не удалось.")

    @staticmethod
    def _format(profile):
        evidence = [f"«{item['quote']}» ({item['location']})\n{item['reason']}" for item in profile["evidence"]]
        return "\n\n".join(
            [
                profile["summary"],
                "Темы — " + ", ".join(profile["topics"]),
                "Сложность чтения — " + profile["difficulty"],
                "Основания",
                *evidence,
                f"Ограничения\nВыборка из {profile['fragment_count']} фрагментов. {profile['limitations']}",
            ]
        )
