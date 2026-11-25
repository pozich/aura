import tomllib
from pathlib import Path

from PySide6.QtWidgets import QGraphicsOpacityEffect, QMainWindow, QStackedWidget, QVBoxLayout, QWidget
from PySide6.QtCore import QPropertyAnimation, Signal

from core.app_state import AppState
from core.gemini_worker import ask_recommendations_async
from ui.screens.book_screen import BookScreen
from ui.screens.chat_screen import ChatScreen
from ui.screens.expert_screen import ExpertScreen
from ui.screens.history_screen import HistoryScreen
from ui.screens.library_screen import LibraryScreen
from ui.screens.notes_screen import NotesScreen
from ui.screens.settings_screen import SettingsScreen
from ui.screens.stats_screen import StatsScreen
from ui.screens.storage_screen import StorageScreen
from ui.widgets.chat_footer import ChatFooter
from ui.widgets.nav_bar import NavBar

with open(Path(__file__).parent.parent / "pyproject.toml", "rb") as f:
    APP_NAME = tomllib.load(f)["project"]["name"]

FADE_DURATION_MS = 180


class MainWindow(QMainWindow):
    logged_out = Signal()

    def __init__(self, user_id: int):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1600, 900)
        self.resize(1600, 900)

        self.state = AppState()
        self.state.current_user_id = user_id
        self.state.load_keybindings()
        self.state.load_categories()
        self.state.load_books()
        self.state.load_notebooks()
        self.state.load_chat_messages()

        self.nav = NavBar()
        self.nav.tab_selected.connect(self.show_screen)
        self.nav.tab_closed.connect(self.close_tab)

        self.stack = QStackedWidget()
        self.stack.setObjectName("StackBody")

        self._rec_thread = None

        self.library_screen = LibraryScreen()
        self.library_screen.book_opened.connect(self.open_book_tab)
        self.library_screen.book_deleted.connect(self._on_book_deleted)
        self.library_screen.book_deleted.connect(self._recompute_recommendations)

        self.storage_screen = StorageScreen()
        self.storage_screen.notebook_opened.connect(self.open_notes_tab)
        self.storage_screen.book_added.connect(
            lambda: self.library_screen.refresh(self.state)
        )
        self.storage_screen.book_added.connect(self._recompute_recommendations)
        self.storage_screen.book_deleted.connect(self._on_book_deleted)
        self.storage_screen.book_deleted.connect(self._recompute_recommendations)

        self.chat_screen = ChatScreen(self.state)
        self.expert_screen = ExpertScreen(user_id)
        self.stats_screen = StatsScreen()
        self.history_screen = HistoryScreen()
        self.settings_screen = SettingsScreen(self.state)
        self.settings_screen.appearance_changed.connect(self._refresh_open_books)
        self.settings_screen.logout_requested.connect(self.logged_out.emit)

        self.screens = {
            "library": self.library_screen,
            "storage": self.storage_screen,
            "chat": self.chat_screen,
            "expert": self.expert_screen,
            "stats": self.stats_screen,
            "history": self.history_screen,
            "settings": self.settings_screen,
        }
        for screen in self.screens.values():
            self.stack.addWidget(screen)

        self.library_screen.refresh(self.state)
        self.storage_screen.refresh(self.state)

        self.chat_footer = ChatFooter(self.state)
        self.chat_footer.message_sent.connect(self.chat_screen.refresh)

        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        central_layout.addWidget(self.nav)
        central_layout.addWidget(self.stack, 1)
        central_layout.addWidget(self.chat_footer)
        self.setCentralWidget(central)

        self._fade_anim = None
        self._history: list[str] = []
        self.show_screen("library")

    def show_screen(self, name: str, *, record: bool = True):
        current = self.state.current_screen
        if record and current and current != name:
            self._history.append(current)
        widget = self.screens[name]
        if name == "stats":
            self.stats_screen.refresh(self.state)
        elif name == "history":
            self.history_screen.refresh(self.state)
        self.stack.setCurrentWidget(widget)
        self.nav.set_active(name)
        self.state.current_screen = name
        widget.setFocus()
        self._fade_in(widget)

    def go_back(self):
        target = self._history.pop() if self._history else "library"
        self.show_screen(target, record=False)

    def _fade_in(self, widget):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(FADE_DURATION_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        self._fade_anim = anim

    def open_book_tab(self, book_id: int):
        tab_id = self.state.open_book(book_id)
        if tab_id not in self.screens:
            book = self.state.book_by_id(book_id)
            screen = BookScreen(book)
            screen.set_exit_handler(lambda: self.show_screen("library"))
            screen.context_requested.connect(self.chat_footer.attach_context)
            self.screens[tab_id] = screen
            self.stack.addWidget(screen)
        book = self.state.book_by_id(book_id)
        self.nav.open_dynamic_tab(tab_id, book.title, "book")
        self.show_screen(tab_id)

    def open_notes_tab(self, notebook_id: int):
        tab_id = self.state.open_notes(notebook_id)
        if tab_id not in self.screens:
            notebook = self.state.notebook_by_id(notebook_id)
            screen = NotesScreen(notebook_id, notebook.title, notebook.text)
            self.screens[tab_id] = screen
            self.stack.addWidget(screen)
        notebook = self.state.notebook_by_id(notebook_id)
        self.nav.open_dynamic_tab(tab_id, notebook.title, "notes")
        self.show_screen(tab_id)

    def close_tab(self, tab_id: str):
        screen = self.screens.pop(tab_id, None)
        if screen is not None:
            self.stack.removeWidget(screen)
            screen.deleteLater()
        self.state.close_tab(tab_id)
        self.nav.close_dynamic_tab(tab_id)
        if self.state.current_screen == tab_id:
            self.show_screen("library")

    def _on_book_deleted(self, book_id: int):
        tab_id = f"book:{book_id}"
        if tab_id in self.nav.tab_ids():
            self.close_tab(tab_id)

    def _recompute_recommendations(self, *_args):
        if self._rec_thread is not None:
            return
        self._rec_thread = ask_recommendations_async(
            self.state.current_user_id,
            self._on_recommendations_ready,
            self._on_recommendations_error,
            parent=self,
        )

    def _on_recommendations_ready(self, _results: list[dict]):
        self._rec_thread = None
        self.library_screen.refresh_recommendations()

    def _on_recommendations_error(self, message: str):
        self._rec_thread = None
        print(f"[main_window] рекомендации для библиотеки не пересчитаны: {message}")

    def _refresh_open_books(self):
        for screen in self.screens.values():
            if isinstance(screen, BookScreen):
                screen.refresh_appearance()
        self.nav.refresh_appearance()
        self.library_screen.refresh(self.state)
        self.chat_screen.refresh_appearance()
        self.chat_footer.refresh_appearance()

    def cycle_tab(self, direction: int):
        ids = self.nav.tab_ids()
        if not ids:
            return
        current = self.state.current_screen
        index = ids.index(current) if current in ids else 0
        self.show_screen(ids[(index + direction) % len(ids)])

    def keyPressEvent(self, event):
        from data.keybindings import matches

        keys = self.state.keys
        if matches(event, "nav_library", keys):
            self.go_back()
        elif matches(event, "nav_storage", keys):
            self.show_screen("storage")
        elif matches(event, "nav_settings", keys):
            self.show_screen("settings")
        elif matches(event, "tab_next", keys):
            self.cycle_tab(1)
        elif matches(event, "tab_prev", keys):
            self.cycle_tab(-1)
        elif matches(event, "focus_chat", keys):
            self.chat_footer.focus_input()
