// Runs the phone page's script (served by `stenographr phone`) against stub browser objects. Usage: node page-test.js URL
// Prints one "ok NAME" / "FAIL NAME" line per check; exit 1 if any failed.
const vm = require('vm');
const URL_ = process.argv[2];
let failed = 0;
const check = (name, cond) => { console.log((cond ? 'ok   ' : 'FAIL ') + name); if (!cond) failed++; };

function el(hooks){ return {hidden: true, className: '', textContent: '', innerHTML: '', value: '', href: '', dataset: {}, style: {},
  classList: {add(){}, remove(){}}, addEventListener(n, f){ hooks[n] = f; }, closest(){ return null; }, contains(){ return !!hooks.sel; }}; }

// A tiny in-memory IndexedDB: stores = {pending: Map, chunks: Map}, keyed by id / k. Answers in microtasks, so the page's start-up is done by the time a test runs.
function fakeIDB(stores){
  const key = (name, v) => name === 'pending' ? v.id : v.k;
  const req = f => { const r = {}; queueMicrotask(() => { try { r.result = f(); r.onsuccess && r.onsuccess(); } catch (e) { r.error = e; r.onerror && r.onerror(); } }); return r; };
  const db = {transaction: (name) => { const m = stores[name]; return {objectStore: () => ({
    put: v => req(() => { m.set(key(name, v), v); }), getAll: () => req(() => [...m.values()]),
    delete: k => req(() => { if (k && k.lo !== undefined) { for (const x of [...m.keys()]) if (x >= k.lo && x <= k.hi) m.delete(x); } else m.delete(k); })})}; }};
  return {open(){ const r = {}; queueMicrotask(() => { r.result = db; r.onsuccess(); }); return r; }};
}

// One page run. `hooks` is shared with the test code; `testCode` runs at the end of the page's own script, so it sees its let/const.
async function run(hooks, media, testCode){
  const html = await (await fetch(URL_ + '/')).text();
  const script = html.slice(html.lastIndexOf('<script>') + 8, html.lastIndexOf('</script>'));
  const timers = new Map(); let tid = 0;
  const els = {};
  const ctx = {
    hooks, timers, setImmediate,
    document: {getElementById: id => els[id] || (els[id] = el(hooks)), addEventListener(n, f){ (hooks.doc = hooks.doc || {})[n] = f; }, hidden: false,
               createRange: () => ({selectNodeContents(){}}), execCommand: () => true},
    window: {addEventListener(){}, getSelection: () => ({isCollapsed: !hooks.sel, anchorNode: {}, removeAllRanges(){}, addRange(){ hooks.sel = true; }}), MediaRecorder: media.MediaRecorder},
    navigator: {mediaDevices: media.mediaDevices, onLine: media.onLine, wakeLock: {request: async () => { hooks.wakes = (hooks.wakes || 0) + 1; return {release(){}, released: false}; }}},
    IDBKeyRange: {bound: (lo, hi) => ({lo, hi})},
    MediaRecorder: media.MediaRecorder,
    location: {search: ''}, URLSearchParams, AbortController, Blob, console, Map, Date, Promise, encodeURIComponent,
    crypto: {randomUUID: () => 'aaaaaaaa-0000'}, indexedDB: media.stores ? fakeIDB(media.stores) : undefined, fetch: (...a) => hooks.fetch(...a),
    setTimeout: (f, ms) => { timers.set(++tid, {f, ms}); return tid; }, clearTimeout: t => timers.delete(t),
    setInterval: () => 0, clearInterval(){},
  };
  vm.createContext(ctx);
  hooks.fetch = hooks.firstFetch || (async () => ({ok: true, json: async () => []}));          // the page's own first poll (and uploads of leftovers)
  const done = vm.runInContext('(async () => {' + script + '\nawait new Promise(r => setImmediate(r)); timers.clear();\n' + testCode + '\n})()', ctx);
  return await done;
}

