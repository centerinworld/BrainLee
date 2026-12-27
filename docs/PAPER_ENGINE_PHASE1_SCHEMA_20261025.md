# 전략센터 공통 가상매매 엔진 — 1단계 스키마 승인안

상태: **v1 DDL 적용 / v1~v1.2 검증 원장 무효 / v1.4 준비·통합검증 완료**
작성 시각: 2026-10-25 KST

## 적용 범위

- 전략·설정·엔진·실행모드별 독립 계좌. 계좌당 시작금 100,000,000원
- 1단계 대상: `golden_cross` 한 전략
- 실행 모드: `verification`과 `live`를 엄격히 분리. 6개월 백테스트 대조는 `verification`만 사용하고 전진검증 집계는 `live`만 사용
- 실제 주문·KIS·키움 주문 API 연결 금지
- 기존 `virtual_trading_ledger`, `virtual_cash_*`, `paper_order_queue`를 읽거나 재사용하지 않음
- 엔진 동작이 바뀌면 같은 계좌를 재사용하지 않고 `engine_version`을 올려 새 계좌를 만든다. 무효 계좌는 `paper_engine_v1_account_events.INVALID_LEDGER`가 있으면 절대 재사용하지 않는다.
- v1.4 준비 변경: 부분 매수 예산, 시가총액의 과거 마지막 유효 종가 fallback, skip 사유 분리, 엔진 파일 SHA-256을 계좌 설정·실행 이벤트에 기록한다.
- 신호·주문결정·체결·현금원장은 append-only
- PostgreSQL만 사용

## 공통 체결 계약

1. `as_of_date = D`의 종가까지 공개된 데이터만 신호 생성에 사용한다.
2. 일반 매수·매도 신호는 다음 거래일 `D+1` 시가로 체결한다.
3. 수량은 정수 주식 수로 계산한다.
4. 현금 부족, 이미 보유 중인 종목의 중복 매수, 거래 불가 가격은 체결하지 않고 사유를 기록한다.
5. 수수료·세금·슬리피지는 백테스트의 `_tx_cost()`와 동일한 비용 모델을 사용하고, 실제 적용률을 체결 행에 복사한다.
6. golden_cross의 `max_positions`, `trail_pct`, `trail_big`, `stop`, `max_hold`, `max_new_per_month` 및 기타 진입 필터는 백테스트 설정 지문으로 고정한다.
7. golden_cross 일반 손절·추적손절·만기 판정은 코드상 D일 **종가**로 판정한다. 판정된 매도는 `pending_sells`로 기록하고 D+1 시가에 체결한다. 장중 저가 기준으로 바꾸지 않는다.
8. 거래정지·가격단절 등 평가 불가 예외는 일반 손절과 분리하고, 백테스트의 예외 분류·체결 지연 규칙을 그대로 기록한다.

## 신규 테이블

### `paper_engine_v1_accounts`

전략별 계좌 1개. 한 전략이 여러 번 실행되어도 계좌는 하나만 존재한다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `account_id` | `bigint generated always as identity` | PK |
| `strategy_key` | `text` | 전략 식별자, 예: `golden_cross` |
| `mode` | `text` | `verification/live` |
| `config_fingerprint` | `text` | 전략 설정 JSON의 결정적 해시 |
| `initial_cash` | `numeric(20,2)` | 기본 100,000,000.00 |
| `engine_version` | `text` | 예: `paper_engine_v1` |
| `cost_model_version` | `text` | 예: `backtest_tx_cost_v1` |
| `strategy_config_json` | `jsonb` | 백테스트 파라미터 전체 |
| `live_start_date` | `date` | live 계좌의 실제 운용 시작일. verification은 NULL |
| `created_at` | `timestamptz` | 생성 시각 |

UNIQUE: `(strategy_key, mode, config_fingerprint, engine_version)`.

설정 또는 엔진 버전이 바뀌면 기존 계좌를 수정하지 않고 새 계좌를 만든다.

### `paper_engine_v1_runs`

날짜별 실행의 멱등성·재현성 지문. 같은 전략·날짜·엔진 버전은 한 번만 성공할 수 있다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `run_id` | `bigint generated always as identity` | PK |
| `account_id` | `bigint` | FK |
| `mode` | `text` | 계좌 mode와 동일해야 함 |
| `as_of_date` | `date` | D일 신호 기준일 |
| `next_trade_date` | `date` | D+1 체결 기준일 |
| `input_fingerprint` | `text` | 가격·유니버스·전략설정 지문 |
| `created_at` | `timestamptz` | 실행 시각 |

UNIQUE: `(account_id, as_of_date, engine_version)`.

