#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

OFFLINE=0
DEV=0
for arg in "$@"; do
  case "$arg" in
    --offline) OFFLINE=1 ;;
    --dev) DEV=1 ;;
  esac
done

EXTRA_ARGS=(--no-dev)
if [ "$DEV" -eq 1 ]; then
  EXTRA_ARGS=(--extra dev --extra bench)
fi

echo "=== waler.21 Setup ($ROOT) ==="
if ! command -v uv >/dev/null 2>&1; then
  if [ "$OFFLINE" -eq 1 ]; then
    echo "Error: uv is required for offline setup." >&2
    exit 1
  fi
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

if [ "$OFFLINE" -eq 1 ] || { [ -d "$ROOT/wheelhouse" ] && ls "$ROOT/wheelhouse"/*.whl >/dev/null 2>&1; }; then
  uv sync --python 3.12 --locked --offline --find-links "$ROOT/wheelhouse" "${EXTRA_ARGS[@]}"
  "$ROOT/.venv/bin/python" -m waler21 verify-models
else
  uv sync --python 3.12 --locked "${EXTRA_ARGS[@]}"
  "$ROOT/.venv/bin/python" -m waler21 download-models
fi

bash "$ROOT/scripts/posix/doctor.sh"
if [ -x "$ROOT/.venv/bin/pytest" ]; then
  "$ROOT/.venv/bin/pytest" -q
fi
echo "Tip (Linux X11/Wayland & macOS): bind PrintScreen in Desktop Shortcuts to: $ROOT/.venv/bin/waler21 trigger"
