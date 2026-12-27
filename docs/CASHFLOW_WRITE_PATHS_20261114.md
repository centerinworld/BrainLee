# cash_flow_data 쓰기 경로 분류·보호 점검 (2026-11-14, 2026-11-17 C 경계 보강)

## 분류

정적 검색 기준은 테스트·venv를 제외한 `INSERT INTO`, `UPDATE`, `INSERT OR REPLACE INTO cash_flow_data`입니다.

| 분류 | 파일 | 호출처·기본 인자/판정 |
|---|---|---|
| A 정기·자동 | `collect_dart_cashflow_batch.py` | `scheduler.py:2408-2413`, `scripts/run_dart_2020_backfill_all.sh:32`; `--fill-missing --years 5` |
| A 정기·자동 | `q4_d6_writer.py` | `scheduler.py:1102`에서 `build_q4()` 호출; 인자 없이 함수 호출 |
| A 정기·자동 | `scripts/backfill_dart_q2_financials.py` | `scheduler.py:4778`, `6009`; 기본 argparse는 현재 연도·workers=3이며 `--apply` 없음 |
| A 정기·자동 | `collectors/fnguide_financial_collector.py` | `scheduler.py:5027`에서 실행; 수집기 게이트 환경변수에 의존 |
| B 수동·승인형 | `scripts/apply_fnguide_basis_cashflow_annual_20260926.py` | 과거 `--apply` 일회성 applier; 현재는 읽기 전용 stub, `--apply` 거부 |
| B 수동·승인형 | `scripts/apply_cf_quarterly_dart_20260926.py`, `scripts/apply_cf_fixed170_20261031.py`, `scripts/apply_capex_fnguide_quarterly_20261031.py`, `scripts/apply_capex_fnguide_basis_20261031.py`, `scripts/apply_capex_dart_v23_20261106.py` | 파일별 `--apply` 승인 인자 없이는 dry-run/계획 단계 |
| B 수동·승인형 | `scripts/review/apply_*.py`, `scripts/review/fix_cf_*.py`, `scripts/review/normalize_canonical_cashflow_annual_20261013.py`, `scripts/ops/resolve_quarterly_risks_with_dart.py` | 승인형·수동 실행군; 각 파일의 apply 플래그/계약에 따름 |
| C 경계 보강 완료 (2026-11-17) | `migrate_datasource.py`, `check_financial_integrity.py`, `scripts/convert_cf_cumulative_to_quarterly.py`, `scripts/ops/legacy_dart_recollect.py` | **기본 실행 read-only/dry-run.** `--apply`는 비어 있지 않은 `--approval-ref`와 게이트 통과가 모두 필요하다. 아래 인벤토리 참조. |

그 외 검색 결과는 위 B의 review/apply 계열 또는 과거 revert·repair 도구이며 정기 호출처를 확인하지 못했다. 2026-11-17 이전 이 표의 C 네 파일은 "기본 실행이 쓰기, 미확인"이었고, 이번 슬라이스에서 네 진입점 모두 fail-closed 경계로 바뀌었다. 실제 DB 쓰기·DART 호출·백업은 수행하지 않았다.

## A·C 게이트 현황 (2026-11-17 현재)

| 파일 | `gate_cashflow_row` | `write_protection.protected` | 외화 `_FX_REPORTING_CODES`/FX 게이트 |
|---|---|---|---|
| `collect_dart_cashflow_batch.py` | 적용됨: `_upsert_cashflow_row()` 쓰기 직전 | 기존 행은 `safe_update()`로 확인 | `gate_cashflow_row()`가 `_FX_CODES`/fallback으로 DART 외화 차단 |
| `q4_d6_writer.py` | 적용됨: `build_q4()` 쓰기 직전 | 기존 행 `safe_update()` 확인 | `gate_cashflow_row()` FX 판정 |
| `scripts/backfill_dart_q2_financials.py` | 적용됨: `_upsert_cashflow()` 쓰기 직전 | 기존 행 `safe_update()` 및 기존 marker 확인 | `gate_cashflow_row()` FX 판정 |
| `collectors/fnguide_financial_collector.py` | 적용됨: INSERT/UPDATE 직전, `FNGUIDE_WRITE_GATE=1` | FnGuide payload의 기존 출처를 게이트에서 확인 | `_FX_REPORTING_CODES` 확인 |
| `migrate_datasource.py` | 적용됨: 모든 CF 대상 행을 DDL/UPDATE 전에 preflight | 기존 `data_source`는 `existing_data_source`로 전달 | 공통 `gate_cashflow_row` FX 판정 |
| `check_financial_integrity.py` | 적용됨: DART 위임 전 CF 공백 행 preflight (`write_audit=False`) | 로컬 보정은 `safe_collector_update()` 경유 | 공통 게이트 + 위임 수집기 게이트 |
| `scripts/convert_cf_cumulative_to_quarterly.py` | 적용됨: 계획의 모든 UPDATE 행을 backup/DDL 전에 preflight | UPDATE는 기존 행 id만 대상, 신규 행 없음 | 공통 `gate_cashflow_row` FX 판정 |
| `scripts/ops/legacy_dart_recollect.py` | 적용됨: CF 분기·연간 쓰기 직전 및 stock-year preflight (`write_audit=False`) | `safe_update()`로 기존 legacy/data_quality_null 행만 갱신 | 공통 게이트 FX 판정 |

