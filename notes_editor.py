"""Compatibility imports for earlier B2ran editor prototypes."""
from manas_notes.models import Note, Snapshot, Comment, TEMPLATES
from manas_notes.store import LocalStore, StoreError, ConflictError
from manas_notes.workspace import NotesWorkspace
from manas_notes.app import main
__all__ = ["Note", "Snapshot", "Comment", "TEMPLATES", "LocalStore", "StoreError", "ConflictError", "NotesWorkspace", "main"]
if __name__ == "__main__": raise SystemExit(main())
