import sqlite3
from datetime import date, datetime

from scripts.ops import data_health_watchdog as w


def _trading(d):          # 주말만 휴장
    return d.weekday() < 5


def test_expected_session_before_and_after_ready_hour():
    # 2026-11-21 토요일 → 직전 금요일(11-20)
    assert w.expected_kr_session(datetime(2026, 11, 21, 21, 0), _trading) == date(2026, 11, 20)
    # 평일 20시 전엔 전 거래일, 이후엔 당일
    assert w.expected_kr_session(datetime(2026, 11, 20, 15, 0), _trading) == date(2026, 11, 19)
    assert w.expected_kr_session(datetime(2026, 11, 20, 20, 30), _trading) == date(2026, 11, 20)
    assert w.expected_kr_session(datetime(2026, 11, 20, 19, 45), _trading) == date(2026, 11, 20)   # 감시 시각(19:45)은 당일 기준
    assert w.expected_kr_session(datetime(2026, 11, 20, 19, 20), _trading) == date(2026, 11, 19)
    # 월요일 아침 → 금요일
    assert w.expected_kr_session(datetime(2026, 11, 23, 9, 0), _trading) == date(2026, 11, 20)


def test_classify_eco_by_frequency_and_missing_and_quarters():
    today = date(2026, 11, 21)
    rows = [("D1", "일별", "D", "2026-11-20"), ("D2", "일별멈춤", "D", "2026-06-30"),
            ("M1", "월별정상", "M", "2026-10-01"), ("M2", "월별멈춤", "M", "2026-04-01"),
            ("Q1", "분기정상", "Q", "2026-Q3"), ("Q2", "분기멈춤", "Q", "2025-12-31"),
            ("X", "데이터없음", "M", None)]
    stale = {s["code"] for s in w.classify_eco(rows, today)}
    assert stale == {"D2", "M2", "Q2", "X"}
    # 월별 지표: 직전 공표월(1일 기준)이 81일 전이어도 한국은행 공표 지연 범위(100일)면 정상, 연 1회 지표는 400일까지 허용
    ok = w.classify_eco([("M3", "무역", "M", "2026-09-01"), ("GNI_PER_CAPITA", "GNI", "Q", "2025-12-31")], today)
    assert ok == []


def test_key_indicator_news_warns_for_missing_or_older_than_three_days(tmp_path):
    db_path = tmp_path / "ceo_briefing.db"
    conn = sqlite3.connect(db_path)
    conn.execute("""CREATE TABLE feed_items (
        feed_type TEXT, article_published_at TEXT, published_at TEXT
    )""")
    conn.executemany("INSERT INTO feed_items VALUES (?, ?, ?)", [
        ("company", "2026-11-22T08:00:00+00:00", "2026-11-22T08:00:00+00:00"),
        ("competitor", "2026-11-18T08:00:00+00:00", "2026-11-18T08:00:00+00:00"),
        ("government", None, "2026-11-21T08:00:00+00:00"),
    ])
    conn.commit()
    conn.close()

    findings = w.check_key_indicator_news(datetime(2026, 11, 22, 12, 0), db_path)
    assert len(findings) == 1
    assert findings[0]["id"] == "key_indicator_news"
    assert findings[0]["severity"] == "warn"
    assert {item["feed_type"] for item in findings[0]["items"]} == {"competitor", "global_intelligence"}


def test_key_indicator_news_accepts_either_timestamp_column(tmp_path):
    db_path = tmp_path / "ceo_briefing.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE feed_items (feed_type TEXT, article_published_at TEXT, published_at TEXT)")
    conn.executemany("INSERT INTO feed_items VALUES (?, ?, ?)", [
        ("company", None, "2026-11-22"),
        ("competitor", "2026-11-22", None),
        ("government", "2026-11-22", None),
        ("global_intelligence", None, "2026-11-22"),
    ])
    conn.commit()
    conn.close()
    assert w.check_key_indicator_news(datetime(2026, 11, 22, 12, 0), db_path) == []


