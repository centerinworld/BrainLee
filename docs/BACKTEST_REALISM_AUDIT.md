# 백테스트 현실성 전수 점검

- 점검일: 2026-10-30
- 범위: `backtest_common.py`, `backtest_strategies/*.py`, `scripts/ops/run_selected_strategy_replays.py`, 관련 테스트
- 결론: **현재 구현이 실제 거래와 차이 없다고 판정할 수 없다.** `next_open`·PIT·공시 증거 장부는 구현되어 있으나 전략별 기본값과 유니버스/체결 모델이 혼재한다. 아래 영향 크기는 실측 수익률이 아니라 편향 방향을 판단하기 위한 사전 추정이다.
- 읽기 전용 감사이며 백테스트 실행, DB 쓰기, 코드 수정은 하지 않았다.

## 13개 항목 대조표

| # | 현재 구현(파일:줄) | 실제 거래 규칙 | 차이 및 판정 | 수익률 영향 방향·크기 추정 | 수정안 |
|---|---|---|---|---|---|
| 1. 공시 시각 | `backtest_common.py:1545-1587`, `backtest_strategies/base.py:128-142` | 접수 시각(시·분)을 기준으로 장중 이후 체결, 장 마감 후 다음 거래일 | `fin_disclosure_dates.avail_date`는 날짜 단위이며, DART/KIND의 접수 시각을 직접 사용하지 않는다. 날짜 경계 안의 장중 공시는 보수적으로 구분되지 않는다. | 방향은 혼합이나 이벤트 전략은 대체로 과대, 크기는 장중 공시 집중일에 중간~높음(실측 필요) | `rcept_dt`의 KST 시각을 PIT에 저장하고 장중/장후를 분리. 시각 없는 자료는 다음 영업일로 fail-closed. |
| 2. 재무 값 PIT | `backtest_common.py:2379,3930`, `backtest_strategies/base.py:128-142` | 신호 시점에 공개되어 있던 **그 당시 판본**만 사용 | `avail_date`와 `effective_data_asof_ts`/`updated_at` 게이트는 있으나 모든 전략이 동일 경로를 쓰는지 보장되지 않고, 현재 `financial_data` 재작성 판본과 `financial_facts_pit` 연결은 전수 강제가 아니다. | 재작성 후 값이 좋아진 종목을 과거에 사용하면 대체로 과대, 높음 | 모든 전략을 PIT 뷰/함수 하나로 통일하고 값·판본·공개시각을 함께 검증. |
| 3. 수급·가격 확정 시점 | `backtest_strategies/sector.py:399-426`, `backtest_common.py:1290-1360` | 투자자별 수급과 종가는 장 마감 후 확정; 장중 판단에는 사용 불가 | 수급/종가 행의 `available_at`은 날짜로 기록되고, 기본 `same_close` 경로가 존재한다. 종가·수급을 읽은 뒤 같은 날 체결하는 조합은 장중 거래 재현이 아니다. | 추세/수급 전략 과대, 중간~높음 | EOD 입력은 D+1 체결만 허용. 장중 전략은 intraday 데이터가 있을 때만 별도 실행. |
| 4. 지표와 체결일 | `backtest_common.py:197,275`, `backtest_strategies/v8.py:698-739`, `sector.py:600+` | D 종가 신호는 D+1 시가 이후 체결 | `strict_exec=True`에는 pending 주문과 `next_open`이 있으나 다수 전략은 `strict_exec=False`에서 `same_close`; 공통 문서도 이를 “practical approximation”이라고 명시한다. | 모멘텀·돌파는 대체로 과대, 높음 | 기본값을 `close_D → next_open`으로 고정하고 same-close는 명시적 연구용 모드로 격리. |
| 5. 체결 가격·비용 | `backtest_common.py:858-871`, `backtest_strategies/v8.py:577-608` | 주문은 실제 호가/시가·VWAP·체결 가능 잔량을 따르며 수수료·세금은 시기별 적용 | 고정 수수료 0.015%, 고정 `SELL_TAX=0.00180`, 시총 구간 슬리피지만 있다. VWAP/호가 단위/스프레드·장중 가격 경로는 없다. | 거래 빈도 높은 전략 과대 가능, 중간~높음 | 거래일·시장별 세율표, 호가단위, 체결가격 모델을 버전화하고 실제 체결 가능한 가격으로 제한. |
| 6. 상·하한가·정지·정리매매 | `backtest_common.py:1100-1170,1290-1360`, `backtest_strategies/sector.py:496-545`, `v8.py:534-608` | 상한가 매수 불가, 하한가 매도 불가, 정지·정리매매 `buy_allowed=0` | 거래량 0 지연/취소와 단절 처리는 일부 전략에 구현되어 있으나 전 전략 공통 계약이 아니고, 상·하한 체결 불가와 정리매매 매수 금지의 전수 강제 증거가 없다. | 급락 회피·반등 전략 과대, 중간~높음 | `tradability(date, side)` 공통 게이트로 limit-up buy/limit-down sell/정지/정리매매를 fail-closed 처리. |
| 7. 유동성·부분 체결 | `backtest_strategies/v8.py:577-608`, `sector.py:540-556` | 주문량 ≤ 참여율×실제 거래량, 초과분은 부분 체결/미체결 | 정수 주식·현금 부족은 처리하지만 대부분 전액 체결이며 ADV/참여율/부분 체결 모델이 없다. | 소형주·저유동성 전략 수익률 과대, 높음 | 주문량 상한(예: ADV 참여율)과 미체결 잔량/다음날 이월을 도입하고 결과에 체결률 기록. |
| 8. 비용·공매도·결제 | `backtest_common.py:858-871`, `backtest_strategies/*`의 `_net_profit` 호출부 | 연도별 세율·수수료, T+2 현금, 공매도는 차입·대주 가능할 때만 | 세율 상수는 2024~ 공통으로 고정되어 과거 세율을 재현하지 않는다. 현금은 매도 즉시 재사용하며 T+2 결제 제약·차입 가능성의 공통 모델이 없다. | 회전율 높은 전략·과거 구간 과대, 높음 | 연도별 비용표, 결제일 현금 ledger, long-only 선언 또는 borrow/short 게이트를 run spec에 강제. |
| 9. 날짜별 유니버스·생존 | `backtest_common.py:3617-3620`, `backtest_strategies/base.py:160-190`, `megatrend.py:148` | 해당 날짜 상장·거래 가능 종목만; 상폐 종목은 과거 구간에 포함 | PIT 모드 일부는 `security_master_history`를 사용하지만 current 모드는 `stock_universe`를 조인한다. `price_history`에 남은 상장 전 행(예: 250030)을 공통적으로 차단한다는 보장이 없다. megatrend는 현재 섹터 유니버스로 상폐 종목이 빠질 수 있다고 스스로 기록한다. | 생존편향 또는 신규상장 전 사용으로 과대, 높음 | 날짜별 listed/tradable/security type을 모든 모드의 필수 게이트로 하고, `listed_date > day` 행은 거부. |
| 10. 시총·주식 수·필터 PIT | `backtest_common.py:904-915,3651-3669`, `sector.py:328-357`, `base.py:160-190` | 시총·발행주식수·관리/스팩 필터는 그 날짜 기준 | `security_share_history`/`_pit_market_cap_억` 헬퍼는 있으나 “아직 실제 전략에 배선되지 않은” 상태다. current 모드는 `stock_universe.market_cap`을 사용하고, 섹터·종목 유형 필터도 현재 테이블 의존 경로가 남아 있다. | 과거에 커졌거나 분류가 바뀐 종목을 소급 편입, 높음 | 주식수/가격/종목분류를 하나의 as-of 유니버스 스냅샷으로 만들고 전략이 직접 사용하지 못하면 실행 거부. |
| 11. 수정주가·배당 | `backtest_common.py:1100-1170`, `sector.py:420-470` | 분할·병합·감자·배당의 가격/수량/현금 효과를 거래 가능 가격과 일관되게 반영 | 기업행위 factor와 단절 처리는 있으나 배당 현금의 명시적 ledger 반영 및 raw 실행가격/조정가격의 전 전략 일관성은 확인되지 않았다. | 배당주·기업행위 많은 기간의 방향 혼합, 중간 | total-return 평가와 tradable-price 체결을 분리하고, 배당·권리락·수량 변경을 현금 ledger에 명시. |
| 12. 휴장·리밸런싱·자금 | `backtest_strategies/v8.py:534-608`, `sector.py:600+` | 거래소 휴장일, 주문 시점, T+2 현금, 레버리지/현금 부족을 반영 | 거래일은 `price_history`에서 만들고 현금 부족/정수 수량은 처리한다. 그러나 T+2 매도대금 잠금과 공통 리밸런싱 시각·현금 예약은 없다. | 당일 매도 후 즉시 재매수하는 전략에서 과대, 중간~높음 | KRX 캘린더와 주문 이벤트를 분리하고, 결제 예정 현금·레버리지 한도를 공통 ledger로 강제. |
| 13. 검증·누설 탐지 | `tests/test_backtest_static_contracts.py`, `tests/test_audit_data_availability_gates.py`, `tests/test_us_backtest_common.py:36-114` | 미래값을 하루만 삽입해도 신호/체결 결과가 변하지 않아야 함 | PIT evidence와 next-open 단위 테스트는 있으나 국내 전체 전략에 대한 “내일 종가를 본 가짜 전략” 불변성, prelisting/limit/T+2 전수 계약 테스트는 확인되지 않았다. | 누설이 조용히 재발할 수 있어 높음 | synthetic 2~3일 harness로 미래 종가·미래 재무·미래 수급 주입 전후 결과 불변 테스트와 각 전략의 execution contract 검증을 추가. |

