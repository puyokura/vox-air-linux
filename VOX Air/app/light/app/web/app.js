const all = new Map([...document.querySelectorAll('[id]')].map(e => [e.id, e])); // kept, because parts of the page move into the small window
const $ = id => all.get(id);
const saved = (k, d) => { try { return localStorage.getItem('vox.' + k) ?? d; } catch { return d; } };
const save = (k, v) => { try { localStorage.setItem('vox.' + k, v); } catch {} };
const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const GB = n => `${(n / 1024).toFixed(1)}GB`;
let state = { voices: [], job: null }, busy = false, finished = '';

function notice(text) { $('notice').textContent = text || ''; $('notice').hidden = !text; }
function explain(e) {
  return { NotAllowedError: 'マイクの使用が許可されていません。アドレス欄の左のマークから、マイクを許可してください。',
    NotFoundError: 'マイクが見つかりません。', NotReadableError: 'マイクがほかのアプリで使われています。' }[e.name] || e.message;
}
async function api(path, method = 'GET', body) {
  const raw = body instanceof Blob; // files go as they are
  let r;
  try { r = await fetch('/api/' + path, { method, body: raw ? body : body && JSON.stringify(body), headers: body && !raw ? { 'Content-Type': 'application/json' } : {} }); }
  catch { throw new Error('VOX Air本体につながりません。黒い画面が開いているか確かめてください。'); }
  const q = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof q.detail === 'string' ? q.detail : 'エラーが起きました。');
  return q;
}
const act = f => async e => { e?.preventDefault?.(); notice(); try { await f(e); } catch (x) { notice(explain(x)); } };

// ---------------------------------------------------------------- views
function view(name) { for (const v of ['setup', 'home', 'settings']) $(v).hidden = v !== name; $('to-settings').hidden = name !== 'home'; $('mode-home').hidden = name === 'setup'; if (name === 'home') { tape.size(); tape.draw(); } scrollTo(0, 0); }
$('to-settings').onclick = $('route').onclick = $('hint-go').onclick = () => view('settings');
$('to-home').onclick = () => view('home');

