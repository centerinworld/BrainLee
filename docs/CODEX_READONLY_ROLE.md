# Codex read-only PostgreSQL role

This package creates `codex_ro`, a login role for Codex read-only queries. It
grants `CONNECT` and `TEMPORARY` on the database, `USAGE` on `public`, `SELECT`
on current public tables, and default `SELECT` on future public tables. It
revokes `CREATE` on `public` from `codex_ro`; this is relevant because `PUBLIC`
has `CREATE` on the `public` schema by default on PostgreSQL versions before 15.
It has no public-table write grants.

## Owner setup

Run as a database owner or administrator:

```bash
set -a
. /Volumes/Realtek_NVME/stock_dashboard/runtime/.env
set +a
psql "${STOCK_POSTGRES_URL:-$POSTGRES_DATABASE_URL}" -v ON_ERROR_STOP=1 \
  -f scripts/ops/sql/create_codex_readonly_role.sql
```

The file has no password. Set it interactively after the SQL succeeds:

```bash
psql "$CODEX_DATABASE_URL" -v ON_ERROR_STOP=1
\password codex_ro
\q
```

If the role already exists, stop and review it before rerunning; this is not an
idempotent reconciliation script.

## How `cx.sh` uses it

The owner should put a separate `codex_ro` connection string in the
owner-managed secret store or environment, never in the repository:

```bash
export CODEX_DATABASE_URL='postgresql://codex_ro@HOST:5432/DATABASE'
./cx.sh
```

`cx.sh` should use `CODEX_DATABASE_URL` for database access. Keep the
owner/admin URL separate.

## Verify grants

```sql
SELECT grantee, table_schema, table_name, privilege_type
FROM information_schema.role_table_grants
WHERE grantee = 'codex_ro' AND table_schema = 'public'
ORDER BY table_name, privilege_type;
```
