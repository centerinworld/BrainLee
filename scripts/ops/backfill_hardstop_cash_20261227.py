#!/usr/bin/env python3
"""공통 손절이 입금하지 않은 가상 매도대금 복구 (2026-12-27). 모의 계좌 전용, 실주문과 무관.

대상: `peak_trade` 매도 중 원장 기록(ref_key)이 없고, 같은 보유(holding_id)의 원장 매수가 있으며 수량이 같은 것.
기본은 시험 실행(rollback). `--apply`면 백업 표를 만든 뒤 한 트랜잭션으로 반영한다. 다시 실행해도 중복 입금되지 않는다(ref_key).
되돌리기: virtual_cash_accounts / virtual_cash_ledger / virtual_position_costs 의 `_backup_20261227` 표 참고.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SUFFIX = "_backup_20261227"
TABLES = ("virtual_cash_accounts", "virtual_cash_ledger", "virtual_position_costs")


def _stamp(value) -> str:
    return str(value or "").replace("T", " ")[:19]


def plan(conn) -> list[dict]:
    from virtual_trading_ledger import has_matching_buy

    sells = conn.execute(
        """SELECT t.id,t.strategy,t.stock_name,t.price,t.quantity,t.profit,t.tx_at FROM peak_trade t
            WHERE t.tx_type='sell' AND t.strategy IN (SELECT strategy FROM virtual_cash_accounts)
              AND NOT EXISTS (SELECT 1 FROM virtual_cash_ledger l WHERE l.ref_key='peak_trade:'||t.id)
            ORDER BY t.id"""
    ).fetchall()
    out, used = [], set()
    for trade_id, strategy, name, price, qty, profit, tx_at in [tuple(r) for r in sells]:
        holdings = conn.execute(
            "SELECT id,stock_code,sold_at FROM peak_holding WHERE strategy=? AND stock_name=? AND is_active=0 "
            "AND abs(sell_price-?)<0.01", (strategy, name, float(price))
        ).fetchall()
        match = [(h[0], h[1]) for h in holdings if h[0] not in used and _stamp(h[2]) == _stamp(tx_at)]
        if not match:
            continue
        holding_id, code = match[0]
        buy = conn.execute(
            "SELECT quantity FROM virtual_cash_ledger WHERE strategy=? AND event_type='buy' AND holding_id=?",
            (strategy, holding_id),
        ).fetchone()
        sold = conn.execute(
            "SELECT 1 FROM virtual_cash_ledger WHERE strategy=? AND event_type='sell' AND holding_id=?",
            (strategy, holding_id),
        ).fetchone()
        if not buy or sold or int(buy[0]) != int(qty) or not has_matching_buy(conn, strategy, holding_id, str(code)):
            continue
        used.add(holding_id)
        out.append(dict(strategy=strategy, stock_code=str(code), stock_name=str(name), holding_id=int(holding_id),
                        quantity=int(qty), price=float(price), gross_profit=float(profit or 0),
                        ref_key=f"peak_trade:{trade_id}", occurred_at=str(tx_at)))
    return out


def balances(conn) -> dict:
    return {r[0]: float(r[1]) for r in (tuple(x) for x in conn.execute(
        "SELECT strategy,balance_krw FROM virtual_cash_accounts").fetchall())}


def main(apply: bool = False) -> int:
    from db_compat import connect_primary_db
    from virtual_trading_ledger import record_trade

    conn = connect_primary_db(timeout=30)
    try:
        items = plan(conn)
        before = balances(conn)
        if apply and items:
            for table in TABLES:
                conn.execute(f"CREATE TABLE IF NOT EXISTS {table}{SUFFIX} AS SELECT * FROM {table}")
        for item in items:
            record_trade(conn, initial_cash=100_000_000.0, side="sell", **item)
        after = balances(conn)
        print(f"대상 {len(items)}건 ({'적용' if apply else '시험 실행, 반영 안 함'})")
        for s in sorted(before):
            if abs(after[s] - before[s]) > 1:
                print(f"  {s:20s} {before[s]:>14,.0f} -> {after[s]:>14,.0f}")
        if apply:
            conn.commit()
        else:
            conn.rollback()
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--apply" in sys.argv))
