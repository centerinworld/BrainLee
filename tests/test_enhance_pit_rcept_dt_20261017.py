"""P0-6 PIT rcept_dt 강화 스크립트 테스트."""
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

import scripts.review.enhance_pit_rcept_dt_20261017 as mod


# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

def _make_db(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE financial_facts_pit_legacy_20261030 (
        stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
        value_kind TEXT, value REAL, source_report TEXT,
        available_at TEXT, available_basis TEXT, recorded_at TEXT, run_id TEXT,
        PRIMARY KEY (stock_code, year, quarter, report_type, field, value_kind))""")
    conn.execute("""CREATE TABLE dart_disclosures (
        stock_code TEXT, rcept_no TEXT, rcept_dt TEXT,
        report_nm TEXT, flr_nm TEXT, corp_name TEXT, dart_url TEXT, fetched_at TEXT,
        PRIMARY KEY (stock_code, rcept_no))""")
    conn.execute("""CREATE TABLE data_fix_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fixed_at TEXT, table_name TEXT, scope TEXT, row_count INT,
        fix_rule TEXT, old_value_summary TEXT, new_value_summary TEXT,
        source TEXT, run_id TEXT)""")
    conn.commit()
    return conn


def _add_pit(conn, code="000001", year=2023, quarter=1, field="revenue",
             avail="2023-08-01", basis="법정기한 추정"):
    conn.execute(
        "INSERT INTO financial_facts_pit_legacy_20261030 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (code, year, quarter, "1분기보고서", field, "as_reported",
         1000.0, f"{year} 1분기보고서 당기", avail, basis, "2026-10-17", "run_test"))
    conn.commit()


def _add_disclosure(conn, code="000001", rcept_dt="2023-05-16",
                    report_nm="분기보고서 (2023.03)"):
    conn.execute(
        "INSERT INTO dart_disclosures VALUES (?,?,?,?,?,?,?,?)",
        (code, f"rno_{rcept_dt}", rcept_dt, report_nm, "", code, "", "2026-10-17"))
    conn.commit()


def _run(db_path, apply=False):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    with patch("scripts.review.enhance_pit_rcept_dt_20261017.connect_primary_db",
               return_value=conn), \
         patch("sys.argv", ["prog"] + (["--apply"] if apply else [])):
        mod.main()
    # main()이 conn을 닫을 수 있으므로 새 연결로 검증
    fresh = sqlite3.connect(db_path)
    fresh.row_factory = sqlite3.Row
    return fresh


class TestDryRunNoWrite(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_dryrun_does_not_change_available_at(self):
        conn = _make_db(self._db)
        _add_pit(conn, avail="2023-08-01", basis="법정기한 추정")
        _add_disclosure(conn, rcept_dt="20230516")
        conn.close()

        conn = _run(self._db, apply=False)
        row = conn.execute("SELECT available_at, available_basis FROM financial_facts_pit_legacy_20261030").fetchone()
        # dry-run이므로 변경 없어야 함
        self.assertEqual(row["available_at"], "2023-08-01")
        self.assertEqual(row["available_basis"], "법정기한 추정")

    def test_dryrun_no_data_fix_log(self):
        conn = _make_db(self._db)
        _add_pit(conn)
        _add_disclosure(conn)
        conn.close()

        conn = _run(self._db, apply=False)
        cnt = conn.execute("SELECT COUNT(*) FROM data_fix_log").fetchone()[0]
        self.assertEqual(cnt, 0)


class TestApplyUpdatesAvailableAt(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_apply_changes_available_at_to_rcept_dt(self):
        conn = _make_db(self._db)
        _add_pit(conn, year=2023, quarter=1, avail="2023-08-15", basis="법정기한 추정")
        _add_disclosure(conn, code="000001", rcept_dt="2023-05-16", report_nm="분기보고서 (2023.03)")
        conn.close()

        conn = _run(self._db, apply=True)
        row = conn.execute("SELECT available_at, available_basis FROM financial_facts_pit_legacy_20261030").fetchone()
        self.assertEqual(row["available_at"], "2023-05-16")
        self.assertEqual(row["available_basis"], "실제접수일")

    def test_apply_adds_rcept_dt_column(self):
        conn = _make_db(self._db)
        _add_pit(conn)
        _add_disclosure(conn)
        conn.close()

        conn = _run(self._db, apply=True)
        # rcept_dt 컬럼 존재 확인
        info = conn.execute("PRAGMA table_info(financial_facts_pit_legacy_20261030)").fetchall()
        cols = [r[1] for r in info]
        self.assertIn("rcept_dt", cols)

    def test_apply_logs_data_fix_log(self):
        conn = _make_db(self._db)
        _add_pit(conn)
        _add_disclosure(conn)
        conn.close()

        conn = _run(self._db, apply=True)
        cnt = conn.execute("SELECT COUNT(*) FROM data_fix_log").fetchone()[0]
        self.assertGreater(cnt, 0)

    def test_already_실제접수일_not_updated_again(self):
        """이미 실제접수일인 행은 재갱신 대상이 아님."""
        conn = _make_db(self._db)
        _add_pit(conn, avail="2023-05-16", basis="실제접수일")
        _add_disclosure(conn, rcept_dt="2023-05-16", report_nm="분기보고서 (2023.03)")
        conn.close()

        conn = _run(self._db, apply=True)
        cnt = conn.execute("SELECT COUNT(*) FROM data_fix_log").fetchone()[0]
        self.assertEqual(cnt, 0)

    def test_date_like_available_at_is_idempotent(self):
        """PostgreSQL DATE 반환값처럼 보이는 날짜도 재실행 후보가 아니다."""
        conn = _make_db(self._db)
        _add_pit(conn, avail="2023-05-16", basis="실제접수일")
        _add_disclosure(conn, rcept_dt="2023-05-16")
        conn.close()

        conn = _run(self._db, apply=False)
        self.assertEqual(conn.execute("SELECT available_at FROM financial_facts_pit_legacy_20261030").fetchone()[0], "2023-05-16")


class TestNoDisclosureMatch(unittest.TestCase):
    """dart_disclosures에 매칭 없으면 available_at 변경하지 않는다."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_no_match_no_change(self):
        conn = _make_db(self._db)
        _add_pit(conn, avail="2023-08-15", basis="법정기한 추정")
        # dart_disclosures 비어있음
        conn.close()

        conn = _run(self._db, apply=True)
        row = conn.execute("SELECT available_at, available_basis FROM financial_facts_pit_legacy_20261030").fetchone()
        self.assertEqual(row["available_at"], "2023-08-15")
        self.assertEqual(row["available_basis"], "법정기한 추정")