## 현재 테스트에서 확인된 범위

- 존재: `tests/test_audit_data_availability_gates.py`의 availability/evidence 계열, `tests/test_us_backtest_common.py:36-114`의 next-open 결측·리밸런싱 테스트, `tests/test_backtest_static_contracts.py`의 정적 계약.
- 부분 존재: `tests/test_adjusted_prices_20261006.py`, `tests/test_suspension_gap_gate.py`의 기업행위·단절/가격 품질 테스트.
- 부재 또는 전수 적용 미확인: 국내 모든 전략의 same-close 거부, 공시 접수 시각(시·분), KRX 상·하한가 주문 불가, 참여율/부분 체결, T+2, prelisting 행 거부를 하나의 공통 테스트로 묶은 누설 탐지 계약.

## 위험도별 수정 우선순위

### 높음

1. `close_D → same_close`를 기본 허용하는 경로를 `next_open` 기본으로 통일한다(항목 1·3·4).
2. 날짜별 상장/거래 가능/종목유형 게이트와 상장 전 `price_history` 차단을 공통화한다(9).
3. `security_share_history`와 시장분류를 전략 전체에 PIT로 연결한다(10).
4. ADV 참여율·부분 체결·거래정지/상하한가 주문 불가를 공통 체결 게이트로 만든다(6·7).
5. 미래 종가·재무·수급 주입 누설 테스트와 전략별 execution contract를 추가한다(13).
6. 연도별 거래세와 T+2 현금 ledger를 도입한다(8·12).

### 중간

1. DART 접수 시각을 저장하고 장중/장후 공시의 체결 가능일을 분리한다(1).
2. 기업행위·배당을 raw 체결가격, 조정가격, 현금 ledger로 분리 검증한다(11).
3. current/asof_approx/pit를 run spec의 실험 모드가 아니라 데이터 계약으로 명확히 구분하고, current 모드는 현실성 감사에서 제외한다(2·10).

### 낮음

1. `run_selected_strategy_replays.py`의 exact-spec 재현성에 위 계약 상태(유니버스 버전, 비용표, 체결모드, PIT revision)를 필수 메타데이터로 확장한다.
2. 각 전략의 결과에 미체결·지연·현금잠금·공시시각 경계 통계를 추가해 영향량을 실측한다.

## 판단 경계

이 문서의 영향 크기 표현(낮음/중간/높음)은 코드상 편향 가능성의 우선순위이며, 백테스트 재실행으로 산출한 수익률 차이가 아니다. 실제 영향 크기는 동일 전략·동일 기간에서 `same_close`/`next_open`, current/PIT 유니버스, 무제한/ADV 제한, 즉시현금/T+2를 각각 A/B 재생해 보고해야 한다.
