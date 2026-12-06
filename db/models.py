from dataclasses import dataclass


@dataclass
class Book:
    id: int
    title: str
    author: str
    category_title: str | None = None
    cover_data: bytes | None = None


@dataclass
class Category:
    id: int
    title: str
