---
id: 2026-12-22-phone-page-retired
status: implemented
topic: phone
prs: []
supersedes: [2026-12-04-phone-send-to-manager, 2026-12-05-phone-demo-mode, 2026-12-06-phone-recording-recovery, 2026-12-07-phone-page-leftovers]
---

# The phone page is retired; `phone` is the engine behind dashbeam's mic

## Decision
- Removed: the page, its manifest and icons, `--demo`, `--tailscale` and the page's script test. `GET /` answers one line.
- Kept: the service and its API (`GET`/`POST /api/notes`, `/api/notes/<id>/send|title|retry`, `/version`).
- What only the page could do is in the CLI: `phone list`, `failed`, `retry ID`, `send ID`, `title ID TEXT`. `retry` also delivers again a note that was not delivered.
- `retry`, `send` and `title` go through the running service; `list` and `failed` only read the state files.
- Server rules of the replaced decisions stay: a note belongs to the day it was saved, a state without a status does not stop the server, a title change renames the note's file and leaves the daily block, a stuck note can be retried and a late older attempt is dropped.

## Why
dashbeam's mic records now, keeps its own safety copy and shows the latest notes. A second recording page was one more thing to keep working.

## Rejected
- Keeping a small read-only page: nothing would open it.
- The CLI editing the state files itself: two writers, and the service's worker would not notice a new job.
- Removing the `send` and `title` routes: the CLI uses them.
