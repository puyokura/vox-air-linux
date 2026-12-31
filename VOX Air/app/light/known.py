"""Names everyone knows (works, products, shops, places) and how English writes them, found in a sentence. Own list plus titles from JMnedict (CC BY-SA 4.0)."""
import json, os, re
D = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "known.json"), encoding="utf-8")); FIRST = {}
for k in D: FIRST.setdefault(k[:2], set()).add(len(k))
kind = lambda c: "k" if "ァ" <= c <= "ヶ" or c == "ー" else "c" if "一" <= c <= "鿿" or c == "々" else c if c in "・" else ""
def find(t):
    """[(as written, in English)], longest first at each place; never a piece of a longer word."""
    out = []; i = 0
    while i < len(t) - 1:
        for n in sorted(FIRST.get(t[i:i + 2], ()), reverse=True):
            s = t[i:i + n]
            if len(s) < n or s not in D: continue
            if i and kind(s[0]) and kind(t[i - 1]) == kind(s[0]) or i + n < len(t) and kind(s[-1]) and kind(t[i + n]) == kind(s[-1]): continue
            if (s, D[s]) not in out: out.append((s, D[s]))
            i += n - 1; break
        i += 1
    return out
if __name__ == "__main__":
    import sys, unicodedata; H0 = os.path.dirname(os.path.abspath(__file__))
    G = {l.split('\t')[0][1:].lower() for l in open(H0 + '/words/us.txt', encoding='utf-8') if l[0] == 'g' and l[1:2].islower()}; A = json.load(open(sys.argv[1], encoding="utf-8")); H = os.path.dirname(os.path.abspath(__file__)); K = {}
    for s, (e, k) in A.items():
        if k in ("work", "product", "serv", "company", "char", "group", "fict") and (len(s) > 3 or re.search("[ァ-ヶ]", s) and len(s) > 3) and not re.fullmatch("[ぁ-ゖー]+", s) and len(e) > 1 and e.lower() not in G and s not in ('コロコロ', 'プチプチ', 'テレキャスター', 'フォトショップ', 'オールスター'): K[s] = "".join(c for c in unicodedata.normalize("NFD", e) if c == "é" or not unicodedata.combining(c)) if "Pok" not in e else e
    for x in re.split(r"[|\n]", open(H + "/names_own.txt", encoding="utf-8").read()):
        if x.strip(): a, b = x.split(" ", 1); K[a] = b
    json.dump(K, open(H + "/known.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True); print(len(K)); import random; random.seed(3); print(random.sample(sorted(K.items()), 70))
