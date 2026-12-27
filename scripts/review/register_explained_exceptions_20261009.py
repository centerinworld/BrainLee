#!/usr/bin/env python3
"""PLAN D-1(조건부 승인 10-09) — 판정표의 B·C 칸을 '설명된 예외'로 등록 (2026-10-09). 기본 dry-run.

분모에서 빼지 않는다: `financial_field_exception`에 등록된 미확정 칸은 해결률(resolution_rate)에만 들어가고 외부 확정률은 그대로.
등록 조건(칸마다, 최신 판정 `financial_field_cause_review` + 현행 검증이 미확정):
  B 'FnGuide = 전체 순이익(지배 아님)'     → reason_code FNGUIDE_TOTAL_BASIS  (정본 §2-1은 지배 기준 — DB 유지)
  C '원문 = DB, FnGuide 단독 다름'          → reason_code FNGUIDE_CF_RECLASS(현금흐름 세 활동 합 DB = FnGuide — 재분류) / FNGUIDE_ONLY_DIFF(그 밖)
  제외(자동 예외 금지 → 사람 판정): D 전부, 그리고 C 중 **네이버 = FnGuide**(외부 두 곳 일치·DART만 다름 — 원칙 0상 우리 파싱 의심)
예외 비율 상한: 영역(손익·재무상태 / 현금흐름 / CapEx / 감가상각)별 등록 예외가 전체 칸의 0.5%를 넘으면 경고(등록은 하되 리스크 표시).
적용: 신규+갱신 등록 + 탈락 해제(revoke) + data_fix_log + 검증 재구축(해결률 기록).

비교 기준 (2026-10-15 수정):
  - 네이버 ≈ FnGuide 판정: |nv - fg| <= 2,000,000 (200만원 절대 기준)
  - CF_RECLASS 판정: 영업+투자+재무 합 차이 <= 2,000,000 (200만원)

운영 규칙:
  - --apply 없이 실행하면 dry-run(읽기 전용): 신규·변경·유지·해제 diff만 출력
  - --apply 적용 시: 신규·갱신 INSERT + 탈락 행 해제(삭제 전 backup JSON data_fix_log) + 검증 재구축
  - 검증 재구축 실패 시 sys.exit(1) — 완료로 취급하지 않는다
"""
from __future__ import annotations

import argparse
import collections
import fcntl
import json
import re
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

_ADVISORY_LOCK_KEY = 20261009  # 이 스크립트 전용 advisory lock 키
_REASON_CODES = {"FNGUIDE_TOTAL_BASIS", "FNGUIDE_CF_RECLASS", "FNGUIDE_ONLY_DIFF"}
# D-1 스크립트가 등록한 행을 식별하는 문자열 (approved_basis 포함 여부로 판별)
_D1_BASIS_MARKER = "D-1 조건부 승인"
APPROVAL_DB = ROOT.parent / "agent_orchestrator" / "agent_bus.db"
_APPROVAL_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{2,255}$")