(async () => {
  const none = {mediaDevices: undefined, MediaRecorder: undefined};
  const json = body => ({ok: true, json: async () => body});

  // several polls at once leave ONE timer behind (they used to leave one each), and the newest answer wins
  let n = 0;
  let r = await run({}, none, `
    hooks.fetch = async () => { const mine = ++hooks.n; await new Promise(r => setImmediate(r)); return {ok: true, json: async () => mine === 1 ? [{id: 'old', status: 'done', time: '07:00', title: '', text: 'old'}] : []}; };
    hooks.n = 0;
    await Promise.all([poll(), poll(), poll()]);
    return {timers: timers.size, server: server.length};`);
  check('three polls at once leave one timer, and the newest answer wins', r.timers === 1 && r.server === 0);

  // a server that cannot be reached is said on the page, and the message goes when it is back
  r = await run({}, none, `
    hooks.fetch = async () => { throw new Error('down'); };
    await poll(); const a = msg.textContent, ae = msg.className;
    hooks.fetch = async () => ({ok: true, json: async () => []});
    await poll(); return {a, ae, b: msg.textContent};`);
  check('unreachable server: the page says so, and says nothing once it answers', /Cannot reach/.test(r.a) && r.ae === 'err' && r.b === '');

  // a rejected recording does not keep the 2.5 s polling going for ever
  r = await run({}, none, `
    pending.set('x', {id: 'x', seconds: 3, state: 'rejected', title: '', err: 'too large'});
    await poll(); return [...timers.values()].map(t => t.ms);`);
  check('only rejected recordings waiting: poll every 15 s, not every 2.5 s', r.length === 1 && r[0] === 15000);

  // MediaRecorder refuses to start: the microphone is released and the page says so
  let stopped = 0;
  const stream = {getTracks: () => [{stop(){ stopped++; }}]};
  class Refuses { static isTypeSupported(){ return true; } constructor(){ throw new Error('NotSupportedError'); } }
  r = await run({}, {mediaDevices: {getUserMedia: async () => stream}, MediaRecorder: Refuses}, `
    await start(); return {banner: banner.innerHTML, hidden: banner.hidden, rec};`);
  check('MediaRecorder throws: tracks stopped, a banner says why, no recorder is left', stopped === 1 && /could not start/.test(r.banner) && r.hidden === false && r.rec === null);

  // a recorder error: it is stopped, what was recorded is kept and uploaded, a banner says so
  class Fake { static isTypeSupported(){ return true; } constructor(){ this.state = 'inactive'; this.mimeType = 'audio/webm'; }
    start(){ this.state = 'recording'; } stop(){ this.state = 'inactive'; } }
  const mic = {getUserMedia: async () => stream};
  let stores = {pending: new Map(), chunks: new Map()};
  let h = {calls: []};
  r = await run(h, {mediaDevices: mic, MediaRecorder: Fake, stores}, `
    hooks.fetch = async (u, o) => { hooks.calls.push([u, o && o.method, o && o.body && o.body.size]); return {ok: true, json: async () => []}; };
    await start(); const me = rec;
    me.ondataavailable({data: new Blob(['abc'])}); await new Promise(r => setImmediate(r));
    me.onerror({error: {name: 'UnknownError'}});
    for (const t of [...timers.values()]) t.f();
    await new Promise(r => setImmediate(r));
    return {rec, banner: banner.innerHTML, state: me.state};`);
  check('recorder error: stopped, a banner says so, the recording is uploaded, nothing left in IndexedDB',
        r.rec === null && r.state === 'inactive' && /Recording stopped/.test(r.banner) && h.calls.some(c => c[1] === 'POST' && c[2] === 3) && stores.chunks.size === 0);

  // the wake lock is asked for again when the page comes back to the foreground while recording
  h = {};
  r = await run(h, {mediaDevices: mic, MediaRecorder: Fake}, `
    await start(); const a = hooks.wakes; wake.released = true;
    hooks.doc.visibilitychange(); await new Promise(r => setImmediate(r)); const b = hooks.wakes;
    stop(); return {a, b};`);
  check('wake lock: asked for again on visibilitychange while recording', r.a === 1 && r.b === 2);
  h = {};
  r = await run(h, none, `hooks.doc.visibilitychange(); await new Promise(r => setImmediate(r)); return hooks.wakes || 0;`);
  check('wake lock: not asked for when not recording', r === 0);

  // the fallback copy selects the text; the list must still be redrawn, so the button says Copied
  h = {sel: false};
  r = await run(h, none, `
    server = [{id: 'note-1', status: 'done', time: '07:00', title: '', text: 'hello'}]; render();
    await copyNote('note-1'); return listEl.innerHTML;`);
  check('fallback copy (no clipboard API): the list is redrawn with "Copied" although the text is selected', /Copied/.test(r));

  // a recording cut off by a reload: its chunks are found on the next load, offered, and uploaded on request
  stores = {pending: new Map(), chunks: new Map()};
  stores.chunks.set('r1:000001', {k: 'r1:000001', rid: 'r1', type: 'audio/webm', t0: 1000, at: 5000, title: 'Garden plan', blob: new Blob(['bb'])});
  stores.chunks.set('r1:000000', {k: 'r1:000000', rid: 'r1', type: 'audio/webm', t0: 1000, at: 3000, blob: new Blob(['aa'])});
  h = {calls: []};
  r = await run(h, {mediaDevices: undefined, MediaRecorder: undefined, stores, onLine: false}, `
    hooks.fetch = async (u, o) => { hooks.calls.push([u, o && o.method, o && o.body && o.body.size]); return {ok: true, json: async () => []}; };
    const list = [...pending.values()]; const before = hooks.calls.filter(c => c[1] === 'POST').length;
    const html = listEl.innerHTML;
    await keepRecovered(list[0]); await new Promise(r => setImmediate(r));
    return {n: list.length, title: list[0].title, state: list[0].state, size: list[0].blob.size, secs: list[0].seconds, before, html};`);
  check('leftover chunks, offline: offered as one interrupted recording (4 bytes, 4 s) with the Upload button, not uploaded', r.n === 1 && r.size === 4 && r.secs === 4 && r.before === 0 && /Interrupted recording/.test(r.html) && /data-act="upload"/.test(r.html));
  check('leftover chunks: Upload sends the whole recording and clears the chunks', h.calls.some(c => c[1] === 'POST' && c[2] === 4) && stores.chunks.size === 0);

  check('leftover chunks: the title typed during the recording is kept', r.title === 'Garden plan' && /Garden plan/.test(r.html));

  // the microphone: each kind of failure says what is wrong and what to do
  for (const [name, re] of [['NotAllowedError', /blocked/], ['NotFoundError', /No microphone found/], ['NotReadableError', /busy/], ['WeirdError', /did not open.*WeirdError/]]) {
    r = await run({}, {mediaDevices: {getUserMedia: async () => { const e = new Error('x'); e.name = name; throw e; }}, MediaRecorder: Fake}, `
      await start(); return {b: banner.innerHTML, hidden: banner.hidden, dis: btn.disabled, rec};`);
    check('microphone ' + name + ': banner says the cause and the fix, button usable again, no recorder', re.test(r.b) && /Record again|Reload/.test(r.b) && r.hidden === false && r.dis === false && r.rec === null);
  }

  // a recording is deleted by a second tap only (Discard sits next to Upload / Try again)
  stores = {pending: new Map(), chunks: new Map()};
  h = {};
  r = await run(h, {mediaDevices: undefined, MediaRecorder: undefined, stores}, `
    pending.set('rej-1', {id: 'rej-1', seconds: 3, state: 'rejected', err: 'too large', title: ''}); render(true);
    const click = hooks.click;
    click({target: {closest: s => s === '.copy' || s === '.send' ? null : {dataset: {id: 'rej-1', act: 'discard'}}}});
    const afterOne = pending.has('rej-1'), label1 = listEl.innerHTML;
    click({target: {closest: s => s === '.copy' || s === '.send' ? null : {dataset: {id: 'rej-1', act: 'discard'}}}});
    return {afterOne, label1, afterTwo: pending.has('rej-1')};`);
  check('Discard: the first tap only asks ("Tap again to delete"), the second deletes', r.afterOne === true && /Tap again to delete/.test(r.label1) && r.afterTwo === false);

  // a finished note without text says so (it used to be an empty card), and a failed one says what to tap
  r = await run({}, none, `
    server = [{id: 'n-1', status: 'done', time: '07:00', title: '', text: ''}, {id: 'n-2', status: 'failed', time: '07:05', title: '', text: ''}]; render(true);
    return listEl.innerHTML;`);
  check('done note with no text: "No speech was found"; failed note: "Tap Transcribe again"', /No speech was found/.test(r) && /Tap Transcribe again/.test(r));

  // a second tap on Upload (interrupted recording) does not save twice
  stores = {pending: new Map(), chunks: new Map()};
  stores.chunks.set('r2:000000', {k: 'r2:000000', rid: 'r2', type: 'audio/webm', t0: 1000, at: 3000, blob: new Blob(['aa'])});
  h = {calls: []};
  r = await run(h, {mediaDevices: undefined, MediaRecorder: undefined, stores, onLine: false}, `
    hooks.fetch = async (u, o) => { hooks.calls.push([u, o && o.method]); return {ok: true, json: async () => []}; };
    const n = [...pending.values()][0];
    const a = keepRecovered(n), b = keepRecovered(n); await Promise.all([a, b]); await new Promise(r => setImmediate(r)); await new Promise(r => setImmediate(r));
    return hooks.calls.filter(c => c[1] === 'POST').length;`);
  check('Upload tapped twice on an interrupted recording: one upload', r === 1);


  const clickOn = (id, act) => `hooks.click({target: {closest: s => s === '.copy' || s === '.send' ? null : {dataset: {id: '${id}', act: '${act}'}}}});`;
  const settle = `for (let i = 0; i < 5; i++) await new Promise(r => setImmediate(r));`;

  // 3: an interrupted recording is uploaded by itself when online, with a visible row; the button stays when offline (tests above)
  stores = {pending: new Map(), chunks: new Map()};
  stores.chunks.set('r3:000000', {k: 'r3:000000', rid: 'r3', type: 'audio/webm', t0: 1000, at: 3000, title: 'Garden plan', blob: new Blob(['aa'])});
  h = {calls: [], firstFetch: async (u, o) => { if (o && o.method === 'POST'){ h.calls.push(o.body.size); await new Promise(() => {}); } return {ok: true, json: async () => []}; }};
  r = await run(h, {mediaDevices: undefined, MediaRecorder: undefined, stores, onLine: true}, `
    ${settle}
    return listEl.innerHTML;`);
  check('online: the leftover recording is uploaded by itself, and the row says "Uploading recovered recording…" (no Upload button)',
        /Uploading recovered recording/.test(r) && !/data-act="upload"/.test(r) && stores.chunks.size === 0 && h.calls.length === 1);

  // 1: the title can be edited on a saved note
  h = {calls: []};
  r = await run(h, none, `
    server = [{id: 'n-1', status: 'done', time: '07:00', title: '', text: 'hello'}]; render(true);
    hooks.fetch = async (u, o) => { hooks.calls.push([u, o && o.method, o && o.body]); return {ok: true, json: async () => ({title: 'Shopping'})}; };
    const before = listEl.innerHTML;
    ${clickOn('n-1', 'tedit')}
    const editing = listEl.innerHTML;
    hooks.input({target: {dataset: {id: 'n-1'}, value: 'Shopping'}});
    ${clickOn('n-1', 'tsave')}
    ${settle}
    return {before, editing, after: listEl.innerHTML, title: server[0].title};`);
  check('title: a saved note has "+ Title"; tapping it opens an input; Save posts the title to the note and shows it',
        /\+ Title/.test(r.before) && /class="tin"/.test(r.editing) && h.calls.some(c => c[0] === '/api/notes/n-1/title' && c[1] === 'POST' && c[2] === '{"title":"Shopping"}')
        && r.title === 'Shopping' && !/class="tin"/.test(r.after) && /Shopping/.test(r.after));
  r = await run({}, none, `
    server = [{id: 'n-1', status: 'done', time: '07:00', title: 'Old', text: 'hello'}]; render(true);
    hooks.fetch = async () => ({ok: false, status: 500, json: async () => ({error: 'could not save the new title'})});
    ${clickOn('n-1', 'tedit')} ${clickOn('n-1', 'tsave')} ${settle}
    return {html: listEl.innerHTML, title: server[0].title};`);
  check('title: a failed save keeps the input and the old title, and says why', /class="tin"/.test(r.html) && /Could not save/.test(r.html) && r.title === 'Old');

  // 2: a note stuck on Transcribing…
  r = await run({}, none, `
    server = [{id: 'n-2', status: 'working', stuck: true, time: '07:00', title: '', text: ''}, {id: 'n-3', status: 'working', stuck: false, time: '07:01', title: '', text: ''}]; render(true);
    return listEl.innerHTML;`);
  check('a note working for more than 5 minutes: "Still working… (Transcribe again)" with the retry button; a fresh one still says Transcribing…',
        /Still working… \(Transcribe again\)/.test(r) && /data-act="retry" data-id="n-2"/.test(r) && /Transcribing…/.test(r) && !/data-act="retry" data-id="n-3"/.test(r));

  // 4: after Transcribe again, a poll answer that still says failed does not flip the note back
  h = {};
  r = await run(h, none, `
    server = [{id: 'n-4', status: 'failed', time: '07:00', title: '', text: ''}]; render(true);
    hooks.fetch = async (u, o) => o && o.method === 'POST' ? {ok: true, json: async () => ({})} : {ok: true, json: async () => [{id: 'n-4', status: 'failed', time: '07:00', title: '', text: ''}]};
    await retryNote('n-4'); ${settle}
    return {status: server[0].status, html: listEl.innerHTML};`);
  check('Transcribe again: a poll answer older than the retry (still failed) is ignored, the note stays in the queue', r.status === 'queued' && /In the queue/.test(r.html) && !/Transcription failed/.test(r.html));
  r = await run(h, none, `
    server = [{id: 'n-4', status: 'failed', time: '07:00', title: '', text: ''}]; render(true);
    hooks.fetch = async (u, o) => o && o.method === 'POST' ? {ok: true, json: async () => ({})} : {ok: true, json: async () => [{id: 'n-4', status: 'queued', time: '07:00', title: '', text: ''}]};
    await retryNote('n-4'); ${settle}
    hooks.fetch = async () => ({ok: true, json: async () => [{id: 'n-4', status: 'failed', time: '07:00', title: '', text: ''}]});
    const t = Date.now(); while (Date.now() === t) {}
    await poll();
    return server[0].status;`);
  check('Transcribe again: a LATER answer that says failed (it failed again) is believed', r === 'failed');

  // 5: long notes collapse, with Show all; the Recording banner has a separator
  r = await run({}, none, `
    server = [{id: 'n-5', status: 'done', time: '07:00', title: '', text: 'word '.repeat(80)}, {id: 'n-6', status: 'done', time: '07:01', title: '', text: 'short'}]; render(true);
    const a = listEl.innerHTML;
    ${clickOn('n-5', 'more')}
    return {a, b: listEl.innerHTML};`);
  check('long note: collapsed (clamp) with "Show all"; a short one is not; tapping Show all shows it in full ("Show less")',
        (r.a.match(/class="text clamp"/g) || []).length === 1 && (r.a.match(/Show all/g) || []).length === 1 && !/class="text clamp"/.test(r.b) && /Show less/.test(r.b));
  r = await run({}, {mediaDevices: mic, MediaRecorder: Fake}, `await start(); return banner.innerHTML;`);
  check('Recording banner: a separator between "Recording" and the instruction', /Recording<\/b> · Keep this screen open/.test(r));

  process.exit(failed ? 1 : 0);
})().catch(e => { console.log('FAIL harness: ' + e.stack); process.exit(1); });
