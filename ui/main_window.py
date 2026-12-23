import sqlite3
import sys
from pathlib import Path
from time import monotonic, time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from data.app_settings import load_settings
from data.book_import import BOOK_FILTER
from data.gemini_settings import load_gemini_key
from db import connection
from db.catalog_ownership import claim_unassigned_catalog, has_unassigned_catalog
from db.CRUD.ai_history import AiHistoryRepository
from db.CRUD.book_analysis import BookAnalysisRepository
from db.CRUD.books import BookRepository
from db.CRUD.categories import CategoryRepository
from db.CRUD.expert_sessions import ExpertSessionRepository
from db.CRUD.notebooks import NotebookRepository
from db.CRUD.reading_sessions import ReadingSessionRepository
from db.CRUD.users import UserRepository
from ui.auth import AuthWindow
from ui.catalog.book_analysis import BookAnalysisPage
from ui.catalog.book_recommendations import BookRecommendationsPage
from ui.catalog.chat import AiHistoryPage, ChatPage
from ui.catalog.comparison import ComparisonPage
from ui.catalog.expert_sessions import ExpertSessionsPage
from ui.catalog.library import LibraryPage
from ui.catalog.notebooks import NotebooksPage
from ui.catalog.reader import READ_ERRORS, BookReader
from ui.catalog.reading_activity import ReadingHistoryPage, ReadingStatisticsPage
from ui.catalog.settings import SettingsPage
from ui.catalog.storage import BookEditor, StoragePage
from ui.catalog.widgets import button
from ui.styles import apply_theme


class CatalogWindow(QMainWindow):
    add_book_requested = Signal(str, str, str, str, object)
    add_category_requested = Signal(str)
    delete_category_requested = Signal(int)
    delete_book_requested = Signal(int)
    move_book_requested = Signal(int, object)
    sign_out_requested = Signal()

    def __init__(self, theme="amoled", key_loader=None):
        super().__init__()
        self.setWindowTitle("Aura")
        self.setMinimumSize(1600, 900)
        self.resize(1600, 900)
        self.library = LibraryPage(theme)
        self.library.open_storage.connect(self.show_storage)
        self.library.add_category_requested.connect(self._request_category)
        self.library.delete_category_requested.connect(self.delete_category_requested.emit)
        self.storage = StoragePage(key_loader)
        self.storage.add_book_requested.connect(self.add_book_requested.emit)
        self.storage.add_category_requested.connect(self._request_category)
        self.storage.delete_book_requested.connect(self.delete_book_requested.emit)
        self.storage.move_book_requested.connect(self.move_book_requested.emit)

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
            "Блокноты",
            "Чат",
            "ИИ",
            "Экспертная оценка",
            "Статистика",
            "История",
            "Настройки",
        ):
            self._add_navigation_button(title)
        nav.addStretch()
        self.register_screen("Библиотека", self.library)
        self.register_screen("Хранилище", self.storage)
        self.comparison = ComparisonPage()
        self.evaluation = QTabWidget()
        self.evaluation.addTab(self.comparison, "Ручное сравнение")
        self.register_screen("Экспертная оценка", self.evaluation)
        bar.setFixedHeight(62)

        footer = QHBoxLayout()
        footer.setContentsMargins(68, 0, 68, 15)
        footer.setSpacing(10)
        message = QLineEdit(placeholderText="Спросить Gemini о книгах…", maxLength=2000)
        self.message = message
        message.setFixedHeight(48)
        send = button(">")
        send.setAccessibleName("Отправить сообщение")
        send.setToolTip("Отправить")
        send.setFixedSize(48, 48)
        send.setStyleSheet("border-radius: 8px; padding: 0; font-size: 22px")
        self.send = send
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
        self.comparison.set_books(books)
        stats = self.screens.get("Статистика")
        if stats is not None:
            stats.set_books(books)
        ai = self.screens.get("ИИ")
        if ai is not None:
            for index in range(ai.count()):
                page = ai.widget(index)
                if isinstance(page, (BookAnalysisPage, BookRecommendationsPage)):
                    page.set_books(books)

    def show_add_error(self, message):
        self.storage.show_add_error(message)

    def set_categories(self, categories):
        categories = list(categories)
        self.library.set_categories(categories)
        self.storage.set_categories(categories)

    def _request_category(self):
        title, accepted = QInputDialog.getText(
            self, "Новая категория", "Название категории"
        )
        if accepted:
            self.add_category_requested.emit(title)

    def book_saved(self, books):
        self.library.search.clear()
        self.set_books(books)
        if self.storage.finish_import():
            self.show_library()


