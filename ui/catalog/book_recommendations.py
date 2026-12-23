import sqlite3
from math import isclose

from PySide6.QtCore import QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLineEdit, QSpinBox, QTableWidget, QTableWidgetItem,
    QTextBrowser, QVBoxLayout, QWidget,
)

from data.book_recommendations import CRITERIA, evaluate_candidates, rank_candidates

from .gemini_task import GeminiTask
from .widgets import button, label


class BookRecommendationsPage(QWidget):
    saved = Signal()

    def __init__(self, repository, key_loader, history):
        super().__init__()
        self.history = history
        self.repository = repository
        self.key_loader = key_loader
        self.books = {}
        self.pending = False
        self.results = None
        self.source_profiles = {}
        self.wish = QLineEdit(placeholderText="Что хотите почитать?", accessibleName="Пожелания к книге")
        self.wish.setMaxLength(500)
        self.wish.returnPressed.connect(self._recommend)
        self.wish.textEdited.connect(self._clear)
        self.search = button("Подобрать книги", self._recommend)
        row = QHBoxLayout()
        row.addWidget(self.wish, 1)
        row.addWidget(self.search)

        self.weights = {}
        controls = QHBoxLayout()
        controls.addWidget(label("Веса критериев", bold=True))
        for criterion, initial in zip(CRITERIA, (50, 30, 20)):
            controls.addWidget(label(criterion, muted=True))
            weight = QSpinBox(minimum=0, maximum=100, value=initial, suffix=" %", accessibleName=f"Вес: {criterion}")
            self.weights[criterion] = weight
            weight.valueChanged.connect(self._rank)
            controls.addWidget(weight)
        controls.addStretch()

        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        self.ranking = QTableWidget(0, 5, accessibleName="Рейтинг книг")
        self.ranking.setHorizontalHeaderLabels(["Книга", *CRITERIA, "Итог"])
        self.ranking.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.ranking.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.explanation = QTextBrowser(accessibleName="Объяснение подбора")
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addLayout(controls)
        layout.addWidget(self.status)
        layout.addWidget(self.ranking, 1)
        layout.addWidget(self.explanation, 1)
        self.set_books([])

    def set_books(self, books):
        updated = {book.id: book for book in books}
        if updated != self.books:
            self.books = updated
            self._clear()
        self.search.setEnabled(bool(self.books) and not self.pending)
        if not self.books:
            self.status.setText("Добавьте книги в свою библиотеку.")

    def _clear(self):
        self.results = None
        self.ranking.setRowCount(0)
        self.explanation.clear()
        self.status.clear()

    def _recommend(self):
        if not self.books or self.pending:
            return
        wish = self.wish.text().strip()
        if not wish:
            self.status.setText("Опишите, какую книгу хотите почитать.")
            return
        if sum(field.value() for field in self.weights.values()) != 100:
            self.status.setText("Веса критериев должны в сумме давать 100%.")
            return
        try:
            key = self.key_loader()
            self.source_profiles = self.repository.list()
        except (OSError, sqlite3.Error, ValueError):
            self.status.setText("Не удалось прочитать ключ Gemini или анализы книг.")
            return
        if not key:
            self.status.setText("Добавьте ключ Gemini в настройках.")
            return
        self._clear()
        self.pending = True
        for field in self.weights.values():
            field.setEnabled(False)
        self.request_books = self.books.copy()
        self.wish.setEnabled(False)
        self.search.setEnabled(False)
        self.status.setText("Gemini оценивает книги вашей библиотеки…")
        task = GeminiTask(evaluate_candidates, wish, tuple(self.books.values()), self.source_profiles, key)
        task.signals.finished.connect(self._finished)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _finished(self, results, error):
        self.pending = False
        self.wish.setEnabled(True)
        for field in self.weights.values():
            field.setEnabled(True)
        self.search.setEnabled(bool(self.books))
        if self.books != self.request_books:
            self.status.setText("Библиотека изменилась. Запустите подбор заново.")
        elif error:
            self.status.setText(error)
        else:
            self.results = results
            self._rank()
            lines = [
                "   ·   ".join(self.ranking.item(row, col).text() for col in range(self.ranking.columnCount()))
                for row in range(self.ranking.rowCount())
            ]
            report = "\n".join(["Книга · Тема · Лёгкость · Краткость · Итог", *lines])
            try:
                self.history.add("selection", self.wish.text().strip(), report + "\n\n" + self.explanation.toPlainText())
                self.saved.emit()
            except sqlite3.Error:
                self.status.setText("Подбор готов. Записать запрос в историю не удалось.")

    def _rank(self):
        if self.results is None:
            return
        weights = {criterion: field.value() / 100 for criterion, field in self.weights.items()}
        try:
            ranked = rank_candidates(self.results, weights)
        except ValueError as error:
            self.ranking.setRowCount(0)
            self.explanation.clear()
            self.status.setText(str(error))
            return

        top_score = ranked[0][1].total
        leaders = [self.books[book_id].title for book_id, score in ranked if isclose(score.total, top_score)]
        heading = "Лучшее совпадение" if len(leaders) == 1 else "Первое место с равными баллами"
        explanations = [f"{heading} — {', '.join(leaders)}"]
        self.ranking.setRowCount(len(ranked))
        for row, (book_id, score) in enumerate(ranked):
            book = self.books[book_id]
            assessments, reason, limitations, model = self.results[book_id]
            values = [f"{book.title} — {book.author}"]
            values.extend(
                f"{assessments[criterion]:g} × {weights[criterion]:.0%} = {score.contributions[criterion]:.2f}"
                for criterion in CRITERIA
            )
            values.append(f"{score.total:.2f}")
            for col, value in enumerate(values):
                self.ranking.setItem(row, col, QTableWidgetItem(value))

            profile = self.source_profiles.get(book_id)
            if profile:
                sources = f"Темы — {', '.join(profile['topics'])}. Сложность — {profile['difficulty']}. {profile['length']}."
                source_limit = f"Анализ основан на выборке из {profile['fragment_count']} фрагментов."
            else:
                sources = f"Название, автор и категория ({book.category_title or 'категория не задана'})."
                source_limit = "Текст книги ещё не анализировался."
            explanations.append(
                f"{book.title}\nДанные — {sources}\nОснование — {reason}\n"
                f"Ограничения — {source_limit} {limitations}\nМодель — {model}."
            )
        self.explanation.setPlainText("\n\n".join(explanations))
        self.status.setText("Веса можно изменить. Aura пересчитает рейтинг по сохранённым оценкам.")
