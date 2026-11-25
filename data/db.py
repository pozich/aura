import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "aura.db"
SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(
    conn: sqlite3.Connection, table: str, column: str, coltype: str
) -> None:
    existing = [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}")


def init_db() -> None:
    conn = get_connection()
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())
    _ensure_column(conn, "books", "source_path", "TEXT")
    conn.commit()
    conn.close()


def list_api_keys(user_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM api_keys WHERE user_id = ? ORDER BY id", (user_id,)).fetchall()
    conn.close()
    return rows


def get_api_key(user_id: int) -> str | None:
    rows = list_api_keys(user_id)
    return rows[0]["key"] if rows else None


def set_api_key(user_id: int, key: str, model_default: str | None = None) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM api_keys WHERE user_id = ?", (user_id,))
    conn.execute(
        "INSERT INTO api_keys (user_id, label, key, model_default, is_active) VALUES (?, ?, ?, ?, 1)",
        (user_id, "Gemini API", key, model_default),
    )
    conn.commit()
    conn.close()


def delete_api_key(user_id: int) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM api_keys WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def list_categories(user_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM categories WHERE user_id = ? ORDER BY name", (user_id,)
    ).fetchall()
    conn.close()
    return rows


def add_category(user_id: int, name: str) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO categories (user_id, name) VALUES (?, ?)", (user_id, name)
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def delete_category(category_id: int) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    conn.commit()
    conn.close()


def set_book_category(book_id: int, category_id: int | None) -> None:
    conn = get_connection()
    conn.execute(
        "UPDATE books SET category_id = ? WHERE id = ?", (category_id, book_id)
    )
    conn.commit()
    conn.close()


def list_books(user_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM books WHERE user_id = ? ORDER BY added_at DESC", (user_id,)
    ).fetchall()
    conn.close()
    return rows


def get_book(book_id: int) -> sqlite3.Row | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    conn.close()
    return row


def update_book_info(book_id: int, title: str | None = None, author: str | None = None) -> None:
    conn = get_connection()
    if title:
        conn.execute("UPDATE books SET title = ? WHERE id = ?", (title, book_id))
    if author:
        conn.execute("UPDATE books SET author = ? WHERE id = ?", (author, book_id))
    conn.commit()
    conn.close()


def set_book_pages(book_id: int, pages: int) -> None:
    conn = get_connection()
    conn.execute("UPDATE books SET pages = ? WHERE id = ?", (pages, book_id))
    conn.commit()
    conn.close()


def add_book(
    user_id: int,
    title: str,
    author: str | None = None,
    pages: int | None = None,
    cover_path: str | None = None,
    category_id: int | None = None,
    source_path: str | None = None,
) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO books (user_id, title, author, pages, cover_path, category_id, source_path)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, title, author, pages, cover_path, category_id, source_path),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def delete_book(book_id: int) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
    conn.commit()
    conn.close()


def set_book_cover(book_id: int, cover_path: str | None) -> None:
    conn = get_connection()
    conn.execute("UPDATE books SET cover_path = ? WHERE id = ?", (cover_path, book_id))
    conn.commit()
    conn.close()


def get_reading_progress(book_id: int) -> int | None:
    conn = get_connection()
    row = conn.execute(
        "SELECT last_page FROM reading_progress WHERE book_id = ?", (book_id,)
    ).fetchone()
    conn.close()
    return row["last_page"] if row else None


def set_reading_progress(book_id: int, last_page: int) -> None:
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO reading_progress (book_id, last_page) VALUES (?, ?)
        ON CONFLICT (book_id) DO UPDATE SET last_page = excluded.last_page
        """,
        (book_id, last_page),
    )
    conn.commit()
    conn.close()


def list_notebooks(user_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM notebooks WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
    ).fetchall()
    conn.close()
    return rows


def add_notebook(user_id: int, title: str, text: str = "") -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO notebooks (user_id, title, text) VALUES (?, ?, ?)", (user_id, title, text)
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def update_notebook(
    notebook_id: int, title: str | None = None, text: str | None = None
) -> None:
    conn = get_connection()
    if title is not None:
        conn.execute(
            "UPDATE notebooks SET title = ? WHERE id = ?", (title, notebook_id)
        )
    if text is not None:
        conn.execute("UPDATE notebooks SET text = ? WHERE id = ?", (text, notebook_id))
    conn.commit()
    conn.close()


def delete_notebook(notebook_id: int) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM notebooks WHERE id = ?", (notebook_id,))
    conn.commit()
    conn.close()


def add_chapter(
    book_id: int, idx: int, title: str | None, text: str, page_start: int | None = None
) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO chapters (book_id, idx, title, text, page_start) VALUES (?, ?, ?, ?, ?)",
        (book_id, idx, title, text, page_start),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def list_chapters(book_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM chapters WHERE book_id = ? ORDER BY idx", (book_id,)
    ).fetchall()
    conn.close()
    return rows


def delete_chapters_for_book(book_id: int) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM chapters WHERE book_id = ?", (book_id,))
    conn.commit()
    conn.close()


def add_chat_message(user_id: int, role: str, content: str, book_id: int | None = None) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO chat_messages (user_id, book_id, role, content) VALUES (?, ?, ?, ?)",
        (user_id, book_id, role, content),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def list_chat_messages(user_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM chat_messages WHERE user_id = ? ORDER BY id", (user_id,)
    ).fetchall()
    conn.close()
    return rows


def add_segment(book_id: int, idx: int, text: str) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO book_segments (book_id, idx, text) VALUES (?, ?, ?)",
        (book_id, idx, text),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def list_segments(book_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM book_segments WHERE book_id = ? ORDER BY idx", (book_id,)
    ).fetchall()
    conn.close()
    return rows


def delete_segments_for_book(book_id: int) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM book_segments WHERE book_id = ?", (book_id,))
    conn.commit()
    conn.close()


def set_book_profile(book_id: int, summary: str, themes: str | None = None) -> None:
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO book_profiles (book_id, summary, themes) VALUES (?, ?, ?)
        ON CONFLICT (book_id) DO UPDATE SET
            summary = excluded.summary, themes = excluded.themes,
            generated_at = CURRENT_TIMESTAMP
        """,
        (book_id, summary, themes),
    )
    conn.commit()
    conn.close()


def get_book_profile(book_id: int) -> sqlite3.Row | None:
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM book_profiles WHERE book_id = ?", (book_id,)
    ).fetchone()
    conn.close()
    return row


def replace_recommendations(user_id: int, items: list[dict]) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM recommendations WHERE user_id = ?", (user_id,))
    conn.executemany(
        "INSERT INTO recommendations (user_id, title, author, description) VALUES (?, ?, ?, ?)",
        [(user_id, item["title"], item.get("author"), item.get("description")) for item in items],
    )
    conn.commit()
    conn.close()


def list_recommendations(user_id: int) -> list[sqlite3.Row]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM recommendations WHERE user_id = ? ORDER BY id", (user_id,)
    ).fetchall()
    conn.close()
    return rows


if __name__ == "__main__":
    init_db()
    print(f"DB done: {DB_PATH}")
