"""routes/paper_trading.py — 전략센터 가상매매(sc_paper) API (2026-10-02)

엔드포인트:
  GET  /api/paper-trading/summary     — 계좌 요약 + 보유 포지션 + 최근 주문
  POST /api/paper-trading/intake      — 당일 신호 수동 등록 (관리자)
  POST /api/paper-trading/fill        — pending 주문 수동 체결 (관리자)
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import db_compat
from fastapi import APIRouter, HTTPException

router = APIRouter()
MIRROR_AUDIT_DIR = Path(__file__).resolve().parents[1] / "research_outputs" / "stockeasy_mirror"


def _duplicate_totals(payload: dict) -> dict[str, int]:
    """Read the current flat map and tolerate the pre-SE2 nested audit shape."""
    raw = payload.get("dup_sells") or {}
    if isinstance(raw, dict) and isinstance(raw.get("total"), dict):
        raw = raw["total"]
    return {str(k): int(v) for k, v in raw.items() if isinstance(v, (int, float))}


def _conn():
    return db_compat.connect_primary_db()


@router.get("/api/paper-trading/summary")
def paper_trading_summary():
    """sc_paper 계좌 요약."""
    import paper_adapters as pa
    try:
        return pa.summary()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/paper-trading/stockeasy-mirror")
def stockeasy_mirror_status():
    """스탁이지 미러 계좌의 최신 읽기 전용 일치율 감사 결과."""
    files = sorted(MIRROR_AUDIT_DIR.glob("*.json"), reverse=True) if MIRROR_AUDIT_DIR.exists() else []
    if not files:
        return {"ok": False, "status": "no_audit", "message": "아직 미러 감사 결과가 없습니다."}
    try:
        payload = json.loads(files[0].read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "status": "unreadable", "message": str(exc)}
    strategies = payload.get("strategies") or {}
    rows = []
    for key in ("momentum_v2_mirror", "peak_mirror", "value_mirror"):  # momentum_mirror는 2026-12-26 종료
        item = strategies.get(key) or {}
        legacy_match_100 = (
            bool(item.get("site_ok"))
            and item.get("match_pct") == 100.0
            and all(abs(float(gap)) <= 0.5 for gap in (item.get("source_gap_pct") or []))
        )
        rows.append({
            "strategy": key,
            "site_ok": bool(item.get("site_ok")),
            "match_pct": item.get("match_pct"),
            "match_pct_holdings": item.get("match_pct_holdings", item.get("match_pct")),
            "source_parity_pct": item.get("source_parity_pct"),
            "match_100": bool(item["match_100"]) if "match_100" in item else legacy_match_100,
            "source_gap_pct": item.get("source_gap_pct") or [],
            "execution_gap_pct": item.get("execution_gap_pct") or [],
            "site": item.get("site", 0),
            "ours": item.get("ours", 0),
            "both": item.get("both", 0),
        })
    healthy = all(row["site_ok"] and row["match_100"] for row in rows)
    dup_sells = _duplicate_totals(payload)
    return {
        "ok": True,
        "status": "healthy" if healthy and not dup_sells else "attention",
        "as_of": payload.get("at"),
        "rows": rows,
        "dup_sells": dup_sells,
        "already_sold_rejects_today": payload.get("already_sold_rejects_today"),
        "source_file": files[0].name,
    }


@router.post("/api/paper-trading/intake")
def paper_trading_intake(signal_date: str | None = None):
    """당일(또는 지정일) BUY_CANDIDATE 신호를 paper_order_queue에 등록."""
    import paper_adapters as pa
    today = signal_date or date.today().isoformat()
    try:
        conn = _conn()
        cnt = pa.intake_signals(conn, as_of_date=today)
        conn.commit()
        conn.close()
        return {"status": "ok", "registered": cnt, "signal_date": today}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/paper-trading/fill")
def paper_trading_fill(fill_date: str | None = None):
    """pending 주문을 지정일(기본: 오늘) 시가로 체결."""
    import paper_adapters as pa
    today = fill_date or date.today().isoformat()
    try:
        conn = _conn()
        result = pa.fill_pending(conn, as_of_date=today)
        conn.close()
        return {
            "status": "ok",
            "fill_date": today,
            "bought": len(result["bought"]),
            "sold": len(result["sold"]),
            "unfilled": len(result["unfilled"]),
            "cancelled": len(result["cancelled"]),
            "carried": len(result["carried"]),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
