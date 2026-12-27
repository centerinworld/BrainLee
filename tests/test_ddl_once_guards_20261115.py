"""Offline regression tests for process-once DDL/PRAGMA guards."""

import ast
import pathlib
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest


ROOT = pathlib.Path(__file__).parents[1]


class FakeConnection:
    def __init__(self, fail_on_call=0):
        self.calls = []
        self.commits = 0
        self.closed = False
        self.fail_on_call = fail_on_call
        self._call_no = 0

    def execute(self, sql, *args):
        self._call_no += 1
        self.calls.append(("execute", sql, args))
        if self._call_no == self.fail_on_call:
            raise RuntimeError("synthetic DDL failure")
        return self

    def executescript(self, sql):
        self._call_no += 1
        self.calls.append(("executescript", sql))
        if self._call_no == self.fail_on_call:
            raise RuntimeError("synthetic DDL failure")
        return self

    def fetchall(self):
        return []

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def _ddl_calls(conn):
    return [c for c in conn.calls if "CREATE TABLE" in c[1] or "CREATE INDEX" in c[1]]


def _pragma_calls(conn, text):
    return [c for c in conn.calls if text in c[1]]


def _run_concurrently(fn, args):
    barrier = threading.Barrier(len(args))

    def invoke(arg):
        barrier.wait()
        return fn(arg)

    with ThreadPoolExecutor(max_workers=len(args)) as pool:
        list(pool.map(invoke, args))


def _assert_once(fn, conn, flag_getter):
    fn(conn)
    first_count = len(_ddl_calls(conn))
    first_commits = conn.commits
    assert first_count > 0
    assert first_commits == 1
    assert flag_getter()
    fn(conn)
    assert len(_ddl_calls(conn)) == first_count
    assert conn.commits == first_commits


def _assert_retry(fn, state, conn_factory, flag_getter):
    broken = conn_factory(fail_on_call=1)
    with pytest.raises(RuntimeError):
        fn(broken)
    assert not flag_getter()
    good = conn_factory()
    fn(good)
    assert flag_getter()
    assert len(_ddl_calls(good)) > 0


def _load_main_us_guard():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename="main.py")
    wanted = {"_ensure_us_tables", "_ensure_us_tables_unlocked"}
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted}
    assert functions.keys() == wanted, "main.py guard function was removed or renamed"
    # Importing main has large application side effects, so compile the exact function
    # source slices from the operating file (not copied/reimplemented test code).
    function_source = "\n\n".join(
        ast.get_source_segment(source, functions[name]) for name in ("_ensure_us_tables", "_ensure_us_tables_unlocked")
    )
    namespace = {
        "_th": threading,
        "_US_TABLES_READY": False,
        "_US_TABLES_LOCK": threading.Lock(),
        "connect_primary_db": lambda timeout: FakeConnection(),
    }
    exec(compile(function_source, "main.py:guards", "exec"), namespace)
    return namespace


def test_main_us_tables_guard_once_and_retry():
    ns = _load_main_us_guard()
    connections = []

    def factory(fail_on_call=0, **_kwargs):
        conn = FakeConnection(fail_on_call)
        connections.append(conn)
        return conn

    ns["connect_primary_db"] = factory
    ns["_ensure_us_tables"]()
    conn = connections[-1]
    assert len(_ddl_calls(conn)) > 0 and conn.commits == 1
    count = len(conn.calls)
    ns["_ensure_us_tables"]()
    assert len(conn.calls) == count
    assert ns["_US_TABLES_READY"] is True

    ns = _load_main_us_guard()
    broken = FakeConnection(fail_on_call=1)
    ns["connect_primary_db"] = lambda **_kwargs: broken
    with pytest.raises(RuntimeError):
        ns["_ensure_us_tables"]()
    assert ns["_US_TABLES_READY"] is False
    good = FakeConnection()
    ns["connect_primary_db"] = lambda **_kwargs: good
    ns["_ensure_us_tables"]()
    assert ns["_US_TABLES_READY"] is True and good.commits == 1

    ns = _load_main_us_guard()
    expected_conn = FakeConnection()
    ns["connect_primary_db"] = lambda **_kwargs: expected_conn
    ns["_ensure_us_tables"]()
    expected_ddl_count = len(_ddl_calls(expected_conn))

    ns = _load_main_us_guard()
    concurrent_conns = [FakeConnection() for _ in range(10)]
    available = iter(concurrent_conns)
    ns["connect_primary_db"] = lambda **_kwargs: next(available)
    _run_concurrently(lambda _unused: ns["_ensure_us_tables"](), list(range(10)))
    assert sum(len(_ddl_calls(c)) for c in concurrent_conns) == expected_ddl_count


