import pytest

from data import book_recommendations
from db.models import Book


def test_recommendations_validate_candidates_and_rank_with_new_weights(monkeypatch):
    library = [Book(3, "Космос", "Автор А"), Book(7, "Лёгкое чтение", "Автор Б")]
    response = [
        {"id": 3, "scores": {"Тема": 9, "Лёгкость": 4, "Краткость": 5}, "reason": "Название.", "limitations": "Только название."},
        {"id": 7, "scores": {"Тема": 5, "Лёгкость": 8, "Краткость": 5}, "reason": "Название.", "limitations": "Только название."},
    ]

    def fake_gemini(key, prompt, inputs, schema):
        assert [book["id"] for book in inputs["books"]] == [3, 7]
        assert inputs["books"][0]["profile"] is None
        return {"books": response}, "test-model"

    monkeypatch.setattr(book_recommendations, "ask_for_json", fake_gemini)
    output = book_recommendations.evaluate_candidates("Космос для новичка", library, {}, "test-key")
    assert book_recommendations.rank_candidates(output, {"Тема": .7, "Лёгкость": .2, "Краткость": .1})[0][0] == 3
    assert book_recommendations.rank_candidates(output, {"Тема": .2, "Лёгкость": .7, "Краткость": .1})[0][0] == 7
    response[1]["id"] = 4
    with pytest.raises(ValueError, match="лишние книги"):
        book_recommendations.evaluate_candidates("Космос для новичка", library, {}, "test-key")
