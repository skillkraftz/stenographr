---
id: 2026-12-25-audit-fixes
status: implemented
topic: phone
prs: []
---

# Audit fixes: tailnet refused, limits, private files, names, word times

## Decision
- The phone API refuses requests that came through `tailscale serve` (proxy headers or a `*.ts.net` Host) unless `[phone] allow_tailnet = true`. dashbeam's relay is a direct call to 127.0.0.1 and is unaffected.
- Uploads: 507 below 5 GB free, at most 4 at once (503 + Retry-After).
- umask 077 in every command but `update`: new archive files 0600, folders 0700.
- Names may carry a plural `s`; `stenographr`, `Skillkraftz`, `Tailscale` are in the list.
- Word times are made (and indexed) after each phone note; no-speech notes are `skipped`, not failed.
- A manual send uses `<id>:<tag>:<n>` as the Idempotency-Key; `_recover_orphans` runs at every start.

## Why
Voice memos are private and the API has no auth; nothing on the tailnet should read or inject them. The rest are small reliability gaps found in the read-only audit.

## Rejected
- A shared-secret header: the page is gone and dashbeam is local, so refusing the proxy is simpler.
- Rewriting old transcripts for names: `about` already searches by variants.
