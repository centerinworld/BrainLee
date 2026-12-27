# CRIT-STRAT 전략 재검증·탐색 합의안

작성일: 2026-11-15 (KST)  
범위: 전략 실행 계획 초안에 대한 독립 비판 검토와 합의안 작성. 이 문서 작성 중 코드·DB·서비스·운영 신호를 변경하지 않았고, SELECT 외 DB 작업·백테스트·가상매매·주문은 실행하지 않았다.

## 1. 독립 판정과 합의 결론

초안의 큰 방향(새 snapshot 고정, 기존 결과 보존, 27×6=162개를 별도 run-set으로 재실행, 폐기 사유별 재검증, 최종시험 잠금, 세 단계 독립 승인, 운영 연결 금지)은 정합하다. 다만 초안은 일부 합격 기준이 선언형이고, 현재 구현의 실행·저장 경로와 데이터 readiness를 충분히 차단하지 못한다. 따라서 아래 변경을 합의한다.

검토자 의견 (a)~(e)는 모두 타당하다.

- ST-11/12에는 후보 상한, 총 평가 건수, wall-clock 예산, 병렬도, 중단·재개 규칙을 사전 고정한다. 유효 테스트 수는 단순 후보 수가 아니라 `(독립 후보 가설 × 파라미터 조합 × exit 정책 × universe/benchmark 변형 × seed/tie-break 재실험)`의 사전 등록된 평가 단위로 산정하고, 중복·상관 후보를 합치는 규칙과 계산식·파일을 남긴다.
- D&A와 EBITDA/CapEx 의존 전략은 ST-02에서 일반 162건과 분리한다. 정책 2A, 정책 4(04:00 조건부 적용), 고정분모 CapEx 84/85칸의 상태가 확정되기 전에는 “재실행 완료”가 아니라 `blocked_data_readiness` 또는 `conditional_replay`다. 초안의 85칸 표기는 현재 문서 간 84/85 및 시점별 KPI가 혼재하므로 ST-02가 기준 문서·분모·as-of를 먼저 고정한다.
- 모든 item은 실행 가능한 명령 또는 산출물 필드와 예상 exit/판정 조건을 갖는다. 명령은 실행 전에 검토용으로 기록하고, 이 작업에서는 실행하지 않는다.
- ETF 정책 7C 보류는 ETF를 직접 쓰는 전략뿐 아니라 ETF benchmark·유니버스·breadth·시장노출 파생 전략까지 영향 태그를 전파한다. KRX canonical과 secondary를 분리하고 secondary 실패가 canonical을 덮지 않게 한다.
- 운영 연결 금지는 문서 주장만으로 통과시키지 않는다. registry 변경 diff, signal/paper adapter 호출 경로, DB grant/trigger/테이블 write probe를 별도 read-only/static 검사로 증명하고 실패 시 차단한다. 현재 `routes/backtest.py`의 POST 실행 경로와 `run_selected_strategy_replays.py`의 `--run` 경로는 실행·기록을 발생시킬 수 있으므로 ST-04/ST-14에서 명시적으로 차단·감사한다.

현재 관측된 사실도 계획의 전제가 아니라 재확인 대상이다. 공식 선택 27개와 6기간 162개는 registry/catalog/UI/API를 상호 대조해야 하며, 과거 162개는 data/code drift로 재현성 증거가 아니다. `high_profit_compound`의 비용 경로 우회, `BACKTEST_REALISM_AUDIT.md`의 PIT·체결·유니버스 미완성, `FINANCIAL_STATEMENTS.md`의 D&A/CapEx 미해결, ETF 7C/allowlist 보류는 모두 승격 차단 사유다.

이번 독립 대조에서 PostgreSQL primary에 read-only 연결해 `selected_run_registry`의 `report_type='strategy_center'`는 27행, distinct 전략은 27개로 확인했다. 다만 registry 자체에는 `period` 열이 없고 기간은 `backtest_run_set_members.period_label`에 있으므로, 초안의 “registry에서 27×6을 직접 확인”하는 표현은 부정확하다. 6기간·162 unique 관계는 ST-01에서 `period_label`/`run_hash`를 조인해 다시 산출해야 하며, 이 문서 작성 중 해당 산출을 완료했다고 주장하지 않는다. 서비스 PID/CWD는 권한 제한으로 `ps`가 실행되지 않아 운영 상태를 단정하지 않는다.

