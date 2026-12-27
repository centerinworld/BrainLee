#!/usr/bin/env python3
"""P1 fail-closed canonical read gate for the live signal/screener path.

Planner P1 (2026-09-20): replace raw ``price_history``/``financial_data`` reads
in the live strategy engines with fail-closed reads through the canonical/
quarantine layer, so that the price-jump / mixed-basis / invalid-OHLCV /
financial-anomaly quarantines documented in ``hermes.md`` actually block the
live signal path instead of being advisory.

Contract (``docs/codex_handoff_p1_read_gate_spec_20260920.md``):

* ``read_prices_failclosed`` — reads ONLY ``return_usable=1`` rows from
  ``canonical_price_history_v``.  A quarantined/invalid row is never returned,
  and its reason + count are returned in ``PriceGateResult.excluded`` so the
  caller records the exclusion (never a silent drop).
* ``read_financials_failclosed`` — reads ``financial_data`` through the shared
  ledger selector; canonical writes remain frozen.

This module is READ-ONLY: it issues no INSERT / UPDATE / DELETE / DDL, and it
never opens a raw SQLite connection of its own — the caller supplies ``conn``
(production passes ``connect_primary_db()``; tests pass ``:memory:``).
"""

from __future__ import annotations

from dataclasses import dataclass
from ledger_reader import read_financial_rows
from pit_reader import get as get_pit_fact

# Column allowlists (prevents SQL injection; keep these in sync with the
# canonical views/tables in price_integrity.py / data_write_gate.py).
_PRICE_COLUMNS = frozenset({
    "date", "open", "high", "low", "close", "volume",
    "inst_net_buy", "frn_net_buy", "ind_net_buy",
    "inst_net_buy_amt", "frn_net_buy_amt", "ind_net_buy_amt",
})
_FIN_COLUMNS = frozenset({
    "revenue", "operating_profit", "net_income",
    "total_assets", "total_liabilities", "total_equity",
    "depreciation_amortization",
    "capital_stock", "eps", "bps", "dps", "roe", "cash",
    "data_source", "source_row_id", "rule_version", "decision_reason",
    "quality_score", "updated_at",
})

_CASHFLOW_COLUMNS = frozenset({
    "operating_cf", "investing_cf", "financing_cf", "capex", "depreciation",
    "cash_end", "operating_cf_q", "investing_cf_q", "financing_cf_q",
    "capex_q", "depreciation_q", "data_source", "source_row_id",
    "updated_at",
})

# Tables whose rows are keyed by (stock_code, year, quarter, is_annual) and
# whose report_type is the CFS/OFS basis label.  Keeping this closed prevents
# SQL interpolation of an arbitrary table name.
_PREFERRED_PERIOD_TABLES = frozenset({"financial_data", "cash_flow_data"})
PREFERRED_REPORT_TYPE_CONFIG_KEY = "preferred_report_type"


@dataclass
class PriceGateResult:
    rows: list                 # usable rows only (return_usable=1), date-ordered
    total_in_window: int       # raw rows in the window (usable + excluded)
    usable: int                # len(rows)
    excluded: dict             # canonical_quality reason -> count
    excluded_rows: list        # [(date, reason), ...] audit trail (bounded)


def _validate_fields(fields, allowed: frozenset, what: str) -> list:
    bad = [f for f in fields if f not in allowed]
    if bad:
        raise ValueError(f"unsafe/unknown {what} field(s): {bad}")
    return list(fields)


