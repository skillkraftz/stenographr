# stenographr: transcript backup and archive spec

Read this before changing behaviour; update it when behaviour changes. It describes what the code does now;
the reasons for design choices are in `docs/decisions/`, the history is in git.

## Purpose
The goal of the whole project: `/data/transcripts` must let me put everything back together: what was said,
when, where it went, and the audio it came from. The daily file `steno-YYYY-MM-DD.txt` is the single manifest.

Every transcription stenographr makes (from clips, notes or live sessions) is also copied to one known
location. That way I can see everything I dictated on a given day and copy text back out if
delivery fails. The archive is a backup: readable, copy-pasteable, no JSON in anything I read.
All transcripts and daily files are plain `.txt`, not `.md` (they are plain text, and `.md` opens in
Obsidian).

## Layout
```
/data/transcripts/                    archive root (configurable in ~/.config/stenographr/config.toml)
  steno-2026-11-09.txt                daily file, one per day, appended to (clip lines and dictation sessions; only a phone note's FAILED block is ever replaced)
  steno.log                           error and event log, plain text
  clips/
    clip-2026-11-08-063820.mp4.txt    archive copy of a phone (Samsung-named) video's transcript
    clip-2025-11-27-155055_001.mp4.txt the Samsung suffix is kept
  other/
    2026-11-08-some-talk.mp4.txt      any other video: <recording date>-<stem>.<ext>
  audio/                              the audio of every dictation session
    2026-11-09-112850-notes.opus      <session start>-<mode>.opus, mono 48 kHz Opus 96 kbps
    2026-11-10-200600-live.opus
    2026-11-18-101530-phone.webm      a phone note, as the phone sent it (.webm Android, .m4a iPhone)
    2026-11-18-101530-phone.words.json  `words`: word times of that memo (derived, can be rebuilt)
  words.sqlite                        `words --index`: the search index over the .words.json files (derived, can be rebuilt)
  phone/                              `phone` only: one <note id>.json per note (status, text) and a YYYY-MM-DD/ folder per day with each note as .txt, see section 7
```
- Files sit loose in the folder. The only subfolders are `clips/`, `other/`, `audio/` and (only if `phone` is used) `phone/`, all flat (`phone/` also holds the per-day folders of note text files).
- Audio files are never deleted or overwritten by stenographr (a name collision gets `-2`).
- One transcript per source file: if either its `<stem>.<ext>.txt` next to the video or its archive copy
  already exists (or the old plain `<stem>.txt` / archive name from before names carried the extension), `clip` refuses that video, prints the `rm` command to redo it and exits 1. Nothing
  is ever overwritten and no `-2` is added. The daily file is only appended to (the one exception: a phone note's FAILED block is replaced by Transcribe again). (`srt` replaces
  its own `.srt`, see section 1.)

## 1. Clip transcripts
- Written next to the video: `<out>/<stem>.<ext>.txt` (e.g. `a.mp4.txt`; for phone-dock, `/data/footage/clips/<date>/<stem>.mp4.txt`,
  beside `<stem>.mp4`).
- A copy goes to the archive:
  - Samsung name (`YYYYMMDD_HHMMSS` then anything):
    `clips/clip-YYYY-MM-DD-HHMMSS<suffix>.<ext>.txt`, where `<suffix>` is whatever follows the timestamp in the
    stem, as is (`20251127_155055_001.mp4` -> `clip-2025-11-27-155055_001.mp4.txt`).
  - Anything else: `other/YYYY-MM-DD-<stem>.<ext>.txt`. The date is the recording start.
  - The video's extension (lowercased) is always part of the name, in the archive copy and the `--out` copy alike (`other/YYYY-MM-DD-a.mov.txt`, `clips/clip-2025-11-27-155055.mp4.txt`, `a.mov.txt`), whether or not a same-stem sibling exists, so `a.mp4` and `a.mov` never collide and a sibling added later changes nothing.
  - Old archives keep working: the "already transcribed" check looks for both the new name and the old plain one (`a.txt`, `other/DATE-a.txt`, `clips/clip-...txt`). Old transcripts are never renamed or re-made.
  - `notes` and `live` need a writable runtime folder (`$XDG_RUNTIME_DIR/stenographr`); if not, one line on stderr, exit 1, nothing recorded.
  The recording start is the Samsung file name, else `--recorded-at`, else the file's mtime.
- A video with no audio stream gets a normal transcript whose body is `(no audio)`, so callers never
  retry it. One with audio but no speech gets the header and no lines.
