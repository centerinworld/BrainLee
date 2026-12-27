# 자동 처리 작업 로그 — 2026-10-25

사람 승인 없이 수행한 read-only 검증·문서화 작업의 재현 기록이다. 다른 AI는 아래 명령과 산출물 SHA-256을 기준으로 검증한다.

## 실행 경계

- 작업 루트: `/Volumes/Realtek_NVME/stock_dashboard/runtime`
- 기준 커밋: `fdf71a45cfb334e948300647e04cae2793414ac9`
- 실행 시각: `2026-10-25T09:55:46+0900`
- DB·원장·백업 테이블 쓰기: **0건**
- 실행하지 않음: `--apply`, DART 대규모 재수집, 서비스 재시작, KRX 백필, 전략 승격, 정책 변경
- 작업 시작 시 다른 세션의 미커밋 변경이 다수 있어, 이번 기록에는 본 로그와 링크 변경만 포함한다.

## 검증 명령과 결과

```bash
venv/bin/python -m pytest -q tests/test_dart_statement_account_mapper.py tests/test_backlog_parser_c15.py tests/test_dart_backlog_parser.py tests/test_fnguide_snapshot_metrics_20261018.py
git diff --check
```

결과: `41 passed in 0.52s`, `git diff --check: PASS`.

## 최신 감사 산출물

### A6 재작성 비교

`research_outputs/a6_align_raw_restatement_20261024.json`

- 파일 시각: 2026-10-25 21:14:17 KST
- SHA-256: `0f0cb80aa610ecea84346461d581260374646d2cd1185f648364528e374367b4`
- 입력 연간 CFS 6,679행, 로컬 원문 비교 5,747행
- `MATCH_ORIGINAL 4,072 / MATCH_RESTATED 1,252 / ACCOUNT_UNAVAILABLE 309 / MISMATCH 114`
- DB 쓰기: 0

재현 명령: `venv/bin/python scripts/review/audit_a6_align_raw_restatement_20261024.py`

영향범위 산출물 `research_outputs/a6_redownload_align_scope_20261024.json`:

- 파일 시각: 2026-10-25 21:15:21 KST
- SHA-256: `773dddcd3cc774cb98df8a248f4646e6b0fe54dcc55463e5d79489c499d400c9`
- `align_raw_20261011` 연간 CFS: `financial_data 6,679행`, `cash_flow_data 1,443행`
- `correction_candidates=[]`; 003480/2016은 MATCH_RESTATED, 001210/2018·000040/2023은 revenue restated/NI original 혼합 일치로 분류되어 정정 후보에서 제외

### C15 구버전/현재 파서 비교

`research_outputs/backlog_c15_local_v3_v4_compare_20261023.json`

- 파일 시각: 2026-10-24 21:07:40 KST
- SHA-256: `2caa65256253dcc31471e336ce7f83c2d3d8b6f935f48f4c2964f69659a98530`
- 기준: `d575319^` 구버전, 별도 subprocess worker
- 로컬 비교 1,945건; `old_pass 323`, `new_pass 456`, `old_pass_current_fail 22`, `new_pass_old_fail 130`
- 금액 변경 2% 초과 14개 종목·연도; 계약잔액 표 선택 103건; 정상 수주잔고 회귀 0건
- DB·원장 쓰기: 0

14건 모두 `correct_side`와 원문 근거 한 줄을 저장했다. `338220/2022`는 매출표가 아니라 양쪽 모두 수주잔고 표 선택이므로 매출표 필터 파서 수정 대상이 아니다.

## 사람 판단 대기

1. C15 계약잔액 표 103건의 수주잔고 인정 여부.
2. C15 `both_wrong/undetermined` 금액 변경 건의 정본 선택.
3. A6 `MISMATCH 91` 및 `ACCOUNT_UNAVAILABLE 429`의 FnGuide·Naver·DART 원문 대조와 정정 여부.
4. C14 `UNVERIFIED` 해제, KRX 백필·잠정가격 해제, 서비스 재시작.
5. 전략 실행 어댑터·주문 계약·전략 승격 승인.

