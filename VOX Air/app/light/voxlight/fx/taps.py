"""Let typing, claps and finger snaps through a voice changer without ever letting the voice through.

The microphone signal itself is never passed on. A short knock that stands alone is detected, and a new
sound is made from random noise with the same loudness curve and tone colour. So even a wrong detection
cannot reveal the speaker's voice: there is no pitch and no waveform in it. CPU only, no added delay for the
voice: it leaves the model `delay_ms` behind the microphone, and that time is used to look ahead. Telling a knock
from a word takes 90 ms, so with a shorter delay the knock alone is played that much later.
"""
import numpy as np
from scipy.signal import butter, sosfilt

SR, F = 48000, 120            # 2.5 ms frames
BEFORE = 250 * 48 // F        # no voice in the 250 ms before a knock ...
LONGEST = 80 * 48 // F        # ... and at most 80 ms of it is reproduced
EDGES = np.array([0, 2, 3, 4, 6, 8, 11, 15, 20, 27, 36, 48, 61])  # bands of a 2.5 ms spectrum, 400 Hz per bin


def frame_level(x):
    return 10 * np.log10(np.mean(np.square(x.reshape(-1, F), dtype=np.float64), 1) + 1e-12)


class Taps:
    LOOK = 90  # ms

    def __init__(self, delay_ms, gain_db=0.0, rise_db=15.0, fall_db=12.0, least_db=-50.0, seed=None):
        self.ahead = max(delay_ms, self.LOOK) * 48 // F
        self.gain, self.rise, self.fall = 10 ** (gain_db / 20), rise_db, fall_db
        self.least = least_db
        self.hi = butter(2, 1000, "highpass", fs=SR, output="sos")
        self.lo = butter(4, [90, 900], "bandpass", fs=SR, output="sos")
        self.zh, self.zl = np.zeros((1, 2)), np.zeros((4, 2))
        self.mic = None
        self.floor = np.full(400, -75.0)  # low-band level of the last 4 s, every 10 ms
        self.rng = np.random.default_rng(seed)
        self.left = 0                 # frames of the current knock still to play
        self.duck = 1.0
        self.count = 0

    def _allocate(self, block):
        n = BEFORE + self.ahead + block  # so the oldest new frame can also look back and ahead in full
        n += -n % 4
        self.mic, self.low_wave = np.zeros(n * F), np.zeros(n * F)
        self.high, self.low = np.full(n, -120.0), np.full(n, -120.0)
        self.voiced = np.zeros(n, bool)   # periodic, voice or not

    def _voiced(self, n):
        """Pitch between 75 and 450 Hz in the 30 ms that end with each new 10 ms step."""
        out = np.zeros(n, bool)
        w, step = 1440, 4
        x = self.low_wave
        for k in range(n - step, -1, -step):
            end = len(x) - (n - step - k) * F
            s = x[end - w:end][::6]   # 8 kHz is plenty for the pitch
            e = float(s @ s)
            if e / len(s) < 1e-8:     # below -80 dBFS
                continue
            f = np.fft.rfft(s, 512)
            r = np.fft.irfft(np.abs(f) ** 2)[17:107] / e
            r /= 1 - np.arange(17, 107) / len(s)
            out[k:k + step] = r.max() > .55
        return out

    def _speech(self):
        """Pitch that is held. The ring of a desk or a room also has a pitch, but dies away at once."""
        v = self.voiced[3::4]
        lv = self.low[:len(self.low) // 4 * 4].reshape(-1, 4).max(1)
        v = v & (lv > np.percentile(self.floor, 10) + 8)
        out = np.zeros(len(self.voiced), bool)
        a = None
        for i in range(len(v) + 1):
            if i < len(v) and v[i]:
                a = i if a is None else a
                continue
            if a is not None:
                open_end = i == len(v)               # still going on: judge it after 20 ms already
                held = lv[a:i].max() - lv[i - 1] < 10 if open_end else np.sum(lv[a:i] > lv[a:i].max() - 10) >= 4
                if held and i - a >= (2 if open_end else 4):
                    out[a * 4:i * 4] = True
                a = None
        return out

    TOP = .5  # knocks never peak above -6 dBFS

    def process(self, mic, voice, lift_db=0.0):
        """mic: raw microphone block; voice: converted block, `delay_ms` behind it, a multiple of 10 ms long.
        lift_db: how much louder than the microphone the converted voice is, so knocks keep their natural
        loudness next to it."""
        n = len(mic) // F
        if n % 4 or len(mic) != n * F:
            raise ValueError("block must be a multiple of 10 ms")
        if self.mic is None or len(self.mic) < (BEFORE + self.ahead + n) * F:
            self._allocate(n)
        push = lambda old, new: np.concatenate([old[len(new):], new])
        h, self.zh = sosfilt(self.hi, mic, zi=self.zh)
        l, self.zl = sosfilt(self.lo, mic, zi=self.zl)
        self.mic = push(self.mic, h)
        self.low_wave = push(self.low_wave, l)
        self.high = push(self.high, frame_level(h))
        self.low = push(self.low, frame_level(l))
        self.voiced = push(self.voiced, self._voiced(n))
        self.floor = push(self.floor, self.low[-n:][3::4])
        self.speech = self._speech()
        gains, made = np.empty(n + 1), np.zeros(n * F)
        gains[0] = self.duck
        first = len(self.high) - self.ahead - n
        for i in range(n):
            t = first + i
            if not self.left and self._knock(t):
                self.left, self.count = LONGEST, self.count + 1
                self.start = self.high[t:t + 4].max()
            if self.left:
                if self.high[t] < self.start - 40 and self.left < LONGEST - 8 or self.speech[t:t + self.ahead].any():
                    self.left = 1
                made[i * F:(i + 1) * F] = self._noise(t) * min(1, self.left / 8)
                self.left -= 1
            gains[i + 1] = 0.0 if self.left else min(1.0, gains[i] + .125)
        self.duck = gains[-1]
        g = np.interp(np.arange(n * F) / F, np.arange(n + 1), gains)
        made *= self.gain * 10 ** (lift_db / 20)
        return (voice * g + self.TOP * np.tanh(made / self.TOP)).astype(np.float32)

    def _knock(self, t):
        h = self.high
        top = h[t:t + 4].max()                                  # sudden: full level within 10 ms
        if top < self.least or h[t] < top - 12 or top - h[t - 12:t - 1].max() < self.rise:
            return False
        end = t + self.ahead
        if top - np.percentile(h[t + 16:end], 30) < self.fall:          # short: gone again within 50 ms
            return False
        peak = h[t:t + 8].max()
        if peak < self.low[t:t + 12].max():                     # bright: speech is stronger below 900 Hz
            return False
        if peak - h[t + 8:t + 12].mean() < 7:                   # dying away after 20 ms: consonants hold longer
            return False
        return not self.speech[max(0, t - BEFORE):end].any()    # alone: no pitch before or after

    def _noise(self, t):
        """One frame of noise with the band levels and the 0.6 ms loudness curve of frame t."""
        x = self.mic[t * F:(t + 1) * F]
        p = np.abs(np.fft.rfft(x)) ** 2
        z = np.fft.rfft(self.rng.standard_normal(F))
        for a, b in zip(EDGES[:-1], EDGES[1:]):
            z[a:b] *= np.sqrt(p[a:b].sum() / (np.sum(np.abs(z[a:b]) ** 2) + 1e-12))
        y = np.fft.irfft(z, F)
        c = np.sqrt(np.mean(x.reshape(4, -1) ** 2, 1) + 1e-14)
        y *= np.interp(np.arange(F), np.arange(4) * 30 + 15, c / (np.sqrt(np.mean(y ** 2)) + 1e-9))
        return y
