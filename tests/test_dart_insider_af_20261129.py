from __future__ import annotations

import json

import db_compat
from collectors import dart_insider_collector as collector


def test_iso_date_normalizes_dart_compact_date():
    assert collector._iso_date("20261125") == "2026-11-25"
    assert collector._iso_date("2026-11-25") == "2026-11-25"


def test_glob_character_classes_and_negation_are_postgres_safe():
    sql = db_compat.translate_sqlite_sql(
        "SELECT * FROM t WHERE period_ym GLOB '20[0-9][0-9]-[0-1][0-9]' "
        "AND hs_code NOT GLOB '*[^0-9]*'"
    )
    assert "GLOB" not in sql
    assert "period_ym ~ '^20[0-9][0-9]\\-[0-1][0-9]$'" in sql
    assert "hs_code !~ '^.*[^0-9].*$'" in sql


def test_bulk_collector_paginates_and_dry_run_does_not_write(monkeypatch):
    class Conn:
        def __init__(self):
            self.writes = 0
        def execute(self, sql, params=()):
            if sql.startswith("PRAGMA"):
                return self
            if "COUNT(*)" in sql:
                return self
            self.writes += 1
            return self
        def fetchall(self):
            return []
        def fetchone(self):
            return (0, 0)
        def commit(self):
            self.writes += 100
        def close(self):
            pass

    conn = Conn()
    monkeypatch.setattr(collector, "connect_primary_db", lambda **_: conn)
    monkeypatch.setattr(collector, "_get_corp_map", lambda: {"172670": "C172670"})
    monkeypatch.setattr(collector, "KEYS", ["k"])

    class Response:
        def __init__(self, page):
            self.page = page
        def json(self):
            item = {
                "rcept_no": f"R{self.page}", "rcept_dt": "20261125",
                "corp_code": "C172670", "corp_name": "에이엘티",
                "repror": "천병태", "isu_exctv_ofcps": "대표이사",
                "sp_stock_lmp_cnt": "100", "sp_stock_lmp_irds_cnt": "10",
                "sp_stock_lmp_irds_rate": "1.0",
            }
            return {"status": "000", "page_no": self.page, "page_count": 1,
                    "total_count": 2, "list": [item]}

    calls = []
    def get(_url, params, timeout):
        calls.append(params["page_no"])
        return Response(params["page_no"])
    monkeypatch.setattr(collector.requests, "get", get)

    result = collector.collect_insider_holdings_bulk(
        stock_codes=["172670"], bgn_de="20261101", end_de="20261130", dry_run=True
    )
    assert calls == [1, 2]
    assert result["candidates"] == 2
    assert result["inserted"] == 0
    assert conn.writes == 0


def test_clean_num_strips_commas_and_percent():
    from collectors.dart_insider_collector import _clean_num
    assert _clean_num("2,857") == 2857.0
    assert _clean_num("-1,000") == -1000.0
    assert _clean_num("0.5%") == 0.5
    assert _clean_num("-") is None and _clean_num(None) is None and _clean_num("x") is None