def test_summarize_job_runs_latest_only_and_severity():
    runs = [
        {"job": "A", "status": "failed", "started_at": "2026-11-20T10:00", "error": "boom", "subprocess_failures": None, "datasets": None},
        {"job": "A", "status": "success", "started_at": "2026-11-21T10:00", "error": None, "subprocess_failures": None, "datasets": None},   # 복구됨
        {"job": "B", "status": "success_with_warning", "started_at": "2026-11-21T09:00", "error": None,
         "subprocess_failures": ["rc=1 script.py"], "datasets": None},                                    # 하위 스크립트 실패 → fail
        {"job": "C", "status": "interrupted", "started_at": "2026-11-21T19:33", "error": "scheduler_restarted", "subprocess_failures": None, "datasets": None},
        {"job": "D", "status": "success_with_warning", "started_at": "2026-11-21T08:00", "error": None, "subprocess_failures": None,
         "datasets": [{"label": "고용보험", "status": "stale"}, {"label": "ok", "status": "healthy"}]},
        {"job": "E", "status": "success", "started_at": "2026-11-21T08:00", "error": None, "subprocess_failures": None, "datasets": None},
    ]
    got = {i["job"]: i for i in w.summarize_job_runs(runs)}
    assert set(got) == {"B", "C", "D"}
    assert got["B"]["severity"] == "fail" and got["C"]["severity"] == "warn" and got["C"]["status"] == "interrupted"
    assert got["D"]["severity"] == "warn" and "고용보험" in got["D"]["detail"]


def test_finding_truncates_items():
    f = w.finding("x", "fail", "t", "d", list(range(100)))
    assert len(f["items"]) == 30 and f["severity"] == "fail"


def test_audit_exit_with_issues_is_data_issue_only_with_job_name_and_fresh_report(tmp_path, monkeypatch):
    import json, os, time
    rep = tmp_path / "latest_integrity.json"
    rep.write_text(json.dumps({"I1": {"pass": False, "count": 2}, "I2": {"pass": True, "count": 0}}))
    monkeypatch.setitem(w.DATA_ISSUE_JOBS, "재무무결성일일", rep)
    start = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 5))
    base = {"status": "failed", "started_at": start, "error": "daily financial integrity audit failed: 1",
            "subprocess_failures": None, "datasets": None}
    got = {i["job"]: i for i in w.summarize_job_runs([
        {**base, "job": "재무무결성일일"},
        {**base, "job": "다른잡"},                                           # 잡 이름이 다르면 하향 불가
        {**base, "job": "재무무결성일일2", "error": "Traceback ... boom"},     # 크래시 문구면 실패
    ])}
    assert got["재무무결성일일"]["status"] == "data_issues" and got["재무무결성일일"]["severity"] == "warn"
    assert got["다른잡"]["severity"] == "fail" and got["재무무결성일일2"]["severity"] == "fail"
    # 리포트가 없거나 오래됐거나, 통과만 있으면 계속 실패로 센다
    rep.write_text(json.dumps({"I1": {"pass": True}}))
    assert w.summarize_job_runs([{**base, "job": "재무무결성일일"}])[0]["severity"] == "fail"
    rep.write_text(json.dumps({"I1": {"pass": False}}))
    os.utime(rep, (time.time() - 7200, time.time() - 7200))
    assert w.summarize_job_runs([{**base, "job": "재무무결성일일"}])[0]["severity"] == "fail"
    rep.unlink()
    assert w.summarize_job_runs([{**base, "job": "재무무결성일일"}])[0]["severity"] == "fail"


def test_kr_price_halted_query_excludes_future_trade_rows(monkeypatch):
    class Cursor:
        def __init__(self, conn):
            self.conn = conn
            self.rows = []

        def execute(self, sql, params=()):
            if "FROM stock_universe" in sql and "market_cap" in sql:
                self.rows = [("000001", "A", 100)]
            elif "SELECT DISTINCT stock_code FROM price_history" in sql:
                self.rows = []
            elif "SELECT stock_code FROM stock_universe" in sql:
                self.rows = [("000001",)]
            elif "MAX(CASE WHEN volume>0 THEN date END)" in sql:
                self.conn.halted_params = params
                self.rows = [] if "date < ?" in sql else [("000001", "2026-12-01")]
            return self

        def fetchall(self):
            return self.rows

    class Conn:
        halted_params = None
        def cursor(self):
            return Cursor(self)
        def rollback(self):
            pass

    monkeypatch.setattr(w, "expected_kr_session", lambda now, fn: date(2026, 11, 20))
    result = w.check_kr_price(Conn(), datetime(2026, 11, 20, 20, 0))
    assert result and result[0]["id"] == "kr_price_halted"
