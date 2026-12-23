import sqlite3
from pathlib import Path
from xml.etree.ElementTree import ParseError

from PySide6.QtCore import QMimeData, QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from data.book_import import BOOK_FILTER, read_book_preview
from data.gemini_genre import suggest_book_details
from data.litres_cover import MAX_COVER_BYTES, find_litres_cover

from .open_library import OpenLibraryDialog
from .widgets import button, card_cover, cover_pixmap, label


class DetailsSignals(QObject):
    finished = Signal(int, object, str)


class DetailsTask(QRunnable):
    def __init__(self, request_id, preview, categories, key):
        super().__init__()
        self.request_id = request_id
        self.preview = preview
        self.categories = categories
        self.key = key
        self.signals = DetailsSignals()

    def run(self):
        try:
            details = suggest_book_details(self.preview, self.categories, self.key)
        except ValueError as error:
            self.signals.finished.emit(self.request_id, None, str(error))
        else:
            self.signals.finished.emit(self.request_id, details, "")


class CoverSignals(QObject):
    finished = Signal(int, object)


class CoverTask(QRunnable):
    def __init__(self, request_id, title, author):
        super().__init__()
        self.request_id = request_id
        self.title = title
        self.author = author
        self.signals = CoverSignals()

    def run(self):
        cover = find_litres_cover(self.title, self.author)
        self.signals.finished.emit(self.request_id, cover)


