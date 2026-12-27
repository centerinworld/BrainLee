# PLAN-STRAT 전략 재검증·최적 전략 탐색 실행 계획 초안

작성일: 2026-11-15 (KST)  
범위: 분석·문서 작업만 수행. 본 문서 작성 중 코드·DB·서비스·운영 신호·가상매매를 변경하지 않았고, 백테스트도 실행하지 않았다.

## 1. 요청과 정책 결정

사용자 요청은 전략센터의 매수·매도 전략을 현재 데이터 기준으로 전수 재검증하고, 과거 폐기 전략도 폐기 사유에 맞춰 재검증한 뒤, 운영에 연결하기 전에 최적 전략 탐색 절차를 완성하는 것이다.

적용 정책은 사용자 결정 A이다.

- 새 데이터 스냅샷을 먼저 고정한다.
- 공식 선택 전략 27개 × 6개 기간 = 162개를 새 run-set으로 전부 재실행한다.
- 기존 결과는 이력·비교용으로만 보존하며 덮어쓰지 않는다.
- 독립 검증과 승인을 통과하기 전에는 신호·paper/virtual trading·주문·자동매매에 연결하지 않는다.
- “최고 전략”은 단일 수익률 1위가 아니라 비용·위험·기간 일관성·재현성·전진검증을 모두 통과한 운영 후보로만 정의한다.

## 2. 현재 사실 확정 (읽기 전용 조사 결과)

### 2.1 전략센터의 실체

| 층위 | 현재 확인한 경로·사실 |
|---|---|
| 프런트 | `frontend/src/hub/modules.js`의 `/lab` Stock Lab, `strategy_hub` 및 `backtest` 탭. `frontend/src/views/BacktestView.jsx`가 `/api/backtest/list`, `/matrix`, `/strategies`, 개별 실행 및 `run-all-matrix`를 호출한다. |
| 백엔드 | `routes/backtest.py`의 전략 목록·매트릭스·실행 API. 전략센터 관련 보조 경로로 `routes/strategy_data_lab.py`가 있다. |
| 엔진 | `backtest.py`는 호환 re-export shim이며 공통 로직은 `backtest_common.py`, 개별 전략은 `backtest_strategies/*.py`에 있다. |
| 레지스트리·실행 | `selected_run_registry` → `backtest_run_set_members` → `backtest_run_specs` → `backtest_runs`가 공식 선택 suite와 구성 run을 잇는 경로다. `scripts/ops/build_selected_strategy_replay_plan.py`가 이 경로를 읽어 계획을 만든다. |
| 재현 러너 | `scripts/ops/run_selected_strategy_replays.py`는 원래 사양의 코드 worktree, source snapshot, run hash를 비교하고 drift 시 기본 차단한다. `--allow-data-drift` 결과는 exact replay 증거가 아니다. |
| 운영 보호 | `docs/SIGNAL_RULES.md`가 신호 규칙의 단일 정본이며, 전략 연구 결과는 승인 전 운영 신호·주문으로 승격하지 않는다. |

### 2.2 DB 카탈로그 확인

2026-11-15 읽기 전용 PostgreSQL `information_schema` 조회로 다음을 확인했다.

| 항목 | 확인값 | 해석 |
|---|---:|---|
| `selected_run_registry` 행 | 27 | `report_type='strategy_center'` 공식 선택 전략 수 |
| 공식 suite 구성요소 | 162 | 27개 × 아래 6기간 |
| `backtest_run_specs` 행 | 9,773 | 이력 포함; 공식 선택 결과 수가 아님 |
| `backtest_runs` 행 | 9,656 | 이력 포함; 운영 승인 증거가 아님 |
| `backtest_run_set_members` 행 | 2,688 | 여러 suite 이력 포함 |
| 기간 | `20.3~21.11`, `21.12~22.10`, `22.11~23.10`, `23.11~24.12`, `24.6~25.5`, `25.6~26.3` | 새 run-set에서도 동일 비교기간을 기본 기준선으로 유지 |

