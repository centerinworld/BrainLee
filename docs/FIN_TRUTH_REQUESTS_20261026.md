# fin_truth 요청 (2026-10-26)

- `fin_truth._raw_cf`에 DART 원문 경로별 `lru_cache`를 내장해 반복 gzip 해제를 방지해 달라. 현재 `internal_checks_v2_20261026.py`가 실행 시 monkeypatch로 임시 보완한다.
- `column_kind` 수정 요청: `value_type=NULL`, `quarter=1..3`, `is_annual=false`, `_q` 값 존재 행은 본 열을 `cumulative`, `_q`를 `q3m`으로 판정한다. Q2 표본 037350/2020 CFS financing_cf에서 DB 상반기 누적 15,698,385,350과 원문 누적이 일치하고, 3개월 기대값과는 Q1 누적만큼 차이난다. 현재 v2가 임시 추론으로 적용한다.
## financial_field_verification_history 설계 제안 (2026-10-27)

스키마 변경·테이블 생성은 별도 승인 전까지 하지 않는다. 승인 후 append-only 이력은 다음 키와 측정값을 보존한다.

- 식별키: `run_id`, `measured_at`, `stock_code`, `year`, `quarter`, `report_type`, `field`
- 판정 입력: `db_value`, `expected_original`, `expected_restated`, `currency`, `kind`, `effective_fs`
- 결과: `basis`, `verdict`, `failure_type`, `exception_reason_code`, `source_snapshot`
- 운영 제약: UPDATE/DELETE 금지, 동일 `run_id` 재삽입 금지, 원문 파일 경로·환율 기준일·스크립트 커밋 해시를 함께 기록

현재 재집계는 기존 JSON 산출물에서 수행했으며, `financial_field_exception` 해결률은 미계산이다.

## 손익 연간·분기 기준 일관성 정책안 (2026-10-27)

혼재 규모 계산 결과는 `research_outputs/mixed_basis_scope_20261027.json`에 보존한다. 정책 후보는 다음 두 가지다.

1. **재작성 일관성 우선**: 연간 DB가 다음 연도 `frmtrm_amount`이면 Q1~Q3도 다음 연도 `frmtrm_q_amount`, Q4는 재작성 연간−재작성 Q1~Q3. 장점은 한 회계연도 기준이 일관되고 Q4 항등식이 유지된다. 단점은 다음 연도 분기 OFS/CFS 원문 수집이 필요하다.
2. **최초 공시 일관성 우선**: 재작성 분기 원문이 없으면 연간도 당해 `thstrm_amount`로 되돌린다. 장점은 추가 수집이 없고 원문 완결성이 높다. 단점은 최신 재작성 기준을 포기하며 2023+ FnGuide 최초 공시 기준과의 비교 정책을 별도로 유지해야 한다.

2023+ FnGuide H_a 비교는 최초 공시 기준과 95.7363% 일치했다. 어느 안을 적용할지는 사용자 승인 후 결정하며, 현재는 계산·수집 목록만 만들고 적용하지 않는다.
