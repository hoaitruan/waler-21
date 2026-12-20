#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if [ ! -d "$ROOT/wheelhouse" ]; then
  echo "Error: ./wheelhouse not found. Run backup.sh on the source machine first." >&2
  exit 1
fi

bash "$ROOT/scripts/posix/setup.sh" --offline
