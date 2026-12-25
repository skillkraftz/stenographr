# Ideas

## Open
- Try the full-precision (non-int8) Parakeet for accuracy: the CPU has speed to spare (rtf ~0.06); audit finding 8.
- CPU run of the clean pass uses ~4.9 GB RAM (see decision 2026-11-09-cpu-ram-cost-deferred).

## Done
- Retire the phone page, dashbeam's mic replaced it (decision 2026-12-22-phone-page-retired).
- Misheard project names: the names list, `stenographr names` (decision 2026-12-22-names-list).
- "What did I say about X": `stenographr about` (decision 2026-12-09-about).
- `stenographr --version` (PR #18, decision 2026-11-12-version-flag).
- `srt` on an existing `.srt` replaces it atomically (was `-2`/`-3`).
