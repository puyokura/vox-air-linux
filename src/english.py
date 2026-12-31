"""The English mode in one process, without PyTorch. Same outside as live/english.py: Japanese in, the usual converted voice speaking English out."""
import math, os, queue, re, sys, threading, time, traceback
import numpy as np, soxr
from collections import deque
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE]
import lib, g2p, known
from phrases import Phrases
from cut import Cutter
from words import kind as sort
from asks import prompt
from flow import state, opened, thin
M = os.environ.get("VOX_MODELS", os.path.join(HERE, "models")); W = lambda n: os.path.join(M, n)
HESITATE = os.environ.get("HESITATE", "1") == "1"  # small sounds like "um" while a long sentence is still being spoken
SURE = float(os.environ.get("SURE", ".5"))  # below this the translation is shown but not spoken

def trim():
    """Give memory left over from loading back to the system."""
    try: import ctypes; ctypes.CDLL(None).malloc_trim(0)
    except Exception: pass

def agreed(a, b):
    """Words two successive translations of a growing sentence begin with alike."""
    a, b = a.split(), b.split(); n = 0; bare = lambda w: re.sub(r"\W", "", w).lower()
    while n < min(len(a), len(b)) and bare(a[n]) == bare(b[n]): n += 1
    return b[:n]

def short(p, most=110):
    """Phonemes in pieces of at most about seven seconds (memory grows with length), cut after a comma if there is one, else between words."""
    out = []
    while len(p) > most: k = max(p.rfind(c, most // 3, most) for c in ",;:—"); k = k if k > 0 else p.rfind(" ", most // 3, most); k = k if k > 0 else most; out.append(p[:k + 1].strip()); p = p[k + 1:]
    return [x for x in out + [p.strip()] if x.strip(" .,!?—")]

def tight(x, after):
    """The speech maker leaves a third of a second before a line and half a second after it."""
    n = len(x) // 240; e = np.sqrt((x[:n * 240].reshape(-1, 240) ** 2).mean(1)); on = np.where(e > e.max() * .03)[0] if n else []
    return x if not len(on) else x[max(0, on[0] * 240 - 720):min(len(x), on[-1] * 240 + 240 + int(after * 24000))]

class Hand:
    """A thread with a queue. work(list of waiting messages)."""
    def __init__(self, name, make, tell): self.q = queue.Queue(); self.ready = threading.Event(); self.name, self.make, self.tell = name, make, tell; self.begin()
    def begin(self): self.why = None; threading.Thread(target=self.run, daemon=True, name=self.name).start()
    def send(self, *m): self.q.put(m)
    def run(self):
        try: work = self.make()
        except Exception as e: traceback.print_exc(); self.tell(dict(type="error", message=f"{self.name} did not start")); self.why = e; return
        trim(); self.ready.set()
        while True:
            b = [self.q.get()]
            while not self.q.empty(): b.append(self.q.get())
            try: work(b)
            except Exception: traceback.print_exc(); self.tell(dict(type="error", message=f"{self.name} failed once"))

class English:
    def __init__(self, convert, engine, key, tell):
        """convert: the voice engine's module; engine: an Engine of the usual voice; key: semitones from the speech maker's pitch to the voice's."""
        self.C, self.e, self.key, self.tell = convert, engine, key, tell; self.ctx = deque(maxlen=6); self.on = self.listening = False; self.sid = self.their = 0; self.times = {}; self.names = []
        self.out = deque(); self.have = 0; self.lock = threading.Lock(); self.jobs = queue.Queue(); self.last = {}; self.buf = []; self.live = {}
        self.en = None; self.opening = False; self.run = None; self.held = ""; self.told = {}; self.small = {}; self.thinking = threading.RLock(); self.loud = self.empty = self.hemmed = 0.; self.turn = 0; self.raw = None; self.epoch = 0.
        self.ears, self.mind, self.mouth = Hand("hearing", self.open_ears, tell), Hand("translator", self.open_mind, tell), Hand("speech", self.open_mouth, tell); self.hands = (self.ears, self.mind, self.mouth); threading.Thread(target=self.sing, daemon=True).start()
    def wait(self, most=600):
        """True when everything is ready. False as soon as a part could not start; self.why() tells the reason."""
        end = time.time() + most
        for w in self.hands:
            while not w.ready.wait(.1):
                if self.why() or time.time() > end: return False
        return True
    def why(self): return next((w.why for w in self.hands if w.why), None)
    def again(self): [w.begin() for w in self.hands if w.why]
    def use(self, engine, key):
        """Another voice, or the same one loaded anew: the small sounds are made again too."""
        if engine is self.e: return
        self.e, self.key = engine, key
        if self.raw: self.jobs.put(("ready", self.raw))
    def call(self, names):
        """names: [written in Japanese, reading, English spelling] lists. Also while talking."""
        N = [n if isinstance(n, (list, tuple)) else [n, "", ""] for n in (names or [])]; self.names = [(n[0], n[2]) for n in N if n[2]]; self.ears.send("words", None, 0, [n[0] + ("=" + n[1] if n[1] else "") for n in N])
    # --- hearing
    def open_ears(self):
        B = os.environ.get("VOX_BACKEND", "vulkan"); self.ja = lib.Japanese(W("hear-ja.gguf"), B); self.practise(self.ja)
        return self.hear
    @staticmethod
    def practise(ear):
        """Every length once, so that nothing has to be prepared in the middle of a talk."""
        r = np.random.default_rng(0)
        for s in (.5, 1, 2, 3, 4, 6, 8, 11, 14): ear(r.standard_normal(int(16000 * s)).astype("f") * .01)
    def open_their_ears(self):
        """English hearing takes memory of its own, so it is loaded when subtitles are first wanted."""
        try: en = lib.English(W("hear-en.gguf"), os.environ.get("VOX_BACKEND", "vulkan")); self.practise(en); trim(); self.en = en
        except Exception: traceback.print_exc(); self.opening = False; return self.tell(dict(type="subtitles", ready=False))
        self.opening = False; self.tell(dict(type="subtitles", ready=True)); self.listening and self.ears.send("start", "F", self.their, None)
    def hear(self, batch):
        touched = set(); self.on and self.held and self.tired()
        for q in batch:
            if q[0] == "words": self.ja.words(q[3])
            elif q[0] == "start":
                self.live[q[1]] = (q[2], Phrases(self.ja) if q[1] == "M" else Phrases(self.en, .6, .6, .6, .3), [0, ""])
            elif q[1] in self.live and self.live[q[1]][0] == q[2]: self.live[q[1]][1].push(q[3]); touched.add(q[1])
        for who in sorted(touched, reverse=True):  # the user first
            sid, p, mem = self.live[who]
            while r := p.step():
                kind, text, a, b = r
                if kind == "draft":
                    if text and text != mem[1]: mem[1] = text; self.heard(who, "draft", sid, mem[0] + 1, text, a, b)
                else: n = mem[0] + 1 if text else 0; mem[0] += bool(text); mem[1] = ""; self.heard(who, "said", sid, n, text, a, b)
    # --- translating
    def open_mind(self):
        self.brain = lib.Mind(W("mind.gguf"), os.environ.get("VOX_BACKEND", "vulkan") != "cpu"); self.brain.warm(); self.brain.ends(1, "Me: こんにちは"); talk = [("F" if i % 2 else "M", t) for i, t in enumerate(["昨日の夜、友達と新しいワールドに行ってきたんだけど、すごくきれいだったよ。", "Oh nice, which world was it? I want to see it too, so please send me a link later."] * 3)]
        for w, t in (("M", "こんにちは。"), ("F", "Hello.")):  # every size of prompt once, so nothing has to be prepared in the middle of a talk
            for n in (0, 1, 2, 4, 6): self.translate(talk[:n], t, w); self.translate(talk[:n], t + (talk[0][1] if w == "M" else talk[1][1]), w)
        def work(batch):
            last = {q[4]: i for i, q in enumerate(batch)}  # older drafts in the queue are skipped
            for i, q in enumerate(batch):
                if not q[5] and i != last[q[4]]: continue
                try: a = self.go_on(q) if q[4] == "M" else self.translate(*q[2:5])
                except Exception:
                    traceback.print_exc()
                    if not q[5]: continue
                    a = "", 0.
                self.understood(q[1], *a, q[5])
        return work
    def go_on(self, q):
        """A piece of long talk: the sentence so far is translated as a whole, going on from the English already spoken."""
        _, (sid, n, ja), ctx, src, who, final, kind, run = q
        with self.thinking:
            pre = self.told.get(run, "") if src != ja else ""; t, sure = self.translate(ctx, src, who, pre)
            if pre and final and (thin(t, ja) or sure < SURE or re.match(r"(?i)\W*(though|too|either|right)?\W*[.!?]", t)):  # does not go on well: say it as a sentence of its own
                a, b = self.translate(ctx + [("M", src[:len(src) - len(ja)])], ja, who)
                if b > sure or thin(t, ja): t, sure, pre = a, b, ""
        if final:
            if kind == "open": t = opened(t, ja)
            if sure >= SURE and t: self.told = {run: (pre + " " + t).strip()}
        return t, sure
    def translate(self, ctx, src, who, pre=""):
        """The translation, and how sure the translator was of it. pre: English it has to go on from. How a listed name is spelled says nothing about that, so names do not count."""
        if who == "M": names = [(a, b) for a, b in self.names if a in src]; names += [(a, b) for a, b in known.find(src) if not any(a in c or c in a for c, _ in names)]
        else: names = [(b, a) for a, b in self.names if re.search(r"(?i)\b" + re.escape(b) + r"\b", src)]
        for keep in (6, 3, 1, 0):  # long talk may not fit with all that was said before
            try:
                with self.thinking: t, p = self.brain.say(who == "F", prompt(list(ctx)[len(ctx) - min(keep, len(ctx)):], src, who, names[:8]) + (" " + pre if pre else ""), min(320, 24 + 2 * len(src)))
                break
            except RuntimeError as e:
                if "too long" not in str(e) or not keep: raise
        raw = t.encode(); skip = [(i, i + len(b.encode())) for _, b in names for i in [raw.find(b.encode())] if i >= 0]
        q = [x for (at, x) in p if not any(i <= at + 1 < j for i, j in skip)]; return t.strip(), math.exp(sum(q) / len(q)) if q else .9 if p else 0.
    # --- speaking
    def open_mouth(self):
        self.spell = g2p.G2P(); self.voice = lib.Say(W("say.gguf"), W("say-voice.gguf"), os.environ.get("VOX_BACKEND", "vulkan")); [self.voice(self.spell(t)[0]) for t in ("Hello there, how are you?", "Yes.", "I think it was down those stairs, and then to the right, maybe.")]
        if HESITATE: self.raw = {w: tight(self.voice(self.spell(w)[0]), .05) for w in ("um,", "uh,", "well,", "hmm,", "like,")}; self.jobs.put(("ready", self.raw))
        def work(batch):
            for _, key, text in batch:
                if key[0] != self.sid or key[2] < self.epoch: continue
                T = re.split(r"(?<=[.!?])\s+(?=\S{3})", text)
                for t in T:
                    P = short(self.spell(t)[0])
                    for i, p in enumerate(P): self.jobs.put(("sound", key, tight(self.voice(p), .06 if i < len(P) - 1 or t.endswith(",") else .22), False))
                self.jobs.put(("sound", key, None, True))
        return work
    # --- the talk
    def start(self, names=None):
        """names: [written in Japanese, reading, English spelling] lists."""
        self.call(names); self.sid += 1; self.ears.send("start", "M", self.sid, None); self.on = True; self.k = 1; self.cut = Cutter(); self.buf = []; self.past = deque(maxlen=600); self.fed = 0; self.down = soxr.ResampleStream(48000, 16000, 1, dtype="float32"); self.last = {}; self.times = {}; self.run = None; self.held = ""; self.hush()
    def stop(self): self.on = False; self.hush()
    def hush(self):
        """Stop speaking at once."""
        with self.lock: self.out.clear(); self.have = 0
        self.epoch = time.time(); self.tell(dict(type="hushed"))
    def feed(self, x48):
        """A piece of the microphone at 48 kHz."""
        if np.sqrt(np.mean(np.square(x48))) > .012: self.loud = time.time()
        self.buf.append(x48); self.past.append(x48); self.fed += len(x48)
        if sum(map(len, self.buf)) >= 4800: y = self.down.resample_chunk(np.concatenate(self.buf).astype("f")); self.buf = []; self.ears.send("audio", "M", self.sid, y)
    def echo(self, start, end):
        """A laugh or a cry goes out as it is, in the usual voice (converted, never the microphone itself)."""
        if end - start > 8 or end - start < .15: return
        x = np.concatenate(self.past); first = self.fed - len(x); a, b = int((start - .1) * 48000) - first, int((end + .1) * 48000) - first
        if a >= 0 and b > a: self.jobs.put(("laugh", (self.sid, -1, time.time()), x[a:b]))
    def heard(self, who, kind, sid, n, text, start, end):
        final = kind == "said"; text = text.strip()
        if who == "M": text = re.sub(r"^あ(?=てか|でも|そうだ|そういえば|じゃあ)", "あ、", text)  # the recogniser sometimes loses this pause, and "あてか" reads like a name
        if who == "F": return self.they_said(sid, n, text, final) if n else None
        if sid != self.sid or not self.on: return
        if final and end > start and (not text or sort(text) == "voice"): self.echo(start, end)
        if final and text and sort(text) == "skip": self.hem(text)
        if not n: return
        if final: whole, open_ = [self.cut.final(n, text)], ""
        else: whole, open_ = self.cut.draft(n, text)
        for t in whole: self.line(t, True, start, end)
        if open_: self.line(open_, False, start, end)
    def finished(self, text):
        with self.thinking: return self.brain.ends(1, "Me: " + text)
    def tired(self):
        """The rest of an unfinished line did not come: translate what there is."""
        if time.time() - max(self.held_at, self.loud) > 1.3: t, self.held = self.held, ""; self.line(t, True, self.held_end, self.held_end, True)
    def line(self, ja, final, start=0., end=0., alone=False):
        """One piece of talk, finished or still growing. Pieces are numbered in the order they are spoken; a run of pieces is one long sentence."""
        n = self.k; ja = self.held + ja
        if sort(ja) != "talk":
            if final: self.held = ""; self.k += 1; self.tell(dict(type="nothing", n=n))
            return
        r = self.run
        if r and (r["kind"] == "done" or start - r["end"] > 1.6 or len(r["ja"]) + len(ja) > 150): r = self.run = None
        kind = ("done" if alone else state((r["ja"] if r else "") + ja, self.finished)) if final else ""
        if kind == "hold": self.held, self.held_at, self.held_end = ja, time.time(), end; self.tell(dict(type="heard", n=n, ja=ja, final=False)); return
        if final: self.k += 1; self.held = ""
        ctx = list(r["ctx"]) if r else list(self.ctx); src = (r["ja"] if r else "") + ja; run = r["id"] if r else n
        self.times.setdefault(n, {})["said" if final else "draft"] = time.time(); self.tell(dict(type="heard", n=n, ja=ja, final=final))
        self.mind.send("translate", (self.sid, n, ja), ctx, src, "M", final, kind, run)
        if final:
            if r and self.ctx and self.ctx[-1] == ("M", r["ja"]): self.ctx[-1] = ("M", src)
            else: self.ctx.append(("M", ja))
            self.run = dict(id=run, ja=src, ctx=ctx, end=end, kind=kind)
    def hem(self, text):
        """The speaker hesitates: so does the English voice, if it is silent."""
        w = "hmm," if re.match("[うん]", text) else "well," if text.startswith("まあ") else "like," if text.startswith("なんか") else "um,"
        with self.lock:
            if w in self.small and not self.have and self.jobs.empty() and time.time() - self.hemmed > 2: self.out.append(self.small[w]); self.have += len(self.small[w]); self.hemmed = time.time()
    def understood(self, key, en, sure, final):
        sid, n, ja = key
        if sid == "F": return self.tell(dict(type="them", n=n, en=ja, ja=en, final=final)) if self.listening else None
        if sid != self.sid or not self.on: return
        if final:
            say = sure >= SURE and bool(en); self.times[n]["en"] = time.time(); self.last.pop(n, None); self.tell(dict(type="english", n=n, ja=ja, en=en, sure=round(sure, 2), final=True, say=say))
            if say: self.mouth.send("say", (sid, n, time.time()), en)
        else:
            old = self.last.get(n, ""); self.last = {n: en}; firm = agreed(old, en)
            self.tell(dict(type="english", n=n, ja=ja, en=" ".join(firm), whole=en, final=False))
    def listen(self, on):
        """Japanese subtitles for what the others say in English."""
        self.listening = on
        if not on: return
        self.their += 1; self.their_k = 1; self.their_cut = Cutter()
        if self.en: self.ears.send("start", "F", self.their, None); self.tell(dict(type="subtitles", ready=True))
        elif not self.opening: self.opening = True; threading.Thread(target=self.open_their_ears, daemon=True).start()
    def overhear(self, x16):
        if self.listening: self.ears.send("audio", "F", self.their, x16.astype("f"))
    def they_said(self, sid, n, text, final):
        if sid != self.their or not self.listening: return
        if final: whole, open_ = [self.their_cut.final(n, text)], ""
        else: whole, open_ = self.their_cut.draft(n, text)
        for t in whole: self.their_line(t.strip(), True)
        if open_: self.their_line(open_.strip(), False)
    def their_line(self, text, final):
        n = self.their_k; self.their_k += final
        if not re.search("[A-Za-z]{2}|\\bI\\b", text): return self.tell(dict(type="them", n=n, en="", ja="", final=True)) if final else None
        self.tell(dict(type="them", n=n, en=text, ja="", final=False)); self.mind.send("translate", ("F", n, text), list(self.ctx), text, "F", final)
        if final: self.ctx.append(("F", text))
    def sing(self):
        """Turns the made speech into the usual voice, block by block, so the first word need not wait for the last."""
        C = self.C; st = None; rest = np.zeros(0, "f"); cur = None
        while True:
            m = self.jobs.get(); e = self.e; B, lag = e.block, e.t.lag_ms * 48
            try:
                if m[0] == "ready": self.small = {w: C.convert_file(e, soxr.resample(x, 24000, 48000).astype("f") * .7, "clean", self.key) for w, x in m[1].items()}; continue
                if m[0] == "laugh":
                    (sid, _, born), x = m[1:]
                    if sid == self.sid and born >= self.epoch:
                        y = C.convert_file(e, x, "clean")
                        with self.lock: self.out.append(y); self.have += len(y)
                        self.tell(dict(type="laughed", seconds=round(len(y) / 48000, 1)))
                    continue
                _, (sid, n, born), x, last = m
                if sid != self.sid or born < self.epoch: cur = None; continue
                if cur != (sid, n): cur = (sid, n); st = C.Stream(e); st.set(loudness=0, key=self.key); rest = np.zeros(1920, "f"); skip = lag
                if x is not None: rest = np.concatenate([rest, soxr.resample(x, 24000, 48000) * .7])
                if last: rest = np.concatenate([rest, np.zeros(lag + 4800 + B - (len(rest) + lag + 4800) % B, "f")])
                while len(rest) >= B:
                    y = e.process(st, rest[:B]); rest = rest[B:]; k = min(skip, len(y)); skip -= k; y = y[k:]
                    if born < self.epoch: break
                    if len(y):
                        with self.lock: self.out.append(y); self.have += len(y)
                        if "voice" not in self.times[n]: self.times[n]["voice"] = time.time(); self.tell(dict(type="speaking", n=n))
                if last: self.tell(dict(type="spoken", n=n, times=self.times.get(n)))
            except Exception: traceback.print_exc(); cur = None; self.tell(dict(type="error", message="voice failed once"))
    def take(self, size):
        """The next piece for the output device."""
        y = np.zeros(size, "f"); at = 0; now = time.time()
        with self.lock:
            if self.out: self.empty = now
            elif self.small and self.on and self.run and self.run["kind"] == "open" and now - self.loud < .3 and now - self.empty > .8 and now - self.hemmed > 6 and self.jobs.empty():  # still talking, nothing left to say: hold the floor
                w = ("um,", "uh,")[self.turn % 2]; self.turn += 1; self.hemmed = now; self.out.append(self.small[w]); self.have += len(self.small[w])
            while at < size and self.out:
                a = self.out[0]; k = min(size - at, len(a)); y[at:at + k] = a[:k]; at += k; self.have -= k
                if k == len(a): self.out.popleft()
                else: self.out[0] = a[k:]
        return y
