"""Linux fallback for the voice conversion: the same live conversion using PyTorch instead of the
Windows native libraries.

The method and the RVC network code come from VOX Air's MIT-licensed implementation
(https://github.com/heynegix/vox-air), with the networks kept under the RVC MIT license (see
THIRD_PARTY.md and `voxlight/torch_nets/LICENSE.RVC`). This file is self-contained inside `src/`:
it reads `app/models/ears.safetensors`, `app/models/pitch.safetensors` and each voice's `model.safetensors`
and `index.npy`, and requires no sibling tool directory.
"""
import json
import math
import os
import threading
import time
import warnings
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from .convert import SR, HOP, SOUNDS, TIMINGS
from .fx.denoise import ModelDenoiser, NoiseGate, OutputGate, noise_print
from .fx.limiter import LookaheadLimiter
from .fx.lively import Lively
from .fx.loudness import Loudness
from .fx.quiet import QuietInput
from .fx.smooth import PitchSmoother
from .fx.taps import Taps
from .index_torch import VoiceIndex
from .torch_graph import Graphs
from .torch_nets.rmvpe import E2E
from .torch_nets.synthesizer import Synthesizer

SYNTH = dict(
    spec_channels=1025, segment_size=36, inter_channels=192, hidden_channels=192,
    filter_channels=768, n_heads=2, n_layers=6, kernel_size=3, p_dropout=0, resblock="1",
    resblock_kernel_sizes=[3, 7, 11], resblock_dilation_sizes=[[1, 3, 5]] * 3,
    upsample_rates=[12, 10, 2, 2], upsample_initial_channel=512,
    upsample_kernel_sizes=[24, 20, 4, 4], spk_embed_dim=109, gin_channels=256, sr=48000,
)

# The configuration of the HuBERT checkpoint shipped with VOX Air 0.2. It is embedded so the
# bundled `ears.safetensors` can be loaded without a separate config file or network access.
HUBERT_CONFIG = {
    "activation_dropout": 0.0,
    "apply_spec_augment": True,
    "architectures": ["HubertModelWithFinalProj"],
    "attention_dropout": 0.1,
    "bos_token_id": 1,
    "classifier_proj_size": 256,
    "conv_bias": False,
    "conv_dim": [512, 512, 512, 512, 512, 512, 512],
    "conv_kernel": [10, 3, 3, 3, 3, 2, 2],
    "conv_pos_batch_norm": False,
    "conv_stride": [5, 2, 2, 2, 2, 2, 2],
    "ctc_loss_reduction": "sum",
    "ctc_zero_infinity": False,
    "do_stable_layer_norm": False,
    "eos_token_id": 2,
    "feat_extract_activation": "gelu",
    "feat_extract_norm": "group",
    "feat_proj_dropout": 0.1,
    "feat_proj_layer_norm": True,
    "final_dropout": 0.1,
    "hidden_act": "gelu",
    "hidden_dropout": 0.1,
    "hidden_size": 768,
    "initializer_range": 0.02,
    "intermediate_size": 3072,
    "layer_norm_eps": 1e-05,
    "layerdrop": 0.05,
    "mask_feature_length": 10,
    "mask_feature_min_masks": 0,
    "mask_feature_prob": 0.0,
    "mask_time_length": 10,
    "mask_time_min_masks": 2,
    "mask_time_prob": 0.8,
    "model_type": "hubert",
    "num_attention_heads": 12,
    "num_conv_pos_embedding_groups": 16,
    "num_conv_pos_embeddings": 128,
    "num_feat_extract_layers": 7,
    "num_hidden_layers": 12,
    "pad_token_id": 0,
    "use_weighted_layer_sum": False,
    "vocab_size": 32,
}


def _log(message):
    print(f"[VOX Air] {message}", flush=True)


def half_precision(device):
    """Older GPUs are slow or give broken sound in half precision."""
    if device.type != "cuda":
        return False
    major, _ = torch.cuda.get_device_capability(device)
    return major >= 7 and "GTX 16" not in torch.cuda.get_device_name(device)


def coarse(f0):
    """Pitch in Hz to the 1..255 scale of the model."""
    lo, hi = 1127 * math.log(1 + 50 / 700), 1127 * math.log(1 + 1100 / 700)
    m = 1127 * torch.log(1 + f0 / 700)
    m = torch.where(m > 0, (m - lo) * 254 / (hi - lo) + 1, m)
    return torch.round(m.clamp(1, 255)).long()


