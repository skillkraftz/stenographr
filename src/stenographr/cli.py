from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

from . import clip as clipmod
from . import config as configmod
from . import names as namesmod
from .log import Log
from .runner import Engines, transcribe_audio
from .srt import write_srt
from . import daily, dictate, keybind, live as livemod, live_popup as popup, recall as recallmod


def _q(path) -> str:
    return "'" + str(path).replace("'", "'\\''") + "'"


def _targets(video: Path, out_dir: Path, start: dt.datetime, how: str, cfg) -> list[Path]:
    return [out_dir / f"{clipmod.stem_of(video)}.txt", cfg.archive / clipmod.archive_rel(video, start, how)]


def _existing(video: Path, out_dir: Path, start: dt.datetime, how: str, cfg) -> list[Path]:
    """Transcripts already there, under the new name (a.mp4.txt) or the old plain one (a.txt)."""
    old = [out_dir / f"{video.stem}.txt", cfg.archive / clipmod.archive_rel(video, start, how, legacy=True)]
    return [p for p in _targets(video, out_dir, start, how, cfg) + old if os.path.lexists(p)]


def _manifest(cfg, log: Log, video: Path, result: str) -> None:
    """Append one line to <archive>/steno-<today>.txt. A manifest failure is logged, never fatal."""
    now = dt.datetime.now()
    try:
        path = cfg.archive / f"steno-{now:%Y-%m-%d}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        daily.append_line(path, clipmod.manifest_line(now, clipmod.kind(video), clipmod.stem_of(video), result))
    except OSError as e:
        log.error(video.name, f"could not write the daily manifest: {type(e).__name__}: {e}")


def _write_both(log: Log, name: str, p1: Path, p2: Path, txt: str) -> None:
    """Both transcript files or neither: if the second cannot be written, the first is removed again (and the
    caller counts the source as failed), so a retry is never refused over a half-written pair."""
    clipmod.write_exclusive(p1, txt)
    try:
        clipmod.write_exclusive(p2, txt)
    except Exception as e:                           # noqa: BLE001
        try:
            p1.unlink()
            log.error(name, f"could not write {p2} ({type(e).__name__}: {e}); removed {p1} again")
        except OSError as e2:
            log.error(name, f"could not write {p2} ({type(e).__name__}: {e}) and could not remove {p1}: {e2}")
        raise


def _transcribe_one(cfg, log: Log, engines: Engines, video: Path, out_dir: Path, requested: str,
                    start: dt.datetime, how: str) -> None:
    name = video.name
    log.info(name, f"start: engine={cfg.engine}")
    duration = clipmod.probe_duration(video)
    if not clipmod.has_audio(video):
        txt = clipmod.render_text(video, start, duration, cfg.engine, "none", [], dt.datetime.now(), note="(no audio)")
        p1, p2 = _targets(video, out_dir, start, how, cfg)
        _write_both(log, name, p1, p2, txt)
        log.info(name, f"finish: no audio stream, wrote placeholder {p1} and {p2}")
        _manifest(cfg, log, video, f"→ {clipmod.archive_rel(video, start, how)}")
        print(p1)
        return
    audio = clipmod.extract_audio(video)

    segments, device = transcribe_audio(cfg, log, engines, name, audio, requested)

    txt = clipmod.render_text(video, start, duration, cfg.engine, device, segments, dt.datetime.now())
    p1, p2 = _targets(video, out_dir, start, how, cfg)
    _write_both(log, name, p1, p2, txt)
    log.info(name, f"finish: {len(segments)} segments, recording start from {how}; wrote {p1} and {p2}")
    _manifest(cfg, log, video, f"→ {clipmod.archive_rel(video, start, how)}")
    print(p1)


def _archive_ok(cfg) -> bool:
    problem = configmod.archive_problem(cfg)
    if problem:
        print(f"stenographr: {problem}", file=sys.stderr)
    return problem is None


