"""Word timings of a memo, a search index over them, and cutting words out of the audio.

`words AUDIO` -> <stem>.words.json next to the audio (derived, can be rebuilt); `--index` -> <archive>/words.sqlite;
`--find WORD` lists hits; `--export DIR` cuts each hit into a wav. Local only; the audio is only ever read.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import clip as clipmod
from .log import Log
from .runner import Engines, transcribe_audio

FRAME = 0.08               # the model's frame step; the duration of a token when the model gives none
SNAP_RADIUS = 0.1          # a cut boundary moves to the quietest point within this many seconds
FADE = 0.015
PAD_BEFORE, PAD_AFTER = 0.2, 0.3   # export margins around the word times (words clip without them)
SUFFIX = ".words.json"
CONTEXT = 4                # words of context each side in the index
# Andy's own voice: phone/live/type/notes memos (audio/<start>-<mode>[-n].<ext>); never calls, audiobooks or music
MEMO = re.compile(r"-(phone|live|type|notes)(-\d+)?\.(webm|opus|m4a|ogg|wav|mp3)$")


# ---- word times from tokens

def words_from_tokens(tokens: list[str], timestamps: list[float], durations: list[float], offset: float,
                      limit: float) -> list[dict]:
    """A token that starts with a space starts a word; the following tokens (pieces, punctuation) belong to it. Start =
    the first token's time, end = the last word piece's time + duration (punctuation does not extend it); never past
    the next word's start or `limit`. `offset` shifts the times to the clock of the whole file."""
    words: list[dict] = []
    fresh = True
    for i, tok in enumerate(tokens):
        piece = tok.replace("▁", " ")
        if not piece.strip():
            fresh = True
            continue
        s = offset + float(timestamps[i])
        e = s + (float(durations[i]) if i < len(durations) and durations[i] > 0 else FRAME)
        if fresh or piece[0] == " " or not words:
            words.append({"w": piece.strip(), "s": s, "e": e})
        else:
            words[-1]["w"] += piece
            if piece.strip(" ,.;:!?\"')]}-"):
                words[-1]["e"] = e
        fresh = False
    for i, w in enumerate(words):
        end = min(w["e"], limit)
        if i + 1 < len(words):
            end = min(end, words[i + 1]["s"])
        w["s"] = round(w["s"], 3)
        w["e"] = round(max(end, w["s"]), 3)
    return words


def default_out(audio: Path) -> Path:
    return audio.with_name(audio.stem + SUFFIX)


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def make_words(cfg, log: Log, engines: Engines, audio_path: Path, out: Path, requested: str) -> Path:
    """Transcribe `audio_path` (the same long-audio path as a transcript) and write its word times to `out`."""
    if out.exists() and out.resolve() == audio_path.resolve():
        raise OSError(f"{out} is the audio itself; refusing to overwrite it")
    audio = clipmod.extract_audio(audio_path)
    segments, _ = transcribe_audio(cfg, log, engines, audio_path.name, audio, requested, method="transcribe_words")
    words = [w for s in segments for w in s.get("words", [])]
    write_json(out, {"audio": str(audio_path.absolute()), "engine": cfg.engine, "duration": round(len(audio) / clipmod.SR, 3),
                     "words": words})
    log.info(audio_path.name, f"words: {len(words)} words -> {out}")
    return out


def memo_audio(archive: Path) -> list[Path]:
    d = archive / "audio"
    return sorted(p for p in d.iterdir() if p.is_file() and MEMO.search(p.name)) if d.is_dir() else []


def backfill(cfg, log: Log, requested: str) -> int:
    """words.json for every memo in <archive>/audio that has none (phone/live/type/notes only)."""
    todo = [p for p in memo_audio(cfg.archive) if not default_out(p).exists()]
    print(f"{len(todo)} memos without word times", file=sys.stderr)
    engines, failed = Engines(cfg, log), 0
    for n, p in enumerate(todo, 1):
        try:
            make_words(cfg, log, engines, p, default_out(p), requested)
            print(f"[{n}/{len(todo)}] {default_out(p)}", file=sys.stderr)
        except Exception as e:                           # noqa: BLE001 - carry on with the next memo
            failed += 1
            log.error(p.name, f"words: {type(e).__name__}: {e}")
            print(f"stenographr: {p.name}: {e}", file=sys.stderr)
    return 1 if failed else 0


# ---- index

def norm(word: str) -> str:
    return re.sub(r"^\W+|\W+$", "", word.lower())


def db_path(archive: Path) -> Path:
    return archive / "words.sqlite"


