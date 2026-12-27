# 무효 replay purge 사람 승인 패키지

작성일: 2026-11-15 KST  
범위: `scripts/fix/purge_invalid_replay_runs_20261021.py` 및 현재 PostgreSQL 읽기 전용 재검증

## 결론

이 패키지 작성 세션에서는 DB 쓰기, `--apply`, 서비스 재시작을 하지 않았다. 대상 `rp_*` 46개 run은 이미 2026-10-21에 삭제된 상태이며, 현재 원본 테이블의 대상 행은 0건이다. 따라서 사람 승인 대상은 신규 삭제가 아니라 기존 purge의 복구·보존·영향 확인이다.

## 근거 문서와 코드 판독

- `docs/OPEN_ITEMS.md:122`는 삭제 완료, 백업 5개와 `data_fix_log.id=1458`, 총 12,745행으로 기록한다.
- `CLAUDE.md:693`은 실제 스크립트 경로가 `scripts/fix/purge_invalid_replay_runs_20261021.py`임을 정정한다.
- 스크립트의 기본 실행은 `--apply`가 없을 때 `connect_primary_db(readonly=True)`이며 SELECT 후 `db_writes: 0`으로 종료한다.
- `--apply` 경로에는 백업 테이블 생성/INSERT, 5개 원본 테이블 DELETE, `data_fix_log` INSERT, COMMIT이 있다. 이 세션에서는 실행하지 않았다.
- 적용 안전장치는 exact run ID로 equity curve를 제한하고, 공식 `backtest_run_set_members` 참조가 있으면 거부하며, 백업 수=삭제 예정 수, 삭제 후 readback 0을 검사한다.

## 대상 run 목록

대상은 백업된 `backtest_run_specs_backup_purge_rp_20261021`에서 읽었다. 원본 `backtest_run_specs`에는 현재 0건이므로 목록의 현재 원본 존재 여부를 의미하지 않는다.

```text
rp_0b0f4ce8_0fcd72a5  rp_13a7dd94_1df0b663  rp_1a62b191_93b55ea4  rp_1a62b191_b2a374de
rp_1a62b191_b50cd607  rp_1b885e88_003d1479  rp_1b885e88_0ec4b3d3  rp_1b885e88_e6cfbe45
rp_1ba1880e_47fdb8fd  rp_1e3f2d75_b4501084  rp_2b830042_a60604a8  rp_377e73b2_27d32f17
rp_424e30c5_77220007  rp_43f4cc2e_4930d89d  rp_43f4cc2e_60f9be55  rp_43f4cc2e_b5fc1b9a
rp_54e9c025_5068b279  rp_5e309a4a_bc40d75d  rp_61544744_a2b3b523  rp_6281f0cd_10e465c6
rp_6281f0cd_3590aceb  rp_6281f0cd_e44a69fa  rp_717b0a58_593a934c  rp_76474170_1727fabf
rp_76474170_c219ade7  rp_76474170_f1b28691  rp_78c580ec_cb2f2e45  rp_796596f5_5b0b5130
rp_8e09cd6a_db2989eb  rp_9859466b_af409950  rp_a277efe4_2e8c3ae7  rp_aade2d47_429171f1
rp_ac5805f2_910df42a  rp_b0bb7d96_a21ad4a2  rp_bb7ccf8d_56054f87  rp_bd4d51ed_54917d7a
rp_c1687215_1342277d  rp_c48f087c_f1b3fb92  rp_d06ee40a_3f87689d  rp_d0978cbc_85bfd1c5
rp_d578735f_3494c476  rp_d5835c11_5f972673  rp_d9d28287_66e5ff17  rp_d9d28287_bdbdff99
rp_d9d28287_dfc62904  rp_ec339d55_9977740a
```

## 행 수와 현재 상태

| 테이블 | 역사적 삭제/백업 | 현재 원본 대상 | 상태·근거 |
|---|---:|---:|---|
| `backtest_signal_input_evidence` | 10,892 | 0 | 해결 — 백업 count 및 `data_fix_log` 일치 |
| `backtest_equity_curve` | 1,634 | 0 | 해결 — exact 46 run ID 기준 |
| `backtest_runs` | 46 | 0 | 해결 — backup/readback 증거 |
| `backtest_run_specs` | 46 | 0 | 해결 — backup/readback 증거 |
| `run_verification_artifacts` | 127 | 0 | 해결 — 46 hash + 2026-10-21 guard |
| 합계 | **12,745** | **0** | 해결 — 공식 suite 참조 0 |

## 삭제 이유

