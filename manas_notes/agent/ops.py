"""Constrained assistant operations over notes; write operations are explicit."""
from __future__ import annotations
from ..models import Note
from ..store import LocalStore

class NoteOperations:
    def __init__(self, store: LocalStore): self.store = store
    def search(self, query: str) -> list[dict]:
        from ..search import search_notes
        return [{"id": n.id, "title": n.title, "excerpt": n.content[:500]} for n in search_notes(self.store.list_notes(), query)[:20]]
    def read(self, note_id: str) -> dict:
        n = self.store.get(note_id); return {"id": n.id, "title": n.title, "content": n.content}
    def propose_update(self, note_id: str, title: str, content: str) -> dict:
        n = self.store.get(note_id)
        return {"requires_confirmation": True, "note_id": note_id, "old_revision": n.revision,
                "title": title[:300], "content": content, "preview": content[:1200]}
    def apply_update(self, proposal: dict) -> Note:
        n = self.store.get(proposal["note_id"])
        if n.revision != proposal["old_revision"]: raise RuntimeError("Note changed since the proposal was created")
        self.store.snapshot(n); n.title = proposal["title"]; n.content = proposal["content"]
        return self.store.save(n)
