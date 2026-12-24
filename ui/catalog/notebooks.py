import sqlite3

from PySide6.QtCore import Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from data.chat import short_title

from .gemini_task import GeminiTask
from .note_graph import NoteGraph
from .widgets import button, divider, label


class NotebookEditor(QDialog):
    def __init__(self, parent, repository, notebook=None):
        super().__init__(parent)
        self.repository = repository
        self.book_id = parent.group.currentData()
        self.notebook_id = notebook.id if notebook is not None else None
        self.setWindowTitle("Редактировать заметку" if notebook is not None else "Новая заметка")
        self.resize(720, 520)

        self.auto_title = False
        self.title_input = QLineEdit(
            placeholderText="Название или оставьте пустым для автозаголовка", accessibleName="Название заметки"
        )
        self.body_input = QTextEdit(placeholderText="Текст заметки", accessibleName="Текст заметки")
        self.body_input.setAcceptRichText(False)
        self.body_input.setPlaceholderText(
            "Текст заметки. Для связи с другой записью введите [[Название заметки]]."
        )
        self.title_input.setToolTip(
            "Без названия первые 3000 символов будут переданы Gemini для заголовка, если ключ настроен."
        )
        if notebook is not None:
            self.title_input.setText(notebook.title)
            self.body_input.setPlainText(notebook.body)

        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        self.save_button = button("Сохранить", self._save)
        self.save_button.setProperty("role", "accent")
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Отмена", self.reject))
        actions.addWidget(self.save_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.title_input)
        layout.addWidget(self.body_input, 1)
        layout.addWidget(self.status)
        layout.addLayout(actions)

    def _save(self):
        title = self.title_input.text()
        body = self.body_input.toPlainText()
        self.auto_title = not title.strip() and bool(body.strip())
        if self.auto_title:
            title = " ".join(body.split())[:48]
        try:
            if self.notebook_id is None:
                self.notebook_id = self.repository.add(title, body, self.book_id if self.book_id else None)
            elif not self.repository.update(self.notebook_id, title, body):
                self.status.setText("Заметка больше недоступна.")
                return
        except ValueError as error:
            self.status.setText(str(error))
            return
        except sqlite3.Error:
            self.status.setText("Не удалось сохранить заметку. Повторите попытку.")
            return
        self.accept()


