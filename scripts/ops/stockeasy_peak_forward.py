"""스탁이지 피크 Easy 매수 규칙 매일 예측 기록·실제 매수 대조. 연구용 — 주문·운영 규칙과 무관.

평일 20:10·21:40 실행(launchd com.stock-dashboard.stockeasy-peak-forward). 스탁이지에는 접속하지 않는다.
  연동 ETF 종가만 장 마감 뒤 KIS에서 하루 한 번 받는다(이동평균은 과거 종가 + 당일 15:19 가격).
  15:20 규칙은 후보 종목의 그날 15:19 분봉 가격·누적 거래대금을 저녁에 KIS에서 받아 종가 대신 쓴다. 못 받으면 그 규칙만 기록을 미룬다.
  예측: 그날 종가 + 15:19 연동 ETF 가격 + 15:19에 저장한 보유·매도 예측(사이트 갱신 전 기록)만 쓴다. 그날의 사이트 매수·매도는
        읽지 않는다. 계산 시각은 저녁이지만 규칙이 고정돼 있어 결과를 보고 고칠 수 없다. 처음 기록한 예측은 덮어쓰지 않는다.
  대조: 그날 16시 이후 받은 완전한 매수 원장이 생기면 결과를 붙인다(원장 수집이 막힌 날은 다음 원장으로 나중에 대조).
네 규칙을 나란히 센다(RULES). 규칙을 바꾸려면 새 이름을 추가해 처음부터 새로 센다. 근거: docs/STOCKEASY_RECONCILIATION_20261027.md 2026-12-27.
"""
from __future__ import annotations

import importlib.util
import bisect
import json
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import stockeasy_rules as R  # noqa: E402
from db_compat import connect_primary_db  # noqa: E402
from trading_calendar import is_kr_trading_day  # noqa: E402

RULES = {
    "peak-buy-20261227": lambda c: True,
    "peak-buy-20261227-etf60": lambda c: bool(c["etfs_aligned"]),  # + 담긴 ETF의 20일선 ≥ 60일선
    "peak-buy-20261227-etf60-nolimit": lambda c: bool(c["etfs_aligned"]) and not c["limit_up"],  # + 상한가 마감 제외
    "peak-buy-20261227-etf60-nolimit-1520": lambda c: bool(c["etfs_aligned"]) and not c["limit_up"],  # 같은 조건을 15:19 분봉 가격으로
}
AT_1520 = {"peak-buy-20261227-etf60-nolimit-1520"}
START = "2026-12-28"
REC = ROOT / "research_outputs" / "stockeasy_reconciliation"
OUT = REC / "peak_buy_forward"
ETF_CLOSE = OUT / "etf_close_kis.json"  # 연동 ETF KIS 종가. price_history는 2026-10-28에 끊겼고 거기에 쓰지 않는다
SELLS = REC / "predictions_1520"
SEATS, RS12_MIN, AMT_MIN, ETF_RANK, HISTORY = 20, 78, 50, 30, 252
MIN_STOCKS = 2000
COMPOSITION_DAYS = 14  # 이보다 오래된 ETF 구성은 쓰지 않는다


class NotReady(RuntimeError):
    """그날 예측에 필요한 자료가 아직 없거나 온전하지 않다."""


def gap_multiplier(ds: list[str], o: np.ndarray, c: np.ndarray, factors: list[tuple[str, float]]) -> np.ndarray:
    """날짜별 가격 조정 배수. 시가가 계수만큼 실제로 끊긴 날에만 그 이전을 조정한다.

    주식 수 변동 계수에는 소각·일반 유상증자처럼 주가가 끊기지 않는 것도 섞여 있어, 그대로 곱하면 1년 최고가가
    부풀어 신고가를 놓친다(신한지주·OCI홀딩스·SK디스커버리). 30% 안팎 이상의 큰 계수만 표기일 오차 ±5거래일을 허용한다."""
    k, gap = np.ones(len(ds)), np.r_[np.nan, o[1:] / c[:-1]]
    for day, f in factors:
        i, size = bisect.bisect_left(ds, day), abs(np.log(f))
        w = 5 if size >= 0.26 else 0
        near = range(max(1, i - w), min(len(ds), i + w + 1))
        if size < 0.005 or not near:
            continue
        j = min(near, key=lambda j: abs(np.log(gap[j] / f)))
        if abs(np.log(gap[j] / f)) < 0.35 * size:
            k[:j] *= f
    return k


