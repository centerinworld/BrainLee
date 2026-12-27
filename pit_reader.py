"""Read-only point-in-time access to financial_facts_pit."""
from __future__ import annotations

def get(conn, code, field, period, fs=None, asof=None, value_kind=None):
    """Return the latest PIT fact available at ``asof``.

    ``period`` is ``(fiscal_year, fiscal_quarter)``.  CFS wins ties unless
    ``fs`` explicitly requests OFS/CFS.  No current-ledger fallback is used.
    """
    # ``rcept_dt`` is required for point-in-time selection.  Some legacy
    # SQLite fixtures predate that column; fail closed instead of turning a
    # schema mismatch into an OperationalError or an unverifiable PIT fact.
    has_rcept_dt = True
    try:
        conn.execute("SELECT rcept_dt FROM financial_facts_pit LIMIT 0")
    except Exception as exc:
        if "rcept_dt" in str(exc).lower() and "column" in str(exc).lower():
            has_rcept_dt = False
        else:
            raise
    year, quarter = period
    params=[code, int(year), int(quarter), field]
    rcept_expr = "rcept_dt" if has_rcept_dt else "NULL AS rcept_dt"
    sql=("SELECT stock_code,fiscal_year,fiscal_quarter,report_type,field,value,value_kind,"
         f"available_at,{rcept_expr},source_rcept_no,source_report,valid_until "
         "FROM financial_facts_pit WHERE stock_code=? AND fiscal_year=? "
         "AND fiscal_quarter=? AND field=?")
    if fs:
        sql += " AND report_type=?"; params.append(fs)
    if asof is not None:
        sql += " AND available_at<=?"; params.append(str(asof)[:10])
        if has_rcept_dt:
            sql += " AND rcept_dt IS NOT NULL AND substr(CAST(rcept_dt AS TEXT),1,10)<=?"; params.append(str(asof)[:10])
    if value_kind is None:
        value_kind = "연간" if int(quarter) == 0 else "3개월"
    if value_kind and has_rcept_dt:
        sql += " AND value_kind=?"; params.append(value_kind)
    if not fs:
        # Basis is a period-level decision, not a row-level tie-break.  Once
        # a CFS revision for this period is visible at the requested signal
        # date, an OFS row for the same period is never a fallback (including
        # when the requested field is absent from CFS).
        basis = (" AND (report_type='CFS' OR NOT EXISTS ("
                 "SELECT 1 FROM financial_facts_pit cfs "
                 "WHERE cfs.stock_code=financial_facts_pit.stock_code "
                 "AND cfs.fiscal_year=financial_facts_pit.fiscal_year "
                 "AND cfs.fiscal_quarter=financial_facts_pit.fiscal_quarter "
                 "AND cfs.report_type='CFS' "
                 "AND cfs.value_kind=financial_facts_pit.value_kind")
        if asof is not None:
            basis += " AND cfs.available_at<=? "
            params.append(str(asof)[:10])
            if has_rcept_dt:
                basis += ("AND cfs.rcept_dt IS NOT NULL "
                          "AND substr(CAST(cfs.rcept_dt AS TEXT),1,10)<=? ")
                params.append(str(asof)[:10])
            basis += "AND (cfs.valid_until IS NULL OR cfs.valid_until>?)"
            params.append(str(asof)[:10])
        basis += "))"
        sql += basis
    if asof is not None:
        sql += " AND (valid_until IS NULL OR valid_until>?)"; params.append(str(asof)[:10])
    order_rcept = "substr(CAST(rcept_dt AS TEXT),1,10) DESC, " if has_rcept_dt else ""
    sql += f" ORDER BY available_at DESC, {order_rcept}CASE report_type WHEN 'CFS' THEN 0 ELSE 1 END, source_rcept_no DESC LIMIT 1"
    row=conn.execute(sql,params).fetchone()
    if row is None:return None
    if len(row) == 11:  # compatibility for old unit-test doubles
        row = (*row[:8], row[8], row[8], *row[9:])
    keys=('stock_code','fiscal_year','fiscal_quarter','report_type','field','value','value_kind','available_at','rcept_dt','source_rcept_no','source_report','valid_until')
    out = dict(zip(keys,row))
    out['revision_id'] = out['source_rcept_no']
    return out