승인 전에는 DB·원장·서비스를 변경하지 않는다. 다음 자동 작업은 A6 불일치 91건의 원인 세분화, C15 fixture 보강, 전체 데이터군 분모·분자 통합 집계다.

## 2026-10-25 후속 자동 작업 — A6 불일치 triage

명령:

```bash
venv/bin/python scripts/review/triage_a6_mismatch_20261025.py
```

결과 산출물: `research_outputs/a6_mismatch_triage_20261025.json`

- 실행 시각: `2026-10-25T09:57:39+09:00`
- 대상: 최신 A6 `MISMATCH` 91행
- 필드별: `net_income 88`, `revenue 11`
- 순이익 차이율 구간: `0~1% 23`, `1~10% 19`, `10~100% 21`, `100% 초과 22`, 비율 없음 3
- 매출 차이율 구간: `0~1% 2`, `1~10% 1`, `100% 초과 8`
- 모든 행에 `human_review_required=true`, `db_write=false`를 기록했다.
- 이 작업은 계정 기준·연결/별도·단위·재작성 여부를 분류한 것이며, 값 확정이나 DB 적용이 아니다.

## 2026-10-25 후속 자동 작업 — FnGuide 2026 Q2 재개 종료

- 실행 스크립트: `scripts/ops/run_fnguide_2026q2_resume.sh`
- 종료 시각: `2026-10-25 11:36:57 +0900 KST`, collector return code `0`
- 쿼터 도달로 `612`개 대상 중 `321`개 저장, `empty 7`, 잔여 `284`개. 로그상 마지막 호출은 `1489/1500`이었다.
- 생성/갱신 산출물:
  - `research_outputs/financial_rereview_20261002/naver_fnguide_mismatch_latest.json`
  - `research_outputs/financial_rereview_20261002/naver_fnguide_mismatch_history/field_verif_20261025_113652.json`
  - `research_outputs/financial_rereview_20261002/ttm_2026q2_resume_dryrun.json`
  - `research_outputs/financial_rereview_20261002/ttm_2026q2_resume_dryrun.csv`
- field verification: `확정(3소스) 16,736`, `확정(2소스) 176,962`, `원인 조사 16,990`, `미확인(DB 없음) 28,798`, 네이버≠FnGuide `104`.
- TTM dry-run: `rows 66,080`, `db_writes 0`, `contract_failure_rows 1,799`, `eligible_rows 0`, `ttm_filled_rows 650`, `ttm_cleared_rows 82`, `basis_changed_rows 1,809`.
- 주의: 284개 미수집 대상과 104건 불일치는 사람 검토·추가 쿼터가 필요한 보류 항목이다. 이번 작업으로 원장/DB 적용이나 서비스 재시작은 하지 않았다.

## 2026-10-25 후속 자동 작업 — A6 외부 대조·계정 매핑 dry-run

- 실행: `venv/bin/python scripts/review/audit_a6_align_raw_restatement_20261024.py` 후 `venv/bin/python scripts/review/audit_a6_external_alignment_20261025.py`
- A6 전수 재생성 결과는 유지: `MATCH_ORIGINAL 3,990 / MATCH_RESTATED 1,237 / ACCOUNT_UNAVAILABLE 429 / MISMATCH 91`, DB writes `0`.
- MISMATCH 91행의 필드 대조는 총 99개 필드(순이익 88·매출 11)이며, 기존 `financial_field_verification`의 FnGuide·네이버 값과 DB 또는 원문 근거가 동시에 일치하는 필드는 0, 둘 다 아닌 필드는 99로 분류됐다. 이 결과는 정본 확정이 아닌 1차 보류 분류다.
- ACCOUNT_UNAVAILABLE 429는 `net_income 427 / revenue 2`로 분해했다. 계정 ID·이름 후보 분포와 현재 매퍼로 안전하게 승격되는 건수(`0`)를 `research_outputs/a6_external_alignment_20261025.json`에 저장했다. `당기순이익(손실)` 등 전체손익 계정은 지배주주 귀속 기준과 충돌할 수 있어 규칙을 자동 완화하지 않았다.
- C15 최신 판정은 `v3 3 / v4 1 / both_wrong 5 / undetermined 5`로 문서상 통일했다. A6 `30건·70%` 표본 수치는 연결 총 순이익 비교 오류로 폐기하고 `MISMATCH 91` 전수 결과로 교체했다. FnGuide 284건은 `쿼터 대기(자동 재개)`로 분류했다.
- 모든 작업은 read-only이며 DB·원장 변경, 계정 매핑 코드 변경, 정책 변경은 0건이다.

