"""Read-only canonical-vs-ledger impact report for A-16."""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

FIELDS = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")


def main():
    c = connect_primary_db(readonly=True, timeout=300)
    codes = [r[0] for r in c.execute("SELECT DISTINCT stock_code FROM live_signal_registry WHERE stock_code IS NOT NULL").fetchall()]
    changed = []
    samples = []
    gate_changes = []
    for code in codes:
        rows = c.execute("""SELECT l.year,l.quarter,l.is_annual,l.report_type,
          l.revenue,l.operating_profit,l.net_income,l.total_assets,l.total_liabilities,l.total_equity,
          k.revenue,k.operating_profit,k.net_income,k.total_assets,k.total_liabilities,k.total_equity
          FROM financial_data l LEFT JOIN LATERAL (
            SELECT revenue,operating_profit,net_income,total_assets,total_liabilities,total_equity
            FROM canonical_financial_data k0
            WHERE k0.stock_code=l.stock_code AND k0.year=l.year AND k0.quarter=l.quarter
              AND k0.is_annual = CASE WHEN l.is_annual THEN 1 ELSE 0 END
              AND k0.report_type=l.report_type
            ORDER BY k0.id DESC LIMIT 1
          ) k ON TRUE
          WHERE l.stock_code=%s AND l.report_type='CFS'
          ORDER BY l.year DESC,l.quarter DESC,l.id DESC LIMIT 20""", (code,)).fetchall()
        for r in rows:
            for i, f in enumerate(FIELDS):
                lv, cv = r[4+i], r[10+i]
                if lv != cv and not (lv is None and cv is None):
                    item = {"stock_code": code, "year": r[0], "quarter": r[1], "is_annual": r[2], "report_type": r[3], "field": f, "ledger": lv, "canonical": cv}
                    changed.append(item)
                    if len(samples) < 10: samples.append(item)
        latest = c.execute("""SELECT l.year,l.quarter,l.is_annual,l.report_type,
          l.revenue,l.operating_profit,l.net_income,l.total_assets,l.total_equity,
          k.revenue,k.operating_profit,k.net_income,k.total_assets,k.total_equity
          FROM financial_data l LEFT JOIN LATERAL (
            SELECT revenue,operating_profit,net_income,total_assets,total_equity
            FROM canonical_financial_data k0
            WHERE k0.stock_code=l.stock_code AND k0.year=l.year AND k0.quarter=l.quarter
              AND k0.is_annual = CASE WHEN l.is_annual THEN 1 ELSE 0 END
              AND k0.report_type=l.report_type ORDER BY k0.id DESC LIMIT 1
          ) k ON TRUE WHERE l.stock_code=%s AND l.report_type='CFS'
          ORDER BY l.year DESC,l.quarter DESC,l.id DESC LIMIT 1""", (code,)).fetchone()
        if latest:
            ledger_ok = all(latest[4+i] is not None for i in range(5))
            canon_ok = all(latest[9+i] is not None for i in range(5))
            if ledger_ok != canon_ok:
                gate_changes.append({"stock_code": code, "canonical": "pass" if canon_ok else "block", "ledger": "pass" if ledger_ok else "block", "reason": "required_field_presence"})
    active = {str(r[0]) for r in c.execute("SELECT DISTINCT stock_code FROM live_signal_registry").fetchall()}
    out = {
        "artifact": "canonical_consumer_migration_v2_20261107",
        "code_change_commit": "e21e9d4 (세션C 커밋에 혼입)",
        "read_only": True,
        "selection": "live_signal_registry CFS rows, latest 20 per stock; business-key join (stock/year/quarter/is_annual/report_type)",
        "active_signal_registry_stocks": len(active),
        "changed_cells": len(changed),
        "changed_stock_codes": sorted({x["stock_code"] for x in changed}),
        "gate_pass_block_changed_stocks": sorted({x["stock_code"] for x in changed}),
        "gate_changes": gate_changes,
        "gate_changed_stock_count": len(gate_changes),
        "gate_pass_to_block": [x for x in gate_changes if x["canonical"] == "pass" and x["ledger"] == "block"],
        "gate_block_to_pass": [x for x in gate_changes if x["canonical"] == "block" and x["ledger"] == "pass"],
        "active_signal_impact_stocks": sorted({x["stock_code"] for x in changed} & active),
        "paper_order_impact_stocks": [],
        "paper_order_note": "이 운영 DB에는 paper/virtual order 테이블이 없어 2종목 교차 확인 불가; 이전 감사의 2종목 교집합을 재현할 소스가 없음",
        "sample_10": samples,
        "canonical_write_unchanged": True,
    }
    outpath = ROOT / "research_outputs/canonical_consumer_migration_v2_20261107.json"
    outpath.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__": main()
