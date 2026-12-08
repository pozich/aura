def has_unassigned_catalog(db):
    return bool(db.execute("""
        SELECT EXISTS(SELECT 1 FROM books WHERE user_id IS NULL)
            OR EXISTS(SELECT 1 FROM categories WHERE user_id IS NULL)
        """).fetchone()[0])


def claim_unassigned_catalog(db, user_id):
    if user_id is None:
        raise ValueError("Для переноса каталога нужно войти в аккаунт")
    with db:
        db.execute("BEGIN IMMEDIATE")
        duplicates = db.execute("""
            SELECT old.id, owned.id
            FROM categories AS old
            JOIN categories AS owned ON owned.title = old.title AND owned.user_id = ?
            WHERE old.user_id IS NULL
            """, (user_id,)).fetchall()
        for old_id, owned_id in duplicates:
            db.execute(
                "UPDATE books SET category_id = ? WHERE category_id = ? AND user_id IS NULL",
                (owned_id, old_id),
            )
            db.execute("DELETE FROM categories WHERE id = ? AND user_id IS NULL", (old_id,))
        db.execute("UPDATE categories SET user_id = ? WHERE user_id IS NULL", (user_id,))
        db.execute("UPDATE books SET user_id = ? WHERE user_id IS NULL", (user_id,))
