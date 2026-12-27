"""Apply the approved Brian_RAG company cleanup with backup and read-back."""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs" / "cherry_notes" / "brian_company_cleanup_dryrun"
CSV_PATH = OUT / "sector_cleanup_candidates.csv"
HAN = re.compile(r"[\u4e00-\u9fff]")
APPROVAL = (
    "업종 119건(업종 필드만 잠금)과 한자 77건 필드 정정을 승인한다. "
    "백업 → 업종 119건 적용(sector_source='curated') → 한자 77건 해당 필드만 별도 UPDATE로 비움 → "
    "companies 다시 읽어 대조(업종 119건 일치, 정정 대상 외 필드·행이 변하지 않았는지 확인) → 결과 보고. "
    "승인 근거에 이 문장을 그대로 기록하라. 그리고 chunk-sync 기록의 '전체 PG chunks 575개'는 "
    "이번 실행분이므로 실제 전체(486,245개, 문서 28,571개)로 정정하라"
)


def conn():
    return psycopg2.connect(host="127.0.0.1", port=5433, dbname="brian_rag", user="postgres")


def main() -> None:
    rows = list(csv.DictReader(CSV_PATH.open(encoding="utf-8-sig")))
    sector_rows = [r for r in rows if r["표본 판정"] != "보류"]
    if len(sector_rows) != 119:
        raise RuntimeError(f"expected 119 sector rows, got {len(sector_rows)}")

    c = conn()
    try:
        with c.cursor() as cur:
            cur.execute("SELECT company_name, stock_code, sector, technologies_owned, summary, extraction_source, sector_source FROM companies ORDER BY company_name")
            before_all = [dict(zip([d[0] for d in cur.description], row)) for row in cur.fetchall()]
            hanja_before = [r for r in before_all if HAN.search(" ".join(r["technologies_owned"] or []) + " " + (r["summary"] or ""))]
            if len(hanja_before) != 77:
                raise RuntimeError(f"expected 77 hanja rows, got {len(hanja_before)}")

        stamp = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d_%H%M%S")
        backup = OUT / f"backup_before_apply_{stamp}.json"
        backup.write_text(json.dumps({"created_at": stamp, "approval": APPROVAL, "companies": before_all}, ensure_ascii=False, default=str, indent=2), encoding="utf-8")

        with c:
            with c.cursor() as cur:
                for r in sector_rows:
                    cur.execute(
                        """UPDATE companies
                           SET sector = %s, sector_source = 'curated', updated_at = CURRENT_TIMESTAMP
                         WHERE stock_code = %s AND sector = %s
                         RETURNING company_name, stock_code, sector""",
                        (r["바꿀 업종"], r["종목코드"], r["현재 업종"]),
                    )
                    if cur.rowcount != 1:
                        raise RuntimeError(f"sector update did not match exactly once: {r}")

                # Deliberately clear only the Han-contaminated fields; do not set extraction_source or lock them.
                for r in hanja_before:
                    cur.execute(
                        """UPDATE companies
                           SET summary = CASE WHEN summary IS NOT NULL AND summary ~ '[\\u4e00-\\u9fff]' THEN NULL ELSE summary END,
                               technologies_owned = COALESCE((SELECT array_agg(x) FROM unnest(technologies_owned) AS x WHERE x !~ '[\\u4e00-\\u9fff]'), ARRAY[]::text[]),
                               updated_at = CURRENT_TIMESTAMP
                         WHERE stock_code = %s""",
                        (r["stock_code"],),
                    )

        with c.cursor() as cur:
            cur.execute("SELECT company_name, stock_code, sector, technologies_owned, summary, extraction_source, sector_source FROM companies ORDER BY company_name")
            after_all = [dict(zip([d[0] for d in cur.description], row)) for row in cur.fetchall()]

        after_by_code = {str(r["stock_code"]): r for r in after_all}
        sector_failures = [
            {"stock_code": r["종목코드"], "expected": r["바꿀 업종"], "actual": after_by_code.get(r["종목코드"], {}).get("sector")}
            for r in sector_rows if after_by_code.get(r["종목코드"], {}).get("sector") != r["바꿀 업종"]
        ]
        locked_failures = [r["종목코드"] for r in sector_rows if after_by_code.get(r["종목코드"], {}).get("sector_source") != "curated"]
        hanja_after = [r for r in after_all if HAN.search(" ".join(r["technologies_owned"] or []) + " " + (r["summary"] or ""))]
        changed_unexpected = []
        before_by_code = {str(r["stock_code"]): r for r in before_all}
        for code, old in before_by_code.items():
            new = after_by_code[code]
            allowed = code in {str(r["종목코드"]) for r in sector_rows} or code in {str(r["stock_code"]) for r in hanja_before}
            for field in ("company_name", "stock_code", "extraction_source"):
                if old[field] != new[field]:
                    changed_unexpected.append({"code": code, "field": field, "before": old[field], "after": new[field]})
            if not allowed and any(old[f] != new[f] for f in ("sector", "technologies_owned", "summary", "sector_source")):
                changed_unexpected.append({"code": code, "field": "out_of_scope", "before": old, "after": new})

        result = {
            "approval": APPROVAL,
            "backup": str(backup),
            "sector_requested": len(sector_rows),
            "sector_verified": len(sector_rows) - len(sector_failures),
            "sector_failures": sector_failures,
            "sector_lock_failures": locked_failures,
            "hanja_before": len(hanja_before),
            "hanja_cleared": len(hanja_before) - len(hanja_after),
            "hanja_remaining": len(hanja_after),
            "unexpected_changes": changed_unexpected,
            "pass": not sector_failures and not locked_failures and not hanja_after and not changed_unexpected,
            "chunk_sync_correction": {"run_chunks": 575, "actual_total_pg_chunks": 486245, "actual_total_documents": 28571},
        }
        (OUT / "apply_result_20261022.json").write_text(json.dumps(result, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, default=str))
    finally:
        c.close()


if __name__ == "__main__":
    main()
