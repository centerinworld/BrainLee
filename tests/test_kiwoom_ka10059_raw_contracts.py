import gzip
import json

from collectors import kiwoom_collector as mod


def _row(**values):
    base = {field: "0" for field in mod.KA10059_REQUIRED_FIELDS}
    base.update(values)
    return base


def test_all_zero_response_is_incomplete_and_not_finalizable():
    assert mod.classify_ka10059_response([_row()]) == "INCOMPLETE"


def test_normal_response_is_complete():
    assert mod.classify_ka10059_response([_row(orgn="12")]) == "COMPLETE"


def test_missing_or_malformed_required_field_is_incomplete():
    missing = {field: "0" for field in mod.KA10059_REQUIRED_FIELDS[:-1]}
    assert mod.classify_ka10059_response([missing]) == "INCOMPLETE"
    assert mod.classify_ka10059_response([_row(natfor="not-a-number")]) == "INCOMPLETE"


def test_raw_response_is_append_only_across_retry(tmp_path):
    first = mod.save_ka10059_raw(
        tmp_path, "20261029", "0001A0", {"marker": "first"}, "INCOMPLETE", 1
    )
    second = mod.save_ka10059_raw(
        tmp_path, "20261029", "0001A0", {"marker": "second"}, "COMPLETE", 2
    )

    assert first != second
    assert first.name == "0001A0.json.gz"
    assert second.name == "0001A0.retry2.json.gz"
    with gzip.open(first, "rt", encoding="utf-8") as fh:
        assert json.load(fh)["response"]["marker"] == "first"
    with gzip.open(second, "rt", encoding="utf-8") as fh:
        assert json.load(fh)["response"]["marker"] == "second"
