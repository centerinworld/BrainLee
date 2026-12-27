#!/usr/bin/env python3
"""제품별 매출(company_product_mix) 2021+ 재파싱 — 저장된 사업보고서 원문 + 고친 표 파서(TE·TU 셀) (2026-10-06, docs/OPEN_ITEMS.md C6).

예전 수집기(dart_product_mix_collector)는 표 셀 <TE>를 버려 2023년 이후 XBRL형 표의 값이 빠질 수 있었다.
판정: 새 파싱의 품목 합계가 연간 매출(financial_data, CFS 또는 OFS)과 2% 이내면 'ok'.
  기존 행이 없거나, 기존 합계는 매출과 안 맞는데 새 합계는 맞으면 → 교체(백업). 둘 다 맞거나 새 것이 안 맞으면 → 그대로.
기본 dry-run, --apply.
"""
import argparse
import collections
import glob
import re
import sys
import json
import shutil
import hashlib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "collectors"))
sys.path.insert(0, str(ROOT / "scripts" / "review"))
from db_compat import connect_primary_db  # noqa: E402
from dart_product_mix_collector import extract_product_mix  # noqa: E402
from parse_business_docs_20261005 import load  # noqa: E402

RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_doc")
DRYRUN_REPORT = ROOT / "research_outputs" / "product_mix_reparse_dryrun_latest.json"


def source_metadata():
    parser = ROOT / "collectors" / "dart_product_mix_collector.py"
    dirty = __import__("subprocess").check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).splitlines()
    return {
        "parser_hash": __import__("subprocess").check_output(["git", "hash-object", str(parser)], cwd=ROOT, text=True).strip(),
        "parser_commit": __import__("subprocess").check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "git_dirty": bool(dirty),
        "related_dirty_files": [line[3:] for line in dirty if any(token in line for token in ("product_mix", "dart_product_mix", "reparse_product"))],
    }


