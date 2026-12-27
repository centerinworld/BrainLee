# Paper engine v1.5 사전 설계 조사

- 조사 시각: 2026-10-25 (KST)
- 범위: 읽기 전용 코드·PostgreSQL SELECT. 계좌 생성, DDL, 서비스 변경, 커밋 없음.
- 저장소 정정: 조사 시점 HEAD는 `5814e9e832171a6aeb697b7e1750a71c462245fa`이고 전체 작업 트리 변경 항목은 121개였다. 따라서 “작업 트리 전체가 깨끗하다”는 표현은 사실이 아니다. 가상매매 담당 파일만 `c1a3300` 시점에 깨끗했다는 표현으로 정정한다.

## 1. 공식 golden_cross 실행

선택 레지스트리에는 `golden_cross / strategy_center`가 하나 있으며 suite는 `8762a5f989cf9acd`이다. 6개 기간이 모두 같은 파라미터·코드 지문으로 선택되어 있다.

| 기간 | run_hash | run_id | 기간 | 코드 지문 | 상태 |
|---|---|---|---|---|---|
| 20.3~21.11 | ac4557823f16 | f08d8e8e | 2020-03-01~2021-11-30 | 488c72d | done |
| 21.12~22.10 | 3dd093d0cfac | 4c232853 | 2021-12-01~2022-10-31 | 488c72d | done |
| 22.11~23.10 | b70a2d0121e2 | 0acc1be5 | 2022-11-01~2023-10-31 | 488c72d | done |
| 23.11~24.12 | 1609ee0dd0c5 | 459218d1 | 2023-11-01~2024-12-31 | 488c72d | done |
| 24.6~25.5 | 463feb34e8af | f613316a | 2024-06-01~2025-05-31 | 488c72d | done |
| 25.6~26.3 | 7f16224a71c3 | f39eb471 | 2025-06-01~2026-03-31 | 488c72d | done |

공통으로 저장된 값은 `cross_days=15`, `vol_ratio=1.2`, `rs6m_min=-20`, `trail_pct=-0.30`, `trail_big=-0.35`, `stop=-0.12`, `max_hold=300`, `max_positions=10`, `min_mktcap=4000`, `per_stock=10,000,000`, `asof_mktcap=true`, `avoid_overheat=1.0`, `hot_sector_boost=false`, `chart_confluence=false`, `market_ma_gate=null`, `adjusted_prices=null`, `allocation_rule=fixed_slot`, `signal_timing=close_D`, `execution_timing=next_open`, `fee_model=fee0.015%+tax0.18%+slip_tier`이다.

주의: 저장된 `parameter_json`에는 `max_new_per_month=8`, `pyramid_gain=None`, `compounding=False`가 누락되어 있다. 현재 함수 기본값으로 추정할 수는 있지만, 공식 실행의 완전한 재현 근거로는 부족하다. v1.5 전에 실행 설정을 완전 직렬화해야 한다.

## 2. 백테스트와 엔진 대조

| 규칙 | 백테스트 위치 | 판정 시점·필요 데이터 | 엔진 현재 상태 | v1.5 처리 |
|---|---|---|---|---|
| MA20/MA60 골든크로스·거래량·RS6M·과열 제외 | `backtest_strategies/golden_cross.py:633-666` | D 종가, 종목 가격·거래량·`^KS11` | 핵심 신호는 있음: `paper_engine.py:123-206` | 순수 규칙 모듈 공유 |
| 시장 게이트 | `golden_cross.py:175-187,633` | D 종가 KOSPI MA | 공식 선택값은 꺼짐(`null`), 엔진도 없음 | 설정값을 명시하고 동일 판정 테스트 |
| 동적 포지션 한도 | `golden_cross.py:482-486,634` | D 평가액 | 엔진은 `max_positions=10` 고정 | 공통 함수 추출 |
| 월간 신규매수 한도 | `golden_cross.py:633,722` | 신호일 월, 대기매수 포함 | 엔진은 체결일 월, pending 상태 미반영 | 신호일 월·pending 포함으로 정렬 |
| 피라미딩 | `golden_cross.py:620-630` | D 종가 수익률 | 엔진 없음; 공식 `pyramid_gain` 저장 누락 | 옵션을 완전 기록 후 구현/동시 off |
| 포지션 크기 | `golden_cross.py:548-581` | D+1 시가, fixed slot | 1천만원 상한은 같지만 비용을 반영한 수량 산식이 다름 | 공통 `position_size` 사용 |
| 수정주가·기업행위 | `golden_cross.py:251-259,500-507` | 조정 시계열·기업행위 | 엔진 `corp_action_factor=1`, 수정주가 없음 | 공통 보정 계약 또는 동일하게 off하고 명시 |
| 섹터/보너스·차트 | `golden_cross.py:667-690` | D 종가 및 PIT 여부 | 엔진 없음 | 공식 옵션이 꺼진 항목은 양쪽 off; 무조건 섹터 점수는 별도 확인 |
| 청산(손절·추적손절·만기) | `golden_cross.py:602-630` | D 종가, D+1 시가 체결 | 엔진 `paper_engine.py:164-180`, close 기반 | 공통 `exit_signal` 공유 |
| 거래비용 | `backtest_common.py:868`, 엔진 `paper_engine.py:209-214` | 시총·체결금액·매수/매도 | 같은 계열이나 구현이 분리됨 | `_tx_cost`를 공통 비용 모듈로 해시·공유 |
| 유니버스·시총 | `golden_cross.py:155-169,568-574` | as-of 주가×주식수; 현재 `stock_universe`도 사용 | PIT master/share history 사용 | 동일 PIT 유니버스 계약으로 통일 |

