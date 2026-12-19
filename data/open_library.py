import json
from dataclasses import dataclass
from functools import lru_cache
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class BookMatch:
    title: str
    author: str


@lru_cache(maxsize=32)
def search_books(title):
    params = urlencode({"title": title, "fields": "title,author_name", "limit": 15})
    request = Request(
        f"https://openlibrary.org/search.json?{params}",
        headers={"User-Agent": "Aura (https://github.com/pozich/aura)"},
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.load(response)
    except HTTPError as error:
        error.close()
        if error.code == 429:
            raise ValueError("Open Library просит повторить поиск чуть позже.") from error
        raise ValueError("Поиск Open Library сейчас недоступен.") from error
    except OSError as error:
        raise ValueError("Не удалось связаться с Open Library. Проверьте подключение.") from error
    except ValueError as error:
        raise ValueError("Не удалось прочитать ответ Open Library.") from error

    if not isinstance(payload, dict) or not isinstance(payload.get("docs"), list):
        raise ValueError("Не удалось прочитать ответ Open Library.")

    matches = []
    for entry in payload["docs"]:
        if not isinstance(entry, dict):
            continue
        title = entry.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        authors = entry.get("author_name")
        if not isinstance(authors, list):
            authors = []
        author = ", ".join(name.strip() for name in authors if isinstance(name, str) and name.strip())
        matches.append(BookMatch(title.strip(), author))
    return tuple(matches)
