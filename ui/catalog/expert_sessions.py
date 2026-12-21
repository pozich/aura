import csv
import sqlite3
from fractions import Fraction
from itertools import combinations
from math import isclose

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox, QPlainTextEdit, QTabWidget,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from data.expert_evaluation import evaluate
from data.reading_reports import expert_report
from ui.mail import ReportDialog

from .widgets import button, label


class ExpertSessionsPage(QWidget):
    def __init__(self, repository, recipient=""):
        super().__init__()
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
            ("alternatives", "Альтернативы"), ("criteria", "Критерии"), ("experts", "Эксперты")
        ):
            column = QVBoxLayout()
            column.addWidget(label(caption, bold=True))
            field = QPlainTextEdit(placeholderText="По одному названию на строку", accessibleName=caption)
            field.setMaximumHeight(110)
            field.textChanged.connect(self._clear_result)
            self.lists[key] = field
            column.addWidget(field)
            lists.addLayout(column, 1)

        self.tables = QTabWidget()
        self.judgments = self._table("Важность критериев")
        self.scores = self._table("Оценки альтернатив")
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
        actions = QHBoxLayout()
        actions.addWidget(button("Подготовить таблицы", self._prepare))
        actions.addWidget(button("Сохранить сессию", self._save))
        actions.addWidget(button("Рассчитать", self._calculate))
        actions.addWidget(self.export)
        actions.addWidget(self.report)
        actions.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 18, 38, 16)
        layout.addLayout(row)
        layout.addLayout(lists)
        layout.addLayout(actions)
        layout.addWidget(self.status)
        layout.addWidget(self.tables, 1)
        self._new()

    def _table(self, title):
        table = QTableWidget()
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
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
        self.lists["experts"].clear()
        self._prepare()
        self._refresh_sessions()

    def _delete_session(self):
        if self.session_id is None:
            return
        options = QMessageBox.StandardButton
        if QMessageBox.question(self, "Удалить сессию?", "Оценки и результаты этой сессии будут удалены.",
                                options.Yes | options.No, options.No) != options.Yes:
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
            return
        self.inputs = groups
        pair_labels = [f"{first} / {second}" for first, second in combinations(criteria, 2)]
        score_labels = [
            f"{alternative} / {criterion}"
            for alternative in groups["alternatives"] for criterion in criteria
        ]
        self._populate(self.judgments, groups["experts"], pair_labels, preserve=True)
        self._populate(self.scores, groups["experts"], score_labels, preserve=True)
        self._clear_result()
        self.status.setText("Важность задавайте от 1/9 до 9. Оценки книг — от 0 до 10.")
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
            raise ValueError("После изменения списков заново подготовьте таблицы.")
        return {**self.inputs, "judgments": self._cells(self.judgments), "scores": self._cells(self.scores)}

    def _save(self):
        try:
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
            return [[float(Fraction(value.replace(",", "."))) if value else None for value in row] for row in table]
        except (ValueError, ZeroDivisionError, OverflowError) as error:
            raise ValueError("Используйте числа или дроби, например 1/3.") from error

    def _calculate(self):
        try:
            entries = self._snapshot()
            result = evaluate(
                entries["criteria"], entries["alternatives"], entries["experts"],
                self._numbers(entries["judgments"]), self._numbers(entries["scores"]),
            )
        except ValueError as error:
            self.status.setText(str(error))
            return
        self._show_result(result)
        self.status.setText("Расчёт готов. Сохраните сессию, чтобы открыть её позже.")

    def _clear_result(self):
        self.result = None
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
        headers = ["Место", "Альтернатива", "Итог", *result["weights"]]
        self._populate(self.ranking, headers, [str(i) for i in range(1, len(rows) + 1)])
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.ranking.setItem(row, column, QTableWidgetItem(value))
        leaders = ", ".join(result["leaders"])
        weights = [f"{criterion} — {weight:.1%}" for criterion, weight in result["weights"].items()]
        caption = "Победитель" if len(result["leaders"]) == 1 else "Альтернативы с одинаковым первым местом"
        self.explanation.setPlainText("\n".join([
            f"{caption} — {leaders}", f"CR — {result['cr']:.3f}", "", "Веса критериев",
            *weights, "", "В рейтинг входит средняя оценка × вес каждого критерия.",
            *result["warnings"],
        ]))
        self.export.setEnabled(True)
        self.report.setEnabled(True)
        self.tables.setCurrentWidget(self.ranking)

    def _export(self):
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт рейтинга", "rating.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as target:
                writer = csv.writer(target)
                writer.writerow(["Место", "Альтернатива", "Итог", *self.result["weights"]])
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