def key_hash(keys):
    payload = "\n".join(f"{code}:{year}" for code, year in sorted(keys)).encode()
    return hashlib.sha256(payload).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    # The default path is a genuine read-only dry-run. --apply is the sole
    # path allowed to open a writable primary connection.
    conn = connect_primary_db(timeout=600, readonly=not a.apply)
    rev = collections.defaultdict(list)
    for c_, y, v in map(tuple, conn.execute("SELECT stock_code, year, revenue FROM financial_data WHERE is_annual AND revenue>0 AND year>=2021").fetchall()):
        rev[(c_, y)].append(v)
    cur = collections.defaultdict(float)
    for c_, y, v in map(tuple, conn.execute("SELECT stock_code, year, SUM(revenue_krw) FROM company_product_mix WHERE year>=2021 GROUP BY 1,2").fetchall()):
        cur[(c_, y)] = v or 0
    if a.apply:
        conn.commit()
    conn.close()
    latest = {}
    for f in glob.glob(str(RAW / "*" / "20[2-9][0-9]_*.zip")):
        p = Path(f)
        m = re.match(r"(\d{4})_(\d+)\.zip$", p.name)
        if m and int(m.group(1)) >= 2021:
            k = (p.parent.name, int(m.group(1)))
            if k not in latest or m.group(2) > latest[k][1]:
                latest[k] = (f, m.group(2))
    input_keys = set(latest)
    ok = lambda s, k: any(abs(s - r) <= abs(r) * 0.02 for r in rev.get(k, []))
    st, plan = collections.Counter(), []
    evaluated = old_pass = new_pass = double_total_remaining = 0
    tolerance_counts = {
        "new": {"relative_2pct": 0, "relative_1pct": 0, "absolute_2m_krw": 0},
        "existing": {"relative_2pct": 0, "relative_1pct": 0, "absolute_2m_krw": 0},
    }
    evaluated_keys = set()
    double_total_examples = []
    examples = []
    for k, (f, rc) in sorted(latest.items()):
        try:
            recs, parse_status, mul = extract_product_mix(load(f))
        except Exception:
            st["파싱 예외"] += 1
            continue
        tot = sum((q["revenue"] or 0) * mul for q in recs)
        if not recs or tot <= 0:
            st["새 파싱 없음"] += 1
            st[f"새 파싱 없음:{'zero_total' if recs else parse_status}"] += 1
            continue
        new_ok, old_ok = ok(tot, k), ok(cur.get(k, 0), k)
        evaluated += 1
        evaluated_keys.add(k)
        refs = rev.get(k, [])
        for label, value in (("new", tot), ("existing", cur.get(k, 0))):
            if any(abs(value - r) <= abs(r) * 0.02 for r in refs):
                tolerance_counts[label]["relative_2pct"] += 1
            if any(abs(value - r) <= abs(r) * 0.01 for r in refs):
                tolerance_counts[label]["relative_1pct"] += 1
            if any(abs(value - r) <= 2_000_000 for r in refs):
                tolerance_counts[label]["absolute_2m_krw"] += 1
        old_pass += int(old_ok)
        new_pass += int(new_ok)
        # Near-equal product rows can be legitimate. Flag only a parsed total
        # that is about twice the annual-revenue reference used by C6.
        annual_refs = rev.get(k, [])
        is_double_total = any(ref > 0 and 1.9 <= (tot / ref) <= 2.1 for ref in annual_refs)
        if len(recs) >= 3 and is_double_total:
            values = [(row.get("revenue") or 0) * mul for row in recs]
            total = sum(values)
            if any(rest > 0 and abs(value - rest) / rest < 0.005
                   for value in values for rest in (total - value,)):
                double_total_remaining += 1
                if len(double_total_examples) < 100:
                    double_total_examples.append({
                        "stock_code": k[0], "year": k[1], "source_zip": f,
                        "records": recs, "total": total,
                    })
        if new_ok and (k not in cur or not old_ok):
            plan.append((k, rc, recs, mul, tot))
            st["교체(새 것만 매출과 일치)" if k in cur else "추가(기존 없음)"] += 1
            if len(examples) < 20:
                examples.append({"stock_code": k[0], "year": k[1], "old_total": cur.get(k, 0), "new_total": tot, "old_pass": old_ok, "new_pass": new_ok, "action": "replace" if k in cur else "add"})
        else:
            st["유지(기존도 일치)" if old_ok else ("유지(새 것도 불일치)" if not new_ok else "유지")] += 1
    report = {
        "mode": "apply" if a.apply else "dry-run",
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": not a.apply,
        "db_writes": 0 if not a.apply else None,
        "evaluated_stock_years": evaluated,
        "existing_c6_pass": old_pass,
        "new_c6_pass": new_pass,
        "existing_c6_pass_rate_pct": round(old_pass / evaluated * 100, 2) if evaluated else None,
        "new_c6_pass_rate_pct": round(new_pass / evaluated * 100, 2) if evaluated else None,
        "double_total_remaining": double_total_remaining,
        "double_total_examples": double_total_examples,
        "c6_tolerance_sensitivity": tolerance_counts,
        "stats": dict(st),
        "examples": examples,
        "evaluated_key_count": len(evaluated_keys),
        "evaluated_key_hash": key_hash(evaluated_keys),
        "input_key_count": len(input_keys),
        "input_key_hash": key_hash(input_keys),
        **source_metadata(),
    }
    if not a.apply:
        DRYRUN_REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        versioned = DRYRUN_REPORT.with_name(f"{DRYRUN_REPORT.stem}_{report['checked_at'].replace(':','').replace('-','')}_{report['parser_commit'][:7]}.json")
        shutil.copy2(DRYRUN_REPORT, versioned)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not a.apply or not plan:
        return
    run_id = f"product_mix_reparse_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    conn = connect_primary_db(timeout=600)
    conn.execute("CREATE TABLE IF NOT EXISTS company_product_mix_backup_20261006 AS SELECT *, CAST(NULL AS TEXT) run_id FROM company_product_mix WHERE false")
    for (code, y), rc, recs, mul, tot in plan:
        conn.execute("INSERT INTO company_product_mix_backup_20261006 SELECT *, ? FROM company_product_mix WHERE stock_code=? AND year=?", (run_id, code, y))
        conn.execute("DELETE FROM company_product_mix WHERE stock_code=? AND year=?", (code, y))
        conn.executemany("""INSERT INTO company_product_mix(stock_code, year, category, product_name, revenue_krw, revenue_pct, rcept_no, source)
                            VALUES (?,?,?,?,?,?,?,?)""",
                         [(code, y, q["category"], q["product_name"], q["revenue"] * mul, round(q["revenue"] * mul / tot * 100, 2), rc, "dart_doc_cache_v2") for q in recs])
    conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
    conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",
                 (datetime.now().isoformat(timespec="seconds"), "company_product_mix", "제품별 매출 2023+ 재파싱", len(plan),
                  "새 파싱 품목 합계 = 연간 매출(2%)일 때만, 기존이 없거나 기존 합계가 매출과 안 맞을 때", str(dict(st)), "", "scripts/review/reparse_product_mix_20261006.py", run_id))
    conn.commit()
    print("적용 완료", run_id, len(plan))


if __name__ == "__main__":
    main()
