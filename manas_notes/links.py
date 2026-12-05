"""Wiki-link resolution and graph queries."""
from __future__ import annotations
from .body import wiki_targets
from .models import Note

def resolve_target(target: str, notes: list[Note]) -> Note | None:
    key = target.casefold().strip()
    exact = [n for n in notes if n.title.casefold() == key and not n.trashed]
    if exact: return exact[0]
    partial = [n for n in notes if key in n.title.casefold() and not n.trashed]
    return partial[0] if len(partial) == 1 else None

def outgoing(note: Note, notes: list[Note]) -> list[Note]:
    found = []
    for target in wiki_targets(note.content):
        n = resolve_target(target, notes)
        if n and n.id != note.id and n not in found: found.append(n)
    return found

def backlinks(note: Note, notes: list[Note]) -> list[Note]:
    key = note.title.casefold()
    return [n for n in notes if n.id != note.id and not n.trashed and any(t.casefold() == key for t in wiki_targets(n.content))]
