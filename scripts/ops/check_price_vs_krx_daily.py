#!/usr/bin/env python3
"""원주가 종가 = KRX 공식 종가 매일 확인 — 보고·알림만, 수정 금지(2026-10-07, REVIEW_PLAN §16-1 4번).

사고(FINANCIAL_STATEMENTS.md §5 실패 27): 2026-10-02 22:25 `collect_kis_ohlcv.py --provisional-days 14`가 KIS 일봉의
당일 잠정 값(장후 대체거래소 거래가 섞인 값, KIS가 이후 KRX 종가로 확정)을 price_history에 썼다. 평소엔 다음 거래일 실행이
최근 14일을 다시 받아 덮지만 10-03~05 연휴로 남아 2,115종목 종가가 KRX 공식 종가와 달랐다(평소 0건).
검사: 공식 주가(stock_price_daily — 공공데이터·KRX Open API, 같은 KRX 원천)가 있는 최근 10거래일마다 PG 종가 ≠ 공식 종가 건수.
결과: data_anomaly_daily(check_name='pg_close_vs_krx') + 0건이 아니면 텔레그램 알림(notifier.send).

P3-KRX record backfill policy (2026-11-15): ``stock_price_daily`` is the
existing public-data collector's KRX-sourced OHLCV table (the collector calls
the public stock-price service and stores its result there).  The check
compares ``price_history.close`` (PG close) with
``stock_price_daily.close_price`` for the same stock and trading date.  The
2026-10-29 backfill therefore reads already-collected ``stock_price_daily``
rows only; it does not re-fetch KRX data.  Every weekday with no source row is
recorded explicitly as ``source_missing``.  A missing day is not silently
treated as an empty comparison and never enters the repair path.

Ledger idempotency: ``run_id`` is a UUID execution identity, while
``(check_date, code_version)`` is the logical identity.  Re-running the same
code version for the same date is the same logical check and uses ``DO
NOTHING`` rather than creating a second logical result.

잠정 행 교체(2026-10-07, REVIEW_PLAN §17-2): 당일에 쓴 행은 price_integrity.gate_price_batch 가 price_provisional_rows 에
잠정으로 표시한다(KIS 당일 봉은 장후 대체거래소 거래로 계속 바뀜). KRX 공식값이 들어온 날짜의 표시 행은
값이 다르면 KRX 값으로 교체(price_history_fix_backup·data_fix_log, 거래량 0 행은 종가만 — 거래정지일 시가·고가·저가 관례)하고
표시를 지운다. 표시 없는 행의 불일치는 교체하지 않고 알림만(원인 확인 대상). 기본 모드가
기존 보정 동작이며, ``--no-repair``는 보고만 한다. ``--record-run``은 별도 원장 기록 모드다.
"""
import argparse
import csv
import hashlib
import json
import sys
import os
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

CODE_VERSION = "p3-krx-20261115-v1"
LIVE_APPROVAL_ENV = "P3_KRX_LIVE_APPROVED"


def require_live_approval(approval_ref, operation):
    """Fail closed before opening a writable primary-DB connection."""
    ref = (approval_ref or "").strip()
    if not ref or os.environ.get(LIVE_APPROVAL_ENV) != "1":
        raise PermissionError(
            f"REFUSED: {operation} requires --approval-ref and {LIVE_APPROVAL_ENV}=1"
        )


def _source_days(conn, start_day, end_day):
    """Weekdays in range, with a source-present flag (read-only query)."""
    days = []
    cursor = start_day
    while cursor <= end_day:
        if cursor.weekday() < 5:
            key = cursor.strftime("%Y%m%d")
            present = conn.execute(
                "SELECT 1 FROM stock_price_daily WHERE bas_dt=? LIMIT 1", (key,)
            ).fetchone() is not None
            days.append((key, present))
        cursor += timedelta(days=1)
    return days


def _compact_day(day):
    value = str(day)
    return value.replace("-", "") if len(value) == 10 and value[4] == "-" and value[7] == "-" else value


