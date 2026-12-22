---
id: 2026-12-05-phone-demo-mode
status: superseded
collapsed_into: 2026-12-22-phone-page-retired
topic: phone
prs: []
---
# Phone page: demo mode and `?state=` for screenshots

- **Decision:** `stenographr phone --demo` serves the page with made-up notes from a temp archive (no config, engine, worker or dashbeam); `/?state=NAME` shows the browser-only states (recording, errors, pending uploads, send states). `hyperbeam shots stenographr --demo` shoots them all.
- **Why:** the page is the only URL-served surface; screenshots of the live app carry real notes and cannot go in PRs.
- **Rejected:** a fake data folder run through the real server (needs the engine and worker, writes files); separate static HTML per state (drifts from the page).
