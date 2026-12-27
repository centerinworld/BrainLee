"""GET /api/data-health — 데이터 건강 감시자(scripts/ops/data_health_watchdog.py)의 최신 결과 (읽기 전용)."""
import json
from pathlib import Path

from fastapi import APIRouter

router = APIRouter()
_LATEST = Path(__file__).resolve().parents[1] / "research_outputs" / "data_health_latest.json"


@router.get("")
def data_health():
    try:
        return json.loads(_LATEST.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "unknown", "counts": {"fail": 0, "warn": 0}, "findings": [], "checked_at": None,
                "message": "아직 점검 결과가 없습니다(감시자는 매일 09:00·19:45 실행)."}
    except ValueError:
        return {"status": "unknown", "counts": {"fail": 0, "warn": 0}, "findings": [], "checked_at": None,
                "message": "점검 결과 파일을 읽지 못했습니다."}
