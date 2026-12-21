import json


class BookAnalysisRepository:
    def __init__(self, db, user_id):
        self.db = db
        self.user_id = user_id

    def list(self):
        rows = self.db.execute(
            """
            SELECT analysis.book_id, analysis.profile
            FROM book_analysis AS analysis JOIN books ON books.id = analysis.book_id
            WHERE books.user_id = ?
            """,
            (self.user_id,),
        )
        return {book_id: json.loads(profile) for book_id, profile in rows}

    def save(self, book_id, profile, file_path):
        with self.db:
            cursor = self.db.execute(
                """
                INSERT INTO book_analysis(book_id, profile)
                SELECT id, ? FROM books WHERE id = ? AND user_id = ? AND file_path = ?
                ON CONFLICT(book_id) DO UPDATE SET profile = excluded.profile
                """,
                (json.dumps(profile, ensure_ascii=False), book_id, self.user_id, file_path),
            )
        return cursor.rowcount == 1
