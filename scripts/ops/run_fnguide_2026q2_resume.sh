#!/bin/zsh
set -u

ROOT="/Volumes/Realtek_NVME/stock_dashboard/runtime"
cd "$ROOT" || exit 2
export PYTHONPATH=runtime_pg_bootstrap:.
PY="$ROOT/venv/bin/python3"
LOG="$ROOT/logs/fnguide_2026q2_resume.log"
OUT="$ROOT/research_outputs/financial_rereview_20261002"
mkdir -p "$ROOT/logs" "$OUT"

log() { echo "[$(date '+%F %T %z')] $*" >> "$LOG"; }

pending_count() {
  "$PY" - <<'PY'
import importlib.util
from db_compat import connect_primary_db

path = "scripts/collect_fnguide_quarterly_snapshot_20260926.py"
spec = importlib.util.spec_from_file_location("fnguide_q2_collector", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
conn = connect_primary_db(timeout=60)
mod.ensure_attempt_table(conn)
conn.commit()
try:
    print(len(mod.pending_codes(conn, 2026, 2)))
finally:
    conn.close()
PY
}

attempt_summary() {
  local since="$1"
  "$PY" - "$since" <<'PY'
import json, sys
from db_compat import connect_primary_db
since = sys.argv[1]
conn = connect_primary_db(timeout=60)
try:
    row = conn.execute("""
        SELECT
          COUNT(*) FILTER (WHERE status='saved'),
          COUNT(*) FILTER (WHERE status='no_data'),
          COUNT(*)
        FROM fnguide_quarterly_collection_attempt
        WHERE year=2026 AND quarter=2 AND attempted_at >= ?
    """, (since,)).fetchone()
    print(json.dumps({"saved": int(row[0]), "no_data": int(row[1]), "attempts": int(row[2])}))
finally:
    conn.close()
PY
}

bootout_self() {
  # launchd에서 자기 자신을 제거해 다음 예약 실행을 막는다. 이미 해제된
  # 경우도 완료로 취급한다.
  launchctl bootout "gui/$(id -u)/com.stock-dashboard.fnguide-2026q2-resume" >/dev/null 2>&1 || true
}

before="$(pending_count 2>/dev/null || echo -1)"
if [[ "$before" == "0" ]]; then
  log "COMPLETE remaining=0 snapshot_db_writes=0 financial_data_writes=0"
  bootout_self
  exit 0
fi
if [[ "$before" == "-1" ]]; then
  log "FATAL unable_to_measure_remaining"
  exit 2
fi

started_at="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
log "START remaining_before=$before quota_shared=FNGUIDE:1500_per_day"
"$PY" "$ROOT/scripts/collect_fnguide_quarterly_snapshot_20260926.py" 2026 2 >> "$LOG" 2>&1
rc=$?
log "collector_rc=$rc"

after="$(pending_count 2>/dev/null || echo -1)"
summary="$(attempt_summary "$started_at" 2>/dev/null || echo '{"saved":null,"no_data":null,"attempts":null}')"
if [[ "$after" == "0" ]]; then
  log "RESULT $summary remaining=0 snapshot_db_writes=as_collected financial_data_writes=0"
  log "COMPLETE remaining=0 verification=skipped ttm_dryrun=skipped"
  bootout_self
  exit "$rc"
fi

if [[ "$rc" -eq 0 ]]; then
  # 부분 실행은 다음 날 이어지므로 검증표와 TTM dry-run을 남긴다. TTM
  # 원장 적용은 하지 않는다.
  "$PY" "$ROOT/scripts/review/build_field_verification_20261003.py" >> "$LOG" 2>&1
  "$PY" "$ROOT/scripts/add_valuation_history_per_ttm_20260925.py" \
    --scope contract-failures \
    --plan-output "$OUT/ttm_2026q2_resume_dryrun.csv" >> "$LOG" 2>&1
fi
log "RESULT $summary remaining=$after snapshot_db_writes=as_collected financial_data_writes=0"
log "PARTIAL saved_or_attempted=$((before - after)) remaining=$after"
exit "$rc"
