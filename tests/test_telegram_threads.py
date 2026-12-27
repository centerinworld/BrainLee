"""telegram_threads — 글 묶음(문맥 단위) 규칙 (2026-10-17)."""
import re
from telegram_threads import build_threads, companies_in

NAMES = {"에이엘티": "172670", "두산테스나": "131970", "하이브": "352820"}
RX = re.compile("(?<![가-힣A-Za-z0-9])(" + "|".join(sorted(NAMES, key=len, reverse=True)) + ")")


def P(mid, t, text, reply=None):
    return {"message_id": mid, "msg_date": f"2026-10-01 10:{t:02d}:00", "text": text, "reply_to_id": reply, "views": 1}


def test_continuation_without_company_joins_previous():
    th = build_threads([P(1, 0, "에이엘티 분석 1/3"), P(2, 3, "가동률이 오르고 있습니다"), P(3, 5, "따라서 흑자전환 가능")], RX, NAMES)
    assert len(th) == 1 and th[0]["n_posts"] == 3


def test_new_company_starts_new_thread_and_gap_splits():
    th = build_threads([P(1, 0, "에이엘티 분석"), P(2, 2, "두산테스나 실적 공시"), P(3, 40, "다른 이야기")], RX, NAMES)
    assert len(th) == 3


def test_reply_attaches_to_parent_thread():
    th = build_threads([P(1, 0, "에이엘티 분석"), P(2, 30, "두산테스나 실적"), P(3, 45, "추가로 덧붙이면", reply=1)], RX, NAMES)
    assert th[0]["msg_ids"] == [1, 3]


def test_prefix_false_positive_blocked():
    assert companies_in("하이브리드 본딩 장비", RX, NAMES) == []
    assert companies_in("하이브 실적", RX, NAMES) == ["352820"]
