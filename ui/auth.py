import sqlite3

from argon2.exceptions import Argon2Error, InvalidHashError
from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QLinearGradient, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ui.catalog.widgets import button, label
from ui.password_recovery import RecoveryDialog


CARD_WIDTH = 642
CARD_HEIGHT = 480
AUTH_STYLE = """
QWidget#authCardView {background: transparent}
QFrame#authForm {background: #111111; border: 1px solid #32353c; border-radius: 20px}
QFrame#authPreview {background: #14161c; border: 1px solid #33404f; border-radius: 18px}
QLineEdit.authInput {
    background: #202020; border: 1px solid transparent; border-radius: 8px;
    padding: 0 14px; color: #e5e5e5; placeholder-text-color: #a6a6a6; font-size: 16px
}
QLineEdit.authInput:focus {border-color: #688986}
QPushButton.authSubmit {
    background: #d6ebe5; border: 1px solid transparent; border-radius: 9px;
    padding: 0; color: #0f1a1a; font-size: 16px
}
QPushButton.authSubmit:hover {background: #e4f3ee}
QPushButton.authSubmit:focus {border-color: #688986}
QPushButton.authLink {
    background: transparent; border: none; padding: 0; color: #a6a6a6; font-size: 15px
}
QPushButton.authLink:hover, QPushButton.authLink:focus {color: #e5e5e5}
QPushButton#authRecovery {color: #a6d1d9; font-size: 16px}
QPushButton#previewAction {
    background: transparent; border: 1px solid transparent; border-radius: 18px;
    padding: 0; color: #788589; font-size: 28px; padding-top: 172px
}
QPushButton#previewAction:hover, QPushButton#previewAction:focus {
    border-color: #506367; color: #a6d1d9
}
"""


class AuthForm(QFrame):
    submitted = Signal()

    def __init__(self, parent, *, registration=False):
        super().__init__(parent)
        self.setObjectName("authForm")
        self.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        self.heading = label("Регистрация" if registration else "С возвращением <3",
                             size=25 if registration else 42, bold=True)
        self.heading.setStyleSheet(self.heading.styleSheet() + "; color: #e5e5e5")
        self.heading.setParent(self)
        self.heading.setGeometry(43, 25 if registration else 48, 554, 44 if registration else 58)

        self.name = self._field("Имя", 107) if registration else None
        self.email = self._field("Почта", 166 if registration else 138)
        self.email.setInputMethodHints(Qt.InputMethodHint.ImhEmailCharactersOnly)
        self.password = self._field("Пароль", 225 if registration else 197)
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        if registration:
            self.repeat = self._field("Повторите пароль", 284)
            self.repeat.setEchoMode(QLineEdit.EchoMode.Password)
        submit_y = 348 if registration else 269
        self.submit = button("Зарегистрироваться" if registration else "Войти", self.submitted.emit)
        self.submit.setProperty("class", "authSubmit")
        self.submit.setParent(self)
        self.submit.setGeometry(43, submit_y, 554, 48)
        self.message = label("", size=14)
        self.message.setParent(self)
        self.message.setGeometry(43, submit_y + 50, 554, 19 if registration else 32)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.switch = self.link(
            "Уже есть аккаунт? Войти" if registration else "Нет аккаунта? Зарегистрироваться",
            422 if registration else 355,
        )
        self.recovery = self.link("Восстановление аккаунта", 393) if not registration else None
        if self.recovery is not None:
            self.recovery.setObjectName("authRecovery")
        fields = [self.email, self.password]
        if self.name is not None:
            fields.insert(0, self.name)
            fields.append(self.repeat)
        for field in fields:
            field.returnPressed.connect(self.submitted.emit)

    def _field(self, caption, y):
        field = QLineEdit(self, placeholderText=caption)
        field.setProperty("class", "authInput")
        field.setAccessibleName(caption)
        field.setGeometry(43, y, 554, 47)
        return field

    def link(self, caption, y):
        control = button(caption)
        control.setParent(self)
        control.setProperty("class", "authLink")
        control.setCursor(Qt.CursorShape.PointingHandCursor)
        control.setGeometry(43, y, 554, 28)
        return control

    def show_message(self, message, *, success=False):
        self.message.setStyleSheet(f"font-size: 14px; color: {'#a6d1b7' if success else '#f5abaa'}")
        self.message.setText(message)


class AuthPreview(QFrame):
    def __init__(self, arrow):
        super().__init__()
        self.setObjectName("authPreview")
        self.setFixedSize(340, 286)
        self.title = label("", size=24)
        self.title.setStyleSheet("font-size: 24px; color: #ccd9e3")
        self.title.setParent(self)
        self.title.setGeometry(25, 25, 288, 39)
        field = QFrame(self)
        field.setStyleSheet("background: #1c232b; border: none; border-radius: 6px")
        field.setGeometry(25, 90, 288, 36)
        self.action_preview = QFrame(self)
        self.action_preview.setStyleSheet("background: #25383c; border: none; border-radius: 6px")
        self.action = button(arrow)
        self.action.setParent(self)
        self.action.setObjectName("previewAction")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.setGeometry(self.rect())

    def set_caption(self, caption, *, recovery=False):
        self.title.setText(caption)
        self.action.setAccessibleName(caption)
        self.action_preview.setGeometry(25, 138, 176 if recovery else 288, 32)


