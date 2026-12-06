import sqlite3
import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from data.app_settings import load_settings
from db import connection
from db.CRUD.books import BookRepository
from db.CRUD.categories import CategoryRepository
from ui.catalog.library import LibraryPage
from ui.catalog.settings import SettingsPage
from ui.catalog.storage import StoragePage
from ui.catalog.widgets import button
from ui.styles import apply_theme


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
        self.storage = StoragePage()
        self.storage.add_book_requested.connect(self.add_book_requested.emit)

        self.stack = QStackedWidget()
        self.screens = {}
        self.navigation_buttons = {}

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
        self.navigation = nav
        self.tabs = QButtonGroup(bar)
        for title in (
            "Библиотека",
            "Хранилище",
            "Чат",
            "Экспертная оценка",
            "Статистика",
            "История",
            "Настройки",
        ):
            self._add_navigation_button(title)
        nav.addStretch()
        self.register_screen("Библиотека", self.library)
        self.register_screen("Хранилище", self.storage)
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

    def _add_navigation_button(self, title):
        tab = button(title, lambda: self.show_screen(title))
        tab.setCheckable(True)
        tab.setFixedHeight(62)
        tab.setCursor(Qt.CursorShape.PointingHandCursor)
        tab.setEnabled(False)
        self.tabs.addButton(tab)
        self.navigation.insertWidget(len(self.navigation_buttons), tab)
        self.navigation_buttons[title] = tab

    def register_screen(self, title, screen):
        if title in self.screens:
            raise ValueError(f"Экран уже зарегистрирован: {title}")
        if title not in self.navigation_buttons:
            self._add_navigation_button(title)
        self.screens[title] = screen
        self.stack.addWidget(screen)
        self.navigation_buttons[title].setEnabled(True)

    def show_screen(self, title):
        self.stack.setCurrentWidget(self.screens[title])
        self.navigation_buttons[title].setChecked(True)

    def show_library(self):
        self.show_screen("Библиотека")

    def show_storage(self):
        self.show_screen("Хранилище")

    def set_books(self, books):
        books = list(books)
        self.library.set_books(books)
        self.storage.set_books(books)

    def show_add_error(self, message):
        self.storage.show_add_error(message)

    def set_search_results(self, books):
        self.library.set_search_results(books)

    def set_categories(self, categories):
        self.library.set_categories(categories)

    def _request_category(self):
        title, accepted = QInputDialog.getText(
            self, "Новая категория", "Название категории"
        )
        if accepted:
            self.add_category_requested.emit(title)

    def book_saved(self, books):
        self.library.search.clear()
        self.set_books(books)
        self.storage.reset_form()
        self.show_library()


def main():
    app = QApplication(sys.argv)
    settings = load_settings()
    theme = settings["theme"]
    apply_theme(app, theme, settings["font_size"], settings["font_family"])
    window = CatalogWindow(theme)
    db = connection.connect()
    try:
        connection.init_db(db)
        window.register_screen("Настройки", SettingsPage(db))
        categories = CategoryRepository(db)
        books = BookRepository(db)
        window.set_categories(categories.list())
        window.set_books(books.list())

        def add_category(title):
            try:
                categories.add(title)
            except ValueError as error:
                window.statusBar().showMessage(str(error), 5000)
                return
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorname != "SQLITE_CONSTRAINT_UNIQUE":
                    raise
                window.statusBar().showMessage(
                    "Категория с таким названием уже есть", 5000
                )
                return
            window.set_categories(categories.list())

        def add_book(title, author):
            try:
                books.add(title, author)
            except ValueError as error:
                window.show_add_error(str(error))
                return
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorname != "SQLITE_CONSTRAINT_UNIQUE":
                    raise
                window.statusBar().showMessage(
                    "Книга с таким названием и автором уже есть", 5000
                )
                return
            window.book_saved(books.list())

        window.add_category_requested.connect(add_category)
        window.add_book_requested.connect(add_book)
        window.show()
        return app.exec()
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
