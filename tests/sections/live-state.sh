#!/usr/bin/env bash
# Section: live-state. Run alone: tests/run-tests.sh live-state
. "$(dirname "$(readlink -f "$0")")/../lib.sh"
. "$HERE/lib-dictation.sh"
echo "== live state machine (no screen, no recorder)"
dfresh
lpy <<'PY' > "$W/st.out" 2>&1
import itertools
from stenographr.live_state import LiveState, Phase, TRANSITIONS, IllegalTransition
from stenographr.live_flow import LiveFlow

def at(*path):                                     # a state that went through `path`
    s = LiveState()
    for p in path: s.go(p)
    return s

# 1. the table: every pair is either allowed (and works) or raises
bad = []
for a, b in itertools.product(Phase, Phase):
    s = LiveState(); s.phase = a
    try:
        s.go(b); ok = True
    except IllegalTransition:
        ok = False
    if ok != (b in TRANSITIONS[a]) or (ok and s.phase != b) or (not ok and s.phase != a): bad.append((a, b))
print("TABLE-BAD:", bad)
print("ERROR-IS-THE-END:", TRANSITIONS[Phase.ERROR] == frozenset())
# 2. the whole happy path of a loop, and of a popup, is in the table
at(Phase.READY, Phase.RECORDING, Phase.STOPPING, Phase.CLEANING, Phase.REVIEW, Phase.READY)
at(Phase.RECORDING, Phase.STOPPING, Phase.CLEANING, Phase.REVIEW, Phase.PICKING, Phase.REVIEW, Phase.ERROR)
print("PATHS: ok")
# 3. no skipping: Stop only from recording, cleaning only after a recording, review only after cleaning
print("NO-SKIP:", all(b not in TRANSITIONS[a] for a, b in [(Phase.READY, Phase.STOPPING), (Phase.READY, Phase.REVIEW),
      (Phase.RECORDING, Phase.REVIEW), (Phase.STOPPING, Phase.REVIEW), (Phase.CLEANING, Phase.READY)]))
# 4. the live text: partials are taken while recording AND stopping, not before or after
for ph, want in ((Phase.STARTING, False), (Phase.READY, False), (Phase.RECORDING, True), (Phase.STOPPING, True), (Phase.CLEANING, False), (Phase.REVIEW, False)):
    s = LiveState(); s.phase = ph
    took = s.set_partial("x")
    print(f"PARTIAL-{ph}:", "taken" if took and s.partial == "x" else "ignored" if not took and s.partial == "" else "WRONG", "want", "taken" if want else "ignored")
# 5. a finished line takes the stale partial (of the line it finished) away: never "one two two" on screen
s = at(Phase.RECORDING); s.add_phrase("one"); s.set_partial("two"); s.add_phrase("two")
print("STALE-PARTIAL:", s.lines, repr(s.partial))

# 6. the flow, with a fake screen: after Stop the last line and the cleared partial still reach the screen
from stenographr.config import load
from stenographr.log import Log
cfg = load(); log = Log(cfg.archive / "steno.log")
class View:
    def __init__(self): self.drawn = []
    def render_live(self, lines, partial): self.drawn.append((list(lines), partial))
view = View()
flow = LiveFlow(cfg, log, "cpu", True, view)
flow.state.go(Phase.RECORDING)
flow.add_phrase("one"); flow.set_partial("two")
flow.state.go(Phase.STOPPING)
flow.add_phrase("two"); flow.set_partial("")
print("STOPPING-DRAWN:", view.drawn[-2:], flow.phase)
flow.state.go(Phase.CLEANING)
n = len(view.drawn); flow.set_partial("late")
print("AFTER-STOP-IGNORED:", len(view.drawn) == n)

# 7. STENO_STRICT unset: an illegal move is logged and ignored, never raised; STENO_STRICT=1 raises
import os
class L:
    def __init__(self): self.w = []
    def warn(self, name, msg): self.w.append((name, msg))
lg = L(); s = LiveState(lg); s.go(Phase.READY)
os.environ.pop("STENO_STRICT", None)
r = s.go(Phase.REVIEW)
print("LENIENT:", r, s.phase, lg.w)
os.environ["STENO_STRICT"] = "1"
try: s.go(Phase.REVIEW); print("STRICT: no raise")
except IllegalTransition: print("STRICT: raised", s.phase, len(lg.w))
# 8. a failed delivery goes back to Review (all buttons, error in the status), the take stays; the next choice works
class V2:
    def __init__(self): self.st = []; self.b = []; self.exited = False
    def status(self, t): self.st.append(t)
    def buttons(self, *ids): self.b.append(ids)
    def exit(self): self.exited = True
    def last(self, t): pass
    def clear_log(self): pass
