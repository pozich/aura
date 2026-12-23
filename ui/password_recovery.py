import sqlite3

from PySide6.QtCore import QThreadPool, Slot
from PySide6.QtWidgets import QDialog, QFormLayout, QLineEdit, QVBoxLayout, QWidget
from argon2.exceptions import Argon2Error

from data.mail import load_mail_config, parse_recipient
from ui.catalog.widgets import button, label
from ui.mail import MailTask


class RecoveryDialog(QDialog):
    def __init__(self, parent, users, email):
        super().__init__(parent)
        self.users = users
        self.setWindowTitle("Восстановление аккаунта")
        self.setMinimumWidth(540)
        self.email = QLineEdit(email, placeholderText="Почта аккаунта", accessibleName="Почта аккаунта")
        self.code = QLineEdit(placeholderText="Код из письма", accessibleName="Код из письма")
        self.code.setMaxLength(80)
        self.password = QLineEdit(echoMode=QLineEdit.EchoMode.Password, accessibleName="Новый пароль")
        self.repeat = QLineEdit(echoMode=QLineEdit.EchoMode.Password, accessibleName="Повторите пароль")
        fields = QFormLayout()
        fields.addRow("Почта", self.email)
        fields.addRow(button("Получить код", self._request_code))
        self.reset_fields = QWidget()
        form = QFormLayout(self.reset_fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Код из письма", self.code)
        form.addRow("Новый пароль", self.password)
        form.addRow("Повторите пароль", self.repeat)
        form.addRow(button("Сохранить новый пароль", self._reset))
        self.status = label("", muted=True)
        self.status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(fields)
        layout.addWidget(self.reset_fields)
        layout.addWidget(self.status)

    def _request_code(self):
        try:
            email = str(parse_recipient(self.email.text()))
            config = load_mail_config()
            issued = self.users.issue_password_reset(email)
        except ValueError as error:
            self.status.setText(str(error))
            return
        except sqlite3.Error:
            self.status.setText("Не удалось запросить код. Повторите попытку.")
            return
        self.status.setText(
            "Если адрес зарегистрирован, Aura отправит письмо. Код действует 10 минут. "
            "Повторить запрос можно через минуту."
        )
        self.code.setFocus()
        if issued is not None:
            recipient, code = issued
            task = MailTask(config, recipient, "Восстановление пароля Aura",
                            f"Одноразовый код восстановления: {code}\nКод действует 10 минут.")
            task.signals.finished.connect(self._delivery_finished)
            QThreadPool.globalInstance().start(task)

    @Slot(str)
    def _delivery_finished(self, error):
        if error:
            self.status.setText(f"{error} Повторите запрос через минуту.")

    def _reset(self):
        if not self.code.text().strip():
            self.status.setText("Введите код из письма.")
            return
        password = self.password.text()
        if password != self.repeat.text():
            self.status.setText("Новые пароли не совпадают.")
            return
        try:
            changed = self.users.reset_password(self.email.text(), self.code.text(), password)
        except ValueError as error:
            self.status.setText(str(error))
            return
        except (sqlite3.Error, Argon2Error):
            self.status.setText("Не удалось изменить пароль. Повторите попытку.")
            return
        if not changed:
            self.status.setText("Код неверен, истёк или уже использован. Запросите новый при необходимости.")
            return
        self.accept()
