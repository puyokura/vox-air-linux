"""Widen the speaker's pitch movement around their own running average. No delay, no extra model.

Linux PyTorch fallback adapted from VOX Air's MIT-licensed upstream implementation
(https://github.com/heynegix/vox-air).
"""
import torch


class Lively:
    """Per-connection state. ratio 1 = unchanged; 1.3 = movements 30 % larger."""

    LIMIT = 16.0  # semitones: tracking errors and shouts are not pushed further than this
    MEMORY = 1500  # voiced frames (15 s)

    def __init__(self, ratio, center_hz=195.0, trust=100):
        self.ratio = ratio
        self.center, self.seen = 12 * torch.log2(torch.tensor(center_hz)).item(), trust

    def process(self, f0, new):
        """f0: Hz per 10 ms, 0 = unvoiced, already transposed; the last `new` frames are new."""
        f0 = torch.as_tensor(f0, dtype=torch.float32)
        voiced = f0 > 0
        st = 12 * torch.log2(f0.clamp_min(1))
        v, s = voiced.flatten()[-new:], st.flatten()[-new:]
        n = v.sum()
        n, mean = (float(q) for q in torch.stack([n.float(), (s * v).sum() / n.clamp_min(1)]).cpu())
        if n:
            self.center += (mean - self.center) * n / (self.seen + n)
            self.seen = min(self.MEMORY, self.seen + n)
        if self.ratio == 1:
            return f0
        d = st - self.center
        out = self.center + self.LIMIT * torch.tanh(self.ratio * d / self.LIMIT)
        return torch.where(voiced, torch.exp2(out / 12), f0)
