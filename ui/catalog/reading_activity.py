import csv
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit, QProgressBar, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from data.reading_reports import daily_reading, duration_label, history_csv, reading_report, started_label
from ui.mail import ReportDialog

from .widgets import button, label


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    return table


def _show_rows(table, rows):
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(str(value)))


class ReadingHistoryPage(QWidget):
    def __init__(self, repository, recipient):
        super().__init__()
        self.repository = repository
        self.recipient = recipient
        self.rows = []
        self.search = QLineEdit(placeholderText="Поиск по названию книги", accessibleName="Поиск в истории")
        self.search.textChanged.connect(self.refresh)
        self.order = QComboBox(accessibleName="Порядок истории")
        self.order.addItems(["Сначала новые", "Сначала старые"])
        self.order.currentIndexChanged.connect(self.refresh)
        self.export = button("Экспорт CSV", self._export)
        self.report = button("Открыть отчёт", self._report)
        controls = QHBoxLayout()
        controls.addWidget(self.search, 1)
        controls.addWidget(self.order)
        controls.addWidget(self.export)
        controls.addWidget(self.report)
        self.table = _table(["Начало", "Книга", "Время чтения", "Открыто страниц или разделов"])
        self.status = label("", muted=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 30, 38, 18)
        layout.addWidget(label("История чтения", size=24, bold=True))
        layout.addLayout(controls)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.status)
        self.refresh()

    def refresh(self):
        try:
            sessions = self.repository.list()
        except sqlite3.Error:
            self.status.setText("Не удалось загрузить историю чтения.")
            return
        query = self.search.text().strip().casefold()
        self.rows = [session for session in sessions if query in session.book_title.casefold()]
        if self.order.currentIndex() == 1:
            self.rows.reverse()
        _show_rows(self.table, [
            (started_label(session), session.book_title, duration_label(session.seconds), session.sections)
            for session in self.rows
        ])
        self.export.setEnabled(bool(self.rows))
        self.report.setEnabled(bool(self.rows))
        self.status.setText("" if self.rows else "Сеансы чтения не найдены.")

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт истории", "reading-history.csv", "CSV (*.csv)")
        if path:
            try:
                Path(path).write_text(history_csv(self.rows), encoding="utf-8-sig")
            except OSError:
                self.status.setText("Не удалось записать историю.")
            else:
                self.status.setText("История экспортирована.")

    def _report(self):
        dialog = ReportDialog(self, reading_report(self.rows), self.recipient)
        dialog.exec()
        dialog.deleteLater()


class ReadingStatisticsPage(QWidget):
    def __init__(self, repository):
        super().__init__()
        self.repository = repository
        self.books = {}
        self.activity = []
        self.summary = label("", size=18, bold=True)
        self.summary.setWordWrap(True)
        self.days = _table(["День", "Время чтения", "Активность"])
        self.categories = _table(["Категория", "Книг"])
        self.export = button("Экспорт статистики CSV", self._export)
        self.export.setEnabled(False)
        self.status = label("", muted=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 30, 38, 18)
        layout.addWidget(label("Статистика", size=24, bold=True))
        layout.addWidget(self.summary)
        layout.addWidget(label("Чтение за последние 30 дней", bold=True))
        layout.addWidget(self.days, 2)
        layout.addWidget(label("Книги по категориям", bold=True))
        layout.addWidget(self.categories, 1)
        layout.addWidget(self.export)
        layout.addWidget(self.status)
        self.refresh()

    def set_books(self, books):
        counts = Counter(book.category_title or "Без категории" for book in books)
        self.books = dict(sorted(counts.items()))
        _show_rows(self.categories, list(self.books.items()))

    def refresh(self):
        try:
            sessions = self.repository.list()
        except sqlite3.Error:
            self.summary.setText("Не удалось загрузить статистику.")
            return
        self.activity = daily_reading(sessions, date.today())
        self.export.setEnabled(True)
        readings = [seconds for _, seconds in self.activity]
        self.summary.setText(
            f"Сегодня — {duration_label(readings[0])}\n"
            f"За 7 дней — {duration_label(sum(readings[:7]))}\n"
            f"За 30 дней — {duration_label(sum(readings))}\n"
            f"Дней с чтением за 30 дней — {sum(seconds > 0 for seconds in readings)}"
        )
        _show_rows(self.days, [(day.strftime("%d.%m"), duration_label(seconds))
                               for day, seconds in self.activity])
        maximum = max(1, max(readings))
        for row, seconds in enumerate(readings):
            bar = QProgressBar()
            bar.setRange(0, maximum)
            bar.setValue(seconds)
            bar.setTextVisible(False)
            self.days.setCellWidget(row, 2, bar)

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт статистики", "reading-statistics.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow(["Дата", "Секунд чтения"])
                writer.writerows((day.isoformat(), seconds) for day, seconds in self.activity)
                writer.writerow([])
                writer.writerow(["Категория", "Книг"])
                for category, count in self.books.items():
                    if category.lstrip().startswith(("=", "+", "-", "@")):
                        category = "'" + category
                    writer.writerow([category, count])
        except OSError:
            self.status.setText("Не удалось записать статистику.")
        else:
            self.status.setText("Статистика экспортирована.")
