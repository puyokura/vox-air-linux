#!/usr/bin/env bash
# Prepare the local Python 3.12 runtime for the Linux port of VOX Air.
# Everything is installed under the repository's ignored .venv/ (and .tools/).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv が見つかりません。先に uv をインストールしてください: https://docs.astral.sh/uv/" >&2
  exit 1
fi

mkdir -p "$ROOT/.tools"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$ROOT/.tools/python}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$ROOT/.tools/uv-cache}"

if [ ! -x "$ROOT/.venv/bin/python" ] || ! "$ROOT/.venv/bin/python" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)' >/dev/null 2>&1; then
  uv venv --python 3.12 "$ROOT/.venv"
fi

PY="$ROOT/.venv/bin/python"
uv pip install --python "$PY" \
  numpy==2.3.5 soxr==1.2.0 starlette==1.11.2 uvicorn==0.58.0 websockets==17.4 \
  anyio==4.17.0 h11==0.16.0 click==8.5.1 idna==3.22 colorama==0.4.6 \
  typing_extensions==4.16.0 num2words==0.5.14

# PyTorch for CUDA 12.8 (needed by the RTX 50 series). If no NVIDIA GPU is present,
# VOX Air automatically falls back to CPU at runtime.
uv pip install --python "$PY" --index-url https://download.pytorch.org/whl/cu128 \
  torch==2.8.0+cu128 torchaudio==2.8.0+cu128

uv pip install --python "$PY" \
  transformers==4.57.6 safetensors==0.8.0 librosa==0.11.0 scipy==1.17.1 \
  soundfile==0.14.0 psutil==7.2.2

echo "Linux runtime is ready: $PY"
