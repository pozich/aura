import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
    QTextBrowser, QTextEdit, QVBoxLayout, QWidget,
)

from .widgets import button, label


class NotebookEditor(QDialog):
    def __init__(self, parent, repository, notebook=None):
        super().__init__(parent)
        self.repository = repository
        self.notebook_id = notebook.id if notebook is not None else None
        self.setWindowTitle("Редактировать заметку" if notebook is not None else "Новая заметка")
        self.resize(720, 520)

        self.title_input = QLineEdit(placeholderText="Название заметки", accessibleName="Название заметки")
        self.body_input = QTextEdit(placeholderText="Текст заметки", accessibleName="Текст заметки")
        self.body_input.setAcceptRichText(False)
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
        try:
            if self.notebook_id is None:
                self.notebook_id = self.repository.add(title, body)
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
    def __init__(self, repository):
        super().__init__()
        self.repository = repository
        self.notes = QListWidget(accessibleName="Список заметок")
        self.notes.setMinimumWidth(260)
        self.notes.currentItemChanged.connect(self._show_note)
        self.notes.itemDoubleClicked.connect(self._edit_selected)
        self.preview_title = label("", size=20, bold=True)
        self.preview_title.setWordWrap(True)
        self.preview = QTextBrowser(accessibleName="Текст выбранной заметки")
        self.status = label("", muted=True)
        self.edit_button = button("Изменить", self._edit_selected)
        self.edit_button.setEnabled(False)
        self.new_button = button("+ Новая заметка", self._open_editor)

        sidebar = QVBoxLayout()
        sidebar.addWidget(self.new_button, alignment=Qt.AlignmentFlag.AlignLeft)
        sidebar.addWidget(self.notes, 1)
        content = QVBoxLayout()
        content.addWidget(self.preview_title)
        content.addWidget(self.preview, 1)
        content.addWidget(self.edit_button, alignment=Qt.AlignmentFlag.AlignLeft)
        columns = QHBoxLayout()
        columns.setSpacing(20)
        columns.addLayout(sidebar, 1)
        columns.addLayout(content, 3)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 30, 38, 18)
        layout.setSpacing(16)
        layout.addWidget(label("Блокноты", size=24, bold=True))
        layout.addLayout(columns, 1)
        layout.addWidget(self.status)
        self._refresh()

    def _refresh(self, notebook_id=None):
        try:
            notebooks = self.repository.list()
        except sqlite3.Error:
            self.status.setText("Не удалось загрузить заметки.")
            return
        self.notes.blockSignals(True)
        self.notes.clear()
        selected_row = 0
        for index, notebook in enumerate(notebooks):
            item = QListWidgetItem(notebook.title)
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
        self.edit_button.setEnabled(notebook is not None)
        self.preview_title.setText(notebook.title if notebook is not None else "")
        self.preview.setPlainText(notebook.body if notebook is not None else "")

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
            self._refresh(editor.notebook_id)
        editor.deleteLater()
