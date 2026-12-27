"""
전략 센터 연구 데이터셋 생성기

목표:
1. 월별 feature snapshot 생성
2. 6개월/12개월 2배·3배 라벨 생성
3. 휴리스틱 점수와 간단한 ML 확률 점수 생성
4. 비교 리포트 JSON 저장
"""
from __future__ import annotations

import json
import math
import re
import sys
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

import warnings

import numpy as np
import pandas as pd
from sqlalchemy import text

# numpy 2.x + macOS Accelerate emits spurious FP warnings from matmul even on clean finite data (verified) - not a fit problem.
warnings.filterwarnings("ignore", message=".*encountered in matmul", category=RuntimeWarning)


OUTPUT_JSON = "/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/strategy_research_summary.json"
SNAPSHOT_TABLE = "strategy_feature_snapshot"
# 2026-09-24: with adjust_jumps the return/distance features AND the forward-return labels are computed on a close series whose
# audited CORPORATE-ACTION days (only the four corporate_action_* audit classes - NOT unresolved/inactive/quarantined jumps, which are
# real market moves or bad rows and must keep their return) carry a 0 return (raw closes jump at splits, capital reductions and the like, which
# fabricated e.g. reverse-split "10x" labels and split-day -50% returns). close_price itself stays the raw as-traded close.

FEATURE_COLUMNS = [
    "market_cap_log",
    "pbr",
    "per",
    "ret_20d",
    "ret_60d",
    "ret_120d",
    "dist_high_252",
    "dist_low_252",
    "vol_ratio_20d",
    "supply_20d_억",
]


@dataclass
class LogisticModel:
    weights: np.ndarray
    mean: np.ndarray
    std: np.ndarray
    lo: np.ndarray | None = None   # 1/99 percentile clip bounds of the TRAINING features (raw per/supply/return outliers diverged the fit)
    hi: np.ndarray | None = None

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        if frame.empty:
            return np.array([])
        x = frame[FEATURE_COLUMNS].to_numpy(dtype=float)
        x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
        if self.lo is not None:
            x = np.clip(x, self.lo, self.hi)
        xs = (x - self.mean) / self.std
        xb = np.c_[np.ones(len(xs)), xs]
        z = np.clip(xb @ self.weights, -30, 30)
        return 1.0 / (1.0 + np.exp(-z))


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database import engine


