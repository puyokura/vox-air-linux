// Microphone -> local server -> chosen output. No settings logic here; app.js decides.
const RATE = 48000, CHUNK = 1200; // 25 ms
// Piece sent at once (samples), and how much sound waits before the output device (ms).
const PACE = { steady: { chunk: 1200, ms: 100, floor: 60 }, fast: { chunk: 1200, ms: 60, floor: 45 }, instant: { chunk: 960, ms: 25, floor: 12, quick: true } };
const MIC = id => ({ audio: { channelCount: 1, sampleRate: { ideal: RATE }, echoCancellation: false, noiseSuppression: false, autoGainControl: false,
  ...(id && id !== 'default' ? { deviceId: { exact: id } } : {}) } });

async function openMic(id) {
  try { return await navigator.mediaDevices.getUserMedia(MIC(id)); }
  catch (e) {
    if (e.name === 'OverconstrainedError' || (e.name === 'NotFoundError' && id !== 'default')) return navigator.mediaDevices.getUserMedia(MIC('default'));
    throw e;
  }
}

// Collects frames of any size into equal pieces at 48 kHz.
class Pieces {
  constructor(rate, give, size = CHUNK) { this.step = rate / RATE; this.give = give; this.last = 0; this.at = 0; this.resize(size); }
  resize(size) { this.size = size; this.out = new Float32Array(size); this.n = 0; }
  push(x) {
    for (; this.at < x.length; this.at += this.step) {
      const i = Math.floor(this.at), a = i ? x[i - 1] : this.last;
      this.out[this.n++] = a + (x[i] - a) * (this.at - i);
      if (this.n === this.size) { const full = this.out; this.resize(this.size); this.give(full); }
    }
    this.at -= x.length; this.last = x[x.length - 1];
  }
}

const dB = x => { let e = 0; for (const v of x) e += v * v; return 10 * Math.log10(e / x.length + 1e-12); };

// Records from the microphone. stop() returns Float32 samples at 48 kHz.
class Recorder {
  async start(id, onLevel) {
    this.stream = await openMic(id);
    this.ctx = new AudioContext({ sampleRate: RATE });
    await this.ctx.audioWorklet.addModule('worklet.js');
    this.parts = [];
    const pieces = new Pieces(this.ctx.sampleRate, p => { this.parts.push(p); onLevel(dB(p), this.parts.length * CHUNK / RATE); });
    const node = new AudioWorkletNode(this.ctx, 'pcm-capture', { channelCount: 1, channelCountMode: 'explicit' });
    node.port.onmessage = e => pieces.push(e.data);
    this.ctx.createMediaStreamSource(this.stream).connect(node).connect(this.ctx.destination);
  }
  async stop() {
    this.stream.getTracks().forEach(t => t.stop());
    await this.ctx.close();
    const x = new Float32Array(this.parts.length * CHUNK);
    this.parts.forEach((p, i) => x.set(p, i * CHUNK));
    return x;
  }
}

class Live {
  constructor(on) { this.on = on; this.muted = false; this.breath = true; this.stats = {}; this.queue = {}; }

  async start({ mic, speaker, monitor, voice, timing, settings }) {
    this.running = true; this.times = []; this.stats = {}; this.queue = {}; this.block = 4800; this.sent = 0; this.waits = [];
    try {
      const ctx = this.ctx = new AudioContext({ sampleRate: RATE, latencyHint: 'interactive' });
      this.guards = [new BreathGuard(), new BreathGuard(true)];
      this.stream = await openMic(mic);
      await ctx.audioWorklet.addModule('worklet.js');
      this.player = new AudioWorkletNode(ctx, 'vox-playout', { numberOfInputs: 0, numberOfOutputs: 1, outputChannelCount: [1] });
      this.player.port.onmessage = e => { this.queue = e.data; };
      this.outs = [new Audio(), new Audio()];
      // Straight to the device where the browser can, because an <audio> element keeps its own buffer.
      this.direct = !!ctx.setSinkId;
      if (this.direct) this.player.connect(ctx.destination);
      for (const a of this.outs) {
        if (this.direct && a === this.outs[0]) continue;
        const d = ctx.createMediaStreamDestination();
        this.player.connect(d); a.srcObject = d.stream;
      }
      this.outs[1].muted = true;
      await this.route(speaker, monitor);
      await Promise.all(this.outs.filter(a => a.srcObject).map(a => a.play()));
      await this.connect();
      await this.choose(voice, timing, settings);
      if (!this.running) return;
      const pieces = this.pieces = new Pieces(ctx.sampleRate, p => this.send(p), PACE[timing].chunk);
      const node = new AudioWorkletNode(ctx, 'pcm-capture', { channelCount: 1, channelCountMode: 'explicit' });
      node.port.onmessage = e => { if (this.running) pieces.push(e.data); };
      ctx.createMediaStreamSource(this.stream).connect(node).connect(ctx.destination);
      this.stream.getAudioTracks()[0].onended = () => this.fail(new Error('マイクの接続が切れました。'));
      this.pinger = setInterval(() => this.tell({ type: 'ping', t: performance.now() }), 5000);
    } catch (e) { this.stop(); throw e; }
  }

