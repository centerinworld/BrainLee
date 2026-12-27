#!/bin/sh
set -eu
echo 'REFUSED: guarded_cell_apply_owner.sh is retired because it manufactured approval rows; use scripts/ops/owner_bundle_template.sh with guarded_cell_apply.py.' >&2
exit 2

SELF=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
BUS=/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db
PATCH=${GUARDAPPLY_PATCH:-$SELF/../../research_outputs/plan_20261120/GUARDAPPLY2/code_patch.diff}
PYTHON=/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python
sha256() { shasum -a 256 "$1" | awk '{print $1}'; }
case "${1:-}" in
  preflight) exec "$PYTHON" "$SELF/guarded_cell_apply.py" "$2" --preflight ;;
  apply)
    [ "${CELL_APPLY_CONFIRM:-}" = APPLY ] || { echo 'CELL_APPLY_CONFIRM=APPLY required' >&2; exit 2; }
    [ -n "${BUS_APPROVAL_REF:-}" ] || { echo 'BUS_APPROVAL_REF required' >&2; exit 2; }
    [ "$(sha256 "$PATCH")" = "${GUARDAPPLY_PATCH_SHA256:-}" ] || { echo 'patch hash mismatch' >&2; exit 2; }
    /Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python - "$BUS" "$BUS_APPROVAL_REF" <<'PY'
import sqlite3,sys,time
db,ref=sys.argv[1:]; c=sqlite3.connect(db); c.execute("INSERT INTO approvals(task_id,question,decision,decided_by,decided_at,approval_ref) VALUES (?,?,?,?,?,?)",(0,'GUARDAPPLY2','APPROVE','owner',time.strftime('%Y-%m-%dT%H:%M:%SZ'),ref)); c.commit()
PY
    "$PYTHON" "$SELF/guarded_cell_apply.py" --init-backup-table
    "$PYTHON" "$SELF/guarded_cell_apply.py" "$2" --preflight
    APPLY_JSON=$("$PYTHON" "$SELF/guarded_cell_apply.py" "$2" --apply --approval-ref "$BUS_APPROVAL_REF")
    RUN_ID=$(printf '%s\n' "$APPLY_JSON" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["run_id"])')
    "$PYTHON" "$SELF/guarded_cell_apply.py" "$2" --readback "$RUN_ID"
    [ -n "${KPI_DRY_RUN_CMD:-}" ] || { echo 'KPI_DRY_RUN_CMD required' >&2; exit 2; }
    sh -c "$KPI_DRY_RUN_CMD --dry-run"; sh -c "$KPI_DRY_RUN_CMD --kpi-dry-run" ;;
  rollback) exec "$PYTHON" "$SELF/guarded_cell_apply.py" --rollback "$2" ;;
  *) echo 'usage: guarded_cell_apply_owner.sh preflight CSV | apply CSV | rollback RUN_ID' >&2; exit 2;;
esac
