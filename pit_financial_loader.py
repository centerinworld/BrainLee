"""Point-in-time financial loader for backtests and signals.

Unlike the legacy ledger readers, ``asof`` is mandatory: callers cannot
silently use the current ledger when reconstructing a historical decision.
The returned object is the same dict shape as :func:`pit_reader.get`.
"""
from __future__ import annotations

from datetime import date, datetime

from pit_reader import get as _get

FINANCIAL_FIELDS = (
    "revenue", "operating_profit", "eps", "bps", "total_equity", "net_income", "roe"
)


def _day(value):
    """Return a comparable ISO day for PostgreSQL date/datetime and text."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).replace("T", " ").strip()[:10]


def _value_kind_for_period(year, quarter, is_annual=False):
    if is_annual or int(quarter) == 0:
        return "연간"
    return "3개월"


def get(conn, code, field, period, fs=None, asof=None, value_kind=None):
    if asof is None:
        raise ValueError("pit_financial_loader.get requires asof")
    if isinstance(asof, (date, datetime)):
        asof = asof.isoformat()[:10]
    if value_kind is None:
        value_kind = _value_kind_for_period(period[0], period[1])
    return _get(conn, code, field, period, fs=fs, asof=asof, value_kind=value_kind)


def financials(conn, code, fields, period, fs=None, asof=None, value_kind=None):
    """Return ``{field: fact-or-None}`` using one explicit PIT date."""
    if asof is None:
        raise ValueError("pit_financial_loader.financials requires asof")
    return {field: get(conn, code, field, period, fs=fs, asof=asof,
                       value_kind=value_kind) for field in fields}


def financial_rows(conn, stock_codes, asof=None):
    """Load engine-shaped PIT rows without a current-ledger fallback.

    Missing PIT fields remain ``None`` in the row, so existing signal code
    fails closed (for example, a value screen cannot pass on missing EPS/BPS).
    The final elements retain PIT provenance for the common engine's evidence
    path: availability, source receipt, report type, and value-kind.
    """
    if asof is None:
        raise ValueError("pit_financial_loader.financial_rows requires asof")
    if not stock_codes:
        return {}
    placeholders = ",".join("?" for _ in stock_codes)
    rows = conn.execute(
        f"""SELECT stock_code, fiscal_year, fiscal_quarter, report_type, field,
                    value, value_kind, available_at, rcept_dt, source_rcept_no,
                    source_report, valid_until
               FROM financial_facts_pit
              WHERE stock_code IN ({placeholders})
                AND available_at <= ?
                AND rcept_dt IS NOT NULL
                AND substr(CAST(rcept_dt AS TEXT),1,10) <= ?
              ORDER BY stock_code, fiscal_year, fiscal_quarter, available_at DESC,
                       substr(CAST(rcept_dt AS TEXT),1,10) DESC,
                       CASE report_type WHEN 'CFS' THEN 0 ELSE 1 END,
                       source_rcept_no DESC""",
        [*stock_codes, str(asof)[:10], str(asof)[:10]],
    ).fetchall()
    # Keep every revision boundary. Collapsing to one row here would make a
    # later revision visible to earlier signal dates in the engine.
    grouped = {}
    for row in rows:
        if len(row) == 11:
            code, year, quarter, report_type, field, value, kind, available, rcept, report, valid = row
            # Legacy test doubles use the 11-column shape where column 8
            # is source_rcept_no, not rcept_dt.
            rcept_dt = available
            revision_id = rcept
        else:
            code, year, quarter, report_type, field, value, kind, available, rcept_dt, revision_id, report, valid = row
        if kind != _value_kind_for_period(year, quarter):
            continue
        key = (code, int(year), int(quarter), report_type, kind)
        bucket = grouped.setdefault(key, {}).setdefault(field, [])
        bucket.append((value, _day(available), _day(rcept_dt),
                       str(revision_id or ""), report, _day(valid)))

    out = {code: [] for code in stock_codes}
    for (code, year, quarter, report_type, kind), fields in grouped.items():
        # Build a cumulative snapshot at every observed revision boundary.
        boundaries = set()
        for values in fields.values():
            for c in values:
                boundaries.add((c[1], c[2], c[3]))
                if c[5]:
                    boundaries.add((c[5], c[5], "\uffff"))
        boundaries = sorted(boundaries)
        for boundary in boundaries:
            chosen = {}
            for field, candidates in fields.items():
                eligible = [c for c in candidates
                            if (c[1], c[2], c[3]) <= boundary
                            and (not c[5] or c[5] > boundary[0])]
                if eligible:
                    chosen[field] = max(eligible, key=lambda c: (c[1], c[2], c[3]))
            if not chosen:
                continue
            meta = max(chosen.values(), key=lambda c: (c[1], c[2], c[3]))
            vals = [chosen.get(field, (None, None, None, None, None, None))[0]
                    for field in FINANCIAL_FIELDS]
            out[code].append((year, quarter, vals[0], vals[1], vals[2], vals[3],
                              vals[4], vals[5], vals[6], 1 if kind == "연간" else 0,
                              meta[1], meta[2], report_type, kind, meta[4], meta[5], meta[3]))
    # Keep both bases until signal-date selection. A later CFS filing must not
    # displace an earlier signal's only visible OFS basis.
    for code in out:
        out[code].sort(key=lambda r: (r[0], r[1], _day(r[10]) or "", _day(r[11]) or "", r[16] or ""))
    return out