일반 신호의 체결 계약은 일치한다. 백테스트는 `pending_buys/pending_sells`를 D에 만들고 `golden_cross.py:518-581`에서 다음 시뮬레이션 거래일 시가에 처리한다. 다만 단절·기업행위 보정 경로의 즉시 청산(`_gc_close_at`, `golden_cross.py:504-507`)은 예외이며, 이 경로까지 엔진과 같다고 선언하면 안 된다.

현재 엔진은 위 표에서 결과에 영향을 주는 차이가 6개 이상이다: 동적 한도, 월간 기준월/pending, 포지션 산식, 기업행위 보정, 유니버스 계약, 분리된 비용 함수(및 섹터·피라미딩 선택 경로). 공식 옵션이 꺼진 항목을 제외해도 v1.5 정렬이 필요하다.

## 3. 공통 규칙 모듈 설계

`strategy_rules/golden_cross_rules.py`를 DB 조회 없는 순수 함수로 만든다.

```text
market_gate_open(index_closes, day_index, window: int|None) -> bool
dynamic_position_limit(equity, per_stock, max_positions) -> int
monthly_capacity(signal_month, accepted_pending, filled, max_new_per_month) -> int
cross_signal(closes, cross_days, vol_ratio, rs6m_min, market_return) -> bool
exit_signal(close, entry, peak, hold_days, stop, trail_pct, trail_big, big_gate, max_hold) -> str|None
position_size(cash, ticket, fill_price, buy_cost_rate) -> int
transaction_cost(market_cap_eok, gross, side) -> CostBreakdown
apply_corporate_action(position, factor, basis) -> Position
```

백테스트는 기존 내부 함수 대신 이 모듈에 시계열·상태를 전달하고, 엔진은 `generate_signals`와 체결기에 같은 함수를 호출한다. 모듈은 DB를 직접 읽지 않는다. 추출 전후 동일 6기간에 대해 `(종목, 진입일, 청산일, 사유, 수량, 수익률)` 목록과 수익률·MDD가 완전히 같은지 비교한다. 차이가 나면 공통화 커밋을 통과시키지 않는다.

엔진 해시는 `paper_engine.py + golden_cross_rules.py + 비용 모델 모듈`만 대상으로 줄이고, `git rev-parse HEAD`와 `git_dirty`를 계좌/run 이벤트에 함께 기록한다. 실행 해시나 RUN_STARTED 이벤트가 없으면 재실행을 fail-closed 한다.

## 4. 최근 6개월 SELECT 데이터 점검

점검 창은 `2026-04-25~2026-10-25`, 실제 KOSPI/KOSDAQ 가격 행이 있는 120거래일(`2026-04-27~2026-10-23`)이다. 기존 방식은 현재 `stock_universe`의 시장·시총, PIT 방식은 `security_master_history`와 `security_share_history`의 유효기간 조인으로 계산했다.

