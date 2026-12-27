#!/usr/bin/env python3
"""C3 ② 사람 판정표 v3 생성 — D verdict 149칸 (2026-10-17 기준).

최신 financial_field_cause_review 기준으로 D verdict(원문 후보 전부 다름)
행을 추출하고, 각 행에 다음 컨텍스트를 붙여 CSV + JSON 요약으로 저장한다.

컬럼:
  stock_code, stock_name, year, quarter, report_type, field
  db_value, fnguide_value, naver_value
  dart_value, dart_rcept_no, dart_source_url   ← dart_raw_accounts 조인
  evidence                                       ← cause_review.evidence (원문 근거)
  settlement_month                               ← 비12월 결산 여부
  is_non_dec_fiscal                              ← settlement_month != 12
  is_q4_derived                                  ← quarter==4 인 경우
  db_vs_dart_diff_pct                            ← |db-dart|/max(|db|,|dart|)
  fg_vs_dart_diff_pct
  auto_class                                     ← 자동 분류 (4종)
  human_verdict                                  ← 사람 판정 (초기값 공백)
  human_note                                     ← 사람 메모 (초기값 공백)

자동 분류 기준 (DB 수정 없음, 분류만):
  DART원문오류     : DART 원문 접수번호를 찾았고 dart_value ≈ fnguide_value
                     (FnGuide와 DART가 같으면 DB가 오류 후보)
  외부소스정의차이  : dart_value ≈ db_value (DART=DB, FnGuide만 다름)
                     → 이미 C verdict 대상이어야 하지만 드물게 D로 분류된 경우
  파싱단위기간오류  : evidence에 '단위', '기간', 'scale', 'unit' 키워드 포함
  판정불가보류     : 위 어느 것에도 해당하지 않는 경우 (기본값)

실행:
  PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 \\
      scripts/review/build_human_judgement_table_20261017_v3.py

출력:
  research_outputs/financial_rereview_20261002/human_judgement_table_20261017_v3.csv
  research_outputs/financial_rereview_20261002/human_judgement_table_20261017_v3_summary.json
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

OUT_DIR = ROOT / "research_outputs" / "financial_rereview_20261002"
CSV_PATH = OUT_DIR / "human_judgement_table_20261017_v3.csv"
JSON_PATH = OUT_DIR / "human_judgement_table_20261017_v3_summary.json"

_FIELD_LABEL = {
    "revenue": "매출액",
    "operating_profit": "영업이익",
    "net_income": "당기순이익",
    "total_assets": "자산총계",
    "total_liabilities": "부채총계",
    "total_equity": "자본총계",
    "capital_stock": "자본금",
    "depreciation": "감가상각비",
    "capex": "자본적지출",
    "eps": "EPS",
    "bps": "BPS",
}

# dart_raw_accounts field → sj_nm + account_nm 매핑 (approximate)
_FIELD_TO_DART_SJ = {
    "revenue": ("손익계산서", "매출액"),
    "operating_profit": ("손익계산서", "영업이익"),
    "net_income": ("손익계산서", "당기순이익"),
    "total_assets": ("재무상태표", "자산총계"),
    "total_liabilities": ("재무상태표", "부채총계"),
    "total_equity": ("재무상태표", "자본총계"),
    "capital_stock": ("재무상태표", "자본금"),
}

_DIFF_THRESHOLD = 0.05  # 5% 이내 = 근사 일치

# evidence 텍스트에서 숫자값 추출용 패턴
import re as _re
_EVIDENCE_VAL_RE = _re.compile(r"=\s*(-?[\d,]+(?:\.\d+)?)")


def _parse_evidence_value(evidence: str | None) -> float | None:
    """evidence 텍스트에서 첫 번째 =숫자 패턴 추출."""
    if not evidence:
        return None
    m = _EVIDENCE_VAL_RE.search(evidence)
    if m:
        try:
            return float(m.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


def _count_dart_candidates(evidence: str | None) -> int:
    """evidence에서 =숫자 패턴 개수 = DART 후보 수."""
    if not evidence:
        return 0
    return len(_EVIDENCE_VAL_RE.findall(evidence))


def _diff_pct(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    denom = max(abs(a), abs(b), 1.0)
    return round(abs(a - b) / denom, 6)


def _auto_class(
    db: float | None,
    fg: float | None,
    dart_ev: float | None,   # evidence에서 파싱한 DART 값
    evidence: str | None,
) -> str:
    ev = (evidence or "").lower()
    if any(kw in ev for kw in ("단위", "기간", "scale", "unit", "period")):
        return "파싱단위기간오류"
    # 재작성값 차이: 다음 해 전기 재작성으로 인한 정의 차이
    if "재작성" in ev:
        return "외부소스정의차이"
    if dart_ev is not None:
        db_d = _diff_pct(db, dart_ev)
        fg_d = _diff_pct(fg, dart_ev)
        # 둘 다 None이면 판정 불가
        if db_d is None and fg_d is None:
            return "판정불가보류"
        # DB가 DART에 더 가까우면 FnGuide가 다른 것 → 외부소스정의차이
        # FnGuide가 DART에 더 가까우면 DB가 다른 것 → DART원문오류
        if db_d is not None and fg_d is not None:
            if db_d < fg_d:
                return "외부소스정의차이"  # DB ≈ DART → FnGuide 정의 차이
            else:
                return "DART원문오류"      # FnGuide ≈ DART → DB 오류 후보
        if db_d is not None and db_d <= _DIFF_THRESHOLD:
            return "외부소스정의차이"
        if fg_d is not None and fg_d <= _DIFF_THRESHOLD:
            return "DART원문오류"
    return "판정불가보류"


def main() -> None:
    conn = connect_primary_db(readonly=True)

    # ── 1. D-verdict 행 추출 (latest run per key) ──────────────────────────────
    d_rows = conn.execute("""
        WITH latest AS (
            SELECT stock_code, year, quarter, report_type, field,
                   db_value, fnguide_value, naver_value,
                   verdict, evidence, run_id,
                   ROW_NUMBER() OVER (
                       PARTITION BY stock_code, year, quarter, report_type, field
                       ORDER BY created_at DESC
                   ) AS rn
            FROM financial_field_cause_review
        )
        SELECT stock_code, year, quarter, report_type, field,
               db_value, fnguide_value, naver_value, verdict, evidence, run_id
        FROM latest
        WHERE rn = 1 AND verdict LIKE 'D%'
        ORDER BY year, stock_code, field
    """).fetchall()

    print(f"D verdict 행: {len(d_rows)}건")

    # ── 2. 종목명·결산월 로드 (stock_universe) ─────────────────────────────────
    su = {
        r[0]: {"stock_name": r[1], "settlement_month": r[2]}
        for r in conn.execute(
            "SELECT stock_code, stock_name, settlement_month FROM stock_universe"
        ).fetchall()
    }

    # ── 3. rcept_no 조회 (dart_disclosures에서) ────────────────────────────────
    # dart_raw_accounts는 2022년 일부만 있으므로 DART 원문값은 evidence에서 파싱
    # rcept_no는 dart_disclosures 보고서명+연도 매핑으로 조회
    _QUARTER_REPORT = {
        0: "사업보고서",
        1: "분기보고서",   # Q1
        2: "반기보고서",
        3: "분기보고서",   # Q3
        4: "사업보고서",
    }

    def _lookup_rcept_no(code: str, year: int, quarter: int) -> str:
        """dart_disclosures에서 해당 분기 보고서 접수번호 조회."""
        nm_like = _QUARTER_REPORT.get(quarter, "사업보고서")
        # 연도+분기에 맞는 접수일 범위
        if quarter == 0 or quarter == 4:
            yr_start, yr_end = f"{year}-11-01", f"{year + 1}-06-30"
        elif quarter == 1:
            yr_start, yr_end = f"{year}-03-01", f"{year}-07-31"
        elif quarter == 2:
            yr_start, yr_end = f"{year}-06-01", f"{year}-10-31"
        else:  # Q3
            yr_start, yr_end = f"{year}-09-01", f"{year + 1}-01-31"
        row = conn.execute("""
            SELECT rcept_no FROM dart_disclosures
            WHERE stock_code = %s AND report_nm LIKE %s
              AND rcept_dt >= %s AND rcept_dt <= %s
            ORDER BY rcept_dt ASC LIMIT 1
        """, (code, f"%{nm_like}%", yr_start, yr_end)).fetchone()
        return row[0] if row else ""

    # ── 4. 판정표 행 구성 ──────────────────────────────────────────────────────
    out_rows = []
    auto_dist: dict[str, int] = {}

    for r in d_rows:
        code, year, quarter, rtype, field = r[0], r[1], r[2], r[3], r[4]
        db_val, fg_val, nv_val, verdict, evidence, run_id = (
            r[5], r[6], r[7], r[8], r[9], r[10]
        )
        db_f = float(db_val) if db_val is not None else None
        fg_f = float(fg_val) if fg_val is not None else None

        info = su.get(code, {})
        stock_name = info.get("stock_name") or ""
        settle_mo = info.get("settlement_month")
        is_non_dec = (settle_mo is not None and int(settle_mo) != 12)

        # DART 원문값은 evidence 텍스트에서 파싱
        dart_ev = _parse_evidence_value(evidence)
        dart_cand_cnt = _count_dart_candidates(evidence)
        dart_rcept = _lookup_rcept_no(code, year, quarter)

        auto = _auto_class(db_f, fg_f, dart_ev, evidence)
        auto_dist[auto] = auto_dist.get(auto, 0) + 1

        out_rows.append({
            "stock_code": code,
            "stock_name": stock_name,
            "year": year,
            "quarter": quarter,
            "report_type": rtype,
            "field": field,
            "field_label": _FIELD_LABEL.get(field, field),
            "db_value": db_val,
            "fnguide_value": fg_val,
            "naver_value": nv_val,
            "dart_value_from_evidence": dart_ev,     # evidence 텍스트 파싱값(첫번째)
            "dart_candidate_count": dart_cand_cnt,   # evidence 내 =숫자 패턴 수
            "dart_rcept_no": dart_rcept,
            "evidence": evidence or "",
            "settlement_month": settle_mo,
            "is_non_dec_fiscal": is_non_dec,
            "is_q4_derived": (quarter == 4),
            "db_vs_dartev_diff_pct": _diff_pct(db_f, dart_ev),
            "fg_vs_dartev_diff_pct": _diff_pct(fg_f, dart_ev),
            "auto_class": auto,
            "run_id": run_id,
            "human_verdict": "",   # 사람이 채운다
            "human_note": "",      # 사람이 채운다
        })

    # ── 5. CSV 저장 ────────────────────────────────────────────────────────────
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "stock_code", "stock_name", "year", "quarter", "report_type", "field",
        "field_label", "db_value", "fnguide_value", "naver_value",
        "dart_value_from_evidence", "dart_candidate_count", "dart_rcept_no",
        "evidence", "settlement_month", "is_non_dec_fiscal", "is_q4_derived",
        "db_vs_dartev_diff_pct", "fg_vs_dartev_diff_pct",
        "auto_class", "run_id", "human_verdict", "human_note",
    ]
    with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(out_rows)
    print(f"CSV 저장: {CSV_PATH}")

    # ── 6. JSON 요약 ───────────────────────────────────────────────────────────
    dart_matched = sum(1 for r in out_rows if r["dart_value_from_evidence"] is not None)
    rcept_matched = sum(1 for r in out_rows if r["dart_rcept_no"])
    multi_cand = sum(1 for r in out_rows if r["dart_candidate_count"] > 1)
    non_dec = sum(1 for r in out_rows if r["is_non_dec_fiscal"])
    q4 = sum(1 for r in out_rows if r["is_q4_derived"])

    field_dist: dict[str, int] = {}
    for r in out_rows:
        field_dist[r["field"]] = field_dist.get(r["field"], 0) + 1

    year_dist: dict[int, int] = {}
    for r in out_rows:
        year_dist[r["year"]] = year_dist.get(r["year"], 0) + 1

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "financial_field_cause_review verdict=D (latest run per key)",
        "total_rows": len(out_rows),
        "dart_value_from_evidence_matched": dart_matched,
        "rcept_no_matched": rcept_matched,
        "multi_dart_candidate_rows": multi_cand,
        "dart_ev_match_rate_pct": round(100 * dart_matched / len(out_rows), 2) if out_rows else 0,
        "non_dec_fiscal_rows": non_dec,
        "q4_derived_rows": q4,
        "auto_class_distribution": auto_dist,
        "field_distribution": dict(sorted(field_dist.items(), key=lambda x: -x[1])),
        "year_distribution": dict(sorted(year_dist.items())),
        "csv_path": str(CSV_PATH),
        "note": (
            "human_verdict·human_note 컬럼은 사람 판정 후 채움. "
            "dart_value_from_evidence = evidence 텍스트에서 파싱한 첫 번째 =숫자 패턴. "
            "auto_class는 참고용 — DB 값 변경 없음. "
            "정정 후보(DART원문오류)는 별도 dry-run 스크립트로만 계산."
        ),
    }
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"JSON 저장: {JSON_PATH}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