def cmd_clip(args) -> int:
    cfg = configmod.load(args.config)
    if not _archive_ok(cfg):
        return 1
    log = Log(cfg.archive / "steno.log")
    engines = Engines(cfg, log)
    failed = 0
    for v in args.video:
        video = Path(v)
        try:
            if not video.is_file():
                raise FileNotFoundError(f"no such file: {video}")
            out_dir = Path(args.out).absolute() if args.out else video.absolute().parent
            start, how = clipmod.recording_start(video, args.recorded_at)
            have = _existing(video, out_dir, start, how, cfg)
            if have:                                  # one transcript per source file: refuse, say how to redo
                failed += 1
                rm = "rm " + " ".join(_q(p) for p in have)
                log.warn(video.name, f"refused: already transcribed: {' '.join(map(str, have))}")
                _manifest(cfg, log, video, "· refused: already transcribed")
                print(f"stenographr: {video.name}: already transcribed ({' and '.join(map(str, have))}); "
                      f"to redo it: {rm}", file=sys.stderr)
                continue
            _transcribe_one(cfg, log, engines, video, out_dir, args.device or cfg.device, start, how)
        except Exception as e:                       # noqa: BLE001 - report and carry on with the next file
            failed += 1
            log.error(video.name, f"{type(e).__name__}: {e}")
            _manifest(cfg, log, video, "· FAILED: see steno.log")
            print(f"stenographr: {video.name}: {e}", file=sys.stderr)
    return 1 if failed else 0


def cmd_srt(args) -> int:
    src = Path(args.file)
    try:
        print(write_srt(src))
    except (OSError, ValueError) as e:                   # ValueError: not UTF-8 text
        print(f"stenographr: {e}", file=sys.stderr)
        return 1
    return 0


def _cfg_log(args):
    cfg = configmod.load(args.config)
    return cfg, Log(cfg.archive / "steno.log")


def _dictation_device(cfg) -> str:
    """live and notes use the CPU unless the config forces a device ([device] device = "gpu"); clip keeps auto."""
    return "cpu" if cfg.device == "auto" else cfg.device


def cmd_live(args) -> int:
    cfg, log = _cfg_log(args)
    if args.toggle:
        return popup.toggle(cfg, log, args.config)
    if not _archive_ok(cfg):
        return 1
    problem = dictate.state_dir_problem()
    if problem:
        print(f"stenographr: {problem}", file=sys.stderr)
        return 1
    return livemod.run(cfg, log, args.device or _dictation_device(cfg), popup=args.popup, headless=args.headless)


def cmd_notes(args) -> int:
    cfg, log = _cfg_log(args)
    if not _archive_ok(cfg):
        return 1
    problem = dictate.state_dir_problem()
    if problem:
        print(f"stenographr: {problem}", file=sys.stderr)
        return 1
    return dictate.notes(cfg, log, args.device or _dictation_device(cfg))


def cmd_recall(args) -> int:
    cfg, _ = _cfg_log(args)
    return recallmod.recall(cfg.archive, args.n)


def cmd_phone(args) -> int:
    from . import phone, phone_ctl
    cfg, log = _cfg_log(args)
    port = args.port or cfg.phone_port
    if args.install:
        return phone_ctl.install(args.config)
    if args.remove:
        return phone_ctl.remove()
    if args.action:
        from . import phone_cli
        return phone_cli.run(cfg, args.action, args.args, port, args.days, args.again)
    if args.args:
        print(f"stenographr: unexpected {' '.join(args.args)!r}", file=sys.stderr)
        return 2
    if not _archive_ok(cfg):
        return 1
    if args.backfill:
        return phone.backfill(cfg, log)
    return phone.run(cfg, log, args.device or _dictation_device(cfg), args.port, _version())


