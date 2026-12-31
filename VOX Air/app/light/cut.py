"""Finished sentences inside a phrase that is still being spoken can be translated at once. The recogniser re-reads the whole
phrase every time and may write it a little differently, so what was already handed on is found again by its closest match."""
import re
END = re.compile(r"(?<=[。？！?!])|(?<=[.?!])(?=\s)"); bare = lambda t: re.sub(r"[\W_]", "", t)
def rest_after(done, text):
    """The part of `text` that follows `done`, cut at the closest punctuation."""
    a = bare(done)
    if not a: return text
    at = [i for i, c in enumerate(text) if bare(c)]; b = [text[i] for i in at]; d = list(range(len(b) + 1))
    for i, p in enumerate(a):
        q = d[:]; d[0] = i + 1
        for j, r in enumerate(b): d[j + 1] = min(q[j + 1] + 1, d[j] + 1, q[j] + (p != r))
    k = min(range(len(b) + 1), key=lambda j: (d[j], abs(j - len(a)))); cut = at[k] if k < len(b) else len(text)
    near = [m.end() for m in re.finditer(r"[。？！?!、.,]+", text) if len(bare(text[min(m.end(), cut):max(m.end(), cut)])) <= 2]
    cut = min(near, key=lambda e: abs(e - cut)) if near else cut
    return text[cut:].lstrip("。？！?!、., ")
class Cutter:
    """draft() and final() give the sentences to translate for good, and what is still open."""
    def __init__(self): self.n = None
    def _new(self, n): self.n, self.done, self.before = n, "", []
    def draft(self, n, text):
        if n != self.n: self._new(n)
        parts = [p for p in END.split(rest_after(self.done, text)) if bare(p)]; out = []
        # Final only if read the same way twice and speech has gone on well past it.
        while len(parts) > 1 and self.before and bare(parts[0]) == bare(self.before[0]) and len(bare("".join(parts[1:]))) >= 5 and len(bare(parts[0])) >= 4:
            out.append(parts.pop(0)); self.before.pop(0); self.done += out[-1]
        self.before = parts; return out, "".join(parts)
    def final(self, n, text):
        if n != self.n: self._new(n)
        t = rest_after(self.done, text); self._new(None); return t if bare(t) else ""
