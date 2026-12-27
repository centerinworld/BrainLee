"""Real-PostgreSQL integration tests for the isolated paper engine.

Every test uses a throwaway schema and drops it in teardown; public tables and
the invalid v1/v1.1/v1.2 accounts are never touched.
"""
from __future__ import annotations

import uuid
import os
from datetime import date

import pytest

import paper_engine as pe
from db_compat import connect_primary_db
from scripts.migrations.create_paper_engine_v1 import APPEND_ONLY, DDL, trigger_ddl


@pytest.fixture()
def pg_engine(monkeypatch):
    if os.environ.get("PAPER_ENGINE_PG_TESTS") != "1":
        pytest.skip("set PAPER_ENGINE_PG_TESTS=1 for PostgreSQL integration tests")
    try:
        conn = connect_primary_db(timeout=30)
    except Exception as exc:  # pragma: no cover - environment gate
        pytest.skip(f"PostgreSQL unavailable: {exc}")
    schema = "paper_engine_test_" + uuid.uuid4().hex[:12]
    conn.execute(f'CREATE SCHEMA "{schema}"')
    conn.execute(f'SET search_path TO "{schema}"')
    search_path = conn.execute("SHOW search_path").fetchone()[0]
    assert "public" not in str(search_path), f"public must not be in test search_path: {search_path}"
    for statement in DDL:
        conn.execute(statement)
    for table in APPEND_ONLY:
        for statement in trigger_ddl(table):
            conn.execute(statement)
    conn.execute("""CREATE TABLE paper_engine_v1_account_events(
        account_event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
        event_type TEXT NOT NULL,
        detail_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    conn.execute("""CREATE TABLE price_history(stock_code TEXT,date DATE,open NUMERIC,close NUMERIC,volume NUMERIC)""")
    conn.execute("""CREATE TABLE security_share_history(stock_code TEXT,effective_from DATE,effective_to DATE,shares_issued NUMERIC)""")
    conn.execute("""CREATE TABLE security_master_history(stock_code TEXT,effective_from DATE,effective_to DATE,market TEXT,is_tradable BOOLEAN)""")
    dates = ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]
    for d in dates:
        conn.execute("INSERT INTO price_history VALUES ('^KS11',?,100,100,100)", (d,))
        conn.execute("INSERT INTO price_history VALUES ('000001',?,100,100,100)", (d,))
        conn.execute("INSERT INTO price_history VALUES ('000002',?,100,100,100)", (d,))
    conn.execute("UPDATE price_history SET close=150 WHERE stock_code='000001' AND date='2026-01-05'")
    conn.execute("UPDATE price_history SET close=NULL WHERE stock_code='000001' AND date='2026-01-07'")
    conn.execute("INSERT INTO security_share_history VALUES ('000001','2020-01-01',NULL,100000000)")
    conn.execute("INSERT INTO security_share_history VALUES ('000002','2020-01-01',NULL,100000000)")
    conn.execute("INSERT INTO security_master_history VALUES ('000001','2020-01-01',NULL,'KOSPI',TRUE)")
    conn.execute("INSERT INTO security_master_history VALUES ('000002','2020-01-01',NULL,'KOSPI',TRUE)")
    conn.commit()

    def signals(_strategy, as_of_date, _conn, *, positions=None, config=None):
        d = str(as_of_date)[:10]
        if d == "2026-01-02":
            return [{"date": d, "stock_code": "000001", "side": "BUY", "score": 1, "reason": "test"}]
        if d == "2026-01-05":
            return [
                {"date": d, "stock_code": "000001", "side": "SELL", "score": 1, "reason": "test_sell"},
                {"date": d, "stock_code": "000002", "side": "BUY", "score": 2, "reason": "test_buy"},
            ]
        if d == "2026-01-06":
            return [
                {"date": d, "stock_code": "000002", "side": "SELL", "score": 1, "reason": "test_sell_2"},
                {"date": d, "stock_code": "000001", "side": "BUY", "score": 2, "reason": "test_rebuy"},
            ]
        return []

    monkeypatch.setattr(pe, "generate_signals", signals)
    yield conn, schema
    conn.rollback()
    conn.close()
    cleanup = connect_primary_db(timeout=30)
    cleanup.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    cleanup.commit()
    cleanup.close()


def test_run_day_rolls_position_sell_then_buy_and_is_idempotent(pg_engine):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn, initial_cash=10_000_000)
    first = engine.run_day("2026-01-02")
    assert first["idempotent"] is False
    assert engine.run_day("2026-01-02")["idempotent"] is True
    second = engine.run_day("2026-01-05")
    assert second["idempotent"] is False
    engine.run_day("2026-01-06")
    fills = [tuple(r) for r in conn.execute("SELECT stock_code,side,quantity FROM paper_engine_v1_fills ORDER BY fill_id").fetchall()]
    assert [x[1] for x in fills] == ["BUY", "SELL", "BUY", "SELL", "BUY"]
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_fills WHERE side='SELL'").fetchone()[0] == 2
    # The second BUY is possible only because the same-day SELL was processed first.
    sell_balance = conn.execute("""SELECT cl.balance_after FROM paper_engine_v1_cash_ledger cl
        JOIN paper_engine_v1_fills f ON f.fill_id=cl.fill_id
        WHERE f.side='SELL' ORDER BY f.fill_id LIMIT 1""").fetchone()[0]
    expected_buy_qty = int(float(sell_balance) // (100 * (1 + 0.00415)))
    assert fills[2][2] == expected_buy_qty
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_fills WHERE side='SELL'").fetchone()[0] == 2
    # 000001 was re-bought into a day with no close; prior close is used for the mark.
    snap = conn.execute("SELECT quantity,highest_price,hold_days FROM paper_engine_v1_position_snapshots WHERE stock_code='000001' AND trade_date='2026-01-07'").fetchone()
    assert tuple(snap) == (int(fills[-1][2]), 100, 1)
    entry = conn.execute("SELECT entry_date,entry_price FROM paper_engine_v1_position_snapshots WHERE stock_code='000001' AND trade_date='2026-01-07'").fetchone()
    assert str(entry[0])[:10] == "2026-01-07"
    assert float(entry[1]) == 100


def test_run_day_rolls_back_an_actual_over_sell(pg_engine, monkeypatch):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn)
    original = engine._execute_orders

    def corrupt(run_id, account_id, execute_date, signals, positions):
        original(run_id, account_id, execute_date, signals, positions)
        conn.execute("INSERT INTO paper_engine_v1_signals(run_id,stock_code,side,rank_no,score) VALUES(?,?,?,?,?)", (run_id, "009999", "SELL", 99, 0))
        sid = conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_signals','signal_id'))").fetchone()[0]
        conn.execute("INSERT INTO paper_engine_v1_orders(signal_id,account_id,execute_date,stock_code,side,quantity,status) VALUES(?,?,?,?,?,?,?)", (sid, account_id, execute_date, "009999", "SELL", 1, "FILLED"))
        oid = conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_orders','order_id'))").fetchone()[0]
        conn.execute("""INSERT INTO paper_engine_v1_fills(order_id,account_id,stock_code,side,execute_date,quantity,open_price,fill_price,gross_amount,fee_amount,tax_amount,slippage_amount,cash_delta,position_before_qty,position_after_qty,strategy_reason)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (oid, account_id, "009999", "SELL", execute_date, 1, 100, 100, 100, 0, 0, 0, 100, 0, 0, "over_sell"))

    monkeypatch.setattr(engine, "_execute_orders", corrupt)
    with pytest.raises(AssertionError, match="negative position"):
        engine.run_day("2026-01-02")
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_runs").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_signals").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_orders").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_fills").fetchone()[0] == 0