`runs` 자체는 append-only로 유지한다. 실행 상태는 아래 `run_events`의 마지막 이벤트로 계산하며 `runs.status` UPDATE를 하지 않는다.

### `paper_engine_v1_signals`

D일에 생성된 후보. 이후 수정·삭제하지 않고 최초 결과를 보존한다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `signal_id` | `bigint generated always as identity` | PK |
| `run_id` | `bigint` | FK |
| `stock_code` | `text` | 6자리 종목코드 |
| `side` | `text` | `BUY/SELL` |
| `rank_no` | `integer` | 후보 순위 |
| `score` | `numeric(20,8)` | 정렬 점수 |
| `evidence_json` | `jsonb` | 조건별 판정 근거 |
| `created_at` | `timestamptz` | 생성 시각 |

UNIQUE: `(run_id, stock_code, side)`.

### `paper_engine_v1_orders`

신호를 D+1 시가 체결 계약으로 변환한 결정. 체결·보류·실패를 한 번만 확정한다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `order_id` | `bigint generated always as identity` | PK |
| `signal_id` | `bigint` | UNIQUE FK |
| `execute_date` | `date` | D+1 거래일 |
| `stock_code` | `text` | 종목코드 |
| `side` | `text` | `BUY/SELL` |
| `quantity` | `integer` | 계획 수량, 0 이상 |
| `status` | `text` | `FILLED/SKIPPED/REJECTED` |
| `skip_reason` | `text` | 현금 부족·중복 보유·가격 없음 등 |
| `created_at` | `timestamptz` | 생성 시각 |

### `paper_engine_v1_fills`

실제 가상 체결만 기록한다. 백테스트와 비교할 핵심 원장이다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `fill_id` | `bigint generated always as identity` | PK |
| `order_id` | `bigint` | UNIQUE FK |
| `account_id` | `bigint` | FK |
| `stock_code` | `text` | 종목코드 |
| `side` | `text` | `BUY/SELL` |
| `execute_date` | `date` | 체결일 |
| `quantity` | `integer` | 정수 수량 |
| `open_price` | `numeric(20,6)` | 원시 시가 |
| `fill_price` | `numeric(20,6)` | 슬리피지 반영 체결가 |
| `gross_amount` | `numeric(20,2)` | 체결 원금 |
| `fee_amount` | `numeric(20,2)` | 실제 적용 수수료 |
| `tax_amount` | `numeric(20,2)` | 매도세 |
| `slippage_amount` | `numeric(20,2)` | 실제 슬리피지 |
| `cash_delta` | `numeric(20,2)` | 현금 변동 |
| `position_before_qty` | `integer` | 체결 전 보유수량 |
| `position_after_qty` | `integer` | 체결 후 보유수량 |
| `strategy_reason` | `text` | 손절·Trail·만료·진입 등 |
| `created_at` | `timestamptz` | 생성 시각 |

### `paper_engine_v1_run_events`

실행 상태를 수정 없이 기록한다. `RUN_STARTED`, `RUN_SUCCEEDED`, `RUN_FAILED`를 순서대로 추가하며 최신 이벤트를 상태로 해석한다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `event_id` | `bigint generated always as identity` | PK |
| `run_id` | `bigint` | FK |
| `event_type` | `text` | 시작·성공·실패 등 |
| `detail_json` | `jsonb` | 실패 사유·검증 결과 |
| `created_at` | `timestamptz` | 이벤트 시각 |

### `paper_engine_v1_cash_ledger`

체결별 현금 변동을 append-only로 기록한다. 잔고는 이 원장의 합계로 재구성한다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `ledger_id` | `bigint generated always as identity` | PK |
| `account_id` | `bigint` | FK |
| `fill_id` | `bigint` | UNIQUE FK |
| `cash_delta` | `numeric(20,2)` | 매수 음수·매도 양수 |
| `balance_after` | `numeric(20,2)` | 원장 적용 후 잔고 |
| `created_at` | `timestamptz` | 생성 시각 |

### `paper_engine_v1_equity_daily`

전략센터 화면과 전진검증 집계용 일별 평가 스냅샷. 신호·체결 원장을 수정하지 않는다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `account_id` | `bigint` | FK |
| `trade_date` | `date` | 평가일 |
| `cash` | `numeric(20,2)` | 현금 |
| `positions_value` | `numeric(20,2)` | 종가 평가 |
| `equity` | `numeric(20,2)` | 현금+보유평가 |
| `return_pct` | `numeric(20,8)` | 초기금 대비 수익률 |
| `input_fingerprint` | `text` | 평가 입력 지문 |
| `created_at` | `timestamptz` | 생성 시각 |

PK: `(account_id, trade_date)`.

### `paper_engine_v1_position_snapshots`