## 2. 실행 item 표

상태는 모든 item을 `planned`로 시작하되, 선행 결과가 충족되지 않으면 해당 item은 `blocked_*`로 기록하고 다음 독립 item은 계속 진행한다. 담당 표기는 요청 형식대로 `Codex 실행 / Claude 검증 / 새 세션 확정`을 유지한다.

| ID | 목적 | 선행 | 입력 | 절차 | 산출물 | 합격 기준(검증 명령 포함) | 예상 소요 | 위험·방지책 | 담당 |
|---|---|---|---|---|---|---|---|---|---|
| ST-01 | 전략센터 기준선·162 구성 확정 | 문서 승인, read-only | UI/API 코드, `selected_run_registry`, `backtest_run_set_members` 관계 | 전략키·기간·UI/API catalog·registry를 독립 대조하고 원본 SELECT 결과를 저장 | `baseline/catalog.json`, `baseline/sql_results.json`, `baseline/manifest.sha256` | 27 unique 전략, 6 unique `period_label`, 162 unique `(strategy, period_label, run_hash)` 관계가 모두 일치; `duplicate_count=0`, `missing_count=0`. 검증: `venv/bin/python scripts/ops/build_selected_strategy_replay_plan.py --output research_outputs/plan_strat_20261115/baseline/replay_plan.json`; 별도 `SELECT ... GROUP BY ... HAVING COUNT(*)<>1` 결과를 산출물에 포함 | 1~2시간 | registry 행과 component 수 혼동 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-02 | 숫자 readiness·전략 영향 판정 | ST-01 | `FINANCIAL_STATEMENTS.md` §9-2-7·§7, `OPEN_ITEMS.md`, field verification, D&A/ETF 상태 | 27전략의 실제 입력 필드를 코드에서 추출해 데이터셋·PIT·CFS/OFS·단위·분모와 매핑. D&A/EBITDA/CapEx 및 ETF 의존 전략을 별도 cohort로 분리 | `readiness_matrix.json`, `dependency_register.md`, `cohort_decision.json` | 각 전략에 `fields`, `source_basis`, `pit_status`, `asof`, `unresolved_count`, `block_reason`, `cohort` 존재. 정책 2A·4가 미확정이거나 CapEx 고정분모의 기준/분모가 문서 간 불일치하면 해당 cohort=`blocked_data_readiness`; 0/최신값 보간 0건. 검증: `rg -n "depreciation|ebitda|capex|etf|benchmark" backtest_strategies backtest_common.py`; 고정분모는 문서 수치와 `research_outputs/*kpi*json` read-only 비교표로 확인 | 2~4시간 | 84/85 혼용, CFS/OFS·분기/YTD 혼동 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-03 | 새 데이터 snapshot 고정 | ST-02의 허용 cohort 판정 | PostgreSQL primary, 가격·기업행위·재무·PIT·수급·유니버스·benchmark | `data_asof_ts`와 확정 거래일을 고정하고 원천 watermark·row hash·root hash·revision·NULL/중복·경계값을 manifest에 기록. raw/정규화 보관은 append-only로 별도 승인 후 수행 | `snapshot_manifest.json`, `table_hashes/`, `snapshot_receipt.md` | 재계산 hash 일치, table별 row count/min/max/NULL/duplicate 기록, CFS/OFS·상폐·ETF 포함 여부 기록, drift canary 결과 명시. 검증: 스냅샷 생성기의 `--dry-run/--verify`(구현 전에는 명령 계약만 기록)와 `sha256sum -c manifest.sha256`; DB는 SELECT만 | 2~8시간 | snapshot 중 데이터 갱신·부분 보관 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-04 | 엔진·실행·운영 차단 계약 고정 | ST-03 | git/worktree, lockfile, runner, registry, signal/paper 경로 | 파일 hash·commit·dirty 상태·파라미터 schema를 고정하고 미래값 canary, 쓰기 경로, 권한을 검사. 실행 명령은 dry-run만 허용 | `code_fingerprint.json`, `execution_contract_report.md`, `write_path_audit.json` | dirty tree=0; 필수 모듈 hash 완전; 미래값 삽입 결과 불변; registry write diff=0; signal/paper/order 호출=0. 검증: `git diff --check`; `pytest -q tests/test_backtest_execution_contract.py tests/test_backtest_leakage_canary.py tests/test_signal_data_gate.py tests/test_strategy_research_guard.py`; `rg -n "INSERT|UPDATE|DELETE|persist|register|paper|order|selected_run_registry" routes/backtest.py scripts/ops/run_selected_strategy_replays.py signal_data_gate.py` 결과를 경로별 판정표로 저장. DB grant/read-only probe는 SELECT 결과만 저장 | 2~6시간 | dry-run 함수가 내부적으로 insert할 수 있음; API POST와 replay `--run` 오사용 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-05 | 공식 162개 기준선 재실행 | ST-02에서 허용된 baseline cohort, ST-03·04, 별도 실행 승인 | 27×6, snapshot, cost/execution contract | 먼저 1건 pilot로 시간·메모리·출력 크기 측정 후, 별도 immutable run-set에서 162건 실행. readiness 차단 cohort는 실행하지 않고 사유만 기록 | `run_set_manifest.json`, `results/`, `pilot_receipt.json`, `resume_log.json` | 실행 대상/제외 대상이 cohort와 일치; 대상은 100% 결과·snapshot/code/PIT/cost 지문·status 보유; 중복 0, drift 0, 오류 0. 검증: `python scripts/ops/run_selected_strategy_replays.py`(계획 dry-run)와 실행 승인 후 `--run --limit N` 로그의 `completed+blocked+failed=planned`; DB read-back SELECT로 immutable key·중복 확인 | pilot 1~2시간, 전체 수시간~수일 | 현재 runner는 DB에 run을 기록; checkpoint·idempotency·병렬도 고정, 기존 registry 불변 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-06 | 결과 입력·PIT·가격 read-back | ST-05 | run 결과·snapshot manifest·원천 SELECT | 표본이 아닌 사전 지정 전수/층화표본으로 신호일·체결일·factor·avail date·CFS/OFS·상장상태·비용을 값/단위/시점까지 대조 | `readback/price_fin_pit.json`, `readback/mismatches.csv` | `compared_rows`, `mismatch_rows`, `unresolved_rows` 명시; mismatch 0이 아니면 해당 전략/기간 승격 차단. 검증: `pytest -q tests/test_selected_strategy_price_integrity.py tests/test_pit_financial_loader.py`; 산출물의 key별 `source_value`, `run_value`, `tolerance`, `verdict` 필수 | 4~12시간 | row 존재만 확인하는 가짜 검증 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-07 | 폐기·퇴역 전략 inventory | ST-01·02 | `Stock_Strategy.md`, discovery/return/repro/cost/realism 문서, 코드 catalog | UI 숨김이 아닌 전략키·함수·artifact·폐기 사유·현재 상태를 전수 연결 | `retired_strategy_inventory.md`, `retired_strategy_matrix.json` | 후보 100%에 `strategy_key`, `reason`, `evidence_path`, `runnable`, `dependencies`, `retest_class`; 사유 미상 0. 검증: `rg -n "retir|폐기|legacy|deprecated|overfit|data error" docs backtest_strategies`와 catalog diff | 3~6시간 | registry 밖 후보 누락 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-08 | 데이터 오류 폐기 전략 재검증 | ST-07·ST-03, 해당 데이터 readiness | 수정 전후 원천·PIT·adjusted price snapshot | 원인 제거 read-back 후 동일 계약으로 재실행; 미해결이면 중단. D&A/CapEx cohort는 ST-02 확정 snapshot 이후에만 실행 | `retired/data_error_revalidation/`의 run manifest·원인분해 | 오류 셀/행별 before/after/source evidence·PIT·cost·drift 필드; unresolved 0인 경우에만 연구 결과 확정, 자동 부활 금지. 검증: ST-06 명령 + `tests/test_selected_strategy_replays.py` | 전략별 6기간, 수시간~수일 | 수정값 소급·재작성 누출; revision/as-of 고정 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-09 | 성과 부진 폐기 전략 재검증 | ST-07·03·04 | 동일 snapshot/benchmark/cost | 평균뿐 아니라 하위기간·MDD·turnover·trades·regime·forward를 사전 기준으로 계산 | `retired/performance_revalidation/` | 기준·분모·benchmark hash·기간별 표·전진 결과 필수; 자동 부활 0건. 검증: `python -m pytest -q tests/test_backtest_final_liquidation.py tests/test_backtest_static_contracts.py` 및 결과 schema 검사 | 전략별 6기간 + benchmark, 수시간 | benchmark/기간을 사후 변경 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-10 | 과최적화 폐기 전략 재검증 | ST-07·03·04 | 원 파라미터·탐색 이력·blind final split | 원 파라미터 재현 후 train/validation/final 또는 WF 분리; 인접 파라미터·seed·tie-break 안정성 측정 | `retired/overfit_revalidation/` | final 접근 로그 0; 유효 테스트 수 계산표·보정 Sharpe·stability grid·seed 분포 존재; final 재튜닝 0. 검증: `tests/test_selected_strategy_replays.py` + `final_test_receipt.json`의 접근 이벤트 검사 | 수시간~수일 | 시험기간 snooping | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-11 | 탐색 공간·계산 예산 사전등록 | ST-05, ST-08~10 판정 | baseline, 후보 가설, 매수/매도/ensemble 정책 | 후보를 신호·보유·매도·포지션·유동성·레짐·조합으로 분리하고 hash 등록. 상한을 고정: `max_candidate_families`, `max_candidates`, `max_param_configs`, `max_evaluations`, `max_wall_clock_minutes`, `max_parallel_workers`, `max_seeds`; 초과 시 자동 중단·추가 승인 | `search_space_spec.md`, `candidate_registry.json`, `budget.json`, `effective_tests.json` | 사후 후보 0; 각 후보에 hypothesis·code/data hash·family·parameter hash·예산 slot 존재. 유효 테스트 수는 `N_eff = unique(hypothesis_id, parameter_hash, exit_policy_hash, universe_hash, benchmark_hash, seed_group)`로 계산하고, 상관 후보 cluster를 사전 규칙으로 1개 family test로 축약할지 명시. `raw_evaluations`, `unique_hypotheses`, `clusters`, `N_eff`, `formula_version` 모두 기록. 검증: JSON schema/중복 key 검사와 후보 수·예산 합계가 budget과 일치하는 read-only validator | 3~8시간 | 데이터 보고 후보를 사후 가설로 포장; 상한 없는 탐색 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-12 | 공정한 탐색·선정 | ST-11·ST-03~06, readiness 통과 | locked train/validation/final 또는 WF, benchmark, budget | train에서만 선택; validation 고정 평가; final은 잠금. `N_eff`와 사전 등록된 평가 수로 multiple testing/deflated Sharpe 보정. 예산·병렬도·seed·tie-break를 기록하고 초과 시 실패 | `search/results.parquet`, `selection_report.md`, `final_test_receipt.md`, `budget_usage.json` | `final_access_count=0`(최종 확정 전), `budget_overrun=0`, 보정 통과, 기간/국면 일관성·MDD/tail·최소 거래수·전진 기준 충족. 검증: `budget_usage.json` 합계와 budget 비교, `final_test_receipt` 접근 로그, 결과에 `N_eff`·보정식·threshold·탈락사유 필수 | 수십~수백 평가, 수시간~수일 | winner’s curse·선택 순서 운; nested/WF·blind final·재실험 고정 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-13 | 현실성·생존편향·ETF 영향 감사 | ST-05·12, ETF 영향 cohort 판정 | PIT·adjusted price·security master history·체결/비용·ETF source status | 상폐·날짜별 유니버스·공시시각·ADV/부분체결·호가/슬리피지·T+2·세금·benchmark 스트레스. ETF 사용 전략/benchmark는 7C 상태를 전파하고 KRX canonical/secondary 결과를 별도 표기 | `realism_audit.md`, `stress_matrix.csv`, `etf_impact_register.json` | 미래값 canary 불변; 상폐 포함; stress 후 승격 기준 유지. 7C 보류 영향 cohort는 canonical evidence 없으면 `blocked_etf_7c`; secondary 실패만으로 canonical을 무효화하지 않음. 검증: `pytest -q tests/test_backtest_leakage_canary.py tests/test_selected_strategy_price_integrity.py`; ETF audit의 `canonical_rows`, `secondary_rows`, `blocked_rows` 필수 | 4~16시간 | current universe·전액체결·ETF secondary 혼동 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-14 | 독립 승인과 운영 연결 차단 | ST-06·08~13 | 모든 manifest/result/readback/report | Codex 독립 재현·수치검증 → Claude 정책·정본검증 → 새 세션 확정. 승인 전 registry select·signal/paper/order 연결 금지. 운영 연결 필요 시 별도 change item·승인·read-back | `approval/independent_codex.md`, `approval/claude.md`, `approval/new_session_decision.md`, `operation_block_receipt.json` | 세 문서에 manifest hash·비교 row 수·불일치·blocker가 있음; `unresolved=0`; registry diff=0; signal/paper/order write probe=0; DB privilege/ownership/trigger 점검 결과 기록; 운영 API 상태 확인 전 연결 불가. 검증: `git diff --exit-code -- selected_run_registry 관련 산출물`(경로 지정), `pytest -q tests/test_signal_data_gate.py tests/test_strategy_research_guard.py tests/test_strategy_risk_gate_connection.py`, DB는 `information_schema`/`pg_catalog` SELECT만 | 1~3일 | 작성자 자기검증·문서만의 차단; 권한 분리와 artifact hash 고정 | Codex 실행 / Claude 검증 / 새 세션 확정 |

