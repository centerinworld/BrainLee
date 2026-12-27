import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import scripts.research.stockeasy_logic_match_daily as daily
from scripts.research.stockeasy_logic_match_daily import (
    compare_day,
    migration_dry_run,
    run,
    write_job,
)


TMP_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/codex_tmp")


class StockeasyCalibTests(unittest.TestCase):
    MEASURED_DAYS = (
        "2026-10-29", "2026-11-02", "2026-11-04", "2026-11-09",
        "2026-11-10", "2026-11-13", "2026-11-16",
    )

    def test_pit_rules_improve_each_measured_strategy_without_leaked_holdings(self):
        rows = [compare_day(day) for day in self.MEASURED_DAYS]
        measured = [row for row in rows
                    if all(value["status"] == "measured"
                           for value in row["strategies"].values())]
        for row in rows:
            for value in row["strategies"].values():
                if value["status"] == "site_unavailable":
                    self.assertIsNone(value["metrics"])
                    self.assertTrue(value["excluded_from_match_denominator"])
        if not measured:
            self.skipTest("historical site snapshots are not present in this checkout")
        peak = [row["strategies"]["peak"]["metrics"]["holdings_jaccard"]
                for row in measured]
        momentum = [row["strategies"]["momentum"]["metrics"]["holdings_jaccard"]
                    for row in measured]
        self.assertEqual(peak, [1.0] * len(measured))
        self.assertTrue(all(value > 0.0 for value in momentum))

        # The replay exposes PIT ETF composition provenance, not a static list
        # copied from any measured site portfolio.
        row = compare_day("2026-11-16")["strategies"]["momentum"]
        self.assertIn("pit_etf_universe", row)
        self.assertIn("PIT top-20 sector-ETF", row["rule"])

    def test_failed_site_is_unavailable_not_empty_match(self):
        row = compare_day("2026-11-17")
        for value in row["strategies"].values():
            self.assertEqual(value["status"], "site_unavailable")
            self.assertIsNone(value["metrics"])
            self.assertTrue(value["excluded_from_match_denominator"])

    def test_missing_site_data_is_unavailable(self):
        row = compare_day("2026-10-06")
        self.assertEqual(row["strategies"]["value"]["status"], "site_unavailable")
        self.assertEqual(row["strategies"]["value"]["site_reason"], "site_data_missing")

    def test_measured_mismatches_have_explaining_rules(self):
        with TemporaryDirectory(dir=TMP_ROOT, prefix="stockeasy_contract.") as td:
            root = Path(td)
            site = root / "site" / "2026-11-16"
            site.mkdir(parents=True)
            row = ["123", "Fixture", "", "", "", "", "80", "80", "80", "", "", "", "", "", ""]
            site.joinpath("rs.json").write_text(json.dumps({"body": {"data": {"rs_list": [row]}}}), encoding="utf-8")
            site.joinpath("new_high.json").write_text(json.dumps({"body": {"data": {"high52_list": [["123"]]}}}), encoding="utf-8")
            mirror = root / "mirror"
            mirror.mkdir()
            snapshot = {"strategies": {name: {"site_ok": True, "site": 0, "site_holdings": []} for name in daily.STRATEGIES}}
            snapshot["strategies"]["peak"] = {"site_ok": True, "site": 1, "site_holdings": ["000123"]}
            mirror.joinpath("2026-11-16.json").write_text(json.dumps(snapshot), encoding="utf-8")
            with patch.object(daily, "SITE_ROOT", root / "site"), patch.object(daily, "MIRROR_ROOT", mirror):
                result = compare_day("2026-11-16")
            self.assertEqual(result["strategies"]["peak"]["status"], "measured")
            for strategy, value in result["strategies"].items():
                for mismatch in value["mismatches"]:
                    self.assertTrue(mismatch["rule"], strategy)

    def test_migration_defaults_to_postgres_dry_run(self):
        result = migration_dry_run()
        self.assertFalse(result["applied"])
        self.assertEqual(result["primary_store"], "PostgreSQL")
        self.assertTrue(result["statements"])

    def test_job_triple_is_valid_in_codex_tmp_inbox(self):
        with TemporaryDirectory(dir=TMP_ROOT, prefix="se_calib_test.") as td:
            out = write_job("2099-01-02", Path(td))
            files = sorted(out.rglob("*.job"))
            self.assertEqual([p.parent.name for p in files], ["queue_NAME", "rev", "task"])
            for path in files:
                text = path.read_text(encoding="utf-8")
                self.assertIn("ROUNDS=3", text)
                self.assertIn("ALL accumulated", text)

    def test_run_is_idempotent_and_preserves_prior_dates(self):
        first = {"date": "2026-11-16", "strategies": {}}
        second = {"date": "2026-11-17", "strategies": {}}
        with TemporaryDirectory(dir=TMP_ROOT, prefix="stockeasy_contract.") as td:
            root = Path(td) / "match"
            with patch.object(daily, "compare_day", side_effect=[first, second, second]):
                run(["2026-11-16", "2026-11-17"], root)
                run(["2026-11-17"], root)
            rows = [json.loads(line) for line in (root / "daily.jsonl").read_text().splitlines()]
            self.assertEqual([row["date"] for row in rows], ["2026-11-16", "2026-11-17"])
            self.assertEqual(len(rows), 2)

    def test_invalid_snapshot_fails_closed(self):
        with TemporaryDirectory(dir=TMP_ROOT, prefix="stockeasy_contract.") as td:
            root = Path(td)
            (root / "site" / "2026-11-18").mkdir(parents=True)
            mirror = root / "mirror"
            mirror.mkdir()
            (mirror / "2026-11-18.json").write_text("{not-json", encoding="utf-8")
            with patch.object(daily, "SITE_ROOT", root / "site"), patch.object(daily, "MIRROR_ROOT", mirror):
                row = daily.compare_day("2026-11-18")
            for value in row["strategies"].values():
                self.assertEqual(value["status"], "site_unavailable")
                self.assertEqual(value["site_reason"], "site_snapshot_invalid")
                self.assertTrue(value["excluded_from_match_denominator"])

    def test_public_cli_all_strategies_uses_isolated_output_and_job_root(self):
        with TemporaryDirectory(dir=TMP_ROOT, prefix="stockeasy_contract.") as td:
            root = Path(td)
            site = root / "site" / "2026-11-18"
            site.mkdir(parents=True)
            site.joinpath("rs.json").write_text(json.dumps({"body": {"data": {"rs_list": []}}}), encoding="utf-8")
            site.joinpath("new_high.json").write_text(json.dumps({"body": {"data": {"high52_list": []}}}), encoding="utf-8")
            mirror = root / "mirror"
            mirror.mkdir()
            snapshot = {"strategies": {name: {"site_ok": True, "site": 0, "site_holdings": []} for name in daily.STRATEGIES}}
            mirror.joinpath("2026-11-18.json").write_text(json.dumps(snapshot), encoding="utf-8")
            output = root / "output"
            argv = ["stockeasy_logic_match_daily.py", "--date", "2026-11-18", "--output-root", str(output)]
            with patch.object(daily, "SITE_ROOT", root / "site"), patch.object(daily, "MIRROR_ROOT", mirror), patch.object(sys, "argv", argv):
                daily.main()
            row = json.loads((output / "daily.jsonl").read_text().splitlines()[0])
            self.assertEqual(set(row["strategies"]), set(daily.STRATEGIES))
            self.assertFalse((daily.ROOT / "research_outputs" / "stockeasy_logic_match" / "daily.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
