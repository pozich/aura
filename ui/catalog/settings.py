import sqlite3

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from data.gemini_client import check_key
from data.gemini_settings import (
    delete_gemini_key,
    load_gemini_key,
    migrate_gemini_key,
    save_gemini_key,
)

from .widgets import button, label


class KeyCheckSignals(QObject):
    finished = Signal(str, str)


class KeyCheckTask(QRunnable):
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.signals = KeyCheckSignals()

    def run(self):
        try:
            model = check_key(self.key)
        except ValueError as error:
            self.signals.finished.emit("", str(error))
        else:
            self.signals.finished.emit(model, "")


class SettingsPage(QWidget):
    sign_out_requested = Signal()

    def __init__(self, db):
        super().__init__()
        self.db = db
        self.configured = False
        self.editing = True
        self.checking = False
        self.pending_key = None
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("API-ключ Gemini")
        self.key_input.setAccessibleName("API-ключ Gemini")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setFixedHeight(42)
        self.key_input.returnPressed.connect(self._save_key)
        self.paste_button = button("Вставить", self._paste_key)
        self.paste_button.setToolTip("Вставить API-ключ из буфера обмена")
        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        self.remove_button = button("Удалить", self._remove_key)
        self.save_button = button("Добавить", self._save_key)
        self.save_button.setProperty("role", "accent")
        for control in (self.paste_button, self.save_button, self.remove_button):
            control.setFixedHeight(42)

        row = QHBoxLayout()
        row.addWidget(self.key_input, 1)
        row.addWidget(self.paste_button)
        row.addWidget(self.save_button)
        row.addWidget(self.remove_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(label("Настройки", size=24, bold=True))
        layout.addSpacing(8)
        layout.addWidget(label("Gemini API", size=18, bold=True))
        layout.addLayout(row)
        layout.addWidget(self.status)
        layout.addStretch()
        self.sign_out_button = button("Выйти из аккаунта", self.sign_out_requested.emit)
        self.sign_out_button.setFixedHeight(42)
        layout.addWidget(self.sign_out_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self._show_status()

    def cancel_key_check(self):
        self.pending_key = None

    def _paste_key(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self.key_input.setText(text)
            self.key_input.setFocus()
        else:
            self.status.setText("Буфер обмена пуст.")

    def _update_controls(self):
        self.key_input.setReadOnly(not self.editing or self.checking)
        self.paste_button.setVisible(self.editing)
        self.paste_button.setEnabled(not self.checking)
        self.remove_button.setVisible(self.configured and not self.editing)
        self.save_button.setEnabled(not self.checking)
        if self.checking:
            self.save_button.setText("Проверка…")
        elif not self.editing:
            self.save_button.setText("Изменить")
        else:
            self.save_button.setText("Сохранить" if self.configured else "Добавить")

    def _show_status(self):
        try:
            migrate_gemini_key(self.db)
            key = load_gemini_key(self.db)
        except ValueError as error:
            self.configured = True
            self.editing = False
            self.key_input.clear()
            self._update_controls()
            self.status.setText(str(error))
            return
        except (OSError, sqlite3.Error):
            self._update_controls()
            self.status.setText("Не удалось прочитать сохранённый ключ.")
            return
        self.configured = bool(key)
        self.editing = not self.configured
        self.key_input.setText(key or "")
        self.status.setText("Ключ сохранён." if self.configured else "Ключ Gemini пока не добавлен.")
        self._update_controls()

    def _save_key(self):
        if self.checking:
            return
        if not self.editing:
            self.editing = True
            self._update_controls()
            self.key_input.setFocus()
            self.key_input.selectAll()
            return
        key = self.key_input.text().strip()
        if not key:
            self.status.setText("Введите ключ Gemini.")
            self.key_input.setFocus()
            return
        self.pending_key = key
        self.checking = True
        self._update_controls()
        self.status.setText("Получаем список моделей и проверяем ключ Gemini…")
        task = KeyCheckTask(key)
        task.signals.finished.connect(self._key_checked)
        QThreadPool.globalInstance().start(task)

    @Slot(str, str)
    def _key_checked(self, model, error):
        if self.pending_key is None:
            return
        new_key, self.pending_key = self.pending_key, None
        self.checking = False
        self._update_controls()
        if error:
            self.status.setText(error)
            self.key_input.setFocus()
            self.key_input.selectAll()
            return
        try:
            save_gemini_key(self.db, new_key)
        except ValueError as error:
            self.status.setText(str(error))
            return
        except (OSError, sqlite3.Error):
            self.status.setText("Не удалось сохранить ключ Gemini.")
            return
        self.configured = True
        self.editing = False
        self.key_input.setText(new_key)
        self._update_controls()
        self.status.setText(f"Ключ сохранён. Ответила модель {model}.")

    def _remove_key(self):
        try:
            delete_gemini_key(self.db)
        except (OSError, sqlite3.Error):
            self.status.setText("Не удалось удалить ключ Gemini.")
            return
        self.key_input.clear()
        self._show_status()