def _load_market_indicators_turnover_guard():
    source = (ROOT / "routes/market_indicators.py").read_text(encoding="utf-8")
    tree = ast.parse(source, filename="routes/market_indicators.py")
    function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_ensure_turnover_signal_tables_once"
    )
    # Importing market_indicators would load the full API module and its DB-facing
    function.name = "guard"
    ast.fix_missing_locations(function)
    namespace = {
        "_sl": type("SQLiteCompat", (), {"Connection": object}),
        "_TURNOVER_TABLES_READY": False,
        "_TURNOVER_TABLES_READY_LOCK": threading.Lock(),
        "_ensure_turnover_signal_tables": lambda conn: (
            conn.execute("CREATE TABLE IF NOT EXISTS turnover_breakout_live_log (id INTEGER)"),
            conn.commit(),
        ),
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), "market_indicators.py:guard", "exec"), namespace)
    return namespace


def test_market_indicators_turnover_guard_once_and_retry():
    ns = _load_market_indicators_turnover_guard()
    first = FakeConnection()
    ns["guard"](first)
    assert len(_ddl_calls(first)) == 1
    second = FakeConnection()
    ns["guard"](second)
    assert len(_ddl_calls(second)) == 0
    assert len(_ddl_calls(first)) == 1

    ns = _load_market_indicators_turnover_guard()
    broken = FakeConnection(fail_on_call=1)
    with pytest.raises(RuntimeError):
        ns["guard"](broken)
    assert ns["_TURNOVER_TABLES_READY"] is False
    retry = FakeConnection()
    ns["guard"](retry)
    assert ns["_TURNOVER_TABLES_READY"] is True
    assert len(_ddl_calls(retry)) == 1

    ns = _load_market_indicators_turnover_guard()
    concurrent_conns = [FakeConnection() for _ in range(10)]
    _run_concurrently(ns["guard"], concurrent_conns)
    assert sum(len(_ddl_calls(conn)) for conn in concurrent_conns) == 1


@pytest.mark.parametrize(
    "module_name, guard_name, flag_name",
    [
        ("routes.sector_define", "_ensure_sector_posts_table", "_SECTOR_POSTS_TABLE_READY"),
        ("routes.sector_define", "_ensure_sector_stocks_table", "_SECTOR_STOCKS_TABLE_READY"),
        ("routes.stock_analysis_rs", "_ensure_theme_membership_snapshot", "_THEME_MEMBERSHIP_SNAPSHOT_READY"),
        ("routes.buy_candidates", "_ensure_buy_candidates_schema", "_BUY_CANDIDATES_SCHEMA_READY"),
        ("routes.market_radar", "_ensure_radar_tables", "_RADAR_TABLES_READY"),
    ],
)
def test_connection_guards_once_retry_and_concurrent(module_name, guard_name, flag_name, monkeypatch):
    module = __import__(module_name, fromlist=[guard_name])
    monkeypatch.setattr(module, flag_name, False)
    monkeypatch.setattr(module, guard_name.replace("_ensure", "_") + "_LOCK", threading.Lock(), raising=False)
    lock_name = {
        "_ensure_sector_posts_table": "_SECTOR_POSTS_TABLE_LOCK",
        "_ensure_sector_stocks_table": "_SECTOR_STOCKS_TABLE_LOCK",
        "_ensure_theme_membership_snapshot": "_THEME_MEMBERSHIP_SNAPSHOT_READY_LOCK",
        "_ensure_buy_candidates_schema": "_BUY_CANDIDATES_SCHEMA_LOCK",
        "_ensure_radar_tables": "_RADAR_TABLES_READY_LOCK",
    }[guard_name]
    monkeypatch.setattr(module, lock_name, threading.Lock())
    fn = getattr(module, guard_name)
    conn = FakeConnection()
    _assert_once(fn, conn, lambda: getattr(module, flag_name))

    monkeypatch.setattr(module, flag_name, False)
    broken = FakeConnection(fail_on_call=1)
    with pytest.raises(RuntimeError):
        fn(broken)
    assert getattr(module, flag_name) is False
    retry = FakeConnection()
    fn(retry)
    assert getattr(module, flag_name) is True and retry.commits == 1

    monkeypatch.setattr(module, flag_name, False)
    concurrent_conns = [FakeConnection() for _ in range(10)]
    _run_concurrently(fn, concurrent_conns)
    assert sum(len(_ddl_calls(c)) for c in concurrent_conns) == len(_ddl_calls(conn))


