"""The phone page: one screen, plus its manifest and icons (generated here, so the package has no binary files)."""
from __future__ import annotations

import re
import struct
import zlib
from functools import lru_cache

MANIFEST = """{"name": "Steno", "short_name": "Steno", "start_url": "/", "display": "standalone",
"background_color": "#14171c", "theme_color": "#14171c",
"icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
          {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]}"""

ICONS = {"/icon-192.png": 192, "/icon-512.png": 512, "/apple-touch-icon.png": 180}


@lru_cache(maxsize=None)
def icon(n: int) -> bytes:
    """A red disc with a white microphone capsule on a dark square (square and filled, so it also works maskable)."""
    bg, red, white = (20, 23, 28), (226, 61, 61), (255, 255, 255)
    rows = bytearray()
    c = n / 2
    for y in range(n):
        rows.append(0)
        for x in range(n):
            dx, dy = x - c, y - c
            col = bg
            if dx * dx + dy * dy <= (0.34 * n) ** 2:
                col = red
                # capsule: width 0.12n each side, from -0.16n to +0.06n, round ends
                w, top, bot = 0.07 * n, -0.17 * n, 0.04 * n
                ay = min(max(dy, top + w), bot - w)
                if dx * dx + (dy - ay) ** 2 <= w * w:
                    col = white
                # stand: a thin bar under the capsule
                if abs(dx) <= 0.012 * n and 0.1 * n <= dy <= 0.2 * n:
                    col = white
                if abs(dy - 0.2 * n) <= 0.012 * n and abs(dx) <= 0.08 * n:
                    col = white
            rows += bytes(col)

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


_SLOTS = re.compile(r'/\*(NOTES)\*/\[\]|/\*(OFFSET)\*/0|/\*(VERSION)\*/""')


def fill(notes: str, offset: str, version: str) -> str:
    """The page with its three placeholders filled in ONE pass: a value that contains another placeholder's text
    (a note titled "/*OFFSET*/0") is never filled in itself."""
    vals = {"NOTES": notes, "OFFSET": offset, "VERSION": version}
    return _SLOTS.sub(lambda m: vals[m.group(1) or m.group(2) or m.group(3)], HTML)