def test_run_day_rejects_held_fill_without_snapshot(pg_engine, monkeypatch):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn)
    original = engine._execute_orders

    def corrupt(run_id, account_id, execute_date, signals, positions):
        original(run_id, account_id, execute_date, signals, positions)
        conn.execute("INSERT INTO paper_engine_v1_signals(run_id,stock_code,side,rank_no,score) VALUES(?,?,?,?,?)", (run_id, "000002", "BUY", 98, 0))
        sid = conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_signals','signal_id'))").fetchone()[0]
        conn.execute("INSERT INTO paper_engine_v1_orders(signal_id,account_id,execute_date,stock_code,side,quantity,status) VALUES(?,?,?,?,?,?,?)", (sid, account_id, execute_date, "000002", "BUY", 1, "FILLED"))
        oid = conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_orders','order_id'))").fetchone()[0]
        conn.execute("""INSERT INTO paper_engine_v1_fills(order_id,account_id,stock_code,side,execute_date,quantity,open_price,fill_price,gross_amount,fee_amount,tax_amount,slippage_amount,cash_delta,position_before_qty,position_after_qty,strategy_reason)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (oid, account_id, "000002", "BUY", execute_date, 1, 100, 100, 100, 0, 0, 0, -100, 0, 1, "missing_snapshot"))

    monkeypatch.setattr(engine, "_execute_orders", corrupt)
    with pytest.raises(AssertionError, match="snapshot position set mismatch"):
        engine.run_day("2026-01-02")
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_runs").fetchone()[0] == 0


def test_run_day_failure_rolls_back_run_and_signals(pg_engine, monkeypatch):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn)
    monkeypatch.setattr(engine, "_assert_invariants", lambda _account_id: (_ for _ in ()).throw(AssertionError("forced")))
    with pytest.raises(AssertionError, match="forced"):
        engine.run_day("2026-01-02")
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_runs").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_signals").fetchone()[0] == 0


def test_actual_bad_fill_is_caught_by_invariant_and_rolled_back(pg_engine):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn)
    result = engine.run_day("2026-01-02")
    account_id = result["account_id"]
    run_id = result["run_id"]
    conn.execute("INSERT INTO paper_engine_v1_signals(run_id,stock_code,side,rank_no,score) VALUES(?,?,?,?,?)", (run_id, "009999", "SELL", 99, 0))
    signal_id = conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_signals','signal_id'))").fetchone()[0]
    conn.execute("INSERT INTO paper_engine_v1_orders(signal_id,account_id,execute_date,stock_code,side,quantity,status) VALUES(?,?,?,?,?,?,?)", (signal_id, account_id, "2026-01-05", "009999", "SELL", 1, "FILLED"))
    order_id = conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_orders','order_id'))").fetchone()[0]
    conn.execute("""INSERT INTO paper_engine_v1_fills(order_id,account_id,stock_code,side,execute_date,quantity,open_price,fill_price,gross_amount,fee_amount,tax_amount,slippage_amount,cash_delta,position_before_qty,position_after_qty,strategy_reason)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (order_id, account_id, "009999", "SELL", "2026-01-05", 1, 100, 100, 100, 0, 0, 0, 100, 0, 0, "bad_fixture"))
    with pytest.raises(AssertionError, match="negative position"):
        engine._assert_invariants(account_id)
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM paper_engine_v1_fills WHERE stock_code='009999'").fetchone()[0] == 0


