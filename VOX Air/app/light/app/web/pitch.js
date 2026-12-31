// How high somebody speaks, in Hz: the middle of the clear pitches in pieces of 48 kHz sound, or null when there is too little to tell.
function pitchOf(parts) {
  const all = new Float32Array(parts.reduce((n, p) => n + p.length, 0)); let at = 0; for (const p of parts) { all.set(p, at); at += p.length; }
  const x = new Float32Array(all.length >> 2); for (let i = 0; i < x.length; i++) x[i] = (all[4 * i] + all[4 * i + 1] + all[4 * i + 2] + all[4 * i + 3]) / 4; // 12 kHz
  const found = [], long = 512, low = 30, high = 172; // 400 to 70 Hz
  for (let s = 0; s + long + high < x.length; s += 480) {
    const r = new Float32Array(high + 1); let best = 0, e0 = 1e-9, e = 0;
    for (let i = 0; i < long; i++) e0 += x[s + i] ** 2; if (e0 / long < 1e-6) continue;
    for (let i = 0; i < long; i++) e += x[s + low + i] ** 2;
    for (let k = low; k <= high; k++) { let c = 0; for (let i = 0; i < long; i++) c += x[s + i] * x[s + k + i]; r[k] = c / Math.sqrt(e0 * e + 1e-12); if (r[k] > best) best = r[k]; e += x[s + k + long] ** 2 - x[s + k] ** 2; }
    if (best < .7) continue; let k = low; while (r[k] < best * .92) k++; while (k < high && r[k + 1] > r[k]) k++; if (k > low && k < high) found.push(12000 / k);
  }
  return found.length < 12 ? null : found.sort((a, b) => a - b)[found.length >> 1];
}