def upper_limit(prev: float) -> float:
    """전일 종가의 상한가(+30%, 호가단위 아래로 맞춤)."""
    def floor(x: float, price: float) -> float:
        tick = next((t for top, t in ((2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500)) if price < top), 1000)
        return (x + 1e-6) // tick * tick
    top = prev + floor(prev * 0.3, prev)
    return floor(top, top)


def features(b: np.ndarray) -> dict:
    """수정주가 일봉[시, 고, 저, 종, 거래량] → 마지막 날 특징."""
    o, h, c, v = b[:, 0], b[:, 1], b[:, 3], b[:, 4]
    ret = lambda n: c[-1] / c[-1 - n] - 1 if len(c) > n else np.nan
    return {"n": len(c) - 1, "bull": c[-1] > o[-1], "limit_up": bool(c[-1] >= upper_limit(c[-2])), "r20": ret(20),
            "close_high": c[-1] / c[-HISTORY - 1:-1].max() - 1, "intraday_high": c[-1] / h[-HISTORY - 1:-1].max() - 1,
            "amount": c[-1] * v[-1] / 1e8, "rs_raw": 2 * ret(63) + ret(126) + ret(189) + ret(250)}


def price_ok(f: dict) -> bool:
    return bool(f["n"] >= HISTORY and f["close_high"] >= 0 and f["intraday_high"] >= 0 and f["bull"]
                and f["RS12"] >= RS12_MIN and f["amount"] >= AMT_MIN)


def rs_rank(raw: np.ndarray, x: float) -> float:
    return (np.searchsorted(raw, x) + np.searchsorted(raw, x, "right") + 1) / 2 / len(raw) * 99 if x == x else np.nan


def near_ok(f: dict) -> bool:
    """종가로는 아깝게 탈락해도 15:20에는 통과했을 수 있는 종목(분봉을 받을 대상)."""
    return bool(f["n"] >= HISTORY and f["close_high"] >= -.05 and f["intraday_high"] >= -.05 and f["RS12"] >= RS12_MIN - 2 and f["amount"] >= AMT_MIN * .8)


def at_1520(b: np.ndarray, price: float, amount: float, raw: np.ndarray) -> dict:
    """마지막 날 종가를 15:19 가격으로, 거래대금을 그때까지의 누적(억원)으로 바꾼 특징."""
    b = b.copy()
    b[-1, 3] = price
    f = features(b)
    return {**f, "amount": amount, "RS12": rs_rank(raw, f["rs_raw"])}


def etf_trend(closes: list[float], now: float) -> tuple[float, float | None]:
    """(오늘 가격/20일선−1, 20일선/60일선−1). 60일 이력이 모자라면 뒤 값은 None."""
    ma = lambda n: (sum(closes[-(n - 1):]) + now) / n
    return now / ma(20) - 1, ma(20) / ma(60) - 1 if len(closes) >= 59 else None


def etf_ok(code: str, ranks: dict, gap: dict) -> list[str]:
    """비중 30위 안에 이 종목을 담고 20일선 위에 있는 연동 ETF."""
    return sorted(e for e, r in ranks.items() if r.get(code, 999) <= ETF_RANK and gap.get(e, -1) >= 0)


def pick(cands: list[dict], pos: list[dict]) -> tuple[int, list[dict]]:
    held = {p["code"] for p in pos}
    seats = max(0, SEATS - sum(not p["ours"] for p in pos))
    return seats, sorted((c for c in cands if c["code"] not in held), key=lambda c: (-c["r20"], c["code"]))[:seats]


def positions(day: str) -> list[dict]:
    f = SELLS / f"{day}.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    if not d or d["predicted_at"][:16] >= f"{day}T15:30":
        raise NotReady("사이트 갱신 전(15:19) 보유 기록 없음")
    return [{"code": p["code"], "ours": p["ours"]} for p in d["predictions"]["peak"]]


