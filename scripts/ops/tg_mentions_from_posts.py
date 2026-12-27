#!/usr/bin/env python3
"""텔레그램 종목 언급 집계(tg_daily_mentions)를 수집된 채널 본문(telegram_channel_posts)에서 다시 만든다 (2026-11-21).

배경: 집계를 채우던 telegram_monitor.py 는 OpenAI 비용 절감으로 꺼져 있어 tg_daily_mentions 가 2026-07-10 에서 멈췄고,
Stock Info > 텔레그램 화면이 '데이터 없음'으로 비었다. 원문(telegram_channel_posts)은 계속 쌓이므로 LLM 없이 종목명 일치로
하루 단위 언급 글 수(글 하나는 종목당 1회)를 센다. 비용 0, 외부 호출 없음.

  · 종목명 3자 이상(KOSPI/KOSDAQ), 흔한 일반명사/그룹명은 제외 — 오탐을 줄이려 보수적으로.
  · 대상 기간(--days, 기본 35일)의 날짜별 행을 지우고 다시 넣는다(멱등).  python scripts/ops/tg_mentions_from_posts.py [--days 35] [--dry-run]
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# 종목명과 같지만 일반 단어로 더 많이 쓰이는 이름(오탐 방지). 필요하면 추가한다.
GENERIC_NAMES = {
    "지주회사", "한국가스", "대한항공우주", "코리아", "글로벌", "인터내셔널", "홀딩스", "엔터테인먼트",
    "아이티", "바이오", "제약", "건설", "화학", "전자", "증권", "은행", "보험",
}
MIN_NAME_LEN = 3
# 리포트 발행 증권사·운용사는 거의 모든 리서치 글 말미에 나오므로 종목 관심도가 아니라 소음이다 — 제외.
BROKER_RE = re.compile(r"(증권|투자증권|자산운용|선물)(우|\d?우?B?)?$")


def build_name_index(universe_rows) -> tuple[re.Pattern | None, dict]:
    """universe_rows: (stock_name, market). 반환: (정규식, {이름: 시장})."""
    names: dict[str, str] = {}
    for name, market in universe_rows:
        n = (name or "").strip()
        if len(n) < MIN_NAME_LEN or n in GENERIC_NAMES or n.isdigit() or BROKER_RE.search(n):
            continue
        names.setdefault(n, market or "미확인")
    if not names:
        return None, {}
    pat = re.compile("|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)))
    return pat, names


def count_mentions(posts, pat, names) -> dict:
    """posts: (day 'YYYY-MM-DD', text). 반환 {day: Counter({종목명: 언급 글 수})} — 글 하나는 종목당 1회."""
    out: dict[str, Counter] = defaultdict(Counter)
    if pat is None:
        return out
    for day, text in posts:
        if not text:
            continue
        for name in set(pat.findall(text)):
            out[day][name] += 1
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=35)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    from db_compat import connect_primary_db
    since = (date.today() - timedelta(days=args.days)).isoformat()
    conn = connect_primary_db(readonly=args.dry_run)
    try:
        cur = conn.cursor()
        cur.execute("SELECT stock_name, market FROM stock_universe WHERE market IN ('KOSPI','KOSDAQ')")
        pat, names = build_name_index([tuple(r) for r in cur.fetchall()])
        cur.execute("SELECT substr(msg_date,1,10), text FROM telegram_channel_posts WHERE msg_date >= ? AND text IS NOT NULL", (since,))
        posts = [(r[0], r[1]) for r in cur.fetchall()]
        counts = count_mentions(posts, pat, names)
        rows = [(d, n, names[n], c) for d, cn in counts.items() for n, c in cn.items()]
        print(f"posts={len(posts)} days={len(counts)} rows={len(rows)} names={len(names)}")
        if args.dry_run:
            conn.rollback()
            top = Counter()
            for d, cn in counts.items():
                top.update(cn)
            print("top10:", top.most_common(10))
            return 0
        cur.execute("DELETE FROM tg_daily_mentions WHERE mention_date >= ? AND mention_date <= ?", (since, date.today().isoformat()))
        for d, n, m, c in rows:
            cur.execute("INSERT INTO tg_daily_mentions(mention_date, stock_name, market, mention_count) VALUES(?,?,?,?)", (d, n, m, c))
        conn.commit()
        print(f"written rows={len(rows)} since={since}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
