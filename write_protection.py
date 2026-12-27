"""Common fail-closed guard for recurring numeric writers.

Writer metrics are persisted at least every 60 seconds, at every 500 recorded
updates (updated or protected-skipped), and during clean interpreter exit.  A
hard crash can therefore lose no more than the last 60 seconds or 500 updates,
whichever bound is reached first.  Approval overrides are restricted to the
explicitly allowlisted apply tool below; the caller-supplied ``writer`` label
is audit metadata only and is never an authorization credential.
"""
from __future__ import annotations
import re
import json
import atexit
import inspect
import logging
import threading
from pathlib import Path
from collections import defaultdict
try:
    from sqlalchemy import text as _sa_text
except Exception:
    _sa_text = None

CORRECTION_MARKERS = ("r1_", "n1_", "fx_", "restated", "fnguide_direct", "dart_capex_ppe", "ofs_fill", "q2_fix", "fixed170", "official_fill", "volume_mismatch", "supply_finalize")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LOG_CACHE = {}
_APPROVED_CELL_CACHE = {}
_WRITE_METRICS = defaultdict(lambda: {"updated": 0, "protected_skipped": 0})
_WRITE_METRICS_FLUSHED = False
_WRITE_METRICS_LOCK = threading.RLock()
_METRICS_FLUSH_THREAD = None
_METRICS_FLUSH_STOP = None
_APPROVAL_LEDGER = Path("/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db")
_METRICS_LOG = logging.getLogger(__name__)
_APPROVED_OVERRIDE_CALLERS = frozenset({"scripts/review/apply_cell_fixes.py", "scripts/review/revert_cell_fixes.py"})
_TABLE_SCOPE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)/(\d+)/([A-Za-z_][A-Za-z0-9_]*)$")
_BUSINESS_SCOPE = re.compile(r"^(?P<code>\d{4,6})/(?P<year>20\d{2})Q(?P<quarter>\d+|None)/(?P<field>[A-Za-z_][A-Za-z0-9_]*)$")
_LEGACY_ID_SCOPE = re.compile(
    r"^(?P<code>\d{4,6})/(?P<year>20\d{2})Q(?P<quarter>\d+|None)/"
    r"(?P<fs>[A-Za-z_][A-Za-z0-9_]*)/(?P<field>[A-Za-z_][A-Za-z0-9_]*)/id=(?P<id>\d+)$"
)


def _writer_name(skip: int = 0) -> str:
    """Return the importing caller, never this module or the alias wrapper."""
    frame = inspect.currentframe()
    try:
        for _ in range(skip + 1):
            frame = frame.f_back if frame else None
        while frame and frame.f_globals.get("__name__") == __name__:
            frame = frame.f_back
        return str((frame.f_globals if frame else {}).get("__name__", "<unknown>"))
    finally:
        del frame


def _record_metrics(writer: str, result: dict) -> None:
    should_flush = False
    with _WRITE_METRICS_LOCK:
        counts = _WRITE_METRICS[str(writer or "<unknown>")]
        counts["updated"] += int(result.get("updated_fields_count", 0) or 0)
        counts["protected_skipped"] += int(result.get("protected_fields_count", 0) or 0)
        should_flush = sum(
            value["updated"] + value["protected_skipped"]
            for value in _WRITE_METRICS.values()
        ) >= 500
    if should_flush:
        _flush_without_raising("threshold")


def write_protection_metrics() -> dict[str, dict[str, int]]:
    return {name: dict(values) for name, values in _WRITE_METRICS.items()}


def flush_write_protection_metrics() -> int | None:
    """Persist a snapshot without allowing ledger failures to escape callers."""
    global _WRITE_METRICS_FLUSHED
    with _WRITE_METRICS_LOCK:
        if not _WRITE_METRICS:
            return None
        snapshot = write_protection_metrics()
        _WRITE_METRICS.clear()
    payload = {"writers": snapshot, "source": "write_protection.safe_update"}
    try:
        from collection_health import record_collection_outcome
        run_id = record_collection_outcome(
            "write_protection",
            attempted=sum(v["updated"] + v["protected_skipped"] for v in payload["writers"].values()),
            inserted=0,
            details=payload,
        )
    except Exception:
        with _WRITE_METRICS_LOCK:
            for writer, counts in snapshot.items():
                current = _WRITE_METRICS[writer]
                current["updated"] += counts["updated"]
                current["protected_skipped"] += counts["protected_skipped"]
        _METRICS_LOG.exception("write-protection metrics flush failed")
        return None
    _WRITE_METRICS_FLUSHED = True
    return run_id


