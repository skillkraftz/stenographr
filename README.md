# stenographr

Local speech-to-text for Linux: dictate into a clipboard or a Claude Code pane, keep notes, transcribe video clips. Nothing leaves the machine.

![A live session: Ready, Start, words appear, Stop, clean text, Copy](docs/img/live.gif)

Engines: NVIDIA Parakeet TDT 0.6B v2 (int8) through [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/) with Silero VAD;
the live preview uses the Nemotron streaming model. CPU or GPU.

## Install

```sh
uv tool install --editable .          # CPU only; `stenographr` lands on PATH
uv tool install --editable ".[gpu]"   # + CUDA 13 sherpa-onnx and NVIDIA libs (~1.6 GB of wheels, no sudo)
scripts/get-models.sh                 # VAD, Parakeet and the live-preview model into ~/.local/share/stenographr/models
```

`get-models.sh` is the only step that needs the network; it prints sizes, skips what exists and asks first (`DIR` = another
folder, `-y` = no question). Dictation needs `pw-record`, `ffmpeg` (libopus), `wl-copy`, `kitty` (for the shortcut) and `tmux` (Claude buttons).
The mic is a fixed PipeWire name, `scarlett-mic` ([docs/audio-setup.md](docs/audio-setup.md)).

## Quick start

```sh
stenographr live            # press Start (Enter), talk, Stop (s), Copy (y), paste anywhere
stenographr keybinding install   # Ctrl+` opens a popup that records at once
```

## live

A [Textual](https://textual.textualize.io/) screen. It shows each phrase as you speak (lowercase, no punctuation); when you stop it
re-transcribes the whole take for proper sentences. **Copy** puts the text on the clipboard (plus a trailing space), **Append** and **Send**
type it into the Claude Code pane of the tmux session. Only one instance records at a time; the model loads once per app.
**Ctrl+Q** while recording is Stop, then Close (the take is still cleaned and delivered, never dropped); while a session is being picked, stopped or cleaned the
screen says "Busy, finishing…" and closes when that step ends.
It adapts to the pane size (a tall narrow sidebar works):

![80x24 live screen, review step](docs/img/live-review-80x24.png)

| | Ready | Recording | Review |
|---|---|---|---|
| 85x12 | ![](docs/img/live-ready-85x12.png) | ![](docs/img/live-recording-85x12.png) | ![](docs/img/live-review-85x12.png) |
| 40x30 | ![](docs/img/live-ready-40x30.png) | ![](docs/img/live-recording-40x30.png) | ![](docs/img/live-review-40x30.png) |

**Append** types the text and a space, no Enter, so you can add several takes. **Send** types the text and presses Enter.
**Send is the only place stenographr ever presses Enter.**

| after Append (text waits in the input) | after Send (submitted) |
|---|---|
| ![](docs/img/pane-append.png) | ![](docs/img/pane-send.png) |

Every capture is a session block in the daily file with its audio (`<archive>/audio/*.opus`, never deleted). Details: [SPEC.md](SPEC.md).

## notes

`stenographr notes` (you can add `alias steno='stenographr notes'`) dictates in the terminal until Ctrl+C: each sentence is printed and appended at once to
`steno-YYYY-MM-DD.txt` (in a git repo: `<repo root>/steno/`, added to `.gitignore`) and to the daily file. Timestamps go only into those files. `notes` and `live` need a writable `$XDG_RUNTIME_DIR/stenographr`; if not, one line on stderr and exit 1.

![notes: terminal and the resulting file](docs/img/notes-session.png)

## recall

`stenographr recall [N]` lists the newest pieces of the day (sessions, clips) and copies the one you pick; `recall 2` copies piece 2.

![recall](docs/img/recall.png)

## clip

```sh
$ stenographr clip 20261109_083630.mp4
/home/me/videos/20261109_083630.mp4.txt
$ cat 20261109_083630.mp4.txt
# 20261109_083630 · recorded 2026-11-09 08:36 · 00:25:15
source: /home/me/videos/20261109_083630.mp4
engine: parakeet-tdt-0.6b-v2-int8 (gpu) · transcribed 2026-11-09 08:37

[00:00:00 → 00:00:03 | 08:36:30] Remind me to book the venue.
$ cat /data/transcripts/steno-2026-11-09.txt        # the daily manifest, one line per file
clip: 2026-11-09 08:37:05 · 20261109_083630 → clips/clip-2026-11-09-083630.txt
```

`--out DIR`, `--recorded-at "YYYY-MM-DD HH:MM"` and `--device cpu|gpu|auto` are optional. One transcript per video: if it exists the video is
refused with the `rm` to redo it (exit 1), nothing is overwritten. Transcripts always carry the video's extension (`a.mp4.txt`, `a.mov.txt`), so `a.mp4` and `a.mov` never collide and adding a sibling later changes nothing; older plain-named transcripts (`a.txt`) are still recognised as already done and never renamed. A video without audio gets `(no audio)`. The GPU is used only when it is free enough; otherwise CPU.

## srt

`stenographr srt FILE.txt` writes `FILE.srt` next to it (replacing an existing one; never automatic; it refuses an `.srt`, a file that is not UTF-8 text or a file without timed lines instead of writing an empty one).

## about

`stenographr about "garden plans"` answers "what did I say about that": memos that contain every word (stemmed, a few synonyms like car/vehicle), best first
(more mentions and more recent rank higher), each with its date and the sentences around the words. `--since 2026-11-01` skips older memos; `--clips ~/cuts` also cuts each
sentence into a wav. Needs `words --backfill` (or `--index`) first. Local only; the audio is never changed.

## words

`stenographr words AUDIO` writes the time of every word to `AUDIO-stem.words.json` next to the file. `words --index` collects them in `<archive>/words.sqlite`,
`words --find money` lists every time you said it (memo, seconds, context), and `words --find money --export ~/cuts` cuts each one into a wav
(padded 0.2 s before and 0.3 s after, 15 ms fades; `--pad-before`/`--pad-after` change it, `--raw` cuts on the exact word times, `--snap` also moves each edge to the quietest point within 100 ms). `words --backfill` does all your phone/live/notes memos. Local only; the audio is never changed; the json and sqlite files can be rebuilt.

## names

Names the model keeps mishearing go in a list, and every new transcript (phone, `live`, `notes`, `clip`) writes them right:

```sh
stenographr names add "Blue Finch" "blue pinch" "blue fringe"   # right spelling, then what was heard
stenographr names test "ask the blue pinch people"               # ask the Blue Finch people
stenographr names                                                # list; `names remove "blue fringe"` or a whole name
```

Only the variants you list are replaced (whole words, any case, space or hyphen alike, an added plural `s` kept: `dash beams` -> `dashbeams`). The list is `~/.config/stenographr/names.toml`, read again when it changes. Word times keep what was heard, and `about` finds a memo by either.

## keybinding

`stenographr keybinding install` adds the GNOME shortcut Ctrl+` = `stenographr live --toggle`; `remove` deletes only that entry.
It is global, so it takes Ctrl+` from apps that use it.

## Voice notes from your phone

Record with the mic in dashbeam. It hands the recording to `stenographr phone`, a small server on `127.0.0.1:3111`: the audio is kept as sent in `audio/`
(`-phone.webm` / `-phone.m4a`), transcribed like laptop dictation (mode `phone`), added to the day's file and, when asked for, delivered to the manager or a ticket.
Run it in a terminal (`stenographr phone`) or keep it running: `stenographr phone --install` (a systemd user service; `--remove` undoes it;
`loginctl enable-linger $USER` once starts it without a login). It has no page of its own. Requests that come through `tailscale serve` are refused
(set `allow_tailnet = true` under `[phone]` to allow them); uploads are refused when less than 5 GB is free (507) or more than 4 arrive at once (503). Word times
for `about` are made after each note, and the archive's new files are private (0600/0700).

```sh
stenographr phone list                  # today's notes (--days 7 for a week)
stenographr phone failed                # not transcribed or not delivered, any day, with why
stenographr phone retry 3f2a9c1d        # transcribe it again, or deliver it again
stenographr phone send 3f2a9c1d         # send its text to the manager
stenographr phone title 3f2a9c1d "Call the plumber"
```

The first few characters of an id are enough. A failed note keeps its audio, and its block in the daily file says `FAILED` until a retry replaces it. Every
finished note is also a text file, `<archive>/phone/YYYY-MM-DD/HH-MM-SS[-title].txt`. If dashbeam is down a delivery is tried 3 times over ~10 minutes,
then listed by `phone failed`. A note with no speech in it is not a failure.

## update

`stenographr update` fast-forwards the source checkout (only a clean `main`), reinstalls if `pyproject.toml` changed, and lists the running
`live` instances to restart. It never stops them.

## Config

(The names list, `names.toml`, sits next to it.)

`~/.config/stenographr/config.toml`, every key optional (an invalid file, unknown key or wrong value type is one line on stderr and exit 2, for every command):

```toml
[paths]
models  = "~/.local/share/stenographr/models"
archive = "/data/transcripts"
[engine]
name = "parakeet-tdt-0.6b-v2-int8"
[device]
device = "auto"            # `live` and `notes` default to cpu
[dictation]
mic = "scarlett-mic"
channel = 1
[phone]
port = 3111                # `stenographr phone`
# dashbeam_url = "http://127.0.0.1:3140"   # where notes are delivered (/api/memo)
max_mb = 200               # largest upload
# allow_tailnet = false    # true: also serve requests that came through `tailscale serve`
```

## More

[SPEC.md](SPEC.md) (behaviour and formats) · [docs/DECISIONS.md](docs/DECISIONS.md) (why) · [docs/audio-setup.md](docs/audio-setup.md) ·
`bash tests/run-tests.sh` (offline; `hyperbeam lab run --why "stenographr tests" -- bash tests/run-tests.sh`) ·
`docs/make-media.sh` regenerates `docs/img` in the lab.
