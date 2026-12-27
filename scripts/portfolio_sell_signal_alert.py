#!/usr/bin/env python3
"""보유종목 매도 알림 (텔레그램, 자동매도 아님).

2026-10-29 단순화: 점수제(손실·고점이탈·이평·수급·프로그램·대차 합산)를 없애고 가격 규칙만 쓴다.
스탁이지 실제 매수 716건 비교에서 수급·대차·프로그램 항목은 성과를 높이지 못했다(빼면 오히려 소폭 개선).
  매도  ① 손절 −8%: 장중 저가 ≤ 매입가×0.92
        ② 60일선 이탈: 종가 < MA60×0.97 이고 MA20 < MA60
           (716건: 피크 평균 +12.6%·모멘텀 +5.8%, 최악 −33% — 점수제 최악 −57.5%)
  경고  급등 후 장대음봉: 매입 후 최고가가 매입가 +20% 이상이었고 오늘 −7% 이상 하락 (매도할지는 사람이 판단)
근거: scripts/research/exit_rule_compare.py, docs/STOCKEASY_RECONCILIATION_20261027.md (2026-10-29)
"""

from __future__ import annotations

import argparse
import html
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime")
DB_PATH = ROOT / "stock.db"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402  (ROOT를 경로에 넣은 뒤 import — 직접 실행 시 ModuleNotFoundError 방지)