현재 공식 선택 전략 키는 다음 27개다: `composite`, `contract_momentum`, `deep_recovery`, `earnings_conviction`, `earnings_supply_discovery`, `extreme_dd_volume`, `golden_cross`, `high_profit_compound`, `low_base_breakout`, `megatrend`, `minervini`, `moonshot_turnaround`, `recovery`, `regime_adaptive`, `se_momentum`, `sector_focus`, `turnaround`, `v_trend`, `v1_value`, `v10`, `v11`, `v12`, `v2`, `v4`, `v5`, `v8`, `vbr`.

### 2.3 기존 결과를 새 결과로 간주하면 안 되는 이유

- `docs/REVIEW_STRATEGY_REGISTRY_REPRO_20261020.md`는 공식 선택 162개가 재현성 `unverified`이며, 과거에 별도로 통과한 artifact와 공식 suite의 전략·기간·code fingerprint·PIT·비용 사양 일치가 확인되지 않았다고 기록한다.
- 같은 문서는 원본 source snapshot과 현재 snapshot의 `financial_data` 행수·revision·가격/PIT 로그가 달라 exact replay가 차단되었음을 기록한다. 따라서 현재 DB에서 기존 run을 “재현 완료”로 덮어쓰지 않는다.
- `docs/STRATEGY_COST_AUDIT_20261017.md`에 따르면 `high_profit_compound`는 공통 `_net_profit()` 비용 경로를 우회하므로 비용 포함 전략과 직접 비교할 수 없는 legacy 결과다.
- `docs/BACKTEST_REALISM_AUDIT.md`는 공시 시각, PIT 재무 판본, 호가·VWAP·스프레드, ADV/부분체결, T+2 현금, 날짜별 유니버스·상폐 및 시장분류의 전수 계약이 아직 동일하게 강제되지 않는다고 지적한다.
- `docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md`의 과거 고수익·슬리브 결과는 연구 이력이지 현재 운영 승격 근거가 아니다. 경로 의존성, PIT·전진검증·통합 MDD 미충족이 명시되어 있다.

## 3. 스냅샷·실행 사양 고정 계약

새 run-set은 기존 `selected_run_registry`를 수정하지 않고 별도 suite/run-set으로 만든다. 실행 전에 아래 manifest를 생성하고 해시를 고정한다.

### 3.1 데이터 스냅샷

1. `data_asof_ts`를 하나의 UTC/KST 명시 시각으로 고정하고, 가격 종료일은 잠정 가격 정책을 통과한 확정 거래일로 고정한다.
2. 가격, 기업행위·수정계수, 재무 CFS/OFS, `fin_disclosure_dates`/PIT facts, 수급·시총·주식수, 날짜별 상장·거래 가능 유니버스, 섹터·종목분류, benchmark의 원천별 watermarks와 revision을 manifest에 기록한다.
3. 각 논리 입력 행을 canonical JSON으로 정규화한다. 키 순서, NULL 표현, 날짜·통화·단위를 정규화하고, 행의 primary key와 모든 전략 입력 필드를 포함한다.
4. `sha256(canonical_row_bytes)`를 행 단위로 계산하고, 테이블별 정렬된 행 해시 목록의 Merkle/root hash 또는 `sha256('\n'.join(row_hashes))`를 계산한다. 원천별·테이블별 행수, min/max 날짜, NULL·중복 수, root hash를 manifest에 저장한다.
5. manifest 전체와 실행 입력 목록의 SHA-256을 별도로 저장한다. 실행 중 재조회한 fingerprint가 manifest와 다르면 해당 run을 시작하지 않고 `blocked_snapshot_drift`로 남긴다.
6. 원본 raw/정규화 snapshot은 append-only 보관 영역에 저장한다. 백업·복구 및 read-back 검증 없이 “스냅샷 고정”으로 인정하지 않는다.

### 3.2 코드·엔진 지문

