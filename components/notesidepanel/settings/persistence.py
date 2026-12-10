from __future__ import annotations

import json
import logging
from typing import Any, Callable, Mapping

from PySide6.QtCore import QCoreApplication, QSettings

_log = logging.getLogger(__name__)

STATE_VERSION = 1
_VALUE = "state"                    # the one QSettings value under "<key>/"
_FALLBACK = "NoteSidePanel"         # used when the host never set org/app names

SettingsFactory = Callable[[], QSettings]
_factory: SettingsFactory | None = None


# ---- which QSettings to use ---------------------------------------------
def set_settings_factory(factory: SettingsFactory | None) -> None:
    """Choose where state is stored. `None` restores the default.

    Handy for an INI file next to a portable app, or for tests:

        set_settings_factory(lambda: QSettings("/tmp/panel.ini", QSettings.Format.IniFormat))
    """
    global _factory
    _factory = factory


def _settings() -> QSettings:
    if _factory is not None:
        return _factory()
    org = QCoreApplication.organizationName() or _FALLBACK
    app = QCoreApplication.applicationName() or _FALLBACK
    return QSettings(org, app)       # an empty org/app would silently store nothing


def _path(key: str) -> str:
    return f"{key.strip('/')}/{_VALUE}"


# ---- validation -------------------------------------------------------------
def _bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    return None


def _int(lo: int, hi: int):
    def parse(value: Any) -> int | None:
        if isinstance(value, bool):
            return None
        try:
            n = int(value)
        except (TypeError, ValueError):
            return None
        return n if lo <= n <= hi else None
    return parse


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and len(value) <= 200 else None


# key -> parser returning a clean value, or None to drop the entry
_SCHEMA: dict[str, Callable[[Any], Any]] = {
    "width": _int(50, 4000),
    "collapsed": _bool,
    "sort": _str,
    "descending": _bool,
    "density": _str,
    "preview_lines": _int(0, 6),
    "show_date": _bool,
    "show_tags": _bool,
    "group_by_date": _bool,
    "pinned_first": _bool,
    "filter_tag": _str,
    "pinned_only": _bool,
    "locked_only": _bool,
    "attachments_only": _bool,
}


def sanitize_state(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep known keys with valid values; drop everything else."""
    if not isinstance(raw, Mapping):
        return {}
    clean: dict[str, Any] = {}
    for name, parse in _SCHEMA.items():
        if name in raw:
            value = parse(raw[name])
            if value is not None:
                clean[name] = value
    return clean


# ---- public API ---------------------------------------------------------
def load_state(key: str) -> dict[str, Any]:
    """Saved state for `key`, or {} when nothing usable is stored. Never raises.

    Values are typed (bool, int, str) whatever the QSettings backend does to
    plain values, because the state is stored as one JSON document.
    """
    try:
        raw = _settings().value(_path(key), "")
        if not isinstance(raw, str) or not raw:
            return {}
        doc = json.loads(raw)
    except Exception:                                  # noqa: BLE001 - corrupt storage must not block startup
        _log.warning("ignoring unreadable panel state for %r", key, exc_info=True)
        return {}
    if not isinstance(doc, dict) or doc.get("version") != STATE_VERSION:
        return {}                                      # unknown or future layout: start fresh
    return sanitize_state(doc.get("data"))


def save_state(key: str, state: Mapping[str, Any]) -> None:
    """Persist `state` (unknown keys are dropped). Never raises."""
    try:
        doc = {"version": STATE_VERSION, "data": sanitize_state(state)}
        settings = _settings()
        settings.setValue(_path(key), json.dumps(doc, separators=(",", ":")))
        settings.sync()
    except Exception:                                  # noqa: BLE001 - a failed save must not crash the app
        _log.warning("could not save panel state for %r", key, exc_info=True)


def has_state(key: str) -> bool:
    return bool(load_state(key))


def clear_state(key: str) -> None:
    """Forget the saved state, so the next launch uses the defaults."""
    try:
        settings = _settings()
        settings.remove(_path(key))
        settings.sync()
    except Exception:                                  # noqa: BLE001
        _log.warning("could not clear panel state for %r", key, exc_info=True)
