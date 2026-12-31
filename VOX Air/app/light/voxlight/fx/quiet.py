"""Silence cleanup for the live voice. Acts between words; detected speech passes at unity gain,
except a 2 ms fade-in when a word starts exactly on a block edge."""
import collections

import numpy as np
from scipy.signal import butter, sosfilt

HOP = 480  # 10 ms at 48 kHz


def frame_db(x):
    return 10 * np.log10(np.mean(np.square(x.reshape(-1, HOP), dtype=np.float64), 1) + 1e-12)


def ramp(start, gains):
    """Per-sample gain: opens within 2 ms, closes linearly over the 10 ms frame."""
    ends = np.r_[start, gains]
    close = np.arange(1, HOP + 1) / HOP
    t = np.where((ends[1:] > ends[:-1])[:, None], np.minimum(1, close * 5), close)
    return (ends[:-1, None] * (1 - t) + ends[1:, None] * t).reshape(-1)


class QuietInput:
    """Turn down steady mic noise before conversion, so the model does not voice it."""

    def __init__(self, depth_db=24.0, repair=False):
        self.repair = repair
        self.sos = butter(2, [120, 7000], "bandpass", fs=48000, output="sos")
        self.zi = np.zeros((self.sos.shape[0], 2))
        # 12 s of levels, seeded quiet: long talking must not be mistaken for the noise floor.
        self.levels = collections.deque([-70.0] * 20, maxlen=1200)
        self.depth, self.cut, self.hold, self.last = depth_db, 0.0, 30, 1.0
        self.raw = self.sent = self.redo = None
        self.before = 1.0

    FIX = 6  # frames of the previous block that a word starting now may still reopen

    def process(self, x):
        y, self.zi = sosfilt(self.sos, x, zi=self.zi)
        db = frame_db(y)
        self.levels.extend(db)
        floor = np.clip(np.percentile(self.levels, 5), -85, -45)
        loud = self.loud = db > min(floor + 9, -42)  # kept for OutputGate
        # Words open the gate up to 60 ms early inside the block and keep it open 300 ms after.
        early = np.convolve(loud, np.ones(7))[6:] > 0
        gains = np.empty(len(db))
        for i, on in enumerate(early):
            self.hold = 30 if on else max(0, self.hold - 1)
            self.cut = 0.0 if self.hold else min(self.depth, self.cut + 1.5)
            gains[i] = 10 ** (-self.cut / 20)
        g = ramp(self.last, gains)
        self.last = gains[-1]
        out = (x * g).astype(np.float32)
        # Short blocks see a word only when it starts, so its 60 ms lead-in lies in the previous block.
        # `redo` is that lead-in at full level, for callers that can still replace it.
        self.redo = None
        if not self.repair:
            return out
        if self.raw is None:
            self.raw, self.sent = np.zeros(self.FIX * HOP, "f"), np.ones(self.FIX)
        if loud[:self.FIX].any():
            k = self.FIX - int(np.argmax(loud))
            if (self.sent[-k:] < .999).any():
                fixed = np.maximum(self.sent, np.r_[np.zeros(self.FIX - k), np.ones(k)])
                self.redo = (self.raw * ramp(self.before, fixed)).astype(np.float32)
                out[:HOP] = x[:HOP]  # the block itself then starts open, without its fade-in
                self.sent = fixed
        line = np.r_[self.before, self.sent, gains]
        self.before = line[-self.FIX - 1]
        self.raw, self.sent = np.r_[self.raw, x][-self.FIX * HOP:].astype("f"), line[-self.FIX:]
        return out
