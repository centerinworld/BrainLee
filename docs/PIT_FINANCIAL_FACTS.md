# PIT 재무 사실 설계

상태: 설계·재구성 dry-run 단계. 공개 원장과 기존 재무 테이블에는 쓰지 않는다.
승인: `user_approved_20261030_pit_table`

## 목적

백테스트와 시그널이 현재 원장에 덮어써진 최신값을 과거 시점에 재사용하지 않도록, DART 보고서별 재무값을 공시 가능 시점과 함께 보존한다.

## 논리 스키마

`financial_facts_pit`

| 컬럼 | 의미 |
|---|---|
| `stock_code` | 종목코드 |
| `fiscal_year`, `fiscal_quarter` | 회계연도·분기. 연간은 `0` |
| `report_type` | `CFS` 또는 `OFS` |
| `field` | 재무 필드명 |
| `value` | 해당 보고서의 값 |
| `value_kind` | `3개월`, `누적`, `연간` |
| `available_at` | `rcept_dt` 기준 시장 사용 가능일. 장 마감 후 접수는 다음 영업일 |
| `source_rcept_no` | DART 접수번호 |
| `source_report` | `최초`, `정정`, `다음해 frmtrm 재작성` |
| `valid_until` | 다음 버전의 `available_at`; 현재 버전은 NULL |

자연키는 `(stock_code, fiscal_year, fiscal_quarter, report_type, field, available_at, source_rcept_no)`로 둔다. 동일 보고서 안의 값 변경은 새 버전으로 기록하며 기존 행을 UPDATE하지 않는다.

## 조회 규칙

기준일 `d`에서 `available_at <= d`인 행 중 가장 최신 버전을 선택한다. CFS/OFS 중복은 현재 화면과 동일한 CFS 우선 규칙을 적용하되, 선택 전에 기준일 조건을 적용한다. `rcept_dt`는 `dart_disclosures`의 접수일을 사용하고, 실제 장 마감 시각 정보가 없으면 보수적으로 다음 거래일을 `available_at`으로 잡는다.

연간 재작성·Q4 D-6은 현재 표시값을 복사하지 않는다. 해당 날짜까지 존재하는 보고서와 `frmtrm`/누적 원문만으로 계산 가능한 값을 별도 버전으로 만든다. 계산 불가능하면 NULL/보류로 남긴다.

## 원문 재구성 dry-run

대상은 `data_raw/dart_fnltt/{code}/{year}_{quarter}_{CFS|OFS}.json.gz`의 2021~2026 표본 50종목이다. 파일의 `rcept_no`를 기준으로 `dart_disclosures(stock_code, rcept_no, rcept_dt)`를 연결한다. 파일 내부에 접수번호가 없거나 공시 테이블에 매핑되지 않는 행은 `UNMAPPED_RCEPT_NO`로 집계하고 추정일을 만들어 PIT 버전에 넣지 않는다.

dry-run 산출물에는 다음을 기록한다.

- 보고서별 원문 행 수와 매핑 성공 수
- 논리 칸별 버전 수 분포: 최초만 / 정정·재작성 포함 / 매핑 불가
- 현재 `financial_data` 값과 최초 공시값이 다른 칸 수
- 연도별 최초→현재 불일치율
- `rcept_no`, `rcept_dt`, 파일 경로, 계정 식별자

이 단계에서는 DB INSERT/UPDATE, 원문 다운로드, 백테스트 실행을 하지 않는다.

## 구현 전 검증 기준

1. 같은 `source_rcept_no`의 재실행은 중복 버전이 되지 않아야 한다.
2. 정정공시가 최초 공시보다 늦은 `available_at`을 가져야 한다.
3. 과거 기준일 조회는 정정·재작성 적용 전 최초값을 반환해야 한다.
4. 현재 기준일 조회만 최신 정정값을 반환해야 한다.
5. `updated_at`은 PIT 시각으로 사용하지 않는다.

