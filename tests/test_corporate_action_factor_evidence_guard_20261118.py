import json
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/review/validate_corporate_action_factor_evidence_20261118.py"


def _row(**extra):
    row = {"stock_code": "000070", "event_type": "stock_split", "effective_date": "2026-01-10",
           "direction": "increase", "ratio": 2.0, "source_id": "dart:202601090001",
           "source_date": "2026-01-09", "source_digest": "sha256:source", "expected_factor": 2.0}
    row.update(extra)
    # The validator's hash is intentionally generated from the same public helper.
    ns = {}
    exec(SCRIPT.read_text(), ns)
    row["evidence_hash"] = ns["evidence_hash"](row)
    return row


class CorporateActionFactorGuardTests(unittest.TestCase):
    def test_valid_single_event_is_accepted(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        out = ns["validate"]({"candidates": [_row()]}, as_of=date(2026, 1, 10), max_age=3650)
        self.assertEqual(out["counts"], {"accepted": 1, "held": 0})


    def test_missing_evidence_is_held(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        row = _row(source_id="", source_digest="")
        out = ns["validate"]({"rows": [row]}, as_of=date(2026, 1, 10), max_age=3650)
        self.assertEqual(out["counts"]["held"], 1)
        self.assertIn("missing_source_id", out["results"][0]["reasons"])


    def test_complete_compound_event_is_accepted_with_valid_legs(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        out = ns["validate"]({"candidates": [_row(event_type="compound", components=[_row()])]}, as_of=date(2026, 1, 10), max_age=3650)
        self.assertEqual(out["counts"], {"accepted": 1, "held": 0})

    def test_incomplete_compound_event_is_held(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        out = ns["validate"]({"candidates": [_row(event_type="compound")]}, as_of=date(2026, 1, 10), max_age=3650)
        self.assertIn("compound_incomplete_components", out["results"][0]["reasons"])

    def test_contradictory_ratios_are_held(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        out = ns["validate"]({"rows": [_row(expected_factor=2.0, observed_factor=5.0)]}, as_of=date(2026, 1, 10), max_age=3650)
        self.assertIn("contradictory_ratios", out["results"][0]["reasons"])

    def test_stale_source_is_held(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        out = ns["validate"]({"rows": [_row(source_date="2020-01-01")]}, as_of=date(2026, 1, 10), max_age=365)
        self.assertIn("stale_source", out["results"][0]["reasons"])

    def test_compound_components_must_be_ordered_and_complete(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        first = _row(effective_date="2026-01-10")
        second = _row(effective_date="2026-01-09")
        parent = _row(event_type="compound", components=[first, second])
        out = ns["validate"]({"candidates": [parent]}, as_of=date(2026, 1, 10), max_age=3650)
        self.assertIn("component_order_conflict", out["results"][0]["reasons"])

    def test_complete_compound_evidence_is_accepted(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        first = _row(effective_date="2026-01-09")
        second = _row(effective_date="2026-01-10")
        parent = _row(event_type="compound", components=[first, second])
        out = ns["validate"]({"candidates": [parent]}, as_of=date(2026, 1, 10), max_age=3650)
        self.assertEqual(out["counts"], {"accepted": 1, "held": 0})


    def test_source_after_effective_date_is_held(self):
        ns = {}
        exec(SCRIPT.read_text(), ns)
        out = ns["validate"]({"rows": [_row(source_date="2026-11-17")]}, as_of=date(2026, 11, 18), max_age=3650)
        self.assertIn("source_after_effective_date", out["results"][0]["reasons"])


    def test_cli_is_idempotent_and_does_not_open_db(self):
        row = _row()
        inp = ROOT / "tests" / "_factor_guard_input.json"
        a = ROOT / "tests" / "_factor_guard_a.json"
        b = ROOT / "tests" / "_factor_guard_b.json"
        try:
            inp.write_text(json.dumps({"candidates": [row]}), encoding="utf-8")
            for out in (a, b):
                subprocess.run([sys.executable, str(SCRIPT), str(inp), "-o", str(out), "--as-of", "2026-01-10"], check=True, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            data = json.loads(a.read_text())
            self.assertEqual(data["db_writes"], data["canonical_writes"])
            self.assertEqual(data["db_writes"], data["price_writes"])
            self.assertEqual(data["db_writes"], 0)
        finally:
            for path in (inp, a, b):
                if path.exists():
                    path.unlink()


if __name__ == "__main__":
    unittest.main()
