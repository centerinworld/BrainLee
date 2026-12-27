import inspect
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

import httpx
import data_collector
import pytest
import scheduler
from scripts.ops import quarter_catchup_20261121 as qc
from scripts import refresh_dart_disclosures_recent as refresh


@pytest.fixture(autouse=True)
def isolate_quarter_catchup_files(monkeypatch, tmp_path):
    """Never let a test write status, lock, summaries, or processed state live."""
    live_root = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/quarter_catchup")
    live_paths = {
        path: (path.exists(), path.read_bytes() if path.is_file() else None)
        for path in (
            live_root / "status.json",
            live_root / ".catchup.lock",
            live_root / f"daily_summary_{datetime.now().date().isoformat()}.json",
            live_root / "processed_rcept.json",
        )
    }
    sandbox = tmp_path / "quarter_catchup"
    monkeypatch.setattr(qc, "STATUS_PATH", sandbox / "status.json")
    monkeypatch.setattr(qc, "LOCK_PATH", sandbox / ".catchup.lock")
    monkeypatch.setattr(qc, "DAILY_SUMMARY_DIR", sandbox)
    monkeypatch.setattr(qc, "PROCESSED_PATH", sandbox / "processed_rcept.json")
    yield
    for path, before in live_paths.items():
        after = (path.exists(), path.read_bytes() if path.is_file() else None)
        assert after == before, f"test touched live quarter-catchup path: {path}"


