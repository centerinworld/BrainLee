import gzip
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ETF_check"))

from full_pdf_collector import (  # noqa: E402
    MATURITY_REGISTRY_PATH,
    response_quality_issue,
)


def _load_0117l0_rows():
    with gzip.open(ROOT / "ETF_check/raw_pdf/20261204/0117L0.json.gz", "rt", encoding="utf-8") as handle:
        return json.load(handle)


class ETFMaturityExemptionTest(unittest.TestCase):
    def test_applies_to_real_raw_file_shape(self):
        rows = _load_0117l0_rows()
        with self.assertLogs("etf_full_pdf", level=logging.INFO) as logs:
            issue = response_quality_issue(rows, 18, "0117L0", "20261204")
        self.assertIsNone(issue)
        self.assertTrue(any("maturity component-drop exemption applied" in line for line in logs.output))

    def test_not_registered_ticker(self):
        self.assertIsNotNone(response_quality_issue(_load_0117l0_rows(), 18, "999999", "20261204"))

    def test_after_maturity(self):
        self.assertIsNotNone(response_quality_issue(_load_0117l0_rows(), 18, "0117L0", "20261211"))

    def test_more_than_45_days_before_maturity(self):
        self.assertIsNotNone(response_quality_issue(_load_0117l0_rows(), 18, "0117L0", "20261025"))

    def test_no_cash_line_or_zero_cash(self):
        rows = _load_0117l0_rows()
        rows = [row for row in rows if row["COMPST_ISU_CD"] != "KRD010010001"]
        self.assertIsNotNone(response_quality_issue(rows, 18, "0117L0", "20261204"))
        rows = _load_0117l0_rows()
        rows[-1]["COMPST_AMT"] = "0"
        rows[-1]["VALU_AMT"] = "-"
        self.assertIsNotNone(response_quality_issue(rows, 18, "0117L0", "20261204"))

    def test_broken_registry_fails_closed_with_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{broken", encoding="utf-8")
            with patch("full_pdf_collector.MATURITY_REGISTRY_PATH", path):
                with self.assertLogs("etf_full_pdf", level=logging.WARNING) as logs:
                    issue = response_quality_issue(_load_0117l0_rows(), 18, "0117L0", "20261204")
        self.assertIsNotNone(issue)
        self.assertTrue(any("registry unavailable or malformed" in line for line in logs.output))

    def test_empty_rows(self):
        self.assertIsNotNone(response_quality_issue([], 18, "0117L0", "20261204"))

    def test_existing_behavior_unchanged_without_ticker_and_day(self):
        rows = [{"COMPST_ISU_CD": "005930", "COMPST_RTO": "-"} for _ in range(3)]
        self.assertIsNotNone(response_quality_issue(rows, 34))


if __name__ == "__main__":
    unittest.main()