def fill(f0):
    """Draw a line through the gaps, as the model was trained."""
    on = f0 > 0
    if not on.any():
        return f0
    k = np.arange(len(f0))
    return np.interp(k, k[on], f0[on])


def fill_torch(f0):
    """fill() on a tensor, without copying the pitch through the CPU."""
    n = f0.numel()
    if n == 0:
        return f0
    idx = torch.arange(n, device=f0.device)
    on = f0 > 0
    prev = torch.where(on, idx, torch.full_like(idx, -1)).cummax(0).values
    nxt = torch.where(on, idx, torch.full_like(idx, n)).flip(0).cummin(0).values.flip(0)
    p, q = prev.clamp_min(0), nxt.clamp_max(n - 1)
    fp, fn = f0[p], f0[q]
    w = (idx.to(f0.dtype) - prev.to(f0.dtype)) / (nxt - prev).clamp_min(1).to(f0.dtype)
    val = fp + (fn - fp) * torch.where(prev < 0, torch.zeros_like(w), w)
    val = torch.where(prev < 0, fn, val)
    val = torch.where(nxt >= n, fp, val)
    return val


class Hubert:
    """Content features from the bundled `ears.safetensors` checkpoint."""

    def __init__(self, device, half, file):
        import transformers
        transformers.logging.set_verbosity_error()
        config = transformers.HubertConfig(**HUBERT_CONFIG)
        from safetensors.torch import load_file
        from transformers import HubertModel
        state = load_file(str(file))
        # Older checkpoints name the two halves of the weight norm differently.
        state = {
            k.replace("parametrizations.weight.original0", "weight_g")
             .replace("parametrizations.weight.original1", "weight_v"): v
            for k, v in state.items()
        }
        try:
            with torch.device("meta"):
                m = HubertModel(config)
            names = set(m.state_dict())
            if any("parametrizations" in n for n in names):
                state = {
                    k.replace("weight_g", "parametrizations.weight.original0")
                     .replace("weight_v", "parametrizations.weight.original1")
                    if "pos_conv" in k else k: v
                    for k, v in state.items()
                }
            lost = m.load_state_dict(state, strict=False, assign=True).missing_keys
            if any(p.is_meta for p in m.parameters()) or any(b.is_meta for b in m.buffers()):
                raise RuntimeError("meta tensors left after loading")
        except Exception:
            m = HubertModel(config)
            if any("parametrizations" in n for n in m.state_dict()):
                state = {
                    k.replace("weight_g", "parametrizations.weight.original0")
                     .replace("weight_v", "parametrizations.weight.original1")
                    if "pos_conv" in k else k: v
                    for k, v in state.items()
                }
            lost = m.load_state_dict(state, strict=False).missing_keys
        if [k for k in lost if k != "masked_spec_embed"]:
            raise RuntimeError(f"HuBERT file does not match: {lost[:3]}")
        m = m.eval().requires_grad_(False)
        m = m.half() if half else m.float()
        self.m, self.half, self.edge = m.to(device), half, True

    def __call__(self, x):
        if self.edge:  # one feature for every 20 ms, up to the newest sample
            x = F.pad(x, (0, 80))
        return self.m(input_values=x, return_dict=True).last_hidden_state


