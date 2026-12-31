// The sound's way through VOX Air: the microphone enters at the left, passes the voice in the middle and leaves in red at the right.
class Tape {
  constructor(canvas, onGate) {
    this.c = canvas; this.g = canvas.getContext('2d'); this.on = false; this.gate = 0; this.delay = null; this.clear();
    new ResizeObserver(() => { this.size(); this.draw(); }).observe(canvas);
    const still = matchMedia('(prefers-reduced-motion: reduce)'); this.step = () => still.matches ? 250 : 33;
    // The dashed line on the microphone's side is the noise gate; it can be dragged.
    const move = e => { const r = canvas.getBoundingClientRect(); if (e.clientX - r.left > r.width / 2) return; onGate(Math.round(Math.min(80, Math.max(0, Math.abs(e.clientY - r.top - r.height / 2) / (r.height * .42) * 100)))); };
    canvas.onpointerdown = e => { const r = canvas.getBoundingClientRect(); if (this.on && Math.abs(Math.abs(e.clientY - r.top - r.height / 2) - this.gate / 100 * r.height * .42) < 14 && e.clientX - r.left < r.width / 2) { canvas.setPointerCapture(e.pointerId); canvas.onpointermove = move; } };
    canvas.onpointerup = canvas.onpointercancel = () => { canvas.onpointermove = null; };
  }
  size() { const k = devicePixelRatio || 1, r = this.c.getBoundingClientRect(); this.w = r.width; this.h = r.height; this.c.width = r.width * k; this.c.height = r.height * k; this.g.setTransform(k, 0, 0, k, 0, 0); }
  clear() { this.ins = []; this.outs = []; }
  put(list, db) { list.push([performance.now(), Math.min(1, Math.max(0, (db + 60) / 60))]); if (list.length > 700) list.splice(0, 200); }
  heard(db) { this.put(this.ins, db); }
  said(db) { this.put(this.outs, db); }
  run(on) {
    this.on = on; if (!on) { this.draw(); return; } this.clear();
    const f = t => { if (!this.on) return; if (t - (this.last || 0) >= this.step()) { this.last = t; this.draw(); } requestAnimationFrame(f); }; requestAnimationFrame(f);
  }
  draw() {
    const { g, w, h } = this; if (!w) return; const mid = w / 2, y = h / 2, tall = h * .42, now = performance.now(), gap = 26, half = mid - gap, span = 4000, pitch = 5;
    g.clearRect(0, 0, w, h);
    const bars = (list, from, dir, colour) => {
      g.fillStyle = colour; const n = Math.floor(half / pitch), top = new Float32Array(n);
      // Cells are fixed to time, so that a bar keeps its height while it moves.
      const cell = span / n, base = Math.floor(now / cell), shift = (now / cell - base) * pitch;
      for (const [t, v] of list) { const i = base - Math.floor(t / cell); if (i >= 0 && i < n) top[i] = Math.max(top[i], v); }
      for (let i = 0; i < n; i++) { const a = Math.max(1, top[i] * tall), x = from + dir * (i * pitch + shift); g.fillRect(x, y - a, 3, a * 2); }
    };
    bars(this.ins, 0, 1, '#c9c7be'); bars(this.outs, mid + gap, 1, '#e2303a');
    g.fillStyle = this.on ? '#e2303a' : '#5c5a54'; g.fillRect(mid - 1, h * .08, 2, h * .84);
    if (this.gate) { const a = this.gate / 100 * tall; g.strokeStyle = '#eceae4'; g.setLineDash([4, 4]); g.beginPath(); for (const s of [-1, 1]) { g.moveTo(0, y + s * a); g.lineTo(half, y + s * a); } g.stroke(); g.setLineDash([]); }
  }
}
