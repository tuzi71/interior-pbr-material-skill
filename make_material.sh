#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PY_CMD="python3"
if ! command -v "$PY_CMD" >/dev/null 2>&1; then
  PY_CMD="python"
fi

if ! "$PY_CMD" -c "import numpy, PIL" >/dev/null 2>&1; then
  echo "[First run] Installing lightweight dependencies (numpy, Pillow)..."
  "$PY_CMD" -m pip install -r requirements.txt
fi

if [ $# -ge 1 ]; then
  "$PY_CMD" scripts/quick_forge.py "$1"
else
  "$PY_CMD" scripts/quick_forge.py
fi
