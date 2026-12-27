#!/usr/bin/env python3
"""Read-only classification of recent KRX returns beyond the daily-limit band."""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

THRESHOLD = 30.5


def classify(conn, rows):
    previous = {}
    out = []
    for row in rows:
        code, day, close, volume, reported_change = row
        raw_day = str(day)[:8]
        day = (f"{raw_day[:4]}-{raw_day[4:6]}-{raw_day[6:8]}"
               if len(raw_day) == 8 and raw_day.isdigit() else str(day)[:10])
        prior = previous.get(code)
        if prior and prior[1] > 0:
            change = (float(close) / prior[1] - 1.0) * 100.0
            if abs(change) > THRESHOLD:
                actual_change = round(change, 6)
                reason = "OTHER_REVIEW"
                evidence = {}
                if not conn.execute(
                    "SELECT 1 FROM stock_price_daily WHERE stock_code=? AND bas_dt<? LIMIT 1",
                    (code, day.replace('-', '')),
                ).fetchone():
                    reason = "NEW_LISTING_FIRST_DAY"
                elif conn.execute(
                    """SELECT 1 FROM security_status_interval
                       WHERE stock_code=? AND status='LIQUIDATION_TRADING'
                         AND start_date<=? AND (end_date IS NULL OR end_date>=?)
                       LIMIT 1""", (code, day, day)
                ).fetchone():
                    reason = "LIQUIDATION_TRADING"
                elif reported_change is not None and abs(actual_change - float(reported_change)) > 0.5:
                    reason = "REFERENCE_RESET_CANDIDATE"
                    evidence = {"actual_change_pct": actual_change,
                                "reported_change_pct": float(reported_change),
                                "difference_pct_points": round(actual_change - float(reported_change), 6)}
                else:
                    event = conn.execute(
                        """SELECT event_type,evidence_report_name,evidence_rcept_no
                           FROM corporate_action_events
                          WHERE stock_code=? AND event_date::date BETWEEN (?::date - INTERVAL '3 days')
                                                    AND (?::date + INTERVAL '3 days')
                          ORDER BY event_date DESC LIMIT 1""", (code, day, day)
                    ).fetchone()
                    if event:
                        reason = "REFERENCE_RESET_CANDIDATE"
                        evidence = {"event_type": event[0], "report_nm": event[1], "rcept_no": event[2]}
                    elif float(volume or 0) == 0:
                        reason = "NO_VOLUME_OR_MARK"
                    else:
                        reason = "TRUE_ANOMALY_CANDIDATE"
                present = bool(conn.execute(
                    "SELECT 1 FROM price_history WHERE stock_code=? AND date=? LIMIT 1",
                    (code, day),
                ).fetchone())
                out.append({"stock_code": str(code), "date": day,
                            "previous_close": prior[1], "close": float(close),
                            "change_pct": actual_change, "reported_change_pct": reported_change,
                            "change_pct_difference": None if reported_change is None else round(actual_change - float(reported_change), 6),
                            "volume": float(volume or 0), "price_history_present": present,
                            "classification": reason, "evidence": evidence,
                            "change_pct_disclosure": "stock_price_daily.change_pct"})
        previous[code] = (day, float(close))
    return out


def build_liquidation_candidates(conn, classified, latest_day):
    """Build candidates only; registration remains a separate approved action."""
    groups = {}
    for row in classified:
        if row["classification"] != "TRUE_ANOMALY_CANDIDATE":
            continue
        groups.setdefault(row["stock_code"], []).append(row)
    candidates = []
    for code, jumps in sorted(groups.items()):
        start = min(r["date"] for r in jumps)
        end = max(r["date"] for r in jumps)
        before = conn.execute(
            """SELECT bas_dt,close_price,volume FROM stock_price_daily
                WHERE stock_code=? AND bas_dt<? ORDER BY bas_dt DESC LIMIT 5""",
            (code, start.replace("-", "")),
        ).fetchall()
        halt_before = False
        if len(before) >= 2:
            halt_before = (float(before[0][2] or 0) == 0 and float(before[1][2] or 0) == 0
                           and float(before[0][1] or 0) == float(before[1][1] or 0))
        latest = conn.execute(
            "SELECT MAX(bas_dt) FROM stock_price_daily WHERE stock_code=?", (code,)
        ).fetchone()[0]
        stale_after = bool(latest and str(latest)[:8] < latest_day.replace("-", ""))
        disclosures = conn.execute(
            """SELECT rcept_no,rcept_dt,report_nm FROM dart_disclosures
                WHERE stock_code=? AND (report_nm ILIKE '%상장폐지%'
                   OR report_nm ILIKE '%정리매매%'
                   OR report_nm ILIKE '%거래정지%')
                ORDER BY rcept_dt DESC""", (code,)
        ).fetchall()
        evidence = {
            "prior_halt_pattern": halt_before,
            "limit_exceed_count": len(jumps),
            "post_pattern_stale_or_delisted": stale_after,
            "latest_official_date": str(latest)[:10] if latest else None,
            "dart_disclosures": [dict(rcept_no=r[0], rcept_dt=r[1], report_nm=r[2]) for r in disclosures],
        }
        evidence_flags = [halt_before, len(jumps) >= 2, stale_after or bool(disclosures)]
        candidates.append({
            "stock_code": code,
            "pattern_start": start,
            "pattern_end": end,
            "last_official_date": str(latest)[:10] if latest else None,
            "jumps": jumps,
            "evidence": evidence,
            "evidence_count": sum(bool(x) for x in evidence_flags),
            "registration_eligible": sum(bool(x) for x in evidence_flags) >= 2,
            "registration_status": "APPROVAL_REQUIRED" if sum(bool(x) for x in evidence_flags) >= 2 else "EXCLUDE_INSUFFICIENT_EVIDENCE",
        })
    return candidates


