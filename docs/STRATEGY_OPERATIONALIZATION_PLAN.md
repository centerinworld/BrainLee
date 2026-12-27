# 전략센터 검증·실행 전력화 계획

작성일: 2026-10-15

## 목적

전략센터의 백테스트 결과를 실제 의사결정에 사용할 수 있는 수준으로 끌어올린다. 전략별로 검증 수준과 실행 가능 범위를 분리하고, 통과하지 못한 전략은 화면과 API에서 자동매매 후보로 승격되지 않게 한다.

## 현재 판정

- 전략센터 기간 매트릭스는 27개 전략 × 6개 기간의 결과를 보유하고 있다.
- 기간별 수익률이 없는 셀은 현재 확인 범위에서 0개다.
- `point_in_time_verified`, `point_in_time_approx`, `legacy`, `execution_strict`는 백테스트 완료 여부가 아니라 데이터·체결 검증 수준이다.
- 연속운용 결과가 없는 전략은 기간 매트릭스가 없는 것이 아니다. 연속운용을 별도 실행하지 않았거나 등록되지 않은 상태다.
- 따라서 화면의 `구간 결과`, `연속운용`, `PIT 등급`, `운영 승인`을 서로 다른 필드로 유지해야 한다.

## 승격 상태와 금지선

| 상태 | 의미 | 허용 범위 | 자동매매 |
|---|---|---|---|
| `research` | 가설·코드·기간 결과를 조사 중 | 연구 화면, 비교 분석 | 금지 |
| `validated` | PIT·비용·재현성·민감도 검증 통과 | 종이매매 후보 | 금지 |
| `paper` | 최근 데이터로 전진 종이매매가 누적됨 | 가상계좌, 알림 | 금지 |
| `limited_live` | 사용자 승인, 리스크 한도, 중단 스위치가 적용됨 | 소액·제한 운용 | 기본 금지, 명시적 승인 시에만 |
| `operational` | 운영 감시·감사·롤백을 모두 통과 | 승인된 실행 범위 | 자동 주문은 별도 승인 |

`legacy`, `point_in_time_approx`, `execution_strict`는 승격 상태가 아니다. 이것들은 결과의 성격을 설명하는 검증 등급이며, `operational` 승격을 대체할 수 없다.

## 검증 고도화 순서

### V1. 실행 지문과 데이터 스냅샷 고정

모든 run에 전략 코드 해시, 엔진 해시, 파라미터, 유니버스 스냅샷, 가격·재무·기업행위 데이터 지문, 실행 시각, 비용·슬리피지 가정을 저장한다. 동일 지문 재실행 결과가 허용 오차 안에서 일치해야 한다.

통과 기준:

- 동일 지문 2회 실행 결과의 거래 집합·수익률·MDD가 일치
- 데이터 지문에 무관한 로그 변경이 포함되지 않음
- 실패한 구간도 결과와 실패 사유가 원장에 남음

### V2. PIT 및 생존편향 검증

공시 가능 시각과 가격 사용 시각을 분리하고, 시점별 상장 종목 유니버스를 사용한다. `point_in_time_approx`는 사용한 추정과 한계를 기록하며 `validated` 승격을 막는다. 현재 PIT 미이관 6개 전략은 자동 승격 대상에서 제외한다.

통과 기준:

- 미래 공시값·미래 유니버스·기업행위 후 확정값의 사전 사용 0건
- 재작성값과 최초 공시값의 사용 규칙이 전략별로 명시됨
- 가격 무결성 게이트와 잠정 가격 잔여 검사가 통과됨

### V3. 백테스트와 전진 실행 동일성

백테스트 후보 선정, 포지션 상한, 월별 신규 진입 한도, 현금, 체결가, 수수료, 슬리피지를 하나의 실행 어댑터로 공유한다. 현재 가상매매의 “과거 재생” 경로와 실제 전진 실행 경로가 다르면 `paper` 승격을 막는다.

통과 기준:

- 같은 날짜·같은 계좌 상태에서 백테스트와 전진 어댑터의 후보·주문 의도가 일치
- 현금 부족·중복 매도·가격 날짜 불일치가 사전 거절되고 감사 원장에 남음
- 실행 어댑터가 `unsupported`인 전략은 신호를 운영 후보로 노출하지 않음

### V4. 경제적 검증

수익률 단순 평균만으로 순위를 정하지 않는다. 기간별 수익률, 최악 기간, MDD, 변동성, 회전율, 거래 수, 현금 보유일, 비용 차감 후 성과, 벤치마크 초과성과를 함께 계산한다. 학습·검증·전진 구간을 분리하고, 전략 간 중복 노출을 측정한다.

통과 기준:

- 최소 6개 기간 중 성과가 특정 1개 기간에만 의존하지 않음
- 비용·슬리피지 반영 후에도 사전 정의한 기준을 충족
- 데이터·규칙 변경 전후 비교표와 실패한 실험이 `signal_experiment_ledger`에 기록됨