// ---------------------------------------------------------------- voices and the voice being made
async function refresh() {
  const before = state.job?.id;
  state = await api('state');
  $('version').textContent = state.version;
  $('gpu').textContent = state.gpu ? `${state.gpu.name}、空きVRAM ${GB(state.gpu.free)}` : '';
  if (before && !state.job) { const v = state.voices.find(v => v.id === before); if (v) { save('voice', v.id); finished = v.name; } }
  draw();
}
function draw() {
  const { voices, job } = state;
  $('job').hidden = !job; $('add').hidden = !$('maker').hidden; $('add').disabled = !!job; if (!$('maker').hidden) page(); $('f9').hidden = !state.f9; $('start').disabled = !voices.length || starting;
  if (state.linux) {
    const en = document.querySelector('#mode input[value="en"]'), ja = document.querySelector('#mode input[value="ja"]');
    if (en) { en.disabled = true; en.checked = false; en.nextElementSibling.textContent = '英語モード（Linux版では未対応）'; }
    if (ja) { ja.checked = true; save('mode', 'ja'); } $('add').hidden = true; $('linux-note').hidden = false;
    $('talk-empty').textContent = '話した声が、選んだ声に変わって相手に届きます。';
    $('cable-hint').textContent = 'VRChatやDiscordで使うときは、送り先に「VOX_Air」または「vox」を選びます。';
  }
  $('no-voice').hidden = voices.length > 0; $('try-none').hidden = voices.length > 0; $('try-some').hidden = !voices.length; showGet();
  const key = JSON.stringify(voices.map(v => [v.id, v.name])), list = $('voice');
  if (list.dataset.key !== key) {
    list.dataset.key = key; list.replaceChildren(...voices.map(v => new Option(v.name, v.id)));
    const want = saved('voice', ''); list.value = voices.some(v => v.id === want) ? want : voices[0]?.id ?? '';
    if (list.value) save('voice', list.value);
    showKey(); $('voice-list').replaceChildren(...voices.map(row));
  }
  route(); if (finished) { hint(`「${finished}」を登録しました。`); finished = ''; }
  if (!job) return;
  $('job-name').textContent = `「${job.name}」を登録しています。`;
  $('job-title').textContent = { paused: '話している間は休みます。', stopped: '止まっています。', failed: '途中で止まりました。' }[job.status] || job.title;
  $('job-bar').value = job.steps ? Math.max(0, (job.step - 1 + job.fraction) / job.steps) : 0;
  $('job-step').textContent = job.step ? `${job.steps}段階の${job.step}番目` : '';
  $('job-text').textContent = job.status === 'running' ? job.text : '';
  $('job-error').hidden = !job.error; $('job-error').textContent = job.error || '';
  const on = job.status === 'running' || job.status === 'paused'; $('job-resume').hidden = on; $('job-stop').hidden = !on;
}
document.querySelectorAll('.add-voice').forEach(b => { b.onclick = () => $('voice-zip').click(); });
$('voice-zip').onchange = act(async () => {
  const f = $('voice-zip').files[0]; $('voice-zip').value = ''; if (!f) return;
  const all = [...document.querySelectorAll('.add-voice')], text = all.map(b => b.textContent); all.forEach(b => { b.disabled = true; b.textContent = '追加しています'; }); $('pack-pick').disabled = true; $('pack-note').textContent = '読み込んでいます。1分ほどかかることがあります。';
  try { const q = await api('voices', 'POST', f); if (q.pack) { await refresh(); view('settings'); showMaker(true); return; } save('voice', q.id); await refresh(); hint('声を追加しました。'); setTimeout(() => { if ($('hint-text').textContent === '声を追加しました。') hint(''); }, 5000); }
  finally { all.forEach((b, i) => { b.disabled = false; b.textContent = text[i]; }); $('pack-pick').disabled = false; $('pack-note').textContent = ''; }
});
// ---------------------------------------------------------------- the English mode's data, fetched once
let had = null, seen = null, rate = 0; // had: whether it was there at the last look
function showGet(open) {
  const e = state.english; if (!e) return;
  if (open != null) $('get').hidden = !open;
  if (e.busy && had === null) $('get').hidden = false; // the page was opened again meanwhile
  if (had === false && e.have) $('get').hidden = false;
  had = e.have;
  const now = performance.now(); if (e.busy && seen && now > seen.at) { const v = Math.max(0, e.done - seen.done) / (now - seen.at) * 1000; rate = rate ? rate * .8 + v * .2 : v; } if (!e.busy) rate = 0; seen = e.busy ? { at: now, done: e.done } : null;
  const gb = n => (n / 1e9).toFixed(1), left = rate > 1e4 ? (e.size - e.done) / rate : 0;
  $('get-title').textContent = e.have ? '英語モードの準備ができました' : e.busy ? '英語モードのデータをダウンロードしています' : '英語モードには、追加のデータが必要です';
  $('get-text').textContent = e.have ? 'これ以降、インターネットは使いません。翻訳はこのPCの中だけで行います。' : e.busy ? 'そのまま日本語モードで話せます。' : `約${gb(e.size)}GBを、最初の1回だけダウンロードします。翻訳はこのPCの中だけで行い、話した内容は外に送りません。`;
  $('get-bar').hidden = e.have || !e.busy && !e.done; $('get-bar').value = e.size ? e.done / e.size : 0;
  $('get-note').textContent = e.note || (e.busy ? `${gb(e.size)}GBのうち${gb(e.done)}GB${left ? `、あと約${left < 90 ? '1' : Math.round(left / 60)}分` : ''}` : '');
  $('get-start').hidden = e.busy; $('get-start').textContent = e.have ? '英語モードに切り替える' : e.done ? '続きからダウンロードする' : 'ダウンロードする'; $('get-stop').hidden = !e.busy;
  $('talk-empty').hidden = !$('get').hidden || !$('lines').hidden;
}
$('get-start').onclick = act(async () => {
  if (state.english.have) { showGet(false); radio('en').checked = true; radio('en').onchange(); return; }
  state.english = await api('english', 'POST'); state.english.busy = true; showGet();
});
$('get-stop').onclick = act(async () => { await api('english', 'DELETE'); await new Promise(r => setTimeout(r, 300)); await refresh(); });
$('get-close').onclick = () => showGet(false);