| 항목 | 결과 |
|---|---:|
| 보조 기준: 현재 `stock_universe.market_cap`까지 적용 | 535.36 (534~537) |
| PIT 유니버스 일평균 (최소~최대) | 587.07 (503~710) |
| PIT와 기존의 평균 차이(기존-PIT) | -51.71 (최소 -173, 최대 +31) |
| 상장주식수 이력 부재로 빠진 건수 | 평균 0, 최대 0, 총 0 |
| `price_history.open` 0/NULL | 15행·15일 |
| `^KS11` 행 없음/거래량 0 | 0일 |
| 주말 가격 행 | 155행·41일 |

가격 open 결측일은 `2026-07-03, 07-07, 07-27, 09-09~09-18(일부), 09-22~09-28(일부), 10-02`에 분포한다. 주말 행은 41일에 존재하므로 거래일 필터가 반드시 필요하다. 공식 `asof_mktcap=true` 기준의 최대 격차는 `2026-04-29`의 백테스트 정의 699 대 PIT 710(-11)이다. 537 대 710은 현재 `stock_universe.market_cap`을 적용한 보조 기준이다. 이 차이는 “상장주식수 이력 없음” 때문이 아니라 현재 유니버스와 PIT master/share·시장/거래가능 조건의 정의 차이이므로, v1.5에서 날짜별 원인을 별도 run event로 기록해야 한다.

## 5. 동결 해제 후 v1.5 작업 계획

1. 완전한 golden_cross 설정을 registry에 저장하고, 누락된 기본값을 사용자 승인 가능한 manifest로 고정한다.
2. 순수 공통 규칙 모듈 추출 및 백테스트 결과 동일성 테스트를 먼저 통과시킨다.
3. 엔진 해시 범위를 축소하고 HEAD·dirty·규칙 모듈 지문을 계좌와 RUN_STARTED에 저장한다. 해시/event 누락 재실행 테스트를 추가한다.
4. 시장 게이트, 동적 한도, 신호월 pending, 피라미딩, 포지션 크기, 기업행위, 비용 모델, PIT 유니버스를 규칙별로 정렬한다. 동결된 공식 설정에서 꺼진 기능은 양쪽에서 명시적으로 꺼 둔다.
5. 운영 DB 테스트는 `PAPER_ENGINE_PG_TESTS=1`일 때만 별도 스키마에서 실행한다. 모든 날짜에 PIT 누락 수와 원인 분해를 `run_events`에 기록한다.
6. 새 엔진 버전의 새 verification 계좌로만 6개월을 재실행한다. 기존 v1~v1.4 계좌는 증거로 재사용하지 않는다.
7. 동일 설정 백테스트를 같은 프로세스에서 실행해 거래 키 `(stock_code, entry_date, exit_date, exit_reason)` 일치율, 수익률 차이, 매수·매도 수, 불변식 위반, skip 사유, PIT 누락 수를 보고한다.

첫 커밋은 `설정 manifest + 공통 순수 규칙 모듈 + 추출 전후 동일성 테스트`로 제한한다. 그 결과가 통과하기 전에는 새 계좌 생성·6개월 재실행·launchd 등록을 하지 않는다.

## 6. 추가 쟁점 조사: 유니버스 차이

이번 비교는 공식 실행의 `asof_mktcap=true`를 반영해 재계산했다. 즉 백테스트 쪽은 `golden_cross.py:155-169`의 현재 `stock_universe` 시장 구분을 사용하되, 일자별 시총 통과 여부는 `golden_cross.py:568-574`의 해당일 주가×`security_share_history`로 적용했다. PIT 쪽은 시장 구분까지 `security_master_history`에서 해당일로 적용했다.

| 구분 | 일평균 | 최소~최대 |
|---|---:|---:|
| 백테스트 코드와 동일한 시장 라벨 + as-of 주식수 | 580.92 | 498~699 |
| PIT 시장 라벨 + as-of 주식수 | 587.07 | 503~710 |
| 평균 차이(백테스트-PIT) | -6.15 | 최대 격차는 2026-04-29의 11종목 |

04-29의 PIT-only 11종목은 보통주 8개(`0001A0`, `0008Z0`, `0009K0`, `0011T0`, `0082N0`, `0088M0`, `0120G0`, `0126Z0`)와 우선주 3개(`00088K`, `00104K`, `00680K`)였다. 05-04는 보통주 7개·우선주 3개, 04-27도 보통주 7개·우선주 3개였다. ETF·ETN·리츠·스팩·상장폐지 종목이 차이를 만든 증거는 이 3개 표본에서 확인되지 않았다.

