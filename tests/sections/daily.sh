#!/usr/bin/env bash
# Section: daily. Run alone: tests/run-tests.sh daily
. "$(dirname "$(readlink -f "$0")")/../lib.sh"
echo "== daily file: crash-safe replace, no lost append"
"$PY" - <<'PY' > "$W/d.out" 2>&1
import datetime as dt, os, threading, tempfile
from pathlib import Path
from stenographr import daily
d = Path(tempfile.mkdtemp()); p = d / "steno-2026-01-01.txt"
t = dt.datetime(2026, 1, 1, 10, 0, 0)
failed = daily.block_text(t, "phone", "x", "audio/a.opus", [], 3, daily.failed("engine failed"))
good = daily.block_text(t, "phone", "x", "audio/a.opus", [(t, "hello")], 3, daily.ok())
other = "clip: pointer\n"
p.write_text(other + failed)
before = p.read_bytes()
# 1. a crash in os.replace leaves the original byte for byte, and no temp file behind
real = os.replace
def boom(*a, **k): raise OSError("simulated crash")
os.replace = boom
try: daily.replace_failed_block(p, "phone", "audio/a.opus", good); print("CRASH: no raise")
except OSError: print("CRASH: raised")
os.replace = real
print("CRASH-INTACT:", p.read_bytes() == before, sorted(x.name for x in d.iterdir()) == [p.name])
# 2. it works; mode kept readable, no temp left
print("REPLACE:", daily.replace_failed_block(p, "phone", "audio/a.opus", good), p.read_text() == other + good, sorted(x.name for x in d.iterdir()) == [p.name])
print("NONE:", daily.replace_failed_block(p, "phone", "audio/a.opus", good), daily.replace_failed_block(d / "nope.txt", "phone", "a", good))
# 3. appends racing with replaces are never lost
p.write_text(other + failed)
N = 200; stop = False
def appender():
    for i in range(N): daily.append_line(p, f"line {i}\n")
def replacer():
    while not stop:
        daily.replace_failed_block(p, "phone", "audio/a.opus", failed)       # same text back: rewrites the file each time
th = threading.Thread(target=appender); rp = threading.Thread(target=replacer); rp.start(); th.start(); th.join(); stop = True; rp.join()
lines = p.read_text().splitlines()
print("RACE:", [f"line {i}" for i in range(N)] == [l for l in lines if l.startswith("line ")])
# 4. two sessions creating the same new file: its header is written once
import time, stenographr.log as L
hp = d / "steno-2026-01-02.txt"; real_exists = Path.exists
def slow_exists(self, *a, **k):
    r = real_exists(self, *a, **k)
    if self == hp: time.sleep(0.3)                 # the other writer gets in between the check and the write
    return r
Path.exists = slow_exists
def start(): daily.Session(L.Log(d / "x.log"), "t", [(hp, "# header")], t, "notes", "w", None)
ths = [threading.Thread(target=start) for _ in range(2)]
[x.start() for x in ths]; [x.join() for x in ths]
Path.exists = real_exists
print("HEADER-ONCE:", hp.read_text().count("# header"))
# 5. a replace keeps the file's mode; a temp file left by a crashed run is removed
p.write_text(other + failed); os.chmod(p, 0o600)
stale = d / f".{p.name}.99999.tmp"; stale.write_text("junk")
daily.replace_failed_block(p, "phone", "audio/a.opus", good)
print("MODE:", oct(p.stat().st_mode & 0o777), "STALE-GONE:", not stale.exists())
PY
check "a crash in os.replace leaves the daily file untouched and no temp file" 'grep -qx "CRASH: raised" "$W/d.out" && grep -qx "CRASH-INTACT: True True" "$W/d.out"'
check "replace swaps the FAILED block; a missing block or file returns False" 'grep -qx "REPLACE: True True True" "$W/d.out" && grep -qx "NONE: False False" "$W/d.out"'
check "appends racing with replaces are all kept, in order" 'grep -qx "RACE: True" "$W/d.out"'
check "two sessions creating one daily file write its header once" 'grep -qx "HEADER-ONCE: 1" "$W/d.out"'
check "a replace keeps the file mode and removes a stale temp file" 'grep -qx "MODE: 0o600 STALE-GONE: True" "$W/d.out"'
echo; echo "$pass passed, $fail failed"; [[ $fail == 0 ]]