def read_prices_failclosed(conn, stock_code: str, start: str, end: str, *,
                           fields=("date", "open", "high", "low", "close", "volume"),
                           allow_suspended: bool = False) -> PriceGateResult:
    """Read usable daily prices for one stock, fail-closed on the canonical view.

    Quarantined/invalid candles (``return_usable=0``) are never returned; their
    ``canonical_quality`` reason + count are returned for the caller to log.
    """
    cols = _validate_fields(fields, _PRICE_COLUMNS, "price")
    col_sql = ", ".join(cols)
    window = ("stock_code = ? AND substr(date,1,10) >= ? AND substr(date,1,10) <= ?")
    base = (stock_code, start, end)

    rows = conn.execute(
        f"SELECT {col_sql} FROM canonical_price_history_v "
        f"WHERE {window} AND return_usable = 1 ORDER BY date",
        base,
    ).fetchall()
    total = conn.execute(
        f"SELECT COUNT(*) FROM canonical_price_history_v WHERE {window}",
        base,
    ).fetchone()[0]

    excluded: dict = {}
    for quality, count in conn.execute(
        f"SELECT canonical_quality, COUNT(*) FROM canonical_price_history_v "
        f"WHERE {window} AND return_usable = 0 GROUP BY canonical_quality",
        base,
    ).fetchall():
        quality = quality or "unknown"
        if allow_suspended and quality == "suspended":
            continue
        excluded[quality] = count

    excluded_rows: list = []
    if excluded:
        for day, quality in conn.execute(
            f"SELECT substr(date,1,10), canonical_quality FROM canonical_price_history_v "
            f"WHERE {window} AND return_usable = 0 ORDER BY date LIMIT 50",
            base,
        ).fetchall():
            excluded_rows.append((day, quality or "unknown"))

    return PriceGateResult(rows=rows, total_in_window=total, usable=len(rows),
                           excluded=excluded, excluded_rows=excluded_rows)


def _pit_period_has_row(conn, stock_code: str, year: int, quarter: int,
                        report_type: str, as_of: str) -> bool:
    """Whether the PIT table has any row for this basis/period at ``as_of``.

    Used only to tell "period absent" (fallback allowed) from "period present
    but field NULL" (fallback forbidden).  A field-level absence must never be
    converted into a basis switch.
    """
    try:
        row = conn.execute(
            "SELECT 1 FROM financial_facts_pit "
            "WHERE stock_code=? AND fiscal_year=? AND fiscal_quarter=? "
            "AND report_type=? AND available_at<=? "
            "AND rcept_dt IS NOT NULL AND substr(CAST(rcept_dt AS TEXT),1,10)<=? "
            "AND (valid_until IS NULL OR valid_until>?) LIMIT 1",
            (stock_code, int(year), int(quarter), report_type,
             str(as_of)[:10], str(as_of)[:10], str(as_of)[:10]),
        ).fetchone()
    except Exception:
        return False
    return row is not None


def read_financials_failclosed(conn, stock_code: str, *, year=None, quarter=None,
                               is_annual: bool = False, report_type: str = "CFS",
                               fields=("revenue", "operating_profit", "net_income",
                                       "total_assets", "total_equity"),
                               as_of: str | None = None) -> list:
    """Read ledger financial facts using the dashboard's CFS-first selector.

    Canonical writes are frozen; consumers therefore read the authoritative
    ledger directly through :mod:`ledger_reader`.  ``as_of`` is retained for
    API compatibility, but ledger rows do not expose an availability column in
    the shared selector and are not filtered by it here.
    """
    cols = _validate_fields(fields, _FIN_COLUMNS, "financial")
    if as_of is not None:
        pit_q = int(quarter if quarter is not None else (0 if is_annual else 1))
        facts = [get_pit_fact(conn, stock_code, f, (int(year), pit_q), fs=report_type, asof=as_of)
                 for f in cols] if year is not None else []
        if not facts:
            return []
        if all(x is None for x in facts):
            # Distinguish "this basis has no row for the period" from "the
            # period exists but every requested field is NULL".  Only the
            # former may trigger a basis switch.
            if not _pit_period_has_row(conn, stock_code, int(year), pit_q, report_type, as_of):
                return []
            return [tuple(None for _ in cols)]
        # A present row with a missing field must stay NULL; it must never
        # borrow the other basis' value.
        return [tuple(x["value"] if x is not None else None for x in facts)]
    rows = read_financial_rows(conn, code=stock_code, year=year, quarter=quarter,
                               annual=is_annual, )
    names = ("id", "stock_code", "year", "quarter", "is_annual", "report_type",
             "revenue", "operating_profit", "net_income", "total_assets",
             "total_liabilities", "total_equity", "depreciation_amortization")
    out = []
    for row in rows:
        d = dict(zip(names, row))
        if str(d.get("report_type") or "CFS") != str(report_type):
            continue
        out.append(tuple(d.get(f) for f in cols))
    return out


