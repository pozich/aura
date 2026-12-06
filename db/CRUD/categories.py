from db.models import Category
from db.validation import required_text


class CategoryRepository:
    def __init__(self, db):
        self.db = db

    def add(self, title):
        title = required_text(title, "Название")

        with self.db:
            cursor = self.db.execute(
                "INSERT INTO categories(title) VALUES (?)",
                (title,),
            )
        return cursor.lastrowid

    def update(self, id, new_name):
        title = required_text(new_name, "Новое название")

        with self.db:
            cursor = self.db.execute(
                "UPDATE categories SET title = ? WHERE id = ?",
                (title, id),
            )
        return cursor.rowcount == 1

    def delete(self, id):
        with self.db:
            cursor = self.db.execute("DELETE FROM categories WHERE id = ?", (id,))
        return cursor.rowcount == 1

    def list(self):
        rows = self.db.execute(
            "SELECT id, title FROM categories ORDER BY id"
        ).fetchall()
        return [Category(**row) for row in rows]

    def search(self, query):
        pattern = f"%{query.strip()}%"
        rows = self.db.execute(
            "SELECT id, title FROM categories WHERE title LIKE ? ORDER BY title, id",
            (pattern,),
        ).fetchall()
        return [Category(**row) for row in rows]
