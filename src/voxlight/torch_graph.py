"""CUDA graphs with one shared memory pool.

Linux PyTorch fallback adapted from VOX Air's MIT-licensed upstream implementation
(https://github.com/heynegix/vox-air).

A captured network replays without Python overhead. The networks run one after another and every output is
cloned at once, so their scratch memory can overlap: that alone saves several hundred MB.
"""
import torch


class Graphs:
    def __init__(self, enabled):
        self.enabled, self.pool, self.calls, self.failed = enabled, None, {}, set()

    def run(self, owner, name, function, *inputs):
        if not self.enabled:
            return function(*inputs)
        key = (id(owner), name, *((tuple(x.shape), x.dtype) for x in inputs))
        if key in self.failed:
            return function(*inputs)
        call = self.calls.get(key)
        if call is None:
            try:
                call = self.calls[key] = self._capture(function, inputs)
            except RuntimeError:
                self.failed.add(key)
                return function(*inputs)
        graph, static, output = call
        for s, x in zip(static, inputs):
            s.copy_(x, non_blocking=True)
        graph.replay()
        return output.clone()

    def _capture(self, function, inputs):
        static = tuple(torch.empty_like(x) for x in inputs)
        for s, x in zip(static, inputs):
            s.copy_(x)
        with torch.no_grad():
            for _ in range(2):
                function(*static)
        torch.cuda.synchronize()
        torch.cuda.empty_cache()
        graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(graph, pool=self.pool), torch.no_grad():
            output = function(*static)
        self.pool = self.pool or graph.pool()
        return graph, static, output

    def forget(self, owner):
        for key in [k for k in self.calls if k[0] == id(owner)]:
            del self.calls[key]
        self.failed = {k for k in self.failed if k[0] != id(owner)}
