#!/usr/bin/env python3
"""2026-12-27: 10/26 거래상태 반영이 지워버린 과거 '거래 가능' 구간 복구.

상장일부터 이어지는 한 행이 통째로 is_tradable=0 이 된 종목을 [상장일, 경계일) 거래 가능 +
[경계일, ) 거래 불가로 나눈다. 오늘의 거래 가능 여부는 바뀌지 않는다.

  venv/bin/python scripts/ops/repair_master_history_20261227.py            # 모의 실행(쓰지 않음)
  venv/bin/python scripts/ops/repair_master_history_20261227.py --apply --approval-ref <승인 표시>

원본 행은 security_master_history_tradable_backup_20261027 (backup_run_id=RUN_ID)에 남기고
data_fix_log 에 기록한다. 되돌리기: RUN_ID 로 백업한 종목의 [경계일] 행을 지우고 원본 행의 값을 복원.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from scripts.review.apply_master_status_20261027 import (  # noqa: E402
    _insert_log,
    apply_master_transition,
    transition_boundary,
)

RUN_ID = "master_history_split_20261227"
COLUMNS = ("stock_code,effective_from,effective_to,stock_name,market,security_type,"
           "is_etf_etn,is_tradable,interval_quality,source,source_note,updated_at")


def split_erased_history(conn, current, boundary, now):
    """``current``(전 기간 거래 불가 행)를 경계일에서 나눈다. 앞 구간이 없으면 False."""
    code, effective_from = current[0], current[1]
    if boundary <= str(effective_from):
        return False
    conn.execute(
        "UPDATE security_master_history SET is_tradable=1 WHERE stock_code=? AND effective_from=?",
        (code, effective_from),
    )
    return apply_master_transition(conn, current, 0, boundary, now)


def targets(conn):
    """(원본 행, 경계일) 목록."""
    rows = conn.execute(
        f"""SELECT {COLUMNS} FROM security_master_history
             WHERE is_tradable=0 AND is_etf_etn=0 AND effective_to IS NULL ORDER BY stock_code"""
    ).fetchall()
    out = []
    for row in rows:
        current = tuple(row)
        status = conn.execute(
            """SELECT max(start_date) FROM security_status_interval
                WHERE stock_code=? AND end_date IS NULL AND buy_allowed=0""",
            (current[0],),
        ).fetchone()[0]
        if not status:
            continue  # 상태 반영이 만든 행이 아니다(원래부터 비대상)
        last_trade = conn.execute(
            "SELECT max(substr(CAST(date AS TEXT),1,10)) FROM price_history WHERE stock_code=? AND volume>0",
            (current[0],),
        ).fetchone()[0]
        boundary = transition_boundary(0, status, last_trade, date.today().isoformat())
        if boundary > str(current[1]):
            out.append((current, boundary))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    args = parser.parse_args(argv)
    if args.apply and not args.approval_ref:
        parser.error("--apply 에는 --approval-ref 가 필요합니다")

    conn = connect_primary_db(timeout=600, readonly=not args.apply)
    try:
        plan = targets(conn)
        print(f"분할 대상 {len(plan)}개")
        if plan:
            bounds = sorted(b for _, b in plan)
            print(f"경계일 {bounds[0]} ~ {bounds[-1]}")
            print(json.dumps([[c[0], c[3], c[1], b] for c, b in plan[:8]], ensure_ascii=False))
        if not args.apply or not plan:
            print("쓰지 않았습니다")
            return 0
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        done = []
        for current, boundary in plan:
            conn.execute(
                f"""INSERT INTO security_master_history_tradable_backup_20261027
                   ({COLUMNS},backup_run_id,approval_ref,backed_up_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                current + (RUN_ID, args.approval_ref, now),
            )
            if split_erased_history(conn, current, boundary, now):
                done.append((current[0], boundary))
        _insert_log(
            conn, table_name="security_master_history", row_count=len(done), run_id=RUN_ID,
            approval_ref=args.approval_ref,
            old_summary="listing-to-today row is_tradable=0 (history erased by status snapshot)",
            new_summary=json.dumps({"split": done}, ensure_ascii=False),
        )
        conn.commit()
        print(f"적용 {len(done)}개")
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
