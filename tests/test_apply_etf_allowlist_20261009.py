"""ETF 22종목 allowlist 적용 스크립트 테스트."""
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

import scripts.review.apply_etf_allowlist_20261009 as mod


# ── fixtures ─────────────────────────────────────────────────────────────────

ALLOWLIST_22 = [f"A{i:05d}" for i in range(1, 23)]  # 22 fake codes
EXCLUDED_CODE = "289480"

FAKE_CHANGEPOINTS = {code: {"name": f"ETF {code}"} for code in ALLOWLIST_22}
FAKE_CHANGEPOINTS[EXCLUDED_CODE] = {"name": "TIGER 200커버드콜"}  # 총 23개


def _make_kis_raw(close=1000, open_=1000, high=1010, low=990, volume=100000):
    return {"close": close, "open": open_, "high": high, "low": low, "volume": volume}


def _make_db(path: str, price_rows=()) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE price_history (
        stock_code TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
        PRIMARY KEY (stock_code, date))""")
    conn.execute("""CREATE TABLE price_history_fix_backup (
        run_id TEXT, stock_code TEXT, date TEXT,
        old_open REAL, old_high REAL, old_low REAL, old_close REAL, old_volume REAL,
        new_open REAL, new_high REAL, new_low REAL, new_close REAL, new_volume REAL,
        reason TEXT, fixed_at TEXT)""")
    conn.execute("""CREATE TABLE data_fix_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fixed_at TEXT, table_name TEXT, scope TEXT, row_count INT,
        fix_rule TEXT, old_value_summary TEXT, new_value_summary TEXT,
        source TEXT, run_id TEXT)""")
    if price_rows:
        conn.executemany(
            "INSERT INTO price_history VALUES (?,?,?,?,?,?,?)", price_rows)
    conn.commit()
    return conn


def _fake_mismatch_df(codes_dates: list[tuple[str, str]], ratio: float = 0.6):
    """ratio = pg_close / kis_close."""
    import pandas as pd
    rows = []
    for code, date in codes_dates:
        kis_close = 1000.0
        pg_close = round(kis_close * ratio, 2)
        rows.append({
            "code": code, "date": date,
            "open": pg_close, "high": pg_close + 5, "low": pg_close - 5,
            "close": pg_close, "volume": 100000,
            "off_close": None, "off_vol": None,
            "mc_close": None, "mc_vol": None,
            "kis_close": kis_close,
            "ref": "KIS", "ref_src": "KIS만",
            "ratio": ratio, "kind": "etf_adj",
        })
    return pd.DataFrame(rows)


class TestLoadAllowlist(unittest.TestCase):
    def test_excludes_289480_and_returns_22(self):
        with patch.object(mod, "CHANGEPOINTS", Path("/fake")), \
             patch("builtins.open", unittest.mock.mock_open(
                 read_data=json.dumps(FAKE_CHANGEPOINTS))):
            codes = mod.load_allowlist()
        self.assertEqual(len(codes), 22)
        self.assertNotIn(EXCLUDED_CODE, codes)

    def test_fails_if_not_22(self):
        small = {k: v for k, v in list(FAKE_CHANGEPOINTS.items())[:10]}
        with patch.object(mod, "CHANGEPOINTS", Path("/fake")), \
             patch("builtins.open", unittest.mock.mock_open(
                 read_data=json.dumps(small))), \
             self.assertRaises(AssertionError):
            mod.load_allowlist()


class TestDryRunNoWrite(unittest.TestCase):
    """dry-run은 DB를 쓰지 않아야 한다."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db_path = self._tmp.name
        self._code = ALLOWLIST_22[0]

    def tearDown(self):
        Path(self._db_path).unlink(missing_ok=True)

    def _run_dry(self, candidates_df, kis_raw):
        import pandas as pd
        conn = _make_db(self._db_path, [
            (self._code, "2023-01-03", 600, 610, 590, 600, 50000),
        ])

        with patch.object(mod, "load_allowlist", return_value=[self._code]), \
             patch.object(mod, "CHANGEPOINTS", Path("/fake")), \
             patch("pandas.read_csv", return_value=candidates_df), \
             patch.object(mod, "KRAW", Path("/fake_kraw")), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("pathlib.Path.read_text", return_value=json.dumps(
                 {"2023-01-03": kis_raw})), \
             patch("scripts.review.apply_etf_allowlist_20261009.connect_primary_db",
                   return_value=conn), \
             patch("sys.argv", ["prog"]):
            mod.main()

        db = sqlite3.connect(self._db_path)
        row = db.execute(
            "SELECT close FROM price_history WHERE stock_code=? AND date=?",
            (self._code, "2023-01-03")).fetchone()
        db.close()
        return row[0] if row else None

    def test_dryrun_does_not_change_price(self):
        import pandas as pd
        cands = _fake_mismatch_df([(self._code, "2023-01-03")], ratio=0.6)
        kis_raw = _make_kis_raw(close=1000, open_=1000, high=1010, low=990)
        close_after = self._run_dry(cands, kis_raw)
        # dry-run이므로 600으로 유지
        self.assertAlmostEqual(close_after, 600.0)

    def test_dryrun_no_backup_row(self):
        import pandas as pd
        cands = _fake_mismatch_df([(self._code, "2023-01-03")], ratio=0.6)
        kis_raw = _make_kis_raw(close=1000, open_=1000, high=1010, low=990)
        self._run_dry(cands, kis_raw)
        db = sqlite3.connect(self._db_path)
        cnt = db.execute("SELECT COUNT(*) FROM price_history_fix_backup").fetchone()[0]
        db.close()
        self.assertEqual(cnt, 0)


