#!/usr/bin/env python3
"""Guarded, NULL-only financial cell writer (PostgreSQL first; SQLite for tests)."""
import argparse, csv, json, os, re, sqlite3, struct, sys, uuid
from decimal import Decimal, InvalidOperation

sqlite3.register_adapter(Decimal, str)

TABLES = {"financial_data", "cash_flow_data"}
KEY = ("stock_code", "year", "quarter", "is_annual", "report_type")
OPS = {"INSERT", "UPDATE_NULL_ONLY", "UPDATE_GUARDED", "DELETE_GUARDED"}
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

def ident(s):
    if not IDENT.match(str(s)): raise ValueError(f"unsafe identifier: {s}")
    return str(s)

def placeholder(conn): return "%s" if conn.__class__.__module__.startswith("psycopg") else "?"
def val(x):
    if x is None or str(x).strip().lower() in ("", "null", "none"): return None
    s = str(x).strip().lower()
    if s in ("true", "false"): return s == "true"
    try:
        return Decimal(str(x)) if any(c in str(x) for c in ".eE") else int(str(x))
    except (ValueError, InvalidOperation): return x

def numeric_equal(a, b, tolerance=Decimal("0.5")):
    try: return abs(Decimal(str(a)) - Decimal(str(b))) <= tolerance
    except (InvalidOperation, TypeError): return a == b

def float32(x):
    return struct.unpack("f", struct.pack("f", float(x)))[0]

def equal_for_type(got, want, typ):
    """Text/char columns use exact string equality; numeric columns keep tolerance."""
    t = (typ or "").lower()
    if any(z in t for z in ("char", "text")):
        return got is not None and want is not None and str(got) == str(want)
    if t in ("real", "float4"):
        try: return float32(got) == float32(want)
        except (TypeError, ValueError, OverflowError): return got == want
    return numeric_equal(got, want)

def skip_existing_equal(conn, raw):
    """Skip only existing, non-NULL cells whose value already matches."""
    if os.getenv("GUARDED_SKIP_EQUAL") != "1": return raw, 0
    kept = []; skipped = 0; types = column_types(conn, {r.get("table") for r in raw})
    for r in raw:
        if r.get("op") == "DELETE_GUARDED":
            kept.append(r)
            continue
        q = placeholder(conn); c = conn.cursor()
        if r.get("op") == "UPDATE_NULL_ONLY":
            c.execute(f"SELECT {ident(r['field'])} FROM {ident(r['table'])} WHERE id={q}", (val(r.get("row_id")),))
        else:
            where = " AND ".join(f"{ident(k)}={q}" for k in KEY)
            c.execute(f"SELECT {ident(r['field'])} FROM {ident(r['table'])} WHERE {where}", tuple(bind(r.get(k), types[r['table']].get(k)) for k in KEY))
        got = c.fetchone()
        want = bind(r.get("new_value", r.get("after")), types[r["table"]].get(r["field"]))
        if got and equal_for_type(got[0], want, types[r["table"]].get(r["field"])):
            skipped += 1
        else:
            kept.append(r)
    return kept, skipped

def expand(rows):
    out = []
    for source in rows:
        r = dict(source)
        if r.get("op") == "INSERT" and not r.get("field") and r.get("values_json"):
            for field, after in json.loads(r["values_json"]).items():
                if field in KEY or field == "id": continue
                x = dict(r); x.update(field=field, after=str(after), before="", row_id=""); out.append(x)
        else:
            r["row_id"] = r.get("row_id") or r.get("db_row_id") or ""
            r["before"] = r.get("before", r.get("old_value", ""))
            r["after"] = r.get("after", r.get("new_value", "")); out.append(r)
    return out

