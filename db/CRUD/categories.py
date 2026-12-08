from db.models import Category
from db.validation import required_text


class CategoryRepository:
    def __init__(self, db, user_id):
        if user_id is None:
            raise ValueError("Нужно войти в аккаунт")
        self.db = db
        self.user_id = user_id

    def add(self, title):
        title = required_text(title, "Название")

        with self.db:
            cursor = self.db.execute(
                "INSERT INTO categories(user_id, title) VALUES (?, ?)",
                (self.user_id, title),
            )
        return cursor.lastrowid

    def update(self, id, new_name):
        title = required_text(new_name, "Новое название")

        with self.db:
            cursor = self.db.execute(
                "UPDATE categories SET title = ? WHERE user_id = ? AND id = ?",
                (title, self.user_id, id),
            )
        return cursor.rowcount == 1

    def delete(self, id):
        with self.db:
            cursor = self.db.execute(
                "DELETE FROM categories WHERE user_id = ? AND id = ?", (self.user_id, id)
            )
        return cursor.rowcount == 1

    def list(self):
        rows = self.db.execute(
            "SELECT id, title FROM categories WHERE user_id = ? ORDER BY id", (self.user_id,)
        ).fetchall()
        return [Category(**row) for row in rows]

    def search(self, query):
        pattern = f"%{query.strip()}%"
        rows = self.db.execute(
            "SELECT id, title FROM categories WHERE user_id = ? AND title LIKE ? ORDER BY title, id",
            (self.user_id, pattern),
        ).fetchall()
        return [Category(**row) for row in rows]
