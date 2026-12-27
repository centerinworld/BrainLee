# fin_truth 외화 재계산 설계

기준일: 2026-10-27 KST

`fin_truth.py`만 외화 정답 계산 경계로 수정했다. 현재 실행은 PostgreSQL 읽기 전용이며, 산출물 생성 외 DB 쓰기는 없다.

## financial_data 열 의미

| DB 키 | IS 필드(revenue/operating_profit/net_income) | BS 필드(total_assets/total_liabilities/total_equity) | 환율 |
|---|---|---|---|
| `quarter=0,is_annual=true` | 연간 | 연말 잔액 | IS 연평균 / BS 기말 |
| `quarter=1,is_annual=false` | 1분기 | 1분기말 | 분기 평균 / 분기말 |
| `quarter=2,is_annual=false` | 2분기 | 2분기말 | 분기 평균 / 분기말 |
| `quarter=3,is_annual=false` | 3분기 | 3분기말 | 분기 평균 / 분기말 |
| `quarter=4,is_annual=false` | 연간−Q1−Q2−Q3 파생 | 연간 잔액 | 파생 IS / 연말 BS |
| `quarter=0,is_annual=false` | 연간 호환 키(감사 시 annual로 정규화) | 연말 호환 키 | 위와 동일 |
| `quarter=NULL,is_annual=true` | 연간 호환 키 | 연말 호환 키 | 위와 동일 |

위 조합은 CFS/OFS 각각에 적용되어 실제 저장 형태는 14개 조합(7개 키 × 2 report type)이다. `financial_column_kind()`가 필드별 규칙을 반환하고 `expected_financial_krw()`가 `fin_norm.raw()`·`dart_key_for_fiscal()`와 ECOS 환율을 조합한다. 지배주주 순이익 계정이 없는 일부 연결 원문은 parent 계정 부재를 확인한 경우에만 `ProfitLoss` fallback을 허용한다.

## 판정 계약

- 2023~2026: 기대값과 FnGuide가 1% 이내이고 DB가 다르면 `DB_ERROR` 후보.
- 2020~2022: 기대값과 `cash_flow_data_backup_fx_20261003` 또는 `financial_data_backup_fx_20261003`가 1% 이내이고 DB가 다르면 후보.
- DB가 원문 통화 숫자와 1% 이내면 `RAW_CURRENCY` 후보.
- 독립 검증이 없거나 환율 시리즈가 없는 HKD/미확인 통화는 `UNRESOLVED`로 유지한다.
- 연간 중복 행은 삭제하지 않고 같은 정정값을 적용할 그룹으로 묶는다.

## 산출물

- `research_outputs/fx_cashflow_recalc_dryrun_20261026.{json,csv}`
- `research_outputs/fx_financial_recalc_dryrun_20261026.{json,csv}`
- `research_outputs/fx_recalc_dryrun_20261027_summary.json`
- 적용기는 `scripts/review/apply_fx_cashflow_recalc_20261026.py`이며 기본 dry-run이다. 현재 실행하지 않았다.
