import sqlite3
from collections import deque
from pathlib import Path
from xml.etree.ElementTree import ParseError

from PySide6.QtCore import (
    QMimeData,
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from data.book_import import BOOK_FILTER, read_book_preview
from data.gemini_genre import suggest_book_details
from data.litres_cover import MAX_COVER_BYTES, find_litres_cover

from .widgets import button, card_cover, cover_pixmap, divider, label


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
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.queue = deque()
        self.prepared = {}
        self.pending_files = deque()
        self.prefetch = QTimer(self, interval=20)
        self.prefetch.timeout.connect(self._prepare_next)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.path = ""
        self.cover_data = None
        self.key_loader = key_loader
        self.category_titles = []
        self.request_id = 0
        self.edited_fields = set()
        self.finished.connect(self._reset_batch)
        self.rejected.connect(self.queue.clear)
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
        self.cover_preview.setFixedSize(144, 216)
        self.filename = label("Файл не выбран", size=14, muted=True)
        self.status = label("", size=14)
        self.status.setWordWrap(True)
        self.submit = button("Создать", self._submit)
        self.submit.setToolTip("С ключом Gemini после добавления начнётся анализ до 20 фрагментов книги.")
        self.submit.setFixedSize(192, 42)
        self.submit.setDefault(True)

        self.submit.setObjectName("create")
        self.shade = QFrame(self)
        self.shade.setObjectName("shade")
        self.panel = QFrame(self.shade)
        self.panel.setObjectName("bookForm")
        self.panel.setMinimumSize(660, 508)
        self.panel.setMaximumWidth(700)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.shade)
        QVBoxLayout(self.shade).addWidget(self.panel, alignment=Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(32, 22, 32, 26)
        layout.setSpacing(12)
        header = QHBoxLayout()
        self.heading = label("Добавить книгу", size=24, bold=True)
        header.addWidget(self.heading, 1)
        close = button("×", self.reject)
        close.setObjectName("close")
        close.setFixedSize(38, 38)
        close.setAccessibleName("Закрыть")
        close.setAutoDefault(False)
        header.addWidget(close)
        layout.addLayout(header)
        file_row = QHBoxLayout()
        choose = button("Выбрать файл…", self._choose_file)
        choose.setAutoDefault(False)
        choose.setFixedHeight(42)
        file_row.addWidget(choose)
        file_row.addSpacing(8)
        file_row.addWidget(self.filename, 1)
        layout.addLayout(file_row)
        layout.addWidget(divider())
        metadata = QHBoxLayout()
        metadata.setSpacing(24)
        metadata.addWidget(self.cover_preview)
        fields = QVBoxLayout()
        fields.setSpacing(6)
        for caption, field in (
            ("Название", self.title_input),
            ("Автор", self.author_input),
            ("Категория", self.category_input),
        ):
            fields.addWidget(label(caption, size=14, muted=True))
            field.setFixedHeight(42)
            fields.addWidget(field)
        metadata.addLayout(fields, 1)
        layout.addLayout(metadata)
        layout.addWidget(self.status)
        layout.addWidget(divider())
        actions = QHBoxLayout()
        self.skip = button("Пропустить", self.next_file)
        self.skip.setAutoDefault(False)
        self.skip.hide()
        actions.addWidget(self.skip)
        actions.addStretch()
        actions.addWidget(self.submit)
        layout.addLayout(actions)

    def open(self):
        self.setGeometry(self.parentWidget().window().geometry())
        super().open()

    def mousePressEvent(self, event):
        if not self.panel.rect().contains(self.panel.mapFrom(self, event.position().toPoint())):
            self.reject()
        else:
            super().mousePressEvent(event)

    def _clear(self):
        self.submit.setEnabled(True)
        self.title_input.clear()
        self.author_input.clear()
        self.category_input.setCurrentIndex(-1)
        self._set_cover(None)
        self.status.clear()
        self.path = ""
        self.filename.setText("Файл не выбран")
        self.filename.setToolTip("")
        self.heading.setText("Добавить книгу")
        self.skip.hide()

    def _reset_batch(self):
        self.prefetch.stop()
        self.pool.clear()
        self.queue.clear()
        self.pending_files.clear()
        self.prepared.clear()
        self._clear()

    def _choose_file(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Выбрать книги", "", BOOK_FILTER)
        if paths:
            self.load_batch([*paths, *self.queue])

    def load_batch(self, paths):
        self._reset_batch()
        self.queue.extend(dict.fromkeys(paths))
        if self.queue:
            self.next_file()
            self.pending_files.extend(self.queue)
            if self.pending_files:
                self.prefetch.start()

    def _prepare_next(self):
        if not self.pending_files:
            self.prefetch.stop()
            return
        path = self.pending_files.popleft()
        if path in self.queue and path not in self.prepared:
            self._prepare(path)

    def _prepare(self, path):
        self.request_id += 1
        request_id = self.request_id
        entry = self.prepared[path] = {"id": request_id}
        try:
            preview = read_book_preview(Path(path))
        except (OSError, ParseError, ValueError) as error:
            entry["error"] = (
                str(error) if isinstance(error, ValueError) else "Не удалось прочитать выбранную книгу."
            )
            return
        entry["preview"] = preview
        if preview.title and preview.author:
            task = CoverTask(request_id, preview.title, preview.author)
            task.signals.finished.connect(self._use_litres_cover)
            self.pool.start(task)
        else:
            entry["cover"] = None
        try:
            key = self.key_loader() if self.key_loader else None
        except (OSError, ValueError, sqlite3.Error):
            key = None
        if key and (preview.excerpt or preview.title or preview.author):
            task = DetailsTask(request_id, preview, self.category_titles.copy(), key)
            task.signals.finished.connect(self._show_details)
            self.pool.start(task)
        else:
            entry["details"] = (None, "Выберите категорию вручную. Для автоподбора нужны текст и ключ Gemini.")

    def next_file(self):
        if self.queue:
            self.load_file(self.queue.popleft())

    def load_file(self, path):
        self.prepared.pop(self.path, None)
        self._clear()
        if self.queue:
            self.skip.show()
            self.heading.setText(f"Добавить книгу · осталось {len(self.queue) + 1}")
        self.path = path
        selected = Path(path)
        self.filename.setText(
            self.filename.fontMetrics().elidedText(
                selected.name, Qt.TextElideMode.ElideMiddle, max(self.filename.width(), 115)
            )
        )
        self.filename.setToolTip(selected.name)
        if path not in self.prepared:
            self._prepare(path)
        entry = self.prepared[path]
        self.edited_fields.clear()
        self.submit.setEnabled(False)
        if "error" in entry:
            self.status.setText(entry["error"])
            return
        preview = entry["preview"]
        fallback = Path(selected.stem).stem if selected.name.lower().endswith(".fb2.zip") else selected.stem
        self.title_input.setText(preview.title or fallback)
        self.author_input.setText(preview.author or "")
        self._set_cover(preview.cover)
        self.status.setText("Готовим данные книги…")
        if "cover" in entry:
            self._use_litres_cover(entry["id"], entry["cover"])
        if "details" in entry:
            self._show_details(entry["id"], *entry["details"])

    def _receive(self, request_id, field, value):
        for path, entry in self.prepared.items():
            if entry["id"] == request_id:
                entry[field] = value
                if self.path == path:
                    self.submit.setEnabled("cover" in entry and "details" in entry)
                    return True
                break
        return False

    def set_categories(self, categories):
        current = self.category_input.currentText()
        self.category_titles = [category.title for category in categories]
        self.category_input.clear()
        self.category_input.addItems(["", *self.category_titles])
        self.category_input.setCurrentText(current)

    def _set_cover(self, data, source="Обложка из файла"):
        if data and len(data) > MAX_COVER_BYTES:
            data = None
        preview = cover_pixmap(data, 144, 216)
        self.cover_data = data if not preview.isNull() else None
        if self.cover_data:
            self.cover_preview.setPixmap(preview)
            self.cover_preview.setToolTip(source)
        else:
            self.cover_preview.setText("Без обложки")
            self.cover_preview.setToolTip("")

    @Slot(int, object)
    def _use_litres_cover(self, request_id, cover):
        if not self._receive(request_id, "cover", cover):
            return
        if cover and not cover_pixmap(cover, 100, 150).isNull():
            self._set_cover(cover, "Литрес Классика")
        else:
            self.cover_preview.setToolTip("Обложка из файла" if self.cover_data else "")

    def _mark_category_edited(self):
        self.edited_fields.add("genre")

    @Slot(int, object, str)
    def _show_details(self, request_id, details, error):
        if not self._receive(request_id, "details", (details, error)):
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
            self.title_input.text(),
            self.author_input.text(),
            self.path,
            self._category_title(self.category_input.currentText().strip()),
            self.cover_data,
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
    read_requested = Signal(object)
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
            colors = ("#58374c", "#335768", "#514876", "#31655b", "#815144")
            color = colors[book.id % len(colors)]
            card.setStyleSheet(f"background:{color};border-radius:10px;color:#ffffff;font-size:18px")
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
        start, self.drag_start = self.drag_start, None
        if (
            start is not None
            and event.button() == Qt.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            if (event.position().toPoint() - start).manhattanLength() < QApplication.startDragDistance():
                self.read_requested.emit(self.book)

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
        super().__init__(title.replace("&", "&&"))
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setProperty("role", "category")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.category_id = category_id
        self.setCheckable(True)
        self.setAcceptDrops(drop_enabled)

    def sizeHint(self):
        size = super().sizeHint()
        metrics = self.fontMetrics()
        size.setWidth(max(size.width(), metrics.horizontalAdvance(self.accessibleName()) + 40))
        size.setHeight(max(size.height(), metrics.height() + 18))
        return size

    def minimumSizeHint(self):
        return self.sizeHint()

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
    read_requested = Signal(object)
    edit_requested = Signal(object)
    add_book_requested = Signal(str, str, str, str, object)
    add_category_requested = Signal()
    delete_book_requested = Signal(int)
    move_book_requested = Signal(int, object)

    def __init__(self, key_loader=None):
        super().__init__()
        self.setAcceptDrops(True)
        self.dialog = AddBookDialog(self, key_loader)
        self.dialog.submitted.connect(self.add_book_requested.emit)
        storage_layout = QVBoxLayout(self)
        self.notes = None
        storage_layout.setContentsMargins(38, 30, 38, 10)
        self.books = []
        self.category_titles = {}
        self.current_category = "all"
        self.category_buttons = QButtonGroup(self)
        self.category_buttons.buttonClicked.connect(self._select_category)
        category_row = QWidget()
        self.category_row = QHBoxLayout(category_row)
        self.category_row.setContentsMargins(0, 0, 0, 0)
        self.category_scroll = category_scroll = QScrollArea()
        self.category_row.setSpacing(8)
        category_scroll.setFrameShape(QFrame.Shape.NoFrame)
        category_scroll.setWidgetResizable(True)
        category_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        category_scroll.setFixedHeight(64)
        category_scroll.horizontalScrollBar().setSingleStep(60)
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
        self.drop_caption = "Перетащите сюда книги в формате EPUB, PDF, FB2 или FB2.ZIP"
        self.drop_hint = label(self.drop_caption, size=14, muted=True)
        storage_layout.addWidget(self.drop_hint)
        storage_layout.addSpacing(12)
        storage_layout.addWidget(divider())
        self.scroll = scroll
        storage_layout.addWidget(scroll, 1)
        self.set_categories([])

    def attach_notes(self, notes):
        self.notes = notes
        self.layout().addWidget(notes, 1)
        self._build_categories()

    def select(self, category):
        for tab in self.category_buttons.buttons():
            if tab.category_id == category:
                tab.setChecked(True)
                self._select_category(tab)
                break

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and Qt.DropAction.CopyAction & event.possibleActions():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        supported = [
            path
            for path in paths
            if path.lower().endswith((".epub", ".pdf", ".fb2", ".fb2.zip")) and Path(path).is_file()
        ]
        supported = list(dict.fromkeys(str(Path(path).resolve()) for path in supported))
        if not supported or self.dialog.isVisible():
            self.drop_hint.setText("Выберите локальные файлы EPUB, PDF, FB2 или FB2.ZIP.")
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        skipped = len(event.mimeData().urls()) - len(supported)
        self.drop_hint.setText(
            f"Пропущено повторов или неподдерживаемых файлов: {skipped}" if skipped else self.drop_caption
        )
        if self.current_category == "notes":
            self.select("all")
        self.dialog.open()
        self.dialog.load_batch(supported)

    def set_books(self, books):
        self.books = list(books)
        self._refresh_cards()

    def set_categories(self, categories):
        self.dialog.set_categories(categories)
        self.category_titles = {category.id: category.title for category in categories}
        self._build_categories()

    def _build_categories(self):
        if self.current_category not in ("all", "notes", None, *self.category_titles):
            self.current_category = "all"
        while self.category_row.count():
            widget = self.category_row.takeAt(0).widget()
            if widget is not None:
                self.category_buttons.removeButton(widget)
                widget.hide()
                widget.deleteLater()
        choices = [("all", "Все книги"), *self.category_titles.items(), (None, "Без категории")]
        if self.notes is not None:
            choices.insert(0, ("notes", "Блокноты"))
        for category_id, title in choices:
            tab = CategoryButton(title, category_id, drop_enabled=category_id not in ("all", "notes"))
            tab.setChecked(category_id == self.current_category)
            tab.move_book_requested.connect(self.move_book_requested.emit)
            self.category_buttons.addButton(tab)
            self.category_row.addWidget(tab)
        self.category_row.addStretch()
        self._refresh_cards()

    def _select_category(self, tab):
        self.current_category = tab.category_id
        self._refresh_cards()

    def _reveal_category(self):
        tab = self.category_buttons.checkedButton()
        if tab is not None:
            self.category_scroll.ensureWidgetVisible(tab, 10, 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self._reveal_category)

    def _refresh_cards(self):
        QTimer.singleShot(0, self, self._reveal_category)
        show_notes = self.current_category == "notes"
        if self.notes is not None:
            self.notes.setVisible(show_notes)
        self.scroll.setVisible(not show_notes)
        self.drop_hint.setVisible(not show_notes)
        self.add_category.setVisible(not show_notes)
        if show_notes:
            return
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
            card.read_requested.connect(self.read_requested.emit)
            card.edit_requested.connect(self.edit_requested.emit)
            card.delete_requested.connect(self.delete_book_requested.emit)
            self.storage_grid.addWidget(card, index // 7, index % 7)
        index = len(books)
        add = button("+\nДобавить", self.dialog.open)
        add.setProperty("role", "addBook")
        add.setFixedSize(180, 270)
        self.storage_grid.addWidget(add, index // 7, index % 7)

    def show_add_error(self, message):
        self.dialog.status.setText(message)

    def finish_import(self):
        if self.dialog.queue:
            self.dialog.next_file()
            return False
        self.dialog.accept()
        return True
