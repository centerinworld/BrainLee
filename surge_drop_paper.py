"""급락 후 강도·수급 전략 전용 PostgreSQL 가상매매 어댑터."""
from __future__ import annotations

import json
from datetime import date

import db_compat
import paper_execution as pe
from virtual_trading_ledger import available_cash

STRATEGY = "surge_drop_paper_v1"
POSITION_SIZE_KRW = 10_000_000
MAX_POSITIONS = 10
STOP_LOSS_PCT = 8.0
TRAILING_STOP_PCT = 15.0
TRAILING_ARM_PCT = 5.0
MAX_HOLD_DAYS = 10


def _mkt_cap_of(conn, code: str, day: str, price: float) -> float:
    row = conn.execute(
        "SELECT shares_outstanding FROM price_history "
        "WHERE stock_code=? AND substr(date,1,10)<=? AND shares_outstanding>0 "
        "ORDER BY date DESC LIMIT 1",
        (code, day),
    ).fetchone()
    return float(row[0]) * price / 1e8 if row and row[0] else 500.0


def _candidate_rows(conn, signal_date: str) -> list[dict]:
    from routes.surge_drop import _run_strategy_candidates

    result = _run_strategy_candidates(conn, as_of=signal_date, limit=MAX_POSITIONS)
    # 조건2는 연구용으로 화면에 노출하지만, 현재 검증 게이트(MDD/중앙값)를
    # 통과하지 못했으므로 가상매매에는 조건1 선방형만 투입한다.
    rows = [row for row in result["items"] if row.get("strategy_branch") == "조건1_선방"]
    rows.sort(key=lambda row: (
        bool(row.get("flow_ok")), bool(row.get("relative_strength_ok")),
        bool(row.get("sector_leader")), row.get("continuation_score", 0),
    ), reverse=True)
    return rows[:MAX_POSITIONS]


def intake(conn, signal_date: str) -> dict:
    """전략 조건을 만족한 종목을 D+1 시가 매수 대기 주문으로 등록."""
    pe.ensure(conn)
    candidates = _candidate_rows(conn, signal_date)
    candidate_codes = {row["stock_code"] for row in candidates}
    cancelled = []
    for order in pe.pending_orders(conn, STRATEGY, "buy"):
        if order["signal_date"] != signal_date or order["stock_code"] in candidate_codes:
            continue
        pe._close_order(conn, order["order_id"], "cancelled", "strategy_requalified_before_fill")
        cancelled.append({"stock_code": order["stock_code"], "order_id": order["order_id"]})
    registered = []
    for row in candidates:
        order_id, inserted = pe.queue_order(
            conn, strategy=STRATEGY, stock_code=row["stock_code"],
            stock_name=row["stock_name"], side="buy", signal_date=signal_date,
            snapshot={"strategy_id": STRATEGY, **row},
            params={"position_size_krw": POSITION_SIZE_KRW, "max_positions": MAX_POSITIONS},
            strategy_version="category_led_120_v1",
        )
        if inserted:
            registered.append({"stock_code": row["stock_code"], "stock_name": row["stock_name"], "order_id": order_id})
    conn.commit()
    return {
        "strategy": STRATEGY, "signal_date": signal_date, "candidates": candidates,
        "registered": registered, "cancelled_requalified": cancelled,
    }