def _conn() -> sqlite3.Connection:
    c = connect_primary_db(timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    c.execute("PRAGMA journal_mode=WAL")
    return c


def _f(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, ""):
            return default
        return float(str(v).replace(",", ""))
    except Exception:
        return default


def _pct(a: float, b: float) -> float | None:
    if not b:
        return None
    return (a - b) / b * 100.0


def _ma(vals: list[float], n: int) -> float | None:
    if len(vals) < n:
        return None
    return sum(vals[-n:]) / n


def _fmt_pct(v: float | None) -> str:
    if v is None:
        return "-"
    return f"{v:+.1f}%"


def _ensure_tables(c: sqlite3.Connection) -> None:
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS portfolio_sell_signal_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_ts TEXT NOT NULL,
            stock_code TEXT NOT NULL,
            stock_name TEXT,
            severity TEXT NOT NULL,
            score INTEGER NOT NULL,
            current_price REAL,
            avg_price REAL,
            return_pct REAL,
            peak_drawdown_pct REAL,
            reasons_json TEXT,
            sent_telegram INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    c.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_portfolio_sell_signal_alerts_ts
        ON portfolio_sell_signal_alerts(scan_ts DESC, stock_code)
        """
    )
    c.commit()


def _price_rows(c: sqlite3.Connection, code: str, limit: int = 270) -> list[sqlite3.Row]:
    rows = c.execute(
        """
        SELECT stock_code, date, close, high, low, volume, trade_amount,
               frn_net_buy_amt, inst_net_buy_amt
        FROM price_history
        WHERE stock_code=? AND close IS NOT NULL AND close>0
        ORDER BY date DESC
        LIMIT ?
        """,
        (code, limit),
    ).fetchall()
    return list(reversed(rows))


def _stock_name(c: sqlite3.Connection, code: str, fallback: str | None = None) -> str:
    name = (fallback or "").strip()
    if name and name != code:
        return name
    for table, col in (
        ("stock_meta", "stock_name"),
        ("stock_universe", "stock_name"),
        ("listed_company_info", "corp_name"),
    ):
        try:
            row = c.execute(f"SELECT {col} FROM {table} WHERE stock_code=? LIMIT 1", (code,)).fetchone()
            if row and row[0]:
                return str(row[0]).strip()
        except Exception:
            continue
    return name or code


def _below_ma60_days(closes: list[float]) -> int:
    """오늘부터 거꾸로 '종가 < MA60×0.97 이고 MA20 < MA60'이 이어진 일수."""
    n = 0
    for k in range(len(closes) - 1, 59, -1):
        m60 = sum(closes[k - 59:k + 1]) / 60
        m20 = sum(closes[k - 19:k + 1]) / 20
        if closes[k] < m60 * 0.97 and m20 < m60:
            n += 1
        else:
            break
    return n


def evaluate_holding(c: sqlite3.Connection, h: sqlite3.Row) -> dict[str, Any] | None:
    code = str(h["stock_code"] or "").strip().zfill(6)
    if not code.isdigit() or len(code) != 6:
        return None
    qty = _f(h["quantity"])
    avg = _f(h["avg_price"])
    if qty <= 0 or avg <= 0:
        return None

    rows = _price_rows(c, code)
    if len(rows) < 20:
        return None

    latest = rows[-1]
    cur = _f(latest["close"])
    low = _f(latest["low"]) or cur
    closes = [_f(r["close"]) for r in rows if _f(r["close"]) > 0]
    ma20 = _ma(closes, 20)
    ma60 = _ma(closes, 60)

    entry_date = str(h["bought_at"] or h["created_at"] or "")[:10]
    entry_rows = [r for r in rows if not entry_date or str(r["date"])[:10] >= entry_date]
    peak_rows = entry_rows if entry_rows else rows[-252:]
    peak = max((_f(r["high"]) or _f(r["close"])) for r in peak_rows)
    ret_pct = _pct(cur, avg)
    peak_dd = _pct(cur, peak)

    sells: list[dict[str, Any]] = []
    warns: list[dict[str, Any]] = []
    if low <= avg * 0.92:
        sells.append({"label": "손절 −8%", "detail": f"저가 {low:,.0f}원 ≤ 매입가×0.92 {avg * 0.92:,.0f}원"})
    days = _below_ma60_days(closes) if ma60 else 0
    if days:
        when = "오늘 첫 이탈" if days == 1 else f"{days}일째"
        sells.append({"label": "60일선 이탈", "detail": f"현재가 {cur:,.0f}원 < MA60 {ma60:,.0f}원×0.97, MA20 {ma20:,.0f}원 < MA60 ({when})"})
    best_gain = _pct(peak, avg)
    day_chg = _pct(cur, closes[-2]) if len(closes) >= 2 else None
    if best_gain is not None and best_gain >= 20 and day_chg is not None and day_chg <= -7:
        warns.append({"label": "급등 후 장대음봉", "detail": f"최고 {peak:,.0f}원(매입가 대비 {_fmt_pct(best_gain)}) 이후 오늘 {_fmt_pct(day_chg)}"})

    return {
        "stock_code": code,
        "stock_name": _stock_name(c, code, h["stock_name"]),
        "quantity": qty,
        "avg_price": avg,
        "current_price": cur,
        "price_date": str(latest["date"])[:10],
        "return_pct": ret_pct,
        "peak_price": peak,
        "peak_drawdown_pct": peak_dd,
        "ma20": ma20,
        "ma60": ma60,
        "severity": "매도" if sells else "경고",
        "should_alert": bool(sells or warns),
        "sells": sells,
        "warns": warns,
    }


def _lines(s: dict[str, Any]) -> str:
    return "\n".join([f"   ⛔ {html.escape(r['label'])}: {html.escape(r['detail'])}" for r in s["sells"]]
                     + [f"   ⚠️ {html.escape(r['label'])}: {html.escape(r['detail'])}" for r in s["warns"]])


def _head(s: dict[str, Any]) -> str:
    return (f"<b>{html.escape(s['stock_name'])}</b>({s['stock_code']}) "
            f"수익률 {_fmt_pct(s['return_pct'])} / 현재가 {s['current_price']:,.0f}원 / 매입가 {s['avg_price']:,.0f}원")


FOOTER = ("매도 = −8% 손절 · 60일선 이탈(종가 &lt; MA60×0.97, MA20 &lt; MA60)\n"
          "경고 = 매입 후 +20% 이상 오른 뒤 −7% 이상 장대음봉 (판단은 직접)\n"
          "※ 15시 가격 기준, 자동매도 아님.")


def _message(s: dict[str, Any]) -> str:
    icon = "🔴" if s["sells"] else "🟠"
    return f"{icon} <b>[보유종목 {s['severity']}]</b> 기준 {s['price_date']}\n{_head(s)}\n{_lines(s)}\n\n{FOOTER}"


def _summary_message(signals: list[dict[str, Any]], scanned: int) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    if not signals:
        return (f"🟢 <b>[보유종목 매도점검]</b> {today} 15시 기준\n"
                f"보유 {scanned}종목 / 매도·경고 0종목\n\n{FOOTER}")
    sells = [s for s in signals if s["sells"]]
    warns = [s for s in signals if not s["sells"]]
    parts = [f"🔴 <b>[보유종목 매도점검]</b> {today} 15시 기준\n보유 {scanned}종목 / 매도 {len(sells)} / 경고 {len(warns)}"]
    if sells:
        parts.append("<b>⛔ 매도</b>\n" + "\n\n".join(f"{i}. {_head(s)}\n{_lines(s)}" for i, s in enumerate(sells, 1)))
    if warns:
        parts.append("<b>⚠️ 경고</b>\n" + "\n\n".join(f"{i}. {_head(s)}\n{_lines(s)}" for i, s in enumerate(warns, 1)))
    parts.append(FOOTER)
    return "\n\n".join(parts)


def _record(c: sqlite3.Connection, s: dict[str, Any], sent: bool) -> None:
    # score 열은 호환용 — 이제 매도 규칙 해당 개수
    c.execute(
        """
        INSERT INTO portfolio_sell_signal_alerts
        (scan_ts, stock_code, stock_name, severity, score, current_price, avg_price,
         return_pct, peak_drawdown_pct, reasons_json, sent_telegram)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            s["stock_code"],
            s["stock_name"],
            s["severity"],
            len(s["sells"]),
            s["current_price"],
            s["avg_price"],
            s["return_pct"],
            s["peak_drawdown_pct"],
            json.dumps({"sells": s["sells"], "warns": s["warns"]}, ensure_ascii=False),
            1 if sent else 0,
        ),
    )
    c.commit()


