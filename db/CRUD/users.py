from hashlib import sha256
from hmac import compare_digest
from secrets import randbelow
from time import time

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

    def change_password(self, user_id, current_password, new_password):
        if not new_password.strip():
            raise ValueError("Введите новый пароль.")
        row = self.db.execute(
            "SELECT password_hash FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return False
        current_hash = row[0]
        try:
            self.password_hasher.verify(current_hash, current_password)
        except VerifyMismatchError:
            return False

        new_hash = self.password_hasher.hash(new_password)
        with self.db:
            cursor = self.db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
                (new_hash, user_id, current_hash),
            )
            if cursor.rowcount:
                self.db.execute("DELETE FROM password_resets WHERE user_id = ?", (user_id,))
        return cursor.rowcount == 1

    def issue_password_reset(self, email, *, now=None):
        now = int(time()) if now is None else now
        code = f"{randbelow(100_000_000):08d}"
        email = self._normalize_email(email)
        with self.db:
            statement = self.db.execute(
                """
                INSERT INTO password_resets(user_id, digest, issued_at, expires_at, attempts_left)
                SELECT id, ?, ?, ?, 5 FROM users WHERE email = ?
                ON CONFLICT(user_id) DO UPDATE SET
                    digest = excluded.digest, issued_at = excluded.issued_at,
                    expires_at = excluded.expires_at, attempts_left = excluded.attempts_left
                WHERE password_resets.issued_at <= excluded.issued_at - 60
                """,
                (sha256(code.encode()).hexdigest(), now, now + 600, email),
            )
        return (email, code) if statement.rowcount else None

    def reset_password(self, email, code, new_password, *, now=None):
        if not new_password.strip():
            raise ValueError("Введите новый пароль.")
        now = int(time()) if now is None else now
        digest = sha256(code.strip().encode()).hexdigest()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute(
                """
                SELECT reset.user_id, reset.digest FROM password_resets AS reset
                JOIN users ON users.id = reset.user_id
                WHERE users.email = ? AND reset.expires_at > ? AND reset.attempts_left > 0
                """,
                (self._normalize_email(email), now),
            ).fetchone()
            if row is None:
                return False
            user_id, expected = row
            if not compare_digest(digest, expected):
                self.db.execute(
                    "UPDATE password_resets SET attempts_left = attempts_left - 1 WHERE user_id = ?",
                    (user_id,),
                )
                return False
            self.db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (self.password_hasher.hash(new_password), user_id),
            )
            self.db.execute("DELETE FROM password_resets WHERE user_id = ?", (user_id,))
        return True

    @staticmethod
    def _normalize_email(email):
        return email.strip().lower()
