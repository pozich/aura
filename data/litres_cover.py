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
    for card in page.select("[data-art-id]"):
        title = card.select_one('[data-testid="art__title"]')
        author = card.select_one('[data-testid="art__authorName--link"]')
        image = card.select_one('[data-testid="adaptiveCover__img"][src]')
        if title is not None and author is not None and image is not None:
            books.append(
                (
                    _words(title.get_text(" ", strip=True)),
                    set(_words(author.get_text(" ", strip=True))),
                    image["src"],
                )
            )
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


@lru_cache(maxsize=128)
def resolve_edition(title, author):
    from data.discovery import litres_url

    url = litres_url(title, author)
    if "/book/" in url:
        return url
    try:
        data = _read_litres(url, 4 * 1024 * 1024)
        if data:
            soup = BeautifulSoup(data, "html.parser")
            names = {word for word in _words(author) if len(word) > 1}
            for card in soup.select("[data-art-id]"):
                link = card.select_one('a[data-testid="art__title"][href^="/book/"]')
                if not link or _words(link.get_text(" ", strip=True)) != _words(title):
                    continue
                for writer in card.select('[data-testid="art__authorName--link"]'):
                    actual = set(_words(writer.get_text(" ", strip=True)))
                    if names and actual and (names <= actual or actual <= names):
                        if re.fullmatch(r"/book/[\w-]+/[\w-]+/?", link["href"]):
                            return "https://www.litres.ru" + link["href"]
    except (ValueError, OSError):
        pass
    return url


@lru_cache(maxsize=48)
def recommendation_cover(title, author):
    edition = resolve_edition(title, author)
    match = re.search(r"-(\d+)/$", edition)
    if match:
        try:
            return _read_litres(f"https://cdn.litres.ru/pub/c/cover_415/{match[1]}.webp", 1500000)
        except (OSError, ValueError):
            pass
    return None