## 2026-10-25 후속 정정 — A6 외부 데이터 부재·계정 매핑·제품 매출

- A6 외부 대조는 중복 키를 제거해 `90`개 고유 stock-year, `98`개 필드로 재산출했다. `financial_field_verification`에서 FnGuide·Naver 값이 모두 NULL/행 부재인 필드는 `external_unavailable 98`로 분류했으며, `양쪽 모두 불일치`로 분류하지 않는다. 과거 키별 `financial_source_snapshot` 존재 건수도 산출물에 저장했다.
- 계정 매퍼는 손익계산서 전체에 비지배지분 계정이 없을 때만 `ProfitLoss`를 owner net income으로 허용하도록 보강했다. fixture 포함 테스트 `33 passed`. 최신 단일 실행 A6 결과는 `MATCH_ORIGINAL 3,999 / MATCH_RESTATED 1,246 / ACCOUNT_UNAVAILABLE 409 / MISMATCH 93`이다. 일부가 매칭 가능해졌지만, 결과는 외부 원문·정책 확인 전 자동 정본 승격하지 않는다.
- 제품 매출 현재 코드 diff에는 행 단위 숨은 총계 삭제가 없고, 종목·연도 C6 판정 및 집계 라벨 보완 필터가 유지된다. 다만 실행 중 산출물은 `evaluated 8,800`, C6 `58.07% → 65.90%`, `추가 376 / 교체 377`, `double_total_remaining 59`로 확인되어, 59건의 이중합계 후보 원인 대조 전에는 적용하지 않는다. 이 수치는 동시 실행 종료 후 생성된 최신 파일 기준이며 원장 적용은 하지 않았다.
- **2026-10-25 최신 후속:** A6 매퍼 보강·재실행 결과 `4,072/1,252/309/114`(original/restated/unavailable/mismatch), DB writes 0. 상위 계정 20개는 `research_outputs/a6_external_alignment_20261025.json:account_candidate_distribution_top20`에 있다. 제품 파서는 numeric coincidence 기반 `pop()`을 제거했고 종목·연도 C6 dry-run은 `8,800/5,110/5,799`, 이중합계 59, DB writes 0; 테스트 15 passed다. 활성 제품 작업은 없었다.
- **2026-10-25 재검증:** `tests/test_dart_statement_account_mapper.py tests/test_product_mix_parser_labels.py tests/test_backlog_parser_c15.py tests/test_dart_backlog_parser.py`를 실행해 `54 passed in 0.14s`를 확인했다. DB·원장 쓰기 0건.
- **2026-10-25 추가 지시 재검증:** 제품 비교 산출물의 `old_pass_current_fail=70`을 확인했고, 집계행·소계·3단 라벨 경로를 추적했다. `001810/2022~2024`는 `총 매출액` 행이 세부품목 합과 함께 들어가 정확히 2배가 되는 사례다. 총계 전용 fixture와 집계 라벨 확장을 추가했지만, 재비교 중 남은 회귀가 있어 제품 dry-run 추가 376·교체 377은 승인 대기 유지다. 비교 산출물의 최신 실행 수치는 `old_pass_current_fail=72`로, 아직 0이 아니다.
- GrossProfit(`ifrs-full_GrossProfit`/`매출총이익`)를 revenue로 매핑하지 않도록 차단하고 fixture를 추가했다. 관련 테스트와 제품 fixture 테스트는 `23 passed`.
- A6 ProfitLoss fallback 25개 고유 표본을 target 및 3년 비교 원문 전체에서 재확인했다. 25개 중 16개는 비교 창 내 비지배지분 계정이 있어 fallback 부적합, 9개는 target 원문에 비지배지분이 없었다. fallback을 3년 비교 창에 비지배지분이 하나라도 있으면 차단하도록 변경했고, 재검증 결과 `MATCH_ORIGINAL 4,046 / MATCH_RESTATED 1,250 / ACCOUNT_UNAVAILABLE 349 / MISMATCH 102`; 안전 fallback 후보는 12개로 줄었다. DB·원장 쓰기 0건.

