"""Live speech cut into phrases at pauses, the open phrase read again and again. The cutting rules are Haas-ASR's (Apache-2.0, haas_asr/live.py), without PyTorch."""
import math, numpy as np
from collections import deque
SR = 16000; FRAME = SR // 10; LOUD, QUIET = 20 * math.log10(.012), -70.
class Phrases:
    """push() sound, then step() until it gives None. read: samples -> text. step gives ("draft"|"said"|"mute", text, start, end)."""
    def __init__(self, read, every=.4, pause=.6, least=.5, speech=.2, longest=14., search=3., margin=6., memory=10.):
        self.read, self.every, self.pause, self.least, self.need, self.longest, self.search, self.margin = read, int(every * SR), int(pause * SR), int(least * SR), int(speech * SR), int(longest * SR), int(search * SR), margin; self.levels = deque(maxlen=int(memory * 10)); self.x = np.zeros(0, "f"); self.part = []; self.got = self.start = self.n = self.speech = self.silence = self.seen = 0; self.ended = deque()
    def push(self, x):
        x = np.concatenate([self.x, x]); k = len(x) - len(x) % FRAME
        for i in range(0, k, FRAME): self._frame(x[i:i + FRAME])
        self.x = x[k:].copy()
    def _frame(self, f):
        db = 20 * math.log10(max(math.sqrt(float(np.mean(np.square(f, dtype="d")))), 1e-10)); self.levels.append(db); still = db < min(max(min(self.levels) + self.margin, QUIET), LOUD); self.got += FRAME
        if still and not self.speech: return
        if not self.n: self.start = self.got - FRAME
        self.part.append(f); self.n += FRAME
        if still:
            self.silence += FRAME
            if self.silence >= self.pause and not self.readable(): self._reset(self.got)
        else: self.silence = 0; self.speech += FRAME
        if self.n >= self.longest or self.readable() and self.silence >= self.pause: self.ended.append(self._take()); self.seen = 0
    def readable(self): return self.n >= self.least and self.speech >= self.need
    def _reset(self, start): self.part, self.n, self.speech, self.silence, self.start = [], 0, 0, 0, start
    def _take(self):
        x = np.concatenate(self.part); a = self.start
        if self.n < self.longest: end = a + len(x) - self.silence; self._reset(self.got); return x, a, end
        w = FRAME; first = self.longest - self.search; e = np.cumsum(np.concatenate([[0.], x[first:self.longest].astype("d") ** 2])); cut = first + int(np.argmin(e[w:] - e[:-w])) + w // 2; rest, still = x[cut:], self.silence
        if len(rest) <= still: self._reset(self.got)
        else: self._reset(a + cut); self.part = [rest]; self.n = len(rest); self.silence = min(still, len(rest)); self.speech = self.n - self.silence
        return x[:cut], a, a + cut
    def step(self):
        if self.ended: x, a, b = self.ended.popleft(); t = self.read(x); return ("said" if t else "mute", t, a / SR, b / SR)
        if self.readable() and self.n - self.seen >= self.every: self.seen = self.n; self.part = [np.concatenate(self.part)]; return ("draft", self.read(self.part[0]), self.start / SR, self.got / SR)
