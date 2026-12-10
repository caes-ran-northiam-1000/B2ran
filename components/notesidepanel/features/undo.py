from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Callable, Hashable, Sequence

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut, QUndoCommand, QUndoStack

from ..core.note_item import NoteItem
from ..core.protocols import NoteProvider, Scope

if TYPE_CHECKING:  # pragma: no cover
    from ..widgets.note_side_panel import NoteSidePanel

_log = logging.getLogger(__name__)
Fn = Callable[[], object]


class _StepCommand(QUndoCommand):
    """One already-performed operation plus its inverse.

    Commands with the same `key` pushed within MERGE_WINDOW seconds merge into one
    step. That is how pinning five notes (five provider calls) becomes one undo.
    """

    MERGE_WINDOW = 0.35

    def __init__(self, ctl: "UndoController", text: str, do: Fn, undo: Fn, *,
                 ids: Sequence[str] = (), key: Hashable | None = None, many: str | None = None) -> None:
        super().__init__(text)
        self._ctl = ctl
        self._steps: list[tuple[Fn, Fn]] = [(do, undo)]
        self._ids = list(ids)
        self._key = key
        self._base = text
        self._many = many
        self._count = max(1, len(self._ids))
        self._skip = True                 # the operation has already happened
        self._t = time.monotonic()

    def id(self) -> int:
        return -1 if self._key is None else hash(self._key) & 0x7FFFFFFF

    def mergeWith(self, other: QUndoCommand) -> bool:
        if (self._key is None or not isinstance(other, _StepCommand)
                or other._key != self._key or other._t - self._t > self.MERGE_WINDOW):
            return False
        self._steps.extend(other._steps)
        self._ids.extend(other._ids)
        self._count += max(1, len(other._ids))
        self._t = other._t
        n = self._count
        self.setText(self._many.format(n=n) if self._many else f"{self._base} ({n})")
        return True

    def redo(self) -> None:
        if self._skip:                    # QUndoStack.push() calls redo() once up front
            self._skip = False
            return
        self._ctl._run([do for do, _ in self._steps], self._ids)

    def undo(self) -> None:
        self._ctl._run([undo for _, undo in reversed(self._steps)], self._ids)


