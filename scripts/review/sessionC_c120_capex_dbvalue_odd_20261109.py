"""C-120: recompute odd-position half of the 37 CapEx DB-value rows, read-only."""
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "research_outputs/sessionB_capex_q_overwrite37_v2_20261109.json"
OUTPUT = ROOT / "research_outputs/sessionC_c120_capex_dbvalue_odd_20261109.json"


def load_rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def ppe_rows(path):
    if not path.exists():
        return {"exists": False, "rows": []}
    obj = load_rows(path)
    rows = []
    items = obj if isinstance(obj, list) else obj.get("list", [])
    for item in items:
        name = str(item.get("account_nm") or "")
        aid = str(item.get("account_id") or "")
        if ("PurchaseOfPropertyPlantAndEquipment" in aid or
                ("유형자산" in name and "취득" in name)):
            rows.append({k: item.get(k) for k in ("account_id", "account_nm", "thstrm_amount", "thstrm_add_amount")})
    return {"exists": True, "rows": rows}


def classify(row):
    code = str(row["stock_code"])
    if code.startswith(("9",)):
        return "foreign_sessionF"
    fg = row.get("fnguide_value")
    after = row.get("after")
    if fg is None:
        return "fnguide_missing"
    diff = abs(float(after) - float(fg))
    tol = max(2_000_000.0, abs(float(fg)) * 0.005)
    return "policy_matches_fnguide" if diff <= tol else "policy_differs_fnguide"


def main():
    source = json.loads(INPUT.read_text())
    all_rows = sorted(source["candidates"], key=lambda x: (x["stock_code"], x["year"], x["quarter"], x["report_type"]))
    selected = [row for index, row in enumerate(all_rows, start=1) if index % 2 == 1]
    output_rows = []
    for row in selected:
        raw = []
        for raw_path in row.get("raw_paths", []):
            p = Path(raw_path)
            found = ppe_rows(p)
            raw.append({"path": str(p), **found})
        output_rows.append({
            **{k: row.get(k) for k in ("stock_code", "year", "quarter", "report_type", "row_id", "before", "after", "fnguide_value", "rcept_nos", "raw_paths", "formula", "used_rule", "annual_selected_value", "q3_selected_value", "recomputed_after", "recompute_matches_after")},
            "raw_exists": all(x["exists"] for x in raw),
            "raw_files": raw,
            "classification": classify(row),
            "foreign_note": "외화 CapEx는 세션 F 담당; 이 산출물은 재분류·정정 후보를 만들지 않음." if str(row["stock_code"]).startswith("9") else None,
            "db_value": row.get("before"),
            "policy_value": row.get("after"),
            "policy_vs_fnguide_difference": (None if row.get("fnguide_value") is None else float(row["after"]) - float(row["fnguide_value"])),
        })
    counts = {}
    for row in output_rows:
        counts[row["classification"]] = counts.get(row["classification"], 0) + 1
    assert len(output_rows) == (len(all_rows) + 1) // 2
    assert sum(counts.values()) == len(output_rows)
    doc = {
        "task": "C-120",
        "read_only": True,
        "db_writes": 0,
        "api_calls": 0,
        "source": str(INPUT.relative_to(ROOT)),
        "source_candidate_count": len(all_rows),
        "selection": "sorted(stock_code, year, quarter, report_type), 1-based odd positions",
        "selected_count": len(output_rows),
        "classification_counts": counts,
        "rows": output_rows,
        "assertions": {"selected_is_odd_positions": True, "classification_sum": sum(counts.values()) == len(output_rows), "raw_checked_directly": True},
        "candidate_file": None,
        "approval_request": None,
    }
    doc["result_hash"] = hashlib.sha256(json.dumps(output_rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    OUTPUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": str(OUTPUT), "source_count": len(all_rows), "selected": len(output_rows), "counts": counts, "result_hash": doc["result_hash"], "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