HTML = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Steno</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="theme-color" content="#14171c">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Steno">
<style>
:root{--bg:#f4f5f7;--fg:#14171c;--card:#fff;--mut:#4b5563;--line:#dfe2e7;--red:#d93636;--ok:#1d8a4b;--purple:#b48cff;--onpurple:#1b1030;--amber:#f2a93b;--onamber:#2b1a00;--stop:#14171c;--chip:#e8eaee}
@media(prefers-color-scheme:dark){:root{--bg:#14171c;--fg:#eceef1;--card:#1e2229;--mut:#b4bac4;--line:#3a414c;--red:#e23d3d;--ok:#4cc27f;--stop:#000;--chip:#2d333c}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.4 system-ui,sans-serif;
 padding:max(12px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) max(16px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))}
main{max-width:34rem;margin:0 auto}
.rec{display:flex;flex-direction:column;align-items:center;gap:.6rem;padding:1rem 0 .5rem}
#btn{width:9.5rem;height:9.5rem;border-radius:50%;border:0;background:var(--red);color:#fff;font-size:1.1rem;font-weight:600;
 box-shadow:0 4px 18px #0004;touch-action:manipulation}
#btn.on{border-radius:1.6rem;background:var(--stop);border:2px solid var(--line);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:.5rem}
#btn.on::before{content:"";width:1.1rem;height:1.1rem;border-radius:50%;background:var(--red);animation:pulse 1.4s infinite}
@keyframes pulse{50%{opacity:.35}}
#time{font-size:2.2rem;font-variant-numeric:tabular-nums}
#time.on{font-size:3rem;font-weight:700;color:var(--red)}
#msg{min-height:1.3em;color:var(--mut);font-size:.95rem;text-align:center}
#msg.err{color:var(--red)}
.banner{width:100%;border:2px solid var(--red);border-radius:.7rem;padding:.7rem .9rem;background:var(--card);font-size:1rem}
.banner b{display:block;color:var(--red);font-size:1.05rem;margin-bottom:.15rem}
.banner.rec-on{border-color:var(--line);text-align:center}
.banner.rec-on b{display:inline;color:var(--red)}
input{width:100%;padding:.7rem .8rem;border-radius:.6rem;border:1px solid var(--line);background:var(--card);color:var(--fg);font:inherit}
.hd{display:flex;justify-content:space-between;align-items:center;margin:.9rem 0 0}
h2{font-size:.85rem;text-transform:uppercase;letter-spacing:.06em;color:var(--mut);margin:0}
.hd a{color:var(--mut);font-size:.95rem;display:inline-flex;align-items:center;min-height:44px;padding:0 0 0 .8rem}
.note{background:var(--card);border:1px solid var(--line);border-radius:.7rem;padding:.6rem .8rem;margin-bottom:.5rem;min-width:0}
.empty{color:var(--mut);font-size:1rem;text-align:center;padding:1.2rem .8rem}
.meta{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;font-size:.92rem;color:var(--mut)}
.ttl{color:var(--fg);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:break-word;min-width:0;max-width:100%}
.chip{display:inline-block;padding:.05rem .55rem;border-radius:1rem;background:var(--chip);color:var(--fg);font-size:.85rem;font-weight:600}
.chip.red{background:var(--red);color:#fff}
.chip.amber{background:var(--amber);color:var(--onamber)}
.chip.blue{background:#2f6fd6;color:#fff}
.chip.ok{background:var(--ok);color:#fff}
.text{margin-top:.3rem;overflow-wrap:break-word;white-space:pre-wrap;-webkit-user-select:text;user-select:text;-webkit-touch-callout:default}
.text.clamp{display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden}
.more{background:none;border:0;color:var(--fg);font:inherit;font-size:.95rem;font-weight:600;text-decoration:underline;min-height:44px;padding:0 .2rem;touch-action:manipulation}
.tbtn{background:none;border:0;color:var(--mut);font:inherit;font-size:.92rem;min-height:44px;padding:0;text-align:left;touch-action:manipulation;overflow-wrap:break-word;min-width:0;max-width:100%}
.tbtn.ttl{color:var(--fg);font-weight:700}
.tedit{margin:.3rem 0 0}
.tedit .acts{margin-top:.4rem}
.acts{display:flex;gap:.5rem;margin-top:.6rem;align-items:stretch}
.acts button,.fix{min-height:44px;padding:.5rem .9rem;border-radius:.6rem;font:inherit;font-size:1rem;font-weight:600;touch-action:manipulation;line-height:1.2}
.copy{flex:0 0 auto;min-width:5.5rem;background:transparent;color:var(--fg);border:1.5px solid var(--mut)}
.copy.did{background:var(--ok);border-color:var(--ok);color:#fff}
.send{flex:1 1 0;max-width:18rem;border:0;background:var(--purple);color:var(--onpurple)}
.send.sent{background:var(--ok);color:#fff}
.send.again{background:var(--amber);color:var(--onamber)}
.send.err,.send.undel{background:var(--red);color:#fff}
.send:disabled{opacity:.6}
.fix{border:1.5px solid var(--mut);background:transparent;color:var(--fg)}
.fix.go{border:0;background:var(--fg);color:var(--bg)}
.hint{font-size:.9rem;color:var(--mut);margin-top:.4rem}
footer{margin:1.6rem 0 .4rem;text-align:center;font-size:.85rem;color:var(--mut)}
</style></head><body><main>
<section class="rec">
  <button id="btn" type="button">Record</button>
  <div id="time">0:00</div>
  <div id="banner" class="banner" hidden></div>
  <div id="msg"></div>
  <input id="title" type="text" placeholder="Title (optional)" autocomplete="off" enterkeyhint="done">
</section>
<div class="hd"><h2 id="day">Today</h2><a id="daylink" href="/?day=yesterday">Yesterday</a></div>
<div id="list"></div>
<footer id="ver"></footer>
</main>
<script>
const $ = id => document.getElementById(id);
const btn = $('btn'), timeEl = $('time'), msg = $('msg'), titleEl = $('title'), listEl = $('list');
let rec = null, chunks = [], t0 = 0, tick = null, wake = null, rid = '', nchunk = 0;
const pending = new Map();       // id -> {id, blob, type, title, seconds, state}; kept until the server says "saved"
let server = /*NOTES*/[];
const OFFSET = /*OFFSET*/0, VERSION = /*VERSION*/"";   // OFFSET 1 = the page shows yesterday
$('ver').textContent = VERSION && VERSION !== 'unknown' ? 'Steno ' + VERSION : 'Steno';
if (OFFSET){ $('day').textContent = 'Yesterday'; $('daylink').textContent = 'Today'; $('daylink').href = '/'; }
const banner = $('banner');
function showBanner(title, text, cls){ banner.className = 'banner ' + (cls || ''); banner.innerHTML = '<b>' + title + '</b>' + text; banner.hidden = false; }
function hideBanner(){ banner.hidden = true; }

function say(text, err){ msg.textContent = text || ''; msg.className = err ? 'err' : ''; }
const fmt = s => Math.floor(s/60) + ':' + String(Math.floor(s%60)).padStart(2,'0');
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : Array.from({length:32}, () => Math.floor(Math.random()*16).toString(16)).join(''));

// ---- what has not reached the server yet survives a reload (IndexedDB)
let dbp = null;
function db(){
  if (!dbp) dbp = new Promise((res, rej) => {
    try {
      const r = indexedDB.open('steno', 2);
      r.onupgradeneeded = () => {
        if (!r.result.objectStoreNames.contains('pending')) r.result.createObjectStore('pending', {keyPath: 'id'});
        if (!r.result.objectStoreNames.contains('chunks')) r.result.createObjectStore('chunks', {keyPath: 'k'});   // a recording in progress, one row per second
      };
      r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
    } catch (e) { rej(e); }
  });
  return dbp;
}
async function idb(mode, fn, name){
  try {
    const d = await db();
    return await new Promise((res, rej) => {
      const store = d.transaction(name || 'pending', mode).objectStore(name || 'pending'), r = fn(store);
      r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
    });
  } catch (e) { return null; }
}

// ---- recording
function pickType(){
  const want = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm', 'audio/ogg;codecs=opus'];
  return want.find(t => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || '';
}
function micError(e){                                  // say what is wrong and what to do, by the kind of failure
  const name = (e && e.name) || '';
  if (/NotFound|Overconstrained|DevicesNotFound/.test(name)) showBanner('No microphone found', 'Plug in or switch on a microphone, then tap Record again.');
  else if (/NotReadable|TrackStart|Abort/.test(name)) showBanner('The microphone is busy', 'Another app is using it (a call or another recorder). Close it, then tap Record again.');
  else if (/NotAllowed|Security|PermissionDenied/.test(name)) showBanner('Microphone is blocked', 'Settings → Site → Microphone → Allow. Then tap Record again.');
  else showBanner('The microphone did not open' + (name ? ' (' + esc(name) + ')' : ''), 'Reload the page and tap Record again.');
}
async function start(){
  if (!navigator.mediaDevices || !window.MediaRecorder){ showBanner('This browser cannot record', 'Open this page over https (the Tailscale address), in Chrome or Safari.'); return; }
  let stream;
  btn.disabled = true;                                  // a second tap during the permission prompt must not start a second recorder
  try { stream = await navigator.mediaDevices.getUserMedia({audio: true}); }
  catch (e) { micError(e); return; }
  finally { btn.disabled = false; }
  const type = pickType();
  try {
    rec = new MediaRecorder(stream, type ? {mimeType: type} : undefined);
    chunks = []; rid = newId(); nchunk = 0;
    const me = rec, mine = rid, mime = (rec.mimeType || type || 'audio/webm').split(';')[0];
    let over = false, why = '';
    const end = () => { if (over) return; over = true; finish(stream, mime, why); };
    me.ondataavailable = e => {                         // every second: kept in memory AND in IndexedDB, so a reload or a kill loses at most a second
      if (!e.data || !e.data.size) return;
      chunks.push(e.data);
      const k = mine + ':' + String(nchunk++).padStart(6, '0');
      idb('readwrite', s => s.put({k, rid: mine, type: mime, t0, at: Date.now(), title: titleEl.value.trim(), blob: e.data}), 'chunks');
    };
    me.onstop = end;
    me.onerror = e => {                                 // stop cleanly, keep what was recorded, say so
      why = (e && e.error && e.error.name) || 'error';
      try { if (me.state !== 'inactive') me.stop(); } catch (x) {}
      setTimeout(end, 1500);                            // some browsers do not fire stop after an error
    };
    rec.start(1000);
  } catch (e) {                                         // the browser refused: do not leave the microphone open with nothing to show
    stream.getTracks().forEach(t => t.stop()); rec = null;
    showBanner('Recording could not start', 'This browser refused to record. Reload the page and tap Record again.');
    return;
  }
  t0 = Date.now();
  hideBanner(); btn.textContent = 'Stop'; btn.classList.add('on'); timeEl.classList.add('on'); showBanner('● Recording', ' · Keep this screen open. Tap Stop when done.', 'rec-on'); say('');
  tick = setInterval(() => timeEl.textContent = fmt((Date.now() - t0)/1000), 250);
  await getWake();
}
async function getWake(){                               // the browser drops the lock when the page is hidden: ask again when it is back
  try { if (wake && !wake.released) return; wake = await navigator.wakeLock.request('screen'); } catch (e) { wake = null; }
}
function stop(){ if (rec && rec.state !== 'inactive') rec.stop(); }
async function finish(stream, type, why){
  stream.getTracks().forEach(t => t.stop());
  clearInterval(tick); try { wake && wake.release(); } catch (e) {}
  const seconds = (Date.now() - t0)/1000;
  btn.textContent = 'Record'; btn.classList.remove('on'); timeEl.classList.remove('on'); hideBanner(); timeEl.textContent = '0:00';
  rec = null;
  if (why) showBanner('Recording stopped (' + esc(why) + ')', chunks.length ? ' What was recorded so far is saved and uploading.' : ' Nothing was recorded. Tap Record to try again.');
  if (!chunks.length){ if (!why) say('Nothing was recorded.', true); idb('readwrite', s => s.delete(IDBKeyRange.bound(rid + ':', rid + ':\uffff')), 'chunks'); return; }
  const n = {id: newId(), blob: new Blob(chunks, {type: type.split(';')[0]}), type: type.split(';')[0],
             title: titleEl.value.trim(), seconds, state: 'waiting'};
  titleEl.value = ''; chunks = [];
  pending.set(n.id, n); say('');
  await idb('readwrite', s => s.put({id: n.id, blob: n.blob, type: n.type, title: n.title, seconds: n.seconds}));
  await idb('readwrite', s => s.delete(IDBKeyRange.bound(rid + ':', rid + ':\uffff')), 'chunks');   // only now: the whole recording is in 'pending'
  render(); upload(n);
}
btn.onclick = () => rec ? stop() : start();

// ---- upload: retried until the server answers "saved"
async function upload(n, delay){
  if (n.busy) return;
  clearTimeout(n.timer); n.busy = true; n.state = 'uploading'; render();
  const ctl = new AbortController();                    // a dead mobile connection can hang a fetch for minutes: give up and retry
  const guard = setTimeout(() => ctl.abort(), 60000 + (n.blob.size / 1048576) * 30000);
  try {
    const r = await fetch('/api/notes', {method: 'POST', body: n.blob, signal: ctl.signal, headers: {
      'Content-Type': n.type || 'application/octet-stream', 'X-Note-Id': n.id,
      'X-Title': encodeURIComponent(n.title), 'X-Duration': String(n.seconds)}});
    if (r.ok){
      pending.delete(n.id); await idb('readwrite', s => s.delete(n.id)); n.busy = false; poll(); return;
    }
    if (r.status === 413 || r.status === 400){          // retrying cannot help; keep the recording in the page
      const j = await r.json().catch(() => ({}));
      n.state = 'rejected'; n.err = j.error || ('error ' + r.status); n.busy = false; render(); return;
    }
    throw new Error('status ' + r.status);
  } catch (e) {
    n.busy = false; n.state = 'retrying'; render();
    const d = Math.min((delay || 2000) * 2, 30000);
    n.timer = setTimeout(() => upload(n, d), d);
  } finally { clearTimeout(guard); }
}

// ---- the list
function esc(s){ return String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
const LABEL = {waiting: ['Waiting', ''], uploading: ['Uploading…', 'blue'], retrying: ['No connection, retrying…', 'amber'], rejected: ['Rejected', 'red']};
function render(force){
  const rows = [];
  if (OFFSET && pending.size) rows.push('<div class="note"><div class="hint">' + pending.size + (pending.size > 1 ? ' recordings are' : ' recording is') + ' waiting to upload. They show under Today.</div></div>');
  for (const n of pending.values()){
    if (OFFSET) break;
    let [label, cls] = LABEL[n.state] || [n.state, ''];
    if (n.recovered && n.state !== 'rejected'){ label = 'Uploading recovered recording…'; cls = 'blue'; }
    const rej = n.state === 'rejected';
    if (n.state === 'recovered'){
      rows.push(`<div class="note"><div class="meta"><span>${fmt(n.seconds)}</span><span class="chip amber">Interrupted recording</span>${n.title ? '<b class="ttl">' + esc(n.title) + '</b>' : ''}</div><div class="hint">This recording was cut off (the page was closed or reloaded). Upload what was saved?</div><div class="acts"><button type="button" class="fix" data-act="drop" data-id="${esc(n.id)}">${dropLabel(n.id)}</button><button type="button" class="fix go" data-act="upload" data-id="${esc(n.id)}">Upload</button></div></div>`);
      continue;
    }
    rows.push(`<div class="note"><div class="meta"><span>${fmt(n.seconds)}</span><span class="chip ${cls}">${label}</span>
      ${n.title ? '<b class="ttl">' + esc(n.title) + '</b>' : ''}</div>${rej ? '<div class="hint">Not uploaded: ' + esc(n.err) + '</div><div class="acts"><button type="button" class="fix" data-act="discard" data-id="' + esc(n.id) + '">' + dropLabel(n.id) + '</button><button type="button" class="fix go" data-act="again" data-id="' + esc(n.id) + '">Try again</button></div>' : ''}</div>`);
  }
  for (const n of server.slice().reverse()){
    const stuck = n.status === 'working' && n.stuck;
    const st = n.status === 'done' ? '' : n.status === 'failed' ? 'Transcription failed' : stuck ? 'Still working…' : n.status === 'working' ? 'Transcribing…' : 'In the queue';
    const did = copied.get(n.id) > Date.now();
    const dl = n.delivery === 'not_delivered' ? '<span class="chip red">Not delivered</span>' : n.delivery === 'retrying' ? '<span class="chip amber">Delivery will be retried</span>'
             : n.delivery === 'pending' && n.status === 'done' ? '<span class="chip">Delivering…</span>' : '';
    const nd = n.daily === false && (n.status === 'done' || n.status === 'failed') ? '<span class="chip amber">Not in the daily file</span>' : '';
    rows.push(`<div class="note"><div class="meta"><span>${esc(n.time)}</span>${titleBit(n)}
      ${st ? '<span class="chip ' + (n.status === 'failed' ? 'red' : stuck ? 'amber' : '') + '">' + st + '</span>' : ''}${dl}${nd}</div>${titleEdit(n)}${stuck ? failedRow(n, true) : n.status === 'failed' ? failedRow(n) : n.status === 'done' && !n.text ? '<div class="hint">No speech was found in this recording.</div>' : ''}${n.text ? '<div class="text' + (longText(n) && !open.has(n.id) ? ' clamp' : '') + '" id="t-' + esc(n.id) + '">' + esc(n.text) + '</div>' + (longText(n) ? '<button type="button" class="more" data-act="more" data-id="' + esc(n.id) + '">' + (open.has(n.id) ? 'Show less' : 'Show all') + '</button>' : '') + '<div class="acts"><button type="button" class="copy' + (did ? ' did' : '') + '" data-id="' + esc(n.id) + '">' + (did ? 'Copied' : 'Copy') + '</button>' + sendRow(n, n.delivery === 'not_delivered') + '</div>' : ''}</div>`);
  }
  const html = rows.join('') || '<div class="note empty">' + (OFFSET ? 'Nothing yesterday.' : 'Nothing yet. Tap Record and talk.') + '</div>';
  if (html === lastHtml) return;
  const sel = window.getSelection();                    // do not rebuild the list under a text selection the user is making
  if (!force && sel && !sel.isCollapsed && listEl.contains(sel.anchorNode)) return;
  if (!force && document.activeElement && document.activeElement.classList && document.activeElement.classList.contains('tin')) return;   // typing a title
  lastHtml = html; listEl.innerHTML = html; fitText();
}
const retried = new Map();                               // note id -> when the server accepted "Transcribe again": a poll answer that started before that is old news
function fitText(){                                      // a "Show all" that would show nothing more is hidden
  if (!listEl.querySelectorAll) return;
  for (const t of listEl.querySelectorAll('.text.clamp')){
    const b = t.nextElementSibling;
    if (b && b.classList.contains('more') && t.scrollHeight <= t.clientHeight + 1) b.hidden = true;
  }
}
const dropArmed = new Map();                             // pending id -> until when "Discard" is armed: a recording is only deleted by a second tap
const dropLabel = id => dropArmed.get(id) > Date.now() ? 'Tap again to delete' : 'Discard';
const sendUi = new Map();                               // note id -> {armed: until, msg, err, busy}
function sentTo(s){ const m = /^task:(\d+)$/.exec(s.to || ''); return m ? 'comment on #' + m[1] : 'to the manager'; }
const open = new Set();                                  // note ids whose long text is shown in full
const longText = n => String(n.text).length > 200;       // a note this long shows about 6 lines and "Show all"
const titleUi = new Map();                               // note id -> {val, busy, msg}: the title being edited
function titleBit(n){
  const has = n.title && n.title !== 'unknown';
  return '<button type="button" class="tbtn' + (has ? ' ttl' : '') + '" data-act="tedit" data-id="' + esc(n.id) + '">' + (has ? esc(n.title) + ' ✎' : '+ Title') + '</button>';
}
function titleEdit(n){
  const u = titleUi.get(n.id); if (!u) return '';
  return '<div class="tedit"><input class="tin" data-id="' + esc(n.id) + '" type="text" maxlength="80" value="' + esc(u.val) + '" placeholder="Title" autocomplete="off"' + (u.busy ? ' disabled' : '') + '>'
    + (u.msg ? '<div class="hint">' + esc(u.msg) + '</div>' : '') + '<div class="acts"><button type="button" class="fix" data-act="tcancel" data-id="' + esc(n.id) + '">Cancel</button><button type="button" class="fix go" data-act="tsave" data-id="' + esc(n.id) + '"' + (u.busy ? ' disabled' : '') + '>' + (u.busy ? 'Saving…' : 'Save') + '</button></div></div>';
}
async function saveTitle(id){
  const u = titleUi.get(id); if (!u || u.busy) return;
  u.busy = true; u.msg = ''; render(true);
  try {
    const r = await fetch('/api/notes/' + encodeURIComponent(id) + '/title', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({title: u.val.trim()})});
    if (r.ok){ const j = await r.json().catch(() => ({})), n = server.find(x => x.id === id); if (n) n.title = j.title === undefined ? u.val.trim() : j.title; titleUi.delete(id); render(true); return; }
    const j = await r.json().catch(() => ({})); u.msg = 'Could not save: ' + (j.error || 'error ' + r.status);
  } catch (e) { u.msg = 'Server not reachable. Try again.'; }
  u.busy = false; render(true);
}
function failedRow(n, stuck){
  const u = sendUi.get('r' + n.id) || {};
  return '<div class="hint">' + (u.msg ? esc(u.msg) : stuck ? 'This is taking longer than usual. The recording is safe on the computer. Tap Transcribe again.' : 'The recording is safe on the computer. Tap Transcribe again.') + '</div><div class="acts"><button type="button" class="fix go" data-act="retry" data-id="' + esc(n.id) + '"' + (u.busy ? ' disabled' : '') + '>' + (u.busy ? 'Asking…' : stuck ? 'Still working… (Transcribe again)' : 'Transcribe again') + '</button></div>';
}
async function retryNote(id){
  const u = sendUi.get('r' + id) || {}; sendUi.set('r' + id, u);
  if (u.busy) return;
  u.busy = true; u.msg = ''; render();
  try {
    const r = await fetch('/api/notes/' + encodeURIComponent(id) + '/retry', {method: 'POST'});
    if (r.ok){ retried.set(id, Date.now()); const n = server.find(x => x.id === id); if (n){ n.status = 'queued'; n.stuck = false; } u.msg = ''; poll(); }
    else { const j = await r.json().catch(() => ({})); u.msg = 'Could not start: ' + (j.error || 'error ' + r.status); }
  } catch (e) { u.msg = 'Server not reachable. Try again.'; }
  u.busy = false; render();
}
function sendRow(n, undelivered){
  const u = sendUi.get(n.id) || {}, id = esc(n.id);
  const armed = u.armed > Date.now();
  let label = 'Send to manager', cls = '';
  if (u.busy){ label = 'Sending…'; }
  else if (u.err){ label = u.msg === 'dashbeam not reachable' ? 'Manager is offline. Tap to retry' : esc(u.msg) + '. Tap to retry'; cls = ' err'; }
  else if (u.msg){ label = esc(u.msg); }
  else if (armed){ label = 'Already sent. Tap to send again'; cls = ' again'; }
  else if (n.sent){ label = 'Sent ✓ (' + sentTo(n.sent) + ')'; cls = ' sent'; }
  else if (undelivered){ label = 'Send to manager (not delivered yet)'; cls = ' undel'; }
  return '<button type="button" class="send' + cls + '" data-id="' + id + '"' + (u.busy ? ' disabled' : '') + '>' + label + '</button>';
}
async function sendNote(id){
  const n = server.find(x => x.id === id); if (!n) return;
  const u = sendUi.get(id) || {}; sendUi.set(id, u);
  if (u.busy) return;
  if (n.sent && !(u.armed > Date.now())){ u.armed = Date.now() + 5000; u.msg = ''; render(); setTimeout(render, 5050); return; }   // already sent: ask again first
  u.armed = 0; u.busy = true; u.msg = ''; u.err = false; render();
  try {
    const r = await fetch('/api/notes/' + encodeURIComponent(id) + '/send', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                                                              body: JSON.stringify({tag: 'manager'})});
    const j = await r.json().catch(() => ({}));
    if (r.ok){ n.sent = j.sent; u.msg = j.warning ? 'Sent ✓ — ' + j.warning : ''; }
    else { u.err = true; u.msg = j.error || ('error ' + r.status); }
  } catch (e) { u.err = true; u.msg = 'server not reachable'; }
  u.busy = false; render();
  if (u.msg && !u.err) setTimeout(() => { u.msg = ''; render(); }, 4000);          // an error stays until the next tap
}
let lastHtml = null;
const copied = new Map();                               // note id -> until when its button says "Copied"
async function copyNote(id){
  const n = server.find(x => x.id === id), el = document.getElementById('t-' + id);
  if (!n) return;
  let ok = false;
  try { await navigator.clipboard.writeText(n.text); ok = true; } catch (e) {}
  if (!ok && el){                                       // the browser refused: select the text so a long-press Copy works
    const r = document.createRange(); r.selectNodeContents(el);
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
    try { ok = document.execCommand('copy'); } catch (e) {}
    say(ok ? '' : 'Could not copy: the text is selected, use Copy in the phone menu.', !ok);
    if (!ok) return;
  }
  copied.set(id, Date.now() + 1800); render(true);      // forced: the text is selected now, and that must not block the redraw
  setTimeout(render, 1850);
}
listEl.addEventListener('click', e => {
  let b = e.target.closest('.copy'); if (b) return copyNote(b.dataset.id);
  b = e.target.closest('.send'); if (b) return sendNote(b.dataset.id);
  b = e.target.closest('[data-act]'); if (!b) return;
  const id = b.dataset.id, act = b.dataset.act;
  if ((act === 'discard' || act === 'drop') && !(dropArmed.get(id) > Date.now())){ dropArmed.set(id, Date.now() + 4000); render(); setTimeout(render, 4050); return; }
  if (act === 'retry') retryNote(id);
  else if (act === 'more'){ if (open.has(id)) open.delete(id); else open.add(id); render(true); }
  else if (act === 'tedit'){ const n = server.find(x => x.id === id); titleUi.set(id, {val: n && n.title && n.title !== 'unknown' ? n.title : ''}); render(true); const i = listEl.querySelector && listEl.querySelector('.tin'); if (i) i.focus(); }
  else if (act === 'tcancel'){ titleUi.delete(id); render(true); }
  else if (act === 'tsave') saveTitle(id);
  else if (act === 'discard'){ pending.delete(id); idb('readwrite', s => s.delete(id)); render(); }
  else if (act === 'drop'){ const n = pending.get(id); pending.delete(id); if (n) idb('readwrite', s => s.delete(IDBKeyRange.bound(n.rid + ':', n.rid + ':\uffff')), 'chunks'); render(); }
  else if (act === 'upload'){ const n = pending.get(id); if (n) keepRecovered(n); }
  else if (act === 'again'){ const n = pending.get(id); if (n){ n.state = 'waiting'; n.err = ''; upload(n); } }
});
listEl.addEventListener('input', e => { const t = e.target, u = t && t.dataset && titleUi.get(t.dataset.id); if (u) u.val = t.value; });
listEl.addEventListener('keydown', e => { const t = e.target; if (t && t.classList && t.classList.contains && t.classList.contains('tin') && e.key === 'Enter') saveTitle(t.dataset.id); });
let polling = null, pollRun = 0, offline = false;
async function poll(){
  if (STATE) return;
  clearTimeout(polling);
  const started = Date.now(), mine = ++pollRun;                               // several polls can be in flight (upload done, page back, timer): only the newest one counts and re-arms the timer
  let list = null;
  try { const r = await fetch('/api/notes' + (OFFSET ? '?day=yesterday' : '')); if (r.ok) list = await r.json(); } catch (e) {}
  if (mine !== pollRun) return;
  if (list){
    for (const n of list){                              // an answer that left before the retry still says failed (or stuck): not true any more
      const at = retried.get(n.id); if (at === undefined) continue;
      if ((n.status === 'failed' || n.stuck) && started <= at){ n.status = 'queued'; n.stuck = false; }
      else if (n.status !== 'failed') retried.delete(n.id);
    }
    server = list;
  }
  if (!list && !offline){ offline = true; say('Cannot reach the computer (check Tailscale or Wi-Fi). The list below may be out of date. New recordings wait on this phone.', true); }
  else if (list && offline){ offline = false; say(''); }
  render();
  const busy = server.some(n => n.status === 'queued' || n.status === 'working') || [...pending.values()].some(n => n.state !== 'rejected' && n.state !== 'recovered');
  polling = setTimeout(poll, busy ? 2500 : 15000);
}
window.addEventListener('beforeunload', e => { if (rec) { e.preventDefault(); e.returnValue = ''; } });
document.addEventListener('visibilitychange', () => {   // a phone throttles timers in the background: retry as soon as the page is back
  if (document.hidden) return;
  if (rec) getWake();
  for (const n of pending.values()) if (n.state === 'retrying') upload(n);
  poll();
});
window.addEventListener('online', () => { for (const n of pending.values()) if (n.state === 'retrying') upload(n); recoverUpload(); });
// ---- a recording that was cut off (reload, kill, phone call): its chunks are still in IndexedDB; the user decides
async function recover(){
  const rows = await idb('readonly', s => s.getAll(), 'chunks') || [], by = new Map();
  for (const c of rows){ if (!by.has(c.rid)) by.set(c.rid, []); by.get(c.rid).push(c); }
  for (const [r, cs] of by){
    cs.sort((a, b) => a.k < b.k ? -1 : 1);
    const type = cs[0].type || 'audio/webm';
    const id = newId();
    pending.set(id, {id, rid: r, blob: new Blob(cs.map(c => c.blob), {type}), type, title: ([...cs].reverse().find(c => c.title) || {}).title || '', seconds: Math.max(1, (cs[cs.length-1].at - cs[0].t0) / 1000), state: 'recovered'});
  }
  render();
  recoverUpload();
}
function recoverUpload(){                                // online: no need to ask, the recording is there to be kept. Offline: the button stays
  if (navigator.onLine === false) return;
  for (const n of [...pending.values()]) if (n.state === 'recovered') keepRecovered(n);
}
async function keepRecovered(n){                         // upload what was saved: into 'pending' first, then the chunks go
  if (n.state !== 'recovered') return;                  // a second tap while the first is saving
  n.state = 'waiting'; n.recovered = true; render();
  await idb('readwrite', s => s.put({id: n.id, blob: n.blob, type: n.type, title: n.title, seconds: n.seconds}));
  await idb('readwrite', s => s.delete(IDBKeyRange.bound(n.rid + ':', n.rid + ':\uffff')), 'chunks');
  upload(n);
}
// ?state=NAME shows a state that only exists in the browser (for screenshots); it does not touch the server or IndexedDB
const STATE = new URLSearchParams(location.search).get('state') || '';
function demoState(){
  const top = server.slice().reverse().find(n => n.text);       // the newest note with text: the one at the top of the list
  if (STATE === 'empty') server = [];
  if (STATE === 'recording'){ btn.textContent = 'Stop'; btn.classList.add('on'); timeEl.classList.add('on'); timeEl.textContent = '0:42'; showBanner('● Recording', ' · Keep this screen open. Tap Stop when done.', 'rec-on'); }
  if (STATE === 'mic-error'){ server = []; showBanner('Microphone is blocked', 'Settings → Site → Microphone → Allow. Then tap Record again.'); }
  if (STATE === 'pending'){
    [['waiting', 12], ['uploading', 31], ['retrying', 95], ['rejected', 4000]].forEach(([state, s], i) =>
      pending.set('p' + i, {id: 'p' + i, seconds: s, state, title: i % 2 ? '' : 'Voice memo ' + (i + 1), err: 'too large (max 200 MB)'}));
  }
  if (STATE === 'recovered') pending.set('rv', {id: 'rv', rid: 'x', seconds: 154, state: 'recovered', title: 'Garden plan'});
  if (STATE === 'recovering') pending.set('rv', {id: 'rv', rid: 'x', seconds: 154, state: 'uploading', recovered: true, title: 'Garden plan'});
  if (STATE === 'rename' && top){ titleUi.set(top.id, {val: top.title}); }
  if (STATE === 'rename-new'){ const t = server.find(n => n.text && !n.title); if (t) titleUi.set(t.id, {val: ''}); }
  if (STATE === 'banner-stopped') showBanner('Recording stopped (UnknownError)', ' What was recorded so far is saved and uploading.');
  if (STATE === 'sending' && top) sendUi.set(top.id, {busy: true});
  if (STATE === 'send-error' && top) sendUi.set(top.id, {err: true, msg: 'dashbeam not reachable'});
  if (STATE === 'send-armed' && top){ top.sent = {tag: 'manager', to: 'manager'}; sendUi.set(top.id, {armed: Date.now() + 36e5}); }
  if (STATE === 'copied' && top) copied.set(top.id, Date.now() + 36e5);
  render();
}
render();
if (STATE) demoState(); else
(async () => {
  const saved = await idb('readonly', s => s.getAll());
  for (const p of saved || []){ const n = {...p, state: 'waiting'}; pending.set(n.id, n); upload(n); }
  await recover();
  poll();
})();
</script></body></html>
"""