def _create_catalog_window(db, theme, users, user_id):
    window = CatalogWindow(theme, lambda: load_gemini_key(db))
    window.user_id = user_id
    settings_page = SettingsPage(db, users, user_id)
    settings_page.sign_out_requested.connect(window.sign_out_requested.emit)
    window.register_screen("Настройки", settings_page)
    profile = users.get_profile(user_id)
    recipient = profile.email if profile is not None else ""
    window.evaluation.addTab(ExpertSessionsPage(ExpertSessionRepository(db, user_id), recipient), "Экспертные сессии")
    window.register_screen("Блокноты", NotebooksPage(NotebookRepository(db, user_id)))
    profiles = BookAnalysisRepository(db, user_id)
    requests = AiHistoryRepository(db, user_id)

    def key_loader():
        return load_gemini_key(db)

    chat = ChatPage(requests, key_loader, window.message, window.send)
    window.register_screen("Чат", chat)

    def submit_message():
        window.show_screen("Чат")
        chat.submit(window.library.catalog)

    window.message.returnPressed.connect(submit_message)
    window.send.clicked.connect(submit_message)
    ai = QTabWidget()
    analysis = BookAnalysisPage(profiles, key_loader, requests)
    selection = BookRecommendationsPage(profiles, key_loader, requests)
    ai.addTab(analysis, "Анализ книги")
    ai.addTab(selection, "Подбор книг")
    ai_history = AiHistoryPage(requests)
    ai.addTab(ai_history, "История запросов")
    for page in (chat, analysis, selection):
        page.saved.connect(ai_history.refresh)
    window.register_screen("ИИ", ai)
    sessions = ReadingSessionRepository(db, user_id)
    history = ReadingHistoryPage(sessions, recipient)
    stats = ReadingStatisticsPage(sessions)
    window.register_screen("История", history)
    window.register_screen("Статистика", stats)
    categories = CategoryRepository(db, user_id)
    books = BookRepository(db, user_id)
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

    def add_book(title, author, path, category_title, cover_data):
        try:
            file_path = str(Path(path).absolute()) if path else None
            books.add(title, author, category_title=category_title, cover_data=cover_data, file_path=file_path)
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
        window.set_categories(categories.list())
        window.book_saved(books.list())

    def refresh_books():
        window.set_books(books.list())

    def edit_book(book):
        dialog = BookEditor(window, book, books)
        if dialog.exec():
            refresh_books()
            window.statusBar().showMessage("Изменения сохранены.", 3000)
        dialog.deleteLater()

    window.storage.edit_requested.connect(edit_book)

    def read_book(book):
        path = Path(book.file_path) if book.file_path else None
        needs_file = path is None or not path.is_file()
        if needs_file:
            selected, _ = QFileDialog.getOpenFileName(
                window, "Укажите файл книги" if path is None else "Файл книги не найден. Укажите новый путь",
                "", BOOK_FILTER,
            )
            if not selected:
                return
            path = Path(selected).absolute()

        reader = BookReader(window, book.title)
        visited = set()

        def save_position(position):
            visited.add(position)
            try:
                if books.save_reading_position(book.id, position):
                    return
            except sqlite3.Error:
                pass
            QMessageBox.warning(reader, "Чтение книги", "Не удалось сохранить позицию чтения.")

        try:
            reader.load(path, position=books.reading_position(book.id))
            if needs_file:
                if not books.set_file_path(book.id, str(path)):
                    window.statusBar().showMessage("Книга больше не доступна.", 5000)
                    return
                book.file_path = str(path)
            reader.position_changed.connect(save_position)
            visited.add(reader.index)
            started_at = int(time())
            started = monotonic()
            reader.exec()
            elapsed = max(1, round(monotonic() - started))
            try:
                sessions.add(book.id, started_at, elapsed, len(visited))
            except sqlite3.Error:
                window.statusBar().showMessage("Не удалось сохранить сеанс чтения.", 5000)
            else:
                history.refresh()
                stats.refresh()
        except READ_ERRORS:
            QMessageBox.warning(window, "Чтение книги", "Не удалось прочитать файл книги.")
        except sqlite3.Error:
            window.statusBar().showMessage("Не удалось загрузить данные книги или сохранить путь.", 5000)
        finally:
            reader.release()

    def confirm_delete(title, message):
        buttons = QMessageBox.StandardButton
        return QMessageBox.question(window, title, message, buttons.Yes | buttons.No, buttons.No) == buttons.Yes

    def delete_book(book_id):
        if not confirm_delete("Удалить книгу?", "Книга будет удалена из библиотеки и хранилища."):
            return
        try:
            books.delete(book_id)
        except sqlite3.Error:
            window.statusBar().showMessage("Не удалось удалить книгу.", 5000)
            return
        refresh_books()

    def delete_category(category_id):
        if not confirm_delete("Удалить категорию?", "Книги из этой категории останутся в библиотеке."):
            return
        try:
            categories.delete(category_id)
        except sqlite3.Error:
            window.statusBar().showMessage("Не удалось удалить категорию.", 5000)
            return
        window.set_categories(categories.list())
        refresh_books()

    def move_book(book_id, category_id):
        if window.user_id is None:
            return
        try:
            books.set_category(book_id, category_id)
        except sqlite3.Error:
            window.statusBar().showMessage("Не удалось изменить категорию книги.", 5000)
            return
        refresh_books()

    window.add_category_requested.connect(add_category)
    window.add_book_requested.connect(add_book)
    window.library.read_requested.connect(read_book)
    window.delete_book_requested.connect(delete_book)
    window.delete_category_requested.connect(delete_category)
    window.move_book_requested.connect(move_book, Qt.ConnectionType.QueuedConnection)
    return window


