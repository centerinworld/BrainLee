from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "research_outputs/fnguide_priority_20261105.json"
OUT = ROOT / "research_outputs/fnguide_priority_20261107.json"


def main() -> None:
    source = json.loads(SOURCE.read_text())
    priority = list(source.get("priority", []))
    priority = [row for row in priority if str(row.get("stock_code")) != "104830"]
    priority.insert(
        0,
        {
            "stock_code": "104830",
            "unresolved_cells": None,
            "reasons": {"cash_flow_source_review": 1},
            "manual_priority": "first_day_front",
            "note": "사용자 지정: 현금흐름 원문 확인을 첫날 목록 맨 앞에 배치",
        },
    )
    first_day = priority[:125]
    result = {
        "run_id": "fnguide_priority_20261107_v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "db_writes": 0,
        "read_only": True,
        "source_artifact": str(SOURCE.relative_to(ROOT)),
        "counts": source.get("counts", {}),
        "summary": {
            "priority_stocks": len(priority),
            "source_priority_stocks": len(source.get("priority", [])),
            "first_day_stocks": len(first_day),
            "first_day_known_unresolved_cells": sum(
                int(row["unresolved_cells"] or 0) for row in first_day
            ),
            "manual_front_stocks": 1,
        },
        "daily_quota": source.get("daily_quota", {}),
        "selection_rule": "existing unresolved_cells descending order, with 104830 manually prepended",
        "priority": priority,
        "first_day": first_day,
        "modified_files": [str(OUT.relative_to(ROOT))],
        "application_window": "2026-11-07 00:00 KST 이후",
        "api_limit_contract": {
            "collector": "scripts/review/sessionC_fnguide_fetch_20261104.py",
            "request_path": "collectors.fnguide_financial_collector.fetch_fnguide_all -> api_limiter.get('FNGUIDE', ...)",
            "daily_limit": 1500,
            "requests_per_stock": 12,
            "fail_closed_at_limit": True,
            "error_pages_saved": False,
        },
        "readback_plan": "00:00 이후 수집기 실행 시 fresh snapshot fetched_at, limiter 사용량, 종목별 해소 칸을 확인; 본 파일 생성 자체는 DB 쓰기 없음",
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
