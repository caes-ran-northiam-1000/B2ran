from __future__ import annotations

import json
from typing import Iterable

from PySide6.QtCore import QByteArray, QMimeData

MIME_TYPE = "application/x-notesidepanel-ids"


def encode_note_ids(note_ids: Iterable[str], mime: QMimeData | None = None) -> QMimeData:
    """Pack note ids into a QMimeData (creating one if not supplied).

    A plain-text fallback is also set so dropping onto a text editor
    produces something readable instead of nothing.
    """
    ids = list(note_ids)
    mime = mime or QMimeData()
    mime.setData(MIME_TYPE, QByteArray(json.dumps(ids).encode("utf-8")))
    mime.setText("\n".join(ids))
    return mime


def has_note_ids(mime: QMimeData | None) -> bool:
    return mime is not None and mime.hasFormat(MIME_TYPE)


def decode_note_ids(mime: QMimeData | None) -> list[str]:
    """Return the ids carried by `mime`, or an empty list if absent or malformed."""
    if not has_note_ids(mime):
        return []
    try:
        raw = bytes(mime.data(MIME_TYPE).data()).decode("utf-8")
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [str(item) for item in data]