추적손절과 최대보유기간을 매번 과거 체결에서 재계산하지 않고, 거래일별 상태를 append-only로 보존한다.

| 컬럼 | 타입 | 제약/의미 |
|---|---|---|
| `account_id` | `bigint` | FK |
| `trade_date` | `date` | 평가일 |
| `stock_code` | `text` | 종목코드 |
| `quantity` | `integer` | 해당일 종료 보유수량 |
| `entry_date` | `date` | 최초 매수 체결일 |
| `entry_price` | `numeric(20,6)` | 조정 기준 평균 진입가 |
| `highest_price` | `numeric(20,6)` | 보유 중 확정 최고가 |
| `hold_days` | `integer` | 백테스트와 같은 거래일 보유기간 |
| `corp_action_factor` | `numeric(20,8)` | 기업행위 반영 누적계수 |
| `source_fill_id` | `bigint` | 상태를 만든 마지막 체결 |
| `created_at` | `timestamptz` | 생성 시각 |

PK: `(account_id, trade_date, stock_code)`.

## 기업행위·거래정지·상장폐지 규칙

- 액면분할·병합·무상증자 등 확정 기업행위는 기존 canonical 기업행위 이벤트를 기준으로 수량을 역조정하고 평균가·최고가를 같은 계수로 재기준한다. 적용한 이벤트 ID와 누적계수는 position snapshot에 남긴다.
- 조정 근거가 없는 급격한 가격 변화만으로 기업행위를 추정하지 않는다.
- 거래정지·거래량 0·가격단절은 매도 체결을 임의로 만들지 않는다. 백테스트와 같이 다음 거래 가능일 이연 또는 평가불가 종료로 분류하고 `skip_reason`/이벤트에 남긴다.
- 상장폐지 확정 시 마지막 검증 가능한 거래일 가격으로 강제 청산하지 않는다. 마지막 정상 거래일, 상장폐지 이벤트, 평가불가 상태를 별도 기록하고 손익을 확정하지 않는다.

## 금지·보호 조건

- 모든 append-only 테이블은 앱 역할에 `UPDATE/DELETE/TRUNCATE` 권한을 주지 않고, 별도 소유자 역할이 설치하는 `BEFORE UPDATE OR DELETE OR TRUNCATE` 거부 트리거로 DB에서도 강제한다. 트리거 우회가 필요한 복구는 별도 승인·감사 역할에서만 수행한다.
- 신호·주문·체결 생성은 `(account_id, as_of_date)` 실행 잠금과 UNIQUE 제약을 함께 사용한다.
- 미래 날짜 가격이 조회되면 `FutureDataAccessError`로 실행을 실패시킨다.
- 실제 주문 클라이언트 import 자체를 1단계 엔진에서 금지한다.
- 기존 장부의 orphan sell·음수 현금·과거 기록은 읽지 않는다.
- `verification` 계좌와 `live` 계좌는 mode가 다른 별도 계좌이며, live 집계 쿼리는 `mode='live'`를 필수 조건으로 한다.
- 현재 `live` 실행은 D+1 시가 확정 후 별도 체결 단계가 구현될 때까지 명시적으로 차단한다. 과거 데이터를 live 계좌에 백필하지 않는다.

## 승인 후 1단계 산출물

1. 위 DDL과 마이그레이션 검사
2. `generate_signals("golden_cross", as_of_date)` 어댑터
3. 날짜별 append-only 실행기와 비용 모델
4. 동일 날짜 재실행·미래 데이터 차단·최근 6개월 백테스트 거래 대조 테스트
5. 실패 원인 목록과 거래 일치율 보고서

## 엔진 버전 이력

| 버전 | 변경 내용 | 운영 계좌 |
|---|---|---|
| v1 | 최초 엔진·무결성 보호 전 | 1, 무효 |
| v1.1 | 무한 매도 이월 수정 | 2, 무효 |
| v1.2 | 무효 계좌 차단·재매수 lot | 3, 무효 |
| v1.3 | 이전 lot 혼입·불변식 보강 | 없음 |
| v1.4 | 엔진 지문·통합검증·실행 롤백 | 없음 |
| v1.5 | 백테스트 규칙 정렬 예정 | **생성 금지** |

v1.4부터 계좌 설정과 `RUN_STARTED` 이벤트에 `paper_engine.py`,
`backtest_common.py`, `backtest_strategies/golden_cross.py`를 합친 SHA-256을 기록한다.
계좌 재사용 또는 동일 run 재실행 시 저장 해시와 현재 해시가 다르면 즉시 실패하며,
엔진 버전을 올리기 전에는 기존 계좌에 기록하지 않는다.

이 문서는 개정 설계안이며 현재 PostgreSQL에는 어떠한 테이블도 생성하지 않았다.
