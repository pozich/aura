import pytest

from data.book_comparison import compare_books, weighted_score


def test_weights_change_winner_and_show_each_contribution():
    first_scores = {"Тема": 9, "Лёгкость": 4}
    second_scores = {"Тема": 6, "Лёгкость": 9}
    first, second, winner = compare_books({"Тема": 0.75, "Лёгкость": 0.25}, first_scores, second_scores)
    assert first.contributions == {"Тема": 6.75, "Лёгкость": 1}
    assert second.contributions == {"Тема": 4.5, "Лёгкость": 2.25}
    assert (first.total, second.total, winner) == (7.75, 6.75, 0)

    first, second, winner = compare_books({"Тема": 0.25, "Лёгкость": 0.75}, first_scores, second_scores)
    assert (first.total, second.total, winner) == (5.25, 8.25, 1)


def test_comparison_validates_inputs_and_reports_ties():
    assert compare_books({"Тема": 0.5, "Лёгкость": 0.5},
                         {"Тема": 8, "Лёгкость": 2}, {"Тема": 4, "Лёгкость": 6})[2] is None
    with pytest.raises(ValueError, match="в сумме"):
        weighted_score({"Тема": 0.75, "Лёгкость": 0.75}, {"Тема": 9, "Лёгкость": 4})
    with pytest.raises(ValueError, match="оценки"):
        weighted_score({"Тема": 1.0}, {"Тема": -1})
    with pytest.raises(ValueError, match="каждого критерия"):
        weighted_score({"Тема": 1.0}, {})
