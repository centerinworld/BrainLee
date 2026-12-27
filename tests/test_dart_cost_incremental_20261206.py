"""DART원가재고: 트랜잭션을 연 채 문서를 받지 않고, 이미 적재한 공시는 다시 받지 않는다."""
from collectors import dart_cost_collector as cc


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class _Conn:
    def __init__(self, stored):
        self.stored, self.open_txn, self.log = stored, False, []

    def execute(self, sql, params=()):
        self.open_txn = True
        self.log.append(" ".join(sql.split())[:40])
        return _Cursor(self.stored if "source_rcept_no,parser_version" in sql else [])

    def commit(self):
        self.open_txn = False

    rollback = commit

    def close(self):
        pass


def _cand(code, rno):
    return {"stock_code": code, "rcept_no": rno, "report_nm": "사업보고서", "rcept_dt": "20260320",
            "corp_name": code, "fiscal_year": 2025, "fiscal_quarter": 4}


def test_skips_same_filing_and_never_fetches_inside_a_transaction(monkeypatch):
    conn = _Conn([
        ("000001", 2025, 4, "r1", "cost_v2"),
        ("000002", 2025, 4, "r2", "cost_v2+depunit_20261002"),
        ("000003", 2025, 4, "old", "cost_v2"),
        ("000004", 2025, 4, "r4", "cost_v1"),
    ])
    fetched = []

    def _fetch(rno):
        assert not conn.open_txn, "fetch inside an open transaction"
        fetched.append(rno)
        return ""

    monkeypatch.setattr(cc, "_ensure_table", lambda: None)
    monkeypatch.setattr(cc, "_candidate_disclosures",
                        lambda *a: [_cand(f"00000{n}", f"r{n}") for n in range(1, 6)])
    monkeypatch.setattr(cc, "connect_stock_db", lambda **kw: conn)
    monkeypatch.setattr(cc, "_fetch_document_with_key_rotation", _fetch)

    stats = cc.collect_cost_quarterly(2021, 2026)

    assert fetched == ["r3", "r4", "r5"]  # new filing, older parser, no row
    assert stats["skipped_already_collected"] == 2 and stats["errors"] == 0
