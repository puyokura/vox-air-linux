"""VRChat on this PC: the English in the chatbox (OSC, 127.0.0.1:9000), and on Windows F9 to switch the language and Ctrl+F9 to stop the voice."""
import os, socket, threading
pad = lambda b: b + b"\0" * (4 - len(b) % 4)
class Chatbox:
    def __init__(self, port=9000): self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.to = ("127.0.0.1", port)
    def send(self, b):
        try: self.s.sendto(b, self.to)
        except OSError: pass
    def show(self, text): self.send(pad(b"/chatbox/input") + pad(b",sTF") + pad(text.encode()))
    def typing(self, on): self.send(pad(b"/chatbox/typing") + pad(b",T" if on else b",F"))
def keys(pressed):
    """Calls pressed("toggle") or pressed("hush"), also while VRChat is in front. True if F9 could be taken."""
    if os.name != "nt": return False
    import ctypes; from ctypes import wintypes; u = ctypes.windll.user32; got, ok = threading.Event(), []
    def run():
        ok.append(bool(u.RegisterHotKey(None, 1, 0x4000, 0x78))); u.RegisterHotKey(None, 2, 0x4002, 0x78); got.set(); m = wintypes.MSG()
        while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
            if m.message == 0x0312: pressed("toggle" if m.wParam == 1 else "hush")
    threading.Thread(target=run, daemon=True).start(); got.wait(2); return bool(ok and ok[0])
