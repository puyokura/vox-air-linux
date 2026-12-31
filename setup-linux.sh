#!/usr/bin/env bash
# Prepare the local Python 3.12 runtime for the Linux port of VOX Air.
# Everything is installed under the repository's ignored .venv/ (and .tools/).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

mkdir -p "$ROOT/.tools"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$ROOT/.tools/python}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$ROOT/.tools/uv-cache}"
uv="$ROOT/.tools/uv"
if [ ! -x "$uv" ]; then
  if command -v uv >/dev/null 2>&1; then
    uv="$(command -v uv)"
  elif command -v curl >/dev/null 2>&1; then
    echo "uv を用意しています…"
    curl -LsSf https://astral.sh/uv/0.14.0/install.sh | env UV_UNMANAGED_INSTALL="$ROOT/.tools" sh >/dev/null
  elif command -v wget >/dev/null 2>&1; then
    echo "uv を用意しています…"
    wget -qO- https://astral.sh/uv/0.14.0/install.sh | env UV_UNMANAGED_INSTALL="$ROOT/.tools" sh >/dev/null
  else
    echo "uv を取得するために curl か wget が必要です。" >&2
    exit 1
  fi
fi
if [ ! -x "$uv" ]; then
  echo "uv を用意できませんでした。" >&2
  exit 1
fi

if [ ! -x "$ROOT/.venv/bin/python" ] || ! "$ROOT/.venv/bin/python" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)' >/dev/null 2>&1; then
  "$uv" venv --python 3.12 "$ROOT/.venv"
fi

PY="$ROOT/.venv/bin/python"
"$uv" pip install --python "$PY" \
  numpy==2.3.5 soxr==1.2.0 starlette==1.11.2 uvicorn==0.58.0 websockets==17.4 \
  anyio==4.17.0 h11==0.16.0 click==8.5.1 idna==3.22 colorama==0.4.6 \
  typing_extensions==4.16.0 num2words==0.5.14

# Choose the PyTorch build for this machine: CUDA 12.8 for RTX 50 / compute 7+,
# CUDA 12.6 for older NVIDIA cards, or CPU when no NVIDIA GPU is present.
cuda="cpu"
if command -v nvidia-smi >/dev/null 2>&1; then
  cap="$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | tr -d ' ')"
  if [ -n "$cap" ]; then
    major="${cap%%.*}"
    if [ "$major" -ge 7 ] 2>/dev/null; then cuda="cu128"; else cuda="cu126"; fi
  fi
fi
if [ "$cuda" = "cpu" ]; then
  echo "PyTorch (CPU) を入れています…"
else
  echo "PyTorch ($cuda) を入れています…"
fi
"$uv" pip install --python "$PY" --index-url "https://download.pytorch.org/whl/$cuda" \
  torch==2.8.0 torchaudio==2.8.0

"$uv" pip install --python "$PY" \
  transformers==4.57.6 safetensors==0.8.0 librosa==0.11.0 scipy==1.17.1 \
  soundfile==0.14.0 psutil==7.2.2

echo "Linux runtime is ready: $PY"
