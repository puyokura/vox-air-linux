"""Pull content features towards the ones heard in the chosen voice.

Linux PyTorch fallback adapted from VOX Air's MIT-licensed upstream implementation
(https://github.com/heynegix/vox-air).

The GPU holds the vectors as 8-bit integers (15 MB for 20,000 vectors) and only proposes the nearest few.
Their true distances are then measured from the original vectors in system memory, so nothing is lost.
"""
import numpy as np
import torch


class VoiceIndex:
    def __init__(self, vectors, device, first=32, chunk=8192):
        x = np.ascontiguousarray(vectors, dtype=np.float32)
        self.x, self.first, self.chunk, self.device = x, min(first, len(x)), chunk, device
        self.dtype = torch.float16 if device.type == "cuda" else torch.float32
        self.small = torch.tensor([1 / 128], dtype=self.dtype, device=device)
        self.mean = x.mean(0)
        c = x - self.mean
        s = np.abs(c).max(1, keepdims=True) / 127 + 1e-12
        self.q8 = torch.from_numpy(np.round(c / s).astype(np.int8)).to(device)
        self.scale = torch.from_numpy(s[:, 0]).to(device)
        self.norm = torch.from_numpy(np.square(c).sum(1)).to(device)

    def _near(self, z):
        # Integers up to 127 times features would overflow half precision, so divide first.
        dot = torch.cat([((self.q8[i:i + self.chunk] * self.small) @ z).float() for i in range(0, len(self.x), self.chunk)]) * 128
        return torch.topk(self.norm[:, None] - 2 * dot * self.scale[:, None], self.first, dim=0, largest=False, sorted=False)[1].T

    @torch.no_grad()
    def search(self, q, k=8, graphs=None):
        """Squared distances and numbers of the k nearest vectors."""
        z = torch.from_numpy(q - self.mean).to(self.device, self.dtype).T
        near = (graphs.run(self, "near", self._near, z) if graphs else self._near(z)).cpu().numpy()
        d = np.square(self.x[near] - q[:, None]).sum(2)
        o = np.argsort(d, axis=1, kind="stable")[:, :k]
        return np.take_along_axis(d, o, 1), np.take_along_axis(near, o, 1)

    def blend(self, f, graphs=None):
        """f: frames x 768. Returns the weighted mean of the eight nearest vectors."""
        d, i = self.search(f.float().cpu().numpy(), graphs=graphs)
        w = 1 / np.maximum(d, 1e-9) ** 2
        w /= w.sum(1, keepdims=True)
        return torch.from_numpy((self.x[i] * w[..., None]).sum(1).astype("f")).to(f.device)
