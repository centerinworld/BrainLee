"""Shared D-6 Q4 writer for annual financial statements."""
from fin_truth import expected_financial_fnguide_basis, financial_column_kind, _raw_cf, _raw_financial
from write_protection import safe_collector_update
from ledger_reader import read_financial_rows, read_cashflow_rows
from data_write_gate import gate_cashflow_row
from scripts.review import da_evidence

FIELDS=("revenue","operating_profit","net_income","operating_cf","investing_cf","financing_cf","capex")
CF_FIELDS=("operating_cf","investing_cf","financing_cf","capex")
CF=set(CF_FIELDS)

_FIN_ROW_INDEX = {'revenue': 6, 'operating_profit': 7, 'net_income': 8}
_CF_ROW_INDEX = {'operating_cf': 6, 'investing_cf': 7, 'financing_cf': 8, 'capex': 9}

def _guard_da_if_present(conn, code, year, fs, row_id, current, candidate, components=None, *, apply=False):
    """D&A is opt-in here; D-6 never invents components from a total."""
    if candidate is None:
        return {"updated": False, "reason": "no_da_candidate"}
    if not components:
        return {"updated": False, "reason": "da_evidence_required"}
    cell = da_evidence.CellKey(str(code).zfill(6), int(year), 4, str(fs), "depreciation_amortization")
    return da_evidence.guarded_update(
        conn, "financial_data", row_id, field=cell.field, components=components,
        current_value=current, candidate_value=candidate, apply=apply, writer=__name__)

def build_q4(conn, code, year, fs, *, raw_guard=True):
    vals={}
    for f in FIELDS:
        kind=financial_column_kind({'quarter':4,'is_annual':False},f)
        raw=(_raw_cf(code,year,3,fs,f) if f in CF else _raw_financial(code,year,3,fs,f))
        annual_raw=(_raw_cf(code,year,0,fs,f) if f in CF else _raw_financial(code,year,0,fs,f))
        # D-6 is only valid when annual and Q3 inputs exist in the same
        # requested statement scope; otherwise annual and quarter bases can
        # be mixed into one Q4 cell.
        if raw_guard and (raw is None or annual_raw is None):
            continue
        v=expected_financial_fnguide_basis(code,year,4,fs,f,kind)
        if v is not None: vals[f]=v
    if not vals: return {'status':'held','reason':'ANNUAL_OR_Q3_RAW_MISSING','fields':[]}
    ok, vals, reason = gate_cashflow_row(conn, {
        'stock_code': code, 'year': year, 'quarter': 4, 'is_annual': False,
        'report_type': fs, 'data_source': 'q4_d6_fnguide', **vals,
    })
    if not ok:
        return {'status': 'held', 'reason': reason, 'fields': []}
    vals = {k: vals.get(k) for k in FIELDS if vals.get(k) is not None}
    frows = [r for r in read_financial_rows(conn, code=code, year=year, quarter=4, annual=False) if r[5] == fs]
    crows = [r for r in read_cashflow_rows(conn, code=code, year=year, quarter=4, annual=False) if r[5] == fs]
    frow = frows[0] if frows else None
    crow = crows[0] if crows else None
    if frow is None:
        conn.execute("INSERT INTO financial_data(stock_code,year,quarter,is_annual,report_type,data_source) VALUES(%s,%s,4,false,%s,%s) ON CONFLICT (stock_code,year,quarter,is_annual,report_type) DO NOTHING",(code,year,fs,'q4_d6_fnguide'))
        frow = [r for r in read_financial_rows(conn, code=code, year=year, quarter=4, annual=False) if r[5] == fs][0]
    if crow is None:
        conn.execute("INSERT INTO cash_flow_data(stock_code,year,quarter,is_annual,report_type,data_source) VALUES(%s,%s,4,false,%s,%s) ON CONFLICT (stock_code,year,quarter,is_annual,report_type) DO NOTHING",(code,year,fs,'q4_d6_fnguide'))
        crow = [r for r in read_cashflow_rows(conn, code=code, year=year, quarter=4, annual=False) if r[5] == fs][0]
    # D-6 is fill-only: zero is an existing value, not a missing value.
    # Filter before safe_collector_update so no UPDATE can replace a non-NULL
    # financial or cash-flow cell, even when callers pass raw_guard/override.
    fin_updates = {
        k: v for k, v in vals.items()
        if k not in CF and frow[_FIN_ROW_INDEX[k]] is None
    }
    cf_updates = {
        k: v for k, v in vals.items()
        if k in CF and crow[_CF_ROW_INDEX[k]] is None
    }
    fres=safe_collector_update(conn,'financial_data',frow[0],fin_updates) if fin_updates else {'updated': False, 'reason': 'fill_only'}
    cres=safe_collector_update(conn,'cash_flow_data',crow[0],cf_updates) if cf_updates else {'updated': False, 'reason': 'fill_only'}
    changed=fres.get('updated') or cres.get('updated')
    return {'status':'updated' if changed else 'held','reason':fres.get('reason') or cres.get('reason'),'fields':list(vals)}
