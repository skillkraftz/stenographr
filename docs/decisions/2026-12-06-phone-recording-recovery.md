---
id: 2026-12-06-phone-recording-recovery
status: superseded
collapsed_into: 2026-12-22-phone-page-retired
topic: phone
prs: []
---

# Phone: a recording survives a reload; a note belongs to the day it was saved

## Decision
- While recording, every 1 s chunk is also stored in IndexedDB (`chunks`). On the next load a leftover recording is shown as "Interrupted recording" with Discard / Upload; it is never uploaded without a tap.
- A note's day is the day it was saved (`saved` in its JSON; notes without it: start + seconds). No migration: old files are read as they are.
- A note JSON without a valid `status` is `done` if it has text, else `queued`, and the log says so.

## Why
A phone call or app switch kills the page; losing a long recording is the worst failure of the page. A note finished at 00:03 under Yesterday made Today look empty.

## Rejected
- Uploading a leftover recording automatically: it may be a recording the user abandoned.
- Rewriting the note files to add `saved`: a migration that can lose data for no gain.
