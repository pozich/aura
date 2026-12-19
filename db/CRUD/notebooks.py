from db.models import Notebook
from db.validation import required_text


class NotebookRepository:
    def __init__(self, db, user_id):
        if user_id is None:
            raise ValueError("Нужно войти в аккаунт")
        self.db = db
        self.user_id = user_id

    def add(self, title, body):
        title = required_text(title, "Название")
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO notebooks(user_id, title, body) VALUES (?, ?, ?)",
                (self.user_id, title, body),
            )
        return cursor.lastrowid

    def update(self, notebook_id, title, body):
        title = required_text(title, "Название")
        with self.db:
            cursor = self.db.execute(
                "UPDATE notebooks SET title = ?, body = ? WHERE id = ? AND user_id = ?",
                (title, body, notebook_id, self.user_id),
            )
        return cursor.rowcount == 1

    def list(self):
        rows = self.db.execute(
            "SELECT id, title, body FROM notebooks WHERE user_id = ? ORDER BY id DESC",
            (self.user_id,),
        )
        return [Notebook(*row) for row in rows]

    def get(self, notebook_id):
        row = self.db.execute(
            "SELECT id, title, body FROM notebooks WHERE id = ? AND user_id = ?",
            (notebook_id, self.user_id),
        ).fetchone()
        return Notebook(*row) if row is not None else None
