# 세션 B 읽기 전용 점검 — PIT 로더·TTM·EPS/PER

- 점검일: 2026-11-02 KST
- 범위: PIT 로더 연결, TTM 소비처, EPS/PER 정의
- 모드: PostgreSQL `connect_primary_db(readonly=True)` 및 정적 코드 점검
- DB 쓰기: 0건

## 1. 확인 결과

### PIT 로더

경로는 `pit_financial_loader.get/financials` → `pit_reader.get` → `financial_facts_pit`다. `asof`가 없으면 `ValueError`로 중단하고, `available_at <= asof` 조건과 CFS 우선 tie-break를 사용한다. 현재 운영 테이블은 존재하며 읽기 전용 확인 결과 `877,443`행, `max(available_at)=2026-10-30`이다.

다만 `rg` 기준 운영 코드에서 `pit_financial_loader` 또는 `pit_reader`를 호출하는 소비처는 테스트뿐이다. 즉 PIT 읽기 계층은 구현됐지만 백테스트·신호·밸류에이션의 공통 경로로 연결됐다고 볼 수 없다.

### TTM 소비처

1. `routes/market_radar.py`: 로컬 `ttm_rows`에서 `financial_data`의 최근 분기 순이익·매출을 합산한다. `eps_row["eps"]`를 별도로 읽고 최신 `price_history.close`로 `per_ttm = price / eps`를 계산한다. 이 경로는 PIT 조회를 사용하지 않는다.
2. `routes/tenbagger.py`: `financial_data` 기반 분기 패널을 사용해 `ttm_now = 최근 4개 분기 순이익 합`을 만들고, 추정 공시일(`_ta_avail_date`)을 사용한다. PIT 테이블/로더와 연결되지 않았다.
3. `valuation_history` API 및 관련 소비처: 저장된 `per_ttm`, `ttm_net_income`, `ttm_basis`를 읽는다. 운영 읽기 전용 확인 결과 전체 `66,080`행 중 `per_ttm` `39,588`행, `ttm_basis` `62,104`행이다. 이 값은 PIT 공통 리더가 아니라 별도 재구축 산출물이다.

### EPS/PER 정의

`fin_metrics.py`는 별도 초안 공통 함수다.

- TTM: 같은 `report_type`의 연속된 단독 분기 4개를 합산하고, KRW만 허용한다.
- 순이익: `financial_data.net_income`를 사용하며 문서상 `fin_norm`이 부모귀속 기준으로 정규화했다는 전제를 둔다.
- EPS: `TTM net_income / as-of shares`; 주식수는 `security_share_history` 우선, 없으면 `stock_universe` fallback.
- PER: `price / EPS`; EPS가 0 이하이거나 가격이 없으면 `None`.

현재 이 함수는 테스트와 독립 모듈로만 확인되며, 위의 `market_radar`·`tenbagger`·`valuation_history` 소비처에 연결되지 않았다. 따라서 시스템 전체의 EPS/PER 정의는 단일하지 않다. 특히 `valuation_history.per`는 문서상 레거시 정의가 혼재하므로 `per_ttm`만 신뢰 대상으로 삼아야 한다.

## 2. 확인된 결함/위험

- PIT 로더가 실제 소비처에 연결되지 않아 과거 시점 계산에서 현재 원장 또는 레거시 추정일 경로가 선택될 수 있다.
- `market_radar`의 `per_ttm`은 분모로 최신 단일 분기 저장 EPS(`eps_row["eps"]`)를 사용하고, 같은 응답의 TTM 순이익은 최근 4개 분기 순이익 합산이다. 두 값은 정의가 구조적으로 항상 불일치한다(명칭 `per_ttm`도 오도).
- `tenbagger`의 `_ta_avail_date`는 PIT의 실제 `available_at`/접수번호 이력과 별개다.
- `valuation_history`의 `per_ttm`은 TTM 기반이지만 PIT 공통 조회 경로와 provenance 연결이 확인되지 않았다.
- PIT 로더 적용 스크립트는 `--apply --approval-ref user_approved_20261030_pit_table`일 때만 운영 테이블 쓰기가 가능하다. 이번 점검에서는 실행하지 않았다.

## 3. 제안 변경 계획 (승인 후 별도 실행)

1. 공통 PIT 어댑터를 정의해 `(code, period_end/quarter, asof, fs)`를 필수 입력으로 하고, `financial_facts_pit`에서만 재무 fact를 읽도록 한다.
2. TTM을 단독 분기 4개 연속성·동일 CFS/OFS·통화·`available_at` 조건으로 공통화한다. Q4는 연간−Q3 YTD가 아니라 PIT fact의 단독 분기 행이 있을 때만 사용하고, 없으면 명시적으로 결측 처리한다.
3. EPS는 동일 PIT TTM 순이익을 `security_share_history`의 as-of 주식수로 나누고, 주식수 fallback 사용 여부를 결과 provenance에 남긴다.
4. PER는 동일 시점 가격과 공통 EPS로 계산하되, 가격 기준일과 재무 `asof`를 분리해 응답/스냅샷에 기록한다.
5. `market_radar`, `tenbagger`, valuation snapshot 생성기를 순차적으로 어댑터에 연결한다. 레거시 `per`는 재계산 전까지 읽기 전용·비정본으로 표시하고, 기존 값을 덮어쓰지 않는다.
6. 모든 변경은 먼저 임시 스키마/fixture에서 검증하고, 운영 DB 적용은 별도 승인·백업·idempotency·readback 계약을 충족한 뒤 실행한다.

## 4. 검증 결과

- `pytest -q tests/test_pit_reader.py tests/test_pit_financial_loader.py tests/test_fin_metrics.py tests/test_valuation_ttm_rebuild_guard_20261020.py`: **20 passed**
- 운영 PostgreSQL: `financial_facts_pit` 존재, `877,443`행, 최신 `available_at=2026-10-30`
- 운영 `valuation_history`: `66,080`행, `per_ttm` 채움 `39,588`행, `ttm_basis` 채움 `62,104`행
- 실행한 DB 연결은 `readonly=True`; INSERT/UPDATE/DELETE/DDL 및 서버 재시작 없음

## 5. 다음 검증 명령

```bash
cd /Volumes/Realtek_NVME/stock_dashboard/runtime
venv/bin/python -m pytest -q tests/test_pit_reader.py tests/test_pit_financial_loader.py tests/test_fin_metrics.py tests/test_valuation_ttm_rebuild_guard_20261020.py
```

운영 DB에 대한 후속 검증은 반드시 `connect_primary_db(readonly=True)`로 PIT/TTM 커버리지와 소비처별 row-level diff를 먼저 산출한다. `financial_facts_pit` 로더의 `--apply` 및 기존 valuation/canonical 값 변경은 사람 승인 없이는 실행하지 않는다.