class TestApplyUpdatesPrice(unittest.TestCase):
    """--apply 시 가격이 KIS 원주가로 교체되어야 한다."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db_path = self._tmp.name
        self._code = ALLOWLIST_22[0]

    def tearDown(self):
        Path(self._db_path).unlink(missing_ok=True)

    def _run_apply(self, cands, kis_day):
        conn = _make_db(self._db_path, [
            (self._code, "2023-01-03", 600, 610, 590, 600, 50000),
        ])
        with patch.object(mod, "load_allowlist", return_value=[self._code]), \
             patch("pandas.read_csv", return_value=cands), \
             patch.object(mod, "KRAW", Path("/fake_kraw")), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("pathlib.Path.read_text", return_value=json.dumps(
                 {"2023-01-03": kis_day})), \
             patch("scripts.review.apply_etf_allowlist_20261009.connect_primary_db",
                   return_value=conn), \
             patch("sys.argv", ["prog", "--apply"]):
            mod.main()

    def test_apply_updates_close_to_kis(self):
        import pandas as pd
        cands = _fake_mismatch_df([(self._code, "2023-01-03")], ratio=0.6)
        kis_day = _make_kis_raw(close=1000, open_=1000, high=1010, low=990)
        self._run_apply(cands, kis_day)
        db = sqlite3.connect(self._db_path)
        row = db.execute(
            "SELECT close FROM price_history WHERE stock_code=? AND date=?",
            (self._code, "2023-01-03")).fetchone()
        db.close()
        self.assertAlmostEqual(row[0], 1000.0)

    def test_apply_creates_backup(self):
        import pandas as pd
        cands = _fake_mismatch_df([(self._code, "2023-01-03")], ratio=0.6)
        kis_day = _make_kis_raw(close=1000, open_=1000, high=1010, low=990)
        self._run_apply(cands, kis_day)
        db = sqlite3.connect(self._db_path)
        cnt = db.execute("SELECT COUNT(*) FROM price_history_fix_backup").fetchone()[0]
        old_close = db.execute(
            "SELECT old_close FROM price_history_fix_backup LIMIT 1").fetchone()[0]
        db.close()
        self.assertEqual(cnt, 1)
        self.assertAlmostEqual(old_close, 600.0)

    def test_apply_logs_data_fix_log(self):
        import pandas as pd
        cands = _fake_mismatch_df([(self._code, "2023-01-03")], ratio=0.6)
        kis_day = _make_kis_raw(close=1000, open_=1000, high=1010, low=990)
        self._run_apply(cands, kis_day)
        db = sqlite3.connect(self._db_path)
        cnt = db.execute("SELECT COUNT(*) FROM data_fix_log").fetchone()[0]
        db.close()
        self.assertGreater(cnt, 0)


class TestGates(unittest.TestCase):
    """게이트: KIS 소수점·방향 오류·OHLC 실패 → 보류."""

    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self._db_path = self._tmp.name
        self._code = ALLOWLIST_22[0]

    def tearDown(self):
        Path(self._db_path).unlink(missing_ok=True)

    def _run(self, kis_day, cands=None):
        import pandas as pd
        if cands is None:
            cands = _fake_mismatch_df([(self._code, "2023-01-03")], ratio=0.6)
        conn = _make_db(self._db_path, [
            (self._code, "2023-01-03", 600, 610, 590, 600, 50000),
        ])
        with patch.object(mod, "load_allowlist", return_value=[self._code]), \
             patch("pandas.read_csv", return_value=cands), \
             patch.object(mod, "KRAW", Path("/fake_kraw")), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("pathlib.Path.read_text", return_value=json.dumps(
                 {"2023-01-03": kis_day})), \
             patch("scripts.review.apply_etf_allowlist_20261009.connect_primary_db",
                   return_value=conn), \
             patch("sys.argv", ["prog", "--apply"]):
            mod.main()
        db = sqlite3.connect(self._db_path)
        row = db.execute(
            "SELECT close FROM price_history WHERE stock_code=? AND date=?",
            (self._code, "2023-01-03")).fetchone()
        db.close()
        return row[0] if row else None

    def test_kis_fractional_held(self):
        """KIS 소수점 → 적용 안 됨."""
        kis_day = _make_kis_raw(close=999.5, open_=999.5, high=1010, low=990)
        close_after = self._run(kis_day)
        self.assertAlmostEqual(close_after, 600.0)  # 변화 없음

    def test_ratio_direction_wrong_held(self):
        """PG > KIS (비율 >= 1.0) → 적용 안 됨."""
        # 현재 DB close=600, KIS=500 → ratio=1.2 > 1.0
        import pandas as pd
        cands = _fake_mismatch_df([(self._code, "2023-01-03")], ratio=1.2)
        conn = _make_db(self._db_path, [
            (self._code, "2023-01-03", 600, 610, 590, 600, 50000),
        ])
        with patch.object(mod, "load_allowlist", return_value=[self._code]), \
             patch("pandas.read_csv", return_value=cands), \
             patch.object(mod, "KRAW", Path("/fake_kraw")), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("pathlib.Path.read_text", return_value=json.dumps(
                 {"2023-01-03": _make_kis_raw(close=500)})), \
             patch("scripts.review.apply_etf_allowlist_20261009.connect_primary_db",
                   return_value=conn), \
             patch("sys.argv", ["prog", "--apply"]):
            mod.main()
        db = sqlite3.connect(self._db_path)
        row = db.execute(
            "SELECT close FROM price_history WHERE stock_code=? AND date=?",
            (self._code, "2023-01-03")).fetchone()
        db.close()
        self.assertAlmostEqual(row[0], 600.0)  # 변화 없음

    def test_ohlc_invalid_held(self):
        """OHLC 정합 실패 (low > close) → 적용 안 됨."""
        kis_day = _make_kis_raw(close=1000, open_=1000, high=1010, low=1100)  # low > close
        close_after = self._run(kis_day)
        self.assertAlmostEqual(close_after, 600.0)

    def test_below_075_is_applied(self):
        """ratio < 0.75도 적용돼야 함 (allowlist 목적)."""
        kis_day = _make_kis_raw(close=1000, open_=1000, high=1010, low=990)
        close_after = self._run(kis_day)
        self.assertAlmostEqual(close_after, 1000.0)  # 적용됨


if __name__ == "__main__":
    unittest.main()
