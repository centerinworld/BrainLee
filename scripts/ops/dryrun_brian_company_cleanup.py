"""Read-only dry-run for Brian_RAG company profile cleanup."""
from __future__ import annotations

import csv
import json
import random
import re
from pathlib import Path

import psycopg2
import sys
sys.path.insert(0, "/Volumes/Realtek_NVME/Brian_RAG")
from ingestion.report_meta import canonical_sector
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from theme_company import dart_overview

OUT = Path(__file__).resolve().parents[2] / "research_outputs" / "cherry_notes" / "brian_company_cleanup_dryrun"
HAN = re.compile(r"[\u4e00-\u9fff]")
SPECIAL = {
    "에이블씨엔씨": ("화장품/뷰티", "K-컬처 원자료가 뷰티 기업을 포함하므로 회사 사업 기준으로 보정"),
    "아스테라시스": ("화장품/뷰티", "미용 의료기기; 화장품/뷰티 우선 보정, 바이오 대안은 별도 검토"),
    "모나용평": ("레저/관광", "리조트·레저 사업"),
    "CJ": (None, "지주사 보류"),
    "아이비김영": (None, "교육 회사; canonical sector 부적합으로 보류"),
    "크레버스": (None, "교육 회사; canonical sector 부적합으로 보류"),
    "AJ네트웍스": (None, "렌탈·유통 복합 사업; 회사별 확인 필요"),
    "롯데렌탈": (None, "렌탈 복합 사업; 회사별 확인 필요"),
    "비큐AI": (None, "데이터·AI 사업; 회사별 확인 필요"),
    "옵트론텍": ("전자부품/디스플레이", "카메라용 광학필터"),
    "제이앤티씨": ("전자부품/디스플레이", "전자부품·커버글라스"),
    "아비코전자": ("전자부품/디스플레이", "수동소자·전자부품"),
    "DMS": ("전자부품/디스플레이", "디스플레이 장비·전자부품"),
    "인탑스": ("전자부품/디스플레이", "전자기기·부품 제조"),
    "빅솔론": ("전자부품/디스플레이", "프린터·전자기기 부품"),
    "포스뱅크": ("전자부품/디스플레이", "POS 단말·전자기기"),
    "영우디에스피": ("전자부품/디스플레이", "디스플레이 검사장비"),
    "야스": ("전자부품/디스플레이", "OLED 증착·디스플레이 장비"),
    "하이비젼시스템": ("전자부품/디스플레이", "카메라모듈 검사장비"),
    "아이디피": ("전자부품/디스플레이", "카드 프린터·전자기기"),
    "덕산네오룩스": ("전자부품/디스플레이", "OLED 소재"),
    "육일씨엔에쓰": ("전자부품/디스플레이", "커버유리·전자부품"),
    "도우인시스": ("전자부품/디스플레이", "커버글라스·전자부품"),
    "삼화전기": ("전자부품/디스플레이", "콘덴서·수동소자"),
    "에브리봇": ("유통/소비재", "로봇청소기·가전 소비재"),
    "LS티라유텍": ("IT/소프트웨어/AI", "MES·스마트팩토리 소프트웨어 매출과 DART 사업 개요"),
    "DSR": ("철강/금속", "와이어로프·스테인리스 와이어"),
    "SNT홀딩스": (None, "지주회사; 자동 업종 정정 보류"),
    "와이제이링크": ("전자부품/디스플레이", "SMT 장비·Conveyor/Loader"),
    "에이아이코리아": ("2차전지", "2차전지 중앙전해액공급시스템 53.5%"),
    "코윈로보틱스": (None, "자동화시스템 85.3%; 2차전지는 9.4%라 자동 정정 보류"),
    "엠씨넥스": ("전자부품/디스플레이", "휴대폰용 카메라모듈 70.3%; 자동차용 28.6%"),
    "KX": (None, "골프장 45.7%·반도체 재료 40.0% 복합 사업; 엔터 자동 분류 보류"),
    "이상네트웍스": (None, "전시회 개최·운영 69.9%; canonical 업종 자동 분류 보류"),
    "LS머트리얼즈": (None, "알루미늄 사업 최대 비중; 철강/금속·전자부품 판단 보류"),
}