## 실행 범위 확장

1. **연구 범위**: registry 전략 27개와 discoverable 전략 42개를 구분해 유지하되, 등급·실행 어댑터·PIT 상태를 함께 표시한다.
2. **종이매매 범위**: PIT 검증과 동일 어댑터를 가진 전략만 최근 60거래일 이상 전진 추적한다. 일별 신호·가상체결·현금·MDD를 기록한다.
3. **제한 운용 범위**: 종이매매 안정성, 리스크 한도, 데이터 신선도, 중단 스위치, 알림을 통과한 전략 중 사용자가 명시적으로 승인한 전략만 포함한다.
4. **운영 범위**: 전략별 최대 비중·종목 수·일일 손실 한도·총 노출·현금 하한·주문 횟수·킬 스위치를 적용한다. 자동 주문은 별도 승인 전까지 연결하지 않는다.

## 필요한 구현 단위

- 전략 registry에 `readiness_state`, `verification_status`, `execution_adapter`, `last_validated_at`, `validation_run_id`, `promotion_blockers`를 명시한다.
- `/api/backtest/matrix`와 `/api/backtest/continuous-returns`의 결과를 “결과 존재 여부”와 “운영 승격 여부”로 분리한다.
- 전략센터에 상태 필터와 승격 차단 사유를 추가한다. `연속운용 없음`은 수익률 0 또는 미완료로 표시하지 않는다.
- 전진 실행 원장과 종이매매 일별 스냅샷을 저장한다.
- 데이터 신선도·PIT·가격 무결성·실행 어댑터 검사를 승격 게이트로 묶는다.
- 매일 감시 작업은 실패 시 자동으로 `research` 또는 `paper`로 강등하고 알림을 남긴다.

## 단계별 완료 조건

### Phase 1 — 계약과 상태 정리

전략별 상태·등급·어댑터·차단 사유를 API와 화면에 노출하고, 27×6 기간 결과와 연속운용 결과를 혼동하지 않게 한다.

### Phase 2 — PIT·재현성 전면 검증

미이관 6개 전략을 포함한 discoverable 42개 전체를 동일 지문·동일 데이터 계약으로 재실행한다. 실패 전략은 수익률을 숨기지 않고 `검증 실패`와 원인을 표시한다.

### Phase 3 — 60거래일 전진 종이매매

승격 후보별로 신호·체결·현금·비용·MDD를 일별 저장하고 백테스트 어댑터와 비교한다. 이 단계에서 자동 주문은 하지 않는다.

### Phase 4 — 제한 운용 승인

사용자 승인 후 별도 계좌·한도·킬 스위치·감사 로그를 적용한다. 한도 초과, 데이터 신선도 실패, 가격 무결성 실패가 발생하면 주문 의도를 거절한다.

### Phase 5 — 운영 후보 유지보수

주간 재검증, 월간 승격 재심사, 데이터·코드 지문 변경 시 자동 강등을 운영한다. 전략이 좋아 보인다는 이유만으로 승격하지 않고 계약 통과 여부만으로 결정한다.

## 즉시 실행할 작업

1. 현재 27개 전략의 상태·등급·어댑터·연속운용 여부를 registry 표로 정규화한다.
2. PIT 미이관 6개 전략과 `unsupported` 어댑터를 자동 승격 차단 목록에 넣는다.
3. 동일 지문 2회 재현성 검증을 CI/운영 점검으로 추가한다.
4. 전진 종이매매 원장 스키마와 일별 스냅샷을 설계한다.
5. Phase 1 통과 후에만 Phase 2 재실행과 60거래일 종이매매를 시작한다.

## 결정이 필요한 항목

- 제한 운용 단계의 최대 총 노출·전략별 최대 비중·현금 하한
- 종이매매 최소 기간과 승격에 필요한 최소 거래 수
- 비용·슬리피지 보수값
- 자동 주문 연결을 허용할지 여부와 허용 시 승인 방식

이 계획은 전략을 실제 주문으로 자동 연결하지 않는다. 자동 주문은 모든 단계의 통과와 별도 사용자 승인이 있어야 한다.
# Official-suite artifact linkage invariant (2026-11-18)

The selected `strategy_center` run-set is the sole authority for the official
27-strategy × 6-period suite. A reproducibility artifact is evidence for an
official cell only when it matches the selected suite identity, strategy,
period, run/component identity, code fingerprint, and source/PIT fingerprints.
Missing, duplicate, or mismatching artifacts are reported by the read-only
linkage auditor and keep readiness fail-closed. Existing probe artifacts that
are not linked by this contract remain research evidence only; no registry
selection, adapter availability, or promotion state is changed. As of this
audit, official-suite promotion remains blocked pending linked evidence.
