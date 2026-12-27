# 재무 공통 정답 계산 모듈 설계 (2026-10-26)

## 행 종류 표

| 조합 | 의미 | 근거 코드 |
|---|---|---|
| `is_annual=true`, `quarter=0` | 연간 원문 누적 | `fin_norm.py:143-157`, `scripts/convert_cf_cumulative_to_quarterly.py:222-223` |
| `quarter=1..3`, `value_type=cumulative` | 분기 누적(YTD) | `scripts/review/reclassify_fx_cashflow_batch_20261026.py:27-30` |
| `quarter=1..3`, `*_q` 또는 `qN_standalone` | 3개월 파생/단독 | `scripts/convert_cf_cumulative_to_quarterly.py:191-199,255-267` |
| `quarter=4` 또는 `value_type=derived_q4` | 연간−Q3 누적 | `fin_norm.py:78-87`, `scripts/convert_cf_cumulative_to_quarterly.py:212-214` |

`financial_data`에는 `value_type`가 없고 `*_q` 열도 없다. read-only 조사 결과 `cash_flow_data`는 실제 조합 33개, `financial_data`는 14개 조합이며, annual 중복 그룹은 각각 29,036개와 10,097개였다.

### cash_flow_data 전체 관측 조합

| quarter/is_annual | value_type | CFS 행 | OFS 행 | 본 열 의미 | `*_q` 의미 |
|---|---|---:|---:|---|---|
| 0/true, null/true | NULL | 19,630 | 19,581 | annual 누적 | 없음 |
| 1/false | cumulative | 101 | 99 | 누적 | unknown |
| 1/false | cumulative→derived | 12,688 | 5,792 | 누적 | 3개월 |
| 1/false | q1_standalone | 2,925 | 1,750 | 3개월 | 3개월 |
| 1/false | NULL | 3,075 | 22 | unknown | unknown |
| 2/false | cumulative | 2,061 | 506 | 누적 | unknown |
| 2/false | cumulative_and_derived | 1 | 0 | 누적 | 3개월 |
| 2/false | cumulative→derived | 13,012 | 6,545 | 누적 | 3개월 |
| 2/false | NULL | 3,524 | 648 | unknown | unknown |
| 3/false | cumulative→derived | 13,054 | 4,536 | 누적 | 3개월 |
| 3/false | q1_standalone/NULL | 13/3,511 | 0/671 | 3개월/unknown | 3개월/unknown |
| 4/false | derived_q4 | 12,246 | 2,578 | annual 누적 | Q4 3개월 |
| 4/false | derived_q4_dep | 1,756 | 0 | annual 누적 | Q4 3개월 |
| 4/false | cumulative→derived/NULL | 1/311 | 0/15 | unknown | unknown |

## 덮어쓰기 원인·쓰기 경로 조사

`align_pre_window_to_raw_20261011.py:92-151, 322-380`의 `--cf-chain`은 `fin_norm` 원문값을 그대로 계획에 넣고, `stock_collection_config`의 `fs_quirk:reporting_currency`를 조회하지 않는다. 따라서 008700·241560을 보호하지 못했다. 백업 대조에서 008700 2022 CFS 6행(연간·Q4·Q1~Q3)과 241560 2022 CFS 2개 annual 행이 10-04 환산값에서 원문/재정렬값으로 바뀐 흔적을 확인했다.

외화 보호가 없는 직접 쓰기 경로(다음 단계에서 `guard_fx_write` 연결 대상)는 `collectors/fnguide_financial_collector.py:978-1079`, `scripts/backfill_dart_q2_financials.py:128-182`, `scripts/convert_cf_cumulative_to_quarterly.py:191-267`, `scripts/apply_cf_quarterly_dart_20260926.py:50`, `scripts/apply_fnguide_basis_cashflow_annual_20260926.py:23-51`, `scripts/review/align_pre_window_to_raw_20261011.py:322-380`이다. `scripts/review/align_depreciation_annual_20261013.py`와 `parse_cf_adj_dep_from_doc_20261013.py`는 동적 `fs_quirk:reporting_currency` 보호로 교체된 경로다. canonical 동기화는 `scripts/review/resync_canonical_20261013.py:31` 및 각 apply 스크립트의 canonical sync 호출부에서 수행되며, 보호는 upstream write에 연결해야 한다.

`git_dirty`는 기존 공유 작업 변경 때문에 true로 기록한다.

3단계에서 활성 수집 경로 `collectors/fnguide_financial_collector.py:1015-1080`의 `cash_flow_data` INSERT/UPDATE 직전에 `fin_truth.guard_fx_write`를 연결했다. 과거 날짜가 붙은 review/apply 스크립트는 실행·수정하지 않았다. 남은 보호 없음 경로는 `scripts/backfill_dart_q2_financials.py`, `scripts/convert_cf_cumulative_to_quarterly.py`, `scripts/apply_cf_quarterly_dart_20260926.py`, `scripts/apply_fnguide_basis_cashflow_annual_20260926.py` 등 일회성 경로이며 다음 단계 연결 대상으로 남긴다.

## 중복 구현 목록

- `scripts/review/reclassify_fx_cashflow_batch_20261026.py:9-35`: 계정 선택, 행 종류, 환율, Q4 계산
- `scripts/review/audit_reviewed_fx_rows_20261026.py:10-44`: 계정 선택·환산
- `scripts/review/apply_c13_fx_cumulative_fix_20261026.py:52`: 누적/직전 누적 환산
- `scripts/review/apply_c13_fx_900340_fixed_20261026.py:9`: 특정 계정·기대값 고정
- `scripts/review/convert_foreign_currency_20261003.py:44-63`: ECOS 환율
- `fin_norm.py:78-87,143-166`: CF 기간 산식·원문 통화/값

## API

`select_cf_total`, `source_currency`, `fx_end`, `row_kind`, `expected_krw`, `verdict`, `derived_q4`, `q4_recalc_targets`.

DB 쓰기 API는 의도적으로 제공하지 않는다.
