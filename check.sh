#!/usr/bin/env bash
# check.sh — unified verification gate: backend tests + frontend tests + typecheck
# Completion standard for any agent or human touching this repo: all three green.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Prefer the project venv (pinned deps); fall back to system python.
BACKEND_PYTHON="$ROOT_DIR/backend/.venv/bin/python"
[ -x "$BACKEND_PYTHON" ] || BACKEND_PYTHON=python

echo "── backend import-parity ──"
(cd "$ROOT_DIR/backend" && "$BACKEND_PYTHON" scripts/check_imports.py)

echo "── backend pytest ──"
(cd "$ROOT_DIR/backend" && "$BACKEND_PYTHON" -m pytest -q)

echo "── frontend vitest ──"
(cd "$ROOT_DIR/frontend" && npx vitest run)

echo "── frontend vue-tsc ──"
(cd "$ROOT_DIR/frontend" && npx vue-tsc -b --force)

echo "All checks passed."
