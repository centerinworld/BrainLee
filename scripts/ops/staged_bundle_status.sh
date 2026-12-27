#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
PYTHON=${BUNDLE_PYTHON:-$ROOT/venv/bin/python}
[ -x "$PYTHON" ] || PYTHON=$(command -v python3)
OWNER=${OWNER_BUNDLE_TEMPLATE:-$ROOT/scripts/ops/owner_bundle_template.sh}
GUARDFIX=${GUARDFIX_SCRIPT:-$ROOT/scripts/ops/guardfix_cleanup_bad_codes.sh}
SQLITE_DB=${BUNDLE_SQLITE:-}

usage() { echo "usage: $0 [--sqlite DB] [--guardfix CSV] CSV..." >&2; exit 2; }
guardfix=
csvs=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --sqlite) [ "$#" -ge 2 ] || usage; SQLITE_DB=$2; shift 2 ;;
    --guardfix) [ "$#" -ge 2 ] || usage; guardfix=$2; shift 2 ;;
    --) shift; csvs+=("$@"); break ;;
    -*) usage ;;
    *) csvs+=("$1"); shift ;;
  esac
done
[ "${#csvs[@]}" -gt 0 ] || usage

if [ -n "$guardfix" ]; then
  echo "GUARDFIX $guardfix"
  if [ -n "$SQLITE_DB" ]; then
    BUNDLE_SQLITE=$SQLITE_DB GUARDFIX2_DRY_RUN=1 /bin/bash "$GUARDFIX"
  else
    GUARDFIX2_DRY_RUN=1 /bin/bash "$GUARDFIX"
  fi
fi

echo "OVERLAPS (stock_code, year, quarter, is_annual, report_type, field)"
"$PYTHON" - "${csvs[@]}" <<'PY'
import csv, json, sys
from collections import defaultdict
seen = defaultdict(list)
for path in sys.argv[1:]:
    with open(path, newline="") as f:
        for line, raw in enumerate(csv.DictReader(f), 2):
            if not raw.get("stock_code") and raw.get("evidence"):
                try:
                    evidence = json.loads(raw["evidence"])
                    classification = evidence.get("classification", evidence)
                    raw = dict(raw)
                    raw.update({k: classification.get(k, raw.get(k, "")) for k in ("stock_code", "year", "quarter", "is_annual", "report_type")})
                except (TypeError, json.JSONDecodeError):
                    pass
            rows = [raw]
            if raw.get("op") == "INSERT" and not raw.get("field") and raw.get("values_json"):
                rows = []
                for field in json.loads(raw["values_json"]):
                    row = dict(raw); row["field"] = field; rows.append(row)
            for row in rows:
                key = tuple(row.get(k, "") for k in ("stock_code", "year", "quarter", "is_annual", "report_type", "field"))
                seen[key].append((path, line))
for key, locations in sorted(seen.items()):
    if len(locations) > 1:
        print("OVERLAP | " + " | ".join(key) + " | " + ", ".join(f"{p}:{n}" for p, n in locations))
PY

for csv in "${csvs[@]}"; do
  [ -f "$csv" ] || { echo "ERROR: reason=CSV not found: $csv" >&2; exit 2; }
  echo "BUNDLE $csv"
  if [ -n "$SQLITE_DB" ]; then
    BUNDLE_SQLITE=$SQLITE_DB GUARDED_SKIP_EQUAL=1 APPLY= BUNDLE_CONFIRM= OWNER_APPLY_TOKEN= \
      /bin/bash "$OWNER" "$csv"
  else
    GUARDED_SKIP_EQUAL=1 APPLY= BUNDLE_CONFIRM= OWNER_APPLY_TOKEN= \
      /bin/bash "$OWNER" "$csv"
  fi
done
