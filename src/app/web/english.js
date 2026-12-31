// Speaking in English, and the others' English as Japanese subtitles. Both go into one log: Japanese on the left, English on the right. Nothing is stored.
const lines = new Map(), log = $('lines'), small = make('div'); // small: the subtitles in the window that stays in front
let english = false, asked = false; // asked: English was chosen and the server has not confirmed it yet
const radios = [...document.querySelectorAll('#mode input')], radio = v => radios.find(r => r.value === v);
radios.forEach(r => { r.onchange = () => {
  const en = r.value === 'en'; if (en && state.linux) { radio('ja').checked = true; notice(state.english?.note || '英語モードはLinux版では未対応です。'); return; }
  if (en && state.english && !state.english.have) { radio('ja').checked = true; return showGet(true); } // nothing to translate with yet
  if (en) showGet(false);
  save('mode', r.value); empty(); if (live.running) choose(en); }; });
function choose(en) { asked = en; $('mode').disabled = true; live.tell({ type: 'mode', english: en }); }
$('chatbox').checked = saved('chatbox', '1') === '1';
$('chatbox').onchange = () => { save('chatbox', $('chatbox').checked ? '1' : '0'); live.tell({ type: 'chatbox', on: $('chatbox').checked }); };
$('hush').onclick = () => live.tell({ type: 'hush' });

function calm() { talking = false; log.querySelectorAll('.now').forEach(l => l.classList.remove('now')); }
function mode(q) {
  if (q.english !== english) calm();
  english = q.english; if (english || q.state === 'failed') asked = false; radio(english || asked ? 'en' : 'ja').checked = true;
  $('mode').disabled = q.state === 'loading' || asked; $('hush').hidden = !english; $('they-start').hidden = !live.running || !(english || they.stream);
  if (q.state === 'failed') notice('翻訳を準備できませんでした。' + (q.note || ''));
  doing(q.state === 'loading' ? '翻訳を準備しています。初回は1分ほどかかります' : english ? 'どうぞ、日本語で話してください' : '声を変換しています');
}
// Before the first line: what will happen here.
function empty() { $('talk-empty').textContent = radio('en').checked ? '日本語で話すと、少し遅れて、選んだ声の英語が流れます。日本語の声は相手に聞こえません。話した内容と英訳は、ここに表示されます。' : '話した声が、選んだ声に変わって相手に届きます。'; }
radio(saved('mode', 'ja') === 'en' ? 'en' : 'ja').checked = true; empty();
function line(id, them) {
  let l = lines.get(id); if (l) return l;
  const ja = make('span', { className: them ? 'key' : 'side', lang: 'ja' }), en = make('span', { className: them ? 'side' : 'key', lang: 'en' });
  l = make('div', { className: 'line draft' + (them ? ' them' : '') }, make('span', { className: 'who', textContent: them ? '相手' : '自分' }), ja, en); l.ja = ja; l.en = en;
  lines.set(id, l); log.hidden = false; $('talk-empty').hidden = true;
  const low = log.scrollHeight - log.scrollTop - log.clientHeight < 60; log.append(l); if (low) log.scrollTop = log.scrollHeight;
  if (lines.size > 200) { const k = lines.keys().next().value; drop(k); }
  return l;
}
function drop(id) { lines.get(id)?.remove(); lines.delete(id); }
const low = f => { const at = log.scrollHeight - log.scrollTop - log.clientHeight < 60; f(); if (at) log.scrollTop = log.scrollHeight; };
let last = null, talking = false, round = 0; // numbers start again each time English is switched on
const hearBefore = live.hear.bind(live);
live.hear = q => low(() => {
  const me = 'm' + round + '.' + q.n;
  if (q.type === 'mode') { last = q; if (!live.running || starting) return; if (q.english && !english) round++; mode(q); }
  else if (q.type === 'heard') { line(me).ja.textContent = q.ja; if (!talking) doing(q.final ? '英語に翻訳しています' : '聞いています'); }
  else if (q.type === 'english') {
    const l = line(me); l.classList.toggle('draft', !q.final); l.en.textContent = q.final ? q.en : q.en && q.en + '…';
    if (q.final && q.say === false) l.en.append(make('span', { className: 'unsaid', lang: 'ja', textContent: '翻訳に自信がないため、読み上げていません' }));
  }
  else if (q.type === 'nothing') { drop(me); if (!talking) doing('どうぞ、日本語で話してください'); }
  else if (q.type === 'speaking') { talking = true; line(me).classList.add('now'); doing('英語を読み上げています'); }
  else if (q.type === 'spoken') { talking = false; lines.get(me)?.classList.remove('now'); doing('どうぞ、日本語で話してください'); }
  else if (q.type === 'hushed') { if (talking) { calm(); doing('どうぞ、日本語で話してください'); } }
  else if (q.type === 'them') them(q);
  else if (q.type === 'subtitles') { if (q.ready) $('they-start').textContent = '字幕を止める'; else { they.stop(); notice('字幕を準備できませんでした。グラフィックボードのメモリが足りない可能性があります。'); } }
  else if (q.type === 'trouble') console.warn(q.message);
  else hearBefore(q);
});
// The chosen language stays chosen when talking stops, and is asked for again at the next start.
ends.push(on => { if (on) { live.tell({ type: 'chatbox', on: $('chatbox').checked }); if (state.english?.have === false) radio('ja').checked = true;
  const en = radio('en').checked && !live.silent; if (en) choose(true); else if (last) mode(last); return; } they.stop(); $('they-start').hidden = true; talking = false; $('hush').hidden = true; english = asked = false; $('mode').disabled = false; });