def _db():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE stock_universe(stock_code TEXT, stock_type TEXT);
        CREATE TABLE dart_disclosures(stock_code TEXT, report_nm TEXT, rcept_no TEXT, rcept_dt TEXT);
        CREATE TABLE financial_data(
          id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
          is_annual INT, report_type TEXT, revenue REAL, operating_profit REAL,
          net_income REAL, total_assets REAL, total_liabilities REAL,
          total_equity REAL, data_source TEXT
        );
        CREATE TABLE cash_flow_data(
          id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
          is_annual INT, report_type TEXT, operating_cf REAL, investing_cf REAL,
          financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL,
          data_source TEXT
        );
        """
    )
    return conn


def test_select_targets_uses_latest_two_disclosures_and_common_stock(monkeypatch):
    conn = _db()
    conn.executemany("INSERT INTO stock_universe VALUES (?, ?)", [("000001", "보통주"), ("000002", "우선주")])
    conn.executemany(
        "INSERT INTO dart_disclosures VALUES (?, ?, ?, ?)",
        [
            ("000001", "분기보고서 (2026.09)", "3", "20261116"),
            ("000001", "반기보고서 (2026.06)", "2", "20260814"),
            ("000001", "분기보고서 (2026.03)", "1", "20260515"),
            ("000002", "분기보고서 (2026.09)", "4", "20261116"),
        ],
    )
    monkeypatch.setattr(qc.fin_norm, "fiscal_key_from_period_end", lambda code, ym, annual: (int(ym[:4]), int(ym[4:6]) // 3))
    monkeypatch.setattr(qc.fin_norm, "dart_key_for_fiscal", lambda code, year, quarter: (year, quarter))
    targets = qc.select_targets(conn)
    assert {(x["stock_code"], x["year"], x["quarter"]) for x in targets} == {
        ("000001", 2026, 3), ("000001", 2026, 2)
    }
    conn.close()


def test_cross_stock_priority_is_global_newest_first_and_capped_per_stock(monkeypatch):
    conn = _db()
    conn.executemany("INSERT INTO stock_universe VALUES (?, ?)", [("A", "보통주"), ("B", "보통주")])
    conn.executemany("INSERT INTO dart_disclosures VALUES (?, ?, ?, ?)", [
        ("A", "분기보고서 (2026.06)", "a2", "20260801"), ("A", "분기보고서 (2026.03)", "a1", "20260501"),
        ("B", "분기보고서 (2026.09)", "b3", "20261101"), ("B", "분기보고서 (2026.06)", "b2", "20260802"),
    ])
    monkeypatch.setattr(qc.fin_norm, "fiscal_key_from_period_end", lambda code, ym, annual: (int(ym[:4]), int(ym[4:6]) // 3))
    monkeypatch.setattr(qc.fin_norm, "dart_key_for_fiscal", lambda code, year, quarter: (year, quarter))
    got = qc.select_targets(conn)
    assert [(x["stock_code"], x["quarter"]) for x in got] == [("B", 3), ("B", 2), ("A", 2), ("A", 1)]


def test_basis_fallbacks_choose_parent_for_nci_and_plain_only_without_nci():
    nci_rows = [
        {"account_id": "-", "account_nm": "당기순이익", "sj_div": "IS", "thstrm_amount": "10"},
        {"account_id": "-", "account_nm": "지배기업의 소유주에게 귀속되는 당기순이익", "sj_div": "IS", "thstrm_amount": "7"},
        {"account_id": "ifrs-full_NoncontrollingInterests", "account_nm": "비지배지분", "sj_div": "BS", "thstrm_amount": "3"},
        {"account_id": "-", "account_nm": "자본총계", "sj_div": "BS", "thstrm_amount": "103"},
        {"account_id": "-", "account_nm": "지배기업소유주지분", "sj_div": "BS", "thstrm_amount": "100"},
    ]
    assert qc._raw_value(nci_rows, "net_income", "CFS") == 7
    assert qc._raw_value(nci_rows, "total_equity", "CFS") == 100
    no_nci = [
        {"account_id": "-", "account_nm": "당기순이익", "sj_div": "IS", "thstrm_amount": "10"},
        {"account_id": "-", "account_nm": "자본총계", "sj_div": "BS", "thstrm_amount": "50"},
    ]
    assert qc._raw_value(no_nci, "net_income", "CFS") == 10
    assert qc._raw_value(no_nci, "total_equity", "CFS") == 50
    assert qc._raw_value(nci_rows, "net_income", "OFS") == 10
    assert qc._raw_value(nci_rows, "total_equity", "OFS") == 103


def test_cfs_identity_accepts_002420_nci_gap_and_keeps_parent_equity():
    rows = [
        {"account_id": "ifrs-full_EquityAttributableToOwnersOfParent", "sj_div": "BS", "thstrm_amount": "286924558550"},
        {"account_id": "ifrs-full_NoncontrollingInterests", "sj_div": "BS", "thstrm_amount": "26197728503"},
    ]
    assert qc._cfs_identity_gap(rows, 664916493158, 351794206105, "CFS") == 0
    assert qc._raw_value(rows, "total_equity", "CFS") == 286924558550


def test_cfs_identity_ambiguous_equity_fails_closed():
    rows = [
        {"account_id": "ifrs-full_Equity", "sj_div": "BS", "thstrm_amount": "100"},
        {"account_id": "ifrs-full_Equity", "sj_div": "BS", "thstrm_amount": "101"},
    ]
    assert qc._cfs_identity_gap(rows, 200, 100, "CFS") is None


def test_gate_failure_routes_to_holds(monkeypatch):
    conn = _db()
    target = {
        "stock_code": "000001", "year": 2026, "quarter": 3, "is_annual": False,
        "financial_missing": ["CFS"], "cashflow_missing": False,
        "report_nm": "분기보고서 (2026.09)", "rcept_no": "r",
    }
    rows = [
        {"account_id": "ifrs-full_Revenue", "sj_div": "IS", "thstrm_amount": "100"},
        {"account_id": "dart_OperatingIncomeLoss", "sj_div": "IS", "thstrm_amount": "10"},
        {"account_id": "ifrs-full_ProfitLossAttributableToOwnersOfParent", "sj_div": "IS", "thstrm_amount": "5"},
        {"account_id": "ifrs-full_Assets", "sj_div": "BS", "thstrm_amount": "1000"},
        {"account_id": "ifrs-full_Liabilities", "sj_div": "BS", "thstrm_amount": "400"},
        {"account_id": "ifrs-full_Equity", "sj_div": "BS", "thstrm_amount": "600"},
    ]
    monkeypatch.setattr(qc, "_capture_financial", lambda *args: {
        "revenue": 999, "operating_profit": 10, "net_income": 5,
        "total_assets": 1000, "total_liabilities": 400, "total_equity": 600,
    })
    raw = {("000001", 2026, 3, "CFS"): rows}
    inserts, corrections, holds = qc.build_candidates(conn, [target], raw)
    assert not inserts and not corrections
    assert any(h.get("reason") == "scale_previous_missing" or h.get("reasons") for h in holds)
    conn.close()


def _financial_item(revenue=100):
    key = {"stock_code": "000001", "year": 2026, "quarter": 3, "is_annual": False, "report_type": "CFS"}
    payload = {"stock_code": "000001", "year": 2026, "quarter": 3, "is_annual": False,
               "report_type": "CFS", "revenue": revenue, "operating_profit": 10,
               "net_income": 5, "total_assets": 1000, "total_liabilities": 400,
               "total_equity": 600}
    return {"table": "financial_data", "key": key, "payload": payload}


def test_apply_inserts_only_new_keys_and_never_updates(monkeypatch, tmp_path):
    conn = _db()
    monkeypatch.setattr(qc, "select_targets", lambda conn: [])
    monkeypatch.setattr(qc, "fetch_raw", lambda reader, targets: ({}, []))
    monkeypatch.setattr(qc, "build_candidates", lambda conn, targets, raw, collector=None: ([_financial_item()], [], []))

    class Resp:
        def raise_for_status(self):
            return None

    def post(url, json, **kwargs):
        assert json["insert_only"] is True
        assert conn.in_transaction is False, "ingest HTTP call must not inherit an open DB transaction"
        conn.execute(
            "INSERT INTO financial_data(stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income,total_assets,total_liabilities,total_equity) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (json["stock_code"], json["year"], json["quarter"], int(json["is_annual"]), json["report_type"],
             json["revenue"], json["operating_profit"], json["net_income"], json["total_assets"],
             json["total_liabilities"], json["total_equity"]),
        )
        return Resp()

    first = qc.run_catchup(conn, apply=True, approval_ref=qc.APPROVAL_REF, output_dir=tmp_path / "one", reader=object(), post=post)
    assert first["db_writes"] == 1
    conn.execute("UPDATE financial_data SET revenue=111 WHERE stock_code='000001'")
    monkeypatch.setattr(qc, "build_candidates", lambda conn, targets, raw, collector=None: ([_financial_item(999)], [], []))
    second = qc.run_catchup(conn, apply=True, approval_ref=qc.APPROVAL_REF, output_dir=tmp_path / "two", reader=object(), post=post)
    assert second["db_writes"] == 0
    assert conn.execute("SELECT revenue FROM financial_data WHERE stock_code='000001'").fetchone()[0] == 111
    conn.close()


def test_financial_insert_only_conflict_never_updates(monkeypatch, tmp_path):
    """A row created after planning is a correction, never an upsert."""
    conn = _db()
    monkeypatch.setattr(qc, "select_targets", lambda conn: [])
    monkeypatch.setattr(qc, "fetch_raw", lambda reader, targets: ({}, []))
    monkeypatch.setattr(qc, "build_candidates", lambda conn, targets, raw, collector=None: ([_financial_item(999)], [], []))

    class Conflict:
        status_code = 409

        def raise_for_status(self):
            raise RuntimeError("409 insert-only conflict")

    def post(url, json, **kwargs):
        assert json["insert_only"] is True
        conn.execute(
            "INSERT INTO financial_data(stock_code,year,quarter,is_annual,report_type,revenue) VALUES (?,?,?,?,?,?)",
            ("000001", 2026, 3, 0, "CFS", 111),
        )
        return Conflict()

    result = qc.run_catchup(
        conn, apply=True, approval_ref=qc.APPROVAL_REF,
        output_dir=tmp_path, reader=object(), post=post,
    )
    assert result["db_writes"] == 0
    assert result["corrections"]
    assert conn.execute("SELECT revenue FROM financial_data").fetchone()[0] == 111
    conn.close()


def test_readback_mismatch_is_nonzero_and_verification_is_fail_closed(monkeypatch, tmp_path):
    conn = _db()
    monkeypatch.setattr(qc, "select_targets", lambda conn: [])
    monkeypatch.setattr(qc, "fetch_raw", lambda reader, targets: ({}, []))
    monkeypatch.setattr(qc, "build_candidates", lambda conn, targets, raw, collector=None: ([_financial_item()], [], []))

    class Resp:
        def raise_for_status(self):
            return None

    def bad_post(url, json, **kwargs):
        conn.execute(
            "INSERT INTO financial_data(stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,total_assets,total_liabilities,total_equity) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("000001", 2026, 3, 0, "CFS", 101, 10, 1000, 400, 600),
        )
        return Resp()

    result = qc.run_catchup(conn, apply=True, approval_ref=qc.APPROVAL_REF, output_dir=tmp_path, reader=object(), post=bad_post)
    assert result["exit_code"] == 1
    assert result["verify"]["readback"]["mismatches"]
    assert qc.verify_field_keys([_financial_item()], {"status": "ok"})["status"] == "fail"
    conn.close()


def test_ingest_timeout_holds_one_row_and_continues(monkeypatch, tmp_path):
    conn = _db()
    items = [_financial_item(100), {**_financial_item(200), "key": {**_financial_item(200)["key"], "stock_code": "000002"},
                                    "payload": {**_financial_item(200)["payload"], "stock_code": "000002"}}]
    monkeypatch.setattr(qc, "select_targets", lambda conn: [])
    monkeypatch.setattr(qc, "fetch_raw", lambda reader, targets: ({}, []))
    monkeypatch.setattr(qc, "build_candidates", lambda conn, targets, raw, collector=None: (items, [], []))
    monkeypatch.setattr(qc.time, "sleep", lambda seconds: None)
    calls = []

    class Resp:
        def raise_for_status(self):
            return None

    def post(url, json, **kwargs):
        calls.append(json["stock_code"])
        if json["stock_code"] == "000001":
            raise httpx.ReadTimeout("one row timed out")
        conn.execute(
            "INSERT INTO financial_data(stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income,total_assets,total_liabilities,total_equity) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (json["stock_code"], json["year"], json["quarter"], int(json["is_annual"]), json["report_type"],
             json["revenue"], json["operating_profit"], json["net_income"], json["total_assets"],
             json["total_liabilities"], json["total_equity"]),
        )
        return Resp()

    result = qc.run_catchup(conn, apply=True, approval_ref=qc.APPROVAL_REF,
                            output_dir=tmp_path, reader=object(), post=post)
    assert result["exit_code"] == 0
    assert result["db_writes"] == 1
    assert result["status"]["alert"] == []
    assert result["status"]["held"] == 1
    assert result["holds"][0]["reason"] == "http_timeout"
    assert calls == ["000001", "000001", "000001", "000002"]
    assert conn.execute("SELECT stock_code FROM financial_data").fetchall() == [("000002",)]
    assert result["verify"]["readback"]["status"] == "ok"
    conn.close()


def test_write_gate_request_path_has_no_schema_ddl():
    """Schema/index creation is startup work, not request-path work."""
    root = Path(__file__).parents[1]
    crud_source = (root / "crud.py").read_text(encoding="utf-8")
    main_source = (root / "main.py").read_text(encoding="utf-8")

    crud_request = crud_source[crud_source.index("def upsert_financial_data"):crud_source.index("def update_sector_mapping")]
    cashflow_request = main_source[main_source.index("def _upsert_cashflow"):main_source.index("def _get_kis_price")]
    startup = main_source[main_source.index("async def startup_event"):main_source.index("async def shutdown_event")]
    assert "ensure_canonical_schema" not in crud_request
    assert "_wg_ensure_schema" not in cashflow_request
    assert "_wg_ensure_schema" in startup


def test_scheduler_wires_daily_and_post_deadline_runs_and_raises(monkeypatch):
    assert scheduler.quarter_catchup_extra_window(date(2026, 11, 21))
    assert not scheduler.quarter_catchup_extra_window(date(2026, 11, 25))
    assert scheduler.disclosure_refresh_days(date(2026, 11, 21)) == 30
    assert scheduler.disclosure_refresh_days(date(2026, 11, 25)) == 30
    assert scheduler.disclosure_refresh_days(date(2026, 12, 15)) == 5
    source = inspect.getsource(scheduler.CollectionScheduler._job_quarter_catchup)
    assert "--apply" in source and "--include-existing" in source
    assert scheduler.QUARTER_CATCHUP_APPROVAL_REF in inspect.getsource(scheduler)
    assert "--apply" not in inspect.getsource(scheduler.CollectionScheduler._job_cashflow_batch)
    sched = scheduler.CollectionScheduler()
    class Failed:
        returncode = 1
        stderr = "failed"
        stdout = ""
    monkeypatch.setattr(scheduler.subprocess, "run", lambda *args, **kwargs: Failed())
    try:
        sched._job_quarter_catchup()
    except RuntimeError as exc:
        assert "quarter_catchup" in str(exc)
    else:
        raise AssertionError("scheduler must raise on catch-up failure")


def test_data_collector_import_and_daemon_lock(tmp_path, monkeypatch):
    pid_path = tmp_path / "collector.pid"
    monkeypatch.setattr(data_collector, "DAEMON_PID_PATH", str(pid_path))
    data_collector._acquire_daemon_lock()
    assert pid_path.read_text() == str(__import__("os").getpid())
    pid_path.unlink()


def test_periodic_filter_keeps_amended_and_drops_non_periodic():
    items = [
        {"report_nm": "분기보고서 (2026.09)"},
        {"report_nm": "[기재정정] 반기보고서 (2026.06)"},
        {"report_nm": "주요사항보고서"},
    ]
    assert refresh.periodic_report_items(items) == items[:2]


def test_only_missing_and_event_review_selection(monkeypatch):
    conn = _db()
    monkeypatch.setattr(qc.fin_norm, "fiscal_key_from_period_end",
                        lambda code, ym, annual: (int(ym[:4]), int(ym[4:6]) // 3))
    monkeypatch.setattr(qc.fin_norm, "dart_key_for_fiscal", lambda code, year, quarter: (year, quarter))
    conn.execute("INSERT INTO stock_universe VALUES ('000001', '보통주')")
    conn.execute("INSERT INTO dart_disclosures VALUES ('000001', '분기보고서 (2026.09)', 'r1', '20261116')")
    conn.execute(
        "INSERT INTO financial_data(stock_code,year,quarter,is_annual,report_type,revenue) VALUES ('000001',2026,3,0,'CFS',1)"
    )
    missing = qc.select_targets(conn)
    assert missing[0]["financial_missing"] == ["OFS"]
    reviewed = qc.select_targets(conn, rcept_dates=["2026-11-16"], include_existing=True)
    assert reviewed[0]["financial_review"] == ["CFS", "OFS"]
    assert reviewed[0]["cashflow_review"] is True
    conn.close()


def test_file_lock_prevents_overlap(tmp_path):
    lock_path = tmp_path / "catchup.lock"
    with qc.catchup_lock(lock_path):
        try:
            with qc.catchup_lock(lock_path):
                raise AssertionError("second lock unexpectedly acquired")
        except qc.CatchupLockBusy:
            pass


def test_quota_deferral_is_not_success(monkeypatch, tmp_path):
    conn = _db()
    target = {"stock_code": "000001", "year": 2026, "quarter": 3, "is_annual": False,
              "dart_year": 2026, "dart_quarter": 3, "report_code": "11014",
              "financial_missing": ["CFS"], "rcept_no": "r1", "rcept_dt": "20261116"}
    monkeypatch.setattr(qc, "select_targets", lambda conn: [target])
    monkeypatch.setattr(qc, "is_quota_error", lambda exc: True)
    class Reader:
        def finstate_all(self, *args, **kwargs):
            raise RuntimeError("status 020")
    monkeypatch.setattr(qc, "STATUS_PATH", tmp_path / "status.json")
    result = qc.run_catchup(conn, apply=True, approval_ref=qc.APPROVAL_REF,
                            reader=Reader(), output_dir=tmp_path / "run")
    assert result["exit_code"] == 0
    assert result["deferred"]
    assert result["status"]["deferred"] >= 1
    conn.close()


def test_corrections_are_apply_cell_fixes_candidates_not_updates():
    item = {"stock_code": "000001", "year": 2026, "quarter": 3, "report_type": "CFS",
            "rcept_no": "r1", "rcept_dt": "2026-11-16"}
    rows = qc._corrections(item, (9, 1, 2, 3, 100, 40, 60, "dart"),
                           {"revenue": 11, "operating_profit": 2, "net_income": 3,
                            "total_assets": 100, "total_liabilities": 40, "total_equity": 60})
    doc = qc._corrections_document(rows)
    assert doc["candidates"] and doc["candidates"][0]["op"] == "UPDATE"
    assert doc["candidates"][0]["source"] == "quarter_catchup_20261121"
    assert "candidate_hash" in doc["summary"]


def test_existing_cashflow_amendment_emits_cell_corrections_with_evidence():
    conn = _db()
    conn.execute(
        """INSERT INTO cash_flow_data(
            stock_code,year,quarter,is_annual,report_type,operating_cf,
            investing_cf,financing_cf,capex,cash_end,depreciation,data_source
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("000001", 2026, 3, 0, "CFS", 10, 20, 30, 40, 50, 60, "dart"),
    )
    target = {
        "stock_code": "000001", "year": 2026, "quarter": 3,
        "is_annual": False, "dart_year": 2026, "dart_quarter": 3,
        "report_code": "11014", "financial_missing": [],
        "financial_review": [], "cashflow_missing": False,
        "cashflow_review": True, "rcept_no": "amended-1",
        "rcept_dt": "2026-11-16", "report_nm": "[기재정정] 분기보고서 (2026.09)",
    }
    rows = [
        {"account_nm": "영업활동현금흐름", "thstrm_amount": "101", "sj_div": "CF"},
        {"account_nm": "투자활동현금흐름", "thstrm_amount": "202", "sj_div": "CF"},
        {"account_nm": "재무활동현금흐름", "thstrm_amount": "303", "sj_div": "CF"},
        {"account_nm": "유형자산의취득", "thstrm_amount": "404", "sj_div": "CF"},
        {"account_nm": "현금및현금성자산의기말잔액", "thstrm_amount": "505", "sj_div": "BS"},
        {"account_nm": "감가상각비", "thstrm_amount": "606", "sj_div": "CF"},
    ]

    inserts, corrections, holds = qc.build_candidates(
        conn, [target], {("000001", 2026, 3, "CFS"): rows},
    )

    assert inserts == []
    assert holds == []
    assert {row["field"] for row in corrections} == set(qc.CASH_LEDGER_FIELDS)
    expected_raw_path = str(qc._raw_path(target, "CFS"))
    for row in corrections:
        assert row["op"] == "UPDATE"
        assert row["rcept_no"] == "amended-1"
        assert row["raw_path"] == expected_raw_path
        assert row["evidence"] == {"rcept_no": "amended-1", "raw_path": expected_raw_path}
    assert conn.execute(
        "SELECT operating_cf, cash_end FROM cash_flow_data WHERE stock_code='000001'"
    ).fetchone() == (10, 50)
    conn.close()


