"""Remove the voice model's own background noise. CPU only.

The model hisses even for digital silence, and that hiss is steady, so its spectrum can be measured
once at start-up and subtracted. ModelDenoiser adds 15 ms of delay, or none when the caller already has
the next 15 ms (`ahead`); OutputGate adds none.
"""
import numpy as np

from .quiet import frame_db, ramp

WIN, HOP = 960, 240  # 20 ms windows, 5 ms steps
DELAY = WIN - HOP
_W = np.sqrt(np.hanning(WIN + 1)[:-1]).astype(np.float32)
_NORM = WIN / HOP / 2  # sum of squared windows


def frames(x):
    n = (len(x) - WIN) // HOP + 1
    return np.fft.rfft(np.asarray(x, dtype=np.float32)[np.arange(n)[:, None] * HOP + _WIN_IX] * _W, axis=1)


def noise_print(x):
    """Mean power spectrum of model output for silence, smoothed over neighbouring bins."""
    p = np.mean(np.abs(frames(np.asarray(x, dtype=np.float32))) ** 2, 0)
    return np.convolve(np.pad(p, 2, mode="edge"), np.ones(5) / 5, "valid")


class ModelDenoiser:
    # The hiss for digital silence is about 15 dB louder than the hiss between real words, hence the
    # small strength. More removal costs likeness to the target voice.
    def __init__(self, noise, strength=.07, floor_db=-12.0):
        self.noise = (np.asarray(noise, dtype=np.float32) * strength + 1e-12).astype(np.float32)
        self.floor = 10 ** (floor_db / 20)
        self.tail = np.zeros(WIN - HOP, dtype=np.float32)
        self.ola = np.zeros(WIN - HOP, dtype=np.float32)
        self.prev = np.zeros(WIN // 2 + 1, dtype=np.float32)

    def process(self, block, ahead=None):
        """With `ahead` (DELAY samples or more, in 5 ms steps, that follow the block) the output is not
        delayed and also covers what follows the first DELAY samples' worth of `ahead`."""
        n = len(block)
        if n % HOP or (ahead is not None and (len(ahead) % HOP or len(ahead) < DELAY)):
            raise ValueError("block must be a multiple of 5 ms")
        x = np.concatenate([self.tail, np.asarray(block, dtype=np.float32)])
        self.tail = x[-(WIN - HOP):]
        if ahead is not None:
            y, _ = self._run(np.concatenate([x, ahead]), n // HOP)
            return y[DELAY:DELAY + n + len(ahead) - DELAY].astype(np.float32)
        y, _ = self._run(x, n // HOP)
        y[:DELAY] += self.ola
        self.ola = y[n:]
        return y[:n].astype(np.float32)

    def _run(self, x, final):
        """Filter x and overlap-add. Only the first `final` frames move the noise tracker on."""
        spec = frames(x)
        snr = np.abs(spec) ** 2 / self.noise
        gain = np.empty_like(snr)
        prev = self.prev
        for i, post in enumerate(snr):  # decision-directed Wiener gain: no musical noise
            prior = .92 * prev + .08 * np.maximum(post - 1, 0)
            # A clear rise opens at once, so consonants keep their attack.
            prior = np.where(post > 8, np.maximum(prior, post - 1), prior)
            g = np.maximum(prior / (1 + prior), self.floor)
            gain[i] = g
            prev = g ** 2 * post
            if i == final - 1:
                self.prev = prev
        y = np.fft.irfft(spec * gain, WIN, axis=1) * _W / _NORM
        out = np.zeros(len(x), dtype=np.float32)
        for i, seg in enumerate(y):
            out[i * HOP:i * HOP + WIN] += seg
        return out, gain


class OutputGate:
    """Fade the converted voice out between words. Driven by the microphone; adds no delay.

    The voice leaves the model 90 ms behind the microphone, so the gate already knows the next
    90 ms and can open before a word starts, also across block edges.
    """

    def __init__(self, delay_ms=90, early_ms=60, hold_ms=120, fade_ms=120, depth_db=50.0, mute=False):
        self.past = np.zeros(delay_ms // 10, dtype=bool)
        self.early, self.hold_n = early_ms // 10, hold_ms // 10
        self.step, self.depth = depth_db * 10 / fade_ms, depth_db
        self.mute = mute  # closed means digital silence
        self.hold, self.cut = 0, depth_db
        self.last = self._gain()

    def _gain(self):
        return 0.0 if self.mute and self.cut >= self.depth else 10 ** (-self.cut / 20)

    def process(self, block, loud):
        """loud: one flag per 10 ms of the input block that produced this output block."""
        line = np.concatenate([self.past, loud])
        n = len(loud)
        self.past = line[n:]
        gains = np.empty(n)
        for i in range(n):
            self.hold = self.hold_n if line[i:i + self.early + 1].any() else max(0, self.hold - 1)
            self.cut = 0.0 if self.hold else min(self.depth, self.cut + self.step)
            gains[i] = self._gain()
        g = ramp(self.last, gains)
        self.last = gains[-1]
        return (block * g).astype(np.float32)


_WIN_IX = np.arange(WIN)


class NoiseGate:
    """User-set gate: no output at all while the microphone stays below `threshold_db` (10 ms RMS, dBFS).

    Only the output is muted, so the model keeps its context and word starts are converted as usual.
    One loud frame alone (a mouse click) does not open it; opening then takes effect 60 ms before the word.
    """

    def __init__(self, threshold_db, delay_ms):
        self.threshold = threshold_db
        self.before = False
        self.gate = OutputGate(delay_ms, early_ms=min(70, delay_ms), hold_ms=250, fade_ms=100, depth_db=60.0, mute=True)

    def listen(self, block):
        over = frame_db(block) > self.threshold
        loud = over & np.r_[self.before, over[:-1]]
        self.before = over[-1]
        return loud

    def process(self, block, loud):
        return self.gate.process(block, loud)
