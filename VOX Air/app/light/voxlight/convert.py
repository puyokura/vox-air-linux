"""The voice conversion itself: microphone blocks in, blocks in the chosen voice out.

HuBERT turns speech into content features, the retrieval index pulls them towards the chosen voice, RMVPE
tracks the pitch and the RVC v2 generator speaks. Blocks are joined with SOLA. The method follows RVC's
real-time mode; memory use, block timing and the `instant` mode are VOX Air's own.
"""
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .fx.denoise import ModelDenoiser, NoiseGate, OutputGate, noise_print
from .fx.limiter import LookaheadLimiter
from .lively_np import Lively
from .fx.loudness import Loudness
from .fx.quiet import QuietInput
from .fx.smooth import PitchSmoother
from .fx.taps import Taps
from .index_np import VoiceIndex

SR, HOP = 48000, 480  # 10 ms
SOUNDS = {  # smoothing depth, removal of the model's own hiss
    "plain": (0, False),
    "smooth": (.3, False),
    "smoother": (.5, False),
    "clean": (.3, True),
}


@dataclass(frozen=True)
class Timing:
    block: int   # everything in 10 ms frames
    fade: int
    ahead: int = 0  # newest frames that are converted but not used yet, because they are the least reliable
    search: int = 1
    context: int = 350
    seamless: bool = False  # every block goes on with the same wave and noise, so a 10 ms overlap is enough

    @property
    def lag_ms(self):
        """How far the converted voice trails the microphone, without the block itself."""
        return 10 * (self.fade + self.search + self.ahead)


TIMINGS = {"steady": Timing(25, 8), "fast": Timing(10, 4, 6), "instant": Timing(4, 1, 2, 0, 351, True)}


def coarse(f0):
    """Pitch in Hz to the 1..255 scale of the model."""
    lo, hi = 1127 * np.log(1 + 50 / 700), 1127 * np.log(1 + 1100 / 700)
    m = 1127 * np.log(1 + f0 / 700)
    m = np.where(m > 0, (m - lo) * 254 / (hi - lo) + 1, m)
    return np.rint(np.clip(m, 1, 255)).astype(np.int32)


def fill(f0):
    """Draw a line through the gaps, as the model was trained."""
    on = f0 > 0
    if not on.any():
        return f0
    k = np.arange(len(f0))
    return np.interp(k, k[on], f0[on])


def _kernel(orig=3, new=1, width=6, roll=.99):
    """torchaudio's resampling filter, 48 to 16 kHz."""
    base = min(orig, new) * roll
    w = int(np.ceil(width * orig / base))
    t = np.clip(np.arange(-w, w + orig) / orig * base, -width, width)
    win = np.cos(t * np.pi / width / 2) ** 2
    return (np.sinc(t) * win * base / orig).astype("f"), w


KERNEL, WIDE = _kernel()


