#!/usr/bin/env python3
"""스탁이지 3전략(peak·momentum·value) 가상매매 일치도 매일 측정 — 읽기 전용(2026-10-07, docs/Stock_Strategy.md S29·§11).

측정:
  site        : 스탁이지 앱 API 현재 보유 종목(stockeasy_analyzer.fetch_strategy_api)
  ours        : peak_holding 활성 보유(같은 전략 키)
  match       : 둘 다 보유 / 사이트에만(미편입) / 우리만(미청산)
  entry_gap   : 둘 다 보유한 종목의 실행 매수가 차이(우리 ÷ 스탁이지 − 1, %)
  source_parity_pct: source_price ÷ site buy_price가 ±0.5% 이내인 측정 가능한 보유 비율
  match_100   : 보유 집합이 100% 일치하고, 측정 가능한 source_price가 모두 ±0.5% 이내
  blocks_1d   : 최근 1일 virtual_guard_log 차단·shadow 기록(전략·가드별)
  dup_sells   : 같은 전략·종목·날짜 매도 2건 이상의 초과 행 수(실현 손익 왜곡)
결과: research_outputs/stockeasy_mirror/<날짜>.json + history.jsonl(한 줄 요약 누적)
2026-10-07(REVIEW_PLAN §23-3): 운영 계좌(peak·momentum·value)와 미러 계좌(<전략>_mirror)를 두 줄로 측정.
  미러는 source_gap_pct(우리 source_price ÷ 스탁이지 매수가 − 1)가 0이어야 하고 일치율 100%가 목표.
"""
import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from stockeasy_analyzer import fetch_strategy_api  # noqa: E402

OUT = ROOT / "research_outputs" / "stockeasy_mirror"
STRATS = ("peak", "momentum", "value", "momentum_v2")
MIRROR_ONLY = {"momentum_v2"}  # 운영 계좌 없이 미러만 있는 전략
RETIRED_MIRRORS = {"momentum"}  # 2026-12-26 종료(사용자 결정) — 운영 계좌만 측정
SOURCE_PARITY_TOLERANCE_PCT = 0.5


def table_columns(conn, table: str) -> set[str]:
    cur = conn.execute(f"SELECT * FROM {table} LIMIT 0")
    return {str(d[0]) for d in (cur.description or [])}


def resolve_trade_time_column(columns: set[str]) -> str | None:
    """Pick the persisted event timestamp, preferring tx_at over legacy created_at."""
    for name in ("tx_at", "created_at", "occurred_at", "trade_at", "executed_at"):
        if name in columns:
            return name
    return None


def trade_time_expression(columns: set[str]) -> tuple[str | None, int]:
    """Return the per-row event-day expression and the legacy fallback count."""
    if "tx_at" not in columns and "created_at" not in columns:
        col = resolve_trade_time_column(columns)
        return (f'DATE("{col}")' if col else None), 0
    if "tx_at" in columns and "created_at" in columns:
        return 'DATE(COALESCE("tx_at", "created_at"))', -1
    col = "tx_at" if "tx_at" in columns else "created_at"
    return f'DATE("{col}")', 0


