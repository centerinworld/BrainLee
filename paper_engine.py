"""Append-only, PostgreSQL-backed paper engine v1.

The first adapter is a deliberately small, auditable golden_cross adapter.  It
uses only rows whose date is <= ``as_of_date`` and never calls a live-order
client.  The execution contract is close-D signal -> next trading-day open.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from typing import Any

from backtest_common import _tx_cost


class FutureDataAccessError(RuntimeError):
    pass


class DuplicateRunError(RuntimeError):
    pass


def reconstruct_positions(fills: list[dict[str, Any]], as_of_date: str) -> dict[str, dict[str, Any]]:
    """Rebuild active lots from fills; a zero balance starts a new lot."""
    lots: dict[str, dict[str, Any]] = {}
    for f in sorted((x for x in fills if str(x["execute_date"])[:10] <= as_of_date),
                    key=lambda x: (str(x["execute_date"]), int(x.get("fill_id", 0)))):
        code, qty = str(f["stock_code"]), int(f["quantity"])
        if f["side"] == "BUY":
            if code not in lots:
                lots[code] = {"quantity": 0, "entry_date": str(f["execute_date"])[:10],
                              "entry_price": float(f["open_price"]),
                              "highest_price": float(f["open_price"]), "hold_days": 0}
            lots[code]["quantity"] += qty
        else:
            if code not in lots or qty > lots[code]["quantity"]:
                raise AssertionError(f"sell exceeds position: {code}")
            lots[code]["quantity"] -= qty
            if lots[code]["quantity"] == 0:
                del lots[code]
    return lots


@dataclass(frozen=True)
class GoldenCrossConfig:
    cross_days: int = 15
    vol_ratio: float = 1.2
    rs6m_min: float = -20.0
    trail_pct: float = -0.30
    trail_big: float = -0.35
    stop: float = -0.12
    max_hold: int = 300
    max_positions: int = 10
    max_new_per_month: int = 8
    min_mktcap: float = 4000.0
    avoid_overheat: float = 1.0
    big_gate: float = 0.50


def config_fingerprint(config: GoldenCrossConfig) -> str:
    raw = json.dumps(asdict(config), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def engine_code_sha256() -> str:
    root = Path(__file__).resolve().parent
    files = (root / "paper_engine.py", root / "backtest_common.py",
             root / "backtest_strategies" / "golden_cross.py")
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _iso(d: date | str) -> str:
    return d.isoformat() if isinstance(d, date) else str(d)[:10]


def _guard_as_of(rows: list[dict[str, Any]], as_of_date: str) -> None:
    for row in rows:
        if str(row.get("date", ""))[:10] > as_of_date:
            raise FutureDataAccessError(
                f"row date {row['date']} is after as_of_date {as_of_date}"
            )


def _ma(values: list[float], n: int) -> float | None:
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def _next_trade_date(conn, as_of_date: str) -> str | None:
    row = conn.execute(
        "SELECT MIN(date) FROM price_history WHERE stock_code='^KS11' AND date > ? AND close > 0 AND COALESCE(volume,0)>0",
        (as_of_date,),
    ).fetchone()
    return str(row[0])[:10] if row and row[0] else None


def _price_rows(conn, code: str, as_of_date: str, lookback: int = 180) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT date, close, COALESCE(open, close), COALESCE(volume, 0)
           FROM price_history WHERE stock_code=? AND date<=? AND close>0
           ORDER BY date DESC LIMIT ?""", (code, as_of_date, lookback)
    ).fetchall()
    out = [{"date": str(r[0])[:10], "close": float(r[1]), "open": float(r[2]), "volume": float(r[3] or 0)} for r in rows]
    out.reverse()
    _guard_as_of(out, as_of_date)
    return out


