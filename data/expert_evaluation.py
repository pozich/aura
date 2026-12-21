from itertools import combinations
from math import exp, fsum, isclose, log
from statistics import mean, stdev

from data.book_comparison import weighted_score


RANDOM_INDEX = {3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49}


def evaluate(criteria, alternatives, experts, judgments, scores):
    if not 4 <= len(criteria) <= 10 or len(alternatives) < 3 or len(experts) < 3:
        raise ValueError("Нужны 4–10 критериев, минимум 3 альтернативы и 3 эксперта.")
    if any(len(set(group)) != len(group) for group in (criteria, alternatives, experts)):
        raise ValueError("Названия внутри каждого списка должны быть уникальными.")
    pairs = list(combinations(range(len(criteria)), 2))
    if len(judgments) != len(experts) or any(len(row) != len(pairs) for row in judgments):
        raise ValueError("Заполните все попарные сравнения.")
    if any(value is None or not 1 / 9 <= value <= 9 for row in judgments for value in row):
        raise ValueError("Заполните все попарные сравнения числами от 1/9 до 9.")
    if len(scores) != len(experts) or any(len(row) != len(alternatives) * len(criteria) for row in scores):
        raise ValueError("Заполните все оценки альтернатив.")
    if any(value is None or not 0 <= value <= 10 for row in scores for value in row):
        raise ValueError("Заполните все оценки альтернатив числами от 0 до 10.")

    matrix = [[1.0] * len(criteria) for _ in criteria]
    for (left, right), values in zip(pairs, zip(*judgments)):
        ratio = exp(mean(log(value) for value in values))
        matrix[left][right] = ratio
        matrix[right][left] = 1 / ratio
    weights, cr = _ahp_weights(matrix)
    weights_by_criterion = dict(zip(criteria, weights))
    ranked = []
    warnings = []
    if cr > 0.10:
        warnings.append("CR выше 0,10. Пересмотрите попарные сравнения критериев.")
    for alternative_index, name in enumerate(alternatives):
        averages = {}
        for criterion_index, criterion in enumerate(criteria):
            offset = alternative_index * len(criteria) + criterion_index
            raw_scores = [row[offset] for row in scores]
            averages[criterion] = mean(raw_scores)
            spread = stdev(raw_scores)
            if spread > 2.5:
                warnings.append(f"«{name}», критерий «{criterion}». Разброс оценок {spread:.2f}.")
        score = weighted_score(weights_by_criterion, averages)
        ranked.append({"name": name, "total": score.total, "contributions": score.contributions})
    ranked.sort(key=lambda entry: entry["total"], reverse=True)
    top = ranked[0]["total"]
    leaders = [entry["name"] for entry in ranked if isclose(entry["total"], top, abs_tol=1e-9)]
    if top > 0 and len(leaders) == 1:
        gap = (top - ranked[1]["total"]) / top
        if gap >= 0.15:
            warnings.append(f"Лидер опережает ближайшую альтернативу на {gap:.1%}.")
        elif gap < 0.05:
            warnings.append(f"Разрыв между первым и вторым местом всего {gap:.1%}.")
    if top < 5:
        warnings.append("Все альтернативы набрали меньше 5 из 10.")
    heaviest = max(weights_by_criterion, key=weights_by_criterion.get)
    for leader in ranked[:len(leaders)]:
        if leader["contributions"][heaviest] / weights_by_criterion[heaviest] < 4:
            warnings.append(f"«{leader['name']}» набрала меньше 4 по самому весомому критерию «{heaviest}».")
    return {
        "weights": weights_by_criterion, "cr": cr, "ranking": ranked,
        "leaders": leaders, "warnings": warnings,
    }


def _ahp_weights(matrix):
    size = len(matrix)
    weights = [1 / size] * size
    for _ in range(200):
        products = [fsum(value * weight for value, weight in zip(row, weights)) for row in matrix]
        total = fsum(products)
        updated = [product / total for product in products]
        if max(abs(left - right) for left, right in zip(updated, weights)) < 1e-10:
            weights = updated
            break
        weights = updated
    eigenvalue = mean(
        fsum(value * weight for value, weight in zip(row, weights)) / current
        for row, current in zip(matrix, weights)
    )
    return weights, max(0.0, (eigenvalue - size) / (size - 1) / RANDOM_INDEX[size])
