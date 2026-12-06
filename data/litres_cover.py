import re
from functools import lru_cache
from urllib.parse import urlsplit
from urllib.request import urlopen

from bs4 import BeautifulSoup


PUBLISHER_URL = "https://www.litres.ru/author/proekt-litres-klassika/"
MAX_COVER_BYTES = 12 * 1024 * 1024


def _words(text):
    return re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))


def _read_litres(url, limit):
    address = urlsplit(url)
    if address.scheme != "https" or address.netloc not in {"www.litres.ru", "cdn.litres.ru"}:
        return None
    with urlopen(url, timeout=4) as response:
        data = response.read(limit + 1)
    return data if len(data) <= limit else None


@lru_cache(maxsize=1)
def _publisher_books():
    data = _read_litres(PUBLISHER_URL, 2 * 1024 * 1024)
    if data is None:
        return ()
    page = BeautifulSoup(data, "html.parser")
    books = []
    for card in page.select('[data-art-id]'):
        title = card.select_one('[data-testid="art__title"]')
        author = card.select_one('[data-testid="art__authorName--link"]')
        image = card.select_one('[data-testid="adaptiveCover__img"][src]')
        if title is not None and author is not None and image is not None:
            books.append((
                _words(title.get_text(" ", strip=True)),
                set(_words(author.get_text(" ", strip=True))),
                image["src"],
            ))
    return tuple(books)


def find_litres_cover(title, author):
    title_words = _words(title)
    author_words = set(_words(author))
    if not title_words or not author_words:
        return None
    try:
        for book_title, book_author, image_url in _publisher_books():
            if title_words == book_title and (book_author <= author_words or author_words <= book_author):
                if book_author and urlsplit(image_url).netloc == "cdn.litres.ru":
                    return _read_litres(image_url, MAX_COVER_BYTES)
    except (OSError, ValueError):
        return None
    return None
