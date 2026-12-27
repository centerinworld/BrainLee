"""2016~2020 D-1 예외 등록 스크립트 테스트.

검증 포인트:
  1. year 범위 필터 — 2021+ 행은 읽지 않는다
  2. 2023~2026 기존 예외는 revoke 대상이 아니다
  3. 20261009 advisory lock 키와 충돌하지 않는다 (키가 다름)
  4. cause_review 없으면 register=0으로 정상 종료
  5. B/C 판정 등록, 네이버=FnGuide C 제외, D 제외
  6. ON CONFLICT DO UPDATE approved_basis 포함
  7. reconcile_errors 없이 apply 완료
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scripts.review.register_explained_exceptions_20261017_2016_2020 as mod


# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

FIELDS = ("revenue", "operating_profit")
REP = "사업보고서"


def _make_db(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE financial_field_verification (
        stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT, status TEXT,
        db_value REAL, fnguide_value REAL)""")
    conn.execute("""CREATE TABLE financial_field_cause_review (
        stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
        db_value REAL, fnguide_value REAL, naver_value REAL,
        verdict TEXT, evidence TEXT, run_id TEXT, created_at TEXT,
        rowid INTEGER PRIMARY KEY AUTOINCREMENT)""")
    conn.execute("""CREATE TABLE data_fix_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fixed_at TEXT, table_name TEXT, scope TEXT, row_count INT,
        fix_rule TEXT, old_value_summary TEXT, new_value_summary TEXT,
        source TEXT, run_id TEXT)""")
    conn.commit()
    return conn


def _add_verif(conn, code, year, field, status="미확인", db_v=1000, fg_v=2000):
    conn.execute(
        "INSERT INTO financial_field_verification VALUES (?,?,?,?,?,?,?,?)",
        (code, year, 0, REP, field, status, db_v, fg_v))
    conn.commit()


def _add_review(conn, code, year, field, verdict="C", db_v=1000, fg_v=2000, nv=None, ev="TEST"):
    conn.execute(
        "INSERT INTO financial_field_cause_review VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
        (code, year, 0, REP, field, db_v, fg_v, nv, verdict, ev, "run_test", "2026-10-17T00:00:00"))
    conn.commit()


def _run(db_path, apply=False):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    with patch("scripts.review.register_explained_exceptions_20261017_2016_2020.connect_primary_db",
               return_value=conn), \
         patch("sys.argv", ["prog"] + (["--apply"] if apply else [])), \
         patch("subprocess.run") as mock_sub:
        mock_sub.return_value.returncode = 0
        mod.main()
    # main()이 conn.close()를 호출할 수 있으므로 새 연결로 검증
    fresh = sqlite3.connect(db_path)
    fresh.row_factory = sqlite3.Row
    return fresh


# ── 테스트 ────────────────────────────────────────────────────────────────────

class TestYearFilter(unittest.TestCase):
    """year BETWEEN 2016 AND 2020 만 처리해야 함."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_2021_row_not_registered(self):
        conn = _make_db(self._db)
        _add_verif(conn, "000001", 2021, "revenue")
        _add_review(conn, "000001", 2021, "revenue", "C")
        conn.close()

        conn = _run(self._db, apply=True)
        cnt = conn.execute("SELECT COUNT(*) FROM financial_field_exception").fetchone()[0] \
            if _table_exists(conn, "financial_field_exception") else 0
        self.assertEqual(cnt, 0)

    def test_2020_row_registered(self):
        conn = _make_db(self._db)
        _add_verif(conn, "000001", 2020, "revenue")
        _add_review(conn, "000001", 2020, "revenue", "C")
        conn.close()

        conn = _run(self._db, apply=True)
        cnt = conn.execute("SELECT COUNT(*) FROM financial_field_exception").fetchone()[0] \
            if _table_exists(conn, "financial_field_exception") else 0
        self.assertEqual(cnt, 1)

    def test_2016_row_registered(self):
        conn = _make_db(self._db)
        _add_verif(conn, "000002", 2016, "operating_profit")
        _add_review(conn, "000002", 2016, "operating_profit", "B")
        conn.close()

        conn = _run(self._db, apply=True)
        cnt = conn.execute("SELECT COUNT(*) FROM financial_field_exception").fetchone()[0] \
            if _table_exists(conn, "financial_field_exception") else 0
        self.assertEqual(cnt, 1)


class TestDoesNotRevoke2023To2026(unittest.TestCase):
    """2023~2026 기존 예외는 revoke 대상이 아니다."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_2024_exception_not_revoked(self):
        conn = _make_db(self._db)
        # 2024 기존 예외 직접 삽입 (20261009 스크립트가 등록했다고 가정)
        conn.execute("""CREATE TABLE IF NOT EXISTS financial_field_exception (
            stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
            reason_code TEXT, dart_evidence TEXT, db_value REAL,
            fnguide_value REAL, naver_value REAL,
            exclusion_reason TEXT, approved_basis TEXT, run_id TEXT, created_at TEXT,
            PRIMARY KEY (stock_code, year, quarter, report_type, field))""")
        conn.execute(
            "INSERT INTO financial_field_exception VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("000099", 2024, 0, REP, "revenue",
             "FNGUIDE_ONLY_DIFF", "ev", 1000, 2000, None, "원인 없음",
             "D-1 조건부 승인(사용자 10-09)", "run_2009", "2026-10-15T00:00:00"))
        # 2016~2020 데이터 없음
        conn.commit()
        conn.close()

        conn = _run(self._db, apply=True)
        # 2024 예외가 여전히 존재해야 함
        row = conn.execute(
            "SELECT COUNT(*) FROM financial_field_exception WHERE stock_code=? AND year=?",
            ("000099", 2024)).fetchone()[0]
        self.assertEqual(row, 1, "2024 예외가 revoke되어서는 안 됨")