- 실행 commit, dirty tree 여부, Python/의존성 lock 지문, `backtest.py`, `backtest_common.py`, 사용 전략 파일, PIT loader, 가격·기업행위·비용/체결 모듈의 파일별 SHA-256을 기록한다.
- `engine_version`, `code_fingerprint`, `source_snapshot`, `data_asof_ts`, `parameter_json`, `signal_timing`, `execution_timing`, `universe_version`, `allocation_rule`, `fee_model`을 각 run spec에 불변으로 남긴다.
- dirty tree, 미커밋 변경, 파일 지문 불일치, 파라미터의 암묵적 기본값은 실행 차단 사유로 취급한다.
- worktree나 snapshot을 재사용할 때도 실제 파일 지문을 독립 검증하고, 성공적인 함수 반환만으로 재현성 통과를 선언하지 않는다.

## 4. 실행 item 목록

예상 시간은 사전 실행 없는 계획값이다. 각 item의 소요는 실행 환경·종목 수·I/O에 따라 측정하고, 아래 건수는 최소 예상치다.

| ID | 목적 | 선행 조건 | 입력 | 수행 절차 | 산출물 경로 | 합격 기준 | 예상 소요 | 위험·방지책 | 담당 |
|---|---|---|---|---|---|---|---|---|---|
| ST-01 | 현재 전략센터·레지스트리 기준선 확정 | 본 문서 승인, read-only 권한 | 프런트/API/DB catalog, 27×6 목록 | UI/API/DB 경로와 전략키·기간·run 관계를 대조하고 registry 원본을 보존 | `research_outputs/plan_strat_20261115/baseline/` | 27개, 6기간, 162개 관계가 상호 일치; 누락·중복 0 | 실행 0건, 1~2시간 | suite hash와 component hash 혼동 방지; 독립 SQL read-back | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-02 | 숫자 데이터 readiness와 전략 영향 판정 | ST-01 | `FINANCIAL_STATEMENTS.md` §9-2-7·§7, field verification, D&A/ETF 상태 | 재무·가격·수급·ETF 의존 필드를 전략별로 매핑하고 사용 불가/보류/근사 등급을 부여 | `readiness_matrix.json`, `dependency_register.md` | 27개 모두 입력 필드·PIT 등급·차단 사유가 명시됨; 미확인 값을 0 또는 최신값으로 대체하지 않음 | 실행 0건, 2~4시간 | 고정분모 85칸과 모집단 혼동; CFS/OFS 분리·단위·재작성 판정 유지 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-03 | 새 스냅샷·행 단위 해시 고정 | ST-02 승인 | PostgreSQL primary, 가격/재무/PIT/유니버스/benchmark | `data_asof_ts` 고정, 원천별 watermark·행 hash·root hash·manifest 생성 및 별도 read-back | `snapshot_manifest.json`, `table_hashes/*.json`, `snapshot_receipt.md` | 해시 재계산 일치; 중복·NULL·날짜 경계·CFS/OFS·상장폐지 포함 여부가 기록됨; drift test 통과 | 실행 0건, 2~8시간 | snapshot 중 갱신·부분 백업; 작업 중 쓰기 금지, row count와 root hash 동시 검증 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-04 | 엔진·코드·실행 계약 고정 | ST-03 | clean worktree, lockfile, engine modules | 파일 지문·commit·환경·파라미터 schema를 묶고 실행 contract/미래값 canary를 dry-run 검증 | `code_fingerprint.json`, `execution_contract_report.md` | dirty tree 0, 필수 모듈 지문 완전, 미래 재무·가격·수급 삽입 전후 결과 불변 | 실행 0건, 2~6시간 | 일부 전략만 PIT/adjusted price 사용; 전략별 fail-closed allowlist | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-05 | 162개 공식 선택 전략 새 run-set 재실행 | ST-03·ST-04·승인 | 27전략, 6기간, 고정 snapshot, 비용/체결 계약 | `build_selected_strategy_replay_plan.py`로 읽기 전용 계획 생성 후 별도 run-set으로 162건 실행; 기존 registry는 변경하지 않음 | `run_set_manifest.json`, `results/strategy_period/*.json`, DB의 새 immutable spec/run-set(별도 승인 시) | 162/162 완료, 각 결과에 snapshot/code/PIT/cost 지문 존재, 오류·누락 0, exact input drift 0 | 162건, 수시간~수일(사전 1건 pilot 후 병렬도 확정) | 장시간 실패·부분 완료·DB 중복; idempotency key와 checkpoint, 실패 재개, 기존 결과 read-only 보존 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-06 | 새 결과의 가격·재무·PIT read-back | ST-05 | 162 결과 및 입력 manifest | 표본·전수에서 신호일, 다음 체결일, adjusted factor, avail date, CFS/OFS, 상장 상태, 거래비용을 원천과 대조 | `readback/price_fin_pit_readback.json`, `readback_mismatches.csv` | 비교 row 수·불일치 수가 보고되고, 1건이라도 미해결이면 해당 전략/기간 승격 차단 | 162건 결과 검증, 4~12시간 | row 존재만 확인하는 가짜 검증; 값·단위·시점까지 비교 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-07 | 폐기 전략 전수 목록·사유 분류 | ST-01·ST-02 | `Stock_Strategy.md`, discovery/return/repro/cost/realism 문서, historical artifacts | 폐기/퇴역/legacy/보류 전략을 사유별로 분류하고 현재 실행 가능성·의존성·기존 결과의 사용 금지선을 기록 | `retired_strategy_inventory.md`, `retired_strategy_matrix.json` | 폐기 후보 100%가 전략키·사유·근거·현재 상태와 연결됨; 사유 미상 0 | 실행 0건, 3~6시간 | UI 숨김을 폐기와 혼동; registry 밖 후보를 누락하지 않음 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-08 | 데이터 오류 때문에 폐기된 전략 재검증 | ST-07·ST-03 | 수정된 재무·가격·PIT·adjusted price snapshot | 오류가 실제 수정됐는지 원천 read-back 후 동일 전략·기간·비용으로 재실행; 오류가 남으면 재검증 중단 | `retired/data_error_revalidation/` | 오류 원인 제거 증명, 결과 변경 원인 분해, PIT/가격/비용 게이트 통과 전에는 재활성화 금지 | 전략별 6기간, ST-05의 추가 0~수십 건 | 수정값을 미래 시점에 소급; avail date·revision hash로 차단 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-09 | 성과 부진으로 폐기된 전략 재검증 | ST-07·ST-03 | 동일 snapshot, 동일 benchmark, 비용·유동성 계약 | 성과·MDD·회전율·거래수·하위기간·시장국면을 재계산하고 기준선과 비교 | `retired/performance_revalidation/` | 단일 평균수익률이 아니라 사전 기준(검증기간 평균, 하위 25%, MDD, 전진)을 모두 보고; 자동 부활 금지 | 전략별 6기간 + benchmark, 수시간 | 기간 선택·benchmark 변경으로 유리하게 만들기; 사전 기준 고정 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-10 | 과최적화 때문에 폐기된 전략 재검증 | ST-07·ST-03 | 원 파라미터, 탐색 이력, 고정 기간 분할 | 원 파라미터 재실행 후 학습/검증/최종 시험 또는 walk-forward로 분리; deflated Sharpe/유효 테스트 수/파라미터 안정성 계산 | `retired/overfit_revalidation/` | 최종 시험 미사용, 다중검정 보정 후 기준 통과, 인접 파라미터·기간에서 성능 급락 없음 | 전략별 6기간 + 안정성 grid, 수시간~수일 | 시험기간 재튜닝·선택 편향; lock 파일과 blind final test | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-11 | 최적 전략 탐색 공간 정의 | ST-05·ST-08~10 | 27 baseline + 사전 등록 후보(매수·매도·앙상블) | 탐색 공간을 신호·보유·매도·포지션·유동성·레짐·조합으로 분리하고 후보 수·가설·금지 조합을 사전 등록 | `search_space_spec.md`, `candidate_registry.json` | 사후 발견 후보 0; 매수와 매도 정책 효과가 분리; 신규 후보는 동일 계약 미통과 시 결과 공개·승격 금지 | 실행 0건, 3~8시간 | 데이터 보고 후보를 사후 가설로 포장; 후보/실험 hash로 고정 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-12 | 공정한 최적 전략 탐색·선정 | ST-11·ST-03~06 | 학습/검증/최종시험 또는 walk-forward, benchmark | 학습에서만 파라미터·가중치 선택, 검증에서 고정 평가, 최종시험은 잠금; deflated Sharpe, 안정성, 기간 일관성, MDD·tail risk를 종합 | `search/results.parquet`, `selection_report.md`, `final_test_receipt.md` | final test 비접근, 다중검정 보정 통과, 검증 기간·국면 일관성, 기준선 대비 위험 악화 없음, 최소 거래수·전진 기준 충족 | 후보 수에 따라 수십~수백 건, 수시간~수일 | winner’s curse·선택 순서 운·데이터 snooping; nested/WF, seed·tie-break 고정, 무작위 재실험 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-13 | 현실성·생존편향·look-ahead 최종 감사 | ST-05·ST-12 | PIT 재무, adjusted price, `security_master_history`, 비용/체결 모델 | 상장폐지 포함 날짜별 유니버스, 공시시각 보수 처리, ADV 참여율·부분체결·호가/슬리피지·T+2·세금·benchmark를 감사하고 stress test | `realism_audit.md`, `stress_matrix.csv` | 미래값 canary 불변, 상폐 포함, 유동성·비용 스트레스에서 승격 기준 유지; 미충족 전략은 연구용 | 기존 162 + 후보 stress, 4~16시간 | current universe·즉시현금·전액체결로 과대평가; fail-closed 실행 거부 | Codex 실행 / Claude 검증 / 새 세션 확정 |
| ST-14 | 독립 검증·승인 및 운영 연결 차단 | ST-06·ST-08~13 | 모든 manifest·결과·readback·보고서 | 독립 Codex가 재현·수치·해시를 검증 → Claude가 전략·정책·문서 검증 → 새 세션이 최종 확정. 승인 전 registry select·signal/virtual 연결 금지 | `approval/independent_codex.md`, `approval/claude.md`, `approval/new_session_decision.md` | 세 승인 문서와 비교 row 수가 모두 존재; 미해결 blocker 0; 운영 연결은 별도 승인·read-back 이후에만 가능 | 검증 1~3일 | 같은 작성자가 검증; 권한·artifact 분리, 운영 API 상태 확인 전 연결 금지 | Codex 실행 / Claude 검증 / 새 세션 확정 |

