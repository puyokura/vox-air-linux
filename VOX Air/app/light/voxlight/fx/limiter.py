"""Peak limiter. Adds its look-ahead as delay."""
import math

import numpy as np
from scipy.ndimage import minimum_filter1d
from scipy.signal import lfilter


class LookaheadLimiter:
    """Look-ahead brick-wall sample-peak limiter with smooth release.

    The input is delayed by ``lookahead_ms`` so that gain reduction can start
    before a peak arrives.  Gain is computed from the sliding maximum of the
    required gain over the next ``lookahead`` samples, then a one-pole release
    smoother is applied and ``min(required, smoothed)`` guarantees the ceiling
    is never exceeded (instant attack, exponential release).  The delay is
    reported through ``latency_samples``; the chain output length is preserved.
    """

    def __init__(self, sample_rate: int, ceiling_db: float = -1.0,
                 lookahead_ms: float = 4.0, release_ms: float = 90.0):
        self.sample_rate = int(sample_rate)
        self.ceiling = float(10.0 ** (float(ceiling_db) / 20.0))
        self.lookahead = max(1, int(round(float(lookahead_ms) * 0.001 * self.sample_rate)))
        self.release_ms = max(1.0, float(release_ms))
        a = math.exp(-1.0 / (self.release_ms * 0.001 * self.sample_rate))
        self._a = a
        self._b = np.array([1.0 - a], dtype=np.float64)
        self._a_coef = np.array([1.0, -a], dtype=np.float64)
        self.latency_samples = self.lookahead
        self._buf = np.zeros(self.lookahead, dtype=np.float32)
        # Release smoother state for y[-1] = 1 (unity gain, no start-up fade).
        self._zi = np.array([a], dtype=np.float64)

    def reset(self):
        self._buf[:] = 0.0
        self._zi[:] = self._a

    def process(self, x: np.ndarray) -> np.ndarray:
        x32 = np.ascontiguousarray(x, dtype=np.float32).reshape(-1)
        n = x32.shape[0]
        if n == 0:
            return x32
        full = np.concatenate([self._buf, x32])
        # Required linear gain for every sample in `full`.
        peak = np.maximum(np.abs(full).astype(np.float64), 1e-12)
        g_req = np.minimum(1.0, self.ceiling / peak)
        # Forward-looking sliding minimum over [i, i + L] for i in 0..n-1.
        L = self.lookahead
        if L % 2 == 0:
            g_min = minimum_filter1d(g_req, size=L + 1, mode="nearest")[L // 2:L // 2 + n]
        else:
            g_min = np.ones(n, dtype=np.float64)
            for k in range(L + 1):
                np.minimum(g_min, g_req[k:k + n], out=g_min)
        # One-pole release smoother (lags on recovery; instant attack via min).
        s, self._zi = lfilter(self._b, self._a_coef, g_min, zi=self._zi)
        g = np.minimum(g_min, s)
        out = full[:n] * g.astype(np.float32)
        self._buf = full[n:].astype(np.float32, copy=True)
        return np.ascontiguousarray(out, dtype=np.float32)
