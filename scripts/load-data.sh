#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
PYTHON="$ROOT/backend/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "Run scripts/setup.sh first." >&2
  exit 1
fi
if [[ ! -f data/college_data.xlsx ]]; then
  echo "Missing data/college_data.xlsx. Copy your completed workbook there first." >&2
  exit 2
fi
"$PYTHON" -m app.cli load-all data/college_data.xlsx --dry-run
read -r -p "Validation passed. Load this data now? (y/n): " answer
if [[ "$answer" != "y" && "$answer" != "Y" ]]; then
  echo "No changes made."
  exit 0
fi
(
  cd "$ROOT/backend"
  "$PYTHON" -m alembic upgrade head
  PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON" -m app.cli load-all ../data/college_data.xlsx --out-dir ../data
)
