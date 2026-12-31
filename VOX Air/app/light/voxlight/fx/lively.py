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
        self._center_hz = center_hz
        self._trust = trust
        self.center = self.seen = None

    def process(self, f0, new):
        """f0: Hz per 10 ms, 0 = unvoiced, already transposed; the last `new` frames are new."""
        f0 = torch.as_tensor(f0, dtype=torch.float32)
        if self.center is None or self.center.device != f0.device:
            self.center = torch.tensor(
                12 * torch.log2(torch.tensor(self._center_hz)).item(),
                dtype=torch.float64, device=f0.device,
            )
            self.seen = torch.tensor(float(self._trust), dtype=torch.float64, device=f0.device)
        voiced = f0 > 0
        st = 12 * torch.log2(f0.clamp_min(1))
        v, s = voiced.flatten()[-new:], st.flatten()[-new:]
        n32 = v.sum()
        n = n32.to(torch.float64)
        mean = ((s * v).sum() / n32.clamp_min(1)).to(torch.float64)
        has = n > 0
        self.center = torch.where(has, self.center + (mean - self.center) * n / (self.seen + n), self.center)
        self.seen = torch.where(has, torch.clamp(self.seen + n, max=self.MEMORY), self.seen)
        if self.ratio == 1:
            return f0
        center = self.center.to(torch.float32)
        d = st - center
        out = center + self.LIMIT * torch.tanh(self.ratio * d / self.LIMIT)
        return torch.where(voiced, torch.exp2(out / 12), f0)
