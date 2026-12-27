#!/usr/bin/env python3
"""HANDOFF §12 R9: daily data-contract audit for the defect types found repeatedly in 2026-09 -> data_contract_check_log (+ Telegram and data_fix_log on FAIL).

  default_missing      NEW tables (vs the stored baseline) whose created_at/updated_at columns have no PG DEFAULT (INSERTs that omit them would store NULL)
  cfs_ofs_mixed_ttm    (V2) valuation_history rows whose stored per_ttm/ttm_net_income does NOT equal the sum of four quarters of ONE basis (ttm_basis); FAIL if any.
                       Also reported: stocks whose latest 4 quarters mix CFS/OFS (informational; they get no TTM or a single-basis TTM by construction).
  snapshot_lookahead   (V3) real leakage measures: (a) share of stocks whose snapshot PER equals the SAME-quarter valuation_history.per (the legacy quarter-frozen value; leaked
                       original 99%, rebuilt v4 0%) - FAIL > 1%; (b) sampled snapshot PERs whose implied TTM only exists in a window not yet filed at snapshot_date - FAIL if any
  unit_inversion       (V4) stocks where market_cap(억) vs close*shares_issued/1e8 differ by >5x, CLASSIFIED: if the latest price_history close differs from the universe row's close by >=3x
                       the row is STALE (post-base_date reverse split / liquidation-trading crash), otherwise it is a real unit inversion. FAIL only for real inversions; the list with
                       causes is stored in detail.
  universe_fresh       stock_universe.base_date age in days (the universe stopped refreshing on 2026-09-04): warn > 5, fail > 10
  date_format          rows in the last 30 days violating the expected text-date format of key tables
  unexplained_jump     unaudited >=31% close moves in the last 10 days (integer ratios = fail, otherwise warn)
  close_verify_fresh   the official-close comparison (price_close_verify_log) is fresh and not contradicted by a FINAL reference; judged by
                       scripts/close_verify_policy.py (official_krx = final, fallback_kis = provisional, NULL = unknown provenance). A settled-but-unfinal
                       verdict triggers at most 5 read-only re-verifications (verifier subprocess with --no-alert); this connection never writes for it.
Thresholds are in CHECKS. Idempotent per (check_date, check_name). Exit code 2 on any FAIL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from calendar import monthrange
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from db_compat import connect_primary_db  # noqa: E402
import close_verify_policy as policy  # noqa: E402
import fiscal_period  # noqa: E402

CLOSE_VERIFY_COLUMNS = ("trade_date", "checked_at", "status", "close_mismatch", "compared", "mismatch_pct", "reference_kind")
RECHECK_MAX_DATES_PER_DAY = 5
RECHECK_WINDOW_DAYS = 14

DDL = """CREATE TABLE IF NOT EXISTS data_contract_check_log (
  check_date TEXT NOT NULL, check_name TEXT NOT NULL, status TEXT DEFAULT 'ok', value DOUBLE PRECISION DEFAULT NULL, threshold DOUBLE PRECISION DEFAULT NULL,
  detail TEXT DEFAULT '', created_at TIMESTAMP DEFAULT now(), PRIMARY KEY (check_date, check_name))"""
DATE_COLS = [("price_history", "date", r"^\d{4}-\d{2}-\d{2}"), ("valuation_history", "period_end", r"^\d{4}-\d{2}-\d{2}"),
             ("strategy_feature_snapshot", "snapshot_date", r"^\d{4}-\d{2}-\d{2}$"), ("short_sell_daily", "bas_dt", r"^\d{8}$"),
             ("kiwoom_credit_balance", "dt", r"^\d{8}$")]


def modelled_filing_available(stock_code: str, fiscal_year: int, quarter: int, conn) -> date:
    """Return the filing-lag cutoff for a fiscal-keyed quarter.

    `financial_data` uses fiscal-year keys, so non-December companies cannot
    derive their period end from `quarter * 3`.  For example, 030960 is a
    June-year-end company and FY2026 Q3 ends on 2026-03-31, not 2026-09-30.
    """
    period_month = fiscal_period.period_end(stock_code, fiscal_year, quarter, conn)
    year, month = (int(part) for part in period_month.split("-")[:2])
    period_end = date(year, month, monthrange(year, month)[1])
    return period_end + timedelta(days=90 if quarter == 4 else 45)


def contract_alert_key(failed_checks: list[str], day: date) -> str:
    """One alert per set of failing checks per ISO week.

    The old key hashed the counts too, so a persisting incident whose numbers
    moved by one produced a new Telegram message every morning.
    """
    state = hashlib.sha256("|".join(sorted(failed_checks)).encode("utf-8")).hexdigest()[:16]
    year, week, _ = day.isocalendar()
    return f"contract_audit_state_{state}_{year}-W{week:02d}"


def classify_ttm_consistency(stored_ttm, current_values, history_old_values, *, tolerance=None):
    """Classify a TTM using current values plus per-quarter recorded old values.

    A restatement may touch only one quarter.  Unchanged quarters therefore have
    only their current value as a candidate; at least one recorded old value
    must be selected for a ``proven_restatement`` result.
    """
    if stored_ttm is not None and current_values is not None:
        tol = tolerance if tolerance is not None else max(1.0, abs(float(stored_ttm)) * 1e-9)
        if abs(sum(float(value) for value in current_values) - float(stored_ttm)) <= tol:
            return "ok"
    if not history_old_values or not any(history_old_values):
        return "unproven_no_history"
    tol = tolerance if tolerance is not None else max(1.0, abs(float(stored_ttm or 0)) * 1e-9)
    import itertools
    candidates = [[float(current)] + [float(old) for old in olds]
                  for current, olds in zip(current_values, history_old_values)]
    if stored_ttm is not None:
        for combo in itertools.product(*candidates):
            if any(selected != float(current) for selected, current in zip(combo, current_values)) and abs(sum(combo) - float(stored_ttm)) <= tol:
                return "proven_restatement"
    return "true_mismatch"


def load_pit_filing_dates(conn) -> dict[tuple[str, int, int, str], date]:
    """Load the earliest known DART receipt date for each financial quarter.

    The statutory 45/90-day deadline is only a fallback.  Using it as the
    primary date can create both false positives and false negatives when a
    filing was submitted earlier/later than the deadline, especially for
    non-December fiscal years.
    """
    out = {}
    rows = conn.execute(
        """SELECT stock_code, fiscal_year, fiscal_quarter, report_type,
                  MIN(NULLIF(rcept_dt, '')) AS rcept_dt
             FROM financial_facts_pit
            WHERE field = 'net_income'
              AND fiscal_quarter BETWEEN 1 AND 4
              AND rcept_dt IS NOT NULL
            GROUP BY stock_code, fiscal_year, fiscal_quarter, report_type"""
    ).fetchall()
    for code, year, quarter, basis, rcept_dt in rows:
        raw = str(rcept_dt or '')[:10]
        try:
            out[(str(code), int(year), int(quarter), str(basis))] = date.fromisoformat(raw)
        except ValueError:
            # A malformed source date must not make the audit fail; the
            # fiscal-calendar fallback remains conservative and visible.
            continue
    return out


def filing_available_date(stock_code: str, fiscal_year: int, quarter: int,
                          basis: str, pit_dates: dict, conn) -> date:
    """Return actual DART receipt date, or the fiscal-calendar fallback."""
    return pit_dates.get((str(stock_code), int(fiscal_year), int(quarter), str(basis))) \
        or modelled_filing_available(stock_code, fiscal_year, quarter, conn)



def fetch_close_verify_rows(conn, limit: int = 50) -> list[dict]:
    """Newest-first rows of price_close_verify_log as dicts. Read-only; tolerates a table that has no reference_kind column yet."""
    has_kind = conn.execute("SELECT 1 FROM information_schema.columns WHERE table_name='price_close_verify_log' AND column_name='reference_kind'").fetchone()
    cols = ", ".join(c if (c != "reference_kind" or has_kind) else "NULL AS reference_kind" for c in CLOSE_VERIFY_COLUMNS)
    out = []
    for r in conn.execute(f"SELECT {cols} FROM price_close_verify_log ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall():
        try:
            out.append({c: r[c] for c in CLOSE_VERIFY_COLUMNS})
        except (TypeError, KeyError, IndexError):
            out.append(dict(zip(CLOSE_VERIFY_COLUMNS, r)))
    return out


def recent_trade_dates(conn, limit: int = RECHECK_MAX_DATES_PER_DAY, verify_rows=()) -> list[str]:
    """Recent KR trading dates worth re-verifying: enough price rows to judge, and no final verdict recorded yet. Oldest first."""
    final_days = {str(r["trade_date"])[:10] for r in (verify_rows or [])
                  if policy.row_is_final(r.get("reference_kind"), str(r["trade_date"])[:10], r.get("checked_at"))}
    days = [str(r[0])[:10] for r in conn.execute(
        "SELECT DISTINCT date FROM price_history WHERE date >= (CURRENT_DATE - ?)::text ORDER BY date DESC", (RECHECK_WINDOW_DAYS,)).fetchall()]
    picked = []
    for d in days:
        if d in final_days:
            continue
        n = conn.execute("SELECT count(*) FROM price_history WHERE date=? AND stock_code ~ '^[0-9]{6}$'", (d,)).fetchone()
        if int(n[0] or 0) < policy.OFFICIAL_MIN_ROWS:
            continue
        picked.append(d)
        if len(picked) >= limit:
            break
    return sorted(picked)


def _release_read_snapshot(conn) -> None:
    """End the read snapshot so the next SELECT sees rows the verifier subprocess committed. Nothing is persisted."""
    rb = getattr(conn, "rollback", None)
    if callable(rb):
        rb()


def run_recheck(date_iso: str) -> int:
    """Re-verify one trade date in a child process (the only writer on this path); returns its exit code."""
    cmd = [sys.executable, str(ROOT / "scripts" / "verify_daily_close_vs_official.py"), "--date", date_iso, "--no-alert"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=1800).returncode


def recheck_and_reevaluate(conn, base: dict, runner=None, dates=None, now: datetime | None = None) -> dict:
    """Read-only re-verification: shell out per date (max 5, oldest first), re-read the log, re-derive the verdict.

    No commit, no statement besides SELECT on this connection. A runner error or a run that adds no row leaves the
    verdict exactly as it was, so a recheck can never promote a verdict by itself.
    """
    runner = runner or run_recheck
    now = now or datetime.now()
    meta = {"recheck_attempts": [], "recheck_readonly": True, "recheck_writes_persisted": 0}
    if not policy.wants_recheck(base):
        return {**base, **meta}
    before = fetch_close_verify_rows(conn, limit=50)
    if dates is None:
        dates = recent_trade_dates(conn, limit=RECHECK_MAX_DATES_PER_DAY, verify_rows=before)
    ran = False
    for d in sorted(dates)[:RECHECK_MAX_DATES_PER_DAY]:
        try:
            meta["recheck_attempts"].append({"date": d, "returncode": runner(d)})
            ran = True
        except Exception as exc:  # noqa: BLE001 - an infrastructure error is not a finding
            meta["recheck_attempts"].append({"date": d, "result": f"runner_error: {str(exc)[:80]}"})
    if not ran:
        return {**base, **meta}
    _release_read_snapshot(conn)
    after = fetch_close_verify_rows(conn, limit=50)
    if after == before:
        return {**base, **meta}
    return {**policy.evaluate_close_verify_fresh(after, now=now), **meta}


def close_verify_status(verdict: dict) -> str:
    if verdict["verdict"] in policy.FAILING_VERDICTS:
        return "fail"
    if verdict["verdict"] in policy.WARN_VERDICTS:
        return "warn"
    return "ok"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-write", action="store_true",
                        help="read-only audit: no DDL/log/notifier/recheck subprocess writes")
    args = parser.parse_args()
    conn = connect_primary_db(timeout=300, readonly=args.no_write)
    if not args.no_write:
        conn.execute(DDL)
        conn.commit()
    today = date.today().isoformat()
    results = []   # (name, status, value, threshold, detail)

    # default_missing (baseline = table list stored in the previous run's detail)
    tabs = sorted({r[0] for r in conn.execute(
        "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name IN ('created_at','updated_at') "
        "AND column_default IS NULL AND table_name NOT ILIKE '%backup%'").fetchall()})
    prev = conn.execute("SELECT detail FROM data_contract_check_log WHERE check_name='default_missing' ORDER BY check_date DESC LIMIT 1").fetchone()
    try:
        base = set(json.loads(prev[0])["tables"]) if prev and prev[0].startswith("{") else None
    except Exception:  # noqa: BLE001 - a truncated/corrupt baseline must not break the audit: treat as "no baseline" (first-run behaviour)
        base = None
    new = sorted(set(tabs) - base) if base is not None else []
    results.append(("default_missing", "fail" if new else "ok", float(len(new)), 0.0,
                    json.dumps({"tables": tabs, "new": new}, ensure_ascii=False)))

    # cfs_ofs_mixed_ttm (V2): consistency of the stored TTM with ONE statement basis
    fdq, value_history = {}, {}
    for code, y, q, rt, ni in conn.execute("SELECT stock_code,year,quarter,report_type,net_income FROM financial_data "
                                           "WHERE is_annual IS FALSE AND quarter BETWEEN 1 AND 4 AND net_income IS NOT NULL").fetchall():
        fdq.setdefault(code, {"CFS": {}, "OFS": {}})["CFS" if rt == "CFS" else "OFS"][int(y) * 4 + int(q)] = float(ni)
    for code, y, q, old_value, fixed_at in conn.execute(
            "SELECT stock_code,year,quarter,old_value,fixed_at FROM financial_fix_log "
            "WHERE field_name='net_income' AND old_value IS NOT NULL").fetchall():
        if code is not None and y is not None and q is not None:
            value_history.setdefault((str(code), int(y), int(q)), []).append((float(old_value), fixed_at))
    lastyq = conn.execute("SELECT year, quarter FROM valuation_history WHERE per_ttm IS NOT NULL ORDER BY year DESC, quarter DESC LIMIT 1").fetchone()
    bad_rows, bad_row_keys, info_rows, checked = [], set(), [], 0
    classifications = {"ok": 0, "proven_restatement": 0, "unproven_no_history": 0,
                       "true_mismatch": 0, "missing_quarters": 0}
    failed_latest, failed_historical = 0, 0
    for code, y, q, ttm, basis, valuation_updated_at in conn.execute(
            "SELECT stock_code, year, quarter, ttm_net_income, ttm_basis, updated_at FROM valuation_history WHERE per_ttm IS NOT NULL AND year >= ?",
            (int(lastyq[0]) - 1 if lastyq else 2025,)).fetchall():
        checked += 1
        k = int(y) * 4 + int(q)
        qs = fdq.get(code, {}).get(basis or "", {})
        keys = [k - i for i in range(4)]
        if not basis or not all(key in qs for key in keys):
            bad_rows.append(code)
            bad_row_keys.add((str(code), int(y), int(q)))
            classifications["missing_quarters"] += 1
            continue
        history_old_values = []
        for key in keys:
            hist_y, hist_q = divmod(key - 1, 4)
            history_old_values.append([old for old, fixed_at in value_history.get((str(code), hist_y, hist_q + 1), [])
                                       if valuation_updated_at is not None and fixed_at is not None and str(fixed_at) > str(valuation_updated_at)])
        classification = classify_ttm_consistency(ttm, [qs[key] for key in keys], history_old_values)
        classifications[classification] += 1
        if classification == "proven_restatement":
            info_rows.append(code)
        elif classification != "ok":
            bad_rows.append(code)
            bad_row_keys.add((str(code), int(y), int(q)))
    latest_rows = conn.execute("""SELECT stock_code, MAX(year * 4 + quarter)
        FROM valuation_history WHERE per_ttm IS NOT NULL GROUP BY stock_code""").fetchall()
    latest_by_code = {str(code): int(qi) for code, qi in latest_rows}
    for code, y, q, ttm, basis, updated_at in conn.execute(
            "SELECT stock_code, year, quarter, ttm_net_income, ttm_basis, updated_at FROM valuation_history WHERE per_ttm IS NOT NULL AND year >= ?",
            (int(lastyq[0]) - 1 if lastyq else 2025,)).fetchall():
        if (str(code), int(y), int(q)) in bad_row_keys:
            if int(y) * 4 + int(q) == latest_by_code.get(str(code)):
                failed_latest += 1
            else:
                failed_historical += 1
    r = conn.execute("""WITH q AS (SELECT stock_code, year*4+quarter AS qi, report_type FROM financial_data
        WHERE is_annual IS FALSE AND quarter BETWEEN 1 AND 4 AND net_income IS NOT NULL),
      pref AS (SELECT stock_code, qi, CASE WHEN bool_or(report_type='CFS') THEN 'CFS' ELSE min(report_type) END AS rt FROM q GROUP BY 1,2),
      lastq AS (SELECT stock_code, qi, rt, ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY qi DESC) rn FROM pref)
      SELECT count(*) FILTER (WHERE mixed), count(*) FROM (SELECT stock_code, count(DISTINCT rt) > 1 AS mixed FROM lastq WHERE rn<=4 GROUP BY 1) s""").fetchone()
    results.append(("cfs_ofs_mixed_ttm", "fail" if bad_rows else "ok", float(len(bad_rows)), 0.0,
                    json.dumps({"inconsistent_ttm_rows": len(bad_rows), "proven_restatement_info": len(info_rows), "checked": checked,
                                "classifications": classifications, "failing_latest_valuation_rows": failed_latest,
                                "failing_historical_valuation_rows": failed_historical, "examples": bad_rows[:5],
                                "info_stocks_mixing_in_latest_4q": f"{r[0]}/{r[1]}"}, ensure_ascii=False)))

    # snapshot_lookahead (V3)
    look_detail, look_status, look_value = {}, "ok", 0.0
    yq = conn.execute("SELECT MAX(snapshot_date) FROM strategy_feature_snapshot WHERE snapshot_date IN "
                      "(SELECT period_end::text FROM valuation_history WHERE per IS NOT NULL)").fetchone()
    if yq and yq[0]:
        r = conn.execute("""SELECT count(*) FILTER (WHERE abs(a.per - v.per) <= abs(v.per) * 1e-4), count(*)
            FROM strategy_feature_snapshot a JOIN valuation_history v ON v.stock_code=a.stock_code AND v.period_end::text=a.snapshot_date
            WHERE a.snapshot_date=? AND a.per IS NOT NULL AND v.per IS NOT NULL""", (yq[0],)).fetchone()
        share = float(r[0]) / max(float(r[1]), 1) * 100
        look_detail["same_quarter_match"] = f"{r[0]}/{r[1]} at {yq[0]} ({share:.2f}%)"
        look_value = share
        if share > 1:
            look_status = "fail"
    import random
    random.seed(11)
    pit_filing_dates = load_pit_filing_dates(conn)
    sample = conn.execute("""SELECT stock_code, snapshot_date, market_cap_억, per FROM strategy_feature_snapshot
        WHERE per IS NOT NULL AND market_cap_억 > 0 AND snapshot_date >= ? ORDER BY snapshot_date DESC LIMIT 4000""",
        ((date.today() - timedelta(days=400)).isoformat(),)).fetchall()
    sample = random.sample(sample, min(400, len(sample)))
    viol, tested = [], 0
    for code, sd, mc, per in sample:
        implied = float(mc) * 1e8 / float(per)
        sdt = date.fromisoformat(str(sd)[:10])
        match_ok = match_future = False
        for basis, qs in (fdq.get(code) or {}).items():
            for qi in list(qs):
                if not all((qi - i) in qs for i in range(4)):
                    continue
                if abs(sum(qs[qi - i] for i in range(4)) - implied) > abs(implied) * 0.03:
                    continue
                yy, qq0 = divmod(qi - 1, 4)
                qq = qq0 + 1
                avail = filing_available_date(code, yy, qq, basis, pit_filing_dates, conn)
                if avail <= sdt:
                    match_ok = True
                else:
                    match_future = True
        tested += 1
        if match_future and not match_ok:
            viol.append((code, str(sd)[:10]))
    look_detail["filing_lag_violations"] = f"{len(viol)}/{tested} sampled rows (examples {viol[:3]})"
    if viol:
        look_status = "fail"
        look_value = max(look_value, float(len(viol)))
    results.append(("snapshot_lookahead", look_status, round(look_value, 2), 1.0, json.dumps(look_detail, ensure_ascii=False)))

    # unit_inversion (V4) — classify each flagged stock instead of just counting
    flagged = conn.execute("""SELECT u.stock_code, u.stock_name, u.close, u.shares_issued, u.market_cap, u.base_date::text,
        u.market_cap*1e8/(u.close*u.shares_issued) AS ratio,
        (SELECT p.close FROM price_history p WHERE p.stock_code=u.stock_code AND p.close>0 ORDER BY p.date DESC LIMIT 1) AS px_now
        FROM stock_universe u WHERE u.base_date=(SELECT max(base_date) FROM stock_universe) AND u.shares_issued>0 AND u.close>0 AND u.market_cap>0
          AND (u.market_cap*1e8/(u.close*u.shares_issued) > 5 OR u.market_cap*1e8/(u.close*u.shares_issued) < 0.2)""").fetchall()
    total_u = conn.execute("SELECT count(*) FROM stock_universe WHERE base_date=(SELECT max(base_date) FROM stock_universe) AND shares_issued>0 AND close>0 AND market_cap>0").fetchone()[0]
    stale, real = [], []
    for code, name, cl, shs, mc, bd, ratio, px_now in flagged:
        move = (float(px_now) / float(cl)) if (px_now and cl) else None
        if move is not None and (move >= 3 or move <= 1 / 3):
            cause = "post-base_date reverse split (price x%.1f)" % move if move >= 3 else "liquidation-trading crash (price x%.3f)" % move
            stale.append({"code": code, "name": name, "ratio": round(float(ratio), 3), "cause": cause})
        else:
            real.append({"code": code, "name": name, "ratio": round(float(ratio), 3)})
    results.append(("unit_inversion", "fail" if len(real) / max(total_u, 1) * 100 > 0.5 or len(real) > 5 else ("warn" if real else "ok"), float(len(real)), 5.0,
                    json.dumps({"flagged": len(flagged), "stale_universe_rows": stale, "real_unit_inversions": real}, ensure_ascii=False)))
    age = conn.execute("SELECT (CURRENT_DATE - max(base_date)::date) FROM stock_universe").fetchone()[0]
    results.append(("universe_fresh", "fail" if age and age > 10 else ("warn" if age and age > 5 else "ok"), float(age or 0), 5.0,
                    f"stock_universe max base_date is {age} days old (collector stalled since 2026-09-04; splits/liquidations after that date leave stale rows)"))

    # date_format
    bad_all, detail = 0, {}
    since = (date.today() - timedelta(days=30)).isoformat()
    for t, col, rx in DATE_COLS:
        try:
            recent_cond = {"price_history": f"date >= '{since}'", "valuation_history": "year >= 2025", "strategy_feature_snapshot": "1=1",
                           "short_sell_daily": f"bas_dt >= '{since.replace('-', '')}'", "kiwoom_credit_balance": f"dt >= '{since.replace('-', '')}'"}[t]
            vals = conn.execute(f"SELECT CAST({col} AS TEXT) FROM {t} WHERE {recent_cond} LIMIT 20000").fetchall()
            bad = sum(1 for (v,) in vals if v is None or not re.match(rx, str(v)))
            detail[f"{t}.{col}"] = f"{bad}/{len(vals)}"
            bad_all += bad
        except Exception as exc:  # noqa: BLE001
            detail[f"{t}.{col}"] = f"error {str(exc)[:60]}"
            conn.rollback()
    results.append(("date_format", "fail" if bad_all else "ok", float(bad_all), 0.0, json.dumps(detail, ensure_ascii=False)))

    # close_verify_fresh: judged by close_verify_policy (reference_kind provenance), not by the newest row's status alone
    rows_cv = fetch_close_verify_rows(conn, limit=50)
    verdict = policy.evaluate_close_verify_fresh(rows_cv, now=datetime.now())
    verdict = ({**verdict, "recheck_attempts": [], "recheck_readonly": True,
                "recheck_writes_persisted": 0, "recheck_skipped": "--no-write"}
               if args.no_write else recheck_and_reevaluate(conn, verdict))
    detail_cv = {k: verdict.get(k) for k in ("verdict", "reason", "trade_date", "reference_kind", "provenance", "close_mismatch", "compared",
                                              "last_finalizable_day", "recheck_attempts", "recheck_readonly", "freshness_verdict_shadowed")
                 if verdict.get(k) is not None}
    detail_cv["provenance_counts"] = policy.provenance_summary(rows_cv)
    age_cv = verdict.get("age_days")
    results.append(("close_verify_fresh", close_verify_status(verdict), float(age_cv) if age_cv is not None else None,
                    float(policy.CLOSE_VERIFY_MAX_AGE_DAYS), json.dumps(detail_cv, ensure_ascii=False, default=str)))

    # unexplained_jump: last 10 days, close-to-close move beyond the KRX daily limit (>=31%) that price_jump_audit has not classified.
    # (integer ratios such as x10/x5/x2 are the typical signature of a mixed-basis batch like the 2026-07-12 SQLite incident)
    try:
        jr = conn.execute("""
            WITH x AS (SELECT stock_code, date, close, LAG(close) OVER (PARTITION BY stock_code ORDER BY date) pc
                       FROM price_history WHERE date >= (CURRENT_DATE - 20)::text)
            SELECT stock_code, date, close, pc FROM x
            WHERE pc > 0 AND close > 0 AND date >= (CURRENT_DATE - 10)::text AND (close/pc >= 1.31 OR close/pc <= 0.69)
              AND NOT EXISTS (SELECT 1 FROM price_jump_audit a WHERE a.stock_code=x.stock_code AND CAST(a.event_date AS TEXT) LIKE x.date || '%')
        """).fetchall()
        integer_like = [r for r in jr if abs((r[2] / r[3]) - round(r[2] / r[3])) < 0.02 or abs((r[3] / r[2]) - round(r[3] / r[2])) < 0.02]
        det = "; ".join(f"{r[0]} {r[1]} {r[3]:.0f}->{r[2]:.0f}" for r in jr[:15])
        results.append(("unexplained_jump", "fail" if integer_like else ("warn" if jr else "ok"), float(len(jr)), 0.0,
                        f"{len(jr)} unaudited >=31% moves (integer-ratio {len(integer_like)}): {det}"))
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        results.append(("unexplained_jump", "warn", None, 0.0, f"check error {str(exc)[:80]}"))

    # ingestion_quarantine_recent: KR rows the ingestion gate rejected in the last 2 days (excluding harmless duplicate-date batches).
    # A burst (> 50 stocks) means a collector is sending a different price basis -> warn; the list is what a reviewer should exclude from candidates.
    try:
        qr = conn.execute("SELECT stock_code, COUNT(*), MIN(reason) FROM price_ingestion_quarantine WHERE substr(created_at,1,10) >= (CURRENT_DATE - 2)::text "
                          "AND reason <> 'duplicate_input_dates' AND stock_code ~ '^[0-9A-Z]{6}$' GROUP BY stock_code ORDER BY 2 DESC").fetchall()
        results.append(("ingestion_quarantine_recent", "warn" if len(qr) > 50 else "ok", float(len(qr)), 50.0,
                        f"{len(qr)} KR stocks with rejected ingestion rows in 2d: " + ", ".join(f"{r[0]}({r[1]},{r[2]})" for r in qr[:12])))
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        results.append(("ingestion_quarantine_recent", "warn", None, 50.0, f"check error {str(exc)[:80]}"))

    fails = []
    for name, status, value, thr, det in results:
        if not args.no_write:
            conn.execute("INSERT INTO data_contract_check_log(check_date,check_name,status,value,threshold,detail) VALUES(?,?,?,?,?,?) "
                         "ON CONFLICT (check_date,check_name) DO UPDATE SET status=excluded.status, value=excluded.value, threshold=excluded.threshold, detail=excluded.detail, created_at=now()",
                         (today, name, status, value, thr, det if name == "default_missing" else det[:4000]))
        print(f"{name:20s} {status:5s} value={value} thr={thr} {det[:110]}")
        if status == "fail":
            fails.append(f"{name}={value} (임계 {thr})")
            if not args.no_write:
                conn.execute("INSERT INTO data_fix_log(table_name, scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(?,?,?,?,?,?,?,?)",
                             ("data_contract_check_log", f"contract audit FAIL: {name}", int(value or 0), "audit_failure (no data changed)", det[:200], "alerted",
                              "data_contract_audit_20260925.py", f"contract_audit_{datetime.now():%Y%m%d_%H%M%S}"))
    if not args.no_write:
        conn.commit()
    if fails and not args.no_write:
        try:
            import notifier
            notifier.send("⚠️ 데이터 계약 점검 실패: " + "; ".join(fails),
                          key=contract_alert_key([r[0] for r in results if r[1] == "fail"], date.today()))
        except Exception as exc:  # noqa: BLE001
            print("alert failed:", exc, file=sys.stderr)
    return 2 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