## 2026-10-25 최신 제품 파서·A6 재검증

- 제품 파서에 정확한 라벨 단위 집계 판정(공백·기호·주석 제거 후 전체 일치)을 적용하고 `066700/2022`의 `HELLOGENE TOTAL OMICS`, `080470/2022` 집계-only fixture를 추가했다. 관련 테스트는 `19 passed`(추가 fixture 포함)다.
- 집계-only 표에서 범주 소계와 전역 총계를 동시에 보존해 2배가 되던 경로를 보완했지만, 비교 산출물 최신값은 `old_pass_current_fail=87`, `c6_status_changed=696`, `no_records_current=2865`다. 따라서 제품 파서 목표 `old_pass_current_fail=0` 및 이중 합계 0은 아직 달성하지 못했고, 제품 원장 적용은 계속 금지한다.
- 비교 산출물 경로: `research_outputs/product_mix_parser_compare_20261022.json`. 마지막 생성은 읽기 전용 PostgreSQL 비교 실행이며 DB·원장 쓰기는 0건이다.
- A6 ProfitLoss fallback은 최신 A6 산출물에서 확인 가능한 후보가 14건이었다. 14건 모두 CFS/OFS 원문을 target 및 다음 2개 연도까지 검색했고, 이 범위를 넘어 25건이라고 보고하지 않았다. 산출물에는 후보 수와 각 행의 비지배지분 위치를 기록했다.

## 2026-10-25 93c174c 후속 회귀 수정

- 93c174c 이후 남은 제품 회귀는 이번 커밋의 변경에서 생긴 가능성이 높았고, 재현 원인은 (1) 표 전체에 leaf가 하나라도 있으면 다른 카테고리의 소계를 버린 `if not item_rows` fallback, (2) 예전 집계 라벨 목록 누락으로 분류했다.
- 카테고리별 소계 fallback을 복원했다. 표 전체 총계는 다른 카테고리 값이 있을 때만 제외하고, `임가공/소계` 같은 leaf 없는 카테고리는 유지한다. 한국어 exact 라벨과 영문 `total/subtotal/sub-total/grand total` exact 일치를 추가했으며 `HELLOGENE TOTAL OMICS`는 품목으로 보존한다. `영업수익`은 실제 매출일 수 있어 aggregate 목록에서 제외했다.
- 회귀 fixture 및 라벨 매트릭스 포함 관련 테스트는 `27 passed`다.
- 비교 산출물 최신값: `old_pass_current_fail=73` (수정 전 87), 원인 태그 `aggregate_name_or_duplicate_sum=31 / subtotal_fallback_missing=37 / other=5`; `no_records_current=2865`, 그중 `no_records_both=2865`로 이번 파서가 기존 기록을 새로 없앤 건은 0건이다. 제품 원장 적용은 계속 보류한다.
- A6 fallback 검토 스크립트는 `classification == MISMATCH`를 복원하고 CFS/OFS를 분리 기록한다. 원문 누락은 `UNKNOWN_MISSING_SOURCE`로 분류하며, `year..year+2` 범위는 다음 연차보고서 비교열 근거다. 최신 후보 12건은 모두 이 범위에 원문 누락이 있어 자동 fallback 적합으로 판정하지 않았다.