def cmd_words(args) -> int:
    from . import words as wordsmod
    cfg, log = _cfg_log(args)
    if not _archive_ok(cfg):
        return 1
    if args.export and not args.find:
        print("stenographr: --export needs --find WORD", file=sys.stderr)
        return 2
    if args.output and not args.audio:
        print("stenographr: -o needs an AUDIO file", file=sys.stderr)
        return 2
    if not (args.audio or args.index or args.find or args.backfill):
        print("stenographr: nothing to do: give an AUDIO file, --index, --find WORD or --backfill", file=sys.stderr)
        return 2
    device, rc = args.device or _dictation_device(cfg), 0
    if args.audio:
        audio = Path(args.audio)
        out = Path(args.output) if args.output else wordsmod.default_out(audio)
        try:
            if not audio.is_file():
                raise FileNotFoundError(f"no such file: {audio}")
            if out.suffix != ".json":
                raise OSError(f"{out}: the output must be a .json file")
            print(wordsmod.make_words(cfg, log, Engines(cfg, log), audio, out, device))
        except Exception as e:                           # noqa: BLE001
            log.error(audio.name, f"words: {type(e).__name__}: {e}")
            print(f"stenographr: {audio.name}: {e}", file=sys.stderr)
            return 1
    if args.backfill:
        rc = wordsmod.backfill(cfg, log, device)
    if args.index or args.backfill:
        done, skipped = wordsmod.index(cfg.archive)
        print(f"indexed {done} new, {skipped} already in {wordsmod.db_path(cfg.archive)}", file=sys.stderr)
    if args.find:
        try:
            hits = wordsmod.find(cfg.archive, args.find)
        except (OSError, ValueError) as e:
            print(f"stenographr: {e}", file=sys.stderr)
            return 1
        for h in hits:
            print(wordsmod.hit_line(h))
        if not hits:
            print(f"stenographr: no hits for {args.find!r}", file=sys.stderr)
            return 1
        if args.export:
            n = wordsmod.export(cfg.archive, hits, args.find, Path(args.export), pad_before=args.pad_before, pad_after=args.pad_after, raw=args.raw, snapped=args.snap)
            print(f"cut {n} of {len(hits)} into {args.export}", file=sys.stderr)
            rc = rc or (0 if n == len(hits) else 1)
    return rc


def cmd_about(args) -> int:
    from datetime import date
    from . import about as aboutmod
    cfg, log = _cfg_log(args)
    if not _archive_ok(cfg):
        return 1
    since = None
    if args.since:
        try:
            since = date.fromisoformat(args.since)
        except ValueError:
            print(f"stenographr: --since {args.since!r}: use YYYY-MM-DD", file=sys.stderr)
            return 2
    try:
        results = aboutmod.about(cfg.archive, args.topic, since, names=namesmod.load(cfg.names_file, log))
    except (OSError, ValueError) as e:
        print(f"stenographr: {e}", file=sys.stderr)
        return 1
    if not results:
        print(f"stenographr: nothing about {args.topic!r}", file=sys.stderr)
        return 1
    failed = aboutmod.show(cfg.archive, results, Path(args.clips) if args.clips else None)
    return 1 if failed else 0


def cmd_names(args) -> int:
    cfg, log = _cfg_log(args)
    path = cfg.names_file
    try:
        if args.action == "add":
            variants = namesmod.add(path, args.right, args.heard)
            print(f'{namesmod.check(args.right)}: {", ".join(variants)}')
        elif args.action == "remove":
            done = namesmod.remove(path, args.what)
            if done is None:
                print(f"stenographr: {args.what!r} is neither a name nor a variant in {path}", file=sys.stderr)
                return 1
            print(done)
        elif args.action == "test":
            print(namesmod.apply(args.text, namesmod.read(path)))
        else:
            names = namesmod.read(path)
            for right, heard in names.items():
                print(f'{right}: {", ".join(heard)}')
            if not names:
                print(f"stenographr: no names yet in {path}", file=sys.stderr)
    except (namesmod.NamesError, OSError) as e:          # a broken file is never rewritten
        print(f"stenographr: {e}", file=sys.stderr)
        if args.action == "test":
            print(args.text)
        return 1
    return 0


