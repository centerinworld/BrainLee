#!/usr/bin/env python3
"""KRX 공식 stock_price_daily -> price_history 204행 보강 계획/적용기.

기본은 읽기 전용 dry-run이다. ``--apply``는 명시적 ``--approval-ref``가
필요하며, 트랜잭션 advisory lock·백업·data_fix_log·전수 readback을 모두
통과해야 커밋한다. 대상은 2026-09-21~10-23의 14개 갱신중단 종목 중
stock_price_daily에 있고 price_history에 없는 공식 행이다.
"""
import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

TARGET_CODES = (
    "002630", "004920", "007110", "051980", "084180", "084650", "084680",
    "109070", "154040", "196490", "208860", "225190", "378800", "469750",
)
APPROVAL_REF = "user_approved_20261026_price_backfill_krx204"
OFFICIAL_FILL_APPROVAL_REF = "user_approved_20261028_price_official_fill"
LIQUIDATION_PATTERN_EXTEND_APPROVAL_REF = "user_approved_20261029_liquidation_pattern_extend"
VOLUME_MISMATCH_APPROVAL_REF = "user_approved_20261029_price_volume_mismatch57"
CURRENT_FILL_VOLUME_APPROVAL_REF = "user_approved_20261029_price_fill52_volume57"
SPAC_INCLUDE_APPROVAL_REF = "user_approved_20261029_spac_include"


def _overlap_matches(overlap):
    from price_integrity import suspension_marker_equivalent
    return bool(overlap) and all(
        bool(x.get("match")) or suspension_marker_equivalent(x.get("official"), x.get("existing"))
        for x in overlap
    )


def _base_price_reset_on(conn, code, day):
    """Return whether an approved BASE_PRICE_RESET event covers ``day``."""
    try:
        return bool(conn.execute(
            """SELECT 1 FROM security_status_interval
               WHERE stock_code=? AND status='BASE_PRICE_RESET'
                 AND start_date<=? AND (end_date IS NULL OR end_date>=?)
               LIMIT 1""", (code, str(day)[:10], str(day)[:10])).fetchone())
    except Exception:
        return False


def _liquidation_trading_on(conn, code, day):
    try:
        return bool(conn.execute(
            """SELECT 1 FROM security_status_interval
               WHERE stock_code=? AND status='LIQUIDATION_TRADING'
                 AND start_date<=? AND (end_date IS NULL OR end_date>=?)
               LIMIT 1""", (code, str(day)[:10], str(day)[:10])).fetchone())
    except Exception:
        return False


def _initial_official_series_on(conn, code, day):
    """Allow a first official series when no prior canonical row exists."""
    prior = conn.execute("SELECT 1 FROM price_history WHERE stock_code=? AND date<? LIMIT 1",
                         (code, f"{str(day)[:4]}-{str(day)[4:6]}-{str(day)[6:8]}" if len(str(day)) >= 8 else str(day))).fetchone()
    if prior:
        return False
    first = conn.execute(
        "SELECT MIN(bas_dt) FROM stock_price_daily WHERE stock_code=? AND COALESCE(volume,0)>0 AND close_price>0",
        (code,),
    ).fetchone()
    return bool(first and first[0] and str(first[0]) <= str(day)[:8])


