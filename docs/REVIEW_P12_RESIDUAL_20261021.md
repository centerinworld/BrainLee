# P12 PostgreSQL 잔여 플래그 재검토

검토일: 2026-10-21 (KST)

## 최신 읽기 전용 결과

`scripts/review/build_p12_postgres_correction_plan_20261018.py`를 최신
PostgreSQL에 다시 실행했다.

| 항목 | 결과 |
|---|---:|
| 입력 `AMBIGUOUS` | 20건 |
| `CONFIRMED` 후보 | 1건 |
| `STRUCTURAL` 후보 | 19건 |
| 추가 `REVIEW` | 0건 |
| 적용기 dry-run drift | 0건 |
| DB 쓰기 | 0건 |

`009440/2024/net_income` 1건은 최신 `financial_field_verification`에서 절대
200만원 기준으로 확인된 후보다. 나머지 19건은 다음 두 유형이다.

- `258610/2020/investing_cf`: CFS 원문과 Seibro 대조는 있으나 FnGuide가 없어
  외부 확정이 불가능하다. CFS/OFS 혼합으로 기록된 과거 값은 원장에 적용하지 않는다.
- 2026년 `cash_end` 15건과 2025년 신규 SPAC 3건: 비교 가능한 외부 출처가 0~1개뿐이다.
  이는 세 소스 불일치가 아니라 과거 분류기의 잘못된 `three_way_mismatch` 분기다.
  현재 원장·정본 값은 변경하지 않고 `STRUCTURAL`로 표시하는 것이 fail-closed다.

## 판단 및 다음 단계

현재 계획은 재현 가능하고 live row drift도 없다. 다만 `--apply`는 검증 플래그와
감사 로그를 변경하므로 별도 승인 없이는 실행하지 않는다. 적용 승인 시에도
재무·현금흐름 원장은 수정하지 않고, `cf_validation_flags` 20행만 백업·갱신한다.

따라서 P12의 데이터 오류 수정은 완료된 상태가 아니며, **플래그 재분류 계획은
완료, 운영 적용은 승인 대기**다. 2026년 행은 다음 FnGuide/DART 수집 후 자동으로
재검증할 수 있도록 구조적 미확정 상태를 유지한다.
