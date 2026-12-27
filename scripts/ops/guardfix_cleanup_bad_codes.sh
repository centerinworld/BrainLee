#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
if [ "${1:-}" = "--rehearse" ]; then
  GUARDFIX2_REHEARSAL=1
fi
set +u
[ -f "$ROOT/.env" ] && . "$ROOT/.env"
set -u
DATABASE_URL=${POSTGRES_DATABASE_URL:-${DATABASE_URL:-}}
export DATABASE_URL
PSQL_DATABASE_URL=${DATABASE_URL//+psycopg/}
DRY_RUN=${GUARDFIX2_DRY_RUN:-1}
RUN_ID="guardfix-cleanup1-$(date -u +%Y%m%dT%H%M%SZ)"
die() { echo "ERROR: reason=$*" >&2; exit 2; }
[ -n "${BUNDLE_SQLITE:-}" ] && {
  /Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python - "$BUNDLE_SQLITE" "$DRY_RUN" "$RUN_ID" <<'PY'
import json, sqlite3, sys
db, dry, run = sys.argv[1:]
con = sqlite3.connect(db)
where = "created_at LIKE '2026-11-28 23:27%' AND length(stock_code)<>6"
print("DRY-RUN: ids/codes selected")
for row in con.execute("SELECT id, stock_code FROM financial_data WHERE " + where + " ORDER BY id"):
    print(*row, sep=" | ")
if dry == "0":
    if not run or not __import__('os').environ.get('OWNER_APPLY_TOKEN','').startswith('YES-'):
        raise SystemExit("OWNER_APPLY_TOKEN required")
    con.execute("CREATE TABLE IF NOT EXISTS financial_data_backup_badcodes (backup_run_id text, row_json text)")
    rows = con.execute("SELECT * FROM financial_data WHERE " + where).fetchall()
    cols = [x[1] for x in con.execute("PRAGMA table_info(financial_data)")]
    con.executemany("INSERT INTO financial_data_backup_badcodes VALUES (?,?)", [(run, json.dumps(dict(zip(cols, r)))) for r in rows])
    con.execute("DELETE FROM financial_data WHERE " + where)
    con.commit()
PY
  exit 0
}
[ -n "$DATABASE_URL" ] || die "POSTGRES_DATABASE_URL required"
[ "$DRY_RUN" = 1 ] || [ "$DRY_RUN" = 0 ] || die "GUARDFIX2_DRY_RUN must be 1 or 0"

BACKUP_TABLE="financial_data_backup_badcodes_$(date -u +%Y%m%d%H%M%S)"
SQL=$(cat <<SQL
CREATE TEMP TABLE _cleanup1_ids AS
  SELECT id, stock_code FROM financial_data
  WHERE created_at::text LIKE '2026-11-28 23:27%' AND length(stock_code)<>6;
SELECT id, stock_code FROM _cleanup1_ids ORDER BY id;
SELECT 'before' AS phase, count(*) FROM _cleanup1_ids;
CREATE TABLE $BACKUP_TABLE AS SELECT * FROM financial_data WHERE false;
INSERT INTO $BACKUP_TABLE SELECT f.* FROM financial_data f JOIN _cleanup1_ids x ON x.id=f.id;
WITH deleted AS (
  DELETE FROM financial_data f USING _cleanup1_ids x
  WHERE f.id=x.id AND length(f.stock_code)<>6
    AND f.created_at::text LIKE '2026-11-28 23:27%'
  RETURNING f.id
)
INSERT INTO data_fix_log (fixed_at, table_name, scope, row_count, fix_rule,
  old_value_summary, new_value_summary, source, run_id)
SELECT now(), 'financial_data', '38 bad stock codes', count(*),
  'backup_then_delete_bad_stock_code', 'non-six-character stock_code', 'deleted',
  'CLEANUP1 owner cleanup', '$RUN_ID' FROM deleted;
SELECT 'after' AS phase, count(*) FROM financial_data f JOIN _cleanup1_ids x ON x.id=f.id;
SELECT 'backup_rows' AS phase, count(*) FROM $BACKUP_TABLE;
SQL
)

if [ "${GUARDFIX2_REHEARSAL:-0}" = 1 ]; then
  export PGOPTIONS="${PGOPTIONS:--c default_transaction_read_only=on}"
  GUARDFIX_SQL="$SQL" GUARDFIX_BACKUP_TABLE="$BACKUP_TABLE" /Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python - "$DATABASE_URL" "$RUN_ID" <<'PY'
import os
import sys
import psycopg
dsn = sys.argv[1].replace("+psycopg", "")
run_id = sys.argv[2]
sql = os.environ["GUARDFIX_SQL"]
backup_table = os.environ["GUARDFIX_BACKUP_TABLE"]
with psycopg.connect(dsn) as c:
    c.execute("BEGIN TRANSACTION READ WRITE")
    c.execute("SET LOCAL search_path = pg_temp, public")
    c.execute("CREATE TEMP TABLE financial_data (LIKE public.financial_data INCLUDING ALL)")
    c.execute("CREATE TEMP TABLE data_fix_log (LIKE public.data_fix_log INCLUDING ALL)")
    q = c.execute("SELECT count(*) FROM public.financial_data WHERE created_at::text LIKE '2026-11-28 23:27%' AND length(stock_code)<>6")
    production_before = q.fetchone()[0]
    c.execute("INSERT INTO financial_data SELECT f.* FROM public.financial_data f WHERE f.created_at::text LIKE '2026-11-28 23:27%' AND length(f.stock_code)<>6")
    q = c.execute("SELECT count(*) FROM financial_data WHERE created_at::text LIKE '2026-11-28 23:27%' AND length(stock_code)<>6")
    print(f"production count before | {production_before}")
    print(f"temp count before | {q.fetchone()[0]}")
    c.execute(sql)
    q = c.execute("SELECT count(*) FROM financial_data f JOIN _cleanup1_ids x ON x.id=f.id")
    print(f"after | {q.fetchone()[0]}")
    q = c.execute("SELECT count(*) FROM " + backup_table)
    print(f"backup_rows | {q.fetchone()[0]}")
    c.execute("ROLLBACK")
    q = c.execute("SELECT count(*) FROM public.financial_data WHERE created_at::text LIKE '2026-11-28 23:27%' AND length(stock_code)<>6")
    print(f"production count after | {q.fetchone()[0]}")
PY
  exit 0
fi

if [ "$DRY_RUN" = 1 ]; then
  echo "DRY-RUN: ids/codes selected"
  PAGER=cat psql "$PSQL_DATABASE_URL" -X -P pager=off -v ON_ERROR_STOP=1 -c "SELECT id, stock_code FROM financial_data WHERE created_at::text LIKE '2026-11-28 23:27%' AND length(stock_code)<>6 ORDER BY id; SELECT count(*) AS matching_rows FROM financial_data WHERE created_at::text LIKE '2026-11-28 23:27%' AND length(stock_code)<>6;"
  exit 0
fi
[ "${OWNER_APPLY_TOKEN:-}" = "YES-$(date +%Y%m%d)" ] || die "OWNER_APPLY_TOKEN must equal YES-$(date +%Y%m%d)"
PAGER=cat psql "$PSQL_DATABASE_URL" -X -P pager=off -v ON_ERROR_STOP=1 --single-transaction -c "$SQL"
