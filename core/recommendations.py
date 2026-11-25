from __future__ import annotations

from data.db import (
    get_book_profile,
    list_books,
    list_segments,
    replace_recommendations,
    set_book_profile,
)


def _ensure_profile(book_id: int, title: str, author: str | None, api_key: str | None) -> dict | None:
    row = get_book_profile(book_id)
    if row is not None:
        return {"title": title, "author": author, "genre": None, "summary": row["summary"]}

    segments = list_segments(book_id)
    if not segments:
        return None

    from core.ai_metadata import analyze_book
    from core.chapter_pipeline import _representative_excerpts

    profile = analyze_book(
        title, author, _representative_excerpts([s["text"] for s in segments]), api_key=api_key
    )
    if profile is None:
        return None

    set_book_profile(book_id, profile["summary"], ", ".join(profile["themes"]) or None)
    return {"title": title, "author": author, "genre": profile["genre"], "summary": profile["summary"]}


def recompute_library_recommendations(user_id: int, count: int = 5) -> list[dict]:
    from core.gemini_client import active_api_key

    api_key = active_api_key(user_id)
    books = list_books(user_id)
    profiles = []
    for book in books:
        profile = _ensure_profile(book["id"], book["title"], book["author"], api_key)
        if profile is not None:
            profiles.append(profile)

    if not profiles:
        replace_recommendations(user_id, [])
        return []

    from core.ai_metadata import suggest_library_recommendations

    recommendations = suggest_library_recommendations(profiles, count, api_key=api_key) or []
    replace_recommendations(user_id, recommendations)
    return recommendations