def read_financials_preferred_failclosed(conn, stock_code: str, *, year=None,
                                         quarter=None, is_annual: bool = False,
                                         fields=("revenue", "operating_profit",
                                                 "net_income", "total_assets",
                                                 "total_equity"), as_of: str | None = None,
                                         default_report_type: str = "CFS") -> tuple[str, list]:
    """Read one canonical basis, applying the documented CFS→OFS fallback.

    An explicit ``preferred_report_type=OFS`` is authoritative and never falls
    back to CFS.  Without an OFS preference, CFS is attempted first and OFS is
    used only when no canonical row exists for the requested period.  Missing
    fields do not trigger a basis switch, preventing silent CFS/OFS mixing.
    Returns ``(basis_used, rows)`` for auditability.
    """
    preferred = preferred_report_type_for(conn, stock_code, default_report_type)
    rows = read_financials_failclosed(
        conn, stock_code, year=year, quarter=quarter, is_annual=is_annual,
        report_type=preferred, fields=fields, as_of=as_of,
    )
    if rows or preferred == "OFS":
        return preferred, rows
    fallback = read_financials_failclosed(
        conn, stock_code, year=year, quarter=quarter, is_annual=is_annual,
        report_type="OFS", fields=fields, as_of=as_of,
    )
    return ("OFS", fallback) if fallback else (preferred, rows)


def preferred_report_type_for(conn, stock_code: str, default: str = "CFS") -> str:
    """Return the explicit per-stock basis preference, defaulting to CFS.

    A missing/invalid config row is CFS, exactly like the read helper.  A
    database without ``stock_collection_config`` (tests, old snapshots) also
    behaves as CFS rather than crashing a reader.
    """
    try:
        cfg = conn.execute(
            "SELECT config_value FROM stock_collection_config "
            "WHERE stock_code=? AND config_key=? LIMIT 1",
            (stock_code, PREFERRED_REPORT_TYPE_CONFIG_KEY),
        ).fetchone()
    except Exception:
        cfg = None
    pref = str(cfg[0]).upper() if cfg and cfg[0] else str(default).upper()
    return pref if pref in {"CFS", "OFS"} else "CFS"


def preferred_period_source(table: str = "financial_data", alias: str = "f") -> str:
    """SQL source yielding exactly one row per financial period and stock.

    The basis is selected at the *period* level:

    * explicit ``preferred_report_type=OFS`` -> that OFS row only (no CFS row
      may be substituted, and if OFS is absent the period yields no row);
    * otherwise CFS wins whenever a CFS row exists for the period;
    * OFS (and legacy NULL) rows are used only when no CFS row exists.

    The returned source exposes the original table columns plus
    ``_pref_basis`` (the chosen basis) and is safe to use as
    ``FROM {preferred_period_source()} f``.  No field-level COALESCE is used,
    so a NULL field in the chosen row stays NULL.
    """
    if table not in _PREFERRED_PERIOD_TABLES:
        raise ValueError(f"unsupported financial table: {table!r}")
    if not alias.replace("_", "").isalnum():
        raise ValueError(f"unsafe SQL alias: {alias!r}")
    cfg_alias = f"_cfg_{alias}"
    ranked_alias = f"_ranked_{alias}"
    return f"""(
        SELECT * FROM (
            SELECT {alias}.*,
                   COALESCE({cfg_alias}.pref_basis, 'CFS') AS _pref_basis,
                   COALESCE({alias}.report_type, 'CFS') AS _basis_used,
                   ROW_NUMBER() OVER (
                       PARTITION BY {alias}.stock_code, {alias}.year,
                           CASE WHEN {alias}.is_annual THEN 0
                                ELSE COALESCE({alias}.quarter, -1) END
                       ORDER BY
                           CASE
                               WHEN COALESCE({cfg_alias}.pref_basis, 'CFS') = 'OFS'
                                    AND {alias}.report_type = 'OFS' THEN 0
                               WHEN COALESCE({cfg_alias}.pref_basis, 'CFS') <> 'OFS'
                                    AND {alias}.report_type = 'CFS' THEN 0
                               WHEN COALESCE({cfg_alias}.pref_basis, 'CFS') <> 'OFS'
                                    AND {alias}.report_type IS NULL THEN 1
                               WHEN COALESCE({cfg_alias}.pref_basis, 'CFS') <> 'OFS'
                                    AND {alias}.report_type = 'OFS' THEN 2
                               ELSE 3
                           END,
                           {alias}.id DESC
                   ) AS _pref_rn
            FROM {table} {alias}
            LEFT JOIN (
                SELECT stock_code,
                       MAX(CASE WHEN config_key = '{PREFERRED_REPORT_TYPE_CONFIG_KEY}'
                                 AND UPPER(config_value) = 'OFS' THEN 'OFS' END) AS pref_basis
                FROM stock_collection_config
                GROUP BY stock_code
            ) {cfg_alias} ON {cfg_alias}.stock_code = {alias}.stock_code
            WHERE ({alias}.report_type IN ('CFS', 'OFS') OR {alias}.report_type IS NULL)
        ) {ranked_alias}
        WHERE {ranked_alias}._pref_rn = 1
          AND ({ranked_alias}._pref_basis <> 'OFS' OR {ranked_alias}.report_type = 'OFS')
    )"""