class FS:
    done = False
    def __init__(self, fail): self.fail = list(fail)
    def text(self): return "hello"
    def deliver(self, choice, name=None, pane=None):
        return "FAILED: " + self.fail.pop(0) if self.fail else "ok · " + choice
for first in ("copy", "send"):
    v = V2(); f = LiveFlow(cfg, log, "cpu", True, v); f.session = FS(["x failed, see steno.log"])
    f.state.go(Phase.RECORDING); f.state.go(Phase.CLEANING); f.state.go(Phase.REVIEW)
    f.claude_default, f.claude_pane = "alpha", "%0"
    if first == "copy": f.on_yes()
    else: f.on_claude("send")
    print(f"FAILED-{first}:", f.phase, v.b[-1], "x failed" in v.st[-1], f.session is not None, v.exited)
    f.on_yes()                                     # Copy after the failure works
    print(f"RETRY-{first}:", v.exited, f.session)
tk = V2(); f = LiveFlow(cfg, log, "cpu", True, tk); f.state.go(Phase.RECORDING); f.tick()
print("QESC-REC:", "q/Esc disabled until Stop" in tk.st[-1])

# 9. Ctrl+Q in a busy phase waits, then closes like Close (deliver "close": clipboard included); never exits early
class V3(V2):
    def clear_log(self): pass
    def write_log(self, t): pass
    def set_claude_enabled(self, b): pass
    def set_project(self, n): pass
class FS3:
    done = False; clean_failed = False; result = None
    def __init__(self): self.got = []
    def text(self): return "hello"
    def deliver(self, choice, name=None, pane=None): self.got.append(choice); return "ok · " + choice
for ph in (Phase.STOPPING, Phase.CLEANING):
    v = V3(); f = LiveFlow(cfg, log, "cpu", True, v); f.session = FS3()
    f.state.go(Phase.RECORDING); f.state.go(Phase.STOPPING)
    if ph == Phase.CLEANING: f.state.go(Phase.CLEANING)
    f.on_quit()
    early = v.exited
    f.state.go(Phase.CLEANING) if f.phase == Phase.STOPPING else None
    f._review(f.session)
    print(f"QUIT-{ph.value}:", early, f.quit_pending, v.exited, f.session, "busy" in v.st[0].lower())
v = V3(); f = LiveFlow(cfg, log, "cpu", True, v); s3 = f.session = FS3()
f.state.go(Phase.RECORDING); f.state.go(Phase.CLEANING); f.state.go(Phase.REVIEW); f.state.go(Phase.PICKING)
f.on_quit(); early = v.exited
f.state.go(Phase.REVIEW); f._finish_pending_quit()
print("QUIT-picking:", early, v.exited, s3.got)
v = V3(); f = LiveFlow(cfg, log, "cpu", True, v); s3 = f.session = FS3()
f.state.go(Phase.RECORDING); f.state.go(Phase.CLEANING); f.state.go(Phase.REVIEW); f.on_quit()
print("QUIT-review:", v.exited, s3.got)
# 10. Ctrl+Q while recording = Stop, then Close once review is reached: the take is kept and delivered
class FS4(FS3):
    stops = 0
    def request_stop(self): self.stops += 1
v = V3(); f = LiveFlow(cfg, log, "cpu", True, v); s4 = f.session = FS4()
f.state.go(Phase.RECORDING); f.on_quit()
mid = (f.phase.value, v.exited, s4.stops, list(s4.got))
f.state.go(Phase.CLEANING); f._review(s4)
print("QUIT-recording:", mid, v.exited, s4.got)
# 11. Ctrl+Q at the picker, then a name is picked (the real callback, loop screen): the delivery happens and the screen closes
class V5(V3):
    def pick_session(self, names, cb): self.cb = cb
class FS5(FS3):
    def __init__(self, fail=False): super().__init__(); self.fail = fail
    def deliver(self, choice, name=None, pane=None):
        self.got.append(choice)
        if self.fail and choice == "send": return "FAILED: send to claude failed"
        return "ok · " + choice