def _plan(conn):
    rows = []
    for code in TARGET_CODES:
        last = conn.execute("SELECT MAX(date) FROM price_history WHERE stock_code=?", (code,)).fetchone()[0]
        official = conn.execute(
            """SELECT s.bas_dt, s.open_price, s.high_price, s.low_price,
                      s.close_price, s.volume, s.trade_amt
                 FROM stock_price_daily s
                WHERE s.stock_code=? AND s.bas_dt>? AND s.close_price>0
                  AND NOT EXISTS (
                      SELECT 1 FROM price_history p
                       WHERE p.stock_code=s.stock_code
                         AND p.date=substr(s.bas_dt,1,4)||'-'||substr(s.bas_dt,5,2)||'-'||substr(s.bas_dt,7,2))
                ORDER BY s.bas_dt""", (code, (last or "00000000").replace("-", "")),
        ).fetchall()
        missing = []
        for r in official:
            day = str(r[0])[:4] + "-" + str(r[0])[4:6] + "-" + str(r[0])[6:8]
            missing.append({
                "stock_code": code, "date": day, "bas_dt": str(r[0]),
                "open": r[1], "high": r[2], "low": r[3], "close": r[4],
                "volume": r[5], "trade_amount": r[6], "action": "INSERT",
            })
        if not missing:
            continue
        first = min(r["bas_dt"] for r in missing)
        overlap = conn.execute("""SELECT s.bas_dt,s.open_price,s.high_price,s.low_price,s.close_price,s.volume,s.trade_amt
          FROM stock_price_daily s WHERE s.stock_code=? AND s.bas_dt<? AND s.close_price>0
            AND EXISTS (SELECT 1 FROM price_history p WHERE p.stock_code=s.stock_code
                       AND p.date=substr(s.bas_dt,1,4)||'-'||substr(s.bas_dt,5,2)||'-'||substr(s.bas_dt,7,2))
          ORDER BY s.bas_dt DESC LIMIT 5""", (code, first)).fetchall()
        overlap_rows = []
        overlap_ok = True
        for r in overlap:
            day = str(r[0])[:4] + "-" + str(r[0])[4:6] + "-" + str(r[0])[6:8]
            official_values = [r[1],r[2],r[3],r[4],r[5]]
            existing = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (code,day)).fetchone()
            from price_integrity import suspension_marker_equivalent
            same = (existing is not None and all(abs(float(a or 0)-float(b or 0)) <= 0.5 for a,b in zip(existing,official_values)))
            same = same or suspension_marker_equivalent(official_values, existing)
            overlap_ok = overlap_ok and same
            overlap_rows.append({"date":day,"official":official_values,"existing":list(existing) if existing else None,"match":same})
        for r in missing:
            r["overlap"] = overlap_rows
            r["overlap_ok"] = _overlap_matches(overlap_rows) if overlap_rows else False
            r["preview_status"] = "overlap_match" if overlap_ok else "overlap_basis_mismatch"
            rows.append(r)
    return rows


def _write_plan(rows, path):
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "generated_at": datetime.now().astimezone().isoformat(),
        "source": "stock_price_daily(KRX official)", "rows": rows,
        "row_count": len(rows), "pass_preview": sum(r.get("preview_status") == "overlap_match" for r in rows),
        "rejected_preview": sum(r.get("preview_status") != "overlap_match" for r in rows), "db_write_statements": 0,
    }, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return path


def _gate_one(conn, row):
    """Run the normal integrity gate; never set the basis guard directly."""
    from price_integrity import gate_price_batch
    if _is_suspended_zero_ohlc(row):
        return False, "suspended_zero_ohlc"
    if not row.get("overlap") and _initial_official_series_on(conn, row["stock_code"], row["bas_dt"]):
        return True, None
    batch = [(x["date"], *x["official"],) for x in row.get("overlap", [])]
    batch += [(row["date"], row["open"], row["high"], row["low"], row["close"], row["volume"])]
    ok = gate_price_batch(conn, row["stock_code"], batch, "stock_price_daily_krx_official", today=datetime.now().date().isoformat(), provisional_days=0)
    return bool(ok), None if ok else "price_integrity_gate_rejected"


