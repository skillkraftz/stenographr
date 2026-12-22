"""`stenographr phone list | failed | retry ID | send ID | title ID TEXT`: the phone notes from the terminal.

`list` and `failed` only read the note states (<archive>/phone/<id>.json), so they work with the service stopped.
`retry`, `send` and `title` ask the running service (127.0.0.1): it owns the states and does the work.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.request

from . import phone


def states(archive) -> list[dict]:
    """Every readable note state, oldest first. Changes nothing (the service deals with unreadable files)."""
    out = []
    for f in (archive / "phone").glob("*.json"):
        try:
            n = json.loads(f.read_text(encoding="utf-8"))
            dt.datetime.fromisoformat(n["start"])
            n["id"], n["saved"] = str(n["id"]), phone.saved_at(n)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        out.append(n)
    return sorted(out, key=lambda n: n["saved"])


def problem(n: dict) -> str | None:
    """What is wrong with the note, or None. (A delivery that is still being retried is not a problem yet.)"""
    if n.get("status") == "failed":
        return f"not transcribed: {n.get('error') or 'failed'}"
    if n.get("status") == "working" and phone.is_stuck(n, time.time()):
        return "stuck while transcribing"
    d = n.get("delivery") or {}
    if d.get("state") == "not_delivered":
        return f"not delivered to {n.get('deliver')}: {d.get('why') or 'failed'}"
    if n.get("pending_block"):
        return "not yet in the daily file"
    return None


def line(n: dict, what: str) -> str:
    title = phone.clean_title(n.get("title") or "")
    title = "" if title == "unknown" else f"  [{title}]"
    return f"{n['id']}  {n['saved'][:10]} {n['saved'][11:16]}{title}  {what}"


def show_list(archive, days: int) -> int:
    since = f"{dt.date.today() - dt.timedelta(days=max(days, 1) - 1):%Y-%m-%d}"
    notes = [n for n in states(archive) if n["saved"][:10] >= since]
    for n in notes:
        d = (n.get("delivery") or {}).get("state")
        sent = f", sent to {n['sent'].get('to', 'manager')}" if n.get("sent") else f", delivery {d}" if d else ""
        text = " ".join(str(n.get("text") or "").split())
        print(line(n, f"{n.get('status')}{sent}  {text[:60]}{'…' if len(text) > 60 else ''}".rstrip()))
    if not notes:
        print("no phone notes", file=sys.stderr)
    return 0


def show_failed(archive) -> int:
    bad = [(n, p) for n in states(archive) if (p := problem(n))]
    for n, p in bad:
        print(line(n, p))
        print(f"    audio: {archive / str(n.get('audio'))}")
    if not bad:
        print("no failed notes", file=sys.stderr)
    return 0


def find(archive, nid: str) -> dict | None:
    """The note with this id, or the only one whose id starts with it (4 characters or more). Says why not."""
    notes = states(archive)
    hits = [n for n in notes if n["id"] == nid] or [n for n in notes if len(nid) >= 4 and n["id"].startswith(nid)]
    if len(hits) == 1:
        return hits[0]
    print(f"stenographr: {len(hits) or 'no'} notes match {nid!r} (see `stenographr phone list --days 30` or `phone failed`)",
          file=sys.stderr)
    return None


def _post(port: int, path: str, body: dict | None) -> dict | None:
    """The service's answer, or None (and one line why) if it refused or is not there."""
    req = urllib.request.Request(f"http://{phone.HOST}:{port}{path}", method="POST",
                                 data=json.dumps(body).encode() if body is not None else b"",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=phone.DASHBEAM_TIMEOUT + 10) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read())["error"]
        except (ValueError, KeyError, TypeError):
            why = f"HTTP {e.code}"
        print(f"stenographr: {why}", file=sys.stderr)
    except (OSError, ValueError) as e:
        print(f"stenographr: the phone service does not answer on {phone.HOST}:{port} ({getattr(e, 'reason', e)}); "
              f"start it: systemctl --user start stenographr-phone", file=sys.stderr)
    return None


def run(cfg, action: str, args: list[str], port: int, days: int, again: bool) -> int:
    want = {"list": 0, "failed": 0, "retry": 1, "send": 1, "title": 2}[action]
    if len(args) != want:
        usage = {0: "", 1: " ID", 2: ' ID "NEW TITLE"'}[want]
        print(f"usage: stenographr phone {action}{usage}", file=sys.stderr)
        return 2
    if action == "list":
        return show_list(cfg.archive, days)
    if action == "failed":
        return show_failed(cfg.archive)
    n = find(cfg.archive, args[0])
    if n is None:
        return 1
    base = f"/api/notes/{n['id']}"
    if action == "retry":
        ans = _post(port, base + "/retry", None)
        if ans is None:
            return 1
        print(f"{n['id']}: " + ("will be delivered again" if ans.get("status") == "done" else "queued to be transcribed again"))
    elif action == "send":
        if n.get("sent") and not again:
            print(f"stenographr: already sent to {n['sent'].get('to', 'manager')} at {n['sent'].get('at')}; --again sends it "
                  "once more (dashbeam ignores a repeat of the same note for 7 days)", file=sys.stderr)
            return 1
        if _post(port, base + "/send", {"tag": "manager"}) is None:
            return 1
        print(f"{n['id']}: sent to the manager")
    else:
        if _post(port, base + "/title", {"title": args[1]}) is None:
            return 1
        print(f"{n['id']}: title changed")
    return 0