def down(x):
    x = np.pad(x, (WIDE, WIDE + 3))
    return np.lib.stride_tricks.sliding_window_view(x, len(KERNEL))[::3][:-(-(len(x) - 2 * WIDE - 3) // 3)] @ KERNEL


class Shared:
    """Networks that every voice uses (ggml; see lib.py)."""

    def __init__(self, nets):
        self.nets, self.lock, self.device = nets, threading.RLock(), "ggml"
        self.other = ThreadPoolExecutor(1, "pitch")


class Voice:
    """One voice folder: voice.json, model.safetensors, index.npy."""

    def __init__(self, folder, shared, index_rate=.5):
        folder = Path(folder)
        self.info = json.loads((folder / "voice.json").read_text(encoding="utf-8"))
        self.file = str(folder / "model.safetensors")
        self.index = VoiceIndex(folder / "index.npy")
        self.rate, self.hiss = index_rate, {}


class Engine:
    """A voice with a timing. Its state per listener lives in Stream."""

    def __init__(self, shared, voice, timing):
        self.s, self.v, self.t = shared, voice, timing
        t = timing
        self.block = t.block * HOP
        self.total = t.context + t.fade + t.search + t.block           # frames the networks see
        self.head = t.context - t.ahead                                 # first frame that is spoken
        self.length = self.total - self.head if t.seamless else t.block + t.fade + t.search  # frames that are spoken
        self.fade = t.fade * HOP
        self.fade_in = np.sin(.5 * np.pi * np.linspace(0, 1, self.fade, dtype=np.float32)) ** 2
        self.warm = min(12, self.head)  # frames the generator speaks first and that are thrown away
        self.pitch_len = 5120 * ((t.block * 160 + 799) // 5120 + 1) - 160
        self.short = t.block < 20
        if t.block not in voice.hiss:
            self._warm_up()

    def _warm_up(self):
        """Capture the graphs and learn the hiss the model makes for silence, so it can be subtracted."""
        st = Stream(self)
        st.quiet = st.smooth = st.denoise = st.limiter = None
        out = [self.process(st, np.zeros(self.block, "f")) for _ in range(16)]
        self.v.hiss[self.t.block] = noise_print(np.concatenate(out[4:]))

    def _speak(self, st, key):
        n, T = self.s.nets, self.total
        pitch = self.s.other.submit(n.pitch, st.low[-self.pitch_len:])  # meanwhile
        f = n.ears(st.low)
        f = np.concatenate([f, f[-1:]])
        a = (max(0, self.head - self.warm - 24) if self.t.seamless else self.head) // 2
        if self.v.rate:
            # Most of these frames were looked up in the last block already; only the newest are searched among all.
            near, st.near = self.v.index.blend(f[a:], known=st.near[self.t.block // 2:-4] if self.t.seamless and st.near is not None else None)
            f[a:] = self.v.rate * near + (1 - self.v.rate) * f[a:]
        f0 = (fill(pitch.result()) * 2 ** (key / 12)).astype("f")
        if st.lively is not None:
            f0 = st.lively.process(f0, self.t.block)
        st.f0 = np.roll(st.f0, -self.t.block)
        st.f0[4 - len(f0):] = f0[3:-1]
        f, p = np.repeat(f, 2, 0)[:T], st.f0[-T:]
        k = self.head - self.warm if self.t.seamless else self.head
        hz = np.repeat(p[k:k + (T - k if self.t.seamless else self.length)], HOP).astype("d")
        if self.t.seamless:  # speak on from exactly where the last block stopped: same phase, same random numbers
            B = self.t.block
            st.dice = np.concatenate([st.dice[:, B:], st.random.standard_normal((192, B), "f")], 1)
            st.hiss = np.concatenate([st.hiss[B * HOP:], st.random.standard_normal(B * HOP, "f")])
        else:
            st.dice, st.hiss, st.phase = st.random.standard_normal((192, min(T, len(hz) // HOP + 24)), "f"), st.random.standard_normal(len(hz), "f"), 0.
        turn, on = np.cumsum(hz / SR) + st.phase, hz > 0
        wave = np.sin(2 * np.pi * (turn % 1)) * .1 * on + st.hiss * np.where(on, .003, .1 / 3)
        if self.t.seamless:
            st.phase = turn[self.t.block * HOP - 1] % 1
        out = n.speak(f, coarse(p), st.dice, wave)
        return out[self.warm * HOP:] if self.t.seamless else out

    def process(self, st, mic):
        """mic: self.block samples at 48 kHz, -1..1. Returns as many, self.t.lag_ms behind."""
        x = np.ascontiguousarray(mic, dtype=np.float32)
        gate, loudness, taps, quiet, smooth, denoise = st.gate, st.loudness, st.taps, st.quiet, st.smooth, st.denoise
        gate_open = gate.listen(x) if gate else None
        level = loudness.listen(x) if loudness else None
        y = quiet.process(x) if quiet else x
        s, B = self.s, self.block
        with s.lock:
            new = B
            if s.nets.voice_file != self.v.file:
                s.nets.voice(self.v.file)
            st.wave = np.concatenate([st.wave[B:], y])
            if quiet and quiet.redo is not None:  # a word began: restore its lead-in
                new += len(quiet.redo)
                st.wave[-new:-B] = quiet.redo
            m = new // 3 + 160
            st.low = np.concatenate([st.low[B // 3:], np.zeros(B // 3, "f")])
            st.low[-m:] = down(st.wave[-new - 2 * HOP:])[160:160 + m]
            out = self._speak(st, st.key)
            # SOLA: move the new block by up to 10 ms so that its waveform continues the old one.
            if self.t.search:
                c = out[:self.fade + self.t.search * HOP]
                sq = np.concatenate([[0], np.cumsum(c.astype("d") ** 2)])
                out = out[int((np.correlate(c, st.tail, "valid") / np.sqrt(sq[self.fade:] - sq[:-self.fade] + 1e-8)).argmax()):]
            out = out.astype("f")
            out[:self.fade] = out[:self.fade] * self.fade_in + st.tail * (1 - self.fade_in)
            st.tail = out[B:B + self.fade].copy()
            both = out[:B + (1200 if self.short else 0)]
        # Short blocks have the next 25 ms already, so the filters need not wait for them.
        out, ahead = both[:B].copy(), both[B:] if self.short else None
        if denoise and quiet:
            out = denoise[0].process(out, quiet.loud)
            if ahead is None:
                out = denoise[1].process(out)
            else:
                out = denoise[1].process(out, ahead * denoise[0].last)
                out, ahead = out[:B], out[B:]
        if smooth:
            out = smooth.process(out, ahead)
        if loudness:
            out = loudness.process(out, level)
        if st.limiter:
            out = st.limiter.process(out * 2)
        if gate:
            out = gate.process(out, gate_open)
        if taps:
            lift = loudness.usual + loudness.base + 6 if loudness and loudness.usual is not None and loudness.heard > 100 else 12
            out = taps.process(x, out, float(np.clip(lift, 0, 30)))
        return out


class Stream:
    """State of one conversation, and its settings."""

    def __init__(self, engine, sound="clean"):
        self.settings = dict(sound=sound, gate=None, lively=1.0, loudness=.8, usual=None, taps=None, key=None)
        self.attach(engine)

    def attach(self, engine):
        """Start afresh, also after switching to another voice or timing. Settings stay."""
        e = self.engine = engine
        self.random = np.random.default_rng()
        self.wave = np.zeros(e.total * HOP, "f")
        self.low = np.zeros(e.total * 160, "f")
        self.tail = np.zeros(e.fade, "f")
        self.f0 = np.zeros(1024, "f")
        self.near = None
        if e.t.seamless:
            frames = e.total - e.head + e.warm
            self.dice = self.random.standard_normal((192, min(e.total, frames + 24)), "f")
            self.hiss = self.random.standard_normal(frames * HOP, "f")
            self.phase = 0.
        self.quiet = QuietInput(repair=e.short)
        self.limiter = LookaheadLimiter(SR)
        self.gate = self.taps = self.lively = self.loudness = None
        self.smooth = self.denoise = None
        self.set(**self.settings)

    def set(self, **k):
        """Change settings while running."""
        lag, now = self.engine.t.lag_ms, self.settings
        now.update(k)
        if "key" in k:
            self.key = now["key"] if now["key"] is not None else self.engine.v.info["pitch"]
        if "sound" in k:
            depth, clean = SOUNDS[now["sound"]]
            self.smooth = PitchSmoother(depth) if depth else None
            hiss = self.engine.v.hiss.get(self.engine.t.block)
            self.denoise = (OutputGate(delay_ms=lag), ModelDenoiser(hiss)) if clean and hiss is not None else None
        if "gate" in k:
            if now["gate"] is None:
                self.gate = None
            elif self.gate:
                self.gate.threshold = now["gate"]
            else:
                self.gate = NoiseGate(now["gate"], lag)
        if "lively" in k:
            if self.lively:
                self.lively.ratio = now["lively"]
            else:
                self.lively = Lively(now["lively"])
        if "loudness" in k or "usual" in k:
            self.loudness = Loudness(now["loudness"], lag, now["usual"]) if now["loudness"] else None
        if "taps" in k:
            self.taps = Taps(lag, now["taps"]) if now["taps"] is not None else None


def convert_file(engine, x, sound=None, key=None):
    """Convert a whole recording exactly as the live voice would, without its delay."""
    st = Stream(engine)
    st.set(loudness=0, key=key, **({"sound": sound} if sound else {}))
    if sound is None:
        st.quiet = st.smooth = st.denoise = st.limiter = None
    B, lag = engine.block, engine.t.lag_ms * 48
    y = np.concatenate([x, np.zeros(lag + B - (len(x) + lag) % B, "f")])
    return np.concatenate([engine.process(st, y[i:i + B]) for i in range(0, len(y), B)])[lag:lag + len(x)]
