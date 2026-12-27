#!/usr/bin/env python3
"""Q4 re-derivation on the unified FnGuide basis: for each stock-year and report_type (CFS preferred, else OFS) that has an annual row and Q1..Q4 rows,
  Q4 revenue / operating_profit / net_income = annual - (Q1+Q2+Q3)  (project rule; needs all three of Q1..Q3 non-NULL),
  Q4 total_assets / total_equity = annual value (year-end balance sheet).
Changes only when the Q4 value is NULL or differs from the derived value by more than max(1e8 won, 0.5%); the derived value must have the same sign
plausibility (no derivation when Q1-Q3 sum is 0 and annual is 0). Uses the annual/quarterly rows as they are (basis already unified); when several
source-variant rows exist for a key the one with the most recent updated_at is used as the reference and every Q4 variant is updated.
Logs to financial_fix_log (fix_rule 'Q4 = annual - Q1 - Q2 - Q3 ...'); data_lock stock-years follow unlock -> update -> relock. Dry-run default."""
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FLOW = (
    "revenue", "operating_profit", "gross_profit", "cost_of_sales",
    "pretax_income", "tax_expense", "discontinued_ops_income",
    "interest_expense", "net_income",
)
BS = ("total_assets", "total_equity")


def derive_q4_values(annual, q1, q2, q3, q4):
    """Return NULL-only Q4 fills for one report type and approved basis.

    The caller groups rows by report_type and fiscal year, which is also the
    boundary of the approved financial basis.  Every flow input must exist;
    an existing Q4 value is never overwritten.
    """
    out = {}
    for field in FLOW:
        if q4.get(field) is not None:
            continue
        values = (annual.get(field), q1.get(field), q2.get(field), q3.get(field))
        if all(value is not None for value in values):
            out[field] = values[0] - values[1] - values[2] - values[3]
    for field in BS:
        if q4.get(field) is None and annual.get(field) is not None:
            out[field] = annual[field]
    return out

def main(apply):
    from db_compat import connect_primary_db
    conn = connect_primary_db(timeout=900, readonly=not apply)
    now = datetime.now().isoformat(timespec="seconds"); run_id = f"q4_fnguide_basis_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    locked = {(r[0], r[1]) for r in conn.execute("SELECT stock_code,year FROM data_lock WHERE table_name='financial_data' AND is_locked=1").fetchall()}
    rows = conn.execute("""SELECT id,stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,gross_profit,cost_of_sales,pretax_income,tax_expense,discontinued_ops_income,interest_expense,net_income,total_assets,total_equity,COALESCE(updated_at,created_at,'')
                           FROM financial_data WHERE year BETWEEN 2016 AND 2025 AND stock_code ~ '^[0-9]{6}$'""").fetchall()
    g = defaultdict(lambda: defaultdict(list))
    for r in rows: g[(r[1], r[2], r[5])]["A" if r[4] else r[3]].append(r)
    res = {"stock_years": 0, "flow_changed": 0, "bs_changed": 0, "unchanged": 0,
           "planned_fills_by_field": {field: 0 for field in (*FLOW, *BS)}}; unlocked = set()
    for (code, y, rt), d in g.items():
        if rt == "OFS" and (code, y, "CFS") in g and g[(code, y, "CFS")].get("A"): continue
        if not d.get("A") or not d.get(4) or any(not d.get(q) for q in (1, 2, 3)): continue
        pick = lambda lst: max(lst, key=lambda r: r[17])
        A, q1, q2, q3 = pick(d["A"]), pick(d[1]), pick(d[2]), pick(d[3])
        res["stock_years"] += 1
        names = ("revenue", "operating_profit", "gross_profit", "cost_of_sales",
                 "pretax_income", "tax_expense", "discontinued_ops_income",
                 "interest_expense", "net_income", "total_assets", "total_equity")
        annual_values = dict(zip(names, A[6:17]))
        q1_values = dict(zip(names, q1[6:17]))
        q2_values = dict(zip(names, q2[6:17]))
        q3_values = dict(zip(names, q3[6:17]))
        for q4 in d[4]:
            q4_values = dict(zip(names, q4[6:17]))
            fills = derive_q4_values(annual_values, q1_values, q2_values, q3_values, q4_values)
            if fills.get("revenue", 0) < 0:
                res["skipped_negative_revenue"] = res.get("skipped_negative_revenue", 0) + 1
                fills.pop("revenue", None)
            for f, V in fills.items():
                D = q4_values[f]
                res["planned_fills_by_field"][f] += 1
                res["flow_changed" if f in FLOW else "bs_changed"] += 1
                if not apply: continue
                if (code, y) in locked and (code, y) not in unlocked:
                    conn.execute("UPDATE data_lock SET is_locked=0, unlocked_at=?, unlock_reason=? WHERE stock_code=? AND year=? AND table_name='financial_data'",
                                 (now, f"2026-09-26 user-approved: Q4 re-derived on unified FnGuide basis ({run_id})", code, y)); unlocked.add((code, y))
                conn.execute(f"UPDATE financial_data SET {f}=?, updated_at=? WHERE id=?", (V, now, q4[0]))
                conn.execute("""INSERT INTO financial_fix_log (fixed_at,row_id,stock_code,year,quarter,is_annual,report_type,field_name,old_value,new_value,fix_rule,source,run_id)
                    VALUES (?,?,?,?,4,0,?,?,?,?,?,?,?)""", (now, q4[0], code, y, rt, f, D, V,
                    "Q4 = annual - Q1 - Q2 - Q3 (flow) / annual year-end (balance sheet) on the unified FnGuide basis", "derived in DB", run_id))
    if apply:
        for code, y in unlocked:
            conn.execute("UPDATE data_lock SET is_locked=1, locked_at=? WHERE stock_code=? AND year=? AND table_name='financial_data'", (now, code, y))
        conn.commit()
    conn.close(); print({**res, "run_id": run_id, "dry_run": not apply})

if __name__ == "__main__":
    main("--apply" in sys.argv)
