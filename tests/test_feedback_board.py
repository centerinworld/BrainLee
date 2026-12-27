import pytest
from fastapi import HTTPException

import security_gate as sg
from routes import feedback_board as fb


def _in(**kw):
    base = dict(module="info", page_key="analysis", page_label="종목분석", title="차트 개선", body="차트에 이동평균선 추가해 주세요")
    base.update(kw)
    return fb.FeedbackIn(**base)


def test_validate_accepts_and_cleans():
    d = fb.validate_new(_in(title="  제목 \x00입니다  ", nickname="  민수 ", contact=" a@b.c "))
    assert d["title"] == "제목 입니다" and d["nickname"] == "민수" and d["contact"] == "a@b.c"
    assert d["page_label"] == "종목분석" or d["page_label"]            # 라벨은 서버가 allowlist 에서 채운다


def test_page_must_be_in_allowlist_and_label_is_server_side():
    with pytest.raises(HTTPException):
        fb.validate_new(_in(page_key="not_a_page"))
    with pytest.raises(HTTPException):
        fb.validate_new(_in(page_key=""))
    with pytest.raises(HTTPException):
        fb.validate_new(_in(module="lab", page_key="analysis"))        # info 의 페이지를 lab 으로 접수 불가
    d = fb.validate_new(_in(page_key="analysis", page_label="조작된 라벨"))
    assert d["page_label"] != "조작된 라벨"
    assert fb.validate_new(_in(module="indicator", page_key="news"))["page_label"] == "뉴스정보"


def test_client_ip_trusts_forwarded_header_only_from_loopback():
    class C: host = "203.0.113.5"
    class L: host = "127.0.0.1"
    class R:
        def __init__(self, host, headers): self.client = host; self.headers = headers
    assert fb._client_ip(R(C, {"cf-connecting-ip": "1.2.3.4"})) == "203.0.113.5"      # 외부 직접 접속: 위조 헤더 무시
    assert fb._client_ip(R(L, {"cf-connecting-ip": "1.2.3.4"})) == "1.2.3.4"          # 로컬 터널: 신뢰
    assert fb._client_ip(R(L, {})) == "127.0.0.1"


@pytest.mark.parametrize("kw", [dict(module="admin"), dict(module=""), dict(title="가"), dict(body="짧음")])
def test_validate_rejects_bad_input(kw):
    with pytest.raises(HTTPException) as e:
        fb.validate_new(_in(**kw))
    assert e.value.status_code == 422


def test_hourly_rate_limit_per_key():
    fb._hits.clear()
    t = 1_000_000.0
    assert [fb.too_many("k", t + i) for i in range(5)] == [False] * 5
    assert fb.too_many("k", t + 10) is True
    assert fb.too_many("other", t + 10) is False
    assert fb.too_many("k", t + 3700) is False            # 1시간 뒤 풀림


def test_public_row_never_exposes_contact_or_ip():
    row = {"id": 7, "module": "lab", "page_key": "trend", "page_label": "가상매매", "title": "t", "body": "b",
           "nickname": "", "status": "in_progress", "resolution": None, "created_at": "2026-11-21 18:00:00+09",
           "updated_at": "2026-11-21 18:05:00+09", "completed_at": None, "contact": "secret@x.com", "ip_hash": "abc"}
    out = fb._public(row)
    assert out["nickname"] == "익명" and out["status_label"] == "진행중"
    assert "contact" not in out and "ip_hash" not in out


def test_security_gate_post_public_patch_owner():
    assert sg.access_level("POST", "/api/feedback") == "public"
    assert sg.is_public_write("POST", "/api/feedback")
    assert sg.access_level("PATCH", "/api/feedback/12") == "owner"
    assert sg.access_level("GET", "/api/feedback") == "public"
    assert sg.access_level("DELETE", "/api/feedback/12") == "owner"


def test_honeypot_is_silently_dropped():
    class R:                         # minimal Request stand-in
        headers = {}
        client = None
    r = fb.create_feedback(_in(website="http://spam"), R())
    assert r == {"ok": True, "id": 0}


class _FakeConn:
    def __init__(self, mine=0, total=0):
        self.log, self.mine, self.total, self.commits, self.rollbacks = [], mine, total, 0, 0

    def execute(self, sql, params=()):
        self.log.append(sql.split()[0] + ":" + (sql.split()[1] if len(sql.split()) > 1 else ""))
        class Cur:
            def __init__(s, row): s.row = row
            def fetchone(s): return s.row
        if "COUNT(*)" in sql and "ip_hash" in sql:
            return Cur((self.mine,))
        if "COUNT(*)" in sql:
            return Cur((self.total,))
        if "RETURNING id" in sql:
            return Cur((42,))
        return Cur((1,))

    def commit(self): self.commits += 1
    def rollback(self): self.rollbacks += 1
    def close(self): pass


def _post(monkeypatch, conn):
    monkeypatch.setattr(fb, "connect_primary_db", lambda: conn)
    monkeypatch.setattr(fb, "_table_ready", True)
    fb._hits.clear()

    class R:
        headers = {}
        client = None
    return fb.create_feedback(_in(), R())


def test_receive_path_takes_advisory_lock_before_counts_and_insert_in_one_transaction(monkeypatch):
    c = _FakeConn()
    assert _post(monkeypatch, c)["id"] == 42
    ops = c.log
    assert ops[0].startswith("SELECT:pg_advisory_xact_lock")        # 잠금이 가장 먼저
    assert ops.index("INSERT:INTO") > max(i for i, o in enumerate(ops) if o.startswith("SELECT"))   # 건수 확인 뒤 삽입
    assert c.commits == 1 and c.rollbacks == 0                       # 한 트랜잭션, 한 번의 commit


@pytest.mark.parametrize("mine,total", [(5, 0), (0, 100)])
def test_db_limits_reject_without_insert(monkeypatch, mine, total):
    c = _FakeConn(mine=mine, total=total)
    with pytest.raises(HTTPException) as e:
        _post(monkeypatch, c)
    assert e.value.status_code == 429
    assert not any(o.startswith("INSERT") for o in c.log) and c.rollbacks == 1
