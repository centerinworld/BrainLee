#!/bin/zsh
# Daily D&A candidate + quarterly-applier dry-run only.
# The approval ref authorizes the pipeline family; it does not authorize writes here.
set -u
ROOT="${0:A:h:h:h}"
cd "$ROOT" || exit 1
PY=venv/bin/python
STAMP=$(date '+%Y%m%d_%H%M%S')
OUT="research_outputs/da_fnguide_quarterly_candidates_daily_${STAMP}.json"
LOG="research_outputs/da_fnguide_daily_dryrun_${STAMP}.jsonl"
run_stage() {
  local stage="$1"; shift
  local result rc
  result=$("$@" 2>&1); rc=$?
  if [[ "$result" == \{*\} ]]; then
    print -r -- "{\"stage\":\"$stage\",\"status\":\"$([[ $rc -eq 0 ]] && print ok || print failed)\",\"result\":$result}" >> "$LOG"
  else
    print -r -- "{\"stage\":\"$stage\",\"status\":\"failed\",\"error\":$(python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))' <<< "$result")}" >> "$LOG"
  fi
  [[ $rc -eq 0 ]]
}
run_stage candidates "$PY" scripts/review/build_da_fnguide_quarterly_candidates_20261030.py --output "$OUT" || exit $?
GATED="${OUT%.json}_gated.json"
run_stage da_0400_gate "$PY" scripts/review/da_0400_gate_20261118.py "$OUT" --output "$GATED" || exit $?
# apply_da_fnguide_quarterly_20261030.py || remains dry-run unless separately approved.
run_stage applier "$PY" scripts/review/apply_da_fnguide_quarterly_20261030.py --candidate "$GATED" || exit $?
run_stage readback "$PY" scripts/review/readback_da_0400_path_20261102.py || exit $?
print -r -- "{\"candidate_output\":\"$OUT\",\"gated_output\":\"$GATED\",\"result_jsonl\":\"$LOG\",\"apply\":false,\"approval_ref\":\"user_approved_20261029_da_pipeline_fnguide_dart_check\"}"
