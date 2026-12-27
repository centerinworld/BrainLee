from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from scripts.ops.site_user_audit import (  # noqa: E402
    build_inventory,
    classify_severity,
    find_visible_markers,
    _filter_locked_console_errors,
    _load_with_rate_limit_retry,
    _deadline,
    AuditTimeout,
    PageEvidence,
    pace_page_load,
    parse_module_tabs,
    sparse_table_ratio,
    swap_guard,
    swap_used_gb,
    write_reports,
)


def test_marker_detection_ignores_long_descriptive_text():
    found = find_visible_markers(["데이터가 없습니다", "이 문서는 데이터가 없다는 가능성을 설명하는 긴 문장입니다. " * 4])
    assert [item["marker"] for item in found] == ["데이터가 없"]
    assert "데이터가 없습니다" in found[0]["context"]


def test_marker_detection_ignores_known_document_text_false_positives():
    assert find_visible_markers(["❌ 실패 패턴 (반복 금지)", "Financial Services NaN"]) == []


def test_marker_detection_treats_nan_as_a_case_sensitive_whole_token():
    found = find_visible_markers(["NAND 256Gb", "Nanya Technology", "Nan Ya PCB", "Financial", "literal NaN"])
    assert [item["context"] for item in found] == ["literal NaN"]


def test_marker_detection_ignores_documented_context_allowlist():
    assert find_visible_markers([
        "실패 수집원 0 최근 수집 로그가 실패인 소스",
        "지표별 섹터별 종목별 확장계획·미수집",
        "원재료매입액 사업보고서 미제공 또는 미수집",
        "🇹🇼 대만접속 차단 데이터 없음",
        "카테고리 null",
    ]) == []


def test_marker_detection_ignores_known_page_prose_but_keeps_runtime_errors():
    assert find_visible_markers([
        {"text": "섹터별 편입 종목 매핑 오류가 성과를 왜곡할 수 있습니다.", "tag": "p"},
        {"text": "Failed to fetch /api/strategy", "tag": "p"},
        {"text": "HTTP 500 Internal Server Error", "tag": "div", "class_name": "error-box"},
    ], page_name="lab:strategy_hub_desc") == [
        {"marker": "Failed to fetch", "context": "Failed to fetch /api/strategy"},
        {"marker": "HTTP 500", "context": "HTTP 500 Internal Server Error"},
    ]


def test_marker_detection_ignores_headers_labels_and_zero_counters():
    assert find_visible_markers([
        {"text": "작업 시작 실행시간 상태 오류·경고", "tag": "th"},
        {"text": "오류·경고", "tag": "label"},
        {"text": "실패 0/1", "tag": "div"},
        {"text": "오류 0건", "tag": "div"},
    ]) == []


def test_marker_detection_keeps_nonzero_counters_and_empty_states():
    found = find_visible_markers([
        {"text": "실패 1/1", "tag": "div"},
        {"text": "데이터 없음", "tag": "div", "class_name": "empty-state"},
        {"text": "Failed to fetch", "role": "alert"},
    ])
    assert [item["marker"] for item in found] == ["실패", "데이터 없음", "Failed to fetch"]


def test_pace_page_load_returns_monotonic_start_without_sleep_when_already_spaced():
    assert pace_page_load(100.0, min_interval=2.0, now=103.0) == 103.0


def test_pace_page_load_sleeps_only_missing_interval_with_injected_clock():
    sleeps = []
    clock = iter([101.0, 103.0])
    started = pace_page_load(100.0, min_interval=2.0, sleep_fn=sleeps.append,
                             clock_fn=lambda: next(clock))
    assert sleeps == [1.0]
    assert started == 103.0


def test_429_is_retried_once_and_remains_separately_reported():
    calls = []
    sleeps = []
    rate_limited = [{"url": "/api/example", "status": 429}]
    _load_with_rate_limit_retry(lambda: calls.append("load"), rate_limited,
                                sleep_fn=sleeps.append)
    assert calls == ["load", "load"]
    assert sleeps == [2.0]
    assert rate_limited == [{"url": "/api/example", "status": 429}]


