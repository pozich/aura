from dataclasses import dataclass


@dataclass(frozen=True)
class ReadingSession:
    book_title: str
    started_at: int
    seconds: int
    sections: int


class ReadingSessionRepository:
    def __init__(self, db, user_id):
        self.db = db
        self.user_id = user_id

    def add(self, book_id, started_at, seconds, sections):
        with self.db:
            self.db.execute(
                """
                INSERT INTO reading_sessions(user_id, book_id, book_title, started_at, seconds, sections)
                SELECT user_id, id, title, ?, ?, ? FROM books WHERE id = ? AND user_id = ?
                """,
                (started_at, seconds, sections, book_id, self.user_id),
            )

    def list(self):
        rows = self.db.execute(
            """
            SELECT book_title, started_at, seconds, sections FROM reading_sessions
            WHERE user_id = ? ORDER BY started_at DESC, id DESC
            """,
            (self.user_id,),
        )
        return [ReadingSession(*row) for row in rows]