_FINANCIAL_DEFAULT_COLUMNS = (
    "revenue", "operating_profit", "net_income", "total_assets",
    "total_liabilities", "total_equity", "depreciation_amortization",
    "eps", "bps", "roe",
)
_CASHFLOW_DEFAULT_COLUMNS = (
    "operating_cf", "investing_cf", "financing_cf", "capex", "depreciation",
    "cash_end", "operating_cf_q", "investing_cf_q", "financing_cf_q",
    "capex_q", "depreciation_q",
)


def _row_dicts(cursor, rows) -> list[dict]:
    names = [d[0] for d in (cursor.description or ())]
    return [dict(zip(names, row)) for row in rows]


def read_period_preferred(conn, stock_code: str, *, year: int,
                          quarter: int | None = None, is_annual: bool = False,
                          table: str = "financial_data", columns=None) -> tuple[str, list[dict]]:
    """Read one exact period with period-level CFS→OFS fallback.

    Returns ``(basis_used, rows)``.  ``basis_used`` is the explicit preference
    when the period has no row at all; otherwise it is the basis of the
    selected row.  There is never more than one row for a period.
    """
    if table not in _PREFERRED_PERIOD_TABLES:
        raise ValueError(f"unsupported financial table: {table!r}")
    cols = tuple(columns or (_FINANCIAL_DEFAULT_COLUMNS if table == "financial_data"
                             else _CASHFLOW_DEFAULT_COLUMNS))
    allowed = _FIN_COLUMNS if table == "financial_data" else _CASHFLOW_COLUMNS
    _validate_fields(cols, allowed, table)
    where = ["p.stock_code = ?", "p.year = ?", "p.is_annual = ?"]
    args: list = [stock_code, int(year), bool(is_annual)]
    if quarter is not None:
        where.append("p.quarter = ?")
        args.append(int(quarter))
    select_cols = ", ".join(f"p.{c}" for c in cols)
    identity = ", ".join(f"p.{c}" for c in ("year", "quarter", "is_annual"))
    sql = (f"SELECT p.stock_code, {identity}, {select_cols}, p._basis_used AS basis_used "
           f"FROM {preferred_period_source(table, 'p')} p WHERE {' AND '.join(where)}")
    cur = conn.execute(sql, tuple(args))
    rows = _row_dicts(cur, cur.fetchall())
    basis = rows[0]["basis_used"] if rows else preferred_report_type_for(conn, stock_code)
    return basis, rows


def read_series_preferred(conn, stock_code: str, *, is_annual: bool = False,
                          limit: int | None = None, table: str = "financial_data",
                          columns=None, descending: bool = True) -> tuple[str, list[dict]]:
    """Read a stock's period series with one basis chosen per period.

    ``basis_used`` is a single basis when every returned period used it, or
    ``MIXED`` when CFS-only and OFS-only periods coexist (audit signal).  It is
    the explicit preference when the series is empty.
    """
    if table not in _PREFERRED_PERIOD_TABLES:
        raise ValueError(f"unsupported financial table: {table!r}")
    cols = tuple(columns or (_FINANCIAL_DEFAULT_COLUMNS if table == "financial_data"
                             else _CASHFLOW_DEFAULT_COLUMNS))
    allowed = _FIN_COLUMNS if table == "financial_data" else _CASHFLOW_COLUMNS
    _validate_fields(cols, allowed, table)
    select_cols = ", ".join(f"p.{c}" for c in cols)
    identity = ", ".join(f"p.{c}" for c in ("year", "quarter", "is_annual"))
    order = "p.year DESC, p.quarter DESC" if descending else "p.year ASC, p.quarter ASC"
    sql = (f"SELECT p.stock_code, {identity}, {select_cols}, p._basis_used AS basis_used "
           f"FROM {preferred_period_source(table, 'p')} p "
           f"WHERE p.stock_code = ? AND p.is_annual = ? ORDER BY {order}")
    args: list = [stock_code, bool(is_annual)]
    if limit is not None:
        sql += " LIMIT ?"
        args.append(int(limit))
    cur = conn.execute(sql, tuple(args))
    rows = _row_dicts(cur, cur.fetchall())
    bases = {r["basis_used"] for r in rows}
    if not rows:
        basis = preferred_report_type_for(conn, stock_code)
    elif len(bases) == 1:
        basis = next(iter(bases))
    else:
        basis = "MIXED"
    return basis, rows


