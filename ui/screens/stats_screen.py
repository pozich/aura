from __future__ import annotations

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class StatsScreen(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = None

        title = QLabel("Статистика библиотеки")
        title.setProperty("role", "title")

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Категория", "Книг", "Средний объём, стр."])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setMaximumHeight(220)

        self.export_button = QPushButton("Экспорт в CSV")
        self.export_button.clicked.connect(self._on_export)
        export_row = QHBoxLayout()
        export_row.addStretch()
        export_row.addWidget(self.export_button)

        self.chart_view = QChartView()
        self.chart_view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.chart_view.setMinimumHeight(320)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addWidget(self.table)
        layout.addLayout(export_row)
        layout.addWidget(self.chart_view, 1)

    def refresh(self, state):
        self._state = state
        rows = self._rows_by_category(state)
        self._rebuild_table(rows)
        self._rebuild_chart(rows)

    @staticmethod
    def _rows_by_category(state) -> list[tuple[str, int, float]]:
        names = state.cateogories_with_books() or ["Без категории"]
        rows = []
        for name in names:
            books = state.books_in_category(name)
            if not books:
                continue
            pages = [b.pages for b in books if b.pages]
            avg_pages = sum(pages) / len(pages) if pages else 0.0
            rows.append((name, len(books), avg_pages))
        return rows

    def _on_export(self):
        if self.table.rowCount() == 0:
            QMessageBox.information(self, "Нет данных", "В библиотеке пока нет книг для экспорта.")
            return

        path, _filter = QFileDialog.getSaveFileName(
            self, "Экспорт статистики", "library_stats.csv", "CSV (*.csv)"
        )
        if not path:
            return

        import csv

        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Категория", "Книг", "Средний объём, стр."])
            for row in range(self.table.rowCount()):
                writer.writerow(
                    [self.table.item(row, col).text() for col in range(3)]
                )

        QMessageBox.information(self, "Готово", f"Статистика сохранена в {path}")

    def _rebuild_table(self, rows: list[tuple[str, int, float]]):
        self.table.setRowCount(len(rows))
        for i, (name, count, avg_pages) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(name))
            self.table.setItem(i, 1, QTableWidgetItem(str(count)))
            self.table.setItem(i, 2, QTableWidgetItem(f"{avg_pages:.0f}" if avg_pages else "—"))

    def _rebuild_chart(self, rows: list[tuple[str, int, float]]):
        chart = QChart()
        chart.setTitle("Книг по категориям")
        chart.legend().hide()
        chart.setBackgroundVisible(False)

        bar_set = QBarSet("Книг")
        categories = []
        for name, count, _avg_pages in rows:
            bar_set.append(count)
            categories.append(name)

        series = QBarSeries()
        series.append(bar_set)
        chart.addSeries(series)

        axis_x = QBarCategoryAxis()
        axis_x.append(categories)
        chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        series.attachAxis(axis_x)

        axis_y = QValueAxis()
        max_count = max((count for _n, count, _a in rows), default=1)
        axis_y.setRange(0, max(max_count, 1))
        axis_y.setLabelFormat("%d")
        chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(axis_y)

        self.chart_view.setChart(chart)
