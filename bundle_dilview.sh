#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)
PYTHON=/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python
if [[ -f /Volumes/Realtek_NVME/stock_dashboard/runtime/.env ]]; then
  set +u
  set -a
  . /Volumes/Realtek_NVME/stock_dashboard/runtime/.env
  set +a
  set -u
fi
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

if [[ "${APPLY:-0}" == "1" ]]; then
  exec "$PYTHON" "$ROOT/scripts/migrations/dilution_events_issue_identity_20261124.py" --apply
fi
exec "$PYTHON" "$ROOT/scripts/migrations/dilution_events_issue_identity_20261124.py"
