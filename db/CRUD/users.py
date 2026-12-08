from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from db.models import UserProfile
from db.validation import required_text


class UserRepository:
    def __init__(self, db):
        self.db = db
        self.password_hasher = PasswordHasher()

    def register(self, email, name, password):
        email = self._normalize_email(email)
        local, _, domain = email.partition("@")
        if not local or not domain or "@" in domain or any(char.isspace() for char in email):
            raise ValueError("Введите корректную почту")
        name = required_text(name, "Имя")
        if not password.strip():
            raise ValueError("Заполни поле Пароль")
        password_hash = self.password_hasher.hash(password)

        with self.db:
            cursor = self.db.execute(
                """
                INSERT INTO users(email, name, password_hash) VALUES (?, ?, ?)
                ON CONFLICT(email) DO NOTHING
                """,
                (email, name, password_hash),
            )
            if cursor.rowcount == 0:
                raise ValueError("Пользователь с такой почтой уже существует")
        return cursor.lastrowid

    def authenticate(self, email, password):
        user = self.db.execute(
            "SELECT id, password_hash FROM users WHERE email = ?",
            (self._normalize_email(email),),
        ).fetchone()
        if user is None:
            return None

        user_id, password_hash = user
        try:
            self.password_hasher.verify(password_hash, password)
        except VerifyMismatchError:
            return None
        return user_id

    def get_profile(self, user_id):
        row = self.db.execute(
            "SELECT id, email, name FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return UserProfile(*row) if row is not None else None

    def update_name(self, user_id, name):
        name = required_text(name, "Имя")
        with self.db:
            cursor = self.db.execute("UPDATE users SET name = ? WHERE id = ?", (name, user_id))
        return name if cursor.rowcount else None

    @staticmethod
    def _normalize_email(email):
        return email.strip().lower()