class Pitch:
    """RMVPE pitch tracker from the bundled `pitch.safetensors` checkpoint."""

    def __init__(self, device, half, file):
        from safetensors.torch import load_file
        m = E2E(4, 1, (2, 2))
        m.load_state_dict(load_file(str(file)))
        m = join_norms(m.eval().requires_grad_(False))
        m = m.half() if half else m.float()
        self.m, self.half, self.device = m.to(device), half, device
        self.stream = torch.cuda.Stream(device) if device.type == "cuda" else None
        self.graphs = None
        self.window = torch.hann_window(1024, device=device)
        self.bank = torch.from_numpy(_mel_bank()).float().to(device)
        self.cents = np.pad(20 * np.arange(360) + 1997.3794084376191, (4, 4))
        self.cents_t = torch.from_numpy(self.cents.astype(np.float64)).to(device)

    def _mel(self, x):
        s = torch.stft(
            x, 1024, 160, 1024, self.window, center=True, return_complex=True
        ).abs()
        m = torch.log(torch.clamp(self.bank @ s, min=1e-5))
        return m.half() if self.half else m

    def _net(self, x):
        mel = self._mel(x)
        n = mel.shape[-1]
        return self.m(F.pad(mel, (0, -n % 32)))[0, :n].float()

    def begin(self, x, graphs):
        """Start on the GPU next to whatever else runs there; returns a function that waits for the result."""
        if not graphs.enabled:
            return lambda: self(x, graphs)
        if self.graphs is None:
            self.graphs = Graphs(True)  # own memory, because it runs at the same time as the others
        self.stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(self.stream), torch.no_grad():
            y = self.graphs.run(self.m, "pitch", self._net, x.float()[None])

        def finish():
            with torch.cuda.stream(self.stream):
                hz = self._hz_torch(y)
            torch.cuda.current_stream().wait_stream(self.stream)
            return hz
        return finish

    def __call__(self, x, graphs):
        """x: 16 kHz samples. Returns Hz per 10 ms, 0 where there is no pitch."""
        with torch.no_grad():
            return self._hz_torch(graphs.run(self.m, "pitch", self._net, x.float()[None]))

    def _hz_torch(self, y, threshold=.03):
        c = y.argmax(1)
        idx = c[:, None] + torch.arange(9, device=y.device)
        near = F.pad(y, (4, 4)).gather(1, idx).double()
        cents = (near * self.cents_t[idx]).sum(1) / near.sum(1).clamp_min(1e-9)
        return torch.where(
            y.max(1).values > threshold, 10.0 * torch.exp2(cents / 1200.0), torch.zeros_like(cents)
        )


def join_norms(m):
    """Merge every batch norm into the convolution before it: the same result from fewer steps."""
    from torch.nn.utils.fusion import fuse_conv_bn_eval
    for q in m.modules():
        if isinstance(q, torch.nn.Sequential):
            for i in range(len(q) - 1):
                if isinstance(q[i + 1], torch.nn.BatchNorm2d):
                    q[i] = fuse_conv_bn_eval(q[i], q[i + 1], isinstance(q[i], torch.nn.ConvTranspose2d))
                    q[i + 1] = torch.nn.Identity()
    return m


