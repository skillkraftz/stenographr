"""`stenographr phone`: a small web server that takes voice notes (dashbeam records them) and lands them here like laptop
dictation.

Listens on 127.0.0.1 only. A client POSTs the raw recording to /api/notes. The server:

  1. saves the upload as it came (webm/opus, mp4/aac, ...) to <archive>/audio/YYYY-MM-DD-HHMMSS-phone.<ext> and
     answers at once; the client keeps its copy until that answer arrives (a retry with the same note id is harmless);
  2. queues it for ONE background worker, which converts with ffmpeg (clip.extract_audio), transcribes with the same
     engine and settings as laptop dictation (the clean pass, whole sentences) and appends one session block
     (`start: ... · phone · <title or unknown> · audio/<file>`) to <archive>/steno-YYYY-MM-DD.txt in ONE write.
  3. keeps each note's state in <archive>/phone/<id>.json (queued / working / done / failed), so a restart
     picks up what was still queued (a note whose block is already in the daily file is not written twice).

There is no page: `stenographr phone list/failed/retry/send/title` (phone_cli.py) is the way to look at the notes.

The model is loaded when a burst of notes starts and dropped when the queue is empty (see worker): on the CPU it takes
~1.2 s, and it would otherwise keep ~5 GB of RAM while the laptop is used for dictation.
"""
from __future__ import annotations

import datetime as dt
import json
import multiprocessing
import os
import queue
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import audio as audiomod
from . import clip as clipmod
from . import daily
from . import names as namesmod
from . import words as wordsmod
from .log import Log
from .runner import Engines, transcribe_audio

NAME = "phone"
HOST = "127.0.0.1"
NICE = 10                                                # the transcription worker yields to live dictation
TAGS = ("manager", "task", "idea")
DASHBEAM_TIMEOUT = 5.0                                   # seconds; dashbeam is on this machine
DELIVER_TRIES = 3                                        # automatic delivery (X-Deliver): tries, then "not delivered"
STUCK_SECS = 300.0                                       # a note "working" longer than this (or 1.5 x its length, if more) is offered "Transcribe again"
STUCK_FACTOR = 1.5
TIMEOUT_SECS = 600.0                                     # one transcription attempt is killed after max(10 min, 3 x the recording's length) (env STENO_PHONE_TIMEOUT_SECS replaces the 10 min, for tests)
TIMEOUT_FACTOR = 3.0
TOO_LONG = "took too long (try: stenographr phone retry)"
DELIVER_RETRY_SECS = 300.0                               # between tries: 3 tries over ~10 min (env STENO_PHONE_RETRY_SECS, for tests)
MIN_FREE_MB = 5 * 1024                                   # an upload is refused (507) when the archive's disk has less free (env STENO_PHONE_MIN_FREE_MB, for tests)
MAX_UPLOADS = 4                                          # uploads read at the same time; more get 503 + Retry-After (env STENO_PHONE_MAX_UPLOADS, for tests)
RETRY_AFTER = 5                                          # seconds, in that 503


def attempt_timeout(n: dict) -> float:
    base = float(os.environ.get("STENO_PHONE_TIMEOUT_SECS") or TIMEOUT_SECS)
    return max(base, TIMEOUT_FACTOR * float(n.get("seconds") or 0))


class AttemptTimeout(Exception):
    pass


class ChildError(Exception):
    """The transcriber process answered with an error (its text is already `Type: message`) or died."""


def _child(cfg, log_path, requested: str, conn) -> None:
    """The transcriber process: loads the engine on its first job, keeps it for the burst.
    Job = ("text" | "words", note id, audio path); "words" writes the word times next to the audio."""
    log = Log(log_path)
    engines = Engines(cfg, log)
    while True:
        try:
            op, nid, path = conn.recv()
        except EOFError:
            return
        try:
            if op == "words":
                engines.decide(requested, NAME)
                wordsmod.make_words(cfg, log, engines, Path(path), wordsmod.default_out(Path(path)), requested)
                conn.send(("ok", [], 0.0))
                continue
            audio = clipmod.extract_audio(Path(path))
            engines.decide(requested, NAME)
            segs, _ = transcribe_audio(cfg, log, engines, nid, audio, requested, method="transcribe_long", names=False)  # the server applies them
            conn.send(("ok", [dict(s) for s in segs], len(audio) / clipmod.SR))
        except Exception as e:                           # noqa: BLE001
            conn.send(("err", f"{type(e).__name__}: {e}"))