따라서 현재 최대 차이는 시총 계산보다 **현재 `stock_universe` 시장 라벨과 과거 유효일 `security_master_history.market`의 차이**에 가깝다. 이전 보고의 537 대 710은 현재 `stock_universe.market_cap`까지 적용한 보조 기준이며, 공식 `asof_mktcap=true` 백테스트의 정확한 기준은 699 대 710이다.

사용자 결정 항목:

- 권장(일치율 우선): v1.5 엔진은 백테스트의 현재 시장 라벨 + as-of 주식수 정의를 그대로 따른다. PIT 유니버스 개선은 별도 백테스트 재작성 후 별도 suite로 검증한다.
- 대안(정확성 우선): 백테스트와 엔진을 모두 PIT 시장 라벨로 바꾼다. 이 경우 기존 공식 suite와의 직접 일치율은 의미가 없어지고, 6기간 백테스트를 새로 승격해야 한다.

## 7. 공식 실행 이후 코드와 설정 지문

`git diff 488c72d..HEAD`를 `backtest_strategies/golden_cross.py`, `backtest_common.py`, 그리고 공식 지문에 포함된 `backtest.py`, `portfolio_engine.py`, `run_registry.py`, `security_master.py`에 대해 확인했다. 6개 파일 모두 현재 HEAD와 488c72d의 Git blob이 동일했다. 따라서 이 범위에서 결과에 영향을 주는 코드 변경은 0건이다. 다만 공식 실행의 데이터 snapshot은 현재 DB와 다를 수 있으므로, 공식 결과와 현재 재실행 결과를 동일하다고 선언할 수는 없다.

동일성 기준은 다음 두 가지를 분리한다.

1. 필수 1차 기준: 현재 코드·현재 고정 입력을 기준으로 공통 모듈 추출 전후 거래목록·수익률이 완전히 같은지 증명한다.
2. 별도 재현성 기준: 공식 suite의 6개 입력 snapshot과 코드 지문을 재현해 공식 결과를 다시 만든다. 이것은 공통 모듈 추출의 첫 통과 조건이 아니라, 전략 재현성 162건 문제의 별도 게이트다.

따라서 동결 해제 후 첫 단계는 (a)를 선택하고, (b)는 동일성 통과 뒤 별도 실행하는 것이 안전하다. 488c72d 이후 해당 전략 코드 변경은 없지만 데이터 snapshot이 달라졌을 가능성 때문에 (b)를 생략할 수는 없다.

## 8. 설정 manifest 누락 목록

488c72d의 함수 기본값과 `_gc_params` 기록 키를 AST로 대조했다. 전체 서명은 27개 매개변수이며, 공식 실행 기록에서 빠진 설정은 11개다.

| 파라미터 | 488c72d 기본값 | 현재 기본값 | 근거 | 승인 |
|---|---:|---:|---|---|
| `max_new_per_month` | 8 | 8 | `golden_cross.py:66` | 필요 |
| `big_gate` | 0.50 | 0.50 | `:78` | 필요 |
| `hot_boost_1` | 15.0 | 15.0 | `:79` | 필요 |
| `hot_boost_2` | 5.0 | 5.0 | `:80` | 필요 |
| `hot_top_n` | 2 | 2 | `:81` | 필요 |
| `prog_bonus_pt` | None | None | `:82` | 필요 |
| `export_bonus_pt` | None | None | `:83` | 필요 |
| `sector_export_bonus_pt` | None | None | `:84` | 필요 |
| `gc_flow_bonus_pt` | None | None | `:85` | 필요 |
| `pyramid_gain` | None | None | `:86` | 필요 |
| `compounding` | False | False | `:87` | 필요 |

현재 저장된 값으로 추정하면 공식 실행은 월 8건, 피라미딩 없음, 고정 슬롯, 보너스 옵션 대부분 없음이다. 그러나 이는 사용자 승인된 manifest가 아니므로 v1.5 계좌 생성 전에 확정해야 한다.

## 9. 데이터 품질 영향과 예외 경로

최근 6개월의 주말 155행은 국내 6자리 종목이 0행이고, `CL=F`, `GC=F`, 환율 등 해외/지표 가격이었다. 따라서 한국 주식 유니버스에는 직접 영향이 없지만, 공통 `price_history` 날짜를 거래일로 간주하면 안 된다.

