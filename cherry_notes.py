"""cherry_notes.py — 체리형부 채널 글 묶음·업종·회사 정리 데이터 빌드 (2026-10-17)

입력: telegram_channel_posts (scripts/ops/backfill_cherry_channels.py가 9개 대화방 전체 저장)
출력 테이블
  telegram_threads        채널 공용 글 묶음(문맥 단위) — channel_id, first/last_msg_id, 시각, 글 수, 본문, 회사, 업종 점수
  cherry_company_profile  회사별: 주인공 묶음 수·글자 수·첫/마지막 언급·주 업종·보조 업종·대표 묶음 id
재실행 안전(채널별 전량 교체). 매일 08:50 이어받기 뒤에 실행(launchd cherry-channels).
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict

from db_compat import connect_primary_db
from telegram_threads import build_company_matcher, build_threads
import cherry_taxonomy as tx

CHANNELS = ["체리형부 25.1Q", "체리형부 25.2Q", "체리형부 채널 25.3Q (25.7.1 ~ 10.20)", "체리형부 25.4Q [25.11.01 ~ 26.1.31]",
            "체리형부 26.1Q [26.02.02 ~ 26.05.30]", "체리형부 채널 26.06.01~09.30", "체리형부 채널 (26.10.01 ~ 27.01.31)",
            "Valuefs1", "체리형부 자료실"]
ENTITY = {"체리형부 25.1Q": -1002459314824, "체리형부 25.2Q": -1002425071081, "체리형부 채널 25.3Q (25.7.1 ~ 10.20)": -1002356811202,
          "체리형부 25.4Q [25.11.01 ~ 26.1.31]": -1002423793478, "체리형부 26.1Q [26.02.02 ~ 26.05.30]": -1003740807689,
          "체리형부 채널 26.06.01~09.30": -1003907826971, "체리형부 채널 (26.10.01 ~ 27.01.31)": -1004298317895, "Valuefs1": -1001742145268}


def link(channel: str, msg_id: int) -> str | None:
    e = ENTITY.get(channel)
    return f"https://t.me/c/{str(e)[4:]}/{msg_id}" if e else None


def ensure_tables(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS telegram_threads (
        id BIGSERIAL PRIMARY KEY, channel_id TEXT NOT NULL, first_msg_id BIGINT NOT NULL, last_msg_id BIGINT, n_posts INTEGER DEFAULT 1,
        start_at TEXT, end_at TEXT, text TEXT, text_len INTEGER DEFAULT 0, views INTEGER DEFAULT 0,
        companies JSONB DEFAULT '[]', company_counts JSONB DEFAULT '{}', main_companies JSONB DEFAULT '[]',
        categories JSONB DEFAULT '{}', main_category TEXT, msg_ids JSONB DEFAULT '[]', built_at TEXT,
        UNIQUE (channel_id, first_msg_id))""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tthreads_channel_start ON telegram_threads (channel_id, start_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tthreads_maincat ON telegram_threads (main_category)")
    conn.execute("""CREATE TABLE IF NOT EXISTS cherry_company_profile (
        stock_code TEXT PRIMARY KEY, stock_name TEXT, main_threads INTEGER DEFAULT 0, main_chars INTEGER DEFAULT 0, all_threads INTEGER DEFAULT 0,
        first_at TEXT, last_at TEXT, category TEXT, category_scores JSONB DEFAULT '{}', top_thread_ids JSONB DEFAULT '[]', built_at TEXT)""")
    conn.commit()


def main_of(counts: dict) -> list[str]:
    if not counts:
        return []
    top = max(counts.values())
    return [c for c, n in counts.items() if n == top or n >= max(3, top // 2)][:3]


def build():
    from datetime import datetime
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = connect_primary_db(timeout=60)
    try:
        ensure_tables(conn)
        rx, names = build_company_matcher(conn)
        inv = {v: k for k, v in names.items()}
        prof = defaultdict(lambda: {"main": 0, "chars": 0, "all": 0, "first": None, "last": None, "cat": Counter(), "threads": []})
        total = 0
        for ch in CHANNELS:
            rows = conn.execute("SELECT message_id, msg_date, text, reply_to_id, views FROM telegram_channel_posts WHERE channel_id=? ORDER BY message_id",
                                (ch,)).fetchall()
            if not rows:
                continue
            ths = build_threads([dict(zip(["message_id", "msg_date", "text", "reply_to_id", "views"], r)) for r in rows], rx, names)
            keep = []
            for t in ths:
                cats = tx.score(t["text"])
                mains = main_of(t["company_counts"])
                mcat = max(cats, key=cats.get) if cats and max(cats.values()) >= 2 else None
                # (channel_id, first_msg_id)로 upsert — 묶음 id가 매일 바뀌지 않게(정리 노트·링크가 이 키를 참조)
                tid = conn.execute("""INSERT INTO telegram_threads (channel_id, first_msg_id, last_msg_id, n_posts, start_at, end_at, text, text_len, views,
                        companies, company_counts, main_companies, categories, main_category, msg_ids, built_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        ON CONFLICT (channel_id, first_msg_id) DO UPDATE SET last_msg_id=excluded.last_msg_id, n_posts=excluded.n_posts,
                          end_at=excluded.end_at, text=excluded.text, text_len=excluded.text_len, views=excluded.views, companies=excluded.companies,
                          company_counts=excluded.company_counts, main_companies=excluded.main_companies, categories=excluded.categories,
                          main_category=excluded.main_category, msg_ids=excluded.msg_ids, built_at=excluded.built_at
                        RETURNING id""",
                                   (ch, t["first_msg_id"], t["last_msg_id"], t["n_posts"], t["start_at"], t["end_at"], t["text"], len(t["text"]),
                                    t["views"], json.dumps(t["companies"]), json.dumps(t["company_counts"]), json.dumps(mains),
                                    json.dumps(cats, ensure_ascii=False), mcat, json.dumps(t["msg_ids"]), now)).fetchone()[0]
                for c in t["companies"]:
                    p = prof[c]
                    p["all"] += 1
                    p["first"] = min(p["first"] or t["start_at"], t["start_at"])
                    p["last"] = max(p["last"] or t["start_at"], t["start_at"])
                for c in mains:
                    p = prof[c]
                    p["main"] += 1
                    p["chars"] += len(t["text"])
                    for k, v in cats.items():
                        if k not in ("macro", "movers"):
                            p["cat"][k] += v
                    p["threads"].append((len(t["text"]), tid))
                keep.append(t["first_msg_id"])
            # 이번 빌드에 없는 묶음(경계가 바뀌어 사라진 것)만 지운다
            conn.execute("DELETE FROM telegram_threads WHERE channel_id=? AND NOT (first_msg_id = ANY(%s))", (ch, keep))
            conn.commit()
            total += len(ths)
            print(f"{ch}: 글 {len(rows)} → 묶음 {len(ths)}", flush=True)
        conn.execute("DELETE FROM cherry_company_profile")
        for c, p in prof.items():
            if p["main"] == 0:
                continue
            cat = p["cat"].most_common(1)[0][0] if p["cat"] else None
            top = [tid for _, tid in sorted(p["threads"], reverse=True)[:30]]
            conn.execute("""INSERT INTO cherry_company_profile (stock_code, stock_name, main_threads, main_chars, all_threads, first_at, last_at,
                            category, category_scores, top_thread_ids, built_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (c, inv.get(c), p["main"], p["chars"], p["all"], p["first"], p["last"], cat,
                          json.dumps(dict(p["cat"].most_common(6)), ensure_ascii=False), json.dumps(top), now))
        conn.commit()
        print(f"묶음 합계 {total}, 회사 {sum(1 for p in prof.values() if p['main'])}")
    finally:
        conn.close()


if __name__ == "__main__":
    build()
