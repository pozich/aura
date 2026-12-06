import sqlite3
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
DB_PATH = PACKAGE_DIR.parent / "aura.db"
SCHEMA_PATH = PACKAGE_DIR / "schema.sql"


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db(db):
    db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    with db:
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(books)")}
        if "cover_data" not in columns:
            db.execute("ALTER TABLE books ADD COLUMN cover_data BLOB")