def test_invalid_account_cannot_be_reused(pg_engine):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn)
    account_id = engine.account("verification")
    conn.execute("INSERT INTO paper_engine_v1_account_events(account_id,event_type) VALUES(?, 'INVALID_LEDGER')", (account_id,))
    conn.commit()
    with pytest.raises(RuntimeError, match="INVALID_LEDGER"):
        engine.account("verification")


def test_account_and_run_reject_changed_engine_hash(pg_engine):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn)
    fp = pe.config_fingerprint(engine.config)
    conn.execute("""INSERT INTO paper_engine_v1_accounts
        (strategy_key,mode,config_fingerprint,engine_version,cost_model_version,initial_cash,strategy_config_json)
        VALUES(?,?,?,?,?,?,CAST(? AS jsonb))""", ("golden_cross", "verification", fp, engine.engine_version,
        engine.cost_model_version, 100000000, '{"engine_code_sha256":"old-hash"}'))
    conn.commit()
    with pytest.raises(RuntimeError, match="engine code hash changed"):
        engine.account("verification")


def test_run_rejects_changed_engine_hash(pg_engine):
    conn, _ = pg_engine
    engine = pe.PaperEngineV1(conn)
    account_id = engine.account("verification")
    signals = pe.generate_signals("golden_cross", "2026-01-02", conn, positions={}, config=engine.config)
    conn.execute("INSERT INTO paper_engine_v1_runs(account_id,mode,as_of_date,next_trade_date,input_fingerprint,engine_version) VALUES(?,?,?,?,?,?)",
                 (account_id, "verification", "2026-01-02", "2026-01-05", pe.verify_signal_input(signals, "2026-01-02"), engine.engine_version))
    run_id = conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_runs','run_id'))").fetchone()[0]
    conn.execute("INSERT INTO paper_engine_v1_run_events(run_id,event_type,detail_json) VALUES(?, 'RUN_STARTED', CAST(? AS jsonb))", (run_id, '{"engine_code_sha256":"old-hash"}'))
    conn.commit()
    with pytest.raises(RuntimeError, match="run engine code hash changed"):
        engine.run_day("2026-01-02")