def duplicate_sell_measurement(conn) -> tuple[dict[str, dict[str, int]] | None, str, str | None]:
    """Measure repeated sells by holding, with a legacy fallback for NULL IDs.

    A populated ``holding_id`` is an entry identity.  The current execution
    invariant is one full sale per holding; when quantity columns exist, the
    check is quantity-aware and counts a holding only when sold quantity
    exceeds its holding quantity.  Without quantity, more than one sell for a
    holding is the conservative duplicate rule, even across different days.
    Old rows without that identity are compared against the distinct holdings
    whose ``sold_at`` falls on the sell day; two legitimate holdings in the
    same stock/day therefore do not look like a duplicate.
    """
    columns = table_columns(conn, "peak_trade")
    time_col = resolve_trade_time_column(columns)
    if not time_col:
        return None, "not_measurable", None
    key_col = "stock_name" if "stock_name" in columns else "stock_code" if "stock_code" in columns else None
    if not key_col:
        return None, "not_measurable", time_col
    time_expr, _ = trade_time_expression(columns)
    assert time_expr is not None
    by_holding: dict[str, int] = {}
    holding_quantity_mode = "count_fallback"
    if "holding_id" in columns:
        try:
            holding_columns = table_columns(conn, "peak_holding")
        except Exception:
            holding_columns = set()
        if "quantity" in columns and "quantity" in holding_columns and "id" in holding_columns:
            holding_quantity_mode = "quantity_aware"
            joined_time_expr = time_expr.replace('"tx_at"', 't."tx_at"').replace('"created_at"', 't."created_at"')
            rows = conn.execute(
                f'''SELECT t.strategy, t.holding_id,
                           CASE WHEN t.tx_type='sell_cancel' THEN -t.quantity ELSE t.quantity END, h.quantity
                    FROM peak_trade t JOIN peak_holding h ON h.id=t.holding_id
                    WHERE t.tx_type IN ('sell','sell_cancel') AND {joined_time_expr} IS NOT NULL AND t.holding_id IS NOT NULL
                    '''
            ).fetchall()
            sums: dict[tuple[str, object], tuple[float, float | None]] = {}
            for strategy, holding_id, sell_quantity, holding_quantity in rows:
                key = (strategy, holding_id)
                previous, _ = sums.get(key, (0.0, holding_quantity))
                sums[key] = (previous + float(sell_quantity or 0), holding_quantity)
            for (strategy, _holding_id), (sold_quantity, holding_quantity) in sums.items():
                if holding_quantity is not None and sold_quantity > float(holding_quantity):
                    by_holding[strategy] = by_holding.get(strategy, 0) + 1
        else:
            rows = conn.execute(
                f'''SELECT strategy, COUNT(*) - 1 FROM peak_trade
                    WHERE tx_type='sell' AND {time_expr} IS NOT NULL AND holding_id IS NOT NULL
                    GROUP BY strategy, holding_id HAVING COUNT(*) > 1'''
            ).fetchall()
            for strategy, _duplicate_count in rows:
                by_holding[strategy] = by_holding.get(strategy, 0) + 1

    legacy: dict[str, int] = {}
    try:
        holding_columns = table_columns(conn, "peak_holding")
    except Exception:
        holding_columns = set()
    if "sold_at" in holding_columns and time_expr:
        holding_time_expr = 'DATE(COALESCE("sold_at", "created_at"))' if "created_at" in holding_columns else 'DATE("sold_at")'
        holding_id_filter = " AND holding_id IS NULL" if "holding_id" in columns else ""
        sell_rows = conn.execute(
            f'''SELECT strategy, CAST("{key_col}" AS TEXT), {time_expr}, COUNT(*)
                FROM peak_trade
                WHERE tx_type='sell' AND {time_expr} IS NOT NULL {holding_id_filter}
                GROUP BY strategy, "{key_col}", {time_expr}
                HAVING COUNT(*) > 1'''
        ).fetchall()
        distinct_holdings = "COUNT(DISTINCT id)" if "id" in holding_columns else "COUNT(*)"
        for strategy, stock_key, trade_day, sell_count in sell_rows:
            held = conn.execute(
                f'''SELECT {distinct_holdings} FROM peak_holding
                    WHERE strategy=? AND CAST("{key_col}" AS TEXT)=?
                      AND {holding_time_expr}=?''',
                (strategy, stock_key, trade_day),
            ).fetchone()[0]
            # Exact 2026-10-08 legacy rule: one baseline row remains even
            # when no matching sold holding can be identified.
            excess = max(int(sell_count) - max(int(held or 0), 1), 0)
            if excess:
                legacy[strategy] = legacy.get(strategy, 0) + excess

    total = {}
    for strategy in set(by_holding) | set(legacy):
        total[strategy] = by_holding.get(strategy, 0) + legacy.get(strategy, 0)
    return {
        "dup_by_holding_id": by_holding,
        "dup_legacy_no_holding_id": legacy,
        "total": total,
        "holding_quantity_mode": holding_quantity_mode,
    }, "measured", time_col


