from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from data.open_library import search_books

from .widgets import button, label


class SearchSignals(QObject):
    finished = Signal(object, str)


class SearchTask(QRunnable):
    def __init__(self, query):
        super().__init__()
        self.query = query
        self.signals = SearchSignals()

    def run(self):
        try:
            matches = search_books(self.query)
        except ValueError as error:
            self.signals.finished.emit((), str(error))
        else:
            self.signals.finished.emit(matches, "")


class OpenLibraryDialog(QDialog):
    def __init__(self, parent, title=""):
        super().__init__(parent)
        self.setWindowTitle("Поиск в Open Library")
        self.resize(690, 480)
        self.selected_book = None
        self.query = QLineEdit(title, placeholderText="Название книги", accessibleName="Название книги")
        self.search_button = button("Найти", self._search)
        self.search_button.setAutoDefault(False)
        self.query.returnPressed.connect(self._search)
        search = QHBoxLayout()
        search.addWidget(self.query, 1)
        search.addWidget(self.search_button)

        self.results = QListWidget(accessibleName="Результаты Open Library")
        self.results.currentItemChanged.connect(self._update_selection)
        self.results.itemDoubleClicked.connect(self._choose)
        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        self.choose_button = button("Выбрать", self._choose)
        self.choose_button.setAutoDefault(False)
        self.choose_button.setEnabled(False)
        cancel = button("Отмена", self.reject)
        cancel.setAutoDefault(False)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(self.choose_button)

        layout = QVBoxLayout(self)
        layout.addLayout(search)
        layout.addWidget(self.results, 1)
        layout.addWidget(self.status)
        layout.addLayout(actions)
        self.query.selectAll()
        self.query.setFocus()

    def _search(self):
        if not self.search_button.isEnabled():
            return
        title = self.query.text().strip()
        self.results.clear()
        if not title:
            self.status.setText("Введите название книги.")
            return
        self.query.setEnabled(False)
        self.search_button.setEnabled(False)
        self.status.setText("Ищем книги…")
        task = SearchTask(title)
        task.signals.finished.connect(self._show_results)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _show_results(self, matches, error):
        self.query.setEnabled(True)
        self.search_button.setEnabled(True)
        if error:
            self.status.setText(error)
            return
        self.status.setText("" if matches else "Книги с таким названием не найдены.")
        for book in matches:
            item = QListWidgetItem(f"{book.title} — {book.author or 'Автор не указан'}")
            item.setData(Qt.ItemDataRole.UserRole, book)
            self.results.addItem(item)
        if matches:
            self.results.setCurrentRow(0)

    def _update_selection(self, current):
        self.choose_button.setEnabled(current is not None)

    def _choose(self):
        item = self.results.currentItem()
        if item is not None:
            self.selected_book = item.data(Qt.ItemDataRole.UserRole)
            self.accept()
