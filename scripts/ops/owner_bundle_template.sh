#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=""
probe=$SCRIPT_DIR
while [ "$probe" != / ]; do
  if [ -x "$probe/venv/bin/python" ] && [ -f "$probe/scripts/ops/guarded_cell_apply.py" ]; then ROOT=$probe; break; fi
  probe=$(CDPATH= cd -- "$probe/.." && pwd)
done
[ -n "$ROOT" ] || ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
# Owner execution may be launched outside the runtime directory.
set +u
[ -f "$ROOT/.env" ] && . "$ROOT/.env"
set -u
PYTHON=${BUNDLE_PYTHON:-$ROOT/venv/bin/python}
APPLIER=${BUNDLE_APPLIER:-$ROOT/scripts/ops/guarded_cell_apply.py}
CSV=${1:-}
CONFIRM=${BUNDLE_CONFIRM:-}
OWNER_TOKEN=${OWNER_APPLY_TOKEN:-}
APPROVAL_REF=${BUNDLE_APPROVAL_REF:-owner-bundle-template}

# Keep the legacy writer-facing variable available while preferring the
# runtime's canonical POSTGRES_DATABASE_URL setting.
DB_DSN=${POSTGRES_DATABASE_URL:-${DATABASE_URL:-}}
if [ -z "${DATABASE_URL:-}" ] && [ -n "$DB_DSN" ]; then
  export DATABASE_URL="$DB_DSN"
fi

die() { echo "ERROR: reason=$*" >&2; exit 2; }
[ -n "$CSV" ] || die "missing CSV argument; usage: owner_bundle_template.sh CSV"
[ -f "$CSV" ] || die "CSV not found: $CSV"
[ -x "$PYTHON" ] || die "python not executable: $PYTHON"
[ -f "$APPLIER" ] || die "guarded writer not found: $APPLIER"
DB_ARGS=()
[ -n "${BUNDLE_SQLITE:-}" ] && DB_ARGS=(--sqlite "$BUNDLE_SQLITE")

echo "STAGE 1 preflight (read-only)"
"$PYTHON" "$APPLIER" "$CSV" --preflight --dsn "$DB_DSN" ${DB_ARGS[@]+"${DB_ARGS[@]}"}

[ "$CONFIRM" = APPLY ] || { echo "READ-ONLY preflight complete: reason=set BUNDLE_CONFIRM=APPLY to write"; exit 0; }
[ "$OWNER_TOKEN" = "YES-$(date +%Y%m%d)" ] || die "OWNER_APPLY_TOKEN must equal YES-$(date +%Y%m%d)"
[ -n "$DB_DSN" ] || [ -n "${BUNDLE_SQLITE:-}" ] || die "DATABASE_URL or BUNDLE_SQLITE required"

echo "STAGE 2 apply"
APPLY_JSON=$(OWNER_APPLY_TOKEN="$OWNER_TOKEN" CELL_APPLY_CONFIRM=APPLY "$PYTHON" "$APPLIER" "$CSV" --apply --dsn "$DB_DSN" --approval-ref "$APPROVAL_REF" ${DB_ARGS[@]+"${DB_ARGS[@]}"})
echo "$APPLY_JSON"
RUN_ID=$(printf '%s\n' "$APPLY_JSON" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["run_id"])')
[ -n "$RUN_ID" ] || die "writer did not return run_id"

echo "STAGE 3 readback RUN_ID=$RUN_ID"
if ! "$PYTHON" "$APPLIER" "$CSV" --readback "$RUN_ID" --dsn "$DB_DSN" ${DB_ARGS[@]+"${DB_ARGS[@]}"}; then
  echo "ERROR: readback mismatch; guarded writer auto-rollback was requested" >&2
  exit 1
fi

echo "STAGE 4 KPI query"
if [ -n "${BUNDLE_KPI_CMD:-}" ]; then
  sh -c "$BUNDLE_KPI_CMD"
else
  echo "KPI dry-run skipped: reason=BUNDLE_KPI_CMD not configured" >&2
fi
