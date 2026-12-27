"""telegram_threads.py — 텔레그램 글을 '글 묶음(스레드)'으로 이어 붙여 문맥 단위로 판단하기 위한 공용 모듈 (2026-10-17)

사용자 지적(2026-10-17): "텔레그램 글은 1개 글이 아니라 문맥과 이어지는 것을 모두 연결해서 봐야 한다."
분석가 채널은 긴 분석을 여러 메시지로 나눠 올리고(예: 트릴리온 #406~#409), 이어지는 메시지에는 회사 이름이 없다.

묶는 규칙(체리형부 39,215건의 게시 간격 분포로 정함 — 3분 이내 48%, 10분 이내 72%):
  1) 답장(reply_to_id)은 원글이 속한 묶음에 붙인다.
  2) 직전 글과 10분 이내 + (회사 언급이 없거나 / 이어쓰기 표현으로 시작 / 직전 묶음 회사와 겹침) → 같은 묶음.
  3) 10분 이내라도 직전 묶음과 겹치지 않는 회사를 새로 다루면 새 묶음. 10분 초과 → 새 묶음. 묶음 길이는 최대 3시간.
회사 인식: stock_universe 종목명(2자 이하·일반어와 겹치는 이름은 제외 목록) — 국내 상장사 기준.
"""
from __future__ import annotations

import re
from datetime import datetime

CONT_RE = re.compile(r"^\s*(또한|그리고|따라서|그래서|이러한|이런|이에|이로|결론|결국|즉|다만|하지만|그러나|반면|특히|참고로|추가로|덧붙여|정리하면|요약하면|[\-–—•→▶ㄴ]|\d+[\.\)]|[①-⑳]|\(?\d+\)|PS|ps)")
GAP_MIN = 10
MAX_SPAN_MIN = 180

# 종목명이지만 일반 단어로 더 자주 쓰여 오탐이 심한 이름
AMBIGUOUS = {"대상", "남성", "우리", "진도", "동방", "세방", "국보", "대원", "한국", "신원", "서원", "대창", "대유", "미래", "이수", "동국",
             "경방", "태양", "백산", "삼영", "대호", "서연", "한창", "동원", "선진", "대성", "우진", "신성", "일진", "이화", "디오", "에코",
             "모나미", "사람인", "NEW", "세원", "코엔", "오텍", "대동", "삼화", "하이트", "한일", "한솔", "유니온", "까뮤", "원익", "다원", "센트", "티엘비",
             "레이", "제이스", "파워", "하나", "카카오", "네오", "에이스", "알톤", "그린", "토비스", "포스", "피델", "제너", "에스엘", "디바이스"}


# 회사명이 더 긴 일반 단어의 앞부분일 때 제외(예: '하이브'리드 본딩)
PREFIX_BLOCK = {"하이브": "리드", "아이엠": "티", "셀트리온": "헬스", "에스엠": "씨", "유니드": "비", "피에스케이": "홀딩스"}


def build_company_matcher(conn):
    rows = conn.execute("SELECT stock_code, stock_name FROM stock_universe WHERE stock_name IS NOT NULL").fetchall()
    names = {}
    for code, name in rows:
        n = (name or "").strip()
        if len(n) < 3 or n in AMBIGUOUS or not code or not str(code).isdigit():
            continue
        names[n] = str(code)
    alts = sorted(names, key=len, reverse=True)
    rx = re.compile(r"(?<![가-힣A-Za-z0-9])(" + "|".join(re.escape(a) for a in alts) + r")")
    return rx, names


def _ok(m, text) -> bool:
    nxt = PREFIX_BLOCK.get(m.group(1))
    return not (nxt and text.startswith(nxt, m.end()))


def companies_in(text: str, rx, names) -> list[str]:
    seen = []
    for m in rx.finditer(text or ""):
        if not _ok(m, text or ""):
            continue
        c = names[m.group(1)]
        if c not in seen:
            seen.append(c)
    return seen


def build_threads(posts: list[dict], rx, names) -> list[dict]:
    """posts: [{message_id, msg_date 'YYYY-MM-DD HH:MM:SS', text, reply_to_id, views}] (message_id 오름차순)."""
    threads: list[dict] = []
    by_msg: dict = {}
    for p in posts:
        t = datetime.strptime(p["msg_date"][:19], "%Y-%m-%d %H:%M:%S")
        comps = companies_in(p["text"], rx, names)
        target = None
        if p.get("reply_to_id") and p["reply_to_id"] in by_msg:
            target = by_msg[p["reply_to_id"]]
        elif threads:
            cur = threads[-1]
            gap = (t - cur["_last"]).total_seconds() / 60
            span = (t - cur["_first"]).total_seconds() / 60
            if gap <= GAP_MIN and span <= MAX_SPAN_MIN:
                overlap = bool(set(comps) & set(cur["companies"]))
                if not comps or overlap or CONT_RE.match(p["text"] or ""):
                    target = cur
        if target is None:
            target = {"posts": [], "companies": [], "_first": t, "_last": t}
            threads.append(target)
        target["posts"].append(p)
        target["_last"] = max(target["_last"], t)
        for c in comps:
            if c not in target["companies"]:
                target["companies"].append(c)
        by_msg[p["message_id"]] = target
    out = []
    for th in threads:
        ps = th["posts"]
        text = "\n\n".join((x["text"] or "").strip() for x in ps if (x["text"] or "").strip())
        counts: dict = {}
        for m in rx.finditer(text):
            if not _ok(m, text):
                continue
            c = names[m.group(1)]
            counts[c] = counts.get(c, 0) + 1
        out.append({
            "first_msg_id": ps[0]["message_id"], "last_msg_id": ps[-1]["message_id"], "n_posts": len(ps),
            "start_at": th["_first"].strftime("%Y-%m-%d %H:%M:%S"), "end_at": th["_last"].strftime("%Y-%m-%d %H:%M:%S"),
            "text": text, "companies": th["companies"], "company_counts": counts,
            "views": max((x.get("views") or 0) for x in ps), "msg_ids": [x["message_id"] for x in ps],
        })
    return out