## 5. 폐기 사유별 판정 규칙

| 폐기 사유 | 재검증 질문 | 재검증 기준 | 결과 처리 |
|---|---|---|---|
| 데이터 오류 | 오류가 실제 원천·PIT·가격 보정에서 해결됐는가? | 오류 셀/행 read-back, 수정 전후 차이의 원인 설명, 동일 snapshot·동일 실행 계약, 미래값·drift 0 | 해결 증명 전 연구용 유지; 해결 후에도 성과·위험 게이트 별도 통과 필요 |
| 성과 부진 | 비용·benchmark·하위 기간·국면을 포함해 정말 부진한가? | 사전 고정 기준선 대비 검증기간 평균, 모든/대부분 기간 손실 꼬리, MDD, 거래수, 전진검증 | 일부 개선만으로 부활하지 않음; 가설 후보로만 남김 |
| 과최적화 | 수익이 특정 기간·파라미터·타이브레이크 운인가? | 학습/검증/최종 분리, walk-forward, deflated Sharpe/다중검정, 인접 파라미터 안정성, seed/tie-break 분포 | 안정성 없는 고수익은 채택 불가; 최종시험 재튜닝 금지 |

## 6. 최적 전략 탐색 프로토콜

탐색 대상은 (a) 27개 baseline, (b) registry 밖 후보 중 사전 등록된 `aqr_multifactor`, `dual_momentum`, `magic_formula`, `piotroski_value`, `peg`, `patent_catalyst`, `segment_revenue_divergence`, `peak_easy` 등, (c) 매수 규칙과 독립적으로 비교하는 매도 정책, (d) 추세·가치·모멘텀·레짐·변동성·앙상블이다. 후보를 늘리는 것 자체를 성과로 보지 않는다.