// Asks once more in the button itself instead of a dialog.
function sure(button, question, f) {
  const text = button.textContent; let t;
  button.onclick = act(async () => { if (t) { clearTimeout(t); t = null; button.textContent = text; await f(); return; } button.textContent = question; t = setTimeout(() => { t = null; button.textContent = text; }, 4000); });
}
function row(v) {
  const name = make('input', { value: v.name, maxLength: 40, ariaLabel: '声の名前' }), play = make('button', { textContent: '見本を聞く' }), del = make('button', { textContent: '消す', className: 'text' });
  name.onchange = act(async () => { await api(`voices/${v.id}`, 'PATCH', { name: name.value }); await refresh(); });
  play.onclick = act(async () => { const p = $('player'); if (!p.paused && p.dataset.id === v.id) return p.pause(); p.dataset.id = v.id; p.src = `/api/voices/${v.id}/sample.wav`; await p.play(); });
  play.dataset.play = v.id;
  sure(del, 'もう一度押すと消えます', async () => { if (live.running && $('voice').value === v.id) stop(); await api(`voices/${v.id}`, 'DELETE'); await refresh(); });
  return make('div', { className: 'voice-row' }, name, play, del);
}
$('player').onplay = $('player').onpause = $('player').onended = () => { const p = $('player'); document.querySelectorAll('[data-play]').forEach(b => { b.textContent = !p.paused && p.dataset.id === b.dataset.play ? '止める' : '見本を聞く'; }); };
$('job-resume').onclick = act(async () => { await api('make/resume', 'POST'); await refresh(); });
$('job-stop').onclick = act(async () => { await api('make/cancel', 'POST'); await refresh(); });
sure($('job-discard'), 'もう一度押すと消えます', async () => { await api('make/discard', 'POST'); await refresh(); });

// ---------------------------------------------------------------- devices
async function devices() {
  const all = await navigator.mediaDevices.enumerateDevices();
  const fill = (el, kind, key, first) => {
    el.replaceChildren(new Option(first, 'default'), ...all.filter(d => d.kind === kind && d.deviceId && !['default', 'communications'].includes(d.deviceId)).map((d, i) => new Option(d.label || `${first} ${i + 1}`, d.deviceId)));
    el.value = saved(key, 'default'); if (!el.value) el.value = 'default';
  };
  // The virtual cable is found by itself; nobody has to know its name.
  const cable = all.find(d => d.kind === 'audiooutput' && /CABLE Input|VB-Audio|VOX[_ ]?Air|\bvox(\.monitor)?\b/i.test(d.label) && !['default', 'communications'].includes(d.deviceId));
  const found = saved('speaker') == null && cable; if (found) save('speaker', cable.deviceId);
  fill($('mic'), 'audioinput', 'mic', '既定のマイク'); fill($('setup-mic'), 'audioinput', 'mic', '既定のマイク'); fill($('speaker'), 'audiooutput', 'speaker', '既定のスピーカー');
  route(); if (found && live.running && !starting) live.route(cable.deviceId, $('monitor').checked).catch(e => notice(explain(e))); return cable;
}
navigator.mediaDevices?.addEventListener?.('devicechange', devices);
$('mic').onchange = act(async e => { save('mic', e.target.value); route(); if (live.running) { stop(); await start(); } });
$('speaker').onchange = act(async () => { save('speaker', $('speaker').value); route(); await live.route($('speaker').value, $('monitor').checked); });
$('monitor').onchange = act(() => live.route($('speaker').value, $('monitor').checked));
const picked = id => $(id).selectedOptions[0]?.textContent || '';
function route() { $('route').replaceChildren(...[picked('mic'), picked('voice') || '声なし', picked('speaker')].flatMap((t, i) => i ? [make('i', { textContent: '→' }), make('span', { textContent: t })] : [make('span', { textContent: t })])); }

