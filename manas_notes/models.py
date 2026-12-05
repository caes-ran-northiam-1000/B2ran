"""Validated domain models and starter templates."""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
import re, uuid


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def new_id(prefix: str = "note") -> str:
    return f"{prefix}_{uuid.uuid4().hex}"

@dataclass
class Snapshot:
    id: str
    title: str
    content: str
    created_at: str

@dataclass
class Comment:
    id: str
    quote: str
    text: str
    created_at: str
    resolved: bool = False

@dataclass
class Note:
    id: str = field(default_factory=new_id)
    title: str = "Untitled"
    content: str = ""
    tags: list[str] = field(default_factory=list)
    pinned: bool = False
    archived: bool = False
    trashed: bool = False
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    revision: int = 0
    snapshots: list[Snapshot] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)

    def normalize(self) -> "Note":
        self.title = (self.title or "Untitled").strip()[:300] or "Untitled"
        self.content = self.content if isinstance(self.content, str) else ""
        self.tags = sorted({str(t).strip().lstrip("#")[:50] for t in self.tags if str(t).strip()})
        self.revision = max(0, int(self.revision))
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Note":
        allowed = {k: raw[k] for k in cls.__dataclass_fields__ if k in raw and k not in {"snapshots", "comments"}}
        allowed["snapshots"] = [Snapshot(**x) for x in raw.get("snapshots", []) if isinstance(x, dict)]
        allowed["comments"] = [Comment(**x) for x in raw.get("comments", []) if isinstance(x, dict)]
        return cls(**allowed).normalize()

TEMPLATES = {
    "Blank": "",
    "Daily note": "# Daily note\n\n## Priorities\n- [ ] \n\n## Notes\n\n## Reflection\n",
    "Meeting": "# Meeting\n\n**Date:** \n**Attendees:** \n\n## Agenda\n\n## Notes\n\n## Decisions\n\n## Action items\n- [ ] \n",
    "Project": "# Project\n\n## Objective\n\n## Context\n\n## Milestones\n- [ ] \n\n## Open questions\n",
    "Research": "# Research note\n\n## Question\n\n## Summary\n\n## Evidence\n\n## Sources\n\n## Further questions\n",
    "Journal": "# Journal\n\n## What happened?\n\n## How did I feel?\n\n## What did I learn?\n",
}

def slugify(value: str) -> str:
    value = re.sub(r"[^\w.-]+", "-", value.strip(), flags=re.UNICODE).strip("-.")
    return value[:80] or "note"