모든 후보는 다음 순서를 지킨다.

1. 신호일과 체결일을 분리하고, PIT 재무·공시 가용일·수정가격·기업행위를 사용한다.
2. 학습 4기간/검증 2기간 또는 expanding walk-forward를 사전에 고정한다. 최종 시험 기간은 잠그고 결과를 본 뒤 파라미터를 바꾸지 않는다.
3. 후보 수와 탐색 횟수를 기록해 multiple testing을 보정한다. Sharpe는 표본·비정규성·테스트 수를 반영한 deflated Sharpe로 보정하고, 단순 CAGR 1위는 탈락시킨다.
4. 인접 파라미터, 기간별 결과, 시장 국면별 결과, 타이브레이크/seed 분포를 보고 파라미터 안정성과 경로 의존성을 평가한다.
5. 거래비용·세금·수수료·시총별 슬리피지, ADV 참여율, 부분/미체결, 유동성 부족, T+2 현금과 long-only 제약을 포함한다.
6. 날짜별 상장·거래 가능 유니버스와 상폐 종목을 포함해 survivorship bias를 차단한다. 미래 종가·미래 재무·미래 수급 주입 전후 결과가 달라지면 즉시 실패다.
7. KOSPI 등 사전 고정 benchmark와 동일 기간·비용·현금 정책으로 비교한다. 전략의 초과수익, MDD, 변동성, turnover, tail loss, 거래수와 함께 판단한다.
8. 매수 정책과 매도 정책을 섞어 개선처럼 보이게 하지 않는다. 동일 진입 원장에 exit만 교체하는 실험과 전략 전체 교체 실험을 분리한다.

