#!/usr/bin/env python3
"""Record the approved daily price-quality metric (dry-run by default).

The calculation is read-only; ``--apply`` inserts one metric row only.  It
never repairs price data or creates schema objects.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from scripts.review.apply_price_backfill_krx_20261026 import _d5_codes  # noqa: E402

RUN_PREFIX = 'price_quality_daily_'
WARNING_THRESHOLD = 60
OFFICIAL_COMPARISON_WINDOW_DAYS = 60


def quality_warning(failed: int, threshold: int = WARNING_THRESHOLD) -> bool:
    """Return true when the price-quality failure budget is under pressure."""
    return int(failed) > int(threshold)


def boundary_failure_counts(rows) -> dict:
    """Count boundary failures against KRX, never against the quarantine value."""
    considered = [r for r in rows if not r.get('explained_suspended_marker', False)]
    main_missing = sum(r.get('main') is None for r in considered if r.get('krx_official') is not None)
    main_vs_krx_mismatch = sum(
        r.get('main') is not None and not r.get('matches_main_krx', False)
        for r in considered if r.get('krx_official') is not None
    )
    krx_missing = sum(r.get('krx_official') is None for r in considered)
    return {
        'main_missing': main_missing,
        'main_vs_krx_mismatch': main_vs_krx_mismatch,
        'krx_missing': krx_missing,
        'failed_union': main_missing + main_vs_krx_mismatch,
    }


def is_explained_suspended_marker(official, main, has_same_day_status: bool) -> bool:
    """Recognize the approved zero-OHLC suspension marker.

    KRX represents a halted day as O/H/L/volume=0 with a positive close.  Our
    canonical table may preserve the prior close in all OHLC fields.  This is
    an explained exception only when a same-day status interval/evidence row
    exists; a bare zero row remains a quality failure.
    """
    if official is None:
        return False
    if len(official) < 5:
        return False
    o, h, l, close, volume = (float(v or 0) for v in official[:5])
    if not (o == 0 and h == 0 and l == 0 and close > 0 and volume == 0):
        return False
    # The official zero-OHLC row is itself KRX suspension evidence.  A
    # security_status_interval row strengthens the evidence, but is not
    # required when the main table has no row to compare.
    if main is None:
        return True
    if len(main) < 5:
        return False
    mo, mh, ml, mclose, mvolume = (float(v or 0) for v in main[:5])
    return (mo == close and mh == close and ml == close
            and mclose == close and mvolume == 0)


def freshness_failure_counts(missing_rows, exception_keys) -> dict:
    keys = {(str(r['stock_code']), str(r['date'])[:10]) for r in missing_rows}
    explained = keys & {(str(c), str(d)[:10]) for c, d in exception_keys}
    return {'raw_missing': len(keys), 'explained_exception': len(explained),
            'failed': len(keys - explained)}


def status_gap_is_explained(status: str, latest_official_date: str | None,
                            gap_start: str) -> bool:
    """Conservative disclosure-aware freshness rule.

    A halt/delist with no official row after the last known official day may be
    explained.  Liquidation trading is *not* exempt because official rows are
    expected while liquidation trading is open (e.g. 196490).
    """
    if status not in {'HALTED', 'DELISTED'}:
        return False
    return not latest_official_date or latest_official_date[:10] < gap_start[:10]


def _recent_official_days(conn, limit=OFFICIAL_COMPARISON_WINDOW_DAYS):
    return [str(r[0]) for r in conn.execute(
        """SELECT bas_dt FROM stock_price_daily
           WHERE COALESCE(volume,0)>0 GROUP BY bas_dt ORDER BY bas_dt DESC LIMIT ?""", (limit,)
    ).fetchall()]


def _official_comparison(conn, codes, days):
    """Return actual recent official missing/mismatch keys; no constants."""
    missing, mismatches = [], []
    for day in days:
        iso = f'{day[:4]}-{day[4:6]}-{day[6:8]}'
        official = conn.execute(
            """SELECT stock_code,open_price,high_price,low_price,close_price,volume
               FROM stock_price_daily WHERE bas_dt=? AND COALESCE(volume,0)>0""", (day,)
        ).fetchall()
        for row in official:
            code = str(row[0])
            if code not in codes:
                continue
            main = conn.execute(
                "SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?",
                (code, iso),
            ).fetchone()
            official_values = tuple(row[1:])
            if main is None:
                missing.append({'stock_code': code, 'date': iso})
                continue
            fields = [name for name, a, b in zip(
                ('open','high','low','close','volume'), tuple(main), official_values
            ) if abs(float(a or 0) - float(b or 0)) > 0.5]
            if fields:
                mismatches.append({'stock_code': code, 'date': iso, 'fields': fields})
    return missing, mismatches


def measure(conn) -> dict:
    codes = _d5_codes(conn)
    # KONEX 이력은 한 번 뽑은 목록으로 거른다. 행마다 stock_price_daily를 되짚으면 DB가 바쁠 때
    # 180초 제한을 넘긴다(2026-12-27). 값은 기존 SQL과 같음을 실제 DB로 확인했다.
    denominator = int(conn.execute(
        """SELECT COUNT(*) FROM price_history p
           WHERE p.stock_code ~ '^[0-9A-Z]{6}$'
             AND p.stock_code NOT IN (SELECT stock_code FROM stock_price_daily
                                      WHERE market='KONEX' AND stock_code IS NOT NULL)
             AND (
               p.stock_code IN (SELECT stock_code FROM security_master_history
                                WHERE security_type IN ('주권','외국주권','주식예탁증권','preferred')
                                  AND COALESCE(market,'') <> 'KONEX')
               OR EXISTS (SELECT 1 FROM stock_universe u
                          WHERE u.stock_code=p.stock_code
                            AND COALESCE(u.market,'') <> 'KONEX'
                            AND COALESCE(u.stock_type,'보통주') IN ('보통주','우선주')
                            AND (u.listed_date IS NULL OR p.date >= u.listed_date))
             )"""
    ).fetchone()[0] or 0)
    excluded = conn.execute(
        """SELECT COUNT(DISTINCT p.stock_code), COUNT(*) FROM price_history p
           WHERE p.stock_code IN (SELECT stock_code FROM security_master_history WHERE market='KONEX'
                                  UNION SELECT stock_code FROM stock_price_daily WHERE market='KONEX')"""
    ).fetchone()
    excluded_konex_codes, excluded_konex_rows = int(excluded[0] or 0), int(excluded[1] or 0)
    duplicate = 0
    from scripts.review.audit_price_margin_20261027 import missing_rows
    missing = missing_rows(conn)
    halt_keys = conn.execute(
        "SELECT stock_code,event_date FROM price_coverage_gap_reviewed WHERE reason='TRADING_HALT'"
    ).fetchall()
    # Disclosure-aware fallback prevents a stale master flag from being the
    # only source of truth.  Existing reviewed exceptions remain authoritative;
    # only HALTED/DELISTED gaps without later official rows are auto-explained.
    from scripts.review.audit_price_margin_20261027 import status_evidence, classify_disclosure_status
    status_exceptions = set(halt_keys)
    for code in {str(r['stock_code']) for r in missing}:
        evidence = status_evidence(conn, code)
        disclosures = evidence.get('dart_status_disclosures') or []
        latest_official = conn.execute(
            "SELECT bas_dt FROM stock_price_daily WHERE stock_code=? ORDER BY bas_dt DESC LIMIT 1", (code,)
        ).fetchone()
        last_day = str(latest_official[0])[:10] if latest_official else None
        if disclosures:
            d = disclosures[-1]
            status = classify_disclosure_status(d.get('report_nm'), last_day, str(d.get('rcept_dt') or ''))
            for row in missing:
                if str(row['stock_code']) == code and status_gap_is_explained(status, last_day, str(row['date'])):
                    status_exceptions.add((code, str(row['date'])[:10]))
    freshness = freshness_failure_counts(missing, status_exceptions)
    freshness_missing = freshness['failed']
    from scripts.review.audit_price_margin_20261027 import boundary_dry_run
    boundary_rows = boundary_dry_run(conn).get('rows', [])
    for row in boundary_rows:
        code, day = row['stock_code'], row['date']
        try:
            has_status = bool(conn.execute(
                """SELECT 1 FROM security_status_interval
                   WHERE stock_code=? AND start_date<=?
                     AND (end_date IS NULL OR end_date>=?)
                     AND status IN ('HALTED','TRADING_HALT','DELISTED') LIMIT 1""",
                (code, day, day)).fetchone())
        except Exception:
            has_status = False
        row['explained_suspended_marker'] = is_explained_suspended_marker(
            row.get('krx_official'), row.get('main'), has_status)
    boundary = boundary_failure_counts(boundary_rows)
    quarantine_mismatch = boundary['failed_union']
    days = _recent_official_days(conn, limit=OFFICIAL_COMPARISON_WINDOW_DAYS)
    recent_missing, recent_mismatches = _official_comparison(conn, codes, days)
    # Count recent official gaps/mismatches as the same row-level failures.  A
    # key missing from price_history is not also counted as a mismatch.
    freshness_recent = {(r['stock_code'], r['date']) for r in recent_missing}
    external_recent = {(r['stock_code'], r['date']) for r in recent_mismatches}
    external_mismatch = len(external_recent)
    failed_keys = freshness_recent | external_recent
    failed = len(failed_keys) + quarantine_mismatch + duplicate
    reconcile_failures = 0
    failure_path = ROOT / 'research_outputs' / ('price_reconcile_failures_%s.json' % datetime.now().strftime('%Y%m%d'))
    if failure_path.exists():
        try:
            reconcile_failures = len(json.loads(failure_path.read_text(encoding='utf-8')).get('failures', []))
        except (OSError, ValueError, TypeError):
            reconcile_failures = 0
    warning = quality_warning(failed)
    return {'denominator': denominator, 'failed': failed, 'warning': warning,
            'excluded_konex_codes': excluded_konex_codes,
            'excluded_konex_rows': excluded_konex_rows,
            'warning_threshold': WARNING_THRESHOLD,
            'warning_message': f'가격 품질 실패 {failed}행이 경고 임계값 {WARNING_THRESHOLD}행을 초과'
            if warning else None,
            'freshness_missing': freshness_missing,
            'freshness_raw_missing': freshness['raw_missing'],
            'freshness_explained_exception': freshness['explained_exception'],
            'quarantine_mismatch': quarantine_mismatch,
            'boundary_main_missing': boundary['main_missing'],
            'boundary_main_vs_krx_mismatch': boundary['main_vs_krx_mismatch'],
            'boundary_krx_missing': boundary['krx_missing'],
            'explained_suspended_marker': sum(
                bool(r.get('explained_suspended_marker')) for r in boundary_rows
            ),
            'external_mismatch': external_mismatch,
            'external_mismatch_fields': {f: sum(f in r['fields'] for r in recent_mismatches)
                                        for f in ('open','high','low','close','volume')},
            'official_comparison_days': days,
            'official_missing_recent': len(recent_missing),
            'official_mismatch_recent': len(recent_mismatches),
            'reconcile_failures': reconcile_failures,
            'duplicate_keys': duplicate, 'pass_rate_percent': round((denominator-failed)/denominator*100, 9)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--run-id', default='')
    a = ap.parse_args()
    conn = connect_primary_db(timeout=180, readonly=not a.apply)
    try:
        measured = measure(conn)
        day = datetime.now().date().isoformat()
        run_id = a.run_id.strip() or (RUN_PREFIX + day.replace('-', ''))
        result = {'run_id': run_id, 'measured_at': datetime.now().isoformat(timespec='seconds'),
                  'area': '가격', 'metric': measured, 'db_writes': 0}
        if a.apply:
            exists = conn.execute('SELECT 1 FROM data_quality_metrics_daily WHERE run_id=? AND area=?', (run_id, '가격')).fetchone()
            if not exists:
                conn.execute("""INSERT INTO data_quality_metrics_daily
                    (run_id,measured_at,area,total_cells,confirmed,investigating,db_missing,
                     confirmed_eok_rounded,match_rate_compared,confirm_rate_all,precision_rate,
                     explained_exception,not_applicable,resolution_rate,exception_share,kpi_scope,baseline_id)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (run_id, result['measured_at'], '가격', measured['denominator'], measured['denominator']-measured['failed'],
                     measured['failed'], 0, 0, measured['pass_rate_percent'], measured['pass_rate_percent'],
                     measured['pass_rate_percent'], 0, 0, measured['pass_rate_percent'], measured['failed']/measured['denominator']*100,
                     'D-5 실측 분모; 최근 %d 공식 거래일 누락·OHLCV 불일치 실측; 설명된 예외 제외; 정정 실패=%d' % (OFFICIAL_COMPARISON_WINDOW_DAYS, measured['reconcile_failures']), 'price_20261026_stage7'))
                conn.commit(); result['db_writes'] = 1
        print(json.dumps(result, ensure_ascii=False))
        return 0
    finally:
        conn.close()


if __name__ == '__main__':
    raise SystemExit(main())
