#!/usr/bin/env python3
"""2026-10-19 23:11 value_mirror 오류 매도 10건 취소 (2026-12-27 사용자 승인). 모의 계좌 전용, 실주문과 무관.

스탁이지 접속 장애 중 '사이트에서 사라짐'으로 오인한 매도다. 사이트는 계속 보유 중이다.
원래 매도 행은 남기고 `sell_cancel` 행을 추가하며(현금 원장·peak_trade), 보유 행의 매도 표시를 지운다.
기본은 시험 실행(rollback). `--apply`면 대상 행을 JSON으로 백업한 뒤 한 트랜잭션으로 반영한다.
이미 취소했거나 행이 승인 당시와 다르면 아무것도 바꾸지 않고 멈춘다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

STRATEGY = "value_mirror"
SOLD_AT = "2026-10-19 23:11"
TARGETS = {1593: 414, 1594: 424, 1595: 416, 1596: 412, 1597: 422,  # peak_trade.id: peak_holding.id
           1598: 420, 1599: 418, 1600: 410, 1601: 407, 1602: 403}
BACKUP_DIR = ROOT / "backups" / "value_mirror_sell_cancel_20261227"


def plan(conn, targets: dict[int, int]) -> list[dict]:
    items = []
    for trade_id, holding_id in targets.items():
        trade = conn.execute(
            "SELECT stock_name,price,quantity,total_amount,profit,profit_pct FROM peak_trade "
            "WHERE id=? AND holding_id=? AND strategy=? AND tx_type='sell' AND tx_at=?",
            (trade_id, holding_id, STRATEGY, SOLD_AT)).fetchone()
        holding = conn.execute(
            "SELECT quantity FROM peak_holding WHERE id=? AND strategy=? AND is_active=1 AND sold_at=?",
            (holding_id, STRATEGY, SOLD_AT)).fetchone()
        sell = conn.execute(
            "SELECT quantity FROM virtual_cash_ledger WHERE ref_key=? AND event_type='sell' AND holding_id=?",
            (f"peak_trade:{trade_id}", holding_id)).fetchone()
        if not (trade and holding and sell and int(trade[2]) == int(holding[0]) == int(sell[0])):
            raise SystemExit(f"중단: 매매 {trade_id}/보유 {holding_id}가 승인 당시와 다름 — 아무것도 바꾸지 않음")
        items.append(dict(zip(("stock_name", "price", "quantity", "total_amount", "profit", "profit_pct"), tuple(trade)),
                          trade_id=trade_id, holding_id=holding_id))
    return items


def apply_cancel(conn, items: list[dict], now: str) -> None:
    from virtual_trading_ledger import cancel_sell

    for it in items:
        if not cancel_sell(conn, f"peak_trade:{it['trade_id']}", occurred_at=now)["inserted"]:
            raise SystemExit(f"중단: 이미 취소된 매도 {it['trade_id']}")
        conn.execute(
            "INSERT INTO peak_trade (holding_id,stock_name,tx_type,price,quantity,total_amount,profit,profit_pct,tx_at,strategy) "
            "VALUES (?,?,'sell_cancel',?,?,?,?,?,?,?)",
            (it["holding_id"], it["stock_name"], it["price"], it["quantity"], it["total_amount"], -(it["profit"] or 0),
             -(it["profit_pct"] or 0), now, STRATEGY))
        conn.execute(
            "UPDATE peak_holding SET sold_at=NULL,sell_price=NULL,sold_price=NULL,updated_at=? WHERE id=? AND is_active=1 AND sold_at=?",
            (now, it["holding_id"], SOLD_AT))


def _rows(conn, sql: str, params=()) -> list[dict]:
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, tuple(r))) for r in cur.fetchall()]


def snapshot(conn) -> dict:
    return {t: _rows(conn, f"SELECT * FROM {t} WHERE strategy=? ORDER BY 1", (STRATEGY,))
            for t in ("virtual_cash_accounts", "virtual_cash_ledger", "virtual_position_costs", "peak_holding", "peak_trade")}


def main(apply: bool = False) -> int:
    from db_compat import connect_primary_db

    conn = connect_primary_db(timeout=30)
    try:
        before = snapshot(conn)
        items = plan(conn, TARGETS)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if apply:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            path = BACKUP_DIR / f"before_{now.replace(' ', '_').replace(':', '')}.json"
            path.write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            print("백업", path)
        apply_cancel(conn, items, now)
        after = snapshot(conn)
        a, b = before["virtual_cash_accounts"][0], after["virtual_cash_accounts"][0]
        for key in ("balance_krw", "total_fees", "total_taxes", "total_slippage", "realized_pnl_gross", "realized_pnl_net"):
            print(f"  {key:20s} {float(a[key]):>16,.1f} -> {float(b[key]):>16,.1f}")
        open_rows = [h for h in after["peak_holding"] if h["is_active"] == 1 and not h["sold_at"]]
        print(f"대상 {len(items)}건, 취소 후 정상 보유 {len(open_rows)}건 ({'적용' if apply else '시험 실행, 반영 안 함'})")
        if len(open_rows) != len(items):
            raise SystemExit("중단: 보유 건수가 맞지 않음")
        conn.commit() if apply else conn.rollback()
        return 0
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--apply" in sys.argv))
