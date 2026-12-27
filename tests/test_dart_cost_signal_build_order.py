"""DART원가재고 잡: 시그널 재빌드가 수집 전에도 실행되어야 하고(수집 중단 시 stale 방지),
재빌드는 원본이 불완전하면 기존 신호를 지우지 않아야 한다."""
import sqlite3
import sys
import types

import pytest

import scheduler
from scripts import build_inventory_sales_signals as bis


def _fake_collector(monkeypatch, calls, impl):
    mod = types.ModuleType("collectors.dart_cost_collector")

    def _collect(**kw):
        calls.append(("collect", None))
        return impl()

    mod.collect_cost_quarterly = _collect
    monkeypatch.setitem(sys.modules, "collectors.dart_cost_collector", mod)


def _fake_self(calls):
    return types.SimpleNamespace(
        _build_inventory_sales_signals=lambda y, phase: calls.append(("build", phase))
    )


def test_build_runs_before_and_after_collect(monkeypatch):
    calls = []
    _fake_collector(monkeypatch, calls, lambda: {"ok": 1})
    scheduler.CollectionScheduler._job_dart_cost(_fake_self(calls))
    assert calls == [("build", "수집 전"), ("collect", None), ("build", "수집 후")]


def test_build_before_survives_collect_failure(monkeypatch):
    calls = []

    def boom():
        raise RuntimeError("interrupted")

    _fake_collector(monkeypatch, calls, boom)
    with pytest.raises(RuntimeError):
        scheduler.CollectionScheduler._job_dart_cost(_fake_self(calls))
    assert calls == [("build", "수집 전"), ("collect", None)]


def test_helper_swallows_subprocess_failure_and_passes_args(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return types.SimpleNamespace(returncode=1, stdout="", stderr="x")

    import subprocess

    monkeypatch.setattr(subprocess, "run", fake_run)
    scheduler.CollectionScheduler._build_inventory_sales_signals(object(), 2026, "수집 전")
    assert seen["cmd"][-2:] == ["--since-year", "2020"]
    assert seen["kw"]["timeout"] == 900


def test_rewrite_guard_thresholds():
    assert bis.rewrite_is_safe(0, 0)
    assert not bis.rewrite_is_safe(100, 0)
    assert not bis.rewrite_is_safe(100, 79)
    assert bis.rewrite_is_safe(100, 80)
    assert bis.rewrite_is_safe(100, 120)


def test_write_rows_refuses_to_blank_existing():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE inventory_sales_signals (fiscal_year INTEGER, x TEXT)")
    conn.executemany("INSERT INTO inventory_sales_signals VALUES (2024, 'a')", [()] * 10)
    with pytest.raises(RuntimeError):
        bis.write_rows(conn, [], 2020)
    assert conn.execute("SELECT COUNT(*) FROM inventory_sales_signals").fetchone()[0] == 10


def _mk_row(code, year, q=1):
    keys = [
        "stock_code", "stock_name", "market", "sector_large", "fiscal_year", "fiscal_quarter", "fs_div",
        "inventory_krw", "revenue", "order_backlog_krw", "order_contracts_krw",
        "inventory_to_revenue_pct", "inventory_qoq_pct", "inventory_yoy_pct",
        "revenue_qoq_pct", "revenue_yoy_pct", "backlog_qoq_pct", "contract_qoq_pct",
        "signal_type", "signal_score", "risk_score", "signal_label", "quality_flag",
    ]
    row = {k: None for k in keys}
    row.update(stock_code=code, stock_name="n", fiscal_year=year, fiscal_quarter=q, fs_div="CFS",
               signal_score=0, risk_score=0, quality_flag="ok", source={})
    return row


def _mem_conn():
    conn = sqlite3.connect(":memory:")
    bis.init_tables(conn)
    return conn


def test_write_rows_first_run_succeeds_even_with_zero_rows():
    conn = _mem_conn()
    bis.write_rows(conn, [], 2020)  # existing=0 -> 허용
    bis.write_rows(conn, [_mk_row("000001", 2024)], 2020)
    assert conn.execute("SELECT COUNT(*) FROM inventory_sales_signals").fetchone()[0] == 1


def test_write_rows_exactly_80_percent_rewrites_and_scope_is_since_year():
    conn = _mem_conn()
    old = [_mk_row(f"{i:06d}", 2024) for i in range(10)] + [_mk_row("999999", 2018)]
    bis.write_rows(conn, old, 0)
    # 2018 행은 since_year=2020 범위 밖: 기존 카운트(10)에 포함되면 안 되고 삭제되면 안 된다.
    new = [_mk_row(f"{i:06d}", 2024) for i in range(8)]  # 8/10 = 정확히 80%
    bis.write_rows(conn, new, 2020)
    rows = conn.execute("SELECT fiscal_year, COUNT(*) FROM inventory_sales_signals GROUP BY 1 ORDER BY 1").fetchall()
    assert rows == [(2018, 1), (2024, 8)]


def test_main_propagates_guard_failure(monkeypatch):
    class _Conn:
        def close(self):
            pass

    import contextlib

    monkeypatch.setattr(bis, "connect", lambda: _Conn())
    monkeypatch.setattr(bis, "build_rows", lambda conn, y: [])
    monkeypatch.setattr(bis, "init_tables", lambda conn: None)
    monkeypatch.setattr(bis, "stock_db_write_lock", lambda *a, **k: contextlib.nullcontext(True))

    def _raise(conn, rows, y):
        raise RuntimeError("guard")

    monkeypatch.setattr(bis, "write_rows", _raise)
    monkeypatch.setattr(sys, "argv", ["x"])
    with pytest.raises(RuntimeError):
        bis.main()
