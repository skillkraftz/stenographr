"""The names list (`names.toml`, next to the config file): names the model mishears, written right.

One line per name: `"Right Spelling" = ["heard one", "heard two"]`. Only the variants listed are replaced (no fuzzy
matching: a wrong replacement is worse than a wrong spelling). Whole words, any case, spaces and hyphens between the words
count as the same thing, the longest variant wins, and what surrounds a match (punctuation, a possessive 's) stays.
A plural "s" right after a variant is allowed and kept ("dash beams" -> "dashbeams").

It is read again whenever the file changes. A missing file changes nothing; a broken one is logged once and ignored.
Nothing here may ever lose or delay a note: `correct()` returns the text as it was if anything goes wrong.
"""
from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

HEADER = '# stenographr names: "Right Spelling" = ["heard variant", ...]. `stenographr names add` rewrites this file.\n'
_cache: dict[str, tuple] = {}                  # path -> (file version, names, error)
_logged: set[tuple] = set()


class NamesError(Exception):
    """The names file cannot be used: the message says which file and why."""


def key(text: str) -> str:
    """What makes two spellings the same: case, and spaces/hyphens between words, do not count."""
    return " ".join(w for w in re.split(r"[\s-]+", text.lower()) if w)


def check(text: str) -> str:
    """A name or variant as it will be stored (outer and doubled blanks gone); NamesError if it cannot be one."""
    t = " ".join(text.split())
    if not re.search(r"\w", t) or not t.isprintable():
        raise NamesError(f"{text!r} is not a name (it needs a letter or digit and no control characters)")
    return t


def read(path: Path) -> dict[str, list[str]]:
    """{right spelling: [heard variants]}; {} if there is no file; NamesError if it is broken."""
    try:
        if not path.exists():
            return {}
        if not path.is_file():
            raise NamesError(f"{path}: not a file")
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        out: dict[str, list[str]] = {}
        for right, heard in data.items():
            if not isinstance(heard, list) or not all(isinstance(h, str) for h in heard):
                raise NamesError(f'{path}: "{right}" must be a list of strings, like ["heard one", "heard two"]')
            out[check(right)] = [check(h) for h in heard]
        return out
    except (OSError, ValueError) as e:         # ValueError: TOMLDecodeError and bad UTF-8
        raise NamesError(f"cannot read {path}: {e}") from None


def load(path: Path, log=None) -> dict[str, list[str]]:
    """read(), kept until the file changes; a broken file gives {} and one log line per version of it."""
    try:
        st = os.stat(path)
        version = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
    except OSError:
        return {}
    have = _cache.get(str(path))
    if have is None or have[0] != version:
        try:
            have = (version, read(path), None)
        except NamesError as e:
            have = (version, {}, str(e))
        _cache[str(path)] = have
    if have[2] and log is not None and (str(path), version) not in _logged:
        _logged.add((str(path), version))
        log.error("names", f"{have[2]}: names are not corrected until it is fixed")
    return have[1]


def _pattern(spelling: str) -> re.Pattern:
    body = r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", spelling) if w)
    # whole words: no letter before or after, also not across an apostrophe ("don" is not in "don't"), except 's
    # an optional plural "s" after the match ("dash beams" -> "dashbeams"): the group "pl"
    return re.compile(rf"(?<!\w)(?<!\w['’]){body}(?P<pl>s)?(?!\w)(?!['’](?!s(?!\w))\w)", re.IGNORECASE)


def spans(text: str, names: dict[str, list[str]]) -> list[tuple[int, int, str, str]]:
    """[(from, to, right spelling, replacement)] in text order, no overlaps. The longest variant claims its words first.
    A right spelling that is already there is a span too, replaced by itself, so no shorter variant rewrites part of it.
    A variant listed under two names is ambiguous and is not used."""
    owners: dict[str, set[str]] = {}
    for right, heard in names.items():
        for h in heard:
            owners.setdefault(key(h), set()).add(right)
    patterns = [(k, next(iter(r)), False) for k, r in owners.items() if len(r) == 1]
    patterns += [(key(right), right, True) for right in names if key(right) not in owners]
    found: list[tuple[int, int, str, str]] = []
    for k, right, keep in sorted(patterns, key=lambda p: (-len(p[0]), p[0])):
        for m in _pattern(k).finditer(text):
            if all(m.end() <= a or m.start() >= b for a, b, _, _ in found):
                found.append((m.start(), m.end(), right, m.group() if keep else right + (m.group("pl") or "")))
    return sorted(found)


def apply(text: str, names: dict[str, list[str]]) -> str:
    out, last = [], 0
    for a, b, _, repl in spans(text, names):
        out += [text[last:a], repl]
        last = b
    return "".join(out) + text[last:]


def correct(cfg, log, text: str) -> str:
    """`text` with the names file of `cfg` applied; the text as it was if anything goes wrong."""
    try:
        return apply(text, load(cfg.names_file, log))
    except Exception as e:                           # noqa: BLE001 - never lose a note over a name
        log.error("names", f"not applied: {type(e).__name__}: {e}")
        return text


def correct_segments(cfg, log, segments: list[dict]) -> list[dict]:
    return [{**s, "text": correct(cfg, log, s["text"])} for s in segments]


# ---------------------------------------------------------------- editing (`stenographr names`)

def write(path: Path, names: dict[str, list[str]]) -> None:
    """Atomically: a temp file next to it, then a rename over it (a symlinked names file stays a symlink)."""
    target = Path(os.path.realpath(path))
    target.parent.mkdir(parents=True, exist_ok=True)
    quote = lambda s: json.dumps(s, ensure_ascii=False)          # a JSON string is a TOML basic string
    text = HEADER + "".join(f"{quote(r)} = [{', '.join(map(quote, h))}]\n" for r, h in names.items())
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if target.exists():
            os.chmod(tmp, target.stat().st_mode & 0o7777)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def add(path: Path, right: str, heard: list[str]) -> list[str]:
    """Add variants to a name (new or existing). Returns the name's variants. NamesError if one belongs to another name."""
    names = read(path)
    right = check(right)
    old = next((r for r in names if key(r) == key(right)), None)
    variants = names.get(old, []) if old else []
    for h in map(check, heard):
        for other, hs in names.items():
            if other != old and (key(h) == key(other) or key(h) in map(key, hs)):
                raise NamesError(f'"{h}" already belongs to "{other}"')
        if key(h) not in map(key, variants):
            variants.append(h)
    names = {right if r == old else r: (variants if r == old else h) for r, h in names.items()}
    names[right] = variants
    write(path, names)
    return variants


def remove(path: Path, what: str) -> str | None:
    """Remove a whole name, or else one heard variant (a name with none left goes too). A line saying what went, or None."""
    names = read(path)
    for right in names:
        if key(right) == key(what):
            del names[right]
            write(path, names)
            return f'removed "{right}"'
    for right, heard in names.items():
        left = [h for h in heard if key(h) != key(what)]
        if len(left) != len(heard):
            if left:
                names[right] = left
            else:
                del names[right]
            write(path, names)
            return f'removed "{what}" from "{right}"' + ("" if left else " (no variants left: name removed)")
    return None
