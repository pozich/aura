import sqlite3

from argon2.exceptions import Argon2Error, InvalidHashError
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication, QFormLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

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

    def __init__(self, db, users, user_id):
        super().__init__()
        self.db = db
        self.users = users
        self.user_id = user_id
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
        layout.addWidget(self._build_profile(), alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addSpacing(8)
        layout.addWidget(label("Gemini API", size=18, bold=True))
        layout.addLayout(row)
        layout.addWidget(self.status)
        layout.addStretch()
        self.sign_out_button = button("Выйти из аккаунта", self.sign_out_requested.emit)
        self.sign_out_button.setFixedHeight(42)
        layout.addWidget(self.sign_out_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self._show_status()

    def _build_profile(self):
        section = QWidget()
        section.setFixedWidth(680)
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label("Профиль", size=18, bold=True))

        self.saved_name = ""
        self.name_input = QLineEdit(readOnly=True)
        self.name_input.setAccessibleName("Имя")
        self.name_input.returnPressed.connect(self._save_profile_name)
        self.email_input = QLineEdit(readOnly=True)
        self.email_input.setAccessibleName("Почта")
        self.edit_name_button = button("Изменить имя", self._edit_or_save_profile_name)
        self.cancel_name_button = button("Отмена", self._cancel_profile_edit)
        self.cancel_name_button.hide()
        for control in (self.name_input, self.email_input, self.edit_name_button, self.cancel_name_button):
            control.setFixedHeight(42)
        name_row = QHBoxLayout()
        name_row.addWidget(self.name_input, 1)
        name_row.addWidget(self.edit_name_button)
        name_row.addWidget(self.cancel_name_button)

        form = QFormLayout()
        form.addRow(label("Имя", muted=True), name_row)
        form.addRow(label("Почта", muted=True), self.email_input)
        layout.addLayout(form)
        self.profile_status = label("", size=14, muted=True)
        self.profile_status.setWordWrap(True)
        self.profile_status.setMinimumHeight(22)
        layout.addWidget(self.profile_status)

        try:
            profile = self.users.get_profile(self.user_id)
        except sqlite3.Error:
            profile = None
        if profile is None:
            self.edit_name_button.setEnabled(False)
            self.profile_status.setText("Не удалось загрузить профиль.")
        else:
            self.saved_name = profile.name
            self.name_input.setText(profile.name)
            self.email_input.setText(profile.email)
        layout.addWidget(self._build_password_controls(), alignment=Qt.AlignmentFlag.AlignLeft)
        return section

    def _build_password_controls(self):
        controls = QWidget()
        layout = QVBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)
        self.change_password_button = button("Сменить пароль", self._show_password_form)
        self.change_password_button.setFixedHeight(42)
        layout.addWidget(self.change_password_button, alignment=Qt.AlignmentFlag.AlignLeft)

        self.password_form = QWidget()
        form = QFormLayout(self.password_form)
        form.setContentsMargins(0, 0, 0, 0)
        self.current_password_input = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.new_password_input = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.confirm_password_input = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        for caption, field in (
            ("Текущий пароль", self.current_password_input),
            ("Новый пароль", self.new_password_input),
            ("Повторите новый пароль", self.confirm_password_input),
        ):
            field.setAccessibleName(caption)
            field.setFixedHeight(42)
            form.addRow(label(caption, muted=True), field)

        self.save_password_button = button("Сохранить пароль", self._save_password)
        cancel = button("Отмена", self._hide_password_form)
        actions = QHBoxLayout()
        actions.addWidget(self.save_password_button)
        actions.addWidget(cancel)
        actions.addStretch()
        form.addRow(actions)
        self.confirm_password_input.returnPressed.connect(self._save_password)
        layout.addWidget(self.password_form)
        self.password_form.hide()
        self.password_status = label("", size=14, muted=True)
        self.password_status.setWordWrap(True)
        self.password_status.hide()
        layout.addWidget(self.password_status)
        return controls

    def _show_password_form(self):
        self.password_status.hide()
        self.change_password_button.hide()
        self.password_form.show()
        self.current_password_input.setFocus()

    def _hide_password_form(self):
        self.current_password_input.clear()
        self.new_password_input.clear()
        self.confirm_password_input.clear()
        self.password_status.hide()
        self.password_form.hide()
        self.change_password_button.show()
        self.change_password_button.setFocus()

    def _save_password(self):
        current = self.current_password_input.text()
        new = self.new_password_input.text()
        if new != self.confirm_password_input.text():
            self.password_status.setText("Новые пароли не совпадают.")
        else:
            try:
                changed = self.users.change_password(self.user_id, current, new)
            except (sqlite3.Error, Argon2Error, InvalidHashError):
                self.password_status.setText("Не удалось сменить пароль.")
            except ValueError as error:
                self.password_status.setText(str(error))
            else:
                if changed:
                    self._hide_password_form()
                    self.password_status.setText("Пароль изменён.")
                else:
                    self.password_status.setText("Проверьте текущий пароль и повторите попытку.")
                    self.current_password_input.setFocus()
        self.password_status.show()

    def _edit_or_save_profile_name(self):
        if self.name_input.isReadOnly():
            self._set_profile_editing(True)
            self.profile_status.clear()
            self.name_input.setFocus()
            self.name_input.selectAll()
        else:
            self._save_profile_name()

    def _set_profile_editing(self, editing):
        self.name_input.setReadOnly(not editing)
        self.edit_name_button.setText("Сохранить" if editing else "Изменить имя")
        self.cancel_name_button.setVisible(editing)

    def _cancel_profile_edit(self):
        self.name_input.setText(self.saved_name)
        self.profile_status.clear()
        self._set_profile_editing(False)
        self.edit_name_button.setFocus()

    def _save_profile_name(self):
        if self.name_input.isReadOnly():
            return
        try:
            name = self.users.update_name(self.user_id, self.name_input.text())
        except ValueError as error:
            self.profile_status.setText(str(error))
            self.name_input.setFocus()
            return
        except sqlite3.Error:
            name = None
        if name is None:
            self.profile_status.setText("Не удалось сохранить имя.")
            return
        self.saved_name = name
        self.name_input.setText(name)
        self.profile_status.setText("Имя сохранено.")
        self._set_profile_editing(False)
        self.edit_name_button.setFocus()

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
