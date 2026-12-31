// The first time: microphone, where the voice goes, hearing it once. One thing on each screen. After that VOX Air opens ready to talk.
let ear = null, taken = null, own = [];
const steps = ['step-mic', 'step-out', 'step-try'], at = n => { steps.forEach((s, i) => { $(s).hidden = i !== n; }); hush(); };
async function hush() { const e = ear; ear = null; await e?.stop().catch(() => {}); }
async function listen() {
  await hush(); own = []; let loud = 0, floor = 0, n = 0; const r = new Recorder();
  await r.start(saved('mic', 'default'), db => { const p = r.parts[0]; r.parts.length = 0; $('setup-level').style.transform = `scaleX(${Math.min(1, Math.max(0, (db + 60) / 50))})`; // speech is what stands out from the quiet between words, however soft the microphone is
    n++; floor = Math.max(-75, Math.min(floor, db)); if (db > Math.max(-58, floor + 15)) { loud++; own.push(p); if (own.length > 250) own.shift(); } if (!$('setup-1').disabled) return;
    if (loud > 8) { $('setup-1').disabled = false; $('setup-heard').textContent = 'よく聞こえています。'; }
    else if (n > 400) { $('setup-1').disabled = false; $('setup-heard').textContent = '声がまだ聞こえていません。別のマイクを選んでみてください。'; } });
  ear = r; $('setup-mic-on').hidden = true; $('setup-mic-box').hidden = false; await devices();
}
$('setup-mic-on').onclick = act(listen);
$('setup-mic').onchange = act(async e => { save('mic', e.target.value); $('setup-1').disabled = true; $('setup-heard').textContent = 'もう一度話してみてください。'; await listen(); });
const cable = act(async () => { const c = await devices(), linux = !!state.linux;
  $('cable-title').textContent = c ? '声の送り先が見つかりました' : linux ? '仮想マイク「vox」を用意します' : '声の送り先を準備します';
  $('cable-linux').hidden = !linux; $('cable-yes').hidden = !c || linux; $('cable-no').hidden = !!c || linux;
  $('setup-2').textContent = c || linux ? '次へ' : 'あとでインストールする'; });
// A voice that says how high it speaks (hz) is moved to that height from the user's own, unless the user has already chosen another.
const suit = act(async () => { const hz = pitchOf(own), v = voice(), before = v && suited(v); if (!hz) return; save('hz', hz.toFixed(1)); if (v?.hz && v.pitch === before) await keep(suited(v)); showKey(); });
$('setup-1').onclick = () => { at(1); suit(); cable(); }; $('cable-again').onclick = $('cable-again-linux').onclick = cable; $('setup-back').onclick = () => { at(0); listen().catch(e => notice(explain(e))); };
$('setup-2').onclick = () => at(2);
const playBack = act(async () => { const p = $('player'); p.src = URL.createObjectURL(wav(taken)); await p.play(); });
const tryOut = act(async () => {
  const b = $('try'), note = t => { $('try-note').textContent = t; }, parts = [], keep = live.on.out; b.disabled = true; note('準備しています。初回は少し時間がかかります。');
  try {
    live.silent = true; await start(); live.on.out = y => parts.push(y.slice());
    for (let i = 4; i; i--) { note(`話してください。あと${i}秒`); await new Promise(r => setTimeout(r, 1000)); }
    await new Promise(r => setTimeout(r, 400));
  } finally { live.on.out = keep; if (live.running) stop(); live.silent = false; b.disabled = false; note(''); }
  taken = new Float32Array(parts.reduce((n, p) => n + p.length, 0)); let i = 0; for (const p of parts) { taken.set(p, i); i += p.length; }
  b.textContent = 'もう一度話してみる'; $('try-again').hidden = false; note('変換後の声です。'); await playBack();
});
$('try').onclick = tryOut; $('try-again').onclick = playBack;
const shift = d => act(async () => { await keep(voice().pitch + d); $('try-note').textContent = `${d < 0 ? '低く' : '高く'}しました。もう一度話してみてください。`; });
$('try-low').onclick = shift(-1); $('try-high').onclick = shift(1);
$('setup-3').onclick = $('setup-later').onclick = () => { save('ready', '1'); view('home'); };
$('setup-redo').onclick = () => { if (live.running) stop(); $('setup-1').disabled = true; $('setup-mic-on').hidden = false; $('setup-mic-box').hidden = true; at(0); view('setup'); };
view(saved('ready') ? 'home' : 'setup');
