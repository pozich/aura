import sqlite3
from contextlib import closing

from db.connection import init_db
from db.CRUD.books import BookRepository
from db.CRUD.reading_sessions import ReadingSessionRepository
from db.CRUD.users import UserRepository


def test_reading_history_is_private_and_preserves_deleted_book_title():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        init_db(db)
        users = UserRepository(db)
        user = users.register("first@example.org", "Reader", "original password")
        other = users.register("second@example.org", "Reader", "original password")
        books = BookRepository(db, user)
        book = books.add("Title", "Author")
        sessions = ReadingSessionRepository(db, user)
        private = ReadingSessionRepository(db, other)
        sessions.add(book, 100, 180, 2)
        private.add(book, 100, 250, 3)
        assert private.list() == []
        books.delete(book)
        session, = sessions.list()
        assert (session.book_title, session.seconds, session.sections) == ("Title", 180, 2)


def test_recovery_code_is_expiring_single_use_and_limited():
    with closing(sqlite3.connect(":memory:")) as db:
        init_db(db)
        users = UserRepository(db)
        email = "reader@example.org"
        uid = users.register(email, "Reader", "original password")
        assert users.issue_password_reset("unknown@example.org", now=1000) is None
        _, first = users.issue_password_reset(email, now=1000)
        assert len(first) == 8 and first.isascii() and first.isdigit()
        assert users.issue_password_reset(email, now=1001) is None
        _, second = users.issue_password_reset(email, now=1060)
        assert not users.reset_password(email, first, "new password", now=1061)
        assert not users.reset_password(email, second, "new password", now=1660)
        assert users.authenticate(email, "original password") == uid

        _, limited = users.issue_password_reset(email, now=1700)
        for _ in range(5):
            assert not users.reset_password(email, "incorrect", "new password", now=1701)
        assert not users.reset_password(email, limited, "new password", now=1702)
        _, final = users.issue_password_reset(email, now=1760)
        assert users.reset_password(email, final, "new password", now=1761)
        assert not users.reset_password(email, final, "another password", now=1761)
        assert users.authenticate(email, "original password") is None
        assert users.authenticate(email, "new password") == uid
