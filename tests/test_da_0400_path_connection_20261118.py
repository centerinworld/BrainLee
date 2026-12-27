import json
import subprocess
from pathlib import Path

from scripts.review.da_0400_gate_20261118 import evaluate


def row(**kw):
    value = {"field": "depreciation_q", "before": None, "after": 10,
             "op": "null_fill", "data_source": "fnguide", "stock_code": "005930"}
    value.update(kw)
    return value


def test_common_gate_refusal_is_preserved_and_write_free():
    decision = evaluate([row(after=-1)])
    assert decision["eligible"] == []
    assert decision["skipped"][0]["gate_reason"] == "nonpositive_after"
    assert decision["db_writes"] == 0


def test_unknown_foreign_currency_and_protected_source_fail_closed():
    decision = evaluate([row(stock_code="900120"), row(data_source="fnguide_direct")])
    assert {x["gate_reason"] for x in decision["skipped"]} == {
        "unknown_reporting_currency", "protected_data_source"
    }
    assert decision["eligible"] == []


def test_gate_cli_is_the_wrapper_boundary_and_is_read_only(tmp_path):
    source = Path("scripts/review/daily_da_candidates_wrapper_20261030.sh").read_text()
    assert "da_0400_gate_20261118.py" in source
    assert "--candidate \"$GATED\"" in source
    payload = {"rows": [row()]}
    inp = tmp_path / "candidates.json"
    out = tmp_path / "gated.json"
    inp.write_text(json.dumps(payload))
    result = subprocess.run(
        ["/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python", "scripts/review/da_0400_gate_20261118.py", str(inp), "--output", str(out)],
        check=True, capture_output=True, text=True,
    )
    assert json.loads(out.read_text())["da_0400_gate"]["db_writes"] == 0
    assert '"db_writes": 0' in result.stdout
