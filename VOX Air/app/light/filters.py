"""Stands in for the three scipy.signal functions VOX Air's clean-up steps use (scipy alone takes tens of MB)."""
import json, os, sys, types, numpy as np
KNOWN = {}; HERE = os.path.dirname(os.path.abspath(__file__)); part = None
def butter(n, w, kind="low", fs=None, output="ba"): return np.array(KNOWN[json.dumps([n, w if isinstance(w, (int, float)) else list(w), kind, fs])])
def _d(x): return np.ascontiguousarray(x, np.float64)
def sosfilt(sos, x, zi): x, z = _d(x), _d(zi).copy(); y = np.empty_like(x); part.l.fx_sos(_d(sos), len(sos), x, len(x), z, y); return y, z
def lfilter(b, a, x, zi): x, z = _d(x), _d(zi).copy(); y = np.empty_like(x); part.l.fx_pole(float(b[0]), float(a[1]), x, len(x), z, y); return y, z
def install(nets, stand_in=True):
    """nets: lib.Nets, which holds the native loops. stand_in: also take scipy's place."""
    global part; import ctypes as c, lib; part = nets.p; part.l.fx_sos.argtypes = [lib.D, c.c_int, lib.D, c.c_int, lib.D, lib.D]; part.l.fx_sos.restype = None; part.l.fx_pole.argtypes = [c.c_double, c.c_double, lib.D, c.c_int, lib.D, lib.D]; part.l.fx_pole.restype = None
    from voxlight import index_np; U = np.ctypeslib.ndpointer(np.uint16, flags="C"); part.l.fx_index.argtypes = [lib.F, lib.F, c.c_int, lib.F, lib.F, c.c_int, c.c_int, U, lib.I, c.c_int, c.c_int, c.c_int, lib.F]; index_np.native = part if part.l.fx_can() else None
    if not stand_in: return
    KNOWN.update(json.load(open(os.path.join(HERE, "filters.json")))); m = types.ModuleType("scipy"); s = types.ModuleType("scipy.signal"); s.butter, s.sosfilt, s.lfilter = butter, sosfilt, lfilter; m.signal = s; sys.modules["scipy"], sys.modules["scipy.signal"] = m, s
if __name__ == "__main__":
    from scipy.signal import butter as B; json.dump({json.dumps([n, w, k, 48000]): B(n, w, k, fs=48000, output="sos").tolist() for n, w, k in ((2, [120, 7000], "bandpass"), (2, 1000, "highpass"), (4, [90, 900], "bandpass"))}, open(os.path.join(HERE, "filters.json"), "w"))
