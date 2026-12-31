"""Best-effort PipeWire/PulseAudio virtual microphone for the Linux port.

Creates a null sink named `vox` (output `VOX_Air`) and a remapped source named `vox_mic`
(input `VOX_Air_Mic`) that carries the converted sound. The remap is a normal microphone for
applications that do not list monitor sources. Every failure is reported and ignored so
headless or audio-less systems can still start VOX Air.
"""
import os
import re
import shutil
import subprocess
import sys

SINK = "vox"
MIC = "vox_mic"


def _say(message):
    print(f"[VOX Air] {message}", file=sys.stderr, flush=True)


def _pactl(*args, timeout=5):
    exe = shutil.which("pactl")
    if not exe:
        raise FileNotFoundError("pactl")
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout)


def _modules(kind, field, value):
    r = _pactl("list", "short", "modules")
    if r.returncode != 0:
        return []
    found = []
    pattern = re.compile(rf"(?:^|\s){re.escape(field)}={re.escape(value)}(?:\s|$)")
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] == kind and pattern.search(parts[2]):
            mid = parts[0].strip()
            if mid.isdigit():
                found.append(mid)
    return found


def _unload(module_id):
    try:
        r = _pactl("unload-module", str(module_id))
        return r.returncode == 0
    except Exception:
        return False


def ensure(sink=SINK, mic=MIC):
    """Create the null sink and remapped microphone, returning their module ids, or None."""
    if os.environ.get("VOX_VIRTUAL_MIC", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    try:
        if not shutil.which("pactl"):
            _say(f"pactl が見つからないため、仮想マイク {sink} を作りませんでした。")
            return None
        for old in _modules("module-remap-source", "source_name", mic):  # clean up after an unclean exit
            _unload(old)
        for old in _modules("module-null-sink", "sink_name", sink):
            _unload(old)
        r = _pactl(
            "load-module", "module-null-sink",
            f"sink_name={sink}",
            "sink_properties=device.description=VOX_Air",
            timeout=10,
        )
        if r.returncode != 0:
            detail = (r.stderr or r.stdout).strip()
            _say(f"仮想マイク {sink} を作れませんでした（{detail or 'pactl failed'}）。")
            return None
        lines = [line.strip() for line in r.stdout.splitlines() if line.strip()]
        if not lines or not lines[-1].isdigit():
            _say(f"仮想マイク {sink} の作成結果を読めませんでした（{r.stdout.strip()!r}）。")
            return None
        created = [lines[-1]]
        r = _pactl(
            "load-module", "module-remap-source",
            f"master={sink}.monitor",
            f"source_name={mic}",
            "source_properties=device.description=VOX_Air_Mic",
            timeout=10,
        )
        if r.returncode != 0:
            detail = (r.stderr or r.stdout).strip()
            _say(f"仮想マイク {mic} を作れませんでした（{detail or 'pactl failed'}）。")
        else:
            lines = [line.strip() for line in r.stdout.splitlines() if line.strip()]
            if lines and lines[-1].isdigit():
                created.append(lines[-1])
            else:
                _say(f"仮想マイク {mic} の作成結果を読めませんでした（{r.stdout.strip()!r}）。")
        return created
    except Exception as e:
        _say(f"仮想マイク {sink} を用意できませんでした（{type(e).__name__}: {e}）。")
        return None


def release(module_ids):
    """Remove modules created by ensure(); safe to call with None or twice."""
    if module_ids is None:
        return
    if isinstance(module_ids, (str, int)):
        module_ids = [module_ids]
    for module_id in reversed(list(module_ids)):
        if module_id is not None:
            _unload(str(module_id))
