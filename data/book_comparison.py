from dataclasses import dataclass
from math import fsum, isclose


@dataclass(frozen=True)
class BookScore:
    contributions: dict[str, float]
    total: float


def weighted_score(weights, scores):
    if not weights or weights.keys() != scores.keys():
        raise ValueError("Для каждого критерия нужны вес и оценка.")
    if any(not 0 <= weight <= 1 for weight in weights.values()):
        raise ValueError("Вес каждого критерия должен быть от 0 до 100%.")
    if not isclose(fsum(weights.values()), 1.0, abs_tol=1e-9):
        raise ValueError("Веса критериев должны в сумме давать 100%.")
    if any(not 0 <= score <= 10 for score in scores.values()):
        raise ValueError("Введите оценки от 0 до 10 для обеих книг.")
    contributions = {criterion: weight * scores[criterion] for criterion, weight in weights.items()}
    return BookScore(contributions, fsum(contributions.values()))


def compare_books(weights, first_scores, second_scores):
    first = weighted_score(weights, first_scores)
    second = weighted_score(weights, second_scores)
    if isclose(first.total, second.total, abs_tol=1e-9):
        return first, second, None
    return first, second, 0 if first.total > second.total else 1
