"""Pure-Python document queries; Markdown remains the canonical body format."""
from __future__ import annotations
import re

WIKI_RE = re.compile(r"\[\[([^\]|]{1,120})(?:\|([^\]]{1,120}))?\]\]")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.M)
TASK_RE = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s+(.*)$", re.M)
CODE_RE = re.compile(r"```([^\n]*)\n(.*?)```", re.S)

def plain_text(markdown: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown or "", flags=re.S)
    text = WIKI_RE.sub(lambda m: m.group(2) or m.group(1), text)
    text = re.sub(r"!?(\[([^]]*)\])\([^)]*\)", r"\2", text)
    text = re.sub(r"[`*_>#~]", "", text)
    return re.sub(r"\s+", " ", text).strip()

def headings(markdown: str) -> list[tuple[int, str]]:
    return [(len(m.group(1)), m.group(2)) for m in HEADING_RE.finditer(markdown or "")]

def tasks(markdown: str) -> list[tuple[bool, str]]:
    return [(m.group(1).lower() == "x", m.group(2).strip()) for m in TASK_RE.finditer(markdown or "")]

def wiki_targets(markdown: str) -> list[str]:
    return list(dict.fromkeys(m.group(1).strip() for m in WIKI_RE.finditer(markdown or "")))

def word_count(markdown: str) -> int:
    return len(re.findall(r"\b[\w’'-]+\b", plain_text(markdown)))

def reading_minutes(markdown: str) -> int:
    return max(1, (word_count(markdown) + 219) // 220)
