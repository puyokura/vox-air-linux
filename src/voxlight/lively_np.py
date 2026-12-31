"""Widen the speaker's pitch movement around their own running average. No delay, no extra model."""
import numpy as np


class Lively:
    LIMIT, MEMORY = 16.0, 1500  # semitones; voiced frames (15 s)

    def __init__(self, ratio, center_hz=195.0, trust=100):
        self.ratio, self.center, self.seen = ratio, 12 * np.log2(center_hz), trust

    def process(self, f0, new):
        """f0: Hz per 10 ms, 0 = unvoiced, already transposed; the last `new` frames are new."""
        voiced, st = f0 > 0, 12 * np.log2(np.maximum(f0, 1))
        v = voiced[-new:]
        n = int(v.sum())
        if n:
            self.center += (st[-new:][v].mean() - self.center) * n / (self.seen + n)
            self.seen = min(self.MEMORY, self.seen + n)
        if self.ratio == 1:
            return f0
        out = self.center + self.LIMIT * np.tanh(self.ratio * (st - self.center) / self.LIMIT)
        return np.where(voiced, 2 ** (out / 12), f0).astype("f")
