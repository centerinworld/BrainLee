"""스탁이지 혼합 방식 — 15:20 가격 스냅샷 + 매도 예측 선기록, 장 마감 후 사이트 결과 대조 (2026-10-28, 세션S).

사용자 승인(2026-10-28 "etf 가격 수집해"): CLAUDE.md의 'ETF/ETN 장중 수집 금지' 규칙의 예외 —
스탁이지 연동 ETF(거래내역·보유에 등장한 ETF, 50개 안팎)만, 평일 15:20 무렵 하루 1회, KIS 현재가 조회(초당 1회 제한).
근거: 사이트는 장 마감 무렵 가격으로 매도를 판정하고 종가에 체결한다 → 일봉 종가 판정은 20일선 근소 이탈일에서 하루씩 어긋남
(피크 95.3%·모멘텀 88.0% 한계, docs/STOCKEASY_RECONCILIATION_20261027.md 2026-10-28 21:10 기록).

  snapshot : 15:19 실행. 연동 ETF + 사이트 보유 종목의 현재가(당일 저가 포함) → stockeasy_price_1520 테이블·JSON
             → stockeasy_rules로 보유 포지션별 오늘 매도 예측을 **사이트 갱신(15:25) 전에** 기록(최초 예측 보존, 덮어쓰기 금지)
  compare  : 16:10 실행. 원장 수집(stockeasy_capture_transactions — 하루 1회 표시 파일로 중복 요청 없음) 후
             예측 vs 사이트 매도 대조 → predictions_1520/<날짜>.json에 결과 추가, history.jsonl 한 줄
실주문·운영 규칙과 무관. 쓰기: stockeasy_price_1520(신규 연구 테이블)과 research_outputs만.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import stockeasy_rules as R  # noqa: E402
from db_compat import connect_primary_db  # noqa: E402

REC = ROOT / "research_outputs" / "stockeasy_reconciliation"
OUT = REC / "predictions_1520"
STRATS = {"momentum_v2": "momentum", "peak": "peak"}


class SchemaIncompatibleError(RuntimeError):
    """The preserved StockEasy schema cannot safely drive a snapshot."""


def table_columns(conn, table: str) -> set[str]:
    """Return columns without assuming PostgreSQL-only catalog access.

    The live table is PostgreSQL, while the small unit fixtures use sqlite.  The
    table name is fixed by the caller, so interpolating it here is safe.
    """
    try:
        cur = conn.execute(f"SELECT * FROM {table} LIMIT 0")
        return {str(d[0]) for d in (cur.description or [])}
    except Exception as exc:  # pragma: no cover - defensive live-schema path
        raise SchemaIncompatibleError(f"cannot inspect {table} columns: {exc}") from exc


def _json_etf_code(value) -> str | None:
    """Find an ETF code in the preserved raw response, never from a guessed column."""
    if isinstance(value, dict):
        for key in ("etf_code", "etfCode", "etf", "reference_etf_code"):
            code = value.get(key)
            if code:
                return str(code).zfill(6)
        for child in value.values():
            code = _json_etf_code(child)
            if code:
                return code
    elif isinstance(value, list):
        for child in value:
            code = _json_etf_code(child)
            if code:
                return code
    return None


def load_trade_etf_codes(conn) -> set[str]:
    """Load ETF references from raw_json with an explicit fail-closed schema gate."""
    columns = table_columns(conn, "stockeasy_trade_history")
    if "raw_json" not in columns:
        raise SchemaIncompatibleError(
            "stockeasy_trade_history.raw_json is required; etf_code column is not a supported schema"
        )
    row_id_expr = '"id"' if "id" in columns else None
    try:
        if row_id_expr:
            rows = conn.execute(f'SELECT {row_id_expr}, raw_json FROM stockeasy_trade_history').fetchall()
        else:
            rows = [(idx, raw) for idx, (raw,) in enumerate(
                conn.execute("SELECT raw_json FROM stockeasy_trade_history").fetchall(), start=1
            )]
    except Exception as exc:
        raise SchemaIncompatibleError(f"cannot read stockeasy_trade_history.raw_json: {exc}") from exc
    codes: set[str] = set()
    for row_id, raw in rows:
        if raw is None:
            continue
        try:
            payload = raw if isinstance(raw, (dict, list)) else json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise SchemaIncompatibleError(
                f"stockeasy_trade_history.raw_json contains invalid JSON at row id {row_id}"
            ) from exc
        code = _json_etf_code(payload)
        if code:
            codes.add(code)
    return codes


def restore_etf_refs(rows: list[dict], history: list[dict]) -> list[dict]:
    """2026-12-07부터 사이트 원장에서 빠진 연동 ETF를 되살린다.

    recorded = 같은 거래의 예전 원장에 적힌 값, past_assignment = 같은 종목의 가장 최근 배정(추정),
    unassigned = 근거 없음(판정하지 않음). 추정은 결과에 그대로 표시해 확정과 섞지 않는다.
    """
    by_id, by_stock = {}, {}
    for h in sorted((h for h in history if h.get("etf_code")), key=lambda h: str(h.get("transaction_date") or h.get("buy_date") or "")):
        if h.get("transaction_id") is not None:
            by_id[str(h["transaction_id"])] = h["etf_code"]
        by_stock[h["stock_code"]] = h["etf_code"]
    out = []
    for r in rows:
        code, source = r.get("etf_code"), "site"
        if not code:
            code, source = by_id.get(str(r.get("transaction_id"))), "recorded"
        if not code:
            code = by_stock.get(r["stock_code"])
            source = "past_assignment" if code else "unassigned"
        out.append({**r, "etf_code": code, "ref_source": source})
    return out


def etf_assignment_history(conn) -> list[dict]:
    rows = [r for f in glob.glob(str(REC / "transaction_ledgers" / "*.json")) for r in json.load(open(f)).get("rows", [])]
    for (raw,) in conn.execute("SELECT raw_json FROM stockeasy_trade_history").fetchall():
        if raw:
            rows.append(raw if isinstance(raw, dict) else json.loads(raw))
    return rows


def latest_ledger(strategy: str, side: str) -> list[dict]:
    best = None
    for f in sorted(glob.glob(str(REC / "transaction_ledgers" / "*.json")), key=os.path.getmtime):
        d = json.load(open(f))
        if d["strategy"] == strategy and d["side"] == side and d.get("complete"):
            best = d
    return best["rows"] if best else []


def site_holdings(strategy: str) -> set[str] | None:
    """보존된 최신 사이트 보유 스냅샷(observations)의 종목코드."""
    best = None
    for f in sorted(glob.glob(str(REC / "observations" / "*.json")), key=os.path.getmtime):
        d = json.load(open(f))
        if d.get("strategy") == strategy and (d.get("body") or {}).get("success"):
            best = d
    if not best:
        return None
    return {h["stock_code"] for v in (best["body"].get("holdings") or {}).values() for h in v}


def open_positions(strategy: str, day: str) -> list[dict]:
    """오늘 장 시작 시점에 보유 중이던 사이트 포지션(매수일 < 오늘, 오늘 이전 매도 없음).
    매도 기록 없이 사이트 현재 보유에도 없는 매수(예: 피크 삼천당제약 거래 497)는 원장 공백이라 제외."""
    buys, sells = latest_ledger(strategy, "buy"), latest_ledger(strategy, "sell")
    held = site_holdings(strategy)
    out = []
    for b in buys:
        bd = b["transaction_date"][:10]
        if bd >= day:
            continue
        closed = [s for s in sells if s["stock_code"] == b["stock_code"] and bd < s["transaction_date"][:10] < day]
        if not closed and (held is None or b["stock_code"] in held):
            out.append(b)
    return out


def ensure_table(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS stockeasy_price_1520 (
        trade_date TEXT NOT NULL, stock_code TEXT NOT NULL, kind TEXT, price DOUBLE PRECISION, day_low DOUBLE PRECISION,
        day_high DOUBLE PRECISION, day_open DOUBLE PRECISION, observed_at TEXT, raw_json TEXT,
        PRIMARY KEY (trade_date, stock_code))""")


