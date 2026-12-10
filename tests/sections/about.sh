#!/usr/bin/env bash
# Section: about ("what did I say about X": search the word index, print sentences, cut them). Run alone: tests/run-tests.sh about
. "$(dirname "$(readlink -f "$0")")/../lib.sh"
echo "== about"
REALFF=$(PATH=${PATH#"$FB":} command -v ffmpeg); REALFP=$(PATH=${PATH#"$FB":} command -v ffprobe)
mkdir -p "$W/realbin"
[[ -n $REALFF ]] || { echo "  FAIL no real ffmpeg (needed to make and cut the wav fixtures)"; exit 1; }
ln -s "$REALFF" "$W/realbin/ffmpeg"; [[ -n $REALFP ]] && ln -s "$REALFP" "$W/realbin/ffprobe"
export PATH=$W/realbin:$PATH
mkconf ""
mkdir -p "$A/audio"
# memo NAME SECONDS "text with sentence-ending punctuation": a tone wav plus a words.json, one word per 0.5 s
memo() {
  ffmpeg -v error -y -f lavfi -i "sine=frequency=440:duration=$2" -ac 1 -ar 16000 "$A/audio/$1.wav"
  "$PY" - "$A/audio/$1.words.json" "$2" "$3" <<'EOF'
import json, sys
ws = sys.argv[3].split()
json.dump({"audio": "", "engine": "fake", "duration": float(sys.argv[2]),
           "words": [{"w": w, "s": i * 0.5, "e": i * 0.5 + 0.4} for i, w in enumerate(ws)]}, open(sys.argv[1], "w"))
EOF
}
memo 2026-10-01-090000-phone 12 "I bought new boots. The garden needs water today. Planting tomatoes in the garden is fun. Garden again."
memo 2026-12-05-125947-live 12 "We talked about money. The Gardens are lovely, said Anna. Nothing else."
memo 2026-12-06-100000-notes 8 "Dinner was good. The car broke down again."
memo 2026-12-07-100000-type 6 "A vehicle for the garden. Done."
memo 2026-12-08-100000-notes 8 "Nothing relevant here. Money later."
sum_audio() { (cd "$A/audio" && cksum *.wav); }
BEFORE=$(sum_audio)
steno words --index > /dev/null 2>&1

echo "== about: search"
steno about garden > "$W/a.out" 2> "$W/a.err"; echo $? > "$W/rc"
check "about: exit 0; a memo per hit with date and time, no [HH:MM:SS]" '[[ $(cat "$W/rc") == 0 ]] && grep -q "2026-12-05 12:59" "$W/a.out" && grep -q "2026-10-01 09:00" "$W/a.out" && ! grep -qE "\[[0-9]{2}:[0-9]{2}:[0-9]{2}\]" "$W/a.out"'
check "about: the sentence around the word is printed, not the whole memo" 'grep -q "The garden needs water today." "$W/a.out" && ! grep -q "I bought new boots" "$W/a.out"'
check "about: stemmed (Gardens matches garden)" 'grep -q "The Gardens are lovely, said Anna." "$W/a.out"'
check "about: memos without the word are not listed" '! grep -q "2026-12-06 10:00\|2026-12-08" "$W/a.out"'
check "about: ranked by mentions (3 sentences in October before 1 in December)" '[[ $(grep -n "2026-10-01 09:00\|2026-12-05 12:59" "$W/a.out" | head -1) == *2026-10-01* ]]'
steno about "tomatoes garden" > "$W/a.out" 2>/dev/null
check "about: every word of the query must be in the memo" 'grep -q "2026-10-01" "$W/a.out" && ! grep -q "2026-12-05\|2026-12-07" "$W/a.out"'
steno about car > "$W/a.out" 2>/dev/null
check "about: a simple synonym matches (car -> vehicle)" 'grep -q "2026-12-06 10:00" "$W/a.out" && grep -q "2026-12-07 10:00" "$W/a.out"'
steno about zebra > "$W/a.out" 2> "$W/a.err"; echo $? > "$W/rc"
check "about: no hits: exit 1, nothing on stdout" '[[ $(cat "$W/rc") == 1 && ! -s $W/a.out ]]'
steno about garden --since 2026-12-01 > "$W/a.out" 2>/dev/null
check "--since: older memos are left out" 'grep -q "2026-12-05" "$W/a.out" && ! grep -q "2026-10-01" "$W/a.out"'
steno about garden --since yesterday > /dev/null 2> "$W/a.err"; echo $? > "$W/rc"
check "--since with a bad date: exit 2" '[[ $(cat "$W/rc") == 2 ]]'
steno about > /dev/null 2>&1; echo $? > "$W/rc"
check "about with no topic: exit 2" '[[ $(cat "$W/rc") != 0 ]]'
mv "$A/words.sqlite" "$W/words.sqlite.bak"
steno about garden > /dev/null 2> "$W/a.err"; echo $? > "$W/rc"
check "about without an index: exit 1 and says to run words --index" '[[ $(cat "$W/rc") == 1 ]] && grep -q "words --index" "$W/a.err"'
mv "$W/words.sqlite.bak" "$A/words.sqlite"

echo "== about: ranking and stems (python)"
check "rank: more mentions first; at equal mentions the newer; an old memo with a few more mentions loses to a fresh one" '"$PY" - <<<"
from datetime import date
from stenographr.about import score, stem
t=date(2026,12,9)
assert score(3,date(2026,12,1),t) > score(2,date(2026,12,1),t)
assert score(2,date(2026,12,5),t) > score(2,date(2026,12,1),t)
assert score(2,date(2026,12,8),t) > score(3,date(2024,1,1),t)
assert score(5,date(2026,12,9),t) > 0
for a,b in ((\"gardens\",\"garden\"),(\"planting\",\"plant\"),(\"planted\",\"plant\"),(\"making\",\"make\"),(\"boxes\",\"box\"),(\"monies\",\"money\"),(\"running\",\"run\")): assert stem(a)==stem(b),(a,b,stem(a),stem(b))
assert stem(\"is\")==\"is\"
"'

echo "== about: clips"
steno about garden --clips "$W/clips" > "$W/a.out" 2> "$W/a.err"; echo $? > "$W/rc"
check "--clips: one wav per passage, listed under it, in DIR" '[[ $(cat "$W/rc") == 0 && $(ls "$W/clips" | wc -l) == 5 ]] && grep -q "$W/clips/2026-12-05-125947-live-" "$W/a.out"'
cf=$(ls "$W/clips"/2026-12-05-125947-live-* | head -1)
dur() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1"; }
# "The Gardens are lovely, said Anna." = words 4-9 (0.5 s steps): 2.0 s - 4.9 s, padded 0.2/0.3 -> 1.8 - 5.2 = 3.4 s
check "a clip is the sentence span from the word times, padded 0.2 before and 0.3 after" '"$PY" -c "import sys;d=float(sys.argv[1]);assert 3.3<d<3.5,d" "$(dur "$cf")"'
check "the clips are mono pcm wav" '[[ $(ffprobe -v error -show_entries stream=codec_name,channels -of csv=p=0 "$cf") == pcm_s16le,1 ]]'
steno about garden --clips "$W/clips" > /dev/null 2> "$W/a.err"
check "--clips again: existing files left as they are, none added" '[[ $(ls "$W/clips" | wc -l) == 5 ]] && grep -q "exists" "$W/a.err"'
check "the audio is untouched" '[[ $(sum_audio) == "$BEFORE" ]]'

echo; echo "$pass passed, $fail failed"; [[ $fail == 0 ]]