시가 0/NULL 15행 중 국내 6자리 종목은 `0099X0` 11행뿐이다. 나머지는 `^GSPC` 3행과 `10Y=F` 1행이다. `0099X0`은 `close=2180`, `open=high=low=0`, `volume=0`인 거래정지·특수코드 형태로, 일반 시가 체결 행으로 사용할 수 없다. 관련 문서에도 이 유형은 `return_usable=0` 정책 대상이라고 기록되어 있다.

수집 경로는 주말 지표 행이 해외 가격 수집 경로에서 들어온 것으로 보이며, 국내 `0099X0` 행은 `price_history`에 `created_at`이 없는 기존 특수/정지 행과 09-28 보정 기록이 섞여 있다. 현재 스키마에는 행별 source 컬럼이 없어 단일 수집기를 확정할 수 없다. 따라서 데이터 정정은 별도 OPEN_ITEM으로 남기고, v1.5는 다음과 같이 처리한다.

- 백테스트와 엔진 모두 한국 주식 유니버스를 6자리+시장 조건으로 제한한다.
- simulation day는 종목별 가격행의 합집합이 아니라 KRX 거래일/`^KS11`의 유효 거래일로 정한다.
- 체결 시 `open>0`·거래량·품질 플래그를 확인하고, `0099X0` 유형은 매수하지 않는다. 백테스트도 같은 품질 게이트를 적용하거나 해당 품질 게이트를 끈 비교모드로 양쪽을 동일하게 맞춘다.
- 백테스트 현재 코드는 `golden_cross.py:304-306`에서 종목별 가격행의 날짜 합집합을 만들고, `:224-225`에서 `open` 결측을 `close`로 대체한다. 따라서 이 부분은 엔진만 고치면 안 되며, 공통 거래일·시가 품질 정책으로 함께 바꿔야 한다.

단절·기업행위의 `_gc_close_at` 즉시 청산은 v1.5 첫 범위에서 **양쪽 모두 동일하게 구현**하는 것을 권장한다. 비교에서 제외하면 실제 운용 엔진과 백테스트의 위험 처리가 달라진다. 단, 기업행위 계수와 증거가 없을 때는 자동 청산하지 않고 `review_required`로 보류하는 fail-closed 규칙을 별도로 둔다.

6개 기간 전체 실행 시간은 이번 조사에서 측정하지 않았다. 백테스트 실행은 현재 SQLite/런 원장에 쓰기 때문에 “DB SELECT만”이라는 조사 조건을 위반할 수 있어 수행하지 않았다. 동결 해제 후 별도 격리 DB에서 1개 기간을 먼저 wall-clock 측정하고, 같은 환경에서 6개 기간을 측정한다.

첫 커밋 계획:

1. `strategy_rules/golden_cross_rules.py`와 설정 manifest
2. `paper_engine.py`·`golden_cross.py`의 공통 함수 연결
3. `tests/test_golden_cross_rules.py` — 규칙별 동일 입력 동일 판정
4. `tests/test_golden_cross_extraction_equivalence.py` — 짧은 1개 기간 거래목록·수익률 완전 동일
5. `tests/test_paper_engine_hash_contract.py` — HEAD/dirty 및 해시 누락 fail-closed

첫 커밋 통과 기준은 기존 golden_cross 테스트 회귀 0건, 짧은 기간 거래 키 100% 일치, 수익률·MDD 차이 0, 공식 설정 manifest 누락 0이다. 그 뒤에만 6기간 승인용 비교를 실행한다.

## 10. 동결 해제 전 사용자 결정 목록

1. 유니버스는 백테스트 정의에 맞출지, 양쪽 모두 PIT로 바꿀지.
2. 누락된 11개 설정을 488c72d 함수 기본값으로 승인할지.
3. 동일성 기준을 현재 코드 기준으로 먼저 통과시킨 뒤 공식 snapshot 재현을 별도 수행할지.
4. `0099X0` 같은 zero-OHLC/positive-close 행을 양쪽 모두 진입 차단할지.
5. 단절·기업행위 즉시 청산을 양쪽 모두 구현할지, 검증 범위에서 제외할지.
6. 데이터 품질 정정은 v1.5와 분리된 OPEN_ITEM으로 유지할지.
