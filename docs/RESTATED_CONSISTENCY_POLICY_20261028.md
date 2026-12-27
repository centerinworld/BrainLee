# 재작성 기준 일관성 정책 — 2026-10-28

승인: `user_policy_20261027_restated_consistency`
원문 수집 승인: `user_approved_20261027_dart_raw_fetch108`

## 정책

한 회계연도 안에서 연간과 분기는 동일한 기준을 사용한다. 연간이 다음 연도 보고서의 재작성 값이면 Q1~Q3도 다음 연도 같은 분기의 `frmtrm_q_amount`를 사용하고, Q4는 재작성 연간에서 재작성 Q1~Q3를 뺀다. 재작성 분기 원문이 없으면 그 회사-연도는 보류한다.

## 연도별 정책 경계 — 승인 2026-10-28

- 2016~2022: `user_policy_20261027_restated_consistency` — 재작성 연간·분기 기준을 유지한다.
- 2023 회계연도 이후: `user_policy_20261028_fnguide_convention` — Q1~Q3는 당기(`thstrm`) 최초 공시, 연간은 FnGuide와 일치하는 연간 기준, Q4는 연간에서 Q1~Q3를 차감한다.
- 기존 2023+ 재작성 통일 후보 3,993칸은 폐기하며 적용하지 않는다.

## 2026-10-28 원문 수집

`scripts/review/refetch_missing_dart_2021_2022_20261027.py --source mixed --run`으로 혼재 범위 manifest의 108개 요청을 처리했다. PostgreSQL 쓰기는 0건이다.

- 저장 94
- DART 자료 없음(`013`) 14
- 오류 0
- 저장 파일 gzip·JSON·`rcept_no` 검증: 94/94

## 재발 방지 패치안 — 적용 전

현재 `scripts/review/align_pre_window_to_raw_20261011.py:120-153`은 `--is-restated-basis`일 때 완전한 재작성 세트만 분기까지 맞추지만, 일반 경로는 연간 후보와 분기 후보를 별도로 계산할 수 있다. `scripts/review/daily_numeric_recollect.sh:96-97`은 `apply_restated_annual_20261004.py`와 `apply_restated_quarterly_20261010.py`를 별도 호출한다.

승인 후 패치 방향:

1. 연간 정정 계획을 먼저 회사·연도·FS 단위로 만든다.
2. 같은 단위의 Q1~Q3 `frmtrm_q_amount`가 모두 존재하고, Q4 항등식이 성립할 때만 연간·분기·Q4를 하나의 원자적 계획으로 승인한다.
3. 분기 재작성 원문이 하나라도 없으면 연간 정정을 보류하거나, 정책 대안 2를 명시적으로 선택해 연간을 최초 공시 기준으로 유지한다.
4. 매일 작업은 두 applier를 독립 실행하지 말고 이 계획을 공유하며, `data_fix_log`에 동일한 `policy_ref`와 회사-연도 키를 기록한다.

이번 실행에서는 이 패치를 활성 스크립트에 적용하지 않았다.

백업 테이블에 과거 중복 행이 있더라도 삭제하지 않는다. 롤백 기준은 각
`id`의 최초 백업 행이며, 신규 실행기는 동일 `id`가 이미 백업돼 있으면
추가 백업하지 않는다.
