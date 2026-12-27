import json
import sqlite3

from strategy_linkage import audit_official_suite_linkage


def _db(artifacts=()):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE backtest_run_set_members (suite_hash TEXT, period_label TEXT, run_hash TEXT);
      CREATE TABLE backtest_run_specs (run_hash TEXT, run_id TEXT, strategy TEXT, start_date TEXT,
        end_date TEXT, parameter_json TEXT);
      CREATE TABLE backtest_runs (run_id TEXT, start_date TEXT, end_date TEXT);
      CREATE TABLE run_verification_artifacts (run_hash TEXT, artifact_type TEXT, details_json TEXT);
    """)
    params = {"_code_fingerprint": "code-a", "_source_snapshot":
              {"fingerprint": "data-a", "revision_fingerprint": "pit-a"}}
    c.execute("INSERT INTO backtest_run_set_members VALUES (?,?,?)", ("suite-a", "p1", "run-a"))
    c.execute("INSERT INTO backtest_run_specs VALUES (?,?,?,?,?,?)",
              ("run-a", "id-a", "alpha", "2020-01-01", "2020-12-31", json.dumps(params)))
    c.execute("INSERT INTO backtest_runs VALUES (?,?,?)", ("id-a", "2020-01-01", "2020-12-31"))
    for artifact in artifacts:
        c.execute("INSERT INTO run_verification_artifacts VALUES (?,?,?)",
                  ("run-a", "reproducibility", json.dumps(artifact)))
    return c


REGISTRY = [{"run_hash": "suite-a", "report_type": "strategy_center"}]
GOOD = {"strategy": "alpha", "period": "p1", "suite_hash": "suite-a",
        "code_fingerprint": "code-a", "data_fingerprint": "data-a", "pit_fingerprint": "pit-a"}


def test_exact_match_is_linked():
    result = audit_official_suite_linkage(_db([GOOD]), REGISTRY)
    assert result["linked"] is True
    assert result["summary"] == {"linked": 1}


def test_wrong_suite_is_identity_mismatch():
    result = audit_official_suite_linkage(_db([{**GOOD, "suite_hash": "other"}]), REGISTRY)
    assert result["items"][0]["reason"] == "identity_mismatch"


def test_wrong_period_is_period_mismatch():
    result = audit_official_suite_linkage(_db([{**GOOD, "period": "p2"}]), REGISTRY)
    assert result["items"][0]["reason"] == "period_mismatch"


def test_code_and_data_drift_are_distinguished():
    code = audit_official_suite_linkage(_db([{**GOOD, "code_fingerprint": "code-b"}]), REGISTRY)
    data = audit_official_suite_linkage(_db([{**GOOD, "data_fingerprint": "data-b"}]), REGISTRY)
    pit = audit_official_suite_linkage(_db([{**GOOD, "pit_fingerprint": "pit-b"}]), REGISTRY)
    assert code["items"][0]["reason"] == "code_fingerprint_mismatch"
    assert data["items"][0]["reason"] == "data_fingerprint_mismatch"
    assert pit["items"][0]["reason"] == "pit_fingerprint_mismatch"


def test_duplicate_artifact_is_blocked():
    result = audit_official_suite_linkage(_db([GOOD, GOOD]), REGISTRY)
    assert result["items"][0]["reason"] == "duplicate_artifact"
    assert result["linked"] is False


def test_missing_artifact_is_blocked():
    result = audit_official_suite_linkage(_db(), REGISTRY)
    assert result["items"][0]["reason"] == "missing_artifact"
    assert result["linked"] is False
