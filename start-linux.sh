#!/usr/bin/env bash
# Start VOX Air on Linux. Usage: ./start-linux.sh [PORT] [--headless]
# --headless (or VOX_NO_BROWSER=1) serves without opening a browser.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

PORT=""
for arg in "$@"; do
  case "$arg" in
    --headless|--no-browser) export VOX_NO_BROWSER=1 ;;
    -h|--help)
      echo "使い方: ./start-linux.sh [PORT] [--headless]"
      echo "  PORT         待ち受けポート（既定 8765）"
      echo "  --headless   ブラウザーを開かずに起動する（VOX_NO_BROWSER=1 と同じ）"
      exit 0 ;;
    *[!0-9]*)
      echo "不明な引数です: $arg" >&2
      exit 2 ;;
    *)
      if [ -n "$PORT" ]; then echo "PORT は1つだけ指定してください。" >&2; exit 2; fi
      PORT="$arg" ;;
  esac
done

PY="$ROOT/.venv/bin/python"
need_setup() {
  [ -x "$PY" ] || return 0
  "$PY" - <<'PY'
import importlib, sys
need = ["numpy", "soxr", "starlette", "uvicorn", "websockets", "anyio", "h11",
        "click", "idna", "colorama", "num2words", "torch", "torchaudio",
        "transformers", "safetensors", "librosa", "scipy", "soundfile", "psutil"]
missing = []
for name in need:
    try:
        importlib.import_module(name)
    except Exception:
        missing.append(name)
raise SystemExit(1 if missing else 0)
PY
}

if ! need_setup; then
  echo "Linux用のPython環境がありません。setup-linux.sh を実行します。" >&2
  "$ROOT/setup-linux.sh"
fi

APP="$ROOT/VOX Air/app/light/app/start.py"
if [ ! -f "$APP" ]; then
  echo "VOX Air のファイルが見つかりません: $APP" >&2
  exit 1
fi

export PYTORCH_CUDA_ALLOC_CONF="${PYTORCH_CUDA_ALLOC_CONF:-expandable_segments:True}"

if [ -n "$PORT" ]; then
  exec "$PY" "$APP" "$PORT"
else
  exec "$PY" "$APP"
fi