- Transcription runs on the original video from the phone backup, not the converted clip. It happens
  as part of phone-dock's clips menu: the selected originals are transcribed first, then encoded
  (switch: `TRANSCRIBE=1` in phone-dock's config). A failed transcript never blocks the clip. Timestamps from the original match the clip within 2 ms, so the times line up.
- The model is loaded once per device per run, however many videos are given.
- Format:
  ```
  # 20261108_063820 · recorded 2026-11-08 06:38 · 00:25:15
  source: /data/phone/videos/2026/11/20261108_063820.mp4
  engine: parakeet-tdt-0.6b-v2-int8 (cpu) · transcribed 2026-11-08 10:27

  [00:00:08 → 00:00:10 | 06:38:28] Sunday, November 8th.
  [00:00:30 → 00:00:34 | 06:38:50] I have my pills by my bedside for the morning.
  ```
  In each line, the first two times are positions in the video; the third is the time of day it
  was said. Times are whole seconds.
- `.srt` (for Kdenlive subtitle import) is NOT written automatically. `stenographr srt FILE.txt`
  generates `FILE.srt` next to it (the parser does not depend on the extension), prints its path, and replaces an
  existing `.srt` atomically (temp file in the same folder, then rename). It refuses (exit 1, nothing written) a FILE that is itself an `.srt`, a file with no timed lines (e.g. a `(no audio)` placeholder) and a file that is not UTF-8 text.
- In the daily file, a clip gets a single pointer line, not its full text (see section 2).

## 2. Daily file: `steno-YYYY-MM-DD.txt`
A catch-all for everything stenographr did that day. The date is today, when the transcription ran
(not the recording date). Append only, except that Transcribe again on a phone note replaces that note's FAILED block.

Clip and other pointer lines, one per file handled by `stenographr clip`:
```
clip: 2026-11-09 08:37:05 · 20261109_083630 → clips/clip-2026-11-09-083630.txt
other: 2026-11-09 09:10:00 · some-talk → other/2026-11-08-some-talk.txt
clip: 2026-11-09 08:40:00 · 20261109_090000 · FAILED: see steno.log
clip: 2026-11-09 08:41:00 · 20261109_083630 · refused: already transcribed
```
The word before the time is `clip` for Samsung-named videos and `other` for the rest. The time is
when the line was written. The name is the source's full name with extension (`a.mov`). If writing the manifest itself fails, that is logged to `steno.log`
and the run carries on (the transcript still counts).

Dictation sessions, written by
`notes` and `live`:
```
start: 2026-11-10 20:05:00 · notes · <repo>/steno/steno-2026-11-10.txt · audio/2026-11-10-200500-notes.opus
[20:05:02] <sentence>
end: 2026-11-10 20:12:30 · 7m30s · ok
start: 2026-11-10 20:06:00 · live · unknown · audio/2026-11-10-200600-live.opus
[20:06:01] <live phrase>
[20:06:05] <live phrase>
clean:
[20:06:01] <clean sentence or paragraph>
end: 2026-11-10 20:07:30 · 1m30s · ok · copied
```
- **`live` blocks:** the live phrases are appended as they are recognised (so a crash
  keeps everything said); `clean:` and the clean lines are appended when the session has been
  re-transcribed in one pass (the label and all its lines in one write, so a failure leaves no half block); the end line carries what was done with the clean text: `ok · copied`,
  `ok · appended to claude <session>`, `ok · sent to claude <session>`, `ok · new take`, `ok · closed`, `ok · not copied (window closed)` (the window
  went away), or `FAILED: ...`
  (`clipboard failed`, `send to claude failed`, `clean pass failed`). If the clean pass failed but a choice was
  made, the live text is what was delivered and the end line says so. A session killed hard has the start line,
  the live lines and the audio pointer and no end line.
- **Audio pointer:** the last part of the start line is the session's audio file, relative to
  the archive root. If the audio could not be kept it reads `audio: none` and the end line says
  `ok (audio FAILED, see steno.log)`; the session itself still runs and delivers. A session that never got
  going (e.g. mic not found) has no audio part. Older files (no audio part) are still read by recall.
- **Where:** for notes it is the notes file's full path (not just the folder); for live
  it is always `unknown`.
- **Audio time zero = text time zero:** the audio file starts at the first sample from the recorder, and the
  text timestamps are the recording start + each sentence's offset counted from that same sample, so
  `[HH:MM:SS] - start line time` is the position in the audio (to within the whole-second resolution of the
  stamps; verified against the real model).
- **Sentence lines carry a time of day:** `[HH:MM:SS]` = the recording start + the
  sentence's offset into the audio (when it started being said, not when it was transcribed). This is in
  the daily file and in the notes file, for both notes and live sessions. start/end lines and clip lines
  have none. Timestamps are only in these kept records: never in the terminal output of `notes`, the
  live screen, the clipboard, the text sent to Claude, or recall's output.
- The start line records when, which mode (`notes` or `live`) and where the text went: the notes file for
  notes, `unknown` for live (it goes to the clipboard or a Claude pane).
- **One write per line:** every line added to a daily/notes file (session lines and `clip`
  pointer lines) is one `write()` on an append-only file, so lines of different writers never mix inside a line.
  Whole lines from `clip` can still land inside an open session block; `recall` skips pointer lines there and
  the block keeps its text and its end line.
- **Audio is written by the recorder thread:** the thread that reads `pw-record` is the
  only writer of the Opus encoder, so everything recorded reaches the `.opus` even when the model fails to load
  or transcription breaks (the block still has its start line with the audio pointer, a
  `FAILED: engine failed|transcription error, see steno.log` end line, and the reason in steno.log).
- **Device:** `live` and `notes` use the CPU by default (the GPU gives ~70 ms per phrase and
  nothing for the clean pass, and holds ~670 MiB). `[device] device = "gpu"` in the config (or `--device gpu|auto`)
  overrides; `auto` in the config counts as the default (CPU) for them. The device is decided once per app/run and
  reused by every capture and clean pass. `clip` is unchanged: auto, decided before each file.
- **clip writes both transcripts or neither:** if the archive copy cannot be written, the
  sibling `.txt` is removed again, steno.log says why, the source counts as failed (`FAILED: see steno.log` line
  in the daily file, no pointer; exit 1) and the other sources carry on. The pointer line is written only after
  both files exist.
- The end line records when it ended, how long the recording was (`42s`, `7m30s`, `1h02m05s`) and the
  result: `ok`, `ok (no speech)`, or `FAILED: <short reason>, see steno.log` (mic not found,
  clipboard failed, recorder exited, transcription error). A failure shows here first, with the
  details in `steno.log`.
- A session is everything from starting dictation to stopping it, not one block per phrase. Both modes
  append each sentence as it is spoken, so a crash leaves a block with no end line; recall still sees it (its text is the lines after its start).
  A session that never got going (e.g. mic missing) leaves a start/end pair with no text.

## 3. Error log: `steno.log`
- Plain text, one line per event: time, level, session or file, message. A single log; there is no
  separate `steno.err`. Neither are there per-capture `.err` files: what `pw-record` prints on
  stderr is read into steno.log (WARN, "pw-record said: ...") and ffmpeg's goes into the "audio not saved" error.
  Cascade rule: if something is not in the daily file, steno.log says why.
- It records starts and finishes, the device chosen and why, and every error with enough detail
  to understand what happened. Purpose: if I dictate and nothing shows up, this file says why.

## 4. recall
`stenographr recall [N]` (aliasable to `recall`). Read-only on every file. It works on the pieces of ONE
daily file: today's, or if that has no pieces, the most recent daily file that does.
- A **piece** is one session block (start..end, or start..end of file / next piece when the end line is
  missing) or one clip/other line. A session with no text (e.g. mic not found) is not a piece.
- Pieces are numbered newest first. The header names the file and the total: `steno-2026-11-09.txt: 23 pieces`.
  The list shows the newest 10, one line each: `N. [HH:MM] <mode> · <first ~60 characters>...` (the `...` only
  when cut). For a clip/other line the mode is `clip`/`other`, then the source name, then the start of that
  transcript's text (a line with no transcript, e.g. FAILED, shows what the line says).
  ```
  steno-2026-11-09.txt: 23 pieces
  1. [11:51] notes · Alright, it's Sunday, November eighth. Uh 740 to go to the b...
  2. [11:50] clip · 20261109_083630 · This is a test. This is a test. We are testing
  Which do you need to copy? (a = list all)
  ```
- At the prompt: a number from 1 to the total copies that piece; `a` lists all pieces with the same
  numbering and asks again; Enter or `q` exits without copying.
- **`live` pieces:** the piece's text is its clean block when there is one, else its live
  lines (so a crashed or clean-less session still shows). Old files, with no `clean:` lines or audio pointers,
  parse as before.
- What is copied is text only, never timestamps: a session's sentences joined with spaces; for a clip/other
  piece, the spoken text of that transcript file (no header, no time prefixes). If the transcript file is
  missing, it says so and copies nothing. `recalled:` and the full text are printed after copying.
- `recall N` copies piece N of that file without listing.

## 5. Dictation modes
- **Clip:** section 1.
- **Live screen**, `stenographr live`. Textual. Code: `live_state.py` (the phases `Phase` and the allowed moves between them), `live_flow.py` (the only code that moves the state; capture, clean pass, delivery), `live_popup.py` (Ctrl+` toggle and popup launch), `live_ui.py` (only draws and forwards keys and buttons), `live.py` (the capture session and `run`). An illegal phase move raises only with `STENO_STRICT=1` (tests); otherwise it is logged and ignored. It never types, except the Append and Send buttons (into the Claude pane). Banner "Live preview · final text is cleaned up when you stop".
  A capture records `scarlett-mic` exactly like notes (48 kHz, channel 1, audio to
  `<archive>/audio/YYYY-MM-DD-HHMMSS-live.opus`), shows each phrase as it is recognised and appends it,
  timestamped, to the daily file as it goes. Mode `live`, target `unknown`. Several instances can be open at once
  (one per tmux pane is expected); there are two kinds.
  - **Popup** (`stenographr live --popup`; opened by Ctrl+`): a kitty window, 80x25. Starts recording at once. Stop
    (`s` or the button) -> "Cleaning up…" -> the clean text with **Copy (y)**, **Claude append (a)**, **Claude send (e)**,
    **Close (q / Esc)**. Any choice writes the clean block and end line, then exits (the window closes).
  - **Loop** (`stenographr live` started any other way, in a terminal or tmux pane; driven only by clicking, the
    hotkey never touches it): opens on **Ready** (buttons **Start** (Enter or `r`) and **Close** (`q`); the
    microphone is not open, so GNOME's mic icon is off). Start -> recording -> Stop -> cleaning up -> the clean text
    with **Copy (y)** (wl-copy, back to Ready), **Claude append (a)** and **Claude send (e)** (back to Ready), **New (r)**
    (delivers nothing, back to Ready), **Close (q / Esc)** (delivers nothing, quits). The Ready screen shows the
    last action and its time ("Last: sent to claude alpha · 22:14"). Every capture is its own session block with
    its own audio file.
  - **The model is loaded once** per app, in the background at start, and kept for the app's lifetime (`Engines`,
    locked so a capture and the preload never build it twice). A capture started before it has loaded still keeps
    all its audio (the recorder runs first and is queued). GPU memory is freed when the app quits. On the GPU
    each open instance holds about 670 MiB (model + CUDA context + the arena after a clean pass). The existing free-VRAM check (1000 +
    500 MiB) sends an instance that starts without room to the CPU.
  - **One recording at a time.** Every instance registers `<runtime state dir>/live/<pid>.json` = {pid, kind
    (popup|loop), where (the tmux session of its pane, `terminal`, or `popup`), recording}; entries whose process
    is gone are ignored and removed. Before any instance starts recording (a popup opening, or Start in a loop) it
    looks for another instance that is recording. If there is one it shows "Recording in <where>. Stop it and
    record here?" with **Stop it and record here** (`y`) and **Cancel** (`n` / Esc). Stop it sends SIGUSR1 to the
    other instance (it stops, shows its own clean text and buttons, and stays open: it is never closed or killed),
    waits until it has let go of the microphone, then records here. Cancel: a popup closes, a loop goes back to Ready.
  - **Ctrl+` (`stenographr live --toggle`) only ever looks at popups.** A popup is recording -> it is stopped
    (SIGUSR1). A popup exists in any other state (notice, cleaning, buttons) -> it is raised and focused (`wmctrl -x -a stenographr-live`). No popup (and none was
    launched in the last 10 s) -> kitty opens a window, 80x25, titled "stenographr live" (`-o initial_window_width=80c
    -o initial_window_height=25c -o remember_window_size=no -o linux_display_server=x11`: the popup only runs under XWayland), running
    `stenographr live --popup`, and a detached `wmctrl -x -r stenographr-live -b add,above` (retried for ~10 s until the window
    exists) keeps it on top. Loop instances, ready or recording, are never signalled. Needs `wmctrl`. The window is found by its class (`--class stenographr-live`, `wmctrl -x`), not its title: titles match by substring, so a browser tab named like the popup could be hit.
  - After "Cleaning up…": the session's 16 kHz audio is kept in memory while recording (the same samples the audio file
    got) and decoded once at the end by `engine.transcribe_long` (the **clean pass**): Silero VAD with 0.3 s pauses and a
    30 s cap, neighbouring segments merged into chunks of up to ~30 s and cut only at the longest pauses, each chunk
    decoded in one go. That keeps sentences whole (the live stream cuts at every 0.6 s pause and loses context: "is
    Only Acceptable to use. when the work will grow." becomes one sentence). About 0.03 x realtime on CPU or GPU; a 30 s
    chunk needs ~1.2 GB of VRAM at most, and the GPU->CPU fallback applies as everywhere. If a Copy, Append or Send fails
    the screen returns to Review (error in the status line, all buttons, the Ctrl+` popup too), the take stays and no end
    line is written yet: retry or use another button; the end line comes with the eventual choice (or the window closing).
    While recording or cleaning the status line says q/Esc are disabled. **Ctrl+Q** while recording is Stop then Close (the take is cleaned and delivered, never dropped). While picking a session, stopping or cleaning does not quit at once: the status says "Busy, finishing…", and when the phase ends it does what Close does (clipboard included; picking cancelled: Close; a session picked: that delivery, then it exits; a failed delivery: stays at Review and the Ctrl+Q is forgotten; an error: just exits). At the button step, on Ready and on errors it is Close.
  - **Claude: append and send** (two buttons, replacing "Send to Claude"). The target is the Claude pane, found in
    this order (`tmuxsend.choose_target`, plain `tmux`):
    1. `STENO_CLAUDE_PANE` (a pane id like `%12`), else the older `HB_CLAUDE_PANE` (fallback, still read), in our own environment;
    2. else, inside tmux (`$TMUX_PANE` set): the session our pane is in (`tmux display-message -p -t $TMUX_PANE '#{session_name}'`),
       then `tmux show-environment -t <session>` for `STENO_CLAUDE_PANE`, then `HB_CLAUDE_PANE`.
    If an id comes out and that pane exists, Append/Send go there with no question, and that pane's session name is shown at
    the right end of the blue "Live preview" bar (a loop shows its own tmux session there until a target is known). If the id is
    set but the pane is gone, the status line says "the Claude pane is gone" and the buttons open a short list of the
    sessions whose pane runs `claude` (`pane_current_command`). No variable anywhere (e.g. the kitty popup):
    that list, as before. With no target and no Claude pane anywhere both buttons are disabled. The old guess from the
    attached tmux client's session is gone. The labels are just "Claude append (a)" and "Claude send (e)".
    - **Append (a):** `tmux send-keys -t <pane> -l -- "<clean text, one line> "`: the text plus ONE trailing space, no Enter.
      Whatever is already in Claude's input stays, so several takes can be appended one after another.
    - **Send (e):** the same `send-keys -l` with the text (no trailing space), then `tmux send-keys -t <pane> Enter` : everything now in Claude's input, earlier appends included, is submitted. This is the ONLY place stenographr
      ever presses Enter (the one exception to "never presses Enter").
    - Not `s` (it is Stop on the recording screen; a double tap must never submit), and Enter stays disabled at the button step.
  - **Copy (y)** also adds one trailing space, so a second take, or typing, continues cleanly.
  - **Layout adapts to the terminal**: every button is one row tall, no border, with a short label
    (`Start r`, `Stop s`, `Copy y`, `Append a`, `Send e`, `New r`, `Close q`, `Stop it y`, `Cancel n`; the letter is the key).
    The button grid is CSS only: 5 columns from 60 cells wide (all buttons of a phase on one row), 3 columns from 36, 2 below
    that (so at 40 columns the five review buttons take two rows). The log takes all the remaining height; the "Last:" row is
    hidden when empty. Banner, status and clean text wrap and reflow on resize. Tested at 28x40 ... 120x20 (whole labels) and
    at 85x12, 80x24, 40x30 (button area height); pictures in `docs/img/`.
  - **Window closed any other way** (X button = SIGHUP, kill = SIGTERM): recording stops, the clean pass runs if it
    can, the end line says `ok · not copied (window closed)` (or `FAILED: clean pass failed`); nothing is
    delivered. A second hang-up during this wrap-up is ignored. SIGKILL leaves the live lines and audio, no end line.
    The log records where a clean-pass failure happened.
  - Popup window: kitty `-o linux_display_server=x11 -o remember_window_size=no -o initial_window_width=80c
    -o initial_window_height=25c` gives exactly 25 rows x 80 columns; when that window closed, X focus went back to
    the previously active window. Always on top: GNOME/Wayland has no API, so the popup (only) runs under XWayland and `wmctrl` sets
    `_NET_WM_STATE_ABOVE` and raises it.
  - **Copy falls back to xclip:** on GNOME wl-copy needs keyboard focus on a Wayland window; the popup holds
    the focus as an X11 window (XWayland), so wl-copy hung for the whole 10 s (steno.log: `clipboard (wl-copy) failed:
    TimeoutExpired`). `clipboard.copy` gives wl-copy 3 s, then sends the text through `xclip -selection clipboard` (detached the
    same way; needs `xclip`).
  - **Copy (wl-copy)** is `clipboard.copy`, shared by live and recall: stdin is the only pipe, stdout/stderr go to /dev/null, and wl-copy
    starts in its own session. wl-copy leaves a background process that serves the clipboard; with captured or inherited pipes the
    caller waits for it, and in the popup's process group it dies when the window closes (clipboard empties).
