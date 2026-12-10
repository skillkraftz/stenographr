"""`about TOPIC`: what did I say about it. Memos whose words contain every word of the topic (stemmed, plus a few
synonyms), the sentences around the hits, optionally cut into wavs. Reads the word index and the .words.json files only."""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

from . import clip as clipmod
from . import words as wordsmod
from .words import PAD_AFTER, PAD_BEFORE, SUFFIX, norm

HALF_LIFE_DAYS = 180       # a memo's score halves every this many days
MAX_WORDS = 40             # a "sentence" longer than this (the model gave no punctuation) is cut to +-15 words around the hit
STOP = {"a", "an", "and", "the", "of", "to", "in", "on", "at", "for", "is", "it", "my", "i", "about", "with"}
# stems that count as the same thing; small on purpose
SYNONYMS = [("car", "vehicle", "auto", "automobile"), ("money", "cash", "funds"), ("buy", "purchase", "bought"),
            ("job", "work", "career"), ("house", "home"), ("idea", "plan"), ("doctor", "physician"),
            ("kid", "child", "children"), ("big", "large"), ("fix", "repair")]
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})(\d{2})-(\w+)")


def stem(word: str) -> str:
    """A crude English stem: plural/-ed/-ing off, a doubled last letter undone, a final e dropped. Good enough to tie
    garden/gardens and plant/planting/planted together."""
    w = norm(word)
    for suf, rep in (("ies", ""), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not (suf == "s" and w.endswith("ss")):
            w = w[:-len(suf)] + rep
            break
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "aeiouls":
        w = w[:-1]
    if len(w) > 3 and w[-1] == "y":
        w = w[:-1]
    if len(w) > 3 and w.endswith("e"):
        w = w[:-1]
    return w


def terms(topic: str) -> list[set[str]]:
    """One set of acceptable stems per query word (the word's own stem and its synonyms'); filler words are dropped."""
    ws = [w for w in (norm(x) for x in topic.split()) if w]
    ws = [w for w in ws if w not in STOP] or ws
    out = []
    for w in ws:
        group = {stem(w)}
        for syn in SYNONYMS:
            if group & {stem(s) for s in syn}:
                group |= {stem(s) for s in syn}
        out.append(group)
    return out


def score(count: int, day: date, today: date) -> float:
    """Mentions, discounted by age: halves every HALF_LIFE_DAYS."""
    return count * 0.5 ** (max(0, (today - day).days) / HALF_LIFE_DAYS)


def when(memo: str) -> datetime | None:
    m = NAME.match(memo)
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)}{m.group(3)}{m.group(4)}", "%Y-%m-%d %H%M%S") if m else None
    except ValueError:
        return None


def candidates(archive: Path, groups: list[set[str]]) -> list[str]:
    """Memos of the index that contain every term (by stem)."""
    dbp = wordsmod.db_path(archive)
    if not dbp.is_file():
        raise FileNotFoundError(f"no {dbp}: run `stenographr words --index` first")
    db = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)
    try:
        vocab = [r[0] for r in db.execute("SELECT DISTINCT word FROM words")]
        memos: set[str] | None = None
        for g in groups:
            match = [w for w in vocab if stem(w) in g]
            have: set[str] = set()
            for i in range(0, len(match), 500):
                part = match[i:i + 500]
                have |= {r[0] for r in db.execute(f"SELECT DISTINCT memo FROM words WHERE word IN ({','.join('?' * len(part))})", part)}
            memos = have if memos is None else memos & have
        return sorted(memos or [])
    finally:
        db.close()


def passages(words: list[dict], groups: list[set[str]]) -> tuple[int, list[dict]]:
    """(number of mentions, [{text, start, end}] one per sentence that has one), in time order."""
    allstems = set().union(*groups)
    hit = [i for i, w in enumerate(words) if stem(w["w"]) in allstems]
    out: list[dict] = []
    last_end = -1
    for i in hit:
        if i <= last_end:
            continue
        a = i
        while a > 0 and not re.search(r"[.!?…][\"')\]]*$", words[a - 1]["w"]):
            a -= 1
        b = i
        while b < len(words) - 1 and not re.search(r"[.!?…][\"')\]]*$", words[b]["w"]):
            b += 1
        if b - a + 1 > MAX_WORDS:
            a, b = max(a, i - 15), min(b, i + 15)
        last_end = b
        out.append({"text": " ".join(w["w"] for w in words[a:b + 1]), "start": words[a]["s"], "end": words[b]["e"]})
    return len(hit), out


def about(archive: Path, topic: str, since: date | None = None, today: date | None = None) -> list[dict]:
    """[{memo, when, count, score, passages, audio, duration}] best first."""
    today = today or date.today()
    groups = terms(topic)
    if not groups:
        return []
    results = []
    for memo in candidates(archive, groups):
        dt = when(memo)
        if dt is None or (since and dt.date() < since):
            continue
        f = archive / "audio" / (memo + SUFFIX)
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            count, ps = passages(data["words"], groups)
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"stenographr: {f.name}: skipped ({type(e).__name__}: {e})", file=sys.stderr)
            continue
        if ps:
            results.append(dict(memo=memo, when=dt, count=count, score=score(count, dt.date(), today), passages=ps,
                                audio=data.get("audio", ""), duration=data.get("duration")))
    results.sort(key=lambda r: (-r["score"], -r["when"].timestamp()))
    return results


def cut(archive: Path, r: dict, p: dict, out_dir: Path) -> Path | None:
    """The passage as a wav in out_dir (padded like `words --export`); an existing file is left as it is. None: could not be cut."""
    src = wordsmod.find_audio(archive, r["memo"], r["audio"])
    if src is None:
        print(f"stenographr: {r['memo']}: audio not found; skipped", file=sys.stderr)
        return None
    total = r["duration"] or (len(clipmod.extract_audio(src)) / clipmod.SR)
    a, b = max(0.0, p["start"] - PAD_BEFORE), min(float(total), p["end"] + PAD_AFTER)
    out = out_dir / f"{r['memo']}-{int(round(a * 1000)):07d}.wav"
    if out.exists():
        print(f"stenographr: {out.name}: exists; left as it is", file=sys.stderr)
        return out
    out_dir.mkdir(parents=True, exist_ok=True)
    return out if wordsmod.cut_wav(src, a, b - a, out) else None


def show(archive: Path, results: list[dict], clips: Path | None) -> int:
    """Print the results; returns how many clips could not be cut."""
    failed = 0
    for r in results:
        print(f"{r['when']:%Y-%m-%d %H:%M}  {NAME.match(r['memo']).group(5)}  ({r['count']} mention{'s' if r['count'] != 1 else ''})")
        for p in r["passages"]:
            print(f"  {p['text']}")
            if clips:
                path = cut(archive, r, p, clips)
                if path:
                    print(f"  -> {path}")
                else:
                    failed += 1
    return failed
