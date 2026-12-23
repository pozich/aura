class AiHistoryRepository:
    def __init__(self, db, user_id):
        self.db = db
        self.user_id = user_id

    def add(self, kind, request, response):
        with self.db:
            self.db.execute(
                "INSERT INTO ai_history(user_id, kind, request, response) VALUES (?, ?, ?, ?)",
                (self.user_id, kind, request, response),
            )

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
