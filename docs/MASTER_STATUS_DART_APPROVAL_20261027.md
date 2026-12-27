# 종목 마스터 거래 상태 반영 승인안

## 현재 계산 결과

`security_master_history.is_tradable=1`인 주권 중 DART 상태공시가 있는 504종목을 읽기 전용으로 계산한다. 현재 상태는 KRX 공식 일별행을 1차 근거로 하고, DART 공시는 사유 evidence로만 붙인다. `HALTED`·`DELISTED`는 신규 매수 제외, `LIQUIDATION_TRADING`은 거래 가능하지만 신규 매수 제외로 분리한다.

영향 계산 산출물은 `research_outputs/dart_status_intervals_20261027.{json,csv}`이다. 기존 원장 체결은 append-only이므로 과거 체결을 무효화하거나 삭제하지 않고, 승인 후 파생 경고/상태 표시에서만 반영한다.

이전 공시 우선 결과 `TRADING 337 / HALTED 153 / DELISTED 11 / LIQUIDATION_TRADING 3`, 전환 164종목, 후보 6종목, 보유 3종목, 체결 125건은 **판정 오류로 무효**다. KRX 우선 재계산 결과는 `TRADING 389 / HALTED 65 / DELISTED 21 / LIQUIDATION_TRADING 29`, `is_tradable 1→0` 86종목이다. 매수 후보·활성 보유·과거 매도 체결 중 1→0 전환 영향은 모두 0건이며, 신규 매수 차단 대상도 현재 `buy_candidates`에서는 0건이다. 모두 DB를 변경하지 않은 계산 결과다.

## 승인 후 적용안

1. `security_master_history` 원본 `is_tradable`을 보존하는 백업/이력 열을 추가한다.
2. `security_status_intervals` 별도 테이블을 만든다: `stock_code`, `start_date`, `end_date`, `status`, `buy_allowed`, `rcept_no`, `evidence`, `source`, `run_id`.
3. 상태 구간을 백업 후 INSERT하고, 스크리너·매수 후보·가상매매 신규 신호가 `buy_allowed=1`을 사용하도록 단계적으로 연결한다.
4. 적용 전후 종목 수, 후보 수, 보유 수, 상태 구간 수를 readback한다.
5. 롤백은 상태 테이블의 `run_id` 행을 별도 승인으로 비활성화하고, 보존된 원본 `is_tradable` 기준으로 조회 경로를 되돌리는 방식으로 한다. 원장 체결은 롤백 대상이 아니다.

## 승인 요청

`security_status_intervals` DDL·백업·readback·스크리너/매수 후보 적용을 승인한다. 승인 전에는 마스터, 후보, 가상매매 원장과 서비스에 어떤 변경도 하지 않는다.

## 승인 적용 결과 (2026-10-26)

사용자 승인 `user_approved_20261027_master_tradable86`에 따라 KRX 우선 현재 상태를 적용했다. `security_status_interval` 504행을 기록했고, HALTED 65·DELISTED 21 종목의 최신 `security_master_history` 행 86건을 `is_tradable=0`으로 변경했다. 원본은 `security_master_history_tradable_backup_20261027`에 86건 보존했다. LIQUIDATION_TRADING 29건은 `is_tradable=1`, `buy_allowed=0`으로 기록했다. `data_fix_log`는 interval id 2099, master id 2100이며 readback은 86/86, 즉시 재실행은 변경·추가 로그 0건이다.

KRX 수집 직후 `refresh_daily_status()`가 같은 계약으로 상태를 재평가하도록 scheduler에 연결했다. 상태가 변하지 않으면 data_fix_log를 남기지 않으며, 정지 해제 시 `is_tradable`을 1로 복원할 수 있다. 이 연결은 현재 프로세스에는 다음 재시작부터 반영된다.

## 추가 승인 적용 (2026-10-29)

사용자 승인 `user_approved_20261029_delisted_074610_119650`에 따라 074610·119650을 `DELISTED`, `buy_allowed=0`, `is_tradable=0`으로 등록했다. 근거는 각각 DART `20250407801166`(2025-04-07), `20250320802199`(2025-03-20)이다.

- run_id: `master_status_delisted_074610_119650_20261029`
- 백업: 2행
- `data_fix_log`: 3482(interval 2행), 3483(master 2행)
- readback: 상태구간 2/2, 마스터 `is_tradable=0` 2/2
- 동일 run 재실행: 변경 0, `already_logged`
- 적용 중 `data_fix_log` 시퀀스 충돌을 확인해 최대 ID 3481 기준으로 보정한 뒤 재실행했다.

020760은 DART 상태 근거가 없어 보류한다.
