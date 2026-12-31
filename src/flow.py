"""Long talk comes in pieces, one per pause. Does a piece end the sentence, go on, or say nothing yet by itself?"""
import re
SAID = r"(けど|けども|けれど|けれども|から|ので|のに|ながら|とか|だし|たし|いし|るし|って|くて|んで|して|いて|きて|えて|べて|めて|れて|せて|てて|っていうか|んだが|ですが|ますが)$"  # a whole thought, and more to come
JOIN = re.compile(SAID); IF = re.compile(r"(たら|だら|れば|なら|ると|うと|くと|すと|つと|むと|ぶと|ないと)$")
WAIT = re.compile(r"(は|を|へ|に|が|と|の|も|や|で|まで|より|この|その|あの|どの|こう|そう|さ|ね|なんか|あと|もう|ただ|それで|だから|でも|そして|じゃあ|とき|時|ため|こと|前に|後に)$")
bare = lambda t: re.sub(r"[\W_]", "", t)
def state(ja, ends):
    """'done': a whole sentence; 'open': speak it, but as someone who goes on; 'hold': wait for the rest. ends(text): how much more likely a full stop is than a comma."""
    t = ja.strip(); b = re.sub(r"[\W_]+$", "", t)
    if re.search(r"[？?！!]$", t) or not b: return "done"
    if t.endswith("。") and not WAIT.search(b): return "done"  # the recogniser hears a falling voice and writes a full stop
    q = ends(b) - (2 if t.endswith("、") else 0)
    if b.endswith("だから") and len(b) <= 5: return "hold"
    if re.search(r"(は|を|へ|この|その|あの|どの)$", b): return "hold"
    if JOIN.search(b): return "open" if q < 4 or len(b) > 40 else "done"
    if IF.search(b) and q < 0: return "hold" if len(b) <= 15 else "open"  # "if you like" says nothing yet; a long condition does
    if IF.search(b) or WAIT.search(b): return "hold" if q < 0 else "done"
    return "done" if q > -.5 else "hold" if len(b) <= 12 else "open"
def opened(en, ja=""):
    """English that will go on: no full stop, no loose 'but' at the end, and no made-up consequence of a reason that ends in 'because' in Japanese."""
    t = re.sub(r"[\s.…,;:!-]+$", "", en); t = re.sub(r"(?i)[,.]?\s+(but|and|so|though|because|or)$", "", t); b = re.sub(r"[\W_]+$", "", ja)
    cut = re.match(r"(.{12,}?), so [^,]*$", t) if re.search(r"(から|ので|し)$", b) else re.match(r"(.{12,}?), (?:but|though) [^,]*$", t) if re.search(r"(けど|けども|けれど|けれども|が|のに)$", b) else None
    t = cut[1] if cut else t; return t + "," if t else ""
def thin(en, ja): return len(en.split()) * 6 < len(bare(ja))  # far too few words for what was said
