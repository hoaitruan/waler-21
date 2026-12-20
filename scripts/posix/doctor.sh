#!/usr/bin/env bash
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

echo "=== SnapText Doctor ($ROOT) ==="
command -v python3 >/dev/null 2>&1 && echo "[OK] $(python3 --version)" || echo "[FAIL] python3 missing"
command -v uv >/dev/null 2>&1 && echo "[OK] $(uv --version)" || echo "[WARN] uv missing"

if [ -x "$ROOT/.venv/bin/python" ]; then
  "$ROOT/.venv/bin/python" -m snaptext verify-models
  "$ROOT/.venv/bin/python" -m snaptext status
else
  echo "[FAIL] .venv missing. Run scripts/posix/setup.sh"
fi

if [ "$(uname -s)" = "Darwin" ]; then
  echo "macOS note: grant Screen Recording & Accessibility permissions in System Settings -> Privacy & Security."
fi
