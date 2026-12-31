"""What the user starts: finds a port, shows the page and keeps the server (serve.py) running. start.py [PORT]"""
import json, os, socket, subprocess, sys, time, urllib.request, webbrowser
HERE = os.path.dirname(os.path.abspath(__file__)); VERSION = "0.2"; PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765

def door():
    """A free port. If VOX Air is open already, only its page is shown again."""
    for p in range(PORT, PORT + 10):
        s = socket.socket()
        try:
            if os.name == "nt": s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else: s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", p)); return p, s
        except OSError:
            s.close()
            try:
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{p}/api/state", timeout=2) as r: ours = "voices" in json.loads(r.read())
            except Exception: ours = False
            if ours: return p, None
    return None, None
def main():
    """Finds a port, shows the page, and starts the server again if it breaks down."""
    p, s = door(); show = lambda: None if os.environ.get("VOX_NO_BROWSER") or os.environ.get("VOX_HOST") else webbrowser.open(f"http://127.0.0.1:{p}")
    if p is None: print("空いているポートがありませんでした。PCを再起動してから、もう一度開いてください。", flush=True); return 1
    if s is None: print("VOX Airはもう開いています。ブラウザーに表示します。", flush=True); show(); time.sleep(3); return 0
    s.close(); print(f"VOX Air {VERSION}: http://127.0.0.1:{p}\nこの画面は開いたままにしてください。閉じるとVOX Airが終了します。", flush=True); fell = []; shown = False
    virtual = None; linux = sys.platform.startswith("linux")
    if linux:
        try:
            import linux_audio, signal
            def stop(signum, frame): raise KeyboardInterrupt()
            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
            os.environ["VOX_VIRTUAL_MIC_MANAGED"] = "1"
            virtual = linux_audio.ensure()
            if virtual is not None: print("仮想マイク（vox / VOX_Air_Mic）を用意しました。", flush=True)
        except Exception:
            virtual = None
    try:
        while True:
            c = subprocess.Popen([sys.executable, *(["-s"] if sys.flags.no_user_site else []), os.path.join(HERE, "serve.py"), str(p)], stdin=subprocess.PIPE)
            try:
                if not shown:
                    for _ in range(100):
                        try: socket.create_connection(("127.0.0.1", p), 1).close(); shown = True; show(); break
                        except OSError:
                            if c.poll() is not None: break
                            time.sleep(.1)
                r = c.wait()
            except KeyboardInterrupt:
                c.kill()
                try: c.wait(timeout=5)
                except Exception: pass
                return 0
            if r == 0: return 0
            fell = [t for t in fell if time.time() - t < 300] + [time.time()]
            if len(fell) > 3: print("何度も止まったため終了します。グラフィックドライバーを更新し、PCを再起動してから、もう一度試してください。", flush=True); return 1
            print("VOX Airを再起動しています。", flush=True)
    finally:
        if linux and virtual is not None:
            try:
                import linux_audio
                linux_audio.release(virtual)
            except Exception:
                pass
if __name__ == "__main__": sys.exit(main())