`rp_*` replay는 2026-10-21 생성된 데이터 드리프트 차단 대상이다. 운영 공식 suite 선택(`backtest_run_set_members`) 참조가 없음을 확인한 뒤, 해당 비공식 replay의 결과·입력 증거·검증 artifact를 운영 백테스트 원장과 혼동하지 않도록 제거한 것이다. 이 이유는 `data_fix_log.id=1458`, `scope='purge invalid rp_ replay runs 2026-10-21'`, `fix_rule='data_drift_blocked_replay_purge'`에 기록되어 있다.

## 백업 및 되돌림 절차

백업은 다음 5개 PostgreSQL 테이블에 보존되어 있다.

| 원본 | 백업 | 행 수 |
|---|---|---:|
| `backtest_signal_input_evidence` | `backtest_signal_input_evidence_backup_purge_rp_20261021` | 10,892 |
| `backtest_equity_curve` | `backtest_equity_curve_backup_purge_rp_20261021` | 1,634 |
| `backtest_runs` | `backtest_runs_backup_purge_rp_20261021` | 46 |
| `backtest_run_specs` | `backtest_run_specs_backup_purge_rp_20261021` | 46 |
| `run_verification_artifacts` | `run_verification_artifacts_backup_purge_rp_20261021` | 127 |

되돌림은 자동 실행하지 않는다. 사람 승인 후 별도 복구 스크립트/SQL을 작성하여, 먼저 백업 schema/컬럼·PK·FK·중복 여부를 SELECT로 검사하고, 한 트랜잭션에서 `run_specs → runs → evidence/equity → verification artifacts` 순으로 NULL/중복/공식 suite 충돌을 점검하면서 삽입한다. 각 테이블별 INSERT count와 전체 FK/readback, 화면 조회 결과를 독립 검증한 뒤에만 COMMIT한다. 현재 purge 스크립트 자체에는 restore 함수가 없으므로, “백업이 있으니 즉시 자동 복구 가능”으로 해석하면 안 된다.

## 영향 받는 화면·보고서

`routes/backtest.py`는 `backtest_runs`, `backtest_run_specs`, `run_verification_artifacts`를 백테스트 목록·상세·검증·공식 suite 관련 조회에 사용하고, 전략/데이터 가용성 감사 경로는 `backtest_signal_input_evidence`와 `backtest_equity_curve`를 사용한다. 따라서 영향 범위는 다음과 같다.

- 백테스트 실행 목록/상세와 run 검증 상태: 무효 `rp_*`가 더 이상 표시되지 않음.
- equity curve·거래/신호 입력 증거·데이터 가용성 감사: 해당 무효 run의 과거 곡선과 증거가 원본에서 제외됨.
- 공식 suite 선택 및 운영 신호: 현재 참조 0건으로 직접 영향 없음.
- 백업 테이블과 `data_fix_log`는 보존되어 감사·복구 근거로 남음.

## 승인 판단 표

| 항목 | 현재 상태 | 근거 | 다음 행동 |
|---|---|---|---|
| 삭제 대상 식별 | 해결 | 백업에서 46 run, 5개 테이블 12,745행 | 신규 삭제 금지; 복구 필요 시 별도 승인 |
| 삭제 이유 | 해결 | `data_fix_log.id=1458`, drift-blocked replay purge | 승인 기록에 이 근거를 첨부 |
| 백업 보존 | 해결 | 5개 backup table count가 역사적 count와 일치 | 보존정책/백업 접근권한을 사람 검토 |
| 현재 원본 잔존 여부 | 해결 | readonly SELECT 및 스크립트 dry-run 모두 0 | 재측정 결과를 운영 기록에 반영 |
| 되돌림 실행 가능성 | 사람 결정 필요 | 백업은 있으나 restore 코드/검증 절차는 별도 작성 필요 | 복구가 필요할 때만 별도 복구 계획·승인 |
| 화면/보고서 영향 | 진행 가능 | `routes/backtest.py`의 5개 테이블 참조 확인, 공식 suite 참조 0 | 필요 시 백업 제외 상태로 API/화면 smoke test |
| 출처·정본 판정 | 증거 부족 | 이 패키지는 내부 원장·백업·로그만 확인; 외부 단일 출처를 사용하지 않음 | 외부 재판정은 원본 run 입력과 독립 기준 확보 후 수행 |

## 실행 증거

읽기 전용 명령:

```text
venv/bin/python scripts/fix/purge_invalid_replay_runs_20261021.py
venv/bin/python - <<'PY' ... connect_primary_db(readonly=True) ... PY
```

dry-run 결과: `mode=dry_run`, `rp_run_ids_count=0`, 각 원본 대상 count=0, `run_set_members_refs=0`, `db_writes=0`. 이 세션에서는 후보 정정 데이터가 생성되지 않았으므로 `apply_cell_fixes.py`의 `candidate_hash/validate_row` 호출 대상도 없다.
