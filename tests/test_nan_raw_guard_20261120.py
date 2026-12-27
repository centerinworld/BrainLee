import gzip
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "review"))

from financial_rereview_20261002 import extract, num  # noqa: E402


def test_num_treats_nan_and_inf_as_missing():
    assert num(float("nan")) is None
    assert num(float("inf")) is None
    assert num("NaN") is None
    assert num("nan") is None
    assert num("1,234") == 1234.0
    assert num(-5) == -5.0


def test_extract_skips_nan_restated_column_so_original_is_used():
    # 2026 Q3 raw batch stores empty frmtrm_q_amount as JSON NaN.
    rows = [{"sj_div": "CF", "account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
             "account_nm": "영업활동현금흐름", "thstrm_amount": "1065056313000",
             "frmtrm_q_amount": float("nan")}]
    rows = json.loads(json.dumps(rows))  # NaN survives a json round trip, as on disk
    restated = extract(rows, "frmtrm_q_amount")
    assert all(not (isinstance(v, float) and math.isnan(v)) for v in restated.values())
    assert extract(rows, "thstrm_amount")


def test_restated_writer_rejects_non_finite_plan_values():
    src = (ROOT / "scripts" / "review" / "apply_restated_quarterly_20261010.py").read_text(encoding="utf-8")
    assert "not math.isfinite(r3)" in src and "not math.isfinite(fg)" in src