class AddBookDialog(QDialog):
    submitted = Signal(str, str, str, str, object)

    def __init__(self, parent, key_loader=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить книгу")
        self.setObjectName("AddBookDialog")
        self.setStyleSheet("QDialog#AddBookDialog {background: #131313; border-radius: 12px}")
        self.setFixedSize(580, 436)
        self.path = ""
        self.cover_data = None
        self.key_loader = key_loader
        self.category_titles = []
        self.request_id = 0
        self.edited_fields = set()
        self.finished.connect(self._invalidate_request)
        self.title_input = QLineEdit(placeholderText="Название книги")
        self.author_input = QLineEdit(placeholderText="Автор")
        self.title_input.textEdited.connect(lambda: self.edited_fields.add("title"))
        self.author_input.textEdited.connect(lambda: self.edited_fields.add("author"))
        self.category_input = QComboBox()
        self.category_input.setEditable(True)
        self.category_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.category_input.setAccessibleName("Категория")
        self.category_input.lineEdit().setPlaceholderText("Категория (необязательно)")
        self.category_input.lineEdit().setMaxLength(80)
        self.category_input.lineEdit().textEdited.connect(self._mark_category_edited)
        self.category_input.activated.connect(self._mark_category_edited)
        self.cover_preview = label("Без обложки", size=12, muted=True)
        self.cover_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_preview.setFixedSize(100, 150)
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
        catalog_row = QHBoxLayout()
        catalog_row.addWidget(label("Книга", muted=True))
        catalog_row.addStretch()
        self.catalog_search = button("Найти в Open Library…", self._search_open_library)
        self.catalog_search.setAutoDefault(False)
        catalog_row.addWidget(self.catalog_search)
        layout.addLayout(catalog_row)
        metadata = QHBoxLayout()
        metadata.setSpacing(16)
        metadata.addWidget(self.cover_preview)
        fields = QVBoxLayout()
        for field in (self.title_input, self.author_input, self.category_input):
            field.setFixedHeight(42)
            fields.addWidget(field)
        metadata.addLayout(fields, 1)
        layout.addLayout(metadata)
        file_row = QHBoxLayout()
        file_row.addWidget(button("Выбрать файл…", self._choose_file), 2)
        file_row.addWidget(self.filename, 1)
        layout.addLayout(file_row)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addWidget(self.submit, alignment=Qt.AlignmentFlag.AlignHCenter)

    def _choose_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать книгу", "", BOOK_FILTER
        )
        if not path:
            return

        selected = Path(path)
        self._invalidate_request()
        self.status.clear()
        try:
            preview = read_book_preview(selected)
        except (OSError, ParseError, ValueError) as error:
            message = str(error) if isinstance(error, ValueError) else "Не удалось прочитать выбранную книгу."
            self.status.setText(message)
            return

        fallback = selected.stem
        if selected.name.lower().endswith(".fb2.zip"):
            fallback = Path(fallback).stem
        self.title_input.setText(preview.title or fallback)
        self.author_input.setText(preview.author or "")
        self.category_input.setCurrentIndex(-1)
        self.edited_fields.clear()
        self._set_cover(preview.cover)

        self.path = path
        self.filename.setText(self.filename.fontMetrics().elidedText(
            selected.name, Qt.TextElideMode.ElideMiddle, max(self.filename.width(), 115)
        ))
        self.filename.setToolTip(selected.name)
        if preview.title and preview.author:
            self.submit.setEnabled(False)
            self.cover_preview.setToolTip("Ищем издание «Литрес Классики»…")
            task = CoverTask(self.request_id, preview.title, preview.author)
            task.signals.finished.connect(self._use_litres_cover)
            QThreadPool.globalInstance().start(task)
        self._request_details(preview)

    def _search_open_library(self):
        dialog = OpenLibraryDialog(self, self.title_input.text())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            book = dialog.selected_book
            self.edited_fields.update(("title", "author"))
            self.title_input.setText(book.title)
            self.author_input.setText(book.author)
            if not book.author:
                self.status.setText("В Open Library автор не указан. Заполните поле «Автор».")
                self.author_input.setFocus()
            else:
                self.status.clear()
        dialog.deleteLater()

    def set_categories(self, categories):
        current = self.category_input.currentText()
        self.category_titles = [category.title for category in categories]
        self.category_input.clear()
        self.category_input.addItems(["", *self.category_titles])
        self.category_input.setCurrentText(current)

    def _set_cover(self, data, source="Обложка из файла"):
        if data and len(data) > MAX_COVER_BYTES:
            data = None
        preview = cover_pixmap(data, 100, 150)
        self.cover_data = data if not preview.isNull() else None
        if self.cover_data:
            self.cover_preview.setPixmap(preview)
            self.cover_preview.setToolTip(source)
        else:
            self.cover_preview.setText("Без обложки")
            self.cover_preview.setToolTip("")

    @Slot(int, object)
    def _use_litres_cover(self, request_id, cover):
        if request_id != self.request_id:
            return
        self.submit.setEnabled(True)
        if cover and not cover_pixmap(cover, 100, 150).isNull():
            self._set_cover(cover, "Литрес Классика")
        else:
            self.cover_preview.setToolTip("Обложка из файла" if self.cover_data else "")

    def _invalidate_request(self):
        self.request_id += 1
        self.submit.setEnabled(True)

    def _mark_category_edited(self):
        self.edited_fields.add("genre")

    def _request_details(self, preview):
        if not (preview.excerpt or preview.title or preview.author):
            self.status.setText("Не удалось прочитать текст или метаданные книги.")
            return
        try:
            key = self.key_loader() if self.key_loader else None
        except (OSError, ValueError, sqlite3.Error):
            self.status.setText("Не удалось прочитать ключ Gemini. Выберите категорию вручную.")
            return
        if not key:
            self.status.setText("Добавьте ключ Gemini в настройках или выберите категорию вручную.")
            return
        self.status.setText("Gemini уточняет название, автора и жанр…")
        task = DetailsTask(self.request_id, preview, self.category_titles, key)
        task.signals.finished.connect(self._show_details)
        QThreadPool.globalInstance().start(task)

    @Slot(int, object, str)
    def _show_details(self, request_id, details, error):
        if request_id != self.request_id:
            return
        if error:
            self.status.setText(error)
            return
        updated = []
        for field, caption, widget in (
            ("title", "название", self.title_input),
            ("author", "автор", self.author_input),
            ("genre", "категория", self.category_input),
        ):
            value = details[field]
            if not value or field in self.edited_fields:
                continue
            if field == "genre":
                value = self._category_title(value)
                if value == widget.currentText():
                    continue
                widget.setCurrentText(value)
            else:
                if value == widget.text():
                    continue
                widget.setText(value)
            updated.append(caption)
        if updated:
            self.status.setText(f"Gemini уточнил данные ({', '.join(updated)}). Их можно изменить.")
        elif self.edited_fields and any(details.values()):
            self.status.setText("Ваши правки сохранены в форме.")
        else:
            self.status.setText("Gemini не предложил уточнений.")

    def _category_title(self, title):
        return next(
            (existing for existing in self.category_titles if existing.casefold() == title.casefold()),
            title,
        )

    def _submit(self):
        self.status.clear()
        self.submitted.emit(
            self.title_input.text(), self.author_input.text(), self.path,
            self._category_title(self.category_input.currentText().strip()), self.cover_data,
        )


