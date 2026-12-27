#!/usr/bin/env python3
"""PLAN D-1(조건부 승인 10-09) — 2016~2020 연도 대상 설명된 예외 등록 (2026-10-17).

2023~2026용 register_explained_exceptions_20261009.py와 동일 로직이나,
year 범위를 2016~2020으로 제한한다. 이미 등록된 2023~2026 예외는 건드리지 않는다.

사전 조건:
  - financial_field_cause_review 에 2016~2020 year 판정 행이 있어야 한다
  - financial_field_verification 에 2016~2020 year 행이 있어야 한다
  (없으면 dry-run register=0으로 정상 종료)

실행:
  dry-run : PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 scripts/review/register_explained_exceptions_20261017_2016_2020.py
  apply   : ... --apply
"""
from __future__ import annotations

import argparse
import collections
import fcntl
import json
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

_ADVISORY_LOCK_KEY = 20261017          # 이 스크립트 전용 (20261009와 충돌 방지)
_YEAR_MIN, _YEAR_MAX = 2016, 2020      # 처리 범위
_REASON_CODES = {"FNGUIDE_TOTAL_BASIS", "FNGUIDE_CF_RECLASS", "FNGUIDE_ONLY_DIFF"}
_D1_BASIS_MARKER = "D-1 조건부 승인"  # 20261009 스크립트와 동일 마커 (같은 approved_basis 체계)
_RC_IN = "('FNGUIDE_TOTAL_BASIS','FNGUIDE_CF_RECLASS','FNGUIDE_ONLY_DIFF')"