## 2026-10-25 최신 재실행 결과

- 위 결과는 직전 커밋 대비가 아니라 이번에 실제로 다시 실행한 산출물 기준이다. 비교 실행 시각/파서 메타데이터는 `research_outputs/product_mix_parser_compare_20261022.json`의 `executed_at`, `parser_commit`, `parser_hash`에 기록했다.
- 비교 최신 파일의 `old_pass_current_fail_count=64`; 원인 분포는 `regression_classes`를 기준으로 기록했다. 제품 dry-run 최신 파일은 `checked_at=2026-10-25T22:29:35`, `evaluated_stock_years=8838`, `existing_c6_pass_rate_pct=57.9`, `new_c6_pass_rate_pct=64.26`, `double_total_remaining=37`이며 `db_writes=0`이다.
- A6 최신 파일은 `checked_at=2026-10-25T22:29:47`, 후보 `12`, 분류 `FALLBACK_ELIGIBLE_NO_NCI_IN_WINDOW=12`, `db_writes=0`이다. 대상 basis만 검사하고, year..year+2의 해당 basis 파일 누락만 UNKNOWN으로 판정하도록 수정했다.
- C15 참고 커밋 `ff8cd40`은 이번 파서 작업과 별도 백테스트 조인 기준 변경으로 기록하며, 제품 파서 회귀 0건을 의미하지 않는다.

## 2026-10-25 산출물 덮어쓰기 정정

- 앞선 보고는 22:28~22:29 실행을 인용했으나, 다른 세션이 동일 파일명을 22:35~22:37에 덮어썼다. 현재 디스크 기준 최신 제품 비교는 `executed_at=2026-10-25T22:35:57+09:00`, `parser_commit=06b0a931`, `old_pass_current_fail_count=56`, 4분류 `23/3/16/14`이다. 최신 dry-run은 `checked_at=2026-10-25T22:37:43`, `parser_commit=35fc07b`, C6 `57.90%→64.35%`, `double_total_remaining=29`, 추가 323·교체 300이다.
- 이전 A6 `UNKNOWN_MISSING_SOURCE 12` 보고는 OFS 부재를 CFS 부재로 잘못 본 판정 버그였다. 현재는 대상 basis만 검사하고 3개년 범위 내 해당 basis에 NCI가 있는지 판정한다. A6 후보 12건은 `FALLBACK_ELIGIBLE_NO_NCI_IN_WINDOW=12`이며, 이는 원장 반영 승인이 아니라 추가 검토 후보일 뿐이다.
- 결과 파일은 실행별 버전 파일을 생성하도록 변경했다. latest 파일은 호환용 최신 복사본이며, 실행 시각과 커밋 접미사가 붙은 파일을 보존한다. 제품 파서·A6 담당 세션은 이 작업 세션으로 기록한다.

## 2026-10-25 산출물 메타데이터·A6 테스트 보완

- 이번에 실행한 테스트 명령은 `venv/bin/python -m pytest -q tests/test_a6_profitloss_fallback_20261025.py tests/test_product_mix_parser_labels.py`이며 실제 출력은 `29 passed in 0.10s`다. 테스트 파일 목록 없이 총합만 보고하지 않는다.
- 최신 작업 시작 시점의 다른 세션 커밋은 `a240072`, `64ee7d5`였고 작업 트리는 122개 변경 파일로 dirty였다. 따라서 산출물의 `git_dirty`와 파서/스크립트 해시를 검증 근거로 사용한다.
- A6 산출물에 `script_commit`, `script_hash`, `git_dirty`, 대상 basis, `UNKNOWN_BASIS` fail-closed 판정을 추가했다. `FALLBACK_ELIGIBLE_NO_NCI_IN_WINDOW=12`는 후보일 뿐이며 원장 반영에는 별도 승인이 필요하다.
- 실행별 파일명은 `{stem}_{YYYYMMDDTHHMMSS}_{commit7}.json` 형식으로 보존하도록 A6 경로를 통일했다. 기존 파일은 과거 실행 증거이므로 덮어쓰지 않고, latest는 호환용 최신 결과로만 취급한다.

