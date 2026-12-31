"""Learning a new voice. The programs for it come in a pack of their own (a ZIP the user chooses on the page), which goes to app/maker; what the pack downloads, and the work, go to app/maker-data.
Only the packs made together with this version are taken, because a pack is a program: maker.json has their SHA-256. A voice is learned in processes of their own, which rest while somebody talks."""
import hashlib, json, os, re, shutil, subprocess, sys, threading, time, uuid, zipfile
from pathlib import Path
import library
from fetch import Fetch
Problem = library.Problem
HERE = Path(__file__).resolve().parent; ROOT = Path(os.environ.get("VOX_MAKER") or HERE.parents[1] / "maker"); DATA = Path(os.environ.get("VOX_MAKER_DATA") or HERE.parents[1] / "maker-data"); WORK = DATA / "work"; TOP = "voxair-maker/"
NEED, DRIVER = 3380, 528  # MB of free video memory; the oldest NVIDIA driver that works
FLAGS = 0x4000 if os.name == "nt" else 0  # below normal priority: a game goes first
def known(): return set(json.loads((HERE / "maker.json").read_text(encoding="utf-8"))["packs"])
def is_pack(file):
    try:
        with zipfile.ZipFile(file) as z: return any(n.replace("\\", "/").endswith("voxair-maker/pack.json") for n in z.namelist())
    except (zipfile.BadZipFile, OSError): return False
def gone(d):
    for i in range(20):  # a virus scanner may hold a file for a moment
        shutil.rmtree(d, ignore_errors=True)
        if not d.exists(): return
        time.sleep(.1)

class Torch(Fetch):
    """PyTorch for this card, unpacked from its official files. No Python has to be installed."""
    def __init__(self, plan): self.name = plan["name"]; super().__init__(str(DATA), plan)
    def complete(self):
        try: return (DATA / "torch" / "ready").read_text() == self.name
        except OSError: return False
    def finish(self):
        self.last = "unpack"; self.done = 0; part = DATA / "torch.part"; gone(part)
        try:
            for f in self.files:
                with zipfile.ZipFile(self.at(f)) as z:
                    for i in z.infolist():
                        if self.end.is_set(): return
                        self.done += i.compress_size
                        if not i.filename.endswith((".lib", ".pdb", ".h", ".hpp", ".cuh")) and "/include/" not in i.filename: z.extract(i, part)
            (part / "ready").write_text(self.name); gone(DATA / "torch"); os.replace(part, DATA / "torch")
            for f in self.files: os.remove(self.at(f))
        finally: self.last = ""; gone(part)

