"""routes/feedback_board.py — 사이트 개선 요청 게시판 (2026-11-21)

외부 사용자가 Stock Info / Key Indicator / Stock Lab 의 특정 페이지를 골라 개선 요청을 남기고,
관리자(또는 서버 로컬의 Claude)가 상태를 바꾼다.  접수대기(received) → 진행중(in_progress) → 완료(done).

  GET   /api/feedback            공개 목록 (status·module 필터). contact·ip_hash 는 응답에 절대 포함하지 않는다.
  GET   /api/feedback/summary    상태별 건수
  POST  /api/feedback            공개 접수 (security_gate DEFAULT_PUBLIC_WRITE_PATTERNS 에 등록, IP당 시간당 5건 + 허니팟)
  PATCH /api/feedback/{id}       상태·처리 내용 변경 — security_gate owner(쓰기) 단계(관리자 쿠키/토큰). 서버 로컬 호출은 게이트 무영향.

테이블 site_feedback 은 처음 쓸 때 CREATE TABLE IF NOT EXISTS 로 만든다.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from db_compat import connect_primary_db

logger = logging.getLogger(__name__)
router = APIRouter()

MODULES = ("info", "indicator", "lab")
STATUSES = ("received", "in_progress", "done")
STATUS_LABEL = {"received": "접수대기", "in_progress": "진행중", "done": "완료"}
HOURLY_LIMIT = 5
GLOBAL_HOURLY_LIMIT = 100
_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()
_table_ready = False
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(s: Optional[str], limit: int) -> str:
    return _CTRL.sub("", (s or "").strip())[:limit]


def _client_ip(request: Request) -> str:
    """소켓 IP 를 기본으로 쓰고, 로컬 터널(cloudflared, 루프백 접속)에서 온 요청에만 전달 헤더를 믿는다 — 헤더 위조로 한도를 피하지 못하게."""
    sock = request.client.host if request.client else "local"
    if sock in ("127.0.0.1", "::1", "localhost"):
        h = request.headers
        fwd = h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip()
        if fwd:
            return fwd
    return sock


def _salt() -> str:
    """IP 해시용 비밀 솔트: FEEDBACK_IP_SALT, 없으면 관리자 비밀 해시에서 파생, 둘 다 없으면 프로세스별 난수."""
    v = os.environ.get("FEEDBACK_IP_SALT") or os.environ.get("ADMIN_PASSWORD_HASH") or os.environ.get("API_WRITE_TOKEN")
    if v:
        return hashlib.sha256(("fb|" + v).encode()).hexdigest()
    global _RANDOM_SALT
    if not _RANDOM_SALT:
        _RANDOM_SALT = secrets.token_hex(16)
    return _RANDOM_SALT


_RANDOM_SALT = ""


def _ip_hash(ip: str) -> str:
    return hashlib.sha256((_salt() + ip).encode()).hexdigest()[:16]


def too_many(key: str, now: Optional[float] = None, limit: int = HOURLY_LIMIT, window: float = 3600.0) -> bool:
    """시간당 접수 한도. 한도 안이면 기록하고 False."""
    t = now if now is not None else time.time()
    with _lock:
        if len(_hits) > 5000:                                  # 비활성 키 정리(메모리 상한)
            for k in [k for k, dq in _hits.items() if not dq or dq[-1] <= t - window]:
                _hits.pop(k, None)
        q = _hits[key]
        while q and q[0] <= t - window:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(t)
        return False


def _ensure_table(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS site_feedback (
               id BIGSERIAL PRIMARY KEY,
               module TEXT NOT NULL,
               page_key TEXT,
               page_label TEXT,
               title TEXT NOT NULL,
               body TEXT NOT NULL,
               nickname TEXT,
               contact TEXT,
               status TEXT NOT NULL DEFAULT 'received',
               resolution TEXT,
               ip_hash TEXT,
               created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
               updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
               completed_at TIMESTAMPTZ
           )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_site_feedback_status ON site_feedback(status, created_at DESC)")
    conn.commit()
    _table_ready = True


class FeedbackIn(BaseModel):
    module: str
    page_key: Optional[str] = Field(default="", max_length=80)
    page_label: Optional[str] = Field(default="", max_length=80)
    title: str = Field(max_length=100)
    body: str = Field(max_length=2000)
    nickname: Optional[str] = Field(default="", max_length=30)
    contact: Optional[str] = Field(default="", max_length=100)
    website: Optional[str] = Field(default="", max_length=200)     # 허니팟 — 사람은 비워 둔다


class FeedbackPatch(BaseModel):
    status: Optional[str] = None
    resolution: Optional[str] = Field(default=None, max_length=3000)


def validate_new(p: FeedbackIn) -> dict:
    """입력 검증·정리. 문제가 있으면 HTTPException(422)."""
    if p.module not in MODULES:
        raise HTTPException(status_code=422, detail="사이트(Stock Info/Key Indicator/Stock Lab)를 선택하세요.")
    title, body = _clean(p.title, 100), _clean(p.body, 2000)
    if len(title) < 2:
        raise HTTPException(status_code=422, detail="제목을 2자 이상 입력하세요.")
    if len(body) < 5:
        raise HTTPException(status_code=422, detail="내용을 5자 이상 입력하세요.")
    from routes.feedback_pages import PAGES
    key = _clean(p.page_key, 60)
    label = PAGES.get(p.module, {}).get(key)
    if not label:
        raise HTTPException(status_code=422, detail="개선이 필요한 페이지를 목록에서 선택하세요.")
    return {"module": p.module, "page_key": key, "page_label": label,
            "title": title, "body": body, "nickname": _clean(p.nickname, 30), "contact": _clean(p.contact, 100)}


def _public(row) -> dict:
    r = dict(row)
    return {
        "id": int(r["id"]), "module": r["module"], "page_key": r["page_key"], "page_label": r["page_label"],
        "title": r["title"], "body": r["body"], "nickname": r["nickname"] or "익명",
        "status": r["status"], "status_label": STATUS_LABEL.get(r["status"], r["status"]),
        "resolution": r["resolution"], "created_at": str(r["created_at"])[:16],
        "updated_at": str(r["updated_at"])[:16], "completed_at": (str(r["completed_at"])[:16] if r["completed_at"] else None),
    }


@router.post("")
def create_feedback(payload: FeedbackIn, request: Request):
    if payload.website:                                   # 허니팟이 차 있으면 조용히 버린다(봇에 단서 주지 않음)
        return {"ok": True, "id": 0}
    data = validate_new(payload)
    ip = _client_ip(request)
    if too_many("fb:" + _ip_hash(ip)):
        raise HTTPException(status_code=429, detail="접수 횟수가 많습니다. 잠시 후 다시 시도하세요.")
    conn = connect_primary_db()
    try:
        _ensure_table(conn)
        # 동시 요청이 한도를 함께 통과하지 못하도록 접수 전체를 직렬화(트랜잭션 범위 advisory lock)
        conn.execute("SELECT pg_advisory_xact_lock(?)", (87531001,))
        # 재시작과 무관한 한도(공유): 같은 IP 해시 시간당 HOURLY_LIMIT, 전체 시간당 GLOBAL_HOURLY_LIMIT
        mine = conn.execute("SELECT COUNT(*) FROM site_feedback WHERE ip_hash=? AND created_at > now() - interval '1 hour'",
                            (_ip_hash(ip),)).fetchone()[0]
        total = conn.execute("SELECT COUNT(*) FROM site_feedback WHERE created_at > now() - interval '1 hour'").fetchone()[0]
        if int(mine) >= HOURLY_LIMIT or int(total) >= GLOBAL_HOURLY_LIMIT:
            conn.rollback()
            raise HTTPException(status_code=429, detail="접수가 많습니다. 잠시 후 다시 시도하세요.")
        cur = conn.execute(
            """INSERT INTO site_feedback(module,page_key,page_label,title,body,nickname,contact,ip_hash)
               VALUES(?,?,?,?,?,?,?,?) RETURNING id""",
            (data["module"], data["page_key"], data["page_label"], data["title"], data["body"],
             data["nickname"], data["contact"], _ip_hash(ip)))
        new_id = int(cur.fetchone()[0])
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "id": new_id, "status": "received", "status_label": STATUS_LABEL["received"]}


@router.get("")
def list_feedback(status: str = Query(default=""), module: str = Query(default=""),
                  limit: int = Query(default=100, ge=1, le=300)):
    if status and status not in STATUSES:
        raise HTTPException(status_code=400, detail="status 는 received/in_progress/done")
    if module and module not in MODULES:
        raise HTTPException(status_code=400, detail="module 은 info/indicator/lab")
    where, params = [], []
    if status:
        where.append("status=?"); params.append(status)
    if module:
        where.append("module=?"); params.append(module)
    w = ("WHERE " + " AND ".join(where)) if where else ""
    conn = connect_primary_db()
    try:
        _ensure_table(conn)
        cur = conn.execute(
            f"SELECT id,module,page_key,page_label,title,body,nickname,status,resolution,created_at,updated_at,completed_at "
            f"FROM site_feedback {w} ORDER BY (status='done'), created_at DESC LIMIT ?", (*params, limit))
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, tuple(r))) for r in cur.fetchall()]
        conn.rollback()
    finally:
        conn.close()
    return {"items": [_public(r) for r in rows]}


@router.get("/summary")
def feedback_summary():
    conn = connect_primary_db()
    try:
        _ensure_table(conn)
        cur = conn.execute("SELECT status, COUNT(*) FROM site_feedback GROUP BY status")
        counts = {str(r[0]): int(r[1]) for r in cur.fetchall()}
        conn.rollback()
    finally:
        conn.close()
    return {"counts": {s: counts.get(s, 0) for s in STATUSES}, "total": sum(counts.values())}


@router.patch("/{feedback_id}")
def update_feedback(feedback_id: int, patch: FeedbackPatch):
    if patch.status is None and patch.resolution is None:
        raise HTTPException(status_code=400, detail="변경할 내용이 없습니다.")
    if patch.status is not None and patch.status not in STATUSES:
        raise HTTPException(status_code=400, detail="status 는 received/in_progress/done")
    conn = connect_primary_db()
    try:
        _ensure_table(conn)
        sets, params = ["updated_at=now()"], []
        if patch.status is not None:
            sets.append("status=?"); params.append(patch.status)
            sets.append("completed_at=" + ("now()" if patch.status == "done" else "NULL"))
        if patch.resolution is not None:
            sets.append("resolution=?"); params.append(_clean(patch.resolution, 3000))
        cur = conn.execute(f"UPDATE site_feedback SET {', '.join(sets)} WHERE id=? RETURNING id", (*params, feedback_id))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            raise HTTPException(status_code=404, detail="해당 요청이 없습니다.")
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "id": feedback_id}
