from pathlib import Path

from scripts.review.build_field_verification_20261003 import (
    KPI_DECISION_NOTE,
    UNVERIFIABLE_DDL,
    classify_unverifiable_cell,
    kpi_metric_areas,
    summarize_kpi_scope,
)


def test_da_is_separate_and_independent_excludes_it():
    areas = kpi_metric_areas()
    assert "D&A(분리·Open Item)" in areas
    assert areas["독립 합계"].isdisjoint(areas["D&A(분리·Open Item)"])
    assert areas["전체(참고)"] == areas["독립 합계"] | areas["D&A(분리·Open Item)"]
    assert "독립 KPI" in KPI_DECISION_NOTE


def test_hourly_report_orders_independent_before_da():
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path('/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator')))
    import hourly_report
    rows = [
        ('전체(참고)', 90.0, 90, 10, '2026-11-06T01:00:00', None, 7),
        ('D&A(분리·Open Item)', 50.0, 50, 50, '2026-11-06T01:00:00', None, 42),
        ('독립 합계', 99.0, 99, 1, '2026-11-06T01:00:00', None, 3),
    ]
    text = hourly_report.format_kpi_areas(rows)
    assert text.index('독립 합계') < text.index('D&A(분리·Open Item)') < text.index('전체(참고)')
    assert 'D&A(분리·Open Item)' in text and '실제 잔여=42' in text


def test_fixed_scope_summary_reports_actual_remaining_after_exceptions():
    areas = kpi_metric_areas()
    rows = [
        ('A', 2026, 1, 'CFS', 'revenue', 1, 1, 1, '확정(3소스)'),
        ('A', 2026, 1, 'CFS', 'revenue', 2, 3, 2, '원인 조사'),
        ('A', 2026, 2, 'CFS', 'revenue', None, 3, None, '미확인(DB 없음)'),
        ('A', 2026, 1, 'CFS', 'depreciation', 4, 5, None, '원인 조사'),
    ]
    exceptions = {('A', 2026, 1, 'CFS', 'revenue'): 'SOURCE_UNAVAILABLE'}
    out = summarize_kpi_scope(rows, areas, exceptions)
    assert out['손익·재무상태']['total_cells'] == 3
    assert out['손익·재무상태']['confirmed'] == 1
    assert out['손익·재무상태']['explained_exception'] == 1
    assert out['손익·재무상태']['actual_remaining'] == 1
    assert out['D&A(분리·Open Item)']['actual_remaining'] == 1


def test_unverifiable_requires_evidence_and_is_removed_from_kpi_denominator():
    areas = kpi_metric_areas()
    rows = [
        ('A', 2026, 1, 'CFS', 'revenue', 1, 1, 1, '확정(3소스)'),
        ('A', 2026, 2, 'CFS', 'revenue', None, None, None, '미확인(DB 없음)'),
    ]
    key = ('A', 2026, 2, 'CFS', 'revenue')
    evidence = {
        'queried_at': '2026-11-07T00:00:00+09:00',
        'endpoint': 'https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json',
        'response_code': '013',
        'other_report_type_absent': True,
        'raw_response_path': str(Path(__file__).parent / 'fixtures' / 'dart_013_response.json'),
    }
    assert classify_unverifiable_cell('UNVERIFIABLE_DART_013', evidence) == 'UNVERIFIABLE_DART_013'
    assert classify_unverifiable_cell('UNVERIFIABLE_DART_013', {**evidence, 'endpoint': None}) is None
    out = summarize_kpi_scope(rows, areas, {}, {key: 'UNVERIFIABLE_DART_013'})
    assert out['손익·재무상태']['total_cells'] == 1
    assert out['손익·재무상태']['confirmed'] == 1
    assert out['손익·재무상태']['unverifiable'] == 1
    assert out['손익·재무상태']['actual_remaining'] == 0


def test_unverifiable_ddl_is_a_plan_and_has_separate_table_contract():
    assert 'CREATE TABLE financial_field_unverifiable' in UNVERIFIABLE_DDL
    assert 'evidence JSONB NOT NULL' in UNVERIFIABLE_DDL
    assert 'financial_field_exception' not in UNVERIFIABLE_DDL