def main():
    app = QApplication(sys.argv)
    settings = load_settings()
    theme = settings["theme"]
    apply_theme(app, theme, settings["font_size"], settings["font_family"])
    db = connection.connect()
    try:
        connection.init_db(db)
        users = UserRepository(db)
        auth = None
        catalog = None

        def replace_window(current, next_window):
            next_window.setGeometry(current.normalGeometry())
            if current.isMaximized():
                next_window.showMaximized()
            else:
                next_window.show()
            current.close()

        def show_auth(previous=None):
            nonlocal auth
            auth = AuthWindow(users)
            auth.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            auth.authenticated.connect(open_catalog)
            if previous is None:
                auth.show()
            else:
                replace_window(previous, auth)

        def sign_out():
            nonlocal catalog
            if catalog is None:
                return
            previous, catalog = catalog, None
            previous.user_id = None
            previous.screens["Настройки"].cancel_key_check()
            show_auth(previous)

        def open_catalog(user_id):
            nonlocal auth, catalog
            if auth is None:
                return
            if has_unassigned_catalog(db):
                buttons = QMessageBox.StandardButton
                answer = QMessageBox.question(
                    auth, "Перенести старый каталог?",
                    "В Aura есть книги или категории, добавленные до появления аккаунтов. "
                    "Перенести их в аккаунт, в который вы только что вошли?",
                    buttons.Yes | buttons.No, buttons.No,
                )
                if answer == buttons.Yes:
                    try:
                        claim_unassigned_catalog(db, user_id)
                    except sqlite3.Error:
                        QMessageBox.warning(
                            auth, "Перенос каталога", "Не удалось перенести старый каталог. "
                            "Данные сохранены. Повторите попытку при следующем входе.",
                        )
            catalog = _create_catalog_window(db, theme, users, user_id)
            catalog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            catalog.sign_out_requested.connect(sign_out)
            previous, auth = auth, None
            replace_window(previous, catalog)

        show_auth()
        return app.exec()
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
