import argparse
import base64
import re
import xml.etree.ElementTree as ET
from binascii import Error as Base64Error
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from posixpath import dirname, join, normpath
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile

import pypdfium2 as pdfium
from bs4 import BeautifulSoup
from ebooklib import ITEM_COVER, epub
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

EXCERPT_LIMIT = 6000
BOOK_FILTER = "Книги (*.epub *.pdf *.fb2 *.fb2.zip)"
XLINK = "{http://www.w3.org/1999/xlink}"
FB2_SECTION_START = re.compile(r"^(?:часть|глава|книга|part|chapter|book)\s", re.IGNORECASE)
FB2_FRONT_MATTER = re.compile(
    r"^(?:предисловие|вступление|пролог|foreword|preface|introduction)\b", re.IGNORECASE
)


@dataclass
class BookPreview:
    title: str | None
    author: str | None
    cover: bytes | None = None
    excerpt: str = ""


def _excerpt(parts):
    text = ""
    for part in parts:
        if part:
            text = (text + " " + " ".join(part.split())).strip()
        if len(text) >= EXCERPT_LIMIT:
            break
    return text[:EXCERPT_LIMIT]


def read_text(parent, tag):
    node = parent.find(f"{{*}}{tag}")
    if node is None:
        return None

    text = "".join(node.itertext()).strip()
    return text or None


def read_fb2_root(path):
    path = Path(path)
    if path.suffix.lower() != ".zip":
        return ET.parse(path).getroot()

    try:
        with ZipFile(path) as archive:
            books = [
                entry
                for entry in archive.infolist()
                if not entry.is_dir() and Path(entry.filename).suffix.lower() == ".fb2"
            ]
            if len(books) != 1:
                raise ValueError("В ZIP-архиве должен быть ровно один файл FB2.")

            with archive.open(books[0]) as book_file:
                return ET.parse(book_file).getroot()
    except BadZipFile as error:
        raise ValueError("Не удалось прочитать ZIP-архив.") from error


def read_fb2_metadata(path):
    return _fb2_metadata(read_fb2_root(path))


def _fb2_metadata(root):
    if root.tag.rsplit("}", 1)[-1] != "FictionBook":
        raise ValueError("В файле нет корневого элемента FictionBook.")

    title_info = root.find("{*}description/{*}title-info")
    if title_info is None:
        return None, None

    title = read_text(title_info, "book-title")

    authors = []
    for author_node in title_info.findall("{*}author"):
        name_parts = []
        for tag in ("first-name", "middle-name", "last-name"):
            part = read_text(author_node, tag)
            if part:
                name_parts.append(part)

        name = " ".join(name_parts) or read_text(author_node, "nickname")
        if name:
            authors.append(name)

    author = ", ".join(authors) or None
    return title, author


def _open_epub(path):
    try:
        return epub.read_epub(path)
    except (epub.EpubException, BadZipFile, KeyError, RuntimeError, XMLSyntaxError) as error:
        raise ValueError("Не удалось прочитать EPUB.") from error


def read_epub_metadata(path):
    return _epub_metadata(_open_epub(path))


def _epub_metadata(book):
    titles = book.get_metadata("DC", "title")
    title = next((value.strip() for value, _ in titles if value and value.strip()), None)
    authors = [value.strip() for value, _ in book.get_metadata("DC", "creator") if value and value.strip()]
    return title, ", ".join(authors) or None


def read_pdf_metadata(path):
    preview = _read_pdf(path, include_excerpt=False)
    return preview.title, preview.author


def _read_pdf(path, *, include_excerpt):
    try:
        with Path(path).open("rb") as source:
            reader = PdfReader(source)
            if reader.is_encrypted:
                raise ValueError("PDF защищён паролем.")

            metadata = reader.metadata
            title = metadata.title if metadata else None
            author = metadata.author if metadata else None
            title = (title or "").strip() or None
            author = (author or "").strip() or None
            xmp = reader.xmp_metadata if not title or not author else None
            if xmp is not None:
                if not title:
                    titles = xmp.dc_title or {}
                    title = (titles.get("x-default") or "").strip() or next(
                        (value.strip() for value in titles.values() if value and value.strip()),
                        None,
                    )
                if not author:
                    authors = [value.strip() for value in xmp.dc_creator or [] if value and value.strip()]
                    author = ", ".join(authors) or None
            excerpt = _excerpt(page.extract_text() for page in reader.pages[:8]) if include_excerpt else ""
            return BookPreview(title, author, excerpt=excerpt)
    except PdfReadError as error:
        raise ValueError("Не удалось прочитать PDF.") from error