def _flush_without_raising(context: str) -> None:
    """Best-effort flush wrapper for periodic, threshold, and shutdown paths."""
    try:
        flush_write_protection_metrics()
    except BaseException:
        # Ledger failure must not break a data writer or interpreter shutdown.
        try:
            _METRICS_LOG.exception("write-protection metrics %s flush failed", context)
        except BaseException:
            pass


def start_periodic_write_protection_metrics(interval: float = 60.0) -> None:
    """Start the long-running backend flush; one-shot scripts use atexit."""
    global _METRICS_FLUSH_THREAD, _METRICS_FLUSH_STOP
    with _WRITE_METRICS_LOCK:
        if _METRICS_FLUSH_THREAD and _METRICS_FLUSH_THREAD.is_alive():
            return
        _METRICS_FLUSH_STOP = threading.Event()
        stop = _METRICS_FLUSH_STOP
        def loop():
            while not stop.wait(interval):
                try:
                    flush_write_protection_metrics()
                except BaseException:
                    _flush_without_raising("periodic")
        _METRICS_FLUSH_THREAD = threading.Thread(target=loop, name="WriteProtectionMetrics", daemon=True)
        _METRICS_FLUSH_THREAD.start()


def stop_periodic_write_protection_metrics() -> None:
    with _WRITE_METRICS_LOCK:
        if _METRICS_FLUSH_STOP:
            _METRICS_FLUSH_STOP.set()
    _flush_without_raising("stop")


def _flush_at_exit() -> None:
    _flush_without_raising("atexit")


atexit.register(_flush_at_exit)


class _ApprovedCell:
    def __init__(self, value, *, value_known: bool = True):
        self.value = value
        self.value_known = value_known

def _scope_row_id(table: str, scope: object):
    """Return a protected row id; table/id/field scopes are table-exact."""
    text = str(scope or "")
    m = _TABLE_SCOPE.fullmatch(text)
    if m:
        return int(m.group(2)) if m.group(1) == table else None
    m = re.search(r"id=(\d+)", text)
    return int(m.group(1)) if m else None

def protected(row) -> bool:
    try: source = row["data_source"] if hasattr(row, "__getitem__") else getattr(row, "data_source", "")
    except (KeyError, TypeError): source = ""
    return any(m in str(source or "").lower() for m in CORRECTION_MARKERS)

def _same_value(value, logged_value) -> bool:
    if value is None or logged_value is None:
        return value is logged_value
    try:
        return float(value) == float(logged_value)
    except (TypeError, ValueError):
        return str(value) == str(logged_value)


