"""Video -> audio -> segments -> .txt (+ archive copy)."""
from __future__ import annotations

import datetime as dt
import os
import re
import subprocess
from pathlib import Path

import numpy as np

SR = 16000
# Samsung camera names: YYYYMMDD_HHMMSS, optionally followed by a suffix (20261108_063820_1.mp4)
_SAMSUNG = re.compile(r"^(\d{8})_(\d{6})(?!\d)")


def samsung_start(name: str) -> dt.datetime | None:
    """The recording start in a Samsung file name, or None (not that pattern, or an impossible date)."""
    m = _SAMSUNG.match(name)
    if not m:
        return None
    try:
        return dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    except ValueError:
        return None


def kind(video: Path) -> str:
    """'clip' for a phone (Samsung-named) video, 'other' for anything else."""
    return "clip" if samsung_start(video.name) else "other"


def recording_start(video: Path, recorded_at: str | None) -> tuple[dt.datetime, str]:
    """Samsung file name, else --recorded-at, else mtime. Returns (time, which one won)."""
    t = samsung_start(video.name)
    if t:
        return t, "file name"
    if recorded_at:
        s = recorded_at.strip().replace("T", " ")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return dt.datetime.strptime(s, fmt), "--recorded-at"
            except ValueError:
                pass
        raise ValueError(f"cannot parse --recorded-at {recorded_at!r} (use 'YYYY-MM-DD HH:MM[:SS]')")
    return dt.datetime.fromtimestamp(video.stat().st_mtime).replace(microsecond=0), "file mtime"


def probe_duration(video: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        raise RuntimeError(f"ffprobe could not read {video.name}: {out.stderr.strip()[:300]}")


def has_audio(video: Path) -> bool:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
         str(video)], capture_output=True, text=True)
    return bool(out.stdout.strip())


def extract_audio(video: Path) -> np.ndarray:
    """16 kHz mono float32, straight from ffmpeg's pipe (no temp file)."""
    p = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(SR),
         "-f", "f32le", "-"], capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({p.returncode}): {p.stderr.decode(errors='replace').strip()[:300]}")
    if not p.stdout:
        raise RuntimeError("ffmpeg produced no audio (video has no audio stream?)")
    return np.frombuffer(p.stdout, dtype=np.float32)


def hms(seconds: float) -> str:
    s = int(seconds)                  # floor
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def time_of_day(start: dt.datetime, offset: float) -> str:
    return (start + dt.timedelta(seconds=int(offset))).strftime("%H:%M:%S")


def render_text(video: Path, start: dt.datetime, duration: float, engine: str, device: str,
              segments: list[dict], now: dt.datetime, note: str | None = None) -> str:
    lines = [
        f"# {video.stem} · recorded {start:%Y-%m-%d %H:%M} · {hms(duration)}",
        f"source: {video}",
        f"engine: {engine} ({device}) · transcribed {now:%Y-%m-%d %H:%M}",
        "",
    ]
    if note:                          # e.g. "(no audio)": still a transcript, so callers don't retry forever
        lines.append(note)
    for s in segments:
        lines.append(f"[{hms(s['start'])} → {hms(s['end'])} | {time_of_day(start, s['start'])}] {s['text']}")
    return "\n".join(lines) + "\n"


def write_exclusive(path: Path, text: str) -> None:
    """Create path or fail (FileExistsError): a transcript exists at most once per source file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as f:
        f.write(text)


_MEDIA = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi", ".3gp", ".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac"}


def shares_stem(video: Path) -> bool:
    """True when another media file with the same stem sits next to `video` (a.mp4 and a.mov)."""
    try:
        return any(p.stem == video.stem and p.suffix.lower() in _MEDIA and p.name != video.name
                   for p in video.absolute().parent.iterdir())
    except OSError:
        return False


def stem_of(video: Path) -> str:
    """The name a transcript is built from: the stem, or `<stem>.<ext>` when a same-stem sibling exists, so
    a.mp4 and a.mov never collide (and neither is refused as 'already transcribed')."""
    return f"{video.stem}{video.suffix.lower()}" if shares_stem(video) else video.stem


def archive_rel(video: Path, start: dt.datetime, how: str) -> str:
    """Archive path of the transcript, relative to the archive root; both folders are flat.
      Samsung name: clips/clip-<recording start><suffix>.txt, suffix = whatever follows the timestamp
                    (so 20251127_155055_001 stays distinct from 20251127_155055)
      anything else: other/<YYYY-MM-DD of the recording start>-<stem>.txt
      A same-stem sibling (a.mp4 next to a.mov) adds its extension: other/<date>-a.mov.txt"""
    ext = video.suffix.lower() if shares_stem(video) else ""
    if how == "file name":
        return f"clips/clip-{start:%Y-%m-%d-%H%M%S}{video.stem[15:]}{ext}.txt"
    return f"other/{start:%Y-%m-%d}-{video.stem}{ext}.txt"


def manifest_line(now: dt.datetime, kind_: str, stem: str, tail: str) -> str:
    """One line of steno-YYYY-MM-DD.txt. `tail` is '→ <archive path>', '· FAILED: ...' or '· refused: ...'."""
    return f"{kind_}: {now:%Y-%m-%d %H:%M:%S} · {stem} {tail}\n"
