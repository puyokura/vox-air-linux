"""VOX Air with the English mode, in one process and without PyTorch: the page, the voice list, the live sound. serve.py [PORT]
Only this PC can reach it: requests with another host name, or from another site, are refused. VOX_HOST=name allows one more host (a private trial over one's own network)."""
import asyncio, json, os, shutil, subprocess, sys, threading, time, traceback, zipfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np, uvicorn
from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocketDisconnect
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.dirname(HERE)]
import library, vrchat
from fetch import Fetch
from chat import Chat
from maker import Maker, is_pack
VERSION = "0.2"; PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765; HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"} | ({os.environ["VOX_HOST"]} if os.environ.get("VOX_HOST") else set())
LINUX = sys.platform.startswith("linux")
LINUX_ENGLISH = "英語モードはLinux版では未対応です。日本語モードでお使いください。"
LINUX_MAKER = "音声の登録はLinux版では未対応です。"
os.chdir(HERE)  # the native parts get short relative paths, because on Windows they cannot open names with Japanese letters
MODELS = os.environ.setdefault("VOX_MODELS", "models"); BACKEND = os.environ.get("VOX_BACKEND", "vulkan")
LIMITS = {"gate": (-100, 0), "lively": (1, 1.6), "loudness": (0, 1), "usual": (-60, 80), "taps": (-30, 12), "key": (-24, 24)}

def checked(q):
    """A settings message from the page."""
    out = {}
    for k, v in q.items():
        if k == "type": continue
        if k == "sound" and v in ("plain", "smooth", "smoother", "clean"): pass
        elif k in LIMITS and (v is None and k in ("gate", "usual", "taps", "key") or type(v) in (int, float) and LIMITS[k][0] <= v <= LIMITS[k][1]): pass
        else: raise ValueError(k)
        out[k] = v
    return out

data = Fetch(MODELS)

