#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "pillow"]
# ///
"""Pictures of every surface of `stenographr phone --demo` (made-up data) at 390 and 1280 px, plus a contact sheet.
Run it in the lab from the repo root; it writes only the output folder (default docs/img/surfaces):
  hyperbeam lab run --why "stenographr surface shots" --collect docs/img/surfaces -- docs/make-surfaces.py docs/img/surfaces
"""
import os, socket, subprocess, sys, time, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

SURFACES = [  # name, path, color scheme
    ("list", "/", "light"), ("list-dark", "/", "dark"), ("empty", "/?state=empty", "light"), ("recording", "/?state=recording", "light"),
    ("mic-error", "/?state=mic-error", "light"), ("uploads-pending", "/?state=pending", "light"), ("sending", "/?state=sending", "light"),
    ("send-error", "/?state=send-error", "light"), ("send-again", "/?state=send-armed", "light"), ("copied", "/?state=copied", "light"),
    ("yesterday", "/?day=yesterday", "light"),
]
SIZES = [("390", 390, 844, 2), ("1280", 1280, 800, 1)]
out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/surfaces"); out.mkdir(parents=True, exist_ok=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
def server_python():       # the script's own venv has no numpy (stenographr imports it): use a python that has
    for c in ("/usr/bin/python3", ".venv/bin/python", sys.executable):
        if Path(c).exists() and subprocess.run([c, "-c", "import numpy"], capture_output=True).returncode == 0: return c
    sys.exit("no python with numpy for the demo server")
srv = subprocess.Popen([server_python(), "-m", "stenographr.cli", "phone", "--demo", "--port", str(port)], env={**os.environ, "PYTHONPATH": "src"},
                       stdout=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f"http://127.0.0.1:{port}/version"); break
        except OSError: time.sleep(0.1)
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for size, w, h, dpr in SIZES:
            for scheme in ("light", "dark"):
                ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=dpr, color_scheme=scheme, is_mobile=w < 600, has_touch=w < 600)
                for name, path, sch in SURFACES:
                    if sch != scheme: continue
                    pg = ctx.new_page(); pg.goto(f"http://127.0.0.1:{port}{path}"); pg.wait_for_timeout(700)
                    pg.screenshot(path=str(out / f"{name}-{size}.png"), full_page=True)
                    over = pg.evaluate("document.documentElement.scrollWidth - innerWidth")
                    if over > 0: print(f"OVERFLOW {name} {size}: {over}px")
                    pg.close()
                ctx.close()
        br.close()
finally:
    srv.terminate()

def font(n):
    try: return ImageFont.load_default(size=n)
    except TypeError: return ImageFont.load_default()
def tile(name, size, maxh):
    im = Image.open(out / f"{name}-{size}.png").convert("RGB"); tw = 260 if size == "390" else 520
    im = im.resize((tw, round(im.height * tw / im.width)), Image.LANCZOS).crop((0, 0, tw, maxh))
    t = Image.new("RGB", (tw, im.height + 24), (30, 30, 40)); ImageDraw.Draw(t).text((6, 3), f"{name} {size}", fill="white", font=font(15)); t.paste(im, (0, 24)); return t
def sheet(size, cols, maxh):
    ts = [tile(n, size, maxh) for n, _, _ in SURFACES]; gap = 8; rows = [ts[i:i + cols] for i in range(0, len(ts), cols)]
    W = max(sum(t.width for t in r) + gap * (len(r) - 1) for r in rows); H = sum(max(t.height for t in r) for r in rows) + gap * (len(rows) - 1)
    sh = Image.new("RGB", (W, H), (200, 200, 210)); y = 0
    for r in rows:
        x = 0
        for t in r: sh.paste(t, (x, y)); x += t.width + gap
        y += max(t.height for t in r) + gap
    sh.save(out / f"sheet-{size}.png")
sheet("390", 6, 560); sheet("1280", 2, 330)
