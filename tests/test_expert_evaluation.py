import pytest

from data.expert_evaluation import evaluate


CRITERIA = ["Тема", "Лёгкость", "Краткость", "Новизна"]
ALTERNATIVES = ["А", "Б", "В"]
EXPERTS = ["Первый", "Второй", "Третий"]


def test_expert_ranking_explains_disagreement():
    scores = [[8] * 4 + [6] * 4 + [4] * 4 for _ in EXPERTS]
    scores[0][3], scores[1][3], scores[2][3] = 5, 9, 10
    result = evaluate(CRITERIA, ALTERNATIVES, EXPERTS, [[1] * 6] * 3, scores)
    assert result["cr"] == pytest.approx(0)
    assert list(result["weights"].values()) == pytest.approx([0.25] * 4)
    assert [entry["total"] for entry in result["ranking"]] == pytest.approx([8, 6, 4])
    assert result["leaders"] == ["А"]
    assert any("Разброс" in rule for rule in result["warnings"])


def test_ahp_uses_judgments_and_checks_missing_scores():
    judgments = [[2, 4, 8, 2, 4, 2]] * 3
    scores = [[7] * 12 for _ in EXPERTS]
    result = evaluate(CRITERIA, ALTERNATIVES, EXPERTS, judgments, scores)
    assert list(result["weights"].values()) == pytest.approx([8 / 15, 4 / 15, 2 / 15, 1 / 15])
    assert result["leaders"] == ALTERNATIVES
    scores[0][0] = None
    with pytest.raises(ValueError, match="оценки альтернатив"):
        evaluate(CRITERIA, ALTERNATIVES, EXPERTS, judgments, scores)