def _snapshot_script():
    spec = importlib.util.spec_from_file_location("stockeasy_1520_snapshot", ROOT / "scripts/ops/stockeasy_1520_snapshot.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _kis_daily(code: str, start: str, end: str) -> list:
    import collect_kis_ohlcv as kis
    return kis.fetch_ohlcv(code, start, end, kis.get_token())


def _kis_1519(code: str, day: str) -> tuple[float, float] | None:
    """그날 15:19까지 마지막 분봉의 (가격, 누적 거래대금 억원)."""
    import collect_kis_ohlcv as kis
    import requests
    d = day.replace("-", "")
    for wait in (0.1, 0.5, 1.5):
        time.sleep(wait)
        try:
            r = requests.get(f"{kis.KIS_URL}/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice", timeout=15,
                             headers={"authorization": f"Bearer {kis.get_token()}", "appkey": kis.KIS_APP_KEY, "appsecret": kis.KIS_APP_SECRET,
                                      "tr_id": "FHKST03010230", "custtype": "P"},
                             params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": d, "FID_INPUT_HOUR_1": "151900",
                                     "FID_PW_DATA_INCU_YN": "N", "FID_FAKE_TICK_INCU_YN": ""}).json()
            rows = [x for x in r.get("output2") or [] if x["stck_bsop_date"] == d and x["stck_cntg_hour"] <= "151900"]
            if r.get("rt_cd") == "0" and rows:
                x = max(rows, key=lambda x: x["stck_cntg_hour"])
                return float(x["stck_prpr"]), float(x["acml_tr_pbmn"]) / 1e8
        except Exception as exc:
            print(f"[피크 예측] {code} 분봉 수신 실패: {type(exc).__name__}", file=sys.stderr)
    return None


def refresh_closes(etfs: list[str], day: str, fetch=_kis_daily) -> dict:
    """연동 ETF 종가를 day까지 채워 저장한다. 못 받은 날은 15:19 가격이 대신 쓰인다."""
    close = json.loads(ETF_CLOSE.read_text())["close"] if ETF_CLOSE.exists() else {}
    before = json.dumps(close)
    for e in etfs:
        last = max(close.get(e, {}), default=(date.fromisoformat(day) - timedelta(days=150)).isoformat())
        if last >= day:
            continue
        try:
            rows = fetch(e, (date.fromisoformat(last) + timedelta(days=1)).strftime("%Y%m%d"), day.replace("-", ""))
        except Exception as exc:
            print(f"[피크 예측] {e} ETF 종가 수신 실패: {type(exc).__name__}", file=sys.stderr)
            continue
        for r in rows or []:
            d = str(r[0]).replace("-", "")
            if float(r[4] or 0) > 0:
                close.setdefault(e, {})[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = float(r[4])
    if json.dumps(close) == before:
        return close
    tmp = ETF_CLOSE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"close": close}), encoding="utf-8")
    tmp.replace(ETF_CLOSE)
    return close


def compositions(db, etfs: list[str], day: str) -> dict:
    """ETF마다 그날 이전 마지막 구성의 비중순위. 일부 ETF만 저장된 날(2026-12-18 46개)이 있어 날짜를 ETF별로 고른다."""
    old, ranks = (date.fromisoformat(day) - timedelta(days=COMPOSITION_DAYS)).strftime("%Y%m%d"), {}
    for e in etfs:
        q = db.execute("""SELECT component_code FROM etf_pdf_full_component WHERE etf_ticker=? AND length(component_code)=6
                          AND base_date=(SELECT max(base_date) FROM etf_pdf_full_component WHERE etf_ticker=? AND base_date<? AND base_date>=?)
                          ORDER BY COALESCE(weight,0) DESC, COALESCE(valuation_amount,0) DESC""", (e, e, day.replace("-", ""), old)).fetchall()
        if q:
            ranks[e] = {c: i + 1 for i, (c,) in enumerate(q)}
    return ranks