def validate(rows, limit=2000):
    rows = expand(rows); problems = []; groups = {}
    if len(rows) > limit: problems.append(f"row count {len(rows)} exceeds {limit}")
    for i, r in enumerate(rows, 1):
        if r.get("op") not in OPS: problems.append(f"row {i}: invalid op")
        if r.get("table") not in TABLES: problems.append(f"row {i}: invalid table")
        if r.get("op") != "DELETE_GUARDED" and (not r.get("field") or r.get("field") in (set(KEY) - {"quarter"}) | {"id"}): problems.append(f"row {i}: invalid target field")
        if r.get("op") == "DELETE_GUARDED" and r.get("field") not in ("", "*"): problems.append(f"row {i}: DELETE field must be *")
        if r.get("op") in {"UPDATE_NULL_ONLY", "UPDATE_GUARDED"} and not r.get("row_id"): problems.append(f"row {i}: UPDATE requires row_id")
        if r.get("op") == "INSERT": groups.setdefault((r.get("table"),) + tuple(r.get(k) for k in KEY), []).append(r)
    for k, rs in groups.items():
        fields = [r["field"] for r in rs]
        if len(set(fields)) != len(fields): problems.append(f"duplicate key/field: {k}")
    seen = {}
    for i, r in enumerate(rows, 1):
        row_id = r.get("row_id")
        if not row_id or r.get("op") == "INSERT":
            continue
        key = (r.get("table"), row_id, r.get("field") or "*")
        if key in seen:
            problems.append(f"duplicate row_id/field at rows {seen[key]} and {i}: {key}")
        else:
            seen[key] = i
    for i, r in enumerate(rows, 1):
        if r.get("op") != "DELETE_GUARDED" or not r.get("row_id"):
            continue
        for j, other in enumerate(rows, 1):
            if i == j or other.get("op") == "INSERT":
                continue
            if (other.get("table"), other.get("row_id")) == (r.get("table"), r.get("row_id")):
                problems.append(f"DELETE_GUARDED row {i} conflicts with row {j} for {r.get('table')} row_id {r.get('row_id')}")
    return rows, problems, groups

def column_types(conn, tables):
    out = {}
    for table in tables:
        table = ident(table)
        try:
            c = conn.cursor()
            c.execute("SELECT a.attname, format_type(a.atttypid,a.atttypmod) FROM pg_attribute a JOIN pg_class t ON t.oid=a.attrelid WHERE t.relname=%s AND a.attnum>0 AND NOT a.attisdropped", (table,))
            out[table] = dict(c.fetchall())
            if not out[table]: raise RuntimeError("not postgres table")
        except Exception:
            c = conn.cursor(); c.execute(f"PRAGMA table_info({table})"); out[table] = {r[1]: r[2] for r in c.fetchall()}
    return out

def bind(x, typ):
    if x is None: return None
    t = (typ or "").lower()
    if "bool" in t: return x if isinstance(x, bool) else str(x).lower() == "true"
    if any(z in t for z in ("char", "text")): return str(x)
    if any(z in t for z in ("numeric", "decimal")): return x if isinstance(x, Decimal) else Decimal(str(x))
    if any(z in t for z in ("real", "double", "int")): return float(x) if "double" in t or "real" in t else int(x)
    return x

def preflight(conn, raw, limit=2000):
    rows, problems, groups = validate(raw, limit); types = column_types(conn, {r.get("table") for r in rows}); q = placeholder(conn)
    for r in rows:
        table, field = r.get("table"), r.get("field")
        if r.get("op") != "DELETE_GUARDED" and field not in types.get(table, {}): problems.append(f"unknown target field {table}.{field}")
        if r.get("op") in {"UPDATE_NULL_ONLY", "UPDATE_GUARDED", "DELETE_GUARDED"}:
            try:
                c = conn.cursor(); c.execute(f"SELECT {('id' if r.get('op') == 'DELETE_GUARDED' else ident(field))} FROM {ident(table)} WHERE id={q}", (val(r["row_id"]),)); got = c.fetchone()
                if not got: problems.append(f"missing row id {r['row_id']}")
                elif r.get("op") == "UPDATE_NULL_ONLY" and got[0] is not None: problems.append(f"non-NULL target id {r['row_id']}")
                elif r.get("op") == "UPDATE_GUARDED" and not equal_for_type(got[0], bind(r.get("before"), types[table].get(field)), types[table].get(field)): problems.append(f"old-value mismatch id {r['row_id']}: expected {r.get('before')} got {got[0]}")
            except Exception as e: problems.append(f"select row {r.get('row_id')}: {e}")
    for key in groups:
        table, *values = key; where = " AND ".join(f"{ident(k)}={q}" for k in KEY)
        try:
            c = conn.cursor(); c.execute(f"SELECT id FROM {ident(table)} WHERE {where}", tuple(bind(x, types[table].get(k)) for k, x in zip(KEY, values)))
            if c.fetchone(): problems.append(f"existing insert key {key}")
        except Exception as e: problems.append(f"key select {key}: {e}")
    return rows, problems, types