def _series_gate(conn, rows):
    """Gate one coherent official series per stock, not each gap row alone.

    Applying a multi-day gap one row at a time can make an otherwise coherent
    KRX series fail at the artificial seam between two missing rows.  The
    overlap rows remain the anchor; all candidate rows are then passed to the
    same integrity gate in date order.
    """
    if not rows:
        return True, None
    code = rows[0]["stock_code"]
    if all(_is_suspended_zero_ohlc(row) for row in rows):
        return False, "suspended_zero_ohlc"
    overlap_by_date = {}
    for row in rows:
        for item in row.get("overlap", []):
            overlap_by_date[item["date"]] = item
    candidate_dates = {row["date"] for row in rows}
    if not overlap_by_date and _initial_official_series_on(conn, code, min(row["bas_dt"] for row in rows)):
        return True, None
    batch = [
        (day, *item["official"])
        for day, item in overlap_by_date.items()
        if day not in candidate_dates
    ]
    batch.extend(
        (row["date"], row["open"], row["high"], row["low"], row["close"], row["volume"])
        for row in rows
    )
    batch.sort(key=lambda item: item[0])
    from price_integrity import gate_price_batch
    ok = gate_price_batch(
        conn, code, batch, "stock_price_daily_krx_official",
        today=datetime.now().date().isoformat(), provisional_days=0,
    )
    return bool(ok), None if ok else "price_integrity_gate_rejected"


def _is_suspended_zero_ohlc(row):
    return any(float(row[k] or 0) == 0 for k in ("open", "high", "low")) and float(row["close"] or 0) > 0


def _should_write(old, row):
    return old is None and not _is_suspended_zero_ohlc(row)


def _should_write_audit(changed):
    return changed > 0


def _readback_ok(got, row):
    expected = tuple(row[k] for k in ("open", "high", "low", "close", "volume"))
    return got is not None and all(float(a or 0) == float(b or 0) for a, b in zip(got, expected))


def _d5_codes(conn):
    """KONEX 이력이 없는 주권·우선주 종목.

    KONEX 이력은 한 번에 뽑아 뺀다. 종목마다 stock_price_daily(945만 행)를 되짚으면
    DB가 바쁠 때 180초 제한을 넘겨 종가 정정까지 함께 롤백된다(2026-12-27)."""
    def codes(sql):
        return {str(r[0]) for r in conn.execute(sql).fetchall()}

    listed = codes(
        """SELECT DISTINCT stock_code FROM security_master_history
           WHERE security_type IN ('주권','외국주권','주식예탁증권','preferred')
             AND COALESCE(market,'') <> 'KONEX'"""
    ) | codes(
        """SELECT DISTINCT stock_code FROM stock_universe
           WHERE COALESCE(market,'') <> 'KONEX'
             AND COALESCE(stock_type,'보통주') IN ('보통주','우선주')"""
    )
    return listed - codes("SELECT DISTINCT stock_code FROM stock_price_daily WHERE market='KONEX'")


def _liquidation_codes(conn):
    """Approved liquidation intervals are eligible for official price repair."""
    return {str(r[0]) for r in conn.execute(
        """SELECT DISTINCT stock_code FROM security_status_interval
           WHERE status='LIQUIDATION_TRADING'"""
    ).fetchall()}


