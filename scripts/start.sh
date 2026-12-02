#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ ! -x "$ROOT/backend/.venv/bin/python" || ! -d "$ROOT/frontend/node_modules" ]]; then
  echo "Run scripts/setup.sh first." >&2
  exit 1
fi
(cd "$ROOT/backend" && "$ROOT/backend/.venv/bin/python" -m alembic upgrade head)
mkdir -p "$ROOT/.run"
(
  cd "$ROOT/backend"
  nohup "$ROOT/backend/.venv/bin/python" -m uvicorn app.main:app --reload >"$ROOT/.run/backend.log" 2>&1 &
  echo $! > "$ROOT/.run/backend.pid"
)
(
  cd "$ROOT/frontend"
  nohup npm run dev -- --host 127.0.0.1 >"$ROOT/.run/frontend.log" 2>&1 &
  echo $! > "$ROOT/.run/frontend.pid"
)
echo "Backend: http://127.0.0.1:8000/health"
echo "Frontend: http://127.0.0.1:5173"
echo "Logs and process IDs: $ROOT/.run/"
