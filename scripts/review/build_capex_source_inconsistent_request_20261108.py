"""Build the read-only Session 1 request for CapEx source inconsistencies."""
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "research_outputs/sessionA_capex_val70_v5_20261107.json"
OUTPUT = ROOT / "research_outputs/sessionA_source_inconsistent36_request_20261108.json"
REPORT_CODES = {0: "11011", 1: "11013", 2: "11012", 3: "11014", 4: "11011"}


def inconsistency_description(values: dict) -> str:
    ordered = [values.get(str(q)) for q in (1, 2, 3, 0)]
    reasons = []
    for left, right in zip(ordered, ordered[1:]):
        if left is not None and right is not None and abs(right) < abs(left):
            reasons.append("누계 감소")
            break
    for left, right in zip(ordered, ordered[1:]):
        if left is not None and right is not None and left * right < 0:
            reasons.append("부호 혼재")
            break
    return ", ".join(reasons) if reasons else "누계/부호 정합성 재확인"


def main() -> None:
    source = json.loads(INPUT.read_text())
    rows = source.get("source_inconsistent", [])
    if len(rows) != 36:
        raise SystemExit(f"SOURCE_INCONSISTENT_COUNT expected=36 actual={len(rows)}")

    requests = []
    for row in rows:
        q = int(row["quarter"])
        requests.append(
            {
                "key": {
                    "stock_code": str(row["stock_code"]),
                    "year": int(row["year"]),
                    "quarter": q,
                    "report_type": row["report_type"],
                    "field": row["field"],
                },
                "request_type": "DART_LIST_RECTIFICATION_CHECK",
                "requested_to": "세션1",
                "report_code": REPORT_CODES[q],
                "period_basis": "Q4 D-6" if q == 4 else ("annual" if q == 0 else f"Q{q}"),
                "inconsistency": {
                    "description": inconsistency_description(row.get("raw_period_values") or {}),
                    "raw_period_values": row.get("raw_period_values"),
                    "raw_paths": row.get("raw_paths", []),
                    "db_value": row.get("db_value_rechecked", row.get("db_value")),
                    "fnguide_value": row.get("fnguide_value"),
                    "naver_value": row.get("naver_value"),
                },
                "action": "같은 기간 list.json에서 기재정정 공시를 확인하고 rcept_no·접수일을 회신",
                "status": "PENDING_RESTATEMENT_CHECK",
            }
        )

    result = {
        "read_only": True,
        "db_writes": 0,
        "source": str(INPUT.relative_to(ROOT)),
        "request_count": len(requests),
        "assertions": {"source_inconsistent_count": len(requests) == 36},
        "requests": requests,
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": str(OUTPUT), "request_count": len(requests), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
