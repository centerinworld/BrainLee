from __future__ import annotations

import gzip
import json

from collectors.kiwoom_foreign_limit_daily import classify_response, collect_one


def payload(dt="20261030", **overrides):
    row = {"dt": dt, "close_pric": "70000", "chg_qty": "100", "poss_stkcnt": "200", "wght": "3.2", "limit_exh_rt": "12.5"}
    row.update(overrides)
    return {"stk_frgnr": [row]}


def test_complete_response_is_accepted():
    status, rows = classify_response(payload(), "20261030")
    assert status == "COMPLETE"
    assert len(rows) == 1


def test_no_data_response_is_not_retried_and_is_saved(tmp_path):
    calls = []

    def request(_code):
        calls.append(1)
        return {"stk_frgnr": []}

    result = collect_one("005930", "20261030", "run-1", request, raw_root=tmp_path)
    assert result["status"] == "NO_DATA"
    assert len(calls) == 1
    paths = sorted(tmp_path.joinpath("20261030").glob("*.json.gz"))
    assert len(paths) == 1
    with gzip.open(paths[0], "rt", encoding="utf-8") as stream:
        assert json.load(stream)["status"] == "NO_DATA"


def test_same_date_insert_is_idempotent(tmp_path):
    class Cursor:
        rowcount = 1

    class Conn:
        def __init__(self):
            self.calls = 0
        def execute(self, *_args):
            self.calls += 1
            return Cursor()

    conn = Conn()
    result = collect_one("005930", "20261030", "run-1", lambda _code: payload(), raw_root=tmp_path, conn=conn, dry_run=False)
    assert result["status"] == "COMPLETE"
    assert result["inserted"] is True
    assert conn.calls == 1

