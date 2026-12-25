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
from . import names as namesmod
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


def candidates(archive: Path, groups: list[set[str]], names: dict | None = None) -> list[str]:
    """Memos of the index that contain every term (by stem), or for a term that is part of a name, the words of one of
    its heard variants (passages() then checks that they really stand together)."""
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
            for right, heard in (names or {}).items():
                if not g & {stem(w) for w in right.split()}:
                    continue
                for variant in [right, *heard]:       # the right spelling too: the index has "blue finch's"
                    inall: set[str] | None = None
                    for part_ in namesmod.key(variant).split():
                        # the index keeps "dash-beam" and "beam's" as one word each
                        like = [w for w in vocab if w == part_ or part_ in re.split(r"[-'’]", w) or part_ + "s" in re.split(r"[-'’]", w)]
                        ms: set[str] = set()
                        for w in like:
                            ms |= {r[0] for r in db.execute("SELECT DISTINCT memo FROM words WHERE word = ?", (w,))}
                        inall = ms if inall is None else inall & ms
                    have |= inall or set()
            memos = have if memos is None else memos & have
        return sorted(memos or [])
    finally:
        db.close()


def heard_stems(words: list[dict], names: dict) -> tuple[list[set[str]], set[int]]:
    """Per word the stems it counts as: its own, and for words that are (part of) a name in `names`, those of the right
    spelling too. Also the indexes of a name's second and later words (a name is one mention)."""
    stems = [{stem(w["w"])} for w in words]
    later: set[int] = set()
    text, at = "", []
    for w in words:
        at.append((len(text), len(text) + len(w["w"])))
        text += w["w"] + " "
    for a, b, right, _ in namesmod.spans(text, names):
        covered = [i for i, (x, y) in enumerate(at) if x < b and y > a]
        for i in covered:
            stems[i] |= {stem(w) for w in right.split()}
        later.update(covered[1:])
    return stems, later


def passages(words: list[dict], groups: list[set[str]], names: dict | None = None) -> tuple[int, list[dict]]:
    """(number of mentions, [{text, start, end}] one per sentence that has one), in time order; (0, []) if a term is
    nowhere in the memo. The times are those of the heard words; the text is shown with the names written right."""
    allstems = set().union(*groups)
    stems, later = heard_stems(words, names or {})
    if not all(any(g & s for s in stems) for g in groups):
        return 0, []
    hit = [i for i, s in enumerate(stems) if s & allstems]
    mentions = len([i for i in hit if i not in later])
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
        text = namesmod.apply(" ".join(w["w"] for w in words[a:b + 1]), names or {})
        out.append({"text": text, "start": words[a]["s"], "end": words[b]["e"]})
    return mentions, out


def about(archive: Path, topic: str, since: date | None = None, today: date | None = None,
          names: dict | None = None) -> list[dict]:
    """[{memo, when, count, score, passages, audio, duration}] best first. With `names` (names.py) a memo is found by a
    name's right spelling even where a variant was heard."""
    today = today or date.today()
    names = names or {}
    groups = terms(namesmod.apply(topic, names))
    if not groups:
        return []
    results = []
    for memo in candidates(archive, groups, names):
        dt = when(memo)
        if dt is None or (since and dt.date() < since):
            continue
        f = archive / "audio" / (memo + SUFFIX)
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            count, ps = passages(data["words"], groups, names)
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