def preferred_report_type_period_predicate(alias: str = "f",
                                           table: str = "financial_data") -> str:
    """SQL predicate keeping only the preferred basis for each period.

    Unlike :func:`preferred_period_source`, this does not deduplicate the
    chosen basis' data-source rows, so callers that build field-level maps
    (for example cash-flow capex/depreciation fallbacks) keep every row of the
    selected basis.

    * explicit ``preferred_report_type=OFS`` -> OFS rows only, never CFS;
    * otherwise CFS rows where a CFS row exists for the period;
    * OFS rows only where the period has no CFS row;
    * legacy NULL rows only where the period has no CFS row and no explicit
      OFS preference.
    """
    if table not in _PREFERRED_PERIOD_TABLES:
        raise ValueError(f"unsupported financial table: {table!r}")
    if not alias.replace("_", "").replace(".", "").isalnum():
        raise ValueError(f"unsafe SQL alias: {alias!r}")
    a = alias
    period_match = (
        f"c.stock_code = {a}.stock_code AND c.year = {a}.year AND "
        f"(CASE WHEN c.is_annual THEN 0 ELSE COALESCE(c.quarter, -1) END) = "
        f"(CASE WHEN {a}.is_annual THEN 0 ELSE COALESCE({a}.quarter, -1) END)"
    )
    pref_ofs = (
        "EXISTS (SELECT 1 FROM stock_collection_config pc "
        f"WHERE pc.stock_code = {a}.stock_code "
        f"AND pc.config_key = '{PREFERRED_REPORT_TYPE_CONFIG_KEY}' "
        "AND UPPER(pc.config_value) = 'OFS')"
    )
    cfs_exists = (
        f"EXISTS (SELECT 1 FROM {table} c WHERE {period_match} "
        "AND (c.report_type = 'CFS' OR c.report_type IS NULL))"
    )
    return (
        f"(({a}.report_type = 'CFS' AND NOT {pref_ofs}) "
        f"OR ({a}.report_type = 'OFS' AND ({pref_ofs} OR NOT {cfs_exists})) "
        f"OR ({a}.report_type IS NULL AND NOT {pref_ofs} AND NOT {cfs_exists}))"
    )


def pick_preferred_period_rows(rows, *, period_key, report_type_key: str = "report_type",
                               preferred: str = "CFS") -> list:
    """Pick one row per period from an already-fetched CFS/OFS row list.

    This is the row-level equivalent of :func:`preferred_period_source` for
    small auxiliary financial tables that do not share the canonical
    ``financial_data`` shape.  An explicit OFS preference never falls back to
    CFS.  Otherwise CFS wins per period and OFS is used only for periods with
    no CFS (or legacy NULL) row.
    """
    preferred = str(preferred or "CFS").upper()
    if preferred not in {"CFS", "OFS"}:
        preferred = "CFS"
    by_period: dict = {}
    order: list = []
    for row in rows:
        def _get(key):
            if callable(key):
                return key(row)
            try:
                return row[key]
            except (KeyError, IndexError, TypeError):
                try:
                    return getattr(row, key)
                except Exception:
                    return None
        period = _get(period_key)
        basis = str(_get(report_type_key) or "CFS").upper()
        if basis not in {"CFS", "OFS"}:
            basis = "CFS"
        if period not in by_period:
            by_period[period] = {}
            order.append(period)
        by_period[period].setdefault(basis, row)
    picked = []
    for period in order:
        variants = by_period[period]
        if preferred == "OFS":
            chosen = variants.get("OFS")
        else:
            chosen = variants.get("CFS") or variants.get("OFS")
        if chosen is not None:
            picked.append(chosen)
    return picked