def etf_state(conn, day: str) -> tuple[dict, dict, dict, list[str]]:
    """(ETF→{종목: 비중순위}, ETF→20일선 대비, ETF→20일선/60일선, 값이 없는 ETF). 그날 이전 피크 거래에 나온 ETF만 쓴다."""
    S = _snapshot_script()
    rows = S.latest_ledger("peak", "buy") + S.latest_ledger("peak", "sell")
    for (raw,) in conn.execute("SELECT raw_json FROM stockeasy_trade_history WHERE strategy='peak'").fetchall():
        rows.append(raw if isinstance(raw, dict) else json.loads(raw or "{}"))
    etfs = sorted({r["etf_code"] for r in rows if r.get("etf_code") and str(r.get("transaction_date"))[:10] < day})
    now = {c: float(p) for c, p in conn.execute("SELECT stock_code, price FROM stockeasy_price_1520 WHERE trade_date=? AND price>0", (day,)).fetchall()}
    kis, prev = refresh_closes(etfs, day), S.missing_days([], day, 1)[0]
    gap, align = {}, {}
    for e in etfs:
        ds, closes, _ = S.prior_closes(conn, e, day)
        have = {**dict(zip(ds, closes)), **{d: c for d, c in kis.get(e, {}).items() if d < day}}
        lost = S.missing_days(list(have), day)
        if e in now and len(have) >= 19 and len(lost) <= 1 and prev not in lost:
            gap[e], up = etf_trend([have[d] for d in sorted(have)], now[e])
            if up is not None and len(S.missing_days(list(have), day, 59)) <= 1:
                align[e] = up
    db = sqlite3.connect(f"file:{ROOT / 'ETF_check' / 'etf_check.db'}?mode=ro", uri=True)
    try:
        ranks = compositions(db, etfs, day)
    finally:
        db.close()
    missing = [e for e in etfs if e not in align or e not in ranks]
    if not etfs or len(missing) > len(etfs) * .1:
        raise NotReady(f"연동 ETF 자료 부족 {len(missing)}/{len(etfs)}")
    return ranks, gap, align, missing


def candidates(conn, day: str, quote=_kis_1519) -> tuple[list[dict], list[dict] | None, dict]:
    """(종가 기준 후보, 15:19 가격 기준 후보 — 분봉을 하나라도 못 받으면 None, 입력 정보)."""
    names = {c: (n, t) for c, n, t in conn.execute("SELECT stock_code, stock_name, stock_type FROM stock_universe").fetchall()}
    first = (date.fromisoformat(day) - timedelta(days=450)).isoformat()
    bars: dict[str, dict] = {}
    for c, d, *x in conn.execute("""SELECT stock_code, date, open, high, low, close, volume FROM price_history
                                    WHERE date>=? AND date<=? AND close>0 AND length(stock_code)=6 AND right(stock_code,1)='0'""", (first, day)).fetchall():
        if c in names:
            bars.setdefault(c, {})[str(d)[:10]] = [float(v or 0) for v in x]
    bars = {c: b for c, b in bars.items() if day in b and len(b) >= 30}
    if len(bars) < MIN_STOCKS:
        raise NotReady(f"그날 종가 있는 종목 {len(bars)}개")
    factors, feats, arr = R.load_price_factors(conn, sorted(bars)), {}, {}
    for c, b in bars.items():
        ds = sorted(b)
        a = np.array([b[d] for d in ds])
        for i in (0, 1, 2):
            a[:, i] = np.where(a[:, i] > 0, a[:, i], a[:, 3])
        if factors.get(c):
            k = gap_multiplier(ds, a[:, 0], a[:, 3], factors[c])
            a[:, :4] *= k[:, None]
            a[:, 4] /= k
        feats[c], arr[c] = features(a), a
    raw = np.sort([f["rs_raw"] for f in feats.values() if f["rs_raw"] == f["rs_raw"]])
    ranks, gap, align, missing = etf_state(conn, day)
    def row(c: str, f: dict, etfs: list[str]) -> dict:
        return {"code": c, "name": names[c][0], "etfs": etfs, "etf_ranks": {e: ranks[e][c] for e in etfs},
                "etfs_aligned": [e for e in etfs if align.get(e, -1) >= 0], "limit_up": f["limit_up"],
                **{k: round(float(f[k]), 4) for k in ("r20", "RS12", "amount", "close_high", "intraday_high")}}

    out, late, failed, asked = [], [], [], 0
    for c, f in feats.items():
        f["RS12"] = rs_rank(raw, f["rs_raw"])
        if names[c][1] not in (None, "보통주") or not near_ok(f):
            continue
        etfs = etf_ok(c, ranks, gap)
        if not etfs:
            continue
        if price_ok(f):
            out.append(row(c, f, etfs))
        q, asked = quote(c, day), asked + 1
        if q is None:
            failed.append(c)
            continue
        g = at_1520(arr[c], *q, raw)
        if price_ok(g):
            late.append({**row(c, g, etfs), "price_1519": q[0]})
    order = lambda c: (-c["r20"], c["code"])
    return sorted(out, key=order), None if failed else sorted(late, key=order), {
        "stocks": len(feats), "etfs": len(ranks), "etf_missing": missing, "quoted_1519": asked, "quote_failed": failed}