def read_book_metadata(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".epub":
        return read_epub_metadata(path)
    if suffix == ".pdf":
        return read_pdf_metadata(path)
    if path.name.lower().endswith((".fb2", ".fb2.zip")):
        return read_fb2_metadata(path)
    raise ValueError("Выберите файл EPUB, PDF, FB2 или FB2.ZIP.")


def _fb2_cover(root):
    image = root.find("{*}description/{*}title-info/{*}coverpage/{*}image")
    if image is None:
        return None
    reference = image.get(XLINK + "href") or image.get("href")
    if not reference or not reference.startswith("#"):
        return None
    for entry in root.findall("{*}binary"):
        if entry.get("id") == reference[1:]:
            try:
                return base64.b64decode("".join((entry.text or "").split()), validate=True)
            except (Base64Error, ValueError):
                return None
    return None


def _fb2_text(root):
    for body in root.findall("{*}body"):
        if (body.get("name") or "").casefold() in {"notes", "comments"}:
            continue
        sections = body.findall("{*}section")
        for index, section in enumerate(sections):
            if FB2_SECTION_START.match(read_text(section, "title") or ""):
                sections = sections[index:]
                break
        for section in sections or [body]:
            if FB2_FRONT_MATTER.match(read_text(section, "title") or ""):
                continue
            for paragraph in section.iterfind(".//{*}p"):
                if paragraph.text or len(paragraph):
                    yield "".join(paragraph.itertext())


def _epub_cover(book):
    cover = next(book.get_items_of_type(ITEM_COVER), None)
    if cover is not None and cover.get_content():
        return cover.get_content()

    for _, attributes in book.get_metadata("OPF", "meta"):
        if attributes.get("name", "").lower() == "cover":
            cover = book.get_item_with_id(attributes.get("content", ""))
            data = _epub_cover_image(book, cover)
            if data:
                return data

    for reference in book.guide:
        if reference.get("type") == "cover":
            data = _epub_cover_image(book, book.get_item_with_href(reference.get("href", "")))
            if data:
                return data

    for item in book.get_items():
        if Path(item.get_name()).stem.lower() == "cover":
            data = _epub_cover_image(book, item)
            if data:
                return data
    return None


def _epub_cover_image(book, item):
    if item is None:
        return None
    if item.media_type.startswith("image/"):
        return item.get_content()
    if item.media_type not in ("text/html", "application/xhtml+xml"):
        return None
    page = BeautifulSoup(item.get_content(), "html.parser")
    for image in page.select("img[src], svg image"):
        source = image.get("src") or image.get("href") or image.get("xlink:href") or ""
        address = urlsplit(source)
        if address.scheme or address.netloc or not address.path:
            continue
        href = normpath(join(dirname(item.get_name()), unquote(address.path)))
        embedded = book.get_item_with_href(href)
        if embedded is not None and embedded.media_type.startswith("image/"):
            return embedded.get_content()
    return None


def _epub_text(book):
    for item_id, _ in book.spine[:12]:
        item = book.get_item_with_id(item_id)
        if item is not None:
            page = BeautifulSoup(item.get_content(), "html.parser")
            for tag in page(["script", "style", "nav"]):
                tag.decompose()
            yield (page.body or page).get_text(" ", strip=True)


def _pdf_cover(path):
    try:
        document = pdfium.PdfDocument(path)
    except pdfium.PdfiumError:
        return None
    try:
        if not len(document):
            return None
        return render_pdf_page(document, 0, 520)
    except pdfium.PdfiumError:
        return None
    finally:
        document.close()


def render_pdf_page(document, index, size):
    page = document[index]
    try:
        bitmap = page.render(scale=size / max(page.get_width(), page.get_height(), 1))
        try:
            output = BytesIO()
            bitmap.to_pil().convert("RGB").save(output, format="JPEG", quality=90)
            return output.getvalue()
        finally:
            bitmap.close()
    finally:
        page.close()


def _fb2_reader_parts(element):
    paragraphs = []
    heading = read_text(element, "title")
    if heading:
        paragraphs.append(heading)
    for child in element:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "section":
            if paragraphs:
                yield "\n\n".join(paragraphs)
                paragraphs.clear()
            yield from _fb2_reader_parts(child)
        elif tag in {"p", "subtitle"}:
            paragraph = "".join(child.itertext()).strip()
            if paragraph:
                paragraphs.append(paragraph)
    if paragraphs:
        yield "\n\n".join(paragraphs)


def read_book_parts(path):
    path = Path(path)
    if path.suffix.lower() == ".epub":
        book = _open_epub(path)
        parts = []
        for item_id, _ in book.spine:
            item = book.get_item_with_id(item_id)
            if item is None or item.media_type not in {"application/xhtml+xml", "text/html"}:
                continue
            page = BeautifulSoup(item.get_content(), "html.parser")
            for tag in page(["script", "style", "nav"]):
                tag.decompose()
            for block in page.select("p, h1, h2, h3, h4, h5, h6, li, br, div"):
                block.insert_after("\n\n")
            body = (page.body or page).get_text().strip()
            if body:
                parts.append(re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", body))
        return parts
    if path.name.lower().endswith((".fb2", ".fb2.zip")):
        root = read_fb2_root(path)
        _fb2_metadata(root)
        return [
            part
            for body in root.findall("{*}body")
            if body.get("name", "").lower() not in {"notes", "comments"}
            for part in _fb2_reader_parts(body)
        ]
    raise ValueError("Выберите файл EPUB, PDF, FB2 или FB2.ZIP.")


def read_book_preview(path):
    path = Path(path)
    if path.suffix.lower() == ".epub":
        book = _open_epub(path)
        title, author = _epub_metadata(book)
        return BookPreview(title, author, _epub_cover(book), _excerpt(_epub_text(book)))
    if path.suffix.lower() == ".pdf":
        preview = _read_pdf(path, include_excerpt=True)
        preview.cover = _pdf_cover(path)
        return preview
    if path.name.lower().endswith((".fb2", ".fb2.zip")):
        root = read_fb2_root(path)
        title, author = _fb2_metadata(root)
        return BookPreview(title, author, _fb2_cover(root), _excerpt(_fb2_text(root)))
    raise ValueError("Выберите файл EPUB, PDF, FB2 или FB2.ZIP.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Прочитать название и автора книги.")
    parser.add_argument("path", nargs="?", default="test-book.fb2")
    args = parser.parse_args()
    print(read_book_metadata(args.path))


def read_annotation(path):
    if path.suffix.lower() == ".epub":
        descriptions = _open_epub(path).get_metadata("DC", "description")
        if descriptions:
            return BeautifulSoup(descriptions[0][0], "html.parser").get_text(" ", strip=True)
    elif path.name.lower().endswith((".fb2", ".fb2.zip")):
        node = read_fb2_root(path).find("{*}description/{*}title-info/{*}annotation")
        if node is not None:
            return " ".join("".join(node.itertext()).split())
    return ""


def reader_sections(path):
    from data.reading_context import narrative_start

    parts = read_book_parts(path)
    first = narrative_start(parts)
    if not parts:
        return [], 0
    while len(parts) > first + 1 and re.match(
        r"^(?:примечания|сноски|endnotes|notes)\s*(?:\n|$)", parts[-1], re.I
    ):
        parts.pop()
    intro = next(
        (
            part
            for part in reversed(parts[:first])
            if len(part) > 800
            and (part.startswith("«") or part.casefold().startswith(("аннотация", "предисловие\n")))
        ),
        "",
    )
    intro = intro or read_annotation(path)
    if intro and intro not in parts[first]:
        parts[first] = "Аннотация\n\n" + intro + "\n\n" + parts[first]
    return parts, first