def _check_exit_signals(conn, today: str) -> int:
    pe.ensure(conn)
    rows = conn.execute(
        "SELECT id,stock_code,stock_name,buy_price,entry_date FROM peak_holding "
        "WHERE strategy=? AND is_active=1", (STRATEGY,),
    ).fetchall()
    queued = 0
    for holding_id, code, name, buy_price, entry_date in rows:
        buy_price = float(buy_price or 0)
        if buy_price <= 0:
            continue
        current_row = conn.execute(
            "SELECT close FROM price_history WHERE stock_code=? AND substr(date,1,10)<=? AND close>0 "
            "ORDER BY date DESC LIMIT 1", (code, today),
        ).fetchone()
        if not current_row:
            continue
        current = float(current_row[0])
        peak_row = conn.execute(
            "SELECT MAX(close) FROM price_history WHERE stock_code=? AND substr(date,1,10)>=? "
            "AND substr(date,1,10)<=? AND close>0", (code, str(entry_date)[:10], today),
        ).fetchone()
        peak = float(peak_row[0] or buy_price)
        try:
            hold_days = (date.fromisoformat(today) - date.fromisoformat(str(entry_date)[:10])).days
        except ValueError:
            hold_days = 0
        change = (current / buy_price - 1) * 100
        reason = None
        if current <= buy_price * (1 - STOP_LOSS_PCT / 100):
            reason = f"stop_loss({change:.2f}%)"
        elif peak >= buy_price * (1 + TRAILING_ARM_PCT / 100) and current <= peak * (1 - TRAILING_STOP_PCT / 100):
            reason = f"trailing_stop({change:.2f}%)"
        elif hold_days >= MAX_HOLD_DAYS:
            reason = f"max_hold({hold_days}d)"
        if reason:
            _, inserted = pe.queue_order(
                conn, strategy=STRATEGY, stock_code=code, stock_name=name, side="sell",
                signal_date=today, holding_id=int(holding_id),
                snapshot={"exit_reason": reason, "current_price": current, "peak_price": peak},
                params={"exit": reason}, strategy_version="category_led_120_v1",
            )
            queued += int(inserted)
    conn.commit()
    return queued


def fill(conn, fill_date: str) -> dict:
    """pending 주문을 fill_date 시가에 체결하고, 기존 리스크 게이트를 재검사."""
    _check_exit_signals(conn, fill_date)

    def size_buy(order, open_price, _fill_day):
        cash = float(available_cash(conn, STRATEGY, pe.PAPER_INITIAL_CASH))
        active = conn.execute(
            "SELECT COUNT(*) FROM peak_holding WHERE strategy=? AND is_active=1", (STRATEGY,)
        ).fetchone()[0]
        if active >= MAX_POSITIONS:
            return 0, "max_positions_reached"
        budget = min(cash, POSITION_SIZE_KRW)
        qty = int(budget // open_price) if open_price > 0 else 0
        return (qty, None) if qty > 0 else (0, "zero_qty")

    def buy_reason(order):
        snapshot = json.loads(order.get("signal_snapshot_json") or "{}")
        return f"급락후 강도·수급 전략 [{snapshot.get('strategy_id', STRATEGY)}]"

    result = pe.settle(
        conn, STRATEGY, fill_date, size_buy=size_buy,
        mkt_cap_of=lambda code, day, price: _mkt_cap_of(conn, code, day, price),
        buy_reason=buy_reason,
    )
    conn.commit()
    return {
        "strategy": STRATEGY, "fill_date": fill_date,
        "bought": len(result["bought"]), "sold": len(result["sold"]),
        "unfilled": len(result["unfilled"]), "cancelled": len(result["cancelled"]),
        "carried": len(result["carried"]),
    }


def summary(conn) -> dict:
    cash = float(available_cash(conn, STRATEGY, pe.PAPER_INITIAL_CASH))
    mtm = pe.mark_to_market(conn, STRATEGY, date.today().isoformat())
    rows = conn.execute(
        "SELECT stock_code,stock_name,buy_price,current_price,quantity,entry_date,profit_pct "
        "FROM peak_holding WHERE strategy=? AND is_active=1 ORDER BY entry_date DESC", (STRATEGY,),
    ).fetchall()
    return {
        "strategy": STRATEGY, "cash_krw": round(cash), "mtm_krw": round(mtm),
        "return_pct": round((mtm / pe.PAPER_INITIAL_CASH - 1) * 100, 2),
        "positions": [
            {"stock_code": r[0], "stock_name": r[1], "buy_price": r[2], "current_price": r[3],
             "quantity": r[4], "entry_date": r[5], "profit_pct": r[6]}
            for r in rows
        ],
    }
