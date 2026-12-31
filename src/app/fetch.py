"""Large files, fetched once at the user's request (the English mode's models, and what learning a voice needs): goes on where it stopped, and nothing is used before its SHA-256 is right."""
import hashlib, json, os, shutil, threading, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
class Fetch:
    def __init__(self, folder, plan=os.path.join(HERE, "data.json")):
        self.dir = folder; q = plan if isinstance(plan, dict) else json.load(open(plan, encoding="utf-8")); self.base = os.environ.get("VOX_DATA") or q.get("base", ""); self.files = q["files"]; self.room = q.get("room", 0); self.size = sum(f["size"] for f in self.files)
        self.busy = False; self.done = 0; self.note = ""; self.last = ""; self.end = threading.Event(); self.lock = threading.Lock(); self.have = self.complete()
    def at(self, f, part=False): return os.path.join(self.dir, f["name"] + (".part" if part else ""))
    def complete(self): return all(os.path.isfile(self.at(f)) and os.path.getsize(self.at(f)) == f["size"] for f in self.files)
    def finish(self): """What is left to do when every file is there."""
    def state(self): return dict(have=self.have, busy=self.busy, done=self.done, size=self.size, note=self.note, last=self.last)
    def start(self):
        with self.lock:
            if self.busy or self.have: return
            self.busy = True; self.note = ""; self.end.clear(); self.done = 0; threading.Thread(target=self.run, daemon=True).start()
    def stop(self): self.end.set()
    def run(self):
        try:
            got = 0; os.makedirs(self.dir, exist_ok=True)
            for f in self.files:
                for g in (self.at(f), self.at(f, True)): got += min(os.path.getsize(g), f["size"]) if os.path.isfile(g) else 0
            need = self.size - got + self.room + (300 << 20); free = shutil.disk_usage(self.dir).free
            if free < need: self.note = f"ディスクの空きが足りません。空きを{need / 1e9:.1f}GB以上にしてください（今は{free / 1e9:.1f}GB）。"; return
            before = 0
            for f in self.files:
                if not (os.path.isfile(self.at(f)) and os.path.getsize(self.at(f)) == f["size"]) and not self.one(f, before): return
                before += f["size"]; self.done = before
            self.finish(); self.have = self.complete()
        except OSError as e: self.note = "保存できませんでした。VOX Airを、デスクトップなど書き込める場所に置いてください。" if isinstance(e, PermissionError) else f"保存できませんでした（{e.strerror or type(e).__name__}）。"
        finally: self.busy = False
    def one(self, f, before):
        """One file; tries again by itself while anything still arrives. False if stopped or given up."""
        part, tries, again = self.at(f, True), 0, False; os.makedirs(os.path.dirname(part) or ".", exist_ok=True)
        while not self.end.is_set():
            h = hashlib.sha256(); n = 0
            if os.path.isfile(part):
                if os.path.getsize(part) > f["size"]: os.remove(part)
                else:
                    with open(part, "rb") as p:
                        while b := p.read(1 << 20): h.update(b); n += len(b); self.done = before + n
            was = n
            try:
                if n < f["size"]:
                    r = urllib.request.Request(f.get("url") or self.base + f["name"], headers={"User-Agent": "VOX-Air", **({"Range": f"bytes={n}-"} if n else {})})
                    with urllib.request.urlopen(r, timeout=20) as a:
                        if n and a.status != 206: h = hashlib.sha256(); n = 0  # this server begins anew
                        with open(part, "ab" if n else "wb") as p:
                            while n < f["size"] and (b := a.read(1 << 18)):
                                if self.end.is_set(): return False
                                p.write(b); h.update(b); n += len(b); self.done = before + n
                if n == f["size"]:
                    if h.hexdigest() == f["sha256"]: os.replace(part, self.at(f)); return True
                    os.remove(part); self.done = before
                    if again: self.note = "ダウンロードしたデータが壊れていました。少し時間をおいて、もう一度試してください。"; return False
                    again = True; continue
                if n > f["size"]: os.remove(part)
            except urllib.error.HTTPError as e:
                if e.code == 416: os.remove(part)
                elif e.code in (403, 404, 410): self.note = "ダウンロード先が見つかりません。VOX Airを新しいバージョンに更新してください。"; return False
            except (urllib.error.URLError, TimeoutError, ConnectionError, __import__("http.client").client.HTTPException): pass
            tries = 0 if n > was else tries + 1
            if tries > 5: self.note = "ダウンロードが止まりました。インターネットの接続を確かめてください。続きから再開できます。"; return False
            self.end.wait(min(8, 1 + tries * 2))
        return False
