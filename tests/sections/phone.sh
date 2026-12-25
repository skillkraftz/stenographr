#!/usr/bin/env bash
# Section: phone (the web server for dictating on a phone). Run alone: tests/run-tests.sh phone
. "$(dirname "$(readlink -f "$0")")/../lib.sh"
echo "== phone"
# The real ffmpeg makes the fixtures and decodes them (the fake one ignores its input): a private bin dir before the fakes.
REALFF=$(PATH=${PATH#"$FB":} command -v ffmpeg); REALFP=$(PATH=${PATH#"$FB":} command -v ffprobe)
mkdir -p "$W/fx" "$W/realbin"
if [[ -n $REALFF ]]; then
  ln -s "$REALFF" "$W/realbin/ffmpeg"; [[ -n $REALFP ]] && ln -s "$REALFP" "$W/realbin/ffprobe"
  export PATH=$W/realbin:$PATH
  ffmpeg -v error -y -f lavfi -i "sine=frequency=440:duration=2" -c:a libopus "$W/fx/android.webm"
  ffmpeg -v error -y -f lavfi -i "sine=frequency=440:duration=2" -c:a aac "$W/fx/iphone.mp4"
else
  echo "  (no real ffmpeg here: the fixtures are placeholder bytes and the fake ffmpeg 'decodes' them)"
  head -c 3000 /dev/urandom > "$W/fx/android.webm"; head -c 3000 /dev/urandom > "$W/fx/iphone.mp4"; export FAKE_FF_SECONDS=2
fi
head -c 2500000 /dev/zero > "$W/fx/big.webm"
DAY=$(date +%F); DAILY=$A/steno-$DAY.txt
export FAKE_ENGINE_CLEAN_TEXT="Phone note text."
BIGCONF=$'[phone]\nmax_mb = 1'

SPID=
start() {      # start [extra config]: the server on a free port; sets $URL
  mkconf "$1"; : > "$W/srv.out"
  ( exec "$PY" -m stenographr.cli phone --port 0 ) > "$W/srv.out" 2> "$W/srv.err" & SPID=$!    # exec: $SPID is the server itself, so stop really stops it
  for _ in $(seq 100); do grep -q "listening on" "$W/srv.out" && break; sleep 0.1; done
  PORT=$(grep -o ':[0-9]*  ' "$W/srv.out" | tr -d ': '); URL=http://127.0.0.1:$PORT
}
stop() { [[ -n $SPID ]] && kill "$SPID" 2>/dev/null; wait "$SPID" 2>/dev/null; SPID=; }
post() {       # post FILE ID CONTENT-TYPE [TITLE] [SECONDS]: prints the HTTP status
  curl -s -o "$W/post.out" -w '%{http_code}' -X POST --data-binary "@$1" -H "Content-Type: $3" -H "X-Note-Id: $2" \
       -H "X-Title: $(printf %s "${4:-}" | "$PY" -c 'import sys,urllib.parse as u; print(u.quote(sys.stdin.read()))')" -H "X-Duration: ${5:-2}" "$URL/api/notes"
}
field() {      # field ID NAME: one field of today's note list
  curl -s "$URL/api/notes" | "$PY" -c 'import sys,json; print(next((n[sys.argv[2]] for n in json.load(sys.stdin) if n["id"]==sys.argv[1]), ""))' "$1" "$2"
}
naudio() { ls "$A/audio" 2>/dev/null | grep -vc '\.words\.json$'; }    # the audio files (not the word times made after each note)
waitfor() {    # waitfor ID STATUS: until the note has that status (max 20 s)
  for _ in $(seq 200); do [[ $(field "$1" status) == "$2" ]] && return 0; sleep 0.1; done; return 1
}

# ---- a note belongs to the day it was saved; a note state without status does not stop the server
stop; fresh; start ""
YDAY=$(date -d yesterday +%F)
printf '{"id": "sssssss1-0001", "start": "%sT23:58:00", "title": "Late one", "seconds": 300, "audio": "audio/x.webm", "status": "done", "text": "Across midnight.", "error": ""}' "$YDAY" > "$A/phone/sssssss1-0001.json"
printf '{"id": "sssssss1-0002", "start": "%sT12:00:00", "title": "Yesterday one", "seconds": 5, "audio": "audio/y.webm", "status": "done", "text": "Yesterday text.", "error": ""}' "$YDAY" > "$A/phone/sssssss1-0002.json"
printf '{"id": "sssssss1-0003", "start": "%sT23:59:00", "saved": "%sT00:00:30", "title": "Saved today", "seconds": 5, "audio": "audio/z.webm", "status": "done", "text": "New style.", "error": ""}' "$YDAY" "$DAY" > "$A/phone/sssssss1-0003.json"
stop; start ""
check "a note finished after midnight shows under Today (old notes: start + length), at its finish time; one that ended yesterday stays under Yesterday" 'T=$(curl -s $URL/api/notes); Y=$(curl -s "$URL/api/notes?day=yesterday"); [[ $T == *"Across midnight."* && $T == *"\"time\": \"00:03\""* && $T == *"New style."* && $T == *"\"time\": \"00:00\""* && $T != *"Yesterday text."* && $Y == *"Yesterday text."* && $Y != *"Across midnight."* && $Y != *"New style."* ]]'
check "a note posted now has saved set, and is under Today" 'post "$W/fx/android.webm" sssssss1-0004 audio/webm "" 3 >/dev/null; grep -q "\"saved\": \"$DAY" "$A/phone/sssssss1-0004.json" && [[ $(curl -s $URL/api/notes) == *sssssss1-0004* ]]'
stop; fresh; start ""
printf '{"id": "tttttttt-0001", "start": "%sT10:00:00", "title": "No status", "seconds": 5, "audio": "audio/x.webm", "text": "Has text.", "error": ""}' "$DAY" > "$A/phone/tttttttt-0001.json"
printf '{"id": "tttttttt-0002", "start": "%sT10:01:00", "title": "No status no text", "seconds": 5, "audio": "audio/none.webm"}' "$DAY" > "$A/phone/tttttttt-0002.json"
stop; start ""
check "a note state without status: the server starts, the note is done (it has text) or queued again (it has none), and the log says so" '[[ $(field tttttttt-0001 status) == done && $(field tttttttt-0001 text) == "Has text." ]] && [[ $(curl -s -o /dev/null -w %{http_code} $URL/api/notes) == 200 ]] && grep -q "tttttttt-0001.json has no valid status: treated as done" "$LOG" && grep -q "tttttttt-0002.json has no valid status: treated as queued" "$LOG"'
# ---- upload: audio saved, text appended in the session format
stop; fresh; start ""
check "listens on 127.0.0.1 only" 'ss -ltn | grep -q "127.0.0.1:$PORT " && ! ss -ltn | grep -qE "(0.0.0.0|\*|\[::\]):$PORT "'
check "GET / answers one line that says to record in dashbeam; the page, manifest and icons are gone" 'R=$(curl -s -D "$W/h" $URL/); [[ $R == *"record in dashbeam"* && $(wc -l <<<"$R") == 1 && $R != *"<"* ]] && grep -qi "content-type: text/plain" "$W/h" && for p in manifest.webmanifest icon-192.png icon-512.png apple-touch-icon.png; do [[ $(curl -s -o /dev/null -w %{http_code} $URL/$p) == 404 ]] || exit 1; done'
check "/version stays" '[[ -n $(curl -s $URL/version) && $(curl -s -o /dev/null -w %{http_code} $URL/version) == 200 ]]'
check "Android webm: 200, audio kept as sent in audio/*-phone.webm" '[[ $(post "$W/fx/android.webm" aaaaaaaa-0001 audio/webm "Shopping list") == 200 ]] && [[ $(ls "$A/audio" | grep -cE "^[0-9-]{17}-phone\.webm$") == 1 ]] && cmp -s "$W/fx/android.webm" "$A"/audio/*-phone.webm'
check "Android webm: transcribed, state done, text in the list" 'waitfor aaaaaaaa-0001 done && [[ $(field aaaaaaaa-0001 text) == "Phone note text." ]]'
check "daily file: one phone block, in the format of the other sessions" '[[ $(grep -c "^start:" "$DAILY") == 1 ]] && grep -qE "^start: $DAY [0-9:]{8} · phone · Shopping list · audio/[0-9-]{17}-phone\.webm$" "$DAILY" && grep -qE "^\[[0-9:]{8}\] Phone note text\.$" "$DAILY" && tail -1 "$DAILY" | grep -qE "^end: $DAY [0-9:]{8} · 2s · ok$"'
check "recall's parser reads the block (mode phone, audio, text)" '"$PY" -c "
import sys; from stenographr import daily
p = daily.parse_sessions(open(sys.argv[1]).read())
assert len(p)==1 and p[0].mode==\"phone\" and p[0].where==\"Shopping list\" and p[0].audio.endswith(\"-phone.webm\") and p[0].text==\"Phone note text.\" and p[0].status==\"ok\", p
" "$DAILY"'
check "iPhone mp4 (aac): 200, kept as audio/*-phone.m4a, transcribed" '[[ $(post "$W/fx/iphone.mp4" bbbbbbbb-0002 audio/mp4) == 200 ]] && waitfor bbbbbbbb-0002 done && ls "$A/audio" | grep -qE "^[0-9-]{17}-phone(-2)?\.m4a$" && [[ $(grep -c "^start:" "$DAILY") == 2 ]] && grep -q " · phone · unknown · audio/" "$DAILY"'
check "the same note id again (a retry): answered, nothing saved twice" '[[ $(post "$W/fx/iphone.mp4" bbbbbbbb-0002 audio/mp4) == 200 ]] && [[ $(naudio) == 2 && $(grep -c "^start:" "$DAILY") == 2 ]]'
check "steno.log has the upload and the finish" 'grep -q "INFO  aaaaaaaa-0001 upload saved: audio/" "$LOG" && grep -q "INFO  aaaaaaaa-0001 finish: 1 lines, ok" "$LOG"'
check "no upload leftovers in phone/" '[[ -z $(ls -A "$A/phone" | grep -vE "\.json$|^[0-9]{4}-") ]]'

# ---- refusals
check "an upload over the limit is refused with 413 and nothing is saved" 'stop; fresh; start "$BIGCONF"; [[ $(post "$W/fx/big.webm" cccccccc-0003 audio/webm) == 413 ]] && [[ ! -d $A/audio || -z $(ls -A "$A/audio") ]] && [[ ! -e $DAILY ]]'
check "other paths and methods are refused (404/405), a bad note id is 400" '[[ $(curl -s -o /dev/null -w %{http_code} $URL/etc/passwd) == 404 && $(curl -s -o /dev/null -w %{http_code} -X POST -d x $URL/other) == 404 && $(curl -s -o /dev/null -w %{http_code} -X DELETE $URL/api/notes) == 405 && $(curl -s -o /dev/null -w %{http_code} -X POST -d x -H "X-Note-Id: ../x" $URL/api/notes) == 400 ]]'

# ---- queue order: three notes in a row come out in the order they were uploaded
stop; fresh; printf 'first note\nsecond note\nthird note\n' > "$W/seq"; export FAKE_ENGINE_CLEAN_SEQ=$W/seq FAKE_ENGINE_CLEAN_DELAY=0.4 FAKE_ENGINE_COUNT=$W/engines
start ""
for i in 1 2 3; do post "$W/fx/android.webm" "dddddddd-000$i" audio/webm "n$i" >/dev/null; done
check "queue: the list shows them waiting or working before the first is done" '[[ $(curl -s $URL/api/notes | grep -cE "queued|working") -ge 1 ]]'
check "queue: all three done, texts in upload order in the daily file" 'waitfor dddddddd-0003 done && [[ $(grep -E "^\[" "$DAILY" | sed "s/^\[[0-9:]*\] //" | tr "\n" "|") == "first note|second note|third note|" ]] && [[ $(grep "^start:" "$DAILY" | grep -o "· n[123] ·" | tr -d "\n") == "· n1 ·· n2 ·· n3 ·" ]]'
check "queue: the model is loaded once for the burst, not once per note" '[[ $(wc -l < "$W/engines") -le 2 ]]'
unset FAKE_ENGINE_CLEAN_SEQ FAKE_ENGINE_CLEAN_DELAY FAKE_ENGINE_COUNT

# ---- a failed transcription keeps the audio and marks the note
check "text file folder = the day the note was saved (a note that started before midnight), an old file in the start-day folder is reused" '"$PY" - "$A" <<"PY"
import sys
from pathlib import Path
from stenographr.phone import write_note_file, note_file
a = Path(sys.argv[1])
n = {"start": "2026-02-03T23:59:30", "saved": "2026-02-04T00:00:10", "title": "Late", "seconds": 40, "audio": "audio/x.webm", "text": "one"}
assert note_file(a, n) == a / "phone" / "2026-02-04" / "23-59-30-late.txt", note_file(a, n)
assert write_note_file(a, n) is True and (a / "phone" / "2026-02-04" / "23-59-30-late.txt").is_file()
old = {"start": "2026-02-05T23:59:30", "saved": "2026-02-06T00:00:10", "title": "Late", "seconds": 40, "audio": "audio/y.webm", "text": "two"}
(a / "phone" / "2026-02-05").mkdir(parents=True); (a / "phone" / "2026-02-05" / "23-59-30-late.txt").write_text("by an older version")
assert note_file(a, old) == a / "phone" / "2026-02-05" / "23-59-30-late.txt"
assert write_note_file(a, old) is False and not (a / "phone" / "2026-02-06").exists()
PY'
stop; fresh; FAKE_ENGINE_FAIL=1 start ""
post "$W/fx/android.webm" eeeeeeee-0004 audio/webm "Will fail" >/dev/null
check "failed transcription: note marked failed, audio kept, FAILED block in the daily file, reason in steno.log" 'waitfor eeeeeeee-0004 failed && ls "$A"/audio/*-phone.webm >/dev/null && tail -1 "$DAILY" | grep -qE "· FAILED: transcription failed, see steno.log$" && grep -q "ERROR eeeeeeee-0004 RuntimeError: fake model load failure" "$LOG"'
check "failed note: the server keeps serving" '[[ $(curl -s -o /dev/null -w %{http_code} $URL/api/notes) == 200 ]]'
check "transcribe again: a failed note goes back in the queue (200), is run again (not skipped as already written); a missing note 404" '[[ $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/eeeeeeee-0004/retry) == 200 && $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/nnnnnnnn-9999/retry) == 404 ]] && for _ in $(seq 100); do grep -q "transcribe again" "$LOG" && [[ $(field eeeeeeee-0004 status) == failed ]] && grep -c "ERROR eeeeeeee-0004" "$LOG" | grep -q 2 && break; sleep 0.1; done; grep -c "ERROR eeeeeeee-0004" "$LOG" | grep -q 2'
check "transcribe again that fails again: the one FAILED block stays one (not a second block)" '[[ $(grep -c "^start:" "$DAILY") == 1 && $(grep -c "FAILED" "$DAILY") == 1 && $(grep -c "^end:" "$DAILY") == 1 ]]'
check "transcribe again that works: the FAILED block is replaced by the transcript" 'stop; FAKE_ENGINE_FAIL= start ""; [[ $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/eeeeeeee-0004/retry) == 200 ]] && waitfor eeeeeeee-0004 done && [[ $(grep -c "^start:" "$DAILY") == 1 && $(grep -c "FAILED" "$DAILY") == 0 && $(grep -c "^end:.* · ok$" "$DAILY") == 1 ]] && grep -qE "^\[[0-9:]+\] " "$DAILY"'
check "transcribe again: refused with 409 for a note that did not fail" 'stop; fresh; start ""; post "$W/fx/android.webm" eeeeeeee-0005 audio/webm >/dev/null; waitfor eeeeeeee-0005 done && [[ $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/eeeeeeee-0005/retry) == 409 ]]'
check "yesterday: /api/notes?day=yesterday is another list (empty here)" '[[ $(curl -s "$URL/api/notes?day=yesterday") == "[]" ]]'
check "title edit: a saved note's title changes in its state file and its text file (the file is renamed), 404 for an unknown note, 400 for a bad body" 'PDX=$A/phone/$DAY; [[ $(curl -s -o /dev/null -w %{http_code} -X POST -d "{\"title\":\"New  name\"}" $URL/api/notes/eeeeeeee-0005/title) == 200 && $(field eeeeeeee-0005 title) == "New name" && $(ls "$PDX" | wc -l) == 1 ]] && F=$(ls "$PDX"/*-new-name.txt) && [[ $(sed -n 1p "$F") == *" · New name · "* && $(sed -n 3p "$F") == "Phone note text." ]] && [[ $(curl -s -o /dev/null -w %{http_code} -X POST -d "{\"title\":\"x\"}" $URL/api/notes/nnnnnnnn-9999/title) == 404 && $(curl -s -o /dev/null -w %{http_code} -X POST -d "[1]" $URL/api/notes/eeeeeeee-0005/title) == 400 ]] && [[ $(curl -s -o /dev/null -w %{http_code} -X POST -d "{\"title\":\"\"}" $URL/api/notes/eeeeeeee-0005/title) == 200 && $(ls "$PDX" | wc -l) == 1 && -n $(ls "$PDX"/??-??-??.txt) ]]'
check "stuck note: working for more than 5 minutes is reported as stuck and can be transcribed again; a fresh working note is refused (409)" '"$PY" - "$A" <<"PY"
import sys, threading, queue, time
import datetime as dt
from pathlib import Path
from stenographr.phone import Store, STUCK_SECS
class L:
    def error(self, *a): pass
    info = error
a = Path(sys.argv[1]); (a / "phone").mkdir(parents=True, exist_ok=True)
s = Store.__new__(Store); s.lock = threading.Lock(); s.q = queue.Queue(); s.dir = a / "phone"; s.log = L()
now = dt.datetime.now().replace(microsecond=0).isoformat()
mk = lambda i, at: {"id": i, "start": now, "saved": now, "title": "", "seconds": 1, "audio": "audio/x.webm", "status": "working", "text": "", "error": "", "status_at": at}
s.notes = {"stuck0001": mk("stuck0001", time.time() - STUCK_SECS - 5), "fresh0001": mk("fresh0001", time.time() - 20)}
s.cfg = type("C", (), {"archive": a})()
rows = {r["id"]: r for r in s.today()}
assert rows["stuck0001"]["stuck"] is True and rows["fresh0001"]["stuck"] is False, rows
assert s.retry("fresh0001")[0] == 409
long = mk("long00001", time.time() - STUCK_SECS - 5); long["seconds"] = 1200       # 20 min recording: stuck only after 30 min
s.notes["long00001"] = long
assert [r for r in s.today() if r["id"] == "long00001"][0]["stuck"] is False
long["status_at"] = time.time() - 1801
assert [r for r in s.today() if r["id"] == "long00001"][0]["stuck"] is True
assert s.retry("long00001")[0] == 200 and s.notes["long00001"]["attempt"] == 1
code, ans = s.retry("stuck0001")
assert code == 200 and s.notes["stuck0001"]["status"] == "queued" and s.q.get_nowait() == "long00001" and s.q.get_nowait() == "stuck0001", (code, ans)
PY'
stop; fresh; FAKE_ENGINE_CLEAN_DELAY=5 STENO_PHONE_STUCK_SECS=1 start ""
post "$W/fx/android.webm" tttttttt-0001 audio/webm "Slow one" 2 >/dev/null
check "stuck note: a slow first attempt that finishes after Transcribe again is dropped: one daily block, one log line, note done" 'for _ in $(seq 100); do [[ $(field tttttttt-0001 stuck) == True ]] && break; sleep 0.1; done; [[ $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/tttttttt-0001/retry) == 200 ]] && waitfor tttttttt-0001 done && [[ $(grep -c "^start:" "$DAILY") == 1 && $(grep -c "^end:" "$DAILY") == 1 ]] && [[ $(grep -c "tttttttt-0001 attempt 0 finished after a newer one was started: its result is dropped" "$LOG") == 1 ]] && [[ $(field tttttttt-0001 text) == "Phone note text." ]]'
stop; fresh; : > "$W/hang"; FAKE_ENGINE_HANG="$W/hang" STENO_PHONE_TIMEOUT_SECS=2 start ""
post "$W/fx/android.webm" hhhhhhhh-0001 audio/webm "Hangs" 2 >/dev/null
post "$W/fx/android.webm" hhhhhhhh-0002 audio/webm "Next" 2 >/dev/null
rm -f "$W/hang.gone"
check "hung attempt: killed after the timeout, the note is failed with 'took too long (try: stenographr phone retry)' (also in the daily file and steno.log), no process left hanging" 'waitfor hhhhhhhh-0001 failed && [[ $(field hhhhhhhh-0001 error) == "took too long (try: stenographr phone retry)" ]] && grep -q "FAILED: took too long (try: stenographr phone retry)" "$DAILY" && grep -q "ERROR hhhhhhhh-0001 attempt 0 took too long" "$LOG"'
check "hung attempt: the next queued note is not blocked (it hangs too while the flag exists, then is killed too); with the flag gone, Transcribe again works" 'waitfor hhhhhhhh-0002 failed && rm "$W/hang" && [[ $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/hhhhhhhh-0001/retry) == 200 ]] && waitfor hhhhhhhh-0001 done && [[ $(field hhhhhhhh-0001 text) == "Phone note text." ]] && [[ $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/hhhhhhhh-0002/retry) == 200 ]] && waitfor hhhhhhhh-0002 done'
stop; fresh; start ""

# ---- a restart picks up what was still queued
stop; fresh; mkdir -p "$A/audio" "$A/phone"; cp "$W/fx/android.webm" "$A/audio/$DAY-101010-phone.webm"
printf '{"id": "ffffffff-0005", "start": "%sT10:10:10", "title": "Left over", "seconds": 2.0, "audio": "audio/%s-101010-phone.webm", "status": "working", "text": "", "error": ""}' "$DAY" "$DAY" > "$A/phone/ffffffff-0005.json"
start ""
check "restart: a note left queued/working is transcribed" 'waitfor ffffffff-0005 done && grep -q "^start: $DAY 10:10:10 · phone · Left over · audio/$DAY-101010-phone.webm$" "$DAILY"'
stop

# ---- a restart after the block was appended but before the state was saved: written once
fresh; mkdir -p "$A/audio" "$A/phone"; cp "$W/fx/android.webm" "$A/audio/$DAY-111111-phone.webm"
printf '{"id": "ffffffff-0006", "start": "%sT11:11:11", "title": "Twice", "seconds": 2.0, "audio": "audio/%s-111111-phone.webm", "status": "working", "text": "", "error": ""}' "$DAY" "$DAY" > "$A/phone/ffffffff-0006.json"
printf 'start: %s 11:11:11 · phone · Twice · audio/%s-111111-phone.webm\n[11:11:11] Already there.\nend: %s 11:11:13 · 2s · ok\n' "$DAY" "$DAY" "$DAY" > "$DAILY"
start ""
check "restart: a note whose block is already in the daily file is marked done, not written again" 'waitfor ffffffff-0006 done && [[ $(grep -c "^start:" "$DAILY") == 1 && $(field ffffffff-0006 text) == "Already there." ]]'
stop

# ---- the real-world upload: content types with parameters, an unknown one, a connection that breaks half way
fresh; start ""
check "content type with codecs parameter (iPhone, Android) and an unknown one: audio kept, transcribed" '[[ $(post "$W/fx/iphone.mp4" gggggggg-0007 "audio/mp4;codecs=mp4a.40.2") == 200 && $(post "$W/fx/android.webm" gggggggg-0008 "audio/webm;codecs=opus") == 200 && $(post "$W/fx/android.webm" gggggggg-0009 application/octet-stream) == 200 ]] && waitfor gggggggg-0009 done && ls "$A/audio" | grep -qE "\.m4a$" && ls "$A/audio" | grep -qE "\.webm$" && ls "$A/audio" | grep -qE "\.audio$" && [[ $(grep -c "^start:" "$DAILY") == 3 ]]'
cat > "$W/cut.py" <<'PY'
import socket, sys
s = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
s.sendall(b"POST /api/notes HTTP/1.1\r\nHost: x\r\nX-Note-Id: hhhhhhhh-0010\r\nContent-Type: audio/webm\r\nContent-Length: 5000\r\n\r\n" + b"x" * 700)
s.close()
PY
"$PY" "$W/cut.py" "$PORT"; sleep 0.5
check "a connection cut half way: nothing saved, no leftover, no traceback, the server keeps serving, a retry works" '[[ -z $(ls -A "$A/phone" | grep -vE "\.json$|^[0-9]{4}-") && ! -e $A/phone/hhhhhhhh-0010.json && $(naudio) == 3 ]] && ! grep -q Traceback "$W/srv.err" && [[ $(post "$W/fx/android.webm" hhhhhhhh-0010 audio/webm) == 200 ]] && waitfor hhhhhhhh-0010 done'
stop

# ---- the daily file has two writers: a phone block landing inside a laptop session (live) loses nothing
check "phone blocks in the middle of a live session: every line whole, the live session read to its end" '"$PY" - "$W" <<"PY"
import sys, datetime as dt, threading
from pathlib import Path
from stenographr import daily
from stenographr.log import Log
w = Path(sys.argv[1]); f = w / "two-writers.txt"; f.unlink(missing_ok=True)
now = dt.datetime(2026, 1, 1, 10, 0, 0)
sess = daily.Session(Log(w / "x.log"), "live", [(f, None)], now, "live", "unknown", "audio/a-live.opus")
def phone(i):
    for k in range(40):
        daily.append_line(f, daily.block_text(now, "phone", f"p{i}", f"audio/p{i}-{k}.webm", [(now, f"phone {i} {k} " + "word " * 300)], 2, "ok"))
ts = [threading.Thread(target=phone, args=(i,)) for i in range(3)]
[t.start() for t in ts]
for k in range(300): sess.line(f"live {k}", now)
[t.join() for t in ts]
sess.end(now + dt.timedelta(seconds=9), "copied")
ps = daily.parse_sessions(f.read_text())
live = [p for p in ps if p.mode == "live"]; ph = [p for p in ps if p.mode == "phone"]
assert len(live) == 1 and live[0].status == "copied", [(p.mode, p.status) for p in ps][:5]
assert live[0].text.split() == [x for k in range(300) for x in ("live", str(k))], "live lines lost"
assert len(ph) == 120 and all(p.status == "ok" and p.text.count("word") == 300 for p in ph), len(ph)
PY'

# ---- every note as its own text file: <archive>/phone/<day>/HH-MM-SS[-title-slug].txt
stop; fresh; start ""
post "$W/fx/android.webm" iiiiiiii-0011 audio/webm "Shopping list!" 7 >/dev/null; post "$W/fx/iphone.mp4" iiiiiiii-0012 audio/mp4 "" >/dev/null
waitfor iiiiiiii-0011 done; waitfor iiiiiiii-0012 done
PD=$A/phone/$DAY
check "text file with a title: HH-MM-SS-title-slug.txt; first line date time · title · duration · audio path, blank line, the text" 'F=$(ls "$PD"/*-shopping-list.txt) && [[ $(basename "$F") =~ ^[0-9]{2}-[0-9]{2}-[0-9]{2}-shopping-list\.txt$ ]] && [[ $(sed -n 1p "$F") =~ ^$DAY\ [0-9:]{8}\ ·\ Shopping\ list!\ ·\ 2s\ ·\ $A/audio/[0-9-]{17}-phone\.webm$ ]] && [[ -z $(sed -n 2p "$F") && $(sed -n 3p "$F") == "Phone note text." ]]'
check "text file without a title: HH-MM-SS.txt, no title field" 'F=$(ls "$PD" | grep -E "^[0-9]{2}-[0-9]{2}-[0-9]{2}\.txt$") && [[ $(sed -n 1p "$PD/$F") =~ ^$DAY\ [0-9:]{8}\ ·\ 2s\ ·\ $A/audio/[0-9-]{17}-phone\.m4a$ ]] && [[ $(sed -n 3p "$PD/$F") == "Phone note text." ]]'
check "atomic: no temp file left; the daily file has its two blocks as before" '[[ -z $(ls -A "$PD" | grep -v "\.txt$") && $(ls "$PD" | wc -l) == 2 && $(grep -c "^start:" "$DAILY") == 2 ]]'
check "atomic: an existing name is never overwritten, no temp left (write_note_file)" '"$PY" - "$A" <<"PY"
import sys
from pathlib import Path
from stenographr.phone import write_note_file, note_file
a = Path(sys.argv[1]); n = {"start": "2026-02-03T04:05:06", "title": "", "seconds": 3, "audio": "audio/x.webm", "text": "one"}
assert write_note_file(a, n) is True
n["text"] = "two"
assert write_note_file(a, n) is False
f = note_file(a, n)
assert f.read_text().endswith("\n\none\n"), f.read_text()
assert [p.name for p in f.parent.iterdir()] == ["04-05-06.txt"]
PY'
stop; fresh; FAKE_ENGINE_FAIL=1 start ""
post "$W/fx/android.webm" jjjjjjjj-0013 audio/webm "Nope" >/dev/null
check "failed transcription writes no text file (the failed mark stays)" 'waitfor jjjjjjjj-0013 failed && [[ ! -e $A/phone/$DAY || -z $(ls -A "$A/phone/$DAY") ]]'
stop; fresh; start ""
for i in 14 15 16; do post "$W/fx/android.webm" "kkkkkkkk-00$i" audio/webm "t$i" >/dev/null; done
waitfor kkkkkkkk-0016 done; stop
F14=$(ls "$PD"/*-t14.txt); F15=$(ls "$PD"/*-t15.txt); F16=$(ls "$PD"/*-t16.txt)
rm "$F15"; rm "$F16"; echo "edited by hand" > "$F14"
printf '{"id": "oooooooo-0001", "start": "2026-03-01T09:08:07", "title": "Old one", "seconds": 4.0, "audio": "audio/2026-03-01-090807-phone.webm", "status": "done", "text": "Earlier text.", "error": ""}' > "$A/phone/oooooooo-0001.json"
steno phone --backfill > "$W/bf.out" 2>&1
check "backfill: the missing files (today and an earlier day) are made, the existing one is untouched, the count is printed" '[[ -f $F15 && -f $F16 && $(cat "$F14") == "edited by hand" && -f $A/phone/2026-03-01/09-08-07-old-one.txt && $(sed -n 3p "$A/phone/2026-03-01/09-08-07-old-one.txt") == "Earlier text." ]] && grep -q "3 text file" "$W/bf.out"'
steno phone --backfill > "$W/bf.out" 2>&1
check "backfill: a second run writes nothing" 'grep -q "0 text file" "$W/bf.out"'
rm "$F15"; start ""
check "server start also backfills" '[[ -f $F15 ]]'
stop

# ---- Send to manager: the server posts the note's text to dashbeam (a fake one here)
stop; fresh; : > "$W/memos"; "$PY" "$PROJECT/tests/fakedashbeam.py" "$W/memos" > "$W/fd.port" & FDPID=$!
for _ in $(seq 100); do [[ -s $W/fd.port ]] && break; sleep 0.1; done; FDPORT=$(cat "$W/fd.port")
start "[phone]
dashbeam_url = \"http://127.0.0.1:$FDPORT\""
post "$W/fx/android.webm" mmmmmmmm-0001 audio/webm "groceries" >/dev/null; post "$W/fx/android.webm" mmmmmmmm-0002 audio/webm "" >/dev/null
waitfor mmmmmmmm-0001 done; waitfor mmmmmmmm-0002 done
send() { curl -s -o "$W/send.out" -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d "{\"tag\": \"$2\"}" "$URL/api/notes/$1/send"; }
check "send: 200, dashbeam got {text, tag, source: steno}, the title in front of the text" '[[ $(send mmmmmmmm-0001 manager) == 200 ]] && "$PY" - "$W" <<"PY"
import json, sys
m = [json.loads(l) for l in open(sys.argv[1] + "/memos")]
assert m == [{"text": "groceries: Phone note text.", "tag": "manager", "source": "steno"}], m
PY'
check "send: a note without a title is sent as its bare text; task tag passes through and task_id is returned" '[[ $(send mmmmmmmm-0002 task) == 200 ]] && grep -q "\"task_id\": 7" "$W/send.out" && [[ $(tail -1 "$W/memos") == "{\"text\": \"Phone note text.\", \"tag\": \"task\", \"source\": \"steno\"}" ]]'
check "send is remembered in the note state (api and <id>.json), also after a restart" '[[ $(field mmmmmmmm-0001 sent) == *manager* ]] && grep -q "\"sent\": {\"tag\": \"manager\"" "$A/phone/mmmmmmmm-0001.json" && stop && start "[phone]
dashbeam_url = \"http://127.0.0.1:$FDPORT\"" && [[ $(field mmmmmmmm-0001 sent) == *manager* && $(field mmmmmmmm-0002 sent) == *task* ]]'
check "send: bad tag 400, unknown note 404, a non-JSON body 400; nothing reaches dashbeam" 'N=$(wc -l < "$W/memos"); [[ $(send mmmmmmmm-0001 shout) == 400 && $(send nnnnnnnn-9999 idea) == 404 && $(curl -s -o /dev/null -w %{http_code} -X POST -d "nope" $URL/api/notes/mmmmmmmm-0001/send) == 400 && $(wc -l < "$W/memos") == $N ]]'
check "send: a cross-origin POST is 403" '[[ $(curl -s -o /dev/null -w %{http_code} -X POST -d "{\"tag\":\"idea\"}" -H "Origin: https://evil.example" $URL/api/notes/mmmmmmmm-0002/send) == 403 ]]'
stop; kill $FDPID 2>/dev/null; wait $FDPID 2>/dev/null
fresh; start "[phone]
dashbeam_url = \"http://127.0.0.1:$FDPORT\""
post "$W/fx/android.webm" mmmmmmmm-0003 audio/webm "down" >/dev/null; waitfor mmmmmmmm-0003 done
check "dashbeam down: 502 'dashbeam not reachable', the note is not marked sent, the error is in steno.log" '[[ $(send mmmmmmmm-0003 manager) == 502 ]] && grep -q "dashbeam not reachable" "$W/send.out" && [[ -z $(field mmmmmmmm-0003 sent) || $(field mmmmmmmm-0003 sent) == None ]] && grep -q "ERROR mmmmmmmm-0003 send to manager failed" "$LOG"'
check "default dashbeam URL is http://127.0.0.1:3140, [phone] dashbeam_url overrides it" '"$PY" - "$W/config.toml" <<"PY"
import sys
from stenographr import config
assert config.Config().phone_dashbeam_url == "http://127.0.0.1:3140"
assert config.load(sys.argv[1]).phone_dashbeam_url.startswith("http://127.0.0.1:")
PY'
stop

# ---- X-Deliver: the note goes to dashbeam by itself when its text is ready (memo or ticket comment), retried, then "not delivered"
stop; fresh; : > "$W/memos"; rm -f "$W/memos.comments" "$W/memos.down" "$W/memos.attempts"
"$PY" "$PROJECT/tests/fakedashbeam.py" "$W/memos" > "$W/fd.port" & FDPID=$!
for _ in $(seq 100); do [[ -s $W/fd.port ]] && break; sleep 0.1; done; FDPORT=$(cat "$W/fd.port")
FDCONF="[phone]
dashbeam_url = \"http://127.0.0.1:$FDPORT\""
postd() {      # postd ID DELIVER [TITLE]: upload with X-Deliver; prints the HTTP status
  curl -s -o "$W/post.out" -w '%{http_code}' -X POST --data-binary "@$W/fx/android.webm" -H "Content-Type: audio/webm" -H "X-Note-Id: $1" \
       -H "X-Deliver: $2" -H "X-Title: ${3:-}" -H "X-Duration: 2" "$URL/api/notes"
}
waitdel() { for _ in $(seq 200); do [[ $(field "$1" delivery) == "$2" ]] && return 0; sleep 0.1; done; return 1; }
start "$FDCONF"
check "X-Deliver: manager: after transcription the memo arrives by itself {text, tag manager, source steno}; the notes list says deliver, delivery sent, sent.to" '[[ $(postd pppppppp-0001 manager groceries) == 200 ]] && waitdel pppppppp-0001 sent && [[ $(field pppppppp-0001 deliver) == manager ]] && "$PY" - "$W" "$URL" <<"PY"
import json, sys, urllib.request
m = [json.loads(l) for l in open(sys.argv[1] + "/memos")]
assert m == [{"text": "groceries: Phone note text.", "tag": "manager", "source": "steno"}], m
n = json.load(urllib.request.urlopen(sys.argv[2] + "/api/notes"))[0]
assert n["deliver"] == "manager" and n["delivery"] == "sent" and n["sent"]["to"] == "manager", n
PY'
check "X-Deliver: task:38: a comment {text, source steno} goes to /api/tasks/38/comment, comment_id kept, no memo" '[[ $(postd pppppppp-0002 task:38) == 200 ]] && waitdel pppppppp-0002 sent && [[ $(cat "$W/memos.comments") == "{\"task\": 38, \"text\": \"Phone note text.\", \"source\": \"steno\"}" && $(wc -l < "$W/memos") == 1 ]] && curl -s "$URL/api/notes" | grep -q "\"comment_id\": 78"'
check "delivered once: a retry of the upload and a restart post nothing again; a note without X-Deliver has delivery none" 'postd pppppppp-0002 task:38 >/dev/null; stop; start "$FDCONF"; sleep 1.5; [[ $(wc -l < "$W/memos") == 1 && $(wc -l < "$W/memos.comments") == 1 && $(field pppppppp-0002 delivery) == sent ]] && [[ $(post "$W/fx/android.webm" pppppppp-0003 audio/webm) == 200 ]] && waitfor pppppppp-0003 done && [[ $(field pppppppp-0003 delivery) == none && $(field pppppppp-0003 deliver) == "" || $(field pppppppp-0003 deliver) == None ]]'
check "a bad X-Deliver (shout, task:, task:x1, ../) is 400 and saves nothing" '[[ $(postd pppppppp-0004 shout) == 400 && $(postd pppppppp-0004 task:) == 400 && $(postd pppppppp-0004 task:x1) == 400 && $(postd pppppppp-0004 ../x) == 400 && ! -e $A/phone/pppppppp-0004.json ]]'
stop; : > "$W/memos"; rm -f "$W/memos.comments"; touch "$W/memos.down"
export STENO_PHONE_RETRY_SECS=0.5
start "$FDCONF"
postd qqqqqqqq-0001 task:9 down >/dev/null
check "dashbeam down: the note is kept, delivery is retried (3 tries in all), then not_delivered; the reasons are in steno.log" 'waitdel qqqqqqqq-0001 not_delivered && [[ $(wc -l < "$W/memos.attempts") == 3 && $(field qqqqqqqq-0001 status) == done && $(field qqqqqqqq-0001 text) == "Phone note text." ]] && grep -q "ERROR qqqqqqqq-0001 delivery to task:9 failed (try 1/3)" "$LOG" && grep -q "giving up" "$LOG"'
check "after giving up: no more tries, the manual Send button still works (and marks it sent)" 'sleep 1.5; [[ $(wc -l < "$W/memos.attempts") == 3 ]] && rm "$W/memos.down" && [[ $(send qqqqqqqq-0001 manager) == 200 && $(field qqqqqqqq-0001 delivery) == sent ]] && [[ $(wc -l < "$W/memos") == 1 ]]'
stop; touch "$W/memos.down"; rm -f "$W/memos.attempts"; : > "$W/memos"
start "$FDCONF"
postd qqqqqqqq-0002 manager >/dev/null
check "a failed try then dashbeam back: the next worker pass delivers it (retrying shown meanwhile)" 'waitdel qqqqqqqq-0002 retrying && rm "$W/memos.down" && waitdel qqqqqqqq-0002 sent && [[ $(wc -l < "$W/memos") == 1 ]]'
stop; touch "$W/memos.down"; export STENO_PHONE_RETRY_SECS=0.3
printf '{"id": "qqqqqqqq-0003", "start": "%sT12:12:12", "title": "", "seconds": 2.0, "audio": "audio/x.webm", "status": "done", "text": "Left over text.", "error": "", "deliver": "manager", "delivery": {"state": "pending", "tries": 0}}' "$DAY" > "$A/phone/qqqqqqqq-0003.json"
rm "$W/memos.down"; start "$FDCONF"
check "restart: a done note whose delivery was still open is delivered" 'waitdel qqqqqqqq-0003 sent && [[ $(tail -1 "$W/memos") == *"Left over text."* ]]'
unset STENO_PHONE_RETRY_SECS
stop; fresh; : > "$W/memos"; rm -f "$W/memos.down"; FAKE_ENGINE_FAIL=1 start "$FDCONF"
postd rrrrrrrr-0001 manager >/dev/null
check "failed transcription with X-Deliver: delivery is not_delivered (nothing to send)" 'waitfor rrrrrrrr-0001 failed && waitdel rrrrrrrr-0001 not_delivered'
stop; FAKE_ENGINE_FAIL= start "$FDCONF"
check "transcribe again that works: a note that failed with X-Deliver is delivered then (it stayed not_delivered before)" '[[ $(curl -s -o /dev/null -w %{http_code} -X POST $URL/api/notes/rrrrrrrr-0001/retry) == 200 ]] && waitdel rrrrrrrr-0001 sent && [[ $(wc -l < "$W/memos") == 1 && $(tail -1 "$W/memos") == *"Phone note text."* ]]'
stop; kill $FDPID 2>/dev/null; wait $FDPID 2>/dev/null

# ---- voice notes are never silently lost: a dashbeam that answers oddly, a failed save, a failed daily write
stop; fresh; : > "$W/memos"; rm -f "$W/memos.down" "$W/memos.keys"; touch "$W/memos.weird"
"$PY" "$PROJECT/tests/fakedashbeam.py" "$W/memos" > "$W/fd.port" & FDPID=$!
for _ in $(seq 100); do [[ -s $W/fd.port ]] && break; sleep 0.1; done; FDPORT=$(cat "$W/fd.port")
FDCONF="[phone]
dashbeam_url = \"http://127.0.0.1:$FDPORT\""
export STENO_PHONE_RETRY_SECS=0.3
start "$FDCONF"
postd vvvvvvvv-0001 manager odd >/dev/null
check "dashbeam answers [] (not an object): the delivery is retried and fails, the worker thread lives on and transcribes the next note" 'waitfor vvvvvvvv-0001 done && [[ $(post "$W/fx/android.webm" vvvvvvvv-0002 audio/webm) == 200 ]] && waitfor vvvvvvvv-0002 done && waitdel vvvvvvvv-0001 not_delivered && ! grep -q "Traceback" "$W/srv.err"'
rm -f "$W/memos.weird"; : > "$W/memos"; rm -f "$W/memos.keys"
postd vvvvvvvv-0003 manager >/dev/null; waitdel vvvvvvvv-0003 sent
check "the note id goes to dashbeam as the Idempotency-Key on the delivery; the Send button's key is id:tag:count, so a new tag or a second send is not dropped as a repeat" '[[ $(cat "$W/memos.keys") == vvvvvvvv-0003 ]] && [[ $(send vvvvvvvv-0003 idea) == 200 && $(tail -1 "$W/memos.keys") == vvvvvvvv-0003:idea:0 ]] && [[ $(send vvvvvvvv-0003 task) == 200 && $(tail -1 "$W/memos.keys") == vvvvvvvv-0003:task:1 ]]'
unset STENO_PHONE_RETRY_SECS
stop; kill $FDPID 2>/dev/null; wait $FDPID 2>/dev/null
# the work loop itself: a note state that makes the delivery code raise (a bad deliver target) does not stop the worker
stop; fresh; mkdir -p "$A/phone"
printf '{"id": "wwwwwwww-0001", "start": "%sT10:00:00", "title": "", "seconds": 2, "audio": "audio/x.webm", "status": "done", "text": "Done text.", "error": "", "deliver": "bogus", "delivery": {"state": "pending", "tries": 0}}' "$DAY" > "$A/phone/wwwwwwww-0001.json"
start ""
check "a note with a bad deliver target: the worker lives on (the next note is transcribed), the bad one is not_delivered, no traceback" '[[ $(post "$W/fx/android.webm" wwwwwwww-0002 audio/webm) == 200 ]] && waitfor wwwwwwww-0002 done && waitdel wwwwwwww-0001 not_delivered && ! grep -q "Traceback" "$W/srv.err"'
# a failed save: nothing is registered, the audio link is removed, 500; the retry really saves
stop; fresh; start ""
mkdir "$A/phone/.xxxxxxxx-0001.tmp"                # the state file cannot be written (a directory is in the way)
check "the note state cannot be saved: 500, no audio kept, no note listed, nothing queued" '[[ $(post "$W/fx/android.webm" xxxxxxxx-0001 audio/webm "Lost" ) == 500 ]] && [[ -z $(ls "$A/audio") && -z $(field xxxxxxxx-0001 status) && -z $(ls -A "$A/phone" | grep -E "\.upload$|\.json$") ]] && grep -q "ERROR xxxxxxxx-0001 upload not saved" "$LOG"'
rmdir "$A/phone/.xxxxxxxx-0001.tmp"
check "the same id sent again after the failure really saves it: 200, audio kept, state file, transcribed, one block" '[[ $(post "$W/fx/android.webm" xxxxxxxx-0001 audio/webm "Lost") == 200 ]] && waitfor xxxxxxxx-0001 done && [[ $(naudio) == 1 && -f $A/phone/xxxxxxxx-0001.json && $(grep -c "^start:" "$DAILY") == 1 ]]'
# a failed daily write: the note says so and is retried
stop; fresh; start ""
mkdir -p "$DAILY"                                   # the daily file cannot be written (a directory is in the way)
post "$W/fx/android.webm" yyyyyyyy-0001 audio/webm "Not in daily" >/dev/null; waitfor yyyyyyyy-0001 done
check "the daily file cannot be written: the note is done but marked not in the daily file (list: daily false), logged" '[[ $(field yyyyyyyy-0001 text) == "Phone note text." && $(field yyyyyyyy-0001 daily) == False ]] && grep -q "ERROR yyyyyyyy-0001 could not write the daily file" "$LOG"'
rmdir "$DAILY"
check "once the daily file can be written the worker writes the block by itself (retried), exactly once, and the note says daily true" 'for _ in $(seq 100); do [[ -f $DAILY ]] && break; sleep 0.2; done; sleep 1; [[ $(grep -c "^start:" "$DAILY") == 1 ]] && grep -q "Phone note text\." "$DAILY" && [[ $(field yyyyyyyy-0001 daily) == True ]]'
stop

# ---- Host / Origin check, worker niceness (allow_tailnet = true: the *.ts.net names are served, as before the switch existed)
stop; fresh; start $'[phone]\nallow_tailnet = true'
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
check "Host: 127.0.0.1, localhost and a *.ts.net name are served" '[[ $(code $URL/api/notes) == 200 && $(code -H "Host: localhost:$PORT" $URL/api/notes) == 200 && $(code -H "Host: xps-1.tail9babd7.ts.net" $URL/api/notes) == 200 && $(code -H "Host: [::1]:$PORT" $URL/api/notes) == 200 ]]'
check "Host: a rebinding name (evil.example, a lookalike of ts.net, an empty Host) is 403 on GET and POST" '[[ $(code -H "Host: evil.example:$PORT" $URL/) == 403 && $(code -H "Host: evil.ts.net.evil.example" $URL/api/notes) == 403 && $(code -H "Host: 192.168.1.5:$PORT" $URL/api/notes) == 403 && $(code -H "Host:" $URL/api/notes) == 403 && $(code -X POST -d x -H "Host: evil.example" -H "X-Note-Id: llllllll-0001" $URL/api/notes) == 403 ]] && [[ ! -e $A/phone/llllllll-0001.json ]]'
check "Origin: same as Host passes, a cross-origin POST is 403 and saves nothing" '[[ $(code -X POST --data-binary "@$W/fx/android.webm" -H "Content-Type: audio/webm" -H "X-Note-Id: llllllll-0002" -H "Origin: https://evil.example" $URL/api/notes) == 403 && ! -e $A/phone/llllllll-0002.json && $(code -H "Origin: $URL" $URL/api/notes) == 200 && $(code -X POST --data-binary "@$W/fx/android.webm" -H "Content-Type: audio/webm" -H "X-Note-Id: llllllll-0003" -H "Origin: https://xps-1.tail9babd7.ts.net" -H "Host: xps-1.tail9babd7.ts.net" $URL/api/notes) == 200 ]]'
check "the transcription worker thread runs at nice 10, the other threads (web handlers, main) at 0" '"$PY" - "$SPID" <<"PY"
import glob, os, subprocess, sys
pids = [sys.argv[1]] + subprocess.run(["pgrep", "-P", sys.argv[1]], capture_output=True, text=True).stdout.split()
pid = next(p for p in pids if len(os.listdir(f"/proc/{p}/task")) > 1)      # the python server (threads), not a launcher shim
n = {f: int(open(f).read().rsplit(")", 1)[1].split()[16]) for f in glob.glob(f"/proc/{pid}/task/*/stat")}
assert list(n.values()).count(10) == 1 and n[f"/proc/{pid}/task/{pid}/stat"] == 0 and set(n.values()) == {0, 10}, n
PY'
stop

# ---- phone --install / --remove
export XDG_CONFIG_HOME=$W/xdg FAKE_SYSTEMCTL_LOG=$W/sysctl.log FAKE_TS_LOG=$W/ts.log; : > "$W/sysctl.log"; : > "$W/ts.log"
steno phone --install > "$W/inst.out" 2>&1; echo $? > "$W/rc"
U=$XDG_CONFIG_HOME/systemd/user/stenographr-phone.service
check "--install: unit written (runs 'stenographr ... phone'), enabled and started" '[[ $(cat "$W/rc") == 0 ]] && grep -qE "^ExecStart=.*stenographr phone$" "$U" && grep -q "enable --now stenographr-phone.service" "$W/sysctl.log"'
check "--install: restarts only after 10 s (a /data that is not mounted yet must not exhaust the start limit)" 'grep -qx "RestartSec=10" "$U"'
steno phone --remove > "$W/rem.out" 2>&1
check "--remove: service disabled, unit file gone; remove again says not installed" '[[ ! -e $U ]] && grep -q "disable --now stenographr-phone.service" "$W/sysctl.log" && steno phone --remove | grep -q "not installed"'

# ---- what the page could do, from the terminal: list, failed, retry, send, title
stop; fresh; : > "$W/memos"; rm -f "$W/memos.down" "$W/memos.comments"
"$PY" "$PROJECT/tests/fakedashbeam.py" "$W/memos" > "$W/fd.port" & FDPID=$!
for _ in $(seq 100); do [[ -s $W/fd.port ]] && break; sleep 0.1; done; FDPORT=$(cat "$W/fd.port")
FDCONF="[phone]
dashbeam_url = \"http://127.0.0.1:$FDPORT\""
ph() { steno phone --port "$PORT" "$@" > "$W/ph.out" 2> "$W/ph.err"; echo $? > "$W/rc"; }
export STENO_PHONE_RETRY_SECS=0.2
FAKE_ENGINE_FAIL=1 start "$FDCONF"
ph failed
check "phone failed with nothing wrong: exit 0, says so" '[[ $(cat "$W/rc") == 0 && ! -s $W/ph.out ]] && grep -q "no failed notes" "$W/ph.err"'
postd clifail1-0001 manager >/dev/null; waitfor clifail1-0001 failed; waitdel clifail1-0001 not_delivered
ph failed
check "phone failed lists a note that could not be transcribed: id, date, why, audio path" '[[ $(cat "$W/rc") == 0 ]] && grep -qE "^clifail1-0001  $DAY [0-9:]{5}  not transcribed: transcription failed$" "$W/ph.out" && grep -qE "^    audio: $A/audio/.*-phone\.webm$" "$W/ph.out"'
stop; FAKE_ENGINE_FAIL= start "$FDCONF"
ph retry clifail
check "phone retry ID (a prefix is enough): transcribed again and delivered; gone from the failed list" '[[ $(cat "$W/rc") == 0 ]] && grep -q "queued to be transcribed again" "$W/ph.out" && waitdel clifail1-0001 sent && ph failed && [[ ! -s $W/ph.out && $(wc -l < "$W/memos") == 1 ]]'
touch "$W/memos.down"; : > "$W/memos"
postd clideli2-0002 task:9 "Plumber" >/dev/null; waitdel clideli2-0002 not_delivered
stop
ph failed
check "phone failed works with the service stopped: a note not delivered, with where and why" '[[ $(cat "$W/rc") == 0 ]] && grep -qE "^clideli2-0002 .* \[Plumber\]  not delivered to task:9: HTTPError" "$W/ph.out"'
ph retry clideli2-0002
check "retry with the service stopped: exit 1, says to start it, no traceback" '[[ $(cat "$W/rc") == 1 ]] && grep -q "systemctl --user start stenographr-phone" "$W/ph.err" && ! grep -q Traceback "$W/ph.err"'
start "$FDCONF"; rm "$W/memos.down"
ph retry clideli2-0002
check "phone retry on a note that was not delivered: delivered again to its own target (the ticket comment), not transcribed again" '[[ $(cat "$W/rc") == 0 ]] && grep -q "will be delivered again" "$W/ph.out" && waitdel clideli2-0002 sent && grep -q "\"task\": 9" "$W/memos.comments" && [[ $(grep -c "clideli2-0002 finish:" "$LOG") == 1 && ! -s $W/memos ]]'
ph send clideli2-0002
check "phone send of an already sent note: refused without --again" '[[ $(cat "$W/rc") == 1 && ! -s $W/memos ]] && grep -q "already sent to task:9" "$W/ph.err"'
ph send clideli2-0002 --again
check "phone send --again: the text goes to the manager" '[[ $(cat "$W/rc") == 0 && $(tail -1 "$W/memos") == *"Plumber: Phone note text."* ]]'
ph title clideli2-0002 "Call the plumber"
check "phone title ID TEXT renames the note and its text file" '[[ $(cat "$W/rc") == 0 && $(field clideli2-0002 title) == "Call the plumber" ]] && ls "$A/phone/$DAY"/*-call-the-plumber.txt >/dev/null'
ph list
check "phone list: today\'s notes with id, status, where it went and the start of the text" '[[ $(cat "$W/rc") == 0 && $(wc -l < "$W/ph.out") == 2 ]] && grep -qE "^clideli2-0002 .* \[Call the plumber\]  done, sent to manager  Phone note text\.$" "$W/ph.out"'
ph retry clideli2-0002
check "retry of a note with nothing to retry: exit 1 with the service\'s reason" '[[ $(cat "$W/rc") == 1 ]] && grep -q "only a failed or stuck note" "$W/ph.err"'
ph retry nosuchid; A1=$(cat "$W/rc"); ph retry c; A2=$(cat "$W/rc"); ph retry
check "unknown id or too short a prefix: exit 1; retry without an id: exit 2" '[[ $A1 == 1 && $A2 == 1 && $(cat "$W/rc") == 2 ]]'
unset STENO_PHONE_RETRY_SECS
stop; kill $FDPID 2>/dev/null; wait $FDPID 2>/dev/null

steno phone --tailscale > "$W/ts.out" 2>&1; echo $? > "$W/rc"; timeout 10 "$PY" -m stenographr.cli phone --demo --port 0 > "$W/demo.out" 2>&1; DRC=$?
check "--tailscale and --demo are gone (exit 2), tailscale is never run" '[[ $(cat "$W/rc") == 2 && $DRC == 2 && ! -s $W/ts.log ]]'

# an unreadable state file (empty after a power cut): its audio is found again and transcribed, one block
stop; fresh; start ""
post "$W/fx/android.webm" yyyyyyyy-0001 audio/webm "Cut" >/dev/null; waitfor yyyyyyyy-0001 done; stop
: > "$A/phone/yyyyyyyy-0001.json"; rm -f "$DAILY"
start ""
check "an empty note state file: set aside as .json.bad, the audio becomes a queued note and is transcribed, audio untouched" '[[ -f $A/phone/yyyyyyyy-0001.json.bad && $(naudio) == 1 ]] && ID=$(curl -s $URL/api/notes | "$PY" -c "import sys,json; print(json.load(sys.stdin)[0][\"id\"])") && [[ $ID == recovered-* ]] && waitfor "$ID" done && [[ $(grep -c "^start:" "$DAILY") == 1 ]]'

# ---- audit fixes: the tailnet (tailscale serve) is refused unless allowed, disk and upload limits, private files, no-speech, word times, orphans
stop; fresh; start ""
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
check "through tailscale serve (Tailscale-User-Login / X-Forwarded-For headers, or a *.ts.net Host): 403 on GET, POST, send, title and retry, nothing saved" '[[ $(code -H "Tailscale-User-Login: a@b.example" $URL/api/notes) == 403 && $(code -H "X-Forwarded-For: 100.64.0.9" $URL/api/notes) == 403 && $(code -H "Host: xps-1.tail9babd7.ts.net" $URL/api/notes) == 403 && $(code -X POST --data-binary "@$W/fx/android.webm" -H "Content-Type: audio/webm" -H "X-Note-Id: tnet0001-aaaa" -H "Tailscale-User-Login: a@b.example" $URL/api/notes) == 403 && $(code -X POST -d "{\"tag\":\"idea\"}" -H "X-Forwarded-For: 100.64.0.9" $URL/api/notes/tnet0001-aaaa/send) == 403 && $(code -X POST -H "X-Forwarded-For: 100.64.0.9" $URL/api/notes/tnet0001-aaaa/retry) == 403 && $(code -X POST -d "{\"title\":\"x\"}" -H "X-Forwarded-For: 100.64.0.9" $URL/api/notes/tnet0001-aaaa/title) == 403 ]] && [[ ! -e $A/phone/tnet0001-aaaa.json ]] && grep -q "came through a proxy" "$LOG"'
check "dashbeam relays directly (urllib: Host 127.0.0.1:PORT, only X-Note-Id/X-Deliver/X-Duration/Content-Type): upload, list and retry are served" '"$PY" - "$URL" "$W/fx/android.webm" <<"PY"
import json, sys, urllib.request, urllib.error
base, f = sys.argv[1], sys.argv[2]
data = open(f, "rb").read()
req = urllib.request.Request(base + "/api/notes", data=data, method="POST", headers={"Content-Type": "audio/webm", "Content-Length": str(len(data)),
        "X-Note-Id": "dbeam001-aaaa", "X-Deliver": "manager", "X-Duration": "2"})
assert json.load(urllib.request.urlopen(req, timeout=30))["id"] == "dbeam001-aaaa"
assert any(n["id"] == "dbeam001-aaaa" for n in json.load(urllib.request.urlopen(base + "/api/notes", timeout=30)))
try:
    urllib.request.urlopen(urllib.request.Request(base + "/api/notes/dbeam001-aaaa/retry", data=b"", method="POST"), timeout=30)
except urllib.error.HTTPError as e:
    assert e.code == 409, e.code
PY'
stop; fresh; start $'[phone]\nallow_tailnet = true'
check "allow_tailnet = true: the same proxied requests are served" '[[ $(code -H "Tailscale-User-Login: a@b.example" $URL/api/notes) == 200 && $(code -H "X-Forwarded-For: 100.64.0.9" -H "Host: xps-1.tail9babd7.ts.net" $URL/api/notes) == 200 ]]'
stop; fresh; mkconf $'[phone]\nallow_tailnet = "yes"'; steno phone list > "$W/o" 2> "$W/e"
check "allow_tailnet must be true or false" 'grep -q "allow_tailnet must be true or false" "$W/e"'

stop; fresh; STENO_PHONE_MIN_FREE_MB=999999999 start ""
check "not enough free disk space: 507, nothing saved, logged" '[[ $(post "$W/fx/android.webm" disk0001-aaaa audio/webm) == 507 ]] && [[ ! -e $A/phone/disk0001-aaaa.json && -z $(ls -A "$A/audio" 2>/dev/null) ]] && grep -q "upload refused: less than" "$LOG"'
stop; fresh; STENO_PHONE_MAX_UPLOADS=2 start ""
rm -f "$W/hold.ready"
"$PY" - "$PORT" "$W/hold.ready" <<"PY" & HOLD=$!
import socket, sys, time
socks = []
for i in range(2):
    s = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
    s.sendall(f"POST /api/notes HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Note-Id: hold000{i}-aaaa\r\nContent-Type: audio/webm\r\nContent-Length: 100000\r\n\r\nxxxx".encode())
    socks.append(s)
time.sleep(1)                                   # the server has read both headers and holds its two slots
open(sys.argv[2], "w").close()
time.sleep(60)
PY
for _ in $(seq 100); do [[ -e $W/hold.ready ]] && break; sleep 0.1; done
busy() { for _ in $(seq 50); do curl -s -D "$W/h503" -o /dev/null -X POST --data-binary "@$W/fx/android.webm" -H "Content-Type: audio/webm" -H "X-Note-Id: $1" "$URL/api/notes"; grep -q "^HTTP/1.1 503" "$W/h503" && return 0; sleep 0.1; done; return 1; }
check "more uploads than the limit at once: 503 with Retry-After, nothing saved for it" 'busy busy0001-aaaa && grep -qi "^retry-after: [0-9]" "$W/h503" && [[ ! -e $A/phone/busy0001-aaaa.json ]]'
kill $HOLD 2>/dev/null; wait $HOLD 2>/dev/null
served() { for _ in $(seq 50); do [[ $(post "$W/fx/android.webm" busy0002-aaaa audio/webm) == 200 ]] && return 0; sleep 0.2; done; return 1; }
check "when the slow uploads are gone the next upload is served (the slots are given back)" 'served'

stop; fresh; umask 022; start ""
post "$W/fx/android.webm" priv0001-aaaa audio/webm "Private" >/dev/null; waitfor priv0001-aaaa done; sleep 0.5
check "new archive files are 0600 and folders 0700 (audio, phone state, text file, daily file, word times, log), whatever the umask" '"$PY" - "$A" <<"PY"
import os, stat, sys
from pathlib import Path
a = Path(sys.argv[1]); bad = []
for p in a.rglob("*"):
    if p.name.endswith(".tmp") or p.is_symlink():
        continue
    m = stat.S_IMODE(p.stat().st_mode)
    if m & 0o077:
        bad.append((str(p.relative_to(a)), oct(m)))
assert any(a.glob("audio/*-phone.webm")) and any(a.glob("phone/*/*.txt")) and any(a.glob("steno-*.txt")) and any(a.glob("audio/*.words.json")), "files missing"
assert not bad, bad
PY'

stop; fresh; FAKE_ENGINE_CLEAN_TEXT="" start ""
postd nospk001-aaaa manager >/dev/null; waitfor nospk001-aaaa done; sleep 0.5
check "a note with no speech: delivery skipped (not not_delivered), logged as info, not listed by phone failed, nothing sent, no word times" '[[ $(field nospk001-aaaa delivery) == skipped ]] && ! grep -q "ERROR nospk001-aaaa" "$LOG" && grep -q "INFO  nospk001-aaaa delivery: no speech" "$LOG" && [[ $(steno phone failed 2>&1) == *"no failed notes"* ]] && [[ -z $(ls "$A"/audio/*.words.json 2>/dev/null) ]]'

stop; fresh; start ""
post "$W/fx/android.webm" word0001-aaaa audio/webm "Words" >/dev/null; waitfor word0001-aaaa done
check "after a note is done its word times are made (audio/<stem>.words.json) and indexed (words.sqlite), no backfill needed" 'for _ in $(seq 100); do [[ -n $(ls "$A"/audio/*-phone.words.json 2>/dev/null) ]] && break; sleep 0.1; done; "$PY" - "$A" <<"PY"
import json, sqlite3, sys
from pathlib import Path
a = Path(sys.argv[1]); f = next(a.glob("audio/*-phone.words.json"))
assert [w["w"] for w in json.loads(f.read_text())["words"]] == ["Phone", "note", "text."]
db = sqlite3.connect(a / "words.sqlite")
assert db.execute("SELECT count(*) FROM words WHERE word = ?", ("note",)).fetchone()[0] == 1
PY'
check "word times do not make the note listed twice or touch the daily file" '[[ $(grep -c "^start:" "$DAILY") == 1 && $(curl -s $URL/api/notes | grep -o "word0001-aaaa" | wc -l) == 1 ]]'

# power cut between saving the audio and its state: found again at every start (not only when a state file was unreadable)
stop; fresh; mkdir -p "$A/audio" "$A/phone"
cp "$W/fx/android.webm" "$A/audio/2026-01-02-030405-phone.webm"; : > "$A/audio/2026-01-02-030405-phone.words.json"
start ""
check "audio with no note state at all: a recovered note is queued and transcribed at start; a words.json beside it is not taken for audio" 'waitfor recovered-2026-01-02-030405-phone done 2>/dev/null; for _ in $(seq 100); do [[ -f $A/phone/recovered-2026-01-02-030405-phone.json ]] && grep -q "\"done\"" "$A/phone/recovered-2026-01-02-030405-phone.json" && break; sleep 0.1; done; [[ $(ls "$A/phone" | grep -c "\.json$") == 1 ]] && grep -q "\"status\": \"done\"" "$A/phone/recovered-2026-01-02-030405-phone.json" && [[ -f $A/audio/2026-01-02-030405-phone.webm ]]'

echo; echo "$pass passed, $fail failed"; [[ $fail == 0 ]]
