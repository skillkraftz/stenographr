---
id: 2026-12-09-unreadable-phone-state
status: implemented
topic: phone
prs: []
---

# An unreadable phone note state re-queues its audio

## Decision
- State files are fsynced when written. A state file that cannot be read is renamed `<id>.json.bad`, and each phone audio file in `audio/` that no note points to becomes a new queued note `recovered-<audio name>`.
- The recorder pump of `notes`/`live` always puts the end marker on its queue, also when it raises.

## Why
After a power cut an empty state file made the note vanish from the page while its audio sat orphaned. A dead pump made the loop wait forever on Ctrl+C.

## Rejected
- Guessing the old note's id/title from a torn file: not reliable; the audio is what matters.
- A lock around dashbeam posts to stop a button press racing the automatic delivery: the Idempotency-Key and the "tap again to send again" ask already cover it.
