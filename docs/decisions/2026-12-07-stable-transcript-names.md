---
id: 2026-12-07-stable-transcript-names
status: implemented
topic: clip
prs: []
---

# Transcript names always carry the media extension

## Decision
- New transcripts are named `<stem>.<ext>.txt` (`a.mp4.txt`, `other/DATE-a.mp4.txt`, `clips/clip-...<suffix>.mp4.txt`), whether or not a same-stem sibling exists. The manifest uses the full name (`a.mp4`).
- "Already transcribed" looks for the new name and the old plain name (`a.txt`). Old archives are never renamed or re-transcribed.

## Why
The name used to depend on neighbouring files: after `a.mp4` was transcribed, adding `a.mov` made a re-run of `clip a.mp4` look for `a.mp4.txt`, miss `a.txt`, and write a second transcript.

## Rejected
- Keeping the plain name for lone files: the name stays dependent on the folder's contents.
- Renaming old transcripts: touches archives for no gain.