def _approved_cell_values(conn, table: str, execute) -> dict[tuple[int, str], object]:
    """Return the latest apply_cell_fixes value for each exact cell scope.

    ``data_fix_log`` is an audit ledger, not a row lock.  The collector guard
    therefore uses only the exact ``table/id/field`` scopes emitted by
    apply_cell_fixes, and only the newest such entry for a cell.
    """
    cache_key = (id(conn), table)
    if cache_key in _APPROVED_CELL_CACHE:
        return _APPROVED_CELL_CACHE[cache_key]
    rows = execute(
        "SELECT scope, old_value_summary, new_value_summary, fix_rule, source FROM data_fix_log "
        "WHERE table_name ILIKE %s ORDER BY id DESC",
        (f"%{table}%",),
    ).fetchall()
    result = {}
    for row in rows:
        if len(row) == 4:  # compatibility with lightweight test/fake cursors
            scope, new_value, fix_rule, source = row
            old_value = None
        else:
            scope, old_value, new_value, fix_rule, source = row
        text_scope = str(scope or "")
        m = re.fullmatch(rf"{re.escape(table)}/(\d+)/([A-Za-z_][A-Za-z0-9_]*)", text_scope)
        if m:
            key = (int(m.group(1)), m.group(2))
            if key not in result and "apply_cell_fixes" in f"{fix_rule or ''} {source or ''}".lower():
                result[key] = _ApprovedCell(new_value)
            continue

        legacy_id = _LEGACY_ID_SCOPE.fullmatch(text_scope)
        marker_text = f"{fix_rule or ''} {source or ''}".lower()
        approval_marker = bool(re.search(r"(?:approval_ref\s*=|user[_ -]?approved|approved[_ -]?(?:by|ref|decision))", marker_text))
        if legacy_id and approval_marker:
            key = (int(legacy_id.group("id")), legacy_id.group("field"))
            if key not in result:
                result[key] = _ApprovedCell(new_value, value_known=new_value not in (None, ""))
            continue

        # Older approvals used a business-key scope such as
        # ``008700/2022Q0/operating_cf``.  Resolve it to the actual row id,
        # retaining only the named field.  This deliberately replaces the old
        # row-level fallback: unrelated fields in the same row remain writable.
        bm = _BUSINESS_SCOPE.fullmatch(text_scope)
        if not bm:
            continue
        if not approval_marker:
            continue
        field = bm.group("field")
        try:
            quarter_text = bm.group("quarter")
            quarter = None if quarter_text == "None" else int(quarter_text)
            if quarter is None:
                # QNone is the legacy spelling for an annual business scope.
                # Annual rows have historically used NULL, 0, or 4 as quarter.
                rows_for_scope = execute(
                    f"SELECT id FROM {table} WHERE stock_code=%s AND year=%s AND is_annual=%s ORDER BY id DESC",
                    (bm.group("code"), int(bm.group("year")), True),
                ).fetchall()
            else:
                rows_for_scope = execute(
                    f"SELECT id FROM {table} WHERE stock_code=%s AND year=%s AND quarter IS NOT DISTINCT FROM %s "
                    "AND is_annual=%s ORDER BY id DESC",
                    (bm.group("code"), int(bm.group("year")), quarter, quarter == 0),
                ).fetchall()
        except Exception:
            # SQLite compatibility does not implement IS NOT DISTINCT FROM in
            # older runtimes; retry with the two concrete NULL/non-NULL forms.
            if quarter is None:
                rows_for_scope = execute(
                    f"SELECT id FROM {table} WHERE stock_code=%s AND year=%s AND is_annual=%s ORDER BY id DESC",
                    (bm.group("code"), int(bm.group("year")), 1),
                ).fetchall()
            else:
                rows_for_scope = execute(
                    f"SELECT id FROM {table} WHERE stock_code=%s AND year=%s AND quarter=%s AND is_annual=%s ORDER BY id DESC",
                    (bm.group("code"), int(bm.group("year")), quarter, 1 if quarter == 0 else 0),
                ).fetchall()
        approved = _ApprovedCell(new_value, value_known=new_value not in (None, "", "DB value", "current", "old"))
        for row in rows_for_scope:
            result.setdefault((int(row[0]), field), approved)

        # A few legacy batch approvals kept a JSON field map in the summary.
        # When the scope names the row but not the field, accept those cells.
        if isinstance(new_value, str):
            try:
                parsed = json.loads(new_value)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, dict):
                for parsed_field, parsed_value in parsed.items():
                    if not _IDENT.fullmatch(str(parsed_field)):
                        continue
                    for row in rows_for_scope:
                        result.setdefault((int(row[0]), str(parsed_field)), _ApprovedCell(parsed_value))
    _APPROVED_CELL_CACHE[cache_key] = result
    return result


