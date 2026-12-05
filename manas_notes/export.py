"""Import/export helpers. ZIP imports reject traversal and oversized entries."""
from __future__ import annotations
import html, json, re, zipfile
from pathlib import Path, PurePosixPath
from .models import Note, new_id

MAX_IMPORT_BYTES = 50 * 1024 * 1024

def markdown_to_html(md: str, title: str = "") -> str:
    try:
        from markdown_it import MarkdownIt
        body = MarkdownIt("commonmark", {"html": False, "linkify": True}).render(md or "")
    except ImportError:
        # Conservative fallback: escape source; preserve paragraphs and line breaks.
        chunks = [f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in (md or "").split("\n\n") if p.strip()]
        body = "\n".join(chunks)
    return "<!doctype html><html><head><meta charset='utf-8'><title>" + html.escape(title) + "</title><style>body{max-width:850px;margin:3rem auto;padding:0 1.5rem;font:16px/1.65 system-ui;color:#222}pre{overflow:auto;background:#f4f4f4;padding:1rem}blockquote{border-left:3px solid #aaa;padding-left:1rem;color:#555}img{max-width:100%}</style></head><body>" + body + "</body></html>"

def export_note(note: Note, path: str | Path) -> Path:
    path = Path(path); suffix = path.suffix.lower()
    if suffix in {".md", ".markdown"}:
        path.write_text(f"# {note.title}\n\n{note.content}", encoding="utf-8")
    elif suffix in {".html", ".htm"}:
        path.write_text(markdown_to_html(note.content, note.title), encoding="utf-8")
    elif suffix == ".json":
        path.write_text(json.dumps(note.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    elif suffix == ".zip":
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps({"format": "manas-notes-bundle", "version": 1}))
            zf.writestr(f"notes/{note.id}.json", json.dumps(note.to_dict(), ensure_ascii=False, indent=2))
    else: raise ValueError("Supported exports: .md, .html, .json, .zip")
    return path

def import_files(paths: list[str | Path]) -> list[Note]:
    notes = []
    for item in paths:
        p = Path(item)
        if p.suffix.lower() in {".md", ".markdown", ".txt"}:
            content = p.read_text(encoding="utf-8-sig")
            title = p.stem
            match = re.match(r"^#\s+(.+?)\s*\n", content)
            if match: title, content = match.group(1), content[match.end():]
            notes.append(Note(title=title, content=content))
        elif p.suffix.lower() == ".json": notes.append(Note.from_dict(json.loads(p.read_text(encoding="utf-8"))))
        elif p.suffix.lower() == ".zip": notes.extend(import_bundle(p))
        else: raise ValueError(f"Unsupported import file: {p.name}")
    return notes

def import_bundle(path: str | Path) -> list[Note]:
    notes = []
    with zipfile.ZipFile(path) as zf:
        total = sum(i.file_size for i in zf.infolist())
        if total > MAX_IMPORT_BYTES: raise ValueError("Bundle exceeds the 50 MB import limit")
        for info in zf.infolist():
            member = PurePosixPath(info.filename)
            if member.is_absolute() or ".." in member.parts: raise ValueError("Unsafe path in bundle")
            if not info.filename.startswith("notes/") or not info.filename.endswith(".json"): continue
            raw = json.loads(zf.read(info).decode("utf-8"))
            note = Note.from_dict(raw); note.id = new_id(); note.revision = 0
            notes.append(note)
    return notes
