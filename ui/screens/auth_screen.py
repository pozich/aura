from __future__ import annotations

import re
import tomllib
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.email_worker import send_email_async
from core.password_reset import RESET_CODE_TTL_MINUTES, confirm_password_reset, request_password_reset
from data.users_db import create_user, email_exists, verify_credentials

with open(Path(__file__).parent.parent.parent / "pyproject.toml", "rb") as f:
    APP_NAME = tomllib.load(f)["project"]["name"]

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(420, 480)
        self.resize(420, 480)

        self.user_id: int | None = None
        self.proceed_handler = None

        card = QFrame()
        card.setProperty("role", "card")
        card.setMaximumWidth(360)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 28, 28, 28)
        card_layout.setSpacing(12)

        self.stack = QStackedWidget()
        card_layout.addWidget(self.stack)

        self.login_panel = LoginPanel()
        self.login_panel.login_succeeded.connect(self._on_authenticated)
        self.login_panel.switch_to_register.connect(lambda: self.stack.setCurrentWidget(self.register_panel))
        self.login_panel.switch_to_forgot.connect(lambda: self.stack.setCurrentWidget(self.forgot_panel))

        self.register_panel = RegisterPanel()
        self.register_panel.register_succeeded.connect(self._on_authenticated)
        self.register_panel.switch_to_login.connect(lambda: self.stack.setCurrentWidget(self.login_panel))

        self.forgot_panel = ForgotPasswordPanel()
        self.forgot_panel.switch_to_login.connect(lambda: self.stack.setCurrentWidget(self.login_panel))
        self.forgot_panel.code_requested.connect(self._on_code_requested)

        self.reset_panel = ResetPasswordPanel()
        self.reset_panel.switch_to_login.connect(lambda: self.stack.setCurrentWidget(self.login_panel))
        self.reset_panel.reset_succeeded.connect(lambda: self.stack.setCurrentWidget(self.login_panel))

        self.stack.addWidget(self.login_panel)
        self.stack.addWidget(self.register_panel)
        self.stack.addWidget(self.forgot_panel)
        self.stack.addWidget(self.reset_panel)

        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        central_layout.addWidget(card)
        self.setCentralWidget(central)

    def _on_authenticated(self, user_id: int):
        self.user_id = user_id
        if self.proceed_handler is not None:
            self.proceed_handler(user_id)

    def _on_code_requested(self, email: str, code: str):
        self.reset_panel.prefill(email, code)
        self.stack.setCurrentWidget(self.reset_panel)


