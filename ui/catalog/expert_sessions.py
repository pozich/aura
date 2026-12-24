import csv
import sqlite3
from fractions import Fraction
from itertools import combinations
from math import isclose

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from data.expert_evaluation import evaluate
from data.reading_reports import expert_report
from ui.mail import ReportDialog
from ui.styles import theme_colors

from .widgets import button, divider, label


class ImportanceEditor(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        choice = QComboBox(parent)
        for n in range(9, 1, -1):
            choice.addItem(f"Второй важнее в {n} раз", f"1/{n}")
        choice.addItem("Одинаково важны", "1")
        for n in range(2, 10):
            choice.addItem(f"Первый важнее в {n} раз", str(n))
        colors = theme_colors(getattr(parent.window(), "theme", "navy"))
        choice.setStyleSheet(
            f"QComboBox {{background:{colors['bg2']};border:1px solid {colors['accent']};padding:4px 8px}}"
            f"QLineEdit {{background:{colors['bg2']};border:none;padding:0}}"
        )
        choice.setEditable(True)
        choice.view().setMinimumWidth(max(300, choice.sizeHint().width()))
        return choice

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect.adjusted(2, 2, -2, -2))

    def displayText(self, value, locale):
        if value == "1":
            return "Одинаково важны"
        if isinstance(value, str) and value in [str(n) for n in range(2, 10)]:
            return f"Первый важнее ×{value}"
        if isinstance(value, str) and value.startswith("1/"):
            return f"Второй важнее ×{value[2:]}"
        return super().displayText(value, locale)

    def setEditorData(self, editor, index):
        value = index.data() or "1"
        pos = editor.findData(value)
        editor.setCurrentIndex(pos)
        if pos < 0:
            editor.setEditText(value)

    def setModelData(self, editor, model, index):
        pos = editor.findText(editor.currentText())
        model.setData(index, editor.itemData(pos) if pos >= 0 else editor.currentText())


