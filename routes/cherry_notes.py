"""routes/cherry_notes.py — 체리형부 채널 정리 노트 API (2026-10-17, 관리자 전용: security_gate OWNER_GET_PREFIXES)

체리형부 대화방 9곳(유료 구독 포함)의 원문을 글 묶음(문맥 단위, telegram_threads)으로 이어 붙이고,
반도체 세부 업종은 사람이 읽고 정리한 노트(research_outputs/cherry_notes/curated_semi.json),
그 외 업종은 자동 분류(cherry_company_profile·telegram_threads.main_category) 집계로 보여준다.

GET /api/cherry-notes/summary                     노트 + 회사별 언급 통계 + 기타 업종 자동 집계
GET /api/cherry-notes/threads?company=&category=&q=&limit=   글 묶음 검색(발췌)
GET /api/cherry-notes/thread?key=채널|첫글번호       글 묶음 전문
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from db_compat import connect_primary_db
import cherry_taxonomy as tx
from cherry_notes import CHANNELS, link

router = APIRouter()
CURATED = Path(__file__).resolve().parents[1] / "research_outputs" / "cherry_notes" / "curated_semi.json"
_CACHE: dict = {}
TTL = 600.0


def _ref(conn, key: str) -> dict | None:
    ch, fm = key.rsplit("|", 1)
    r = conn.execute("SELECT start_at, n_posts, text_len, left(text, 120) FROM telegram_threads WHERE channel_id=? AND first_msg_id=?",
                     (ch, int(fm))).fetchone()
    if not r:
        return None
    return {"key": key, "date": (r[0] or "")[:10], "n_posts": r[1], "len": r[2], "title": (r[3] or "").replace("\n", " ").strip(),
            "url": link(ch, int(fm))}


@router.get("/summary")
def cherry_summary():
    hit = _CACHE.get("summary")
    if hit and time.time() - hit["at"] < TTL:
        return hit["data"]
    curated = json.loads(CURATED.read_text(encoding="utf-8")) if CURATED.exists() else {"themes": [], "categories": []}
    conn = connect_primary_db(timeout=30)
    try:
        ph = ",".join("?" * len(CHANNELS))
        stats = conn.execute(f"SELECT channel_id, count(*), min(msg_date), max(msg_date) FROM telegram_channel_posts WHERE channel_id IN ({ph}) GROUP BY 1",
                             CHANNELS).fetchall()
        n_threads = conn.execute(f"SELECT count(*) FROM telegram_threads WHERE channel_id IN ({ph})", CHANNELS).fetchone()[0]
        prof = {r[0]: {"name": r[1], "main_threads": r[2], "all_threads": r[3], "first_at": r[4], "last_at": r[5], "category": r[6]}
                for r in conn.execute("SELECT stock_code, stock_name, main_threads, all_threads, first_at, last_at, category FROM cherry_company_profile").fetchall()}
        for t in curated.get("themes", []):
            t["ref_items"] = [x for x in (_ref(conn, k) for k in t.get("refs", [])) if x]
        curated_codes = set()
        for cat in curated.get("categories", []):
            for co in cat.get("companies", []):
                curated_codes.add(co["code"])
                co["stats"] = prof.get(co["code"])
                co["ref_items"] = [x for x in (_ref(conn, k) for k in co.get("refs", [])) if x]
        # 반도체 외 업종: 자동 집계(사람이 읽고 정리하지 않은 부분 — 화면에 그렇게 표시)
        auto = []
        for t in tx.TAXONOMY:
            if t["key"].startswith("semi_"):
                continue
            comps = sorted([(c, p) for c, p in prof.items() if p["category"] == t["key"] and p["main_threads"] >= 3],
                           key=lambda x: -x[1]["main_threads"])[:15]
            cnt = conn.execute(f"SELECT count(*) FROM telegram_threads WHERE channel_id IN ({ph}) AND main_category=?", CHANNELS + [t["key"]]).fetchone()[0]
            auto.append({"key": t["key"], "group": t["group"], "label": t["label"], "threads": cnt,
                         "companies": [{"code": c, "name": p["name"], "main_threads": p["main_threads"], "last_at": (p["last_at"] or "")[:10]} for c, p in comps]})
    finally:
        conn.close()
    data = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sources": [{"channel": r[0], "posts": r[1], "from": (r[2] or "")[:10], "to": (r[3] or "")[:10]} for r in stats],
        "posts_total": sum(r[1] for r in stats), "threads_total": n_threads,
        "as_of": curated.get("as_of"), "themes": curated.get("themes", []), "categories": curated.get("categories", []),
        "auto_categories": auto,
        "taxonomy": [{"key": t["key"], "group": t["group"], "label": t["label"]} for t in tx.TAXONOMY],
    }
    _CACHE["summary"] = {"at": time.time(), "data": data}
    return data


@router.get("/threads")
def cherry_threads(company: str = Query(""), category: str = Query(""), q: str = Query(""), limit: int = Query(40, ge=1, le=200)):
    conds = [f"channel_id IN ({','.join('?' * len(CHANNELS))})"]
    args: list = list(CHANNELS)
    if company:
        conds.append("main_companies @> ?::jsonb")
        args.append(json.dumps([company]))
    if category:
        conds.append("main_category = ?")
        args.append(category)
    if q:
        conds.append("text ILIKE ?")
        args.append(f"%{q}%")
    conn = connect_primary_db(timeout=30)
    try:
        rows = conn.execute(f"""SELECT channel_id, first_msg_id, start_at, n_posts, text_len, views, main_category, left(text, 600)
                               FROM telegram_threads WHERE {' AND '.join(conds)} ORDER BY start_at DESC LIMIT ?""", args + [limit]).fetchall()
    finally:
        conn.close()
    return {"count": len(rows), "threads": [
        {"key": f"{r[0]}|{r[1]}", "channel": r[0], "date": (r[2] or "")[:16], "n_posts": r[3], "len": r[4], "views": r[5],
         "category": tx.LABEL.get(r[6]) if r[6] else None, "excerpt": r[7], "url": link(r[0], r[1])} for r in rows]}


@router.get("/thread")
def cherry_thread(key: str = Query(...)):
    if "|" not in key:
        raise HTTPException(400, "key=채널|첫글번호")
    ch, fm = key.rsplit("|", 1)
    conn = connect_primary_db(timeout=30)
    try:
        r = conn.execute("SELECT start_at, end_at, n_posts, text, main_companies, categories FROM telegram_threads WHERE channel_id=? AND first_msg_id=?",
                         (ch, int(fm))).fetchone()
    finally:
        conn.close()
    if not r:
        raise HTTPException(404, "없음")
    return {"key": key, "channel": ch, "start_at": r[0], "end_at": r[1], "n_posts": r[2], "text": r[3],
            "main_companies": r[4], "categories": r[5], "url": link(ch, int(fm))}


# ── 정독 노트(cherry_reading.py가 적재) ──────────────────────────────────
def _has_reading(conn) -> bool:
    return bool(conn.execute("SELECT to_regclass('public.cherry_reading_notes')").fetchone()[0])


@router.get("/company/{code}/timeline")
def cherry_company_timeline(code: str, limit: int = Query(80, ge=1, le=400)):
    """회사별 체리형부 판단 타임라인(정독 노트) — 최신순."""
    conn = connect_primary_db(timeout=30)
    try:
        if not _has_reading(conn):
            return {"code": code, "items": [], "ready": False}
        rows = conn.execute("""SELECT c.key, c.date, c.stance, c.claims, c.importance, n.type, n.source, n.summary, n.insights
                               FROM cherry_reading_company c JOIN cherry_reading_notes n ON n.key = c.key
                               WHERE c.stock_code = ? ORDER BY c.date DESC, c.importance DESC LIMIT ?""", (code, limit)).fetchall()
    finally:
        conn.close()
    items = []
    for k, d, st, cl, imp, ty, src, sm, ins in rows:
        ch, fm = k.rsplit("|", 1)
        items.append({"key": k, "date": d, "stance": st, "claims": cl, "importance": imp, "type": ty, "source": src,
                      "summary": sm, "insights": ins, "url": link(ch, int(fm)) if fm.isdigit() else None})
    return {"code": code, "items": items, "ready": True}


@router.get("/insights")
def cherry_insights(sector: str = Query(""), min_importance: int = Query(4, ge=1, le=5), q: str = Query(""), limit: int = Query(60, ge=1, le=300)):
    """업종별 정독 인사이트(중요도 이상) — 최신순."""
    conn = connect_primary_db(timeout=30)
    try:
        if not _has_reading(conn):
            return {"items": [], "ready": False}
        conds, args = ["importance >= ?"], [min_importance]
        if sector:
            conds.append("sectors @> ?::jsonb")
            args.append(json.dumps([sector]))
        if q:
            conds.append("(summary ILIKE ? OR insights::text ILIKE ?)")
            args += [f"%{q}%", f"%{q}%"]
        rows = conn.execute(f"""SELECT key, date, type, source, sectors, summary, insights, numbers, importance FROM cherry_reading_notes
                                WHERE {' AND '.join(conds)} ORDER BY date DESC LIMIT ?""", args + [limit]).fetchall()
        counts = dict(conn.execute("""SELECT s, count(*) FROM cherry_reading_notes, jsonb_array_elements_text(sectors) s
                                      WHERE importance >= ? GROUP BY s""", (min_importance,)).fetchall())
    finally:
        conn.close()
    out = []
    for k, d, ty, src, secs, sm, ins, nums, imp in rows:
        ch, fm = k.rsplit("|", 1)
        out.append({"key": k, "date": d, "type": ty, "source": src, "sectors": secs, "summary": sm, "insights": ins,
                    "numbers": nums, "importance": imp, "url": link(ch, int(fm)) if fm.isdigit() else None})
    return {"items": out, "ready": True, "sector_counts": counts}