## 2026-10-25 A6 승인표·최신 세션 정정

- 최신 로그 확인: 다른 세션 커밋은 `37f50ee`이며, 현재 작업 트리는 122개 변경 파일이 있는 dirty 상태였다. 최신 제품 비교 파일은 `product_mix_parser_compare_20261022_2026-10-25T225710+0900_37f50ee.json`이 아니라 파일 내부 `executed_at=2026-10-25T22:57:10+09:00`, `parser_commit=37f50ee`, 기준 `cf1d549^`인 파일을 근거로 삼는다: 회귀 56, 4분류 `23/3/16/14`, suspect_old_pass 10.
- 5085904 기준 별도 파일은 `product_mix_parser_compare_20261022_2026-10-25T225607+0900_37f50ee.json`: 회귀 1, C6 상태 변화 28, suspect_old_pass 0. 0d4eaea^ 기준 파일은 회귀 0, C6 상태 변화 8, suspect_old_pass 0이다.
- A6 승인표 `docs/A6_PROFITLOSS_FALLBACK_APPROVAL_20261025.md`를 추가했다. 12건의 종목·연도·대상 basis·3개년 파일 존재·대체 후보값·기존 DB값·차이를 기록했으며, 모두 별도 승인 대기다.

## 2026-10-25 ceff026 이후 최신 산출물 확인

- 최신 로그에는 `ceff026` 이후 `4031c81`, `632e5b7`, `4886c9a`, `16cfcf2`, `c1a3300` 등 다른 세션 변경이 이어졌다. 따라서 각 산출물의 `parser_commit`/`parser_hash`를 함께 봐야 하며, dirty 작업 트리 때문에 단일 커밋을 코드 전체 지문으로 간주하지 않는다.
- 비교 파일 `research_outputs/product_mix_parser_compare_20261022.json`의 현재 값은 `executed_at=2026-10-25T23:07:08+09:00`, `baseline_commit=5085904^`, `parser_commit=16cfcf2`, `old_pass_current_fail_count=0`, `c6_status_changed=27`이다. 이 실행에서는 5085904 기준 회귀가 0건으로 확인됐다.
- dry-run 파일 `research_outputs/product_mix_reparse_dryrun_latest.json`의 현재 값은 `checked_at=2026-10-25T23:07:59`, `parser_commit=c1a3300`, `evaluated_stock_years=8838`, C6 `57.90%→64.36%`, `double_total_remaining=28`, 추가 `323`, 교체 `301`, `db_writes=0`이다. 입력 키는 12,029개, 평가 키는 8,838개다.
- 비교 기준 `0d4eaea^`는 회귀 0/C6 상태 변화 9, `5085904^`는 최신 파일에서 회귀 0/C6 상태 변화 27, `cf1d549^`는 회귀 56으로 확인됐으나, 각 결과는 서로 다른 실행 커밋의 보존 파일로 구분한다.

## 2026-10-25 정본 산출물 갱신