class ExpertSessionsPage(QWidget):
    def __init__(self, repository, recipient=""):
        super().__init__()
        self.setStyleSheet("""
            QPlainTextEdit, QTableWidget, QComboBox {background:rgba(128,139,147,28);border-radius:8px;padding:7px}
            QTableWidget {alternate-background-color:rgba(128,139,147,14);gridline-color:rgba(128,139,147,32)}
            QHeaderView::section {padding:6px;border:none;background:rgba(125,135,148,35)}
        """)
        self.repository = repository
        self.recipient = recipient
        self.session_id = None
        self.inputs = {}
        self.result = None
        self.sessions = QComboBox(accessibleName="Сохранённые сессии")
        self.sessions.activated.connect(self._load)
        self.title = QLineEdit(placeholderText="Название сессии", accessibleName="Название сессии")
        row = QHBoxLayout()
        row.addWidget(self.sessions, 1)
        row.addWidget(button("Новая сессия", self._new))
        self.delete = button("Удалить сессию", self._delete_session)
        row.addWidget(self.delete)
        row.addWidget(self.title, 2)

        self.lists = {}
        lists = QHBoxLayout()
        for key, caption in (
            ("criteria", "1   Что важно?  ·  4–10 критериев"),
            ("alternatives", "2   Какие книги?  ·  от трёх"),
            ("experts", "3   Кто оценивает?  ·  от трёх"),
        ):
            column = QVBoxLayout()
            column.addWidget(label(caption, bold=True))
            field = QPlainTextEdit(placeholderText="По одному названию на строку", accessibleName=caption)
            field.setMinimumHeight(140)
            field.textChanged.connect(self._clear_result)
            self.lists[key] = field
            column.addWidget(field)
            if key == "alternatives":
                self.catalog = QComboBox()
                self.catalog.activated.connect(self._pick)
                column.addWidget(self.catalog)
            else:
                column.addWidget(label("По одному пункту на строку", size=14, muted=True))
            lists.addLayout(column, 1)

        self.tables = QTabWidget()
        self.judgments = self._table("Важность критериев")
        self.judgments.setItemDelegate(ImportanceEditor(self.judgments))
        self.scores = self._table("Оценки книг · от 0 до 10")
        self.judgments.setAlternatingRowColors(True)
        self.scores.setAlternatingRowColors(True)
        self.ranking = self._table("Рейтинг")
        self.ranking.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.explanation = QTextBrowser()
        self.tables.addTab(self.explanation, "Объяснение")
        self.judgments.itemChanged.connect(self._clear_result)
        self.scores.itemChanged.connect(self._clear_result)
        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        self.export = button("Экспорт CSV", self._export)
        self.report = button("Отчёт и отправка", self._report)
        self.setup_page = QWidget()
        self.setup_page.setLayout(lists)
        lists.setSpacing(22)
        self.setup_page.setMaximumHeight(310)
        self.tables.tabBar().hide()
        self.step = 0
        self.heading = label("", size=23, bold=True)
        self.help = label("", muted=True)
        self.help.setWordWrap(True)
        actions = QHBoxLayout()
        self.prev = button("Назад", lambda: self._stage(self.step - 1))
        self.next = button("Дальше", self._advance)
        self.next.setProperty("role", "accent")
        self.equal = button("Считать равными и продолжить", self._equal)
        self.save = button("Сохранить сессию", self._save)
        for item in (self.prev, self.equal, self.next, self.export, self.report):
            actions.addWidget(item)
        actions.addStretch()
        actions.addWidget(self.save)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 18, 38, 16)
        self.verdict = label("", size=20, bold=True)
        self.verdict.setWordWrap(True)
        self.verdict.hide()
        layout.addLayout(row)
        layout.addSpacing(16)
        layout.addWidget(divider())
        layout.addWidget(self.heading)
        layout.addWidget(self.help)
        layout.addWidget(self.setup_page)
        layout.addWidget(self.status)
        layout.addWidget(self.verdict)
        layout.addWidget(self.tables, 1)
        layout.addWidget(divider())
        layout.addLayout(actions)
        self.filler = QWidget()
        layout.addWidget(self.filler, 1)
        self._new()

    def _stage(self, step):
        self.step = step
        title, hint, action = [
            (
                "1 из 4   Соберите список",
                "Добавьте книги из библиотеки. Критерии и имена участников можно менять прямо в списках.",
                "Сравнить критерии",
            ),
            (
                "2 из 4   Что важнее?",
                "Дважды нажмите на ячейку и выберите более важный критерий для каждого участника. Если все равны, используйте кнопку внизу.",
                "Оценить книги",
            ),
            (
                "3 из 4   Поставьте оценки",
                "У каждого участника свой столбец. Для каждой книги и критерия введите от 0 до 10. Клавиша Tab переводит к следующей оценке.",
                "Показать результат",
            ),
            (
                "4 из 4   Рейтинг книг",
                "В таблице видно, сколько баллов дал каждый критерий. Откройте объяснение для проверки согласованности.",
                "Как получился результат?",
            ),
            (
                "4 из 4   Как получился результат",
                "Чем выше вес критерия, тем сильнее он влияет на место книги.",
                "Вернуться к рейтингу",
            ),
        ][step]
        self.heading.setText(title)
        self.help.setText(hint)
        self.status.clear()
        self.next.setText(action)
        self.prev.setVisible(step > 0)
        self.equal.setVisible(step == 1)
        self.setup_page.setVisible(step == 0)
        self.filler.setVisible(step == 0)
        self.tables.setVisible(step > 0)
        self.verdict.setVisible(step >= 3 and self.result is not None)
        self.report.setVisible(step >= 3)
        self.export.setVisible(step >= 3)
        if step:
            self.tables.setCurrentIndex(step - 1)

    def _advance(self):
        if self.step == 0:
            groups = self._groups()
            if (
                not 4 <= len(groups["criteria"]) <= 10
                or min(len(groups["alternatives"]), len(groups["experts"])) < 3
            ):
                self.status.setText("Нужны минимум три книги, три участника и от четырёх до десяти критериев.")
                return
            self._prepare()
            if self.inputs == groups:
                self._stage(1)
        elif self.step == 1:
            if any(not value for row in self._cells(self.judgments) for value in row):
                self.status.setText("Заполните сравнения или оставьте пропущенные критерии равными.")
                return
            self._stage(2)
        elif self.step == 2:
            self._calculate()
        else:
            self._stage(4 if self.step == 3 else 3)

    def set_books(self, books):
        self.catalog.clear()
        self.catalog.addItem("+ Из библиотеки")
        for book in books:
            self.catalog.addItem(f"{book.title} · {book.author}", book.title)

    def _pick(self, index):
        title = self.catalog.itemData(index)
        if title and title not in self._groups()["alternatives"]:
            self.lists["alternatives"].appendPlainText(title)
        self.catalog.setCurrentIndex(0)

    def _equal(self):
        self._prepare()
        if self.inputs != self._groups():
            return
        if len(self.inputs["alternatives"]) < 3:
            self.status.setText("Сначала добавьте хотя бы три книги из библиотеки или впишите названия.")
            return
        for row in range(self.judgments.rowCount()):
            for col in range(self.judgments.columnCount()):
                if not self.judgments.item(row, col) or not self.judgments.item(row, col).text():
                    self.judgments.setItem(row, col, QTableWidgetItem("1"))
        self._stage(2)
        self.status.setText("Пустые сравнения заполнены единицами. Оцените каждую книгу по шкале от 0 до 10.")

    def _table(self, title):
        table = QTableWidget()
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setDefaultSectionSize(54)
        table.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        if title != "Рейтинг":
            table.horizontalHeader().setMinimumSectionSize(290)
        self.tables.addTab(table, title)
        return table

    def _groups(self):
        return {
            key: [name.strip() for name in field.toPlainText().splitlines() if name.strip()]
            for key, field in self.lists.items()
        }

    def _refresh_sessions(self):
        self.sessions.clear()
        self.sessions.addItem("Выберите сохранённую сессию", None)
        for session_id, title in self.repository.list():
            self.sessions.addItem(title, session_id)
        self.sessions.setCurrentIndex(max(0, self.sessions.findData(self.session_id)))
        self.delete.setEnabled(self.session_id is not None)

    def _new(self):
        self.session_id = None
        self.title.clear()
        self.lists["alternatives"].clear()
        self.lists["criteria"].setPlainText("Тема\nЛёгкость\nКраткость\nНовизна")
        self.lists["experts"].setPlainText("Эксперт 1\nЭксперт 2\nЭксперт 3")
        self.inputs = {}
        self._populate(self.judgments, [], [])
        self._populate(self.scores, [], [])
        self._prepare()
        self._refresh_sessions()
        self._stage(0)

    def _delete_session(self):
        if self.session_id is None:
            return
        options = QMessageBox.StandardButton
        if (
            QMessageBox.question(
                self,
                "Удалить сессию?",
                "Оценки и результаты этой сессии будут удалены.",
                options.Yes | options.No,
                options.No,
            )
            != options.Yes
        ):
            return
        try:
            self.repository.delete(self.session_id)
            self._new()
        except sqlite3.Error as error:
            self.status.setText(str(error))

    def _prepare(self):
        groups = self._groups()
        if any(len(set(values)) != len(values) for values in groups.values()):
            self.status.setText("Названия внутри каждого списка должны быть уникальными.")
            return
        criteria = groups["criteria"]
        if len(criteria) > 10:
            self.status.setText("Можно добавить до десяти критериев.")
            return
        if groups == self.inputs:
            self.tables.setCurrentWidget(self.judgments)
            return
        self.inputs = groups
        pair_labels = [f"{first} / {second}" for first, second in combinations(criteria, 2)]
        score_labels = [
            f"{alternative} / {criterion}" for alternative in groups["alternatives"] for criterion in criteria
        ]
        self._populate(self.judgments, groups["experts"], pair_labels, preserve=True)
        self._populate(self.scores, groups["experts"], score_labels, preserve=True)
        self._clear_result()
        self.status.setText(
            "Дважды нажмите на ячейку и выберите, что важнее. Если критерии равноценны, заполните пустые поровну. Затем оцените книги."
        )
        self.tables.setCurrentWidget(self.judgments)

    @staticmethod
    def _populate(table, columns, rows, *, preserve=False):
        values = {}
        if preserve:
            for column in range(table.columnCount()):
                expert = table.horizontalHeaderItem(column).text()
                for row in range(table.rowCount()):
                    item = table.item(row, column)
                    if item is not None:
                        values[expert, table.verticalHeaderItem(row).text()] = item.text()
        table.blockSignals(True)
        table.clear()
        table.setColumnCount(len(columns))
        table.setRowCount(len(rows))
        table.setHorizontalHeaderLabels(columns)
        table.setVerticalHeaderLabels(rows)
        for column, name in enumerate(columns):
            for row, caption in enumerate(rows):
                if (name, caption) in values:
                    table.setItem(row, column, QTableWidgetItem(values[name, caption]))
        table.blockSignals(False)

    @staticmethod
    def _cells(table):
        columns = []
        for column in range(table.columnCount()):
            values = []
            for row in range(table.rowCount()):
                item = table.item(row, column)
                values.append(item.text().strip() if item is not None else "")
            columns.append(values)
        return columns

    def _snapshot(self):
        if self._groups() != self.inputs:
            raise ValueError("Сначала перейдите к сравнению критериев.")
        return {**self.inputs, "judgments": self._cells(self.judgments), "scores": self._cells(self.scores)}

    def _save(self):
        try:
            if self.step == 0:
                self._prepare()
            snapshot = self._snapshot()
            self.session_id = self.repository.save(self.session_id, self.title.text(), snapshot, self.result)
            self._refresh_sessions()
        except (sqlite3.Error, ValueError) as error:
            self.status.setText(str(error))
            return
        self.status.setText("Сессия сохранена.")

    def _load(self):
        selected = self.sessions.currentData()
        if selected is None:
            self._new()
            return
        try:
            title, snapshot, result = self.repository.get(selected)
        except (sqlite3.Error, ValueError) as error:
            self.status.setText(str(error))
            return
        self._stage(0)
        self.session_id = selected
        self.delete.setEnabled(True)
        self.title.setText(title)
        for key, field in self.lists.items():
            field.setPlainText("\n".join(snapshot[key]))
        self.inputs = {}
        self._populate(self.judgments, [], [])
        self._populate(self.scores, [], [])
        self._prepare()
        for table, key in ((self.judgments, "judgments"), (self.scores, "scores")):
            table.blockSignals(True)
            for column, values in enumerate(snapshot[key]):
                for row, value in enumerate(values):
                    if value:
                        table.setItem(row, column, QTableWidgetItem(value))
            table.blockSignals(False)
        if result is not None:
            self._show_result(result)
        self.status.setText("Сессия загружена.")

    @staticmethod
    def _numbers(table):
        try:
            return [
                [float(Fraction(value.replace(",", "."))) if value else None for value in row] for row in table
            ]
        except (ValueError, ZeroDivisionError, OverflowError) as error:
            raise ValueError("Используйте числа или дроби, например 1/3.") from error

    def _calculate(self):
        try:
            entries = self._snapshot()
            result = evaluate(
                entries["criteria"],
                entries["alternatives"],
                entries["experts"],
                self._numbers(entries["judgments"]),
                self._numbers(entries["scores"]),
            )
        except ValueError as error:
            self.status.setText(str(error))
            return
        self._show_result(result)
        self.status.setText("Расчёт готов. Сохраните сессию, чтобы открыть её позже.")

    def _clear_result(self):
        self.result = None
        self.verdict.hide()
        self.ranking.setRowCount(0)
        self.explanation.clear()
        self.export.setEnabled(False)
        self.report.setEnabled(False)

    def _result_rows(self):
        criteria = list(self.result["weights"])
        rows = []
        previous = -1.0
        rank = 0
        for index, entry in enumerate(self.result["ranking"], start=1):
            total = entry["total"]
            if not isclose(total, previous, abs_tol=1e-9):
                rank = index
            values = [f"{entry['contributions'][criterion]:.3f}" for criterion in criteria]
            rows.append([str(rank), entry["name"], f"{total:.3f}", *values])
            previous = total
        return rows

    def _show_result(self, result):
        self.result = result
        rows = self._result_rows()
        headers = ["Место", "Книга", "Итог", *result["weights"]]
        self._populate(self.ranking, headers, [str(i) for i in range(1, len(rows) + 1)])
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.ranking.setItem(row, column, QTableWidgetItem(value))
        leaders = ", ".join(result["leaders"])
        weights = [f"{criterion} — {weight:.1%}" for criterion, weight in result["weights"].items()]
        caption = "Победитель" if len(result["leaders"]) == 1 else "Альтернативы с одинаковым первым местом"
        self.verdict.setText(f"{caption} — {leaders}   ·   {rows[0][2]} из 10")
        self.verdict.show()
        self.explanation.setPlainText(
            "\n".join(
                [
                    f"{caption} — {leaders}",
                    f"CR — {result['cr']:.3f}",
                    "",
                    "Веса критериев",
                    *weights,
                    "",
                    "В рейтинг входит средняя оценка × вес каждого критерия.",
                    *result["warnings"],
                ]
            )
        )
        self.export.setEnabled(True)
        self.report.setEnabled(True)
        self._stage(3)

    def _export(self):
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт рейтинга", "rating.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as target:
                writer = csv.writer(target)
                writer.writerow(["Место", "Книга", "Итог", *self.result["weights"]])
                writer.writerows(self._result_rows())
        except OSError as error:
            self.status.setText(str(error))
            return
        self.status.setText("Рейтинг экспортирован.")

    def _report(self):
        if self.result is None:
            return
        dialog = ReportDialog(self, expert_report(self.title.text(), self.result), self.recipient)
        dialog.exec()
        dialog.deleteLater()