def snapshot() -> dict:
    from kis_client import kis_client
    from trading_calendar import is_kr_trading_day
    day = datetime.now().date().isoformat()
    if not is_kr_trading_day():
        return {"date": day, "status": "holiday"}
    path = OUT / f"{day}.json"
    if path.exists():
        return {"date": day, "status": "already_predicted"}  # 최초 예측 보존
    positions = {s: open_positions(s, day) for s in STRATS}
    etfs = set()
    conn = connect_primary_db(timeout=60)
    try:
        try:
            etfs |= load_trade_etf_codes(conn)
        except SchemaIncompatibleError as exc:
            failure = {"date": day, "status": "failed_schema", "reason": str(exc),
                       "job_name": "stockeasy-1520-snapshot", "failed_at": datetime.now().isoformat(timespec="seconds")}
            failure_dir = ROOT / "research_outputs" / "stockeasy_1520"
            failure_dir.mkdir(parents=True, exist_ok=True)
            (failure_dir / f"{day}_failed_schema.json").write_text(json.dumps(failure, ensure_ascii=False, indent=1), encoding="utf-8")
            try:
                from collection_health import record_collection_outcome
                record_collection_outcome("stockeasy-1520-snapshot", status="failed_schema", exception=exc,
                                          details={"reason": str(exc), "artifact": str(failure_dir / f"{day}_failed_schema.json")})
            except Exception:
                pass
            return failure
        positions["momentum_v2"] = restore_etf_refs(positions["momentum_v2"], etf_assignment_history(conn))
    finally:
        conn.close()
    for s in STRATS:
        etfs |= {b.get("etf_code") for b in latest_ledger(s, "buy") if b.get("etf_code")}
    stocks = {b["stock_code"] for v in positions.values() for b in v}
    targets = sorted((c, "etf") for c in etfs) + sorted((c, "stock") for c in stocks - etfs)
    prices = {}
    for code, kind in targets:
        q = kis_client.get_current_price(code)
        if q:
            prices[code] = {"kind": kind, "price": q["close"], "low": q["low"], "high": q["high"], "open": q["open"],
                            "observed_at": q["observed_at"]}
    conn = connect_primary_db(timeout=60)
    try:
        ensure_table(conn)
        for code, v in prices.items():
            conn.execute("""INSERT INTO stockeasy_price_1520 VALUES (?,?,?,?,?,?,?,?,?)
                            ON CONFLICT (trade_date, stock_code) DO NOTHING""",
                         (day, code, v["kind"], v["price"], v["low"], v["high"], v["open"], v["observed_at"], json.dumps(v)))
        conn.commit()
        preds = {s: [predict(conn, s, b, day, prices) for b in v] for s, v in positions.items()}
    finally:
        conn.close()
    OUT.mkdir(parents=True, exist_ok=True)
    res = {"date": day, "predicted_at": datetime.now().isoformat(timespec="seconds"), "rule": "stockeasy_rules@15:20",
           "targets": len(targets), "priced": len(prices), "predictions": preds}
    with path.open("x", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return {"date": day, "status": "predicted", "priced": len(prices), "targets": len(targets),
            "sells_predicted": {s: sum(1 for p in v if p["ours"]) for s, v in preds.items()}}


def prior_closes(conn, code: str, day: str, n: int = 19) -> tuple[list[str], list[float], list[tuple[str, float]]]:
    rows = conn.execute("""SELECT date, close FROM price_history WHERE stock_code=? AND close>0 AND date<?
                           ORDER BY date DESC LIMIT 60""", (code, day)).fetchall()
    d = {str(r[0])[:10]: float(r[1]) for r in rows}
    # 연동 ETF는 price_history 일별 수집이 10-28 이후 비어 있다 → 매일 저장한 15:19 가격으로 빈 날만 메운다.
    for r in conn.execute("SELECT trade_date, price FROM stockeasy_price_1520 WHERE stock_code=? AND price>0 AND trade_date<?",
                          (code, day)).fetchall():
        d.setdefault(str(r[0])[:10], float(r[1]))
    ds = sorted(d)
    f = R.load_price_factors(conn, [code], True).get(code, [])
    return ds, R.adjust_prices(ds, [d[k] for k in ds], f), f


def missing_days(dates: list[str], day: str, n: int = 19) -> list[str]:
    """직전 n거래일 중 가격이 없는 날."""
    from trading_calendar import is_kr_trading_day
    have, want, cur = set(dates), [], date.fromisoformat(day)
    while len(want) < n:
        cur -= timedelta(days=1)
        if is_kr_trading_day(cur):
            want.append(cur.isoformat())
    return [d for d in want if d not in have]


def predict(conn, strategy: str, b: dict, day: str, prices: dict) -> dict:
    rule = STRATS[strategy]
    code = b["stock_code"]
    ref = b.get("etf_code") if rule == "momentum" else code
    out = {"code": code, "name": b["stock_name"], "buy_date": b["transaction_date"][:10], "buy_price": b["price"], "ref": ref}
    if rule == "momentum":
        out["ref_source"] = b.get("ref_source", "site" if ref else "unassigned")
        if not ref:
            return {**out, "ours": None, "status": "etf_unassigned"}
    st, rf = prices.get(code), prices.get(ref)
    if not st or not rf:
        return {**out, "ours": None, "status": "price_missing"}
    ds, closes, _ = prior_closes(conn, ref, day)
    if len(closes) < 19:
        return {**out, "ours": None, "status": "history_short"}
    gaps = missing_days(ds, day)
    if len(gaps) > 1 or (gaps and gaps[0] == missing_days([], day, 1)[0]):  # 하루 누락까지만 허용, 전일은 필수
        return {**out, "ours": None, "status": "history_stale", "missing_days": gaps}
    series = closes[-19:] + [rf["price"]]
    ma = R.sma(series, 19)
    # 사이트 매수가는 당시 원가격 — 그 뒤 확정 주식 수 변동이 있으면 같은 계수로 환산
    sds, sadj, sf = prior_closes(conn, code, day)
    factor = 1.0
    for ev, f in sf:
        if out["buy_date"] < ev <= day:
            factor *= f
    why = R.sell_decision(rule, float(b["price"]) * factor, st["low"], rf["price"], ma)
    return {**out, "ours": why, "status": "ok", "ref_1520": rf["price"], "ref_ma20": round(ma, 2), "low_1520": st["low"]}


def compare() -> dict:
    import subprocess
    day = datetime.now().date().isoformat()
    path = OUT / f"{day}.json"
    if not path.exists():
        return {"date": day, "status": "no_prediction"}
    cap = subprocess.run([sys.executable, str(ROOT / "scripts" / "research" / "stockeasy_capture_transactions.py")],
                         cwd=str(ROOT), capture_output=True, text=True, timeout=600)
    res = json.loads(path.read_text())
    summary = {"date": day, "capture": (cap.stdout.strip().splitlines() or [""])[-1][:300]}
    for s, preds in res["predictions"].items():
        sells = {x["stock_code"]: x.get("reason") for x in latest_ledger(s, "sell") if x["transaction_date"][:10] == day}
        tp = fp = fn = miss = 0
        for p in preds:
            site = sells.get(p["code"])
            p["site"] = site
            if p["status"] != "ok":
                miss += 1
                continue
            tp += bool(p["ours"] and site)
            fp += bool(p["ours"] and not site)
            fn += bool(site and not p["ours"])
        extra = [c for c in sells if c not in {p["code"] for p in preds}]
        summary[s] = {"held": len(preds), "tp": tp, "fp": fp, "fn": fn, "missing": miss, "site_sells_unexplained": extra,
                      "exact": fp == 0 and fn == 0 and miss == 0 and not extra}
    res["compared_at"] = datetime.now().isoformat(timespec="seconds")
    res["comparison"] = summary
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    with (OUT / "history.jsonl").open("a", encoding="utf-8") as h:
        h.write(json.dumps(summary, ensure_ascii=False) + "\n")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["snapshot", "compare"])
    a = ap.parse_args()
    print(json.dumps(snapshot() if a.cmd == "snapshot" else compare(), ensure_ascii=False))