class TestAnnualReportWindow(unittest.TestCase):
    """사업보고서(q=0)는 해당연도+1 상반기에서 rcept_dt 탐색."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_annual_report_matches_next_year_filing(self):
        conn = _make_db(self._db)
        # year=2022, quarter=0 → rcept_dt는 2023년 3월에 접수
        conn.execute(
            "INSERT INTO financial_facts_pit_legacy_20261030 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("000001", 2022, 0, "사업보고서", "revenue", "as_reported",
             1000.0, "2022 사업보고서 당기", "2023-03-31", "법정기한 추정", "2026-10-17", "run_t"))
        _add_disclosure(conn, code="000001", rcept_dt="2023-03-16", report_nm="사업보고서")
        conn.commit()
        conn.close()

        conn = _run(self._db, apply=True)
        row = conn.execute("SELECT available_at FROM financial_facts_pit_legacy_20261030").fetchone()
        self.assertEqual(row["available_at"], "2023-03-16")


class TestRceptWindowHelper(unittest.TestCase):
    """_rcept_window 반환값 검증."""

    def test_q1_window(self):
        start, end = mod._rcept_window(2023, 1)
        self.assertTrue(start.startswith("2023"))
        self.assertTrue(end.startswith("2023"))

    def test_q0_crosses_year(self):
        start, end = mod._rcept_window(2022, 0)
        self.assertTrue(start.startswith("2022"))
        self.assertTrue(end.startswith("2023"))

    def test_q3_crosses_year(self):
        start, end = mod._rcept_window(2023, 3)
        self.assertTrue(start.startswith("2023"))
        self.assertTrue(end.startswith("2024"))


class TestNormalizeDt(unittest.TestCase):
    """_normalize_dt: YYYYMMDD → YYYY-MM-DD 변환."""

    def test_8char_converted(self):
        self.assertEqual(mod._normalize_dt("20230516"), "2023-05-16")

    def test_10char_unchanged(self):
        self.assertEqual(mod._normalize_dt("2023-05-16"), "2023-05-16")

    def test_8char_with_spaces(self):
        self.assertEqual(mod._normalize_dt(" 20230316 "), "2023-03-16")

    def test_invalid_date_is_rejected(self):
        self.assertIsNone(mod._normalize_dt("20230230"))

    def test_malformed_date_is_rejected(self):
        self.assertIsNone(mod._normalize_dt("2023/05/16"))


class TestLegacyRceptDtFormat(unittest.TestCase):
    """dart_disclosures.rcept_dt가 YYYYMMDD(구형) 형식이어도 매칭돼야 한다."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db = self._tmp.name

    def tearDown(self):
        Path(self._db).unlink(missing_ok=True)

    def test_legacy_8char_matches_and_normalizes(self):
        """rcept_dt='20230516'(8자) 행이 매칭되고 YYYY-MM-DD로 정규화돼야 한다."""
        conn = _make_db(self._db)
        _add_pit(conn, year=2023, quarter=1, avail="2023-08-15", basis="법정기한 추정")
        # 구형 8자 형식 삽입
        conn.execute(
            "INSERT INTO dart_disclosures VALUES (?,?,?,?,?,?,?,?)",
            ("000001", "rno_legacy", "20230516", "분기보고서 (2023.03)", "", "000001", "", "2026-10-17"))
        conn.commit()
        conn.close()

        conn = _run(self._db, apply=True)
        row = conn.execute("SELECT available_at, available_basis FROM financial_facts_pit_legacy_20261030").fetchone()
        self.assertEqual(row["available_at"], "2023-05-16")
        self.assertEqual(row["available_basis"], "실제접수일")

    def test_mixed_formats_picks_earliest(self):
        """YYYYMMDD와 YYYY-MM-DD 혼재 시 가장 빠른(원본) 접수일을 선택한다."""
        conn = _make_db(self._db)
        _add_pit(conn, year=2023, quarter=1, avail="2023-08-15", basis="법정기한 추정")
        # 구형 형식 (더 이른 날짜)
        conn.execute(
            "INSERT INTO dart_disclosures VALUES (?,?,?,?,?,?,?,?)",
            ("000001", "rno_a", "20230516", "분기보고서 (2023.03)", "", "000001", "", "2026-10-17"))
        # 신형 형식 (기재정정, 더 늦은 날짜)
        conn.execute(
            "INSERT INTO dart_disclosures VALUES (?,?,?,?,?,?,?,?)",
            ("000001", "rno_b", "2023-06-01", "분기보고서 (2023.03)(기재정정)", "", "000001", "", "2026-10-17"))
        conn.commit()
        conn.close()

        conn = _run(self._db, apply=True)
        row = conn.execute("SELECT available_at FROM financial_facts_pit_legacy_20261030").fetchone()
        # 가장 빠른 접수일 선택
        self.assertEqual(row["available_at"], "2023-05-16")

    def test_invalid_earliest_candidate_is_skipped(self):
        conn = _make_db(self._db)
        _add_pit(conn, year=2023, quarter=1, avail="2023-08-15", basis="법정기한 추정")
        conn.execute(
            "INSERT INTO dart_disclosures VALUES (?,?,?,?,?,?,?,?)",
            ("000001", "rno_bad", "20230332", "분기보고서 (2023.03)", "", "000001", "", "2026-10-17"))
        conn.execute(
            "INSERT INTO dart_disclosures VALUES (?,?,?,?,?,?,?,?)",
            ("000001", "rno_good", "20230516", "분기보고서 (2023.03)", "", "000001", "", "2026-10-17"))
        conn.commit()
        conn.close()

        conn = _run(self._db, apply=True)
        row = conn.execute("SELECT available_at FROM financial_facts_pit_legacy_20261030").fetchone()
        self.assertEqual(row["available_at"], "2023-05-16")


if __name__ == "__main__":
    unittest.main()