def predict(day: str) -> dict:
    todo = {r: OUT / r / f"{day}.json" for r in RULES if not (OUT / r / f"{day}.json").exists()}
    if not todo:
        return {"date": day, "status": "already_predicted"}
    try:
        pos = positions(day)
        conn = connect_primary_db(readonly=True)
        try:
            cands, late, inputs = candidates(conn, day)
        finally:
            conn.close()
    except NotReady as exc:
        return {"date": day, "status": "not_ready", "reason": str(exc)}
    made, waiting = {}, []
    for rule, path in todo.items():
        pool = late if rule in AT_1520 else cands
        if pool is None:
            waiting.append(rule)
            continue
        mine = [c for c in pool if RULES[rule](c)]
        seats, picks = pick(mine, pos)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:
            json.dump({"date": day, "rule": rule, "predicted_at": datetime.now().isoformat(timespec="seconds"), "inputs": inputs,
                       "positions": pos, "seats": seats, "picks": picks, "candidates": mine}, f, ensure_ascii=False, indent=1)
        made[rule] = [c["name"] for c in picks]
    return {"date": day, "status": "predicted" if made else "not_ready", "picks": made, "waiting": waiting}


def latest_buys() -> dict:
    best = {"rows": [], "at": ""}
    for f in (REC / "transaction_ledgers").glob("*.json"):
        d = json.loads(f.read_text())
        if d["strategy"] == "peak" and d["side"] == "buy" and d.get("complete"):
            at = datetime.fromisoformat(d["observed_at"]).astimezone().replace(tzinfo=None).isoformat()
            if at > best["at"]:
                best = {"rows": d["rows"], "at": at}
    return best


def compare_pending(ledger: dict, out: Path) -> list[dict]:
    done = []
    for path in sorted(out.glob("20*.json")):
        d = json.loads(path.read_text())
        if "comparison" in d or ledger["at"] < f"{d['date']}T16:00":
            continue
        site = {r["stock_code"]: r["stock_name"] for r in ledger["rows"] if r["transaction_date"][:10] == d["date"]}
        ours, cands = {c["code"] for c in d["picks"]}, {c["code"] for c in d["candidates"]}
        miss = sorted(set(site) - ours)
        # 원장 수집이 막힌 다음 날은 15:19 보유 기록이 낡아 이미 산 종목을 또 고를 수 있다(2026-12-18 안랩).
        since = (date.fromisoformat(d["date"]) - timedelta(days=10)).isoformat()
        recent = {r["stock_code"] for r in ledger["rows"] if since <= r["transaction_date"][:10] < d["date"]}
        d["comparison"] = {"date": d["date"], "ledger_at": ledger["at"], "site_buys": site, "hit": sorted(ours & set(site)),
                           "extra": sorted(ours - set(site)), "extra_bought_recently": sorted((ours - set(site)) & recent),
                           "missed": miss, "missed_but_candidate": [c for c in miss if c in cands], "exact": ours == set(site)}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        done.append(d["comparison"])
    return done


def summary(today: str, out: Path) -> dict:
    files = {p.stem: json.loads(p.read_text()) for p in out.glob("20*.json")}
    comps = [d["comparison"] for d in files.values() if "comparison" in d]
    n, end = date.fromisoformat(START), date.fromisoformat(today)
    days = [(n + timedelta(days=i)).isoformat() for i in range((end - n).days + 1)]
    return {"rule": out.name, "through": today, "days": len(comps), "exact_days": sum(c["exact"] for c in comps),
            **{k: sum(len(c[k]) for c in comps) for k in ("hit", "extra", "extra_bought_recently", "missed")},
            "not_compared": sorted(k for k, d in files.items() if "comparison" not in d),
            "missing_days": [d for d in days if d not in files and is_kr_trading_day(date.fromisoformat(d))]}


def main() -> dict:
    today = datetime.now().date().isoformat()
    res = predict(today) if today >= START and is_kr_trading_day() else {"date": today, "status": "holiday"}
    ledger, res["rules"] = latest_buys(), {}
    for rule in RULES:
        out = OUT / rule
        out.mkdir(parents=True, exist_ok=True)
        done, s = compare_pending(ledger, out), summary(today, out)
        (out / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        res["rules"][rule] = {"compared": [c["date"] for c in done], "summary": s}
    return res


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False))
