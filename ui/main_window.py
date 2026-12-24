import re
import sqlite3
import sys
from pathlib import Path
from time import monotonic, time

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from data.app_settings import load_settings
from data.book_import import BOOK_FILTER
from data.discovery import suggestions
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
from ui.catalog.chat import ChatPage
from ui.catalog.comparison import ComparisonPage
from ui.catalog.expert_sessions import ExpertSessionsPage
from ui.catalog.icons import app_icon, decorate
from ui.catalog.library import LibraryPage
from ui.catalog.notebooks import NotebooksPage
from ui.catalog.overlay import ChatOverlay
from ui.catalog.reader import READ_ERRORS, BookReader
from ui.catalog.reading_activity import ReadingHistoryPage, ReadingStatisticsPage
from ui.catalog.settings import SettingsPage
from ui.catalog.shortcuts import DEFAULTS, KeyButton, sequence
from ui.catalog.storage import BookEditor, StoragePage
from ui.catalog.widgets import button, label
from ui.styles import THEMES, apply_theme, text_primary_for, text_secondary_for


class CatalogWindow(QMainWindow):
    add_book_requested = Signal(str, str, str, str, object)
    add_category_requested = Signal(str)
    delete_category_requested = Signal(int)
    delete_book_requested = Signal(int)
    move_book_requested = Signal(int, object)
    sign_out_requested = Signal()

    def __init__(self, theme="navy", key_loader=None):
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
        effect = QGraphicsOpacityEffect(self.stack)
        effect.setOpacity(1)
        self.stack.setGraphicsEffect(effect)
        self.fade = QPropertyAnimation(effect, b"opacity", self)
        self.fade.setDuration(175)
        self.fade.setEasingCurve(QEasingCurve.OutCubic)
        self.fade.setStartValue(0.68)
        self.fade.setEndValue(1.0)
        self.screens = {}
        self.navigation_buttons = {}

        bar = QFrame()
        self.bar = bar
        self.theme = theme
        self.bindings = DEFAULTS.copy()
        nav = QHBoxLayout(bar)
        nav.setContentsMargins(16, 0, 16, 0)
        brand = label("")
        brand.setPixmap(app_icon().pixmap(32, 32))
        brand.setAccessibleName("Aura")
        brand.setContentsMargins(0, 0, 12, 0)
        nav.addWidget(brand)
        self.navigation = nav
        self.tabs = QButtonGroup(bar)
        for title in (
            "Библиотека",
            "Хранилище",
            "Чат",
            "ИИ",
            "Статистика",
            "Настройки",
        ):
            self._add_navigation_button(title)
        nav.addStretch()
        self.register_screen("Библиотека", self.library)
        self.register_screen("Хранилище", self.storage)
        self.groups = {}
        self.roots = {}
        self.comparison = ComparisonPage()
        self.evaluation = QTabWidget()
        self.evaluation.setObjectName("evaluation")
        self.evaluation.addTab(self.comparison, "Ручное сравнение")
        bar.setFixedHeight(62)

        footer = QHBoxLayout()
        footer.setContentsMargins(68, 0, 68, 15)
        footer.setSpacing(10)
        message = QLineEdit(placeholderText="Спросить Gemini о книгах…", maxLength=2000)
        self.message = message
        message.setFixedHeight(48)
        send = button("")
        send.setAccessibleName("Отправить сообщение")
        send.setToolTip("Отправить")
        send.setFixedSize(48, 48)
        send.setStyleSheet("border-radius: 8px; padding: 0; font-size: 22px")
        self.send = send
        self.toggle_chat = button("", self.toggle_panel)
        self.toggle_chat.setToolTip("Открыть или свернуть чат")
        self.toggle_chat.setFixedSize(48, 48)
        footer.addWidget(self.toggle_chat)
        footer.addWidget(message, 1)
        footer.addWidget(send)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.addWidget(self.stack, 1)
        self.panel = ChatOverlay(body, self.stack)
        self.stack.installEventFilter(self)
        self.quote = label("", size=14, muted=True)
        self.quote.setContentsMargins(10, 0, 10, 0)
        self.quote.setFixedSize(310, 48)
        footer.insertWidget(1, self.quote)
        self.quote.hide()
        layout.addLayout(footer)
        self.reader = None
        self.chat = None
        self.open_book = None
        self.reader_started = None
        QApplication.instance().applicationStateChanged.connect(self._app_state)
        self.stack.currentChanged.connect(self.screen_changed)
        QApplication.instance().installEventFilter(self)
        self.setCentralWidget(body)
        self.apply_palette(theme)
        self.show_library()

    def apply_palette(self, theme):
        self.theme = theme
        palette = THEMES[theme]
        normal, muted = text_primary_for(theme), text_secondary_for(theme)
        self.quote.setStyleSheet(f"background:{palette['bg2']};color:{normal};font-size:14px")
        self.bar.setStyleSheet(
            f"QFrame {{background:{palette['bg2']}}}"
            f"QPushButton {{background:transparent;border:0;padding:4px 12px;border-radius:0;"
            f"border-bottom:2px solid transparent;color:{muted}}}"
            "QPushButton:hover {background:rgba(126,140,161,35)}"
            f"QPushButton:checked {{color:{normal};border-bottom-color:{normal}}}"
        )
        for title, tab in self.navigation_buttons.items():
            decorate(tab, title, theme, 18)
        decorate(self.send, "send", theme, 23)
        decorate(self.toggle_chat, "up" if self.panel.isHidden() else "down", theme)
        if self.reader:
            self.reader.apply_icons(theme)
        self.library.change_theme(theme)

    def update_quote(self):
        text = ""
        if self.reader and self.stack.currentWidget() == self.reader and not self.reader.text.isHidden():
            text = " ".join(self.reader.text.textCursor().selectedText().split())
        self.quote.setText("❝  " + self.quote.fontMetrics().elidedText(text, Qt.ElideRight, 282))
        self.quote.setToolTip(text)
        self.quote.setVisible(bool(text))
        self.place_chat()

    def place_chat(self):
        self.panel.place()

    def eventFilter(self, obj, event):
        if obj is self.stack and event.type() in (QEvent.Resize, QEvent.Move):
            self.place_chat()
        if event.type() != QEvent.KeyPress or not isinstance(obj, QWidget) or obj.window() != self:
            return False
        if QApplication.focusWidget() is not None and QApplication.focusWidget() != obj:
            return False
        if isinstance(obj, KeyButton) and obj.recording:
            obj.keyPressEvent(event)
            return True
        value = sequence(event)

        def matches(*names):
            return any(self.bindings[name] == value for name in names)

        screen = self.stack.currentWidget()
        editing = isinstance(obj, (QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit, QTextEdit)) and not (
            self.reader and obj == self.reader.text
        )
        if editing and not event.modifiers() and event.key() != Qt.Key_Escape:
            return False
        if matches("next_tab", "previous_tab"):
            names = [
                name for name, tab in self.navigation_buttons.items() if tab.isVisible() and tab.isEnabled()
            ]
            current = next((n for n in names if self.navigation_buttons[n].isChecked()), None)
            if current:
                self.show_screen(
                    names[(names.index(current) + (1 if matches("next_tab") else -1)) % len(names)]
                )
                return True
        if matches("back"):
            if self.panel.isVisible():
                self.set_panel(False)
            elif isinstance(obj, QLineEdit):
                screen.setFocus()
            elif self.reader and screen == self.reader:
                self.close_reader()
            else:
                self.show_library()
            return True
        if editing:
            return False
        if matches("chat"):
            self.message.setFocus()
            return True
        if self.reader and screen == self.reader:
            if matches("bookmark"):
                self.reader.save_quote.click()
                return True
            if matches("previous_part", "next_part"):
                self.reader._move(-1 if matches("previous_part") else 1)
                return True
            if matches("scroll_up", "scroll_down"):
                view = self.reader.pages if self.reader.text.isHidden() else self.reader.text
                bar = view.verticalScrollBar()
                bar.setValue(bar.value() + (-1 if matches("scroll_up") else 1) * max(32, bar.singleStep()))
                return True
        if screen == self.library:
            if matches("previous_book", "a", "next_book", "d"):
                self.library._step(-1 if matches("previous_book", "a") else 1)
                return True
            if matches("previous_category", "w", "next_category", "s"):
                self.library.step_category(-1 if matches("previous_category", "w") else 1)
                return True
            if matches("open"):
                self.library._read_selected()
                return True
        return False

    def toggle_panel(self):
        self.set_panel(self.panel.isHidden())

    def set_panel(self, visible):
        if self.chat is None:
            return
        full = self.stack.currentWidget() == self.screens["Чат"]
        host = self.screens["Чат"] if full else self.panel
        if self.chat.parentWidget() != host:
            host.layout().addWidget(self.chat)
            self.chat.show()
        self.toggle_chat.setVisible(not full)
        self.panel.setVisible(visible and not full)
        self.place_chat()
        decorate(self.toggle_chat, "down" if visible and not full else "up", self.theme)
        self.toggle_chat.setAccessibleName("Свернуть чат" if visible and not full else "Развернуть чат")
        if visible or full:
            QTimer.singleShot(0, self.chat, self.chat.scroll_end)

    def screen_changed(self):
        self.set_panel(False)
        self.update_quote()
        self.finish_session()
        if self.reader and self.stack.currentWidget() == self.reader:
            self.reader_started = (int(time()), monotonic())
            self.visited = {self.reader.number}
            self.message.setPlaceholderText("Выделите текст и задайте вопрос или напишите «Нарисуй сцену»…")
        else:
            self.message.setPlaceholderText("Спросить Gemini о книгах…")

    def _app_state(self, state):
        if not self.reader or self.stack.currentWidget() != self.reader:
            return
        if state == Qt.ApplicationActive:
            if self.reader_started is None:
                self.reader_started = (int(time()), monotonic())
                self.visited = {self.reader.number}
        else:
            self.finish_session()

    def finish_session(self):
        if self.reader_started is None:
            return
        start, clock = self.reader_started
        self.reader_started = None
        seconds = int(monotonic() - clock)
        if seconds < 1:
            return
        try:
            self.sessions.add(self.open_book.id, start, seconds, len(self.visited))
            self.screens["История"].refresh()
            self.screens["Статистика"].refresh()
        except sqlite3.Error:
            self.statusBar().showMessage("Не удалось сохранить сеанс чтения.", 5000)

    def close_reader(self):
        if not self.reader:
            return
        self.finish_session()
        if self.stack.currentWidget() == self.reader:
            self.show_library()
        self.stack.removeWidget(self.reader)
        self.screens.pop("Чтение")
        self.navigation_buttons["Чтение"].hide()
        self.reader.release()
        self.reader = self.open_book = None

    def closeEvent(self, event):
        self.close_reader()
        QApplication.instance().removeEventFilter(self)
        super().closeEvent(event)

    def _add_navigation_button(self, title):
        tab = button(title, lambda: self.show_screen(title))
        decorate(tab, title, self.theme, 18)
        tab.setCheckable(True)
        tab.setFixedHeight(62)
        tab.setCursor(Qt.CursorShape.PointingHandCursor)
        tab.setEnabled(False)
        self.tabs.addButton(tab)
        self.navigation.insertWidget(1 + len(self.navigation_buttons), tab)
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
        group, page = self.groups.get(title, (title, None))
        target = self.roots.get(group, self.screens[group])
        if title == "Блокноты":
            self.storage.select("notes")
        if page is not None and page is not target:
            target.setCurrentWidget(page)
        changed = self.stack.currentWidget() != target
        self.stack.setCurrentWidget(target)
        self.navigation_buttons[group].setChecked(True)
        if changed and self.isVisible():
            self.fade.stop()
            self.fade.start()
        if title in ("Библиотека", "Чтение"):
            self.screens[title].setFocus()
            if title == "Чтение":
                (self.reader.pages if self.reader.text.isHidden() else self.reader.text).setFocus()

    def show_library(self):
        self.show_screen("Библиотека")

    def show_storage(self):
        self.storage.select("all")
        self.show_screen("Хранилище")

    def set_books(self, books):
        books = list(books)
        if "Блокноты" in self.screens:
            self.screens["Блокноты"].set_books(books)
        self.library.set_books(books)
        self.storage.set_books(books)
        self.comparison.set_books(books)
        if self.evaluation.count() > 1:
            self.evaluation.widget(1).set_books(books)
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
        if "Статистика" in self.screens:
            self.screens["Статистика"].set_categories(categories)

    def _request_category(self):
        title, accepted = QInputDialog.getText(self, "Новая категория", "Название категории")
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
    settings_page.theme_changed.connect(window.apply_palette)
    window.bindings = settings_page.bindings
    settings_page.sign_out_requested.connect(window.sign_out_requested.emit)
    window.register_screen("Настройки", settings_page)
    profile = users.get_profile(user_id)
    recipient = profile.email if profile is not None else ""
    window.evaluation.addTab(
        ExpertSessionsPage(ExpertSessionRepository(db, user_id), recipient), "Экспертные сессии"
    )
    notes = NotebooksPage(NotebookRepository(db, user_id))
    window.screens["Блокноты"] = notes
    window.storage.attach_notes(notes)
    window.groups["Блокноты"] = ("Хранилище", None)
    profiles = BookAnalysisRepository(db, user_id)
    requests = AiHistoryRepository(db, user_id)

    def key_loader():
        return load_gemini_key(db)

    chat = ChatPage(requests, key_loader, window.message, window.send)
    window.chat = chat
    notes.key_loader = key_loader
    chat.reflection.connect(notes.reflect)
    full_chat = QWidget()
    QVBoxLayout(full_chat).setContentsMargins(0, 0, 0, 0)
    window.register_screen("Чат", full_chat)
    window.set_panel(False)

    def submit_message():
        reading = window.reader and window.stack.currentWidget() == window.reader
        source = window.reader.source(window.open_book) if reading else None
        window.set_panel(True)
        book_id = window.open_book.id if reading else None
        question = window.message.text().strip()
        command = re.fullmatch(
            r"(?i)(?:добавь|запиши|сохрани)(?: это| ответ| цитату)? в (?:блокнот|заметки)[.:,!? ]*(.*)",
            question,
        )
        if command:
            content = command[1].strip()
            try:
                if not content and source and "ответ" not in question.casefold():
                    _, _, _, parts, index, start, end = source
                    content = parts[index][start:end]
                if not content:
                    last = requests.messages(book_id, limit=1)
                    content = last[0][2] if last else ""
                if not content:
                    chat.status.setText("Выделите цитату или допишите текст после «Добавь в блокнот».")
                    return
                notes.store(" ".join(content.split())[:60], content, book_id)
            except (ValueError, sqlite3.Error):
                chat.status.setText("Не удалось сохранить заметку.")
                return
            window.message.clear()
            chat.status.setText("Сохранено в блокноте книги." if reading else "Сохранено в общем блокноте.")
            return
        try:
            topics = notes.repository.topics(book_id)
        except sqlite3.Error:
            topics = []
        if chat.submit(window.library.catalog, book_id, source, topics) and reading:
            cursor = window.reader.text.textCursor()
            cursor.clearSelection()
            window.reader.text.setTextCursor(cursor)
            window.update_quote()

    window.message.returnPressed.connect(submit_message)
    window.send.clicked.connect(submit_message)
    ai = QTabWidget()
    analysis = BookAnalysisPage(profiles, key_loader, requests)
    chat.saved.connect(analysis._show_saved)
    selection = BookRecommendationsPage(profiles, key_loader, requests)
    ai.addTab(analysis, "Анализ книги")
    ai.addTab(selection, "Подбор книг")
    window.library.key_loader = key_loader

    def update_profiles():
        try:
            window.library.profiles = profiles.list()
        except (ValueError, sqlite3.Error):
            window.library.profiles = {}
        window.library.picks = suggestions(window.library.catalog, window.library.profiles)
        window.library._suggest()
        window.library._position_widgets()

    analysis.saved.connect(update_profiles)
    update_profiles()
    ai.addTab(window.evaluation, "Экспертная оценка")
    window.register_screen("ИИ", ai)
    window.screens["Экспертная оценка"] = window.evaluation
    window.groups["Экспертная оценка"] = ("ИИ", window.evaluation)
    sessions = ReadingSessionRepository(db, user_id)
    window.sessions = sessions
    history = ReadingHistoryPage(sessions, recipient)
    stats = ReadingStatisticsPage(sessions)
    activity = QTabWidget()
    activity.addTab(stats, "Обзор")
    activity.addTab(history, "История чтения")
    window.register_screen("Статистика", activity)
    window.screens.update({"История": history, "Статистика": stats})
    window.roots["Статистика"] = activity
    window.groups["История"] = ("Статистика", history)
    categories = CategoryRepository(db, user_id)
    books = BookRepository(db, user_id)
    window.library.locations = books.locations()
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
            window.statusBar().showMessage("Категория с таким названием уже есть", 5000)
            return
        window.set_categories(categories.list())

    def add_book(title, author, path, category_title, cover_data):
        try:
            file_path = str(Path(path).absolute()) if path else None
            book_id = books.add(
                title, author, category_title=category_title, cover_data=cover_data, file_path=file_path
            )
        except ValueError as error:
            window.show_add_error(str(error))
            return
        except sqlite3.IntegrityError as error:
            if error.sqlite_errorname != "SQLITE_CONSTRAINT_UNIQUE":
                raise
            window.statusBar().showMessage("Книга с таким названием и автором уже есть", 5000)
            return
        window.set_categories(categories.list())
        window.book_saved(books.list())
        if file_path:
            analysis.enqueue(book_id)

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
                window,
                "Укажите файл книги" if path is None else "Файл книги не найден. Укажите новый путь",
                "",
                BOOK_FILTER,
            )
            if not selected:
                return
            path = Path(selected).absolute()

        if window.open_book and window.open_book.id == book.id:
            window.show_screen("Чтение")
            return
        reader = BookReader(window, f"{book.title}   ·   {book.author}")

        def save_position(position):
            if window.reader is not reader or window.user_id is None:
                return
            if window.stack.currentWidget() == reader:
                window.visited.add(reader.number)
            try:
                location = (
                    *reader.anchor,
                    reader.number + 1,
                    len(reader.breakpoints),
                    len(reader.chapters) if reader.parts else 0,
                )
                books.remember(book.id, *location)
                window.library.locations[book.id] = location
                window.library.counts[window.library._identity(book)] = len(reader.breakpoints)
                window.library.update_progress()
                if books.save_reading_position(book.id, position):
                    return
            except sqlite3.Error:
                pass
            QMessageBox.warning(reader, "Чтение книги", "Не удалось сохранить позицию чтения.")

        try:
            previous = window.library.locations.get(book.id)
            reader.load(
                path,
                position=previous[0] if previous else books.reading_position(book.id, default=None),
                offset=previous[1] if previous else 0,
            )
            reader.bookmarks = [
                (section, offset, quote)
                for ident, section, offset, quote in notes.repository.links().values()
                if ident == book.id and section is not None
            ]
            if needs_file:
                if not books.set_file_path(book.id, str(path)):
                    reader.release()
                    window.statusBar().showMessage("Книга больше не доступна.", 5000)
                    return
                book.file_path = str(path)
            reader.position_changed.connect(save_position)
        except READ_ERRORS + (sqlite3.Error,):
            reader.release()
            QMessageBox.warning(window, "Чтение книги", "Не удалось открыть книгу или загрузить позицию.")
            return
        window.close_reader()
        window.reader = reader
        window.open_book = book

        def bookmark():
            _, _, _, parts, index, start, end = reader.source(book)
            quote = parts[index][start:end]
            if not quote:
                return
            anchor = (reader.index, start, quote)
            if anchor in reader.bookmarks:
                reader.save_quote.setText("Уже сохранено")
                return
            try:
                notes.store(f"Закладка · {quote[:45]}", quote, book.id, anchor)
            except (ValueError, sqlite3.Error):
                window.statusBar().showMessage("Не удалось сохранить закладку.", 3500)
                return
            reader.bookmarks.append(anchor)
            reader.highlight_bookmarks()
            reader.save_quote.setText("Сохранено")

        reader.bookmark_requested.connect(bookmark)
        reader.dismissed.connect(window.close_reader)
        reader.text.selectionChanged.connect(window.update_quote)
        reader.toggle.clicked.connect(window.update_quote)
        window.register_screen("Чтение", reader)
        window.navigation_buttons["Чтение"].show()
        window.show_screen("Чтение")
        reader.reflow(False)
        if previous:
            reader.jump(reader.page_for(previous[0], previous[1]), False, anchor=previous[:2])
        reader.highlight_bookmarks()
        save_position(reader.index)

    def jump_to_quote(book_id, section, offset, quote):
        book = next((b for b in window.library.catalog if b.id == book_id), None)
        if book:
            read_book(book)
            if window.reader and window.open_book.id == book_id:
                window.reader.open_bookmark(section, offset, quote)

    def refresh_bookmarks():
        if window.reader:
            window.reader.bookmarks = [
                (s, o, q)
                for ident, s, o, q in notes.repository.links().values()
                if ident == window.open_book.id and s is not None
            ]
            window.reader.highlight_bookmarks()
            window.reader._selection()

    notes.bookmarks_changed.connect(refresh_bookmarks)
    notes.open_requested.connect(jump_to_quote)

    def confirm_delete(title, message):
        buttons = QMessageBox.StandardButton
        return QMessageBox.question(window, title, message, buttons.Yes | buttons.No, buttons.No) == buttons.Yes

    def delete_book(book_id):
        if not confirm_delete("Удалить книгу?", "Книга будет удалена из библиотеки и хранилища."):
            return
        try:
            if window.open_book and window.open_book.id == book_id:
                window.close_reader()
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
    window.storage.read_requested.connect(read_book)
    window.library.read_requested.connect(read_book)
    window.delete_book_requested.connect(delete_book)
    window.delete_category_requested.connect(delete_category)
    window.move_book_requested.connect(move_book, Qt.ConnectionType.QueuedConnection)
    return window


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aura")
    app.setWindowIcon(app_icon())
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
                    auth,
                    "Перенести старый каталог?",
                    "В Aura есть книги или категории, добавленные до появления аккаунтов. "
                    "Перенести их в аккаунт, в который вы только что вошли?",
                    buttons.Yes | buttons.No,
                    buttons.No,
                )
                if answer == buttons.Yes:
                    try:
                        claim_unassigned_catalog(db, user_id)
                    except sqlite3.Error:
                        QMessageBox.warning(
                            auth,
                            "Перенос каталога",
                            "Не удалось перенести старый каталог. "
                            "Данные сохранены. Повторите попытку при следующем входе.",
                        )
            catalog = _create_catalog_window(db, load_settings()["theme"], users, user_id)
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
