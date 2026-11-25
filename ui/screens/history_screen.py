from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.activity_log import build_activity_timeline

KIND_FILTERS = ["Все", "Книга", "Чат", "Экспертная оценка"]


class HistoryScreen(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._events: list[dict] = []

        title = QLabel("История")
        title.setProperty("role", "title")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Поиск по истории…")
        self.search_input.textChanged.connect(self._rebuild_table)

        self.kind_filter = QComboBox()
        self.kind_filter.addItems(KIND_FILTERS)
        self.kind_filter.currentIndexChanged.connect(self._rebuild_table)

        filter_row = QHBoxLayout()
        filter_row.addWidget(self.search_input, 1)
        filter_row.addWidget(self.kind_filter)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Тип", "Событие", "Когда"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(title)
        layout.addLayout(filter_row)
        layout.addWidget(self.table, 1)

    def refresh(self, state):
        self._events = build_activity_timeline(state.current_user_id)
        self._rebuild_table()

    def _rebuild_table(self):
        query = self.search_input.text().strip().lower()
        kind = self.kind_filter.currentText()

        rows = self._events
        if kind != "Все":
            rows = [e for e in rows if e["kind"] == kind]
        if query:
            rows = [e for e in rows if query in e["label"].lower()]

        self.table.setRowCount(len(rows))
        for i, event in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(event["kind"]))
            self.table.setItem(i, 1, QTableWidgetItem(event["label"]))
            self.table.setItem(i, 2, QTableWidgetItem(event["timestamp"] or ""))