def source_price_diagnosis(ours: dict, site_price: float | None) -> dict:
    """Classify an internal mirror execution/reference gap without calling it site drift."""
    source_price = ours[2]
    buy_price = ours[1]
    if source_price is None or ours[1] is None or site_price is None:
        return {"cause_class": "not_measurable"}
    if float(source_price) != float(buy_price):
        return {
            "cause_class": "mirror_execution_price_vs_site_reference",
            "source_price": float(source_price),
            "mirror_buy_price": float(buy_price),
            "site_buy_price": float(site_price),
        }
    return {"cause_class": "no_internal_price_gap", "source_price": float(source_price)}


def main():
    conn = connect_primary_db(readonly=True)
    since = (datetime.now() - timedelta(days=1)).isoformat(sep=" ", timespec="seconds")
    res = {"at": datetime.now().isoformat(timespec="seconds"), "strategies": {}}
    try:
        src_col = "source_price" if "source_price" in table_columns(conn, "peak_holding") else "NULL"
    except Exception:
        conn.rollback()
        src_col = "NULL"
    dup_sells, dup_status, dup_time_col = duplicate_sell_measurement(conn)
    trade_columns = table_columns(conn, "peak_trade")
    fallback_count = 0
    if "tx_at" in trade_columns and "created_at" in trade_columns:
        fallback_count = int(conn.execute(
            "SELECT COUNT(*) FROM peak_trade WHERE tx_at IS NULL AND created_at IS NOT NULL"
        ).fetchone()[0])
    for base in STRATS:
        try:
            d = fetch_strategy_api(base)
        except Exception:
            d = None
        for s in ((base + "_mirror",) if base in MIRROR_ONLY else (base,) if base in RETIRED_MIRRORS else (base, base + "_mirror")):
            ours = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
                f"SELECT stock_code, stock_name, buy_price, {src_col} FROM peak_holding WHERE strategy=? AND is_active=1", (s,)).fetchall()}
            if d is None:
                res["strategies"][s] = {
                    "site_ok": False, "measurement_status": "not_measurable",
                    "ours": len(ours), "site": None, "source_gap_pct": None,
                    "match_pct_holdings": None, "source_parity_pct": None, "match_100": False,
                    "mismatch": [], "reason": "site_query_failed",
                }
                continue
            def valid_price(value):
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    return None
                return value if math.isfinite(value) and value > 0 else None

            site = {(h.get("stock_code") or ""): (h.get("name"), valid_price(h.get("buy_price"))) for h in d.get("holdings") or []}
            both = sorted(set(site) & set(ours))
            not_measurable = [c for c in both if site[c][1] is None or ours[c][1] is None or ours[c][2] is None]
            gaps = [round((float(ours[c][1]) / site[c][1] - 1) * 100, 2) for c in both if site[c][1] is not None and valid_price(ours[c][1]) is not None]
            src_gaps = [round((float(ours[c][2]) / site[c][1] - 1) * 100, 2) for c in both if site[c][1] is not None and valid_price(ours[c][2]) is not None]
            measurable_source_gaps = [
                (float(ours[c][2]) / site[c][1] - 1) * 100
                for c in both if site[c][1] is not None and valid_price(ours[c][2]) is not None
            ]
            source_parity_pct = (
                round(sum(abs(gap) <= SOURCE_PARITY_TOLERANCE_PCT for gap in measurable_source_gaps)
                      / len(measurable_source_gaps) * 100, 1)
                if measurable_source_gaps else None
            )
            holdings_union = set(site) | set(ours)
            match_pct_holdings = round(len(both) / len(holdings_union) * 100, 1) if holdings_union else 100.0
            # Missing source_price is not a zero-gap success: it makes the
            # source-parity leg unmeasurable and therefore cannot certify 100%.
            match_100 = bool(
                match_pct_holdings == 100.0
                and (not both or (
                    not not_measurable
                    and measurable_source_gaps
                    and all(abs(gap) <= SOURCE_PARITY_TOLERANCE_PCT for gap in measurable_source_gaps)
                ))
            )
            blocks = [tuple(r) for r in conn.execute(
                "SELECT guard, decision, COUNT(*) FROM virtual_guard_log WHERE strategy=? AND logged_at>=? GROUP BY 1,2", (s, since)).fetchall()]
            price_diagnosis = []
            for c in both:
                diagnosis = source_price_diagnosis(ours[c], site[c][1])
                if diagnosis.get("cause_class") != "no_internal_price_gap":
                    price_diagnosis.append({"stock_code": c, **diagnosis})
            mismatch = (
                [{"kind": "site_only", "stock_code": c, "name": site[c][0]} for c in sorted(set(site) - set(ours))]
                + [{"kind": "ours_only", "stock_code": c, "name": ours[c][0]} for c in sorted(set(ours) - set(site))]
                + [
                     {"kind": "entry_price_gap", "stock_code": c, "site_buy_price": site[c][1],
                     "mirror_buy_price": ours[c][1], "gap_pct": round((float(ours[c][1]) / site[c][1] - 1) * 100, 2)}
                    for c in both if site[c][1] is not None and valid_price(ours[c][1]) is not None and float(ours[c][1]) != float(site[c][1])
                ]
            )
            res["strategies"][s] = {
                "site_ok": True, "measurement_status": "measured", "site": len(site), "ours": len(ours), "both": len(both),
                "site_only": [f"{c} {site[c][0]}" for c in sorted(set(site) - set(ours))],
                "ours_only": [f"{c} {ours[c][0]}" for c in sorted(set(ours) - set(site))],
                "match_pct": match_pct_holdings,
                "match_pct_holdings": match_pct_holdings,
                "source_parity_pct": source_parity_pct,
                "match_100": match_100,
                "entry_gap_pct": gaps,
                "execution_gap_pct": gaps,
                "source_gap_pct": src_gaps,
                "mismatch": mismatch,
                "price_diagnosis": price_diagnosis,
                "not_measurable_holdings": not_measurable,
                "blocks_1d": [list(b) for b in blocks],
            }
    res["dup_sells"] = (dup_sells or {}).get("total", {}) if dup_sells is not None else {}
    res["dup_sells_detail"] = {k: (dup_sells or {}).get(k, {}) for k in ("dup_by_holding_id", "dup_legacy_no_holding_id")} if dup_sells is not None else {}
    res["dup_sells_duplicate_mode"] = (dup_sells or {}).get("holding_quantity_mode") if dup_sells is not None else None
    res["dup_sells_time_fallback_rows"] = fallback_count
    res["dup_sells_status"] = dup_status
    res["dup_sells_time_column"] = dup_time_col
    # 2026-10-08(REVIEW_PLAN §34-4 ③): 매도된 보유 재활성화 거부(already_sold_same_entry) 일 집계 — 반복 매도 재발 감시
    try:
        _log = ROOT / "logs" / "peak_monitor.launchd.log"
        _today = datetime.now().strftime("%Y-%m-%d")
        res["already_sold_rejects_today"] = sum(
            1 for _l in _log.read_text(encoding="utf-8", errors="ignore").splitlines()
            if _l.startswith(_today) and "already_sold_same_entry" in _l and "오늘은 재시도 안 함" in _l) if _log.exists() else None
    except Exception:
        res["already_sold_rejects_today"] = None
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{datetime.now():%Y-%m-%d}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    line = {"at": res["at"], **{s: {k: v.get(k) for k in ("site", "ours", "both", "match_pct")} for s, v in res["strategies"].items()},
            "dup_sells": res["dup_sells"], "dup_sells_detail": res["dup_sells_detail"],
            "dup_sells_duplicate_mode": res.get("dup_sells_duplicate_mode"),
            "dup_sells_time_fallback_rows": fallback_count,
            "dup_sells_status": res["dup_sells_status"],
            "already_sold_rejects_today": res.get("already_sold_rejects_today")}
    with open(OUT / "history.jsonl", "a") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(json.dumps(line, ensure_ascii=False))


if __name__ == "__main__":
    main()
