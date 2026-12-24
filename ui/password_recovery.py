import sqlite3

from argon2.exceptions import Argon2Error
from PySide6.QtCore import Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QFrame, QLineEdit

from data.mail import load_mail_config, parse_recipient
from ui.catalog.widgets import button, label
from ui.mail import MailTask
from ui.password_hint import password_hint


class RecoveryForm(QFrame):
    restored = Signal(str)

    def __init__(self, parent, users):
        super().__init__(parent)
        self.setObjectName("authForm")
        self.setFixedSize(parent.size())
        self.users = users
        heading = label("Восстановление аккаунта", size=25, bold=True)
        heading.setParent(self)
        heading.setGeometry(43, 25, 554, 44)
        self.email = self._input("Почта", 88)
        self.email.resize(365, 47)
        self.request = self._button("Получить код", self._request_code, 420, 88, 177)
        self.code = self._input("Код из письма · 8 цифр", 147)
        self.code.setMaxLength(8)
        self.code.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
        self.password = self._input("Новый пароль", 206)
        self.repeat = self._input("Повторите пароль", 265)
        for field in (self.password, self.repeat):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        self.submit = self._button("Сохранить новый пароль", self._reset, 43, 328, 554)
        self.status = label("", size=14, muted=True)
        self.status.setParent(self)
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setGeometry(43, 379, 554, 44)
        self.password.textEdited.connect(lambda value: self.status.setText(password_hint(value)))
        self.switch = button("Вернуться ко входу")
        self.switch.setParent(self)
        self.switch.setProperty("class", "authLink")
        self.switch.setGeometry(43, 427, 554, 30)
        self.email.returnPressed.connect(self._request_code)
        self.code.returnPressed.connect(self.password.setFocus)
        self.repeat.returnPressed.connect(self._reset)

    def _input(self, caption, y):
        field = QLineEdit(self, placeholderText=caption, accessibleName=caption)
        field.setProperty("class", "authInput")
        field.setGeometry(43, y, 554, 47)
        return field

    def _button(self, title, action, x, y, width):
        control = button(title, action)
        control.setParent(self)
        control.setProperty("class", "authSubmit")
        control.setGeometry(x, y, width, 47)
        return control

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
            task = MailTask(
                config,
                recipient,
                "Восстановление пароля Aura",
                f"Одноразовый код восстановления: {code}\nКод действует 10 минут.",
            )
            task.signals.finished.connect(self._delivery_finished)
            QThreadPool.globalInstance().start(task)

    @Slot(str)
    def _delivery_finished(self, error):
        if error:
            self.status.setText(f"{error} Повторите запрос через минуту.")

    def _reset(self):
        code = self.code.text().strip()
        if not code:
            self.status.setText("Введите код из письма.")
            return
        password = self.password.text()
        if password != self.repeat.text():
            self.status.setText("Новые пароли не совпадают.")
            return
        try:
            changed = self.users.reset_password(self.email.text(), code, password)
        except ValueError as error:
            self.status.setText(str(error))
            return
        except (sqlite3.Error, Argon2Error):
            self.status.setText("Не удалось изменить пароль. Повторите попытку.")
            return
        if not changed:
            self.status.setText("Код неверен, истёк или уже использован. Запросите новый при необходимости.")
            return
        self.restored.emit(self.email.text().strip())
