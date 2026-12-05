"""Small structured search engine for the local note collection."""
from __future__ import annotations
from .body import plain_text
from .models import Note

def search_notes(notes: list[Note], query: str) -> list[Note]:
    q = (query or "").strip()
    if not q: return [n for n in notes if not n.trashed]
    terms = q.split()
    filters: list[tuple[str, str]] = []
    words = []
    for term in terms:
        if ":" in term:
            key, value = term.split(":", 1)
            if key.casefold() in {"tag", "title", "body"} and value: filters.append((key.casefold(), value.casefold())); continue
        words.append(term.casefold())
    result = []
    for n in notes:
        if n.trashed: continue
        title, body, tags = n.title.casefold(), plain_text(n.content).casefold(), " ".join(n.tags).casefold()
        ok = all((v in tags if k == "tag" else v in title if k == "title" else v in body) for k, v in filters)
        haystack = f"{title} {body} {tags}"
        if ok and all(w in haystack for w in words): result.append(n)
    return result
