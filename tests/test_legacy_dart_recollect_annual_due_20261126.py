import importlib
import sqlite3
from datetime import date


legacy = importlib.import_module("scripts.ops.legacy_dart_recollect")


def test_annual_gap_targets_prior_year_without_optional_disclosures_table(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE financial_data (stock_code TEXT, year INT, quarter INT, is_annual INT)"
    )
    conn.executemany(
        "INSERT INTO financial_data VALUES (?, ?, ?, ?)",
        [("005930", 2026, 1, 0), ("005930", 2026, 2, 0), ("005930", 2026, 3, 0)],
    )
    monkeypatch.setattr(legacy, "date", type("FrozenDate", (date,), {
        "today": classmethod(lambda cls: cls(2026, 11, 26)),
    }))

    assert not legacy.annual_due_or_filed(conn, 2026)
    assert legacy.annual_due_or_filed(conn, 2025)
