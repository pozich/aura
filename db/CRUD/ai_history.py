class AiHistoryRepository:
    def __init__(self, db, user_id):
        self.db = db
        self.user_id = user_id

    def add(self, kind, request, response, *, book_id=None, image=None):
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO ai_history(user_id, kind, request, response) VALUES (?, ?, ?, ?)",
                (self.user_id, kind, request, response),
            )

            if book_id is not None or image is not None:
                self.db.execute("INSERT INTO chat_context VALUES (?, ?, ?)", (cursor.lastrowid, book_id, image))

    def list(self, kind=None, query="", limit=-1):
        rows = self.db.execute(
            """
            SELECT kind, request, response, datetime(created_at, 'localtime')
            FROM ai_history
            WHERE user_id = ? AND (? IS NULL OR kind = ?)
            ORDER BY id DESC LIMIT ?
            """,
            (self.user_id, kind, kind, limit),
        )
        term = query.strip().casefold()
        return [
            (kind, request, response, created)
            for kind, request, response, created in rows
            if term in request.casefold() or term in response.casefold()
        ]

    def messages(self, book_id=None, *, all_books=False, limit=6):
        return self.db.execute(
            """
            SELECT h.kind, h.request, h.response, h.created_at, CASE WHEN ? THEN c.image END
            FROM ai_history h LEFT JOIN chat_context c ON c.message_id = h.id
            WHERE h.user_id = ? AND h.kind = 'chat'
              AND (? OR (c.book_id = ?) OR (? IS NULL AND c.message_id IS NULL))
            ORDER BY h.id DESC LIMIT ?
        """,
            (all_books, self.user_id, all_books, book_id, book_id, limit),
        ).fetchall()
