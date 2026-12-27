import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "scripts"):
    sys.path.insert(0, str(path))

import data_contract_audit_20260925 as audit


def test_nondec_fiscal_quarter_uses_real_period_end():
    with patch.object(audit.fiscal_period, "period_end", return_value="2026-03") as period_end:
        available = audit.modelled_filing_available("030960", 2026, 3, object())

    period_end.assert_called_once()
    assert available == date(2026, 5, 15)
    assert available < date(2026, 10, 2)


def test_annual_filing_lag_is_ninety_days():
    with patch.object(audit.fiscal_period, "period_end", return_value="2025-06"):
        assert audit.modelled_filing_available("030960", 2025, 4, object()) == date(2025, 9, 28)


class _PitConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=()):
        class Cursor:
            def __init__(self, rows):
                self.rows = rows

            def fetchall(self):
                return self.rows

        return Cursor(self.rows)


def test_actual_receipt_date_precedes_statutory_fallback():
    conn = _PitConn([("030960", 2026, 3, "OFS", "2026-04-28")])
    pit = audit.load_pit_filing_dates(conn)
    with patch.object(audit, "modelled_filing_available", return_value=date(2026, 5, 15)):
        assert audit.filing_available_date("030960", 2026, 3, "OFS", pit, conn) == date(2026, 4, 28)


def test_missing_or_malformed_receipt_uses_fiscal_fallback():
    conn = _PitConn([("030960", 2026, 3, "OFS", "not-a-date")])
    pit = audit.load_pit_filing_dates(conn)
    assert pit == {}
    with patch.object(audit, "modelled_filing_available", return_value=date(2026, 5, 15)):
        assert audit.filing_available_date("030960", 2026, 3, "OFS", pit, conn) == date(2026, 5, 15)