최종 후보의 최소 승격 기준은 검증기간 성과가 기준선보다 높고, 하위 기간·MDD·tail risk가 악화되지 않으며, deflated Sharpe·안정성·최소 거래수·전진 종이체결 기준을 모두 통과하는 것이다. 모든 숫자 데이터 의존성이 해결되지 않은 후보는 “최적”이 아니라 “조건부 연구 후보”로만 표시한다.

## 7. 숫자 데이터 정확성 의존성과 처리

| 의존성 | 전략 결과 영향 | 처리 |
|---|---|---|
| 재무 KPI 고정분모 85칸 미해소 | 신호 분모·정렬·가치/성장 점수가 바뀌어 선택 편향과 재무 look-ahead 위험이 생김 | 해당 KPI를 쓰는 전략은 입력 coverage와 PIT status를 결과에 기록하고, 미해소 칸을 최신값/0으로 보간하지 않음. 전체 입력 기준 충족 전 운영 승격 차단 |
| D&A 분리·정의·CFS/OFS | 현금흐름·이익의 질·CapEx/감가상각 전략의 점수와 밸류에이션이 달라짐 | CFS/OFS·연간/분기·단위·자산군 정의를 분리한 snapshot 필드로 고정. 미확정 D&A 의존 전략은 별도 차단 또는 민감도 범위로만 보고 |
| ETF 7C 보류 | ETF/구성·섹터 breadth·시장 노출 전략의 유니버스와 benchmark가 불완전할 수 있음 | KRX canonical과 secondary를 구분하고, 7C 미해결이면 해당 전략군을 보류. secondary 실패가 canonical을 덮거나 무효화하지 않음 |
| 재무 재작성·FnGuide/DART 불일치 | 과거 신호에 현재 재작성값이 소급되면 성과가 과대평가됨 | `data_asof_ts`, `updated_at`, revision fingerprint와 CFS/OFS 기준을 함께 검증; mismatch는 source candidate이지 자동 정본이 아님 |
| 가격·기업행위·거래정지 | 가짜 급락/상승, 잘못된 stop과 거래 가능성 판정 | factor-confirmed 기업행위만 point-in-time 적용, 미확정 단절은 fail-closed, `price_band(day)`와 다음 candle 기준을 사용 |

