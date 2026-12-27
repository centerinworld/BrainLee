"""Shared read-only financial group/unit checks for review scripts."""
from collections import defaultdict
import fin_truth
import fin_norm

def check_financial_groups(conn_rows, corrections):
    rows=[dict(r) for r in conn_rows]
    out=[]; groups=defaultdict(list)
    for r in rows:
        if r.get('field')=='net_income': groups[(r.get('stock_code'),r.get('year'),r.get('report_type') or 'CFS')].append(r)
    for key, rs in groups.items():
        vals={}
        for r in rs:
            q=int(r.get('quarter') or 0); kind=fin_truth.financial_column_kind(r,'net_income'); v=corrections.get(('financial_data',r.get('id'),'net_income'),r.get('net_income'))
            vals[(q,bool(r.get('is_annual')))] = v
        annual=next((v for (q,a),v in vals.items() if q==0),None)
        q4=next((v for (q,a),v in vals.items() if q==4 and not a),None)
        qvals=[vals.get((q,False)) for q in (1,2,3)]
        if int(key[1]) >= 2023:
            ytd3=fin_norm.ytd3(str(key[0]),int(key[1]),str(key[2]),'net_income')
            # D-6: Q4 is annual minus the reported Q3 cumulative value.
            flow_ok=annual is not None and ytd3 is not None and q4 is not None and abs(float(q4)-(float(annual)-float(ytd3)))<=2_000_000
        else:
            flow_ok=all(v is not None for v in [annual,q4,*qvals]) and abs(float(annual)-sum(float(v) for v in [*qvals,q4]))<=2_000_000
        copies=[v for (q,a),v in vals.items() if q==4 and a]
        copy_ok=all(abs(float(v)-float(annual))<=max(2_000_000,abs(float(annual))*.01) for v in copies) if annual is not None else False
        out.append({'key':key,'flow_q4_equals_annual':flow_ok,'annual_copies_equal':copy_ok,'pass':flow_ok and copy_ok})
    return out

def check_units(conn, corrections, expected_fn):
    result=[]
    for key, cells in corrections.items() if isinstance(corrections,dict) else []:
        result.append({'key':key,'pass':all(expected_fn(c) is not None for c in cells)})
    return result