def _signal_fingerprint(signals: list[dict[str, Any]]) -> str:
    raw = json.dumps(signals, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_signals(strategy: str, as_of_date: str, conn, *, positions: dict[str, dict] | None = None,
                     config: GoldenCrossConfig | None = None) -> list[dict[str, Any]]:
    """Return signals using only data available on ``as_of_date``.

    The adapter keeps the backtest's core technical contract: MA20/MA60 cross
    within 15 sessions, volume confirmation, RS6M, market-cap floor and
    overheat exclusion.  Exit tests are close-based, matching golden_cross.py.
    """
    if strategy != "golden_cross":
        raise ValueError(f"unsupported strategy adapter: {strategy}")
    cfg = config or GoldenCrossConfig()
    positions = positions or {}
    as_of_date = _iso(as_of_date)
    market = _price_rows(conn, "^KS11", as_of_date, 180)
    market_closes = [r["close"] for r in market]
    market_by_date = {r["date"]: i for i, r in enumerate(market)}
    market6 = None
    if len(market_closes) >= 127 and market_closes[-127] > 0:
        market6 = market_closes[-1] / market_closes[-127] - 1
    codes = conn.execute(
        """SELECT DISTINCT p.stock_code FROM price_history p
           JOIN security_master_history h ON h.stock_code=p.stock_code
            AND h.effective_from<=p.date
            AND (h.effective_to IS NULL OR p.date<h.effective_to)
           JOIN security_share_history sh ON sh.stock_code=p.stock_code
            AND sh.effective_from<=p.date
            AND (sh.effective_to IS NULL OR p.date<sh.effective_to)
           WHERE p.date=? AND p.close>=1000 AND h.market IN ('KOSPI','KOSDAQ')
             AND h.is_tradable=1 AND p.close*sh.shares_issued/100000000.0>=?
             AND length(p.stock_code)=6""",
        (as_of_date, cfg.min_mktcap),
    ).fetchall()
    signals: list[dict[str, Any]] = []
    for (code_raw,) in codes:
        code = str(code_raw)
        rows = _price_rows(conn, code, as_of_date)
        if len(rows) < 145:
            continue
        closes = [r["close"] for r in rows]
        latest = closes[-1]
        i = len(rows) - 1
        pos = positions.get(code)
        if pos:
            entry = float(pos["entry_price"])
            peak = max(float(pos.get("highest_price", entry)), latest)
            pct = latest / entry - 1 if entry else 0
            trail = latest / peak - 1 if peak else 0
            reason = None
            if pct <= cfg.stop:
                reason = "손절"
            elif int(pos.get("hold_days", 0)) >= 10:
                limit = cfg.trail_big if pct > cfg.big_gate else cfg.trail_pct
                if pct > 0.05 and trail <= limit:
                    reason = "Trail"
            if reason is None and int(pos.get("hold_days", 0)) >= cfg.max_hold:
                reason = "만료"
            if reason:
                signals.append({"date": as_of_date, "stock_code": code, "side": "SELL", "score": pct, "reason": reason})
            continue
        ma20, ma60 = _ma(closes, 20), _ma(closes, 60)
        if not ma20 or not ma60 or ma20 <= ma60:
            continue
        crossed = False
        for back in range(2, cfg.cross_days + 1):
            if i < back:
                break
            a, b = _ma(closes[:i - back + 1], 20), _ma(closes[:i - back + 1], 60)
            if a is not None and b is not None and a <= b:
                crossed = True
                break
        if not crossed:
            continue
        v5 = sum(r["volume"] for r in rows[-5:]) / 5
        v20 = sum(r["volume"] for r in rows[-20:]) / 20
        if v20 <= 0 or v5 < v20 * cfg.vol_ratio or len(closes) < 127 or market6 is None:
            continue
        rs6m = (latest / closes[-127] - 1) - market6
        if rs6m < cfg.rs6m_min:
            continue
        if latest / closes[-41] - 1 > cfg.avoid_overheat:
            continue
        signals.append({"date": as_of_date, "stock_code": code, "side": "BUY", "score": rs6m, "reason": "golden_cross"})
    signals.sort(key=lambda x: (-float(x.get("score") or 0), x["stock_code"], x["side"]))
    return signals


def execution_costs(market_cap_eok: float, gross: float, side: str) -> dict[str, float]:
    buy_rate, sell_rate = _tx_cost(float(market_cap_eok))
    slip = buy_rate - 0.00015
    fee = gross * 0.00015
    tax = gross * 0.00180 if side == "SELL" else 0.0
    return {"fee": fee, "tax": tax, "slippage": gross * slip, "buy_rate": buy_rate, "sell_rate": sell_rate}


def verify_signal_input(signals: list[dict[str, Any]], as_of_date: str) -> str:
    _guard_as_of(signals, as_of_date)
    return _signal_fingerprint(signals)


class PaperEngineV1:
    """One-day-at-a-time executor for the isolated v1 tables."""

    def __init__(self, conn, *, config: GoldenCrossConfig | None = None, initial_cash: float = 100_000_000.0):
        self.conn = conn
        self.config = config or GoldenCrossConfig()
        self.initial_cash = float(initial_cash)
        self.strategy = "golden_cross"
        self.engine_version = "paper_engine_v1.4"
        self.cost_model_version = "backtest_tx_cost_v1"

    def account(self, mode: str, live_start_date: str | None = None) -> int:
        if mode not in {"verification", "live"}:
            raise ValueError("mode must be verification or live")
        fp = config_fingerprint(self.config)
        row = self.conn.execute(
            """SELECT account_id FROM paper_engine_v1_accounts
               WHERE strategy_key=? AND mode=? AND config_fingerprint=? AND engine_version=?""",
            (self.strategy, mode, fp, self.engine_version),
        ).fetchone()
        if row:
            invalid = self.conn.execute("SELECT 1 FROM paper_engine_v1_account_events WHERE account_id=? AND event_type='INVALID_LEDGER' LIMIT 1", (row[0],)).fetchone()
            if invalid:
                raise RuntimeError(f"account {row[0]} is INVALID_LEDGER and cannot be reused")
            stored = self.conn.execute("SELECT strategy_config_json->>'engine_code_sha256' FROM paper_engine_v1_accounts WHERE account_id=?", (row[0],)).fetchone()[0]
            current = engine_code_sha256()
            if stored != current:
                raise RuntimeError("engine code hash changed; increment engine_version before reuse")
            return int(row[0])
        config_payload = {**asdict(self.config), "engine_code_sha256": engine_code_sha256()}
        self.conn.execute(
            """INSERT INTO paper_engine_v1_accounts
               (strategy_key,mode,config_fingerprint,engine_version,cost_model_version,
                initial_cash,strategy_config_json,live_start_date)
               VALUES(?,?,?,?,?,?,CAST(? AS jsonb),?)""",
            (self.strategy, mode, fp, self.engine_version, self.cost_model_version,
             self.initial_cash, json.dumps(config_payload, sort_keys=True), live_start_date),
        )
        row = self.conn.execute(
            """SELECT account_id FROM paper_engine_v1_accounts
               WHERE strategy_key=? AND mode=? AND config_fingerprint=? AND engine_version=?""",
            (self.strategy, mode, fp, self.engine_version),
        ).fetchone()
        return int(row[0])

    def _positions(self, account_id: int, before_date: str) -> dict[str, dict[str, Any]]:
        """Rebuild holdings from immutable fills; snapshots are never the source of truth."""
        rows = self.conn.execute(
            """SELECT fill_id,stock_code,side,execute_date,quantity,open_price
               FROM paper_engine_v1_fills WHERE account_id=? AND execute_date<=?
               ORDER BY execute_date,fill_id""",
            (account_id, before_date),
        ).fetchall()
        fills = [{"fill_id": r[0], "stock_code": r[1], "side": r[2], "execute_date": r[3],
                  "quantity": r[4], "open_price": r[5]} for r in rows]
        out = reconstruct_positions(fills, before_date)
        for code, pos in out.items():
            snap = self.conn.execute(
                """SELECT highest_price, hold_days FROM paper_engine_v1_position_snapshots
                   WHERE account_id=? AND stock_code=? AND trade_date>=? AND trade_date<=? AND quantity>0
                   ORDER BY trade_date DESC LIMIT 1""", (account_id, code, pos["entry_date"], before_date)
            ).fetchone()
            if snap and str(pos["entry_date"])[:10] <= str(before_date)[:10]:
                pos["highest_price"], pos["hold_days"] = float(snap[0]), int(snap[1])
        return out

    def run_day(self, as_of_date: str, *, mode: str = "verification") -> dict[str, Any]:
        if mode == "live":
            raise RuntimeError("live mode disabled until pending D+1 open-fill stage is implemented")
        try:
            return self._run_day_once(as_of_date, mode=mode)
        except Exception:
            self.conn.rollback()
            raise

    def _run_day_once(self, as_of_date: str, *, mode: str = "verification") -> dict[str, Any]:
        as_of_date = _iso(as_of_date)
        account_id = self.account(mode, as_of_date if mode == "live" else None)
        next_date = _next_trade_date(self.conn, as_of_date)
        positions = self._positions(account_id, as_of_date)
        signals = generate_signals(self.strategy, as_of_date, self.conn, positions=positions, config=self.config)
        fingerprint = verify_signal_input(signals, as_of_date)
        existing = self.conn.execute(
            "SELECT run_id,input_fingerprint FROM paper_engine_v1_runs WHERE account_id=? AND as_of_date=? AND engine_version=?",
            (account_id, as_of_date, self.engine_version),
        ).fetchone()
        if existing:
            event_hash = self.conn.execute("""SELECT detail_json->>'engine_code_sha256'
                FROM paper_engine_v1_run_events WHERE run_id=? AND event_type='RUN_STARTED'
                ORDER BY event_id DESC LIMIT 1""", (existing[0],)).fetchone()
            if event_hash and event_hash[0] != engine_code_sha256():
                raise RuntimeError("run engine code hash changed; increment engine_version before rerun")
            if str(existing[1]) != fingerprint:
                raise DuplicateRunError(f"immutable run fingerprint changed for {as_of_date}")
            return {"run_id": int(existing[0]), "account_id": account_id, "mode": mode,
                    "signals": len(signals), "idempotent": True, "next_trade_date": next_date}
        self.conn.execute(
            """INSERT INTO paper_engine_v1_runs(account_id,mode,as_of_date,next_trade_date,input_fingerprint,engine_version)
               VALUES(?,?,?,?,?,?)""",
            (account_id, mode, as_of_date, next_date, fingerprint, self.engine_version),
        )
        run_id = int(self.conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_runs','run_id'))").fetchone()[0])
        self.conn.execute("INSERT INTO paper_engine_v1_run_events(run_id,event_type,detail_json) VALUES(?, 'RUN_STARTED', CAST(? AS jsonb))",
                          (run_id, json.dumps({"mode": mode, "as_of_date": as_of_date,
                                               "engine_version": self.engine_version,
                                               "engine_code_sha256": engine_code_sha256()})))
        for rank, signal in enumerate(signals, 1):
            self.conn.execute(
                """INSERT INTO paper_engine_v1_signals(run_id,stock_code,side,rank_no,score,evidence_json)
                   VALUES(?,?,?,?,?,CAST(? AS jsonb))""",
                (run_id, signal["stock_code"], signal["side"], rank, signal.get("score"), json.dumps(signal, ensure_ascii=False)),
            )
        self._execute_orders(run_id, account_id, next_date, signals, positions)
        self.conn.execute("INSERT INTO paper_engine_v1_run_events(run_id,event_type,detail_json) VALUES(?, 'RUN_SUCCEEDED', CAST(? AS jsonb))",
                          (run_id, json.dumps({"signals": len(signals), "next_trade_date": next_date})))
        self._assert_invariants(account_id)
        self.conn.commit()
        return {"run_id": run_id, "account_id": account_id, "mode": mode,
                "signals": len(signals), "idempotent": False, "next_trade_date": next_date}

    def _execute_orders(self, run_id: int, account_id: int, execute_date: str | None,
                        signals: list[dict[str, Any]], positions: dict[str, dict[str, Any]]) -> None:
        if not execute_date:
            return
        initial = float(self.conn.execute("SELECT initial_cash FROM paper_engine_v1_accounts WHERE account_id=?", (account_id,)).fetchone()[0])
        cash = initial + float(self.conn.execute("SELECT COALESCE(SUM(cash_delta),0) FROM paper_engine_v1_cash_ledger WHERE account_id=?", (account_id,)).fetchone()[0])
        filled_codes = set(positions)
        # Free existing slots and cash first. This is the backtest ordering contract.
        ordered_signals = [s for s in signals if s["side"] == "SELL"] + [s for s in signals if s["side"] == "BUY"]
        month_buys = int(self.conn.execute(
            "SELECT COUNT(*) FROM paper_engine_v1_fills WHERE account_id=? AND side='BUY' AND TO_CHAR(execute_date,'YYYY-MM')=?",
            (account_id, execute_date[:7])).fetchone()[0])
        for signal in ordered_signals:
            code, side = signal["stock_code"], signal["side"]
            row = self.conn.execute("SELECT open FROM price_history WHERE stock_code=? AND date=? AND open>0", (code, execute_date)).fetchone()
            open_price = float(row[0]) if row else None
            before = int(positions.get(code, {}).get("quantity", 0))
            if side == "SELL":
                qty = before
            else:
                mcap_row = self.conn.execute("""SELECT p.close*sh.shares_issued/100000000.0
                    FROM price_history p JOIN security_share_history sh ON sh.stock_code=p.stock_code
                    AND sh.effective_from<=p.date AND (sh.effective_to IS NULL OR p.date<sh.effective_to)
                    WHERE p.stock_code=? AND p.date<=? AND p.close>0
                    ORDER BY p.date DESC LIMIT 1""", (code, execute_date)).fetchone()
                mcap = float(mcap_row[0]) if mcap_row else 0.0
                buy_rate, _ = _tx_cost(mcap)
                budget = min(10_000_000.0, max(0.0, cash))
                qty = int(budget // (open_price * (1 + buy_rate))) if open_price and budget > 0 else 0
                if code in filled_codes or len(filled_codes) >= self.config.max_positions:
                    qty = 0
                if month_buys >= self.config.max_new_per_month:
                    qty = 0
            status = "FILLED" if open_price and qty > 0 else "SKIPPED"
            if status == "FILLED":
                reason = None
            elif not row:
                reason = "PRICE_ROW_MISSING"
            elif not open_price:
                reason = "OPEN_NULL_OR_ZERO"
            elif side == "BUY" and code in filled_codes:
                reason = "DUPLICATE_POSITION"
            elif side == "BUY" and len(filled_codes) >= self.config.max_positions:
                reason = "POSITION_LIMIT"
            elif side == "BUY" and month_buys >= self.config.max_new_per_month:
                reason = "MONTHLY_NEW_LIMIT"
            elif side == "BUY" and cash <= 0:
                reason = "INSUFFICIENT_CASH"
            else:
                reason = "ZERO_QUANTITY"
            sigrow = self.conn.execute("SELECT signal_id FROM paper_engine_v1_signals WHERE run_id=? AND stock_code=? AND side=?", (run_id, code, side)).fetchone()
            self.conn.execute("""INSERT INTO paper_engine_v1_orders(signal_id,account_id,execute_date,stock_code,side,quantity,status,skip_reason)
                               VALUES(?,?,?,?,?,?,?,?)""", (sigrow[0], account_id, execute_date, code, side, qty, status, reason))
            if status != "FILLED":
                continue
            mcap_row = self.conn.execute("""SELECT p.close*sh.shares_issued/100000000.0
                FROM price_history p JOIN security_share_history sh ON sh.stock_code=p.stock_code
                AND sh.effective_from<=p.date AND (sh.effective_to IS NULL OR p.date<sh.effective_to)
                WHERE p.stock_code=? AND p.date<=? AND p.close>0
                ORDER BY p.date DESC LIMIT 1""", (code, execute_date)).fetchone()
            mcap = float(mcap_row[0]) if mcap_row else 0.0
            gross = open_price * qty
            costs = execution_costs(mcap, gross, side)
            cash_delta = -(gross + costs["fee"] + costs["slippage"]) if side == "BUY" else gross - costs["fee"] - costs["tax"] - costs["slippage"]
            after = before + qty if side == "BUY" else before - qty
            order_id = int(self.conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_orders','order_id'))").fetchone()[0])
            self.conn.execute("""INSERT INTO paper_engine_v1_fills(order_id,account_id,stock_code,side,execute_date,quantity,open_price,fill_price,gross_amount,fee_amount,tax_amount,slippage_amount,cash_delta,position_before_qty,position_after_qty,strategy_reason)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (order_id, account_id, code, side, execute_date, qty, open_price, open_price, gross, costs["fee"], costs["tax"], costs["slippage"], cash_delta, before, after, signal.get("reason", "signal")))
            fill_id = int(self.conn.execute("SELECT currval(pg_get_serial_sequence('paper_engine_v1_fills','fill_id'))").fetchone()[0])
            cash += cash_delta
            self.conn.execute("INSERT INTO paper_engine_v1_cash_ledger(account_id,fill_id,cash_delta,balance_after) VALUES(?,?,?,?)", (account_id, fill_id, cash_delta, cash))
            if side == "BUY":
                filled_codes.add(code)
                month_buys += 1
                positions[code] = {"quantity": qty, "entry_date": execute_date, "entry_price": open_price, "highest_price": open_price, "hold_days": 0}
            else:
                filled_codes.discard(code); positions.pop(code, None)
        all_position_codes = set(positions) | {s["stock_code"] for s in signals}
        for code in all_position_codes:
            pos = positions.get(code)
            if not pos:
                prev = self.conn.execute("""SELECT entry_date,entry_price,highest_price,hold_days
                    FROM paper_engine_v1_position_snapshots WHERE account_id=? AND stock_code=?
                    ORDER BY trade_date DESC LIMIT 1""", (account_id, code)).fetchone()
                if not prev:
                    continue
                pos = {"quantity": 0, "entry_date": prev[0], "entry_price": float(prev[1]),
                       "highest_price": float(prev[2]), "hold_days": int(prev[3])}
            close = self.conn.execute("SELECT close FROM price_history WHERE stock_code=? AND date<=? AND close>0 ORDER BY date DESC LIMIT 1", (code, execute_date)).fetchone()
            if not close:
                continue
            today_close = self.conn.execute("SELECT close FROM price_history WHERE stock_code=? AND date=? AND close>0", (code, execute_date)).fetchone()
            highest = 0.0 if pos["quantity"] == 0 else max(float(pos["highest_price"]), float(today_close[0])) if today_close else float(pos["highest_price"])
            hold_days = 0 if pos["quantity"] == 0 else int(pos.get("hold_days", 0)) + 1
            self.conn.execute("""INSERT INTO paper_engine_v1_position_snapshots(account_id,trade_date,stock_code,quantity,entry_date,entry_price,highest_price,hold_days,corp_action_factor)
                               VALUES(?,?,?,?,?,?,?,?,1)""", (account_id, execute_date, code, pos["quantity"], pos["entry_date"], pos["entry_price"], highest, hold_days))
        positions_value = 0.0
        for code, pos in positions.items():
            row = self.conn.execute("SELECT close FROM price_history WHERE stock_code=? AND date<=? AND close>0 ORDER BY date DESC LIMIT 1", (code, execute_date)).fetchone()
            if row: positions_value += float(row[0]) * int(pos["quantity"])
        self.conn.execute("""INSERT INTO paper_engine_v1_equity_daily(account_id,trade_date,cash,positions_value,equity,return_pct,input_fingerprint)
                           VALUES(?,?,?,?,?,?,?)""", (account_id, execute_date, cash, positions_value, cash + positions_value, (cash + positions_value) / initial * 100 - 100, str(run_id)))

    def _assert_invariants(self, account_id: int) -> None:
        cash = float(self.conn.execute("SELECT initial_cash + COALESCE((SELECT SUM(cash_delta) FROM paper_engine_v1_cash_ledger WHERE account_id=?),0) FROM paper_engine_v1_accounts WHERE account_id=?", (account_id, account_id)).fetchone()[0])
        if cash < -0.01:
            raise AssertionError(f"negative cash: {cash}")
        bad = self.conn.execute("""SELECT stock_code, SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END)
            FROM paper_engine_v1_fills WHERE account_id=? GROUP BY stock_code
            HAVING SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END)<0""", (account_id,)).fetchall()
        if bad:
            raise AssertionError(f"negative position: {bad[:5]}")
        continuity = self.conn.execute(
            "SELECT cash_delta,balance_after FROM paper_engine_v1_cash_ledger WHERE account_id=? ORDER BY ledger_id",
            (account_id,),
        ).fetchall()
        running = float(self.conn.execute("SELECT initial_cash FROM paper_engine_v1_accounts WHERE account_id=?", (account_id,)).fetchone()[0])
        for delta, balance_after in continuity:
            running += float(delta)
            if abs(running - float(balance_after)) > 0.01:
                raise AssertionError("cash ledger balance continuity violated")
        bad_sells = self.conn.execute(
            "SELECT quantity,position_before_qty FROM paper_engine_v1_fills WHERE account_id=? AND side='SELL' AND quantity>position_before_qty",
            (account_id,),
        ).fetchall()
        if bad_sells:
            raise AssertionError("sell quantity exceeds prior position")
        eq = self.conn.execute("""SELECT trade_date,cash,positions_value,equity
            FROM paper_engine_v1_equity_daily WHERE account_id=? ORDER BY trade_date DESC LIMIT 1""", (account_id,)).fetchone()
        if eq:
            trade_date, eq_cash, positions_value, equity = eq
            snaps = self.conn.execute("""SELECT stock_code,quantity FROM paper_engine_v1_position_snapshots
                WHERE account_id=? AND trade_date=?""", (account_id, trade_date)).fetchall()
            net_rows = self.conn.execute("""SELECT stock_code,SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END)
                FROM paper_engine_v1_fills WHERE account_id=? AND execute_date<=? GROUP BY stock_code
                HAVING SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END)>0""", (account_id, trade_date)).fetchall()
            net_codes = {str(code) for code, _qty in net_rows}
            snap_codes = {str(code) for code, qty in snaps if int(qty) > 0}
            if net_codes != snap_codes:
                raise AssertionError(f"snapshot position set mismatch: fills={net_codes} snapshots={snap_codes}")
            for code, snap_qty in snaps:
                net = self.conn.execute("""SELECT COALESCE(SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END),0)
                    FROM paper_engine_v1_fills WHERE account_id=? AND stock_code=? AND execute_date<=?""",
                    (account_id, code, trade_date)).fetchone()[0]
                if int(snap_qty) != int(net):
                    raise AssertionError(f"snapshot quantity mismatch: {code} {snap_qty}!={net}")
            mark = 0.0
            for code, snap_qty in snaps:
                price = self.conn.execute("SELECT close FROM price_history WHERE stock_code=? AND date<=? AND close>0 ORDER BY date DESC LIMIT 1", (code, trade_date)).fetchone()
                if not price:
                    if int(snap_qty) > 0:
                        raise AssertionError(f"no evaluation price for held position: {code}")
                    continue
                mark += float(price[0]) * int(snap_qty)
            if abs(float(positions_value) - mark) > 0.01 or abs(float(equity) - (float(eq_cash) + mark)) > 0.01:
                raise AssertionError("equity valuation invariant violated")

