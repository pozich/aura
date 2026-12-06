import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from data.app_settings import load_settings
from db import connection
from db.CRUD.categories import CategoryRepository
from ui.styles import THEMES, apply_theme


PANEL_ACTION_STYLE = (
    "QPushButton {background: transparent; border: none; color: #d4d4d4}"
    "QPushButton:hover, QPushButton:focus {color: #ffffff}"
)


def label(text, *, size=16, muted=False, bold=False):
    widget = QLabel(text)
    widget.setProperty("role", "muted" if muted else "text")
    widget.setStyleSheet(f"font-size: {size}px; font-weight: {'bold' if bold else 'normal'}")
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def button(text, action=None):
    widget = QPushButton(text)
    if action is not None:
        widget.clicked.connect(action)
    return widget


class AddBookDialog(QDialog):
    submitted = Signal(str, str, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Добавить книгу")
        self.setObjectName("AddBookDialog")
        self.setStyleSheet("QDialog#AddBookDialog {background: #131313; border-radius: 12px}")
        self.setFixedSize(580, 436)
        self.path = ""
        self.title_input = QLineEdit(placeholderText="Название книги")
        self.author_input = QLineEdit(placeholderText="Автор")
        self.filename = label("Файл не выбран", size=14, muted=True)
        self.status = label("", size=14)
        self.status.setWordWrap(True)
        self.submit = button("Создать", self._submit)
        self.submit.setFixedSize(192, 42)
        self.submit.setDefault(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 25)
        layout.setSpacing(16)
        layout.addWidget(label("Добавить", size=24, bold=True))
        layout.addWidget(label("Книга", muted=True))
        layout.addWidget(self.title_input)
        layout.addWidget(self.author_input)
        self.title_input.setFixedHeight(42)
        self.author_input.setFixedHeight(42)
        file_row = QHBoxLayout()
        file_row.addWidget(button("Выбрать файл…", self._choose_file), 2)
        file_row.addWidget(self.filename, 1)
        layout.addLayout(file_row)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addWidget(self.submit, alignment=Qt.AlignmentFlag.AlignHCenter)

    def _choose_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать книгу", "", "Книги (*.epub *.pdf *.fb2 *.fb2.zip)"
        )
        if path:
            self.path = path
            filename = Path(path).name
            self.filename.setText(self.filename.fontMetrics().elidedText(
                filename, Qt.TextElideMode.ElideMiddle, max(self.filename.width(), 115)
            ))
            self.filename.setToolTip(filename)
            if not self.title_input.text().strip():
                self.title_input.setText(Path(path).stem)

    def _submit(self):
        self.status.clear()
        self.submitted.emit(self.title_input.text(), self.author_input.text(), self.path)