def test_sparse_table_ratio_counts_empty_dash_and_null():
    assert sparse_table_ratio(["-", "", None, "10", "20"]) == 0.6
    assert sparse_table_ratio([]) == 0


def test_severity_prioritizes_login_and_auth_errors():
    assert classify_severity({"markers": [{"marker": "오류"}], "api_errors": [], "login_modal": False}) == "S2"
    assert classify_severity({"markers": [], "api_errors": [{"status": 403}], "login_modal": False}) == "S1"
    assert classify_severity({"markers": [], "api_errors": [], "login_modal": False, "sparse_tables": [{}]}) == "S3"
    assert classify_severity({"markers": [], "api_errors": [], "login_modal": True, "expected_login_modal": True}) == "S4"


def test_locked_auth_response_is_expected_when_page_has_no_visible_error():
    evidence = {
        "markers": [],
        "api_errors": [{"url": "https://stock.leanguy.cloud/api/realtime/prices", "method": "GET", "status": 401}],
    }
    assert classify_severity(evidence) == "S3"
    assert _filter_locked_console_errors(
        ["Failed to load resource: the server responded with a status of 401 (https://stock.leanguy.cloud/api/realtime/prices)"],
        evidence["api_errors"],
    ) == []


def test_public_or_visible_locked_auth_errors_remain_s1():
    assert classify_severity({
        "markers": [],
        "api_errors": [{"url": "https://stock.leanguy.cloud/api/signals", "method": "GET", "status": 401}],
    }) == "S1"
    assert classify_severity({
        "markers": [{"marker": "오류"}],
        "api_errors": [{"url": "https://stock.leanguy.cloud/api/kis-trading/cash-ledger?limit=1", "method": "GET", "status": 401}],
    }) == "S1"


def test_inventory_parses_module_tab_keys_and_fixed_pages():
    source = """
    export const MODULES = {
      info: { path: '/info', sections: [{ tabs: ['macro', 'feedback_board'] }] },
      lab: { path: '/lab', sections: [{ tabs: ['strategy_hub'] }] },
    };
    """
    assert parse_module_tabs(source) == ["macro", "feedback_board", "strategy_hub"]
    inventory = build_inventory(source)
    names = {spec.name for spec in inventory}
    assert "info:macro" in names
    assert "lab:strategy_hub" in names
    assert "feedback_board" in names
    assert "keyindicator" in names



def test_classify_severity_tolerates_missing_stale_days():
    assert classify_severity({"api_errors": [], "markers": [], "sparse_tables": [{"table": 0}], "stale_days": None}) == "S3"


def test_page_deadline_raises_for_hung_sync_work():
    with pytest.raises(AuditTimeout, match="page timeout"):
        with _deadline(0.01, label="page"):
            time.sleep(0.05)


def test_partial_report_contains_rows_written_before_audit_stops(tmp_path):
    rows = [PageEvidence("stockhub", "landing", "https://stock.leanguy.cloud/")]
    json_path, md_path = write_reports(rows, output_dir=tmp_path, today=date(2026, 11, 30))
    assert json_path.exists()
    assert md_path.exists()
    assert '"name": "landing"' in json_path.read_text(encoding="utf-8")
    assert "landing" in md_path.read_text(encoding="utf-8")


def test_swap_usage_parses_vm_swapusage_and_guard_skips_above_limit():
    runner = lambda *args, **kwargs: type("Result", (), {"stdout": "vm.swapusage: used = 4096.00M  free = 0.00M"})()
    assert swap_used_gb(runner=runner) == 4.0
    messages = []
    assert swap_guard(limit_gb=3.0, runner=runner, stderr=type("Err", (), {"write": messages.append})()) is False
    assert "4.00GB" in "".join(messages)