def _mel_bank():
    """librosa.filters.mel(sr=16000, n_fft=1024, n_mels=128, fmin=30, fmax=8000, htk=True)
    in 30 lines of numpy, so start-up does not import and run librosa for a constant matrix."""
    sr, n_fft, n_mels, fmin, fmax = 16000.0, 1024, 128, 30.0, 8000.0
    fftfreqs = np.fft.rfftfreq(n=n_fft, d=1.0 / sr)
    min_mel = 2595.0 * np.log10(1.0 + fmin / 700.0)
    max_mel = 2595.0 * np.log10(1.0 + fmax / 700.0)
    mel_f = 700.0 * (10.0 ** (np.linspace(min_mel, max_mel, n_mels + 2) / 2595.0) - 1.0)
    fdiff = np.diff(mel_f)
    ramps = np.subtract.outer(mel_f, fftfreqs)
    weights = np.zeros((n_mels, 1 + n_fft // 2), dtype=np.float32)
    for i in range(n_mels):
        lower = -ramps[i] / fdiff[i]
        upper = ramps[i + 2] / fdiff[i + 1]
        weights[i] = np.maximum(0, np.minimum(lower, upper))
    enorm = 2.0 / (mel_f[2:n_mels + 2] - mel_f[:n_mels])
    weights *= enorm[:, np.newaxis]
    return weights


class _Resample:
    """48 to 16 kHz."""

    def __init__(self, device):
        import torchaudio.transforms as T
        self.r = T.Resample(SR, 16000, dtype=torch.float32).to(device)

    def __call__(self, x):
        return self.r(x)


class Shared:
    """Networks that every voice uses."""

    def __init__(self, device=None, graphs=True, ears=None, pitch=None):
        requested = (device or os.environ.get("VOX_DEVICE") or "auto").strip().lower()
        cuda = False
        if requested not in ("cpu", "false", "0", "no"):
            try:
                cuda = torch.cuda.is_available()
            except Exception as e:
                _log(f"CUDA check failed ({type(e).__name__}: {e}); using CPU.")
                cuda = False
            if requested.startswith("cuda") and not cuda:
                _log("CUDA was requested but is unavailable; falling back to CPU.")
        started = time.perf_counter()
        if cuda:
            try:
                torch.cuda.init()
                torch.cuda.get_device_name(0)
            except Exception as e:
                _log(f"CUDA could not be initialised ({type(e).__name__}: {e}); falling back to CPU.")
                cuda = False
        self.device = torch.device("cuda" if cuda else "cpu")
        self.half = half_precision(self.device)
        self.graphs = Graphs(bool(graphs) and self.device.type == "cuda")
        self.lock = threading.Lock()
        base = Path(__file__).resolve().parents[1] / "app" / "models"
        ears = Path(ears) if ears else base / "ears.safetensors"
        pitch = Path(pitch) if pitch else base / "pitch.safetensors"
        for f in (ears, pitch):
            if not f.is_file():
                raise FileNotFoundError(f"missing model file: {f}")
        if self.device.type == "cuda":
            name = torch.cuda.get_device_name(0)
            _log(f"voice conversion: PyTorch fallback on CUDA ({name}), "
                 f"{'float16' if self.half else 'float32'}, CUDA graphs={'on' if self.graphs.enabled else 'off'}.")
        else:
            _log(f"voice conversion: PyTorch fallback on CPU ({'cuda unavailable' if requested != 'cpu' else 'VOX_DEVICE=cpu'}), "
                 f"{'float16' if self.half else 'float32'}.")
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2, "load") as pool:
            fh = pool.submit(Hubert, self.device, self.half, ears)
            fp = pool.submit(Pitch, self.device, self.half, pitch)
            self.hubert = fh.result()
            self.pitch = fp.result()
        _log(f"loaded ears and pitch models in {time.perf_counter() - started:.1f}s.")
        self.down = _Resample(self.device)


def load_generator(file, device, half):
    from safetensors.torch import load_file
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*weight_norm.*", category=FutureWarning)
        state = {k: v.float() for k, v in load_file(str(file)).items()}
        try:
            with torch.device("meta"):
                g = Synthesizer(**SYNTH, is_half=False)
            del g.enc_q
            g.load_state_dict(state, assign=True)
            if any(p.is_meta for p in g.parameters()) or any(b.is_meta for b in g.buffers()):
                raise RuntimeError("meta tensors left after loading")
        except Exception:
            g = Synthesizer(**SYNTH, is_half=False)
            del g.enc_q
            g.load_state_dict(state)
    g.eval().requires_grad_(False).remove_weight_norm()
    return (g.half() if half else g).to(device)


class Voice:
    """One voice folder: voice.json, model.safetensors, index.npy."""

    def __init__(self, folder, shared, index_rate=.5):
        folder = Path(folder)
        self.info = json.loads((folder / "voice.json").read_text(encoding="utf-8"))
        started = time.perf_counter()
        self.g = load_generator(folder / "model.safetensors", shared.device, shared.half)
        self.index = VoiceIndex(np.load(folder / "index.npy"), shared.device)
        self.rate, self.hiss = index_rate, {}
        _log(f"loaded voice {self.info.get('name', folder.name)} in {time.perf_counter() - started:.1f}s.")


class Engine:
    """A voice with a timing. Its state per listener lives in Stream."""

    def __init__(self, shared, voice, timing):
        self.s, self.v, self.t = shared, voice, timing
        t, dev = timing, shared.device
        self.block = t.block * HOP
        self.total = t.context + t.fade + t.search + t.block           # frames the networks see
        self.head = t.context - t.ahead                                 # first frame that is spoken
        self.length = self.total - self.head if t.seamless else t.block + t.fade + t.search  # frames that are spoken
        self.fade = t.fade * HOP
        self.fade_in = torch.sin(.5 * np.pi * torch.linspace(0, 1, self.fade, device=dev)) ** 2
        self.energy = torch.ones(1, 1, self.fade, device=dev)
        self.warm = min(12, self.head)  # frames the generator speaks first and that are thrown away
        self.count = torch.tensor([self.total], device=dev)
        self.sid = torch.zeros(1, dtype=torch.long, device=dev)
        self.pin = self.pin_np = None
        if dev.type == "cuda":
            try:
                self.pin = torch.empty(self.block + 6 * HOP, dtype=torch.float32, pin_memory=True)
                self.pin_np = self.pin.numpy()
            except Exception:
                self.pin = self.pin_np = None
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
        s, g = self.s, self.v.g
        with torch.no_grad():
            pitch = s.pitch.begin(st.low[-self.pitch_len:], s.graphs)
            x = st.low.half() if s.half else st.low
            f = s.graphs.run(s.hubert.m, "features", s.hubert, x[None])
            f = torch.cat((f, f[:, -1:]), 1)
            a = (max(0, self.head - self.warm - 24) if self.t.seamless else self.head) // 2
            if self.v.rate:
                f[0, a:] = self.v.rate * self.v.index.blend(f[0, a:], s.graphs).to(f.dtype) + (1 - self.v.rate) * f[0, a:]
            f0 = fill_torch(pitch() * (2 ** (key / 12))).float()
            if st.lively is not None:
                f0 = st.lively.process(f0, self.t.block)
            st.f0 = torch.roll(st.f0, -self.t.block)
            st.f0[4 - len(f0):] = f0[3:-1]
            st.coarse = torch.roll(st.coarse, -self.t.block)
            st.coarse[4 - len(f0):] = coarse(f0[3:-1])
            n = self.total
            f = F.interpolate(f.transpose(1, 2), scale_factor=2).transpose(1, 2)[:, :n]
            p = st.f0[None, -n:]
            cp = st.coarse[None, -n:]
            if self.t.seamless:
                return self._go_on(st, f, p)
            args = (f, self.count, cp, p, self.sid)
            return s.graphs.run(g, ("speak", self.head, self.length), lambda *q: g.infer(*q, self.head, self.length, self.length)[0], *args)[0, 0].float()

    def _go_on(self, st, f, p):
        """Speak on from exactly where the last block stopped: same phase of the voice, same random numbers."""
        s, g, B, k = self.s, self.v.g, self.t.block, self.head - self.warm
        for q, step in ((st.dice, B), (st.hiss, B * HOP)):
            q.copy_(torch.roll(q, -step, -1))
            q[..., -step:].normal_()
        spoken = p[:, k:]
        args = (f, self.count, st.coarse[None, -self.total:], spoken, st.dice, st.phase, st.hiss)
        out = s.graphs.run(g, ("go on", k, self.total), lambda *q: g.go_on(*q, k), *args)[0, 0].float()
        st.phase = (st.phase + (spoken[:, :B].double() * HOP / SR).sum()) % 1
        return out[self.warm * HOP:]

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
            st.wave = torch.roll(st.wave, -B)
            if self.pin is not None:
                self.pin_np[:B] = y
                st.wave[-B:].copy_(self.pin[:B], non_blocking=True)
            else:
                st.wave[-B:] = torch.from_numpy(np.ascontiguousarray(y)).to(s.device)
            if quiet and quiet.redo is not None:  # a word began: restore its lead-in
                new += len(quiet.redo)
                if self.pin is not None:
                    s0 = B
                    s1 = s0 + len(quiet.redo)
                    self.pin_np[s0:s1] = quiet.redo
                    st.wave[-new:-B].copy_(self.pin[s0:s1], non_blocking=True)
                else:
                    st.wave[-new:-B] = torch.from_numpy(quiet.redo).to(s.device)
            st.low = torch.roll(st.low, -B // 3)
            st.low[-(new // 3 + 160):] = s.down(st.wave[-new - 2 * HOP:])[160:]
            out = self._speak(st, st.key)
            # SOLA: move the new block by up to 10 ms so that its waveform continues the old one.
            if self.t.search:
                c = out[None, None, :self.fade + self.t.search * HOP]
                near = F.conv1d(c, st.tail[None, None]) / torch.sqrt(F.conv1d(c ** 2, self.energy) + 1e-8)
                out = out[int(near[0, 0].argmax()):]
            out[:self.fade] = out[:self.fade] * self.fade_in + st.tail * (1 - self.fade_in)
            st.tail = out[B:B + self.fade].clone()
            both = out[:B + (1200 if self.short else 0)].cpu().numpy()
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
        dev = e.s.device
        self.wave = torch.zeros(e.total * HOP, device=dev)
        self.low = torch.zeros(e.total * 160, device=dev)
        self.tail = torch.zeros(e.fade, device=dev)
        self.f0 = torch.zeros(1024, device=dev)
        self.coarse = torch.ones(1024, dtype=torch.long, device=dev)
        if e.t.seamless:
            frames = e.total - e.head + e.warm
            self.dice = torch.randn(1, e.v.g.inter_channels, min(e.total, frames + 24), device=dev)
            self.hiss = torch.randn(1, frames * HOP, device=dev)
            self.phase = torch.zeros(1, dtype=torch.float64, device=dev)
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
