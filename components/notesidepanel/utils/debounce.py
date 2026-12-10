from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer


class Debouncer(QObject):
    """Call `callback` once after calls stop arriving for `interval_ms`.

        search = Debouncer(self.run_query, 150, self)
        edit.textChanged.connect(search)         # callable, so it works as a slot

    Each call replaces the pending arguments and restarts the timer, so the callback
    sees the latest ones. With `leading=True` the first call of a burst fires
    immediately, and a trailing call follows only if more calls arrived during the
    quiet period.

    Must live on the thread that owns its timer (normally the GUI thread). Give it a
    `parent` so it is cleaned up with its owner. `cancel()` it before the callback's
    target is destroyed.
    """

    def __init__(self, callback: Callable[..., Any], interval_ms: int = 150,
                 parent: QObject | None = None, *, leading: bool = False) -> None:
        super().__init__(parent)
        self._callback = callback
        self._leading = leading
        self._args: tuple = ()
        self._kwargs: dict[str, Any] = {}
        self._pending = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(max(0, int(interval_ms)))
        self._timer.timeout.connect(self._on_timeout)

    # ---- use ----------------------------------------------------------
    def __call__(self, *args: Any, **kwargs: Any) -> None:
        self._args, self._kwargs = args, kwargs
        if self._leading and not self._timer.isActive():
            self._pending = False
            self._timer.start()
            self._invoke()
            return
        self._pending = True
        self._timer.start()

    def flush(self) -> None:
        """Run the pending call now, if any (for example before closing a window)."""
        if self._pending:
            self._timer.stop()
            self._pending = False
            self._invoke()

    def cancel(self) -> None:
        """Drop the pending call."""
        self._timer.stop()
        self._pending = False

    # ---- state --------------------------------------------------------
    @property
    def is_pending(self) -> bool:
        return self._pending

    @property
    def interval(self) -> int:
        return self._timer.interval()

    def set_interval(self, ms: int) -> None:
        self._timer.setInterval(max(0, int(ms)))

    # ---- internals ----------------------------------------------------
    def _on_timeout(self) -> None:
        if self._pending:
            self._pending = False
            self._invoke()

    def _invoke(self) -> None:
        self._callback(*self._args, **self._kwargs)