- **Streaming preview in `live`:** while recording, words appear as they are spoken: lowercase, no
  punctuation, the line in progress redrawn on screen as it grows, a new line at each endpoint. The streaming model is
  `sherpa-onnx-nemotron-speech-streaming-en-0.6b-560ms-int8-2026-04-25` (`engines/nemotron.py`, sherpa-onnx online
  transducer, CPU, 2 threads, ~1.3 GB RSS, loads in ~1.6 s; license: NVIDIA Open Model License). It replaces the per-phrase
  Parakeet live decode: while recording only the streaming model runs. Lines are cut by `nemotron.py` from the token times and the model is never reset (its own endpointing resets the model
  and a reset drops the audio still in its pipeline: 6-7 % of the words lost, measured): a line ends when 1.8 s of audio
  pass without a new word (about a 1.2 s pause; the model lags a word by ~0.6 s) or at the next word after 15 s. On saved
  audio that gave 14 lines for 89 words and 39 lines for 460 words, with no words lost against an unsegmented run. Measured on
  saved audio: a word shows about 0.4 s after it is spoken (median; 0.7 s from the word's start). Each finished line goes
  to the daily file at once as `[HH:MM:SS] text` (lowercase; the time is the line's first word); the line in progress is
  screen-only. Both models load in the background at app start (the streaming model first); audio is queued until the
  streaming model is ready, as before. If the streaming model cannot load (missing files...), steno.log says so and that
  capture uses the per-phrase Parakeet decode. At stop nothing changes: the clean pass (Parakeet, `transcribe_long`) runs,
  its text replaces the live text on screen, the `clean:` block is written, and the button step is as before. Needs the model
  in the models folder next to Parakeet (README). `notes` is not touched: it keeps the per-phrase Parakeet decode and never
  loads the streaming model. No config switch.
- **Notes mode**, `stenographr notes` (aliasable to `steno`): runs in the terminal until Ctrl+C. Text
  appears sentence by sentence as I pause (Silero VAD fed live, 0.6 s of silence ends a sentence); each
  sentence is appended at once to the notes file and to the daily file (timestamped there; the terminal
  shows bare sentences). Notes and live share one streaming loop (`dictate._live`).
  **Notes file location:** inside a git work tree, `<repo root>/steno/steno-YYYY-MM-DD.txt`
  (`steno/` is created); anywhere else, `./steno-YYYY-MM-DD.txt` in the current folder. The file's first line,
  written only when it is created, is `stenographr notes · <absolute folder>` (the repo root, or the current
  folder); after that come the same start / sentences / end blocks. One file per day per place, append only.
  Ctrl+C finishes the sentence in progress, writes the end lines and exits 0. The model is loaded once.
  In a repo where `git check-ignore -q steno/x` says `steno/` is not ignored, the line `steno/` is appended
  to the repo root's `.gitignore` (and logged); nothing is ever committed. `steno/` is also in the global git
  ignore on this machine, so normally nothing needs adding.
- **Session audio**, both modes: the mic is recorded at 48 kHz (`pw-record --rate 48000`,
  2 channels, float32), channel 1 (AUX0) is kept, and it is (a) streamed to ffmpeg's libopus encoder while
  recording: mono, 48 kHz, 96 kbps (about 0.7 MB per minute), to `<archive>/audio/YYYY-MM-DD-HHMMSS-<mode>.opus`
  (session start), and (b) decimated to 16 kHz for the VAD/model (a 63-tap low-pass + every third sample,
  `record.Down3`; no resampler library needed). The encoder uses `-flush_packets 1` and a 0.2 s Ogg page
  duration, so a file cut off mid-write (ffmpeg killed) still plays up to about 0.3 s before the cut; if
  stenographr itself dies, ffmpeg sees its input close and finishes the file. The audio is for tuning the
  live-typing latency and as background audio for screen recordings in Kdenlive.
- **Recording indicator:** GNOME's built-in mic icon in the top bar (verified: it appears with
  `pw-record`). No notifications.
- **Mic:** the WirePlumber config in `system/wireplumber` names the mic 2i2 `scarlett-mic`
  (matched by USB product ID 8016) and makes it the default input. stenographr records from that node
  (`[dictation] mic`), 48 kHz float32, 2 channels (AUX0/AUX1), and keeps channel 1 (`[dictation] channel`,
  AUX0: the voice; AUX1 is silent). The node is checked before recording; if it is missing nothing is
  recorded, the daily file gets `FAILED: mic scarlett-mic not found` and it is logged. Never another input. The message on screen (`notes`: stderr; `live`: the status line) adds where to fix it: the `mic` key under `[dictation]` in the config file, and `pw-dump | grep node.name` for the node names. Setup of the two Scarlett cards: `docs/audio-setup.md`.
- **Broken config file:** an unreadable/invalid TOML file, an unknown key or a value of the wrong type is one line on stderr (`stenographr: <file>: ...`) and exit 2, for every command.
- **Live, mic gone mid-take:** the text said so far is still offered (Copy etc. work and the loop goes back to ready, the last line says the recording had stopped early); with nothing heard the status says the recording failed instead of "No speech heard". The text in the log is wrapped again when the window changes size.
- **Archive not writable:** `clip`, `notes` and `live` (not `--toggle`) check before doing anything that the archive folder can be created and written; if not they print which folder, and that `archive` under `[paths]` in the config file sets it, and exit 1.
- **Hotkey:** `stenographr keybinding install` adds (or updates) a GNOME custom keybinding "stenographr dictation",
  `<Control>grave`, command = the absolute path of `stenographr` + ` live --toggle` (it only opens or stops the popup); it appends to the existing
  list and never changes other entries. `stenographr keybinding remove` removes only that entry.
- Needs `pw-record`, `pw-dump`, `ffmpeg` (with libopus), `wl-copy` (and `xclip` as its fallback in the popup), `kitty` (for the Ctrl+` window), `tmux` (only for Send to
  Claude), `git` (notes mode only); the one Python dependency added for this is `textual`.

## 6. `stenographr update`
- The tool is installed editable, so the running code is the checkout the package sits in: the source path is two folders
  above `update.py`, whatever the current directory is. Not a git checkout -> message, exit 1.
- Prints `source`, `branch`, `commit` (short hash + subject) and `origin: N ahead, M behind origin/main` after `git fetch`
  (a failed fetch stops with exit 1).
- Not on `main`, or uncommitted changes (the files are listed): says so and stops, exit 1. It never stashes, resets or
  switches branches.
- Otherwise `git pull --ff-only` when behind, prints the pulled commits, and if `pyproject.toml` changed in them reruns
  `uv tool install --editable ".[gpu]" --force` from the checkout. Ends with `updated to <commit>` or `up to date at <hash>`.
- Then lists the running live instances from the registry (pid, kind popup/loop, where: popup, tmux pane or terminal);
  after a pull it says to restart them. It never stops or kills anything.

## 7. `stenographr phone`
Built: dictate on the phone, the note and its audio land here. A web server inside stenographr (stdlib `http.server`, no new dependency); the rest of stenographr stays service-free.
- **Server:** `stenographr phone` (foreground) listens on `127.0.0.1:<port>`, port from `--port` or `[phone] port` (3111; 0 = any free port), never on another address.
  Paths: `GET /` (the page), `/manifest.webmanifest`, `/icon-192.png`, `/icon-512.png`, `/apple-touch-icon.png`, `/version`, `GET /api/notes` (today's phone notes),
  `POST /api/notes`; anything else is 404, other methods 405. No auth: the tailnet is the only way in.
- **Upload:** the raw recording in the body, `Content-Type` = its type; headers `X-Note-Id` (client-made id, `[A-Za-z0-9-]{8,64}`), `X-Duration` (seconds), `X-Title` (URL-encoded, optional).
  Over `[phone] max_mb` (200) -> 413 and nothing is read or saved; no/empty body, a bad id -> 400; a connection that breaks before the whole body arrived -> 408 and nothing is kept (the page retries; it treats 400/413 as final). The audio is saved as sent to `audio/YYYY-MM-DD-HHMMSS-phone.<ext>` (start = now minus
  `X-Duration`; `.webm`, `.m4a`, ...; a collision gets `-2`; never overwritten), then the answer 200 `{id, status}`. The same id again (a retry) changes nothing.
- **Host and Origin:** every request must carry a Host of `127.0.0.1`, `localhost`, `::1` or `*.ts.net` (else 403: a web page on the internet cannot reach the server through DNS rebinding), and an Origin, if sent, equal to the Host (no cross-site POST). Same rule as daybeam.
- **Priority:** the transcription worker thread runs at nice 10 (`os.nice`, per thread on Linux: only the worker and the ffmpeg/engine threads it starts, not the web handlers), so live dictation keeps priority.
- **Queue:** one background worker, in upload order. A note's state is `<archive>/phone/<id>.json` (`queued` / `working` / `done` / `failed`, title, text); on start, notes left
  `queued`/`working` are queued again (one whose block is already in the daily file, because the server stopped just after writing it, is marked done and not written twice). **Transcribe again** (each transcription attempt has a number, `attempt`, raised by every retry: an older attempt that finishes after a newer one was asked for is dropped, with no daily block and no state change, and one line in steno.log) (`POST /api/notes/<id>/retry`, failed notes, and notes `working` for more than max(5 minutes, 1.5 x the recording's length) (`STUCK_SECS`, `stuck_after`; env `STENO_PHONE_STUCK_SECS` for tests; `status_at` is when the status last changed, the list says `stuck: true`)) replaces the note's FAILED block in the daily file (`daily.replace_failed_block`: the new file is written beside it, fsynced and renamed over it, under the lock every daily-file writer takes; each writer opens the file for append per write and closes it, so none keeps a handle on the old file) with the new result, a FAILED block again or the transcript: one block per note, never two. The worker hands each note to a **transcriber child process** (`Transcriber`, spawn; it holds the engine for the burst) that converts with ffmpeg (`clip.extract_audio`) and transcribes with the configured engine; **timeout:** an attempt that has not answered after max(10 minutes, 3 x the recording's length) (`TIMEOUT_SECS`, `attempt_timeout`; env `STENO_PHONE_TIMEOUT_SECS` replaces the 10 minutes, for tests) is killed, the note is `failed` with "took too long: tap Transcribe again" (FAILED block, steno.log line), and the next queued note starts with a fresh child (the model loads again). A child that dies or errors is a plain failed note. The engine, on the CPU like `notes` (`--device` / `[device] device` override),
  with the clean pass (`transcribe_long`: whole sentences). The model is loaded when a burst of notes starts and dropped when the queue is empty (CPU load ~1.2 s, against ~5 GB of RAM kept otherwise).
- **Daily file:** per finished note ONE block, written with a single append (so a laptop session's lines never land inside it):
  `start: <upload time - duration> · phone · <title or unknown> · audio/<file>`, `[HH:MM:SS] <sentence>` lines, `end: ... · <audio length> · ok` (or `ok (no speech)`).
  A failure (ffmpeg or engine) keeps the audio, logs the reason in `steno.log`, writes the block with `end: ... · FAILED: transcription failed, see steno.log` and marks the note `failed` on the page.
  `recall` shows phone notes like other sessions. A phone block can land inside a laptop session that is still open (two writers, one file): the parser reads it as its own session and the open one continues after it.
- **Page:** one screen, phone first: a Record/Stop button (MediaRecorder: webm/opus, or mp4/aac on iPhone), a timer, an optional title field, today's phone notes with their text.
  While recording, each second's chunk (MediaRecorder timeslice) is also written to IndexedDB (`chunks`); when the recording ends it goes to `pending` and the chunks are deleted. If the page is reloaded or killed mid-recording, the next load uploads it by itself when the browser is online (row "Uploading recovered recording…", retried like any upload); offline it shows an "Interrupted recording" row with **Discard** and **Upload** (and uploads when the browser comes back online); the title typed while recording is stored with the chunks and comes back with the row. A recorder error stops it cleanly, keeps and uploads what was recorded and shows a banner; the screen wake lock is requested again when the page returns to the foreground while recording.
  A finished recording stays in the page (and in IndexedDB, surviving a reload) and is re-sent with growing delays until the server says it is saved; an upload that hangs is given up after 1 min + 30 s per MB, and a retry is made at once when the page comes back to the foreground or the network returns. Manifest + icons: "Add to Home Screen".
- **Copy and text files:** each note with text has a **Copy** button (navigator.clipboard; if refused the text is selected and `execCommand('copy')` tried, else the user is told to use the phone's Copy) that says "Copied" for ~2 s; the page does not rebuild the list under a text selection. When a transcription finishes `ok` (also "no speech"), the note is written to `<archive>/phone/YYYY-MM-DD/HH-MM-SS[-title-slug].txt` (YYYY-MM-DD is the day the note was saved; HH-MM-SS its start; a file an older version put in the start-day folder is used where it is, never written again) (title slugged to a-z0-9 and `-`, max 40; none for `unknown`): first line `YYYY-MM-DD HH:MM:SS · <title, if any> · <duration> · <absolute audio path>`, a blank line, the text. Atomic (temp file, then a hard link that fails if the name exists: never overwritten). A failed note writes none; the daily-file block is unchanged. Missing files of `done` notes (any day) are written at server start and by `phone --backfill` (prints the count, exits).
- **Send to manager:** each note with text has, under Copy, ONE **Send to manager** button (no tag chips: the manager decides what a note is). The page POSTs `{"tag": "manager"}` to `POST /api/notes/<id>/send`; the server (not the browser) then POSTs `{"text", "tag", "source": "steno"}` as JSON to `<[phone] dashbeam_url>/api/memo` (default `http://127.0.0.1:3140`, timeout 5 s). The text is the note's clean text, with the title in front (`groceries: ...`) unless it is `unknown`. Answers: 200 `{"sent": {"tag", "at"}}` (plus dashbeam's `task_id` / `warning` if any); 400 bad tag or body; 404 unknown note; 409 note not `done` or without text; 502 `{"error": "dashbeam not reachable"}` (down, timeout, or no `ok`): nothing changes, the reason is in steno.log. Only after dashbeam said ok the note's `<id>.json` gets `sent: {tag, to, at}` and `GET /api/notes` shows it, so the button reads "Sent ✓ (tag)" after a reload; pressing it again first asks ("Tap again to send again", 5 s) before sending a second time. The Host/Origin check applies as everywhere. No network beyond this one configured URL.
- **Never silently lost:** the upload is answered 200 only after its state file is on disk (audio kept, note registered, queued); if the state cannot be saved the audio link is removed and the answer is 500, so the page's retry really saves it. The worker thread cannot die: an exception in any pass is logged and the loop goes on. If a note's block cannot be written to the daily file (logged), the note is still `done` but keeps the block in its state (`pending_block`); the list says `daily: false`, the page shows "Not in the daily file", and the worker (idle wake-ups and after a restart) writes it as soon as the file can be written. `live` shows "not saved to the daily file (see steno.log)" after the clean text on the review screen when a write to its session files failed.
- **Delivery targets (`X-Deliver`):** the upload (`POST /api/notes`) takes an optional header `X-Deliver: manager` or `X-Deliver: task:<digits>` (anything else: 400, nothing saved); it is stored in the note's `<id>.json` as `deliver`, with `delivery: {state, tries, next, why}`. When the note's clean transcript is ready the worker delivers it by itself, once: `manager` -> `POST <dashbeam_url>/api/memo` `{"text", "tag": "manager", "source": "steno"}`; `task:<id>` -> `POST <dashbeam_url>/api/tasks/<id>/comment` `{"text", "source": "steno"}` (answer `{"ok": true, "comment_id": N}`). The text has the title in front like the button. On success `sent: {tag, to, at[, comment_id]}` and `delivery.state = "sent"` (the page shows "Sent ✓ (to the manager)" / "Sent ✓ (comment on #N)"). On failure the note is kept, `delivery.state = "retrying"` and the worker (it wakes every 5 s while idle) tries again every 5 min (env `STENO_PHONE_RETRY_SECS` for tests): 3 tries over ~10 min in all, then `not_delivered`; the page shows "not delivered" and the Send button still works (a successful manual send sets `sent`). A restart resumes open deliveries; a note already `sent` is never posted again. A failed transcription or an empty text is `not_delivered` at once (nothing to send). **Transcribe again** on such a note puts delivery back to `pending`, so the new text is delivered. Every post to dashbeam carries the note id as an `Idempotency-Key` header (dashbeam may use it to drop a repeated delivery); an answer that is not a JSON object with `ok` counts as a failed try. A bad `deliver` value in a state file is `not_delivered` at once. Network: only the configured dashbeam URL (127.0.0.1).
- **`GET /api/notes`** (today's notes, oldest first): a list of `{id, time "HH:MM", title, status (queued|working|done|failed), text, error, sent (null | {tag, to, at[, comment_id]}), deliver (null | "manager" | "task:<id>"), delivery ("none" | "pending" | "retrying" | "sent" | "not_delivered")}`.
- **Demo:** `phone --demo [--port N]` serves the page with 11 made-up notes of every kind (sent, not delivered, retrying, failed, working, queued, a long one) from a temp archive that is removed on exit: no config, no real archive, no engine or worker (uploads are saved there, never transcribed), no dashbeam (Send answers ok, except the note titled "Send will fail": 502). `/?state=NAME` shows browser-only states for screenshots: `empty`, `recording`, `mic-error`, `pending` (uploads waiting/uploading/retrying/rejected), `sending`, `send-error`, `send-armed` ("Tap again to send again"), `copied`; with a state the page does not poll or read IndexedDB. `hyperbeam shots stenographr --demo` shoots all of them at 390, 360 and desktop widths (pictures are not kept in the repo).
- **Clarity (page):** errors are banners with the fix (blocked microphone: "Settings → Site → Microphone → Allow"); Copy (outlined) and Send (purple, the manager's colour) sit side by side, 44 px tall; red is only for recording and errors. Send reads "Manager is offline. Tap to retry" (red) after a failure, "Already sent. Tap to send again" (amber) when armed, "Send to manager (not delivered yet)" with a red "Not delivered" chip. Waiting uploads have a chip per state; a rejected one has Discard and Try again. **Discard** (rejected and interrupted recordings) only asks on the first tap ("Tap again to delete", 4 s) because it deletes the audio. A blocked microphone, a missing one and a busy one each get their own banner with the fix. A finished note with no text says "No speech was found in this recording."; a failed one says "Tap Transcribe again". The Yesterday page says when recordings are still uploading (they show under Today). Upload on an interrupted recording works once, however often it is tapped. A failed transcription has **Transcribe again**: `POST /api/notes/<id>/retry` (200 queued; 404 unknown; 409 neither failed nor stuck) runs it again and replaces the FAILED block (one block per note). `Yesterday` link: `/?day=yesterday` and `GET /api/notes?day=yesterday`. A note belongs to the day it was **saved** (new notes have `saved` in their `<id>.json`; older ones: start + length), and the list shows that time; the daily file still files its block under the start day. A note state file that cannot be read (empty, torn) is renamed `<id>.json.bad` and every phone audio file in `audio/` that no note points to becomes a new queued note `recovered-<audio name>` (transcribed again; its block is skipped if already in the daily file); state files are fsynced when written. A note state file without a valid `status` does not stop the server: it is `done` if it has text, else `queued` (transcribed again), and the log says so. The page template's three placeholders are filled in one pass. The footer shows the version. Titles clamp to 2 lines. **Title edit:** every note has a title button ("+ Title" when it has none) that opens an input with Save / Cancel; `POST /api/notes/<id>/title` `{"title"}` (200; 404 unknown; 400 bad body) changes `title` in the note's state file and renames its text file (`HH-MM-SS-<slug>.txt`) under the store lock; the daily file's block keeps the title it was written with. **Stuck:** a note `working` for more than max(5 minutes, 1.5 x its length) shows "Still working…" and a "Still working… (Transcribe again)" button. **Stale polls:** after Transcribe again is accepted, a poll answer that started before that and still says failed/stuck is ignored. **Long notes** (over 200 characters) show about 6 lines and "Show all" / "Show less" (the button is hidden when nothing is cut off). The Recording banner reads "● Recording · Keep this screen open. …". The page polls with one timer (the newest answer wins); when the server cannot be reached it says "Cannot reach the computer. The list below may be out of date." until it answers; rejected uploads do not speed up polling; if the browser refuses to start the recorder the microphone is released and a banner says so.
- **Setup:** `phone --tailscale [on|off]` runs `tailscale serve --bg --https=443 http://127.0.0.1:<port>` / `tailscale serve --https=443 off` and prints the phone URL; if tailscale refuses
  for lack of operator rights it prints `sudo tailscale set --operator=$USER` and exits 1. `phone --install` / `--remove`: a systemd user service `stenographr-phone.service` (opt-in; `Restart=on-failure`, 10 s apart, so a /data that is not mounted yet is retried).
- Not built: authentication, notes older than yesterday in the page (they are in the daily file).
- Decision: `docs/decisions/2026-11-18-phone-notes.md`.

## 8. `stenographr words`

Find and cut any word said in a memo. Local only (nothing leaves the machine, nothing goes in git); the audio is only read, never changed.

- `words AUDIO [-o out.json]`: transcribes AUDIO through the same long-audio path as a transcript (`transcribe_words` = `transcribe_long` plus
  the tokens) and writes `<stem>.words.json` next to it (atomically; replaces an older one). `-o` must name a `.json` and never the audio itself. Shape:
  `{"audio": <path>, "engine", "duration", "words": [{"w": "money,", "s": 12.48, "e": 12.88}]}`, seconds from the start of the file, the word as the model
  wrote it (case, punctuation). A **word** starts at a token that begins with a space; later tokens (pieces, punctuation) join it. Start = that token's time,
  end = the last word piece's time + its duration (punctuation does not stretch it), never later than the next word's start or the end of its chunk.
- `words --index`: `<archive>/words.sqlite`, tables `memos(memo, audio, mtime)` and `words(word, memo, start, end, text_context)` (word lowercased, edge punctuation
  stripped; context = 4 words each side). Reads every `<archive>/audio/*.words.json`; a file already indexed (same mtime) is skipped, a changed one is replaced. No engine is loaded.
- `words --find WORD`: one line per hit, `<memo>  <start>–<end>  "… context …"` (seconds into the memo, no time of day); case and punctuation of WORD ignored. Exit 1 when there are no hits or no index.
- `words --find WORD --export DIR`: one `<word>-<memo>-<start ms>.wav` per hit (mono 16-bit), cut by ffmpeg from the memo audio. The word is **padded**
  by `--pad-before` (default 0.2 s) and `--pad-after` (0.3 s), clamped to the audio (measured on real memos: the model's word times are tight and
  cuts on them clip words; padded cuts include a little of the neighbouring words), with 15 ms fades in and out. `--snap` additionally moves each edge of the padded window to the quietest 10 ms frame within ±100 ms (a cut that would end up under 40 ms keeps the unsnapped window); it is off by default because on real memos it recognised fewer words (23 of 33 vs 26 of 33). `--raw` cuts exactly on the word times (no padding, no snapping), file names end in `-raw`, to compare. An existing file in DIR is left as it is.
- `words --backfill`: `.words.json` for every file in `<archive>/audio/` named `*-phone|live|type|notes[-n].<ext>` that has none (Andy's own voice only; never calls, audiobooks or music, which are not in `audio/`), then `--index`. A failing memo is logged and skipped (exit 1 at the end).
- Device: CPU unless config says otherwise (`--device`), GPU falls back to CPU as everywhere. Word times are ±80–160 ms (80 ms frames), enough for a search; cutting needs the padding above.
- Decision: `docs/decisions/2026-12-09-words.md`.

## 9. `stenographr about`

"What did I say about X". Local, read-only (index and `.words.json` files are read, audio is only read by `--clips`).

- `about "TOPIC" [--since YYYY-MM-DD] [--clips DIR]`. Needs `words --index` (exit 1 and says so otherwise; a bad `--since` is exit 2). Exit 1 and nothing on stdout when nothing matches.
- A memo matches when **every word** of TOPIC is in it. Words are compared by a crude stem (plural, -ed, -ing, doubled letter, final y/e dropped), a few filler words (the, of, about, ...) are ignored,
  and a small built-in synonym list counts (car/vehicle, money/cash, ...). The sentences (ended by `.` `!` `?` in the model's text; at most 40 words, else ±15 words around the hit) holding at least one query word are the passages.
- Rank: `mentions × 0.5^(age in days / 180)`, best first; the newer memo wins a tie. Only memos named `<date>-<HHMMSS>-<mode>…` are considered.
- Output per memo: `YYYY-MM-DD HH:MM  <mode>  (N mentions)`, then each passage indented two spaces (no `[HH:MM:SS]`).
- `--clips DIR`: each passage is cut (span from the first to the last word's times, padded 0.2 s before / 0.3 s after like `words --export`, 15 ms fades, mono wav) to `DIR/<memo>-<start ms>.wav`
  and the path printed under it as `  -> path`. An existing file is left as it is.
- Decision: `docs/decisions/2026-12-09-about.md`.

## 10. The names list

Names the model mishears, written right. `names.toml` in the folder of the config file in use (normally `~/.config/stenographr/names.toml`):

```toml
# made-up examples
"Quillbox"   = ["quill box", "quilt box"]
"Blue Finch" = ["blue pinch"]
```

- **Matching** (`names.py`): only the listed variants, never fuzzy or automatic. Whole words (not inside another word, not across an apostrophe: `don` is not in `don't`), any case; spaces and hyphens between the words of a
  variant count as the same; punctuation and a possessive `'s` stay. Where variants overlap the longest wins. A right spelling that is already in the text is left alone, also by a shorter variant inside it.
  A variant listed under two names is not used. To fix only the capitals, list the right spelling as its own variant.
- **Where:** every final text: `clip` transcripts, `notes`, `live` (the clean pass, and the live phrases as they are appended; the line in progress is not touched), phone notes (list, daily block, note file, delivery).
  Not old files (nothing is rewritten), not typed titles, and not the word times: `.words.json`, `words.sqlite` and `words --find` keep what was heard, so clips line up.
- **`about`:** the topic and the memos are matched through the list too: a memo where a variant was heard is found by the right name (and by a heard one), a name counts as one mention, and the printed sentences have the names written right.
- **Changes:** the file is read again when it changes (no restart of the phone service). No file: nothing changes. A broken file (bad TOML, a value that is not a list of strings) is ignored and logged once in `steno.log`
  (once per version of the file, per running program); a note is never lost or delayed by it.
- **CLI:** `names` (list), `names add RIGHT HEARD [HEARD...]` (adds to an existing name; refuses a variant that belongs to another name), `names remove RIGHT|HEARD` (a name, else one variant; exit 1 if neither),
  `names test "TEXT"` (prints it as it would be written). Writes are atomic (temp file, rename) and rewrite the file (hand-written comments are not kept); a broken file is never rewritten (exit 1).
- Decision: `docs/decisions/2026-12-22-names-list.md`.

## Other decisions
Design decisions are one file each in `docs/decisions/` (index: `docs/DECISIONS.md`).
