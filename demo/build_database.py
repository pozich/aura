import sqlite3
from contextlib import closing
from pathlib import Path
from time import time

from data.expert_evaluation import evaluate
from db.connection import init_db
from db.CRUD.books import BookRepository
from db.CRUD.expert_sessions import ExpertSessionRepository
from db.CRUD.notebooks import NotebookRepository
from db.CRUD.reading_sessions import ReadingSessionRepository
from db.CRUD.users import UserRepository


DEMO_DIR = Path(__file__).resolve().parent
SEED = DEMO_DIR / "aura-demo.sqlite3"


def main():
    if SEED.exists():
        raise SystemExit(f"Файл уже существует: {SEED}")
    with closing(sqlite3.connect(SEED)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        init_db(db)
        users = UserRepository(db)
        reader = users.register("reader@example.org", "Читатель", "AuraDemo2026!")
        guest = users.register("guest@example.org", "Второй читатель", "AuraDemo2026!")

        books = BookRepository(db, reader)
        titles = ["Станция на орбите", "Сад после дождя", "Городской архив"]
        for title, filename, category in zip(
            titles, ("orbit", "garden", "archive"), ("Фантастика", "Природа", "История")
        ):
            book_id = books.add(
                title, "Учебный текст Aura", category_title=category,
                file_path=f"demo/books/{filename}.fb2",
            )
            if filename == "orbit":
                books.save_reading_position(book_id, 1)
                sessions = ReadingSessionRepository(db, reader)
                for offset, seconds in ((0, 290), (1, 420), (3, 195)):
                    sessions.add(book_id, int(time()) - offset * 86400, seconds, 2)
        BookRepository(db, guest).add(
            "Дневник маяка", "Учебный текст Aura", category_title="Дневники",
            file_path="demo/books/private.fb2",
        )
        NotebookRepository(db, reader).add("К защите", "Сравнить книги и объяснить вклад критериев.")
        NotebookRepository(db, guest).add("Личный блокнот", "Заметка второго учебного аккаунта.")

        criteria = ["Тема", "Лёгкость", "Краткость", "Новизна"]
        experts = ["Эксперт 1", "Эксперт 2", "Эксперт 3"]
        judgments = [[1] * 6 for _ in experts]
        scores = [[8] * 4 + [6] * 4 + [4] * 4 for _ in experts]
        result = evaluate(criteria, titles, experts, judgments, scores)
        ExpertSessionRepository(db, reader).save(None, "Учебный выбор книги", {
            "criteria": criteria, "alternatives": titles, "experts": experts,
            "judgments": [[str(value) for value in row] for row in judgments],
            "scores": [[str(value) for value in row] for row in scores],
        }, result)


if __name__ == "__main__":
    main()