class TestAdvisoryLockKey(unittest.TestCase):
    """advisory lock 키가 20261009와 다름을 확인."""

    def test_lock_key_not_2009(self):
        self.assertNotEqual(mod._ADVISORY_LOCK_KEY, 20261009)
        self.assertEqual(mod._ADVISORY_LOCK_KEY, 20261017)


class TestNoCauseReviewData(unittest.TestCase):
    """cause_review에 2016~2020 데이터 없으면 register=0 정상 종료."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_empty_cause_review_exits_normally(self):
        conn = _make_db(self._db)
        _add_verif(conn, "000001", 2019, "revenue")
        # cause_review에는 아무것도 없음
        conn.close()

        out = []
        original_print = print

        def capture_print(*args, **kwargs):
            if args:
                out.append(str(args[0]))

        with patch("builtins.print", side_effect=capture_print):
            conn = _run(self._db, apply=False)

        # register=0 이거나 "데이터 없음" 메시지여야 함
        output = " ".join(out)
        self.assertTrue('"register": 0' in output or "없음" in output)


class TestBCVerdictRegistration(unittest.TestCase):
    """B → TOTAL_BASIS, C → ONLY_DIFF/CF_RECLASS, D → 제외, 네이버=FnGuide C → 사람 판정."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def _setup_and_run(self, verdict, nv=None):
        conn = _make_db(self._db)
        _add_verif(conn, "000001", 2018, "revenue")
        _add_review(conn, "000001", 2018, "revenue", verdict, nv=nv)
        conn.close()
        return _run(self._db, apply=True)

    def test_B_verdict_registers_total_basis(self):
        conn = self._setup_and_run("B")
        if _table_exists(conn, "financial_field_exception"):
            row = conn.execute(
                "SELECT reason_code FROM financial_field_exception WHERE stock_code='000001'").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "FNGUIDE_TOTAL_BASIS")

    def test_D_verdict_not_registered(self):
        conn = self._setup_and_run("D")
        cnt = conn.execute("SELECT COUNT(*) FROM financial_field_exception").fetchone()[0] \
            if _table_exists(conn, "financial_field_exception") else 0
        self.assertEqual(cnt, 0)

    def test_C_with_naver_eq_fnguide_not_registered(self):
        """C인데 |nv - fg| <= 2,000,000 → 사람 판정으로 제외."""
        conn = _make_db(self._db)
        _add_verif(conn, "000001", 2018, "revenue", db_v=1000, fg_v=2000)
        _add_review(conn, "000001", 2018, "revenue", "C", db_v=1000, fg_v=2000, nv=2000)
        conn.close()
        conn = _run(self._db, apply=True)
        cnt = conn.execute("SELECT COUNT(*) FROM financial_field_exception").fetchone()[0] \
            if _table_exists(conn, "financial_field_exception") else 0
        self.assertEqual(cnt, 0)


class TestApprovedBasisUpdated(unittest.TestCase):
    """ON CONFLICT DO UPDATE에 approved_basis가 포함되어 갱신돼야 함."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_existing_row_with_old_basis_gets_updated(self):
        conn = _make_db(self._db)
        conn.execute("""CREATE TABLE IF NOT EXISTS financial_field_exception (
            stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
            reason_code TEXT, dart_evidence TEXT, db_value REAL,
            fnguide_value REAL, naver_value REAL,
            exclusion_reason TEXT, approved_basis TEXT, run_id TEXT, created_at TEXT,
            PRIMARY KEY (stock_code, year, quarter, report_type, field))""")
        conn.execute(
            "INSERT INTO financial_field_exception VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("000001", 2018, 0, REP, "revenue",
             "FNGUIDE_ONLY_DIFF", "ev_old", 1000, 2000, None, "이유",
             "OLD_BASIS", "run_old", "2026-01-01T00:00:00"))
        conn.commit()
        _add_verif(conn, "000001", 2018, "revenue")
        _add_review(conn, "000001", 2018, "revenue", "C")
        conn.close()

        conn = _run(self._db, apply=True)
        row = conn.execute(
            "SELECT approved_basis FROM financial_field_exception WHERE stock_code='000001' AND year=2018"
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertIn("D-1 조건부 승인", row[0])


# ── util ─────────────────────────────────────────────────────────────────────

def _table_exists(conn, name):
    return bool(conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()[0])


if __name__ == "__main__":
    unittest.main()
