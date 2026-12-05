# Manas Notes

Manas Notes is a local-first desktop notes and knowledge workspace. It stores each note as an independently versioned JSON document, supports Markdown editing, search, tags, backlinks, trash, snapshots, comments, import/export, and an optional OpenAI-compatible assistant.

## Install

Python 3.10+ is required.

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows: .venv\\Scripts\\activate
python -m pip install -e .
manas-notes
```

Or run `python -m manas_notes.app` from this directory. PySide6 is the only required runtime dependency. Optional: `pip install -e '.[keyring]'` to store provider keys in the operating-system keychain.

## Data and safety

Notes live in the operating-system application data directory under `Manas Notes/pages/`; the exact path is shown in Settings. Each note is a separate JSON file. Writes use a unique temporary file, `fsync`, and atomic replacement. A process lock and revision check prevent cooperating app instances from silently overwriting one another. Back up the data directory periodically.

AI is off until configured. The built-in assistant uses an OpenAI-compatible Chat Completions endpoint. It receives the active note and relevant search excerpts as context; it does not directly modify notes. Treat all content sent to a remote provider as shared with that provider. API keys are never stored in note files or ordinary settings; with `keyring` installed they are stored in the OS keychain, otherwise only in memory for the current session.

## Features

- Markdown-first editor with autosave, per-note undo while open, word count, and preview/export.
- Create, duplicate, pin, archive, restore, trash, permanently delete, and search notes.
- Tags, templates, wiki links (`[[A note]]`), backlinks, and structured search filters (`tag:`, `title:`, `body:`).
- Version snapshots and comments.
- Markdown, HTML, and ZIP bundle import/export; safe archive path validation.
- Light/dark/system appearance, adjustable font, and keyboard shortcuts.
- Optional assistant with scoped note tools and explicit confirmation before writes.

## Tests

```bash
python -m pytest -q
```

The core tests do not require a GUI display. GUI launch and manual interaction still need to be checked on the target operating system.

## Current implementation notes

The editor is Markdown-first rather than a rich-text block editor. PDF export, media embedding/management, cross-device sync, provider-specific Anthropic/Google adapters, and direct model-driven tool execution are not included in this assembled release. The `agent/` package contains a constrained proposal/confirmation backend, but the visible assistant currently uses contextual chat without autonomous tool execution.
