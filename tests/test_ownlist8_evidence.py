import gzip
import json

from scripts.review.ownlist8_evidence import recompute, within_dart_tolerance


def test_recompute_requires_named_raw_account(tmp_path):
    raw = tmp_path / "raw.json.gz"
    with gzip.open(raw, "wt") as handle:
        json.dump({"list": [{"account_id": "ifrs-full_Revenue", "thstrm_amount": "123"}]}, handle)
    row = {"account_id": "ifrs-full_Revenue", "after": "123", "raw_path": str(raw)}
    assert recompute(row) == (123.0, 123.0, 0.0)


def test_dart_tolerance_is_bounded():
    assert within_dart_tolerance(0.0, 2_000_000.0)
    assert not within_dart_tolerance(0.0, 2_000_001.0)
