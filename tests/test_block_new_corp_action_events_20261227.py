"""엔진은 기본으로 corporate_action_events에 아무것도 쓰지 않고, 막은 새 사건을 파일로 남긴다 (2026-12-27 사용자 결정)."""
import csv, sqlite3, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_corporate_action_adjustment_engine as E  # noqa: E402

COLS = ("stock_code,event_date,event_type,old_shares,new_shares,share_ratio,backward_price_factor,evidence_report_name,"
        "evidence_rcept_no,evidence_url,source,confidence,adjustment_status,note,created_at,updated_at")


def ev(code, day, status="factor_confirmed", factor=.5, at="new"):
    return (code, day, "stock_split", 100, 200, 2.0, factor, "주식분할결정", "R1", "u", "stock_price_daily_shares+DART", .9, status, "n", at, at)


@pytest.fixture
def db():
    c = sqlite3.connect(":memory:")
    c.execute(f"CREATE TABLE corporate_action_events (id INTEGER PRIMARY KEY, {COLS}, UNIQUE(stock_code,event_date,event_type))")
    c.execute(f"INSERT INTO corporate_action_events ({COLS}) VALUES ({','.join('?' * 16)})", ev("A", "2026-01-05", "review_required", None, "old"))
    return c


def rows(c):
    return c.execute("SELECT * FROM corporate_action_events ORDER BY id").fetchall()


def test_default_writes_nothing_and_lists_blocked(db, tmp_path):
    before = rows(db)
    got = E.save_events(db, [ev("A", "2026-01-05"), ev("B", "2026-01-06"), ev("B", "2026-01-06")], out_dir=tmp_path)
    assert rows(db) == before
    assert got["new_events_blocked"] == 1 and got["events_written"] == 0
    listed = list(csv.DictReader(open(got["blocked_list"], encoding="utf-8-sig")))
    assert [(r["stock_code"], r["event_date"], r["adjustment_status"]) for r in listed] == [("B", "2026-01-06", "factor_confirmed")]


def test_list_file_failure_does_not_fail_the_job(db, tmp_path):
    (tmp_path / "f").write_text("x")
    got = E.save_events(db, [ev("B", "2026-01-06")], out_dir=tmp_path / "f" / "sub")
    assert got["new_events_blocked"] == 1 and got["blocked_list"] is None and len(rows(db)) == 1


def test_explicit_option_writes(db, tmp_path):
    got = E.save_events(db, [ev("A", "2026-01-05"), ev("B", "2026-01-06")], write=True, out_dir=tmp_path)
    assert got["new_events_blocked"] == 0 and got["events_written"] == 2 and len(rows(db)) == 2


def test_unchanged_rows_are_not_rewritten(db, tmp_path):
    same = ev("A", "2026-01-05", "review_required", None, "later")  # 시각만 다르다
    before = rows(db)
    assert E.save_events(db, [same, ev("B", "2026-01-06")], write=True, out_dir=tmp_path)["events_written"] == 1
    assert rows(db)[:1] == before and len(rows(db)) == 2


def test_audited_rows_are_not_overwritten(db, tmp_path):
    db.execute("UPDATE corporate_action_events SET adjustment_status='superseded', note='n | factor_audit_20261227'")
    before = rows(db)
    E.save_events(db, [ev("A", "2026-01-05")], write=True, out_dir=tmp_path)
    assert rows(db) == before


@pytest.mark.parametrize("argv,expected", [([], False), (["--write-events"], True)])
def test_cli_default_is_blocked(monkeypatch, argv, expected):
    seen = {}

    class C:
        def execute(self, *_): pass
        def close(self): pass
    monkeypatch.setattr(E, "connect_primary_db", lambda **_: C())
    monkeypatch.setattr(E, "build", lambda conn, dry_run=False, write_events=False: seen.update(w=write_events) or {})
    monkeypatch.setattr(sys, "argv", ["engine", *argv])
    E.main()
    assert seen["w"] is expected
