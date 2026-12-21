import json

import pytest

from data import book_analysis
from db.models import Book


def test_analysis_verifies_quotes_and_reports_where_they_came_from(tmp_path, monkeypatch):
    source = tmp_path / "book.fb2"
    source.write_text(
        "<FictionBook><body><section><p>Корабль прибыл к Марсу.</p></section></body></FictionBook>",
        encoding="utf-8",
    )
    book = Book(1, "Марс", "Автор", file_path=str(source))
    reply = {
        "summary": "Рассказ о полёте.", "topics": ["Космос"], "difficulty": "Легко.",
        "limitations": "Один фрагмент.",
        "evidence": [{"fragment_id": "F1", "quote": "Корабль прибыл", "reason": "Описано прибытие."}],
    }

    def fake_gemini(key, payload):
        inputs = json.loads(payload["contents"][0]["parts"][0]["text"])
        assert inputs["fragments"]["F1"]["text"] == "Корабль прибыл к Марсу."
        return json.dumps(reply), "test-model"

    monkeypatch.setattr(book_analysis, "generate_text", fake_gemini)
    result = book_analysis.analyze_book(book, "test-key")
    assert result["evidence"][0]["location"] == "раздел 1"
    reply["evidence"][0]["quote"] = "Придуманная строка"
    with pytest.raises(ValueError, match="проверяемых цитат"):
        book_analysis.analyze_book(book, "test-key")


def test_analysis_requires_text(tmp_path):
    source = tmp_path / "empty.fb2"
    source.write_text("<FictionBook><body/></FictionBook>")
    with pytest.raises(ValueError, match="извлекаемого текста"):
        book_analysis.analyze_book(Book(1, "Книга", "Автор", file_path=str(source)), "test-key")
