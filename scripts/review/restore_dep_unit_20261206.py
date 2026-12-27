#!/usr/bin/env python3
"""10-02 감가상각 배율 정정이 주간 재수집에 덮인 칸을 복원한다. 기본은 dry-run.

대상: 정정 전 값(backup)으로 되돌아간 dart_cost_quarterly 행.
채택 조건(모두): ① 현금흐름 감가상각(비FnGuide)과의 배율이 10^±3/±6 (0.5% 이내)
② 같은 종목의 되돌아간 적 없는 다른 연도 값 중앙값과 비교해 새 값은 5배 이내, 현재 값은 밖.
"""
from __future__ import annotations

import argparse
import collections
import statistics
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import db_compat  # noqa: E402

BACKUP = "dart_cost_quarterly_backup_dep_unit_20261002"
KEY = "stock_code,fiscal_year,fiscal_quarter,report_type"
NEW_BACKUP = "dart_cost_quarterly_backup_dep_restore_20261206"
TAG = "cost_v2+depunit_20261206"  # '+' 접두가 cost_v2 라 수집기가 같은 공시를 덮지 않는다


def scale_of(value: float, references: list[float]) -> int | None:
    """모든 현금흐름 참조값이 같은 배율 하나를 가리킬 때만 그 지수."""
    found = set()
    for ref in references:
        ratio = abs(value / ref)
        found.add(next((k for k in (-6, -3, 3, 6) if abs(ratio / 10 ** k - 1) < 0.005), None))
    return found.pop() if len(found) == 1 else None


def neighbours_agree(old: float, new: float, others: list[float]) -> bool:
    if not others:
        return False
    mid = statistics.median(abs(v) for v in others)
    near = lambda v: mid > 0 and 0.2 <= abs(v) / mid <= 5
    return near(new) and not near(old)


def build_plan(conn):
    rows = conn.execute(
        f"""SELECT d.stock_code,d.fiscal_year,d.fiscal_quarter,d.report_type,d.depreciation_krw
        FROM (SELECT DISTINCT ON ({KEY}) * FROM {BACKUP} ORDER BY {KEY}) b
        JOIN dart_cost_quarterly d USING({KEY})
        WHERE d.depreciation_krw=b.depreciation_krw ORDER BY 1,2,3,4"""
    ).fetchall()
    rows = [tuple(r) for r in rows]
    reverted = {r[:4] for r in rows}
    cf = collections.defaultdict(list)
    for s, y, q, annual, rt, dep in (tuple(r) for r in conn.execute(
        "SELECT stock_code,year,quarter,is_annual,report_type,depreciation FROM cash_flow_data "
        "WHERE depreciation IS NOT NULL AND depreciation<>0 "
        "AND COALESCE(data_source,'') NOT ILIKE '%%fnguide%%'"
    ).fetchall()):
        cf[(s, y, 4 if annual else q, rt)].append(float(dep))
    series = collections.defaultdict(list)
    for s, y, q, rt, dep in (tuple(r) for r in conn.execute(
        f"SELECT {KEY},depreciation_krw FROM dart_cost_quarterly WHERE depreciation_krw IS NOT NULL"
    ).fetchall()):
        if (s, y, q, rt) not in reverted:
            series[(s, q, rt)].append(float(dep))
    plan, held = [], collections.Counter()
    for s, y, q, rt, old in rows:
        old = float(old)
        refs = cf.get((s, y, q, rt))
        if not refs:
            held["현금흐름 값 없음"] += 1
            continue
        k = scale_of(old, refs)
        if k is None:
            held["배율 불일치"] += 1
            continue
        new = old / 10 ** k
        if not neighbours_agree(old, new, series.get((s, q, rt), [])):
            held["다른 연도 값으로 확인 불가"] += 1
            continue
        plan.append((s, y, q, rt, old, new, refs[0], k))
    return len(rows), plan, held, series


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref")
    args = parser.parse_args()
    if args.apply and not args.approval_ref:
        parser.error("--apply 에는 --approval-ref 가 필요합니다")
    conn = db_compat.connect_primary_db(timeout=300, readonly=not args.apply)
    total, plan, held, series = build_plan(conn)
    print(f"되돌아간 행 {total} / 복원 대상 {len(plan)} / 보류 {dict(held)}")
    for s, y, q, rt, old, new, ref, k in plan[:3]:
        print(f"  {s} {y}Q{q} {rt}: {old:.0f} -> {new:.0f} (현금흐름 {ref:.0f}, 1e{k}; "
              f"다른 연도 {[int(v) for v in series[(s, q, rt)][:4]]})")
    if not args.apply:
        print("DRY-RUN: 쓰기 없음")
        return 0
    run_id = f"cost_dep_restore_{datetime.now():%Y%m%d_%H%M%S}"
    now = datetime.now().isoformat(timespec="seconds")
    try:
        conn.execute(f"CREATE TABLE IF NOT EXISTS {NEW_BACKUP} AS "
                     "SELECT *, CAST(NULL AS TEXT) run_id FROM dart_cost_quarterly WHERE false")
        where = "stock_code=%s AND fiscal_year=%s AND fiscal_quarter=%s AND report_type=%s"
        for s, y, q, rt, old, new, _ref, _k in plan:
            conn.execute(f"INSERT INTO {NEW_BACKUP} SELECT *, %s FROM dart_cost_quarterly WHERE {where}",
                         (run_id, s, y, q, rt))
            done = conn.execute(
                f"UPDATE dart_cost_quarterly SET depreciation_krw=%s, parser_version=%s, updated_at=%s "
                f"WHERE {where} AND depreciation_krw=%s", (new, TAG, now, s, y, q, rt, old)).rowcount
            if done != 1:
                raise RuntimeError(f"{s} {y}Q{q} {rt}: 갱신 {done}행 (값이 바뀜)")
        conn.execute(
            "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,"
            "new_value_summary,source,run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (now, "dart_cost_quarterly", "depreciation_krw 배율 정정 복원", len(plan),
             "10^±3/±6 + 다른 연도 값 확인", f"되돌아간 {total}행", f"복원 {len(plan)}행",
             f"scripts/review/restore_dep_unit_20261206.py; approval={args.approval_ref}", run_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    print(f"적용 완료 {run_id} {len(plan)}행, 백업 {NEW_BACKUP}")
    return 0


if __name__ == "__main__":
    if code := main():  # 0이면 정상 종료: pg_rehearsal 의 readback 이 이어지도록
        sys.exit(code)
