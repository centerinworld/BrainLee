# 재무 쓰기 경로 보호 조사 (2026-10-26)

## 활성

| 파일:줄 | 대상 | 호출 주체 | 보호 |
|---|---|---|---|
| `collectors/fnguide_financial_collector.py:998-1109` | financial_data/cash_flow_data | FnGuide 수집 스케줄러 | `fin_truth`, FX 코드 캐시, raw_only, 칸 단위 예외 |

canonical 테이블은 활성 collector가 직접 쓰지 않고 canonical sync/apply 경로에서 갱신된다. 스케줄러의 관련 호출은 `scheduler.py:4853`의 FnGuide 동기화이며 collector를 거친다.

## 일회성/재실행 금지

`scripts/backfill_dart_q2_financials.py:128-180`, `scripts/convert_cf_cumulative_to_quarterly.py:196-267`, `scripts/apply_cf_quarterly_dart_20260926.py:50`, `scripts/apply_fnguide_basis_cashflow_annual_20260926.py:23-51`, `scripts/review/align_pre_window_to_raw_20261011.py:322-380`, `scripts/review/fix_cashflow_internal_20261002.py:191-201`, `scripts/ops/legacy_dart_recollect.py:415-515` 등은 날짜가 붙었거나 수동 repair 경로다. 외화 보호 없음 — 재실행 금지 또는 `fin_truth.guard_fx_write(strict)` 추가 후 실행.

이번 단계에서는 이 일회성 파일의 실행 로직을 수정하지 않았다. `fin_truth.py`는 수정하지 않았다.

## 내부 검사 v2

`scripts/review/internal_checks_v2_20261026.py`는 PostgreSQL read-only로 `research_outputs/internal_checks_v2_20261026.{json,csv}`를 생성한다. 원문 파일 부재는 통과로 세지 않고 `FILE_MISSING`, 계정 미발견은 `ACCOUNT_NOT_FOUND`로 분리한다. 외화 손익/재무상태는 `외화 미검증` 영역으로 남기고, 현금흐름만 `fin_truth.expected_krw`를 사용한다.
