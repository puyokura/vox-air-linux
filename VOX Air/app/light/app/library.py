"""Voices in voices/<id>/ (voice.json, model.safetensors, index.npy, sample.wav) and the names the user registered."""
import json, os, re, shutil, struct, time, uuid, zipfile
import numpy as np
from pathlib import Path
HOME = Path(os.environ.get("VOX_HOME", "")); VOICES, NAMES = HOME / "voices", HOME / "names.json"
class Problem(Exception): """Something the user can fix; the text is shown on the page."""
def write(file, data):
    part = file.with_name(f"{file.stem}.{uuid.uuid4().hex[:6]}.part"); part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for i in range(20):  # on Windows a virus scanner may hold the old file for a moment
        try: return os.replace(part, file)
        except PermissionError:
            if i == 19: part.unlink(missing_ok=True); raise Problem("保存できませんでした。VOX Airを、デスクトップなど書き込める場所に置いてください。") from None
            time.sleep(.05)
def folder(vid):
    if not re.fullmatch(r"[0-9a-f]{12}", str(vid)): raise Problem("声が見つかりません。")
    return VOICES / vid
def read(vid):
    try: return json.loads((folder(vid) / "voice.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): raise Problem("声が見つかりません。") from None
def all():
    out = []
    for f in VOICES.glob("*/voice.json"):
        try: out.append(read(f.parent.name))
        except Problem: pass
    return sorted(out, key=lambda v: v.get("created", 0), reverse=True)
def change(vid, q):
    v = read(vid)
    if "name" in q:
        name = re.sub(r"[\x00-\x1f\x7f]", "", str(q["name"])).strip()[:40]
        if not name: raise Problem("声の名前を入れてください。")
        v["name"] = name
    if "pitch" in q:
        if type(q["pitch"]) is not int or not -24 <= q["pitch"] <= 24: raise Problem("声の高さは-24から+24の間にしてください。")
        v["pitch"] = q["pitch"]
    write(folder(vid) / "voice.json", v); return v
PARTS = {"voice.json": 1 << 16, "model.safetensors": 700 << 20, "index.npy": 700 << 20, "sample.wav": 60 << 20}
def tidy(src, out):
    """A voice's network as this program reads it: without the half that is only needed for learning."""
    with open(src, "rb") as a:
        n = struct.unpack("<Q", a.read(8))[0]
        if n > 1 << 24: raise ValueError("header")
        h = json.loads(a.read(n)); at = 8 + n; keep, pos = {}, 0
        for k, v in h.items():
            if k == "__metadata__" or k.startswith("enc_q") or v["dtype"] not in ("F32", "F16"): continue
            s = v["data_offsets"][1] - v["data_offsets"][0]; keep[k] = (dict(dtype=v["dtype"], shape=v["shape"], data_offsets=[pos, pos + s]), v["data_offsets"][0], s); pos += s
        if "emb_g.weight" not in keep or not any(k.startswith("dec.") for k in keep): raise ValueError("not a voice")
        j = json.dumps({k: v[0] for k, v in keep.items()}).encode(); j += b" " * (-len(j) % 8)
        with open(out, "wb") as b:
            b.write(struct.pack("<Q", len(j)) + j)
            for _, start, s in keep.values():
                a.seek(at + start); d = a.read(s)
                if len(d) != s: raise ValueError("short")
                b.write(d)
def add(file):
    """A voice from a ZIP with voice.json, model.safetensors and index.npy in it, as VOX Air makes them. Returns its id."""
    VOICES.mkdir(parents=True, exist_ok=True); part = VOICES / f"part-{uuid.uuid4().hex[:6]}"; part.mkdir()
    try:
        with zipfile.ZipFile(file) as z:
            for i in z.infolist():
                name = i.filename.replace("\\", "/").split("/")[-1]
                if name in PARTS and not i.is_dir() and not (part / name).exists():
                    if i.file_size > PARTS[name]: raise ValueError(name)
                    with z.open(i) as a, open(part / name, "wb") as b: shutil.copyfileobj(a, b, 1 << 20)
        q = json.loads((part / "voice.json").read_text(encoding="utf-8")); x = np.load(part / "index.npy", mmap_mode="r", allow_pickle=False)
        if x.ndim != 2 or x.shape[1] != 768 or not 8 <= len(x) or x.dtype.kind != "f": raise ValueError("index")
        del x; tidy(part / "model.safetensors", part / "model.new"); os.replace(part / "model.new", part / "model.safetensors")
        p = q.get("pitch"); p = p if type(p) is int and -24 <= p <= 24 else 0; vid = str(q.get("id")); vid = vid if re.fullmatch(r"[0-9a-f]{12}", vid) and not (VOICES / vid).exists() else uuid.uuid4().hex[:12]
        name = re.sub(r"[\x00-\x1f\x7f]", "", str(q.get("name", ""))).strip()[:40] or "新しい声"; e, hz = q.get("english"), q.get("hz")
        write(part / "voice.json", dict(id=vid, name=name, created=int(time.time()), pitch=p, auto=p, **({"english": e} if type(e) is int and -24 <= e <= 24 else {}), **({"hz": hz} if type(hz) in (int, float) and 60 <= hz <= 500 else {}))); os.replace(part, VOICES / vid); return vid
    except (zipfile.BadZipFile, KeyError, ValueError, TypeError, AttributeError, struct.error, EOFError, FileNotFoundError, RuntimeError): raise Problem("声のファイルとして読めませんでした。VOX Airの声が入ったZIPを選んでください。") from None
    except OSError: raise Problem("声を保存できませんでした。ディスクの空きを確かめてください。") from None
    finally: shutil.rmtree(part, ignore_errors=True)
def delete(vid):
    read(vid); gone = VOICES / f"gone-{uuid.uuid4().hex[:6]}"
    try: os.replace(folder(vid), gone)  # all or nothing: Windows refuses while a file in it is open
    except OSError: raise Problem("この声はまだ使われています。VOX Airを一度閉じて、開き直してから消してください。") from None
    shutil.rmtree(gone, ignore_errors=True)
def names():
    """[{written, reading, english}]"""
    try: return [{k: str(q.get(k, ""))[:60] for k in ("written", "reading", "english")} for q in json.loads(NAMES.read_text(encoding="utf-8")) if q.get("written")]
    except (OSError, ValueError, AttributeError): return []
def keep_names(q):
    if not isinstance(q, list) or len(q) > 500: raise Problem("名前は500件までです。")
    clean = lambda t: re.sub(r"[\x00-\x1f\x7f;=|]", " ", str(t)).strip()[:60]
    out = [{k: clean(r.get(k, "")) for k in ("written", "reading", "english")} for r in q if isinstance(r, dict)]; write(NAMES, [r for r in out if r["written"]]); return names()
