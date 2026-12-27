"""tests/test_register_explained_exceptions_20261009.py
register_explained_exceptions_20261009.py 전용 단위·통합 테스트.

테스트 DB: SQLite in-memory (각 테스트마다 독립).
connect_primary_db를 mock해 실제 PG에 접근하지 않음.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ── 공통 픽스처 ──────────────────────────────────────────────────────────────
_D1_BASIS = "D-1 조건부 승인(사용자 10-09)"
_REASON_CODES = ("FNGUIDE_TOTAL_BASIS", "FNGUIDE_CF_RECLASS", "FNGUIDE_ONLY_DIFF")


def _make_db(rows_verif=(), rows_cause=(), rows_exc=(), path=":memory:"):
    """SQLite DB + 필요 테이블 생성 후 데이터 삽입.
    path=":memory:" (기본) 또는 파일 경로(close 후 재열기 필요한 테스트용).
    """
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE financial_field_verification (
        stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
        status TEXT, db_value REAL, fnguide_value REAL, naver_value REAL)""")
    conn.execute("""CREATE TABLE financial_field_cause_review (
        stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
        db_value REAL, fnguide_value REAL, naver_value REAL,
        verdict TEXT, evidence TEXT, run_id TEXT, created_at TEXT)""")
    conn.execute("""CREATE TABLE financial_field_exception (
        stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
        reason_code TEXT, dart_evidence TEXT, db_value REAL,
        fnguide_value REAL, naver_value REAL,
        exclusion_reason TEXT, approved_basis TEXT, run_id TEXT, created_at TEXT,
        PRIMARY KEY (stock_code, year, quarter, report_type, field))""")
    conn.execute("""CREATE TABLE data_fix_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fixed_at TEXT, table_name TEXT, scope TEXT, row_count INT,
        fix_rule TEXT, old_value_summary TEXT, new_value_summary TEXT,
        source TEXT, run_id TEXT)""")
    if rows_verif:
        conn.executemany("INSERT INTO financial_field_verification VALUES (?,?,?,?,?,?,?,?,?)", rows_verif)
    if rows_cause:
        conn.executemany(
            "INSERT INTO financial_field_cause_review VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows_cause)
    if rows_exc:
        conn.executemany(
            "INSERT INTO financial_field_exception VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows_exc)
    conn.commit()
    return conn


def _exc_row(stock="A000", year=2023, q=4, rt="CFS", field="net_income",
             reason="FNGUIDE_ONLY_DIFF", run_id="old_run"):
    """financial_field_exception 행 튜플 생성."""
    return (stock, year, q, rt, field, reason, "ev", 100.0, 200.0, None,
            "why", _D1_BASIS, run_id, "2026-10-09T00:00:00")


def _verif_row(stock="A000", year=2023, q=4, rt="CFS", field="net_income",
               status="원인 조사", db=100.0, fg=200.0, nv=None):
    return (stock, year, q, rt, field, status, db, fg, nv)


def _cause_row(stock="A000", year=2023, q=4, rt="CFS", field="net_income",
               db=100.0, fg=200.0, nv=None, verdict="C", ev="ev", run="r0"):
    return (stock, year, q, rt, field, db, fg, nv, verdict, ev, run, "2026-10-09T00:00:00")


# ── 스크립트 main() 실행 헬퍼 ────────────────────────────────────────────────
def _run_script(conn, apply=False, mock_build_rc=0):
    """connect_primary_db와 build_field_verification을 mock해 main() 실행.
    반환: (stdout JSON dict or None, exit_code or None)
    """
    from scripts.review import register_explained_exceptions_20261009 as mod

    captured_stdout = []
    real_print = print

    def fake_print(*args, **kwargs):
        if kwargs.get("file") in (None,):
            captured_stdout.append(args[0] if args else "")
        else:
            real_print(*args, **kwargs)

    exit_called = []

    def fake_exit(msg=""):
        exit_called.append(str(msg))
        raise SystemExit(msg)

    mock_pr = MagicMock()
    mock_pr.returncode = mock_build_rc
    mock_pr.stdout = "OK" if mock_build_rc == 0 else ""
    mock_pr.stderr = "" if mock_build_rc == 0 else "build error"

    approval_db = None
    if apply:
        approval_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        approval_db.close()
        with sqlite3.connect(approval_db.name) as db:
            db.execute("CREATE TABLE approvals (id INTEGER PRIMARY KEY, approval_ref TEXT, decision TEXT)")
            db.execute("INSERT INTO approvals VALUES (1, 'pytest-fixture-ref', 'approve')")
            db.commit()

    argv = ["prog"] + (["--apply", "--approval-ref", "pytest-fixture-ref"] if apply else [])
    try:
        patches = [
            patch.object(mod, "connect_primary_db", return_value=conn),
            patch("subprocess.run", return_value=mock_pr),
            patch("sys.argv", argv),
            patch("builtins.print", side_effect=fake_print),
            patch("sys.exit", side_effect=fake_exit),
            patch("fcntl.flock", return_value=None),  # lock 획득 허용
        ]
        if approval_db:
            patches.append(patch.object(mod, "APPROVAL_DB", Path(approval_db.name)))
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            if approval_db:
                with patches[6]:
                    try:
                        mod.main()
                    except SystemExit:
                        pass
            else:
                try:
                    mod.main()
                except SystemExit:
                    pass
    finally:
        if approval_db:
            Path(approval_db.name).unlink(missing_ok=True)

    result = None
    if captured_stdout:
        try:
            result = json.loads(captured_stdout[-1])
        except Exception:
            pass
    return result, exit_called


# ── 테스트 케이스 ─────────────────────────────────────────────────────────────
class TestDryRunDiff(unittest.TestCase):
    """dry-run 모드: diff 분류 정확성."""

    def test_revoke_old_not_in_new(self):
        """기존 예외가 새 기준에서 탈락하면 diff.revoke에 표시됨."""
        # 기존 예외: FNGUIDE_ONLY_DIFF로 등록
        # 판정 테이블: 해당 칸 없음(판정 없어 reg에 들어가지 않음)
        conn = _make_db(
            rows_exc=[_exc_row("A000", reason="FNGUIDE_ONLY_DIFF")],
        )
        # financial_field_verification에 row 추가 (totals 계산용)
        conn.execute("INSERT INTO financial_field_verification VALUES (?,?,?,?,?,?,?,?,?)",
                     ("A000", 2023, 4, "CFS", "net_income", "원인 조사", 100, 200, None))
        conn.commit()
        res, exits = _run_script(conn, apply=False)
        self.assertIsNotNone(res)
        self.assertEqual(res["diff"]["revoke"], 1)
        self.assertEqual(res["diff"]["new"], 0)

    def test_new_kept_changed_separation(self):
        """새·유지·변경이 각각 정확히 분리되는지."""
        # 기존: A000 net_income FNGUIDE_ONLY_DIFF, A001 net_income FNGUIDE_CF_RECLASS(→ 변경 대상)
        old_exc = [
            _exc_row("A000", field="net_income", reason="FNGUIDE_ONLY_DIFF"),   # kept
            _exc_row("A001", field="net_income", reason="FNGUIDE_CF_RECLASS"),  # changed to ONLY_DIFF
        ]
        verif = [
            _verif_row("A000", field="net_income", db=100, fg=300, nv=None),   # C → ONLY_DIFF
            _verif_row("A001", field="net_income", db=100, fg=300, nv=None),   # C → ONLY_DIFF (changed)
            _verif_row("A002", field="net_income", db=100, fg=300, nv=None),   # C → ONLY_DIFF (new)
        ]
        cause = [
            _cause_row("A000", field="net_income", db=100, fg=300, nv=None, verdict="C"),
            _cause_row("A001", field="net_income", db=100, fg=300, nv=None, verdict="C"),
            _cause_row("A002", field="net_income", db=100, fg=300, nv=None, verdict="C"),
        ]
        conn = _make_db(rows_verif=verif, rows_cause=cause, rows_exc=old_exc)
        res, _ = _run_script(conn, apply=False)
        self.assertIsNotNone(res)
        diff = res["diff"]
        self.assertEqual(diff["new"], 1)           # A002
        self.assertEqual(diff["kept"], 1)          # A000
        self.assertEqual(diff["changed_reason_code"], 1)  # A001
        self.assertEqual(diff["revoke"], 0)


class TestApplyRevoke(unittest.TestCase):
    """apply 모드: revoke + 등록 + readback 검증.

    apply 시 스크립트가 conn.close()를 호출하므로, apply 후 DB 상태를
    확인하는 테스트는 파일 기반 SQLite를 사용해 재접속한다.
    """

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db_path = self._tmp.name

    def tearDown(self):
        Path(self._db_path).unlink(missing_ok=True)

    def _setup_revoke_scenario(self):
        """기존 예외 2건 중 1건만 새 기준 통과 → revoke 1건."""
        old_exc = [
            _exc_row("A000", field="net_income", reason="FNGUIDE_ONLY_DIFF"),
            _exc_row("A001", field="net_income", reason="FNGUIDE_CF_RECLASS"),
        ]
        verif = [
            _verif_row("A000", field="net_income", db=100, fg=300, nv=None),
        ]
        cause = [
            _cause_row("A000", field="net_income", db=100, fg=300, nv=None, verdict="C"),
            # A001은 판정 없음 → reg에 없음 → revoke 대상
        ]
        return _make_db(rows_verif=verif, rows_cause=cause, rows_exc=old_exc,
                        path=self._db_path)

    def _reopen(self):
        """스크립트가 close한 후 같은 파일 DB를 다시 열어 상태 확인."""
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def test_revoke_deleted_after_apply(self):
        """apply 후 revoke 대상이 실제로 삭제됐는지."""
        conn = self._setup_revoke_scenario()
        _run_script(conn, apply=True)
        db = self._reopen()
        remaining = db.execute("SELECT stock_code FROM financial_field_exception").fetchall()
        codes = {r[0] for r in remaining}
        db.close()
        self.assertNotIn("A001", codes)
        self.assertIn("A000", codes)

    def test_revoke_backup_in_data_fix_log(self):
        """revoke 대상 backup JSON이 data_fix_log에 기록됐는지."""
        conn = self._setup_revoke_scenario()
        _run_script(conn, apply=True)
        db = self._reopen()
        logs = db.execute(
            "SELECT old_value_summary FROM data_fix_log WHERE scope LIKE '%revoke%'"
        ).fetchall()
        db.close()
        self.assertGreater(len(logs), 0)
        backup = json.loads(logs[0][0])
        self.assertIsInstance(backup, list)

    def test_apply_final_set_equals_dryrun(self):
        """apply 후 남은 D-1 예외 집합이 dry-run reg_map과 동일한지."""
        conn = self._setup_revoke_scenario()
        res, exits = _run_script(conn, apply=True)
        self.assertIsNotNone(res)
        self.assertEqual(res.get("reconcile_errors", []), [])
        self.assertEqual(res["total_d1_after"], res["register"])

    def test_readback_equals_register(self):
        """readback == len(reg) 검증."""
        conn = self._setup_revoke_scenario()
        res, _ = _run_script(conn, apply=True)
        self.assertIsNotNone(res)
        self.assertEqual(res["readback"], res["register"])

    def test_non_d1_basis_row_gets_approved_basis_updated(self):
        """다른 approved_basis로 이미 존재하는 행에 INSERT 시 approved_basis가 D-1로 갱신돼야 함.
        (ON CONFLICT DO UPDATE에 approved_basis=EXCLUDED.approved_basis 포함 검증)
        """
        # A000 행: 다른 approved_basis로 이미 존재 — D-1 스코프에서 보이지 않음 → new_key 처리됨
        existing_non_d1 = (
            "A000", 2023, 4, "CFS", "net_income",
            "FNGUIDE_ONLY_DIFF",
            "ev", 100.0, 300.0, None, "why",
            "OTHER_SCRIPT_BASIS",  # D-1 마커 없음
            "old_run", "2026-10-01T00:00:00"
        )
        verif = [_verif_row("A000", field="net_income", db=100, fg=300, nv=None)]
        cause = [_cause_row("A000", field="net_income", db=100, fg=300, nv=None, verdict="C")]
        conn = _make_db(rows_verif=verif, rows_cause=cause, rows_exc=[existing_non_d1],
                        path=self._db_path)
        res, exits = _run_script(conn, apply=True)
        db = self._reopen()
        row = db.execute(
            "SELECT approved_basis FROM financial_field_exception "
            "WHERE stock_code='A000' AND year=2023 AND quarter=4 AND report_type='CFS' AND field='net_income'"
        ).fetchone()
        db.close()
        self.assertIsNotNone(row, "A000 행이 DB에 없음")
        self.assertIn("D-1 조건부 승인", row[0],
                      f"approved_basis가 D-1로 갱신되지 않음: {row[0]}")
        # reconcile 오류 없어야 함
        self.assertIsNotNone(res)
        self.assertEqual(res.get("reconcile_errors", []), [])

    def test_reason_code_scope_restriction(self):
        """revoke 범위가 _REASON_CODES + D1_BASIS_MARKER 모두를 만족하는 행만 대상인지.
        다른 approved_basis를 가진 행은 revoke에서 제외돼야 함."""
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        db_path = tmp.name
        try:
            other_exc = (
                "A099", 2023, 4, "CFS", "net_income",
                "FNGUIDE_ONLY_DIFF",  # 같은 reason_code
                "ev", 100.0, 200.0, None, "why",
                "OTHER_BASIS_SCRIPT",  # 다른 approved_basis
                "other_run", "2026-10-09T00:00:00"
            )
            verif = [_verif_row("A099", field="net_income", db=100, fg=300, nv=None)]
            conn = _make_db(rows_verif=verif, rows_exc=[other_exc], path=db_path)
            _run_script(conn, apply=True)
            db = sqlite3.connect(db_path)
            remaining = db.execute(
                "SELECT stock_code FROM financial_field_exception WHERE approved_basis='OTHER_BASIS_SCRIPT'"
            ).fetchall()
            db.close()
            self.assertEqual(len(remaining), 1)
        finally:
            Path(db_path).unlink(missing_ok=True)


class TestReconcileErrors(unittest.TestCase):
    """apply 후 일관성 오류 발생 시 sys.exit(1) 확인."""

    def test_revoke_residual_triggers_exit(self):
        """DELETE가 실패(mock)해 revoke 잔존 시 sys.exit이 호출되는지.
        sqlite3.Connection은 monkey-patch 불가 → 래퍼 클래스 사용.
        """
        import tempfile
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        db_path = tmp.name
        try:
            t = TestApplyRevoke()
            t._db_path = db_path
            base_conn = t._setup_revoke_scenario()
            base_conn.close()  # 파일에 저장 후 닫기

            # DELETE를 no-op으로 만드는 래퍼
            class NoDeleteConn:
                def __init__(self, c):
                    self._c = c
                def execute(self, sql, params=None):
                    if sql.strip().startswith("DELETE"):
                        return MagicMock()
                    return self._c.execute(sql, params) if params is not None else self._c.execute(sql)
                def executemany(self, sql, params):
                    if sql.strip().startswith("DELETE"):
                        return MagicMock()
                    return self._c.executemany(sql, params)
                def commit(self): self._c.commit()
                def close(self): self._c.close()
                def __getattr__(self, name): return getattr(self._c, name)

            real_conn = sqlite3.connect(db_path)
            real_conn.row_factory = sqlite3.Row
            wrapped = NoDeleteConn(real_conn)

            from scripts.review import register_explained_exceptions_20261009 as mod
            _, exits = _run_script(wrapped, apply=True)
            self.assertTrue(any("FATAL" in e or "일관성" in e for e in exits),
                            f"sys.exit not called with FATAL; got: {exits}")
        finally:
            Path(db_path).unlink(missing_ok=True)


class TestBuildVerificationFailure(unittest.TestCase):
    """build_field_verification 실패 시 sys.exit(1) 호출 확인."""

    def test_build_failure_causes_exit(self):
        verif = [_verif_row("A000", field="net_income", db=100, fg=300)]
        cause = [_cause_row("A000", field="net_income", db=100, fg=300, verdict="C")]
        conn = _make_db(rows_verif=verif, rows_cause=cause)
        _, exits = _run_script(conn, apply=True, mock_build_rc=1)
        self.assertTrue(any("FATAL" in e or "build_field_verification" in e for e in exits),
                        f"expected sys.exit on build failure; got: {exits}")


class TestAdvisoryLockBlock(unittest.TestCase):
    """PostgreSQL advisory lock 차단 시 sys.exit 확인."""

    def test_pg_advisory_lock_blocks_concurrent(self):
        from scripts.review import register_explained_exceptions_20261009 as mod

        class FakePGConn:
            """pg_try_advisory_xact_lock만 모방하는 최소 가짜 연결."""
            def execute(self, sql, params=None):
                if "pg_try_advisory_xact_lock" in sql:
                    m = MagicMock()
                    m.fetchone.return_value = [False]  # lock 실패
                    return m
                if "pg_backend_pid" in sql:
                    m = MagicMock()
                    m.fetchone.return_value = [12345]
                    return m
                return MagicMock()
            def close(self): pass

        exits = []
        with patch.object(mod, "approval_ref_is_currently_approved", return_value=True), \
             patch.object(mod, "connect_primary_db", return_value=FakePGConn()), \
             patch("sys.argv", ["prog", "--apply", "--approval-ref", "pytest-fixture-ref"]), \
             patch("sys.exit", side_effect=lambda m="": exits.append(str(m)) or (_ for _ in ()).throw(SystemExit(m))):
            try:
                mod.main()
            except SystemExit:
                pass

        self.assertTrue(any("BLOCKED" in e for e in exits),
                        f"expected BLOCKED exit; got: {exits}")


class TestMismatchFiltering(unittest.TestCase):
    """mismatch 비교에 비reason_code 항목이 포함되지 않는지."""

    def test_no_spurious_mismatch_from_skip_counters(self):
        """'사람 판정으로(...)' 등이 mismatch에 나타나지 않아야 함."""
        # nv ≈ fg (200만원 이내) → '사람 판정으로' 카운터 증가
        verif = [_verif_row("A000", field="net_income", db=100, fg=300, nv=301)]  # |nv-fg|=1 ≤ 200만
        cause = [_cause_row("A000", field="net_income", db=100, fg=300, nv=301, verdict="C")]
        conn = _make_db(rows_verif=verif, rows_cause=cause)
        res, _ = _run_script(conn, apply=False)
        self.assertIsNotNone(res)
        # register=0이므로 apply 없이는 mismatch 없음
        # 중요: stats에 '사람 판정으로' 항목이 있어도 mismatch에 노출 안 됨
        self.assertNotIn("사람 판정으로(C 중 네이버=FnGuide)", (res.get("mismatch") or {}))


class TestExistingQueryErrorHandling(unittest.TestCase):
    """기존 예외 조회 오류 처리 — 테이블 미존재는 허용, 다른 오류는 FATAL."""

    def test_table_not_exist_treated_as_zero(self):
        """financial_field_exception 테이블이 없으면 기존 0건으로 처리(FATAL 없음)."""
        verif = [_verif_row("A000", field="net_income", db=100, fg=300)]
        cause = [_cause_row("A000", field="net_income", db=100, fg=300, verdict="C")]
        # 테이블 없이 생성 — financial_field_exception 미포함
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("""CREATE TABLE financial_field_verification (
            stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
            status TEXT, db_value REAL, fnguide_value REAL, naver_value REAL)""")
        conn.execute("""CREATE TABLE financial_field_cause_review (
            stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
            db_value REAL, fnguide_value REAL, naver_value REAL,
            verdict TEXT, evidence TEXT, run_id TEXT, created_at TEXT)""")
        conn.execute("""CREATE TABLE data_fix_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fixed_at TEXT, table_name TEXT, scope TEXT, row_count INT,
            fix_rule TEXT, old_value_summary TEXT, new_value_summary TEXT,
            source TEXT, run_id TEXT)""")
        conn.executemany("INSERT INTO financial_field_verification VALUES (?,?,?,?,?,?,?,?,?)", verif)
        conn.executemany("INSERT INTO financial_field_cause_review VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", cause)
        conn.commit()
        res, exits = _run_script(conn, apply=False)
        # FATAL 없이 정상 dry-run이어야 함
        self.assertFalse(any("FATAL" in e for e in exits),
                         f"unexpected FATAL on missing table: {exits}")
        self.assertIsNotNone(res)
        self.assertEqual(res["diff"]["revoke"], 0)

    def test_non_table_error_causes_fatal(self):
        """SQL 오류(테이블 미존재 아님)는 FATAL로 종료해야 함."""
        from scripts.review import register_explained_exceptions_20261009 as mod

        class BadExcQueryConn:
            """financial_field_exception 조회 시 컬럼 오류를 유발하는 가짜 연결."""
            def execute(self, sql, params=None):
                if "financial_field_exception" in sql and "CREATE" not in sql and "INSERT" not in sql:
                    raise Exception("column ambiguously defined")  # 테이블 존재, 쿼리 오류
                m = MagicMock()
                m.fetchall.return_value = []
                m.fetchone.return_value = [0]
                return m

            def executemany(self, *a, **k): return MagicMock()
            def commit(self): pass
            def close(self): pass
            def __getattr__(self, name): return MagicMock()

        exits = []
        with patch.object(mod, "connect_primary_db", return_value=BadExcQueryConn()), \
             patch("sys.argv", ["prog"]), \
             patch("sys.exit", side_effect=lambda m="": exits.append(str(m)) or (_ for _ in ()).throw(SystemExit(m))):
            try:
                mod.main()
            except SystemExit:
                pass

        self.assertTrue(any("FATAL" in e for e in exits),
                        f"expected FATAL on query error; got: {exits}")

    def test_other_table_nosuch_causes_fatal(self):
        """'no such table: other_table' (financial_field_exception 아님) → FATAL."""
        from scripts.review import register_explained_exceptions_20261009 as mod

        class WrongTableConn:
            def execute(self, sql, params=None):
                if "financial_field_exception" in sql and "CREATE" not in sql and "INSERT" not in sql:
                    raise Exception("no such table: financial_field_cause_review")  # 다른 테이블명
                m = MagicMock()
                m.fetchall.return_value = []
                m.fetchone.return_value = [0]
                return m

            def executemany(self, *a, **k): return MagicMock()
            def commit(self): pass
            def close(self): pass
            def __getattr__(self, name): return MagicMock()

        exits = []
        with patch.object(mod, "connect_primary_db", return_value=WrongTableConn()), \
             patch("sys.argv", ["prog"]), \
             patch("sys.exit", side_effect=lambda m="": exits.append(str(m)) or (_ for _ in ()).throw(SystemExit(m))):
            try:
                mod.main()
            except SystemExit:
                pass

        self.assertTrue(any("FATAL" in e for e in exits),
                        f"expected FATAL when different table is missing; got: {exits}")

    def test_pg_non_42p01_causes_fatal(self):
        """PostgreSQL SQLSTATE가 42P01 아닌 오류(예: 42703 undefined_column) → FATAL."""
        from scripts.review import register_explained_exceptions_20261009 as mod

        class PgColumnErrorConn:
            """pg_backend_pid()는 성공, 예외 조회는 42703 오류."""
            def execute(self, sql, params=None):
                if "pg_backend_pid" in sql:
                    m = MagicMock(); m.fetchone.return_value = [1]; return m
                if "financial_field_exception" in sql and "CREATE" not in sql and "INSERT" not in sql:
                    err = Exception("column \"reason_code\" does not exist")
                    err.pgcode = "42703"  # undefined_column, NOT undefined_table
                    raise err
                m = MagicMock()
                m.fetchall.return_value = []
                m.fetchone.return_value = [0]
                return m

            def executemany(self, *a, **k): return MagicMock()
            def commit(self): pass
            def close(self): pass
            def __getattr__(self, name): return MagicMock()

        exits = []
        with patch.object(mod, "connect_primary_db", return_value=PgColumnErrorConn()), \
             patch("sys.argv", ["prog"]), \
             patch("sys.exit", side_effect=lambda m="": exits.append(str(m)) or (_ for _ in ()).throw(SystemExit(m))):
            try:
                mod.main()
            except SystemExit:
                pass

        self.assertTrue(any("FATAL" in e for e in exits),
                        f"expected FATAL for pg 42703; got: {exits}")

    def test_pg_42p01_treated_as_zero(self):
        """PostgreSQL SQLSTATE 42P01 (undefined_table) → 기존 0건으로 처리."""
        from scripts.review import register_explained_exceptions_20261009 as mod

        class Pg42P01Conn:
            def execute(self, sql, params=None):
                if "pg_backend_pid" in sql:
                    m = MagicMock(); m.fetchone.return_value = [1]; return m
                if "pg_try_advisory_xact_lock" in sql:
                    m = MagicMock(); m.fetchone.return_value = [True]; return m
                if "financial_field_exception" in sql and "CREATE" not in sql and "INSERT" not in sql:
                    err = Exception("relation \"financial_field_exception\" does not exist")
                    err.pgcode = "42P01"
                    raise err
                m = MagicMock()
                m.fetchall.return_value = []
                m.fetchone.return_value = [0]
                return m

            def executemany(self, *a, **k): return MagicMock()
            def commit(self): pass
            def close(self): pass
            def __getattr__(self, name): return MagicMock()

        exits = []
        with patch.object(mod, "connect_primary_db", return_value=Pg42P01Conn()), \
             patch("sys.argv", ["prog"]), \
             patch("sys.exit", side_effect=lambda m="": exits.append(str(m)) or (_ for _ in ()).throw(SystemExit(m))), \
             patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")):
            try:
                mod.main()
            except SystemExit:
                pass

        self.assertFalse(any("FATAL" in e for e in exits),
                         f"unexpected FATAL for pg 42P01; got: {exits}")


class TestTieBreaking(unittest.TestCase):
    """동일 키·동일 created_at 복수 판정 행: 최신 1건만 선택되는지."""

    def test_duplicate_timestamp_returns_one_row(self):
        """같은 키에 created_at이 동일한 2개 판정 행이 있어도 reg는 1건이어야 함."""
        same_ts = "2026-10-15T12:00:00"
        cause = [
            # run_id DESC 기준: run_b가 선택돼야 함 (b > a)
            ("A000", 2023, 4, "CFS", "net_income", 100.0, 300.0, None, "C", "ev", "run_a", same_ts),
            ("A000", 2023, 4, "CFS", "net_income", 100.0, 300.0, None, "C", "ev", "run_b", same_ts),
        ]
        verif = [_verif_row("A000", field="net_income", db=100, fg=300)]
        conn = _make_db(rows_verif=verif, rows_cause=cause)
        res, exits = _run_script(conn, apply=False)
        self.assertFalse(any("FATAL" in e for e in exits))
        self.assertIsNotNone(res)
        # 중복 반환되면 register > 1이 될 수 있음; 정확히 1이어야 함
        self.assertEqual(res["register"], 1,
                         f"expected 1 candidate for tied timestamps, got {res['register']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