def _official_fill_plan(conn, days=None, stock_codes=None, stock_date_keys=None, lookback_days=10):
    """Plan official rows absent from price_history, with the normal overlap gate."""
    from price_integrity import suspension_marker_equivalent
    d5_codes = _d5_codes(conn)
    liquidation_codes = _liquidation_codes(conn)
    codes = d5_codes | liquidation_codes
    if stock_codes is not None:
        codes &= {str(code) for code in stock_codes}
    exact_keys = None
    if stock_date_keys is not None:
        exact_keys = {(str(code), str(day).replace('-', '')[:8]) for code, day in stock_date_keys}
    if days is None:
        if exact_keys is not None:
            # Exact-key callers must not silently fall back to the default
            # 10-day window; the key list is the authoritative date scope.
            days = sorted({day for _code, day in exact_keys}, reverse=True)
        else:
            days = [str(r[0]) for r in conn.execute(
                """SELECT bas_dt FROM stock_price_daily WHERE COALESCE(volume,0)>0
                   GROUP BY bas_dt ORDER BY bas_dt DESC LIMIT ?""", (int(lookback_days),)
            ).fetchall()]
    else:
        # Callers use ISO dates while stock_price_daily stores YYYYMMDD.
        days = [str(day).replace("-", "")[:8] for day in days]
    rows = []
    for day in days:
        official = conn.execute(
            """SELECT stock_code,open_price,high_price,low_price,close_price,volume,trade_amt
               FROM stock_price_daily WHERE bas_dt=? AND COALESCE(volume,0)>0 AND close_price>0""", (day,)
        ).fetchall()
        for r in official:
            code = str(r[0])
            if code not in codes:
                continue
            if code in d5_codes and conn.execute(
                """SELECT 1 FROM security_master_history
                   WHERE stock_code=? AND effective_to IS NULL AND is_tradable=0 LIMIT 1""", (code,)
            ).fetchone():
                continue
            iso = f"{str(day)[:4]}-{str(day)[4:6]}-{str(day)[6:8]}"
            if exact_keys is not None and (code, str(day)[:8]) not in exact_keys:
                continue
            if conn.execute("SELECT 1 FROM price_history WHERE stock_code=? AND date=?", (code, iso)).fetchone():
                continue
            if conn.execute(
                """SELECT 1 FROM security_status_interval
                   WHERE stock_code=? AND status IN ('HALTED','DELISTED')
                     AND start_date<=? AND (end_date IS NULL OR end_date>=?) LIMIT 1""", (code, iso, iso)
            ).fetchone():
                continue
            overlap = conn.execute(
                """SELECT bas_dt,open_price,high_price,low_price,close_price,volume
                   FROM stock_price_daily WHERE stock_code=? AND bas_dt<?
                     AND close_price>0
                     AND EXISTS (SELECT 1 FROM price_history p WHERE p.stock_code=stock_price_daily.stock_code
                                AND p.date=substr(stock_price_daily.bas_dt,1,4)||'-'||substr(stock_price_daily.bas_dt,5,2)||'-'||substr(stock_price_daily.bas_dt,7,2))
                   ORDER BY bas_dt DESC LIMIT 5""", (code, day)
            ).fetchall()
            overlap_rows = []
            for o in overlap:
                od = f"{str(o[0])[:4]}-{str(o[0])[4:6]}-{str(o[0])[6:8]}"
                existing = conn.execute(
                    "SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (code, od)
                ).fetchone()
                ov = list(o[1:])
                overlap_rows.append({"date": od, "official": ov,
                                     "existing": list(existing) if existing else None,
                                     "match": (existing is not None and all(abs(float(a or 0)-float(b or 0))<=0.5 for a,b in zip(existing,ov))) or
                                              suspension_marker_equivalent(ov, existing) or
                                              _base_price_reset_on(conn, code, od)})
            values = {"stock_code": code, "date": iso, "bas_dt": str(day),
                      "open": r[1], "high": r[2], "low": r[3], "close": r[4],
                      "volume": r[5], "trade_amount": r[6], "overlap": overlap_rows,
                      "official": [r[1], r[2], r[3], r[4], r[5]]}
            values["overlap_ok"] = _overlap_matches(overlap_rows)
            if not overlap_rows and _liquidation_trading_on(conn, code, iso):
                values["overlap_ok"] = True
            if not overlap_rows and _initial_official_series_on(conn, code, day):
                values["overlap_ok"] = True
            values["preview_status"] = "overlap_match" if values["overlap_ok"] else "overlap_basis_mismatch"
            rows.append(values)
    return rows