  connect() {
    return new Promise((yes, no) => {
      const ws = this.ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
      ws.binaryType = 'arraybuffer';
      ws.onopen = yes;
      ws.onerror = () => no(new Error('VOX Air本体につながりません。黒い画面が開いているか確かめてください。'));
      ws.onmessage = e => typeof e.data === 'string' ? this.hear(JSON.parse(e.data)) : this.play(e.data);
      ws.onclose = () => { const err = Object.assign(new Error('VOX Air本体との接続が切れました。'), { lost: true }); this.notReady?.(err); if (this.running) this.fail(err); };
    });
  }

  // Also switches voice or timing while running.
  async choose(voice, timing, settings) {
    const ready = new Promise((yes, no) => { this.ready = yes; this.notReady = no; });
    this.tell({ type: 'voice', id: voice, timing });
    if (settings) this.tell({ type: 'set', ...settings });
    const r = await ready;
    this.block = r.block; this.lag = r.lag; this.sent = 0; this.waits = [];
    const { chunk, ...lead } = PACE[timing];
    this.pieces?.resize(chunk);
    this.player?.port.postMessage({ type: 'lead', auto: true, ...lead });
    this.player?.port.postMessage({ type: 'reset' });
    return r;
  }

  tell(q) { if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(q)); }

  hear(q) {
    if (q.type === 'ready') this.ready?.(q);
    else if (q.type === 'skipped') this.waits.splice(0, q.blocks); // sound that came too late was left out
    else if (q.type === 'stats') { this.stats = q; this.on.stats?.(q); }
    else if (q.type === 'error') { const e = new Error(q.message); this.notReady?.(e); this.fail(e); }
  }

  send(x) {
    if (this.muted) x.fill(0);
    else if (this.breath) this.guards[0].process(x, 3, 2);
    this.on.level?.(x);
    const y = new Int16Array(x.length);
    for (let i = 0; i < x.length; i++) y[i] = Math.max(-1, Math.min(1, x[i])) * 32767;
    if (this.ws?.readyState !== 1) return;
    if (!this.sent) this.began = performance.now() - x.length / 48;
    this.sent += x.length;
    if (this.sent >= this.block) { this.waits.push(this.began); this.sent = 0; }
    this.ws.send(y.buffer);
  }

  play(buffer) {
    if (!this.player) return;
    const x = new Int16Array(buffer), y = new Float32Array(x.length), now = performance.now(), from = this.waits.shift();
    for (let i = 0; i < x.length; i++) y[i] = x[i] / 32768;
    if (this.breath) this.guards[1].process(y, 0, 2);
    this.on.out?.(y);
    if (this.silent) y.fill(0);
    this.player.port.postMessage({ type: 'pcm', samples: y, time: now, capture: from }, [y.buffer]);
  }

  // From sound at the microphone to sound handed to the output device, without the devices' own delay.
  delay() { return this.queue.scheduled ? this.queue.scheduled + this.lag : null; }

  async route(speaker, monitor) {
    if (!this.outs) return;
    const [out, me] = this.outs;
    const device = this.direct ? this.ctx : out;
    if (device.setSinkId) await device.setSinkId(speaker === 'default' ? '' : speaker).catch(() => { throw new Error('選んだ送り先を使えません。別の送り先を選んでください。'); });
    me.muted = !monitor || speaker === 'default';
  }

  fail(e) { const was = this.running; this.stop(); if (was) this.on.fail?.(e); }

  stop() {
    this.running = false; clearInterval(this.pinger);
    const ws = this.ws; this.ws = null;
    if (ws) { ws.onclose = null; ws.close(); }
    this.stream?.getTracks().forEach(t => { t.onended = null; t.stop(); });
    this.outs?.forEach(a => { a.pause(); a.srcObject = null; });
    this.ctx?.close().catch(() => {});
    this.ctx = this.stream = this.outs = this.player = null;
  }
}
