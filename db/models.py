from dataclasses import dataclass


@dataclass
class Book:
    id: int
    title: str
    author: str
    category_title: str | None = None
    cover_data: bytes | None = None
    file_path: str | None = None


@dataclass
class Category:
    id: int
    title: str


@dataclass
class Notebook:
    id: int
    title: str
    body: str


@dataclass
class UserProfile:
    id: int
    email: str
    name: str