## 2026-11-17 C 경계 인벤토리

### 기본 모드·승인 계약

- 네 진입점 모두 기본값이 read-only/dry-run이다: `migrate_datasource.py`·`scripts/convert_cf_cumulative_to_quarterly.py`는 `--apply` 없으면 dry-run, `scripts/ops/legacy_dart_recollect.py`는 모듈 기본 `DRY_RUN=True`, `check_financial_integrity.py`는 `--report-only`/`apply=False`가 기본이다.
- 쓰기 모드는 `--apply --approval-ref REF`가 모두 있어야 한다. `--apply`와 `--dry-run`/`--report-only` 동시 지정, 빈 승인 참조는 종료 코드 2로 거부한다.
- 현금흐름 행은 `data_write_gate.gate_cashflow_row()`를 통과해야 한다. dry-run·preflight는 `write_audit=False`로 게이트 로그/거부 파일도 쓰지 않고, 실제 CF 쓰기 직전에만 감사 로그를 남긴다.
- 게이트/승인 거부는 종료 코드 3이다. `check_financial_integrity.py`는 승인·CF preflight를 writable 연결·로컬 repair·DART·백업보다 먼저 수행하고, 나머지 경로도 거부 뒤에는 백업·DDL·UPDATE·체크포인트·감사행을 실행하지 않는다. `legacy_dart_recollect.py`는 후보 값을 만들기 위한 읽기 전용 DART GET 뒤 stock-year preflight를 수행하지만, 거부 시 DB/raw/result/corp-cache 쓰기는 0이다.
- primary DB 접근은 네 파일 모두 `db_compat.connect_primary_db()`를 사용한다. `sqlite3.connect(` 직접 호출은 없다.

### 쓰기 지점

| 진입점 | 쓰기 지점 | 기본 모드 | source / report_type | CFS/OFS 분리 | 게이트·승인 |
|---|---|---|---|---|---|
| `migrate_datasource.py` | `ALTER TABLE financial_data/cash_flow_data ADD COLUMN data_source` | dry-run | DDL, 행 출처 없음 | 해당 없음 | 모든 CF 대상 preflight 후 `--apply --approval-ref` |
| `migrate_datasource.py` | `UPDATE financial_data`, `UPDATE cash_flow_data SET data_source='fnguide'` | dry-run | `financial_source_snapshot.data_source='fnguide'`; 조인 키에 `COALESCE(report_type,'CFS')` | report_type별 별도 조인 | 위와 동일, 거부 시 DDL/UPDATE 0 |
| `scripts/convert_cf_cumulative_to_quarterly.py` | `DROP/CREATE TABLE cash_flow_data_backup_<date> AS SELECT *` | dry-run | `cash_flow_data` 전체 백업 | 원본 report_type 보존 | `--apply --approval-ref`; `--no-backup`은 apply에서 거부 |
| `scripts/convert_cf_cumulative_to_quarterly.py` | `ALTER TABLE cash_flow_data ADD COLUMN *_q/value_type` | dry-run | 스키마 확장 | 해당 없음 | 승인·전체 계획 preflight 후에만 DDL |
| `scripts/convert_cf_cumulative_to_quarterly.py` | `UPDATE cash_flow_data ... WHERE id=?` (분기·Q4 명시행·Q1 단독) | dry-run | 기존 행의 YTD/명시 Q4만 사용; annual은 검증용 | `COALESCE(report_type,'CFS')` 그룹, 혼합 없음 | 계획의 모든 행을 UPDATE 전에 게이트 |
| `scripts/ops/legacy_dart_recollect.py` | `INSERT`/`safe_update` on `financial_data` (Q1~Q3, annual) | `DRY_RUN=True` | DART 재수집; 기존 `legacy_collected`/`data_quality_null`만 갱신; 신규 `dart_recollect*` | 모든 WHERE/INSERT가 `report_type` 바인딩 | `--apply --approval-ref`; `safe_update()` 보호 |
| `scripts/ops/legacy_dart_recollect.py` | `INSERT`/`safe_update` on `cash_flow_data` (분기, annual) | `DRY_RUN=True` | DART CF; 분기 Q1~Q3는 누적 YTD 차분, annual은 별도 연간 행 | `fs_div`(CFS/OFS)별 독립 키 | stock-year CF preflight 후 write 직전 재게이트 |
| `check_financial_integrity.py` | `safe_collector_update()` on `financial_data` (equity/ROE/BPS/백업복원/누적파생) | report-only | 기존 원장·백업 테이블; CF 쓰기 없음 | financial_data 전용, 백업/누적파생 join에 `report_type` 포함 | `--apply --approval-ref`; CF preflight 선행 |
| `check_financial_integrity.py` | 위임 `collect_dart_cashflow_batch.py --fill-missing/--refill-depr` | report-only | DART 수집기(A 경로)가 자체 report_type별로 처리 | A 경로 수집기가 분리 | CF 공백 preflight 통과 후에만 위임 |
| `check_financial_integrity.py` | `fnguide_fill_cashflow()` | 호출 없음 | 비활성 stub: 게이트·보호 없음 사유로 즉시 `RuntimeError` | 해당 없음 | 실행 자체 거부 |

