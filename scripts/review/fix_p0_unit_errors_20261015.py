#!/usr/bin/env python3
"""P0 단위오류 수정 + canonical 동기화 + 102260 OFS 예외 등록/NULL 처리.

수정 대상:
① 032080 2018 Q3 OFS (id=167328): op 1.684e15→1,683,830,850 / ni 1.717e15→1,716,915,608  (raw IS 확인)
② 032080 2018 Q4 OFS (id=669032): op/ni = fn.q4_flow(annual_raw, fn.ytd3) = Annual_raw − YTD3_raw
③ 032680 2022 Q0 OFS (id=132557): rev/op/ni ÷1e6  (DART CIS 원문 자체 백만원 단위 오기재)
④ 032680 2022 Q4 OFS (id=669402): rev/op/ni = fn.q4_flow(annual_corrected, fn.ytd3) = Annual − YTD3_raw
⑤ 102260 2016 Q2 CFS (id=65987): rev/op/ni ÷1e6  (raw CIS 확인: 213,371,655,426 / 21,557,470,653 / 18,047,546,402)
⑥ 102260 2016 Q2 OFS (id=188978): 예외 등록(NO_OFS_QUARTERLY_RAW) + rev/op/ni NULL 처리 (직접조회 방지)

Q4 공식 기준 (§standard):
  DB Q1~Q3 = thstrm_amount = 3-month 당기 3개월 값
  fn.ytd3  = thstrm_add_amount = YTD3 누적 = Q1_3m + Q2_3m + Q3_3m
  Q4 = fn.q4_flow(annual_raw, fn.ytd3) = annual_raw − ytd3
  * Annual − Q1 − Q2 − Q3 방식도 동일: Annual − (Q1_3m+Q2_3m+Q3_3m) = Annual − ytd3

canonical_financial_data 동기화:
- 032080 Q3 OFS: canonical 행 없음 → INSERT
- 032080 Q4 OFS: canonical id=643551 → UPDATE
- 032680 Q0/Q4 OFS, 102260 Q2 CFS: canonical 기존 행 → UPDATE

재실행 안전성 (idempotence):
  이미 올바른 값이 있으면 UPDATE·INSERT를 건너뛴다(변경 0건).

2026-10-15
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "review"))

from db_compat import connect_primary_db
import fin_norm as fn

DRY_RUN = "--apply" not in sys.argv
APPROVED_BASIS = "10-15 P0 단위오류 수정 — 외부검토 후 DART raw IS/CIS 원문 직접 확인"
RUN_ID = f"fix_p0_unit_errors_{uuid.uuid4().hex}"
# 동시 실행 방지용 PostgreSQL advisory lock 키 (스크립트별 고유값)
_ADVISORY_LOCK_KEY = 20261015

T = 1.0  # 허용 오차 (원 단위)

# ── ① 032080 2018 Q3 OFS ──────────────────────────────────────────────────────

FD_032080_Q3 = {
    "id": 167328,
    "operating_profit": 1_683_830_850.0,
    "net_income": 1_716_915_608.0,
}

# ── ② 032080 2018 Q4 OFS: Q4 = fn.q4_flow(Annual_raw, fn.ytd3) ──────────────
# Annual_raw (DART OFS IS annual): op=2,046,477,455 / ni=3,925,313,316
# fn.ytd3  (thstrm_add_amount Q3): op=1,816,904,724 / ni=3,073,551,649
# Q4 = Annual_raw - ytd3:          op=229,572,731   / ni=851,761,667
# 확인: Q1(640447802)+Q2(-507373928)+Q3(1683830850) = 1,816,904,724 = ytd3 ✓

def _compute_032080_q4() -> dict:
    rfs = fn.effective_fs("032080", 2018, "OFS")
    result: dict = {"id": 669032}
    for f in ("operating_profit", "net_income"):
        annual_raw = fn.raw("032080", 2018, 0, rfs, f)
        ytd3 = fn.ytd3("032080", 2018, rfs, f)
        assert annual_raw is not None and ytd3 is not None, f"032080 2018 OFS {f}: raw/ytd3 없음"
        result[f] = fn.q4_flow(annual_raw, ytd3)
    return result

# ── ③ 032680 2022 Q0 OFS (÷1e6) ──────────────────────────────────────────────

FD_032680_Q0 = {
    "id": 132557,
    "revenue":           32_431_035_679.0,
    "operating_profit":  12_630_548_130.0,
    "net_income":        10_395_270_779.0,
}

# ── ④ 032680 2022 Q4 OFS: Q4 = fn.q4_flow(Annual_corrected, fn.ytd3) ─────────
# Annual_corrected = FD_032680_Q0 (DB annual: ÷1e6 수정됨)
# fn.ytd3  (thstrm_add_amount Q3): rev=17,057,630,723 / op=2,315,880,283 / ni=2,248,164,838
# Q4 = Annual - ytd3: rev=15,373,404,956 / op=10,314,667,847 / ni=8,147,105,941
# 확인: Q1_3m+Q2_3m+Q3_3m = 17,057,630,723 = ytd3 ✓ (DB Q1/Q2/Q3 = 3-month 값)

def _compute_032680_q4() -> dict:
    rfs = fn.effective_fs("032680", 2022, "OFS")
    result: dict = {"id": 669402}
    # annual = DB 수정값 (DART 원문은 ×1e6 단위오류)
    annual = FD_032680_Q0
    for f in ("revenue", "operating_profit", "net_income"):
        ytd3 = fn.ytd3("032680", 2022, rfs, f)
        assert ytd3 is not None, f"032680 2022 OFS {f}: ytd3 없음"
        result[f] = fn.q4_flow(annual[f], ytd3)
    return result

# ── ⑤ 102260 2016 Q2 CFS ────────────────────────────────────────────────────

FD_102260_Q2 = {
    "id": 65987,
    "revenue":           213_371_655_426.0,
    "operating_profit":   21_557_470_653.0,
    "net_income":         18_047_546_402.0,
}

# ── ⑥ 102260 2016 Q2 OFS 예외 등록 + NULL ─────────────────────────────────────

OFS_EXCEPTIONS = [
    ("102260", 2016, 2, "OFS", "revenue",          "NO_OFS_QUARTERLY_RAW", "OFS Q2 raw 파일 미존재; CFS만 제출됨"),
    ("102260", 2016, 2, "OFS", "operating_profit", "NO_OFS_QUARTERLY_RAW", "OFS Q2 raw 파일 미존재"),
    ("102260", 2016, 2, "OFS", "net_income",        "NO_OFS_QUARTERLY_RAW", "OFS Q2 raw 파일 미존재"),
]

# canonical 매핑: fd_id → canonical_id (None=INSERT)
CANONICAL_MAP = {
    167328: None,    # 032080 Q3 OFS → INSERT
    669032: 643551,  # 032080 Q4 OFS → UPDATE (canonical id=643551)
    132557: 442213,  # 032680 Q0 OFS → UPDATE
    669402: 407978,  # 032680 Q4 OFS → UPDATE
    65987:  580358,  # 102260 Q2 CFS → UPDATE
}


def _needs_update(current: dict, target: dict, tol: float = T) -> bool:
    """현재값과 목표값이 허용 오차 내에 있으면 업데이트 불필요."""
    for col, want in target.items():
        if col == "id":
            continue
        cur = current.get(col)
        if cur is None:
            return True
        if abs(float(cur) - float(want)) > tol:
            return True
    return False


def main() -> None:
    # Q4 값은 fn.ytd3에서 동적 계산 (재실행 시 항상 동일한 값)
    FD_032080_Q4 = _compute_032080_q4()
    FD_032680_Q4 = _compute_032680_q4()
    FD_FIXES = [FD_032080_Q3, FD_032080_Q4, FD_032680_Q0, FD_032680_Q4, FD_102260_Q2]

    conn = connect_primary_db(timeout=600, readonly=DRY_RUN)
    now = datetime.now().isoformat(timespec="seconds")

    # ── 동시 실행 방지 (--apply 전용) ────────────────────────────────────────────
    if not DRY_RUN:
        lock_ok = conn.execute(
            "SELECT pg_try_advisory_xact_lock(%s)", (_ADVISORY_LOCK_KEY,)
        ).fetchone()[0]
        if not lock_ok:
            print("[ABORT] 동시 실행 감지 — pg_try_advisory_xact_lock 획득 실패. "
                  "다른 프로세스가 이미 실행 중입니다.")
            conn.close()
            sys.exit(2)

    # 현재 DB 값 읽기
    print(f"=== 수정 예정 ({RUN_ID}) ===")
    for fix in FD_FIXES:
        fd_id = fix["id"]
        row = conn.execute(
            "SELECT stock_code, year, quarter, is_annual, report_type, "
            "revenue, operating_profit, net_income FROM financial_data WHERE id=%s",
            (fd_id,)
        ).fetchone()
        if not row:
            print(f"  id={fd_id}: DB 행 없음 (skip)")
            continue
        code, yr, q, ia, rt = row[0], row[1], row[2], row[3], row[4]
        cur = {"revenue": row[5], "operating_profit": row[6], "net_income": row[7]}
        already_ok = not _needs_update(cur, fix)
        print(f"\n  id={fd_id} {code} {yr} Q{q} {'연간' if ia else ''} {rt} {'[이미 적용됨]' if already_ok else ''}")
        for col in ("revenue", "operating_profit", "net_income"):
            if col not in fix:
                continue
            old = cur.get(col)
            new = fix[col]
            old_s = f"{old:.0f}" if old is not None else "None"
            marker = " ✓" if old is not None and abs(float(old) - new) <= T else ""
            print(f"    {col}: {old_s}  →  {new:.0f}{marker}")

    if DRY_RUN:
        print("\n[DRY-RUN] --apply 없음. 실행: python3 fix_p0_unit_errors_20261015.py --apply")
        return

    # 백업 테이블 (중복 안전)
    bk_fd = "financial_data_backup_p0_fix_20261015"
    bk_canon = "canonical_financial_data_backup_p0_fix_20261015"
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {bk_fd} AS "
        "SELECT *, CAST(NULL AS TEXT) run_id FROM financial_data WHERE false"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {bk_canon} AS "
        "SELECT *, CAST(NULL AS TEXT) run_id FROM canonical_financial_data WHERE false"
    )

    fixed_ids: list[int] = []

    for fix in FD_FIXES:
        fd_id = fix["id"]
        row = conn.execute(
            "SELECT id, stock_code, year, quarter, is_annual, report_type, "
            "revenue, operating_profit, net_income FROM financial_data WHERE id=%s",
            (fd_id,)
        ).fetchone()
        if not row:
            print(f"  id={fd_id}: skip (없음)")
            continue

        cur = {"revenue": row[6], "operating_profit": row[7], "net_income": row[8]}
        if not _needs_update(cur, fix):
            print(f"  [SKIP 이미 적용] id={fd_id}")
            continue

        # 백업 (중복 키 무시)
        conn.execute(
            f"INSERT INTO {bk_fd} SELECT *, %s FROM financial_data WHERE id=%s "
            f"ON CONFLICT DO NOTHING",
            (RUN_ID, fd_id)
        )

        # UPDATE
        sets = ", ".join(f"{c}=%s" for c in fix if c != "id")
        vals = [fix[c] for c in fix if c != "id"] + [now, fd_id]
        conn.execute(f"UPDATE financial_data SET {sets}, updated_at=%s WHERE id=%s", vals)

        # data_fix_log
        old_rev, old_op, old_ni = row[6], row[7], row[8]
        new_str = str({c: fix[c] for c in fix if c != "id"})
        conn.execute(
            "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,"
            "old_value_summary,new_value_summary,source,run_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (now, "financial_data",
             f"{row[1]} {row[2]} Q{row[3]} {'연간' if row[4] else ''} {row[5]}",
             1, "P0 단위오류 수정: DART raw IS/CIS 직접 확인",
             str({"revenue": old_rev, "operating_profit": old_op, "net_income": old_ni}),
             new_str, "scripts/review/fix_p0_unit_errors_20261015.py", RUN_ID)
        )
        fixed_ids.append(fd_id)
        print(f"  [수정] id={fd_id} {row[1]} {row[2]} Q{row[3]} {row[5]}")

    # ── canonical 동기화 ──────────────────────────────────────────────────────
    print(f"\n=== canonical 동기화 ===")
    canon_updated = 0
    for fd_id in fixed_ids:
        canon_id = CANONICAL_MAP.get(fd_id)
        fd_row = conn.execute(
            "SELECT stock_code, year, quarter, is_annual, report_type, "
            "revenue, operating_profit, net_income, data_source FROM financial_data WHERE id=%s",
            (fd_id,)
        ).fetchone()
        if not fd_row:
            continue
        code, yr, q, ia, rt, rev, op, ni, src = (
            fd_row[0], fd_row[1], fd_row[2], fd_row[3], fd_row[4],
            fd_row[5], fd_row[6], fd_row[7], fd_row[8]
        )
        canon_q = 0 if ia else q

        if canon_id is not None:
            # 현재 canonical 값 확인
            cur_c = conn.execute(
                "SELECT revenue, operating_profit, net_income FROM canonical_financial_data WHERE id=%s",
                (canon_id,)
            ).fetchone()
            fix_map = {k: v for k, v in zip(("revenue","operating_profit","net_income"), (rev, op, ni)) if v is not None}
            if cur_c and not _needs_update({"revenue":cur_c[0],"operating_profit":cur_c[1],"net_income":cur_c[2]}, fix_map):
                print(f"  [SKIP canon 이미 적용] id={canon_id}")
                continue
            # 백업
            conn.execute(
                f"INSERT INTO {bk_canon} SELECT *, %s FROM canonical_financial_data WHERE id=%s "
                f"ON CONFLICT DO NOTHING",
                (RUN_ID, canon_id)
            )
            conn.execute(
                "UPDATE canonical_financial_data SET revenue=%s, operating_profit=%s, net_income=%s,"
                " source_row_id=%s, decision_reason=%s, rule_version=%s, updated_at=%s WHERE id=%s",
                (rev, op, ni, fd_id, RUN_ID, "p0_fix_20261015", now, canon_id)
            )
            canon_updated += 1
            print(f"  [canon UPDATE] id={canon_id} {code} {yr} Q{canon_q} {rt}")
        else:
            # INSERT
            conn.execute(
                """INSERT INTO canonical_financial_data
                   (stock_code, year, quarter, is_annual, report_type,
                    revenue, operating_profit, net_income,
                    data_source, source_row_id, rule_version, decision_reason, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (stock_code,year,quarter,is_annual,report_type) DO UPDATE
                   SET revenue=EXCLUDED.revenue, operating_profit=EXCLUDED.operating_profit,
                       net_income=EXCLUDED.net_income, source_row_id=EXCLUDED.source_row_id,
                       decision_reason=EXCLUDED.decision_reason,
                       rule_version=EXCLUDED.rule_version,
                       data_source=EXCLUDED.data_source,
                       updated_at=EXCLUDED.updated_at""",
                (code, yr, canon_q, 1 if ia else 0, rt,
                 rev, op, ni, src, fd_id, "p0_fix_20261015", RUN_ID, now)
            )
            print(f"  [canon INSERT] {code} {yr} Q{canon_q} {rt}")

    # ── ⑥ OFS 예외 등록 ──────────────────────────────────────────────────────
    existing = {(r[0], r[1], r[2], r[3], r[4]) for r in conn.execute(
        "SELECT stock_code, year, quarter, report_type, field FROM financial_field_exception"
    ).fetchall()}
    exc_inserted = 0
    for code, yr, q, rt, fld, rc, excl in OFS_EXCEPTIONS:
        key = (code, yr, q, rt, fld)
        if key in existing:
            continue
        conn.execute(
            """INSERT INTO financial_field_exception
               (stock_code, year, quarter, report_type, field, reason_code,
                exclusion_reason, approved_basis, run_id, created_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (code, yr, q, rt, fld, rc, excl, APPROVED_BASIS, RUN_ID, now)
        )
        exc_inserted += 1

    # ── ⑥ 102260 OFS id=188978: 오류값 NULL 처리 ─────────────────────────────
    ofs_row = conn.execute(
        "SELECT revenue, operating_profit, net_income FROM financial_data WHERE id=188978"
    ).fetchone()
    ofs_nulled = 0
    if ofs_row and any(v is not None for v in ofs_row):
        conn.execute(
            "INSERT INTO financial_data_backup_p0_fix_20261015 SELECT *, %s FROM financial_data WHERE id=188978 "
            "ON CONFLICT DO NOTHING",
            (RUN_ID,)
        )
        conn.execute(
            "UPDATE financial_data SET revenue=NULL, operating_profit=NULL, net_income=NULL, updated_at=%s WHERE id=188978",
            (now,)
        )
        conn.execute(
            "INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)"
            " VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (now, "financial_data", "102260 2016 Q2 OFS: 단위오류 행 NULL",
             1, "id=188978 OFS 단위오류(×1e6) 행 NULL 처리; 예외 격리 완성 (직접조회 방지)",
             str(dict(zip(("rev","op","ni"), ofs_row))), "NULL",
             "scripts/review/fix_p0_unit_errors_20261015.py", RUN_ID)
        )
        ofs_nulled = 1
        print(f"  [NULL] 102260 id=188978 rev/op/ni → NULL")
    else:
        print(f"  [SKIP 이미 NULL] 102260 id=188978")

    conn.commit()

    # ── readback ─────────────────────────────────────────────────────────────
    FD_FIXES_ALL = [FD_032080_Q3, FD_032080_Q4, FD_032680_Q0, FD_032680_Q4, FD_102260_Q2]
    print("\n=== readback ===")
    fail = 0
    for fix in FD_FIXES_ALL:
        fd_id = fix["id"]
        r = conn.execute(
            "SELECT revenue, operating_profit, net_income FROM financial_data WHERE id=%s",
            (fd_id,)
        ).fetchone()
        ok = True
        for col in ("revenue", "operating_profit", "net_income"):
            if col not in fix:
                continue
            idx = ("revenue", "operating_profit", "net_income").index(col)
            if r is None or abs(float(r[idx]) - fix[col]) > T:
                print(f"  FAIL id={fd_id} {col}: got={r[idx] if r else None}, want={fix[col]}")
                fail += 1
                ok = False
        if ok:
            print(f"  PASS id={fd_id}")

    # 102260 OFS NULL 확인
    ofs_r = conn.execute("SELECT revenue, operating_profit, net_income FROM financial_data WHERE id=188978").fetchone()
    if ofs_r and all(v is None for v in ofs_r):
        print("  PASS id=188978 (NULL 확인)")
    else:
        print(f"  FAIL id=188978 (NULL 기대, 실제={ofs_r})")
        fail += 1

    # ── canonical readback ────────────────────────────────────────────────────
    print("\n=== canonical readback ===")

    # 각 수정 fd_id → 기대 canonical 조회 기준
    CANON_EXPECT = [
        # (fd_id, stock_code, year, quarter, is_annual, report_type)
        (167328, "032080", 2018, 3, 0, "OFS"),
        (669032, "032080", 2018, 4, 0, "OFS"),
        (132557, "032680", 2022, 0, 1, "OFS"),
        (669402, "032680", 2022, 4, 0, "OFS"),
        (65987,  "102260", 2016, 2, 0, "CFS"),
    ]
    for fd_id, code, yr, q, ia, rt in CANON_EXPECT:
        cr = conn.execute(
            "SELECT id, source_row_id, decision_reason, rule_version "
            "FROM canonical_financial_data "
            "WHERE stock_code=%s AND year=%s AND quarter=%s AND is_annual=%s AND report_type=%s",
            (code, yr, q, ia, rt)
        ).fetchone()
        if cr is None:
            print(f"  FAIL canon 행 없음: {code} {yr} Q{q} {rt}")
            fail += 1
            continue
        canon_id, src_row, dreason, rver = cr[0], cr[1], cr[2], cr[3]
        if src_row != fd_id:
            print(f"  FAIL canon id={canon_id} source_row_id={src_row}, 기대={fd_id}")
            fail += 1
        elif not dreason:
            print(f"  FAIL canon id={canon_id} decision_reason NULL/빈값")
            fail += 1
        elif not rver:
            print(f"  FAIL canon id={canon_id} rule_version NULL/빈값")
            fail += 1
        else:
            print(f"  PASS canon id={canon_id} {code} {yr} Q{q} {rt} src={src_row} rv={rver}")

    # 백업 테이블 RUN_ID별 행수 확인
    bk_fd = "financial_data_backup_p0_fix_20261015"
    bk_canon = "canonical_financial_data_backup_p0_fix_20261015"
    expected_bk_fd = len(fixed_ids) + ofs_nulled
    expected_bk_canon = canon_updated

    def _bk_run_count(tbl: str, run_id: str) -> int | None:
        try:
            return conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE run_id=%s", (run_id,)).fetchone()[0]
        except Exception as e:
            print(f"  FAIL backup {tbl} 접근 오류: {e}")
            return None

    bk_fd_run = _bk_run_count(bk_fd, RUN_ID)
    bk_canon_run = _bk_run_count(bk_canon, RUN_ID)

    if bk_fd_run is None:
        fail += 1
    elif bk_fd_run != expected_bk_fd:
        print(f"  FAIL backup {bk_fd}: run_id 행수={bk_fd_run}, 기대={expected_bk_fd}")
        fail += 1
    else:
        print(f"  PASS backup {bk_fd}: run_id 행수={bk_fd_run}")

    if bk_canon_run is None:
        fail += 1
    elif bk_canon_run != expected_bk_canon:
        print(f"  FAIL backup {bk_canon}: run_id 행수={bk_canon_run}, 기대={expected_bk_canon}")
        fail += 1
    else:
        print(f"  PASS backup {bk_canon}: run_id 행수={bk_canon_run}")

    print(f"\n[완료] 수정 {len(fixed_ids)}행, 예외 등록 {exc_inserted}건, NULL {ofs_nulled}건, "
          f"readback_fail={fail}, bk_fd_run={bk_fd_run}, bk_canon_run={bk_canon_run}, run_id={RUN_ID}")
    if fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
