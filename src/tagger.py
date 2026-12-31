"""What g2p.py needs without spaCy: word lists that stay on disk, a splitter and a small part-of-speech tagger (one matrix, learnt from spaCy's answers)."""
import json, mmap, os, re, zlib, numpy as np
D = os.environ.get("G2P_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "words")); BITS = 16
class Table:
    """key -> pronunciation, found by halving in a sorted file."""
    def __init__(self, first): self.f = first; f = open(D + "/us.txt", "rb"); self.b = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ); self.at = np.memmap(D + "/us.at", "<u4", "r"); self.seen = {}
    def get(self, k, other=None):
        if k in self.seen: v = self.seen[k]
        else:
            q = (self.f + k).encode(); lo, hi = 0, len(self.at) - 1; v = None
            while lo < hi:
                m = (lo + hi) // 2; a = int(self.at[m]); t = self.b.find(b"\t", a); w = self.b[a:t]
                if w == q: v = self.b[t + 1:int(self.at[m + 1]) - 1].decode(); v = json.loads(v) if v[0] == "{" else v; break
                if w < q: lo = m + 1
                else: hi = m
            if len(self.seen) > 4000: self.seen.clear()
            self.seen[k] = v
        return other if v is None else v
    def __contains__(self, k): return self.get(k) is not None
    def __getitem__(self, k): return self.get(k)
KEEP = {"mr.", "mrs.", "ms.", "dr.", "st.", "vs.", "a.m.", "p.m.", "u.s.", "e.g.", "i.e.", "etc.", "jr.", "sr.", "no.", "co.", "ph.d.", "u.k.", "d.c."}
HEAD = re.compile(r"^(\.{2,}|…+|[\"“”'‘’(\[{<*~$£€#—–-](?=.))"); TAIL = re.compile(r"(\.{2,}|…+|[\"“”)\]}>*~,.!?;:%—–-]|['‘’](?!\w))$"); IN = re.compile(r"(\.{2,}|…+|—|–|(?<=[^\W\d_])-(?=[^\W\d_])|(?<=[^\W\d_])[/,;:!?](?=[^\W\d_])|(?<=\w)[\"“”()](?=\w))"); CUT = re.compile(r"(?i)^(.+?)(n['’]t|['’](?:s|m|re|ve|ll|d))$")
TWO = {"cannot": 3, "gonna": 3, "gotta": 3, "wanna": 3, "lemme": 3, "gimme": 3}
def split(text):
    out = []
    for m in re.finditer(r"\S+", text):
        w = m.group(0); a, z = [], []
        while len(w) > 1 and (h := HEAD.match(w)) and not re.match(r"['’](?:em|cause|til|bout|s|m|re|ve|ll|d)\b", w, re.I): a.append(h.group(1)); w = w[h.end():]
        while len(w) > 1 and w.lower() not in KEEP and not re.fullmatch(r"(?:[A-Za-z]\.){2,}", w) and (h := TAIL.search(w)): z.append(h.group(1)); w = w[:h.start()]
        mid = []
        for p in IN.split(w):
            if not p: continue
            c = CUT.match(p)
            if c: mid += [c.group(1), c.group(2)]
            elif p.lower() in TWO: k = TWO[p.lower()]; mid += [p[:k], p[k:]]
            else: mid.append(p)
        t = a + mid + z[::-1]; out += [[x, ""] for x in t]; out[-1][1] = " "
    if out and not text[-1:].isspace(): out[-1][1] = ""
    return out
def shape(w): return "0" if w.isdigit() else "A" if w.isupper() else "Aa" if w[:1].isupper() else "a" if w.isalpha() else "?"
def looks(W, L, i, p, pp):
    w = W[i]; l = L[i]; b = L[i - 1] if i else "^"; n = L[i + 1] if i + 1 < len(W) else "$"; q = L[i + 2] if i + 2 < len(W) else "$"; bb = L[i - 2] if i > 1 else "^"
    return [zlib.crc32(f.encode()) & (1 << BITS) - 1 for f in ("b", "w" + w, "l" + l, "3" + l[-3:], "2" + l[-2:], "1" + l[:2], "s" + shape(w) + "01"[b in "^.!?"], "p" + p, "q" + pp + p, "r" + p + "|" + l, "B" + b, "N" + n, "n" + n[-3:], "M" + b + "|" + l, "O" + l + "|" + n, "Q" + q, "C" + bb, "R" + p + "|" + n, "T" + n + "|" + q)]
class Tagger:
    def __init__(self): self.w = np.load(D + "/tags.npy", mmap_mode="r"); self.names = json.load(open(D + "/tags.json"))
    def __call__(self, W):
        L = [w.lower().replace("’", "'") for w in W]; out = []; p = pp = "^"
        for i in range(len(W)): t = self.names[int(self.w[looks(W, L, i, p, pp)].sum(0, dtype=np.int32).argmax())]; out.append(t); pp, p = p, t
        return out
TAG = None
def read(text):
    global TAG; TAG = TAG or Tagger(); s = split(text); return [(w, t, sp) for (w, sp), t in zip(s, TAG([w for w, _ in s]))]