class NotebooksPage(QWidget):
    bookmarks_changed = Signal()
    key_loader = None
    open_requested = Signal(int, int, int, str)

    def __init__(self, repository):
        super().__init__()
        self.repository = repository
        self.notes = QListWidget(accessibleName="Список заметок")
        self.notes.setObjectName("notes")
        self.notes.setMinimumWidth(260)
        self.notes.currentItemChanged.connect(self._show_note)
        self.notes.setTextElideMode(Qt.ElideRight)
        self.notes.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notes.itemDoubleClicked.connect(self._activate)
        self.links = {}
        self.remove = button("Удалить закладку", self._delete)
        self.go_to = button("Перейти к цитате", self._open_quote)
        self.preview_title = label("", size=20, bold=True)
        self.preview_title.setWordWrap(True)
        self.preview = QTextBrowser(accessibleName="Текст выбранной заметки")
        self.preview.document().setDocumentMargin(20)
        self.preview.setPlaceholderText(
            "Выберите запись слева или создайте заметку. Здесь также появятся цитаты и размышления из чата."
        )
        self.status = label("", muted=True)
        self.edit_button = button("Изменить", self._edit_selected)
        self.edit_button.setEnabled(False)
        self.new_button = button("+ Новая заметка", self._open_editor)

        toolbar = QHBoxLayout()
        self.graph = NoteGraph()
        self.graph.selected.connect(self._select_node)
        self.graph.edit.connect(self._edit_selected)
        self.switch = button("Список", self._toggle_graph)
        self.fit = button("Вместить граф", self.graph.fit)
        self.notes.hide()
        self.book_titles = {}
        self.group = QComboBox()
        self.group.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.group.setMinimumContentsLength(18)
        self.group.addItem("Все книги и общий блокнот", 0)
        self.group.addItem("Общий блокнот", None)
        self.kind = QComboBox()
        self.kind.addItems(["Все записи", "Закладки", "Размышления", "Заметки"])
        self.kind.currentIndexChanged.connect(lambda: self._refresh())
        self.group.currentIndexChanged.connect(lambda: self._refresh())
        toolbar.addWidget(self.group, 2)
        toolbar.addWidget(self.kind, 1)
        toolbar.addStretch()
        toolbar.addWidget(self.fit)
        toolbar.addWidget(self.switch)
        toolbar.addWidget(self.new_button)
        self.new_button.setProperty("role", "accent")
        sidebar = QVBoxLayout()
        sidebar.addWidget(self.graph, 1)
        sidebar.addWidget(self.notes, 1)
        self.hint = label(
            "Колесо — масштаб   ·   Перетаскивайте узлы и фон   ·   [[Название заметки]] — связь",
            size=13,
            muted=True,
        )
        sidebar.addWidget(self.hint)
        content = QVBoxLayout()
        content.addWidget(self.preview_title)
        content.addWidget(self.preview, 1)
        actions = QHBoxLayout()
        actions.addWidget(self.go_to)
        actions.addWidget(self.edit_button)
        actions.addWidget(self.remove)
        actions.addStretch()
        content.addWidget(divider())
        content.addLayout(actions)
        columns = QHBoxLayout()
        columns.setSpacing(20)
        columns.addLayout(sidebar, 2)
        columns.addLayout(content, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addLayout(toolbar)
        layout.addWidget(divider())
        layout.addLayout(columns, 1)
        layout.addWidget(self.status)
        self._refresh()

    def _toggle_graph(self):
        graph = self.graph.isHidden()
        self.graph.setVisible(graph)
        self.fit.setVisible(graph)
        self.hint.setVisible(graph)
        self.notes.setVisible(not graph)
        self.switch.setText("Список" if graph else "Граф")

    def _select_node(self, note_id):
        for row in range(self.notes.count()):
            if self.notes.item(row).data(Qt.UserRole).id == note_id:
                self.notes.setCurrentRow(row)
                return

    def set_books(self, books):
        self.book_titles = {b.id: b.title for b in books}
        current = self.group.currentData()
        self.group.blockSignals(True)
        while self.group.count() > 2:
            self.group.removeItem(2)
        for book in books:
            self.group.addItem(book.title, book.id)
        self.group.setCurrentIndex(max(0, self.group.findData(current)))
        self.group.blockSignals(False)
        self._refresh()

    def store(self, title, body, book_id=None, anchor=None):
        note = self.repository.add(title, body, book_id, anchor)
        self.kind.setCurrentIndex(0)
        self.group.setCurrentIndex(max(0, self.group.findData(book_id)))
        self._refresh(note)
        self._title(note)

    def _title(self, note_id):
        try:
            key = self.key_loader() if self.key_loader else None
            note = self.repository.get(note_id)
        except (OSError, sqlite3.Error, ValueError):
            return
        if not key or not note or not note.body.strip():
            return

        def generate():
            try:
                return note, short_title(note.body, key)
            except ValueError:
                return note, ""

        task = GeminiTask(generate)
        task.signals.finished.connect(self._rename)
        QThreadPool.globalInstance().start(task)

    @Slot(object, str)
    def _rename(self, result, error):
        if error or not result:
            return
        note, title = result
        try:
            if title and note == self.repository.get(note.id):
                self.repository.update(note.id, title, note.body)
                current = self.notes.currentItem()
                self._refresh(current.data(Qt.UserRole).id if current else None)
        except sqlite3.Error:
            self.status.setText("Не удалось обновить заголовок.")

    def reflect(self, book_id, title, body):
        try:
            self.repository.reflect(title, body, book_id)
            current = self.notes.currentItem()
            self._refresh(current.data(Qt.UserRole).id if current else None)
        except (sqlite3.Error, ValueError):
            self.status.setText("Не удалось записать размышление.")

    def _delete(self):
        item = self.notes.currentItem()
        if not item or not self.link or self.link[1] is None:
            return
        note = item.data(Qt.UserRole)
        if QMessageBox.question(self, "Закладка", "Удалить закладку вместе с её заметкой?") != QMessageBox.Yes:
            return
        try:
            self.repository.delete_bookmark(note.id)
            self._refresh()
            self.bookmarks_changed.emit()
        except sqlite3.Error:
            self.status.setText("Не удалось удалить закладку.")

    def _refresh(self, notebook_id=None):
        try:
            notebooks = self.repository.list()
            group = self.group.currentData()
            links = self.links = self.repository.links()
            if group != 0:
                notebooks = [n for n in notebooks if links.get(n.id, (None,))[0] == group]
        except sqlite3.Error:
            self.status.setText("Не удалось загрузить заметки.")
            return

        def kind(note):
            if note.id in links and links[note.id][1] is not None:
                return 1
            return 2 if note.title.startswith("Размышления · ") else 3

        if self.kind.currentIndex():
            notebooks = [n for n in notebooks if kind(n) == self.kind.currentIndex()]
        self.graph.populate(notebooks, links, self.book_titles)
        self.notes.blockSignals(True)
        self.notes.clear()
        selected_row = 0
        for index, notebook in enumerate(notebooks):
            item = QListWidgetItem(" ".join(notebook.title.split()))
            item.setToolTip(notebook.title)
            item.setData(Qt.ItemDataRole.UserRole, notebook)
            self.notes.addItem(item)
            if notebook.id == notebook_id:
                selected_row = index
        self.notes.setCurrentRow(selected_row if notebooks else -1)
        self.notes.blockSignals(False)
        self._show_note(self.notes.currentItem())
        if notebook_id is not None:
            self.status.setText("Заметка сохранена.")
        else:
            self.status.setText("" if notebooks else "У вас пока нет заметок.")

    def _show_note(self, item):
        notebook = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.graph.active = notebook.id if notebook else None
        self.graph.update()
        self.link = self.links.get(notebook.id) if notebook else None
        self.go_to.setVisible(self.link is not None and self.link[1] is not None)
        self.remove.setVisible(self.link is not None and self.link[1] is not None)
        self.edit_button.setEnabled(notebook is not None)
        self.preview_title.setText(notebook.title if notebook is not None else "")
        self.preview.setPlainText(notebook.body if notebook is not None else "")

    def _activate(self, item):
        if self.link and self.link[1] is not None:
            self._open_quote()
        else:
            self._edit_selected()

    def _open_quote(self):
        if self.link and self.link[1] is not None:
            self.open_requested.emit(*self.link)

    def _edit_selected(self):
        item = self.notes.currentItem()
        if item is None:
            return
        try:
            notebook = self.repository.get(item.data(Qt.ItemDataRole.UserRole).id)
        except sqlite3.Error:
            self.status.setText("Не удалось открыть заметку.")
            return
        if notebook is None:
            self._refresh()
            self.status.setText("Заметка больше недоступна.")
            return
        self._open_editor(notebook=notebook)

    def _open_editor(self, *, notebook=None):
        editor = NotebookEditor(self, self.repository, notebook)
        if editor.exec() == QDialog.DialogCode.Accepted:
            self.kind.setCurrentIndex(0)
            self._refresh(editor.notebook_id)
            if editor.auto_title:
                self._title(editor.notebook_id)
        editor.deleteLater()