## 3. 우선순위와 병렬 실행 계획

1. P0 차단선: ST-01과 ST-07은 병렬로 조사할 수 있다. ST-02는 ST-01 전략 목록이 필요하지만, 재무/ETF 문서의 readiness 사실 수집은 병렬 선행 가능하다. ST-04는 ST-03의 snapshot hash를 받아야 최종 고정하되, 실행·운영 쓰기 경로 정적 감사는 먼저 할 수 있다.
2. P1 기준선: ST-03과 ST-04의 허용된 검사 부분은 병렬 수행 가능하다. ST-03이 끝나고 ST-02 cohort가 확정되면 ST-05를 pilot로 시작한다. ST-05 동안 ST-06 검증 도구의 dry-run/schema 검사는 준비할 수 있으나 결과 read-back은 결과 생성 이후다.
3. P1 폐기군: ST-07이 완료되면 ST-08·ST-09·ST-10은 서로 다른 사유군에 대해 병렬 가능하되, 공통 snapshot/contract를 공유하고 각 결과를 섞지 않는다. D&A/CapEx 보류군은 readiness 확정 전 대기한다.
4. P2 탐색: ST-11은 ST-05 및 폐기군의 실행 결과를 참고할 수 있지만 후보를 사후 추가하지 않는다. ST-12는 ST-11과 ST-03~06의 품질 게이트가 모두 통과한 뒤 시작한다. ST-13은 baseline 현실성 감사와 탐색 결과 stress를 각각 병렬화할 수 있다.
5. P0 최종 차단: ST-14는 모든 관련 item의 artifact hash가 고정된 뒤 수행한다. 운영 연결은 이 계획의 완료에 포함하지 않으며, 별도 승인 item이 없으면 금지 상태를 유지한다.

