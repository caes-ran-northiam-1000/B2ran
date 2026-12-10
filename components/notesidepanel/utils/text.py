from __future__ import annotations

import re
import unicodedata
from typing import Iterable

ELLIPSIS = "…"
_WS = re.compile(r"\s+")


def strip_accents(text: str) -> str:
    """Remove combining marks: "Café" becomes "Cafe"."""
    if text.isascii():
        return text
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def fold(text: str) -> str:
    """Case- and accent-insensitive comparison key.

    "Café", "CAFE" and "cafe" fold to the same string, and "Straße" folds to "strasse".
    Not cached on purpose: the proxy folds whole note bodies, and a cache would
    keep those large strings alive. The proxy keeps its own per-note cache.
    """
    if text.isascii():
        return text.casefold()
    return strip_accents(text.casefold())


def normalize_whitespace(text: str) -> str:
    """Collapse every run of whitespace (including newlines) to one space."""
    return _WS.sub(" ", text).strip()


def first_line(text: str) -> str:
    """First non-blank line, stripped. Empty string if there is none."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def elide(text: str, max_chars: int, where: str = "right") -> str:
    """Shorten to at most `max_chars` characters using "…".

    `where` is "right" (keep the start), "left" (keep the end) or "middle".
    Character based; for pixel widths use QFontMetrics.elidedText instead.
    """
    if max_chars < 1:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars == 1:
        return ELLIPSIS
    keep = max_chars - 1
    if where == "left":
        return ELLIPSIS + text[-keep:]
    if where == "middle":
        head = (keep + 1) // 2
        tail = keep - head
        return text[:head] + ELLIPSIS + (text[-tail:] if tail else "")
    if where != "right":
        raise ValueError(f"where must be 'right', 'left' or 'middle', not {where!r}")
    return text[:keep].rstrip() + ELLIPSIS


def tokenize(query: str) -> tuple[str, ...]:
    """Split a search query into folded, non-empty tokens."""
    return tuple(fold(t) for t in (query or "").split() if t)


def contains_all(folded_text: str, tokens: Iterable[str]) -> bool:
    """True if every token occurs in `folded_text` (both already folded)."""
    return all(tok in folded_text for tok in tokens)


def matches(text: str, query: str) -> bool:
    """Case- and accent-insensitive "every word of `query` occurs in `text`".

    An empty query matches everything.
    """
    tokens = tokenize(query)
    return not tokens or contains_all(fold(text), tokens)
