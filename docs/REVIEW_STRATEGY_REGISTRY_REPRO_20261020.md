# 전략 공식 선택 run 재현성 연결 재점검

검토일: 2026-10-20 (KST)

## 읽기 전용 결과

기존 감사기 `scripts/ops/audit_strategy_reproducibility.py`를 공식 선택 registry 대상으로 실행했다.

| 항목 | 결과 |
|---|---:|
| 공식 선택 전략 suite | 27개 |
| suite 구성요소 | 162개(27 × 6기간) |
| 재현성 통과 | 0개 |
| 재현성 실패 | 0개 |
| 재현성 미검증 | 162개 |

별도로 저장된 재현성 통과 artifact가 있더라도, 현재 공식 선택 suite의 각 구성요소와 `run_hash`·실행 사양이 연결되지 않으면 공식 선택 결과의 통과 근거로 사용하지 않는다. 현재 화면의 `reproducibility_unverified` 경고는 이 기준에 맞는 결과다.

## 확인된 해석

- 단순히 `selected_run_registry.run_hash`와 artifact의 `run_hash`를 직접 비교하는 방식은 suite hash와 구성요소 hash를 혼동할 수 있다.
- 올바른 검증 경로는 `selected_run_registry → backtest_run_set_members → run_verification_artifacts`이며, 여기에 전략·기간·코드 지문·PIT 시각·비용 모델이 일치하는지 추가로 확인해야 한다.
- 통과 artifact를 공식 registry에 임의로 선택하거나, 전략명과 기간만 맞는 artifact를 연결하면 재현성 게이트를 우회하게 된다.

## 다음 작업 순서

1. 다른 세션의 `routes/backtest.py`와 `frontend/src/views/StrategyHub.jsx` 미커밋 diff를 고정·검토한다.
2. 각 후보에 대해 전략 키, 6개 기간, 엔진/코드 지문, `data_asof_ts`, source snapshot, 비용 모델을 비교한다.
3. 전부 일치하는 후보만 별도 dry-run 목록으로 만든다.
4. 6기간 모두 통과한 후보에 한해서만 명시적 승인 후 registry select를 수행한다.
5. API와 화면에서 `reproducibility_status=passed` 및 blocker 제거를 readback한다.
6. 조건을 충족하지 못한 전략은 계속 `unverified`로 유지한다.

이번 점검에서는 registry·artifact·전략 데이터에 쓰지 않았다.

## 후속 작업 준비

공식 선택 suite 162개 구성 run을 재현하는 데 필요한 전략·기간·엔진 버전·코드 지문·PIT 시각·비용 모델을 자동 추출하는 read-only 계획기를 추가했다.

```text
scripts/ops/build_selected_strategy_replay_plan.py
```

생성 파일:

```text
research_outputs/selected_strategy_replay_plan_20261020.json
```

이 계획기는 PostgreSQL의 registry나 backtest 결과를 변경하지 않는다. 계획 파일의 각 항목을 동일 조건으로 재실행하고, 결과가 통과한 뒤에만 별도 승인으로 공식 registry 연결을 진행한다.

## 2026-10-21 composite 실행 점검 결과

공식 선택 composite 6기간을 `scripts/ops/run_selected_strategy_replays.py --run
--strategy composite`로 시험했다. 함수 호출 자체는 6/6 종료했지만, 원본 run과
재실행의 `run_hash`가 모두 달라 재현성 통과로 인정하지 않는다.

원본은 2026-10-10 스냅샷(`financial_data` 205,344행, revision
`a02ca28048e84b30`)이고, 재실행은 2026-10-21 현재 스냅샷(`financial_data`
205,497행, revision `179d904bdeafb91a`)이었다. 가격·PIT·수정로그도 변경되어
있었다. 기존 실행기는 이 차이를 사전에 검사하지 않아 함수 반환 성공을 `ok`로
기록하는 문제가 있었다.

조치:

- 실행 전 원본 `fingerprint`, `revision_fingerprint`, 기간, fingerprint version을
  현재 PostgreSQL 스냅샷과 비교한다.
- 불일치하면 기본 동작은 실행 차단이며, `replay_data_drift_latest.json`과
  `replay_results_latest.json`에 `blocked_data_drift`로 남긴다.
- `--allow-data-drift`는 비교용 실행을 강제로 할 때만 허용하지만, 그 결과는
  공식 재현성 증거로 승격하지 않는다. 이 경우 결과 상태도 `ok`가 아니라
  `completed_data_drift`, `exact_replay=false`로 기록한다.
- composite 결과는 `passed`가 아니라 6/6 모두 `blocked_data_drift`이다.

따라서 공식 162개 구성요소의 재현성 상태는 여전히 `unverified`다. 정확한 재현을
완료하려면 원본 source snapshot을 복원하거나 동일한 불변 데이터 스냅샷을 별도
보존한 뒤 그 환경에서 다시 실행해야 한다. 현재 DB로 억지로 재실행해 통과시키지
않는다.

전체 계획(162개)도 읽기 전용 사전 점검을 완료했으며, 162/162가 동일한
`blocked_data_drift` 조건으로 분류됐다. 현재 보존된 파일 목록에는 원본
2026-10-10 PostgreSQL 데이터 스냅샷 덤프가 없어, 이 저장소 안에서 즉시 exact
replay을 완료할 수 있는 입력은 없다.

현재 데이터로 새 베이스라인을 만들 때는 기존 `selected_run_registry`를 덮어쓰지
않는다. 별도 baseline/run-set을 만들고, 동일한 162개 구성을 전부 실행한 뒤 코드
지문·PIT 시각·비용 모델·스냅샷을 새 기준으로 고정해야 한다. 그 전에는 기존 공식
선택 결과와 현재 데이터 결과를 같은 수치로 비교하지 않는다.