def _ensure_table(table_name: str) -> None:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):
        raise ValueError(f"invalid snapshot table: {table_name}")
    ddl = f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            snapshot_date TEXT NOT NULL,
            stock_code TEXT NOT NULL,
            stock_name TEXT,
            market TEXT,
            sector_large TEXT,
            close_price REAL,
            market_cap_억 REAL,
            market_cap_log REAL,
            per REAL,
            pbr REAL,
            ret_20d REAL,
            ret_60d REAL,
            ret_120d REAL,
            dist_high_252 REAL,
            dist_low_252 REAL,
            vol_ratio_20d REAL,
            avg_turnover_20d_억 REAL,
            supply_20d_억 REAL,
            heuristic_score REAL,
            forward_max_ret_6m REAL,
            forward_max_ret_12m REAL,
            forward_max_ret_24m REAL,
            forward_max_ret_36m REAL,
            forward_min_ret_24m REAL,
            pre_peak_min_ret_24m REAL,
            payoff_to_pain_24m REAL,
            days_to_3x_24m INTEGER,
            days_to_5x_24m INTEGER,
            days_to_10x_24m INTEGER,
            label_2x_6m INTEGER,
            label_3x_6m INTEGER,
            label_2x_12m INTEGER,
            label_3x_12m INTEGER,
            label_3x_24m INTEGER,
            label_5x_24m INTEGER,
            label_10x_24m INTEGER,
            label_5x_36m INTEGER,
            label_10x_36m INTEGER,
            model_score_6m REAL,
            model_score_12m REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (snapshot_date, stock_code)
        )
    """
    with engine.begin() as conn:
        conn.execute(text(ddl))
        for column, column_type in (
            ("forward_min_ret_24m", "REAL"),
            ("pre_peak_min_ret_24m", "REAL"),
            ("payoff_to_pain_24m", "REAL"),
            ("days_to_3x_24m", "INTEGER"),
            ("days_to_5x_24m", "INTEGER"),
            ("days_to_10x_24m", "INTEGER"),
        ):
            conn.execute(text(
                f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {column} {column_type}"
            ))
        conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{table_name}_date ON {table_name}(snapshot_date)"))
        conn.execute(text(f"CREATE INDEX IF NOT EXISTS idx_{table_name}_score12 ON {table_name}(model_score_12m DESC)"))


def _month_end_dates(price: pd.DataFrame, start_date: str) -> list[pd.Timestamp]:
    dates = pd.to_datetime(price["date"], format="mixed", errors="coerce")
    base = pd.DataFrame({"date": dates}).drop_duplicates().sort_values("date")
    base["ym"] = base["date"].dt.to_period("M")
    month_end = base.groupby("ym")["date"].max().tolist()
    month_end = [pd.Timestamp(d) for d in month_end if str(d.date()) >= start_date]
    latest_date = dates.max()
    if latest_date not in month_end:
        month_end.append(pd.Timestamp(latest_date))
    return sorted(set(month_end))


def _load_source_frames(start_price_date: str = "2018-01-01") -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    price = pd.read_sql_query(text("""
        SELECT p.stock_code, p.date, p.close, p.high, p.low, COALESCE(p.volume, 0) AS volume,
               COALESCE(p.inst_net_buy_amt, 0) AS inst_net_buy_amt,
               COALESCE(p.frn_net_buy_amt, 0) AS frn_net_buy_amt,
               m.stock_name, m.market, su.sector_large
        FROM price_history p
        JOIN security_master_history m
          ON m.stock_code = p.stock_code
         AND p.date >= m.effective_from
         AND p.date <= COALESCE(m.effective_to, p.date)
        LEFT JOIN stock_universe su ON su.stock_code = p.stock_code
        WHERE p.date >= :start_date
          AND p.close > 0
          AND p.stock_code ~ '^[0-9]{6}$'
          AND m.market IN ('KOSPI', 'KOSDAQ')
          AND m.is_tradable=1
          AND m.is_etf_etn=0
          AND m.security_type IN ('주권','common_or_unknown','listed_equity')
          -- 2026-09-25: every delisted/merged common stock (549 in security_master_history) carries security_type='listed_equity',
          -- so the old two-type filter silently dropped ALL of them (survivorship bias in the whole snapshot, labels and factor
          -- research). Include them, but keep parity with the active universe, which excludes preferreds.
          AND NOT (m.security_type = 'listed_equity' AND m.stock_name ~ '우(B|\\(.*\\))?$')
          AND m.stock_name NOT LIKE '%스팩%'
        ORDER BY p.stock_code, p.date
    """), engine, params={"start_date": start_price_date})
    valuation = pd.read_sql_query(text("""
        SELECT stock_code, period_end, per, pbr, market_cap_억
        FROM valuation_history
        WHERE period_end IS NOT NULL
        ORDER BY stock_code, period_end
    """), engine)
    shares = pd.read_sql_query(text("""
        SELECT stock_code, effective_from, effective_to, shares_issued,
               confidence, quality
        FROM security_share_history
        WHERE shares_issued > 0
        ORDER BY stock_code, effective_from, confidence
    """), engine)
    return price, valuation, shares


def _heuristic_score(row: pd.Series) -> float:
    score = 0.0
    dd = row["dist_high_252"]
    if pd.notna(dd):
        if -0.70 <= dd <= -0.30:
            score += 35.0
        elif -0.85 <= dd < -0.70:
            score += 28.0
        elif -0.30 < dd <= -0.15:
            score += 18.0
    pbr = row["pbr"]
    if pd.notna(pbr) and pbr > 0:
        if pbr <= 0.8:
            score += 20.0
        elif pbr <= 1.2:
            score += 12.0
        elif pbr <= 1.8:
            score += 6.0
    ret60 = row["ret_60d"]
    ret20 = row["ret_20d"]
    if pd.notna(ret60):
        if -0.15 <= ret60 <= 0.35:
            score += 10.0
        elif 0.35 < ret60 <= 0.8:
            score += 5.0
    if pd.notna(ret20) and ret20 > 0:
        score += 6.0
    vol_ratio = row["vol_ratio_20d"]
    if pd.notna(vol_ratio):
        if vol_ratio >= 1.8:
            score += 12.0
        elif vol_ratio >= 1.3:
            score += 7.0
    supply = row["supply_20d_억"]
    if pd.notna(supply):
        if supply >= 80:
            score += 12.0
        elif supply >= 20:
            score += 8.0
        elif supply > 0:
            score += 4.0
    mcap = row["market_cap_억"]
    if pd.notna(mcap) and 200 <= mcap <= 3000:
        score += 8.0
    elif pd.notna(mcap) and 3000 < mcap <= 10000:
        score += 4.0
    low = row["dist_low_252"]
    if pd.notna(low):
        if low <= 0.15:
            score += 8.0
        elif low <= 0.35:
            score += 4.0
    return float(min(100.0, max(0.0, score)))


def _fit_logistic(frame: pd.DataFrame, label_col: str, lr: float = 0.08, epochs: int = 500) -> LogisticModel:
    train = frame.dropna(subset=[label_col]).copy()
    x = train[FEATURE_COLUMNS].to_numpy(dtype=float)
    x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    y = train[label_col].astype(float).to_numpy()
    lo, hi = np.percentile(x, 1, axis=0), np.percentile(x, 99, axis=0)
    x = np.clip(x, lo, hi)
    mean = x.mean(axis=0)
    std = x.std(axis=0)
    std[std == 0] = 1.0
    xs = (x - mean) / std
    xb = np.c_[np.ones(len(xs)), xs]
    w = np.zeros(xb.shape[1], dtype=float)
    pos = max(float(y.sum()), 1.0)
    neg = max(float(len(y) - y.sum()), 1.0)
    pos_weight = neg / pos
    sample_weight = np.where(y == 1.0, pos_weight, 1.0)
    l2 = 0.0008
    for _ in range(epochs):
        z = np.clip(xb @ w, -30, 30)
        p = 1.0 / (1.0 + np.exp(-z))
        grad = (xb.T @ ((p - y) * sample_weight)) / len(y)
        grad[1:] += l2 * w[1:]
        w -= lr * grad
    return LogisticModel(weights=w, mean=mean, std=std, lo=lo, hi=hi)


def _evaluate_monthly_topk(frame: pd.DataFrame, score_col: str, label_col: str, k: int) -> dict:
    picks = []
    for snapshot_date, grp in frame.groupby("snapshot_date"):
        top = grp.sort_values(score_col, ascending=False).head(k)
        if top.empty:
            continue
        picks.append({
            "snapshot_date": snapshot_date,
            "precision": float(top[label_col].mean()),
            "avg_forward_ret_12m": float(top["forward_max_ret_12m"].mean()),
            "positive_count": int(top[label_col].sum()),
            "count": int(len(top)),
        })
    if not picks:
        return {"months": 0, "precision": 0.0, "avg_forward_ret_12m": 0.0}
    return {
        "months": len(picks),
        "precision": round(float(np.mean([p["precision"] for p in picks])), 4),
        "avg_forward_ret_12m": round(float(np.mean([p["avg_forward_ret_12m"] for p in picks])), 4),
    }


def _coerce_record(value) -> float | None:
    if pd.isna(value):
        return None
    return float(value)


def _pit_filing_date(value: object) -> pd.Timestamp | pd.NaT:
    """Normalize the DART receipt date; missing dates use the statutory fallback."""
    parsed = pd.to_datetime(value, format="mixed", errors="coerce")
    return parsed if pd.notna(parsed) else pd.NaT


def _pit_availability(receipt: object, period_end: object, quarter: object) -> pd.Timestamp:
    """Use the earliest known filing receipt, otherwise the statutory deadline."""
    received = _pit_filing_date(receipt)
    if pd.notna(received):
        return received
    deadline_days = 90 if int(quarter) == 4 else 45
    return pd.Timestamp(period_end) + pd.Timedelta(days=deadline_days)


def _json_safe(value):
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def build_strategy_research_dataset(
    start_snapshot_date: str = "2020-01-31",
    train_end_date: str = "2024-06-30",
    snapshot_table: str = SNAPSHOT_TABLE,
    adjust_jumps: bool = False,
    legit_only: bool = False,
    ttm_valuation: bool = False,
    persist: bool = True,
    output_json: str | Path | None = OUTPUT_JSON,
    return_frame: bool = False,
) -> dict:
    price, valuation, shares = _load_source_frames()
    jump_events: dict[str, set] = {}
    if adjust_jumps:
        ev = pd.read_sql_query(text("SELECT stock_code, event_date FROM price_jump_audit WHERE classification IN ('confirmed_corporate_action','corporate_action_pending_confirmation','corporate_action_share_count_evidence','corporate_action_or_delisting_nearby')"), engine)
        if legit_only:
            # keep only events with independent evidence of a real capital action: DART factor-confirmed, or marcap shares
            # outstanding moved by ~1/price_ratio (market cap continuous). 'pending_confirmation'/'nearby' rows without that
            # evidence may be genuine market moves and are NOT masked (a masked real surge would delete a true winner).
            from marcap_client import share_count_evidence
            ev2 = pd.read_sql_query(text("SELECT stock_code, event_date, classification, price_ratio FROM price_jump_audit WHERE classification IN ('confirmed_corporate_action','corporate_action_share_count_evidence','corporate_action_pending_confirmation','corporate_action_or_delisting_nearby')"), engine)
            keep = []
            for r in ev2.itertuples():
                if r.classification in ('confirmed_corporate_action', 'corporate_action_share_count_evidence'):
                    keep.append((r.stock_code, r.event_date))
                elif r.price_ratio and r.price_ratio > 0 and share_count_evidence(r.stock_code, str(r.event_date)[:10], float(r.price_ratio)):
                    keep.append((r.stock_code, r.event_date))
            ev = pd.DataFrame(keep, columns=["stock_code", "event_date"])
        for code, d in zip(ev.stock_code, ev.event_date):
            jump_events.setdefault(code, set()).add(str(d)[:10])
    if price.empty:
        raise RuntimeError("price_history source is empty")

    ttm_q: dict[str, dict[str, pd.DataFrame]] = {}
    ttm_pref: dict[str, pd.DataFrame] = {}
    if ttm_valuation:
        # 2026-09-24: valuation_history.per is price/quarterly-EPS for Q1-Q3 rows but price/annual-EPS for Q4 rows (Samsung
        # 2025Q3 per 52.15 vs Q4 15.7) and is frozen at the period-end price, so it is neither comparable across quarters nor
        # point-in-time. Rebuild PER/PBR at every snapshot date from financial_data quarterly (3-month) net income:
        #   TTM net income = sum of the latest 4 consecutive quarters AVAILABLE at the snapshot (Q1-Q3 filed <=45d, Q4 <=90d after
        #   quarter end); per = close*shares / TTM NI (NaN if TTM NI <= 0); pbr = close / latest available bps.
        fd = pd.read_sql_query(text(
            """SELECT f.stock_code, f.year, f.quarter, f.report_type, f.net_income, f.bps,
                      p.rcept_dt
                 FROM financial_data f
                 LEFT JOIN (
                   SELECT stock_code, fiscal_year, fiscal_quarter, report_type,
                          MIN(NULLIF(rcept_dt, '')) AS rcept_dt
                     FROM financial_facts_pit
                    WHERE field = 'net_income'
                    GROUP BY stock_code, fiscal_year, fiscal_quarter, report_type
                 ) p
                   ON p.stock_code = f.stock_code
                  AND p.fiscal_year = f.year
                  AND p.fiscal_quarter = f.quarter
                  AND p.report_type = f.report_type
                WHERE f.is_annual = false AND f.quarter BETWEEN 1 AND 4
                  AND f.year >= 2017 AND f.net_income IS NOT NULL"""), engine)
        # 2026-09-26 (HANDOFF §15 V2): ONE statement basis per 4-quarter window. The earlier "CFS first per quarter" rule mixed consolidated and separate
        # quarters inside one TTM for ~15% of stocks (consolidated market cap / partly-separate net income). Now: 4 consecutive CFS quarters -> CFS,
        # else 4 consecutive OFS quarters -> OFS, else no PER. `ttm_pref` (CFS-first per quarter) is kept only for the latest-bps PBR.
        fd["basis"] = np.where(fd.report_type == "CFS", "CFS", "OFS")
        fd = fd.sort_values(["stock_code", "year", "quarter"]).drop_duplicates(["stock_code", "year", "quarter", "basis"], keep="last")
        fd["period_end"] = pd.to_datetime(fd.year.astype(int).astype(str) + "-" + (fd.quarter * 3).astype(int).map("{:02d}".format) + "-01") + pd.offsets.MonthEnd(0)
        fd["avail"] = [
            _pit_availability(receipt, period_end, quarter)
            for receipt, period_end, quarter in zip(fd["rcept_dt"], fd["period_end"], fd["quarter"])
        ]
        fd["qidx"] = fd.year * 4 + fd.quarter
        for code, g in fd.groupby("stock_code", sort=False):
            ttm_q[code] = {b: g[g.basis == b].sort_values("qidx").reset_index(drop=True) for b in ("CFS", "OFS")}
            pref = g.assign(prio=(g.basis != "CFS").astype(int)).sort_values(["qidx", "prio"]).drop_duplicates("qidx", keep="first")
            ttm_pref[code] = pref.sort_values("qidx").reset_index(drop=True)
    price["date"] = pd.to_datetime(price["date"], format="mixed", errors="coerce")
    valuation["period_end"] = pd.to_datetime(valuation["period_end"], format="mixed", errors="coerce")
    shares["effective_from"] = pd.to_datetime(shares["effective_from"], format="mixed", errors="coerce")
    shares["effective_to"] = pd.to_datetime(shares["effective_to"], format="mixed", errors="coerce")
    price = price.dropna(subset=["date"]).copy()
    valuation = valuation.dropna(subset=["period_end"]).copy()
    shares = shares.dropna(subset=["effective_from", "stock_code", "shares_issued"]).copy()
    month_end_dates = _month_end_dates(price, start_snapshot_date)

    records: list[dict] = []
    valuation_groups = {
        code: grp.sort_values("period_end").reset_index(drop=True)
        for code, grp in valuation.groupby("stock_code", sort=False)
    }
    share_groups = {
        code: grp.sort_values(["effective_from", "confidence"]).drop_duplicates(
            "effective_from", keep="last"
        ).reset_index(drop=True)
        for code, grp in shares.groupby("stock_code", sort=False)
    }

    for stock_code, grp in price.groupby("stock_code", sort=False):
        grp = grp.sort_values("date").reset_index(drop=True)
        grp = grp.drop_duplicates(subset=["date"], keep="last").reset_index(drop=True)
        close = grp["close"]
        volume = grp["volume"]
        high = grp["high"]
        low = grp["low"]
        supply = (grp["inst_net_buy_amt"] + grp["frn_net_buy_amt"]) / 100.0

        pc, ph, pl = close, high, low
        if adjust_jumps and stock_code in jump_events:
            r = close.pct_change()
            flagged = grp["date"].dt.strftime("%Y-%m-%d").isin(jump_events[stock_code])
            cum = (1 + r.where(~flagged, 0.0).fillna(0.0)).cumprod()
            pc = cum * (close.iloc[-1] / cum.iloc[-1])  # anchored to the latest raw close
            factor = pc / close
            ph, pl = high * factor, low * factor
        grp["px_ret"] = pc
        grp["ret_20d"] = pc / pc.shift(20) - 1.0
        grp["ret_60d"] = pc / pc.shift(60) - 1.0
        grp["ret_120d"] = pc / pc.shift(120) - 1.0
        grp["high_252"] = ph.rolling(252, min_periods=60).max()
        grp["low_252"] = pl.rolling(252, min_periods=60).min()
        grp["dist_high_252"] = pc / grp["high_252"] - 1.0
        grp["dist_low_252"] = pc / grp["low_252"] - 1.0
        grp["vol_ratio_20d"] = volume / volume.rolling(20, min_periods=10).mean()
        grp["avg_turnover_20d_억"] = (
            (close * volume).rolling(20, min_periods=10).mean() / 100_000_000.0
        )
        grp["supply_20d_억"] = supply.rolling(20, min_periods=10).sum()

        grp = grp.set_index("date")
        sampled = grp.reindex(month_end_dates, method="ffill")
        sampled = sampled[sampled.index <= grp.index.max()]
        sampled = sampled.dropna(subset=["close"]).reset_index().rename(
            columns={"index": "snapshot_date", "date": "snapshot_date"}
        )
        if sampled.empty:
            continue

        price_dates = grp.index.to_list()
        price_values = grp["px_ret"].to_numpy(dtype=float)
        val_grp = valuation_groups.get(stock_code)
        val_dates: list[pd.Timestamp] = []
        val_pbr: list[float] = []
        val_per: list[float] = []
        val_mcap: list[float] = []
        if val_grp is not None and not val_grp.empty:
            val_dates = val_grp["period_end"].to_list()
            val_pbr = val_grp["pbr"].fillna(np.nan).to_list()
            val_per = val_grp["per"].fillna(np.nan).to_list()
            val_mcap = val_grp["market_cap_억"].fillna(np.nan).to_list()
        share_grp = share_groups.get(stock_code)
        share_from_dates: list[pd.Timestamp] = []
        share_to_dates: list[object] = []
        share_values: list[float] = []
        if share_grp is not None and not share_grp.empty:
            share_from_dates = share_grp["effective_from"].to_list()
            share_to_dates = share_grp["effective_to"].to_list()
            share_values = share_grp["shares_issued"].astype(float).to_list()

        for _, row in sampled.iterrows():
            snapshot_date = pd.Timestamp(row["snapshot_date"])
            pos = bisect_right(price_dates, snapshot_date) - 1
            if pos < 0:
                continue

            fwd_6m = None
            fwd_12m = None
            fwd_24m = None
            fwd_36m = None
            min_24m = None
            pre_peak_min_24m = None
            payoff_to_pain_24m = None
            days_to_3x_24m = None
            days_to_5x_24m = None
            days_to_10x_24m = None
            if pos + 1 < len(price_values):
                max_6m = float(np.max(price_values[pos + 1:min(len(price_values), pos + 1 + 126)]))
                max_12m = float(np.max(price_values[pos + 1:min(len(price_values), pos + 1 + 252)]))
                # 텐버거는 중위 1.7년 소요 → 12개월 창으로는 구조적으로 관측 불가(2026-08-08)
                horizon_24m_end = min(len(price_values), pos + 1 + 504)
                future_24m = price_values[pos + 1:horizon_24m_end]
                future_24m_dates = price_dates[pos + 1:horizon_24m_end]
                max_24m = float(np.max(future_24m))
                max_36m = float(np.max(price_values[pos + 1:min(len(price_values), pos + 1 + 756)]))
                # base = the SAME series the forward prices come from (adjusted when adjust_jumps); using the raw snapshot close
                # against an adjusted forward path inflated/deflated labels for any stock with a later jump (e.g. reverse split)
                cur_close = float(price_values[pos])
                if cur_close > 0:
                    fwd_6m = max_6m / cur_close - 1.0
                    fwd_12m = max_12m / cur_close - 1.0
                    fwd_24m = max_24m / cur_close - 1.0
                    fwd_36m = max_36m / cur_close - 1.0
                    min_24m = float(np.min(future_24m)) / cur_close - 1.0
                    peak_pos = int(np.argmax(future_24m))
                    pre_peak_min_24m = (
                        float(np.min(future_24m[:peak_pos + 1])) / cur_close - 1.0
                    )
                    if pre_peak_min_24m < 0:
                        payoff_to_pain_24m = fwd_24m / abs(pre_peak_min_24m)
                    elif fwd_24m >= 0:
                        payoff_to_pain_24m = 99.0

                    def days_to_multiple(multiple: float) -> int | None:
                        hits = np.flatnonzero(future_24m >= cur_close * multiple)
                        if not len(hits):
                            return None
                        return int((future_24m_dates[int(hits[0])] - snapshot_date).days)

                    days_to_3x_24m = days_to_multiple(3.0)
                    days_to_5x_24m = days_to_multiple(5.0)
                    days_to_10x_24m = days_to_multiple(10.0)

            pbr = per = mcap_hist = np.nan
            if val_dates:
                vpos = bisect_right(val_dates, snapshot_date) - 1
                if vpos >= 0:
                    pbr = val_pbr[vpos]
                    per = val_per[vpos]
                    mcap_hist = val_mcap[vpos]

            share_mcap = np.nan
            if share_from_dates:
                share_pos = bisect_right(share_from_dates, snapshot_date) - 1
                if share_pos >= 0:
                    share_end = share_to_dates[share_pos]
                    if pd.isna(share_end) or snapshot_date <= share_end:
                        share_mcap = float(row["close"]) * share_values[share_pos] / 100_000_000.0
            market_cap = mcap_hist if pd.notna(mcap_hist) else share_mcap
            if ttm_valuation:
                per, pbr = np.nan, np.nan
                q = ttm_q.get(stock_code)
                if q is not None:
                    for basis in ("CFS", "OFS"):                      # one basis for the whole window (V2)
                        av = q[basis][q[basis].avail <= snapshot_date]
                        last4 = av.tail(4)
                        if len(last4) == 4 and last4.qidx.iloc[-1] - last4.qidx.iloc[0] == 3:   # four consecutive quarters
                            ttm_ni = float(last4.net_income.sum())
                            mcap_won = (share_mcap if pd.notna(share_mcap) else (market_cap if pd.notna(market_cap) else np.nan)) * 100_000_000.0
                            if ttm_ni > 0 and pd.notna(mcap_won):
                                per = mcap_won / ttm_ni
                            break
                    pref_q = ttm_pref.get(stock_code)
                    if pref_q is not None:
                        avail_p = pref_q[pref_q.avail <= snapshot_date]
                        if len(avail_p):
                            bps_last = avail_p.bps.iloc[-1]
                            if pd.notna(bps_last) and bps_last > 0:
                                pbr = float(row["close"]) / float(bps_last)
            record = {
                "snapshot_date": snapshot_date.strftime("%Y-%m-%d"),
                "stock_code": stock_code,
                "stock_name": row.get("stock_name"),
                "market": row.get("market"),
                "sector_large": row.get("sector_large"),
                "close_price": float(row["close"]),
                "market_cap_억": _coerce_record(market_cap),
                "market_cap_log": math.log1p(max(float(market_cap), 0.0)) if pd.notna(market_cap) else None,
                "per": _coerce_record(per),
                "pbr": _coerce_record(pbr),
                "ret_20d": _coerce_record(row.get("ret_20d")),
                "ret_60d": _coerce_record(row.get("ret_60d")),
                "ret_120d": _coerce_record(row.get("ret_120d")),
                "dist_high_252": _coerce_record(row.get("dist_high_252")),
                "dist_low_252": _coerce_record(row.get("dist_low_252")),
                "vol_ratio_20d": _coerce_record(row.get("vol_ratio_20d")),
                "avg_turnover_20d_억": _coerce_record(row.get("avg_turnover_20d_억")),
                "supply_20d_억": _coerce_record(row.get("supply_20d_억")),
                "forward_max_ret_6m": _coerce_record(fwd_6m),
                "forward_max_ret_12m": _coerce_record(fwd_12m),
                "forward_max_ret_24m": _coerce_record(fwd_24m),
                "forward_max_ret_36m": _coerce_record(fwd_36m),
                "forward_min_ret_24m": _coerce_record(min_24m),
                "pre_peak_min_ret_24m": _coerce_record(pre_peak_min_24m),
                "payoff_to_pain_24m": _coerce_record(payoff_to_pain_24m),
                "days_to_3x_24m": days_to_3x_24m,
                "days_to_5x_24m": days_to_5x_24m,
                "days_to_10x_24m": days_to_10x_24m,
            }
            record["label_2x_6m"] = int(fwd_6m is not None and fwd_6m >= 1.0)
            record["label_3x_6m"] = int(fwd_6m is not None and fwd_6m >= 2.0)
            record["label_2x_12m"] = int(fwd_12m is not None and fwd_12m >= 1.0)
            record["label_3x_12m"] = int(fwd_12m is not None and fwd_12m >= 2.0)
            record["label_3x_24m"] = int(fwd_24m is not None and fwd_24m >= 2.0)
            record["label_5x_24m"] = int(fwd_24m is not None and fwd_24m >= 4.0)
            record["label_10x_24m"] = int(fwd_24m is not None and fwd_24m >= 9.0)
            record["label_5x_36m"] = int(fwd_36m is not None and fwd_36m >= 4.0)
            record["label_10x_36m"] = int(fwd_36m is not None and fwd_36m >= 9.0)
            record["heuristic_score"] = _heuristic_score(pd.Series(record))
            records.append(record)

    frame = pd.DataFrame.from_records(records)
    if frame.empty:
        raise RuntimeError("snapshot frame is empty")

    for col in FEATURE_COLUMNS:
        if col not in frame.columns:
            frame[col] = np.nan
    frame["snapshot_date"] = pd.to_datetime(frame["snapshot_date"])

    label_12m_ready = frame["snapshot_date"] <= (price["date"].max() - pd.Timedelta(days=365))
    label_6m_ready = frame["snapshot_date"] <= (price["date"].max() - pd.Timedelta(days=183))
    label_24m_ready = frame["snapshot_date"] <= (price["date"].max() - pd.Timedelta(days=730))
    label_36m_ready = frame["snapshot_date"] <= (price["date"].max() - pd.Timedelta(days=1095))
    frame.loc[~label_12m_ready, ["forward_max_ret_12m", "label_2x_12m", "label_3x_12m"]] = np.nan
    frame.loc[~label_6m_ready, ["forward_max_ret_6m", "label_2x_6m", "label_3x_6m"]] = np.nan
    frame.loc[~label_24m_ready, [
        "forward_max_ret_24m", "forward_min_ret_24m", "pre_peak_min_ret_24m",
        "payoff_to_pain_24m", "days_to_3x_24m", "days_to_5x_24m",
        "days_to_10x_24m", "label_3x_24m", "label_5x_24m", "label_10x_24m",
    ]] = np.nan
    frame.loc[~label_36m_ready, ["forward_max_ret_36m", "label_5x_36m", "label_10x_36m"]] = np.nan

    train_mask = frame["snapshot_date"] <= pd.Timestamp(train_end_date)
    test_mask = label_12m_ready & (frame["snapshot_date"] > pd.Timestamp(train_end_date))
    train_frame = frame.loc[train_mask & frame["label_3x_12m"].notna()].copy()

    model_12m = _fit_logistic(train_frame, "label_3x_12m")
    frame["model_score_12m"] = model_12m.predict_proba(frame)

    train_frame_6m = frame.loc[train_mask & frame["label_3x_6m"].notna()].copy()
    model_6m = _fit_logistic(train_frame_6m, "label_3x_6m")
    frame["model_score_6m"] = model_6m.predict_proba(frame)
    test_frame = frame.loc[test_mask & frame["label_3x_12m"].notna()].copy()

    latest_snapshot_date = frame["snapshot_date"].max()
    latest_snapshot = frame.loc[frame["snapshot_date"] == latest_snapshot_date].copy()
    latest_snapshot = latest_snapshot.sort_values("model_score_12m", ascending=False)

    # 유동성/품질 필터: 거래정지·관리종목·극소형주·PBR누락·메가캡·극단PBR·이미급등 제거
    liquid_mask = (
        (latest_snapshot["close_price"].fillna(0) > 0) &
        (latest_snapshot["vol_ratio_20d"].fillna(0) > 0.01) &    # 거래량 거의 없는 종목 제거
        (latest_snapshot["market_cap_억"].fillna(0) >= 100) &     # 시총 100억+ (억원 단위)
        (latest_snapshot["market_cap_억"].fillna(0) <= 100_000) & # 10조 이하 (메가캡 3배 불가)
        (latest_snapshot["pbr"].fillna(0) > 0) &                 # PBR NULL 제거 (NaN→0 왜곡 방지)
        (latest_snapshot["pbr"].fillna(999) < 30) &              # PBR 30 초과 = 음의자본/생물공학 왜곡 제거
        (latest_snapshot["ret_60d"].fillna(999) <= 2.0)          # 60일 200% 이상 급등은 이미 선반영
    )
    latest_snap_liquid = latest_snapshot.loc[liquid_mask]

    report = {
        "generated_at": pd.Timestamp.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_snapshot_date": latest_snapshot_date.strftime("%Y-%m-%d"),
        "dataset": {
            "snapshot_table": snapshot_table,
            "point_in_time_universe": True,
            "snapshot_rows": int(len(frame)),
            "snapshot_months": int(frame["snapshot_date"].nunique()),
            "stocks_covered": int(frame["stock_code"].nunique()),
            "label_3x_6m_rows": int(frame["label_3x_6m"].notna().sum()),
            "label_3x_12m_rows": int(frame["label_3x_12m"].notna().sum()),
            "train_rows_12m": int(len(train_frame)),
            "test_rows_12m": int(len(test_frame)),
        },
        "evaluation": {
            "target": "12개월 내 3배(최대수익률 +200% 이상)",
            "train_end_date": train_end_date,
            "heuristic_top10": _evaluate_monthly_topk(test_frame.assign(score= test_frame["heuristic_score"]), "score", "label_3x_12m", 10),
            "heuristic_top20": _evaluate_monthly_topk(test_frame.assign(score= test_frame["heuristic_score"]), "score", "label_3x_12m", 20),
            "ml_top10": _evaluate_monthly_topk(test_frame, "model_score_12m", "label_3x_12m", 10),
            "ml_top20": _evaluate_monthly_topk(test_frame, "model_score_12m", "label_3x_12m", 20),
        },
        "current_rankings": {
            "ml_top20": latest_snap_liquid.head(20)[[
                "stock_code", "stock_name", "sector_large", "close_price", "market_cap_억",
                "model_score_12m", "heuristic_score", "pbr", "per",
                "dist_high_252", "ret_60d", "vol_ratio_20d", "supply_20d_억",
            ]].to_dict("records"),
            "heuristic_top20": latest_snap_liquid.sort_values("heuristic_score", ascending=False).head(20)[[
                "stock_code", "stock_name", "sector_large", "close_price", "market_cap_억",
                "model_score_12m", "heuristic_score", "pbr", "per",
                "dist_high_252", "ret_60d", "vol_ratio_20d", "supply_20d_억",
            ]].to_dict("records"),
            "liquidity_filtered": int(len(latest_snapshot) - len(latest_snap_liquid)),
        },
    }

    persist_frame = frame.copy()
    persist_frame["snapshot_date"] = persist_frame["snapshot_date"].dt.strftime("%Y-%m-%d")
    if persist:
        _ensure_table(snapshot_table)
        with engine.begin() as conn:
            conn.execute(text(f"DELETE FROM {snapshot_table}"))
            persist_frame.to_sql(snapshot_table, conn, if_exists="append", index=False, chunksize=1000)

    safe_report = _json_safe(report)
    if output_json is not None:
        Path(output_json).write_text(json.dumps(safe_report, ensure_ascii=False, indent=2, allow_nan=False))
    if return_frame:
        return safe_report, persist_frame
    return safe_report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-table", default=SNAPSHOT_TABLE)
    parser.add_argument("--start-snapshot-date", default="2020-01-31")
    parser.add_argument("--train-end-date", default="2024-06-30")
    parser.add_argument("--adjust-jumps", action="store_true")
    parser.add_argument("--ttm-valuation", action="store_true", help="PIT TTM PER/PBR from financial_data instead of valuation_history")
    parser.add_argument("--legit-only", action="store_true", help="with --adjust-jumps: mask only events with share-count/DART evidence")
    args = parser.parse_args()
    out = build_strategy_research_dataset(
        start_snapshot_date=args.start_snapshot_date,
        train_end_date=args.train_end_date,
        snapshot_table=args.snapshot_table,
        adjust_jumps=args.adjust_jumps,
        legit_only=args.legit_only,
        ttm_valuation=args.ttm_valuation,
    )
    print(json.dumps(out["dataset"], ensure_ascii=False, indent=2))
