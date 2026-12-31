"""Pull content features towards the ones heard in the chosen voice, without a GPU: candidates come from the main directions (a few MB), their true distances from the full vectors, kept in half precision."""
import numpy as np

native = None  # lib.Part with fx_index, where the processor can


class VoiceIndex:
    def __init__(self, file, first=64, size=128):
        x = np.load(file).astype("f")
        self.x, self.mean, self.first = x.astype(np.float16), x.mean(0), min(first, len(x))
        c = x - self.mean
        self.p = np.linalg.eigh(c.T @ c)[1][:, -size:].astype("f")
        self.z = np.ascontiguousarray(c @ self.p)
        self.norm = np.square(self.z).sum(1)

    def likely(self, q):
        """Numbers of the vectors most likely to be the nearest ones of each row of q."""
        return np.argpartition(self.norm - 2 * (((q - self.mean) @ self.p) @ self.z.T), self.first - 1, axis=1)[:, :self.first]

    def near(self, q, known=None):
        """The full vectors nearest to each row of q, their numbers and squared distances. known: likely ones of the first rows, from the last block."""
        near = self.likely(q) if known is None or not len(known) else np.concatenate([known, self.likely(q[len(known):])])
        v = self.x[near].astype("f")
        d = v - q[:, None]
        return v, near, np.einsum("ijk,ijk->ij", d, d)

    def search(self, q, k=8):
        """Squared distances and numbers of the k nearest vectors."""
        _, near, d = self.near(q)
        o = np.argsort(d, axis=1, kind="stable")[:, :k]
        return np.take_along_axis(d, o, 1), np.take_along_axis(near, o, 1)

    def blend(self, f, k=8, known=None):
        """f: frames x 768. Returns the weighted mean of the eight nearest vectors, and the likely ones of each frame."""
        if native is not None:
            n = 0 if known is None else len(known)
            near = np.empty((len(f), self.first), np.int32)
            near[:n] = known if n else 0
            f, out = np.ascontiguousarray(f, np.float32), np.empty((len(f), 768), "f")
            native("fx_index", f, np.ascontiguousarray((f - self.mean) @ self.p), len(f), self.z, self.norm, len(self.x), self.z.shape[1], self.x.view(np.uint16), near, self.first, n, k, out)
            return out, near
        v, near, d = self.near(f, known)
        w = 1 / np.maximum(d, 1e-9) ** 2
        if k < d.shape[1]:
            w[d > np.partition(d, k - 1, axis=1)[:, k - 1:k]] = 0
        w /= w.sum(1, keepdims=True)
        return np.einsum("ij,ijk->ik", w, v), near