BACKUP_DDL = "CREATE TABLE IF NOT EXISTS guarded_cell_backup (run_id TEXT NOT NULL, table_name TEXT NOT NULL, row_id TEXT NOT NULL, row_json TEXT NOT NULL, backed_up_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"

def init_backup_table(conn, commit=True):
    conn.cursor().execute(BACKUP_DDL)
    if commit: conn.commit()

def apply_rows(conn, raw, approval, limit=2000, commit=True):
    expected_token = "YES-" + __import__("datetime").date.today().strftime("%Y%m%d")
    if os.getenv("OWNER_APPLY_TOKEN") != expected_token:
        raise RuntimeError("reason=OWNER_APPLY_TOKEN must equal YES-$(date +%Y%m%d)")
    if not approval:
        raise RuntimeError("reason=approval-ref is required for guarded apply; owner must provide an existing approval reference")
    if os.getenv("CELL_APPLY_CONFIRM") != "APPLY":
        raise RuntimeError("reason=CELL_APPLY_CONFIRM=APPLY required for guarded apply")
    rows, problems, types = preflight(conn, raw, limit)
    if problems: return None, problems
    q = placeholder(conn); run = str(uuid.uuid4()); c = conn.cursor(); inserted = []; backups = []
    try:
        init_backup_table(conn, commit=False)
        if q != "%s":
            c.execute("CREATE TEMP TABLE IF NOT EXISTS data_fix_log (run_id TEXT, approval_ref TEXT, source_job TEXT, fixed_at TIMESTAMP, fix_rule TEXT)")
        groups = {}
        for r in rows:
            if r["op"] == "INSERT": groups.setdefault((r["table"],) + tuple(r.get(k) for k in KEY), []).append(r)
        for key, rs in groups.items():
            table, *values = key; cols = list(KEY) + [ident(r["field"]) for r in rs]
            args = [bind(x, types[table].get(k)) for k, x in zip(KEY, values)] + [bind(r["after"], types[table].get(r["field"])) for r in rs]
            returning = " RETURNING id" if q == "%s" else ""
            c.execute(f"INSERT INTO {ident(table)} ({','.join(cols)}) VALUES ({','.join([q]*len(cols))}){returning}", args)
            rid = c.fetchone()[0] if returning else c.lastrowid; inserted.append((table, rid))
            c.execute(f"SELECT * FROM {ident(table)} WHERE id={q}", (rid,)); original = c.fetchone()
            columns = [d[0] for d in c.description]
            backups.append((run, table, str(rid), json.dumps({"insert": True, "row": dict(zip(columns, original or ())), "id": rid, "key": dict(zip(KEY, values))}, default=str)))
        for r in rows:
            if r["op"] not in {"UPDATE_NULL_ONLY", "UPDATE_GUARDED"}: continue
            table, field, rid = ident(r["table"]), ident(r["field"]), val(r["row_id"])
            c.execute(f"SELECT {field} FROM {table} WHERE id={q}", (rid,)); old = c.fetchone()
            if not old or (r["op"] == "UPDATE_NULL_ONLY" and old[0] is not None): raise RuntimeError(f"non-NULL/missing target id {rid}")
            backups.append((run, table, str(rid), json.dumps({"insert": False, "field": field, "old": old[0]})))
            if r["op"] == "UPDATE_NULL_ONLY":
                c.execute(f"UPDATE {table} SET {field}={q} WHERE id={q} AND {field} IS NULL", (bind(r["after"], types[table].get(field)), rid))
            else:
                typ = (types[table].get(field) or "").lower()
                if q == "?" and ("real" in typ or "double" in typ):
                    if not equal_for_type(old[0], bind(r["before"], types[table].get(field)), types[table].get(field)):
                        raise RuntimeError(f"UPDATE_GUARDED before value mismatch for id {rid}")
                    c.execute(f"UPDATE {table} SET {field}={q} WHERE id={q}", (bind(r["after"], types[table].get(field)), rid))
                elif q != "?" and ("real" in typ or "double" in typ):
                    cast_type = "real" if "real" in typ else "double precision"
                    c.execute(f"UPDATE {table} SET {field}={q} WHERE id={q} AND {field} IS NOT DISTINCT FROM CAST({q} AS {cast_type})", (bind(r["after"], types[table].get(field)), rid, bind(r["before"], types[table].get(field))))
                else:
                    c.execute(f"UPDATE {table} SET {field}={q} WHERE id={q} AND {field} IS NOT DISTINCT FROM {q}", (bind(r["after"], types[table].get(field)), rid, bind(r["before"], types[table].get(field))))
            if c.rowcount != 1:
                op_name = "UPDATE_GUARDED" if r["op"] == "UPDATE_GUARDED" else "NULL-only"
                raise RuntimeError(f"{op_name} update affected {c.rowcount} rows")
        for r in rows:
            if r["op"] != "DELETE_GUARDED": continue
            table, rid = ident(r["table"]), val(r["row_id"])
            c.execute(f"SELECT * FROM {table} WHERE id={q}", (rid,)); old = c.fetchone()
            if not old: raise RuntimeError(f"missing delete target id {rid}")
            columns = [d[0] for d in c.description]
            backups.append((run, table, str(rid), json.dumps({"insert": False, "delete": True, "columns": columns, "row": list(old)}, default=str)))
            c.execute(f"DELETE FROM {table} WHERE id={q}", (rid,))
            if c.rowcount != 1: raise RuntimeError(f"guarded delete affected {c.rowcount} rows")
        c.executemany(f"INSERT INTO guarded_cell_backup (run_id,table_name,row_id,row_json) VALUES ({q},{q},{q},{q})", backups)
        if q == "%s":
            has_delete = any(r["op"] == "DELETE_GUARDED" for r in rows)
            rule = "NULL-only/insert/delete" if has_delete else "NULL-only/insert"
            c.execute("INSERT INTO data_fix_log (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,%s,%s,%s,%s,%s,%s,%s,%s)", ("guarded_cell_apply", "cell-apply", len(rows), rule, "", "", rows[0].get("source_job", "") if rows else "", run))
        else:
            rule = "NULL-only/insert/delete" if any(r["op"] == "DELETE_GUARDED" for r in rows) else "NULL-only/insert"
            cols = {r[1] for r in c.execute("PRAGMA table_info(data_fix_log)").fetchall()} if q == "?" else set()
            if "fix_rule" in cols:
                c.execute(f"INSERT INTO data_fix_log (run_id,approval_ref,source_job,fixed_at,fix_rule) VALUES ({q},{q},{q},CURRENT_TIMESTAMP,{q})", (run, approval, rows[0].get("source_job", "") if rows else "", rule))
            else:
                c.execute(f"INSERT INTO data_fix_log VALUES ({q},{q},{q},CURRENT_TIMESTAMP)", (run, approval, rows[0].get("source_job", "") if rows else ""))
        if commit: conn.commit()
    except Exception:
        conn.rollback(); raise
    return run, []

