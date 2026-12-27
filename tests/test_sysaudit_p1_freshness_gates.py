"""SYSAUDIT P1 freshness and failed-outcome contracts."""

import json
import sqlite3


def test_three_datasets_have_explicit_jobs_and_cadence():
    import collection_health as health

    expected = {
        "etf": "ETF수집점검",
        "employment_wlb": "근로복지공단변화감지",
        "listed_company_info": "공공데이터",
    }
    for key, job_name in expected.items():
        contract = health.CONTRACT_BY_KEY[key]
        assert contract.cadence and contract.schedule and contract.job_name == job_name
        assert key in health.JOB_DATASET_KEYS[job_name]


def test_freshness_result_exposes_last_success_and_output_count(tmp_path, monkeypatch):
    import collection_health as health

    ledger = tmp_path / "collection_health.db"
    conn = sqlite3.connect(ledger)
    conn.execute(
        "CREATE TABLE collection_job_runs (run_id INTEGER PRIMARY KEY, job_name TEXT, status TEXT, finished_at TEXT, details_json TEXT)"
    )
    conn.execute(
        "INSERT INTO collection_job_runs VALUES (1,?,?,?,?)",
        ("test-job", "success", "2026-11-16T20:00:00", json.dumps({"datasets": [{"key": "etf", "output_count": 12}]})),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(health, "LEDGER_DB", ledger)

    db = tmp_path / "etf.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE etf_inclusion_daily (trade_date TEXT, etf_amount REAL, etf_count REAL, collected_at TEXT)")
    conn.execute("CREATE TABLE collection_log (id INTEGER, run_date TEXT, started_at TEXT, finished_at TEXT, total_stocks INTEGER, success INTEGER, failed INTEGER, status TEXT)")
    conn.executemany("INSERT INTO etf_inclusion_daily VALUES (?,?,?,?)", [("2026-11-16", 1, 1, None), ("2026-11-16", 0, 0, None)])
    conn.commit()
    conn.close()
    contract = health.DatasetContract(
        "etf", "ETF", db, "etf_inclusion_daily", "trade_date", cadence="calendar",
        min_latest_coverage=1, coverage_expr="COUNT(*)", job_name="test-job",
    )
    result = health.evaluate_contract(contract)
    assert result["output_count"] == 2
    assert result["last_success_at"] == "2026-11-16T20:00:00"
    assert result["last_success_output_count"] == 12


def test_failed_outcome_always_gets_error_text(tmp_path, monkeypatch):
    import collection_health as health

    monkeypatch.setattr(health, "LEDGER_DB", tmp_path / "collection_health.db")
    run_id = health.record_collection_outcome("failed-without-detail", exit_code=1)
    conn = sqlite3.connect(health.LEDGER_DB)
    row = conn.execute("SELECT status,error FROM collection_job_runs WHERE run_id=?", (run_id,)).fetchone()
    conn.close()
    assert row[0] == "failed"
    assert row[1] == "collector exited with code 1"


def test_direct_failed_finish_always_gets_error_text(tmp_path, monkeypatch):
    import collection_health as health

    monkeypatch.setattr(health, "LEDGER_DB", tmp_path / "collection_health.db")
    run_id = health.start_collection_run("direct-failure")
    health.finish_collection_run(run_id, "failed")
    conn = sqlite3.connect(health.LEDGER_DB)
    row = conn.execute("SELECT error FROM collection_job_runs WHERE run_id=?", (run_id,)).fetchone()
    conn.close()
    assert row[0]