def approval_ref_authorizes_cell(table: str, row_id: int, field: str, approval_ref: str | None) -> bool:
    """Authorize an exact cell from the real approval ledger, fail closed."""
    if not approval_ref or not _APPROVAL_LEDGER.exists():
        return False
    try:
        import sqlite3
        with sqlite3.connect(f"file:{_APPROVAL_LEDGER}?mode=ro", uri=True) as db:
            row = db.execute(
                "SELECT decision, question FROM approvals WHERE approval_ref=? ORDER BY id DESC LIMIT 1",
                (str(approval_ref),),
            ).fetchone()
        if not row or str(row[0]).lower() != "approve":
            return False
        match = re.search(r"(?:산출물|artifact)\s*[=:]?\s*([^\s|,]+\.json)", str(row[1] or ""), re.I)
        if not match:
            return False
        artifact = Path(match.group(1))
        if not artifact.is_absolute():
            artifact = Path(__file__).resolve().parent / "research_outputs" / artifact.name
        doc = json.loads(artifact.read_text(encoding="utf-8"))
        for candidate in doc.get("candidates", doc.get("candidates_dry_run", [])):
            if (candidate.get("table", "financial_data") == table
                    and candidate.get("row_id") is not None
                    and int(candidate["row_id"]) == int(row_id)
                    and candidate.get("field") == field):
                return True
        return False
    except Exception:
        _METRICS_LOG.exception("approval authorization lookup failed ref=%s", approval_ref)
        return False


def _approval_override_caller_allowed() -> bool:
    """Require the real call-stack file to be an explicitly approved tool."""
    root = Path(__file__).resolve().parent
    frame = inspect.currentframe()
    try:
        frame = frame.f_back if frame else None
        while frame:
            try:
                relative = Path(frame.f_code.co_filename).resolve().relative_to(root).as_posix()
            except (OSError, ValueError):
                relative = ""
            if relative in _APPROVED_OVERRIDE_CALLERS:
                return True
            frame = frame.f_back
        return False
    finally:
        del frame


