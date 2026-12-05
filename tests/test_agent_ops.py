from manas_notes.store import LocalStore
from manas_notes.agent.ops import NoteOperations
from manas_notes.agent.dispatch import ToolDispatcher

def test_assistant_write_is_proposal_until_confirmed(tmp_path):
    store = LocalStore(tmp_path); note = store.create("Draft", "old")
    dispatcher = ToolDispatcher(NoteOperations(store))
    result = dispatcher.call("propose_note_update", {"note_id": note.id, "title": "New", "content": "new body"})
    assert result["ok"] and result["result"]["requires_confirmation"]
    assert store.get(note.id).content == "old"
    dispatcher.confirm(result["result"]["confirmation_token"])
    assert store.get(note.id).content == "new body"
