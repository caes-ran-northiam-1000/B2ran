from __future__ import annotations

import re

_FENCE = re.compile(r"^[ \t]*(?:```|~~~).*$", re.MULTILINE)
_HRULE = re.compile(r"^[ \t]*(?:[-*_][ \t]*){3,}$", re.MULTILINE)
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]*", re.MULTILINE)
_QUOTE = re.compile(r"^[ \t]{0,3}>[ \t]?", re.MULTILINE)
_LIST = re.compile(r"^[ \t]*(?:[-*+•]|\d+[.)])[ \t]+(?:\[[ xX]\][ \t]+)?", re.MULTILINE)
_BOLD = re.compile(r"(\*\*|__)(.+?)\1")
_ITALIC_STAR = re.compile(r"\*(?!\s)(.+?)(?<!\s)\*")
_ITALIC_UNDER = re.compile(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)")
_STRIKE = re.compile(r"~~(.+?)~~")
_CODE = re.compile(r"`([^`]*)`")
_WS = re.compile(r"\s+")

_CHECK_ANY = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[[ xX]\]", re.MULTILINE)
_CHECK_DONE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[[xX]\]", re.MULTILINE)


def clean_markdown(text: str) -> str:
    """Strip common markdown syntax but keep line structure."""
    text = _FENCE.sub("", text)
    text = _HRULE.sub("", text)
    text = _IMAGE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _HEADING.sub("", text)
    text = _QUOTE.sub("", text)
    text = _LIST.sub("", text)
    text = _BOLD.sub(r"\2", text)
    text = _ITALIC_STAR.sub(r"\1", text)
    text = _ITALIC_UNDER.sub(r"\1", text)
    text = _STRIKE.sub(r"\1", text)
    text = _CODE.sub(r"\1", text)
    return text


def build_snippet(body: str, title: str = "", max_chars: int = 240) -> str:
    """One-paragraph preview of `body`.

    The first line is dropped when it is what the row already shows as
    the title (no explicit title, or the title equals that line).
    """
    if not body or max_chars <= 0:
        return ""
    lines = [ln.strip() for ln in clean_markdown(body[: max_chars * 8]).splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines:
        return ""
    title = title.strip()
    if not title or lines[0].casefold() == title.casefold():
        lines = lines[1:]
    text = _WS.sub(" ", " ".join(lines)).strip()
    if max_chars > 0 and len(text) > max_chars:
        text = text[:max_chars - 1].rstrip() + "…"
    return text


def count_checklist(body: str) -> tuple[int, int]:
    """(done, total) for markdown task items. Handy for hosts building NoteItem."""
    return len(_CHECK_DONE.findall(body)), len(_CHECK_ANY.findall(body))