class Transcriber:
    """The engine lives in a child process so a hung attempt can be killed (a thread cannot be). One child per burst."""

    def __init__(self, cfg, log: Log, requested: str):
        self.cfg, self.log, self.requested = cfg, log, requested
        self.proc = None
        self.conn = None

    def _start(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        self.conn, child_end = ctx.Pipe()
        self.proc = ctx.Process(target=_child, args=(self.cfg, self.log.path, self.requested, child_end), daemon=True)
        self.proc.start()
        child_end.close()

    def run(self, nid: str, path: Path, timeout: float, op: str = "text"):
        if self.proc is None:
            self._start()
        try:
            self.conn.send((op, nid, str(path)))
            if not self.conn.poll(timeout):
                raise AttemptTimeout()
            kind, *rest = self.conn.recv()
        except AttemptTimeout:
            self.close()
            raise
        except (EOFError, OSError):
            self.close()
            raise ChildError("the transcriber process stopped")
        if kind == "err":
            self.close()                                 # e.g. a model that failed to load gets a fresh try next time
            raise ChildError(rest[0])
        return rest[0], rest[1]

    def close(self) -> None:
        p, c, self.proc, self.conn = self.proc, self.conn, None, None
        if c is not None:
            try:
                c.close()
            except OSError:
                pass
        if p is not None:
            if p.is_alive():
                p.kill()
            p.join(5)


def stuck_after(n: dict) -> float:
    """Seconds of "working" after which a note counts as stuck: at least STUCK_SECS (env STENO_PHONE_STUCK_SECS, for tests),
    and 1.5 x the recording's length, so a long recording that is still being transcribed is not offered a retry too early."""
    base = float(os.environ.get("STENO_PHONE_STUCK_SECS") or STUCK_SECS)
    return max(base, STUCK_FACTOR * float(n.get("seconds") or 0))


def is_stuck(n: dict, now: float) -> bool:
    return n["status"] == "working" and now - n.get("status_at", now) > stuck_after(n)


_DELIVER = re.compile(r"^(manager|task:[0-9]{1,9})$")
_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_EXT = {"audio/webm": "webm", "video/webm": "webm", "audio/mp4": "m4a", "video/mp4": "m4a", "audio/x-m4a": "m4a",
        "audio/aac": "aac", "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav"}


def clean_title(raw: str) -> str:
    """The `where` field of the start line: one line, no ' · ' (that is the field separator)."""
    t = " ".join(raw.replace("·", "-").split())[:80]
    return t or "unknown"


def saved_at(n: dict) -> str:
    """When the note was saved (ISO). Notes saved by older versions have no `saved`: start + length is when they ended."""
    if n.get("saved"):
        return n["saved"]
    try:
        return (dt.datetime.fromisoformat(n["start"]) + dt.timedelta(seconds=float(n.get("seconds") or 0))).isoformat()
    except (ValueError, TypeError):
        return n["start"]


def note_file(archive: Path, n: dict) -> Path:
    """<archive>/phone/YYYY-MM-DD/HH-MM-SS[-title-slug].txt: the same name every time for the same note.
    The folder is the day the note was SAVED (like the daily file). Files written by older
    versions sit in the folder of the start day; where one exists it is used as it is, so nothing is written twice."""
    start = dt.datetime.fromisoformat(n["start"])
    title = clean_title(n["title"])
    slug = "" if title == "unknown" else re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
    name = f"{start:%H-%M-%S}-{slug}.txt" if slug else f"{start:%H-%M-%S}.txt"
    old = archive / "phone" / f"{start:%Y-%m-%d}" / name
    if old.exists():
        return old
    return archive / "phone" / saved_at(n)[:10] / name


def note_text(archive: Path, n: dict) -> str:
    start = dt.datetime.fromisoformat(n["start"])
    title = clean_title(n["title"])
    head = [f"{start:%Y-%m-%d %H:%M:%S}"] + ([] if title == "unknown" else [title]) + [daily.fmt_dur(n["seconds"]), str(archive / n["audio"])]
    return " · ".join(head) + "\n\n" + n["text"].strip() + "\n"


def write_note_file(archive: Path, n: dict) -> bool:
    """Write the note's text file atomically (temp file, then a hard link that fails if the name exists). False if it already existed."""
    dest = note_file(archive, n)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{dest.name}.tmp"
    tmp.write_text(note_text(archive, n), encoding="utf-8")
    try:
        os.link(tmp, dest)
        return True
    except FileExistsError:
        return False
    finally:
        tmp.unlink(missing_ok=True)


class Store:
    """Notes on disk (<archive>/phone/<id>.json) and the queue for the worker."""

    def __init__(self, cfg, log: Log, requested: str):
        self.cfg, self.log, self.requested = cfg, log, requested
        self.dir = cfg.archive / "phone"
        self.q: queue.Queue = queue.Queue()
        self.lock = threading.Lock()                     # file names and the notes dict
        self.notes: dict[str, dict] = {}
        self._started = False
        self.dir.mkdir(parents=True, exist_ok=True)
        for f in sorted(self.dir.glob("*.json")):
            try:
                n = json.loads(f.read_text())
                n["start"] = dt.datetime.fromisoformat(n["start"]).isoformat()
                self.notes[n["id"]] = n
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                try:
                    f.rename(f.with_suffix(".json.bad"))         # kept for a look; not read again
                except OSError:
                    pass
                self.log.error(NAME, f"unreadable note state {f.name}: set aside, its audio is looked for")
                continue
            n.setdefault("status_at", time.time())
            for k, default in (("title", ""), ("seconds", 0), ("text", ""), ("error", "")):
                if n.get(k) is None:
                    n[k] = default
            if n.get("status") not in ("queued", "working", "done", "failed"):
                # no (or an unknown) status: text means it was finished; none means it has to be done (the audio is kept)
                n["status"] = "done" if str(n["text"]).strip() else "queued"
                self.log.error(NAME, f"note state {f.name} has no valid status: treated as {n['status']}")
        self._recover_orphans()                          # every start: audio saved just before a power cut has no state yet
        for n in sorted(self.notes.values(), key=lambda n: n["start"]):
            if n["status"] in ("queued", "working"):     # the server stopped before it finished: do it again
                n["status"] = "queued"
                self.q.put(n["id"])

    def _recover_orphans(self) -> None:
        """Phone audio that no note state points to (its state file was unreadable or never written, e.g. a power cut): a new
        queued note for each, so it is transcribed again (a block already in the daily file is not written twice). The audio is never touched."""
        known = {n["audio"] for n in self.notes.values()}
        for a in sorted((self.cfg.archive / "audio").glob(f"*-{NAME}*.*")):
            rel = f"audio/{a.name}"
            m = re.match(rf"(\d{{4}}-\d\d-\d\d-\d{{6}})-{NAME}(-\d+)?\.", a.name)
            if rel in known or not m or a.name.endswith(wordsmod.SUFFIX):
                continue
            start = dt.datetime.strptime(m.group(1), "%Y-%m-%d-%H%M%S")
            nid = f"recovered-{a.stem}"[:64]
            n = {"id": nid, "start": start.isoformat(), "title": "", "seconds": 0, "audio": rel, "status": "queued",
                 "text": "", "error": "", "saved": start.isoformat(), "status_at": time.time()}
            try:
                self._save(n)
            except OSError as e:
                self.log.error(nid, f"could not save the recovered note: {type(e).__name__}: {e}")
                continue
            self.notes[nid] = n
            self.log.info(nid, f"found {rel} without a note state: queued to be transcribed again")

    def _save(self, n: dict) -> None:
        tmp = self.dir / f".{n['id']}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(n))
            f.flush()
            os.fsync(f.fileno())                         # after a power cut the state is whole, not empty
        os.replace(tmp, self.dir / f"{n['id']}.json")

    def update(self, nid: str, **kw) -> None:
        with self.lock:
            n = self.notes[nid]
            n.update(kw)
            if "status" in kw:
                n["status_at"] = time.time()
            try:
                self._save(n)
            except OSError as e:
                self.log.error(nid, f"could not save the note state: {type(e).__name__}: {e}")

    def add(self, nid: str, tmp: Path, ctype: str, title: str, seconds: float, deliver: str | None = None) -> dict:
        """The upload is complete in `tmp`: give it its place in audio/, record it, queue it. Idempotent per id."""
        with self.lock:
            if nid in self.notes:                        # a retried upload that had in fact arrived
                tmp.unlink(missing_ok=True)
                return self.notes[nid]
            now = dt.datetime.now().replace(microsecond=0)       # the note belongs to the day it was saved, not the day it started
            start = now - dt.timedelta(seconds=int(seconds))
            ext = _EXT.get(ctype, "audio")
            (self.cfg.archive / "audio").mkdir(parents=True, exist_ok=True)
            while True:
                dest = audiomod.pick_path(self.cfg.archive, start, NAME, ext)
                try:
                    os.link(tmp, dest)                   # fails if the name was taken meanwhile: never overwrite
                    break
                except FileExistsError:
                    start += dt.timedelta(seconds=1)
            n = {"id": nid, "start": start.isoformat(), "title": title, "seconds": seconds,
                 "audio": f"audio/{dest.name}", "status": "queued", "text": "", "error": "", "saved": now.isoformat(),
                 "status_at": time.time()}
            if deliver:
                n["deliver"], n["delivery"] = deliver, {"state": "pending", "tries": 0}
            try:
                self._save(n)                            # first the state on disk: only then is the note registered and queued
            except OSError:
                dest.unlink(missing_ok=True)             # no half-saved note: the client's retry saves it for real
                raise
            tmp.unlink(missing_ok=True)
            self.notes[nid] = n
        self.log.info(nid, f"upload saved: {n['audio']} ({dest.stat().st_size} bytes), queued")
        self.q.put(nid)
        return n

    def write_file(self, nid: str) -> None:
        try:
            write_note_file(self.cfg.archive, self.notes[nid])
        except OSError as e:
            self.log.error(nid, f"could not write the note's text file: {type(e).__name__}: {e}")

    def backfill(self) -> int:
        """A text file for every done note that has none. Never overwrites. Returns how many were written."""
        made = 0
        for n in sorted(self.notes.values(), key=lambda n: n["start"]):
            if n["status"] != "done":
                continue
            try:
                made += write_note_file(self.cfg.archive, n)
            except (OSError, ValueError) as e:
                self.log.error(n["id"], f"backfill: could not write the text file: {type(e).__name__}: {e}")
        if made:
            self.log.info(NAME, f"backfill: {made} text file(s) written")
        return made

    def today(self, offset: int = 0) -> list[dict]:
        """The notes of today (offset 0) or of a day before (offset 1 = yesterday)."""
        day = f"{dt.date.today() - dt.timedelta(days=offset):%Y-%m-%d}"
        with self.lock:
            rows = [dict(n, saved=saved_at(n)) for n in self.notes.values() if saved_at(n).startswith(day)]
        rows.sort(key=lambda n: n["saved"])
        now = time.time()
        return [{"stuck": is_stuck(n, now), "id": n["id"], "time": n["saved"][11:16], "title": n["title"], "status": n["status"],
                 "text": n["text"], "error": n["error"], "daily": not n.get("pending_block"), "sent": n.get("sent"), "deliver": n.get("deliver"),
                 "delivery": (n.get("delivery") or {}).get("state", "none")} for n in rows]

    # ---- send to dashbeam (server to server)

    def _post(self, path: str, payload: dict, key: str | None = None) -> dict:
        """POST JSON to dashbeam; the answer's JSON. Raises OSError/ValueError unless dashbeam said {"ok": true}.
        `key` goes along as the Idempotency-Key header, so dashbeam can drop a second delivery of the same thing
        (the note id for the automatic delivery; id:tag:sends for a manual send, so a new tag or a second send is not dropped)."""
        headers = {"Content-Type": "application/json", **({"Idempotency-Key": key} if key else {})}
        req = urllib.request.Request(self.cfg.phone_dashbeam_url.rstrip("/") + path, method="POST",
                                     data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=DASHBEAM_TIMEOUT) as r:
            ans = json.loads(r.read() or b"{}")
        if not isinstance(ans, dict) or not ans.get("ok"):
            raise ValueError("dashbeam answered without ok")
        return ans

    @staticmethod
    def _delivered(n: dict) -> dict:
        """The state update for a note that has reached dashbeam (by hand or automatically): no more automatic tries."""
        return {"delivery": {**(n.get("delivery") or {}), "state": "sent"}} if n.get("deliver") else {}

    def _delivery_text(self, n: dict) -> str:
        text, title = n["text"].strip(), clean_title(n["title"])
        return text if title == "unknown" else f"{title}: {text}"

    def deliver(self, nid: str) -> None:
        """One automatic delivery try for a done note that came with X-Deliver. Delivered once: a note that is already
        `sent` is never posted again. Failure: tries counted, next try later, after DELIVER_TRIES the state is not_delivered."""
        with self.lock:
            n = dict(self.notes.get(nid) or {})
        d = n.get("delivery") or {}
        if not n.get("deliver") or d.get("state") not in ("pending", "retrying") or n["status"] not in ("done", "failed"):
            return
        if n["status"] == "failed":
            self.update(nid, delivery={**d, "state": "not_delivered", "why": "no text to deliver"})
            self.log.error(nid, "delivery: the note has no text")
            return
        if not n["text"].strip():                        # transcribed fine, nobody said anything (an accidental tap): nothing to deliver, not a problem
            self.update(nid, delivery={**d, "state": "skipped", "why": "no speech"})
            self.log.info(nid, "delivery: no speech in the note, nothing to deliver")
            return
        where = n["deliver"]
        if where != "manager" and not _DELIVER.match(where):
            self.update(nid, delivery={**d, "state": "not_delivered", "why": "bad deliver target"})
            self.log.error(nid, f"delivery: bad target {where!r}")
            return
        try:
            if where == "manager":
                ans = self._post("/api/memo", {"text": self._delivery_text(n), "tag": "manager", "source": "steno"}, nid)
            else:
                ans = self._post(f"/api/tasks/{where.split(':', 1)[1]}/comment", {"text": self._delivery_text(n), "source": "steno"}, nid)
        except (OSError, ValueError, urllib.error.URLError) as e:
            tries = d.get("tries", 0) + 1
            gave_up = tries >= DELIVER_TRIES
            retry = float(os.environ.get("STENO_PHONE_RETRY_SECS") or DELIVER_RETRY_SECS)
            self.update(nid, delivery={"state": "not_delivered" if gave_up else "retrying", "tries": tries, "why": f"{type(e).__name__}: {e}"[:200],
                                       "next": 0 if gave_up else time.time() + retry})
            self.log.error(nid, f"delivery to {where} failed (try {tries}/{DELIVER_TRIES}): {type(e).__name__}: {e}"
                                + (": giving up" if gave_up else ""))
            return
        sent = {"tag": "manager", "to": where, "at": dt.datetime.now().replace(microsecond=0).isoformat()}
        if "comment_id" in ans:
            sent["comment_id"] = ans["comment_id"]
        self.update(nid, sent=sent, delivery={"state": "sent", "tries": d.get("tries", 0) + 1})
        self.log.info(nid, f"delivered to {where}")

    def deliver_due(self) -> None:
        """Every note whose delivery is pending, or retrying and due (after a restart too)."""
        now = time.time()
        with self.lock:
            ids = [n["id"] for n in sorted(self.notes.values(), key=lambda n: n["start"])
                   if (n.get("delivery") or {}).get("state") == "pending" and n["status"] in ("done", "failed")
                   or (n.get("delivery") or {}).get("state") == "retrying" and (n["delivery"].get("next") or 0) <= now]
        for nid in ids:
            self.deliver(nid)

    # ---- send to the manager (dashbeam's memo inbox, by the button)

    def send_to_manager(self, nid: str, tag: str) -> tuple[int, dict]:
        """POST the note's clean text (title first, if set) to dashbeam's /api/memo. (http status, json answer).
        The note is marked sent only when dashbeam said ok; if it cannot be reached nothing changes."""
        with self.lock:
            n = dict(self.notes.get(nid) or {})
        if not n:
            return 404, {"error": "no such note"}
        if tag not in TAGS:
            return 400, {"error": "tag must be one of " + ", ".join(TAGS)}
        text = n["text"].strip()
        if n["status"] != "done" or not text:
            return 409, {"error": "the note has no text to send"}
        title = clean_title(n["title"])
        if title != "unknown":
            text = f"{title}: {text}"
        try:
            ans = self._post("/api/memo", {"text": text, "tag": tag, "source": "steno"}, f"{nid}:{tag}:{n.get('sends', 0)}")
        except (OSError, ValueError, urllib.error.URLError) as e:      # HTTPError is an OSError
            self.log.error(nid, f"send to manager failed: {type(e).__name__}: {e}")
            return 502, {"error": "dashbeam not reachable"}
        sent = {"tag": tag, "to": "manager", "at": dt.datetime.now().replace(microsecond=0).isoformat()}
        self.update(nid, sent=sent, sends=n.get("sends", 0) + 1, **self._delivered(n))     # a failed try keeps the key; a done send moves it on
        self.log.info(nid, f"sent to the manager as {tag}")
        out = {"sent": sent}
        for k in ("task_id", "warning"):
            if k in ans:
                out[k] = ans[k]
        return 200, out

    # ---- the worker

    def work(self) -> None:
        try:
            os.nice(NICE)       # Linux nice is per thread: only this thread (and the ffmpeg/engine threads it starts)
        except OSError:         # is lowered; the web handlers and the rest of the process keep their priority
            pass
        tr: Transcriber | None = None
        while True:
            try:
                tr = self._step(tr)
            except Exception as e:                       # noqa: BLE001 - nothing may end this thread: a dead worker loses every later note
                self.log.error(NAME, f"worker: {type(e).__name__}: {e}: carrying on")
                if tr is not None and self.q.empty():
                    tr.close()
                    tr = None

    def _step(self, tr: "Transcriber | None") -> "Transcriber | None":
        """One pass of the worker: open deliveries and daily writes after a (re)start, then the next queued note. Returns the engine."""
        if not self._started:
            self._started = True
            self.daily_due()                             # after a restart: blocks that never reached the daily file
            self.deliver_due()                           # ... and deliveries that were still open
        try:
            nid = self.q.get(timeout=5)
        except queue.Empty:
            self.daily_due()                             # blocks that could not be written yet
            self.deliver_due()                           # retries that are due
            return tr
        if tr is None:
            tr = Transcriber(self.cfg, self.log, self.requested)
        mine = self.notes[nid].get("attempt", 0)
        spoken = False
        try:
            spoken = self._transcribe(nid, tr, mine)
        except AttemptTimeout:                           # the child is already killed; the next job starts a fresh one
            self.log.error(nid, f"attempt {mine} took too long (over {attempt_timeout(self.notes[nid]):.0f} s): killed")
            self._fail(nid, TOO_LONG, mine)
        except Exception as e:                           # noqa: BLE001 - one bad note never stops the queue
            self.log.error(nid, str(e) if isinstance(e, ChildError) else f"{type(e).__name__}: {e}")
            self._fail(nid, "transcription failed", mine)
            tr.close()
        try:
            self.deliver(nid)                            # a no-op unless the upload had X-Deliver
            if spoken:
                self._words(nid, tr, self.notes[nid])    # after the delivery: the memo does not wait for it
        finally:
            if self.q.empty():
                tr.close()                               # burst over: free the model
                tr = None
        return tr

    def rename(self, nid: str, title: str) -> tuple[int, dict]:
        """Change a note's title, also after it was saved: in its state file and, if it has one, in its text file
        (the file name carries the title, so the file is written under the new name and the old one removed), all under
        the lock. The daily file's block keeps the title it was written with. (http status, json answer)."""
        title = " ".join(title.split())[:200]
        with self.lock:
            n = self.notes.get(nid)
            if n is None:
                return 404, {"error": "unknown note"}
            old = note_file(self.cfg.archive, n)
            had_file = old.exists()
            was = n["title"]
            n["title"] = title
            try:
                if had_file:
                    new = note_file(self.cfg.archive, n)
                    if new != old and new.exists():
                        raise FileExistsError(f"{new.name} exists")
                    tmp = new.parent / f".{new.name}.tmp"
                    tmp.write_text(note_text(self.cfg.archive, n), encoding="utf-8")
                    os.replace(tmp, new)
                    if new != old:
                        old.unlink(missing_ok=True)
                self._save(n)
            except OSError as e:
                n["title"] = was
                self.log.error(nid, f"could not rename the note: {type(e).__name__}: {e}")
                return 500, {"error": "could not save the new title"}
        self.log.info(nid, "title changed")
        return 200, {"id": nid, "title": title}

    def retry(self, nid: str) -> tuple[int, dict]:
        """Transcribe a failed note again (its audio is kept): back in the queue. A note stuck on "working" for more than
        STUCK_SECS can be too (the worker died or hangs). A note that was transcribed but not delivered is delivered
        again instead. (http status, json answer)."""
        with self.lock:
            n = self.notes.get(nid)
            if n is None:
                return 404, {"error": "unknown note"}
            d = n.get("delivery") or {}
            if n["status"] == "done" and n.get("deliver") and d.get("state") == "not_delivered":
                n["delivery"] = {"state": "pending", "tries": 0}      # the worker sends it on its next idle pass
                try:
                    self._save(n)
                except OSError as e:
                    self.log.error(nid, f"could not save the note state: {type(e).__name__}: {e}")
                self.log.info(nid, "deliver again (asked for)")
                return 200, {"id": nid, "status": "done", "delivery": "pending"}
            if n["status"] != "failed" and not is_stuck(n, time.time()):
                return 409, {"error": "only a failed or stuck note can be transcribed again"}
            n.update(status="queued", error="", retry=True, status_at=time.time(), attempt=n.get("attempt", 0) + 1)   # a new attempt: an older one that is still running is dropped when it finishes
            d = n.get("delivery") or {}
            if n.get("deliver") and d.get("state") == "not_delivered" and d.get("why") == "no text to deliver":
                n["delivery"] = {"state": "pending", "tries": 0}      # it failed before there was anything to deliver: deliver the new text
            try:
                self._save(n)
            except OSError as e:
                self.log.error(nid, f"could not save the note state: {type(e).__name__}: {e}")
        self.q.put(nid)
        self.log.info(nid, "transcribe again (asked for)")
        return 200, {"id": nid, "status": "queued"}

    def _fail(self, nid: str, why: str, mine: int | None = None) -> None:
        n = self.notes[nid]
        start = dt.datetime.fromisoformat(n["start"])
        self._finish(nid, mine, start, daily.block_text(start, NAME, clean_title(n["title"]), n["audio"], [], n["seconds"], daily.failed(why)),
                     status="failed", error=why)

    def _finish(self, nid: str, mine: int | None, start: dt.datetime, block: str, **kw) -> bool:
        """The result of attempt `mine`: its daily block and its state, in one step under the lock. If a newer attempt
        exists (Transcribe again was asked meanwhile), the result is dropped: no block, no state change. True if used."""
        with self.lock:
            n = self.notes[nid]
            if mine is not None and n.get("attempt", 0) != mine:
                self.log.info(nid, f"attempt {mine} finished after a newer one was started: its result is dropped")
                return False
            wrote = self._append(start, block, nid, n["audio"])
            n.update(kw, status_at=time.time(), pending_block="" if wrote else block)   # kept, so the worker can write it later
            try:
                self._save(n)
            except OSError as e:
                self.log.error(nid, f"could not save the note state: {type(e).__name__}: {e}")
        return True

    def _append(self, start: dt.datetime, text: str, nid: str, audio: str | None = None) -> bool:
        """Append a block; with `audio` (a transcribe-again), the note's FAILED block is replaced if it is there.
        True if the block is in the daily file, False (logged) if it could not be written."""
        try:
            path = daily.daily_path(self.cfg.archive, start)
            if audio and daily.replace_failed_block(path, NAME, audio, text):
                return True
            daily.append_line(path, text)
            return True
        except OSError as e:
            self.log.error(nid, f"could not write the daily file: {type(e).__name__}: {e}")
            return False

    def daily_due(self) -> None:
        """Every note whose block could not be written to the daily file: try again (after a restart too)."""
        with self.lock:
            ids = [n["id"] for n in self.notes.values() if n.get("pending_block")]
        for nid in ids:
            with self.lock:
                n = self.notes[nid]
                block = n.get("pending_block")
                if not block or not self._append(dt.datetime.fromisoformat(n["start"]), block, nid, n["audio"]):
                    continue
                n["pending_block"] = ""
                try:
                    self._save(n)
                except OSError as e:
                    self.log.error(nid, f"could not save the note state: {type(e).__name__}: {e}")
            self.log.info(nid, "the block is now in the daily file")

    def _already_written(self, start: dt.datetime, n: dict) -> bool:
        """The server stopped after the block was appended but before the state was saved: take the block's result
        as the note's, do not write it again."""
        try:
            text = daily.daily_path(self.cfg.archive, start).read_text(encoding="utf-8")
        except OSError:
            return False
        for p in daily.parse_sessions(text):
            if p.mode == NAME and p.audio == n["audio"] and p.status is not None:
                failed = p.status.startswith("FAILED")
                self.update(n["id"], status="failed" if failed else "done", text="" if failed else p.text,
                            error="transcription failed" if failed else "")
                if not failed:
                    self.write_file(n["id"])
                self.log.info(n["id"], "already in the daily file: not written again")
                return True
        return False

    def _transcribe(self, nid: str, tr: Transcriber, mine: int) -> bool:
        """Transcribe and write the note. True if it is done with speech in it (word times are made next)."""
        n = self.notes[nid]
        self.update(nid, status="working")
        start = dt.datetime.fromisoformat(n["start"])
        if not n.get("retry") and self._already_written(start, n):
            return False
        if n.get("retry"):
            self.update(nid, retry=False)
        segs, seconds = tr.run(nid, self.cfg.archive / n["audio"], attempt_timeout(n))
        segs = namesmod.correct_segments(self.cfg, self.log, segs)    # here, not in the child: a broken list is logged once
        lines = [(start + dt.timedelta(seconds=s["start"]), s["text"].strip()) for s in segs if s["text"].strip()]
        status = daily.ok(no_speech=not lines)
        if not self._finish(nid, mine, start, daily.block_text(start, NAME, clean_title(n["title"]), n["audio"], lines, seconds, status),
                            status="done", text=" ".join(t for _, t in lines), seconds=seconds):
            return False
        self.write_file(nid)
        self.log.info(nid, f"finish: {len(lines)} lines, {status}")
        return bool(lines)

    def _words(self, nid: str, tr: Transcriber, n: dict) -> None:
        """Word times (`<audio stem>.words.json`) and the search index, so `about` and `words --export` know the note.
        Never fails the note: the text is already saved; `words --backfill` can still make what is missing."""
        audio = self.cfg.archive / n["audio"]
        try:
            if not wordsmod.default_out(audio).exists():
                tr.run(nid, audio, attempt_timeout(n), op="words")
            wordsmod.index(self.cfg.archive)
        except Exception as e:                           # noqa: BLE001
            self.log.error(nid, f"word times not made: {type(e).__name__}: {e}")


def host_ok(host_header: str | None, origin: str | None) -> bool:
    """Only this machine's own names and the tailnet's (a web page on the internet cannot reach the API through
    the browser: DNS rebinding sends another Host), and an Origin, if sent, that is the Host (no cross-site POST)."""
    host = (host_header or "").rsplit(":", 1)[0].strip("[]").lower()
    if host not in ("127.0.0.1", "localhost", "::1") and not host.endswith(".ts.net"):
        return False
    return not origin or urllib.parse.urlsplit(origin).netloc.lower() == (host_header or "").lower()


PROXY_HEADERS = ("tailscale-user-login", "tailscale-user-name", "x-forwarded-for", "x-forwarded-host", "forwarded")


def via_proxy(headers, host_header: str | None) -> bool:
    """The request came through `tailscale serve` (or any proxy): it carries Tailscale-User-* / X-Forwarded-For headers,
    and the tailnet's Host name. dashbeam's relay is a direct call to 127.0.0.1 and has neither."""
    host = (host_header or "").rsplit(":", 1)[0].strip("[]").lower()
    return host.endswith(".ts.net") or any(h.lower() in PROXY_HEADERS for h in headers.keys())


def make_handler(store: Store, max_bytes: int, version: str, allow_tailnet: bool = False):
    slots = threading.BoundedSemaphore(int(os.environ.get("STENO_PHONE_MAX_UPLOADS") or MAX_UPLOADS))
    min_free = int(os.environ.get("STENO_PHONE_MIN_FREE_MB") or MIN_FREE_MB) * 1024 * 1024

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def log_message(self, *a):                       # no access log on the terminal
            pass

        def _send(self, code: int, body: bytes, ctype: str, close: bool = False, extra: dict | None = None) -> None:
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if close:
                    self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
            except OSError:                              # the client went away (flaky connection): nobody to answer
                close = True
            if close:
                self.close_connection = True

        def _json(self, code: int, obj, close: bool = False, extra: dict | None = None) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json", close, extra)

        def _allowed(self) -> bool:
            if not allow_tailnet and via_proxy(self.headers, self.headers.get("Host")):
                store.log.error(NAME, f"refused a request that came through a proxy (tailscale serve?): {self.command} {self.path.split('?')[0]}; "
                                      "allow_tailnet = true under [phone] lets them in")
                self._json(403, {"error": "not through the tailnet"}, close=True)
                return False
            if host_ok(self.headers.get("Host"), self.headers.get("Origin")):
                return True
            self._json(403, {"error": "forbidden host or origin"}, close=True)
            return False

        def do_GET(self):
            if not self._allowed():
                return
            path = urllib.parse.urlsplit(self.path).path
            if path == "/":
                self._send(200, b"stenographr takes voice notes here: record in dashbeam.\n", "text/plain; charset=utf-8")
            elif path == "/api/notes":
                self._json(200, store.today(1 if "day=yesterday" in urllib.parse.urlsplit(self.path).query else 0))
            elif path == "/version":
                self._send(200, version.encode(), "text/plain")
            else:
                self._json(404, {"error": "not found"})

        def _send_note(self, nid: str) -> None:
            try:
                size = int(self.headers.get("Content-Length", ""))
                body = json.loads(self.rfile.read(size)) if 0 < size <= 4096 else None
                tag = body["tag"]
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"error": 'expected {"tag": "manager|task|idea"}'}, close=True)
            code, obj = store.send_to_manager(nid, tag)
            self._json(code, obj)

        def _set_title(self, nid: str) -> None:
            try:
                size = int(self.headers.get("Content-Length", ""))
                title = json.loads(self.rfile.read(size))["title"] if 0 < size <= 4096 else None
                if not isinstance(title, str):
                    raise TypeError
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"error": 'expected {"title": "..."}'}, close=True)
            self._json(*store.rename(nid, title))

        def do_POST(self):
            if not self._allowed():
                return
            path = urllib.parse.urlsplit(self.path).path
            m = re.fullmatch(r"/api/notes/([A-Za-z0-9-]{8,64})/send", path)
            if m:
                return self._send_note(m.group(1))
            m = re.fullmatch(r"/api/notes/([A-Za-z0-9-]{8,64})/title", path)
            if m:
                return self._set_title(m.group(1))
            m = re.fullmatch(r"/api/notes/([A-Za-z0-9-]{8,64})/retry", path)
            if m:
                return self._json(*store.retry(m.group(1)))
            if path != "/api/notes":
                return self._json(404, {"error": "not found"}, close=True)
            nid = self.headers.get("X-Note-Id", "")
            if not _ID.match(nid):
                return self._json(400, {"error": "bad or missing X-Note-Id"}, close=True)
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self._json(411, {"error": "Content-Length required"}, close=True)
            dv = self.headers.get("X-Deliver", "").strip()
            if dv and not _DELIVER.match(dv):
                return self._json(400, {"error": "bad X-Deliver: use manager or task:<id>"}, close=True)
            if size > max_bytes:
                return self._json(413, {"error": f"too large (max {max_bytes // 1024 // 1024} MB)"}, close=True)
            if size <= 0:
                return self._json(400, {"error": "empty upload"}, close=True)
            if shutil.disk_usage(store.dir).free < min_free:
                store.log.error(nid, f"upload refused: less than {min_free // 1024 // 1024} MB free on the archive's disk")
                return self._json(507, {"error": "not enough free disk space"}, close=True)
            if not slots.acquire(blocking=False):
                return self._json(503, {"error": "too many uploads at once, try again"}, close=True, extra={"Retry-After": str(RETRY_AFTER)})
            try:
                return self._upload(nid, size)
            finally:
                slots.release()

        def _upload(self, nid: str, size: int) -> None:
            ctype = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
            try:
                seconds = max(0.0, min(float(self.headers.get("X-Duration", "0")), 24 * 3600))
            except ValueError:
                seconds = 0.0
            title = urllib.parse.unquote(self.headers.get("X-Title", ""))[:200]
            deliver = self.headers.get("X-Deliver", "").strip() or None
            tmp = store.dir / f".{nid}.{threading.get_ident()}.upload"
            got = 0
            try:
                with open(tmp, "wb") as f:
                    while got < size:
                        b = self.rfile.read(min(1 << 20, size - got))
                        if not b:
                            break
                        f.write(b)
                        got += len(b)
                    f.flush()
                    os.fsync(f.fileno())
                if got != size:                          # the connection broke: the client retries the whole thing
                    tmp.unlink(missing_ok=True)
                    return self._json(408, {"error": "incomplete upload"}, close=True)    # not 400: the client retries it
                n = store.add(nid, tmp, ctype, title, seconds, deliver)
            except OSError as e:
                store.log.error(nid, f"upload not saved: {type(e).__name__}: {e}")
                tmp.unlink(missing_ok=True)
                return self._json(500, {"error": "could not save the audio"}, close=True)
            self._json(200, {"id": n["id"], "status": n["status"], "deliver": n.get("deliver")})

        def do_PUT(self):
            if self._allowed():
                self._json(405, {"error": "method not allowed"}, close=True)
        do_DELETE = do_PATCH = do_PUT

    return Handler


def make_server(cfg, log: Log, requested: str, port: int | None = None, version: str = "unknown"):
    """(server, store); the worker thread is started here. The caller runs server.serve_forever()."""
    store = Store(cfg, log, requested)
    store.backfill()
    threading.Thread(target=store.work, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, cfg.phone_port if port is None else port),
                              make_handler(store, cfg.phone_max_mb * 1024 * 1024, version, cfg.phone_allow_tailnet))
    srv.daemon_threads = True
    return srv, store


def backfill(cfg, log: Log) -> int:
    """`phone --backfill`: write the missing text files and exit."""
    made = Store(cfg, log, "cpu").backfill()
    print(f"phone: {made} text file(s) written in {cfg.archive / 'phone'}")
    return 0


def run(cfg, log: Log, requested: str, port: int | None, version: str) -> int:
    for f in cfg.archive.glob("phone/.*.upload"):        # an upload cut off by a restart; the client sends it again
        f.unlink(missing_ok=True)
    srv, store = make_server(cfg, log, requested, port, version)
    print(f"stenographr phone: listening on http://{HOST}:{srv.server_address[1]}  (Ctrl+C to stop)", flush=True)
    log.info(NAME, f"listening on {HOST}:{srv.server_address[1]}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
