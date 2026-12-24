from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from data.book_comparison import compare_books

from .shortcuts import JumpSlider
from .widgets import button, divider, label

CRITERIA = ("Тема", "Лёгкость")


class ComparisonPage(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        content = QWidget()
        self.setWidget(content)
        self.setStyleSheet("""
            QSpinBox, QComboBox {background:rgba(136,145,151,32); border-radius:7px; padding:8px}
        """)
        self.first_book = QComboBox(accessibleName="Первая книга")
        self.second_book = QComboBox(accessibleName="Вторая книга")
        self.weights = {}
        self.scores = ({}, {})
        self.contributions = ({}, {})
        self.result = label("", size=20, bold=True)
        self.result.setWordWrap(True)
        self.status = label("", muted=True)
        self.calculate_button = button("Сравнить", self._compare)
        self.calculate_button.setProperty("role", "accent")

        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        grid.addWidget(self.first_book, 0, 2)
        grid.addWidget(self.second_book, 0, 3)
        for col, heading in enumerate(
            ("Критерий", "Важность · 0–100", "Оценка первой книги", "Оценка второй книги")
        ):
            grid.addWidget(label(heading, muted=True), 1, col)
        self.results = QWidget()
        result_grid = QGridLayout(self.results)
        result_grid.setHorizontalSpacing(24)
        result_grid.setVerticalSpacing(12)
        result_grid.setColumnStretch(1, 1)
        result_grid.setColumnStretch(2, 1)
        result_grid.addWidget(label("Вклад критерия", bold=True), 0, 0)
        self.result_titles = (label("", bold=True), label("", bold=True))
        self.bars = []
        self.totals = (label("", bold=True), label("", bold=True))
        self.total_label = label("Итог", bold=True)
        for column, title in enumerate(self.result_titles, start=1):
            title.setWordWrap(True)
            result_grid.addWidget(title, 0, column)
            bar = QProgressBar(maximum=1000, textVisible=False)
            bar.setFixedHeight(14)
            self.bars.append(bar)

        self.grid = grid
        self.result_grid = result_grid
        self.lines = {}
        for criterion, value in zip(CRITERIA, (75, 25)):
            self._add(criterion, value)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(38, 30, 38, 18)
        layout.setSpacing(16)
        layout.addWidget(label("Сравнение книг", size=24, bold=True))
        layout.addWidget(
            label("Выберите две книги. Что вам важнее — интересная тема или лёгкость чтения?", muted=True)
        )
        layout.addWidget(
            label(
                "Оценки — от 0 до 10. Важность задаётся отдельно. Например, при 60 и 30 первый критерий влияет вдвое сильнее.",
                muted=True,
            )
        )
        layout.addWidget(divider())
        layout.addLayout(grid)
        add_row = QHBoxLayout()
        self.custom = QLineEdit(placeholderText="Свой критерий, например атмосфера", maxLength=44)
        self.custom.returnPressed.connect(self._custom)
        add_row.addWidget(self.custom)
        add_row.addWidget(button("+ Добавить критерий", self._custom))
        add_row.addStretch()
        self.custom.setMinimumWidth(400)
        layout.addWidget(divider())
        layout.addLayout(add_row)
        self.calculate_button.setFixedSize(200, 44)
        layout.addWidget(self.calculate_button, alignment=Qt.AlignLeft)
        layout.addWidget(self.status)
        layout.addWidget(self.result)
        layout.addWidget(self.results)
        layout.addStretch()
        self.first_book.currentIndexChanged.connect(lambda _: self._book_changed(0))
        self.second_book.currentIndexChanged.connect(lambda _: self._book_changed(1))
        self.set_books([])

    def _custom(self):
        name = self.custom.text().strip()
        if not name or name.casefold() in {key.casefold() for key in self.weights}:
            self.status.setText("Введите новое название критерия.")
            return
        self.custom.clear()
        self._add(name, 50)
        self._clear_result()

    def _remove(self, criterion):
        if len(self.weights) <= 2:
            self.status.setText("Оставьте хотя бы два критерия.")
            return
        row = self.lines.pop(criterion)
        for grid, r in ((self.grid, row), (self.result_grid, row - 1)):
            for col in range(grid.columnCount()):
                item = grid.itemAtPosition(r, col)
                if item:
                    widget = item.widget()
                    grid.removeWidget(widget)
                    widget.hide()
                    widget.deleteLater()
        for group in (self.weights, *self.scores, *self.contributions):
            del group[criterion]
        self._place_summary()
        self._preview()

    def _add(self, criterion, initial_weight):
        grid, result_grid = self.grid, self.result_grid
        row = next(n for n in range(2, len(self.lines) + 3) if n not in self.lines.values())
        self.lines[criterion] = row
        grid.addWidget(label(criterion), row, 0)
        remove = button("Убрать", lambda: self._remove(criterion))
        grid.addWidget(remove, row, 4)
        weight = QSpinBox(minimum=0, maximum=100, value=initial_weight, accessibleName=f"Вес: {criterion}")
        weight.setButtonSymbols(QSpinBox.NoButtons)
        weight.setAlignment(Qt.AlignCenter)
        self.weights[criterion] = weight
        field = QHBoxLayout()
        slider = JumpSlider(Qt.Horizontal, minimum=0, maximum=100, value=initial_weight)
        slider.setMinimumWidth(220)
        slider.valueChanged.connect(weight.setValue)
        weight.valueChanged.connect(slider.setValue)
        weight.valueChanged.connect(self._preview)
        field.addWidget(slider)
        field.addWidget(weight)
        group = QWidget()
        group.setLayout(field)
        grid.addWidget(group, row, 1)
        result_grid.addWidget(label(criterion), row - 1, 0)
        for index, column in enumerate((2, 3)):
            score = QSpinBox(
                minimum=-1,
                maximum=10,
                value=-1,
                specialValueText="—",
                accessibleName=f"Оценка книги {index + 1}: {criterion}",
            )
            score.setButtonSymbols(QSpinBox.NoButtons)
            score.setAlignment(Qt.AlignCenter)
            self.scores[index][criterion] = score
            rating = QHBoxLayout()
            scale = JumpSlider(Qt.Horizontal, minimum=-1, maximum=10, value=-1)
            scale.setTickInterval(1)
            scale.valueChanged.connect(score.setValue)
            score.valueChanged.connect(scale.setValue)
            score.valueChanged.connect(self._preview)
            rating.addWidget(scale, 1)
            rating.addWidget(score)
            group = QWidget()
            group.setLayout(rating)
            grid.addWidget(group, row, column)
            contribution = label("")
            self.contributions[index][criterion] = contribution
            result_grid.addWidget(contribution, row - 1, index + 1)
        self._place_summary()

    def _place_summary(self):
        grid = self.result_grid
        # Criterion contributions occupy rows one above their input row.
        total_row = max(self.lines.values())
        for widget in (self.total_label, *self.totals, *self.bars):
            grid.removeWidget(widget)
        grid.addWidget(self.total_label, total_row, 0)
        for column, (total, bar) in enumerate(zip(self.totals, self.bars), start=1):
            grid.addWidget(total, total_row, column)
            grid.addWidget(bar, total_row + 1, column)

    def _preview(self):
        if all(field.value() >= 0 for row in self.scores for field in row.values()):
            self._compare()
        else:
            self._clear_result()

    def set_books(self, books):
        for position, choice in enumerate((self.first_book, self.second_book)):
            previous_id = choice.currentData()
            choice.blockSignals(True)
            choice.clear()
            choice.addItem("Выберите книгу", None)
            for book in books:
                choice.addItem(f"{book.title} — {book.author}", book.id)
            index = choice.findData(previous_id)
            choice.setCurrentIndex(index if index > 0 else position + 1 if len(books) >= 2 else 0)
            choice.setEnabled(len(books) >= 2)
            choice.blockSignals(False)
            if previous_id != choice.currentData():
                self._book_changed(position)
        self.calculate_button.setEnabled(len(books) >= 2)
        self._clear_result()

    def _book_changed(self, position):
        for score in self.scores[position].values():
            score.setValue(-1)
        self._clear_result()

    def _clear_result(self):
        self.results.hide()
        self.result.clear()
        self.status.setText("Добавьте в библиотеку хотя бы две книги." if self.first_book.count() < 3 else "")

    def _compare(self):
        self._clear_result()
        first_id = self.first_book.currentData()
        second_id = self.second_book.currentData()
        if first_id is None or second_id is None or first_id == second_id:
            self.status.setText("Выберите две разные книги.")
            return
        total = sum(field.value() for field in self.weights.values())
        if not total:
            self.status.setText("Увеличьте важность хотя бы одного критерия.")
            return
        weights = {criterion: field.value() / total for criterion, field in self.weights.items()}
        scores = [{criterion: field.value() for criterion, field in row.items()} for row in self.scores]
        try:
            first, second, winner = compare_books(weights, *scores)
        except ValueError as error:
            self.status.setText(str(error))
            return
        names = (self.first_book.currentText(), self.second_book.currentText())
        for index, book_score in enumerate((first, second)):
            self.result_titles[index].setText(names[index])
            self.bars[index].setValue(round(book_score.total * 100))
            color = "palette(highlight)" if winner in (None, index) else "#727d8a"
            self.bars[index].setStyleSheet(
                "QProgressBar {background:rgba(128,128,128,30);border:none;border-radius:6px}"
                "QProgressBar::chunk {background:" + color + ";border-radius:6px}"
            )
            self.totals[index].setText(f"{book_score.total:.2f}")
            for criterion, value in book_score.contributions.items():
                percentage = weights[criterion] * 100
                score = scores[index][criterion]
                self.contributions[index][criterion].setText(f"{score} × {percentage:.1f}% = {value:.2f}")
        self.result.setText(
            "Книги набрали одинаковый балл." if winner is None else f"Победитель — {names[winner]}"
        )
        self.results.show()