def test_status_json_fields_and_scheduler_interval_hours(monkeypatch, tmp_path):
    conn = _db()
    monkeypatch.setattr(qc, "select_targets", lambda conn: [])
    monkeypatch.setattr(qc, "fetch_raw", lambda reader, targets: ({}, []))
    monkeypatch.setattr(qc, "build_candidates", lambda conn, targets, raw, collector=None: ([], [], []))
    monkeypatch.setattr(qc, "STATUS_PATH", tmp_path / "status.json")
    qc.run_catchup(conn, output_dir=tmp_path / "run", reader=object())
    status = __import__("json").loads((tmp_path / "status.json").read_text())
    assert {"last_run", "filings_seen", "loaded", "held", "deferred",
            "corrections_pending", "max_lag_minutes"} <= set(status)
    assert scheduler.periodic_report_next_run(datetime(2026, 11, 21, 6, 59)).hour == 7
    assert scheduler.periodic_report_next_run(datetime(2026, 11, 21, 7, 19)).minute == 20
    assert scheduler.periodic_report_next_run(datetime(2026, 11, 21, 23, 40)).hour == 7
    source = inspect.getsource(scheduler.CollectionScheduler._loop_periodic_report_immediate)
    assert "20" in source and "07:00-23:59" in source
    conn.close()