class Card:
    """Name and free memory of the first NVIDIA card, asked for at most every 20 s. Other cards work too, but have no such tool."""
    def __init__(self): self.exe = shutil.which("nvidia-smi"); self.at = -99; self.now = None
    def __call__(self):
        if self.exe and time.time() - self.at > 20:
            self.at = time.time()
            try: r = subprocess.run([self.exe, "--query-gpu=name,memory.free,driver_version,compute_cap", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=0x08000000 if os.name == "nt" else 0).stdout.splitlines()[0].split(","); self.now = dict(name=r[0].strip(), free=int(r[1]), driver=int(r[2].split(".")[0]), cap=int(r[3].split(".")[0]))
            except (IndexError, ValueError, OSError, subprocess.TimeoutExpired): self.exe = None
        return self.now
card = Card()

def plain(e):
    """An error from the native parts in words that say what to do."""
    t = str(e).lower()
    if isinstance(e, library.Problem): return str(e)
    if LINUX and isinstance(e, (ImportError, ModuleNotFoundError)): return "Linux版の音声変換を準備できませんでした。start-linux.sh をもう一度実行してください。"
    if isinstance(e, OSError) and ("vulkan" in t or ".dll" in t or "module" in t) or "vk::" in t or "vulkan" in t and "memory" not in t: return "グラフィックボードを使えませんでした。グラフィックドライバーを新しくして、PCを再起動してから、もう一度開いてください。"
    if any(not os.path.isfile(os.path.join(MODELS, f)) for f in ("ears.safetensors", "pitch.safetensors")): return "必要なファイルが見つかりません。ZIPをもう一度「すべて展開」してください。"
    if "memory" in t or "alloc" in t or "cannot load" in t: return "グラフィックボードのメモリが足りません。ゲームの画質を下げるか、ほかのアプリを閉じてから、もう一度試してください。"
    return f"変換エンジンでエラーが起きました（{type(e).__name__}）。"

class Talk:
    """The one conversation: the voice, and the English side with what follows it (the page, the chatbox, the keys)."""
    def __init__(self):
        self.shared = self.voice = self.en = self.half = self.loop = None; self.engines = {}; self.work = ThreadPoolExecutor(1, "voice"); self.busy = self.on = self.want = False; self.state = "off"; self.note = ""; self.lock = threading.RLock()  # the lock: one voice change at a time
        self.pages = set(); self.chat = Chat(); self.typing = False; self.typed_at = 0; self.box = vrchat.Chatbox(); self.boxed = True; self.f9 = False
    # --- these run on other threads
    def engine(self, vid, timing):
        with self.lock: return self._engine(vid, timing)
    def _engine(self, vid, timing):
        import lib, filters
        if self.shared is None:
            f = library.folder(vid) / "model.safetensors"
            if LINUX and not os.path.isfile(os.path.join(lib.L, "libvvx.so")):
                from voxlight import convert_torch
                self.C = convert_torch; self.nets = None
                self.shared = convert_torch.Shared(ears=os.path.join(MODELS, "ears.safetensors"), pitch=os.path.join(MODELS, "pitch.safetensors"))
            else:
                self.nets = lib.Nets(MODELS + "/ears.safetensors", MODELS + "/pitch.safetensors", str(f), BACKEND); filters.install(self.nets)
                from voxlight import convert; self.C = convert; self.shared = convert.Shared(self.nets)
        info = library.read(vid)
        if self.voice is None or self.voice.info["id"] != vid: self.engines, self.voice = {}, self.C.Voice(library.folder(vid), self.shared)
        self.voice.info = info
        if timing not in self.engines: self.engines[timing] = self.C.Engine(self.shared, self.voice, self.C.TIMINGS[timing])
        if self.en: self.en.use(self.engine(vid, "steady") if timing != "steady" else self.engines["steady"], self.tune(info))
        return self.engines[timing]
    @staticmethod
    def tune(info): return int(os.environ.get("KEY") or info.get("english", -1))  # semitones from the speech maker's pitch to the voice's
    def load(self):
        """English: about a minute the first time ever, because the card prepares its programs; seconds after that."""
        if LINUX: self.state, self.note = "failed", LINUX_ENGLISH; return
        if self.en: return
        ok = False
        try:
            from english import English
            if self.half: self.half.again()  # only what did not start the last time
            else: self.half = English(self.C, self.engine(self.voice.info["id"], "steady"), self.tune(self.voice.info), self.tell)
            ok = self.half.wait(); self.note = "" if ok else plain(self.half.why() or TimeoutError())
            if ok:
                with self.lock: self.en = self.half; self.en.use(self.engine(self.voice.info["id"], "steady"), self.tune(self.voice.info))  # the voice may have been changed meanwhile
        except Exception as e: traceback.print_exc(); self.note = plain(e); ok = False
        self.state = "ready" if ok else "failed"
    # --- these run on the server's loop
    def tell(self, q): self.loop and self.loop.call_soon_threadsafe(self._tell, q)
    def _tell(self, q):
        kind = q["type"]
        if kind == "error": q = dict(type="trouble", message=q["message"])  # one failed line must not end the conversation
        if kind == "heard" and not q["final"]: self.typed(True)
        elif kind == "nothing": self.typed(False)
        elif kind == "english" and q.get("en") and q.get("say", True): self.chat.put(q["n"], q["en"], q["final"], time.time()); q["final"] and self.typed(False)
        self.send(q)
    def send(self, q):
        for p in list(self.pages): p.put_nowait(q)
    def typed(self, on):
        if on != self.typing or on and time.time() - self.typed_at > 4: self.typing, self.typed_at = on, time.time(); self.boxed and self.box.typing(on); self.send(dict(type="typing", on=on))
    def watch(self):
        """The graphics card may stop answering (a driver that was reset, a game that crashed). Nothing in this process can go on then, so the parent starts a new one."""
        import lib
        while True:
            time.sleep(1); n = lib.stuck(15 if self.on or self.busy and self.state != "loading" and self.en else 240)
            if n: print(f"グラフィックボードが応答しなくなりました（{n}）。再起動します。", flush=True); os._exit(75)
    async def beat(self):
        while True:
            await asyncio.sleep(.1); t = self.chat.next(time.time())
            if t is not None: self.boxed and self.box.show(t); self.send(dict(type="chat", text=t))
            if self.typing and time.time() - self.typed_at > 6: self.typed(False)
    async def turn(self, on):
        self.want = on
        if LINUX:
            if on: self.want = False; self.state, self.note = "failed", LINUX_ENGLISH
            else: self.on = False
            return self.said()
        if not self.busy or self.voice is None or self.state == "loading": return self.said()
        if on and not data.have: self.state, self.note = "failed", "英語モードのデータがまだありません。画面で「英語モード」を選ぶと、ダウンロードできます。"; self.want = False; return self.said()
        if on and self.en is None:
            self.state = "loading"; self.said(); await self.loop.run_in_executor(None, self.load); on = self.want  # it may have been switched back while loading
            if not self.busy or self.voice is None: return
        if self.en and on != self.on:
            self.on = on; self.chat = Chat(); self.typed(False); self.en.start([[q["written"], q["reading"], q["english"]] for q in library.names()]) if on else self.en.stop()
        self.said()
    def said(self): self.send(dict(type="mode", english=self.on, state=self.state, note=self.note if self.state == "failed" else ""))
    def key(self, what):
        if what == "hush": self.en and self.en.hush()
        elif self.loop: asyncio.run_coroutine_threadsafe(self.turn(not (self.want if self.state == "loading" else self.on)), self.loop)
    def named(self): self.en and self.en.call([[q["written"], q["reading"], q["english"]] for q in library.names()])
talk = Talk(); maker = Maker(lambda: talk.busy, card)

def preload():
    """Prepare the most recent voice in the background, so the first start is quick."""
    if os.environ.get("VOX_PRELOAD", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        voices = library.all()
        if not voices:
            return
        t = time.perf_counter()
        talk.engine(str(voices[0]["id"]), "fast")
        print(f"[VOX Air] prepared voice {voices[0].get('name', '')} in {time.perf_counter() - t:.1f}s", flush=True)
    except Exception as e:
        print(f"[VOX Air] preload skipped: {type(e).__name__}: {e}", flush=True)

async def ws(w):
    """Text frames carry commands, binary frames 48 kHz mono 16-bit audio in both directions. In English mode the microphone never reaches the output."""
    await w.accept()
    for _ in range(30):  # the page's last connection may still be ending
        if not talk.busy: break
        await asyncio.sleep(.05)
    if talk.busy: await w.send_json(dict(type="error", message="別のタブで使用中です。")); return await w.close()
    talk.busy = True; events = asyncio.Queue(); talk.pages.add(events); on_voice = lambda f, *a: talk.loop.run_in_executor(talk.work, f, *a)
    async def follow():
        while True: await w.send_json(await events.get())
    inbox, held, gone = asyncio.Queue(), [0], asyncio.Event()  # messages are taken in at once, so that sound that piled up can be seen and left out instead of being late for ever
    async def read():
        try:
            while True:
                m = await w.receive(); held[0] += len(m.get("bytes") or b"") // 2; inbox.put_nowait(m)
                if m["type"] == "websocket.disconnect": return gone.set()
        except Exception: gone.set(); inbox.put_nowait(dict(type="websocket.disconnect"))
    reader, follower = asyncio.create_task(read()), asyncio.create_task(follow()); engine = stream = None; waiting, times, failed, was, slow, late = np.zeros(0, "<i2"), [], [], False, 0, False
    try:
        while True:
            m = await inbox.get(); held[0] -= len(m.get("bytes") or b"") // 2
            if gone.is_set(): return
            if m.get("text"):
                q = json.loads(m["text"]); kind = q.get("type")
                if kind == "voice":
                    if talk.state == "failed": talk.state = "off"  # an old failure is not news at the next start
                    await w.send_json(dict(type="loading")); engine = await on_voice(talk.engine, str(q.get("id")), q["timing"] if q.get("timing") in ("steady", "fast", "instant") else "fast")
                    if stream is None: stream = await on_voice(talk.C.Stream, engine)
                    else: stream.settings["key"] = None; await on_voice(stream.attach, engine)
                    waiting, times, slow, late = waiting[:0], [], 0, held[0] > 0; await w.send_json(dict(type="ready", block=engine.block, lag=engine.t.lag_ms, key=stream.key)); talk.said()
                elif kind == "set" and stream is not None:
                    try: k = checked(q)
                    except ValueError as e: await w.send_json(dict(type="error", message=f"設定の値が正しくありません（{e}）。")); continue
                    await on_voice(lambda: stream.set(**k))
                elif kind == "mode": asyncio.create_task(talk.turn(bool(q.get("english"))))
                elif kind == "hush": talk.en and talk.en.hush()
                elif kind == "chatbox": talk.boxed = bool(q.get("on"))
                elif kind == "ping": await w.send_json(dict(type="pong", t=q.get("t")))
            elif m.get("bytes") and stream is not None:
                waiting = np.concatenate([waiting, np.frombuffer(m["bytes"][:len(m["bytes"]) // 2 * 2], "<i2")])
                late = not talk.on and (held[0] > 0 if late else held[0] > max(19200, 2 * engine.block))
                if late and (n := len(waiting) // engine.block): waiting = waiting[n * engine.block:]; await w.send_json(dict(type="skipped", blocks=n))
                while len(waiting) >= engine.block and not gone.is_set():
                    x, waiting = waiting[:engine.block].astype(np.float32) / 32768, waiting[engine.block:]; t = time.perf_counter()
                    if talk.on and talk.en: talk.en.feed(x); y = talk.en.take(engine.block); was = True
                    else:
                        if was: await on_voice(stream.attach, engine); was = False
                        try: y = await on_voice(engine.process, stream, x)
                        except Exception:  # one bad block must not end the conversation
                            failed = [f for f in failed if t - f < 10] + [t]
                            if len(failed) > 3: raise
                            traceback.print_exc(); await on_voice(stream.attach, engine); y = np.zeros(engine.block, np.float32)
                    times.append((time.perf_counter() - t) * 1000); await w.send_bytes(np.clip(y * 32768, -32768, 32767).astype("<i2").tobytes())
                    if len(times) >= 25 if engine.short else len(times) >= 10:
                        ld = stream.loudness; mid = float(np.median(times)); slow = slow + 1 if mid > engine.block / 48 * .85 and not talk.on else 0
                        await w.send_json(dict(type="stats", ms=round(mid, 1), worst=round(max(times), 1), slow=slow >= 3, usual=round(ld.usual, 1) if ld and ld.usual is not None and ld.heard > 500 and not talk.on else None)); times = []
    except WebSocketDisconnect: pass
    except Exception as e:
        if not (isinstance(e, RuntimeError) and any(k in str(e) for k in ("disconnect", "close message"))): isinstance(e, library.Problem) or traceback.print_exc(); await sorry(w, plain(e))
    finally:
        reader.cancel(); follower.cancel(); talk.pages.discard(events); talk.busy = False
        if talk.on: talk.on = False; talk.en.stop(); talk.typed(False)
async def sorry(w, text):
    try: await w.send_json(dict(type="error", message=text)); await w.close()
    except Exception: pass
async def they(w):
    """The others' voices from the page, 16 kHz mono 16-bit; only turned into subtitles, never kept."""
    await w.accept()
    if LINUX:
        try: await w.send_json(dict(type="error", message=LINUX_ENGLISH)); await w.close(4001)
        except Exception: pass
        return
    if not talk.en: return await w.close(4001)
    talk.en.listen(True)
    try:
        while True: talk.en.overhear(np.frombuffer(await w.receive_bytes(), "<i2").astype(np.float32) / 32768)
    except (WebSocketDisconnect, KeyError, RuntimeError): pass
    finally: talk.en.listen(False)

def everything():
    e = data.state()
    if LINUX: e = dict(e, linux=True, have=False, busy=False, note=LINUX_ENGLISH)
    return dict(version=VERSION, gpu=card(), job=maker.job(), voices=library.all(), live=talk.busy, make=maker.state(), f9=talk.f9, english=e, linux=LINUX)  # the job before the voices: a finished one is in the list by then
async def state(r): return JSONResponse(await asyncio.to_thread(everything))
async def english(r):
    """The English mode's data: fetch it, or stop fetching."""
    if LINUX: raise library.Problem(LINUX_ENGLISH)
    if r.method == "GET": return JSONResponse(data.state())
    data.start() if r.method == "POST" else data.stop(); return JSONResponse(data.state())
async def take(r, f, most):
    n = 0
    with open(f, "wb") as out:
        async for b in r.stream():
            n += len(b)
            if n > most: raise library.Problem("ファイルが大きすぎます。")
            await asyncio.to_thread(out.write, b)
async def add(r):
    """A voice as a ZIP, or the pack for learning voices."""
    f = library.HOME / f"in-{os.urandom(4).hex()}.part"
    try:
        await take(r, f, 1500 << 20)
        if not zipfile.is_zipfile(f): raise library.Problem("ZIPを読めませんでした。壊れているかもしれないので、もう一度ダウンロードしてください。")
        if await asyncio.to_thread(is_pack, f):
            if LINUX: raise library.Problem(LINUX_MAKER)
            await asyncio.to_thread(maker.install, f); return JSONResponse(dict(pack=True))
        return JSONResponse(dict(id=await asyncio.to_thread(library.add, f)))
    except OSError: raise library.Problem("声を保存できませんでした。ディスクの空きを確かめてください。") from None
    finally: f.unlink(missing_ok=True)
async def parts(r):
    if LINUX: raise library.Problem(LINUX_MAKER)
    return JSONResponse(await asyncio.to_thread(maker.fetch, r.method == "POST"))
async def recording(r):
    """A WAV of the voice to be learned."""
    if LINUX: raise library.Problem(LINUX_MAKER)
    f = maker.place()
    try: await take(r, f, 300 << 20); return JSONResponse(await asyncio.to_thread(maker.check, f))
    except OSError: raise library.Problem("音声を保存できませんでした。ディスクの空きを確かめてください。") from None
    finally: f.unlink(missing_ok=True)
async def learn(r):
    if LINUX: raise library.Problem(LINUX_MAKER)
    try: q = await r.json()
    except ValueError: q = None
    if not isinstance(q, dict): raise library.Problem("登録を始められませんでした。")
    return JSONResponse(dict(id=await asyncio.to_thread(maker.new, q)))
async def job(r):
    if LINUX: raise library.Problem(LINUX_MAKER)
    return JSONResponse(await asyncio.to_thread(maker.act, r.path_params["what"]))
async def names(r): return JSONResponse(library.names() if r.method == "GET" else await kept(r))
async def kept(r):
    try: q = library.keep_names(await r.json())
    except ValueError: raise library.Problem("名前を読めませんでした。") from None
    talk.named(); return q
async def voice(r):
    vid = r.path_params["vid"]
    if r.method == "PATCH": return JSONResponse(library.change(vid, await r.json()))
    if talk.voice and talk.voice.info["id"] == vid:
        if talk.busy: raise library.Problem("使用中の声は消せません。先に停止してください。")
        talk.voice = None; talk.engines = {}
    library.delete(vid); return JSONResponse({})
async def sample(r):
    f = library.folder(r.path_params["vid"]) / "sample.wav"
    return FileResponse(f, media_type="audio/wav") if f.is_file() else JSONResponse(dict(detail="この声には見本がありません。"), 404)
async def problem(r, e): return JSONResponse(dict(detail=str(e)), 400)

class Guard:
    """Only this PC, only this page; and nothing on the page may load from elsewhere."""
    HEAD = [(b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"), (b"content-security-policy", b"default-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'")]
    def __init__(self, app): self.app = app
    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan": return await self.app(scope, receive, send)
        h = {k: v.decode("latin1") for k, v in scope["headers"]}; o = h.get(b"origin")
        if h.get(b"host") not in HOSTS or o is not None and o.split("://")[-1] not in HOSTS:
            if scope["type"] == "websocket": await receive(); return await send({"type": "websocket.close", "code": 4403})
            return await JSONResponse(dict(detail="このPCからしか使えません。"), 403)(scope, receive, send)
        async def out(m):
            if m["type"] == "http.response.start": m = {**m, "headers": [*m["headers"], *self.HEAD]}
            await send(m)
        await self.app(scope, receive, out)

import contextlib
@contextlib.asynccontextmanager
async def life(app):
    talk.loop = asyncio.get_running_loop(); talk.f9 = vrchat.keys(talk.key); threading.Thread(target=talk.watch, daemon=True).start(); b = asyncio.create_task(talk.beat())
    if LINUX:
        threading.Thread(target=preload, name="preload", daemon=True).start()
    virtual = None
    if LINUX and not os.environ.get("VOX_VIRTUAL_MIC_MANAGED"):
        try:
            import linux_audio
            virtual = await asyncio.to_thread(linux_audio.ensure)
        except Exception: virtual = None
    try: yield
    finally:
        b.cancel()
        if virtual is not None:
            try:
                import linux_audio
                await asyncio.to_thread(linux_audio.release, virtual)
            except Exception: pass
app = Guard(Starlette(routes=[Route("/api/state", state), Route("/api/names", names, methods=["GET", "PUT"]), Route("/api/english", english, methods=["GET", "POST", "DELETE"]), Route("/api/voices", add, methods=["POST"]), Route("/api/make/data", parts, methods=["POST", "DELETE"]), Route("/api/make/recording", recording, methods=["POST"]), Route("/api/make", learn, methods=["POST"]), Route("/api/make/{what}", job, methods=["POST"]), Route("/api/voices/{vid}", voice, methods=["PATCH", "DELETE"]), Route("/api/voices/{vid}/sample.wav", sample),
    WebSocketRoute("/ws", ws), WebSocketRoute("/they", they), Mount("/", StaticFiles(directory=os.path.join(HERE, "web"), html=True))], exception_handlers={library.Problem: problem}, lifespan=life))
def child(p):
    """The server itself. It ends when its parent does."""
    HOSTS.update({f"127.0.0.1:{p}", f"localhost:{p}"}); threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()
    try: uvicorn.run(app, host="127.0.0.1", port=p, log_level="warning", ws_max_size=2 ** 20)
    except Exception: traceback.print_exc(); sys.stdout.flush(); sys.stderr.flush(); os._exit(1)
    finally: sys.stdout.flush(); os._exit(0)  # the graphics driver's own clean-up may stumble at the end
if __name__ == "__main__": child(PORT)  # started by start.py