class UndoableProvider:
    """Wraps a NoteProvider. Mutations made through it are recorded for undo.

    Recorded: pin, lock, trash, restore, move to notebook, rename, reorder, and
    flag changes through `update_note` (archive and so on).
    Not recorded: create and duplicate, edits to a note's title or body through
    `update_note` (your editor owns text undo), and purge. A purge clears the
    history because earlier steps could refer to notes that no longer exist.
    Unknown attributes fall through to the wrapped provider.
    """

    def __init__(self, inner: NoteProvider, controller: "UndoController") -> None:
        self._inner = inner
        self._ctl = controller

    def __getattr__(self, name: str):
        if name.startswith("__") or name in ("_inner", "_ctl"):
            raise AttributeError(name)
        return getattr(self._inner, name)

    # ---- reads and unrecorded writes ----------------------------------
    def list_notes(self, scope: Scope):
        return self._inner.list_notes(scope)

    def get_note(self, note_id: str):
        return self._inner.get_note(note_id)

    def create_note(self, scope: Scope):
        return self._inner.create_note(scope)

    def duplicate_note(self, note_id: str):
        return self._inner.duplicate_note(note_id)

    def purge_notes(self, note_ids):
        self._inner.purge_notes(note_ids)
        self._ctl.stack.clear()

    # ---- recorded writes ----------------------------------------------
    def _flag(self, attr: str, setter, note_id: str, value: bool,
              on: str, off: str, many_on: str, many_off: str) -> NoteItem:
        before = self._inner.get_note(note_id)
        updated = setter(note_id, value)
        if before is not None and getattr(before, attr) != value:
            old = getattr(before, attr)
            self._ctl.record(
                on if value else off,
                do=lambda: setter(note_id, value), undo=lambda: setter(note_id, old),
                ids=[note_id], key=(attr, value), many=many_on if value else many_off)
        return updated

    def set_pinned(self, note_id: str, pinned: bool) -> NoteItem:
        return self._flag("pinned", self._inner.set_pinned, note_id, pinned,
                          "Pin Note", "Unpin Note", "Pin {n} Notes", "Unpin {n} Notes")

    def set_locked(self, note_id: str, locked: bool) -> NoteItem:
        return self._flag("locked", self._inner.set_locked, note_id, locked,
                          "Lock Note", "Unlock Note", "Lock {n} Notes", "Unlock {n} Notes")

    def trash_notes(self, note_ids: Sequence[str]) -> None:
        ids = list(dict.fromkeys(note_ids))
        live = [i for i in ids if (n := self._inner.get_note(i)) is not None and not n.trashed]
        self._inner.trash_notes(ids)
        if live:
            self._ctl.record(
                "Move Note to Trash",
                do=lambda: self._inner.trash_notes(live), undo=lambda: self._inner.restore_notes(live),
                ids=live, key=("trash",), many="Move {n} Notes to Trash")

    def restore_notes(self, note_ids: Sequence[str]) -> None:
        ids = list(dict.fromkeys(note_ids))
        gone = [i for i in ids if (n := self._inner.get_note(i)) is not None and n.trashed]
        self._inner.restore_notes(ids)
        if gone:
            self._ctl.record(
                "Restore Note",
                do=lambda: self._inner.restore_notes(gone), undo=lambda: self._inner.trash_notes(gone),
                ids=gone, key=("restore",), many="Restore {n} Notes")

    def move_to_notebook(self, note_ids: Sequence[str], notebook_id: str | None) -> None:
        ids = list(dict.fromkeys(note_ids))
        old: dict[str, str | None] = {}
        for i in ids:
            n = self._inner.get_note(i)
            if n is not None and n.notebook_id != notebook_id:
                old[i] = n.notebook_id
        self._inner.move_to_notebook(ids, notebook_id)
        if old:
            groups: dict[str | None, list[str]] = {}
            for i, nb in old.items():
                groups.setdefault(nb, []).append(i)
            moved = list(old)

            def undo() -> None:
                for nb, group in groups.items():
                    self._inner.move_to_notebook(group, nb)

            self._ctl.record("Move Note", do=lambda: self._inner.move_to_notebook(moved, notebook_id),
                             undo=undo, ids=moved, many="Move {n} Notes")
        self._ctl.refresh_soon()        # the panel never calls this itself, so tell it to re-read

    def rename_note(self, note_id: str, title: str) -> NoteItem:
        before = self._inner.get_note(note_id)
        updated = self._inner.rename_note(note_id, title)
        if before is not None and before.title != updated.title:
            old = before.title
            self._ctl.record("Rename Note",
                             do=lambda: self._inner.rename_note(note_id, updated.title),
                             undo=lambda: self._inner.rename_note(note_id, old), ids=[note_id])
        return updated

    def update_note(self, note: NoteItem) -> NoteItem:
        before = self._inner.get_note(note.id)
        after = self._inner.update_note(note) or note
        if before is None or before.title != after.title or before.body != after.body:
            return after                # content edits belong to the editor's own undo
        if before.archived != after.archived:
            on = after.archived
            text, many = (("Archive Note", "Archive {n} Notes") if on
                          else ("Unarchive Note", "Unarchive {n} Notes"))
            key: Hashable | None = ("archive", on)
        elif before != after:
            text, many, key = "Edit Note", None, None
        else:
            return after
        self._ctl.record(text, do=lambda: self._inner.update_note(after),
                         undo=lambda: self._inner.update_note(before),
                         ids=[note.id], key=key, many=many)
        return after

    def reorder(self, ordered_ids: Sequence[str]) -> None:
        new = list(dict.fromkeys(ordered_ids))
        current = sorted(self._ctl.panel.notes(), key=lambda n: (n.sort_order, n.id))
        wanted = set(new)
        old = [n.id for n in current if n.id in wanted]
        self._inner.reorder(new)
        if old and old != new:
            self._ctl.record("Reorder Notes", do=lambda: self._inner.reorder(new),
                             undo=lambda: self._inner.reorder(old), ids=new)


