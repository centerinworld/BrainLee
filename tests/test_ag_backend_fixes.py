from __future__ import annotations

import sqlite3
import pytest
pytest.importorskip("hs_trade_lab.app.export_rules", reason="missing tracked hs_trade_lab.app.export_rules module")

from hs_trade_lab.app.export_rules import is_export_evidence_mapping
from routes.tenbagger import _credit_history, _credit_raw_ratios


def test_provisional_export_mapping_is_fail_closed():
    assert not is_export_evidence_mapping("export", "provisional")
    assert is_export_evidence_mapping("export", "exact")
    assert not is_export_evidence_mapping("import", "exact")


def test_credit_history_uses_newer_series_without_splicing():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE kiwoom_credit_balance (
          stock_code TEXT, dt TEXT, credit_balance_qty REAL, credit_ratio REAL
        );
        CREATE TABLE margin_balance_daily (
          stock_code TEXT, dt TEXT, credit_balance REAL, credit_ratio REAL
        );
        INSERT INTO kiwoom_credit_balance VALUES ('172670','2026-10-01',450000,0.92);
        INSERT INTO margin_balance_daily VALUES ('172670','2026-11-01',460000,0.94);
        """
    )
    rows = _credit_history(conn, "172670")
    assert len(rows) == 1
    assert rows[0]["source_table"] == "margin_balance_daily"
    assert rows[0]["credit_balance_qty"] == 460000
    conn.close()


def test_credit_history_keeps_legacy_when_newer_margin_row_is_absent():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE kiwoom_credit_balance (stock_code TEXT, dt TEXT, credit_balance_qty REAL, credit_ratio REAL)")
    conn.execute("INSERT INTO kiwoom_credit_balance VALUES ('172670','2026-10-01',450000,0.92)")
    rows = _credit_history(conn, "172670")
    assert rows[0]["source_table"] == "kiwoom_credit_balance"
    conn.close()


def test_credit_ratio_labels_shr_rt_and_exposes_raw_remn_rt():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE kiwoom_credit_balance (
        stock_code TEXT, dt TEXT, credit_balance_qty REAL, credit_ratio REAL, raw_json TEXT
    )""")
    conn.execute(
        "INSERT INTO kiwoom_credit_balance VALUES (?,?,?,?,?)",
        ("172670", "2026-11-28", 502000, 0.92, '{"shr_rt":"0.92","remn_rt":"5.01"}'),
    )
    rows = _credit_history(conn, "172670")
    assert _credit_raw_ratios(rows[0]["raw_json"]) == (5.01, 0.92)
    conn.close()


def test_major_holder_fallback_does_not_mix_text_and_integer_in_coalesce():
    # 2026-11-29: isu_main_shrholdr is TEXT in PostgreSQL; COALESCE(text, 0) raised DatatypeMismatch -> HTTP 500
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "routes" / "insider.py").read_text(encoding="utf-8")
    assert "COALESCE(isu_main_shrholdr, 0)" not in src
    assert "isu_main_shrholdr IN ('10%이상주주', '사실상지배주주')" in src
