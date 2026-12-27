#!/usr/bin/env python3
"""Read-only comparison of current and pre-filter product-mix parsers."""
from __future__ import annotations

import collections
import glob
import importlib.util
import json
import subprocess
import sys
import shutil
import hashlib
import argparse
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "review"))
sys.path.insert(0, str(ROOT / "collectors"))
RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_doc")
OUT = ROOT / "research_outputs" / "product_mix_parser_compare_20261022.json"
from db_compat import connect_primary_db  # noqa: E402
from parse_business_docs_20261005 import load  # noqa: E402
from dart_product_mix_collector import extract_product_mix as current_extract  # noqa: E402


def old_extract(ref="cf1d549^"):
    source = subprocess.check_output(
        ["git", "show", f"{ref}:collectors/dart_product_mix_collector.py"],
        cwd=ROOT, text=True,
    )
    spec = importlib.util.spec_from_loader("old_product_mix_parser", loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(ROOT / "collectors/dart_product_mix_collector.py")
    exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module.extract_product_mix


def latest_docs():
    latest = {}
    for name in glob.glob(str(RAW / "*" / "20[2-9][0-9]_*.zip")):
        p = Path(name)
        year = int(p.name[:4])
        key = (p.parent.name, year)
        if key not in latest or p.name > Path(latest[key]).name:
            latest[key] = name
    return latest


def source_metadata():
    parser = ROOT / "collectors" / "dart_product_mix_collector.py"
    dirty = subprocess.check_output(["git", "status", "--short", "--", "collectors/dart_product_mix_collector.py", "scripts/review/compare_product_mix_parser_versions_20261022.py", "scripts/review/reparse_product_mix_20261006.py"], cwd=ROOT, text=True)
    return {
        "parser_hash": subprocess.check_output(["git", "hash-object", str(parser)], cwd=ROOT, text=True).strip(),
        "parser_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "executed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "git_dirty": bool(dirty.strip()),
        "related_dirty_files": [line[3:] for line in dirty.splitlines() if line],
    }


def parser_hash_at(ref):
    return subprocess.check_output(
        ["git", "rev-parse", f"{ref}:collectors/dart_product_mix_collector.py"],
        cwd=ROOT, text=True,
    ).strip()


def key_hash(keys):
    payload = "\n".join(f"{code}:{year}" for code, year in sorted(keys)).encode()
    return hashlib.sha256(payload).hexdigest()


def is_suspect_old_rows(rows):
    aggregate_tokens = ("합계", "소계", "총계", "계", "총매출", "영업수익", "계속손익", "연결합계")
    positive = [x for x in rows if (x.get("revenue") or 0) > 0]
    total = sum((x.get("revenue") or 0) for x in rows)
    labels = [str(x.get("product_name") or x.get("category") or "") for x in positive]
    agg_positive = sum(any(token in label.replace(" ", "") for token in aggregate_tokens) for label in labels)
    return bool(total > 0 and positive and (
        (len(positive) == 1 and agg_positive == 1)
        or len(positive) < max(2, len(rows) * 0.2)
        or any((x.get("revenue") or 0) >= total * 0.95 for x in positive)
    ))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline-ref", default="cf1d549^")
    args = ap.parse_args()
    current_parser_hash = subprocess.check_output(["git", "hash-object", str(ROOT / "collectors" / "dart_product_mix_collector.py")], cwd=ROOT, text=True).strip()
    baseline_parser_hash = parser_hash_at(args.baseline_ref)
    if current_parser_hash == baseline_parser_hash:
        raise SystemExit(f"meaningless comparison: baseline parser hash equals current ({current_parser_hash})")
    conn = connect_primary_db(timeout=600, readonly=True)
    revenues = collections.defaultdict(list)
    for code, year, revenue in conn.execute(
        "SELECT stock_code, year, revenue FROM financial_data WHERE is_annual AND revenue>0 AND year>=2021"
    ).fetchall():
        revenues[(code, year)].append(float(revenue))
    existing = {(code, year): float(value or 0) for code, year, value in conn.execute(
        "SELECT stock_code, year, SUM(revenue_krw) FROM company_product_mix WHERE year>=2021 GROUP BY 1,2"
    ).fetchall()}
    conn.close()
    old = old_extract(args.baseline_ref)
    stats = collections.Counter({"old_pass_current_fail": 0, "c6_status_changed": 0})
    changed = []
    status_changes = []
    evaluated_keys = set()
    no_parse_examples = []
    for key, filename in sorted(latest_docs().items()):
        evaluated_keys.add(key)
        try:
            text = load(filename)
            current, current_status, current_mul = current_extract(text)
            previous, previous_status, previous_mul = old(text)
        except Exception as exc:
            stats["parser_exception"] += 1
            if len(no_parse_examples) < 20:
                no_parse_examples.append({"key": key, "reason": "parser_exception", "error": str(exc)})
            continue
        if not current:
            stats["no_records_current"] += 1
            stats[f"no_records_status:{current_status}"] += 1
            if not previous:
                stats["no_records_both"] += 1
            else:
                stats["no_records_old_had_records"] += 1
                stats[f"no_records_cause:{current_status}"] += 1
            if len(no_parse_examples) < 20:
                no_parse_examples.append({"key": key, "reason": "no_records_current", "current_status": current_status, "previous_status": previous_status})
            continue
        current_total = sum((r.get("revenue") or 0) * current_mul for r in current)
        previous_total = sum((r.get("revenue") or 0) * previous_mul for r in previous)
        def cause_tag():
            if current_total == 0 and previous_total > 0:
                return "subtotal_fallback_missing"
            if previous_total and 1.9 <= current_total / previous_total <= 2.1:
                return "aggregate_name_or_duplicate_sum"
            if current_total < previous_total:
                return "subtotal_fallback_missing"
            if current_total > previous_total and any("영업수익" in str(r.get("product_name")) for r in current):
                return "operating_revenue_policy"
            return "other"
        def passes(total):
            return any(abs(total - rev) <= abs(rev) * 0.02 for rev in revenues.get(key, []))
        current_pass, previous_pass = passes(current_total), passes(previous_total)
        if previous_pass and not current_pass:
            stats["old_pass_current_fail"] += 1
            stats[f"cause:{cause_tag()}"] += 1
            if previous_total and 1.8 <= current_total / previous_total <= 2.2:
                four_class = "double_sum"
            elif current_total == 0 or not current or all(not (r.get("revenue") or 0) for r in current):
                four_class = "empty_or_zero"
            elif previous_total and current_total < previous_total * 0.9:
                four_class = "missing_or_reduced"
            else:
                four_class = "partial_overlap"
            stats[f"regression_4class:{four_class}"] += 1
            if len(changed) < 300:
                changed.append({"stock_code": key[0], "year": key[1], "source_zip": filename, "old_total": previous_total, "new_total": current_total, "cause_tag": cause_tag(), "regression_4class": four_class, "old_rows": previous, "new_rows": current, "old_status": previous_status, "new_status": current_status})
        if current_pass != previous_pass:
            stats["c6_status_changed"] += 1
            status_changes.append({"stock_code": key[0], "year": key[1], "old_pass": previous_pass, "current_pass": current_pass, "old_total": previous_total, "new_total": current_total})
    regression_classes = collections.Counter()
    regression_examples = collections.defaultdict(list)
    for row in changed:
        old_total, new_total = row["old_total"], row["new_total"]
        if old_total and 1.8 <= new_total / old_total <= 2.2:
            kind = "double_sum"
        elif new_total == 0 or not row["new_rows"] or all(not (r.get("revenue") or 0) for r in row["new_rows"]):
            kind = "empty_or_zero"
        elif old_total and new_total < old_total * 0.9:
            kind = "missing_or_reduced"
        else:
            kind = "partial_overlap_or_other"
        regression_classes[kind] += 1
        if len(regression_examples[kind]) < 10:
            regression_examples[kind].append({"stock_code": row["stock_code"], "year": row["year"], "old_total": old_total, "new_total": new_total})
    report = {
        "baseline_commit": args.baseline_ref,
        "baseline_parser_hash": baseline_parser_hash,
        "current_parser_hash": current_parser_hash,
        **source_metadata(),
        "stats": dict(stats),
        "old_pass_current_fail_count": len(changed),
        "regression_classes": dict(regression_classes),
        "regression_examples": dict(regression_examples),
        "no_records_current": stats.get("no_records_current", 0),
        "no_records_both": stats.get("no_records_both", 0),
        "no_records_regression_current_not_both": stats.get("no_records_current", 0) - stats.get("no_records_both", 0),
        "old_pass_current_fail_rows": changed,
        "c6_status_change_rows": status_changes,
        "c6_status_change_direction": {"improved": sum(1 for x in status_changes if not x["old_pass"] and x["current_pass"]), "worsened": sum(1 for x in status_changes if x["old_pass"] and not x["current_pass"])},
        "no_parse_examples": no_parse_examples,
        "evaluated_key_count": len(evaluated_keys),
        "evaluated_key_hash": key_hash(evaluated_keys),
    }
    grouped = collections.defaultdict(lambda: {"years": [], "classes": [], "rows": []})
    for row in changed:
        grouped[row["stock_code"]]["years"].append(row["year"])
        grouped[row["stock_code"]]["classes"].append(row["regression_4class"])
        grouped[row["stock_code"]]["rows"].append({"year": row["year"], "old_total": row["old_total"], "new_total": row["new_total"], "source_zip": row["source_zip"]})
    report["regression_by_stock"] = [
        {"stock_code": code, "years": sorted(v["years"]), "classes": sorted(set(v["classes"])), "rows": v["rows"]}
        for code, v in sorted(grouped.items())
    ]
    report["regression_stock_count"] = len(grouped)
    suspects = []
    for row in changed:
        if is_suspect_old_rows(row["old_rows"]):
            suspects.append(row)
    report["suspect_old_pass"] = suspects
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    versioned = OUT.with_name(f"{OUT.stem}_{report['executed_at'].replace(':','').replace('+09:00','')}_{report['parser_commit'][:7]}.json")
    shutil.copy2(OUT, versioned)
    print(json.dumps({"stats": report["stats"], "output": str(OUT)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