def safe_update(conn, table: str, row_id: int, updates: dict, *, collector: bool = False,
                approval_ref: str | None = None, writer: str | None = None,
                allow_null: bool = False, revert_backup_table: str | None = None,
                revert_run_id: str | None = None) -> dict:
    if not _IDENT.fullmatch(table) or not all(_IDENT.fullmatch(k) for k in updates):
        raise ValueError("invalid table/column identifier")
    is_sa = _sa_text is not None and conn.__class__.__module__.startswith("sqlalchemy")
    def execute(sql, params):
        if is_sa:
            bind = {}
            def repl(_match):
                name = f"p{len(bind)}"
                bind[name] = params[len(bind)]
                return f":{name}"
            return conn.execute(_sa_text(re.sub(r"%s", repl, sql)), bind)
        return conn.execute(sql, params)
    cur = execute(f"SELECT * FROM {table} WHERE id=%s", (row_id,)); row = cur.fetchone()
    writer = writer or _writer_name(1)
    result = {"updated": False, "protected": False, "skipped": [], "protected_fields": [],
              "protected_fields_count": 0, "updated_fields_count": 0,
              "skipped_fields_count": 0, "reason": None, "writer": writer,
              "approval_ref": approval_ref}
    if row is None:
        result["reason"] = "missing_row"; _record_metrics(writer, result); return result
    if hasattr(cur, "keys"):
        names = list(cur.keys())
    else:
        names = [d[0] for d in cur.description]
    data = dict(row._mapping) if hasattr(row, "_mapping") else dict(zip(names, row))
    if protected(data) and not (
        approval_ref
        and _approval_override_caller_allowed()
        and all(approval_ref_authorizes_cell(table, row_id, col, approval_ref) for col in updates)
    ):
        result.update(protected=True, reason="correction_marker",
                      protected_fields=list(updates),
                      protected_fields_count=len(updates))
        _record_metrics(writer, result)
        return result
    # ``collector`` remains accepted for source compatibility, but protection
    # is intentionally structural and applies to every caller.
    approved_cells = _approved_cell_values(conn, table, execute)
    authorized_cols = set()
    for col in list(updates):
        approved = approved_cells.get((row_id, col))
        authorized = bool(
            approval_ref
            and _approval_override_caller_allowed()
            and approval_ref_authorizes_cell(table, row_id, col, approval_ref)
        )
        if approval_ref and not authorized:
            _METRICS_LOG.warning(
                "safe_update rejected unauthorized approval override caller=%s writer=%s table=%s row_id=%s field=%s approval_ref=%s",
                _writer_name(1),
                writer, table, row_id, col, approval_ref,
            )
            if revert_run_id is None:
                # Fail closed: a supplied approval ref must cover this exact cell.
                result["protected"] = True
                result["reason"] = "unauthorized_approval_ref"
                result.setdefault("protected_fields", []).append(col)
                updates = {k: v for k, v in updates.items() if k != col}
                continue
        if authorized:
            authorized_cols.add(col)
            _METRICS_LOG.info("safe_update approval override writer=%s table=%s row_id=%s fields=%s approval_ref=%s", writer, table, row_id, sorted(updates), approval_ref)
        elif approved is not None and approved.value_known and not _same_value(updates[col], approved.value):
            result["protected"] = True
            result["reason"] = "approved_cell"
            result.setdefault("protected_fields", []).append(col)
            updates = {k: v for k, v in updates.items() if k != col}
        elif not approval_ref and approved is not None:
            # Equal-to-approved is idempotent and does not need an UPDATE.
            result["protected"] = True
            result.setdefault("protected_fields", []).append(col)
            result.setdefault("skipped", []).append(col)
            updates = {k: v for k, v in updates.items() if k != col}
    result["protected_fields_count"] = len(result.get("protected_fields", []))
    clean = {}
    supply = {"inst_net_buy", "frn_net_buy", "ind_net_buy", "inst_net_buy_amt", "frn_net_buy_amt", "ind_net_buy_amt"}
    allow_zero = table == "price_history" and (data.get("volume") or 0) == 0
    for col, value in updates.items():
        revert_null = value is None and revert_backup_table is not None
        if revert_null:
            backup_name = str(revert_backup_table)
            if (not revert_run_id or not approval_ref or not _IDENT.fullmatch(backup_name)
                    or not backup_name.startswith(f"{table}_bk_")
                    or not _approval_override_caller_allowed()
                    or not approval_ref_authorizes_cell(table, row_id, col, approval_ref)):
                result["skipped"].append(col); result["reason"] = "unauthorized_revert"; continue
            try:
                backup_row = execute(f"SELECT {col} FROM {backup_name} WHERE id=%s", (row_id,)).fetchone()
                logged = execute("SELECT new_value_summary, source FROM data_fix_log WHERE run_id=%s AND table_name=%s AND scope=%s ORDER BY id DESC LIMIT 1", (revert_run_id, table, f"{table}/{row_id}/{col}")).fetchone()
                if (backup_row is None or backup_row[0] is not None or logged is None
                        or not _same_value(data[col], logged[0])
                        or str(approval_ref) not in str(logged[1] or "")):
                    result["skipped"].append(col); result["reason"] = "revert_chain_mismatch"; continue
            except Exception:
                result["skipped"].append(col); result["reason"] = "revert_chain_mismatch"; continue
        if ((value is None and not (allow_null or revert_null)) or (value == 0 and not (col in supply and allow_zero) and col not in authorized_cols)):
            result["skipped"].append(col); continue
        clean[col] = value
    result["skipped_fields_count"] = len(result.get("skipped", []))
    if not clean:
        result["reason"] = "null_or_zero_input"; _record_metrics(writer, result); return result
    if is_sa:
        conn.execute(_sa_text(f"UPDATE {table} SET {', '.join(f'{k}=:{k}' for k in clean)} WHERE id=:row_id"), {**clean, "row_id": row_id})
    else:
        conn.execute(f"UPDATE {table} SET {', '.join(f'{k}=%s' for k in clean)} WHERE id=%s", [*clean.values(), row_id])
    result["updated"] = True
    result["updated_fields_count"] = len(clean)
    result["skipped_fields_count"] = len(result.get("skipped", []))
    _record_metrics(writer, result)
    return result


def safe_collector_update(conn, table: str, row_id: int, updates: dict) -> dict:
    """Compatibility alias; all callers now receive the same protection."""
    return safe_update(conn, table, row_id, dict(updates), collector=True, writer=_writer_name(1))