def test_kiwoom_condition_membership_guard_once_retry_and_concurrent(monkeypatch):
    module = __import__("routes.kiwoom", fromlist=["_ensure_condition_membership_table_once"])
    monkeypatch.setattr(module, "_CONDITION_MEMBERSHIP_TABLE_READY", False)
    monkeypatch.setattr(module, "_CONDITION_MEMBERSHIP_TABLE_LOCK", threading.Lock())
    current = {"conn": None}

    class FakeCollector:
        def _ensure_condition_membership_table(self):
            current["conn"].execute("CREATE TABLE IF NOT EXISTS condition_membership (id INTEGER)")
            current["conn"].commit()

    monkeypatch.setattr(module, "KiwoomCollector", FakeCollector)
    fn = module._ensure_condition_membership_table_once
    current["conn"] = FakeConnection()
    fn()
    assert module._CONDITION_MEMBERSHIP_TABLE_READY and current["conn"].commits == 1
    calls = len(current["conn"].calls)
    fn()
    assert len(current["conn"].calls) == calls

    monkeypatch.setattr(module, "_CONDITION_MEMBERSHIP_TABLE_READY", False)
    broken = FakeConnection(fail_on_call=1)
    current["conn"] = broken
    with pytest.raises(RuntimeError):
        fn()
    assert not module._CONDITION_MEMBERSHIP_TABLE_READY
    current["conn"] = FakeConnection()
    fn()
    assert module._CONDITION_MEMBERSHIP_TABLE_READY

    monkeypatch.setattr(module, "_CONDITION_MEMBERSHIP_TABLE_READY", False)
    concurrent_conns = [FakeConnection() for _ in range(10)]
    available = iter(concurrent_conns)
    class ConcurrentFakeCollector:
        def __init__(self):
            self.conn = next(available)

        def _ensure_condition_membership_table(self):
            self.conn.execute("CREATE TABLE IF NOT EXISTS condition_membership (id INTEGER)")
            self.conn.commit()

    monkeypatch.setattr(module, "KiwoomCollector", ConcurrentFakeCollector)
    _run_concurrently(lambda _unused: fn(), list(range(10)))
    assert sum(len(_ddl_calls(c)) for c in concurrent_conns) == 1


def test_market_radar_overnight_pragma_guard_once_retry_and_concurrent(monkeypatch):
    module = __import__("routes.market_radar", fromlist=["_compute_sector_us_overnight_signals"])
    fn = module._compute_sector_us_overnight_signals
    monkeypatch.setattr(module, "_SECTOR_LEADLAG_DEFS", {})
    monkeypatch.setattr(module, "_SECTOR_US_OVERNIGHT_PRAGMA_READY", False)
    monkeypatch.setattr(module, "_SECTOR_US_OVERNIGHT_PRAGMA_READY_LOCK", threading.Lock())
    current = {"conn": None}

    def db():
        return current["conn"]

    monkeypatch.setattr(module, "_db", db)
    current["conn"] = FakeConnection()
    fn()
    assert module._SECTOR_US_OVERNIGHT_PRAGMA_READY
    initial_count = len(_pragma_calls(current["conn"], "PRAGMA journal_mode=WAL"))
    fn()
    assert len(_pragma_calls(current["conn"], "PRAGMA journal_mode=WAL")) == initial_count

    monkeypatch.setattr(module, "_SECTOR_US_OVERNIGHT_PRAGMA_READY", False)
    concurrent_conns = [FakeConnection() for _ in range(10)]
    available = iter(concurrent_conns)
    monkeypatch.setattr(module, "_db", lambda: next(available))
    _run_concurrently(lambda _unused: fn(), list(range(10)))
    assert sum(len(_pragma_calls(c, "PRAGMA journal_mode=WAL")) for c in concurrent_conns) == 1

    monkeypatch.setattr(module, "_SECTOR_US_OVERNIGHT_PRAGMA_READY", False)
    broken = FakeConnection(fail_on_call=1)
    current["conn"] = broken
    monkeypatch.setattr(module, "_db", db)
    with pytest.raises(RuntimeError):
        fn()
    assert not module._SECTOR_US_OVERNIGHT_PRAGMA_READY
    current["conn"] = FakeConnection()
    fn()
    assert module._SECTOR_US_OVERNIGHT_PRAGMA_READY