def main():
    conn = connect_primary_db(timeout=180, readonly=True)
    try:
        dates = [r[0] for r in conn.execute(
            "SELECT DISTINCT bas_dt FROM stock_price_daily ORDER BY bas_dt DESC LIMIT 60"
        ).fetchall()]
        lo = min(dates)
        rows = conn.execute(
            """SELECT stock_code,bas_dt,close_price,volume,change_pct
                 FROM stock_price_daily WHERE bas_dt>=? AND close_price>0
                ORDER BY stock_code,bas_dt""", (lo,)
        ).fetchall()
        classified = classify(conn, rows)
        candidates = build_liquidation_candidates(conn, classified, str(max(dates))[:10])
        reference_rows = [x for x in classified if x["classification"] == "REFERENCE_RESET_CANDIDATE"]
        payload = {
            "generated_at": datetime.now().astimezone().isoformat(),
            "mode": "read_only",
            "window": {"from": str(lo), "to": str(max(dates)), "threshold_pct": THRESHOLD},
            "db_writes": 0,
            "external_exchange_disclosure_check": {
                "stock_code": "004410",
                "corp_code": "00130879",
                "bgn_de": "20260901",
                "end_de": "20261029",
                "pblntf_ty": "I",
                "status": "000",
                "matching_filings": [],
                "nearby_warning_filings": [
                    {"rcept_no": "20260928800678", "rcept_dt": "20260928", "report_nm": "투자유의안내(우선주 시가총액요건 미달로 인한 상장폐지 우려 예고)"},
                    {"rcept_no": "20261006800603", "rcept_dt": "20261006", "report_nm": "투자유의안내(우선주 시가총액요건 미달로 인한 상장폐지 우려 예고)"},
                ],
            },
            "counts": dict(Counter(x["classification"] for x in classified)),
            "rows": classified,
            "true_anomaly_candidates": [x for x in classified if x["classification"] == "TRUE_ANOMALY_CANDIDATE"],
            "liquidation_pattern_candidates": candidates,
            "reference_reset_price_history": {
                "rows": len(reference_rows),
                "missing_rows": sum(not x["price_history_present"] for x in reference_rows),
                "missing_codes": sorted({x["stock_code"] for x in reference_rows if not x["price_history_present"]}),
            },
        }
    finally:
        conn.close()
    path = ROOT / "research_outputs" / "price_limit_exceed_classified_20261029.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    candidate_payload = {
        "generated_at": payload["generated_at"],
        "mode": "read_only",
        "db_writes": 0,
        "approval_ref": "user_approved_20261029_liquidation_pattern_extend",
        "registration_allowed": False,
        "registration_policy": "후보별 근거 확인 후 별도 사용자 승인과 apply_statuses 경로가 필요함",
        "candidates": candidates,
        "automation_design": {
            "trigger": "KRX 공식 일별 가격 점검 완료 후 매일 1회",
            "rule": [
                "직전 2개 이상 영업일의 거래량 0·종가 고정 패턴을 선행 정지 근거로 확인",
                "이후 동일 종목에서 ±30.5% 초과 변동이 2회 이상 연속 또는 최근 구간에 반복되는지 확인",
                "이후 공식 시세 중단·상장폐지 상태·거래소/DART 공시를 증거로 첨부",
                "근거 3개 중 2개 이상인 후보만 APPROVAL_REQUIRED 목록에 올림",
            ],
            "action": "후보 JSON만 생성하고 상태구간 자동 등록은 하지 않음",
            "manual_review_required": True,
        },
        "reference_reset_price_history": payload["reference_reset_price_history"],
    }
    candidate_path = ROOT / "research_outputs" / "liquidation_pattern_candidates_20261029.json"
    candidate_path.write_text(json.dumps(candidate_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(path), "candidate_output": str(candidate_path),
                      "counts": payload["counts"], "candidate_count": len(candidates),
                      "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
