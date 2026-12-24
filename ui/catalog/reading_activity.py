import csv
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from data.reading_reports import (
    daily_reading,
    duration_label,
    history_csv,
    reading_report,
    started_label,
)
from ui.mail import ReportDialog

from .widgets import button, divider, label


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(42)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    return table


def _show_rows(table, rows):
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            table.setItem(row, column, item)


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
        self.table = _table(["Начало", "Книга", "Время чтения", "Открыто страниц"])
        self.status = label("", muted=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 30, 38, 18)
        layout.addWidget(label("История чтения", size=24, bold=True))
        layout.addLayout(controls)
        layout.addWidget(divider())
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
        _show_rows(
            self.table,
            [
                (started_label(session), session.book_title, duration_label(session.seconds), session.sections)
                for session in self.rows
            ],
        )
        self.export.setEnabled(bool(self.rows))
        self.report.setEnabled(bool(self.rows))
        self.status.setText(
            ""
            if self.rows
            else "Сеансы чтения не найдены."
            if query
            else "Здесь появятся сеансы от двух минут. Короткие паузы не учитываются."
        )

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
        self.categories = _table(["Категория", "Книг"])
        self.export = button("Экспорт в CSV", self._export)
        self.export.setEnabled(False)
        self.status = label("", muted=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 12)
        layout.setSpacing(14)
        layout.addWidget(label("Статистика чтения", size=25, bold=True))
        cards = QHBoxLayout()
        self.metrics = []
        for caption in ("Дней с чтением", "Текущая серия", "Время чтения", "Сегодня"):
            box = self._card(cards)
            box.addWidget(label(caption, muted=True, size=14))
            value = label("", size=22, bold=True)
            detail = label("", muted=True, size=13)
            box.addWidget(value)
            box.addWidget(detail)
            self.metrics.append((value, detail))
        layout.addLayout(cards)
        plots = QHBoxLayout()
        habit = self._card(plots)
        habit.addWidget(label("Привычка читать", size=21, bold=True))
        habit.addWidget(label("Последние 30 дней", muted=True))
        grid = QGridLayout()
        for col, name in enumerate(("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")):
            grid.addWidget(label(name, muted=True, size=13), 0, col)
        self.cells = []
        for n in range(42):
            cell = label("", size=13)
            cell.setMinimumHeight(20)
            self.cells.append(cell)
            grid.addWidget(cell, n // 7 + 1, n % 7)
        habit.addLayout(grid, 1)
        week = self._card(plots)
        week.addWidget(label("Время за неделю", size=21, bold=True))
        week.addWidget(label("Минуты чтения за последние 7 дней", muted=True))
        bars = QHBoxLayout()
        self.bars = []
        for _ in range(7):
            col = QVBoxLayout()
            number = label("", size=14)
            bar = QFrame()
            bar.setFixedWidth(44)
            bar.setStyleSheet("background:#5e9d94;border-radius:4px")
            day = label("", size=14, muted=True)
            col.addStretch()
            col.addWidget(number, alignment=Qt.AlignHCenter)
            col.addWidget(bar, alignment=Qt.AlignHCenter)
            col.addWidget(day, alignment=Qt.AlignHCenter)
            bars.addLayout(col, 1)
            self.bars.append((number, bar, day))
        self.empty_week = label("За последние семь дней пока нет чтения", muted=True)
        week.addWidget(self.empty_week, 0, Qt.AlignCenter)
        week.addLayout(bars, 1)
        layout.addLayout(plots, 2)
        footer = QHBoxLayout()
        footer.addWidget(label("Книги по категориям", size=19, bold=True))
        footer.addStretch()
        layout.addWidget(divider())
        layout.addLayout(footer)
        layout.addWidget(self.categories, 1)
        layout.addWidget(self.export, 0, Qt.AlignHCenter)
        layout.addWidget(self.status)
        self.refresh()

    @staticmethod
    def _card(parent):
        card = QFrame()
        card.setObjectName("chart")
        card.setStyleSheet("#chart {background:rgba(118,132,145,40);border-radius:13px}")
        parent.addWidget(card, 1)
        return QVBoxLayout(card)

    def set_categories(self, categories):
        self.category_names = [category.title for category in categories]
        self.set_books(getattr(self, "catalog", []))

    def set_books(self, books):
        self.catalog = list(books)
        counts = Counter({name: 0 for name in getattr(self, "category_names", [])})
        counts.update(book.category_title for book in self.catalog if book.category_title)
        self.books = dict(sorted(counts.items()))
        _show_rows(self.categories, list(self.books.items()))

    def refresh(self):
        try:
            sessions = self.repository.list()
        except sqlite3.Error:
            self.status.setText("Не удалось загрузить статистику.")
            return
        self.activity = daily_reading(sessions, date.today())
        self.export.setEnabled(True)
        readings = [seconds for _, seconds in self.activity]
        streak = best = run = 0
        for index, seconds in enumerate(readings):
            run = run + 1 if seconds else 0
            best = max(best, run)
            if index == streak and seconds:
                streak += 1
        for (value, detail), (number, note) in zip(
            self.metrics,
            [
                (f"{sum(s > 0 for s in readings)} из 30", "за последние 30 дней"),
                (str(streak), f"дней подряд · рекорд за месяц — {best}"),
                (duration_label(sum(readings)), "за последние 30 дней"),
                (duration_label(readings[0]), f"за неделю — {duration_label(sum(readings[:7]))}"),
            ],
        ):
            value.setText(number)
            detail.setText(note)
        for cell in self.cells:
            cell.clear()
            cell.setToolTip("")
            cell.setStyleSheet("background:transparent")
        first = self.activity[-1][0].weekday()
        maximum = max(1, max(readings))
        for n, (day, seconds) in enumerate(reversed(self.activity)):
            cell = self.cells[first + n]
            cell.setText(str(day.day))
            cell.setToolTip(f"{day:%d.%m.%Y} · {duration_label(seconds)}")
            color = (
                f"rgba(66,155,139,{85 + round(150 * seconds / maximum)})" if seconds else "rgba(112,125,137,37)"
            )
            cell.setStyleSheet(f"background:{color};border-radius:5px;padding-left:8px;font-size:14px")
        peak = max(1, max(readings[:7]))
        active = [(day, seconds) for day, seconds in reversed(self.activity[:7]) if seconds]
        self.empty_week.setVisible(not active)
        for i, (number, bar, caption) in enumerate(self.bars):
            if i >= len(active):
                number.clear()
                bar.setFixedHeight(0)
                bar.setToolTip("")
                caption.clear()
                continue
            day, seconds = active[i]
            number.setText("<1" if 0 < seconds < 60 else str(round(seconds / 60)))
            bar.setFixedHeight(max(4, round(136 * seconds / peak)) if seconds else 0)
            bar.setToolTip(duration_label(seconds))
            caption.setText(day.strftime("%d.%m"))

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Экспорт статистики", "reading-statistics.csv", "CSV (*.csv)"
        )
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
