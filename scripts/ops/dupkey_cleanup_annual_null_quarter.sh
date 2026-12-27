#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
CSV=${1:-}
[[ -n "$CSV" && -f "$CSV" ]] || { echo "ERROR: reason=CSV required" >&2; exit 2; }
if [[ "${2:-}" == "--rehearse" ]]; then
  exec "${BUNDLE_PYTHON:-$ROOT/venv/bin/python}" "$SCRIPT_DIR/dupkey_cleanup_annual_null_quarter_rehearse.py" "$CSV"
fi
exec /bin/bash "$SCRIPT_DIR/owner_bundle_template.sh" "$CSV"