def at_picker(fail):
    v = V5(); f = LiveFlow(cfg, log, "cpu", False, v); s = f.session = FS5(fail)
    f.state.go(Phase.RECORDING); f.state.go(Phase.CLEANING); f.state.go(Phase.REVIEW)
    f.claude_panes = {"alpha": "%0", "beta": "%1"}; f.claude_default = None
    f.on_claude("send"); f.on_quit()
    return v, f, s
v, f, s = at_picker(False); v.cb("alpha")
print("QUIT-picked:", v.exited, f.quit_pending, s.got)
# 12. the send fails after Ctrl+Q: stay in Review for a retry, and the flag must not close a later take
v, f, s = at_picker(True); v.cb("alpha")
print("QUIT-failed:", v.exited, f.quit_pending, f.phase.value)
PY
check "Ctrl+Q while recording stops the take (no exit yet), then at Review delivers close" 'grep -qx "QUIT-recording: (.stopping., False, 1, \[\]) True \[.close.\]" "$W/st.out"'
check "Ctrl+Q while stopping or cleaning waits (no exit, says busy), then closes at Review through deliver(close)" 'grep -qx "QUIT-stopping: False False True None True" "$W/st.out" && grep -qx "QUIT-cleaning: False False True None True" "$W/st.out"'
check "Ctrl+Q while picking waits for the picker, then delivers close; at Review it delivers close at once" 'grep -qx "QUIT-picking: False True \[.close.\]" "$W/st.out" && grep -qx "QUIT-review: True \[.close.\]" "$W/st.out"'
check "Ctrl+Q at the picker, then a pick: the send is delivered and the screen closes (loop screen too)" 'grep -qx "QUIT-picked: True False \[.send.\]" "$W/st.out"'
check "Ctrl+Q, then a failed delivery: Review stays, the screen is open and no stale quit is left" 'grep -qx "QUIT-failed: False False review" "$W/st.out"'
check "failed Copy returns to Review with all buttons, error in the status, take kept; a retry then delivers" 'grep -qx "FAILED-copy: review (.copy., .append., .send., .close.) True True False" "$W/st.out" && grep -qx "RETRY-copy: True None" "$W/st.out"'
check "failed Send returns to Review with all buttons; Copy afterwards works" 'grep -qx "FAILED-send: review (.copy., .append., .send., .close.) True True False" "$W/st.out" && grep -qx "RETRY-send: True None" "$W/st.out"'
check "while recording the status says q/Esc are disabled until Stop" 'grep -qx "QESC-REC: True" "$W/st.out"'
check "table: every transition outside TRANSITIONS raises and leaves the phase alone, every one inside works; error is the end" 'grep -qx "TABLE-BAD: \[\]" "$W/st.out" && grep -qx "ERROR-IS-THE-END: True" "$W/st.out"'
check "the loop path and the popup path (incl. picking and error) are allowed; no phase can be skipped" 'grep -qx "PATHS: ok" "$W/st.out" && grep -qx "NO-SKIP: True" "$W/st.out"'
check "partial updates are taken while recording and stopping only" '[[ $(grep -c "^PARTIAL-.*: taken want taken$" "$W/st.out") == 2 && $(grep -c "^PARTIAL-.*: ignored want ignored$" "$W/st.out") == 4 ]]'
check "a finished line clears the stale partial (no duplicate line between the two updates)" 'grep -qx "STALE-PARTIAL: \[.one., .two.\] .." "$W/st.out"'
check "flow, stopping: the last line and the cleared partial both reach the screen; after stop a late partial does not" 'grep -qx "STOPPING-DRAWN: \[(\[.one., .two.\], ..), (\[.one., .two.\], ..)\] stopping" "$W/st.out" && grep -qx "AFTER-STOP-IGNORED: True" "$W/st.out"'
check "STENO_STRICT unset: an illegal move is warned in the app log and ignored (phase kept); STENO_STRICT=1: it raises, with no extra warning" 'grep -qx "LENIENT: False ready \[(.live., .illegal phase move ready -> review ignored.)\]" "$W/st.out" && grep -qx "STRICT: raised ready 1" "$W/st.out"'
check "run-tests.sh sets STENO_STRICT=1 for every section" 'grep -q "^export STENO_STRICT=1" "$HERE/run-tests.sh"'
echo; echo "$pass passed, $fail failed"; [[ $fail == 0 ]]
