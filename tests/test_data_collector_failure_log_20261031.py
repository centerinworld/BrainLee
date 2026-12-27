import json
from pathlib import Path
import data_collector

def test_http_failure_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(data_collector.fin_norm, "_ROOT", tmp_path)
    data_collector.DataCollector._record_collect_failure("000080", 2026, 3, "OFS", RuntimeError("HTTP 500"))
    row = json.loads(next(tmp_path.glob("research_outputs/data_collector_failures_*.jsonl")).read_text().splitlines()[0])
    assert row["stage"] == "collect_failure" and row["exception_class"] == "RuntimeError"
