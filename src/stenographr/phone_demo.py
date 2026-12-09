"""`stenographr phone --demo`: the phone page with made-up notes, for screenshots. Touches nothing real.

No config file, no real archive (a temp folder that is removed on exit), no engine, no worker, no dashbeam: "Send to
manager" answers ok from here, except for the note titled "Send will fail" (answers like dashbeam being down).
Uploads are accepted and saved in the temp folder, but never transcribed. The page's `?state=` shows the states that
only exist in the browser (recording, uploads waiting, errors ...), see phone_page.py.
"""
from __future__ import annotations

import datetime as dt
import shutil
import tempfile
import time
from pathlib import Path

from . import phone
from .config import Config
from .log import Log

LONG = ("So the thing I wanted to remember is that the plumber said Thursday morning, or maybe Friday if the part does not arrive, "
        "and I should ask about the warranty on the old boiler because it was installed in 2019 and the paperwork is in the blue folder "
        "in the hall cupboard. Also call the council about the bins, the reference is 2026-11-30-AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-0000-1111-2222-3333, "
        "and check whether the school trip money has gone out. Then book the dentist, ask Sam about the weekend, and buy a birthday card "
        "for Mum before Saturday. One more thing: the car insurance renews on the fourteenth, so compare prices first, do not just accept it.")

SEEDS = [  # (time, title, status, text, sent, deliver, delivery state)
    ("07:42", "Groceries", "done", "Milk, eggs, bread, two lemons and the good coffee.", {"tag": "manager", "to": "manager"}, None, None),
    ("08:15", "", "done", "Remind me to renew the parking permit.", None, None, None),
    ("09:03", "Long ramble about the boiler, the bins, the dentist, the insurance and everything else I need to do this week", "done", LONG, None, None, None),
    ("10:20", "Dashboard idea", "done", "Add a card for the steno queue on the manager page.", {"tag": "manager", "to": "task:42"}, "task:42", "sent"),
    ("11:05", "Call plumber", "done", "Ask whether Thursday works.", None, "manager", "not_delivered"),
    ("11:30", "Retry me", "done", "This one is waiting for the manager to come back.", None, "manager", "retrying"),
    ("12:10", "", "done", "A note that is being delivered right now.", None, "manager", "pending"),
    ("13:00", "Garbled", "failed", "", None, None, None),
    ("13:20", "Meeting notes", "working", "", None, None, None),
    ("13:25", "", "queued", "", None, None, None),
    ("14:00", "Send will fail", "done", "Pressing Send on this one shows what happens when the manager is down.", None, None, None),
    ("14:10", "Quiet room", "done", "", None, None, None),
    ("13:30", "Stuck transcription", "working", "", None, None, None),    # the worker is gone: "Still working…" after 5 minutes
]


class DemoStore(phone.Store):
    def _post(self, path: str, payload: dict, key: str | None = None) -> dict:
        if "Send will fail" in payload.get("text", ""):
            raise OSError("demo: dashbeam is down")
        return {"ok": True}


def make_store(root: Path) -> DemoStore:
    cfg = Config(archive=root)
    store = DemoStore(cfg, Log(root / "steno.log"), "cpu")
    day = dt.date.today()
    for i, (hhmm, title, status, text, sent, deliver, state) in enumerate(SEEDS, 1):
        start = dt.datetime.combine(day, dt.time.fromisoformat(hhmm))
        n = {"id": f"demo-note-{i:04d}", "start": start.isoformat(), "title": title, "seconds": 20 + i * 17, "audio": f"audio/demo-{i}.webm",
             "saved": start.isoformat(), "status": status, "text": text, "error": "transcription failed" if status == "failed" else ""}
        if sent:
            n["sent"] = {**sent, "at": start.isoformat()}
        if deliver:
            n["deliver"], n["delivery"] = deliver, {"state": state, "tries": 1}
        n["status_at"] = time.time() - (phone.stuck_after(n) + 60 if title == "Stuck transcription" else 0)
        store.notes[n["id"]] = n
    return store


def run(port: int, version: str) -> int:
    root = Path(tempfile.mkdtemp(prefix="steno-demo-"))
    try:
        store = make_store(root)
        srv = phone.ThreadingHTTPServer((phone.HOST, port), phone.make_handler(store, 5 * 1024 * 1024, version))
        srv.daemon_threads = True
        print(f"stenographr phone --demo: made-up notes on http://{phone.HOST}:{srv.server_address[1]}  (Ctrl+C to stop)", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return 0
