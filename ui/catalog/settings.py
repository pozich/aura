import sqlite3

from argon2.exceptions import Argon2Error, InvalidHashError
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from data.app_settings import load_settings, save_settings
from data.gemini_client import check_key
from data.gemini_settings import (
    delete_gemini_key,
    load_gemini_key,
    migrate_gemini_key,
    save_gemini_key,
)
from ui.password_hint import password_hint
from ui.styles import THEME_LABELS, THEME_ORDER, THEMES, apply_theme

from .shortcuts import DEFAULTS, JumpSlider, KeyButton, conflicts
from .widgets import button, divider, label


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


class SettingsPage(QScrollArea):
    theme_changed = Signal(str)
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

        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        self.setWidget(inner)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(38, 18, 38, 14)
        layout.setSpacing(6)
        layout.addWidget(label("Настройки", size=24, bold=True))
        layout.addWidget(label("АККАУНТ", size=12, muted=True, bold=True))
        layout.addWidget(self._build_profile())
        self.sign_out_button = button("Выйти", self.sign_out_requested.emit)
        self.sign_out_button.setFixedHeight(40)
        layout.addWidget(self.sign_out_button, alignment=Qt.AlignLeft)
        layout.addWidget(divider())
        layout.addWidget(label("GEMINI API", size=12, muted=True, bold=True))
        layout.addLayout(row)
        layout.addWidget(self.status)
        layout.addWidget(divider())
        self.options = load_settings()
        self.bindings = {**DEFAULTS, **self.options.get("shortcuts", {})}
        self.key_buttons = {}
        columns = QHBoxLayout()
        columns.setSpacing(30)
        columns.addLayout(self._fonts(), 1)
        columns.addLayout(
            self._keys(
                "ОБЩАЯ НАВИГАЦИЯ",
                [
                    ("Действие", "Клавиша"),
                    ("Назад / закрыть", "back"),
                    ("Следующая вкладка", "next_tab"),
                    ("Предыдущая вкладка", "previous_tab"),
                    ("Перейти к чату", "chat"),
                    ("По умолчанию", "reset"),
                ],
            ),
            1,
        )
        columns.addLayout(
            self._keys(
                "НАВИГАЦИЯ ВНУТРИ ОКОН",
                [
                    ("Действие", "Библиотека", "Чтение"),
                    ("Назад", "previous_book a", "previous_part"),
                    ("Вперёд", "next_book d", "next_part"),
                    ("Вверх", "previous_category w", "scroll_up"),
                    ("Вниз", "next_category s", "scroll_down"),
                    ("Открыть / закладка", "open", "bookmark"),
                ],
            ),
            1,
        )
        layout.addLayout(columns, 1)
        layout.addWidget(divider())
        layout.addWidget(label("ТЕМА", size=12, muted=True, bold=True), alignment=Qt.AlignCenter)
        themes = QHBoxLayout()
        themes.addStretch()
        self.theme_buttons = QButtonGroup(self)
        for name in THEME_ORDER:
            col = QVBoxLayout()
            swatch = button("")
            swatch.setFixedSize(54, 54)
            swatch.setAccessibleName(THEME_LABELS[name])
            swatch.setCheckable(True)
            self.theme_buttons.addButton(swatch)
            swatch.setChecked(name == self.options["theme"])
            colors = THEMES[name]
            swatch.setStyleSheet(
                "QPushButton {background:"
                + colors["bg"]
                + ";border:1px solid #555;border-bottom:5px solid "
                + colors["accent"]
                + "} QPushButton:checked {border:3px solid "
                + colors["accent"]
                + "}"
            )
            swatch.clicked.connect(lambda _, value=name: self._change("theme", value))
            col.addWidget(swatch, alignment=Qt.AlignCenter)
            col.addWidget(label(THEME_LABELS[name], size=12, muted=True), alignment=Qt.AlignCenter)
            themes.addLayout(col)
            themes.addSpacing(28)
        themes.addStretch()
        layout.addLayout(themes)
        self._show_status()

    def _keys(self, heading, rows):
        layout = QVBoxLayout()
        layout.addWidget(label(heading, size=12, bold=True, muted=True))
        card = QWidget()
        card.setObjectName("keys")
        card.setStyleSheet("#keys {background:rgba(128,132,140,32); border-radius:8px}")
        grid = QVBoxLayout(card)
        grid.setSpacing(1)
        for i, row in enumerate(rows):
            line = QWidget()
            line.setStyleSheet("background:transparent")
            fields = QHBoxLayout(line)
            fields.setContentsMargins(0, 0, 0, 0)
            for j, text in enumerate(row):
                column = QWidget()
                pair = QHBoxLayout(column)
                pair.setContentsMargins(0, 0, 0, 0)
                if not i or not j or text == "—":
                    pair.addWidget(label(text, muted=True, size=14))
                elif text == "reset":
                    pair.addWidget(button("Сбросить", self._reset_keys))
                else:
                    for key in text.split():
                        control = KeyButton(key, self.bindings[key])
                        control.changed.connect(self._rebind)
                        self.key_buttons[key] = control
                        pair.addWidget(control)
                fields.addWidget(column, 1)
            grid.addWidget(line, 1)
            if i < len(rows) - 1:
                grid.addWidget(divider())
        layout.addWidget(card, 1)
        return layout

    def _reset_keys(self):
        self.bindings.update(DEFAULTS)
        for name, control in self.key_buttons.items():
            control.original = DEFAULTS[name]
            control.setText(control.original)
        self._change("shortcuts", self.bindings.copy())

    def _rebind(self, name, value):
        if any(value == bound and conflicts(name, other) for other, bound in self.bindings.items()):
            self.status.setText("Эта клавиша уже используется. Выберите другую.")
            return
        control = self.key_buttons[name]
        self.bindings[name] = control.original = value
        control.setText(value)
        self.status.setText("Сочетание изменено.")
        self._change("shortcuts", self.bindings.copy())

    def _fonts(self):
        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.addWidget(label("НАСТРОЙКИ ШРИФТА", size=12, muted=True, bold=True))
        layout.addWidget(label("Размер шрифта"))
        slider = JumpSlider(Qt.Horizontal, minimum=0, maximum=3)
        slider.setValue((self.options["font_size"] - 14) // 2)
        slider.valueChanged.connect(lambda n: self._change("font_size", 14 + 2 * n))
        layout.addWidget(slider)
        ticks = QHBoxLayout()
        ticks.setSpacing(0)
        layout.setSpacing(1)
        for n in (14, 16, 18, 20):
            if n > 14:
                ticks.addStretch()
            tick = button(f"{n}px", lambda checked=False, pos=(n - 14) // 2: slider.setValue(pos))
            tick.setStyleSheet("border:none;background:transparent;font-size:12px;padding:0")
            ticks.addWidget(tick)
        layout.addLayout(ticks)
        layout.addWidget(label("Шрифт интерфейса"))
        layout.addWidget(button("+ Добавить свой", self._add_font))
        self.fonts = QListWidget()
        self.fonts.setFixedHeight(72)
        self.fonts.setStyleSheet("font-size:14px; padding:1px")
        self.fonts.addItems(["Roboto", "Georgia", "Verdana", "system"])
        for path in self.options["custom_fonts"]:
            self._register_font(path)
        self.fonts.setCurrentRow(
            max(
                0,
                next(
                    (
                        i
                        for i in range(self.fonts.count())
                        if self.fonts.item(i).text() == self.options["font_family"]
                    ),
                    0,
                ),
            )
        )
        self.fonts.currentTextChanged.connect(lambda name: self._change("font_family", name))
        layout.addWidget(self.fonts)
        return layout

    def _register_font(self, path):
        families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(path))
        for family in families:
            if not self.fonts.findItems(family, Qt.MatchExactly):
                self.fonts.addItem(family)
        return families

    def _add_font(self):
        path, _ = QFileDialog.getOpenFileName(self, "Добавить шрифт", "", "Шрифт (*.ttf *.otf)")
        if path:
            families = self._register_font(path)
            if not families:
                self.status.setText("Не удалось открыть шрифт.")
                return
            if path not in self.options["custom_fonts"]:
                self.options["custom_fonts"].append(path)
            self.fonts.setCurrentItem(self.fonts.findItems(families[0], Qt.MatchExactly)[0])
            self._change("font_family", families[0])

    def _change(self, name, value):
        self.options[name] = value
        try:
            save_settings(self.options)
        except OSError:
            self.status.setText("Не удалось сохранить настройки.")
        apply_theme(
            QApplication.instance(),
            self.options["theme"],
            self.options["font_size"],
            self.options["font_family"],
        )
        if name == "theme":
            self.theme_changed.emit(value)

    def _build_profile(self):
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        self.identity = label("", muted=True)
        layout.addWidget(self.identity)
        self.saved_name = ""
        self.name_input = QLineEdit(readOnly=True)
        self.name_input.setAccessibleName("Имя")
        self.name_input.returnPressed.connect(self._save_profile_name)
        self.email_input = QLineEdit(readOnly=True)
        self.email_input.setAccessibleName("Почта")
        self.edit_name_button = button("Изменить профиль", self._edit_or_save_profile_name)
        self.cancel_name_button = button("Отмена", self._cancel_profile_edit)
        self.cancel_name_button.hide()
        for control in (self.name_input, self.email_input, self.edit_name_button, self.cancel_name_button):
            control.setFixedHeight(42)
        name_row = QHBoxLayout()
        layout.addWidget(self.name_input)
        layout.addWidget(self.email_input)
        self.name_input.hide()
        self.email_input.hide()
        name_row.addWidget(self.edit_name_button)
        name_row.addWidget(self.cancel_name_button)
        name_row.addStretch()
        layout.addLayout(name_row)
        layout.addWidget(divider())
        self.profile_status = label("", size=14, muted=True)
        self.profile_status.setWordWrap(True)
        self.profile_status.setMaximumHeight(22)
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
            self.identity.setText(f"{profile.name} · {profile.email}")
        layout.addWidget(self._build_password_controls())
        layout.addWidget(divider())
        return section

    def _build_password_controls(self):
        controls = QWidget()
        layout = QVBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)
        self.change_password_button = button("Изменить пароль", self._show_password_form)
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

        def advise(text):
            self.password_status.setText(password_hint(text))
            self.password_status.setVisible(bool(password_hint(text)))

        self.new_password_input.textEdited.connect(advise)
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
        self.identity.setText(f"{self.saved_name} · {self.email_input.text()}")
        self.identity.setVisible(not editing)
        self.email_input.setVisible(editing)
        self.name_input.setVisible(editing)
        self.name_input.setReadOnly(not editing)
        self.edit_name_button.setText("Сохранить" if editing else "Изменить профиль")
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
