"""Pronunciation of words the lists do not know: two known words in one, Japanese names in roman letters, then plain spelling rules."""
import re, unicodedata
V = dict(a="ɑ", i="i", u="u", e="ɛ", o="O", ai="I", ei="A", ou="O", oo="O", uu="u", ii="i", ee="A", aa="ɑ", oi="Y", ao="W", au="W")
C = {"sh": "ʃ", "ch": "ʧ", "tch": "ʧ", "ts": "ts", "j": "ʤ", "y": "j", "r": "ɹ", "g": "ɡ", "f": "f", "": ""}; C.update({c: c for c in "kstnhmwbpdzv"}); C.update({c + "y": (c if c not in "gr" else dict(g="ɡ", r="ɹ")[c]) + "j" for c in "knhmrgbp"})
SOUND = re.compile(r"(tch|sh|ch|ts|[knhmrgbp]y|[kgstnhmyrwbpdzjfv]|)(ai|ei|ou|oo|uu|ii|ee|aa|oi|[aiueo])|(n)(?![aiueoy])|([kstpgdbz])(?=\4|[cst])")
def romaji(w):
    """Phonemes if the word reads as Japanese from end to end, else None."""
    w = "".join(c for c in unicodedata.normalize("NFD", w.lower().replace("ō", "ou").replace("ū", "uu")) if c.isalpha()); at = 0; S = []
    w = w.replace("cch", "tch"); w = w.replace("oh", "ou") if re.search(r"oh(?![aiueo])", w) else w
    while at < len(w):
        m = SOUND.match(w, at)
        if not m or m.end() == at: return None
        at = m.end()
        if m[2]: S.append([C.get(m[1]), V[m[2]], ""])
        elif not S: return None
        elif m[3]: S[-1][2] = "n"
        if S[-1][0] is None: return None
    if not S: return None
    if S[-1][1] == "ɛ" and not S[-1][2]: S[-1][1] = "A"
    n = len(S); main = 0 if n < 3 else n - 2; side = main - 2 if main >= 2 else None
    return "".join(c + ("ˈ" if i == main else "ˌ" if i == side else "") + v + e for i, (c, v, e) in enumerate(S))
RULES = [(r"tion", "ʃən"), (r"ough", "O"), (r"igh", "I"), (r"eigh", "A"), (r"tch", "ʧ"), (r"sch", "sk"), (r"ck", "k"), (r"ch", "ʧ"), (r"sh", "ʃ"), (r"th", "θ"), (r"ph", "f"), (r"wh", "w"), (r"qu", "kw"), (r"ng(?![aeiou])", "ŋ"), (r"dge", "ʤ"), (r"([bdfglmnprstz])\1", None), (r"oo", "u"), (r"ee|ea|ie(?=[^s])", "i"), (r"ai|ay|ei|ey(?=.)", "A"), (r"ey$|y$", "i"), (r"oa|ow$|oe", "O"), (r"ou|ow", "W"), (r"oi|oy", "Y"), (r"au|aw", "ɔ"), (r"er|ir|ur", "ɜɹ"), (r"ar", "ɑɹ"), (r"or", "ɔɹ"), (r"a(?=[^aeiouy]e$)", "A"), (r"i(?=[^aeiouy]e$)", "I"), (r"o(?=[^aeiouy]e$)", "O"), (r"u(?=[^aeiouy]e$)", "u"), (r"(?<=[^aeiou])e$", ""), (r"c(?=[eiy])", "s"), (r"g(?=[ei])", "ʤ"), (r"a$", "ə"), (r"o$", "O"), (r"a", "æ"), (r"e", "ɛ"), (r"i", "ɪ"), (r"o", "ɑ"), (r"u", "ʌ"), (r"y(?=[aeiou])", "j"), (r"y", "ɪ"), (r"x", "ks"), (r"c|q", "k"), (r"g", "ɡ"), (r"j", "ʤ"), (r"r", "ɹ"), (r"[bdfhklmnpstvwz]", "=")]
RULES = [(re.compile(a), b) for a, b in RULES]; ONE = {"g": "ɡ", "r": "ɹ"}
def rules(w):
    w = w.lower(); at = 0; out = []
    while at < len(w):
        for r, p in RULES:
            m = r.match(w, at)
            if m and m.end() > at: out.append(m[0] if p == "=" else ONE.get(m[1], m[1]) if p is None else p); at = m.end(); break
        else: at += 1
    ps = "".join(out); m = re.search("[AIOWYiuæɑəɛɜɪʊʌɔ]", ps); return ps[:m.start()] + "ˈ" + ps[m.start():] if m else ps
class Fallback:
    def __init__(self, lexicon): self.x = lexicon; self.given = {}  # word in small letters -> phonemes, for names the user wrote a reading for
    def known(self, w):
        if len(w) < 3: return None
        for d in (self.x.golds, self.x.silvers):
            p = d.get(w)
            if p: return p["DEFAULT"] if isinstance(p, dict) else p
    def word(self, w):
        w0 = w; tail = ""; g = self.given.get(w.lower())
        if g: return g
        if re.search("['’]s$", w): w = w[:-2]; tail = "z"; g = self.given.get(w.lower())
        if not w.isupper() and re.search("[a-z][A-Z]|[A-Z]{2}[a-z]", w): parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", w); p = "".join(self.word(x) or "" for x in parts) if len(parts) > 1 else None
        else: p = None
        l = w.lower(); p = g or p or (w.isupper() and len(w) < 5 and self.x.get_NNP(w)[0]) or romaji(l)
        if not p:
            best = max((k for k in range(3, len(l) - 2) if self.known(l[:k]) and self.known(l[k:])), key=lambda k: min(k, len(l) - k), default=0)
            p = self.known(l[:best]) + self.known(l[best:]).replace("ˈ", "ˌ") if best else rules(re.sub("[^a-z]", "", "".join(c for c in unicodedata.normalize("NFD", l) if not unicodedata.combining(c))))
        return p + tail if p else None
    def __call__(self, tk): return self.word(tk.text) or "", 1
if __name__ == "__main__":
    import g2p; g = g2p.G2P()
    for t in ("Yuina and Kohei went to Akihabara.", "Inmulion surpasses your imagination!", "I love Splatoon and Momotetsu.", "The chatbox in Shibuya's world is Razona Robo.", "Kyohei, Ryusei, Shun, Kaede, Sakura, Jun'ichi, Hacchi.", "VRChat with Tatsuki at Famichiki"): print(t, "|", g(t)[0])
