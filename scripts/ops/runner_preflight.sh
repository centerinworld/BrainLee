#!/bin/zsh
# Preflight for any fetch/runner script (2026-12-24: three runner defects cost a day).
# usage: runner_preflight.sh RUNNER.sh MANIFEST.csv [MANIFEST_PY]
# checks: zsh syntax, no reserved-variable assignment, manifest columns, 3-row offline rehearsal (no network).
set -u
RUNNER="$1"; MANIFEST="$2"
PY=/Volumes/Realtek_NVME/stock_dashboard/runtime/.venvs/py312b/bin/python
FETCH_PY=${3:-/Volumes/Realtek_NVME/stock_dashboard/codex_tmp/run_share_open_manifest.py}
fail=0
zsh -n "$RUNNER" || { echo "FAIL zsh -n $RUNNER"; fail=1; }
if grep -nE '(^|[[:space:]])(read -r [a-z_ ]*[[:space:]])?(status|path|prompt|argv|signals|pipestatus)([[:space:]]|=)' "$RUNNER" | grep -E 'read -r .*\b(status|path|argv)\b|^[0-9]+:[[:space:]]*(status|path)=' >/dev/null; then
  echo "FAIL reserved zsh variable assigned in $RUNNER (status/path/argv are reserved)"; fail=1
fi
"$PY" -m py_compile "$FETCH_PY" || { echo "FAIL py_compile $FETCH_PY"; fail=1; }
TMP=$(mktemp -d); head -4 "$MANIFEST" > "$TMP/m.csv"
if ! "$PY" "$FETCH_PY" "$TMP/m.csv" --offline-audit >"$TMP/audit.log" 2>&1; then echo "FAIL offline rehearsal (see $TMP/audit.log)"; tail -3 "$TMP/audit.log"; fail=1; fi
rm -rf "$TMP"
[ $fail = 0 ] && echo "PREFLIGHT OK $RUNNER" || echo "PREFLIGHT FAILED $RUNNER"
exit $fail
