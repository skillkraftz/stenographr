#!/usr/bin/env bash
# Section: names (the names list: misheard names written right in every final text). Run alone: tests/run-tests.sh names
. "$(dirname "$(readlink -f "$0")")/../lib.sh"
. "$HERE/lib-dictation.sh"
echo "== names"
NF=$W/names.toml                       # next to the config file in use
list() { printf '"Quillbox" = ["quill box", "quilt box"]\n"Blue Finch" = ["blue pinch"]\n' > "$NF"; }
SAID="We tried Quilt-Box's button and the blue pinch."
RIGHT="We tried Quillbox's button and the Blue Finch."

echo "== matching"
check "whole words, any case, hyphen = space, punctuation and 's kept, longest first, nothing inside other words or contractions" '"$PY" - <<<"
from stenographr.names import apply
n={\"Quillbox\":[\"quill box\",\"quilt box\"],\"Ann\":[\"an\"],\"Zed\":[\"quill\"],\"Orbit Nine\":[\"or bit\",\"or bit nine\"],\"Don Lee\":[\"don\"],\"New Oakdale\":[\"oakdale\"]}
for said,want in ((\"Quill Box, quill-box and QUILT  BOX.\",\"Quillbox, Quillbox and Quillbox.\"),
                  (\"the quill box\x27s lid (quill box’s)\",\"the Quillbox\x27s lid (Quillbox’s)\"),
                  (\"a quill and a quill box\",\"a Zed and a Quillbox\"),
                  (\"quill boxes, squill box\",\"Zed boxes, squill box\"),
                  (\"quill, box\",\"Zed, box\"),
                  (\"an analyst, can an\x27t\",\"Ann analyst, can an\x27t\"),
                  (\"Or bit nine, or bit\",\"Orbit Nine, Orbit Nine\"),
                  (\"don\x27t ask don; \x27don\x27\",\"don\x27t ask Don Lee; \x27Don Lee\x27\"),
                  (\"New Oakdale and oakdale\",\"New Oakdale and New Oakdale\"),
                  (\"quillbocks and quil box\",\"quillbocks and quil box\")):
    assert apply(said,n)==want,(said,apply(said,n),want)
assert apply(\"same\",{})==\"same\"
assert apply(\"a box\",{\"A\":[\"box\"],\"B\":[\"box\"]})==\"a box\"
"'

check "an optional plural s after a variant is kept (dash beams -> dashbeams); a longer word is not touched (dash beamer, dash beaming)" '"$PY" - <<<"
from stenographr.names import apply
n={\"dashbeam\":[\"dash beam\"],\"Tailscale\":[\"tail scale\"],\"Skillkraftz\":[\"skill crafts\",\"skill craft\"]}
for said,want in ((\"dash beams and Dash Beam\x27s\",\"dashbeams and dashbeam\x27s\"),
                  (\"dash beamer, dash beaming\",\"dash beamer, dash beaming\"),
                  (\"my tail scales\",\"my Tailscales\"),
                  (\"skill crafts and skill craft\",\"Skillkraftz and Skillkraftz\")):
    assert apply(said,n)==want,(said,apply(said,n),want)
"'

echo "== CLI"
fresh; rm -f "$NF"
steno names > "$W/n.out" 2> "$W/n.err"; echo $? > "$W/rc"
check "names with no file: exit 0, nothing listed, no file made" '[[ $(cat "$W/rc") == 0 && ! -s $W/n.out && ! -e $NF ]]'
steno names add Quillbox "quill box" "quilt box" > /dev/null && steno names add "Blue Finch" "blue pinch" > /dev/null; echo $? > "$W/rc"
check "add: writes names.toml next to the config, list shows both" '[[ $(cat "$W/rc") == 0 && -f $NF ]] && [[ $(steno names) == "$(printf "Quillbox: quill box, quilt box\nBlue Finch: blue pinch")" ]]'
steno names add quillbox "Quill-Box" "kwil box" > /dev/null
check "add to an existing name: one entry, no duplicate variant (case/hyphen)" '[[ $(steno names | head -1) == "quillbox: quill box, quilt box, kwil box" && $(steno names | wc -l) == 2 ]]'
steno names add Other "blue pinch" > /dev/null 2> "$W/n.err"; echo $? > "$W/rc"
check "add a variant that belongs to another name: refused, file unchanged" '[[ $(cat "$W/rc") == 1 ]] && grep -q "already belongs" "$W/n.err" && ! grep -q Other "$NF"'
steno names add Quillbox "quill box" > /dev/null; steno names remove "KWIL box" > /dev/null
check "remove one variant" '[[ $(steno names | head -1) == "Quillbox: quill box, quilt box" ]]'
steno names remove "blue finch" > /dev/null
check "remove a name" '[[ $(steno names | wc -l) == 1 ]]'
steno names remove nothing > /dev/null 2>&1; echo $? > "$W/rc"
check "remove something unknown: exit 1" '[[ $(cat "$W/rc") == 1 ]]'
steno names add 'Say "Hi" \o/' 'say hi o' > /dev/null
check "quotes and backslashes survive the file" '[[ $(steno names test "so say hi o now") == '\''so Say "Hi" \o/ now'\'' ]]'
list
check "test TEXT shows what would be written" '[[ $(steno names test "$SAID") == "$RIGHT" ]]'
check "no temp files left" '[[ -z $(ls -A "$W" | grep "\.tmp$") ]]'
printf '"Quillbox" = "quill box"\n' > "$NF"; cp "$NF" "$W/broken"
steno names add X y > /dev/null 2> "$W/n.err"; echo $? > "$W/rc"
check "a broken file: add refuses and leaves it as it is" '[[ $(cat "$W/rc") == 1 ]] && cmp -s "$NF" "$W/broken" && ! grep -q Traceback "$W/n.err"'
mkdir -p "$W/other"; cp "$W/config.toml" "$W/other/config.toml"; printf '"Elsewhere" = ["else where"]\n' > "$W/other/names.toml"
check "--config picks the names file of that folder" '[[ $(steno --config "$W/other/config.toml" names test "else where") == Elsewhere ]]'

echo "== clip"
fresh; list; export FAKE_ENGINE_TEXT="$SAID"
V=$(mkvid 20261101_101010.mp4)
steno clip "$V" > /dev/null 2>&1; echo $? > "$W/rc"
check "clip: the transcript has the names written right" '[[ $(cat "$W/rc") == 0 ]] && grep -qF "$RIGHT" "$V.txt" && ! grep -qi "quilt" "$V.txt"'
fresh; rm -f "$NF"; rm -f "$V.txt"
steno clip "$V" > /dev/null 2>&1
check "no names file: the text is as heard" 'grep -qF "$SAID" "$V.txt"'
fresh; rm -f "$V.txt"; echo 'not toml [' > "$NF"; V2=$(mkvid 20261101_111111.mp4); rm -f "$V2.txt"
steno clip "$V" "$V2" > /dev/null 2>&1; echo $? > "$W/rc"
check "a broken names file: both transcripts written as heard, exit 0, logged once" '[[ $(cat "$W/rc") == 0 ]] && grep -qF "$SAID" "$V.txt" && grep -qF "$SAID" "$V2.txt" && [[ $(grep -c "ERROR names " "$LOG") == 1 ]]'
unset FAKE_ENGINE_TEXT

echo "== notes, live"
dfresh; list
nstart "$W/nt" FAKE_PW_CHUNKS=1 FAKE_ENGINE_TEXT="$SAID"; nwait 1; nstop
check "notes: terminal, notes file and daily file have the names" 'grep -qF "$RIGHT" "$W/notes.out" && grep -qF "$RIGHT" "$DAILY" && grep -qF "$RIGHT" "$W/nt"/steno-*.txt && ! grep -qi quilt "$DAILY"'
dfresh; list; mkdir -p "$W/gate"
( export FAKE_PW_GATE=$W/gate FAKE_ENGINE_TEXT="quill box" FAKE_ENGINE_CLEAN_TEXT="$SAID" FAKE_ENGINE_CLEAN_SECONDS=100; "$PY" -c "$LPRE
s = start()
wait(lambda: s.phrases)
s.request_stop(); s.record_thread.join(10)
s.clean()
s.deliver('copy')
" ) > "$W/core.out" 2>&1
check "live: the clean text (daily file, clipboard) has the names, the preview line too" '[[ $(cat "$W/clip") == "$RIGHT " ]] && grep -A1 "^clean:" "$DAILY" | grep -qF "$RIGHT" && grep -qE "^$TS Quillbox$" "$DAILY"'

echo "== phone"
fresh; rm -f "$NF"; head -c 3000 /dev/urandom > "$W/note.webm"; export FAKE_FF_SECONDS=2
export FAKE_ENGINE_CLEAN_TEXT="$SAID"
( exec "$PY" -m stenographr.cli phone --port 0 ) > "$W/srv.out" 2> "$W/srv.err" & SPID=$!
waitfor 'grep -q "listening on" "$W/srv.out"' 200
URL=http://127.0.0.1:$(grep -o ':[0-9]*  ' "$W/srv.out" | tr -d ': ')
note() {       # note ID: upload and wait for it; prints its text
  sleep 1.1    # two notes that start in the same second would share one note-file name
  curl -s -o /dev/null -X POST --data-binary "@$W/note.webm" -H "Content-Type: audio/webm" -H "X-Note-Id: $1" -H "X-Duration: 2" "$URL/api/notes"
  waitfor 'grep -q "'"$1"' finish:" "$LOG"' 600      # logged last: after the state, the daily block and the note file
  curl -s "$URL/api/notes" | "$PY" -c 'import sys,json; print(next(n["text"] for n in json.load(sys.stdin) if n["id"]==sys.argv[1]))' "$1"
}
check "phone, no names file yet: as heard" '[[ $(note aaaaaaaa-0001) == "$SAID" ]]'
list
check "the file appears while the server runs: the next note has the names (list, daily file, note file)" '[[ $(note aaaaaaaa-0002) == "$RIGHT" ]] && grep -qF "$RIGHT" "$DAILY" && grep -rqF "$RIGHT" "$A/phone/$(date +%F)"'
printf '"Robin" = ["blue pinch"]\n' > "$NF"
check "a changed file is read again" '[[ $(note aaaaaaaa-0003) == *"the Robin."* ]]'
echo 'broken [' > "$NF"
check "a broken file: the note is not lost or changed" '[[ $(note aaaaaaaa-0004) == "$SAID" && $(note aaaaaaaa-0005) == "$SAID" ]]'
check "... and logged once, not once per note" '[[ $(grep -c "ERROR names " "$LOG") == 1 ]]'
kill $SPID; wait $SPID 2>/dev/null

echo "== words and about"
REALFF=$(PATH=${PATH#"$FB":} command -v ffmpeg)
fresh; list; echo '"Dashbeam" = ["dash beam"]' >> "$NF"; mkdir -p "$A/audio" "$W/realbin"; ln -sf "$REALFF" "$W/realbin/ffmpeg"
export PATH=$W/realbin:$PATH FAKE_ENGINE_CLEAN_SECONDS=100
memo() { ffmpeg -v error -y -f lavfi -i "sine=frequency=440:duration=8" -ac 1 -ar 16000 "$A/audio/$1.wav"
         FAKE_ENGINE_CLEAN_TEXT="$2" steno words "$A/audio/$1.wav" > /dev/null 2>&1; }
memo 2026-12-01-090000-phone "I opened quilt box today. Nothing else."
memo 2026-12-02-090000-phone "Quillbox works now."
memo 2026-12-03-090000-phone "The quill is in the box."
memo 2026-12-04-090000-phone "Ask the blue pinch people."
memo 2026-12-05-090000-phone "Hear the dash beams ring."
steno words --index > /dev/null 2>&1
check "words.json and the index keep what was heard" 'grep -q "\"quilt\"" "$A/audio/2026-12-01-090000-phone.words.json" && ! grep -q Quillbox "$A/audio/2026-12-01-090000-phone.words.json" && [[ $(steno words --find quilt | wc -l) == 1 && $(steno words --find quillbox | wc -l) == 1 ]]'
steno about quillbox > "$W/a.out" 2> "$W/a.err"
check "about by the right name finds the heard one and the right one, not two separate words; text shows the name" 'grep -q "2026-12-01 09:00  phone  (1 mention)" "$W/a.out" && grep -q "I opened Quillbox today." "$W/a.out" && grep -q "2026-12-02" "$W/a.out" && ! grep -q "2026-12-03" "$W/a.out"'
steno about "quilt box" > "$W/a.out" 2>/dev/null
check "about by the heard name finds both too" 'grep -q "2026-12-01" "$W/a.out" && grep -q "2026-12-02" "$W/a.out"'
steno about finch > "$W/a.out" 2>/dev/null
check "about by one word of a two-word name" 'grep -q "2026-12-04" "$W/a.out" && grep -q "Blue Finch people" "$W/a.out"'
steno about dashbeam > "$W/a.out" 2>/dev/null
check "a plural s after a heard name: about the right spelling finds \"dash beams\", shown as Dashbeams" 'grep -q "2026-12-05" "$W/a.out" && grep -q "Hear the Dashbeams ring" "$W/a.out"'
steno about box > "$W/a.out" 2>/dev/null
check "about by a heard word still finds it" 'grep -q "2026-12-01" "$W/a.out" && grep -q "2026-12-03" "$W/a.out"'
steno about quillbox --clips "$W/clips" > "$W/a.out" 2>/dev/null; echo $? > "$W/rc"
check "clips are still cut at the heard words' times" '[[ $(cat "$W/rc") == 0 && $(ls "$W/clips" | wc -l) == 2 ]]'

echo; echo "$pass passed, $fail failed"; [[ $fail == 0 ]]
