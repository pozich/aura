import re
from heapq import nlargest

START = re.compile(
    r"^(?:(?:часть|глава|книга|chapter|part)\s+(?:первая|первый|one|1|i)|пролог|prologue|1|i)\b", re.I
)


def narrative_start(parts):
    for index, part in enumerate(parts[:10]):
        if START.match(part.strip()) and len(part) > 450:
            return index
        if index == 0 and len(part) > 2500:
            return 0
    return 1 if len(parts) > 1 and len(parts[0]) < 100 and len(parts[1]) > 500 else 0


def reading_context(parts, index, start, end, question):
    text = parts[index]
    selected = text[start:end]
    if len(selected) > 6000:
        raise ValueError("Выделите фрагмент до 6000 символов.")
    words = set(re.findall(r"\w{5,}", (question + " " + selected[:300]).casefold()))
    chunks = (
        (i, pos, part[pos : pos + 1200])
        for i, part in enumerate(parts[: index + 1])
        for pos in range(0, len(part), 1050)
        if i != index or pos + 1200 < start - 1600
    )

    def rank(chunk):
        return len(words.intersection(re.findall(r"\w{5,}", chunk[2].casefold())))

    related = nlargest(2, chunks, key=rank) if words else []
    return {
        "selection": selected,
        "nearby": text[max(0, start - 1600) : end + 1600],
        "related": [chunk[2] for chunk in related if rank(chunk)],
    }