병렬도는 ST-11에서 정하는 것이 아니라 계산 예산과 자원 측정 결과로 사전 등록한다. ST-05 pilot 전에는 `parallel_workers=1`로 두고, pilot의 peak memory/I/O/DB lock 지표가 없으면 병렬도를 늘리지 않는다. 실행 중 장애 재개는 동일 idempotency key로만 허용하며, 결과를 덮어쓰거나 기존 registry를 수정하지 않는다.

## 4. 초안 대비 변경 사항

1. ST-02에 D&A·EBITDA·CapEx 의존 전략의 별도 cohort와 `conditional_replay/blocked_data_readiness` 판정을 추가했다.
2. 정책 2A·정책 4의 적용 시점과 CapEx 고정분모의 기준일·분모 확인을 ST-02의 선행 게이트로 올렸다. 문서 간 84/85 차이는 해소 전 숫자 하나로 고정하지 않는다.
3. ST-11/12에 후보·파라미터·평가 건수·시간·병렬도·seed 상한과 자동 중단 규칙을 추가했다.
4. 유효 테스트 수 `N_eff`의 식, 중복/상관 후보 처리 단위, `formula_version`과 계산 산출물 필드를 명시했다.
5. 모든 ST에 검증 명령·필수 산출물 필드·불일치 시 차단 조건을 추가했다.
6. ETF 7C의 영향 범위를 ETF 직접 전략에서 benchmark·breadth·시장노출 파생 전략까지 확대하고, KRX canonical/secondary를 분리했다.
7. ST-04와 ST-14에 registry select 변경, API POST 실행, replay의 `--run`, signal/paper/order 경로 및 DB write/권한 검사를 추가했다. “연결 금지”를 문서 선언이 아니라 검증 receipt로 만들었다.
8. ST-05를 무조건 162건 완료로 정의하지 않고 readiness가 허용한 cohort와 차단 cohort를 구분한다. 기존 결과는 새 결과로 덮어쓰지 않는다.
9. 병렬 실행은 item별로 허용하되, 실제 worker 수는 pilot 측정 후 고정하고 idempotency/checkpoint를 필수화했다.

