#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

DEST=""
DRY_RUN=0
SKIP_WHEELHOUSE=0
DEV=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --to) DEST="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --skip-wheelhouse) SKIP_WHEELHOUSE=1; shift ;;
    --dev) DEV=1; shift ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

if [ -z "$DEST" ]; then
  echo "Usage: backup.sh --to <SSD_PATH> [--dry-run] [--skip-wheelhouse]" >&2
  exit 1
fi

if [ "$SKIP_WHEELHOUSE" -eq 0 ] && [ "$DRY_RUN" -eq 0 ]; then
  mkdir -p "$ROOT/wheelhouse"
  REQ_TMP="$(mktemp)"
  if [ "$DEV" -eq 1 ]; then
    uv export --locked --no-hashes --extra dev --extra bench -o "$REQ_TMP"
  else
    uv export --locked --no-hashes --no-dev -o "$REQ_TMP"
  fi
  "$ROOT/.venv/bin/python" -m pip download -r "$REQ_TMP" -d "$ROOT/wheelhouse" --python-version 3.12 --only-binary=:all:
  rm -f "$REQ_TMP"
fi

RSYNC_FLAGS=(-av --delete --exclude='.venv' --exclude='venv' --exclude='__pycache__' --exclude='.pytest_cache' --exclude='.ruff_cache' --exclude='build' --exclude='dist' --exclude='.git' --exclude='data/secrets.json')
if [ "$DRY_RUN" -eq 1 ]; then
  RSYNC_FLAGS+=(--dry-run)
fi

mkdir -p "$DEST"
rsync "${RSYNC_FLAGS[@]}" "$ROOT/" "$DEST/"
