# 전략 거래비용 적용 감사 (2026-10-17)

## 결론

공통 백테스트 엔진을 사용하는 전략들은 `backtest_common._net_profit()`을 통해 매수 수수료, 매도 수수료·거래세, 시가총액별 슬리피지를 적용한다. 비용률은 코드에 명시되어 있으며 실행마다 임의로 바뀌지는 않는다.

2026-10-17 감사 당시 `high_profit_compound`는 예외였다. 이 전략은 `per_stock * 실현수익률`을 직접 계산해 손익을 기록하고 공통 `_net_profit()`을 호출하지 않았다. 따라서 그 당시 수익률은 거래비용이 빠진 총수익에 가까워 다른 전략과 직접 비교하거나 승격 근거로 사용할 수 없었다. **2026-11-17 코드 슬라이스에서 정수주식·현금원장·next-open 체결·`common_net_profit` 기반으로 재작성했지만**, as-of/PIT 시총·MDD/위험지표·공식 6구간 재검증이 아직 없으므로 현재도 비교·승격 대상이 아니다.

## 확인된 기준

`backtest_common.py`의 현재 기준은 다음과 같다.

| 항목 | 코드 기준 |
|---|---:|
| 매수 수수료 | 0.015% |
| 매도 수수료 | 0.015% |
| 매도 거래세 | 0.18% |
| 슬리피지 | 시총 1조 이상 0.1%, 1,000억~1조 0.2%, 100억~1,000억 0.4%, 100억 미만 0.8% (각 편도) |

이 값들은 HTS·세법을 기준으로 작성된 가정이며 사용자의 실제 증권사 수수료·거래세 면제/할인·시장충격을 확인한 승인값은 아니다. 실제 계좌 조건을 확인하기 전 수익률 개선 실험에서 이 값을 임의로 바꾸면 안 된다.

## 영향 판단

최신 검증기간의 낮은 수익률은 비용 하나만으로 설명되지 않는다. `composite -23.10%`, `piotroski_value -8.59%`, 수정된 `v8 -6.30%`처럼 공통 비용 모델을 적용한 전략도 약세였고, `v8`의 이전 MDD -99.92%는 비용이 아니라 거래일 가격 공백을 0원으로 평가한 계산 결함이었다. 반대로 `high_profit_compound`의 +8.02% 등은 비용 누락 가능성이 있어 비교에서 제외해야 한다.

## 후속 작업

1. ✅ (2026-11-17 코드 완료) `high_profit_compound`를 정수주식·현금원장·공통 `common_net_profit()` 기반으로 재작성했다. 단, 공식 재검증 전에는 새 결과도 승격 근거가 아니다.
2. 재작성 전 legacy 결과와 재작성 후 결과를 승격·순위·자동주문에 사용하지 않는다. `strategy_governance.COST_MODEL_INCOMPLETE_STRATEGIES`는 이 슬라이스에서 의도적으로 유지했다.
3. 사용자의 실제 증권사 조건을 확인한 뒤 기본값·보수값·실계좌값의 3-way 민감도 결과를 별도 원장에 남긴다.
4. ✅ (2026-11-17 테스트 완료) 새 계약 테스트의 정적 가드가 `per_stock * pnl`·`cash += per_stock` 같은 직접 총수익 단축을 거부한다.

## 2026-11-17 코드 슬라이스 결과 — `v13_int_qty_cost_v1`

- **적용 범위**: `backtest_strategies/high_profit_compound.py`만. 진입·부분청산 보조 정산·손절·추적손절·익절·기간종료 강제청산 모두 `common_net_profit()`을 통과한다. 진입과 신호 기반 청산은 다음 거래일 시가, 기간종료 강제청산은 기존처럼 마지막 거래일 종가를 쓴다(다음 거래일이 없음).
- **현금원장**: 슬롯 예산은 `min(per_stock, cash)`로 제한하고, 매수 수수료·슬리피지를 포함한 all-in 단가로 정수주를 계산한다. 매도 정산은 `invested + net`을 현금에 되돌리며, 종료 후 `cash == capital + sum(pnl)`을 검증한다. 실패 시 `RuntimeError`.
- **비용 입력 fail-closed**: `stock_universe.market_cap` 컬럼이 없으면 실행을 중단하고, 시총이 NULL/0인 후보는 진입을 거부한다(`market_cap_missing` 집계). 비용 없는 결과를 조용히 만들지 않는다.
- **PIT/evidence**: 기존 임원매수·계약/수주 PIT 증거 원장과 후보 신호는 유지했다. 시총은 여전히 현재 `stock_universe` 값이며 as-of가 아니다. 따라서 실행 아티팩트도 `asof_mktcap=False`로 등록한다(가짜 PIT 커버리지 주장 금지).
- **엔진 식별자**: 과거 `v13_legacy_money_model` run과 섞이지 않도록 `v13_int_qty_cost_v1`로 새로 발급했다. 과거 결과를 덮어쓰거나 재해석하지 않는다.
- **검증**: `tests/test_high_profit_compound_cost_contract_20261117.py` 10 passed — 실제 `backtest.run_backtest_high_profit_compound` 진입점, 정수수량·현금검산·stop/trail/end(익절·최대보유 next-open 포함)·부분정산 helper·시총누락 fail-closed·affordability·결정적 직렬화·file-sink 무쓰기·정적 단축 가드. 관련 회귀 7파일 99 passed/12 subtests(합계 109). `git diff --check` clean.
- **남은 검증 게이트**: ① as-of/PIT 시총(현재 시총은 룩어헤드) ② MDD/Sharpe/손익비 등 위험지표 산출 ③ 공식 6구간 재실행·동일지문 재현성·전진검증 ④ `strategy_governance`의 비용 미완료 차단 해제 여부는 별도 승격 검토에서만 결정. 이 슬라이스는 프로덕션 백테스트·DB 쓰기·서비스 재시작·커밋/푸시를 하지 않았다.
