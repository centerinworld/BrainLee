"""거래상태 반영이 과거 이력을 덮어쓰지 않는지 확인한다 (2026-12-27).

10/26 반영 스크립트는 상장일부터 이어지는 한 행의 is_tradable 을 0으로 바꿔, 나중에 정지·상폐된 88개 종목이
과거 백테스트 종목군에서도 빠졌다. 상태가 바뀐 날에서 구간을 나눠야 한다.
"""
import ast
import sqlite3
from pathlib import Path

from scripts.review.apply_master_status_20261027 import apply_master_transition, transition_boundary

ROOT = Path(__file__).resolve().parents[1]


def _master():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """CREATE TABLE security_master_history(stock_code TEXT, effective_from TEXT, effective_to TEXT,
           stock_name TEXT, market TEXT, security_type TEXT, is_etf_etn INTEGER, is_tradable INTEGER,
           interval_quality TEXT, source TEXT, source_note TEXT, updated_at TEXT,
           PRIMARY KEY(stock_code, effective_from))""")
    return conn


def _row(conn, effective_from="1976-12-17", tradable=1):
    row = ("001570", effective_from, None, "금양", "KOSPI", "주권", 0, tradable,
           "official_krx_daily", "KRX_OPEN_API", "", None)
    conn.execute("INSERT INTO security_master_history VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", row)
    return row


def _tradable_on(conn, day):
    return [r[0] for r in conn.execute(
        """SELECT is_tradable FROM security_master_history WHERE stock_code='001570'
           AND effective_from<=? AND (effective_to IS NULL OR ?<effective_to)""", (day, day))]


def test_halt_keeps_history_tradable_before_the_boundary():
    conn = _master()
    current = _row(conn)

    apply_master_transition(conn, current, 0, "2026-05-21", "2026-10-26 23:00:00")

    assert _tradable_on(conn, "2023-02-28") == [1]
    assert _tradable_on(conn, "2026-05-20") == [1]
    assert _tradable_on(conn, "2026-05-21") == [0]
    assert conn.execute("SELECT count(*) FROM security_master_history WHERE effective_to IS NULL").fetchone()[0] == 1


def test_resumption_keeps_the_halted_interval_untradable():
    conn = _master()
    current = _row(conn, effective_from="2026-05-21", tradable=0)

    apply_master_transition(conn, current, 1, "2026-07-01", "2026-07-01 18:00:00")

    assert _tradable_on(conn, "2026-06-01") == [0]
    assert _tradable_on(conn, "2026-07-01") == [1]


def test_boundary_at_or_before_interval_start_updates_in_place():
    conn = _master()
    current = _row(conn, effective_from="2026-05-21", tradable=1)

    apply_master_transition(conn, current, 0, "2026-05-21", "x")

    assert conn.execute("SELECT count(*) FROM security_master_history").fetchone()[0] == 1
    assert _tradable_on(conn, "2026-06-01") == [0]


def test_status_after_the_listing_already_ended_changes_nothing():
    conn = _master()
    current = _row(conn)
    conn.execute("UPDATE security_master_history SET effective_to='2025-01-02'")
    current = current[:2] + ("2025-01-02",) + current[3:]

    assert apply_master_transition(conn, current, 0, "2026-10-26", "x") is False
    assert _tradable_on(conn, "2024-06-01") == [1]


def test_halt_boundary_is_the_day_after_last_traded_volume_when_earlier():
    # 상태 시작일이 수집일(10/26)로 채워진 경우에도 실제 거래가 끊긴 다음 날부터 막는다.
    assert transition_boundary(0, "2026-10-26", "2026-05-20", "2026-10-26") == "2026-05-21"
    assert transition_boundary(0, "2025-03-14", "2025-04-02", "2026-10-26") == "2025-03-14"
    assert transition_boundary(1, "2026-07-01", "2026-12-24", "2026-12-27") == "2026-07-01"
    assert transition_boundary(0, None, None, "2026-10-26") == "2026-10-26"


def test_every_paper_strategy_can_be_rerun_by_the_weekly_job():
    def literal_keys(path, name):
        for node in ast.walk(ast.parse((ROOT / path).read_text(encoding="utf-8"))):
            targets = getattr(node, "targets", None) or [getattr(node, "target", None)]
            if any(getattr(t, "id", None) == name for t in targets) and isinstance(node.value, ast.Dict):
                return {k.value for k in node.value.keys}
        raise AssertionError(f"{name} not found in {path}")

    paper = literal_keys("routes/trend.py", "STRATEGY_CENTER_PAPER_ENGINES")
    rerunnable = literal_keys("scripts/rerun_selected_after_price_repair.py", "FUNCTIONS")

    assert paper - rerunnable == set()


def test_repair_restores_the_erased_history_and_keeps_today_untradable():
    from scripts.ops.repair_master_history_20261227 import split_erased_history

    conn = _master()
    current = _row(conn, tradable=0)

    assert split_erased_history(conn, current, "2026-05-21", "x") is True
    assert _tradable_on(conn, "2023-02-28") == [1]
    assert _tradable_on(conn, "2026-12-27") == [0]


def test_repair_leaves_rows_without_earlier_history_alone():
    from scripts.ops.repair_master_history_20261227 import split_erased_history

    conn = _master()
    current = _row(conn, effective_from="2026-05-21", tradable=0)

    assert split_erased_history(conn, current, "2026-05-21", "x") is False
    assert _tradable_on(conn, "2026-06-01") == [0]