- 세 기준 정본을 현재 파서 해시 `ba4bbc8` 결과로 갱신했다. `product_mix_compare_baseline_0d4eaea_parent_20261025.json`: 23:05:06, 회귀 0, C6 변화 9. `product_mix_compare_current_20261025.json`: 23:06:08, 회귀 56, C6 변화 680. `product_mix_compare_baseline_5085904_parent_20261025.json`: 23:07:08, 회귀 0, C6 변화 27.
- 0d4eaea^ 기준 상태 변화 9건은 모두 실패→통과 개선이며 악화 0건이다. 추가 1건은 `023960/2022`로, 5085904 회귀 수정과 관련된 개선이다. `033200` 4개 연도와 `035420` 4개 연도도 모두 개선이다.
- 덮어써지는 `product_mix_parser_compare_20261022.json`과 `product_mix_reparse_dryrun_latest.json`은 정본에서 제거/폐기 처리했고, 정본·승인 판단 산출물만 추적한다.
- 최신 dry-run은 실행별 보존 파일 `product_mix_reparse_dryrun_latest_20261025T230759_c1a3300.json` 및 latest 호환 파일을 근거로 한다. `git_dirty` 미기록 상태였으므로 최종 적용 판단 증거로 사용하지 않는다. dry-run 스크립트에는 이후 dirty 관련 파일 목록 기록을 추가했다.
- **A6 적용 기록 (2026-10-25):** 승인 ref `user_approved_20261025_a6_rounding_batch11`로 11건을 적용했다. dry-run 11건, 적용 readback 11/11, 재실행 변경 0건. run_id `a6_profitloss_fallback_20261025T142715Z_bb1a4892`, data_fix_log id 1501. 296640/2022는 보류. 적용 스크립트 `scripts/review/apply_a6_profitloss_fallback_20261025.py`, 테스트 3 passed, git_dirty 실행 증거를 남겼다.
- **2026-10-26 A6 기록 정정:** 1502는 변경 0건 재실행이지만 구버전의 고정 row_count=11 기록이다. 원본 로그는 보존하고 문서에 명시했다. 스크립트 보강 후 financial_data·canonical 양쪽 readback, canonical 누락 중단, 실제 changed 수 기록을 테스트했다.
- **2026-10-26 296640 종결:** DART 원문의 당기값·재작성 비교값을 대조해 DB와의 차이 446,225원(허용 2,000,000원 이내)으로 `NO_CHANGE_RESTATED_MATCH` 판정. 변경 없음.
- **2026-10-26 C13/Q3 read-only 산출물:** C13 32/32 원자료 행을 보존했으나 DART 원문·환율/FY 재계산 전이라 판정 완료 0, 미확정 32. Q3 분기3 후보는 기존 단위의심 원장에서 35 물리행을 추출했으며 DART 배율·연간합 교차검증 전이라 완료 0, 미확정 35. DB/원장 변경 0.
- **2026-10-26 C13/Q3 원문 연결 1차:** 상위 DART 원문을 사용해 C13 32칸 중 12건 계정 연결·4건 설명된 예외·28건 미확정. Q3 35 물리행 중 22행 원문 연결·정정 후보 0·미확정 13. 분기합/연간 교차검증 전 단계이며 DB·원장 변경 없음.
- **2026-10-26 C13/Q3 로직 보강:** 외화 미환산 검출·환율 후보·계정 변형 탐색·Q3 필드 단위 판정을 반영해 재실행. C13 `DB 오류 1 / 설명된 예외 1 / 미확정 30`, Q3 `원문 일치 66 / 단위오류 후보 0 / 미확정 73` 필드. DB/원장 변경 없음.
- **2026-10-26 C13 외화·누적 dry-run:** USD 환율 기준을 수정하고 900340/2026Q2 미환산 오류 및 900120·900310·900070 Q3 누적 저장 후보를 기록했다. 9·95xxxx Q2/Q3 순이익 2배 이상 비율 스캔 4행. DB/원장 변경 0.
- **2026-10-26 C13 공식 환산 기준 정정:** global_macro_data 대신 ECOS 731Y001 `convert_foreign_currency_20261003.py`의 `rates()/end()`를 사용하도록 dry-run 틀을 수정했다. 900340 미환산, 900310·900070 누적 저장, 900120 누적 저장 후보를 기록했다. DB 변경 없음.