// ---------------------------------------------------------------- talking
const gateDb = () => +$('gate').value * .6 - 60;
const voice = () => state.voices.find(v => v.id === $('voice').value);
const usualKey = () => 'usual.' + $('mic').value;
const settings = () => ({ sound: $('sound').value, lively: +$('lively').value, loudness: +$('loudness').value, gate: +$('gate').value ? gateDb() : null,
  taps: $('taps').value === '' ? null : +$('taps').value, usual: saved(usualKey()) == null ? null : +saved(usualKey()) });
let listening = null, starting = false, heardAt = 0, slow = false;
const tape = new Tape($('tape'), n => { $('gate').value = n; $('gate').dispatchEvent(new Event('input')); $('gate').dispatchEvent(new Event('change')); });
const live = new Live({
  level(x) { const n = dB(x); tape.heard(n); listening?.push(n); if (n > -66) heardAt = performance.now(); },
  out(y) { tape.said(dB(y)); },
  stats(q) { if (q.usual != null) save(usualKey(), q.usual); slow = !!q.slow; },
  fail(e) { const was = !starting; shown(false); if (e.lost && was) comeBack(); else notice(explain(e)); },
});
// What is happening now, in words, and apart from the buttons.
let now = '';
function doing(t = now) { now = t; $('doing').textContent = live.muted ? 'ミュート中' : t; $('bar').classList.toggle('quiet', live.muted); }
function hint(text, go = false) { $('hint').hidden = !text; $('hint-text').textContent = text; $('hint-go').hidden = !go; }
// One change at a time: these wait until the voice is ready.
function hold(on) { for (const k of ['mic', 'speaker', 'voice', 'timing']) $(k).disabled = on; }
function shown(on) {
  starting = false; hold(false); $('start').disabled = false; $('start').textContent = '話しはじめる'; $('start').hidden = on; $('bar').classList.toggle('on', on); tape.run(on);
  for (const k of ['doing', 'mute', 'stop']) $(k).hidden = !on;
  $('small').hidden = !on || !window.documentPictureInPicture; heardAt = performance.now(); hint(''); doing('声を変換しています'); $('numbers').replaceChildren(); ends.forEach(f => f(on));
}
$('mute').onclick = () => { live.muted = !live.muted; $('mute').textContent = live.muted ? 'ミュートを解除' : 'ミュート'; $('mute').setAttribute('aria-pressed', live.muted); heardAt = performance.now(); doing(); };
// Says what is wrong when nothing can reach the others.
setInterval(() => {
  if (!live.running || starting) return;
  if (!live.muted && performance.now() - heardAt > 10000) hint('マイクの音が来ていません。マイクのスイッチか、選んだマイクを確かめてください。', true);
  else if ($('speaker').value === 'default') hint('送り先がスピーカーなので、VRChatやDiscordには届いていません。', true);
  else if (slow) hint('このPCでは変換が間に合っていません。設定の「声の遅れ」を「安定を優先」にしてください。', true);
  else hint('');
}, 1000);
const ends = []; // called with true/false when talking starts and stops
async function start() {
  if (starting) return;
  starting = true; hold(true); $('start').disabled = true; $('start').textContent = '準備しています。初回は少し時間がかかります';
  try {
    await live.start({ mic: $('mic').value, speaker: $('speaker').value, monitor: $('monitor').checked, voice: $('voice').value, timing: $('timing').value, settings: settings() });
    shown(true); devices().catch(() => {});
  } catch (e) { shown(false); throw e; }
}
function stop() { live.stop(); shown(false); }
// The program started itself again after a breakdown of the graphics card: go on talking by itself.
let falls = [];
async function comeBack() {
  falls = falls.filter(t => performance.now() - t < 300000); falls.push(performance.now());
  if (falls.length > 3) return notice('VOX Airが何度も止まっています。PCを再起動してから試してください。');
  notice('グラフィックボードが応答しなくなったので、再起動しています。そのままお待ちください。'); $('start').disabled = true;
  for (let i = 0; i < 60; i++) {
    await new Promise(r => setTimeout(r, 500));
    if (await fetch('/api/state').then(r => r.ok, () => false)) { try { await start(); notice(); } catch (e) { notice(explain(e)); } return; }
  }
  $('start').disabled = false; notice('VOX Air本体につながりません。黒い画面が開いているか確かめてください。');
}
$('start').onclick = act(start); $('stop').onclick = stop;
const swap = act(async () => { if (!live.running || starting) return; hold(true); doing('切り替えています'); await live.choose($('voice').value, $('timing').value, settings()); shown(true); });
$('voice').onchange = () => { save('voice', $('voice').value); showKey(); route(); swap(); };