def _iso_day(day):
    value = _compact_day(day)
    return f"{value[:4]}-{value[4:6]}-{value[6:]}"


def _compare_close_day(conn, day):
    day = _compact_day(day)
    iso = _iso_day(day)
    compared, mismatch, max_diff = conn.execute(
        """SELECT COUNT(*),
                  COALESCE(SUM(CASE WHEN abs(p.close-s.close_price)>1 THEN 1 ELSE 0 END),0),
                  COALESCE(MAX(abs(p.close-s.close_price)),0)
             FROM price_history p JOIN stock_price_daily s
               ON s.stock_code=p.stock_code AND s.bas_dt=?
            WHERE p.date LIKE ? AND s.close_price>0""", (day, iso + "%")
    ).fetchone()
    return {"check_date": iso, "compared_rows": int(compared or 0),
            "mismatch_count": int(mismatch or 0), "max_abs_diff": float(max_diff or 0),
            "status": "ok" if not mismatch else "mismatch", "source_status": "available"}


def record_check_run(conn, result, detail_rows=()):
    """Atomically append one ledger row; no price table or repair code is touched."""
    try:
        cur = conn.execute(
            """INSERT INTO price_close_krx_check_runs
               (run_id,check_date,compared_rows,mismatch_count,max_abs_diff,status,source_status,code_version)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT (check_date, code_version) DO NOTHING
               RETURNING run_id""",
            (str(uuid.uuid4()), result["check_date"], result["compared_rows"], result["mismatch_count"],
             result["max_abs_diff"], result["status"], result.get("source_status", "available"), CODE_VERSION),
        )
        inserted = cur.fetchone()
        if inserted is None:
            return {"recorded": False, "idempotent": True, "check_date": result["check_date"]}
        run_id = inserted[0]
        for row in detail_rows:
            conn.execute(
                """INSERT INTO price_close_krx_check_mismatches
                   (run_id,stock_code,mismatch_fields,pg_close,krx_close,abs_diff)
                   VALUES (?,?,?,?,?,?)""",
                (run_id, row["stock_code"], row.get("mismatch_fields", "close"),
                 row.get("old_close"), row.get("official_close"),
                 abs(float(row.get("old_close") or 0) - float(row.get("official_close") or 0))),
            )
        conn.commit()
        return {"recorded": True, "idempotent": False, "check_date": result["check_date"], "run_id": run_id}
    except Exception as exc:
        # Missing ledger is a safe, explicit failure: never fall back to price/anomaly writes.
        if "price_close_krx_check" in str(exc).lower() or "no such table" in str(exc).lower():
            try:
                conn.rollback()
            except Exception:
                pass
            return {"recorded": False, "safe_failure": "ledger_table_missing", "error": str(exc)}
        raise


def build_official_mismatch_plan(conn, days):
    plan = []
    for day in days:
        iso = _iso_day(day)
        rows = conn.execute(
            """SELECT p.stock_code,p.open,p.high,p.low,p.close,p.volume,
                      s.open_price,s.high_price,s.low_price,s.close_price,s.volume,
                      EXISTS(SELECT 1 FROM price_provisional_rows m
                              WHERE m.stock_code=p.stock_code AND m.date=p.date)
                 FROM price_history p
                 JOIN stock_price_daily s ON s.stock_code=p.stock_code AND s.bas_dt=?
                WHERE p.date=? AND s.close_price>0
                  AND ((s.volume>0 AND
                        (abs(p.open-s.open_price)>0.5 OR abs(p.high-s.high_price)>0.5
                         OR abs(p.low-s.low_price)>0.5 OR abs(p.close-s.close_price)>0.5
                         OR abs(p.volume-s.volume)>0.5))
                       OR (COALESCE(s.volume,0)<=0 AND abs(p.close-s.close_price)>0.5))
                ORDER BY p.stock_code""",
            (day, iso),
        ).fetchall()
        for raw in rows:
            code, po, ph, pl, pc, pv, ko, kh, kl, kc, kv, provisional = tuple(raw)
            fields = [name for name, old, new in zip(
                ("open", "high", "low", "close", "volume"), (po, ph, pl, pc, pv), (ko, kh, kl, kc, kv)
            ) if abs(float(old or 0) - float(new or 0)) > 0.5]
            plan.append({
                "stock_code": code, "date": iso, "provisional": bool(provisional),
                "mismatch_fields": ",".join(fields),
                "old_open": po, "old_high": ph, "old_low": pl, "old_close": pc, "old_volume": pv,
                "official_open": ko, "official_high": kh, "official_low": kl,
                "official_close": kc, "official_volume": kv,
                "action": "replace_via_provisional_workflow" if provisional else "hold_unmarked_for_review",
            })
    return plan