def main() -> None:
    brian = psycopg2.connect(host="127.0.0.1", port=5433, dbname="brian_rag", user="postgres")
    stock = psycopg2.connect(host="127.0.0.1", port=5432, dbname="stock_dashboard", user="stock_dashboard", password="REDACTED_DB_PASSWORD")
    try:
        bc = brian.cursor()
        bc.execute("SELECT company_name, stock_code, sector, technologies_owned, summary FROM companies ORDER BY company_name")
        companies = bc.fetchall()
        sc = stock.cursor()
        sc.execute("""
            SELECT stock_code, (evidence_json::jsonb)->>'value', (evidence_json::jsonb)->>'field', confidence,
                   (evidence_json::jsonb)->>'stock_name'
            FROM stock_sector_membership_v2
            WHERE status <> 'rejected' AND (evidence_json::jsonb)->>'value' IS NOT NULL
            ORDER BY stock_code, is_primary DESC, confidence DESC NULLS LAST, updated_at DESC
        """)
        refs = {}
        for code, value, field, confidence, stock_name in sc.fetchall():
            refs.setdefault(str(code), []).append({"value": value, "field": field, "confidence": confidence, "stock_name": stock_name})

        codes = [str(r[1]) for r in companies if r[1]]
        mix = {}
        if codes:
            marks = ",".join(["%s"] * len(codes))
            sc.execute(f"SELECT stock_code, year, product_name, category, revenue_pct FROM company_product_mix WHERE stock_code IN ({marks}) ORDER BY stock_code, year DESC, revenue_pct DESC NULLS LAST", codes)
            for code, year, product, category, pct in sc.fetchall():
                bucket = mix.setdefault(str(code), {"year": year, "items": []})
                if bucket["year"] == year and len(bucket["items"]) < 2:
                    bucket["items"].append((product or category or "미상", pct))

        rows = []
        hanja_rows = []
        unmatched = []
        for name, code, current, tech, summary in companies:
            code_key = str(code) if code else ""
            ref_list = refs.get(code_key, [])
            ref = ref_list[0] if ref_list else None
            if not ref:
                if code:
                    unmatched.append({"company": name, "stock_code": code})
            if HAN.search(" ".join(tech or []) + " " + (summary or "")):
                hanja_rows.append({"company": name, "stock_code": code})
            mapped = canonical_sector(ref["value"]) if ref else None
            evidence_text = " ".join(str(x.get("value") or "") + " " + str(x.get("field") or "") for x in ref_list)
            if re.search(r"전자부품|디스플레이|카메라.?모듈|광학|수동소자|OLED|커버글라스", evidence_text, re.I):
                mapped = "전자부품/디스플레이"
            if name in SPECIAL:
                mapped = SPECIAL[name][0]
            if current == "IT/소프트웨어/AI" and mapped and mapped != current:
                rows.append({
                    "회사": name, "종목코드": code or "", "현재 업종": current,
                    "바꿀 업종": mapped,
                    "v2 근거": SPECIAL[name][1] if name in SPECIAL else f"raw={ref['value']}; field={ref['field']}; confidence={ref['confidence']}; primary membership",
                })

        OUT.mkdir(parents=True, exist_ok=True)
        first_group = {"조선/방산/기계", "반도체", "전자부품/디스플레이", "자동차", "2차전지", "제약/바이오", "금융(은행/보험/증권)", "에너지", "화학/정유"}
        for row in rows:
            code = str(row["종목코드"])
            items = mix.get(code, {}).get("items", [])
            row["제품 매출 근거"] = "; ".join(f"{p} {float(pct):.1f}%" if pct is not None else str(p) for p, pct in items) or "제품 매출 자료 없음"
            overview = dart_overview(code, max_chars=240) or {}
            row["DART 사업 개요"] = overview.get("text", "사업 개요 원문 없음")
            row["묶음"] = "1차" if row["바꿀 업종"] in first_group else "2차"
            known = row["회사"] in SPECIAL and SPECIAL[row["회사"]][0] is not None
            if known:
                row["표본 판정"] = "틀림→보정"
            elif row["회사"] in SPECIAL and SPECIAL[row["회사"]][0] is None:
                row["표본 판정"] = "보류"
            else:
                row["표본 판정"] = "맞음" if row["제품 매출 근거"] != "제품 매출 자료 없음" or row["DART 사업 개요"] != "사업 개요 원문 없음" else "보류"
            row["판정 근거"] = SPECIAL[row["회사"]][1] if known else "제품 매출 구성·DART 사업 개요를 확인해야 함"
        with (OUT / "sector_cleanup_candidates.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["회사", "종목코드", "현재 업종", "바꿀 업종", "v2 근거", "제품 매출 근거", "DART 사업 개요", "묶음", "표본 판정", "판정 근거"])
            writer.writeheader(); writer.writerows(rows)
        sample = random.Random(20261022).sample(rows, min(20, len(rows)))
        hold_names = ["KX", "이상네트웍스", "LS머트리얼즈", "SNT홀딩스", "코윈로보틱스"]
        hold_rows = [{"회사": n, "판정": "보류", "근거": SPECIAL[n][1]} for n in hold_names]
        (OUT / "hold_companies.json").write_text(json.dumps(hold_rows, ensure_ascii=False, indent=2), encoding="utf-8")
        (OUT / "dryrun_summary.json").write_text(json.dumps({
            "read_only": True,
            "hanja_rule": "companies.technologies_owned elements OR companies.summary contains Unicode Han U+4E00-U+9FFF",
            "hanja_rows": len(hanja_rows),
            "sector_rule": "sector = IT/소프트웨어/AI AND primary stock_sector_membership_v2 value exists AND value != IT",
            "sector_candidates": len(rows),
            "first_group_candidates": sum(r["묶음"] == "1차" for r in rows),
            "second_group_candidates": sum(r["묶음"] == "2차" for r in rows),
            "special_review": SPECIAL,
            "hold_companies": hold_rows,
            "unmatched_excluded": len(unmatched),
            "unmatched": unmatched,
            "random_seed": 20261022,
            "sample_20": sample,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"csv": str(OUT / "sector_cleanup_candidates.csv"), "summary": str(OUT / "dryrun_summary.json"), "sector_candidates": len(rows), "hanja_rows": len(hanja_rows), "unmatched_excluded": len(unmatched)}, ensure_ascii=False))
    finally:
        brian.close(); stock.close()


if __name__ == "__main__":
    main()