class LoginPanel(QWidget):
    login_succeeded = Signal(int)
    switch_to_register = Signal()
    switch_to_forgot = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel("Вход")
        title.setProperty("role", "title")
        layout.addWidget(title)

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("Email")
        layout.addWidget(self.email_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Пароль")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.returnPressed.connect(self._on_submit)
        layout.addWidget(self.password_input)

        self.error_label = QLabel("")
        self.error_label.setProperty("role", "muted")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        submit_button = QPushButton("Войти")
        submit_button.setProperty("role", "accent")
        submit_button.clicked.connect(self._on_submit)
        layout.addWidget(submit_button)

        switch_button = QPushButton("Нет аккаунта? Зарегистрироваться")
        switch_button.setFlat(True)
        switch_button.clicked.connect(self.switch_to_register.emit)
        layout.addWidget(switch_button)

        forgot_button = QPushButton("Забыли пароль?")
        forgot_button.setFlat(True)
        forgot_button.clicked.connect(self.switch_to_forgot.emit)
        layout.addWidget(forgot_button)
        layout.addStretch()

    def _on_submit(self):
        email = self.email_input.text().strip().lower()
        password = self.password_input.text()
        if not email or not password:
            self.error_label.setText("Введите email и пароль.")
            return

        user_id = verify_credentials(email, password)
        if user_id is None:
            self.error_label.setText("Неверный email или пароль.")
            return

        self.error_label.setText("")
        self.login_succeeded.emit(user_id)


class RegisterPanel(QWidget):
    register_succeeded = Signal(int)
    switch_to_login = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel("Регистрация")
        title.setProperty("role", "title")
        layout.addWidget(title)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Имя")
        layout.addWidget(self.name_input)

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("Email")
        layout.addWidget(self.email_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Пароль (мин. 8 символов)")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.password_input)

        self.confirm_input = QLineEdit()
        self.confirm_input.setPlaceholderText("Повторите пароль")
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input.returnPressed.connect(self._on_submit)
        layout.addWidget(self.confirm_input)

        self.error_label = QLabel("")
        self.error_label.setProperty("role", "muted")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        submit_button = QPushButton("Зарегистрироваться")
        submit_button.setProperty("role", "accent")
        submit_button.clicked.connect(self._on_submit)
        layout.addWidget(submit_button)

        switch_button = QPushButton("Уже есть аккаунт? Войти")
        switch_button.setFlat(True)
        switch_button.clicked.connect(self.switch_to_login.emit)
        layout.addWidget(switch_button)
        layout.addStretch()

    def _on_submit(self):
        name = self.name_input.text().strip()
        email = self.email_input.text().strip().lower()
        password = self.password_input.text()
        confirm = self.confirm_input.text()

        if not name or not email or not password:
            self.error_label.setText("Заполните все поля.")
            return
        if not EMAIL_RE.match(email):
            self.error_label.setText("Введите корректный email.")
            return
        if len(password) < 8:
            self.error_label.setText("Пароль должен быть не короче 8 символов.")
            return
        if password != confirm:
            self.error_label.setText("Пароли не совпадают.")
            return
        if email_exists(email):
            self.error_label.setText("Пользователь с таким email уже существует.")
            return

        self.error_label.setText("")
        user_id = create_user(name, email, password)
        self.register_succeeded.emit(user_id)


class ForgotPasswordPanel(QWidget):
    code_requested = Signal(str, str)
    switch_to_login = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._send_thread = None
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel("Восстановление пароля")
        title.setProperty("role", "title")
        layout.addWidget(title)

        info = QLabel("Укажите email аккаунта — отправим код для сброса пароля.")
        info.setProperty("role", "muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("Email")
        self.email_input.returnPressed.connect(self._on_submit)
        layout.addWidget(self.email_input)

        self.status_label = QLabel("")
        self.status_label.setProperty("role", "muted")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.submit_button = QPushButton("Отправить код")
        self.submit_button.setProperty("role", "accent")
        self.submit_button.clicked.connect(self._on_submit)
        layout.addWidget(self.submit_button)

        switch_button = QPushButton("Назад ко входу")
        switch_button.setFlat(True)
        switch_button.clicked.connect(self.switch_to_login.emit)
        layout.addWidget(switch_button)
        layout.addStretch()

    def _on_submit(self):
        if self._send_thread is not None:
            return
        email = self.email_input.text().strip().lower()
        if not email:
            self.status_label.setText("Введите email.")
            return

        result = request_password_reset(email)
        if result is None:
            # Не раскрываем, зарегистрирован ли такой email — просто переходим дальше.
            self.status_label.setText("")
            self.code_requested.emit(email, "")
            return

        _user_id, code = result
        from core.email_client import is_email_configured

        if not is_email_configured():
            self.status_label.setText("")
            self.code_requested.emit(email, code)
            return

        self.submit_button.setEnabled(False)
        self.status_label.setText("Отправляем письмо…")
        self._send_thread = send_email_async(
            email,
            "Код для сброса пароля — Aura",
            f"Ваш код для сброса пароля: {code}\nОн действителен {RESET_CODE_TTL_MINUTES} минут.",
            lambda: self._on_sent(email),
            lambda message: self._on_send_error(email, code, message),
            parent=self,
        )

    def _on_sent(self, email: str):
        self._send_thread = None
        self.submit_button.setEnabled(True)
        self.status_label.setText("")
        self.code_requested.emit(email, "")

    def _on_send_error(self, email: str, code: str, message: str):
        self._send_thread = None
        self.submit_button.setEnabled(True)
        self.status_label.setText("")
        self.code_requested.emit(email, code)


class ResetPasswordPanel(QWidget):
    reset_succeeded = Signal()
    switch_to_login = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title = QLabel("Новый пароль")
        title.setProperty("role", "title")
        layout.addWidget(title)

        self.note_label = QLabel("")
        self.note_label.setProperty("role", "muted")
        self.note_label.setWordWrap(True)
        self.note_label.setVisible(False)
        layout.addWidget(self.note_label)

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("Email")
        layout.addWidget(self.email_input)

        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("Код из письма (6 цифр)")
        layout.addWidget(self.code_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Новый пароль (мин. 8 символов)")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.password_input)

        self.confirm_input = QLineEdit()
        self.confirm_input.setPlaceholderText("Повторите новый пароль")
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input.returnPressed.connect(self._on_submit)
        layout.addWidget(self.confirm_input)

        self.error_label = QLabel("")
        self.error_label.setProperty("role", "muted")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        submit_button = QPushButton("Сбросить пароль")
        submit_button.setProperty("role", "accent")
        submit_button.clicked.connect(self._on_submit)
        layout.addWidget(submit_button)

        switch_button = QPushButton("Назад ко входу")
        switch_button.setFlat(True)
        switch_button.clicked.connect(self.switch_to_login.emit)
        layout.addWidget(switch_button)
        layout.addStretch()

    def prefill(self, email: str, code: str = ""):
        self.email_input.setText(email)
        self.code_input.setText(code)
        self.password_input.clear()
        self.confirm_input.clear()
        self.error_label.setText("")
        if code:
            self.note_label.setText(
                f"Письмо не отправлено — используйте этот код: {code} "
                f"(действителен {RESET_CODE_TTL_MINUTES} минут)."
            )
            self.note_label.setVisible(True)
        else:
            self.note_label.setText("Если такой email зарегистрирован, код отправлен на почту.")
            self.note_label.setVisible(True)

    def _on_submit(self):
        email = self.email_input.text().strip().lower()
        code = self.code_input.text().strip()
        password = self.password_input.text()
        confirm = self.confirm_input.text()

        if not email or not code or not password:
            self.error_label.setText("Заполните все поля.")
            return
        if len(password) < 8:
            self.error_label.setText("Пароль должен быть не короче 8 символов.")
            return
        if password != confirm:
            self.error_label.setText("Пароли не совпадают.")
            return

        if not confirm_password_reset(email, code, password):
            self.error_label.setText("Код неверный или просрочен.")
            return

        self.error_label.setText("")
        self.reset_succeeded.emit()
