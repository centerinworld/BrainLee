"""Read-only, ledger-first financial selectors.

Selection matches the dashboard financial-table queries (``routes/dart_excel.py``
lines 1216-1284): CFS wins the report-type tie; annual prefers quarter 0 and
falls back to an annual quarter-4 copy; quarterly rows are ``is_annual=false``.
"""
from __future__ import annotations

def _read(conn, table, code=None, year=None, quarter=None, annual=None, *, full=False):
    where=[]; args=[]
    if code is not None: where.append("stock_code=?"); args.append(code)
    if year is not None: where.append("year=?"); args.append(year)
    if quarter is not None: where.append("quarter=?"); args.append(quarter)
    if annual is True:
        where.append("is_annual=true AND quarter IN (0,4)")
    elif annual is False:
        where.append("is_annual=false AND quarter BETWEEN 1 AND 4")
    pred=" AND ".join(where) or "TRUE"
    # Dashboard tie-break: routes/dart_excel.py:1221-1230 and :1259-1267.
    order="CASE WHEN report_type='CFS' THEN 0 ELSE 1 END, CASE WHEN quarter=0 THEN 0 ELSE 1 END, id DESC"
    if table == "financial_data":
        cols = ("id,stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income,total_assets,total_liabilities,total_equity,depreciation_amortization"
                if full else "stock_code,year,quarter,revenue,operating_profit,report_type,is_annual")
    else:
        cols = ("id,stock_code,year,quarter,is_annual,report_type,operating_cf,investing_cf,financing_cf,capex,depreciation,"
                "operating_cf_q,investing_cf_q,financing_cf_q,capex_q,depreciation_q"
                if full else "stock_code,year,quarter,operating_cf,investing_cf,financing_cf,capex,capex_q,report_type,is_annual")
    return conn.execute(f"SELECT {cols} FROM {table} WHERE {pred} ORDER BY stock_code,year,quarter,{order}", tuple(args)).fetchall()

def read_financials(conn, code=None, year=None, quarter=None, annual=None):
    return _read(conn, "financial_data", code, year, quarter, annual)

def read_cashflow(conn, code=None, year=None, quarter=None, annual=None):
    return _read(conn, "cash_flow_data", code, year, quarter, annual)


def read_financial_rows(conn, **filters):
    """Full ledger rows in the dashboard's selection order."""
    return _read(conn, "financial_data", full=True, **filters)


def read_cashflow_rows(conn, **filters):
    """Full cash-flow ledger rows in the dashboard's selection order."""
    return _read(conn, "cash_flow_data", full=True, **filters)
