from PySide6.QtWidgets import QComboBox, QGridLayout, QSpinBox, QVBoxLayout, QWidget

from data.book_comparison import compare_books

from .widgets import button, label


CRITERIA = ("Тема", "Лёгкость")


class ComparisonPage(QWidget):
    def __init__(self):
        super().__init__()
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
        for col, heading in enumerate(("Критерий", "Вес", "Оценка первой книги", "Оценка второй книги")):
            grid.addWidget(label(heading, muted=True), 1, col)
        result_grid = QGridLayout()
        result_grid.setHorizontalSpacing(24)
        result_grid.setVerticalSpacing(12)
        result_grid.setColumnStretch(1, 1)
        result_grid.setColumnStretch(2, 1)
        result_grid.addWidget(label("Вклад критерия", bold=True), 0, 0)
        self.result_titles = (label("", bold=True), label("", bold=True))
        self.totals = (label("", bold=True), label("", bold=True))
        for column, title in enumerate(self.result_titles, start=1):
            title.setWordWrap(True)
            result_grid.addWidget(title, 0, column)
            result_grid.addWidget(self.totals[column - 1], 3, column)
        result_grid.addWidget(label("Итог", bold=True), 3, 0)

        for row, (criterion, initial_weight) in enumerate(zip(CRITERIA, (75, 25)), start=2):
            grid.addWidget(label(criterion), row, 0)
            weight = QSpinBox(minimum=0, maximum=100, value=initial_weight, suffix=" %",
                              accessibleName=f"Вес: {criterion}")
            self.weights[criterion] = weight
            grid.addWidget(weight, row, 1)
            weight.valueChanged.connect(self._clear_result)
            result_grid.addWidget(label(criterion), row - 1, 0)
            for index, column in enumerate((2, 3)):
                score = QSpinBox(minimum=-1, maximum=10, value=-1, specialValueText="—",
                                 accessibleName=f"Оценка книги {index + 1}: {criterion}")
                self.scores[index][criterion] = score
                grid.addWidget(score, row, column)
                score.valueChanged.connect(self._clear_result)
                contribution = label("")
                self.contributions[index][criterion] = contribution
                result_grid.addWidget(contribution, row - 1, index + 1)

        self.results = QWidget()
        self.results.setLayout(result_grid)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 30, 38, 18)
        layout.setSpacing(16)
        layout.addWidget(label("Сравнение книг", size=24, bold=True))
        layout.addLayout(grid)
        layout.addWidget(self.calculate_button)
        layout.addWidget(self.status)
        layout.addWidget(self.result)
        layout.addWidget(self.results)
        layout.addStretch()
        self.first_book.currentIndexChanged.connect(lambda _: self._book_changed(0))
        self.second_book.currentIndexChanged.connect(lambda _: self._book_changed(1))
        self.set_books([])

    def set_books(self, books):
        for position, choice in enumerate((self.first_book, self.second_book)):
            previous_id = choice.currentData()
            choice.blockSignals(True)
            choice.clear()
            choice.addItem("Выберите книгу", None)
            for book in books:
                choice.addItem(f"{book.title} — {book.author}", book.id)
            index = choice.findData(previous_id)
            choice.setCurrentIndex(max(0, index))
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
        weights = {criterion: field.value() / 100 for criterion, field in self.weights.items()}
        scores = [{criterion: field.value() for criterion, field in row.items()} for row in self.scores]
        try:
            first, second, winner = compare_books(weights, *scores)
        except ValueError as error:
            self.status.setText(str(error))
            return
        names = (self.first_book.currentText(), self.second_book.currentText())
        for index, book_score in enumerate((first, second)):
            self.result_titles[index].setText(names[index])
            self.totals[index].setText(f"{book_score.total:.2f}")
            for criterion, value in book_score.contributions.items():
                percentage = self.weights[criterion].value()
                score = scores[index][criterion]
                self.contributions[index][criterion].setText(f"{score} × {percentage}% = {value:.2f}")
        self.result.setText("Книги набрали одинаковый балл." if winner is None else f"Победитель — {names[winner]}")
        self.results.show()
