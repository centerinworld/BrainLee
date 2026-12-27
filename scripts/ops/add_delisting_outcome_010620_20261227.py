#!/usr/bin/env python3
"""HD현대미포(010620)의 합병 결과를 `delisting_outcomes` 에 1행 추가한다. 기본은 모의 실행.

백테스트는 시세가 끊긴 종목을 전액 손실로 처리하되, 이 표에 확정 결과가 있으면 그 가치를 쓴다.
근거: 합병비율 1:0.4059146 (2025-08-27 합병결정, DART 20250827000428, 언론 보도 일치),
      HD현대중공업(329180) 상장주식수가 2025-12-15에 16,188,109주 증가(예정 신주 16,189,618주),
      010620 마지막 거래일 2025-12-12.

실행: venv/bin/python scripts/ops/add_delisting_outcome_010620_20261227.py [--apply --approval-ref REF]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

RUN_ID = "delisting_outcome_010620_20261227"
ROW = {
    "stock_code": "010620", "event_date": "2025-12-15", "outcome_type": "share_exchange",
    "successor_stock_code": "329180", "exchange_ratio": 0.4059146, "successor_reference_date": "2025-12-15",
    "cash_per_share": None, "evidence_report_name": "주요사항보고서(회사합병결정)",
    "evidence_rcept_no": "20250827000428", "source": "merger_ratio_news_and_share_count", "confidence": 0.9,
    "status": "confirmed",
    "note": "HD현대미포가 HD현대중공업에 흡수합병(소멸), 1주당 0.4059146주. 합병비율은 언론 보도로 확인했고 "
            "DART 원문 본문은 열어 보지 않았다. 329180 상장주식수 증가(2025-12-15)로 합병 실행을 확인.",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    args = ap.parse_args()
    if args.apply and not args.approval_ref:
        ap.error("--apply 에는 --approval-ref 가 필요하다")
    import db_compat

    conn = db_compat.connect_primary_db(timeout=60, readonly=not args.apply)
    try:
        existing = conn.execute("SELECT status FROM delisting_outcomes WHERE stock_code=?", (ROW["stock_code"],)).fetchall()
        if existing:
            print("이미 있음:", [tuple(r) for r in existing])
            return 0
        close = conn.execute("SELECT close FROM price_history WHERE stock_code=? AND date=?",
                             (ROW["successor_stock_code"], ROW["successor_reference_date"])).fetchone()[0]
        last = conn.execute("SELECT close FROM price_history WHERE stock_code=? AND close>0 ORDER BY date DESC LIMIT 1",
                            (ROW["stock_code"],)).fetchone()[0]
        print(f"1주당 회수가치 {float(close) * ROW['exchange_ratio']:,.0f}원 (마지막 종가 {float(last):,.0f}원)")
        if not args.apply:
            print("모의 실행: 쓰지 않음")
            return 0
        row = dict(ROW, created_at=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        conn.execute(f"INSERT INTO delisting_outcomes ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                     tuple(row.values()))
        log_id = conn.execute(
            """INSERT INTO data_fix_log (table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
               VALUES (?,?,?,?,?,?,?,?) RETURNING id""",
            ("delisting_outcomes", "010620 합병 결과 1행", 1, "시세가 끊긴 합병 종목은 확정 회수가치를 쓴다",
             "행 없음(백테스트 전액 손실 처리)", "share_exchange 329180 x 0.4059146 @ 2025-12-15; 되돌리기: 이 행 삭제",
             args.approval_ref, RUN_ID),
        ).fetchone()[0]
        conn.commit()
        print("추가함, 승인:", args.approval_ref, "data_fix_log.id =", log_id)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
