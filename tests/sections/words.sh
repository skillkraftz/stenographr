#!/usr/bin/env bash
# Section: words (word timings, index, find, export, backfill). Run alone: tests/run-tests.sh words
. "$(dirname "$(readlink -f "$0")")/../lib.sh"
echo "== words"
# The real ffmpeg makes the fixtures and cuts (the fake one ignores its input): a private bin dir before the fakes.
REALFF=$(PATH=${PATH#"$FB":} command -v ffmpeg); REALFP=$(PATH=${PATH#"$FB":} command -v ffprobe)
mkdir -p "$W/realbin"
[[ -n $REALFF ]] || { echo "  FAIL no real ffmpeg (needed to make and cut the wav fixtures)"; exit 1; }
ln -s "$REALFF" "$W/realbin/ffmpeg"; [[ -n $REALFP ]] && ln -s "$REALFP" "$W/realbin/ffprobe"
export PATH=$W/realbin:$PATH
export FAKE_ENGINE_CLEAN_TEXT="money for the list"      # the fake engine's words: 4 words spread over each 15 s segment
mkconf ""
mkdir -p "$A/audio"
mk() { ffmpeg -v error -y -f lavfi -i "sine=frequency=440:duration=$2" -ac 1 -ar 16000 "$A/audio/$1"; }
mk 2026-12-05-125947-phone.wav 20        # two segments (0-15 s, 15-20 s)
mk 2026-12-06-090000-live.wav 3
mk 2026-12-06-100000-call.wav 3          # not Andy's memo kind
mk 2026-12-06-110000-music.wav 3
M1=$A/audio/2026-12-05-125947-phone.wav
sum_audio() { (cd "$A/audio" && cksum *.wav); }
BEFORE=$(sum_audio)

echo "== words AUDIO"
steno words "$M1" > "$W/w.out" 2> "$W/w.err"; echo $? > "$W/rc"
J=$A/audio/2026-12-05-125947-phone.words.json
check "words AUDIO: exit 0, prints the json path, written next to the audio" '[[ $(cat "$W/rc") == 0 && $(cat "$W/w.out") == "$J" && -f $J ]]'
check "json shape: audio, engine, duration, words[{w,s,e}]" '"$PY" - "$J" <<<"import json,sys;d=json.load(open(sys.argv[1]));assert set(d)=={\"audio\",\"engine\",\"duration\",\"words\"} and d[\"engine\"]==\"fake\" and abs(d[\"duration\"]-20)<0.1 and all(set(w)=={\"w\",\"s\",\"e\"} for w in d[\"words\"]) and len(d[\"words\"])==8"'
check "word times: 2nd segment shifted by its offset (15 s), start < end, in order, end <= next start" '"$PY" - "$J" <<<"import json,sys;w=json.load(open(sys.argv[1]))[\"words\"];assert w[0][\"s\"]==0 and w[4][\"w\"]==\"money\" and w[4][\"s\"]==15.0, w;assert all(a[\"s\"]<a[\"e\"]<=b[\"s\"] for a,b in zip(w,w[1:]))"'
check "the audio is untouched" '[[ $(sum_audio) == "$BEFORE" ]]'
steno words "$M1" -o "$W/elsewhere.json" > /dev/null 2>&1; echo $? > "$W/rc"
check "-o writes there, the default file is left as it was" '[[ $(cat "$W/rc") == 0 ]] && cmp -s "$J" "$W/elsewhere.json"'
steno words "$M1" -o "$M1" > /dev/null 2> "$W/w.err"; echo $? > "$W/rc"
check "-o the audio itself: refused, audio unchanged" '[[ $(cat "$W/rc") == 1 && $(sum_audio) == "$BEFORE" ]]'
steno words "$W/nope.wav" > /dev/null 2> "$W/w.err"; echo $? > "$W/rc"
check "a missing file: exit 1, one line" '[[ $(cat "$W/rc") == 1 ]] && ! grep -q Traceback "$W/w.err"'
steno words > /dev/null 2> "$W/w.err"; echo $? > "$W/rc"
check "no arguments: exit 2 and says what to give" '[[ $(cat "$W/rc") == 2 ]] && grep -q "nothing to do" "$W/w.err"'

echo "== tokens -> words"
check "words_from_tokens: space starts a word, pieces and punctuation join it, offset applied, punctuation does not stretch the end" '"$PY" - <<<"
from stenographr.words import words_from_tokens as f
t=[\" No\",\",\",\" pl\",\"ain\",\" be\",\"et\",\"s\"]
ts=[0.64,0.96,1.12,1.2,1.52,1.6,1.68]
du=[0.24,0.4,0.08,0.24,0.08,0.08,0.24]
w=f(t,ts,du,10.0,99)
assert [x[\"w\"] for x in w]==[\"No,\",\"plain\",\"beets\"], w
assert w[0][\"s\"]==10.64 and w[0][\"e\"]==10.88, w
assert w[1][\"s\"]==11.12 and w[1][\"e\"]==11.44, w
assert w[2][\"e\"]==11.92, w
assert f(t,ts,du,0,1.7)[-1][\"e\"]==1.7
assert f(t,ts,[],0,99)[0][\"e\"]==0.72
"'

echo "== index / find"
steno words "$A/audio/2026-12-06-090000-live.wav" > /dev/null 2>&1
steno words --index > "$W/i.out" 2> "$W/i.err"; echo $? > "$W/rc"
check "--index: db in the archive, 2 memos new" '[[ $(cat "$W/rc") == 0 && -f $A/words.sqlite ]] && grep -q "indexed 2 new, 0 already" "$W/i.err"'
steno words --index 2> "$W/i.err" >/dev/null
check "--index again: nothing new (only new files are read)" 'grep -q "indexed 0 new, 2 already" "$W/i.err"'
steno words --find Money > "$W/f.out"; echo $? > "$W/rc"
check "--find: one line per hit, memo + start-end + context, case ignored" '[[ $(cat "$W/rc") == 0 && $(wc -l < "$W/f.out") == 3 ]] && grep -qF "2026-12-05-125947-phone  15.00–" "$W/f.out" && grep -q "money for the list" "$W/f.out" && ! grep -qE "\[[0-9]{2}:[0-9]{2}:[0-9]{2}\]" "$W/f.out"'
steno words --find "list." > "$W/f.out" 2>/dev/null
check "--find ignores punctuation on the query" '[[ $(wc -l < "$W/f.out") == 3 ]]'
steno words --find zebra > "$W/f.out" 2> "$W/f.err"; echo $? > "$W/rc"
check "--find with no hits: exit 1, nothing on stdout" '[[ $(cat "$W/rc") == 1 && ! -s $W/f.out ]]'
mk 2026-12-07-120000-notes.wav 3
steno words "$A/audio/2026-12-07-120000-notes.wav" >/dev/null 2>&1
cp "$J" "$W/j.before"; touch "$J"
steno words --index 2> "$W/i.err" >/dev/null
check "--index: a new file and a changed one are (re)read, the rest skipped; no duplicate rows" 'grep -q "indexed 2 new, 1 already" "$W/i.err" && [[ $(steno words --find money | wc -l) == 4 ]]'
rm "$A/words.sqlite"; steno words --find money > /dev/null 2> "$W/f.err"; echo $? > "$W/rc"
check "--find without an index: exit 1 and says to run --index" '[[ $(cat "$W/rc") == 1 ]] && grep -q "words --index" "$W/f.err"'
steno words --index 2>/dev/null

echo "== export"
steno words --find money --export "$W/cuts" > "$W/e.out" 2> "$W/e.err"; echo $? > "$W/rc"
check "--export: one wav per hit, named word-memo-ms, in DIR" '[[ $(cat "$W/rc") == 0 && $(ls "$W/cuts" | wc -l) == 4 ]] && [[ -f $W/cuts/money-2026-12-05-125947-phone-0015000.wav || -n $(ls "$W/cuts" | grep "^money-2026-12-05-125947-phone-001[45]") ]]'
dur() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1"; }
f1=$(ls "$W/cuts"/money-2026-12-06-090000-live-* | head -1)
check "a cut is the word (0.675 s) plus 0.2 before (clamped at 0) and 0.3 after, snapped by up to 0.1 each way: 0.75-1.3 s" '"$PY" -c "import sys;d=float(sys.argv[1]);assert 0.75<d<1.3,d" "$(dur "$f1")"'
check "the cuts are mono pcm wav" '[[ $(ffprobe -v error -show_entries stream=codec_name,channels -of csv=p=0 "$f1") == pcm_s16le,1 ]]'
steno words --find money --export "$W/cuts-raw" --raw > /dev/null 2>&1
fr=$(ls "$W/cuts-raw"/money-2026-12-06-090000-live-*-raw.wav | head -1)
check "--raw: exactly the word (0.675 s), files end in -raw" '[[ $(ls "$W/cuts-raw" | wc -l) == 4 ]] && "$PY" -c "import sys;d=float(sys.argv[1]);assert 0.66<d<0.69,d" "$(dur "$fr")"'
steno words --find money --export "$W/cuts-pad" --pad-before 0 --pad-after 0.05 > /dev/null 2>&1
fp=$(ls "$W/cuts-pad"/money-2026-12-06-090000-live-* | head -1)
check "--pad-before / --pad-after change the margins (0 and 0.05: about 0.7 s)" '"$PY" -c "import sys;d=float(sys.argv[1]);assert 0.6<d<0.85,d" "$(dur "$fp")"'
steno words --find money --export "$W/cuts-snap" --snap > /dev/null 2>&1
fs=$(ls "$W/cuts-snap"/money-2026-12-06-090000-live-* | head -1)
check "--snap: still one wav per hit, padded length" '[[ $(ls "$W/cuts-snap" | wc -l) == 4 ]] && "$PY" -c "import sys;d=float(sys.argv[1]);assert 0.75<d<1.3,d" "$(dur "$fs")"'
check "default export is not snapped: the live memo hit starts exactly 0.2 s before the word (clamped to 0) and is 0.975 s long" '"$PY" -c "import sys;d=float(sys.argv[1]);assert abs(d-0.975)<0.003,d" "$(dur "$f1")"'
steno words --find money --export "$W/cuts" > /dev/null 2> "$W/e.err"
check "--export again: existing cuts are left as they are, none added" '[[ $(ls "$W/cuts" | wc -l) == 4 ]] && grep -q "exists" "$W/e.err"'
check "the audio is still untouched" '[[ $(sum_audio | grep -v notes) == "$BEFORE" ]]'
steno words --export "$W/x" > /dev/null 2> "$W/e.err"; echo $? > "$W/rc"
check "--export without --find: exit 2" '[[ $(cat "$W/rc") == 2 && ! -e $W/x ]]'

echo "== snap"
# 0-1 s tone, a 40 ms gap at 1.00-1.04 s, tone again: a boundary asked at 0.95 (and 1.08) moves into the gap
"$PY" - "$W/gap.wav" <<'EOF'
import sys, numpy as np, wave
sr = 16000; t = np.arange(sr * 2) / sr
a = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
a[int(1.00 * sr):int(1.04 * sr)] = 0
w = wave.open(sys.argv[1], "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
w.writeframes((a * 32767).astype("<i2").tobytes()); w.close()
EOF
check "snap: moves a boundary within 100 ms to the quiet gap; far from it, or in a flat signal, the nearest point to the request" '"$PY" - "$W/gap.wav" <<<"
import sys,wave,numpy as np
from stenographr.words import snap, cut_bounds
w=wave.open(sys.argv[1]);a=np.frombuffer(w.readframes(w.getnframes()),dtype=\"<i2\").astype(np.float32)/32767
for t in (0.95,1.0,1.08): assert 1.0<=snap(a,t)<=1.04, (t,snap(a,t))
assert abs(snap(a,1.5)-1.5)<=0.1 and snap(a,1.5)!=snap(a,0.5)
z=np.zeros(32000,dtype=np.float32); assert abs(snap(z,1.0)-1.0)<=0.005
assert cut_bounds(a,0.95,1.9,raw=True)==(0.95,1.9)
x,y=cut_bounds(a,0.95,1.5); assert abs(x-0.75)<1e-9 and abs(y-1.8)<1e-9, (x,y)
x,y=cut_bounds(a,0.05,1.9); assert x==0.0 and y==2.0, (x,y)
x,y=cut_bounds(a,0.95,1.5,0.5,0.0); assert abs(x-0.45)<1e-9 and y==1.5, (x,y)
x,y=cut_bounds(a,0.95,1.5,snapped=True); assert 0.65<=x<=0.85 and 1.7<=y<=1.9 and (x,y)!=(0.75,1.8), (x,y)
x,y=cut_bounds(a,0.95,1.9,snapped=True); assert 0.65<=x<=0.85 and 1.9<=y<=2.0, (x,y)
x,y=cut_bounds(a,0.05,0.5,snapped=True); assert x>=0.0 and 0.5<y<=0.9
assert cut_bounds(a,1.0,1.01,0,0,snapped=True)==(1.0,1.01)
"'
echo "x" > /dev/null

echo "== backfill"
rm -f "$A"/audio/*.words.json "$A/words.sqlite"
mk 2026-12-08-080000-type.wav 3
steno words --backfill > "$W/b.out" 2> "$W/b.err"; echo $? > "$W/rc"
check "--backfill: word times for phone/live/type/notes memos only (never call, music), then the index" '[[ $(cat "$W/rc") == 0 && $(ls "$A/audio" | grep -c "words.json$") == 4 ]] && [[ ! -e $A/audio/2026-12-06-100000-call.words.json && ! -e $A/audio/2026-12-06-110000-music.words.json ]] && grep -q "indexed 4 new" "$W/b.err"'
rm "$A/audio/2026-12-08-080000-type.words.json"; echo keep > "$A/audio/2026-12-06-090000-live.words.json"
steno words --backfill > /dev/null 2> "$W/b.err"
check "--backfill again: only the memo that has none is done" 'grep -q "^1 memos without" "$W/b.err" && [[ $(cat "$A/audio/2026-12-06-090000-live.words.json") == keep ]] && grep -q "not indexed" "$W/b.err"'
check "the audio is still untouched" '[[ $(sum_audio | grep -c .) == 6 ]] && [[ $(sum_audio | grep -v "type.wav\|notes.wav" | sort) == $(echo "$BEFORE" | sort) ]]'
check "nothing but audio, words.json, words.sqlite is added to the archive audio folder" '[[ -z $(ls -A "$A/audio" | grep -v "\.wav$\|\.words\.json$") ]]'

echo; echo "$pass passed, $fail failed"; [[ $fail == 0 ]]