const signed = n => n > 0 ? `+${n}` : `${n}`.replace('-', '−');
const suited = v => v.hz && +saved('hz') ? Math.min(24, Math.max(-24, Math.round(12 * Math.log2(v.hz / saved('hz'))))) : v.auto;
function showKey() { const v = voice(); $('key-text').textContent = v ? `高さ ${signed(v.pitch)}` : ''; $('key-auto').hidden = !v || suited(v) == null || suited(v) === v.pitch; }
const keep = async pitch => { const v = voice(); if (!v) return; v.pitch = Math.min(24, Math.max(-24, pitch)); showKey(); live.tell({ type: 'set', key: v.pitch }); Object.assign(v, await api(`voices/${v.id}`, 'PATCH', { pitch: v.pitch })); showKey(); };
$('key-down').onclick = act(() => keep(voice().pitch - 1)); $('key-up').onclick = act(() => keep(voice().pitch + 1)); $('key-auto').onclick = act(() => keep(suited(voice())));

for (const k of ['timing', 'sound', 'loudness', 'lively', 'taps', 'breath', 'gate']) {
  const el = $(k), v = saved(k); if (v != null) { el.value = v; if (el.selectedIndex === -1) el.selectedIndex = 0; }
  el.addEventListener('change', () => {
    save(k, el.value);
    if (k === 'timing') swap(); else if (k === 'breath') live.breath = el.value === '1'; else live.tell({ type: 'set', [k]: settings()[k] });
  });
}
live.breath = $('breath').value === '1';
function showGate() { const n = +$('gate').value; tape.gate = n; if (!live.running) tape.draw(); $('gate-text').textContent = n ? `マイクの音が${n}%より小さいときは無音にします。` : 'オフです。'; }
$('gate').addEventListener('input', () => { showGate(); live.tell({ type: 'set', gate: settings().gate }); }); showGate();
$('gate-auto').onclick = act(async () => {
  const note = t => { $('gate-note').textContent = t; };
  $('gate-auto').disabled = true; const alone = !live.running; if (alone) { note('準備しています。'); live.silent = true; try { await start(); } catch (e) { live.silent = false; $('gate-auto').disabled = false; note(''); throw e; } }
  note('3秒間、しゃべらずに待ってください。'); listening = [];
  await new Promise(r => setTimeout(r, 3000));
  const x = listening.sort((a, b) => a - b); listening = null; $('gate-auto').disabled = false; if (alone) { stop(); live.silent = false; }
  const quiet = x[Math.floor(x.length * .5)] ?? -90, loud = x[x.length - 1] ?? -90;
  if (loud > quiet + 15 || loud > -25) return note('声が入ったようです。静かにして、もう一度押してください。');
  $('gate').value = Math.min(80, Math.max(1, Math.ceil((loud + 66) / .6)));
  $('gate').dispatchEvent(new Event('input')); $('gate').dispatchEvent(new Event('change')); note('調整しました。');
});
$('usual').onclick = () => { try { localStorage.removeItem('vox.' + usualKey()); } catch {} live.tell({ type: 'set', usual: null }); $('usual').textContent = 'ふだんの大きさの声で、少し話してください'; setTimeout(() => { $('usual').textContent = 'ふだんの声の大きさを測り直す'; }, 6000); };
setInterval(() => {
  if (!live.running || $('settings').hidden) return;
  const d = live.delay(), s = live.stats;
  $('numbers').replaceChildren(...[['声の遅れ', d ? `約${Math.round(d)}ミリ秒（マイクやスピーカーの遅れは別）` : '計測中'], ['変換1回の処理時間', s.ms ? `${s.ms}ミリ秒（最大${s.worst}）` : '計測中'], ['音切れ', `${live.queue.underruns ?? 0}回`]].map(([a, b]) => make('div', {}, make('dt', { textContent: a }), make('dd', { textContent: b }))));
}, 1000);

