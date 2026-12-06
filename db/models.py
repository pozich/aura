from dataclasses import dataclass


@dataclass
class Book:
    id: int
    title: str
    author: str
    category_title: str | None = None


@dataclass
class Category:
    id: int
    title: str
