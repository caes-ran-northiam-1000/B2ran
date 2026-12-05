"""Tool schemas exposed to compatible providers."""
TOOLS = [
 {"type":"function","function":{"name":"search_notes","description":"Search the user's notes. Read-only.","parameters":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}}},
 {"type":"function","function":{"name":"read_note","description":"Read a note by ID. Read-only.","parameters":{"type":"object","properties":{"note_id":{"type":"string"}},"required":["note_id"]}}},
 {"type":"function","function":{"name":"propose_note_update","description":"Prepare a proposed note update. It does not write until the user confirms.","parameters":{"type":"object","properties":{"note_id":{"type":"string"},"title":{"type":"string"},"content":{"type":"string"}},"required":["note_id","title","content"]}}}
]
