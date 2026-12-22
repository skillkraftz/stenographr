---
id: 2026-12-04-phone-send-to-manager
status: superseded
collapsed_into: 2026-12-22-phone-page-retired
topic: phone
prs: []
---
# Phone page: "Send to manager" button

- **Decision:** each finished note on the phone page has a Send to manager button with a manager/task/idea choice. The browser posts to stenographr (`POST /api/notes/<id>/send`), and stenographr's server posts the clean text (title in front) to dashbeam's `/api/memo` (`[phone] dashbeam_url`, default `http://127.0.0.1:3140`, 5 s). A successful send is stored as `sent` in the note's `<id>.json`; a second press asks first.
- **Why:** server to server needs no CORS and keeps the only network use at one configured loopback URL; the phone only ever talks to stenographr. Storing `sent` in the note state makes the button right after a reload or on another device.
- **Rejected:** the browser calling dashbeam directly (CORS, dashbeam is not on the tailnet); marking the note sent before dashbeam answered (a failed send must change nothing); a queue/retry for an unreachable dashbeam (the user sees the failure and presses again).