class Maker:
    def __init__(self, busy, card):
        self.busy, self.card, self.process, self.lock, self.paused, self.stopped, self.torch = busy, card, None, threading.Lock(), False, False, None; self.look()
        for f in WORK.glob("*"):  # recordings that never became a job do not stay on the disk
            if f.is_dir() and not (f / "job.json").exists(): shutil.rmtree(f, ignore_errors=True)
        threading.Thread(target=self._watch, daemon=True).start()
    # --- the pack
    def look(self):
        try: self.here = (ROOT / "from.txt").read_text() in known(); self.plan = json.loads((ROOT / "data.json").read_text(encoding="utf-8")) if self.here else None
        except (OSError, ValueError): self.here, self.plan = False, None
    def why(self):
        """Why this PC cannot do it, or None."""
        if sys.platform.startswith("linux"): return "音声の登録はLinux版では未対応です。"
        c = self.card()
        if os.environ.get("VOX_CUDA"): return None
        if not c: return "声の登録には、NVIDIAのグラフィックボード（GeForce）が必要です。"
        if c.get("driver", DRIVER) < DRIVER: return "グラフィックドライバーが古いため、声を登録できません。NVIDIAのサイトから新しいドライバーを入れてください。"
        if c.get("cap", 9) < 5: return "このグラフィックボードは古いため、声を登録できません。"
    def parts(self):
        """The right PyTorch: cards of the 10 series and older are only in the build for CUDA 12.6, those of the 50 series only in the one for 12.8."""
        if self.torch is None and self.plan:
            kind = os.environ.get("VOX_CUDA") or ("cu128" if (self.card() or {}).get("cap", 8) >= 7 else "cu126"); self.torch = Torch(dict(name=kind, files=self.plan["torch"][kind], room=self.plan["room"]))
        return self.torch
    def state(self):
        why = self.why()
        if why or not self.here: return dict(step="no" if why else "pack", why=why)
        t = self.parts(); grow = [f for f in self.plan["grow"]["files"] if not (DATA / f["name"]).is_file()]
        return dict(step="ready" if t.have else "data", why=None, need=NEED, get=t.state(), grow=sum(f["size"] for f in grow))
    def install(self, file):
        if sys.platform.startswith("linux"): raise Problem("音声の登録はLinux版では未対応です。")
        h = hashlib.sha256()
        with open(file, "rb") as f:
            while b := f.read(1 << 22): h.update(b)
        if h.hexdigest() not in known(): raise Problem("この「声の登録パック」は、今のVOX Airでは使えません。BOOTHのページから、VOX Airと声の登録パックの両方を新しくしてください。")
        if self.running(): raise Problem("声を登録している途中です。終わってから、もう一度選んでください。")
        part = ROOT.with_name("maker.part"); gone(part); part.mkdir(parents=True)
        try:
            with zipfile.ZipFile(file) as z:
                for i in z.infolist():
                    if i.filename.startswith(TOP) and not i.is_dir(): i.filename = i.filename[len(TOP):]; z.extract(i, part)
            (part / "from.txt").write_text(h.hexdigest()); gone(ROOT); os.replace(part, ROOT)
        except OSError as e: raise Problem("声の登録パックを入れられませんでした。ディスクの空きを確かめてください。フォルダの場所が深すぎるときは、VOX AirをC:\\VOXなど浅い場所に移してください。") from e
        finally: gone(part)
        self.torch = None; self.look()
    def fetch(self, on):
        if self.why(): raise Problem(self.why())
        if not self.parts(): raise Problem("先に「声の登録パック」を入れてください。")
        self.torch.start() if on else self.torch.stop(); return self.torch.state()
    # --- recordings
    def run(self, module, *args): return [sys.executable, "-s", "-X", "utf8", "-u", str(ROOT / "go.py"), f"voxair.make.{module}", *map(str, args)]
    def env(self): return {**os.environ, "VOX_MAKER_DATA": str(DATA.resolve()), "VOX_APP": str(library.HOME.resolve())}
    def ready(self):
        if self.why(): raise Problem(self.why())
        if not self.here or not self.parts().have: raise Problem("声を登録する準備が終わっていません。")
    def place(self): self.ready(); d = WORK / "uploads"; d.mkdir(parents=True, exist_ok=True); return d / f"voice-{uuid.uuid4().hex[:6]}.new"
    def check(self, part):
        """Checks a recording in a process of its own; keeps it only if it can be used."""
        keep = WORK / "uploads" / "voice.wav"; keep.unlink(missing_ok=True)
        try: r = subprocess.run(self.run("check", part, "voice"), capture_output=True, cwd=ROOT, env=self.env(), timeout=300, stdin=subprocess.DEVNULL); out = json.loads(r.stdout.decode("utf-8").strip().splitlines()[-1])
        except (ValueError, IndexError, subprocess.TimeoutExpired):
            try: print(r.stderr.decode("utf-8", "replace")[-2000:], flush=True)
            except UnboundLocalError: pass
            part.unlink(missing_ok=True); raise Problem("音声を調べられませんでした。もう一度試してください。") from None
        if out["ok"]: os.replace(part, keep)
        else: part.unlink(missing_ok=True)
        return out
    def new(self, q):
        self.ready(); name = re.sub(r"[\x00-\x1f\x7f]", "", str(q.get("name", ""))).strip()[:40]; f = WORK / "uploads" / "voice.wav"; hz = q.get("hz")
        if q.get("consent") is not True: raise Problem("本人の声か、許可を得た声であることを確認してください。")
        if not name: raise Problem("声の名前を入れてください。")
        if self._job(): raise Problem("ほかの声を登録している途中です。")
        if not f.is_file(): raise Problem("先に、登録したい声の音声を選んでください。")
        vid = uuid.uuid4().hex[:12]; w = WORK / vid; w.mkdir(); os.replace(f, w / "voice.wav")
        library.write(w / "job.json", dict(id=vid, name=name, created=int(time.time()), **({"hz": hz} if type(hz) in (int, float) and 60 <= hz <= 500 else {}))); self.start(vid); return vid
    # --- the work
    def _job(self): j = sorted(WORK.glob("*/job.json"), key=lambda f: f.stat().st_mtime); return j[-1].parent if j else None
    def running(self): return self.process is not None and self.process.poll() is None
    def job(self):
        w = self._job()
        if w is None: return None
        try: out = json.loads((w / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): return None  # just finished
        try: out.update(json.loads((w / "progress.json").read_text(encoding="utf-8")))
        except (OSError, ValueError): out.update(step=0, steps=1, title="準備しています。", fraction=0, text="")
        if self.running(): out["status"] = "paused" if self.paused else "running"
        elif out.get("error"): out["status"] = "failed"
        elif self.process is not None and self.process.returncode and not self.stopped: out.update(status="failed", error="途中で終了してしまいました。「続きから再開」を押してみてください。")
        else: out["status"] = "stopped"
        return out
    def start(self, vid):
        with self.lock:
            if self.running(): return
            with open(WORK / vid / "log.txt", "ab") as log: self.paused = self.stopped = False; self.process = subprocess.Popen(self.run("run", vid), cwd=ROOT, env=self.env(), stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=FLAGS)
    def act(self, what):
        w = self._job()
        if what == "resume" and w is not None and not self.running():
            self.ready(); p = w / "progress.json"
            if p.exists():
                try: q = json.loads(p.read_text(encoding="utf-8"))
                except ValueError: q = {}
                q.pop("error", None); q and library.write(p, q)
            self.start(w.name)
        elif what in ("cancel", "discard"):
            self.cancel()
            if what == "discard" and w is not None: (w / "job.json").unlink(missing_ok=True); gone(w)
        return self.job()
    @staticmethod
    def psutil():
        if str(ROOT / "lib") not in sys.path: sys.path.append(str(ROOT / "lib"))
        import psutil; return psutil
    def _family(self):
        P = self.psutil()
        try: p = P.Process(self.process.pid); return [p, *p.children(recursive=True)]
        except P.NoSuchProcess: return []
    def cancel(self):
        with self.lock:
            if not self.running(): return
            self.stopped = True; P = self.psutil(); family = self._family()
            for p in family:
                try: p.kill()
                except P.NoSuchProcess: pass
            self.process.wait(10); P.wait_procs(family, 10)  # Windows cannot delete files that are still in use
    def _watch(self):
        quiet = 0
        while True:
            time.sleep(.5); busy = self.busy()
            if busy: quiet = time.time()
            want = busy or self.paused and time.time() - quiet < 15  # short breaks do not start the load again
            with self.lock:
                if not self.running(): self.paused = False; continue
                if want or self.paused:
                    for p in self._family():
                        try: p.suspend() if want else p.resume()
                        except self.psutil().Error: pass
                self.paused = want
