"""Reduce graininess: blend each voiced cycle with its neighbours. Adds 10 ms of delay, or none when
the caller already has the next 10 ms (`ahead`)."""
import numpy as np

HOP, AHEAD, WIN = 240, 480, 1200  # 5 ms steps, 10 ms lookahead, 25 ms comparison window
LO, HI = 80, 470                  # period range in samples: 600 Hz down to about 102 Hz
FFT = 2880  # >= past length + segment length - 1; the old 4096 computed the same lags slower
KEEP = WIN - AHEAD + HI + 2 + AHEAD


class PitchSmoother:
    def __init__(self, depth=0.5):
        self.depth = float(depth)
        self.buf = np.zeros(KEEP)

    def _periods(self, x, centers):
        """Best period and its similarity (0..1) at each center, from past samples only plus AHEAD."""
        a = centers - (WIN - AHEAD)
        seg = x[a[:, None] + _WIN_IX]
        past = x[a[:, None] + _PAST_IX]
        corr = np.fft.irfft(np.fft.rfft(past, FFT) * np.conj(np.fft.rfft(seg, FFT)), FFT)
        lags = _LAGS
        c = corr[:, _CORR_IX]
        cum = np.cumsum(np.pad(past ** 2, ((0, 0), (1, 0))), 1)
        e = cum[:, _CUM_HI] - cum[:, _CUM_LO]
        r = c / np.sqrt(e * np.sum(seg ** 2, 1)[:, None] + 1e-12)
        inner = r[:, 1:-1]
        peak = (inner >= r[:, :-2]) & (inner >= r[:, 2:])
        best = np.where(peak, inner, -1).max(1)
        # Shortest period that is nearly as good, so the pitch does not jump down an octave.
        i = np.argmax(peak & (inner >= best[:, None] - .04), 1) + 1
        k = np.arange(len(r))
        l, m, h = r[k, i - 1], r[k, i], r[k, i + 1]
        den = l - 2 * m + h
        off = np.where(den < -1e-9, .5 * (l - h) / np.where(den < -1e-9, den, 1), 0)
        return (lags[i] + np.clip(off, -.5, .5)).astype(np.float32), np.where(best > 0, m, 0).astype(np.float32)

    def process(self, block, ahead=None):
        """With `ahead` (at least AHEAD samples that follow the block) the output is not delayed."""
        n = len(block)
        if n % HOP:
            raise ValueError("block must be a multiple of 5 ms")
        x = np.concatenate([self.buf, np.asarray(block, dtype=np.float32)])
        self.buf = x[-KEEP:]
        start = KEEP - AHEAD
        if ahead is not None:
            x = np.concatenate([x[AHEAD:], ahead[:AHEAD].astype(np.float32, copy=False)])
        centers = start + np.arange(0, n + 1, HOP)
        period, sim = self._periods(x, centers)
        gate = np.clip((sim - .6) / .3, 0, 1)
        jump = np.abs(np.diff(period)) > .12 * period[:-1]
        f = np.arange(HOP, dtype=np.float32) / HOP
        near = f < .5
        T = np.where(jump[:, None], np.where(near, period[:-1, None], period[1:, None]),
                     period[:-1, None] * (1 - f) + period[1:, None] * f).reshape(-1)
        # Across a pitch jump the gate closes to zero in the middle, so there is no click.
        g = np.where(jump[:, None], np.where(near, gate[:-1, None] * (1 - 2 * f), gate[1:, None] * (2 * f - 1)),
                     gate[:-1, None] * (1 - f) + gate[1:, None] * f).reshape(-1)
        t = np.arange(start, start + n)
        now = x[t]
        near_avg = .5 * (_interp(x, t - T) + _interp(x, t + T))
        return (now + self.depth * g * (near_avg - now)).astype(np.float32)


_WIN_IX = np.arange(WIN)
_PAST_IX = np.arange(-HI - 1, WIN)
_LAGS = np.arange(LO - 1, HI + 2)
_CORR_IX = HI + 1 - _LAGS
_CUM_LO = HI + 1 - _LAGS
_CUM_HI = _CUM_LO + WIN


def _interp(x, pos):
    """x[pos] for uniformly spaced samples at fractional positions."""
    i = np.floor(pos).astype(np.intp)
    np.clip(i, 0, len(x) - 2, out=i)
    f = (pos - i).astype(np.float32)
    return x[i] * (1 - f) + x[i + 1] * f
