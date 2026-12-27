#!/bin/zsh
set -euo pipefail
RUNTIME=/Volumes/Realtek_NVME/stock_dashboard/runtime
PY=$RUNTIME/venv/bin/python
STATE=$RUNTIME/runtime_state/da_nightly_report_since.txt
DAY=$(date +%Y%m%d)
mkdir -p "$RUNTIME/runtime_state" "$RUNTIME/research_outputs"
SINCE=$(test -f "$STATE" && cat "$STATE" || echo '1970-01-01T00:00:00+09:00')
CANDIDATE=$RUNTIME/research_outputs/da_fnguide_incremental_${DAY}.json
REPORT=$RUNTIME/research_outputs/da_nightly_report_${DAY}.json
notify_fail() {
  if ! print -r -- "D&A nightly report failed: $1" | "$PY" "$RUNTIME/notifier.py" --stdin --key "da_nightly_failure_$1" >/dev/null; then
    print -u2 -- "warning: D&A failure notification was not delivered"
  fi
}
if ! "$PY" "$RUNTIME/scripts/review/da_fnguide_incremental.py" --since "$SINCE" --output "${CANDIDATE#$RUNTIME/}"; then notify_fail "incremental_${DAY}"; exit 1; fi
if [[ "${DA_NIGHTLY_TELEGRAM_DRY_RUN:-0}" == "1" ]]; then
  if ! "$PY" "$RUNTIME/scripts/review/da_nightly_auto_apply_20261107.py" "$CANDIDATE" --mode report --telegram-dry-run --output "$REPORT"; then notify_fail "report_${DAY}"; exit 1; fi
else
  if ! "$PY" "$RUNTIME/scripts/review/da_nightly_auto_apply_20261107.py" "$CANDIDATE" --mode report --telegram-send --output "$REPORT"; then notify_fail "report_${DAY}"; exit 1; fi
fi
date -u +%Y-%m-%dT%H:%M:%SZ > "$STATE"
echo "candidate=$CANDIDATE report=$REPORT state=$STATE"
