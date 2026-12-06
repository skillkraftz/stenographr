#!/usr/bin/env bash
# Section: srt. Run alone: tests/run-tests.sh srt
. "$(dirname "$(readlink -f "$0")")/../lib.sh"
echo "== .txt -> .srt"
cat > "$W/t.txt" <<'EOF'
# t · recorded 2026-11-08 06:38 · 01:00:00
source: /x/t.mp4
engine: fake (cpu) · transcribed 2026-11-08 10:00

[00:00:00 → 00:00:03 | 06:38:20] First line, with → arrow
[00:00:04 → 00:00:04 | 06:38:24] Zero length
[01:02:05 → 01:02:09 | 07:40:25] Over an hour
EOF
steno srt "$W/t.txt" >/dev/null
cat > "$W/t.srt.exp" <<'EOF'
1
00:00:00,000 --> 00:00:03,000
First line, with → arrow

2
00:00:04,000 --> 00:00:05,000
Zero length

3
01:02:05,000 --> 01:02:09,000
Over an hour
EOF
check "srt content"             'diff "$W/t.srt" "$W/t.srt.exp"'
steno srt "$W/t.txt" >/dev/null
echo stale > "$W/t.srt"
steno srt "$W/t.txt" > "$W/srt.out"
check "srt twice: one file, replaced (stale content gone), path printed, no temp left" '[[ ! -e $W/t-2.srt ]] && [[ $(ls "$W" | grep -c "^t.*\.srt$") == 1 ]] && diff "$W/t.srt" "$W/t.srt.exp" >/dev/null && [[ $(cat "$W/srt.out") == "$W/t.srt" ]] && [[ -z $(ls -A "$W" | grep "\.tmp$") ]]'
check "clip does not write srt" '[[ -z $(find "$OUT" "$A" -name "*.srt") ]]'

echo "== srt refuses what it must not touch"
cp "$W/t.srt" "$W/keep.srt"
steno srt "$W/keep.srt" > "$W/srt.out" 2> "$W/srt.err"; echo $? > "$W/rc"
check "srt FILE.srt: exit 1, the file is left as it was (it used to be replaced by an empty one)" '[[ $(cat "$W/rc") == 1 ]] && cmp -s "$W/keep.srt" "$W/t.srt" && grep -q "already an .srt" "$W/srt.err"'
printf '# x\n\n(no audio)\n' > "$W/none.txt"
steno srt "$W/none.txt" > "$W/srt.out" 2> "$W/srt.err"; echo $? > "$W/rc"
check "a transcript without timed lines: exit 1, says so, no empty .srt written" '[[ $(cat "$W/rc") == 1 && ! -e $W/none.srt ]] && grep -q "no timed lines" "$W/srt.err"'
printf '\377\376 not text' > "$W/bin.txt"
steno srt "$W/bin.txt" > "$W/srt.out" 2> "$W/srt.err"; echo $? > "$W/rc"
check "a file that is not UTF-8 text: exit 1, one line, no traceback" '[[ $(cat "$W/rc") == 1 && ! -e $W/bin.srt ]] && ! grep -q Traceback "$W/srt.err" && [[ $(grep -c . "$W/srt.err") == 1 ]]'
steno srt "$W/missing.txt" > /dev/null 2>&1; echo $? > "$W/rc"
check "a missing file: exit 1" '[[ $(cat "$W/rc") == 1 ]]'


echo; echo "$pass passed, $fail failed"; [[ $fail == 0 ]]
