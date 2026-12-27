# 검증 교훈 — 2026-11-10

오늘의 수치는 `research_outputs/kpi_claude_check_20261110_postf33_baseline_dryrun.json`과 각 산출물의 원문을 기준으로 한다. 문서·원장 변경은 이 기록 작업에서 수행하지 않는다.

| 오류 유형 | 방지 절차 |
|---|---|
| 승인 #107: 표준계정코드 미사용 구성 계정 누락 | 표준 ID만 보지 말고 원문 `account_nm`과 허용 구성 패턴을 함께 검사하고, 후보마다 계정 목록·금액·rcept를 보존한다. |
| 고정분모 판정을 CSV로 수행해 CapEx 키가 빠짐 | CSV가 아닌 `build_field_verification`의 고정분모 키와 baseline JSON rows를 조인하고, 필드·키 수 합계를 assert한다. |
| 연간 행이 quarter 0/4 사본으로 저장 | `is_annual`, `quarter`, `capex`, `capex_q`를 함께 확인하고 동일 사업 키의 형제 행을 중복 점검한다. |
| 후보 파일 hash 불일치 | 적용 전 후보 JSON의 전체 SHA-256을 재계산하고 승인 ref의 전체 hash와 비교한다. 접두어만으로 통과시키지 않는다. |
| plan-only를 실제 dry-run으로 오인 | 출력의 mode와 실제 백업·readback·ledger 불변 결과를 구분해 기록하며 `dry-run-plan`은 적용 근거로 거부한다. |
| 세션 C 규칙 재구현 | 공용 운영 함수와 기준 커밋을 직접 호출하고, 세션별 재구현 결과는 원문 표본으로 교차검증하기 전 채택하지 않는다. |
| F-35 DB NULL 기준 누계 설계 오류 | DB가 NULL인 칸은 DB와의 누계 비교를 하지 말고, 필요한 당기·직전 보고서 원문 존재와 원문 값부터 확인한다. |
| 승인 ref 검증의 `any(approve)` 결함 | `approval_ref` exact match의 `id DESC LIMIT 1` decision만 사용한다. 최신 decision이 reject·expired·superseded면 fail-closed다. |

## 재검증 공통 체크

1. 입력 키·분모·필드·행 선택을 먼저 고정하고 실제 원문 경로를 확인한다.
2. 원문 정책값과 FnGuide/Naver를 독립 계산해 비교하며, 부분집합 합으로 사후 설명을 만들지 않는다.
3. 후보 생성은 before·after·통화·기간·근거·hash를 모두 기록하고, 승인 전에는 DB 쓰기와 서비스 재시작을 하지 않는다.

## 2026-11-10~11 후속 교훈

| 확인된 문제 | 재발 방지 체크 |
|---|---|
| 승인 #107에서 표준계정코드를 쓰지 않는 구성 계정이 누락됨 | 표준 ID와 함께 원문 `account_nm` 변형을 검사하고, #115 정정처럼 계정 목록·금액·rcept를 재현한다. |
| 고정분모 판정을 CSV로 하여 CapEx 키가 빠짐 | `financial_field_baseline`과 `kpi_unresolved_keys`의 areas를 기준으로 분모를 만들고, CSV는 참고용으로만 사용한다. |
| 연간 값이 `cash_flow_data`에 quarter 0/4 사본으로 저장됨 | `ledger_reader`의 `is_annual`·quarter 선택 조건으로 조회하고 형제 행 중복을 별도 검출한다. |
| 본문 추출 정확도가 기준 미달 | 실제 파일 기준 훈련 56.25%, 홀드아웃 25.0%를 기록한 `session1_capex_doc_extractor_accuracy_20261110.json`·`session1_capex_doc_extractor_holdout_20261110.json`을 재현하고, 95% 미만이면 Open Item으로 남긴다. |
| 후보 hash·plan-only·규칙 재구현 오류 | 전체 SHA-256, 실제 dry-run의 백업/readback/ledger 불변, 공용 함수 호출 여부를 각각 확인한다. |
| 승인 ref를 `any(approve)`로 검사 | `approval_ref` 최신 행 하나의 decision만 exact-match하고 reject/expired/superseded는 fail-closed로 처리한다. |
| 오케스트레이터 반려 후 독립성·단일 감독 | 읽기 전용 파일럿 통과, B-147~B-149 반려 후 독립 검토, B-144~B-146 단일 감독 잠금을 유지한다. 후속은 supervisor heartbeat 생존 판정, 쓰기 승인 시험 P3c, 자동 투입 플래그 시험이다. |
| stale 예외가 #115 정정 후 근거를 잃음 | `financial_field_exception`의 `383800 2025 CFS capex FNGUIDE_ONLY_DIFF`(DB 52,464M)는 별도 승인된 쓰기 전까지 삭제·수정하지 않고 재검증 대상으로 표시한다. |