// ---------------------------------------------------------------- names
const NAMES = [['written', '日本語'], ['reading', '読み'], ['english', '英語']];
function nameRow(q = {}) {
  const r = make('div', { className: 'names-row' }, ...NAMES.map(([k, label]) => make('input', { value: q[k] || '', name: k, ariaLabel: label, maxLength: 60, autocomplete: 'off' })));
  const x = make('button', { type: 'button', textContent: '×', ariaLabel: 'この行を消す' }); x.onclick = () => { r.remove(); keepNames(); }; r.append(x); return r;
}
const keepNames = act(async () => {
  const all = [...$('names-list').children].map(r => Object.fromEntries([...r.querySelectorAll('input')].map(i => [i.name, i.value.trim()]))).filter(q => q.written);
  await api('names', 'PUT', all); $('names-note').textContent = '保存しました。'; setTimeout(() => { $('names-note').textContent = ''; }, 2500);
});
$('names-form').onchange = keepNames; $('names-form').onsubmit = e => e.preventDefault();
$('names-add').onclick = () => { const r = nameRow(); $('names-list').append(r); r.querySelector('input').focus(); };
api('names').then(q => { $('names-list').replaceChildren(...q.map(nameRow), nameRow()); }).catch(() => { $('names').hidden = true; });

// ---------------------------------------------------------------- learning a new voice
function wav(x) {
  const b = new DataView(new ArrayBuffer(44 + x.length * 2)), s = (o, t) => [...t].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0)));
  s(0, 'RIFF'); b.setUint32(4, 36 + x.length * 2, true); s(8, 'WAVEfmt '); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
  b.setUint32(24, RATE, true); b.setUint32(28, RATE * 2, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); s(36, 'data'); b.setUint32(40, x.length * 2, true);
  for (let i = 0; i < x.length; i++) b.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x[i])) * 32767, true);
  return new Blob([b], { type: 'audio/wav' });
}
let good = false, speech = 0, naming = false; // whether the recording can be used, its seconds of speech, and whether it is being named
const ENOUGH = 120; // seconds of speech that need nothing more
function ready() { $('to-make').disabled = busy || !good || !$('consent').checked; }
$('consent').onchange = ready;
async function examine(x) {
  good = false; busy = true; ready();
  const file = wav(x), a = $('voice-audio'), text = $('voice-record-text');
  if (a.src) URL.revokeObjectURL(a.src);
  a.src = URL.createObjectURL(file); a.hidden = false; $('voice-result').replaceChildren(); text.textContent = '音声を調べています。';
  try {
    const q = await api('make/recording', 'POST', file); speech = q.speech;
    text.textContent = q.speech ? `声の長さは${Math.round(q.speech)}秒です。` : '';
    $('voice-result').replaceChildren(...q.messages.map(m => make('li', { className: m.level, textContent: m.text }))); good = q.ok;
  } catch (e) { text.textContent = ''; throw e; }
  finally { busy = false; ready(); }
}
$('voice-file').onchange = act(async () => {
  const f = $('voice-file').files[0]; $('voice-file').value = ''; if (!f) return;
  $('voice-record-text').textContent = 'ファイルを読んでいます。';
  const c = new OfflineAudioContext(1, 1, RATE);
  let b; try { b = await c.decodeAudioData(await f.arrayBuffer()); } catch { $('voice-record-text').textContent = ''; throw new Error('このファイルは読めませんでした。mp3、wav、m4aなどを選んでください。'); }
  const n = Math.min(b.length, RATE * 900), x = new Float32Array(n);
  for (let k = 0; k < b.numberOfChannels; k++) { const y = b.getChannelData(k); for (let i = 0; i < n; i++) x[i] += y[i] / b.numberOfChannels; }
  await examine(x);
});
{
  const button = $('voice-record'), label = button.textContent; let rec = null, ending = false;
  const end = async () => { if (!rec || ending) return; ending = true; const r = rec, x = await r.stop(); rec = null; ending = false; button.textContent = label; await examine(x); };
  button.onclick = act(async () => {
    if (rec) return end();
    if (live.running) stop();
    const r = new Recorder();
    await r.start($('mic').value, (level, s) => { $('voice-record-text').textContent = `録音中 ${s.toFixed(0)}秒${level > -50 ? '' : '（声が小さいようです）'}`; if (s >= 300) act(end)(); });
    rec = r; button.textContent = '録音を終える'; devices();
  });
}
// The page that fits: what is missing on this PC comes first.
function page() {
  const m = state.make, g = m.get, gb = n => (n / 1e9).toFixed(1), at = m.step === 'ready' ? naming ? 'make' : 'voice' : m.step;
  for (const k of ['no', 'pack', 'data', 'voice', 'make']) $('page-' + k).hidden = k !== at;
  $('maker-title').textContent = { no: 'このPCでは声を登録できません', pack: '声の登録パックを入れる', data: g?.last ? 'データを準備しています' : g?.busy ? '学習用のデータをダウンロードしています' : '学習用のデータが必要です', voice: '登録する音声を選ぶ', make: '名前をつけて登録する' }[at];
  if (at === 'no') $('no-text').textContent = m.why;
  if (at === 'data') {
    $('data-text').textContent = g.last ? '数分かかります。VOX Airは開いたままにしてください。' : g.busy ? 'このまま話すこともできます。' : `声の学習に使うデータ（約${gb(g.size)}GB）を、最初の1回だけダウンロードします。`;
    $('data-bar').hidden = !g.busy && !g.done; $('data-bar').value = g.size ? g.done / g.size : 0;
    $('data-note').textContent = g.note || (g.busy && !g.last ? `${gb(g.size)}GBのうち${gb(g.done)}GB` : '');
    $('data-start').hidden = g.busy; $('data-start').textContent = g.done ? '続きからダウンロードする' : 'ダウンロードする'; $('data-stop').hidden = !g.busy || !!g.last;
  }
  if (at === 'make') {
    $('make-text').textContent = '登録中もPCは使えます。選んだ音声は外に送らず、登録が終わったら消します。';
    $('grow-text').hidden = speech >= ENOUGH || !m.grow; $('grow-text').textContent = `2分未満の音声では、追加のデータ（約${gb(m.grow)}GB）もダウンロードします（最初の1回だけ）。2分以上の音声なら、このダウンロードは不要です。`;
    $('need-note').textContent = state.gpu && state.gpu.free < m.need ? `空きVRAMが足りないかもしれません（${GB(m.need)}以上必要、今は${GB(state.gpu.free)}）。ゲームなどを閉じてから始めてください。` : '';
  }
}
function showMaker(on) { $('maker').hidden = !on; $('add').hidden = on; naming = false; if (on) { page(); $('maker').scrollIntoView({ block: 'nearest' }); } }
$('pack-pick').onclick = () => $('voice-zip').click();
$('data-start').onclick = act(async () => { await api('make/data', 'POST'); await refresh(); });
$('data-stop').onclick = act(async () => { await api('make/data', 'DELETE'); await new Promise(r => setTimeout(r, 300)); await refresh(); });
$('to-make').onclick = () => { naming = true; page(); $('name').focus(); };
$('back-voice').onclick = () => { naming = false; page(); };
$('add').onclick = () => showMaker(true); $('maker-close').onclick = () => showMaker(false);
$('page-make').onsubmit = act(async () => {
  await api('make', 'POST', { name: $('name').value, consent: $('consent').checked, hz: +saved('hz') || null });
  good = false; $('consent').checked = false; $('name').value = ''; $('voice-audio').hidden = true; $('voice-result').replaceChildren(); $('voice-record-text').textContent = '';
  showMaker(false); ready(); await refresh(); $('job').scrollIntoView({ block: 'nearest' });
});

// ---------------------------------------------------------------- begin
if (!('AudioWorkletNode' in window) || !navigator.mediaDevices) notice('このブラウザーでは使えません。ChromeかEdgeの新しい版で開いてください。');
devices().catch(() => {}); refresh().catch(e => notice(e.message));
setInterval(() => refresh().then(() => { if ($('notice').textContent.includes('本体につながりません')) notice(); }).catch(e => notice(e.message)), 2000);