def test_sql_has_no_boolean_int_coalesce():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "scripts" / "ops" / "quarter_catchup_20261121.py").read_text(encoding="utf-8")
    assert "COALESCE(is_annual, 0)" not in src


def test_separate_only_filer_cashflow_uses_ofs_raw():
    # DART returns 013 for CFS of separate-only filers; the OFS statement must be used.
    conn = _db()
    target = {
        "stock_code": "000001", "year": 2026, "quarter": 3,
        "is_annual": False, "dart_year": 2026, "dart_quarter": 3,
        "report_code": "11014", "financial_missing": [],
        "financial_review": [], "cashflow_missing": True,
        "cashflow_review": False, "rcept_no": "ofs-1",
        "rcept_dt": "2026-11-16", "report_nm": "분기보고서 (2026.09)",
    }
    rows = [
        {"account_nm": "영업활동현금흐름", "thstrm_amount": "101", "sj_div": "CF"},
        {"account_nm": "투자활동현금흐름", "thstrm_amount": "202", "sj_div": "CF"},
        {"account_nm": "재무활동현금흐름", "thstrm_amount": "303", "sj_div": "CF"},
        {"account_nm": "유형자산의취득", "thstrm_amount": "404", "sj_div": "CF"},
        {"account_nm": "현금및현금성자산의기말잔액", "thstrm_amount": "505", "sj_div": "BS"},
    ]
    inserts, corrections, holds = qc.build_candidates(conn, [target], {("000001", 2026, 3, "OFS"): rows})
    assert [h for h in holds if h.get("reason") == "raw_missing_for_cashflow"] == []
    cf = [i for i in inserts if i["table"] == "cash_flow_data"]
    assert len(cf) == 1 and cf[0]["key"]["report_type"] == "OFS"
    assert cf[0]["evidence"]["raw_path"] == str(qc._raw_path(target, "OFS"))
    conn.close()


