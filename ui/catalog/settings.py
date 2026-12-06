import sqlite3

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from data.gemini_settings import (
    delete_gemini_key,
    load_gemini_key,
    migrate_gemini_key,
    save_gemini_key,
)

from .widgets import button, label


class SettingsPage(QWidget):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("API-ключ Gemini")
        self.key_input.setAccessibleName("API-ключ Gemini")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setFixedHeight(42)
        self.key_input.returnPressed.connect(self._save_key)
        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        self.remove_button = button("Удалить", self._remove_key)
        save_button = button("Сохранить", self._save_key)
        save_button.setProperty("role", "accent")
        for control in (save_button, self.remove_button):
            control.setFixedHeight(42)

        row = QHBoxLayout()
        row.addWidget(self.key_input, 1)
        row.addWidget(save_button)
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
        self._show_status()

    def _show_status(self):
        try:
            migrate_gemini_key(self.db)
            configured = load_gemini_key(self.db) is not None
        except ValueError as error:
            self.status.setText(str(error))
            self.remove_button.setEnabled(True)
            return
        except (OSError, sqlite3.Error):
            self.status.setText("Не удалось прочитать сохранённый ключ.")
            self.remove_button.setEnabled(True)
            return
        self.status.setText("Ключ сохранён." if configured else "Ключ Gemini пока не добавлен.")
        self.remove_button.setEnabled(configured)

    def _save_key(self):
        try:
            save_gemini_key(self.db, self.key_input.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        except (OSError, sqlite3.Error):
            self.status.setText("Не удалось сохранить ключ Gemini.")
            return
        self.key_input.clear()
        self._show_status()

    def _remove_key(self):
        try:
            delete_gemini_key(self.db)
        except (OSError, sqlite3.Error):
            self.status.setText("Не удалось удалить ключ Gemini.")
            return
        self.key_input.clear()
        self._show_status()
