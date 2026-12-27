from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "refresh_feature_snapshot_monthly", ROOT / "scripts/refresh_feature_snapshot_monthly.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_dry_run_path_does_not_drop_or_replace(monkeypatch, tmp_path):
    mod = _load()
    calls = []

    class Conn:
        def execute(self, sql, params=()):
            calls.append(sql)
            return type("R", (), {"fetchall": lambda self: [("2026-01-31", "000001", 10.0)]})()
        def close(self):
            pass

    monkeypatch.setattr(mod, "connect_primary_db", lambda **kwargs: Conn())
    monkeypatch.setattr(mod, "build_strategy_research_dataset", lambda **kwargs: (
        {"dataset": {"snapshot_rows": 1}},
        __import__("pandas").DataFrame([{"snapshot_date": __import__("pandas").Timestamp("2026-01-31"), "stock_code": "000001", "per": 12.0}]),
    ))
    out = tmp_path / "plan.json"
    assert mod.main(["--dry-run", "--plan-output", str(out)]) == 0
    assert not any("DROP" in sql.upper() or "DELETE" in sql.upper() or "INSERT" in sql.upper() for sql in calls)
    assert json.loads(out.read_text())["db_writes"] == 0