def test_cashflow_presence_counts_ofs_row(monkeypatch):
    conn = _db()
    conn.execute("INSERT INTO stock_universe VALUES ('000001', '보통주')")
    conn.execute("INSERT INTO dart_disclosures VALUES ('000001', '분기보고서 (2026.09)', 'r', '20261116')")
    conn.execute("""INSERT INTO cash_flow_data(stock_code,year,quarter,is_annual,report_type,operating_cf)
                    VALUES ('000001', 2026, 3, 0, 'OFS', 1)""")
    for fs in ("CFS", "OFS"):
        conn.execute("""INSERT INTO financial_data(stock_code,year,quarter,is_annual,report_type,revenue)
                        VALUES ('000001', 2026, 3, 0, ?, 1)""", (fs,))
    monkeypatch.setattr(qc.fin_norm, "fiscal_key_from_period_end", lambda code, ym, annual: (int(ym[:4]), int(ym[4:6]) // 3))
    monkeypatch.setattr(qc.fin_norm, "dart_key_for_fiscal", lambda code, year, quarter: (year, quarter))
    assert qc.select_targets(conn) == []
    conn.close()


def test_stale_alert_scope_is_recent_latest_periods_and_not_event_runs():
    src = inspect.getsource(qc._run_catchup_unlocked)
    assert "latest_periods=100" not in src
    assert "latest_periods=2" in src and "ALERT_WINDOW_DAYS" in src
    assert "if rcept_dates:\n        alert_targets = []" in src


def test_quota_error_while_building_reader_is_deferral(monkeypatch, tmp_path):
    conn = _db()
    monkeypatch.setattr(qc, "select_targets", lambda conn, **kw: [{"stock_code": "000001", "year": 2026, "quarter": 3,
        "is_annual": False, "rcept_dt": "2026-11-16", "financial_missing": ["CFS"], "cashflow_missing": True}])
    def boom(*a, **k):
        raise ValueError({"status": "020", "message": "사용한도를 초과하였습니다."})
    monkeypatch.setattr(qc, "RotatingOpenDartReader", boom)
    result = qc.run_catchup(conn, output_dir=tmp_path / "out", lock_path=tmp_path / "lock")
    assert result.get("quota_stopped") is True and result["exit_code"] == 0
    assert result["deferred"]


def _processed_target():
    return {"rcept_no": "receipt-397030", "stock_code": "397030"}


def _confirmed_readback(item):
    return {"status": "ok", "rows": [{"key": item["key"], "status": "confirmed", "diff": []}]}


def test_failed_write_does_not_mark_receipt(monkeypatch, tmp_path):
    monkeypatch.setattr(qc, "PROCESSED_PATH", tmp_path / "processed.json")
    target = _processed_target()
    qc._mark_readback_confirmed_rcepts([target], [], {"status": "ok", "rows": []}, {"status": "ok"})
    assert "receipt-397030" not in (tmp_path / "processed.json").read_text()


def test_readback_mismatch_does_not_mark_receipt(monkeypatch, tmp_path):
    monkeypatch.setattr(qc, "PROCESSED_PATH", tmp_path / "processed.json")
    item = {"table": "financial_data", "key": {**_processed_target(), "report_type": "CFS"}}
    mismatch = {"status": "fail", "rows": [{"key": item["key"], "status": "mismatch", "diff": ["revenue"]}]}
    qc._mark_readback_confirmed_rcepts([_processed_target()], [item], mismatch, {"status": "fail"})
    assert not (tmp_path / "processed.json").exists()


def test_successful_financial_readback_marks_receipt(monkeypatch, tmp_path):
    monkeypatch.setattr(qc, "PROCESSED_PATH", tmp_path / "processed.json")
    target = _processed_target()
    item = {"table": "financial_data", "key": {**target, "report_type": "CFS"}}
    qc._mark_readback_confirmed_rcepts([target], [item], _confirmed_readback(item), {"status": "ok"})
    assert "receipt-397030" in (tmp_path / "processed.json").read_text()


def test_bounded_run_persists_resume_cursor_without_dropping_remaining_targets(monkeypatch, tmp_path):
    conn = _db()
    targets = [
        {"stock_code": code, "year": 2026, "quarter": 3, "is_annual": False,
         "rcept_no": f"r-{code}", "rcept_dt": "20261203", "financial_missing": [],
         "cashflow_missing": False, "report_nm": "분기보고서 (2026.09)"}
        for code in ("000001", "000002", "000003")
    ]
    cursor = tmp_path / "resume.json"
    monkeypatch.setattr(qc, "select_targets", lambda conn, **kwargs: list(targets))

    def stopped(reader, selected, **kwargs):
        assert [row["stock_code"] for row in selected] == ["000001", "000002", "000003"]
        raise qc.CatchupBudgetStopped(
            "budget", raw={}, completed=[selected[0]],
            deferred=[{**row, "reason": "time_budget_deferred"} for row in selected[1:]],
        )

    monkeypatch.setattr(qc, "fetch_raw", stopped)
    monkeypatch.setattr(qc, "build_candidates", lambda conn, selected, raw, collector=None: ([], [], []))
    first = qc.run_catchup(conn, output_dir=tmp_path / "one", reader=object(),
                           time_budget_seconds=1, resume_cursor_path=cursor)
    scope = qc._resume_scope(rcept_dates=None, stock_codes=None, include_existing=False)
    assert first["status_code"] == "partial_budget"
    assert first["partial_success"] is True
    assert first["resume_next_index"] == 1
    assert json.loads(cursor.read_text())[scope]["next_index"] == 1

    seen = []
    monkeypatch.setattr(qc, "fetch_raw", lambda reader, selected, **kwargs: (seen.extend(selected) or ({}, [])))
    second = qc.run_catchup(conn, output_dir=tmp_path / "two", reader=object(),
                            time_budget_seconds=1, resume_cursor_path=cursor)
    assert second["status_code"] == "completed"
    assert [row["stock_code"] for row in seen] == ["000002", "000003"]
    assert scope not in json.loads(cursor.read_text())
    conn.close()


def test_bounded_cli_has_per_call_timeout_and_graceful_cursor_contract():
    source = (Path(__file__).resolve().parents[1] / "scripts" / "ops" / "quarter_catchup_20261121.py").read_text(encoding="utf-8")
    assert "DEFAULT_TIME_BUDGET_SECONDS = 900" in source
    assert "DEFAULT_DART_CALL_TIMEOUT_SECONDS = 45" in source
    assert "time_budget_deferred" in source
    assert "resume_cursor_path" in source


@pytest.mark.parametrize("label", ["매출 및 지분법손익", "수익(매출액)"])
def test_397030_revenue_labels_are_accepted(label):
    rows = [{"account_id": "-", "account_nm": label, "sj_div": "IS", "thstrm_amount": "123"}]
    assert qc._raw_value(rows, "revenue", "OFS") == 123


def test_non_revenue_label_is_not_accepted():
    rows = [{"account_id": "-", "account_nm": "영업이익", "sj_div": "IS", "thstrm_amount": "123"}]
    assert qc._raw_value(rows, "revenue", "OFS") is None
