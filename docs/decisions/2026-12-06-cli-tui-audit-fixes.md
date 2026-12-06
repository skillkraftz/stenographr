---
id: 2026-12-06-cli-tui-audit-fixes
status: implemented
topic: cli
prs: []
---

# CLI/TUI audit: refuse instead of writing empty, say what is wrong

## Decision
- `srt` never replaces its own input and never writes an empty `.srt`: it exits 1 and says why.
- A broken config file (bad TOML, unknown key, wrong type) is one line and exit 2, for every command (a traceback means `live --toggle` fails silently).
- `live`: the log is wrapped again after a resize; a take whose recorder died is not reported as "No speech heard", and its text can still be copied (the loop goes on).
- Phone: a recovered recording keeps its title (stored with the chunks); a note's text file goes in the folder of the day it was saved, an existing file in the start-day folder is reused (nothing moved).
- No data format and no command name changed (chunk records in IndexedDB gained an optional `title`).

## Why
Each of these either lost data (`srt x.srt` emptied the file) or hid the cause (traceback, "No speech heard" after a dead mic).

## Rejected
- Restricting `srt` to `.txt`: SPEC says the parser does not depend on the extension.
- Moving existing note files to the saved-day folder: a migration for no gain.
