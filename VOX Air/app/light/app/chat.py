"""What the VRChat chatbox shows and when. The chatbox holds 144 characters and mutes programs that write too often."""
import time
GAP, SIZE, KEEP = 1.5, 144, 8.0

def pages(t, size=SIZE):
    """Cut long text at words."""
    out = [""]
    for w in t.split():
        if out[-1] and len(out[-1]) + 1 + len(w) > size: out.append("")
        out[-1] = (out[-1] + " " + w).strip()[:size]
    return out

class Chat:
    """put() takes every change; next(now) gives what to send now, or None."""
    def __init__(self): self.done = ""; self.done_at = -99.; self.want = None; self.queue = []; self.sent = ""; self.at = -99.; self.typing = False; self.n = 0
    def put(self, n, text, final, now):
        if n < self.n: return
        self.n = n; before = self.done if now - self.done_at < KEEP else ""
        if final:
            whole = (before + " " + text).strip(); p = [whole] if len(whole) <= SIZE else pages(text); self.want = None; self.queue = (self.queue if len(self.queue) < 3 else []) + p; self.done = whole if len(whole) <= SIZE else p[-1]; self.done_at = now
        elif text:
            t = text.rstrip(" .,!?;:") + "…"; whole = (before + " " + t).strip()
            if len(whole) > SIZE: whole = t if len(t) <= SIZE else "…" + pages(t[-(SIZE - 1):].split(" ", 1)[-1], SIZE - 1)[0]
            self.want = whole
    def next(self, now):
        if now - self.at < GAP: return None
        if self.queue: t = self.queue.pop(0)
        elif self.want: t, self.want = self.want, None
        else: return None
        if t == self.sent and now - self.at < 5: return None  # later the same words are news again: VRChat has hidden the old ones by then
        self.sent, self.at = t, now; return t