def cmd_update(args) -> int:
    from . import update
    return update.update()


def cmd_keybinding(args) -> int:
    import shutil
    try:
        if args.action == "install":
            exe = shutil.which("stenographr")
            if not exe:
                print("stenographr: not on PATH, cannot build the command", file=sys.stderr)
                return 1
            path = keybind.install(f"{os.path.abspath(exe)} live --toggle")
            print(f"installed {keybind.NAME!r} ({keybind.BINDING}) at {path}")
        else:
            print("removed" if keybind.remove() else "not installed")
    except Exception as e:                               # noqa: BLE001
        print(f"stenographr: gsettings failed: {e}", file=sys.stderr)
        return 1
    return 0


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version("stenographr")
    except PackageNotFoundError:      # run from source without an install
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="stenographr", description="Local speech-to-text")
    ap.add_argument("--config", help="config file (default ~/.config/stenographr/config.toml)")
    ap.add_argument("--version", action="version", version=f"stenographr {_version()}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("clip", help="transcribe video file(s) to .txt")
    c.add_argument("video", nargs="+")
    c.add_argument("--out", help="directory for the .txt (default: the video's own folder)")
    c.add_argument("--recorded-at", help="'YYYY-MM-DD HH:MM[:SS]' (used when the file name has no timestamp)")
    c.add_argument("--device", choices=["cpu", "gpu", "auto"], help="default: config (auto)")
    c.set_defaults(fn=cmd_clip)
    s = sub.add_parser("srt", help="write FILE.srt next to FILE.txt")
    s.add_argument("file")
    s.set_defaults(fn=cmd_srt)
    d = sub.add_parser("notes", help="live notes in this terminal until Ctrl+C")
    d.add_argument("--device", choices=["cpu", "gpu", "auto"], help="default: cpu (config [device] device overrides)")
    d.set_defaults(fn=cmd_notes)
    lv = sub.add_parser("live", help="live screen: phrases as you speak, clean text when you stop (never types, except the Append and Send buttons)")
    lv.add_argument("--popup", action="store_true", help="the Ctrl+` popup: records at once, one capture, then closes")
    lv.add_argument("--toggle", action="store_true",
                    help="Ctrl+`: stop the recording popup, or open a popup (never touches pane instances)")
    lv.add_argument("--device", choices=["cpu", "gpu", "auto"], help="default: cpu (config [device] device overrides)")
    lv.add_argument("--headless", action="store_true", help=argparse.SUPPRESS)      # tests: no terminal needed
    lv.set_defaults(fn=cmd_live)
    r = sub.add_parser("recall", help="copy a recent dictation back to the clipboard")
    r.add_argument("n", nargs="?", type=int, help="session number (skips the list)")
    r.set_defaults(fn=cmd_recall)
    k = sub.add_parser("keybinding", help="install/remove the Ctrl+` GNOME shortcut for live --toggle")
    k.add_argument("action", choices=["install", "remove"])
    k.set_defaults(fn=cmd_keybinding)
    ph = sub.add_parser("phone", help="take voice notes from dashbeam (foreground server, 127.0.0.1 only); list, failed, retry, send, title")
    ph.add_argument("action", nargs="?", choices=["list", "failed", "retry", "send", "title"],
                    help="none: run the server. list: recent notes; failed: notes not transcribed or delivered; "
                         "retry ID; send ID (to the manager); title ID TEXT")
    ph.add_argument("args", nargs="*", metavar="ID", help="the note's id (or its first characters) for retry/send/title")
    ph.add_argument("--days", type=int, default=1, help="with list: this many days back (default 1: today)")
    ph.add_argument("--again", action="store_true", help="with send: also a note that was already sent")
    ph.add_argument("--port", type=int, help="default: config [phone] port (3111); 0 = any free port")
    ph.add_argument("--install", action="store_true", help="install and start a systemd user service for `phone`")
    ph.add_argument("--remove", action="store_true", help="stop and remove that service")
    ph.add_argument("--backfill", action="store_true", help="write the text file (<archive>/phone/<day>/) of every finished note that lacks one, then exit (also done at server start)")
    ph.add_argument("--device", choices=["cpu", "gpu", "auto"], help="default: cpu (config [device] device overrides)")
    ph.set_defaults(fn=cmd_phone)
    w = sub.add_parser("words", help="word timings of a memo (AUDIO -> <stem>.words.json), a search index over them, and cutting words out")
    w.add_argument("audio", nargs="?", help="audio file; writes <stem>.words.json next to it")
    w.add_argument("-o", "--output", help="with AUDIO: write the .json here instead")
    w.add_argument("--index", action="store_true", help="add the new .words.json files of <archive>/audio to <archive>/words.sqlite")
    w.add_argument("--find", metavar="WORD", help="print every hit: memo, start-end seconds, context")
    w.add_argument("--export", metavar="DIR", help="with --find: cut each hit into a wav in DIR (the word padded by --pad-before/--pad-after, 15 ms fades)")
    w.add_argument("--raw", action="store_true", help="with --export: cut exactly on the word times (no padding, no snapping), for comparing; files end in -raw")
    w.add_argument("--snap", action="store_true", help="with --export: also move each edge of the padded cut to the quietest point within 100 ms (off by default: it lost hits)")
    w.add_argument("--pad-before", type=float, default=0.2, metavar="SEC", help="with --export: seconds added before the word (default 0.2)")
    w.add_argument("--pad-after", type=float, default=0.3, metavar="SEC", help="with --export: seconds added after the word (default 0.3)")
    w.add_argument("--backfill", action="store_true", help="word times for every memo in <archive>/audio that has none (phone/live/type/notes only), then --index")
    w.add_argument("--device", choices=["cpu", "gpu", "auto"], help="default: cpu (config [device] device overrides)")
    w.set_defaults(fn=cmd_words)
    ab = sub.add_parser("about", help="what did I say about TOPIC: memos that mention it, the sentences around it (best first), optionally cut into wavs")
    ab.add_argument("topic", help="all its words must be in the memo (stemmed, a few synonyms)")
    ab.add_argument("--since", metavar="DATE", help="only memos from this day on (YYYY-MM-DD)")
    ab.add_argument("--clips", metavar="DIR", help="cut each printed sentence (padded 0.2 s before, 0.3 s after) into a wav in DIR")
    ab.set_defaults(fn=cmd_about)
    nm = sub.add_parser("names", help="names that are misheard, written right (names.toml next to the config file)")
    nm.set_defaults(fn=cmd_names, action="list")
    nms = nm.add_subparsers(dest="action")
    na = nms.add_parser("add", help='add RIGHT HEARD...: e.g. names add "Blue Finch" "blue pinch" "blue fringe"')
    na.add_argument("right", metavar="RIGHT")
    na.add_argument("heard", metavar="HEARD", nargs="+")
    nr = nms.add_parser("remove", help="remove a name, or one heard variant")
    nr.add_argument("what", metavar="RIGHT|HEARD")
    nt = nms.add_parser("test", help="print TEXT as it would be written")
    nt.add_argument("text", metavar="TEXT")
    u = sub.add_parser("update", help="git pull --ff-only the source checkout (clean main only); reinstall if pyproject changed")
    u.set_defaults(fn=cmd_update)
    args = ap.parse_args(argv)
    if args.cmd != "update":                              # (git's own files keep the usual modes)
        os.umask(0o077)                                  # the archive is private: new files 0600, new folders 0700
    try:
        return args.fn(args)
    except configmod.ConfigError as e:                   # a broken config file: one line, not a traceback (Ctrl+` shows nothing at all)
        print(f"stenographr: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:                            # Ctrl+C at a prompt (recall) or while starting up
        print(file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
