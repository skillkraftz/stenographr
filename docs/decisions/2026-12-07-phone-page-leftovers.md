---
id: 2026-12-07-phone-page-leftovers
status: superseded
collapsed_into: 2026-12-22-phone-page-retired
topic: phone
prs: []
---

# Phone page: title edit, stuck notes, auto-upload of recovered recordings

## Decision
- A saved note's title can be changed (`POST /api/notes/<id>/title`): the state file and the note's text file change under the store lock; the text file is renamed to match (its name carries the title). The daily file's block is not rewritten.
- A note `working` for more than max(5 min, 1.5 x its length) is shown as "Still working…" with Transcribe again; the server accepts the retry for such a note. Each retry raises the note's `attempt`; an older attempt that finishes later is dropped (no daily block, no state change, one log line), so a slow first run cannot duplicate the block.
- An interrupted recording is uploaded by itself when the browser is online; the manual Upload/Discard row stays for offline.
- A poll answer that started before an accepted Transcribe again, and still says failed or stuck, is ignored.
- Notes over 200 characters collapse to about 6 lines with Show all.

## Why
Typos in titles, a dead worker and a lost recording all needed the user to notice and act; each now fixes itself or says what to tap.

## Rejected
- Rewriting the daily block's title: the daily file is the append-only record; only the note's own file follows the title.
- A fixed time threshold in the page (the server sends `stuck`): the page's clock can differ from the server's.