AREA = {**{f: "손익·재무상태" for f in ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")},
        **{f: "현금흐름" for f in ("operating_cf", "investing_cf", "financing_cf")}, "capex": "CapEx",
        "depreciation": "감가상각", "depreciation_amortization": "감가상각"}


def approval_ref_is_currently_approved(approval_ref: str | None, db_path: Path | None = None) -> bool:
    """Return whether the exact ref's latest ledger decision is ``approve``.

    The approval ledger is authoritative and is opened through SQLite's
    read-only URI.  Looking at only the newest row makes later reject,
    expired, or superseded decisions fail closed; no historical approval can
    keep an apply alive.  This helper intentionally returns only a boolean so
    ledger contents and approval metadata are never exposed by the CLI.
    """
    db_path = Path(db_path or APPROVAL_DB)
    if not isinstance(approval_ref, str) or approval_ref != approval_ref.strip():
        return False
    if not _APPROVAL_REF_RE.fullmatch(approval_ref) or not db_path.exists():
        return False
    try:
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as db:
            row = db.execute(
                "SELECT decision FROM approvals "
                "WHERE approval_ref=? ORDER BY id DESC LIMIT 1",
                (approval_ref,),
            ).fetchone()
        return bool(row and str(row[0]).lower() == "approve")
    except (OSError, sqlite3.Error):
        return False


def _acquire_lock(conn, is_sqlite: bool) -> None:
    """PostgreSQL advisory lock 또는 SQLite 파일 lock 획득. 실패 시 exit."""
    if is_sqlite:
        lock_path = ROOT / ".register_explained_exceptions.lock"
        fh = open(lock_path, "w")
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit(f"[BLOCKED] 다른 프로세스가 lock({lock_path})을 보유 중. 중복 실행 차단.")
        return  # fh는 프로세스 종료까지 열어 둬야 lock이 유지됨
    try:
        locked = conn.execute("SELECT pg_try_advisory_xact_lock(%s)", (_ADVISORY_LOCK_KEY,)).fetchone()[0]
    except Exception:
        locked = True
    if not locked:
        sys.exit(f"[BLOCKED] 다른 프로세스가 advisory lock({_ADVISORY_LOCK_KEY})을 보유 중. 중복 실행 차단.")


def _is_sqlite(conn) -> bool:
    try:
        conn.execute("SELECT pg_backend_pid()")
        return False
    except Exception:
        return True


def _load_fixed170_d1(path: str) -> tuple[list, collections.Counter]:
    """Load only fixed170 (b) cells covered by the three existing D-1 codes.

    This is deliberately a pure transformation: it does not inspect or write a DB.
    Cells with a new exception type are returned as rejected so the dry-run is explicit.
    """
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("cells", [])
    reg = []
    stats = collections.Counter()
    for x in rows:
        if not str(x.get("action", "")).startswith("(b)"):
            continue
        stats["input_b_candidates"] += 1
        code = x.get("exception_type")
        if code not in _REASON_CODES:
            stats[f"rejected:{code or 'MISSING_EXCEPTION_TYPE'}"] += 1
            continue
        key = tuple(x[k] for k in ("stock_code", "year", "quarter", "report_type", "field"))
        raw = x.get("dart_raw") or {}
        evidence = "fixed170_treatment_plan_20261030"
        if raw.get("rcept_no"):
            evidence += f"; rcept_no={raw['rcept_no']}"
        if x.get("reason"):
            evidence += f"; {x['reason']}"
        why = x.get("exception_definition") or x.get("reason") or "fixed170 D-1 후보"
        reg.append(key + (code, evidence, x.get("db_value"), x.get("fnguide_value"),
                          None, why, f"{_D1_BASIS_MARKER}(사용자 10-09)"))
        stats["accepted_d1"] += 1
    stats["rejected"] = sum(v for k, v in stats.items() if k.startswith("rejected:"))
    return reg, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--input", help="fixed170 treatment plan JSON; dry-run/register only covered D-1 types")
    ap.add_argument("--output", help="write the dry-run result JSON to this new path")
    ap.add_argument("--approval-ref", help="required for --apply")
    a = ap.parse_args()

    if a.apply and not approval_ref_is_currently_approved(a.approval_ref):
        ap.error("--apply requires a verified, currently approved --approval-ref")

    conn = connect_primary_db(timeout=600, readonly=not a.apply)
    sqlite = _is_sqlite(conn)
    if a.apply:
        _acquire_lock(conn, sqlite)

    # ── 현행 검증 상태 로드 ───────────────────────────────────────────────
    cur = {tuple(r[:5]): r[5] for r in conn.execute(
        "SELECT stock_code, year, quarter, report_type, field, status FROM financial_field_verification").fetchall()}
    totals = collections.Counter(AREA.get(k[4]) for k in cur)

    # ── 최신 판정 테이블 로드 ─────────────────────────────────────────────
    if sqlite:
        # SQLite: (created_at DESC, run_id DESC) 기준 tie-breaker — rowid 최대값으로 최신 1행 선택
        rows = conn.execute("""
            SELECT t.stock_code, t.year, t.quarter, t.report_type, t.field,
                   t.db_value, t.fnguide_value, t.naver_value, t.verdict, t.evidence, t.run_id
            FROM financial_field_cause_review t
            WHERE t.rowid = (
                SELECT t2.rowid FROM financial_field_cause_review t2
                WHERE t2.stock_code=t.stock_code AND t2.year=t.year AND t2.quarter=t.quarter
                  AND t2.report_type=t.report_type AND t2.field=t.field
                ORDER BY t2.created_at DESC, t2.run_id DESC, t2.rowid DESC
                LIMIT 1
            )""").fetchall()
    else:
        # PostgreSQL: run_id DESC를 tie-breaker로 추가
        rows = conn.execute("""SELECT DISTINCT ON (stock_code,year,quarter,report_type,field)
                                   stock_code,year,quarter,report_type,field,
                                   db_value,fnguide_value,naver_value,verdict,evidence,run_id
                               FROM financial_field_cause_review
                               ORDER BY stock_code,year,quarter,report_type,field,
                                        created_at DESC, run_id DESC""").fetchall()

    # ── CF_RECLASS 판정용 현금흐름 합계 ──────────────────────────────────
    cfv = collections.defaultdict(dict)
    for r in conn.execute("""SELECT stock_code, year, quarter, report_type, field, db_value, fnguide_value FROM financial_field_verification
                             WHERE field IN ('operating_cf','investing_cf','financing_cf')""").fetchall():
        cfv[tuple(r[:4])][r[4]] = (r[5], r[6])

    def cf_reclass(key):
        d = cfv.get(key[:4], {})
        if len(d) < 3 or any(v[0] is None or v[1] is None for v in d.values()):
            return False
        return abs(sum(v[0] for v in d.values()) - sum(v[1] for v in d.values())) <= 2_000_000

    # ── 새 기준으로 등록 후보 계산 ────────────────────────────────────────
    reg: list = []  # (key5 + code, evidence, db_v, fg, nv, why, basis)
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
                code, why = "FNGUIDE_CF_RECLASS", "DART 원문 = DB, 영업+투자+재무 합은 DB = FnGuide(200만원 이내) — FnGuide가 항목을 다른 활동으로 재분류"
            else:
                code, why = "FNGUIDE_ONLY_DIFF", "DART 원문 = DB, FnGuide만 다름(정의·재작성 시점 차이 후보) — 네이버 비교값 없음 또는 네이버 ≠ FnGuide"
        else:
            st[f"자동 예외 금지({verdict[:1]})"] += 1
            continue
        st[code] += 1
        reg.append(key + (code, f"{ev} [{run}]", db_v, fg, nv, why, f"{_D1_BASIS_MARKER}(사용자 10-09)"))

    input_stats = {}
    if a.input:
        reg, loaded = _load_fixed170_d1(a.input)
        input_stats = dict(loaded)
    reg_map: dict = {r[:5]: r for r in reg}  # key5 → full row

    # ── 기존 D-1 등록 칸 로드 (diff 계산) ───────────────────────────────
    # approved_basis AND reason_code 양쪽을 모두 확인 — 다른 스크립트가 같은 기준 문구를 사용해도 오삭제 방지
    existing: dict = {}  # key5 → reason_code
    _rc_in = "('FNGUIDE_TOTAL_BASIS','FNGUIDE_CF_RECLASS','FNGUIDE_ONLY_DIFF')"
    try:
        ph_like = "?" if sqlite else "%s"
        for r in conn.execute(
            f"SELECT stock_code, year, quarter, report_type, field, reason_code "
            f"FROM financial_field_exception "
            f"WHERE approved_basis LIKE {ph_like} AND reason_code IN {_rc_in}",
            (f"%{_D1_BASIS_MARKER}%",)
        ).fetchall():
            existing[tuple(r[:5])] = r[5]
    except Exception as _e:
        # 허용: 첫 실행이라 테이블 자체가 없는 경우만
        #   SQLite  → "no such table: financial_field_exception" 정확 포함
        #   PG      → SQLSTATE 42P01 (undefined_table) — pgcode 속성
        # 그 외(undefined column·권한 오류·연결 오류 등) → [FATAL]
        _sqlstate = getattr(_e, "pgcode", "") or ""
        _is_pg_undef_table = (_sqlstate == "42P01")
        _is_sqlite_no_table = (sqlite and "no such table: financial_field_exception" in str(_e).lower())
        if not _is_pg_undef_table and not _is_sqlite_no_table:
            sys.exit(f"[FATAL] financial_field_exception 조회 오류: {_e}")

    new_keys = [k for k in reg_map if k not in existing]
    changed_keys = [k for k in reg_map if k in existing and existing[k] != reg_map[k][5]]
    kept_keys = [k for k in reg_map if k in existing and existing[k] == reg_map[k][5]]
    # Batch input is an additive approval for the selected 13 new rows; it must
    # never turn the scoped run into a cleanup/revoke of unrelated D-1 rows.
    revoke_keys = [] if a.input else [k for k in existing if k not in reg_map]
    apply_reg = [reg_map[k] for k in (new_keys + changed_keys)] if a.input else reg

    share = collections.Counter(AREA.get(x[4]) for x in reg)
    # mismatch: reason_code 실제 등록 코드만 비교
    # For --input, only the diff (new/changed) is written.  The readback
    # contract must therefore compare against apply_reg, not the full input
    # plan; otherwise an additive 3-row approval falsely reports all kept
    # rows as a mismatch.
    plan_rc = (dict(collections.Counter(r[5] for r in apply_reg)) if a.input
               else {k: v for k, v in st.items() if k in _REASON_CODES})

    res = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "mode": "apply" if a.apply else "dry_run",
        "stats": dict(st),
        "register": len(reg),
        "by_area": dict(share),
        "share_pct": {k: round(100 * v / totals[k], 4) for k, v in share.items()},
        "cap_warning": [k for k, v in share.items() if 100 * v / totals[k] > 0.5],
        "diff": {
            "new": len(new_keys),
            "changed_reason_code": len(changed_keys),
            "kept": len(kept_keys),
            "revoke": len(revoke_keys),
            "revoke_sample": [{"key": list(k), "old_code": existing[k]} for k in revoke_keys[:10]],
            "changed_sample": [{"key": list(k), "old": existing[k], "new": reg_map[k][5]} for k in changed_keys[:10]],
        },
        "sample": reg[:20],
    }
    if a.input:
        res["input"] = a.input
        res["input_stats"] = input_stats
    if a.output:
        Path(a.output).write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    if a.apply and (apply_reg or revoke_keys):
        run_id = f"explained_exception_{uuid.uuid4().hex[:12]}"
        now = datetime.now().isoformat(timespec="seconds")

        conn.execute("""CREATE TABLE IF NOT EXISTS financial_field_exception (
            stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
            reason_code TEXT, dart_evidence TEXT, db_value DOUBLE PRECISION,
            fnguide_value DOUBLE PRECISION, naver_value DOUBLE PRECISION,
            exclusion_reason TEXT, approved_basis TEXT, run_id TEXT, created_at TEXT,
            PRIMARY KEY (stock_code, year, quarter, report_type, field))""")

        # 해제(revoke) 대상: 삭제 전 backup JSON을 data_fix_log에 기록
        if revoke_keys:
            revoke_rows = conn.execute(
                "SELECT * FROM financial_field_exception WHERE (stock_code,year,quarter,report_type,field) IN ({})".format(
                    ",".join(["(%s,%s,%s,%s,%s)" if not sqlite else "(?,?,?,?,?)" for _ in revoke_keys])),
                [v for k in revoke_keys for v in k]
            ).fetchall()
            revoke_backup = [dict(zip([d[0] for d in conn.description], r)) for r in revoke_rows] if hasattr(conn, 'description') else \
                [{str(i): v for i, v in enumerate(r)} for r in revoke_rows]
            ph = "?" if sqlite else "%s"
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
                (now, "financial_field_exception", "D-1 예외 해제(revoke) — 200만원 기준 미충족",
                 len(revoke_keys), "register_explained_exceptions_20261009 --apply: 구 기준 예외 정리",
                 json.dumps(revoke_backup, ensure_ascii=False, default=str), "[]",
                 f"scripts/review/register_explained_exceptions_20261009.py; approval_ref={a.approval_ref or 'legacy'}", run_id))

        # 신규·갱신 등록
        if apply_reg:
            ph = "?" if sqlite else "%s"
            conn.executemany(
                f"INSERT INTO financial_field_exception VALUES ({','.join([ph]*14)}) "
                f"ON CONFLICT (stock_code, year, quarter, report_type, field) DO UPDATE SET "
                f"reason_code=EXCLUDED.reason_code, dart_evidence=EXCLUDED.dart_evidence, "
                f"db_value=EXCLUDED.db_value, fnguide_value=EXCLUDED.fnguide_value, "
                f"naver_value=EXCLUDED.naver_value, exclusion_reason=EXCLUDED.exclusion_reason, "
                f"approved_basis=EXCLUDED.approved_basis, "
                f"run_id=EXCLUDED.run_id, created_at=EXCLUDED.created_at",
                [x + (run_id, now) for x in apply_reg])
            try:
                conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
            except Exception:
                pass
            conn.execute(
                f"INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) "
                f"VALUES ({','.join([ph]*9)})",
                (now, "financial_field_exception", "판정표 B·C 설명된 예외(값 변경 없음)", len(reg),
                 "D-1 조건부 승인: B·C만, C 중 네이버=FnGuide(200만원 기준) 제외, D 제외 — 분모 불변·해결률에만 반영",
                 json.dumps(plan_rc, ensure_ascii=False),
                 json.dumps(res["share_pct"], ensure_ascii=False),
                 f"scripts/review/register_explained_exceptions_20261009.py; approval_ref={a.approval_ref or 'legacy'}", run_id))

        conn.commit()

        # ── 전체 집합 readback 검증 ───────────────────────────────────────
        ph = "?" if sqlite else "%s"
        readback = conn.execute(
            f"SELECT COUNT(*) FROM financial_field_exception WHERE run_id={ph}", (run_id,)
        ).fetchone()[0]
        rb_by_code = dict(conn.execute(
            f"SELECT reason_code, COUNT(*) FROM financial_field_exception WHERE run_id={ph} GROUP BY reason_code",
            (run_id,)).fetchall())

        # 커밋 후 남은 D-1 예외 전체 집합 (revoke 후)
        remaining_d1: dict = {}
        for r in conn.execute(
            f"SELECT stock_code, year, quarter, report_type, field, reason_code "
            f"FROM financial_field_exception "
            f"WHERE approved_basis LIKE {ph} AND reason_code IN {_rc_in}",
            (f"%{_D1_BASIS_MARKER}%",)
        ).fetchall():
            remaining_d1[tuple(r[:5])] = r[5]

        total_d1 = len(remaining_d1)

        # mismatch: 실제 reason_code만 비교
        mismatch = {k: (plan_rc.get(k, 0), rb_by_code.get(k, 0))
                    for k in set(plan_rc) | set(rb_by_code)
                    if plan_rc.get(k, 0) != rb_by_code.get(k, 0)}

        # 4가지 일관성 검증
        reconcile_errors: list[str] = []
        still_revoked = [k for k in revoke_keys if k in remaining_d1]
        if still_revoked:
            reconcile_errors.append(f"revoke 후 잔존 {len(still_revoked)}건: {still_revoked[:5]}")
        extra_in_db = [] if a.input else [k for k in remaining_d1 if k not in reg_map]
        if extra_in_db:
            reconcile_errors.append(f"DB에 예상 외 D-1 예외 {len(extra_in_db)}건 (reg_map 범위 밖)")
        missing_from_db = [] if a.input else [k for k in reg_map if k not in remaining_d1]
        if missing_from_db:
            reconcile_errors.append(f"reg_map 대비 DB 누락 {len(missing_from_db)}건")
        expected_applied = len(apply_reg)
        if readback != expected_applied:
            reconcile_errors.append(f"readback {readback} ≠ expected applied {expected_applied}")
        if mismatch:
            reconcile_errors.append(f"reason_code mismatch: {mismatch}")

        res.update({
            "applied": True, "run_id": run_id,
            "readback": readback, "readback_by_code": rb_by_code,
            "total_d1_after": total_d1,
            "revoked": len(revoke_keys),
            "mismatch": mismatch,
            "reconcile_errors": reconcile_errors,
        })
        conn.close()
        if reconcile_errors:
            out_path = ROOT / "research_outputs" / "financial_rereview_20261002" / "explained_exception_20261009_apply.json"
            out_path.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
            sys.exit(f"[FATAL] apply 후 일관성 오류 {len(reconcile_errors)}건: {reconcile_errors}")

        # 검증 재구축 — 실패 시 sys.exit(1)
        pr = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "review" / "build_field_verification_20261003.py")],
            capture_output=True, text=True, cwd=str(ROOT))
        res["field_verification_rc"] = pr.returncode
        res["field_verification_after"] = (pr.stdout or pr.stderr).strip().splitlines()[-1:]
        if pr.returncode != 0:
            res["field_verification_error"] = (pr.stderr or pr.stdout).strip()[-500:]
            out_path = ROOT / "research_outputs" / "financial_rereview_20261002" / f"explained_exception_20261009_apply.json"
            out_path.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
            print(json.dumps(res, ensure_ascii=False, default=str), file=sys.stderr)
            sys.exit(f"[FATAL] build_field_verification 실패(rc={pr.returncode}) — 적용은 완료됐으나 해결률 재구축 실패. 수동 실행 필요.")

    out = ROOT / "research_outputs" / "financial_rereview_20261002" / f"explained_exception_20261009_{'apply' if a.apply else 'dry'}.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    print(json.dumps({k: res.get(k) for k in (
        "mode", "stats", "register", "by_area", "share_pct", "cap_warning", "diff",
        "readback", "readback_by_code", "total_d1_after", "revoked", "mismatch",
        "reconcile_errors", "field_verification_rc", "field_verification_after")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