def write_mismatch_plan(path, plan):
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(plan[0]) if plan else ["stock_code", "date"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(plan)
    counts = {
        "rows": len(plan), "provisional": sum(row["provisional"] for row in plan),
        "unmarked": sum(not row["provisional"] for row in plan),
        "by_date": {day: sum(row["date"] == day for row in plan) for day in sorted({r["date"] for r in plan})},
    }
    metadata = path.with_suffix(".json")
    metadata.write_text(json.dumps({**counts, "plan_csv": str(path)}, ensure_ascii=False, indent=2), encoding="utf-8")
    return path, metadata, counts


def repair_provisional(conn, days):
    """KRX 공식값이 있는 날짜의 잠정 표시 행 → 공식값으로 교체 후 표시 해제. 반환: {날짜: (교체, 표시 해제)}"""
    out = {}
    run_id = f"provisional_to_krx_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    now = datetime.now().isoformat(timespec="seconds")
    total = 0
    for d in days:
        iso = _iso_day(d)
        rows = [tuple(r) for r in conn.execute("""
            SELECT p.stock_code, p.open, p.high, p.low, p.close, p.volume, s.open_price, s.high_price, s.low_price, s.close_price, s.volume
            FROM price_provisional_rows m JOIN price_history p ON p.stock_code=m.stock_code AND p.date=m.date
            JOIN stock_price_daily s ON s.stock_code=m.stock_code AND s.bas_dt=?
            WHERE m.date=? AND s.close_price>0""", (d, iso)).fetchall()]
        fixed = 0
        for code, po, ph, pl, pc, pv, ko, kh, kl, kc, kv in rows:
            if kv and kv > 0:
                new = (ko or po, kh or ph, kl or pl, kc, kv)
            else:
                new = (po, ph, pl, kc, pv)
            if all(abs((a or 0) - (b or 0)) <= 0.5 for a, b in zip((po, ph, pl, pc, pv), new)):
                continue
            conn.execute("SELECT set_config('app.price_basis_checked','1', true)")
            conn.execute("""INSERT INTO price_history_fix_backup(run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,
                            new_open,new_high,new_low,new_close,new_volume,reason,fixed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (run_id, code, iso, po, ph, pl, pc, pv, *new, "당일 잠정 값 → KRX 공식값(REVIEW_PLAN §17-2)", now))
            conn.execute("UPDATE price_history SET open=?, high=?, low=?, close=?, volume=? WHERE stock_code=? AND date=?", (*new, code, iso))
            fixed += 1
        cleared = conn.execute("""DELETE FROM price_provisional_rows m USING stock_price_daily s
                                  WHERE m.date=? AND s.stock_code=m.stock_code AND s.bas_dt=? AND s.close_price>0""", (iso, d)).rowcount
        out[iso] = (fixed, cleared)
        total += fixed
    if total:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
        conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",
                     (now, "price_history", "당일 잠정 표시 행", total, "KRX 공식값 수신 → 다른 칸 교체(거래량 0 행은 종가만)",
                      json.dumps(out, ensure_ascii=False), "KRX 공식", "scripts/ops/check_price_vs_krx_daily.py", run_id))
    conn.commit()
    return out


def repair_from_list(conn, list_path, apply=False):
    """Replace explicitly listed unmarked rows using the provisional repair workflow."""
    entries = list(csv.DictReader(Path(list_path).open(encoding="utf-8", newline="")))
    if not entries or set(entries[0]) < {"stock_code", "date", "close"}:
        raise ValueError("--repair-from-list CSV must contain stock_code,date,close")
    run_id = f"unmarked_to_krx_pricefix2_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    now = datetime.now().isoformat(timespec="seconds")
    planned, refused = [], []
    for entry in entries:
        code, iso = entry["stock_code"].strip(), _iso_day(entry["date"])
        listed_close = float(entry["close"])
        row = conn.execute(
            """SELECT p.open,p.high,p.low,p.close,p.volume,
                      s.open_price,s.high_price,s.low_price,s.close_price,s.volume
                 FROM price_history p JOIN stock_price_daily s
                   ON s.stock_code=p.stock_code AND s.bas_dt=?
                WHERE p.stock_code=? AND p.date=?""",
            (_compact_day(entry["date"]), code, iso),
        ).fetchone()
        if row is None:
            refused.append((code, iso, "missing price row or KRX row")); continue
        po, ph, pl, pc, pv, ko, kh, kl, kc, kv = row
        if abs(float(pc) - listed_close) > 0.5:
            refused.append((code, iso, f"close drift current={pc} listed={listed_close}")); continue
        if not kc or float(kc) <= 0:
            refused.append((code, iso, "KRX close is not positive")); continue
        if kv and kv > 0:
            new = (ko or po, kh or ph, kl or pl, kc, kv)
        else:
            halt_open, halt_high, halt_low = (ko or 0), (kh or 0), (kl or 0)
            if not all(float(x) > 0 for x in (halt_open, halt_high, halt_low)):
                halt_open = halt_high = halt_low = kc
            new = (halt_open, halt_high, halt_low, kc, kv)
        if not (float(new[2]) <= float(new[0]) <= float(new[1]) and
                float(new[2]) <= float(new[3]) <= float(new[1])):
            refused.append((code, iso, f"invalid bar low={new[2]} open={new[0]} close={new[3]} high={new[1]}")); continue
        if pc and abs(float(kc) / float(pc) - 1) > 0.15:
            neighbours = conn.execute(
                """SELECT p.date,p.close,s.close_price FROM price_history p
                   JOIN stock_price_daily s ON s.stock_code=p.stock_code AND s.bas_dt=REPLACE(p.date,'-','')
                  WHERE p.stock_code=? AND p.date BETWEEN date(?, '-7 day') AND date(?, '+7 day')
                    AND p.date<>? AND s.close_price>0""", (code, iso, iso, iso)).fetchall()
            agreeing = [r for r in neighbours if abs(float(r[1]) / float(r[2]) - 1) <= 0.01]
            if len(agreeing) < 2:
                refused.append((code, iso, f"large change {float(kc)/float(pc)-1:.1%}; neighbours agree={len(agreeing)}")); continue
        if not all(abs(float(a or 0) - float(b or 0)) <= 0.5 for a, b in zip((po, ph, pl, pc, pv), new)):
            planned.append((code, iso, (po, ph, pl, pc, pv), new))
    if not apply:
        print("DRY-RUN planned PRICEFIX3 changes:", json.dumps(
            [{"stock_code": c, "date": d, "old": old, "new": new} for c, d, old, new in planned], ensure_ascii=False, default=str))
        print("DRY-RUN refused PRICEFIX3 rows:", json.dumps(
            [{"stock_code": c, "date": d, "reason": reason} for c, d, reason in refused], ensure_ascii=False))
        return planned
    for code, iso, old, new in planned:
        conn.execute("SELECT set_config('app.price_basis_checked','1', true)")
        conn.execute("""INSERT INTO price_history_fix_backup
            (run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,
             new_open,new_high,new_low,new_close,new_volume,reason,fixed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, code, iso, *old, *new, "unmarked value → KRX official (PRICEFIX3)", now))
        conn.execute("UPDATE price_history SET open=?,high=?,low=?,close=?,volume=? WHERE stock_code=? AND date=?",
                     (*new, code, iso))
    if planned:
        conn.execute("""INSERT INTO data_fix_log
            (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (now, "price_history", "PRICEFIX2 listed unmarked rows", len(planned),
             "unmarked value → KRX official (PRICEFIX3)", json.dumps({"rows": len(planned)}),
             json.dumps({"rows": len(planned)}), "KRX official", run_id))
    conn.commit()
    print("PRICEFIX3 applied:", json.dumps({"run_id": run_id, "rows": len(planned)}, ensure_ascii=False))
    return planned


def provisional_krx_coverage(conn, pending):
    """Return per-row coverage from any KRX daily observation in the audit window."""
    krx_days = [r[0] for r in conn.execute(
        "SELECT DISTINCT bas_dt FROM stock_price_daily ORDER BY bas_dt DESC LIMIT 60"
    ).fetchall()]
    if not krx_days:
        return {(code, day): False for code, day in pending}
    placeholders = ",".join("?" for _ in krx_days)
    covered = {}
    for code, day in pending:
        covered[(code, day)] = conn.execute(
            f"SELECT 1 FROM stock_price_daily WHERE stock_code=? AND bas_dt IN ({placeholders}) LIMIT 1",
            (code, *krx_days),
        ).fetchone() is not None
    return covered


def mismatch_alert_key(day, code, pg_close, krx_close):
    """Stable identity for one observed mismatch, independent of check date."""
    return f"pg_vs_krx_{day}_{code}_{pg_close}_{krx_close}"


def mismatch_set_alert_key(mismatches):
    payload = "\n".join(sorted(
        f"{day}|{code}|{pg_close}|{krx_close}"
        for day, code, pg_close, krx_close in mismatches
    ))
    return "pg_vs_krx_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clear_daily_price_anomalies(conn, check_date):
    """Make the daily anomaly write idempotent for both price checks."""
    conn.execute(
        "DELETE FROM data_anomaly_daily WHERE check_date=? "
        "AND check_name IN ('pg_close_vs_krx', 'krx_uncovered')",
        (check_date,),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-repair", action="store_true", help="잠정 행 교체 없이 보고만")
    ap.add_argument("--approval-ref", default="", help="--record-run 승인 근거")
    ap.add_argument("--plan-output", help="공식 OHLCV 불일치 old/new 행별 CSV(읽기 전용 모드에서도 가능)")
    ap.add_argument("--record-run", action="store_true", help="대조 결과를 별도 append-only KRX 원장에 기록")
    ap.add_argument("--dry-run", action="store_true", help="DB 쓰기·보정·텔레그램 없이 예정 작업만 출력")
    ap.add_argument("--repair-from-list", help="owner-only CSV with stock_code,date,close for unmarked repair")
    ap.add_argument("--apply", action="store_true", help="apply --repair-from-list after owner token validation")
    ap.add_argument("--backfill-from", default="2026-10-29", help="--record-run 백필 시작일(YYYY-MM-DD)")
    a = ap.parse_args()
    if a.repair_from_list:
        if a.apply and os.environ.get("OWNER_APPLY_TOKEN") != "YES-" + date.today().strftime("%Y%m%d"):
            print("REFUSED: --repair-from-list --apply requires OWNER_APPLY_TOKEN=YES-<today>")
            return 2
        if not a.apply and not a.dry_run:
            print("REFUSED: --repair-from-list requires --dry-run or --apply")
            return 2
        conn = connect_primary_db(timeout=600, readonly=not a.apply)
        try:
            repair_from_list(conn, a.repair_from_list, apply=a.apply)
        except (ValueError, OSError) as exc:
            print(exc)
            return 2
        return 0
    record_run = bool(getattr(a, "record_run", False))
    if record_run:
        try:
            require_live_approval(getattr(a, "approval_ref", ""), "--record-run")
        except PermissionError as exc:
            print(exc)
            return 2
    conn = connect_primary_db(timeout=600) if not record_run else connect_primary_db(timeout=600, readonly=False)
    if record_run:
        try:
            start = datetime.strptime(a.backfill_from, "%Y-%m-%d").date()
        except ValueError:
            ap.error("--backfill-from must be YYYY-MM-DD")
        day_info = _source_days(conn, start, date.today())
        days = [day for day, _present in day_info]
    else:
        days = [r[0] for r in conn.execute("SELECT DISTINCT bas_dt FROM stock_price_daily ORDER BY bas_dt DESC LIMIT 10").fetchall()]
    if a.plan_output:
        plan = build_official_mismatch_plan(conn, days)
        csv_path, json_path, counts = write_mismatch_plan(a.plan_output, plan)
        print("공식 OHLCV 불일치 계획:", json.dumps(
            {**counts, "plan_csv": str(csv_path), "plan_json": str(json_path)}, ensure_ascii=False
        ))
    if not record_run and not a.dry_run:
        import price_integrity
        price_integrity.ensure_schema(conn)
        conn.commit()
    if not record_run:
        pending_dates = [r[0] for r in conn.execute("SELECT DISTINCT date FROM price_provisional_rows ORDER BY date").fetchall()]
        if not a.no_repair and not a.dry_run:
            rep = repair_provisional(conn, pending_dates)
            print("잠정 행 → KRX 공식값 (교체, 표시 해제):", json.dumps(rep, ensure_ascii=False))
        elif a.dry_run:
            print("DRY-RUN would repair pending provisional dates:", pending_dates)
    if record_run:
        recorded = []
        for day, present in day_info:
            result = (_compare_close_day(conn, day) if present else {
                "check_date": _iso_day(day), "compared_rows": 0,
                "mismatch_count": 0, "max_abs_diff": 0, "status": "source_missing",
                "source_status": "missing",
            })
            details = build_official_mismatch_plan(conn, [day]) if present else []
            recorded.append(record_check_run(conn, result, details))
        print("KRX 종가 대조 원장:", json.dumps({"from": a.backfill_from, "to": date.today().isoformat(),
              "days": len(day_info), "results": recorded}, ensure_ascii=False, default=str))
        return 0

    pending = [tuple(r) for r in conn.execute("SELECT stock_code, date FROM price_provisional_rows ORDER BY date, stock_code").fetchall()]
    coverage = provisional_krx_coverage(conn, pending)
    pending_counts = {}
    covered_counts = {}
    uncovered_counts = {}
    for code, d in pending:
        pending_counts[d] = pending_counts.get(d, 0) + 1
        if coverage[(code, d)]:
            covered_counts[d] = covered_counts.get(d, 0) + 1
        else:
            uncovered_counts[d] = uncovered_counts.get(d, 0) + 1
    pending_summary = sorted((d, n) for d, n in pending_counts.items())
    print("KRX 확정 대기 잠정 행:", pending)
    # 2026-10-07(REVIEW_PLAN §19-2 2번): KRX 수신이 멈추면 표시 행이 쌓이고 감사 기준에서 조용히 빠진다 → 2거래일 넘게 남으면 알림
    recent = [r[0] for r in conn.execute("SELECT DISTINCT date FROM price_history WHERE stock_code='005930' ORDER BY date DESC LIMIT 3").fetchall()]
    stale = [] if len(recent) < 3 else sorted(
        (d, covered_counts[d]) for d in covered_counts
        if d < str(recent[-1])[:10] and any(coverage[(code, d)] for code, day in pending if day == d)
    )
    print("잠정 행 요약:", json.dumps({"pending": pending_summary, "krx_uncovered": sorted(uncovered_counts.items())}, ensure_ascii=False))
    print("stale-for-alert:", sum(n for _d, n in stale), "krx_uncovered:", sum(uncovered_counts.values()))
    if stale:
        print("⚠ 2거래일 넘게 남은 잠정 행:", stale)
        try:
            import notifier
            message = ("⚠ KRX 공식값으로 확정되지 않은 잠정 가격 행이 2거래일 넘게 남음: "
                       + ", ".join(f"{d} {n}행" for d, n in stale)
                       + " — KRX Open API 수신(fetch_krx_openapi) 확인, REVIEW_PLAN §19-2")
            if a.dry_run:
                print("DRY-RUN would send Telegram:", message)
            else:
                notifier.send(message, key=f"prov_stale_{date.today().isoformat()}")
        except Exception as e:
            print("알림 실패:", e)
    res = {}
    rows = []
    for d, n in stale:
        rows.append((date.today().isoformat(), "pg_close_vs_krx", "*", int(d[:4]), 0, "-", f"{d} 잠정 표시 {n}행 2거래일 초과(KRX 미수신)", 0))
    for d, n in sorted(uncovered_counts.items()):
        rows.append((date.today().isoformat(), "krx_uncovered", d, int(d[:4]), 0, "-", f"{d} 잠정 표시 {n}행은 2026-10..12 KRX 일별 원천 미커버", 0))
    for d in days:
        iso = _iso_day(d)
        n, bad = conn.execute("""SELECT COUNT(*), SUM(CASE WHEN abs(p.close - s.close_price) > 1 THEN 1 ELSE 0 END)
                                 FROM price_history p JOIN stock_price_daily s ON s.stock_code=p.stock_code AND s.bas_dt=?
                                 WHERE p.date LIKE ? AND s.close_price > 0""", (d, iso + "%")).fetchone()
        res[iso] = {"compared": int(n or 0), "mismatch": int(bad or 0)}
        if bad:
            rows.append((date.today().isoformat(), "pg_close_vs_krx", "*", int(d[:4]), 0, "-", f"{iso} PG 종가≠KRX 공식 {bad}/{n}", 0))
    if not a.dry_run:
        conn.execute("""CREATE TABLE IF NOT EXISTS data_anomaly_daily (check_date TEXT, check_name TEXT, stock_code TEXT, year INTEGER, quarter INTEGER,
            report_type TEXT, detail TEXT, known INTEGER, PRIMARY KEY (check_date, check_name, stock_code, year, quarter, report_type))""")
    if a.dry_run:
        print("DRY-RUN would write data_anomaly_daily:", json.dumps(rows, ensure_ascii=False, default=str))
    else:
        clear_daily_price_anomalies(conn, date.today().isoformat())
    # 날짜마다 1행(키 충돌 방지: stock_code 자리에 날짜)
    rows = [(r[0], r[1], r[6][:10], r[3], r[4], r[5], r[6], r[7]) for r in rows]
    if rows and not a.dry_run:
        conn.executemany("INSERT INTO data_anomaly_daily VALUES (?,?,?,?,?,?,?,?)", rows)
    if not a.dry_run:
        conn.commit()
    bad_days = {k: v for k, v in res.items() if v["mismatch"]}
    print(datetime.now().isoformat(timespec="seconds"), "PG 종가 vs KRX 공식:", json.dumps(res, ensure_ascii=False))
    if bad_days:
        try:
            import notifier
            mismatch_rows = []
            for d in bad_days:
                iso = d
                mismatches = conn.execute(
                    """SELECT p.stock_code,p.close,s.close_price FROM price_history p
                       JOIN stock_price_daily s ON s.stock_code=p.stock_code AND s.bas_dt=?
                       WHERE p.date LIKE ? AND s.close_price>0 AND abs(p.close-s.close_price)>1""",
                    (d.replace('-', ''), iso + "%"),
                ).fetchall()
                mismatch_rows.extend((iso, code, pg_close, krx_close) for code, pg_close, krx_close in mismatches)
            message = "⚠ 원주가 종가가 KRX 공식 종가와 다름: " + ", ".join(
                f"{day} {code} {pg_close}!={krx_close}" for day, code, pg_close, krx_close in mismatch_rows)
            if a.dry_run:
                print("DRY-RUN would send Telegram:", message, "key=", mismatch_set_alert_key(mismatch_rows))
            elif mismatch_rows:
                notifier.send(message, key=mismatch_set_alert_key(mismatch_rows))
        except Exception as e:
            print("알림 실패:", e)


if __name__ == "__main__":
    main()