def scan(send_telegram: bool = False, summary: bool = False) -> dict[str, Any]:
    c = _conn()
    _ensure_tables(c)
    try:
        holdings = c.execute(
            """
            SELECT stock_code, stock_name, quantity, avg_price, created_at, bought_at, broker, owner
            FROM portfolio
            WHERE COALESCE(quantity,0)>0
              AND stock_code IS NOT NULL AND TRIM(stock_code)!=''
            ORDER BY stock_name
            """
        ).fetchall()
        signals = [s for s in (evaluate_holding(c, h) for h in holdings) if s and s["should_alert"]]
        signals.sort(key=lambda s: (len(s["sells"]), -float(s.get("return_pct") or 0)), reverse=True)
        sent_count = 0
        today = datetime.now().strftime("%Y-%m-%d")
        if send_telegram:
            from notifier import send
        if send_telegram and summary:
            sent = send(_summary_message(signals, len(holdings)), key=f"portfolio_sell_summary_{today}")
            sent_count = 1 if sent else 0
            for s in signals:
                _record(c, s, sent)
        else:
            for s in signals:
                sent = False
                if send_telegram:
                    top = (s["sells"] or s["warns"])[0]["label"]
                    sent = send(_message(s), key=f"portfolio_sell_{s['stock_code']}_{top}_{today}")
                    sent_count += 1 if sent else 0
                _record(c, s, sent)
        return {"ok": True, "scanned": len(holdings), "signals": signals, "signal_count": len(signals), "sent_count": sent_count}
    finally:
        c.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send-telegram", action="store_true")
    ap.add_argument("--min-score", type=int, help="(호환용, 무시 — 2026-10-29 점수제 폐지)")
    ap.add_argument("--limit", type=int, help="(호환용, 무시 — 해당 종목은 모두 보고)")
    ap.add_argument("--summary", action="store_true", help="텔레그램을 종목별이 아니라 1개 요약 메시지로 발송")
    args = ap.parse_args()
    result = scan(send_telegram=args.send_telegram, summary=args.summary)
    printable = {
        **result,
        "signals": [
            {
                "stock_code": s["stock_code"],
                "stock_name": s["stock_name"],
                "severity": s["severity"],
                "return_pct": round(s["return_pct"], 2) if s["return_pct"] is not None else None,
                "sells": [f"{r['label']}: {r['detail']}" for r in s["sells"]],
                "warns": [f"{r['label']}: {r['detail']}" for r in s["warns"]],
            }
            for s in result["signals"]
        ],
    }
    print(json.dumps(printable, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