// ---------------------------------------------------------------- the others
function them(q) {
  const id = 't' + they.round + '.' + q.n;
  if (q.final && !q.en) drop(id); else { const l = line(id, true); l.en.textContent = q.en; if (q.ja) l.ja.textContent = q.ja; l.classList.toggle('draft', !q.final); }
}
const they = {
  round: 0,
  async start() {
    const none = { echoCancellation: false, noiseSuppression: false, autoGainControl: false };
    hint('表示された画面でVRChatを選び、「音声も共有」をオンにしてください。映像は使いません。');
    const s = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 1, width: 320 }, audio: { ...none, suppressLocalAudioPlayback: false, restrictOwnAudio: true }, systemAudio: 'include', windowAudio: 'window', selfBrowserSurface: 'exclude', monitorTypeSurfaces: 'include' }).finally(() => hint(''));
    if (!s.getAudioTracks().length) { s.getTracks().forEach(t => t.stop()); throw new Error('音声が共有されていません。もう一度押して、「音声も共有」をオンにしてください。'); }
    this.stream = s; this.round++; s.getAudioTracks()[0].onended = () => this.stop();
    const c = this.ctx = new AudioContext({ sampleRate: 16000 }); await c.audioWorklet.addModule('worklet.js'); if (this.stream !== s) return;
    const ws = this.ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/they`); ws.onclose = () => this.stop();
    const n = new AudioWorkletNode(c, 'pcm-capture', { channelCount: 1, channelCountMode: 'explicit' }); let buf = [], len = 0;
    n.port.onmessage = e => { buf.push(e.data); len += e.data.length; if (len < 1600) return; const y = new Int16Array(len); let i = 0; for (const b of buf) for (const v of b) y[i++] = Math.max(-1, Math.min(1, v)) * 32767; buf = []; len = 0; if (ws.readyState === 1) ws.send(y.buffer); };
    c.createMediaStreamSource(new MediaStream(s.getAudioTracks())).connect(n).connect(c.destination);
    this.shown(true);
  },
  shown(on) { $('they-start').textContent = on ? '字幕を準備しています' : '相手の英語に字幕をつける'; },
  stop() { if (!this.stream) return; const s = this.stream, w = this.ws; this.stream = this.ws = null; s.getTracks().forEach(t => { t.onended = null; t.stop(); }); if (w) { w.onclose = null; w.close(); } this.ctx?.close().catch(() => {}); this.ctx = null; this.shown(false); $('they-start').hidden = !live.running || !english; },
};
$('they-start').onclick = act(() => they.stream ? they.stop() : they.start().catch(e => { if (e.name !== 'NotAllowedError') throw e; }));

// ---------------------------------------------------------------- the small window that stays in front of VRChat
let pop = null; const back = make('button', { textContent: '元の画面に戻す', className: 'text' });
const mirror = () => { if (pop) small.replaceChildren(...[...lines.values()].slice(-2).map(l => l.cloneNode(true))); };
new MutationObserver(mirror).observe(log, { childList: true, subtree: true, characterData: true, attributes: true });
$('small').onclick = act(async () => {
  const w = pop = await documentPictureInPicture.requestWindow({ width: 460, height: 250 }).catch(() => { throw new Error('小さいウィンドウを開けませんでした。ChromeかEdgeで開いてください。'); }), d = w.document, l = d.createElement('link');
  l.rel = 'stylesheet'; l.href = new URL('style.css', location.href).href; d.head.append(l); d.title = 'VOX Air'; d.documentElement.lang = 'ja'; d.body.className = 'pop'; d.body.append($('bar'), small, $('mode'), back); $('small').hidden = true; mirror();
  back.onclick = () => w.close();
  w.addEventListener('pagehide', () => { pop = null; $('bar-home').append($('bar')); $('mode-home').append($('mode')); $('small').hidden = !live.running; });
});

// ---------------------------------------------------------------- a wrong name in the log: mark it, and it goes to the names
document.addEventListener('selectionchange', () => {
  const g = getSelection(), t = g.toString().trim(), here = t && t.length <= 20 && log.contains(g.anchorNode); $('pick').hidden = !here; if (here) { $('pick').dataset.text = t; $('pick').textContent = `「${t}」を名前に登録`; }
});
$('pick').onmousedown = e => e.preventDefault();
$('pick').onclick = () => { const t = $('pick').dataset.text, r = nameRow(/[A-Za-z]/.test(t) ? { english: t } : { written: t }); $('names-list').prepend(r); $('pick').hidden = true; view('settings'); $('names').scrollIntoView(); [...r.querySelectorAll('input')].find(i => !i.value)?.focus(); };
