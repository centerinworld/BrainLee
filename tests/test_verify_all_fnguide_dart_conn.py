"""FnGuide 전종목 검증: 네트워크 호출 전에 트랜잭션을 끝내고, 종목마다 커밋하며, 연결이 끊기면 새로 연다."""
from scripts import verify_all_fnguide_dart_20260809 as v


class _Cur:
    def __init__(self, rows): self.rows = rows
    def fetchall(self): return self.rows
    def fetchone(self): return (None,)


class _Conn:
    def __init__(self, events, codes):
        self.events, self.codes = events, codes

    def execute(self, sql, params=()):
        self.events.append("select_codes" if "stock_universe" in sql else "sql")
        return _Cur([(c,) for c in self.codes])

    def commit(self): self.events.append("commit")
    def rollback(self): self.events.append("rollback")
    def close(self): self.events.append("close")


def test_commit_before_each_network_fetch_and_after_each_code(monkeypatch):
    ev = []
    monkeypatch.setattr(v, "fetch_fnguide_all", lambda code, rt, annual_only=True: (ev.append("fetch:" + code), {"annual": {}})[1])
    v.run_verify_sweep(limit=2, conn=_Conn(ev, ["000001", "000002"]))
    # 네트워크 직전 commit, 종목 처리 뒤 commit
    for code in ("000001", "000002"):
        i = ev.index("fetch:" + code)
        assert ev[i - 1] == "commit" and ev[i + 1] == "commit"


def test_connection_loss_reopens_connection(monkeypatch):
    ev = []
    opened = []

    def fake_conn():
        opened.append(1)
        return _Conn(ev, ["000003"])
    monkeypatch.setattr(v, "_conn", fake_conn)
    calls = {"n": 0}

    def fetch(code, rt, annual_only=True):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the connection is lost")
        return {"annual": {}}
    monkeypatch.setattr(v, "fetch_fnguide_all", fetch)
    # 같은 종목 2개를 대상으로(own_conn 경로): 첫 호출은 연결 끊김 → 새 연결
    monkeypatch.setattr(_Conn, "execute", lambda self, sql, params=(): (ev.append("sql"), _Cur([("000003",), ("000004",)]))[1])
    res = v.run_verify_sweep(limit=2)
    assert res["stats"]["errors"] == 1 and len(opened) == 2 and "close" in ev


def test_injected_connection_loss_aborts_cleanly_without_raising(monkeypatch):
    ev = []
    monkeypatch.setattr(v, "fetch_fnguide_all", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the connection is lost")))
    c = _Conn(ev, ["000001", "000002", "000003"])
    res = v.run_verify_sweep(limit=3, conn=c)
    assert res["stats"]["errors"] == 1                 # 첫 종목에서 중단(나머지에 쓰지 않음)
    assert "fetch" not in ev and ev.count("close") == 0   # 주입된 연결은 닫지 않는다


def test_year_unit_commit_semantics_partial_failure_keeps_committed_years(monkeypatch):
    """cross_validate_annual 은 연도마다 커밋한다(실제 구현과 동일하게 스텁도 commit). 둘째 연도에서 실패해도 첫 연도 결과는 유지·집계되고 미커밋분만 롤백."""
    ev = []
    monkeypatch.setattr(v, "fetch_fnguide_all", lambda code, rt, annual_only=True: {"annual": {2024: {}, 2025: {}}, "source_url": "u"})
    n = {"k": 0}

    def save(conn, code, yr, *a, **k):
        n["k"] += 1
        if n["k"] == 2:                                # 000001 의 두 번째 연도 저장 중 실패
            raise ValueError("bad year")
        return 1

    def cross(conn, code, rt, yr, yd, snap):
        conn.commit()                                  # 실제 함수와 같은 연도 단위 커밋
        return "verified"
    monkeypatch.setattr(v, "save_snapshot", save)
    monkeypatch.setattr(v, "cross_validate_annual", cross)
    res = v.run_verify_sweep(limit=2, conn=_Conn(ev, ["000001", "000002"]))
    assert res["stats"]["errors"] == 1 and "rollback" in ev
    assert res["stats"]["verified"] == 3               # 000001 첫 연도(커밋됨) + 000002 두 연도
