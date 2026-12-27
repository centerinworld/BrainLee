"""전략 엔진마다 다른 거래 기록을 왕복 거래 한 형식으로 맞춘다 (읽기 전용 연구, 2026-12-27).

형식: 표준(stock_code·entry_date·profit_pct), buy_date/sell_date(pnl_pct·pnl), 매수·매도 사건 기록(action).
청산일이 없는 기록은 버린다. 수량이 없으면 손익금액 ÷ (진입가 × 수익률)로 계산한다.
"""
from __future__ import annotations


def _quantity(t: dict, entry_price: float, ret: float, pnl) -> float:
    qty = t.get("qty") or t.get("shares")
    if qty:
        return float(qty)
    if pnl and entry_price and abs(ret) > 0.01:
        return abs(float(pnl) / (entry_price * ret / 100))
    return 0.0


def round_trips(trades: list[dict]) -> list[dict]:
    out: list[dict] = []
    bought: dict[str, list[str]] = {}
    for t in trades:
        code = str(t.get("stock_code") or t.get("code") or "")
        action = str(t.get("action") or "").upper()
        if action == "BUY" and "date" in t:  # 사건 기록의 매수: 진입일만 기억한다
            bought.setdefault(code, []).append(str(t["date"])[:10])
            continue
        if action in ("SELL", "SECTOR_EXIT"):
            if not bought.get(code):
                continue
            entry, exit_ = bought[code].pop(0), t.get("date")
        else:
            entry, exit_ = t.get("entry_date") or t.get("buy_date"), t.get("exit_date") or t.get("sell_date")
        ret = t.get("profit_pct", t.get("pnl_pct"))
        if not (code and entry and exit_ and ret is not None):
            continue
        entry_price = float(t.get("entry_price") or t.get("entry") or 0)
        pnl = next((t[k] for k in ("profit_amt", "pnl_krw", "pnl") if t.get(k) is not None), None)
        out.append({"stock_code": code, "entry_date": str(entry)[:10], "exit_date": str(exit_)[:10],
                    "entry_price": entry_price, "qty": _quantity(t, entry_price, float(ret), pnl),
                    "profit_pct": float(ret), "pnl": pnl, "exit_reason": t.get("exit_reason") or t.get("reason")})
    return out