def readback(conn, rows, types):
    q = placeholder(conn); mismatches = []
    for r in rows:
        if r["op"] in {"UPDATE_NULL_ONLY", "UPDATE_GUARDED", "DELETE_GUARDED"}:
            c = conn.cursor(); c.execute(f"SELECT {('*' if r['op'] == 'DELETE_GUARDED' else ident(r['field']))} FROM {ident(r['table'])} WHERE id={q}", (val(r["row_id"]),))
            if r["op"] == "DELETE_GUARDED":
                if c.fetchone(): mismatches.append(f"{r['table']}.id expected deleted row {r['row_id']} still exists")
                continue
        else:
            where = " AND ".join(f"{ident(k)}={q}" for k in KEY); c = conn.cursor(); c.execute(f"SELECT {ident(r['field'])} FROM {ident(r['table'])} WHERE {where}", tuple(bind(r.get(k), types[r["table"]].get(k)) for k in KEY))
        got = c.fetchone()
        want = bind(r["after"], types[r["table"]].get(r["field"]))
        if not got or not equal_for_type(got[0], want, types[r["table"]].get(r["field"])): mismatches.append(f"{r['table']}.{r['field']} expected {want} got {got[0] if got else None}")
    return mismatches

def rollback(conn, run):
    q = placeholder(conn); c = conn.cursor(); c.execute(f"SELECT table_name,row_id,row_json FROM guarded_cell_backup WHERE run_id={q}", (run,)); backups = c.fetchall()
    for table, rid, raw in reversed(backups):
        meta = json.loads(raw)
        if meta.get("insert"): c.execute(f"DELETE FROM {ident(table)} WHERE id={q}", (rid,))
        elif meta.get("delete"):
            cols = [ident(x) for x in meta["columns"]]; vals = meta["row"]
            c.execute(f"INSERT INTO {ident(table)} ({','.join(cols)}) VALUES ({','.join([q]*len(cols))})", vals)
        else: c.execute(f"UPDATE {ident(table)} SET {ident(meta['field'])}={q} WHERE id={q}", (meta["old"], rid))
    c.execute(f"DELETE FROM guarded_cell_backup WHERE run_id={q}", (run,)); c.execute(f"DELETE FROM data_fix_log WHERE run_id={q}", (run,)); conn.commit(); return len(backups)

