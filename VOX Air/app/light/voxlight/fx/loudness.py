"""Give the converted voice the speaker's own loudness back. CPU only, no added delay.

The model speaks at one level whatever the microphone level is. What matters is therefore the
amplification, output level minus microphone level: a whisper is amplified far more than usual, and that
excess is taken off again. The usual amplification is learned while the user talks normally.
"""
import collections

import numpy as np
from scipy.signal import butter, sosfilt

from .quiet import HOP, frame_db


class Loudness:
    LOWEST, HIGHEST = -26.0, 5.0  # dB

    def __init__(self, strength, delay_ms, usual=None, base_db=-4.0):
        self.strength, self.base = strength, base_db  # base leaves room for a raised voice
        self.sos = butter(2, [120, 7000], "bandpass", fs=48000, output="sos")
        self.zi = [np.zeros((self.sos.shape[0], 2)) for _ in range(2)]
        self.line = np.full(delay_ms // 10, -120.0)
        self.floor = collections.deque([-85.0] * 20, maxlen=1200)
        self.usual, self.heard = usual, 0 if usual is None else 500
        self.p_len = self.p_out = None  # smoothed microphone and output power
        self.gain = 0.0
        self.last = 10 ** (base_db / 20)

    def _level(self, k, x):
        y, self.zi[k] = sosfilt(self.sos, x, zi=self.zi[k])
        return frame_db(y)

    def listen(self, block):
        """Microphone block, before any cleanup."""
        return self._level(0, block)

    def process(self, block, mic):
        line = np.r_[self.line, mic]
        n = len(mic)
        mic, self.line = line[:n], line[n:]
        out = self._level(1, block)
        self.floor.extend(mic)
        speech = np.percentile(self.floor, 5) + 9
        gains = np.empty(n)
        for i in range(n):
            m = float(mic[i]); o = float(out[i])
            if m > speech and m > -78 and o > -50:
                p0, p1 = 10 ** (m / 10), 10 ** (o / 10)
                # Rises are followed within a syllable, falls slowly: soft sounds inside a word keep their level.
                if self.p_len is None:
                    self.p_len, self.p_out = p0, p1
                k = .25 if p0 > self.p_len else .04
                self.p_len += (p0 - self.p_len) * k
                self.p_out += (p1 - self.p_out) * k
                amp = float(10 * np.log10(self.p_out / self.p_len))
                if self.usual is None:
                    self.usual = amp
                self.heard += 1
                step = 1 / min(self.heard, 6000)  # a minute of speech
                if self.heard > 300 and abs(amp - self.usual) > 7:
                    step /= 20  # whispering or shouting for a while is not the new normal
                self.usual += (amp - self.usual) * step
                want = float(np.clip(self.strength * (self.usual - amp), self.LOWEST, self.HIGHEST))
                self.gain += (want - self.gain) * .3
            gains[i] = 10 ** ((self.gain + self.base) / 20)
        t = np.arange(n * HOP) / HOP
        g = np.interp(t, np.arange(n + 1), np.r_[self.last, gains])
        self.last = gains[-1]
        return (block * g).astype(np.float32)