def fill_missing_from_official(conn, days=None, policy_ref=OFFICIAL_FILL_APPROVAL_REF, apply=False, stock_codes=None, stock_date_keys=None, lookback_days=10):
    """Fill D-5 rows absent from price_history; dry-run unless ``apply=True``."""
    rows = _official_fill_plan(conn, days, stock_codes=stock_codes, stock_date_keys=stock_date_keys, lookback_days=lookback_days)
    accepted = [r for r in rows if r["overlap_ok"] and not _is_suspended_zero_ohlc(r)]
    rejected = [r for r in rows if r not in accepted]
    if not apply:
        return {"planned": len(rows), "accepted": len(accepted), "rejected": len(rejected), "rows": rows}
    if policy_ref not in (OFFICIAL_FILL_APPROVAL_REF, LIQUIDATION_PATTERN_EXTEND_APPROVAL_REF,
                          CURRENT_FILL_VOLUME_APPROVAL_REF, SPAC_INCLUDE_APPROVAL_REF):
        raise ValueError("wrong official fill approval-ref")
    run_id = "price_official_fill_krx_20261028_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_official_fill_krx_20261028'))")
    changed = 0
    failures = []
    written = []
    series_gate = {}
    for code in sorted({r["stock_code"] for r in accepted}):
        code_rows = [r for r in accepted if r["stock_code"] == code]
        series_gate[code] = _series_gate(conn, code_rows)
    for r in accepted:
        if conn.execute("SELECT 1 FROM price_history WHERE stock_code=? AND date=?", (r["stock_code"], r["date"])).fetchone():
            continue
        accepted_by_gate, reason = series_gate[r["stock_code"]]
        if not accepted_by_gate:
            rejected.append({**r, "reject_reason": reason})
            continue
        conn.execute("SAVEPOINT official_fill_row")
        try:
            conn.execute("""INSERT INTO price_history_fix_backup
                (run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,
                 new_open,new_high,new_low,new_close,new_volume,reason,fixed_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (run_id,r["stock_code"],r["date"],None,None,None,None,None,
                r["open"],r["high"],r["low"],r["close"],r["volume"],"official missing fill; approval="+policy_ref,now))
            conn.execute("""INSERT INTO price_history(stock_code,date,open,high,low,close,volume,trade_amount)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(stock_code,date) DO NOTHING""",
                (r["stock_code"],r["date"],r["open"],r["high"],r["low"],r["close"],r["volume"],r["trade_amount"]))
            conn.execute("RELEASE SAVEPOINT official_fill_row")
            changed += 1
            written.append(r)
        except Exception as exc:
            conn.execute("ROLLBACK TO SAVEPOINT official_fill_row")
            conn.execute("RELEASE SAVEPOINT official_fill_row")
            failures.append({"stock_code": r["stock_code"], "date": r["date"],
                             "reason": "row_rollback", "error": str(exc), "fields": ["open", "high", "low", "close", "volume"]})
    if changed:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        conn.execute("""INSERT INTO data_fix_log
          (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
          VALUES (?,?,?,?,?,?,?,?,?)""", (now,"price_history","D-5 official stock_price_daily missing fill",changed,
          "official stock_price_daily -> absent price_history row; approval="+policy_ref,json.dumps({"planned":len(rows),"rejected":len(rejected)},ensure_ascii=False),
          "stock_price_daily",str(Path(__file__).relative_to(ROOT)),run_id))
    for r in written:
        got = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (r["stock_code"],r["date"])).fetchone()
        if not _readback_ok(got, r):
            failures.append({"stock_code": r["stock_code"], "date": r["date"],
                             "reason": "readback_mismatch", "error": "expected official values differ", "fields": ["open", "high", "low", "close", "volume"]})
    from scripts.review.apply_price_provisional_close_krx_20261026 import _record_reconcile_failures
    artifact = _record_reconcile_failures(failures)
    return {"run_id": run_id if changed else None, "planned": len(rows), "accepted": len(accepted),
            "changed": changed, "rejected": len(rejected), "rejected_rows": rejected,
            "reconcile_failures": len(failures),
            "failure_artifact": artifact}


def plan_official_volume_mismatches(conn, lookback_days=60, days=None, stock_codes=None):
    """Read-only plan for existing rows whose volume differs from KRX official."""
    codes = _d5_codes(conn) if stock_codes is None else {str(code) for code in stock_codes}
    if days is None:
        days = [str(r[0]) for r in conn.execute(
            """SELECT bas_dt FROM stock_price_daily WHERE COALESCE(volume,0)>0
               GROUP BY bas_dt ORDER BY bas_dt DESC LIMIT ?""", (int(lookback_days),)
        ).fetchall()]
    days = [str(day).replace('-', '')[:8] for day in days]
    out = []
    for day in days:
        iso = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
        for row in conn.execute(
            """SELECT s.stock_code,s.volume,p.volume
               FROM stock_price_daily s JOIN price_history p
                 ON p.stock_code=s.stock_code AND p.date=?
              WHERE s.bas_dt=? AND COALESCE(s.volume,0)>0
                AND s.stock_code IN ({})""".format(','.join('?' * len(codes))),
            (iso, day, *sorted(codes)),
        ).fetchall():
            official = float(row[1] or 0)
            existing = float(row[2] or 0)
            if abs(official - existing) > 0.5:
                out.append({'stock_code': str(row[0]), 'date': iso,
                            'old_volume': existing, 'official_volume': official,
                            'fields': ['volume'], 'source': 'stock_price_daily'})
    return out


def apply_official_volume_mismatches(conn, rows, approval_ref):
    """Apply only the reviewed volume field; never changes OHLC."""
    if approval_ref not in (VOLUME_MISMATCH_APPROVAL_REF, CURRENT_FILL_VOLUME_APPROVAL_REF):
        raise ValueError("wrong volume mismatch approval-ref")
    run_id = 'price_official_volume_mismatch_' + datetime.now().strftime('%Y%m%d_%H%M%S')
    now = datetime.now().isoformat(timespec='seconds')
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_official_volume_mismatch_20261029'))")
    changed = 0
    written = []
    for row in rows:
        current = conn.execute('SELECT volume FROM price_history WHERE stock_code=? AND date=?',
                               (row['stock_code'], row['date'])).fetchone()
        if current is None or abs(float(current[0] or 0) - float(row['official_volume'] or 0)) <= 0.5:
            continue
        conn.execute('''INSERT INTO price_history_fix_backup
            (run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,
             new_open,new_high,new_low,new_close,new_volume,reason,fixed_at)
            SELECT ?,stock_code,date,open,high,low,close,volume,
                   open,high,low,close,?, ?, ?
              FROM price_history WHERE stock_code=? AND date=?''',
                     (run_id, row['official_volume'], 'official KRX volume correction; approval='+approval_ref,
                      now, row['stock_code'], row['date']))
        conn.execute('UPDATE price_history SET volume=? WHERE stock_code=? AND date=?',
                     (row['official_volume'], row['stock_code'], row['date']))
        changed += 1
        written.append(row)
    if changed:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        conn.execute('''INSERT INTO data_fix_log
          (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
          VALUES (?,?,?,?,?,?,?,?,?)''',
          (now, 'price_history', 'official volume mismatch', changed,
           'KRX official volume overwrite; approval='+approval_ref,
           json.dumps({'planned': len(rows)}, ensure_ascii=False),
           'stock_price_daily', str(Path(__file__).relative_to(ROOT)), run_id))
    failures = []
    for row in written:
        got = conn.execute('SELECT volume FROM price_history WHERE stock_code=? AND date=?',
                           (row['stock_code'], row['date'])).fetchone()
        if got is None or abs(float(got[0] or 0) - float(row['official_volume'] or 0)) > 0.5:
            failures.append({'stock_code': row['stock_code'], 'date': row['date'],
                             'reason': 'readback_mismatch', 'fields': ['volume']})
    if failures:
        raise RuntimeError('official volume readback failed: ' + json.dumps(failures, ensure_ascii=False))
    return {'run_id': run_id if changed else None, 'planned': len(rows), 'changed': changed,
            'readback': len(written) - len(failures), 'readback_failures': len(failures)}


def apply_official_mismatch_plan(conn, plan_rows, approval_ref):
    """Apply explicitly reviewed non-provisional mismatches through the same gate."""
    if approval_ref not in ("user_approved_20261028_price_mismatch99", CURRENT_FILL_VOLUME_APPROVAL_REF):
        raise ValueError("wrong mismatch approval-ref")
    run_id = "price_official_mismatch_krx_20261028_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_official_mismatch_krx_20261028'))")
    changed = 0
    rejected = []
    for r in plan_rows:
        code, day = r["stock_code"], r["date"]
        current = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (code, day)).fetchone()
        official = conn.execute("""SELECT open_price,high_price,low_price,close_price,volume
            FROM stock_price_daily WHERE stock_code=? AND bas_dt=? AND close_price>0""", (code, day.replace('-', ''))).fetchone()
        if current is None or official is None:
            rejected.append({"stock_code": code, "date": day, "reason": "row_or_official_missing"})
            continue
        new = list(official)
        if all(abs(float(a or 0)-float(b or 0)) <= 0.5 for a,b in zip(current,new)):
            continue
        from price_integrity import gate_price_batch
        # A newly listed name may already contain a stale pre-listing/KIS row.
        # For an explicitly approved KRX official correction, allow the same
        # bounded recent correction window used by the official reconciliation
        # path; the source remains KRX and readback is still mandatory.
        if not gate_price_batch(conn, code, [(day, *new)], "stock_price_daily_krx_official", today=datetime.now().date().isoformat(), provisional_days=30, allow_documented_corporate_action=True):
            rejected.append({"stock_code": code, "date": day, "reason": "price_integrity_gate_rejected"})
            continue
        conn.execute("""INSERT INTO price_history_fix_backup
            (run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,
             new_open,new_high,new_low,new_close,new_volume,reason,fixed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (run_id,code,day,*list(current),*new,
            "official mismatch; approval="+approval_ref,now))
        conn.execute("UPDATE price_history SET open=?,high=?,low=?,close=?,volume=? WHERE stock_code=? AND date=?", (*new,code,day))
        changed += 1
    if changed:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        conn.execute("""INSERT INTO data_fix_log
          (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
          VALUES (?,?,?,?,?,?,?,?,?)""", (now,"price_history","explicit non-provisional official mismatch",changed,
          "stock_price_daily official overwrite; approval="+approval_ref,json.dumps({"planned":len(plan_rows),"rejected":rejected},ensure_ascii=False),
          "stock_price_daily",str(Path(__file__).relative_to(ROOT)),run_id))
    for r in plan_rows:
        got = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (r["stock_code"],r["date"])).fetchone()
        if got is None:
            raise RuntimeError("official mismatch readback missing: %s %s" % (r["stock_code"],r["date"]))
    return {"run_id": run_id if changed else None, "planned": len(plan_rows), "changed": changed, "rejected": rejected}


def _apply(conn, rows, approval_ref):
    if approval_ref != APPROVAL_REF:
        raise ValueError("wrong approval-ref; expected " + APPROVAL_REF)
    run_id = "price_backfill_krx_20261026_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    now = datetime.now().isoformat(timespec="seconds")
    reason = "KRX 공식 stock_price_daily 누락 세션 보강; approval=" + approval_ref
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_backfill_krx_20261026'))")
    conn.execute("""CREATE TABLE IF NOT EXISTS price_history_fix_backup (
        run_id TEXT, stock_code TEXT, date TEXT, old_open DOUBLE PRECISION,
        old_high DOUBLE PRECISION, old_low DOUBLE PRECISION, old_close DOUBLE PRECISION,
        old_volume DOUBLE PRECISION, new_open DOUBLE PRECISION, new_high DOUBLE PRECISION,
        new_low DOUBLE PRECISION, new_close DOUBLE PRECISION, new_volume DOUBLE PRECISION,
        reason TEXT, fixed_at TEXT)""")
    changed = 0
    rejected = []
    for r in rows:
        old = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (r["stock_code"], r["date"])).fetchone()
        if not _should_write(old, r):
            if old is None and _is_suspended_zero_ohlc(r):
                rejected.append({"stock_code": r["stock_code"], "date": r["date"], "reason": "suspended_zero_ohlc"})
            continue
        if not r.get("overlap_ok", False):
            rejected.append({"stock_code": r["stock_code"], "date": r["date"], "reason": "overlap_basis_mismatch"})
            continue
        accepted, reject_reason = _gate_one(conn, r)
        if not accepted:
            rejected.append({"stock_code": r["stock_code"], "date": r["date"], "reason": reject_reason})
            continue
        conn.execute("""INSERT INTO price_history_fix_backup
            (run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,
             new_open,new_high,new_low,new_close,new_volume,reason,fixed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (run_id, r["stock_code"], r["date"], None,None,None,None,None,
            r["open"],r["high"],r["low"],r["close"],r["volume"],reason,now))
        conn.execute("""INSERT INTO price_history(stock_code,date,open,high,low,close,volume,trade_amount)
            VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(stock_code,date) DO NOTHING""",
            (r["stock_code"],r["date"],r["open"],r["high"],r["low"],r["close"],r["volume"],r["trade_amount"]))
        changed += 1
    if not _should_write_audit(changed):
        return {"run_id": None, "changed": 0, "rejected": rejected}
    conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
    conn.execute("""INSERT INTO data_fix_log
        (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
        VALUES (?,?,?,?,?,?,?,?,?)""", (now,"price_history","14종목 KRX 공식 누락 세션",changed,reason,
        json.dumps({"planned":len(rows),"rejected":rejected},ensure_ascii=False),"stock_price_daily 공식 OHLCV",
        str(Path(__file__).relative_to(ROOT)),run_id))
    for r in rows:
        if any(x["stock_code"] == r["stock_code"] and x["date"] == r["date"] for x in rejected):
            continue
        got = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (r["stock_code"],r["date"])).fetchone()
        if not _readback_ok(got, r):
            raise RuntimeError("readback failed: %s %s" % (r["stock_code"],r["date"]))
    return {"run_id": run_id, "changed": changed, "rejected": rejected}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    ap.add_argument("--plan-output", default="research_outputs/price_backfill_krx_20261026_dry_run.json")
    ap.add_argument("--official-fill", action="store_true")
    a = ap.parse_args()
    if a.official_fill and a.apply and a.approval_ref.strip() not in (
        OFFICIAL_FILL_APPROVAL_REF, LIQUIDATION_PATTERN_EXTEND_APPROVAL_REF,
        CURRENT_FILL_VOLUME_APPROVAL_REF, SPAC_INCLUDE_APPROVAL_REF):
        ap.error("--official-fill requires an approved official-fill approval-ref")
    if not a.official_fill and a.apply and a.approval_ref.strip() != APPROVAL_REF:
        ap.error("--apply requires exact approval-ref " + APPROVAL_REF)
    conn = connect_primary_db(timeout=1800, readonly=not a.apply)
    try:
        if a.official_fill:
            result = fill_missing_from_official(conn, policy_ref=a.approval_ref.strip() or OFFICIAL_FILL_APPROVAL_REF, apply=a.apply)
            output = Path(a.plan_output); output = output if output.is_absolute() else ROOT / output
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps({"generated_at": datetime.now().astimezone().isoformat(), **result}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            csv_path = output.with_suffix('.csv')
            with csv_path.open('w', newline='', encoding='utf-8') as fh:
                writer = csv.DictWriter(fh, fieldnames=('stock_code','date','bas_dt','open','high','low','close','volume','preview_status'))
                writer.writeheader()
                for row in result.get('rows', []):
                    writer.writerow({k: row.get(k) for k in writer.fieldnames})
            print(json.dumps({"official_fill": True, "dry_run": not a.apply, **{k:v for k,v in result.items() if k not in ('rows',)}}, ensure_ascii=False))
            if a.apply:
                conn.commit()
            return
        rows = _plan(conn)
        out = _write_plan(rows, a.plan_output)
        print(json.dumps({"dry_run": not a.apply, "planned_rows": len(rows), "overlap_pass_preview": sum(r.get("preview_status") == "overlap_match" for r in rows), "overlap_rejected_preview": sum(r.get("preview_status") != "overlap_match" for r in rows), "plan": str(out), "db_write_statements": 0 if not a.apply else "pending"}, ensure_ascii=False))
        if a.apply:
            run_id = _apply(conn, rows, a.approval_ref.strip())
            conn.commit()
            print(json.dumps({"applied": run_id["changed"], "run_id": run_id["run_id"], "readback": run_id["changed"], "rejected": run_id["rejected"]}, ensure_ascii=False))
    except Exception:
        if a.apply:
            conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