class UndoController(QObject):
    """Undo/redo history for a NoteSidePanel. Created by `install()`.

    The panel's provider is replaced by an `UndoableProvider`, so panel actions
    (pin, trash, archive, rename, drag-reorder) are recorded automatically.
    Do your own writes through `controller.provider` to be recorded too.

    After an undo or redo the panel re-reads its list and selects the affected notes.
    `stack` is the public QUndoStack: bind it to your Edit menu with `create_actions()`.
    To record something the panel doesn't know about, use `record()`.

    If you later swap providers with `panel.set_provider()`, call `uninstall()` first
    and install again afterwards.
    """

    errorOccurred = Signal(str)

    def __init__(self, panel: "NoteSidePanel", *, limit: int = 100,
                 shortcuts: str | None = "list") -> None:
        super().__init__(panel)
        raw = panel.provider
        if raw is None:
            raise ValueError("Install undo after panel.set_provider(...); it needs a provider to wrap.")
        self._panel = panel
        self._raw = raw
        self._select: dict[str, None] = {}
        self._shortcuts: list[QShortcut] = []

        self.stack = QUndoStack(self)
        self.stack.setUndoLimit(limit)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._refresh)

        self._provider = UndoableProvider(raw, self)
        panel.set_provider(self._provider)
        if shortcuts:
            self._install_shortcuts(shortcuts)

    # ---- access -------------------------------------------------------
    @property
    def panel(self) -> "NoteSidePanel":
        return self._panel

    @property
    def provider(self) -> UndoableProvider:
        """Use this for your own writes so they are recorded."""
        return self._provider

    @property
    def raw_provider(self) -> NoteProvider:
        return self._raw

    @property
    def can_undo(self) -> bool:
        return self.stack.canUndo()

    @property
    def can_redo(self) -> bool:
        return self.stack.canRedo()

    # ---- operations ---------------------------------------------------
    def undo(self) -> None:
        self.stack.undo()

    def redo(self) -> None:
        self.stack.redo()

    def clear(self) -> None:
        self.stack.clear()

    def record(self, text: str, do: Fn, undo: Fn, *, ids: Sequence[str] = (),
               key: Hashable | None = None, many: str | None = None) -> None:
        """Record an operation that has ALREADY been carried out.

        `do` re-applies it (redo), `undo` reverses it. Same-key records within
        a third of a second merge; `many` is a "{n}" template for the merged text.
        """
        self.stack.push(_StepCommand(self, text, do, undo, ids=ids, key=key, many=many))

    def create_actions(self, parent: QObject | None = None, prefix_undo: str = "",
                       prefix_redo: str = "") -> tuple[QAction, QAction]:
        """Undo and redo QActions whose text follows the stack ("Undo Pin 3 Notes")."""
        parent = parent or self
        return (self.stack.createUndoAction(parent, prefix_undo),
                self.stack.createRedoAction(parent, prefix_redo))

    def refresh_soon(self) -> None:
        """Re-read the panel from the provider on the next event-loop turn (coalesced)."""
        self._timer.start()

    def uninstall(self) -> None:
        for sc in self._shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self._shortcuts.clear()
        self._timer.stop()
        if self._panel.provider is self._provider:
            self._panel.set_provider(self._raw)
        self.deleteLater()

    # ---- internals ----------------------------------------------------
    def _run(self, fns: Sequence[Fn], ids: Sequence[str]) -> None:
        for fn in fns:
            try:
                fn()
            except Exception as exc:                    # noqa: BLE001 - provider code is foreign
                _log.exception("undo step failed")
                self.errorOccurred.emit(str(exc))
        self._select.update(dict.fromkeys(ids))
        self.refresh_soon()

    def _refresh(self) -> None:
        ids = list(self._select)
        self._select.clear()
        self._panel.reload()
        if ids:
            self._panel.select_ids(ids)

    def _install_shortcuts(self, where: str) -> None:
        panel = self._panel
        owner, ctx = {
            "list": (panel.view, Qt.ShortcutContext.WidgetShortcut),
            "panel": (panel, Qt.ShortcutContext.WidgetWithChildrenShortcut),
            "window": (panel, Qt.ShortcutContext.WindowShortcut),
        }[where]
        for std, handler in ((QKeySequence.StandardKey.Undo, self.undo),
                             (QKeySequence.StandardKey.Redo, self.redo)):
            for seq in QKeySequence.keyBindings(std):
                sc = QShortcut(seq, owner)
                sc.setContext(ctx)
                sc.activated.connect(handler)
                self._shortcuts.append(sc)


def install(panel: "NoteSidePanel", *, limit: int = 100, shortcuts: str | None = "list") -> UndoController:
    """Attach undo/redo. `shortcuts`: "list" (only while the list has focus, the default),
    "panel", "window" (steals Ctrl+Z from your editor, so use with care) or None."""
    existing = panel.findChild(UndoController)
    return existing if existing is not None else UndoController(panel, limit=limit, shortcuts=shortcuts)
