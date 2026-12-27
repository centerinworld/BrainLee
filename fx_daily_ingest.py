"""Daily foreign-reporting financial payload preparation (no raw DART writes)."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import date
import fin_truth

FIELDS = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")

def prepare_fx_payload(stock_code, year, quarter, report_type, values, fnguide=None):
    """Return (payload, reason). ``payload`` is KRW and marked ``+fx_ecos``.

    FnGuide is retained only when it agrees with the ECOS/fin_truth value within
    the approved 0.5%/2m tolerance; otherwise the ECOS value is used.
    """
    fnguide = fnguide or {}
    out = dict(values)
    used = {}
    for field in FIELDS:
        if values.get(field) is None:
            continue
        kind = fin_truth.financial_column_kind({"quarter": quarter, "is_annual": quarter == 0}, field)
        expected = fin_truth.expected_financial_krw(stock_code, year, quarter, report_type, field, kind)
        if expected is None:
            return None, {"reason": "EXPECTED_NONE", "field": field}
        fg = fnguide.get(field)
        if fg is not None and abs(float(fg) - float(expected)) <= max(2_000_000, abs(float(expected)) * 0.005):
            out[field] = float(fg); used[field] = "fnguide"
        else:
            out[field] = float(expected); used[field] = "ecos"
    out["data_source"] = str(out.get("data_source") or "dart") + "+fx_ecos"
    out["fx_basis"] = "ECOS"
    out["fx_fields"] = used
    return out, None

@contextmanager
def fx_advisory_lock(conn, key=2030103010):
    """Session advisory lock shared by daily 00:30/03:30 paths."""
    conn.execute("SELECT pg_advisory_lock(%s)", (key,))
    try:
        yield
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (key,))