### 변환 규칙 (누적→분기)

- Q1 = 보고된 Q1 YTD 값. Q2·Q3 = 같은 `report_type`의 직전 YTD 행이 존재할 때만 차분한다. 직전 행이 없으면 `None`으로 남기고 새 행을 만들지 않는다.
- Q4는 `quarter=4 AND is_annual=0`인 명시적 원천 행에서만 `*_q`를 채운다. 연간(`is_annual=1`) 값으로 Q4를 만들거나 Q4 행을 INSERT하지 않는다.
- `report_type`이 `CFS`/`OFS`인 행은 각각 독립 그룹이며, 한쪽 값으로 다른 쪽을 채우지 않는다.

### 검증 명령

```bash
env DART_API_KEY=test-dummy KIS_APP_KEY=test-dummy KIS_APP_SECRET=test-dummy \
  KIS_ACCOUNT_NO=00000000 TELEGRAM_API_ID=1 TELEGRAM_API_HASH=test-dummy \
  TELEGRAM_PHONE=01000000000 \
  venv/bin/python -m pytest -q \
  tests/test_cashflow_writer_path_guard_20261117.py \
  tests/test_financial_write_paths.py \
  tests/test_legacy_dart_recollect_quarterly_cf_20261117.py \
  tests/test_legacy_dart_recollect_mapping.py \
  tests/test_legacy_dart_recollect_ofs_paths.py
```

이 테스트는 임시 SQLite fixture와 monkeypatch된 커넥터/게이트/DART 경계만 사용한다. 실제 DART 요청, PostgreSQL 쓰기, 백업, 서비스 재시작은 하지 않는다. 각 진입점의 CLI를 호출해 dry-run 0쓰기, 승인 누락 거부, 게이트 거부, CFS/OFS 분리, Q1/Q2/Q3/Q4 규칙을 확인한다. 2026-11-17 실행 결과는 **44 passed**다.

### 운영 적용 (별도 승인 필요)

이번 슬라이스는 코드·테스트·문서만 변경했고 실제 apply는 실행하지 않았다. 운영 반영은 아래처럼 별도 승인과 백업·감사·read-back을 갖춘 작업으로 분리한다.

1. `migrate_datasource.py --apply --approval-ref <REF>`: 일회성 `data_source` 마킹. DDL 전 CF preflight, 적용 후 컬럼/행 수 read-back.
2. `scripts/convert_cf_cumulative_to_quarterly.py --apply --approval-ref <REF> --years <범위>`: 백업 테이블 생성 후 UPDATE, Q1~Q4 검증과 CFS/OFS별 read-back.
3. `scripts/ops/legacy_dart_recollect.py --apply --approval-ref <REF>`: 현재 scheduler의 `--resume --with-ofs` 호출에는 `--apply`가 없으므로 read-only가 된다. 정기 쓰기를 재개하려면 별도 승인된 `--apply --approval-ref`를 scheduler/실행 명령에 명시해야 하며, 서비스 재시작도 별도 승인이다.
4. `check_financial_integrity.py --apply --approval-ref <REF>`: 수동 승인 실행만. scheduler의 월간/분기 호출은 계속 report-only다.

## 과거 보호 변경 (2026-11-14)

정기 A 경로 3개에 게이트 호출을 추가했다. 게이트 거부 시 INSERT/UPDATE를 실행하지 않으며, 기존 `safe_update()` 보호 동작은 유지한다. B 경로에는 게이트를 강제하지 않았다.

위험 스크립트 `scripts/apply_fnguide_basis_cashflow_annual_20260926.py`는 다음 사유를 출력하는 read-only stub으로 전환했다: 보호표식 검사 없음, `fnguide_naver` 출처 INSERT/UPDATE, 이전 revert 이력(`revert_cf_naver_writes_20260926.py`).

비슷한 `/tmp` 의존 또는 `revert_*` 이력 스크립트는 이번 작업에서 수정하지 않고 목록만 분류했다: `scripts/revert_cf_naver_writes_20260926.py`, `scripts/review/apply_sessionC_da_revert_v6_20261104.py`.
