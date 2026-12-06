// Runs the phone page's script (served by `stenographr phone`) against stub browser objects. Usage: node page-test.js URL
// Prints one "ok NAME" / "FAIL NAME" line per check; exit 1 if any failed.
const vm = require('vm');
const URL_ = process.argv[2];
let failed = 0;
const check = (name, cond) => { console.log((cond ? 'ok   ' : 'FAIL ') + name); if (!cond) failed++; };

function el(){ return {hidden: true, className: '', textContent: '', innerHTML: '', value: '', href: '', dataset: {}, style: {},
  classList: {add(){}, remove(){}}, addEventListener(){}, closest(){ return null; }, contains(){ return false; }}; }

// One page run. `hooks` is shared with the test code; `testCode` runs at the end of the page's own script, so it sees its let/const.
async function run(hooks, media, testCode){
  const html = await (await fetch(URL_ + '/')).text();
  const script = html.slice(html.lastIndexOf('<script>') + 8, html.lastIndexOf('</script>'));
  const timers = new Map(); let tid = 0;
  const els = {};
  const ctx = {
    hooks, timers, setImmediate,
    document: {getElementById: id => els[id] || (els[id] = el()), addEventListener(){}, hidden: false},
    window: {addEventListener(){}, getSelection: () => ({isCollapsed: true}), MediaRecorder: media.MediaRecorder},
    navigator: {mediaDevices: media.mediaDevices, wakeLock: {request: async () => ({release(){}})}},
    MediaRecorder: media.MediaRecorder,
    location: {search: ''}, URLSearchParams, AbortController, Blob, console, Map, Date, Promise, encodeURIComponent,
    crypto: {randomUUID: () => 'aaaaaaaa-0000'}, indexedDB: undefined, fetch: (...a) => hooks.fetch(...a),
    setTimeout: (f, ms) => { timers.set(++tid, {f, ms}); return tid; }, clearTimeout: t => timers.delete(t),
    setInterval: () => 0, clearInterval(){},
  };
  vm.createContext(ctx);
  hooks.fetch = async () => ({ok: true, json: async () => []});          // the page's own first poll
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

  process.exit(failed ? 1 : 0);
})().catch(e => { console.log('FAIL harness: ' + e.stack); process.exit(1); });