## 5. 남은 이견·확정이 필요한 항목

현재 검토자와 초안 작성 관점 사이에 남은 실질 이견은 없다. 다만 다음은 새 세션이 근거를 읽고 확정해야 하므로 합의안에서 임의 결정하지 않는다.

- CapEx 고정분모가 현재 문서에서 84인지 85인지: `FINANCIAL_STATEMENTS.md`의 최신 §7/§9-2-7, `OPEN_ITEMS.md`, 최신 KPI artifact의 동일 as-of를 비교해 하나의 기준을 선택한다. 그 전에는 ST-02와 관련 전략을 차단한다.
- 정책 2A D&A 구성요소 합과 정책 4 04:00 조건부 적용의 효력 발생 시점: 적용 승인·read-back·운영 경로 확인이 없는 상태에서는 snapshot에 반영하지 않는다. “정책이 문서에 있음”은 데이터 확정이 아니다.
- ETF 7C의 최종 해소 여부: `docs/ETF_ALLOWLIST_APPROVAL_PACKAGE_20261115.md`의 289480 보류 및 canonical/secondary 근거를 새 session이 다시 판정한다. 7C 미해결이면 영향 cohort는 계속 보류한다.
- `N_eff`의 상관 후보 cluster 임계값: 합의안은 cluster를 1개 test로 축약할 수 있음을 요구하지만, correlation metric·threshold·family 정의는 ST-11에서 사전 등록하고 Claude와 새 세션이 승인한다. 사후에 유리한 threshold를 선택할 수 없다.
- 운영 차단의 DB 권한 증거 범위: read-only 앱 role의 effective privilege와 ownership/role membership은 `pg_catalog` SELECT로 확인하되, superuser/break-glass 경로는 운영 통제로 별도 감사한다. 이를 일반 앱 role의 안전성 증명으로 과장하지 않는다.

## 6. Open Item 등록 문구

`docs/OPEN_ITEMS.md`에 등록할 제목은 `PLAN-STRAT — 전략센터 27×6 전수 재검증·폐기 전략 재검증·최적 전략 탐색`으로 한다. 상태는 `blocked_data_readiness`로 시작한다. 완료는 결과 파일 생성이 아니라 ST-01~14의 적용 가능한 cohort 완료, snapshot/read-back, 예산·다중검정·현실성 게이트, 세 단계 독립 승인, 운영 연결 차단 receipt 및 별도 운영 승인/read-back까지 충족한 경우에만 인정한다. D&A/EBITDA/CapEx와 ETF 7C 보류 cohort는 데이터 확정 전 재실행 완료로 세지 않는다.

이번 문서 작업은 계획과 검증 계약을 정리한 것이며, 어떤 코드·DB·서비스·운영 신호·백테스트에도 변경이나 실행을 가하지 않았다.

DONE: docs/STRATEGY_RERUN_PLAN_CONSENSUS_20261115.md