숫자 데이터의 정본과 미해결 항목은 `docs/FINANCIAL_STATEMENTS.md`와 `docs/OPEN_ITEMS.md`를 따른다. 본 계획의 백테스트 재실행은 숫자 정정 작업을 대신하지 않으며, 정정이 승인되지 않은 값은 정정 전·후 버전으로 분리해 결과에 표시한다.

## 8. 승인 게이트와 운영 연결 금지 조건

### 8.1 독립 검증 순서

1. Codex 실행 세션: snapshot/코드 지문, 162건과 폐기 재검증, 계산·read-back·artifact completeness를 검증한다.
2. Claude 검증 세션: 데이터 정본, PIT·비용·현실성·통계 기준, 폐기 사유별 판정과 문서 일관성을 검증한다.
3. 새 세션: 앞선 두 검증의 원문 artifact를 독립적으로 읽고 최종 확정 또는 반려한다.

각 단계는 비교 row 수, 불일치 수, blocker, 사용한 manifest hash를 남겨야 한다. 같은 세션이 자기 결과만 재검토한 것은 독립 검증으로 인정하지 않는다.

### 8.2 운영 연결 금지 조건

다음 중 하나라도 있으면 `selected_run_registry` 선택 변경, 운영 신호 연결, 가상매매 계정 연결, 주문·자동매매 연결을 금지한다.

- snapshot/code fingerprint drift 또는 dirty tree
- 162건 중 누락·실패·부분 결과·미검증 artifact 존재
- PIT·adjusted price·상폐 유니버스·비용/체결·유동성 계약 미충족
- MDD 미산출, 거래수 부족, 과최적화/다중검정 보정 미완료
- KPI 85칸·D&A·ETF 7C 등 입력 의존성의 영향 범위 미분리
- Codex 독립 검증, Claude 검증, 새 세션 확정 중 하나라도 없음
- 사용자 별도 승인과 운영 read-back 없음

## 9. Open Item 등록 형식

`docs/OPEN_ITEMS.md`에 다음 항목으로 등록한다. 상태는 `planned` 또는 `blocked_data_readiness`로 시작하며, 백테스트 실행을 완료로 표시하지 않는다.

| ID | 제목 | 상태 | 상세 | 근거/산출물 |
|---|---|---|---|---|
| PLAN-STRAT | 전략센터 27×6 전수 재검증·폐기 전략 재검증·최적 전략 탐색 | `blocked_data_readiness` | 새 snapshot/행 해시·코드 지문 고정 후 162건 새 run-set을 별도 실행하고, 폐기 사유별 재검증(ST-08~10), 탐색·다중검정·WF·현실성·독립 승인(ST-11~14)을 통과하기 전 운영 연결 금지 | 본 문서; `FINANCIAL_STATEMENTS.md` §9-2-7·§7; `STRATEGY_DISCOVERY_PLAN.md`; `REVIEW_STRATEGY_REGISTRY_REPRO_20261020.md` |

완료 정의는 “결과 파일이 생김”이 아니라 (1) snapshot/read-back 통과, (2) 162/162 및 폐기 대상의 사유별 판정 완료, (3) 통계·현실성·전진검증 게이트 통과 여부 명시, (4) 세 단계 독립 승인, (5) 운영 연결 금지 조건 해소와 별도 승인·read-back까지 모두 충족하는 것이다.

## 10. 이번 문서 작업의 경계

- 이 초안 작성에서는 `information_schema`와 PostgreSQL의 읽기 전용 조회만 수행했다.
- 새 run-set 생성, `selected_run_registry` 변경, 기존 결과 수정/삭제, 백테스트 실행, 데이터 수집·정정, 서비스 재시작, 신호·가상매매·주문 연결은 수행하지 않았다.
- 원래 공식 162개 결과는 이력으로 보존하며, 현재 데이터로 재실행되는 결과와 같은 숫자로 합치지 않는다.

DONE: docs/STRATEGY_RERUN_PLAN_DRAFT_20261115.md
