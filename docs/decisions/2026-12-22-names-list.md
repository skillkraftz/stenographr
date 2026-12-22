---
id: 2026-12-22-names-list
status: implemented
topic: transcripts
prs: []
supersedes: [2026-11-09-no-corrections-file]
---

# A list of names that are always written right

## Decision
- `names.toml` next to the config file: right spelling = list of heard variants. Whole-word, case-blind replacement of those variants only, after transcription, in every final text.
- Word times (`.words.json`, `words.sqlite`) keep what was heard; `about` applies the list when it searches.
- Read again when the file changes; a broken file is ignored and logged once.

## Why
In voice notes, project names came out wrong far more often than right. An AI reading a note can often guess, a search cannot.

## Rejected
- Fuzzy or phonetic matching: a wrong replacement is worse than a wrong spelling.
- Telling the engine the words (hotwords): needs another decoding setup and still would not be certain.
- Correcting the word times too: the clips are cut from them and they should say what is on the audio.