class BookEditor(QDialog):
    def __init__(self, parent, book, repository):
        super().__init__(parent)
        self.book_id = book.id
        self.repository = repository
        self.setWindowTitle("Редактировать книгу")
        self.setMinimumWidth(480)
        self.title = QLineEdit(book.title, accessibleName="Название книги")
        self.author = QLineEdit(book.author, accessibleName="Автор")
        self.status = label("", muted=True)
        self.title.textChanged.connect(self.status.clear)
        self.author.textChanged.connect(self.status.clear)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)
        layout.addWidget(label("Название книги"))
        layout.addWidget(self.title)
        layout.addWidget(label("Автор"))
        layout.addWidget(self.author)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Отмена", self.reject))
        self.save = button("Сохранить", self._save)
        self.save.setDefault(True)
        actions.addWidget(self.save)
        layout.addLayout(actions)

    def _save(self):
        try:
            updated = self.repository.update(self.book_id, self.title.text(), self.author.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        except sqlite3.Error:
            self.status.setText("Не удалось сохранить книгу.")
            return
        if not updated:
            self.status.setText("Книга больше недоступна.")
            return
        self.accept()


class BookCard(QWidget):
    edit_requested = Signal(object)
    delete_requested = Signal(int)

    def __init__(self, book):
        super().__init__()
        self.book = book
        self.drag_start = None
        self.setFixedSize(180, 270)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(f"{book.title} — {book.author}")
        card = label(f"{book.title}\n{book.author}", size=18)
        card.setParent(self)
        card.resize(self.size())
        card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        cover = card_cover(book.cover_data, self.width(), self.height())
        if cover.isNull():
            card.setWordWrap(True)
            card.setContentsMargins(16, 12, 16, 12)
            card.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
            card.setStyleSheet("background: #401c36; border-radius: 10px; color: #ffffff")
        else:
            card.setPixmap(cover)
        remove = button("×", lambda: self.delete_requested.emit(book.id))
        remove.setParent(self)
        remove.setFixedSize(40, 40)
        remove.move(self.width() - remove.width() - 8, 8)
        remove.setAccessibleName(f"Удалить книгу «{book.title}»")
        remove.setToolTip("Удалить книгу")
        remove.setStyleSheet(
            "QPushButton {background: rgba(0, 0, 0, 155); border: none; border-radius: 20px;"
            "padding: 0; color: #d4d4d4; font-size: 29px}"
            "QPushButton:hover, QPushButton:focus {background: #262626; color: #ffffff}"
        )

        edit = button("✎", lambda: self.edit_requested.emit(book))
        edit.setParent(self)
        edit.setFixedSize(40, 40)
        edit.move(8, 8)
        edit.setAccessibleName(f"Редактировать книгу «{book.title}»")
        edit.setToolTip("Изменить название и автора")
        edit.setStyleSheet(remove.styleSheet().replace("29px", "22px"))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start = event.position().toPoint()

    def mouseReleaseEvent(self, event):
        self.drag_start = None

    def mouseMoveEvent(self, event):
        if self.drag_start is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        if (event.position().toPoint() - self.drag_start).manhattanLength() < QApplication.startDragDistance():
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-aura-book", str(self.book.id).encode("ascii"))
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(self.drag_start)
        self.drag_start = None
        drag.exec(Qt.DropAction.MoveAction)


class CategoryButton(QPushButton):
    move_book_requested = Signal(int, object)

    def __init__(self, title, category_id, *, drop_enabled=True):
        super().__init__(title)
        self.category_id = category_id
        self.setCheckable(True)
        self.setAcceptDrops(drop_enabled)
        self.setStyleSheet(
            "QPushButton:checked {border-bottom: 2px solid palette(button-text); font-weight: bold}"
            "QPushButton:pressed {border: 1px solid palette(button-text)}"
        )

    def dragEnterEvent(self, event):
        if isinstance(event.source(), BookCard) and event.mimeData().hasFormat("application/x-aura-book"):
            self.setDown(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.setDown(False)
        event.accept()

    def dropEvent(self, event):
        self.setDown(False)
        card = event.source()
        if isinstance(card, BookCard) and event.mimeData().hasFormat("application/x-aura-book"):
            event.acceptProposedAction()
            self.move_book_requested.emit(card.book.id, self.category_id)


class StoragePage(QWidget):
    edit_requested = Signal(object)
    add_book_requested = Signal(str, str, str, str, object)
    add_category_requested = Signal()
    delete_book_requested = Signal(int)
    move_book_requested = Signal(int, object)

    def __init__(self, key_loader=None):
        super().__init__()
        self.dialog = AddBookDialog(self, key_loader)
        self.dialog.submitted.connect(self.add_book_requested.emit)
        storage_layout = QVBoxLayout(self)
        storage_layout.setContentsMargins(38, 30, 38, 10)
        self.books = []
        self.category_titles = {}
        self.current_category = "all"
        self.category_buttons = QButtonGroup(self)
        self.category_buttons.buttonClicked.connect(self._select_category)
        category_row = QWidget()
        self.category_row = QHBoxLayout(category_row)
        self.category_row.setContentsMargins(0, 0, 0, 0)
        category_scroll = QScrollArea()
        category_scroll.setFrameShape(QFrame.Shape.NoFrame)
        category_scroll.setWidgetResizable(True)
        category_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        category_scroll.setFixedHeight(68)
        category_scroll.setWidget(category_row)
        self.add_category = button("+ Добавить категорию", self.add_category_requested.emit)
        category_bar = QHBoxLayout()
        category_bar.setSpacing(12)
        category_bar.addWidget(category_scroll, 1)
        category_bar.addWidget(self.add_category, alignment=Qt.AlignmentFlag.AlignVCenter)
        storage_layout.addLayout(category_bar)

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
        self.set_categories([])

    def set_books(self, books):
        self.books = list(books)
        self._refresh_cards()

    def set_categories(self, categories):
        self.dialog.set_categories(categories)
        self.category_titles = {category.id: category.title for category in categories}
        if self.current_category not in ("all", None, *self.category_titles):
            self.current_category = "all"
        while self.category_row.count():
            widget = self.category_row.takeAt(0).widget()
            if widget is not None:
                self.category_buttons.removeButton(widget)
                widget.hide()
                widget.deleteLater()
        choices = [("all", "Все книги"), *self.category_titles.items(), (None, "Без категории")]
        for category_id, title in choices:
            tab = CategoryButton(title, category_id, drop_enabled=category_id != "all")
            tab.setChecked(category_id == self.current_category)
            tab.move_book_requested.connect(self.move_book_requested.emit)
            self.category_buttons.addButton(tab)
            self.category_row.addWidget(tab)
        self.category_row.addStretch()
        self._refresh_cards()

    def _select_category(self, tab):
        self.current_category = tab.category_id
        self._refresh_cards()

    def _refresh_cards(self):
        while self.storage_grid.count():
            item = self.storage_grid.takeAt(0)
            item.widget().hide()
            item.widget().deleteLater()
        books = self.books
        if self.current_category != "all":
            title = self.category_titles.get(self.current_category)
            books = [book for book in books if book.category_title == title]
        for index, book in enumerate(books):
            card = BookCard(book)
            card.edit_requested.connect(self.edit_requested.emit)
            card.delete_requested.connect(self.delete_book_requested.emit)
            self.storage_grid.addWidget(card, index // 7, index % 7)
        index = len(books)
        add = button("+\nДобавить", self.dialog.open)
        add.setFixedSize(180, 270)
        self.storage_grid.addWidget(add, index // 7, index % 7)

    def show_add_error(self, message):
        self.dialog.status.setText(message)

    def reset_form(self):
        self.dialog.close()
        self.dialog.title_input.clear()
        self.dialog.author_input.clear()
        self.dialog.category_input.setCurrentIndex(-1)
        self.dialog._set_cover(None)
        self.dialog.status.clear()
        self.dialog.path = ""
        self.dialog.filename.setText("Файл не выбран")
        self.dialog.filename.setToolTip("")