class AuthWindow(QWidget):
    authenticated = Signal(int)

    def __init__(self, users):
        super().__init__()
        self.users = users
        self.setWindowTitle("Aura")
        self.setMinimumSize(1600, 900)
        self.resize(1600, 900)
        fonts = QFontDatabase.families()
        family = next((font for font in ("Roboto", "Liberation Sans") if font in fonts), None)
        font_style = f'QWidget {{font-family: "{family}";}}\n' if family else ""
        self.setStyleSheet(font_style + AUTH_STYLE)
        self.registration_visible = False
        self.animation = None
        self.left = AuthPreview("←")
        self.right = AuthPreview("→")
        card_view = QWidget()
        card_view.setObjectName("authCardView")
        card_view.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        self.login = AuthForm(card_view)
        self.registration = AuthForm(card_view, registration=True)
        self.registration.hide()

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.left)
        row.addStretch()
        row.addWidget(card_view)
        row.addStretch()
        row.addWidget(self.right)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(79, 0, 79, 0)
        layout.addStretch()
        layout.addLayout(row)
        layout.addStretch()

        self.left.action.clicked.connect(lambda: self._preview_clicked(left=True))
        self.right.action.clicked.connect(lambda: self._preview_clicked(left=False))
        self.login.switch.clicked.connect(lambda: self.show_form(registration=True))
        self.login.recovery.clicked.connect(self._show_recovery_message)
        self.registration.switch.clicked.connect(lambda: self.show_form(registration=False))
        self.login.submitted.connect(self._login)
        self.registration.submitted.connect(self._register)
        self._update_previews()
        self.login.email.setFocus()

    def _update_previews(self):
        if self.registration_visible:
            self.left.set_caption("Восстановление", recovery=True)
            self.right.set_caption("Вход")
        else:
            self.left.set_caption("Регистрация")
            self.right.set_caption("Восстановление", recovery=True)

    def _preview_clicked(self, *, left):
        if left != self.registration_visible:
            self.show_form(registration=not self.registration_visible)
        else:
            self._show_recovery_message()

    def _show_recovery_message(self):
        form = self.registration if self.registration_visible else self.login
        dialog = RecoveryDialog(self, self.users, form.email.text())
        if dialog.exec() == dialog.DialogCode.Accepted:
            self.login.email.setText(dialog.email.text().strip())
            self.login.password.clear()
            if self.registration_visible:
                self.show_form(registration=False)
            self.login.show_message("Пароль изменён. Войдите с новым паролем.", success=True)
        dialog.deleteLater()

    def show_form(self, *, registration, email=None):
        if self.animation is not None or registration == self.registration_visible:
            return
        outgoing = self.registration if self.registration_visible else self.login
        incoming = self.registration if registration else self.login
        outgoing.password.clear()
        if outgoing is self.registration:
            outgoing.repeat.clear()
        incoming.show_message("")
        if email is not None:
            incoming.email.setText(email.strip())
            incoming.show_message("Аккаунт создан. Теперь войдите.", success=True)
        offset = -CARD_WIDTH if registration else CARD_WIDTH
        incoming.move(offset, 0)
        incoming.show()
        incoming.raise_()
        self.registration_visible = registration
        self._update_previews()
        group = QParallelAnimationGroup(self)
        for card, target in ((outgoing, QPoint(-offset, 0)), (incoming, QPoint())):
            motion = QPropertyAnimation(card, b"pos")
            motion.setDuration(240)
            motion.setStartValue(card.pos())
            motion.setEndValue(target)
            motion.setEasingCurve(QEasingCurve.Type.InOutCubic)
            group.addAnimation(motion)
        self.animation = group
        group.finished.connect(lambda: self._finish_transition(outgoing, incoming, email))
        group.start()

    def _finish_transition(self, outgoing, incoming, email):
        outgoing.hide()
        field = incoming.password if email is not None else incoming.name or incoming.email
        field.setFocus()
        self.animation.deleteLater()
        self.animation = None

    def _login(self):
        if self.animation is not None or self.registration_visible:
            return
        form = self.login
        if not form.email.text().strip() or not form.password.text():
            form.show_message("Введите почту и пароль.")
            return
        try:
            user_id = self.users.authenticate(form.email.text(), form.password.text())
        except (sqlite3.Error, Argon2Error, InvalidHashError):
            form.show_message("Не удалось войти. Попробуйте ещё раз.")
            return
        if user_id is None:
            form.show_message("Неверная почта или пароль.")
            return
        form.password.clear()
        self.authenticated.emit(user_id)

    def _register(self):
        if self.animation is not None or not self.registration_visible:
            return
        form = self.registration
        if form.password.text() != form.repeat.text():
            form.show_message("Пароли не совпадают.")
            form.repeat.setFocus()
            return
        try:
            self.users.register(form.email.text(), form.name.text(), form.password.text())
        except ValueError as error:
            form.show_message(str(error))
            return
        except (sqlite3.Error, Argon2Error):
            form.show_message("Не удалось сохранить аккаунт. Попробуйте ещё раз.")
            return
        email = form.email.text()
        form.name.clear()
        form.email.clear()
        self.show_form(registration=False, email=email)

    def paintEvent(self, event):
        painter = QPainter(self)
        background = QLinearGradient(0, 0, self.width(), 0)
        background.setColorAt(0.0, QColor("#1d2440"))
        background.setColorAt(0.48, QColor("#0b0e15"))
        background.setColorAt(1.0, QColor("#103035"))
        painter.fillRect(self.rect(), background)
