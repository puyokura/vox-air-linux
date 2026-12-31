"""The five native parts, loaded into this process. Every call releases Python's lock."""
import ctypes as c, os, threading, time, numpy as np
L = os.environ.get("VOX_LIB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib")); F = np.ctypeslib.ndpointer(np.float32, flags="C"); I = np.ctypeslib.ndpointer(np.int32, flags="C"); D = np.ctypeslib.ndpointer(np.float64, flags="C"); S, N = c.c_char_p, c.c_int
if os.name != "nt":
    try: [c.CDLL(None).mallopt(k, v) for k, v in ((-8, 2), (-1, 4 << 20), (-3, 1 << 20))]  # few arenas, and freed memory goes back to the system at once
    except Exception: pass
running = {}  # thread: (since, call), so that a call the graphics card never answers can be noticed
def stuck(most):
    """The name of a call that has been running for more than `most` seconds, or None. Opening a model may take long."""
    return next((n for t, n in list(running.values()) if time.time() - t > (most if not n.endswith(("_open", "_warm")) else 600)), None)
class Part:
    def __init__(self, name, **calls):
        self.l = c.CDLL(os.path.join(L, f"libv{name}.so" if os.name != "nt" else f"v{name}.dll")); self.l.last_error.restype = S
        for k, a in calls.items(): getattr(self.l, k).argtypes = a
    def __call__(self, name, *a):
        k = threading.get_ident(); running[k] = time.time(), name
        try: r = getattr(self.l, name)(*a)
        finally: running.pop(k, None)
        if r < 0: raise RuntimeError(f"{name}: {self.l.last_error().decode(errors='replace')}")
        return r
def text(part, name, *a, cap=8192): b = c.create_string_buffer(cap); n = part(name, *a, b, cap); return b.raw[:n].decode("utf-8", "ignore").strip()
f32 = lambda x: np.ascontiguousarray(x, np.float32)
class Japanese:
    def __init__(self, model, backend="vulkan", threads=4): self.p = Part("ja", ja_open=[S, S, N], ja_words=[S], ja_read=[F, N, S, N]); self.p("ja_open", model.encode(), backend.encode(), threads)
    def words(self, pairs): self.p("ja_words", "\n".join(pairs).encode())
    def __call__(self, x): x = f32(x); return text(self.p, "ja_read", x, len(x)) if len(x) >= 1600 else ""
class English:
    """Wants a little of the room's own quiet around a phrase, or the first and last words suffer."""
    def __init__(self, model, backend="vulkan", threads=4, before=.5, after=1.2): self.p = Part("en", en_open=[S, S, N], en_read=[F, N, S, N]); self.p("en_open", model.encode(), backend.encode(), threads); r = np.random.default_rng(0); self.a, self.b = r.standard_normal(int(before * 16000)).astype("f"), r.standard_normal(int(after * 16000)).astype("f")
    def __call__(self, x):
        x = f32(x); n = len(x) // 1600
        if n < 1: return ""
        q = np.sort(np.abs(x[:n * 1600].reshape(-1, 1600)).mean(1))[:3].mean() * 1.25; x = np.concatenate([self.a * q, x, self.b * q]); return text(self.p, "en_read", x, len(x))
class Mind:
    def __init__(self, model, gpu=True, threads=4, context=1024): self.p = Part("mind", mind_open=[S, N, N, N], mind_say=[N, S, N, S, N, D, I, c.POINTER(N)], mind_judge=[N, S, S, c.POINTER(c.c_double)], mind_tokens=[S, I, N], mind_warm=[N], mind_ends=[N, S, c.POINTER(c.c_double)]); self.p("mind_open", model.encode(), 99 if gpu else 0, threads, context)
    def warm(self, tell=None):
        i = 0
        while left := self.p("mind_warm", i): i += 1; tell and tell(i, i + left - 1)
    def say(self, slot, prompt, most):
        """The answer, and (where in its bytes, log probability) of each piece."""
        b = c.create_string_buffer(8192); p, at, n = np.zeros(most + 1), np.zeros(most + 1, np.int32), N(); k = self.p("mind_say", slot, prompt.encode(), most, b, 8192, p, at, c.byref(n)); return b.raw[:k].decode("utf-8", "ignore"), list(zip(at[:n.value].tolist(), p[:n.value].tolist()))
    def judge(self, slot, prompt, answer): m = c.c_double(); self.p("mind_judge", slot, prompt.encode(), answer.encode(), c.byref(m)); return m.value
    def ends(self, slot, text): m = c.c_double(); self.p("mind_ends", slot, text.encode(), c.byref(m)); return m.value
    def tokens(self, t): a = np.zeros(len(t.encode()) + 8, np.int32); n = self.p("mind_tokens", t.encode(), a, len(a)); return a[:n].tolist()
class Say:
    def __init__(self, model, voice, backend="vulkan", threads=4): self.p = Part("say", say_open=[S, S, S, N], say_line=[S, F, N]); self.p("say_open", model.encode(), voice.encode(), backend.encode(), threads); self.b = np.zeros(24000 * 40, "f")
    def __call__(self, phonemes): n = self.p("say_line", phonemes.encode(), self.b, len(self.b)); return self.b[:n].copy()
class Nets:
    """VOX Air's networks: speech features, pitch, voice."""
    def __init__(self, ears, pitch, voice, backend="vulkan", threads=4, small=False):
        self.p = Part("vx", vx_open=[S, S, S, S, N, N], vx_voice=[S], vx_ears=[F, N, F, N], vx_pitch=[F, N, c.c_float, F, N], vx_speak=[F, I, N, F, N, F, N, F, N]); self.p("vx_open", ears.encode(), pitch.encode(), voice.encode(), backend.encode(), threads, small); self.voice_file = voice; self.o = np.zeros(480 * 512, "f"); self.h = np.zeros(768 * 1024, "f")
    def voice(self, file): self.p("vx_voice", file.encode()); self.voice_file = file
    def ears(self, x): x = f32(x); n = self.p("vx_ears", x, len(x), self.h, len(self.h)); return self.h[:n].reshape(-1, 768).copy()
    def pitch(self, x, sure=.03): x = f32(x); n = self.p("vx_pitch", x, len(x), sure, self.o, len(self.o)); return self.o[:n].copy()
    def speak(self, f, p, dice, wave): f, p, dice, wave = f32(f), np.ascontiguousarray(p, np.int32), f32(dice), f32(wave); n = self.p("vx_speak", f, p, len(p), dice, dice.size // 192, wave, wave.size // 480, self.o, len(self.o)); return self.o[:n].copy()
