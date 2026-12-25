#!/usr/bin/env bash
# Start the Aegis backend and frontend for local development.
# Usage:
#   ./scripts/dev.sh            # install deps, migrate, seed, then run
#   ./scripts/dev.sh --run-only # skip setup and just run both servers

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"

RUN_ONLY=0
if [[ "${1:-}" == "--run-only" ]]; then
  RUN_ONLY=1
fi

if [[ "$RUN_ONLY" -eq 0 ]]; then
  if [[ ! -d "$BACKEND/.venv" ]]; then
    python -m venv "$BACKEND/.venv"
  fi
  # shellcheck disable=SC1091
  source "$BACKEND/.venv/Scripts/activate" 2>/dev/null || source "$BACKEND/.venv/bin/activate"
  pip install -r "$ROOT/requirements.txt" --quiet
  cd "$BACKEND"
  python manage.py migrate --noinput
  python manage.py seed_demo || true
  cd "$FRONTEND"
  if [[ ! -d node_modules ]]; then
    bun install
  fi
fi

cd "$BACKEND"
# shellcheck disable=SC1091
source "$BACKEND/.venv/Scripts/activate" 2>/dev/null || source "$BACKEND/.venv/bin/activate"
python manage.py runserver 127.0.0.1:8000 &
BACKEND_PID=$!

cd "$FRONTEND"
bun run dev -- -p 3000 &
FRONTEND_PID=$!

echo "Backend:  http://127.0.0.1:8000"
echo "Frontend: http://127.0.0.1:3000"
echo "Press Ctrl+C to stop both."

trap 'kill $BACKEND_PID $FRONTEND_PID 2>/dev/null' INT TERM EXIT
wait