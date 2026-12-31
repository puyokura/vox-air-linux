"""Best-effort PipeWire/PulseAudio virtual microphone for the Linux port.

Creates a null sink named `vox` (its monitor source is `vox.monitor`) through `pactl`, which
works on both PulseAudio and PipeWire's Pulse compatibility layer. Every failure is reported
and ignored so headless or audio-less systems can still start VOX Air.
"""
import os
import re
import shutil
import subprocess
import sys

SINK = "vox"


def _say(message):
    print(f"[VOX Air] {message}", file=sys.stderr, flush=True)


def _pactl(*args, timeout=5):
    exe = shutil.which("pactl")
    if not exe:
        raise FileNotFoundError("pactl")
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout)


def _existing():
    r = _pactl("list", "short", "modules")
    if r.returncode != 0:
        return []
    found = []
    pattern = re.compile(rf"(?:^|\s)sink_name={re.escape(SINK)}(?:\s|$)")
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] == "module-null-sink" and pattern.search(parts[2]):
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


def ensure():
    """Create the null sink and return its module id, or None when unavailable."""
    if os.environ.get("VOX_VIRTUAL_MIC", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    try:
        if not shutil.which("pactl"):
            _say("pactl が見つからないため、仮想マイク vox を作りませんでした。")
            return None
        for old in _existing():  # clean up a sink left behind by an unclean exit
            _unload(old)
        r = _pactl(
            "load-module", "module-null-sink",
            f"sink_name={SINK}",
            "sink_properties=device.description=VOX_Air",
            timeout=10,
        )
        if r.returncode != 0:
            detail = (r.stderr or r.stdout).strip()
            _say(f"仮想マイク {SINK} を作れませんでした（{detail or 'pactl failed'}）。")
            return None
        lines = [line.strip() for line in r.stdout.splitlines() if line.strip()]
        if not lines or not lines[-1].isdigit():
            _say(f"仮想マイク {SINK} の作成結果を読めませんでした（{r.stdout.strip()!r}）。")
            return None
        return lines[-1]
    except Exception as e:
        _say(f"仮想マイク {SINK} を用意できませんでした（{type(e).__name__}: {e}）。")
        return None


def release(module_id):
    """Remove the null sink created by ensure(); safe to call with None or twice."""
    if module_id is not None:
        _unload(str(module_id))
