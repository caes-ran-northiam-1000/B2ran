from pathlib import Path
import json, zipfile
import pytest
from manas_notes.models import Note
from manas_notes.store import LocalStore, ConflictError
from manas_notes.body import plain_text, headings, tasks, wiki_targets, word_count
from manas_notes.search import search_notes
from manas_notes.links import backlinks, outgoing
from manas_notes.export import export_note, import_bundle


def test_store_round_trip_and_revision(tmp_path):
    store = LocalStore(tmp_path)
    note = store.create("First", "# Hello\n\nBody")
    loaded = store.get(note.id)
    assert loaded.title == "First" and loaded.revision == 1
    loaded.content += "!"
    store.save(loaded)
    assert store.get(note.id).content.endswith("!")


def test_conflict_detected_between_instances(tmp_path):
    a, b = LocalStore(tmp_path), LocalStore(tmp_path)
    note = a.create("Conflict", "one")
    left, right = a.get(note.id), b.get(note.id)
    left.content = "left"; a.save(left)
    right.content = "right"
    with pytest.raises(ConflictError): b.save(right)


def test_queries_and_wiki_links(tmp_path):
    a = Note(title="Alpha", content="# Heading\n- [x] done\nSee [[Beta]]", tags=["work"])
    b = Note(title="Beta", content="A useful note")
    assert plain_text(a.content).startswith("Heading")
    assert headings(a.content) == [(1, "Heading")]
    assert tasks(a.content) == [(True, "done")]
    assert wiki_targets(a.content) == ["Beta"]
    assert outgoing(a, [a,b]) == [b]
    assert backlinks(b, [a,b]) == [a]
    assert search_notes([a,b], "tag:work title:alpha") == [a]
    assert word_count("one two three") == 3


def test_bundle_export_import(tmp_path):
    note = Note(title="Bundle", content="# safe")
    path = export_note(note, tmp_path / "note.zip")
    imported = import_bundle(path)
    assert len(imported) == 1 and imported[0].title == "Bundle"
    assert imported[0].id != note.id


def test_backup_contains_independent_note_files(tmp_path):
    store = LocalStore(tmp_path / "pages"); store.create("A", "a"); store.create("B", "b")
    path = store.export_backup(tmp_path / "backup.zip")
    with zipfile.ZipFile(path) as z: assert len([n for n in z.namelist() if n.endswith(".json")]) == 2
