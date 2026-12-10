from __future__ import annotations

from datetime import datetime


def to_local(dt: datetime) -> datetime:
    """Aware datetime in the local zone. Naive values are taken to be local time."""
    return dt.astimezone()


def format_absolute(
    when: datetime, now: datetime | None = None, *,
    time: bool = False, year: bool | None = None,
) -> str:
    """"12 Mar", or "12 Mar 2024" for another year.

    `year=True` or `False` forces it. `time=True` appends ", 14:05" (24 hour).
    Month names come from the C locale; for translated names, build the string with
    QLocale in your host.
    """
    w = to_local(when)
    if year is None:
        n = to_local(now) if now is not None else datetime.now().astimezone()
        year = w.year != n.year
    text = f"{w.day} {w.strftime('%b')}" + (f" {w.year}" if year else "")
    if time:
        text += f", {w:%H:%M}"
    return text


def format_note_date(when: datetime, now: datetime | None = None) -> str:
    """Short date for a note row.

    Same day:        "Just now", "12m ago", "3h ago"
    Previous day:    "Yesterday"
    Within a week:   weekday ("Mon")
    Older or future: "12 Mar" (the year is added when it isn't this year)

    Days are calendar days in the local zone, so a note from 23:50 viewed at
    00:10 says "Yesterday", not "20m ago". Pass `now` for deterministic tests.
    """
    w = to_local(when)
    n = to_local(now) if now is not None else datetime.now().astimezone()
    days = (n.date() - w.date()).days
    if days == 0:
        seconds = (n - w).total_seconds()
        if seconds < 60:                       # also covers small clock skew
            return "Just now"
        if seconds < 3600:
            return f"{int(seconds // 60)}m ago"
        return f"{int(seconds // 3600)}h ago"
    if days == 1:
        return "Yesterday"
    if 1 < days < 7:
        return w.strftime("%a")
    return format_absolute(w, n)