def index(archive: Path) -> tuple[int, int]:
    """Add every <archive>/audio/*.words.json that is new or changed. Returns (memos indexed, memos already there)."""
    db = sqlite3.connect(db_path(archive))
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS memos(memo TEXT PRIMARY KEY, audio TEXT, mtime INTEGER);
            CREATE TABLE IF NOT EXISTS words(word TEXT, memo TEXT, start REAL, end REAL, text_context TEXT);
            CREATE INDEX IF NOT EXISTS words_word ON words(word);""")
        done = skipped = 0
        for f in sorted((archive / "audio").glob("*" + SUFFIX)):
            memo, mtime = f.name[:-len(SUFFIX)], f.stat().st_mtime_ns
            row = db.execute("SELECT mtime FROM memos WHERE memo=?", (memo,)).fetchone()
            if row and row[0] == mtime:
                skipped += 1
                continue
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                ws = data["words"]
                rows = []
                for i, w in enumerate(ws):
                    a, b = max(0, i - CONTEXT), i + CONTEXT + 1
                    ctx = ("… " if a else "") + " ".join(x["w"] for x in ws[a:b]) + (" …" if b < len(ws) else "")
                    rows.append((norm(w["w"]), memo, w["s"], w["e"], ctx))
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f"stenographr: {f.name}: not indexed ({type(e).__name__}: {e})", file=sys.stderr)
                continue
            db.execute("DELETE FROM words WHERE memo=?", (memo,))
            db.executemany("INSERT INTO words VALUES (?,?,?,?,?)", [r for r in rows if r[0]])
            db.execute("INSERT OR REPLACE INTO memos VALUES (?,?,?)", (memo, data.get("audio", ""), mtime))
            done += 1
        db.commit()
        return done, skipped
    finally:
        db.close()


def find(archive: Path, word: str) -> list[dict]:
    """Hits of `word` (case and punctuation ignored): [{memo, audio, start, end, context}], by memo then time."""
    if not db_path(archive).is_file():
        raise FileNotFoundError(f"no {db_path(archive)}: run `stenographr words --index` first")
    db = sqlite3.connect(f"file:{db_path(archive)}?mode=ro", uri=True)
    try:
        q = db.execute("SELECT w.memo, m.audio, w.start, w.end, w.text_context FROM words w JOIN memos m USING(memo) "
                       "WHERE w.word=? ORDER BY w.memo, w.start", (norm(word),))
        return [dict(memo=a, audio=b, start=c, end=d, context=e) for a, b, c, d, e in q]
    finally:
        db.close()


def hit_line(h: dict) -> str:
    return f'{h["memo"]}  {h["start"]:.2f}–{h["end"]:.2f}  "{h["context"]}"'


# ---- cutting

def snap(audio: np.ndarray, t: float, sr: int = clipmod.SR, radius: float = SNAP_RADIUS, frame: float = 0.01) -> float:
    """The quietest 10 ms frame (lowest RMS; the one nearest `t` among equals) within `radius` seconds of `t`: the time of its centre."""
    n = int(frame * sr)
    lo = max(0, int((t - radius) * sr))
    hi = min(len(audio), int((t + radius) * sr) + n)
    k = (hi - lo) // n
    if k < 1:
        return t
    rms = np.sqrt(np.mean(audio[lo:lo + k * n].astype(np.float64).reshape(k, n) ** 2, axis=1))
    centres = (lo + (np.arange(k) + 0.5) * n) / sr
    best = np.flatnonzero(rms <= rms.min() + 1e-9)
    return float(centres[best[np.argmin(np.abs(centres[best] - t))]])


def cut_bounds(audio: np.ndarray, start: float, end: float, pad_before: float = PAD_BEFORE, pad_after: float = PAD_AFTER,
               raw: bool = False, snapped: bool = False) -> tuple[float, float]:
    """The cut for a word at start-end. raw: exactly those times. Else the window is widened by the pads (the model's word
    times are tight: measured, raw cuts clip words) and clamped to the audio; with `snapped` each edge of that window then
    moves to the quietest point within +-100 ms (off by default: measured, it lost hits in running speech)."""
    if raw:
        return start, end
    total = len(audio) / clipmod.SR
    a0, b0 = max(0.0, start - pad_before), min(total, end + pad_after)
    if not snapped:
        return a0, b0
    a, b = snap(audio, a0), snap(audio, b0)
    a, b = max(0.0, a), min(total, b)
    return (a, b) if b - a >= 0.04 else (a0, b0)


def find_audio(archive: Path, memo: str, recorded: str = "") -> Path | None:
    """The memo's audio file: the path the words.json recorded, else <archive>/audio/<memo>.*"""
    if recorded and Path(recorded).is_file():
        return Path(recorded)
    src = archive / "audio" / memo
    if src.is_file():
        return src
    cands = [c for c in (archive / "audio").glob(memo + ".*") if not c.name.endswith(SUFFIX)]
    return cands[0] if cands else None


def cut_wav(src: Path, a: float, d: float, out: Path) -> bool:
    """`d` seconds of `src` from `a` into `out` (mono 16-bit wav, 15 ms fades); never overwrites. False (and says why) on failure."""
    f = min(FADE, d / 3)
    p = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-n", "-ss", f"{a:.3f}", "-t", f"{d:.3f}", "-i", str(src),
         "-af", f"afade=t=in:d={f:.3f},afade=t=out:st={d - f:.3f}:d={f:.3f}", "-c:a", "pcm_s16le", str(out)],
        capture_output=True, text=True)
    if p.returncode != 0:
        print(f"stenographr: {out.name}: ffmpeg failed: {p.stderr.strip()[:200]}", file=sys.stderr)
        return False
    return True


def export(archive: Path, hits: list[dict], word: str, out_dir: Path, pad_before: float = PAD_BEFORE,
           pad_after: float = PAD_AFTER, raw: bool = False, snapped: bool = False) -> int:
    """One wav per hit in `out_dir`, cut from the memo audio (never touched). Returns how many were written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cache: tuple[str, np.ndarray] | None = None
    written = 0
    for h in hits:
        src = find_audio(archive, h["memo"], h["audio"])
        if src is None:
            print(f"stenographr: {h['memo']}: audio not found; skipped", file=sys.stderr)
            continue
        if cache is None or cache[0] != str(src):
            cache = (str(src), clipmod.extract_audio(src))
        a, b = cut_bounds(cache[1], h["start"], h["end"], pad_before, pad_after, raw, snapped)
        d = b - a
        out = out_dir / f"{norm(word) or 'word'}-{h['memo']}-{int(round(a * 1000)):07d}{'-raw' if raw else ''}.wav"
        if out.exists():
            print(f"stenographr: {out.name}: exists; left as it is", file=sys.stderr)
            continue
        if not cut_wav(src, a, d, out):
            continue
        print(out)
        written += 1
    return written
