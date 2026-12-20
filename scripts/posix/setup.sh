#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

OFFLINE=0
for arg in "$@"; do
  case "$arg" in
    --offline) OFFLINE=1 ;;
  esac
done

echo "=== SnapText Setup ($ROOT) ==="
if ! command -v uv >/dev/null 2>&1; then
  if [ "$OFFLINE" -eq 1 ]; then
    echo "Error: uv is required for offline setup." >&2
    exit 1
  fi
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

if [ "$OFFLINE" -eq 1 ] || { [ -d "$ROOT/wheelhouse" ] && ls "$ROOT/wheelhouse"/*.whl >/dev/null 2>&1; }; then
  uv sync --python 3.12 --locked --offline --find-links "$ROOT/wheelhouse" --extra dev --extra bench
  "$ROOT/.venv/bin/python" -m snaptext verify-models
else
  uv sync --python 3.12 --locked --extra dev --extra bench
  "$ROOT/.venv/bin/python" -m snaptext download-models
fi

bash "$ROOT/scripts/posix/doctor.sh"
"$ROOT/.venv/bin/pytest" -q