AREA = {**{f: "손익·재무상태" for f in ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")},
        **{f: "현금흐름" for f in ("operating_cf", "investing_cf", "financing_cf")},
        "capex": "CapEx", "depreciation": "감가상각", "depreciation_amortization": "감가상각"}


def _acquire_lock(conn, is_sqlite: bool) -> None:
    if is_sqlite:
        lock_path = ROOT / ".register_explained_exceptions_2016_2020.lock"
        fh = open(lock_path, "w")
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit(f"[BLOCKED] 다른 프로세스가 lock({lock_path})을 보유 중.")
        return
    try:
        locked = conn.execute("SELECT pg_try_advisory_xact_lock(%s)", (_ADVISORY_LOCK_KEY,)).fetchone()[0]
    except Exception:
        locked = True
    if not locked:
        sys.exit(f"[BLOCKED] advisory lock({_ADVISORY_LOCK_KEY}) 중복 실행 차단.")


def _is_sqlite(conn) -> bool:
    try:
        conn.execute("SELECT pg_backend_pid()")
        return False
    except Exception:
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    conn = connect_primary_db(timeout=600, readonly=not a.apply)
    sqlite = _is_sqlite(conn)
    if a.apply:
        _acquire_lock(conn, sqlite)

    ph = "?" if sqlite else "%s"

    # ── 현행 검증 상태 로드 (2016~2020 범위만) ───────────────────────────────
    cur = {tuple(r[:5]): r[5] for r in conn.execute(
        f"SELECT stock_code, year, quarter, report_type, field, status "
        f"FROM financial_field_verification WHERE year BETWEEN {ph} AND {ph}",
        (_YEAR_MIN, _YEAR_MAX)).fetchall()}
    totals = collections.Counter(AREA.get(k[4]) for k in cur)

    if not cur:
        print(json.dumps({"mode": "dry_run" if not a.apply else "apply",
                          "note": "financial_field_verification에 2016~2020 데이터 없음 — 사전 수집 필요",
                          "precondition": "missing_financial_field_verification",
                          "register": 0}))
        return

    # ── 최신 판정 테이블 로드 (2016~2020만) ─────────────────────────────────
    if sqlite:
        rows = conn.execute(f"""
            SELECT t.stock_code, t.year, t.quarter, t.report_type, t.field,
                   t.db_value, t.fnguide_value, t.naver_value, t.verdict, t.evidence, t.run_id
            FROM financial_field_cause_review t
            WHERE t.year BETWEEN {ph} AND {ph}
              AND t.rowid = (
                SELECT t2.rowid FROM financial_field_cause_review t2
                WHERE t2.stock_code=t.stock_code AND t2.year=t.year AND t2.quarter=t.quarter
                  AND t2.report_type=t.report_type AND t2.field=t.field
                ORDER BY t2.created_at DESC, t2.run_id DESC, t2.rowid DESC
                LIMIT 1
            )""", (_YEAR_MIN, _YEAR_MAX)).fetchall()
    else:
        rows = conn.execute(f"""SELECT DISTINCT ON (stock_code,year,quarter,report_type,field)
                                   stock_code,year,quarter,report_type,field,
                                   db_value,fnguide_value,naver_value,verdict,evidence,run_id
                               FROM financial_field_cause_review
                               WHERE year BETWEEN {ph} AND {ph}
                               ORDER BY stock_code,year,quarter,report_type,field,
                                        created_at DESC, run_id DESC""",
                            (_YEAR_MIN, _YEAR_MAX)).fetchall()

    if not rows:
        print(json.dumps({"mode": "dry_run" if not a.apply else "apply",
                          "note": "financial_field_cause_review에 2016~2020 판정 없음 — 원인 분석 스크립트 먼저 실행 필요",
                          "precondition": "missing_financial_field_cause_review",
                          "register": 0}))
        return

    # ── CF_RECLASS 판정용 현금흐름 합계 (2016~2020) ──────────────────────────
    cfv = collections.defaultdict(dict)
    for r in conn.execute(
        f"SELECT stock_code, year, quarter, report_type, field, db_value, fnguide_value "
        f"FROM financial_field_verification "
        f"WHERE field IN ('operating_cf','investing_cf','financing_cf') "
        f"AND year BETWEEN {ph} AND {ph}",
        (_YEAR_MIN, _YEAR_MAX)
    ).fetchall():
        cfv[tuple(r[:4])][r[4]] = (r[5], r[6])

    def cf_reclass(key):
        d = cfv.get(key[:4], {})
        if len(d) < 3 or any(v[0] is None or v[1] is None for v in d.values()):
            return False
        return abs(sum(v[0] for v in d.values()) - sum(v[1] for v in d.values())) <= 2_000_000

    # ── 등록 후보 계산 ────────────────────────────────────────────────────────
    reg: list = []
    st = collections.Counter()
    for r in rows:
        key = tuple(r[:5])
        s = cur.get(key)
        if s is None or s.startswith("확정"):
            continue
        db_v, fg, nv, verdict, ev, run = r[5:]
        if verdict.startswith("B"):
            code, why = "FNGUIDE_TOTAL_BASIS", "FnGuide가 전체(비지배 포함) 기준으로 표시 — 정본 §2-1 지배 기준 유지"
        elif verdict.startswith("C"):
            if nv is not None and fg is not None and abs(nv - fg) <= 2_000_000:
                st["사람 판정으로(C 중 네이버=FnGuide)"] += 1
                continue
            if key[4] in ("operating_cf", "investing_cf", "financing_cf") and cf_reclass(key):
                code, why = "FNGUIDE_CF_RECLASS", "DART 원문 = DB, 영업+투자+재무 합 DB = FnGuide(200만원 이내) — FnGuide 재분류"
            else:
                code, why = "FNGUIDE_ONLY_DIFF", "DART 원문 = DB, FnGuide만 다름 — 네이버 비교값 없음 또는 네이버 ≠ FnGuide"
        else:
            st[f"자동 예외 금지({verdict[:1]})"] += 1
            continue
        st[code] += 1
        reg.append(key + (code, f"{ev} [{run}]", db_v, fg, nv, why, f"{_D1_BASIS_MARKER}(사용자 10-09, 2016~2020 적용 10-17)"))

    reg_map: dict = {r[:5]: r for r in reg}

    # ── 기존 D-1 등록 중 2016~2020 범위만 로드 ───────────────────────────────
    # 중요: 2023~2026 예외는 revoke 대상이 아님 — year 범위 필터 필수
    existing: dict = {}
    try:
        for r in conn.execute(
            f"SELECT stock_code, year, quarter, report_type, field, reason_code "
            f"FROM financial_field_exception "
            f"WHERE approved_basis LIKE {ph} AND reason_code IN {_RC_IN} "
            f"AND year BETWEEN {ph} AND {ph}",
            (f"%{_D1_BASIS_MARKER}%", _YEAR_MIN, _YEAR_MAX)
        ).fetchall():
            existing[tuple(r[:5])] = r[5]
    except Exception as _e:
        _sqlstate = getattr(_e, "pgcode", "") or ""
        _is_pg_undef_table = (_sqlstate == "42P01")
        _is_sqlite_no_table = (sqlite and "no such table: financial_field_exception" in str(_e).lower())
        if not _is_pg_undef_table and not _is_sqlite_no_table:
            sys.exit(f"[FATAL] financial_field_exception 조회 오류: {_e}")

    new_keys = [k for k in reg_map if k not in existing]
    changed_keys = [k for k in reg_map if k in existing and existing[k] != reg_map[k][5]]
    kept_keys = [k for k in reg_map if k in existing and existing[k] == reg_map[k][5]]
    revoke_keys = [k for k in existing if k not in reg_map]  # 2016~2020 범위 내에서만

    share = collections.Counter(AREA.get(x[4]) for x in reg)
    plan_rc = {k: v for k, v in st.items() if k in _REASON_CODES}

    res = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "mode": "apply" if a.apply else "dry_run",
        "year_range": [_YEAR_MIN, _YEAR_MAX],
        "stats": dict(st),
        "register": len(reg),
        "by_area": dict(share),
        "share_pct": {k: round(100 * v / totals[k], 4) for k, v in share.items() if totals[k]},
        "cap_warning": [k for k, v in share.items() if totals.get(k) and 100 * v / totals[k] > 0.5],
        "diff": {
            "new": len(new_keys),
            "changed_reason_code": len(changed_keys),
            "kept": len(kept_keys),
            "revoke": len(revoke_keys),
            "revoke_sample": [{"key": list(k), "old_code": existing[k]} for k in revoke_keys[:10]],
        },
    }

    if a.apply and (reg or revoke_keys):
        run_id = f"exc_2016_2020_{uuid.uuid4().hex[:12]}"
        now = datetime.now().isoformat(timespec="seconds")

        conn.execute("""CREATE TABLE IF NOT EXISTS financial_field_exception (
            stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
            reason_code TEXT, dart_evidence TEXT, db_value DOUBLE PRECISION,
            fnguide_value DOUBLE PRECISION, naver_value DOUBLE PRECISION,
            exclusion_reason TEXT, approved_basis TEXT, run_id TEXT, created_at TEXT,
            PRIMARY KEY (stock_code, year, quarter, report_type, field))""")

        if revoke_keys:
            revoke_rows = conn.execute(
                "SELECT * FROM financial_field_exception WHERE (stock_code,year,quarter,report_type,field) IN ({})".format(
                    ",".join([f"({ph},{ph},{ph},{ph},{ph})" for _ in revoke_keys])),
                [v for k in revoke_keys for v in k]
            ).fetchall()
            revoke_backup = [{str(i): v for i, v in enumerate(r)} for r in revoke_rows]
            conn.executemany(
                f"DELETE FROM financial_field_exception WHERE stock_code={ph} AND year={ph} AND quarter={ph} AND report_type={ph} AND field={ph}",
                revoke_keys)
            try:
                conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
            except Exception:
                pass
            conn.execute(
                f"INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) "
                f"VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph})",
                (now, "financial_field_exception", f"D-1 예외 해제(revoke) — 2016~2020 200만원 기준 미충족",
                 len(revoke_keys), "register_explained_exceptions_20261017_2016_2020 --apply",
                 json.dumps(revoke_backup, ensure_ascii=False, default=str), "[]",
                 "scripts/review/register_explained_exceptions_20261017_2016_2020.py", run_id))

        if reg:
            conn.executemany(
                f"INSERT INTO financial_field_exception VALUES ({','.join([ph]*14)}) "
                f"ON CONFLICT (stock_code, year, quarter, report_type, field) DO UPDATE SET "
                f"reason_code=EXCLUDED.reason_code, dart_evidence=EXCLUDED.dart_evidence, "
                f"db_value=EXCLUDED.db_value, fnguide_value=EXCLUDED.fnguide_value, "
                f"naver_value=EXCLUDED.naver_value, exclusion_reason=EXCLUDED.exclusion_reason, "
                f"approved_basis=EXCLUDED.approved_basis, "
                f"run_id=EXCLUDED.run_id, created_at=EXCLUDED.created_at",
                [x + (run_id, now) for x in reg])
            try:
                conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
            except Exception:
                pass
            conn.execute(
                f"INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) "
                f"VALUES ({','.join([ph]*9)})",
                (now, "financial_field_exception", f"판정표 B·C 설명된 예외 — 2016~2020", len(reg),
                 "D-1 조건부 승인: B·C만, C 중 네이버=FnGuide(200만원) 제외, D 제외",
                 json.dumps(plan_rc, ensure_ascii=False),
                 json.dumps(res["share_pct"], ensure_ascii=False),
                 "scripts/review/register_explained_exceptions_20261017_2016_2020.py", run_id))

        conn.commit()

        # ── readback 검증 ─────────────────────────────────────────────────────
        readback = conn.execute(
            f"SELECT COUNT(*) FROM financial_field_exception WHERE run_id={ph}", (run_id,)
        ).fetchone()[0]
        rb_by_code = dict(conn.execute(
            f"SELECT reason_code, COUNT(*) FROM financial_field_exception WHERE run_id={ph} GROUP BY reason_code",
            (run_id,)).fetchall())

        remaining_d1: dict = {}
        for r in conn.execute(
            f"SELECT stock_code, year, quarter, report_type, field, reason_code "
            f"FROM financial_field_exception "
            f"WHERE approved_basis LIKE {ph} AND reason_code IN {_RC_IN} "
            f"AND year BETWEEN {ph} AND {ph}",
            (f"%{_D1_BASIS_MARKER}%", _YEAR_MIN, _YEAR_MAX)
        ).fetchall():
            remaining_d1[tuple(r[:5])] = r[5]

        mismatch = {k: (plan_rc.get(k, 0), rb_by_code.get(k, 0))
                    for k in set(plan_rc) | set(rb_by_code)
                    if plan_rc.get(k, 0) != rb_by_code.get(k, 0)}

        reconcile_errors: list[str] = []
        still_revoked = [k for k in revoke_keys if k in remaining_d1]
        if still_revoked:
            reconcile_errors.append(f"revoke 후 잔존 {len(still_revoked)}건")
        extra_in_db = [k for k in remaining_d1 if k not in reg_map]
        if extra_in_db:
            reconcile_errors.append(f"DB에 예상 외 D-1 예외 {len(extra_in_db)}건")
        missing_from_db = [k for k in reg_map if k not in remaining_d1]
        if missing_from_db:
            reconcile_errors.append(f"reg_map 대비 DB 누락 {len(missing_from_db)}건")
        if readback != len(reg):
            reconcile_errors.append(f"readback {readback} ≠ len(reg) {len(reg)}")
        if mismatch:
            reconcile_errors.append(f"reason_code mismatch: {mismatch}")

        res.update({
            "applied": True, "run_id": run_id,
            "readback": readback, "readback_by_code": rb_by_code,
            "total_d1_2016_2020_after": len(remaining_d1),
            "revoked": len(revoke_keys),
            "mismatch": mismatch,
            "reconcile_errors": reconcile_errors,
        })
        conn.close()
        if reconcile_errors:
            sys.exit(f"[FATAL] apply 후 일관성 오류 {len(reconcile_errors)}건: {reconcile_errors}")

        # 검증 재구축
        pr = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "review" / "build_field_verification_20261003.py")],
            capture_output=True, text=True, cwd=str(ROOT))
        res["field_verification_rc"] = pr.returncode
        if pr.returncode != 0:
            sys.exit(f"[FATAL] build_field_verification 실패(rc={pr.returncode}) — 적용은 완료됐으나 해결률 재구축 실패.")

    out = ROOT / "research_outputs" / "financial_rereview_20261002" / f"exc_2016_2020_{'apply' if a.apply else 'dry'}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print(json.dumps({k: res.get(k) for k in (
        "mode", "year_range", "stats", "register", "by_area", "share_pct",
        "cap_warning", "diff", "readback", "readback_by_code",
        "total_d1_2016_2020_after", "revoked", "mismatch",
        "reconcile_errors", "field_verification_rc")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
