"""Defensive tool dispatcher."""
from __future__ import annotations
import json
from .ops import NoteOperations

class ToolDispatcher:
    def __init__(self, ops: NoteOperations): self.ops = ops; self.pending: dict[str, dict] = {}
    def call(self, name: str, arguments: dict) -> dict:
        try:
            if name == "search_notes": return {"ok": True, "result": self.ops.search(str(arguments.get("query", "")))}
            if name == "read_note": return {"ok": True, "result": self.ops.read(str(arguments["note_id"]))}
            if name == "propose_note_update":
                proposal = self.ops.propose_update(str(arguments["note_id"]), str(arguments["title"]), str(arguments["content"]))
                token = str(len(self.pending) + 1); self.pending[token] = proposal
                return {"ok": True, "result": {"confirmation_token": token, **proposal}}
            return {"ok": False, "error": f"Unknown tool: {name}"}
        except Exception as exc: return {"ok": False, "error": str(exc)}
    def confirm(self, token: str):
        proposal = self.pending.pop(token)
        return self.ops.apply_update(proposal)