class LibraryPage(QWidget):
    open_storage = Signal()
    search_changed = Signal(str)
    add_category_requested = Signal()

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.books = []
        self.catalog_has_books = False
        self.category_titles = []
        self.recommendations = []
        self.selected = 0
        self.search = QLineEdit(placeholderText="Поиск по названию или автору…")
        self.search.textChanged.connect(self.search_changed.emit)
        self.sort = QComboBox()
        self.sort.addItems(["По дате добавления", "По названию"])
        self.sort.currentIndexChanged.connect(self._select_sort)
        self.categories = label("Категории", muted=True)
        self.active_category = label("Все книги", size=32, bold=True)
        self.categories_hint = label("Добавьте книги, чтобы собрать свою библиотеку.", muted=True)
        self.categories_hint.setWordWrap(True)
        self.categories_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.other_categories = label("", size=18, muted=True)
        self.other_categories.setWordWrap(True)
        self.other_categories.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.category_list = QScrollArea()
        self.category_list.setFrameShape(QFrame.Shape.NoFrame)
        self.category_list.setWidgetResizable(True)
        self.category_list.setWidget(self.other_categories)
        self.category_list.setStyleSheet("QScrollArea {background: transparent}")
        self.category_list.viewport().setAutoFillBackground(False)
        self.add_category = button("+\nДобавить категорию", self.add_category_requested.emit)
        self.add_category.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_category.setCursor(Qt.CursorShape.PointingHandCursor)
        self.right_title = label("Рекомендации", size=21, bold=True)
        self.recommendations_hint = label(
            "Добавьте книгу, и мы предложим, что почитать дальше.", muted=True
        )
        self.recommendations_hint.setWordWrap(True)
        self.recommendations_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.add_link = button("+\nПерейти в хранилище", self.open_storage.emit)
        self.add_link.setStyleSheet(PANEL_ACTION_STYLE)
        self.add_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.recommendations_list = label("", size=16)
        self.empty_title = label("В библиотеке пока нет книг", size=22, bold=True)
        self.empty_caption = label("Добавьте первую книгу, чтобы начать чтение.", muted=True)
        self.details = label("", size=22, bold=True)
        self.details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.previous_book = button("‹", lambda: self._step(-1))
        self.next_book = button("›", lambda: self._step(1))
        for widget in (
            self.search, self.sort, self.categories, self.active_category,
            self.categories_hint, self.category_list, self.add_category,
            self.right_title, self.recommendations_hint, self.add_link,
            self.recommendations_list, self.empty_title, self.empty_caption,
            self.details, self.previous_book, self.next_book,
        ):
            widget.setParent(self)
        self._refresh()

    def set_books(self, books):
        self.catalog_has_books = bool(books)
        self.set_search_results(books)

    def set_search_results(self, books):
        self.books = list(books)
        self.selected = 0
        self._select_sort(self.sort.currentIndex())

    def set_recommendations(self, titles):
        self.recommendations = list(titles)
        self._refresh()

    def set_categories(self, categories):
        self.category_titles = [category.title for category in categories]
        self._refresh()

    def _select_sort(self, index):
        self.books.sort(key=(lambda book: book.title.casefold()) if index else (lambda book: book.id))
        self._refresh()

    def _step(self, direction):
        self.selected = max(0, min(self.selected + direction, len(self.books) - 1))
        self._refresh()

    def _refresh(self):
        has_books = bool(self.books)
        self.search.setVisible(self.catalog_has_books)
        self.sort.setVisible(self.catalog_has_books)
        self.right_title.setVisible(self.catalog_has_books)
        self.recommendations_hint.setVisible(not self.catalog_has_books)
        self.add_link.setVisible(not self.catalog_has_books)
        self.recommendations_list.setVisible(self.catalog_has_books)
        self.recommendations_list.setText("\n\n".join(self.recommendations[:5]) or "Рекомендаций пока нет")
        self.empty_title.setVisible(not has_books)
        self.empty_caption.setVisible(not has_books)
        if not has_books and self.search.text():
            self.empty_title.setText("Книги не найдены")
            self.empty_caption.setText("Попробуйте изменить запрос.")
        else:
            self.empty_title.setText("В библиотеке пока нет книг")
            self.empty_caption.setText("Добавьте первую книгу, чтобы начать чтение.")
        self.categories.setVisible(self.catalog_has_books)
        self.active_category.setVisible(self.catalog_has_books)
        self.categories_hint.setVisible(not self.catalog_has_books)
        titles = self.category_titles or list(dict.fromkeys(
            book.category_title for book in self.books if book.category_title
        ))
        self.category_list.setVisible(bool(titles))
        self.other_categories.setText("\n\n".join(titles))
        self.other_categories.setMinimumHeight(self.other_categories.sizeHint().height())
        self.details.setVisible(has_books)
        self.previous_book.setVisible(self.selected > 0)
        self.next_book.setVisible(self.selected + 1 < len(self.books))
        if has_books:
            book = self.books[self.selected]
            self.details.setText(f"{book.author}\n{book.title}")
        self._position_widgets()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_widgets()

    def _position_widgets(self):
        width = self.width()
        mid = width // 2
        self.search.setGeometry(28, 29, max(200, width - 352), 43)
        self.sort.setGeometry(width - 308, 29, 280, 43)
        self.categories.setGeometry(32, 111, 222, 30)
        self.active_category.setGeometry(32, 176, 220, 45)
        self.categories_hint.setGeometry(44, 111, 250, 56)
        action_y = (self.height() - 126) // 2
        if self.catalog_has_books:
            action_y = max(action_y, 390)
        self.add_category.setGeometry(40, action_y, 258, 126)
        list_y = 235 if self.catalog_has_books else 178
        self.category_list.setGeometry(44, list_y, 250, max(0, action_y - list_y))
        self.right_title.setGeometry(width - 290, 111, 250, 36)
        self.recommendations_hint.setGeometry(width - 290, 111, 250, 56)
        self.add_link.setGeometry(width - 294, (self.height() - 126) // 2, 258, 126)
        self.recommendations_list.setGeometry(width - 290, 167, 250, 330)
        self.recommendations_list.setWordWrap(True)
        self.recommendations_list.setAlignment(Qt.AlignmentFlag.AlignTop)
        for widget, y in ((self.empty_title, -28), (self.empty_caption, 13)):
            widget.setGeometry(mid - 330, self.height() // 2 + y, 660, 35)
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.details.setGeometry(mid - 320, 503, 640, 75)
        self.previous_book.setGeometry(mid - 344, 520, 44, 42)
        self.next_book.setGeometry(mid + 300, 520, 44, 42)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        center = width / 2
        palette = THEMES[self.theme]
        painter.fillRect(self.rect(), QColor(palette["bg"]))
        glow = QRadialGradient(QPointF(center, height / 2), 440)
        color = QColor("#ffffff" if self.theme == "amoled" else palette["accent"])
        for stop, alpha in ((0, 51), (0.43, 29), (0.74, 9), (1, 0)):
            color.setAlpha(alpha)
            glow.setColorAt(stop, color)
        painter.fillRect(self.rect(), glow)

        colors = ("#791b3a", "#155e75", "#44306b", "#284d58", "#532867")
        for i in range(max(0, self.selected - 2), min(len(self.books), self.selected + 3)):
            offset = i - self.selected
            w = 204 if offset == 0 else 178 if abs(offset) == 1 else 164
            h = w * 3 // 2
            x = round(center + offset * 250 - w / 2)
            y = 145 + (306 - h) // 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors[i % len(colors)]))
            painter.drawRoundedRect(x, y, w, h, 10, 10)
            painter.setPen(QColor("#ffffff"))
            text = painter.fontMetrics().elidedText(self.books[i].title, Qt.TextElideMode.ElideRight, w - 24)
            painter.drawText(x + 12, y + h - 45, text)

        for x, direction in ((0, 1), (width, -1)):
            fade = QLinearGradient(x, 0, x + direction * 416, 0)
            edge = QColor(palette["bg"])
            fade.setColorAt(0, edge)
            fade.setColorAt(0.70, edge)
            edge.setAlpha(0)
            fade.setColorAt(1, edge)
            painter.fillRect(x if direction == 1 else x - 416, 83, 416, max(0, height - 110), fade)


class CatalogWindow(QMainWindow):
    add_book_requested = Signal(str, str, str)
    search_requested = Signal(str)
    add_category_requested = Signal(str)

    def __init__(self, theme="amoled"):
        super().__init__()
        self.setWindowTitle("Aura")
        self.setMinimumSize(1600, 900)
        self.resize(1600, 900)
        self.library = LibraryPage(theme)
        self.library.open_storage.connect(self.show_storage)
        self.library.search_changed.connect(self.search_requested.emit)
        self.library.add_category_requested.connect(self._request_category)
        self.dialog = AddBookDialog(self)
        self.dialog.submitted.connect(self.add_book_requested.emit)

        self.storage = QWidget()
        storage_layout = QVBoxLayout(self.storage)
        storage_layout.setContentsMargins(38, 30, 38, 10)
        heading = QHBoxLayout()
        heading.addWidget(label("Все книги", size=20, bold=True))
        heading.addStretch()
        storage_layout.addLayout(heading)

        tiles = QWidget()
        self.storage_grid = QGridLayout(tiles)
        self.storage_grid.setContentsMargins(0, 0, 0, 0)
        self.storage_grid.setSpacing(24)
        self.storage_grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(tiles)
        storage_layout.addWidget(scroll, 1)
        self.set_books([])

        self.stack = QStackedWidget()
        self.stack.addWidget(self.library)
        self.stack.addWidget(self.storage)

        bar = QFrame()
        bar.setStyleSheet(
            "QFrame {background: #111111}"
            "QPushButton {background: transparent; border: 0; border-radius: 0;"
            "border-bottom: 2px solid transparent; color: #9b9b9b}"
            "QPushButton:enabled:hover {background: #252525}"
            "QPushButton:checked {color: #ffffff; border-bottom-color: #ffffff}"
            "QPushButton:disabled {color: #9b9b9b}"
        )
        nav = QHBoxLayout(bar)
        nav.setContentsMargins(16, 0, 16, 0)
        self.library_tab = button("Библиотека", self.show_library)
        self.storage_tab = button("Хранилище", self.show_storage)
        tabs = QButtonGroup(bar)
        for tab in (self.library_tab, self.storage_tab):
            tab.setCheckable(True)
            tab.setFixedHeight(62)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tabs.addButton(tab)
            nav.addWidget(tab)
        for name in ("Чат", "Экспертная оценка", "Статистика", "История", "Настройки"):
            tab = button(name)
            tab.setEnabled(False)
            nav.addWidget(tab)
        nav.addStretch()
        bar.setFixedHeight(62)

        footer = QHBoxLayout()
        footer.setContentsMargins(68, 0, 68, 15)
        footer.setSpacing(10)
        message = QLineEdit(placeholderText="Сообщение…")
        message.setEnabled(False)
        message.setFixedHeight(48)
        send = button(">")
        send.setAccessibleName("Отправить сообщение")
        send.setToolTip("Отправить")
        send.setFixedSize(48, 48)
        send.setStyleSheet("border-radius: 8px; padding: 0; font-size: 22px")
        send.setEnabled(False)
        footer.addWidget(message, 1)
        footer.addWidget(send)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.addWidget(self.stack, 1)
        layout.addLayout(footer)
        self.setCentralWidget(body)
        self.show_library()

    def show_library(self):
        self.stack.setCurrentWidget(self.library)
        self.library_tab.setChecked(True)

    def show_storage(self):
        self.stack.setCurrentWidget(self.storage)
        self.storage_tab.setChecked(True)

    def set_books(self, books):
        books = list(books)
        self.library.set_books(books)
        while self.storage_grid.count():
            item = self.storage_grid.takeAt(0)
            item.widget().deleteLater()
        for index, book in enumerate(books):
            card = label(f"{book.title}\n{book.author}", size=18)
            card.setWordWrap(True)
            card.setContentsMargins(16, 12, 16, 12)
            card.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
            card.setFixedSize(180, 270)
            card.setStyleSheet("background: #401c36; border-radius: 10px; color: #ffffff")
            self.storage_grid.addWidget(card, index // 7, index % 7)
        index = len(books)
        add = button("+\nДобавить", self.dialog.open)
        add.setFixedSize(180, 270)
        self.storage_grid.addWidget(add, index // 7, index % 7)

    def show_add_error(self, message):
        self.dialog.status.setText(message)

    def set_search_results(self, books):
        self.library.set_search_results(books)

    def set_categories(self, categories):
        self.library.set_categories(categories)

    def _request_category(self):
        title, accepted = QInputDialog.getText(self, "Новая категория", "Название категории")
        if accepted:
            self.add_category_requested.emit(title)

    def book_saved(self, books):
        self.library.search.clear()
        self.set_books(books)
        self.dialog.close()
        self.dialog.title_input.clear()
        self.dialog.author_input.clear()
        self.dialog.status.clear()
        self.dialog.path = ""
        self.dialog.filename.setText("Файл не выбран")
        self.dialog.filename.setToolTip("")
        self.show_library()


def main():
    app = QApplication(sys.argv)
    settings = load_settings()
    theme = settings["theme"]
    apply_theme(app, theme, settings["font_size"], settings["font_family"])
    window = CatalogWindow(theme)
    window.add_book_requested.connect(
        lambda *_: window.show_add_error("Сохранение ещё не подключено.")
    )
    db = connection.connect()
    try:
        connection.init_db(db)
        categories = CategoryRepository(db)
        window.set_categories(categories.list())

        def add_category(title):
            try:
                categories.add(title)
            except ValueError as error:
                window.statusBar().showMessage(str(error), 5000)
                return
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorname != "SQLITE_CONSTRAINT_UNIQUE":
                    raise
                window.statusBar().showMessage("Категория с таким названием уже есть", 5000)
                return
            window.set_categories(categories.list())

        window.add_category_requested.connect(add_category)
        window.show()
        return app.exec()
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
