"""Crash-resistant per-note JSON store with optimistic revision checks and process locks."""
from __future__ import annotations
import json, os, tempfile, time
from pathlib import Path
from contextlib import contextmanager
from typing import Iterator
from .models import Note, now_iso

class StoreError(RuntimeError): pass
class ConflictError(StoreError): pass

@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0); handle.write(b"0"); handle.flush(); handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally: handle.close()

class LocalStore:
    def __init__(self, directory: str | Path | None = None):
        if directory is None:
            from PySide6.QtCore import QStandardPaths
            base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
            directory = base / "Manas Notes" / "pages"
        self.directory = Path(directory).expanduser()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.directory / ".store.lock"
        self._seen: dict[str, int] = {}

    def _path(self, note_id: str) -> Path:
        if not note_id.replace("_", "").isalnum(): raise StoreError("Invalid note id")
        return self.directory / f"{note_id}.json"

    def list_notes(self, include_trashed: bool = True) -> list[Note]:
        notes = []
        for path in self.directory.glob("note_*.json"):
            try:
                note = Note.from_dict(json.loads(path.read_text(encoding="utf-8")))
                self._seen[note.id] = note.revision
                if include_trashed or not note.trashed: notes.append(note)
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return sorted(notes, key=lambda n: (not n.pinned, n.trashed, n.archived, n.title.casefold()))

    def get(self, note_id: str) -> Note:
        path = self._path(note_id)
        try: note = Note.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except FileNotFoundError: raise StoreError(f"Note not found: {note_id}")
        except (ValueError, TypeError, KeyError) as exc: raise StoreError(f"Could not read note {note_id}: {exc}") from exc
        self._seen[note_id] = note.revision
        return note

    def save(self, note: Note, *, expected_revision: int | None = None) -> Note:
        note.normalize()
        path = self._path(note.id)
        with _file_lock(self.lock_path):
            disk_rev = -1
            if path.exists():
                try: disk_rev = int(json.loads(path.read_text(encoding="utf-8")).get("revision", 0))
                except (OSError, ValueError, TypeError): raise StoreError(f"Existing note is corrupt: {note.id}")
            expected = self._seen.get(note.id, note.revision) if expected_revision is None else expected_revision
            if disk_rev >= 0 and disk_rev != expected:
                raise ConflictError(f"Note changed on disk (expected revision {expected}, found {disk_rev}). Reload or save a copy.")
            note.revision = max(disk_rev, note.revision) + 1
            note.updated_at = now_iso()
            payload = json.dumps(note.to_dict(), ensure_ascii=False, indent=2)
            fd, temp_name = tempfile.mkstemp(prefix=f".{note.id}.", suffix=".tmp", dir=self.directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(payload); f.flush(); os.fsync(f.fileno())
                os.replace(temp_name, path)
                if os.name != "nt":
                    dfd = os.open(self.directory, os.O_RDONLY)
                    try: os.fsync(dfd)
                    finally: os.close(dfd)
            finally:
                try: os.unlink(temp_name)
                except FileNotFoundError: pass
            self._seen[note.id] = note.revision
        return note

    def delete(self, note_id: str) -> None:
        with _file_lock(self.lock_path):
            self._path(note_id).unlink(missing_ok=True)
            self._seen.pop(note_id, None)

    def create(self, title: str = "Untitled", content: str = "") -> Note:
        note = Note(title=title, content=content)
        return self.save(note, expected_revision=-1)

    def snapshot(self, note: Note, limit: int = 40) -> None:
        from .models import Snapshot, new_id
        if note.snapshots and note.snapshots[-1].content == note.content and note.snapshots[-1].title == note.title: return
        note.snapshots.append(Snapshot(new_id("ver"), note.title, note.content, now_iso()))
        note.snapshots = note.snapshots[-limit:]

    def export_backup(self, destination: str | Path) -> Path:
        import zipfile
        dest = Path(destination)
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in self.directory.glob("note_*.json"): zf.write(p, f"pages/{p.name}")
        return dest
