#!/usr/bin/env python3
"""peak_mirror 피에스케이홀딩스 매도 정정 (2026-12-27 사용자 승인). 모의 계좌 전용, 실주문과 무관.

스탁이지 접속 장애로 10-19 23:11에 194,800원 매도로 기록됐지만, 실제 스탁이지 매도는 10-20 15:21 179,000원이다
(`stockeasy_trade_history` 거래 2650). 기존 매도 행은 남기고 취소 행과 실제 매도 행을 추가한다.
기본은 시험 실행(rollback). `--apply`면 JSON 백업 후 한 트랜잭션으로 반영한다. 다시 실행하면 멈춘다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

STRATEGY, HOLDING_ID, TRADE_ID = "peak_mirror", 406, 1592
WRONG_SOLD_AT = "2026-10-19 23:11"
SOLD_AT, PRICE = "2026-10-20 15:21", 179_000.0
BACKUP_DIR = ROOT / "backups" / "peak_mirror_sell_correct_20261227"
TABLES = ("virtual_cash_accounts", "virtual_cash_ledger", "virtual_position_costs", "peak_holding", "peak_trade")
INSERT_TRADE = ("INSERT INTO peak_trade (holding_id,stock_name,tx_type,price,quantity,total_amount,profit,profit_pct,tx_at,strategy,source_price) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)")


def apply_fix(conn, now: str) -> None:
    from virtual_trading_ledger import cancel_sell, record_trade

    h = conn.execute("SELECT stock_code,stock_name,buy_price,quantity FROM peak_holding "
                     "WHERE id=? AND strategy=? AND is_active=0 AND sold_at=?", (HOLDING_ID, STRATEGY, WRONG_SOLD_AT)).fetchone()
    t = conn.execute("SELECT price,quantity,total_amount,profit,profit_pct FROM peak_trade "
                     "WHERE id=? AND holding_id=? AND strategy=? AND tx_type='sell' AND tx_at=?",
                     (TRADE_ID, HOLDING_ID, STRATEGY, WRONG_SOLD_AT)).fetchone()
    if not h or not t or int(h[3]) != int(t[1]):
        raise SystemExit("중단: 행이 승인 당시와 다르거나 이미 정정됨 — 아무것도 바꾸지 않음")
    code, name, buy_price, qty = str(h[0]), str(h[1]), float(h[2]), int(h[3])
    if not cancel_sell(conn, f"peak_trade:{TRADE_ID}", occurred_at=now)["inserted"]:
        raise SystemExit("중단: 이미 취소된 매도")
    conn.execute(INSERT_TRADE, (HOLDING_ID, name, "sell_cancel", t[0], qty, t[2], -(t[3] or 0), -(t[4] or 0), now, STRATEGY, None))
    profit, pct = (PRICE - buy_price) * qty, (PRICE / buy_price - 1) * 100
    trade = conn.execute(INSERT_TRADE, (HOLDING_ID, name, "sell", PRICE, qty, PRICE * qty, profit, pct, SOLD_AT, STRATEGY, PRICE))
    booked = record_trade(conn, strategy=STRATEGY, initial_cash=100_000_000.0, side="sell", stock_code=code, stock_name=name,
                          holding_id=HOLDING_ID, quantity=qty, price=PRICE, ref_key=f"peak_trade:{int(trade.lastrowid)}",
                          occurred_at=SOLD_AT, gross_profit=profit)
    if not booked["inserted"]:
        raise SystemExit("중단: 새 매도가 원장에 기록되지 않음")
    conn.execute("UPDATE peak_holding SET sold_at=?,sell_price=?,sold_price=?,current_price=?,profit_pct=?,updated_at=? WHERE id=?",
                 (SOLD_AT, PRICE, PRICE, PRICE, pct, now, HOLDING_ID))


def _rows(conn, table: str) -> list[dict]:
    cur = conn.execute(f"SELECT * FROM {table} WHERE strategy=? ORDER BY 1", (STRATEGY,))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, tuple(r))) for r in cur.fetchall()]


def main(apply: bool = False) -> int:
    from db_compat import connect_primary_db

    conn = connect_primary_db(timeout=30)
    try:
        before = {t: _rows(conn, t) for t in TABLES}
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        apply_fix(conn, now)
        after = _rows(conn, "virtual_cash_accounts")[0]
        for key in ("balance_krw", "total_fees", "total_taxes", "total_slippage", "realized_pnl_gross", "realized_pnl_net"):
            print(f"  {key:20s} {float(before['virtual_cash_accounts'][0][key]):>16,.1f} -> {float(after[key]):>16,.1f}")
        if apply:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            path = BACKUP_DIR / f"before_{now.replace(' ', '_').replace(':', '')}.json"
            path.write_text(json.dumps(before, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            conn.commit()
            print("적용, 백업", path)
        else:
            conn.rollback()
            print("시험 실행, 반영 안 함")
        return 0
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--apply" in sys.argv))