def readback_run(conn, raw, run):
    rows, problems, types = validate(raw)
    if problems: return problems
    types = column_types(conn, {r["table"] for r in rows})
    mismatches = readback(conn, rows, types)
    if mismatches: rollback(conn, run)
    return mismatches

def connect(dsn, sqlite_path=None):
    if sqlite_path: return sqlite3.connect(sqlite_path)
    if not dsn: raise RuntimeError("no database DSN available")
    import psycopg
    return psycopg.connect(dsn.replace("postgresql+psycopg://", "postgresql://", 1))

def main():
    p = argparse.ArgumentParser(); p.add_argument("csv", nargs="?"); p.add_argument("--preflight", action="store_true"); p.add_argument("--apply", action="store_true"); p.add_argument("--readback"); p.add_argument("--rollback"); p.add_argument("--init-backup-table", action="store_true"); p.add_argument("--approval-ref"); p.add_argument("--max-rows", type=int, default=2000); p.add_argument("--dsn", default=os.getenv("DATABASE_URL")); p.add_argument("--sqlite", help=argparse.SUPPRESS); a = p.parse_args()
    conn = connect(a.dsn, a.sqlite)
    if a.init_backup_table: init_backup_table(conn); print(json.dumps({"initialized": "guarded_cell_backup"})); return 0
    if a.rollback: print(json.dumps({"rolled_back": a.rollback, "rows": rollback(conn, a.rollback)})); return 0
    with open(a.csv, newline="") as f: raw = list(csv.DictReader(f))
    for r in raw:
        if not r.get("op") and r.get("old") is not None and r.get("new") is not None:
            r.update(op="UPDATE_GUARDED", before=r.get("old", ""), after=r.get("new", ""), row_id=r.get("row_id", ""))
    raw = expand(raw)
    raw, skipped = skip_existing_equal(conn, raw)
    if skipped: print(json.dumps({"skipped_equal": skipped}))
    if a.preflight:
        rows, problems, types = preflight(conn, raw, a.max_rows); print(json.dumps({"rows": len(rows), "problems": problems, "types": types}, default=str, indent=2)); return 1 if problems else 0
    if a.apply:
        run, problems = apply_rows(conn, raw, a.approval_ref, a.max_rows); print(json.dumps({"run_id": run, "problems": problems})); return 1 if problems else 0
    if a.readback:
        problems = readback_run(conn, raw, a.readback); print(json.dumps({"run_id": a.readback, "mismatches": problems})); return 1 if problems else 0
    return 2

if __name__ == "__main__": sys.exit(main())
