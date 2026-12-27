from scripts.ops import data_health_watchdog as watchdog


def test_us_basis_mismatch_subprocess_is_a_data_warning():
    rows = [{
        "job": "미국일별시세팩터수집",
        "status": "success_with_warning",
        "started_at": "2026-12-08T06:30:00",
        "error": None,
        "subprocess_failures": ["rc=2 scripts/ops/sync_us_daily_quotes_and_factors.py --stale-only"],
        "datasets": [{"label": "미국 팩터", "status": "partial"}],
    }]
    result = watchdog.summarize_job_runs(rows)
    assert result == [{
        "job": "미국일별시세팩터수집",
        "severity": "warn",
        "status": "data_issues",
        "at": "2026-12-08T06:30:00",
        "detail": "미국 주가 수집이 기존 조정 basis 불일치를 발견해 보류함 — 데이터 검토 필요",
    }]
