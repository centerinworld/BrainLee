"""Fail-closed freshness guard for Korean equity purchase paths."""
from __future__ import annotations


def _iso_date(value) -> str | None:
    if value is None:
        return None
    raw = str(value).strip()
    if len(raw) >= 8 and raw[:8].isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    return raw[:10] or None


def stale_price_status(conn, stock_code: str, max_official_lag: int = 2) -> dict:
    code = str(stock_code or "")
    official = [_iso_date(r[0]) for r in conn.execute(
        """SELECT bas_dt FROM stock_price_daily WHERE COALESCE(volume,0)>0
           GROUP BY bas_dt ORDER BY bas_dt DESC LIMIT ?""", (max_official_lag + 1,)
    ).fetchall() if _iso_date(r[0])]
    latest = conn.execute(
        "SELECT MAX(date) FROM price_history WHERE stock_code=? AND close>0", (code,)
    ).fetchone()
    latest_price = _iso_date(latest[0]) if latest and latest[0] else None
    cutoff = official[max_official_lag] if len(official) > max_official_lag else (official[-1] if official else None)
    stale = bool(cutoff and (not latest_price or latest_price < cutoff))
    return {"stale": stale, "reason": "stale_price" if stale else None,
            "latest_price_date": latest_price, "latest_official_dates": official,
            "cutoff_date": cutoff, "max_official_lag": max_official_lag}


def annotate_candidate(conn, candidate: dict) -> dict:
    status = stale_price_status(conn, candidate.get("stock_code"))
    if status["stale"]:
        candidate = dict(candidate)
        candidate["executable"] = False
        candidate["blocked_reason"] = "stale_price"
        candidate["price_freshness"] = status
    return candidate
