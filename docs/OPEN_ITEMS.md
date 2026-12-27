# 미완료 항목 통합 목록 (모든 AI 공통 — 2026-10-06 작성, Claude)

## 비재무 수집·화면·서버 점검 라운드 (2026-12-01~03, Claude)

- **완료**
  - 신용잔고(키움 ka10013): 종목페이지 감사 stale 44/234 → 1~3. 원인 3가지 — ①API가 활동일만 반환해 잔고 0 종목의 마지막 행이 과거로 남음, ②수집 회전이 dt 기준이라 잔고 0 종목이 일일 예산을 점유, ③우선주가 수집에서 제외. 수정: b2a36f9(0잔고 행 유지), 995abbd(API `collected_at` 노출·감사가 수집시각 기준 판단), c799cb1(회전=수집시각, 관심·보유·조회 우선주 수집). 감사 도구 버그 3건(None 날짜 max 크래시·YYYYMMDD 미파싱) d68b8d7·9d7e0ea·c7214dd.
  - 키움실시간스냅샷·대량체결: 87796fb. 토큰/웹소켓 로그인 재시도, 빈/비JSON 응답 재시도. `market_quiet`로 0틱을 정상 처리하자는 Codex 제안은 장애 은폐라 거부했고, 0틱이면 실패 메시지에 수신 메시지 유형(msgs)을 남김. 12-02 09시 이후 175회 성공/2회 일시 실패.
  - 서버 메모리: 가동 33h에 footprint 3.4GB(익명 메모리 2.6GB)까지 증가. 2822284로 키 기반 캐시 5곳(global_macro, market_indicators, BQ, 액션시그널 등)에 `BoundedTTLMap` 상한. 15:02 재시작 후 5h간 830~1,090MB로 안정(하루 더 관찰 필요). 30분 샘플러가 `research_outputs/server_footprint.log`에 기록. 단독 원인은 미확정.
  - 재부팅 후 콜드스타트 약 13분 무응답은 PostgreSQL 캐시 워밍 때문(정상화 확인).
- **OPEN — 사용자 조치 필요**
  - ETF 구성 데이터 11-27 정지: KRX 로그인 `CD010 password change required`. 비밀번호 변경은 사용자 몫이며 변경 전엔 수집 재개 불가.
  - 체리형부 텔레그램 채널 재가입 또는 ID 갱신(현재 closed_ok로 기록 중).
  - Gemini 08:00 예약(주제3×계정2)이 12-01~03 연속 메모리 게이트로 보류(id 98~115). 게이트가 스왑 사용량(3.0~3.7GB>3GB) 기준인데 실제 메모리 여유율은 80% 이상. 게이트를 실제 메모리 압박 기준으로 바꿀지 사용자 결정 대기(재부팅하면 스왑이 비어 자연 해소).
- **OPEN — 원천 한계(우리 버그 아님)**
  - 신용잔고 031440·417310: 키움 ka10013이 정상 응답(return_code 0)에 빈 목록을 반환 → 키움에 신용거래 데이터 없음. 6/19 이후 갱신 불가. 감사에서 S2로 남음(실패 39종목 계열).
- **OPEN — 다른 세션이 작업 중이라 건드리지 않음**
  - hs_trade_lab(위 두 섹션 포함): 파일 13개 이상이 미커밋 수정 중. 솔더볼 HS코드 미확인, provisional 7건 exact 전환(이미지 대조 수작업), Brain_And_Body 2023-03 이전 백필, 종목상세 수출 신호 품목별 breakdown UI.
  - 재무·CapEx·DART·희석·가격 관련 항목 전부(재무KPI일일, 데이터계약점검, 하단 A~F 섹션).
  - 스탁이지 로직 일치: 로그인 불가로 보류. 스탁이지동기화 잡은 44회+ 연속 실패로 계속 잡힘 — 잡 비활성화 여부는 사용자 결정.

## Corporate-action factor evidence guard (2026-11-18)

- Read-only validator added at `scripts/review/validate_corporate_action_factor_evidence_20261118.py`; it fails closed for missing, stale, mismatched, unavailable, or compound-ambiguous evidence and does not write prices, factors, classifications, or return usability.

## 스탁이지 3개 전략 내부 로직 100% 일치 (일별 비교·자동 보정·누적)
> **2026-12-26 재검토(Claude):** 미러 일치율 신 모멘텀 17/17·피크 2/2·밸류 10/10, 구 모멘텀(portfolio 1) 19/23(현금 6,535원 — 종목당 1,000만원 정책으로 더 살 수 없음).
> **2026-12-26 추가(Claude):** 사이트 접속 하루 3회(15:30·16:30·17:30)로 통합. 신 모멘텀 매수는 연동 ETF 비중 상위 4위+양봉+종목 20일선 위로 42/44 재현(헛짚음 15). **미완료: ETF 선정 기준·자리 부족 시 순서(이후 기간 전체 규칙 4/33)**, 대표 섹터 ETF 85개 가격 확보 후 재시험, 12-28 첫 거래일 3회 방문 실동작 확인, 스탁이지 AI 질문. 상세 docs/STOCKEASY_RECONCILIATION_20261027.md §7.

- **상태: OPEN / 담당: Codex lanes.** `scripts/research/stockeasy_logic_match_daily.py`는 Peak·Momentum Easy·Value Easy의 순수 PIT replica와 사이트 holdings/이벤트 비교를 제공하고 `research_outputs/stockeasy_logic_match/{daily,mismatches}.jsonl`에 append-only로 기록한다. 사이트 요청 실패·`site=null`·부분 `site_only`는 `site_unavailable`로 기록하고 match 분모에서 제외한다.
- 2026-11-18 clean-HEAD backfill: **15개 site-data 날짜 중 7개 measured, 8개 site_unavailable**. measured 7일(2026-10-29, 11-02, 11-04, 11-09, 11-10, 11-13, 11-16)에서 현재 replica 기준 Peak/Momentum Easy/Value Easy 모두 exact-match 0/7, Jaccard 0/7; unavailable 날짜는 숫자 match로 세지 않았다. Value는 required PIT value inputs 부재로 `value_pit_inputs_missing; selected=0 (fail_closed)`를 rule로 남긴다.
- 100% 미달 measured 날짜마다 `research_outputs/plan_auto_<date>/task/`, `rev/`, `queue_NAME/`에 `ROUNDS=3` job triple을 쓴다. job은 누적 comparable dates 전부 재생하고 과거 날짜 match 하락을 거부하도록 지시한다. `stockeasy_logic_match_daily`/`stockeasy_logic_mismatch` PostgreSQL migration은 dry-run 기본이며 `--apply --approval-ref`와 별도 승인 없이는 실행하지 않는다.
- `~60%`는 2026-05-08 `stockeasy_logic_tracker.md:348-376`의 **Peak Easy 후보 70 vs 사이트 보유 20, 교집합 12, Recall 60.0%**였다. 이는 signal-level holdings recall이고 현재의 일별 exact/Jaccard와 다른 정의다. 이후 2026-10-06 S29 기준선은 운영계좌 overlap(peak 0%, momentum 0%, value 30%)이었고, 2026-10-18에는 mirror 계좌가 100%로 해소됐다(`docs/Stock_Strategy.md:929-934`). 따라서 60%→0%는 동일 지표의 하락이 아니라 후보/운영계좌/미러/일별 exact의 분모와 경계가 바뀐 것이다.
- 수용 기준: (1) real CLI backfill, (2) daily metrics JSONL, (3) mismatch별 explaining rule, (4) temp inbox job-triple test, (5) migration dry-run only, (6) 18:30 월~금 launchd proposal 미로드, (7) `value_mirror`의 active+sold_at 10행은 별도 lifecycle repair dry-run으로만 유지한다.

## 2026-11-17 현금흐름 writer 경계 fail-closed (code/tests/docs only)

- `migrate_datasource.py`, `check_financial_integrity.py`, `scripts/convert_cf_cumulative_to_quarterly.py`, `scripts/ops/legacy_dart_recollect.py`의 기본 실행을 read-only/dry-run으로 바꿨다. 쓰기는 `--apply`와 비어 있지 않은 `--approval-ref`가 모두 필요하며, 현금흐름 행은 `data_write_gate.gate_cashflow_row()`를 통과해야 한다. `check_financial_integrity`는 writable connection·로컬 repair·DART·백업 전에 CF preflight를 수행하고, `legacy_dart_recollect`는 stock-year 단위로 CF를 선검증해 거부 시 `financial_data`도 쓰지 않는다.
- 경로별 기본 모드·쓰기 지점·CFS/OFS 분리·게이트 상태와 운영 적용 절차는 `docs/CASHFLOW_WRITE_PATHS_20261114.md`에 기록했다. 정기 scheduler의 `legacy_dart_recollect --resume --with-ofs` 호출에는 `--apply`가 없으므로 재시작 후에는 read-only로 동작한다. 정기 쓰기 재개는 별도 승인된 `--apply --approval-ref`를 실행 명령에 명시하고 서비스 재시작 승인을 받은 뒤에만 한다.
- 검증 명령: `venv/bin/python -m pytest -q tests/test_cashflow_writer_path_guard_20261117.py tests/test_financial_write_paths.py tests/test_legacy_dart_recollect_quarterly_cf_20261117.py tests/test_legacy_dart_recollect_mapping.py tests/test_legacy_dart_recollect_ofs_paths.py` (2026-11-17 결과 44 passed). 실제 DART 요청·PostgreSQL 쓰기·백업·apply·재시작·커밋은 하지 않았다.
- **OPEN / 별도 승인 대기:** 운영 `--apply`는 `migrate_datasource.py` 일회성 마킹, `convert_cf_cumulative_to_quarterly.py` 범위 변환(백업+read-back), `legacy_dart_recollect.py` 정기 쓰기 재개, `check_financial_integrity.py` 수동 보완을 각각 별도 승인·감사·독립 read-back으로 실행해야 한다. 이번 슬라이스는 그 승인을 대신하지 않는다.

## 2026-11-16 WK-AUDIT F4/F6/F7 정합성 정정

- 승인 **#134**의 `cash_flow_data.depreciation` 제외 수량은 **16칸이 아니라 19칸**이다. 재계산 근거는 `research_outputs/sessionAuto_da10_20261115.md` §4: pool 19칸(최종 PASS 16칸 + raw gate 탈락 3칸), #134 적용 파일의 해당 테이블 0칸이다.
- 승인 **#126** (`isbs_033790_065510_v1`)은 candidate hash/필수 필드 불일치로 0칸 적용되었고, **#127** (`isbs_033790_065510_v3`)로 대체되었다. 정식 supersession 표기는 `docs/APPROVAL_SUPERSESSIONS_20261116.md` 및 `scripts/review/dryrun_approval_supersessions_20261116.py`에 고정한다.
- `scripts/review/apply_cell_fixes.py`의 각 실행은 `apply_cell_fixes_<UUID>` run_id를 생성한다. 이번 정정은 코드·테스트·문서만 변경했으며 DB 쓰기·재시작은 하지 않았다.

## 2026-11-15 PLAN-STRAT — 전략센터 27×6 전수 재검증·폐기 전략 재검증·최적 전략 탐색

- **요청:** 사용자 2026-11-15 — 전략센터 매수/매도 전략 백테스트를 수정된 재무 숫자로 모두 재실행, 폐기 전략도 현재 데이터로 재검증, 현재 데이터 기준 최고의 매수/매도 전략 탐색. 정책 6번 A(새 스냅샷 고정, 162건 새 run-set, 기존 결과 이력 전용, 승인 전 운영 연결 금지).
- **계획:** Codex 초안 `docs/STRATEGY_RERUN_PLAN_DRAFT_20261115.md` → Claude 검토 의견 5건 → 별도 Codex 세션 비판 검토·합의 `docs/STRATEGY_RERUN_PLAN_CONSENSUS_20261115.md`(ST-01~ST-14의 목적·선행·절차·산출물·검증 명령·소요·위험·담당은 이 문서가 정본).
- **상태:** `blocked_data_readiness`로 시작. 완료는 ST-01~14 적용 cohort 완료 + snapshot/read-back + 예산·다중검정·현실성 게이트 + 3단계 독립 승인(Codex 실행 → Claude 검증 → 새 세션 확정) + 운영 연결 차단 receipt 를 모두 충족할 때만. D&A/EBITDA/CapEx 의존 cohort 와 ETF 7C 영향 cohort 는 데이터 확정 전 재실행 완료로 세지 않음.
- **합의안 확인 사항 정리(Claude, 11-15):** 고정분모 실제 미해소는 85 = CapEx 84 + 손익·재무상태 1(`research_outputs/kpi_claude_check_20261115_postapply260_baseline_dryrun.json`)로 84/85 표기는 충돌이 아님. 정책 2A·4 는 데이터 적용·read-back 전에는 snapshot 에 반영하지 않음.

| ID | 항목 | 우선 | 상태 |
|---|---|---|---|
| ST-01 | 전략센터 기준선·162 구성 확정(registry 27 + `backtest_run_set_members.period_label` 조인) | P0 | 진행(11-15 시작) |
| ST-02 | 숫자 readiness·전략 영향 판정(D&A/EBITDA/CapEx·ETF cohort 분리) | P0 | 사실 수집 진행(11-15 시작) |
| ST-03 | 새 데이터 snapshot 고정(행 해시·root hash·manifest) | P1 | 대기(ST-02) |
| ST-04 | 엔진·실행·운영 차단 계약 고정(API POST·replay `--run`·registry write 감사) | P1 | 대기(ST-03; 정적 감사는 선행 가능) |
| ST-05 | 공식 162건 기준선 재실행(pilot 1건 → cohort 허용분) | P1 | 대기 |
| ST-06 | 결과 입력·PIT·가격 read-back | P1 | 대기 |
| ST-07 | 폐기·퇴역 전략 inventory(사유별 retest_class) | P0 | 진행(11-15 시작) |
| ST-08 | 데이터 오류 폐기 전략 재검증 | P1 | 대기 |
| ST-09 | 성과 부진 폐기 전략 재검증 | P1 | 대기 |
| ST-10 | 과최적화 폐기 전략 재검증(blind final·N_eff) | P1 | 대기 |
| ST-11 | 탐색 공간·계산 예산 사전등록(상한·N_eff 식) | P2 | 대기 |
| ST-12 | 공정한 탐색·선정(train/validation/final 잠금, deflated Sharpe) | P2 | 대기 |
| ST-13 | 현실성·생존편향·ETF 영향 감사 | P2 | 대기 |
| ST-14 | 독립 승인·운영 연결 차단 receipt | P0 최종 | 대기 |

## 2026-11-14 CapEx 미해소 85칸 전수 검토 기록 (다른 AI 재검토 대상)

| 최종 분류 | 칸 수 | 의미 |
|---|---:|---|
| C 원인 불명 | 30 | DB·정책 재계산·FnGuide 차이를 원문만으로 확정하지 못함 |
| B 원문 부족 | 47 | 동일 CFS/OFS 및 기간 정합성에 필요한 원문이 부족하거나 DART 013으로 원문을 받을 수 없음 |
| D 정책 결정 | 0 | 사용자 결정이 필요한 구체적 정책 질문이 있는 칸만 해당; RB:D 수집 실패는 D가 아님 |
| 원문 없음(DART 013) | 5 | RB2/RB3 수집 결과 DART 013으로 필요한 DART 원문/보고서가 없음 |
| RB2 후보 반려(vrb2) | 2 | 독립검증에서 선택 행·재계산값 불일치로 반려; 선택 행 기준 재조사 필요 |
| 해결됨(승인 #128) | 1 | 065650 OFS 2023 CapEx 정정 |
| **합계** | **85** | P4 고정분모: `EXCLUDED_REGISTERED`·`NOT_IN_BASELINE` 제외 |

전체 칸별 기록은 [CAPEX_REVIEW_20261114.md](CAPEX_REVIEW_20261114.md)이며, 생성기는 `scripts/review/sessionAuto_capex_review_doc_20261114.py`다. P4·RC0~2·RB·RB2·RB3·J5 및 이전 세션 산출물의 키별 grep 이력, DB/정책/FnGuide 값, 막힌 이유, 다음 증거와 입력 SHA-256을 문서에 보존했다. RB:D는 수집 실패 부산물이므로 최종 D로 해석하지 않고 B로 병합한다. 본 기록은 read-only이며 DB 쓰기·서비스 재시작·적용을 수행하지 않았다.

### 다른 AI 재검토 절차

1. 먼저 `docs/FINANCIAL_STATEMENTS.md`의 CapEx 정의와 CFS/OFS·분기/누계 정책을 읽고, 문서의 85행 분모와 승인 완료 여부를 대조한다.
2. 각 행의 보고서유형을 고정한 채 DART 원문에서 `rcept_no`, XBRL 계정, PP&E 취득 행, 통화·단위를 확인한다. Q2/Q3 누계는 같은 보고서유형의 직전 누계와, Q4는 연간−Q3 누계로 재계산한다.
3. FnGuide는 CFS와 OFS를 분리해 보조 대조하고, 정정공시·재작성 원문이 있으면 시간순으로 재검토한다. 일치하지 않으면 파서/계정/기간/단위 문제를 먼저 의심한다.
4. 근거가 완전한 경우에만 별도 dry-run 후보와 승인 요청을 만들고, RB2 두 건은 VRB2 독립검증을 먼저 통과시킨다. 승인 후 적용 시 백업·audit row·독립 read-back을 남긴다. 최종 분류 우선순위는 적용 완료 > J5 > vrb2 > RB3 > RB2 > RC0~2 > RB > P4이며, RB:D는 B 원문 부족으로 해석한다. 칸별 검토 이력은 모든 단계의 분류를 시간순으로 기록한다.

### 하지 말 것

- 부분집합 합으로 전체 CapEx를 맞추거나, 검증 불가 칸을 임의로 등록하지 말 것.
- CFS와 OFS를 혼용하거나, FnGuide 단독으로 최종값을 결정하지 말 것.
- 원문·rcept·XBRL 근거 없이 A 후보를 확정/적용하거나, 기존 DB 값을 자동 덮어쓰지 말 것.

### 새 AI가 바로 쓸 명령

```bash
python3 scripts/review/sessionAuto_capex_review_doc_20261114.py
python3 - <<'PY'
import json
p=json.load(open('research_outputs/sessionAuto_p4_classification_20261113.json'))
print(sum(r['classification'] not in ('EXCLUDED_REGISTERED','NOT_IN_BASELINE') for r in p['rows']))
PY
```

## 2026-11-13 자동화 라운드 최신 상태

- **최신 KPI** (research_outputs/kpi_claude_check_20261113_postapply14_baseline_dryrun.json, 범위 일반·고정분모): 독립 합계 **89,265칸**, 예외 **379칸**, 검증 불가 **57칸**, 실제 미해소 **90칸**(CapEx **85** + 손익·재무상태 **5**; 현금흐름 **0**), D&A 분리 **6,684칸**. ※ 승인 **#125**의 307870 2칸 정정 반영 전 baseline dry-run 수치다.
- **승인·적용:** 승인 **#124** CapEx **14칸**, 승인 **#125** 307870 **2칸** 정정. 최신 KPI에는 #125가 아직 반영되지 않았다.
- **P4 정밀 재분류:** 기존 D 4칸(J5, 2026-11-14) 재조사 결과 **A 1 / B 0 / C 3 / D 0**으로 정정했다. 후보·계정 전체 목록·환산 계산은 `research_outputs/sessionAuto_j5_reinvestigation_20261114.json`에 보존하며 DB 쓰기는 0건이다.
- **F-40:** 033790·065510은 원문 부재로 보류하고 J1을 진행한다.
- **Q1:** 072770 후보 **0칸**(필요 원문). 078930 OFS 2024 Q1~Q3은 CFS 값이 OFS에 혼입된 것으로 추정되나 OFS Q1/H1/Q3 원문이 없어 후보 **0칸**이다.
- **Q2:** D&A **6,684칸** 분석·설계 진행 중. 사람 결정 질문은 docs/HUMAN_DECISIONS_20261113.md에 정리했다.
- **승인 근거 read-only 대조:** #120은 `research_outputs/sessionAuto_f39_summary_20261112.md`와 `data_fix_log` `agent_consensus_20261112_f39_isbs_collection_error_v1` 3행, #121은 `data_fix_log` `agent_consensus_20261112_retire_stale_exceptions_v1` 2행, #122는 `data_fix_log` `agent_consensus_20261112_capex_q2_h1_minus_q1_23_v1` 23행, #123은 `data_fix_log` `agent_consensus_20261112_capex_095570_cum_column_v1` 2행으로 각각 문서 칸 수와 일치한다. 승인 번호 자체를 저장한 DB 행은 확인되지 않았다.
- **FnGuide 현금흐름 게이트:** **완료** — 게이트 ON 시 단위 오류·보호표식 덮어쓰기를 `skipped`로 차단하고, INSERT/UPDATE 직전에 적용했다. 게이트 OFF 동작은 유지한다. 근거: `collectors/fnguide_financial_collector.py:1078-1130`, `data_write_gate.py:265-322`, `tests/test_financial_write_paths.py`.
- **현금흐름 정기 실행 경로 보호(2026-11-14):** **완료** — `collect_dart_cashflow_batch.py`, `q4_d6_writer.py`, `scripts/backfill_dart_q2_financials.py`의 쓰기 직전에 게이트를 연결했다. 수동 승인형 B 경로 N개는 정당한 정정을 막지 않도록 게이트를 비강제한다. 분류·근거: `docs/CASHFLOW_WRITE_PATHS_20261114.md`; FnGuide 일회성 applier는 보호표식 검사 없음·`fnguide_naver` 쓰기·revert 이력으로 read-only stub화했다.

※ 11-10 CapEx 표의 078930·950220·095570은 이미 해결됨(승인 **#116·#117·#119·#123**)으로 갱신했다.

## 2026-11-12 자동화 라운드 최신 상태

아래 11-09·11-10·10-30 표의 미해소 수치는 당시 기록이며, 최신값은 이 섹션의 86칸입니다.

- **최신 KPI** (`research_outputs/kpi_claude_check_20261112_postp3_baseline_dryrun.json`, 범위 `일반·고정분모`): 독립 확정 **89,275칸**, 예외 **393칸**, 검증 불가 **57칸**, 실제 미해소 **86칸**(CapEx **85** + 손익·재무상태 **1**; 현금흐름 **0**). D&A 분리 지표는 **41.9344%**다.
- **승인·적용**: 승인 번호 자체는 PostgreSQL 승인 테이블에서 확인되지 않았지만, 대응 산출물·`data_fix_log`의 적용 행은 #120 F-39 **3칸**, #121 stale 예외 **2건**, #122 2026 Q2 CFS `capex_q` **23칸**, #123 095570 2026 Q1 CapEx **2칸**으로 문서 칸 수와 일치한다. 관련 최신 자동화 라운드 기록 커밋은 `915f3ef`이며, 퇴역 도구의 PostgreSQL 행 버그 수정은 커밋 `343013d`다.
- **A-174**: 렌탈자산 **37칸**은 판단불가로 유지했으며 후보는 **0칸**이다.
- **P3 분류**: 입력 **285칸**(예외·검증 불가 포함)을 **A 정정후보 61 / B 원문부족 113 / C 원인불명 25 / D 정책결정 86**으로 분류했다. A 정정후보 61칸 중 독립검증 통과는 **33칸**(미등록 **23칸** 적용, 등록 **10칸** 후속), 실패는 **28칸**이며 **N2 재조준 중**이다.
- **P2**: 078930의 2024 Q1~Q3 이상값 후보는 **0칸**으로 보류한다.

### 남은 미결 — 자동 라운드 담당 및 다음 행동

| 항목 | 담당 | 다음 행동 |
|---|---|---|
| CapEx 실제 미해소 85칸 | 자동 라운드 | 각 칸의 DART 원문·연결/별도·기간을 재대조하고, 근거가 충분한 경우에만 새 dry-run 후보를 작성한다. |
| 손익·재무상태 실제 미해소 1칸 | 자동 라운드 | 원문과 독립 출처를 재확인해 정정 후보 여부를 판정한다. |
| P3 실패 28칸 | 자동 라운드 | N2 재조준 결과를 반영해 원인·원문 부족·정책결정으로 재판정하고 후보를 만들지 못한 사유를 남긴다. |
| P3 후속 10칸 | 자동 라운드 | 등록된 10칸의 후속 독립검증을 완료한 뒤 적용 여부를 별도 승인 절차로 넘긴다. |
| A-174 렌탈자산 37칸 | 자동 라운드 | 후보 0칸 상태를 유지하고 새 독립 근거가 생길 때만 재검토한다. |
| P2 078930 2024 Q1~Q3 | 자동 라운드 | 이상값 후보 0칸 보류를 유지하고 새 원문·계정 근거가 있을 때만 재스캔한다. |

※ 아래는 이력

## 2026-11-09 세션B 최신 상태

| 항목 | 상태·근거 | 담당 / 다음 행동 |
|---|---|---|
| D&A·CapEx 적용 완료 | **적용 완료** — approvals #91~#98 기준 D&A 43칸(`cash_flow_data.depreciation`), D&A 607칸(`financial_data.depreciation_amortization`), CapEx 분기 NULL 454칸, 연간·4분기 5칸, 규칙 ON 3칸, `capex_q` 덮어쓰기 37칸, 013720 재정정 1칸을 적용했다. #95 결산월 1건(0030R0)은 적용 대기다. | 세션B / 추가 적용은 별도 승인 |
| KPI 최신 현황 | 공식 dry-run 기준 독립 합계 확정 89,253, 미해소 155( CapEx 153·손익/재무상태 2), 예외 418, 검증 불가 15. D&A 분리 지표 미해소는 6,756에서 6,106으로 감소했다. | 세션B·세션A / 미해소 원문 판정 |
| CapEx 열린 항목 | ① 보정 5칸 FnGuide 정의 차이 증명 ② 규칙 ON 음수 차분 후보 7칸의 정정공시 확인 ③ 세션1 본문 추출 6칸(A-128·C-108) ④ 원문 없는 35칸 중 무자료 파일 23개 ⑤ 기타 77칸 중 규칙 ON 값 없음 27·절반 미만 25 ⑥ 900250·008700 2025 Q4 순이익 2칸 원인 미규명 | 세션A/B/C/세션1 / 각 산출물 기준 재검증 |
| 기타 열린 항목 | 공식 고정분모 밖 외부 2곳 일치·DB 다름 226행(revenue/operating_profit CFS), 미분류 원인 조사 3,638행, factor 잔여 164칸, D&A 음수 14칸 및 스냅샷 값 없음, 로컬 DB/API 접속 불가 환경 문제가 남아 있다. | 각 담당 세션 / DB·API 환경 복구 후 재검증 |
| `capex_q` NULL 전용 스케줄러 작성기 | **운영 전환 불승인·`--dry-run` 유지** — `collect_capex_q_dart_nulls.py`는 세션D 2026-11-09 리뷰에서 write protection·`data_fix_log`·백업·readback·롤백·승인 확인·일일 상한이 없어 운영 전환하지 않는다. `capex_q` 채움은 합의 배치와 `apply_cell_fixes`로만 진행한다. | 세션B/D | 보호·감사·상한 보강 후 별도 리뷰 |
| 2026-11-09 공시 본문·순환 감사 | **보류** — `extract_capex_cf_table_v2/v3_20261109.py`는 표 단위 구조화까지 통과했으나 scope(연결/별도) 독립 입증 부족으로 039010·065650·448900·089600 관련 6~7칸을 보류한다. 039010 2024/2023은 합계+CIP 조합이 각각 3,740,578,754원·1,603,956,117원으로 FnGuide를 재현하지만 정책값은 합계 계정으로 분리한다. 기업행위 본문 파서는 107건 중 유형 61·주식수 쌍 14·비율 14·일관성 통과 7이며, 9xxxxx 거래소 공시 46건은 비율 추출 불가다. F-7/F-8 순환 감사는 공식 441칸 중 DART 일치 405·불일치 13·원문 없음 19·계산 불가 4로 기록한다. | 세션B/세션1/세션F | 목차·감사보고서로 scope 보강 후 재판정; factor 164칸 확대 판정 보류 |
| 환경 및 최종 KPI(2026-11-09) | **환경 제한** — 세션B·C·D는 로컬 DB/API 접속이 차단되고 세션F만 DB 읽기가 가능하다. `kpi_claude_check_20261109_postfx2` 기준 독립 분모 89,793·확정 89,268·예외 418·검증 불가 48·미해소 107·해소율 99.8808%이며 정식 측정은 11-10 아침에 재확인한다. | 세션F/각 세션 | DB/API 환경 복구 또는 세션F 읽기 결과로 재검증 |

## CapEx 미해소 칸 재검증 대기 (2026-11-10)

> **해결 주석:** 아래 표의 **078930·950220·095570은 이미 해결됨**(승인 **#116·#117·#119·#123**)으로 갱신한다. 기존 행과 근거는 이력으로 보존한다.

공식 고정분모 최신 dry-run `research_outputs/kpi_claude_check_20261110_postf33_baseline_dryrun.json`에서 미해소 97칸(KOSDAQ 76·KOSPI 21)을 확인했다. 해결하지 못한 칸은 검증 불가로 등록하지 않고 다음 재검증 대상으로 유지한다.

| 분류 | 현재 확인·대상 | 재검증 방법 / 하지 말 것 |
|---|---|---|
| 본문 추출 필요·원문 부족 | F-26 원문 부족 15칸: `033790 2026Q2 CFS`, `016790 2025Q3/Q4 OFS`, `089600 2025Q0/Q4 OFS·2026Q1/Q2 OFS`, `062970 2026Q2 CFS`, `011420 2026Q2 CFS`, `061250 2026Q2 CFS`, `065650 2023Q0 CFS`, `448900 2023Q0 CFS/OFS`, `104040 2025Q3 CFS`, `039010 2024Q0 CFS`; F-29 정책값 산출 불가 11칸 목록은 `sessionF_f29_capex_expected_krw_recalc_20261110.json`의 rows에 보존. | `session1_capex_doc_extractor_accuracy_20261110.json` 훈련 일치율 57.8%, `session1_capex_doc_extractor_holdout_20261110.json` 홀드아웃 28.26%의 원인(연결/별도 scope, 행 선택, 추출 실패)을 해소한 뒤 새 홀드아웃 95% 이상 또는 XBRL 원문 확보 시 `extract_capex_cf_table_v3_20261109.py`로 재실행. 부분집합 합 맞추기와 검증 불가 등록으로 넘기지 말 것. |
| 원인 불명 불일치 | 약 30칸: 065650 하이퍼코퍼레이션, 020400 대동금속, 9xxxxx 외화 종목 등. C-124 부분집합 과적합, C-125 단일 계정 과적합·재무활동 혼입, F-34 줄 단위 판단 불가, F-35 DB NULL 기준 누계 비교 오류는 폐기. 020400 2026Q1은 FnGuide가 공구와기구 67.0M을 제외하고 상반기 누계는 일치. | `sessionC_c124_capex_account_combos_20261110.json`, `sessionC_c125_capex_33_causes_20261110.json`, `sessionF_f35_quarter_rollforward_capex_20261110.json`의 원문·기간·scope를 새로 대조. 부분집합 합으로 설명을 만들거나 검증 불가 등록으로 넘기지 말 것. |
| 078930 GS 7칸 | 합산 계정만 있고 PP&E 단독 줄이 없는 케이스. 사용자 11-10 결정에 따라 검증 불가로 숨기지 않고 증거 정정 1-117 대기. | `session1_078930_*_20261110.json` 및 `session1_account_not_disclosed_078930_20261110.json`의 원문·rcept·계정 목록을 다시 확인하고, 단독 줄 또는 XBRL 확보 때만 재판정. 부분집합 합으로 결론을 만들지 말 것. |
| 095570 AJ네트웍스 | 2026Q1 CFS/OFS에서 파렛트렌탈자산 취득 가산 의심. | `sessionA_a167_rental_asset_capex_impact_20261110.json`을 기준으로 원문 계정·정책 영향 재검증; 규칙 변경은 D·Claude 합의 전 적용하지 말 것. |
| 950220 네오이뮨텍 | 외화 환산 기준(CF 기말환율 대 평균환율) 불일치 의심, F-31 보고. | F-31의 환율 원천·기간·통화를 재현한 뒤 세션F 기준으로 비교; 환율 기준을 임의 변경하거나 검증 불가 등록으로 넘기지 말 것. |
| 072770 멤레이비티 | 연간 정정공시 확인 보류. | 정정공시 원문과 기존 사업보고서의 rcept·계정·기간을 함께 재수집해 재계산; 정정 전후 중 하나를 임의 채택하지 말 것. |

> **2026-11-09 규칙 기록:** FnGuide가 분기 차분 음수를 절댓값으로 표시하는 패턴은 증거 7칸으로 별도 기록한다. 승인된 산출물은 덮어쓰지 않으며, 적용기 실행 전 candidate hash의 전체값과 접두어를 모두 확인한다.

## 2026-10-30 세션1 상태 정리(최신)

| D&A KPI 분리 (2026-11-06) | **OPEN — 사용자 결정으로 독립 KPI와 분리**. FnGuide 직접값 정책으로 측정 순환을 피하고 D&A를 별도 보고한다. 최신 근거 run `field_verif_20261106_after_dedup`, 산출물 `research_outputs/within_tol_residual_handoff_20261106.json`, `research_outputs/sessionC_kpi_tolerance_and_da_reconcile_20261106.json`. 세션C 최신 분해: 오래된 스냅샷 6,682칸(FnGuide 재수집 대상, 125종목/일 기준 약 27~54일), YTD 구성 분기 누락 114칸, 보호 데이터소스 382칸, 기타 4칸, 허용오차 내 미확정 73칸. C-28의 2,607/3,604/976 분해는 기준이 달라 1:1 대응 불가하므로 이력으로만 보존한다. C-26 328칸 적용(approvals #51), DART fallback 종결(0.91%). 해소 경로는 `fnguide_priority_20261107.json` 우선순위 야간 수집이다. 대안: 외부 출처 추가(비용·정의 불일치 위험), DART 주석/XBRL 감가상각 명세 파싱(개발·계정 매칭 위험). 완료·예외 등록으로 숨기지 않음. | 세션C/세션B | FnGuide 야간 수집 후 `D&A(분리·Open Item)` KPI와 최신 분해를 갱신 |
| D&A 보호표식 원천 추적 (2026-11-07) | **OPEN — 완료 아님**. 보호표식 452칸을 `data_fix_log`와 현재 원장으로 대조한 결과, 적용기록과 현재값이 일치하는 칸 145, 이후 명시적 승인으로 덮어쓴 칸 2, 표식은 있으나 적용기록이 없는 칸 305. 추가로 묶음 로그·백업 테이블을 읽었지만 305칸과 연결되는 키별 매핑은 0칸이라, 305칸 전부 미확인으로 유지한다. 이후 덮어쓴 2칸은 `user_approved_20261029_da_q4_fx_revert`에 따른 승인된 복원으로 부당 정정 후보 0. 자동 복원하지 않으며, FnGuide 최신성·필드 매핑 차이도 별도 확인이 필요하다. | 세션A | `research_outputs/sessionA_da_protected452_trace_v3_20261107.json` |
| D&A Open Item 현황 (2026-11-08) | **OPEN — 완료 아님**. 공식 run `field_verif_20261108_063719`의 분리 KPI 잔여 6,756칸을 읽기 전용 재분류했다: 스냅샷 오래됨 1,537, FnGuide 값 없음 0, DB NULL 4,954, 보호 표식 70, 기타 195. 보호 표식은 현재 잔여 키와의 교집합만 센 값이며 A-53의 과거 145·2·305 전체를 재등록한 수치가 아니다. FnGuide 값과 DART 원문 감가상각 상세가 모두 없는 칸은 0칸으로 확인했다(원문 파일·계정명/ID 직접 검사). 일일 FnGuide 후보 처리량은 `da_fnguide_quarterly_candidates_daily_20261108_063821.json` 기준 1,826종목/회, 단순 환산 시 오래된 1,537칸은 약 0.84일이나, 실제 소스·기간 재검증 및 재시도에 따라 달라진다. | 세션A | `research_outputs/sessionA_da_open_item_status_20261108.json` |
| CapEx 원문 자체 불일치 (2026-11-08) | **OPEN — 검증 불가 분리 대기**. 누계 감소·부호 혼재가 있고 같은 기간 정정공시가 확인되지 않은 36칸은 `UNVERIFIABLE_SOURCE_INCONSISTENT` 후보로 분리한다. 정정공시가 새로 발생하거나 원문이 재수집되면 해당 기간을 다시 계산한다. | 세션A | `research_outputs/sessionA_unverifiable_source_inconsistent_20261108.json` |

아래 표가 2026-10-29~30 작업의 현재 판정이다. 본문에 남은 과거 수치는 당시
시점의 기록으로 보존하며, 상태 판단은 이 표와 각 산출물·run을 우선한다.

### 완료

| 항목 | 결과 | 근거 |
|---|---|---|
| R1 140행 보존성 점검·복원 | **완료** — 표시 소실 134칸, 값 변경 0칸, 이전값 복귀 6칸을 R1 값으로 복원. 백업·scale guard·readback 완료 | `r1_restore_20261030_7904a61fdc`, `user_approved_20261029_r1_rounded`, `data_fix_log` |
| 무효 replay 정리 | **삭제 실행됨** — 백업 테이블 5개와 `data_fix_log`에서 run ID `purge_rp_20261021_20261021`, 삭제 건수 **12,745행**을 확인했다. | `backtest_*_backup_purge_rp_20261021`, `run_verification_artifacts_backup_purge_rp_20261021`, `data_fix_log.id=1458`, `scripts/fix/purge_invalid_replay_runs_20261021.py` |
| Q2 종목 마스터 없음 125개사 분포 | **완료·read-only** — KOSPI 42, KOSDAQ 77, KONEX 5, 코드·시장 없음 1. 최신 KRX raw 기준 현재 신규 등록 누락으로 확정된 종목 없음 | 세션1 2026-10-30 교차대조, `krx_security_reference`·`stock_price_daily`·KRX raw |
| FnGuide 쓰기 차단 | **완료·운영 반영** — 게이트 도입 커밋은 `cd30137`(Connect opt-in FnGuide write gate)이며, `data_write_gate.py:16` 기본값은 OFF(`"0"`)다. `scripts/serve_foreground.sh:25`, `scripts/review/daily_numeric_recollect.sh:10`, `launchd/com.stock-dashboard.numeric-recollect-fnguide.plist:7-8`의 3경로에서 설정한다. 현금흐름 INSERT/UPDATE에도 게이트를 연결해 우회 항목을 해소했다. | `cd30137`, `a83c9d4`, `collectors/fnguide_financial_collector.py:1078-1130` |
| 보호 커밋 일괄 반영 | **완료** — `80f8c26`은 CapEx 중복 대상과 detail readback failure를 차단·검증하는 보호를 보증한다. 일반적인 전체 보호 테스트·운영 PID 상태를 이 커밋의 보증으로 해석하지 않는다. | `80f8c26` 제목·diff |
| 가격 거래정지 표식 판정 | **완료·dry-run** — 공식 O/H/L·거래량 0, 양의 종가인 KRX 표식을 설명된 예외로 분류. 최신 지표는 0 실패 / 100.000000% (분모 8,237,356), DB INSERT 없음. 지정 가격 테스트는 **11 passed**이며 25를 만드는 테스트 조합은 확인되지 않았다. | `scripts/review/record_price_quality_metric_daily_20261026.py`, `tests/test_price_quality_metric_contracts.py`, `tests/test_price_quality_metric_warning_20261027.py`, run `price_quality_daily_20261030` |

### 미완료·인수인계

| 항목 | 상태 | 담당 | 다음 행동 |
|---|---|---|---|
| OFS 780그룹·외화 25개사(A) | **미완료·승인 대기** | 세션A/B | 그룹별 원문·FnGuide 대조 후 dry-run, 별도 승인 전 적용 금지 |
| 재무 미해결 33칸(C·A) | **미확정** | 세션C/세션A | 칸별 원문·외부값 재대조, 정정 후보와 설명된 예외 분리 |
| 현금흐름 미해결(C) | **미확정** | 세션C | 계정 매핑·재작성·외화 여부 판정 후 후보 산출 |
| CapEx 분기·정의 불일치 486칸(B) | **보류** | 세션B | 분기/연간 정의와 FnGuide 기준 확정 후 dry-run |
| canonical 재동기화(B) | **대기** | 세션B | `scripts/review/audit_canonical_ledger_drift_20261029.py`는 `--db` 또는 두 JSON fixture를 받아 분류·해시·카운트를 출력하는 deterministic read-only CLI다. apply/write-back 모드는 없다. |
| EPS 시점 주식 수·`fin_metrics` | **미완료·원문 대기** | 세션B | 공시 시점 주식 수 원천 확보 후 재계산 범위 확정 |
| `--with-ofs` 00:30 활성화(A) | **결정 대기·기본 OFF 유지** | 세션A | CFS 성공 시 OFS 미요청·CF legacy-only 경로 검증 후 활성화 승인 요청 |
| 기존 OFS Q4 연간값 오류(A) | **미완료** | 세션A | Q4 파생값과 연간 저장값을 분리 감사하고 정정 후보 작성 |
| D&A 04:00 적용 전환(C) | **연결 대기** | 세션C | 공통 판정·FnGuide 게이트·보호 경로를 04:00 작업에 연결하고 readback |
| 2023·2024 Q4 D&A 이상치 23칸 | **현재 DB 기준 보류·자동 변경 금지** — 과거 v5 551칸 집계와 판정 범위가 다르며, 현재 신호 소비 영향은 0건. 근거 확보 시 재판정 | 세션C | `research_outputs/da_q4_legacy_anomalies_20261030.json`, `tenbagger_engine.py:899-904`, `signal_engine.py:5177-5182` |
| 감자 계수 보류 36건 | **종료 — factor_confirmed 15건의 관측비율 차이를 확인했으나 공시비율 기반 계수를 유지하기로 결정** | 세션1-가격/세션B | 세션B 보류건과 별개이며 추가 수정 없음. 낮은 우선순위로 기록만 유지 |
| CB·BW·합병 이벤트 미기록 | **미완료** | 세션1-가격 | DART/KRX 이벤트 원장 보강안 작성 후 별도 승인 |
| 전략 재현성 162건 | **blocked_data_drift** | 전략 세션 | 공식 선택 run과 현재 코드·데이터 지문을 맞춘 뒤 재현성 재검증 |
| Q2 종목 마스터 없음 125개사 | **분포 조사 완료·등록 보완 불필요 판정** | 세션1-가격 | KOSPI/KOSDAQ 119건은 역사 이력으로 기록, KONEX 5·코드 없음 1건은 범위별 인수인계 |


## 2026-10-30 세션1 추가

| 항목 | 상태 | 담당 | 근거 |
|---|---|---|---|
| D-1 예외 등록 초과 131칸 | **값 변화 없음·되돌리지 않음** — 기존 승인 유형에 따른 초과 등록이며 등록기 결함은 `a4b119e`에서 수정됨. `run explained_exception_8c3642b2f052` 기록을 유지한다. | 세션1-가격 | `run explained_exception_8c3642b2f052`, 커밋 `a4b119e` |

## 2026-10-29 세션1 점검 등록

| 항목 | 상태 | 담당 | 근거 |
|---|---|---|---|
| 신규 상장 자동 추가 점검 | **조사 완료·보완 미착수** — 최근 90일 KRX 기준 신규 코드 24개를 확인했으나, `stock_universe`·`security_master_history`·`price_history`의 등록 시점과 영문/스팩 코드 처리 기준이 서로 다름 | 세션1-가격 | `collectors/krx_security_reference_collector.py:96-182`, `collectors/krx_isu_base_info.py:129-237`, `scheduler.py:4743-4787` |
| 분기 실적 자동 입력 점검 | **미결·세션A 인계** — 최근 자동 입력·정정 표식과 CFS/OFS·Q4 정의를 세션A가 점검 | 세션A | `scheduler.py:4518-4670`, `docs/FINANCIAL_STATEMENTS.md` |
| 매일 수집 오염 점검 | **고위험·전수 계약 점검 필요** — KRX 일별·KIS 투자자·네이버 지수 경로 중 일부가 공통 게이트·정정표식 보호를 일관되게 사용하지 않음 | 세션1-가격 | `scheduler.py:1649-1825`, `scheduler.py:1927-2025`, `collect_krx_investors.py:68-101`, `collect_kis_ohlcv.py:241-269` |
| PER·TTM 지표 점검 | **미결·세션B 인계** — 데이터 소스·TTM 창·외화 및 결산월 예외의 자동 입력 여부 재검토 필요 | 세션B | `scheduler.py:2383-2429`, `scheduler.py:4518-4670`, `docs/FINANCIAL_STATEMENTS.md` |
| OFS 연간·Q4 수집기 `--with-ofs` 기본 OFF | **활성화 결정 대기** — 기본 OFF 유지, 활성화 전 중복 연간키·Q4 정의·canonical 동기화 검토 필요 | 세션B | `scheduler.py:5910-5965`, `docs/FINANCIAL_STATEMENTS.md` |
| D&A 04:00 일일 경로 연결 | **코드 연결 완료·운영 실행 별도 게이트** — launchd `04:00` → `daily_numeric_recollect.sh fnguide` → `daily_da_candidates_wrapper_20261030.sh`에서 공통 D&A 판정 후 FnGuide 보호·미확인 보고통화를 fail-closed로 거친다. read-only CLI 경계 테스트: `venv/bin/python -m pytest tests/test_da_0400_path_connection_20261118.py tests/test_daily_da_candidates_wrapper_20261030.py` | 세션B | `launchd/com.stock-dashboard.numeric-recollect-fnguide.plist`, `scripts/review/daily_numeric_recollect.sh`, `scripts/review/da_0400_gate_20261118.py` |
| 2023·2024 Q4 D&A 옛 이상치 23칸 | **현재 DB 기준 보류·자동 확정 금지** — 과거 v5 551칸 집계와 현재 판정 범위가 다르고, 최근 신호 소비 영향 0건. 근거 확보 시 재판정 | 세션B | `research_outputs/da_q4_legacy_anomalies_20261030.json`, D&A 감사 산출물 |
| 감자 계수 보류 36건 | **종료** — factor_confirmed 15건의 관측비율 차이를 확인했으나 공시비율 기반 수정주가 표준을 유지하기로 결정. 세션B 보류건과 별개이며 낮은 우선순위로 기록만 유지 | 세션1-가격·세션B | `research_outputs/capital_reduction_relisting_factor_candidates_20261030.json`, `research_outputs/capital_reduction_factor_mismatch_candidates_20261030.json` |
| CB·BW·합병 이벤트 미기록 | **미결** — 기업행위 이벤트 원장과 가격·주식수 반영 연결 필요 | 세션1-가격·세션B | `scheduler.py:4789-4843`, `scripts/build_corporate_action_adjustment_engine.py` |
| EPS 시점 주식 수 전환 | **미결** — EPS/BPS/ROE 계산에 공시 시점 주식 수를 적용하는 기준과 재계산 범위 필요 | 세션B | `financial_data`, `canonical_financial_data`, `docs/FINANCIAL_STATEMENTS.md` |
| 기존 OFS Q4 행 연간값 저장 오류 | **미결·정정 전 조사 필요** — 기존 OFS Q4 행의 연간값 저장·Q4 파생 정의를 분리해 재검증 | 세션B | `scheduler.py:5910-5965`, `docs/FINANCIAL_STATEMENTS.md`, OFS/Q4 감사 산출물 |


> **2026-10-27 스탁이지 독립 재현 진행:** 신 모멘텀(5)·피크(2)·구 모멘텀(1)을 분리한 예측/원본/예외 원장과 평일 20:30 Codex 후속 점검을 추가했다. 기존 hit_rate를 precision/F1로 쓰던 오류 수정 코드는 준비됐으나 장기 프로세스 반영은 미확인. 매수 원장 신규 조회 연결 거부, ETF 307510 가격 부재, 독립 진입 규칙/ETF 배정/순위 미확정이 남아 있다. **100% 재현·실매매 준비 완료 아님.** [실행·검증·인수인계](STOCKEASY_RECONCILIATION_20261027.md).

> **2026-10-25 사용자 결정:** C15 계약잔액 **B 정책 확정**(별도 출처 `contract_balance`, 수주잔고 지표 자동 포함 금지). C14 비외화 이상치 25셀 **UNVERIFIED 해제 승인** → `VERIFIED_DART_SOURCE`(외화 7행은 보류 유지). 근거: `docs/FINANCIAL_STATEMENTS.md` §7 2026-10-25 항목.

> **2026-10-22 데이터 계층 점검:** `stock_universe.sector_large`에는 소속부 값(중견기업부·우량기업부·벤처기업부·기술성장기업부 등)과 빈 값이 섞여 있어 산업 섹터 정본으로 단독 신뢰할 수 없다. 섹터 보정은 `stock_sector_membership_v2`의 다중 분류·출처·근거를 사용해야 하며, 기존 `companies` 업종/한자 오염은 한자 포함 행과 실제 오분류만 별도 dry-run 후 승인받는다.

> **2026-10-22 제품 매출 구성 파서 품질:** `company_product_mix`에 제품명이 아닌 `소계`, `계`, `제품`, `내수`, `직접판매` 같은 합계·지역·판매방식 행이 제품으로 저장된 사례가 확인됐다. 제품 매출 근거와 동종기업 비교 화면이 오염될 수 있으므로 파서의 행 분류 규칙을 보강하고 기존 행을 read-only 감사한 뒤 별도 승인으로 정정한다.

> **2026-10-22 전수 감사 기록:** 사용자 지시에 따른 최신 read-only 감사·회귀검증·인수인계는 [OPEN_ITEMS_AUDIT_20261022.md](OPEN_ITEMS_AUDIT_20261022.md)에 기록했다. 다음 AI는 해당 문서의 최신 감사 결과와 재검증 명령을 먼저 사용한다.

> **2026-10-22 A6/C15 지시 1·3 실행 완료(read-only):** A6 7,255행의 CFS/OFS 값 비교는 `CFS_EQUALS_OFS=4,596`, `CFS_DIFFERS_OFS=2,035`, `NO_OFS_ROW=624`이며 산출물은 `research_outputs/a6_cfs_ofs_db_value_audit_20261022.json`이다. 동일값 20종목 DART CFS 표본은 전부 `013`이지만 전체 확정은 하지 않는다. “CFS 원문 없음”은 “로컬 CFS 파일 없음”으로 정정한다. C15 금액 변경 55건은 `research_outputs/backlog_c15_local_v3_v4_compare_20261022.json`에 분기·v3/v4 금액·변경률·원문 근거를 포함해 기록했으며 원인은 단위 32건·외화 23건이다. 두 감사 모두 DB·원장을 변경하지 않았다.

> **2026-10-23 최신 기준 정정:** 최신 기준은 `HEAD=3f58c31`이다. C15 최신 산출물 `research_outputs/backlog_c15_local_v3_v4_compare_20261023.json`에서 정상 수주잔고 회귀는 0건, 계약잔액 정책 보류 22건, 현재 v4의 계약잔액 채택 103건이다. 계약잔액 관련 건은 기존 NULL 유지 정책과 충돌하므로 자동 적용하지 않는다. A6 최신 산출물 `research_outputs/a6_cfs_ofs_db_value_audit_20261023.json`은 2016~2025 Q0 각 2종목, 총 20종목을 DART 표본으로 사용했고 각 행에 classification과 동일 기간 CFS/OFS 비교값을 기록했다. 모든 작업은 read-only다.

> **2026-10-21 최신 정정:** P12 PostgreSQL 플래그 재분류는
> `p12_postgres_correction_20261021_211300`으로 적용 완료했다. 결과는
> `AMBIGUOUS 0`, `CONFIRMED 1`, `STRUCTURAL 19`, 원장·현금흐름 원장 변경 0,
> `approval=owner_direct_run_20261021`이다. 아래의 10-20 이전 P12 미적용 문구는
> 이 최신 기록보다 우선하지 않는다.
>
> **전략 재현성 최신 상태:** 공식 선택 162개 구성요소는 아직 통과로 승격하지
> 않는다. composite 6기간 시험은 현재 DB의 source snapshot이 원본과 달라
> `blocked_data_drift`로 차단됐다. `replay_results_latest.json`의 단순 함수
> 성공을 재현성 성공으로 해석하지 않는다.
>
> **C15 최신 상태:** v4 confidence=0 30건은 외화 17·계약잔액 2·표준 파서 공백
> 11로 분류됐고 자동 적용 후보는 0건이다. 외화는 통화·환율 기준일 정책이
> 확정되기 전까지 원문/NULL 보류를 유지한다.

> **2026-10-22 후속 감사 정정:** 구버전 confidence=0 2,774건 중 로컬 DART 사업보고서
> ZIP 1,945건·미보유 829건을 확인했다. 로컬 보유분 v3/v4 비교는
> `old_pass_current_fail=0`, 신규 통과 152건, 2% 초과 금액 변경 55건이다.
> C15 NULL 복원 예정 15건은 [승인 대기 산출물](research_outputs/backlog_c15_null_restore_candidates_20261022.json)로
> 등록했으며 자동 적용하지 않는다. C14 `049470/2022`는 문서·DB 일치로
> `DOC_NOTE_MATCH_NEW`로 정정되어 비외화 25/25가 확인됐다. CFS 원문 부재 감사는
> 연간 CFS 36,746행 중 CFS 원문 없음 7,255행(`OFS만 있음 6,741`, `양쪽 없음 514`)이다.

> **2026-10-21 후속 재검증 정정:** C14 감가상각 적용 경로는 완료됐지만 10배 이상 변경 48건 중 외화 7건은 `FX_REVIEW_REQUIRED`, 비외화 41건은 `UNVERIFIED`로 남아 있다. ROE 다음 외부 검증 배치는 FnGuide DNS 장애로 중단됐으며 DB 쓰기는 없었다. 따라서 C14·ROE를 전체 완료로 표시하지 않는다. 최신 근거는 `FINANCIAL_STATEMENTS.md` §7의 2026-10-21 기록과 `depreciation_outliers_20261021_132545.csv/json`이다.
> **TTM 최신 계획:** 운영 DB 재검증 기준 계약 실패는 1,808행(기존 1,779행에서 원장 변동으로 증가), 전체 재구축 후보는 28,433행이다. 계약 범위만의 dry-run 계획은 `valuation_ttm_contract_failures_plan_20261021.csv/json`이며, 승인·백업·readback 없는 전체 적용은 금지한다.
> **TTM 안전 필터 적용 결과:** 외화 33행, 검증되지 않은 4분기 창 1,773행, 삭제 후보 2행을 자동 적용에서 제외해 현재 eligible=0이다. 50% 이상 변동·부호 전환도 기본 보류한다. 재무 재수집 이후에는 TTM 스크립트의 `--changed-since`로 변경 종목만 재계산한다. 기준이 확정되기 전에는 2% 미만 행도 자동 적용하지 않는다.
> **TTM 4분기 보완 결과:** 확정 연간 순이익과 4분기 TTM 합계가 일치하는 경우를 별도 근거로 허용하는 dry-run을 추가했다. 최신 기준 eligible=40행(중대 변경 4행), 4분기-연간 불일치 161행, 검증 공백 1,572행, 외화 33행은 계속 보류한다. 40행도 승인 전 미적용이며, 분기 FnGuide 검증 공백(2024 Q2~2025 Q2·2026 Q2)이 해소되기 전에는 전체 TTM 완료로 선언하지 않는다.
> **2026-10-21 분기 검증 병목 조치:** 원인은 추가 수집만이 아니라 `build_field_verification_20261003.py`가 `financial_source_snapshot`의 연간(`is_annual=1`)만 읽고 분기(`is_annual=0`) 스냅샷을 버리던 구현 누락이었다. 분기 wcomp 스냅샷을 최신 1건씩 검증표에 연결하도록 수정하고 검증표를 재구축했다(`field_verif_20261021_223958`, 원장·canonical 변경 0). 재구축 결과 `확정(2소스)=163,068`, `확정(3소스)=14,563`, `원인 조사=15,190`, `미확인=26,728` 필드다. 다만 2025 Q1/Q2는 최신 wcomp 스냅샷이 각각 16개뿐이고 대부분은 구형 `comp` 스냅샷이므로, 목표 기간의 외부 커버리지는 아직 부족하다. 최신 wcomp 2025 Q2 수집을 PID 49131로 재개했고 로그는 `research_outputs/financial_rereview_20261002/fetch_fnguide_quarterly_2025q2_20261021.log`다.
> **분기 검증 후속 측정:** 분기 연결 후 TTM dry-run은 `scoped_plan_rows=41`로 늘었지만 자동 적용은 여전히 하지 않았다. `excluded_unverified_window_rows=1,571`, `excluded_q4_annual_mismatch_rows=161`, 외화 33행이며 DB 쓰기는 0이다. 따라서 “검증표 연결 완료”와 “목표 분기 FnGuide 수집 완료”를 분리한다. 수집 종료 후 `build_field_verification_20261003.py` 재실행 → 대상 분기별 확정 건수 확인 → TTM dry-run 순서로 반복한다.
> **2026-10-21 순이익·자본 기준 보정:** 분기 스냅샷 경로에도 연간과 동일한 `net_income`·`total_equity` 제외 가드를 추가했다. 스냅샷 파서의 연결 전체/지배주주 기준 혼재 가능성 때문에 이 두 필드는 로컬 wcomp 원문이 있을 때만 확정한다. 재구축 run `field_verif_20261021_224757` 후 TTM dry-run은 `scoped_plan_rows=0`, `eligible_q4_by_annual_rows=0`, DB 쓰기 0이다. 이전 41행은 승인 후보가 아니라 가드 누락으로 생긴 임시 결과였으므로 폐기한다.
> **2026-10-21 수집 순서 변경:** 2026 Q2를 최신 TTM 창 우선으로 재개했다. PID `51196`, 로그 `research_outputs/financial_rereview_20261002/fetch_fnguide_quarterly_2026q2_20261021.log`, `PYTHONUNBUFFERED=1`로 실행 중이다. 수집기는 하루 쿼터에서 멈추고 다음 실행 시 스냅샷 존재 여부를 기준으로 이어받는다. 완료 후 2025 Q2 → 2025 Q1 → 2024 Q2/Q3 순서로 같은 절차를 반복한다.
> **2026-10-21 잔여작업 트리아지:** 외부 자료 없이 진행 가능한 후속은 (1) 최신 FnGuide 분기 수집 완료 후 검증표 재구축·TTM dry-run, (2) ROE DNS 복구 시 다음 비중복 외부검증 배치, (3) C14 비외화 이상치 41건 읽기 전용 원문 대조, (4) C15 구버전 confidence=0 2,774건 재파싱 dry-run, (5) C1 가격점프 재사용 후보 읽기 전용 분류다. 원장 적용은 각각 별도 승인 전까지 금지한다. C3 ② 149건 사람 판정, 전략 162개 기준선 복원, A6 19개 파일 연결/OFS fallback 교체, C15 외화 정책, C14 분기 D&A 정의는 근거·정책·대규모 코드 변경이 필요한 별도 블로커로 유지한다.
> **2026-10-21 C1 읽기 전용 재감사:** `audit_price_jumps_and_build_canonical.py --classify-only`가 9,148건을 재분류했다. `confirmed_corporate_action=1,232`, `corporate_action_pending_confirmation=948`, `unresolved_active_common=10`, `confirmed_market_move=8`이며 DB `return_usable=8`과 결과 JSON이 일치한다. 초기 결과의 `return_usable_jumps=0`은 후처리 전 목록을 세던 집계 버그였고, 후처리 후 DB count를 사용하도록 수정했다. 가격 원장·백테스트 입력 변경은 0이다.
> **2026-10-21 FnGuide 수집기 관측 보강:** 종목당 12회 안팎의 호출로 50종목마다 출력하던 기존 로그 때문에 장시간 0줄처럼 보였다. 종목 시작·무자료·저장 완료를 즉시 flush하도록 수정했고, 2026 Q2 재개 후 `000087` 무자료, `000105` 처리 시작 로그가 확인됐다. 수집기 PID `53202`, 로그 파일은 동일하다.

> 흩어져 있던 미완료를 한곳에 모은 **색인**이다. 각 항목의 상세는 원문 위치(링크)에 있고, 처리하면 **원문과 이 표를 함께** 고친다.
> 검토·계획서(결정 자료 §2 포함): [REVIEW_PLAN_20261006.md](REVIEW_PLAN_20261006.md) — A절의 D 항목 설명은 그 문서 §2.
> 원문: [CLAUDE.md](../CLAUDE.md) §9 알려진 이슈 · [hermes.md](../hermes.md) · [Stock_Strategy.md](Stock_Strategy.md)(다른 세션이 작성·수정 중인 Lab 전략 검토서 — §5·§8) · [FINANCIAL_STATEMENTS.md](FINANCIAL_STATEMENTS.md) §9-2-7(숫자 데이터 인수인계)·§9-2-8.
> 최초 상태 확인 = 2026-10-06 13시. **최신 운영 재감사 = 2026-10-20 20:37 KST**(PostgreSQL·운영 API·수집 원장 읽기 전용). 아래 오래된 수치는 최신 정정 블록과 각 행의 최신 날짜가 우선한다.

> **2026-10-20 운영 재감사 정정(상세: FINANCIAL_STATEMENTS §7 최신 행)**
> - ~~P12는 여전히 `AMBIGUOUS 20`이며 백업 테이블·`data_fix_log`가 없다. 교정안 1 CONFIRMED + 19 STRUCTURAL은 준비됐지만 운영 반영 전이다.~~ **(✅ 2026-10-21 완료: 최상단 정정 블록 참조 — run_id `p12_postgres_correction_20261021_211300`, AMBIGUOUS 0건)**
> - ROE는 10-18에 PostgreSQL 원장·canonical 각 **294건**이 감사 적용됐다(52+242, 백업 588행). 다만 외부 검증 필요 원계획 12,558건 중 일부 배치일 뿐 전체 완료가 아니다. `FINANCIAL_STATEMENTS.md`에 빠져 있던 적용 기록을 10-20 되읽기로 보완했다.
> - ROE는 10-18에 PostgreSQL 원장·canonical 각 **294건**이 감사 적용됐다(52+242, 백업 588행). 10-20에 추가 100종목(offset 200~299)을 FnGuide로 검증해 278행을 PG dry-run issue 0의 신규 적용 후보로 만들었다(`roe_repair_candidates_20261020_114124.csv`, run `roe_repair_20261018_fa4cdb55e388`). **278행은 미적용**이며 명시적 승인 후에만 백업·readback 적용. 원계획 12,558건 전체 완료가 아니다.
> - 10-21 추가 점검에서 offset 300~399 후보 273건 중 271건만 적용 준비 가능했고, `008500/2025` stale `source_row_id`와 `009190/2023` 원장·canonical value drift 1건을 fail-closed 보류했다(`roe_repair_20261018_c4e3370ed075`, `pass=false`). 두 행은 정합성 복구 전 적용하지 않는다.
> - 10-21 ROE 검증을 offset 140~179까지 추가해 누적 고유 종목 380/2,582(14.72%)으로 늘렸다. offset 140~159·160~179의 신규 후보 114건은 모두 read-only 검증 통과했지만 아직 적용하지 않았다.
> - 10-21 offset 180~199도 추가 검증해 누적 고유 종목 400/2,582(15.49%)이 됐다. 신규 후보 55건은 read-only 검증 통과했지만 아직 적용하지 않았다.
> - 10-21 사용자 승인으로 TTM 안전 후보 41건을 백업·readback 적용 완료했다. ROE는 최신 검증 통과 후보 517쌍을 적용했으며, `001420/2024` drift 묶음과 `008500/2025` stale mapping, `009190/2023` value drift는 fail-closed 보류다. 남은 ROE는 offset 400 이후 다중소스 checkpoint 러너가 처리 중이다.
> - **2026-10-21 사용자 사후 승인 기록:** "롤백하지 않는다. TTM 41건과 ROE 1,034행의 적용을 사후 승인한다(FnGuide 일치 기준). 승인 근거를 '사용자 사후 승인 2026-10-21: FnGuide 일치·readback 통과분 유지'로 OPEN_ITEMS와 FINANCIAL_STATEMENTS §7에 기록하라. 앞으로는 적용 전에 반드시 내 승인을 받고, 승인 근거에는 내 문장을 그대로 남겨라." 해당 결정에 따라 두 묶음은 유지하며 롤백하지 않는다. 향후 적용은 사용자 문장 원문을 approval 근거로 남긴 뒤에만 수행한다.
> - 잠정가격은 **5,897행**이다. 10-19 2,735행은 공식표 존재, 현 OHLCV 정확 일치 2,568행·불일치 167행이며, 10-20 2,732행은 공식표 대기다. 10-08·12~15 영문혼합 430행은 외부 공식값과 일치한다는 감사 산출물이 있지만 운영 공식표 백필과 표시 해제가 되지 않았다. 따라서 가격 잠정행 처리는 완료가 아니다.
> - 잠정가격은 **5,897행**이다. 10-19 2,735행은 공식표 존재, 현 OHLCV 정확 일치 2,568행·불일치 167행이며, 10-20 2,732행은 공식표 대기다. 10-19 불일치는 O/H/L만 다름 114 + 종가 다름 53으로 전부 잠정 표시 행이며 KRX 공식값 교체 후보지만 승인 전 미적용. 10-08·12~15 영문혼합 430행은 외부 공식값과 일치하지만 운영 공식표 백필·표시 해제가 안 됐다. 가격 스크립트 기본은 읽기 전용으로 잠겼고 `--apply --approval-ref` 없이는 수정 불가.
> - 수주잔고는 v4 11,022행, confidence=0 잔여 2,804행(구버전 2,774 + v4 의도적 NULL 30)이다. v4 30건은 추가 파싱 실패가 아니라 외화 단위를 원으로 오독한 17건/4종목 + 원문에 값이 없고 비율이 이상한 13건/8종목을 10-02 안전 정정이 NULL 격리한 것으로 원인 확정했다. 실제 재처리 대상은 구버전 2,774건이다.
> **2026-11-17 C15 bounded planner:** `collectors/dart_backlog_collector.py --plan` now emits a deterministic, cursor-resumable manifest capped at 200 candidates. It partitions only legacy/v3-or-null confidence-zero rows, discloses `source_disclosure_key`, existing parser version, reason, snapshot hash and `db_writes=0`; `backlog_v4` confidence-zero rows are excluded by business key. `--apply-manifest` is fail-closed on stale, duplicate, source-less, over-cap, or v4-replay manifests and requires a separate approval reference. This change is planner/guard only: no DART call, backlog write, apply or restart. Next step is an independently approved mocked-entrypoint review, then a separate approval before any real batch collection.
> - P0 TTM: 계약 감사 불일치 1,779행(누락 25·2% 미만 drift 1,441·2% 이상 313). 전체 재구축 dry-run은 66,080행 중 28,351행을 변경하므로 1,779건 해결을 이유로 일괄 적용하면 안 된다. 적용기에 명시적 승인·변경행 JSON 백업·기존값 가드·`data_fix_log`·사후 readback을 추가했고 DB 쓰기는 0이다. 적용 전 28,351행을 1,779 계약 대상과 대조해 범위를 축소해야 한다.
> - `030960@2026-10-02` PIT 1건은 **오탐 해결**: 6월 결산사 FY2026 Q3의 실제 기간말 2026-03-31을 달력 2026 Q3(09-30)로 계산했다. 회계연도 기간말 +45/+90일로 수정한 동일 고정 표본 read-only 재검사는 0/400이다. 기존 `data_contract_check_log` 실패행은 과거 실행 기록이며, 다음 정규 계약 감사가 수정 로직을 쓰면 해제된다.
> - 재무무결성 I1 심화 재검사: `008060`·`007700`·`066980` 2021 CFS 연간 매출은 각각 자신의 4개 분기 합과 일치한다. 단위 오류 자동수정 후보는 3→0건, 3건 모두 실제 성장/연결범위 변화 검토 격리로 정정했다.
> - 10-20 최신 실패 잡: `재무무결성일일`, `데이터계약점검`, `FnGuideDART전종목검증`(connection lost), `DART원가재고`(connection lost), `ETF수집점검`(stale), `AI주도섹터`(statement timeout), `키움조건검색`·`종목다중분류`(외부 연결). API 데이터셋 상태는 ETF 구성 2거래일 stale, 상장회사 기본정보 source date missing이다.

## A. 결정 — 검토자 결정(사용자 위임 2026-10-07 "결정대기도 너가 결정해") · 원문 [REVIEW_PLAN_20261006.md](REVIEW_PLAN_20261006.md) §13 · Stock_Strategy §8-1
> **실행 기록·검토 요청: [REVIEW_PLAN_20261006.md §15](REVIEW_PLAN_20261006.md)** — 한 것(검증 방법), 하지 않은 것과 이유, 다음 실행 AI 순서. 검토 후 실행.
| # | 결정 | 적용 상태(2026-10-07) |
|---|---|---|
| D1 후보 표시 | 상위 N개(N = 백테스트 `max_positions`) + 전체 보기, 순위 없는 전략은 "순위 없음 — 백테스트와 다름" | ⏳ W5 이후(Lab 세션). 순위는 백테스트 엔진과 같은 함수 호출 |
| D2 퇴역 전략 | 지금: 회색 + '퇴역' 배지(숨기지 않음) / W6 재판정 뒤: 기본 숨김 + 토글 | ✅ 10-08 W6 뒤 기본 숨김 + '퇴역 포함 보기' 토글(전략 허브, `06d125d`, 배포됨) |
| D3 1순위 지표 | 지금: 평균 유지 + 최악 구간·최대 낙폭·평균÷낙폭 열 / W4·W5 뒤 평균÷낙폭 1순위 | ✅ 열 추가 · 매트릭스 수익률은 W5 중앙값(10-08). 정렬 1순위 전환(평균÷낙폭)은 등급 기준 재보정과 함께 — REVIEW_PLAN §35-2 주의 |
| D4 어댑터 없는 13개 | 퇴역 아닌 전략만 어댑터(현재 v12), 나머지 "백테스트 전용" | ⏳ **10-19 재확인 + 다른 AI 검토 반영(값 대조 재검증)**: **정확한 수치** — 공식 선택 suite 27개·구성요소(suite×6기간) 162개, 그중 재현성 통과 artifact와 연결된 것 **0개**, 전 strategy 중 6개 기간 전부 통과한 것도 **0개**. 별도로 저장된 통과 artifact는 69개 있지만 **현재 선택된 suite와 다른 run**이라 연결 안 됨(C16/C18 검증 자체는 유효, '검증 → 공식 선택 승격' 단계만 빠짐). **v12 어댑터 명칭 먼저 정리**(검토 지적 반영, 확인 완료): `routes/trend.py`에 `v12` 문자열 0건 — 라이브 어댑터 코드 없음. 혼동 원인은 **허브 화면 라벨과 레지스트리 키가 다르다는 것**(S06, 이미 알려진 문제): 레지스트리 키 `"v12"`는 화면에 **"V10 섹터대세"**로 표시되고(`routes/backtest.py:823`), 반대로 레지스트리 키 `"golden_cross"`(이미 어댑터 있음)가 화면에 **"V12 골든크로스"**로 표시된다(`:826`) — 즉 **`v12`와 `golden_cross`는 같은 전략이 아니라 서로 다른 파일·로직**(`backtest_strategies/v12.py` vs `golden_cross.py`)이고, D4가 말하는 'v12'는 거버넌스 등급이 `paper_core`(가장 승격에 가까운 등급)인 **레지스트리 키 `v12`**를 가리킨다 — `golden_cross`와 혼동해 중복 작업할 위험은 없음(확인 완료). `strategy_governance.PAPER_EXECUTION_ADAPTERS`에 `v12`를 그냥 추가만 하면 코드 없이 '지원됨'이라고 거짓 표시하게 되므로 하지 않았다. **올바른 다음 순서(검토 반영, 이 순서를 건너뛰지 말 것)**: ① 재현성 통과(69건)한 run이 실제로 공식 선택 대상(strategy·기간·코드지문·PIT 시각 전부 일치)인지 먼저 확인 ② 일치 확인 후보만 ③ 6개 기간 전부 통과한 경우에만 공식 registry로 승격(select) ④ 승격 후 화면 API에서 실제로 `passed`가 뜨는지 재확인 ⑤ 통과 못 한 전략은 경고 계속 유지. **이 순서가 끝나기 전에는 '재현성 완료'·'운영 승격'을 선언하면 안 된다.** v12 어댑터 신규 구현(`routes/trend.py`)과 위 승격 연결(`routes/backtest.py`·`strategy_governance.py`)은 둘 다 **다른 세션이 그 파일들을 미커밋으로 계속 고치는 중**이라 먼저 그 diff를 병합·검토한 뒤 진행해야 한다 — 이번 세션은 코드를 고치지 않았다 |
| D5 메뉴 통합 | 통합하지 않음, 각 화면에 '점수 근거·검증 여부' 한 줄 | ⏳ 미착수 |
| D6 파일명 | `Stock_Strategy.md` 유지 | ✅ |
| D7 병합 매도 | `any_sell` 유지, W5 후 평균÷낙폭으로 재비교 1회 | ✅ 유지 · 재비교 W5 후 |
| D8 4분기 공개일 | 사업보고서 실제 공시일(없으면 익년 3/31) 유지 | ✅ 현행 |
| D9 매트릭스 교체 | W5 뒤 일괄, 이전 값 "정정 전(10-04)" 탭 보존, 선착순 전략은 무작위 순서 분포 | ✅ 10-08 W5 분포 중앙값으로 교체, 이전 값은 '정정 전 값 보기'(REVIEW_PLAN §35·§36) |
| D10 가치 스크리너 | D1과 묶어 Graham 할인율 순 + 품질 조건 상위 N개, 임계값 변경 없음 | ⏳ D1과 같이 |
| D11 단위 의심 34행 | 백테스트 입력에서만 제외(DB 불변) 승인 + 화면 "단위 의심" 표시 | ✅ 제외(fe897d5) · ✅ 종목 페이지 경고(`/api/dashboard/revenue-mix` `unit_suspect`, 배포는 A9 뒤) |
| D12 분할·재상장 | ② 유지 + §6~§12 단절 판정 기준(제한폭 초과·주식 수·공백 규칙·품질 표시 하루 차단) 승인 | ✅ Stock_Strategy §8-1에 기준 명시 |
| A5 10/2 시세 | PG(=KIS=네이버) 유지, KRX Open API 10/2 값 의심 표시 — 통합시세 차이 아님(거래량 동일) | ⚠ **철회(REVIEW_PLAN §16-1)** → ✅ 10-07 정정: KRX가 공식 종가, PG가 틀림(KIS 잠정 일봉+연휴, FINANCIAL §5 실패 27). PG 2,197행 KRX 값으로 정정(`krx_close_fix_20261002_20261006_212718`), 감사 제외 되돌림, 매일 감시 `scripts/ops/check_price_vs_krx_daily.py`, KIS일별수집 `--days 7` |
| A6 연결 없는 회사 | 별도를 대표값(조회 시 CFS 없으면 OFS), 잘못된 '연결' 표기는 외부 확인 후 별도로 | ✅ 규칙 FINANCIAL §2-8 · ✅ 2026-11-18 조회 선행조건 완료: 19개 파일 AST 재고 `research_outputs/plan_auto_20261118/a6_ofs_reader_fallback/cfs_reader_inventory.json` — 181개 지점 중 `shared_helper` 110·`sql_prefers_cfs_with_period_fallback` 4·`intentional_cfs_only_comparison` 17(사유 개별 기록)·`not_a_period_read` 50, **`cfs_only_filter` 0·`unclassified` 0**. 공용 기간별 CFS→OFS 경로와 실진입점 테스트 25개(전체 32개) 통과. 재표기 `--apply`는 여전히 미승인(라벨·DB 변경 없음) |
| A7 접속·보안 | `?role=admin` 우회는 이미 해결, Cloudflare Access 현행 유지 | ✅ 종료(설정 변경 없음) |
| A8 텔레그램 관심도 | 재개하지 않음(중단) | ✅ `telegram_monitor.py` 코드상 비활성 확인(잡은 돌지만 즉시 종료). 메시지 수집기(`telegram_collector`)는 Stock LLM용 별개 기능이라 유지 |
| A9 화면 배포 | 다른 세션 미커밋 프런트 정리 즉시 배포 | **✅ 2026-10-17 재검증 완료**: 프론트 빌드 성공(`npm run build`), 로컬 프론트 `5173` HTTP 200, 운영 API `127.0.0.1:8000`에서 PostgreSQL 기반 `/api/backtest/strategies` 응답 확인. `V-CONTRACT` 조정가격 검증값(+42.43%/MDD -24.15%)과 `V-ACCUM`(+61.93%/MDD -38.30%, 가상매매 전용)이 전략센터 목록·상세 설명·최근 재검증 열에 반영됨. 기존 타 세션의 무관한 미커밋 파일은 보존하며 이 항목의 화면 반영 검증은 종료. |
| N1 일반 엔진 생존 편향 | 유니버스를 시점별 상장 종목(`security_master_history`)으로 — W5 전 필수(W2.5) | ✅ 10-07 N1(bac6536)·W5a/W5b 반영, 퇴역 아닌 전략 전부 PIT 유니버스(REVIEW_PLAN §33) |

## B. 진행 중(자동 — 사람 개입 불필요)
FINANCIAL §9-2-7 A 표: 사업보고서 원문 2023~25(10-06 밤 7,529건 수신·파싱 완료 12,024건, 남은 분량 매일), 2021~22 계정 원문, ETF 원주가(매일 60종목, 약 3주), FnGuide 원문 누적(371종목), KRX 파생·선물(완료) · 매일 이상값 감시 `data_anomaly_daily`.

## C. 데이터 결함·남은 작업 (판단 불필요, 순서대로)

> **2026-10-18 P0 재감사 정정(아래 C3-4의 10-17 완료 문구보다 우선)**
> - ~~`scripts/fix/p12_refresh_cf_validation_ambiguous_20261017.py` 원본은 운영 PostgreSQL이 아니라 `stock.db`를 대상으로 했고 10% 상대오차를 `CONFIRMED`로 승격했다. 현행 절대 200만원 규칙과 모두 충돌한다. 00시대 첫 운영 실측은 `AMBIGUOUS 1,737 / CLOSE_MATCH 843 / CONFIRMED 104,684 / OPEN 58 / STRUCTURAL 24`였다. 감사 중 다른 세션이 같은 분류 문구를 PostgreSQL에 반영해 최신값은 `AMBIGUOUS 20 / CLOSE_MATCH 3,560 / CONFIRMED 103,238 / STRUCTURAL 523`으로 바뀌었으나, P12 백업 테이블·`data_fix_log`는 모두 0건이다(`ai_reasoning`: 구기간 507·DB≈FnGuide 918). 따라서 **P12 완료·AMBIGUOUS 1건 주장은 무효이고, 현재 20건 상태도 무감사 적용이라 재검증 대상**이다. 기존 경로는 읽기 전용 감사기로 교체하고 `--apply`를 영구 거부한다.~~ **(✅ 2026-10-21 완료: AMBIGUOUS 20건→0건 재검토·적용 완료 — run_id `p12_postgres_correction_20261021_211300`, approval=owner_direct_run_20261021. 최상단 정정 블록 및 C3-4 완료 참조.)**
>   - 읽기 전용 교정 후보 `research_outputs/financial_rereview_20261002/p12_postgres_correction_plan_20261018.csv`: 20행 중 최신 필드 검증으로 확정 가능한 `009440` 1행은 `CONFIRMED`, 19행은 `STRUCTURAL`, 추가 `REVIEW` 0. 19행의 원인도 확정했다. `258610 2020 investing_cf`는 레거시 `dart_value=-40,028.9백만원`이 실제로는 **OFS** 값인데 CFS Seibro `-26,713백만원`과 비교한 CFS/OFS 혼합 기록이다. 최신 CFS DART 원문·원장·canonical은 모두 `-26,713,448,452원`이고 Seibro와 448,452원 차이지만 FnGuide가 없어 현행 확정 기준에는 못 미친다. 나머지 18행은 현재 CFS DART·FnGuide 비교 가능 값이 0~1개뿐인데 `adjudicate()`의 마지막 분기로 흘러 `three_way_mismatch`가 된 거짓 불일치다(2026 `cash_end` 15, 2025 신규 SPAC 3). 생성기 `scripts/review/build_p12_postgres_correction_plan_20261018.py`, DB 쓰기 0.
>   - ~~**재발 방지 코드 완료, 기존 20행 적용은 미승인**: `collectors/cf_triple_validator.py`는 … 승인 전 실행 금지~~  **(✅ 2026-10-21 완료: 20행 적용 완료 — run_id `p12_postgres_correction_20261021_211300`, approval=owner_direct_run_20261021, AMBIGUOUS 0건, 재무·현금흐름 원장 변경 0행)**
> - `009440` 2024 CFS 순이익을 `-4,984,549,580`원으로 바꾸는 제안도 무효다. 그 값은 2024 보고서의 **연결 전체** 손익이고, 정본 정의는 지배주주 귀속이다. 같은 보고서의 지배주주 귀속은 `36,385,315,618`원, 다음 2025 보고서의 전기 재작성 지배주주 귀속은 `42,173,117,864`원이다. 운영 원장·canonical은 이미 최신 재작성값 `42,173,117,864`원과 일치한다. 관련 repair 경로는 읽기 전용 감사·`--apply` 거부로 교체했다.
> - `price_provisional_rows` 3,165행 중 10-16 숫자코드 2,649행은 KRX 공식표 최신일이 10-15라 정상 대기다. 영문혼합 86종목×6일=516행은 원인 확정·재발 방지 완료, 운영 백필만 미승인이다. 공공데이터 API 원응답은 10-07·10-08·10-15 모두 영문혼합 88종목을 정상 반환했다. 그러나 스케줄러가 실제 호출하는 `collectors/public_data.py`는 `code.isdigit()`로 버렸고, 별도 루트 `public_data_collector.py`에만 영숫자 수정이 있어 운영에 닿지 않았다. 실제 경로를 `[0-9A-Z]{6}` 허용으로 수정했고 수정 후 10-15 fetch는 전체 2,867·영문혼합 88을 보존했다. 읽기 전용 전수 대조(`audit_alphanumeric_provisional_vs_krx_20261018.py`)는 10-08·12~15 430행 모두 공식 OHLCV와 정확 일치, 교체 필요 0, 10-16 86행만 공식 미공개다. 즉 가격 오염이 아니라 공식행 적재·표시 해제 누락이다. 테스트 포함 11 passed. **남음**: 명시적 DB 쓰기 승인 후 10-08·12~15 공식행 백필→`check_price_vs_krx_daily.py`로 430행 해제/readback; 10-16은 공식 공개 후 같은 절차. 중복 백엔드가 있어 정본 프로세스 결정 전 재시작 금지.
> - **백엔드 중복 경고 해제(2026-10-18 재확인)**: 현재 포트 8000 LISTEN은 PID 74393 하나이고 CWD는 `runtime/`, 명령은 `uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1`이다. 별도 PID 1571은 다른 프로젝트(`AI System/codex/ceo-briefing-platform/backend`)의 포트 8011이므로 stock dashboard 중복이 아니다. 다만 이번 `collectors/public_data.py` 수정은 실행 중 프로세스에 재시작 반영하지 않았으므로, 다음 승인된 배포 재시작 후 18:30 작업이 영문혼합 88종목을 저장하는지 확인한다.

| # | 항목 | 원문 | 현재(10-06) |
|---|---|---|---|
| C20 | ✅ **(10-17 완료)** `biz_segment` 음수 매출 파서 수정 + 재파싱 + [조정] 표기 통일. ①재파싱: 음수 735→103건. ②명확한 중단영업·연결조정 18건 `[조정]` 표기 적용(`fix_biz_segment_adj_label_20261017.py`, UPDATE 17·DELETE(중복) 1, readback 18/18). **잔여 24건 스킵(사보 원문 확인 필요)**: '부문' 단독 10건(003550·030200 등 — 조정 성격인지 불명)·PI 및 기타 3건(미래에셋증권 006800 실제 PI 손실)·기타사업 11건. `routes/stock_bundle.py:265` 음수 부문 포함 연도 제외 API 방어 유지. | 이 행 | **완료**(잔여 24건은 check_status='ok_gross'/revenue_mismatch로 화면 노출 안 됨) |
| C21 | ✅ **(10-22 설계 전환·실행 시작)** 기존 단건 PDF 요약 잡은 중지하고, `gems_topic_deep_research.py`가 반도체·AI 전력·조선/LNG·2차전지·성장주 주제별로 최근 애널리스트 원문 최대 6개를 함께 Gemini Deep Research에 제출해 누적 연구문서를 만든다. 분석 결과·원문 목록·직전 문서 ID·실패 사유는 `gems_topic_research_runs`에 저장하고 `/api/gems/research` 및 Gemini 화면의 `주제별 누적 연구` 탭에서 제공한다. 매일 06:30 주제 자동 순환 launchd를 등록했으며 첫 실행 `ai_power`는 6개 원문을 넣고 `running` 상태로 시작했다. **남은 한계:** 첫 실행 완료 후 실제 본문 품질 검토 필요, 한 주제/일 1건 운영, 로그인 만료·Gemini UI 변경 시 실패 가능, 원문 후보의 메타데이터 오염을 파일 존재·키워드·파일 수정시각으로 방어 중. 방법론은 `docs/GEMINI_TOPIC_RESEARCH_METHOD_20261022.md`. | `scripts/ops/gems_topic_deep_research.py`, `routes/gems.py`, `frontend/src/views/GemsDailyView.jsx`, `launchd/com.stock-dashboard.gems-topic-deep-research.plist` | 이전 단건 결과는 역사 자료 / 새 누적 연구 첫 실행 진행 중 |
| C22 | (11-18 audit slice) **체리형부 정독 노트 미매칭 멘션 감사 완료(읽기 전용)**. `scripts/audit_cherry_aliases.py`가 기존 unmatched export와 별도 exact universe/history evidence를 받아 `historical_alias`·`overseas_non_listed`·`extraction_noise`·`unresolved`로 결정론적으로 분류하고 evidence/reason_codes/confidence를 기록한다. 유일한 exact historical alias만 `suggested_stock_code`를 제시하며, ambiguity/weak candidate는 NULL로 fail closed. 실행: `python3 scripts/audit_cherry_aliases.py --input <unmatched.jsonl> --universe <universe.jsonl> --output research_outputs/plan_auto_20261118/cherry_alias_audit/audit.json`; report/patch: `research_outputs/plan_auto_20261118/cherry_alias_audit/`. 이 slice는 JSON 산출물만 생성하고 `cherry_reading_company` 또는 어떤 DB row도 변경·적용하지 않는다. |
| C1 | ⚠️ **(10-19 재분류, 다른 AI 검토 반영 — 완전 종료 아님)** `price_jump_audit` 현재 전체 9,145행, `return_usable=1` 14행 / `return_usable=0` 9,131행(값 대조로 재확인, 동일). classification별 `quarantined_basis` 4,311·`externally_confirmed_price_jump_review` 1,775·`confirmed_corporate_action` 1,231·`corporate_action_pending_confirmation` 948·`inactive_or_noncommon_review` 535·`raw_source_confirmed_jump_review` 172·`coverage_gap_reviewed` 111·`non_equity_symbol` 19·`corporate_action_share_count_evidence` 15·`confirmed_market_move` 14(=usable 전부)·`unresolved_active_common` 9·`corporate_action_or_delisting_nearby` 4·`coverage_gap` 1. **정확한 구분(검토 반영)**: ① **수익률 오염 방지(백테스트·성과 지표에 이 가격들이 섞이지 않게 막는 것)는 완료** — 9,131행 전부 `return_usable=0` 확인. ② **기업행위 재분류 판정(예: `corporate_action_pending_confirmation` 948행을 `confirmed_corporate_action`으로 승격해 수익률을 다시 쓸 수 있는지 판정)은 미착수** — 이건 '저우선순위'가 아니라 '완료 여부 자체를 확인 안 한 별도 작업'으로 구분해야 정확하다. | hermes 09-25 C절(당시 '미해결 146') | **①완료(격리) / ②미착수(재사용 판정)** — 둘을 하나로 뭉쳐 '종료'라고 쓰지 말 것 |
| C1-2 | ✅ **(10-17 확인: 이미 완료)** (10-09 D-5 사용자 확정: ETF·ETN·SPAC·리츠 가격은 99.999% 검증 범위 밖) ETF 원주가 반영 — 22종목 20,179행 **이미 KIS 원주가와 100% 일치** 확인(2026-10-17). `--apply` 실행 결과 `held_ratio_direction: 20179`(pc/kc=1.0 — 이미 동일값) → noop 정상. 별도 적용 불필요. | FINANCIAL §9-2-5 | 완료 |
| C2 | (11-18 deterministic audit slice) `scripts/ops/audit_ohlc_source_discrepancies_20261118.py` is the read-only artifact classifier. It consumes the existing KRX comparison export, fixes KRX/public-data as canonical and KIS as provisional, emits one stable classification per mismatch (`krx_confirmed`, `known_etf_adjustment`, `invalid_incomplete`, `unresolved`) with source IDs/reason codes, and records `db_write_statements=0`. No price, factor, or return-usability rows are rewritten; unresolved evidence stays fail closed. | FINANCIAL §5, §7; `tests/test_audit_ohlc_source_discrepancies_20261118.py` | Focused tests + py_compile pending |
| C3 | (10-06 분류 `classify_unclassified_fields_20261006.py`: 1,579칸 = DART 원문 없음 1,207(대부분 연결 회사의 별도 칸 — 원문을 한 구분만 받음, **별도 원문 추가 수집은 DART 키 필요**)·정의 차이 168·셋 다 다름 141·재작성 49·DB 오류 14(6칸 정정 `unclassified_db_error_20261006_134634`). 외부 확인 재작성값 140칸 반영 `restated_annual_20261006_134655`, 매일 자동) 필드 검증 '미분류' 원인 조사: 손익·재무상태 638·현금흐름 492·CapEx 449칸, 감가상각 1,555칸(XBRL 조정값 미수집) | FINANCIAL §8-0 | 필드 검증 `field_verif_20261006_071310` |
| C3-2 | ✅ (10-15 재확인) **OFS 본문 후보 40칸 이미 적용 완료.** dry-run 결과 전 40건 `noop: 이미 같은 값` — 별도 --apply 불필요. 스크립트 23 passed, `rejected_source_scale=1`(065150 1,000배 행 영구 거부), `held_fnguide_changed_or_missing=0`. (10-09 Claude) 별도(OFS) 원문 공백: 현행 검증 '미확인(DB 없음)' 25,071칸 중 21,363칸이 별도(대부분 2025Q3~26Q2 현금흐름·D&A·재무상태). 수집 `fetch_dart_cashflow_20261002.py --ofs-extra` 10-09 10:40 전 종목 시작. **10-10: 별도 본문 후보 40칸 계약 `EXECUTION_CONTRACT_OFS_DOC_CANDIDATES_20261010.md` — 구현·라이브 dry-run 완료, 회귀 17 passed** | FINANCIAL §7 10-09 | 완료 |
| C3-3 | ✅ (10-09) 화면 거짓 경고 정리 — 손익 FIN 옛 대조 기록 13,146행/2,105종목 **적용 완료** `fin_flags_refresh_20261009_104908`(백업 13,146·data_fix_log 13,146·readback pass·적용 후 dry-run 0행). 에이엘티 화면 '3중 검증' 확인. 재무상태표 FIN_CROSS 1,716행/732종목도 **적용 완료** `fin_flags_refresh_20261009_105614`(백업·data_fix_log 1,716, readback pass, 적용 후 dry-run 0 — 손익·재무상태 합계 14,862행) | FINANCIAL §7 10-09 · REVIEW_PLAN §52 | |
| C3-4 | (10-09) **99.999% 수정계획**(우선순위: 재무제표 > 가격 > 투자·감가상각, 가격 포함) [PLAN_99_99_NUMERIC_20261009.md](PLAN_99_99_NUMERIC_20261009.md) — P1~P8·결정 D-1~D-3, 다른 AI 검토 요청. **(10-17 P12 완료 + 검증)** `cf_validation_flags` AMBIGUOUS 1,424건 분해표 + 2패스 상태 갱신: ①1패스 STRUCTURAL 507건(FnGuide NULL 2016-2021 CF) + CONFIRMED 590건. ②2패스 CFS 우선 조회(P13 두 벌 문제)로 326건 추가 CONFIRMED. **검증 완료**: 표본 20건 0% 오차 확인. 기존 STRUCTURAL 중 오분류 5건 발견(이전 validation 스크립트 버그, flag_type UNKNOWN+FG not-null) → 3건 CONFIRMED + 2건 AMBIGUOUS로 수정. Idempotency: 재실행 → 변경 0건 확인. **최종 상태(2026-10-17 4차·DART원문확인 후)**: CONFIRMED 102,876건 + STRUCTURAL 521건 + AMBIGUOUS 1건. **STRUCTURAL 521건**: ①507 FnGuide_미수집_구기간(2016-2021) ②5 인증오류 ③5 MATCH구기간 ④2 DART단일소스 ⑤1 원장없음 ⑥1 FnGuide=0 = 521 ✓. **AMBIGUOUS 1건(009440 2024 net_income)**: DART원문(rcept_no=20250320001565) 연결=-49.8억 / DB(fnguide_q0)=421억 / FnGuide(cf_val)=212억 — 3방향 불일치. FnGuide 3회 변경(데이터오류) → AMBIGUOUS 유지. **P12 완료 사항**: idempotency 3회 0건 ✓. 백테스트 게이트 ✓. "P12 플래그 정리 완료, 원장 데이터 자체 수정 없음." **009440 원인 규명**: 완료. ~~**009440 데이터 수정**: 미실행. 적용 명령 …~~ **(✅ 2026-10-21 완료)** repair script는 read-only stub으로 교체됨(PostgreSQL 이미 `42,173,117,864` 정합, SQLite `42,173,000,000` 복원 완료). P12 최종: AMBIGUOUS 0건 (CONFIRMED +1·STRUCTURAL +19), run_id `p12_postgres_correction_20261021_211300`. 최상단 정정 블록 참조. | 이 계획서 | **P12 완료 (2026-10-21)** |
| C4 | 외화 종목 환산 보류 900120(CNY)·950210(USD)·900290(통화 '?')·950170(JPY) — 이상값 감시 '새 항목'으로 매일 잡힘 | FINANCIAL §2-6 | `convert_foreign_currency_20261003.py` HOLD |
| C5 | 매출채권 독립 대조 20.1% / `definition_fit` 포함 47.2% / 장기차입금 84.6% — FnGuide 원문·정의 확인 필요 | FINANCIAL §8-0-0 | PostgreSQL read-only 2026-10-22 감사: `financial_extra_accounts` 기준 |
| C6 | ✅ 완료(10-06): 2021~2025 재파싱, 품목 합계 = 연간 매출(2%)인 것만 — 추가·교체 3,785종목·연도 `product_mix_reparse_20261006_*` | FINANCIAL §9-2-7 B4 | |
| C19 | ✅ **부문·내수수출 매출 음수 파서 수정 + 재파싱 완료 — 2026-10-17** 에스오일 발견 계기로 파서 생성 전체 테이블 전수 감사 및 파서 수정 후 재파싱 완료. ①`biz_segment` 실부문 음수 410건→103건(307건 수정). **원인**: `cols` 배치 파서의 중복부문명 덮어쓰기. 수정: `adj_cols`+`seen_seg_names`. ②`biz_sales_domestic_export` 336건→25건(311건 수정). **원인**: 지역별매출표 `exp=t-d`에 내부거래제거 포함. 수정: 조정행 무시+`others` 직접합산. ③`biz_cost_nature` 353건·`biz_rd_expense` 2건 — 회계상 정상(재고자산변동 등), 수정 불필요. 잔여 128건(biz_segment 103+biz_sales_domestic_export 25)은 중단영업조정·증권사PI손실 등 회계상 실제 음수이거나 표구조 다른 소수 케이스. **API 방어 유지**: `routes/stock_bundle.py:265` 음수 부문 있는 연도 제외. fix_s_oil_fy2025 스크립트는 재파싱으로 대체(불필요). | parse_business_docs_20261005.py:238~255·343+, routes/stock_bundle.py:265 | **완료 — 잔여 128건 정상 음수** |
| C7 | 비12월 결산 보류 2행(001720·950210) | FINANCIAL §2-7 | |
| C8 | ✅ 6기간 완료(10-06): 일관된 우위 없음(평균 −0.3% vs 원 전략 −7.9%, 나은 기간 3/6) — SIGNAL_RULES §5 | SIGNAL_RULES §5 | |
| C9 | ✅ 설계상 폐지(공공데이터 원천 API 폐지, 2026-08-24 수집 제거) — 유일한 사용처인 퀀트지표 '월말 외국인 보유'를 없는 달은 `kiwoom_foreign_flow`로 채우게 수정(10-06). 원래 기록: `foreign_holding_daily` 2026-09-23 이후 정지(최신 지분율은 `kiwoom_foreign_flow` 10-02까지 정상) | CLAUDE.md §9 | 원문의 '06-08 정지'는 낡음 |
| C10 | 대만 외국인 수급(접속 차단), 중국 북향자금(미구현), PMI·중국 수출(미연결) | CLAUDE.md §9 | 대체 소스 필요 |
| C16 | **전략센터 검증·실행 전력화**: registry 27개 및 discoverable 42개 전략의 기간 결과와 연속운용 결과를 분리한 뒤, 실행 지문·PIT·생존편향·백테스트/전진 실행 동일성·비용 차감 검증을 승격 게이트로 묶고 `research → validated → paper → limited_live → operational`로 단계 승격한다. 상세 계획은 [STRATEGY_OPERATIONALIZATION_PLAN.md](STRATEGY_OPERATIONALIZATION_PLAN.md). **Phase 1 완료**: `/api/backtest/matrix`에 `readiness_state`·`execution_adapter`·`promotion_blockers`를 추가하고 화면에 표시. **Phase 2-1 완료**: 동일 지문 재실행 비교 함수와 `reproducibility_unverified` fail-closed 게이트를 추가했다. 기존 반복 실행은 자동 as-of 시각과 중복 재무행 정렬 문제 때문에 통과 증거로 인정하지 않는다. `run_strategy_catalog_probe.py --data-asof-ts`로 고정된 동일 as-of 시각을 전달하고, `--start-date/--end-date`로 최신 검증기간을 명시해 결정적 정렬을 적용한 뒤 전략별 2회 실행해야 한다. 최신 기간 고정 as-of 2회 검증은 discoverable 42개 전략 전부 통과했다(기존 36개 + `golden_cross`·`v12`·`v1_dart`·`value`·`turnaround`·`high_profit_compound`; 동일 run_hash·수익률·MDD·거래수·상태 확인). `piotroski_value`는 중복 재무 행 선택 tie-break를 추가했고, `v10_hs`·`v11_hs`는 fallback 실행기에 as-of 전달을 추가한 뒤 재검증했다. `high_profit_compound`는 전략 제한시간을 300초로 늘려 완료했으나 MDD를 엔진이 산출하지 않아 승격 게이트는 별도 미통과다. 자동 주문은 별도 승인 전까지 금지한다. 상세 결과는 [STRATEGY_REPRODUCIBILITY_20261017.md](STRATEGY_REPRODUCIBILITY_20261017.md)에 고정했다. 최신기간 감사에서 `v8` MDD -99.92%는 거래일 가격 공백을 0원으로 평가한 결함으로 확인되어 -24.96%로 수정했다(수익률 -6.30%는 불변). | Stock_Strategy §5·§9, STRATEGY_OPERATIONALIZATION_PLAN.md | Phase 2 재현성 완료·Phase 3 전진검증 수집 중(현재 v_gc 8 episodes/65일, v_contract_momentum 9 episodes/65일; 정책 최소 30 signals·90일 미달)·PIT/과거기간 대기 |
| C17 | **최고 전략 미확정·신규 전략 탐색**: 현재 27개 전략은 최적 전략이 아니며, registry 밖 후보(`aqr_multifactor`, `dual_momentum`, `magic_formula`, `piotroski_value`, `peg`, `patent_catalyst`, `segment_revenue_divergence`, `peak_easy` 등)와 변동성·이익의 질·촉매·breadth·매도 전용·앙상블 전략군을 별도 검토한다. 신규 후보는 [STRATEGY_DISCOVERY_PLAN.md](STRATEGY_DISCOVERY_PLAN.md)의 동일 PIT·비용·재현성·전진검증 계약을 통과하기 전 등록·승격하지 않는다. 2026-10-17 6기간 probe에서 `aqr_multifactor`(평균 10.03%, 4/6 양수)와 `piotroski_value`(17.28%, 2/6 양수)를 후속 검증 대상으로 남겼고, 나머지는 성과·위험지표·거래활동 부족으로 보류했다. `peg`는 DB 내부 키 `v_peg` 매핑을 별도 확인한다. 독립 슬리브(`sector_focus 70% + v2 30%`, ticket 6%)는 고정 원장 12회에서 최저 +484.79%·통합 MDD -36.86%를 재현했지만 PIT·90일 전진 종이체결·실행 검증 전에는 운영 전략으로 승격하지 않는다. | STRATEGY_DISCOVERY_PLAN.md, STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md | 7개 후보 6기간 완료·독립 슬리브 통합 MDD/비용 스트레스 완료·PIT/전진 검증 대기 |
| PLAN-STRAT | **전략센터 27×6 전수 재검증·폐기 전략 재검증·최적 전략 탐색**: 사용자 결정 A에 따라 새 snapshot과 행 단위 hash·코드 지문을 먼저 고정하고 공식 선택 162건은 기존 registry를 덮어쓰지 않는 새 run-set으로 재실행한다. 데이터 오류·성과 부진·과최적화 폐기 사유를 분리해 재검증하고, 학습/검증/최종시험 또는 walk-forward·deflated Sharpe·파라미터 안정성·비용/슬리피지/유동성·상폐/PIT·benchmark 게이트를 통과하기 전 신호·가상매매·운영 연결을 금지한다. | [STRATEGY_RERUN_PLAN_DRAFT_20261115.md](STRATEGY_RERUN_PLAN_DRAFT_20261115.md), FINANCIAL_STATEMENTS.md §9-2-7·§7, REVIEW_STRATEGY_REGISTRY_REPRO_20261020.md | `blocked_data_readiness`; ST-01~ST-14 계획. KPI 85칸·D&A 분리·ETF 7C 등 입력 영향과 독립 Codex → Claude → 새 세션 승인 게이트가 미해결 |
| C18 | **전체 전략 저부하 테스트**: 등록 전략과 registry 밖에서 실행 가능한 전략 runner를 `scripts/ops/run_strategy_catalog_probe.py`로 직렬·저속 실행한다. 2026-10-17 전체 discoverable 카탈로그 6기간 배치의 기간별 최신 run 기준 252개 조합을 모두 `done`으로 확정했다. `high_profit_compound`는 후보 집계 순서를 시장 게이트 뒤로 이동하고 종목별 복합 인덱스 조회로 최근 252일 지표를 계산하도록 재설계한 뒤 6개 기간을 90초 제한 내 재실행했다(수익률 +127.18%, -34.17%, +16.57%, -40.24%, +6.02%, +8.02%; MDD는 엔진 미산출). `regime_adaptive`는 마지막 강제청산 전에 연결을 닫던 버그를 수정해 2023-11~2024-12 기간을 수익률 -21.84%·MDD -23.90%·거래 66건으로 재검증했다. `meta_v2`의 이전 immutable spec 오류 행은 중복 기록이고 최신 조합은 `done`이다. 수익률만으로 승격하지 않고 PIT·재현성·전진검증·위험지표 게이트를 유지한다. 카탈로그 실행기의 `only=None` 재개 버그도 수정했고 완료 구간을 보존한 재개가 가능하다. `deep_recovery`·`minervini_sepa_vcp`는 성과·위험지표·거래활동 부족으로 승격 대상에서 제외한다. 독립 슬리브 러너는 일별 `equity_curve`를 반환해 통합 MDD와 비용 2/3배 스트레스를 계산한다. | run_strategy_catalog_probe.py, regime_adaptive.py, high_profit_compound.py, run_isolated_sleeve_candidate.py | 252/252 완료·독립 슬리브 통합 위험 완료·MDD 미산출 전략 및 PIT/전진검증 후속 |
| C12 | (10-11 사용자 요청) **연결 착시 구분 — 국내종목 페이지**: 본사(별도) 매출은 정체인데 연결 자회사 매출로 좋아 보이는 종목(예 **099430 바이오플러스**). **✅ 2026-10-18 화면 구현 완료**: `stock-bundle`의 `parent_vs_consolidated`를 국내 종목 분석 화면에 연결해 최근 5개년 연결·별도 매출 막대, 연결−별도 자회사 기여, 자회사 비중, `연결 착시 주의` 배지를 표시하고 종목 전환 시 이전 값을 초기화했다. `npm run build` 통과. 남은 ② 별도 원문 백필·③ 전 종목 스크리너·④ 인수 공시 연동은 데이터/제품 확장 작업으로 별도 미결이며 화면 구현 항목은 닫힘. | routes/stock_bundle.py·frontend/src/App.jsx | 화면 구현 완료·데이터 확장 ②~④ 미결 |
| C13 | (10-15 재갱신) **숫자 99.99%(2021~)** — **2021·2022 OpenDART 단일 경로 내부 확인 전 영역 100%**(사유 확정 칸 포함, 분모 유지). **2023~26 고정 분모: 손익·재무상태 99.6866%·현금흐름 99.7009% / 해결률(D-1) 99.971%·99.952%**. ①~④·⑥~⑧은 사용자 위임(10-12)으로 실행 AI가 칸별 원문 판정 완료. 남은 설명 안 된 32칸: 외화 21·비12월 결산 8·현금흐름 재작성 보류 3. 정본 거부 9행(§7-1). **✅ 2026-10-15(2차): D-1 예외 200만원 기준 재등록 완료.** TOTAL_BASIS 16·ONLY_DIFF 295·CF_RECLASS 46 = **357건**, readback=357, reconcile_errors=[], mismatch={}, 재dry-run new=0·changed=0·revoke=0. 버그 2종 수정(커밋 a52c70a·a620089): ①SQLSTATE 42P01 정밀화 ②ON CONFLICT DO UPDATE approved_basis 누락. 이전 341건(기준 불일치) 대비 revoke 117·new 78·changed 3으로 보정. **✅ 2016~2020 내부 검증 완료(10-17)**: `internal_checks_pre_window_20261011.py` 실행 결과 — 손익·재무상태·현금흐름 전 연도 100%(사유 확정 포함). 2016~2019 전 영역 100%, 2020 감가상각 C4 50칸 미통과(C14 범위), 2021~2022 동일 결과. FnGuide 커버리지 없는 2016~2020에 대해 `register_explained_exceptions_20261017_2016_2020.py` dry-run은 `missing_financial_field_verification`, `register=0`으로 종료 — D-1 예외 등록 완료가 아니며 외부 검증 데이터 미수집 상태다. 손익·재무상태·현금흐름 내부검증 = 사유 확정 예외 포함 100%(외부 정확도 아님). 2020 감가상각 C4 50칸은 C14 범위(C13 미포함). C13 2016~2020 내부검증 완료(D-1 미평가). | PLAN_99_99_NUMERIC §7·§7-1·§8 | 2023~26 완료(D-1 예외 357건) / 2016~2020 내부검증 트랙 완료·외부검증 및 D-1 평가 불가 / 잔여: 설명 안 된 32칸(외화21·비12월8·현금흐름재작성보류3) |
| C14 | (10-21 갱신) **② 완료 — 라벨 매칭 보강, FnGuide 대조 78.2%→93.15%.** 22% 미일치 원인 추적 결과: '감가상각' 문자열만 보던 구현이 '사용권자산상각비'·'투자부동산상각비'·'유형자산상각비'·'운휴자산상각비'처럼 '감가'가 빠진 표기를 과소집계(002380 등 실측, 364,948,047,550+32,056,621,203=397,004,668,753 ≈ FnGuide 397,005,000,000). `align_depreciation_annual_20261013.py`·`parse_cf_adj_dep_from_doc_20261013.py`·`verify_depreciation_definition_20261013.py`의 포함/배제 규칙을 자산군 키워드(사용권·투자부동산·유형자산·운휴자산) + 배제어(무형·대손·상각후원가·계약원가·이연·선급)로 구체화(정의 자체는 불변, 매칭 버그 수정). 재검증 2023~24 490→920칸(fnguide_cells 증가분 반영), sum_rows 93.15%(857/920)·doc_table 96.17%. 2016~2022 재정렬: fnltt 합 1,072칸(`reviewed_cell_20261021_215934`) + 본문 표 414칸(`reviewed_cell_20261021_215946`), 구성요소 dep_cf_total 1,484행 동기화(`dep_comp_align_20261021_220721`). 전부 readback 0·정본 동기화 통과. 테스트 9개(기존 5+신규 4) 통과. **사고·즉시 수정**: 적용 직후 외화 보고 종목(900120·900290·008700·900110, CNY/USD) 7칸이 환산 전 원통화로 깨져 들어간 것을 발견(900290은 71,246,813→13,612,448,903, 191배) — `cash_flow_data_backup_dep_fx_revert_20261021`에 백업 후 즉시 원복(fix_log 사유 기록), 두 스크립트에 `stock_collection_config fs_quirk:reporting_currency` 전체 24종목을 동적 질의해 제외하는 가드 추가(기존 OPEN_ITEMS가 알던 6종목 하드코딩은 900110·008700을 놓쳐 사고의 직접 원인이었음). 남은 작업: ③ 분기 감가상각 차분 정의(별도 승인 필요) ④ 감가상각 충돌 보류 171칸(FnGuide 창 2025 OFS) ⑤ 이번에 안 건드린 ~40개 큰 비율 변경 셀(FX 아닌 종목, 과거 소액 플레이스홀더→정상 규모로 보이나 전수 검증은 안 함 — 표본만 확인) | PLAN §7(10-21), FINANCIAL §2·§5 갱신 필요(다른 세션 미커밋 변경과 충돌 방지를 위해 보류) | ①② 완료, ③④ 보류, ⑤ 표본 확인만(전수 미검증) |
| C15 | **(10-20 원인 확정, 구버전 재파싱 대기)** 수주잔고 파서 v3→v4 품질 개선. **분류(confidence=0.0 2,974건)**: FX/파생 648·계약자산/부채 581(필터 정상)·서술형수주없음 8+156·건별구조 25·기초증감 39·단위미표기 48·매출혼동 370·기타 1,099(excerpt 조각 기준). **v4 수정 6종**: ①서술형 역방향 숫자 패턴("N억원의 수주잔고를 보유") ②none_pat 확장(관리하지않/산출어렵) ③무형자산 계약잔고 false positive 차단(영업권/고객관계 컨텍스트) ④header_pat2에 "수주금액" + 괄호부연 `.{0,30}?` ⑤1-g "수주금액|수주잔고" 2열 표 패턴 신규 ⑥1-b 기초 역방향 탐색. **테스트**: `tests/test_backlog_parser_c15.py` 10/10 + 기존 backlog 20/20 통과. 매주 일요일 01:20 `DART수주잔고` 잡이 v4로 재수집 중이며 `parser_version='backlog_v4'` 11,022행. confidence=0 잔여 2,804건 중 **2,774건은 구 v3/null이라 재수집 대상**. v4 30건은 미해결 파서 miss가 아니라 10-02 안전 정정이 의도적으로 NULL 격리한 행으로, 백업 reason 전수 대조 결과 **외화 단위를 KRW로 오독 17행/4종목 + 원문에 값이 없고 비율 이상 13행/8종목**이다. 이 30건은 자동 복원하지 말고 격리 유지. DART API 호출량 때문에 수동 일괄 재호출은 승인 전 금지. | `collectors/dart_backlog_collector.py` PARSER_VERSION=v4, `tests/test_backlog_parser_c15.py`, 10-02 backup reason | 파서 수정·v4 30건 원인 확정 / 잔여 2,774건 자동 재수집 미완료 |
| C11 | ✅ **(10-19 갱신) 10-15 티켓은 다른 세션이 더 포괄적인 방식으로 처리해 폐기** — 미이관 6개 전략에 대해 제가 10-15에 제안한 'adjusted_prices PIT 이관'은 실행되지 않았고, 대신 [STRATEGY_OPERATIONALIZATION_PLAN.md](STRATEGY_OPERATIONALIZATION_PLAN.md) 체계로 대체됐다: **Phase 1**(`readiness_state`·`execution_adapter`·`promotion_blockers` API·화면 노출) 완료, **Phase 2**(동일 지문 2회 재현성 검증)에서 미이관 6개 포함 discoverable 42개 전략 전부 통과(`regime_adaptive` 강제청산 연결종료 버그·`v8` MDD 0원평가 결함 수정 포함, [STRATEGY_REPRODUCIBILITY_20261017.md](STRATEGY_REPRODUCIBILITY_20261017.md)) — **단, 이건 probe가 별도로 돌린 run 기준이고 현재 화면에 뜨는 공식 선택 run과는 아직 연결 안 됨(D4 참조, 10-19 값 대조로 확정). '재현성 검증 완료'와 '운영 승격 가능'은 다른 말이다 — 후자를 아직 선언하면 안 된다.** **새로 확정된 결함**: `high_profit_compound`는 공통 `_net_profit()` 비용모델을 우회해 비용 미반영 수익률을 낸다([STRATEGY_COST_AUDIT_20261017.md](STRATEGY_COST_AUDIT_20261017.md)) — 승격·순위·자동주문 제외 중, 재작성 전까지 다른 전략과 직접 비교 금지. **남은 것**: ① ✅ (2026-11-17 코드/테스트 완료, 승격 아님) `high_profit_compound` 정수주식·현금원장·공통 비용모델 재작성 — 상세는 아래 `C11/C16 보충` ② ✅ (2026-11-17) 비용모델 우회 정적 가드 추가 ③ Phase 3(60거래일 전진 종이매매)는 시간 경과가 필요— `v_gc`·`v_contract_momentum`만 수집 중(각 8·9 episodes, 정책 최소 30건·90일 미달), 기다리는 것 외 할 일 없음 ④ C17 신규 후보(`aqr_multifactor`·`piotroski_value`) PIT·전진검증 대기 ⑤ **D4 참조(10-19 정밀 재확인)**: 공식 선택 suite 27개·구성요소 162개 중 재현성 통과 artifact 연결 0개, 6기간 전부 통과 전략 0개 — 승격 파이프라인의 '검증 → 공식 선택' 연결이 빠졌다. 고치는 순서(확인→일치검증→승격→재확인→미통과 유지)는 D4에 기록, 임의 순서로 진행 금지. S16·D14~D17·S22는 전부 해결 완료(근거는 위와 이전 기록). S18 PIT 로더는 선행조건 미충족으로 여전히 미착수. **다른 세션의 미커밋 작업**(`routes/backtest.py`·`StrategyHub.jsx`)이 계속 바뀌는 중이라 건드리지 않음 — 다음 세션은 diff부터 확인 | Stock_Strategy §5·§9, STRATEGY_OPERATIONALIZATION_PLAN.md, C16~C18 | 부분 완료 — ①② 코드/테스트 완료(2026-11-17, 승격 아님), ③④ 시간 대기 |

### C16 보충 — 전진검증 자동 수집 설정(2026-10-18)

`runtime/scheduler.py`에 독립 루프 `전진검증신호등록`을 추가했다. 평일 16:40에 `capture_strategy_center_forward_signals → live_signal_tracker.update_outcomes → audit_forward_validation`을 순서대로 실행하며, 기존 KRX 종목기본정보 체인 실패와 분리된다. 신호 원장의 episode dedup을 사용하므로 재시작·중복 실행에도 표본을 부풀리지 않는다. 30개 신호·90일·20일 성과·계좌손실 한도 조건을 충족하기 전에는 `collecting`으로 유지하고 자동 승격하지 않는다. 2026-10-18 `v2`·`sector_focus` 및 `sc_v2`·`sc_sector_focus`를 같은 체인에 편입했으나 현재 활성 paper 계정이 없어 표본은 0건이다. 전략센터 paper 실행기가 해당 계정을 정상 선정해야 수집이 시작되며, 장시간 백테스트 강제 호출은 스케줄러에 연결하지 않는다. `/api/backtest/forward-validation`과 전략센터 화면에 최신 artifact의 상태·전략별 완료/대기 표본·경과일·평균수익률·승률을 표시한다. 서버 재시작 후 scheduler job 등록과 첫 실행 로그를 확인한다.

### C16 보충 — 거래비용 감사(2026-10-17)

공통 `_net_profit()` 우회 여부를 전략 코드 전체에서 점검한 결과 `high_profit_compound`만 `per_stock*수익률` 직접 계산으로 비용 모델을 우회한다. 이 전략의 legacy 결과는 비용이 반영되지 않은 비교 불가 수치로 취급하고, 정수주식·현금원장·공통 비용 모델 기반 재작성 전까지 승격·순위·자동주문에서 제외한다. 상세 감사는 [STRATEGY_COST_AUDIT_20261017.md](STRATEGY_COST_AUDIT_20261017.md)에 기록했다.

### C11/C16 보충 — `high_profit_compound` 공통비용 재작성 (2026-11-17)

- **코드 완료(비승격)**: `backtest_strategies/high_profit_compound.py`를 `v13_int_qty_cost_v1`로 재작성했다. 진입·손절·추적손절·익절·기간종료 강제청산이 모두 정수주식·현금원장·`backtest_common.common_net_profit()`을 쓴다. 신호 기반 체결은 next-open이다. 기간종료 강제청산만 다음 거래일이 없어 마지막 거래일 종가를 쓴다.
- **fail-closed**: `stock_universe.market_cap` 컬럼이 없으면 `RuntimeError`; 시총 NULL/0 후보는 진입 거부(`market_cap_missing`). 슬롯 예산은 `min(per_stock, cash)`이고 all-in 매수단가로 정수주를 계산해 현금원장이 음수가 되지 않는다. 종료 시 `cash == capital + Σpnl`을 검증한다.
- **정적 가드/테스트**: `tests/test_high_profit_compound_cost_contract_20261117.py` 10 passed — 실제 `backtest.run_backtest_high_profit_compound` 진입점, stop/trail/end(익절·최대보유 next-open 포함), 부분정산 helper, affordability, 시총누락, 결정적 직렬화, file-sink 무쓰기, `per_stock * pnl`·`cash += per_stock` 단축 금지 가드. 관련 회귀 7파일 99 passed/12 subtests(합계 109).
- **여전히 승격 금지**: 시총은 현재 `stock_universe` 값(as-of/PIT 아님)이고, MDD/Sharpe/손익비가 없으며 공식 6구간 재실행·재현성·전진검증이 없다. 실행 아티팩트는 `asof_mktcap=False`로 등록해 PIT 커버리지를 과장하지 않는다. `strategy_governance.COST_MODEL_INCOMPLETE_STRATEGIES`는 이 슬라이스에서 의도적으로 유지했다(해제는 별도 승격 검토).
- **범위**: 코드/테스트/문서만. 프로덕션 백테스트·DB 쓰기·서비스 재시작·커밋/푸시·전략 레지스트리/어댑터/주문 경로 변경 없음.

### C 보충 — REVIEW_PLAN §14 처리 결과(2026-10-07)
| 항목 | 결과 |
|---|---|
| C8 ① 원인 분리 | 같은 데이터·2020-03~2026-03: **9/4 코드 +44.43% vs 현재 코드 −17.43% → 코드 차이**(데이터 아님). 변형 실행: 급등락 종목 통째 제외만 끄면 +7.54%(≈25pp), 4분기 공시일 옛 가정 −16.72%(영향 미미), 둘 다 +4.16%. 나머지 ≈37pp는 9/9 기업행위 원주가 역조정·포지션 재기준 계열. '급등락 종목 통째 제외'는 REVIEW_PLAN §10-1의 미래 정보 선택 편향과 같은 유형 → **W3(se_momentum 조정 로더 이관)에서 대체·재측정**. 결과 `research_outputs/c8_se_momentum_cause_20261007.json`·`c8_se_momentum_ablation_20261007.json` |
| C8 ② | W3 후 6기간 재실행(Lab 세션) |
| C1 | 수익률 격리는 완료(이미 제외), 기업행위 재사용 판정은 별개로 미착수(10-19 구분, 위 본문 C1 참조) |
| C2 | 10/2 910행 = A5 정정으로 KRX 값 반영 완료 · ETF 소수점 6행 = 10일 뒤(10-16) 남아 있는지 확인 |
| A5 후속 | 10/5·10/6 대조: **10/5는 대체공휴일(개천절)이라 주식 행 없음**(지수·해외 16행만). 10/6은 KRX 자료 대기 — 2,750행이 잠정 표시(`price_provisional_rows`)돼 KRX 수신 다음 날 `check_price_vs_krx_daily.py`가 자동 교체. 결과(교체 건수·잔여 불일치 0 여부)를 이 줄에 기록할 것  **10-07 아침**: KRX 10/6 미공개(최신 10/2) — 오늘 밤 재시도 |
| A5 후속 ② | **판정(10-08 밤, 10-07 관측)**: 15:45 J 종가=KRX 공식 8/8, 18:10 1/8, 20:30 0/8 → **① 시간외 단일가 반영 확정**(거래량은 20:30에 KRX와 같고 종가만 다름). 조치: 10-08 관측 대조(KRX 10/8 수신 후) 확인 → KIS일별수집 18:00 → 15:50 이동, 잠정 표시·KRX 교체 유지(15:50 거래량은 시간외분 미포함) → 관측 잡 해제. REVIEW_PLAN §42. ·원래: **원인 확정(10-08)**: `kis_close_source_probe_20261007.py --compare`로 10-07 관측 3회(15:45·18:10·20:30, `J`·`NX`·`UN`)를 KRX 공식 종가와 대조 → 결과로 ① 수집 시각 변경 ② 다른 필드 ③ 잠정 표시 유지 중 선택, FINANCIAL 실패 27 원인 문구 확정. 끝나면 launchd `com.stock-dashboard.kis-close-probe` 해제(`launchctl bootout gui/$(id -u)/com.stock-dashboard.kis-close-probe`, plist 삭제) |
| A5 후속 ②-판정 | **✅ 2026-10-15 완료**: launchd `com.stock-dashboard.kis-close-probe` bootout + plist 삭제. 매일 KIS 호출 48건 감소. REVIEW_PLAN §21-3 해제 기록 필요. |
| A5 후속 ③ | 화면 '잠정(KRX 확정 전)' 표시 — 종목 페이지·전략 후보 당일 가격 옆, `price_provisional_rows` 기준. A9 배포 때 함께 |
| A5 후속 ⑤ 백테스트 확정 가격 | ✅ 10-07(REVIEW_PLAN §25-4): 날짜 컷은 그날 잠정 ≥ 50%인 날만, 잔여 잠정 행은 그 행만 결측, `backtest_runs.requested_end_date`(요청)·`end_date`(실제), `backtest.py` 재내보내기 `run_backtest*` 43개 공용 래퍼. 라우트 반영은 **다음 서버 재시작부터**(Lab 세션 `backtest_common.py` 미커밋 변경이 커밋된 뒤 재시작) |
| A5 후속 ⑥ W5 직전 점검 | `scripts/ops/check_w5_provisional_residual.py` — 잔여 잠정 행이 W5 유니버스와 겹치면 W5 연기(REVIEW_PLAN §27-4). 10-07 13:32 잔여 0·겹침 0. **W5 시작 직전 재실행 필수** |
| A5 후속 ④ | 백엔드 재시작 후 다음 거래일: `price_provisional_rows` 그날 행 수 ≈ 그날 종목 수(약 2,750) 확인. (DB 트리거가 서버 안 옛 코드 경로도 표시하므로 재시작 전에도 표시는 붙음) |
| S29 가상매매 스탁이지 미러 | ✅ 결정(REVIEW_PLAN §23-3) — 미러 계좌 `*_mirror` 분리 구현(`1d920f5`). **2026-10-18 실측(Claude)**: 스탁이지 접속 복구 확인(`stockeasy.intellio.kr` 200), `scripts/ops/check_stockeasy_mirror.py` 실행 → ✅ **peak_mirror·momentum_mirror·value_mirror 전부 일치율 100%·source_gap_pct 0.0**, ✅ `dup_sells={}`. **2026-10-18 화면 구현 완료**: 읽기 전용 `GET /api/paper-trading/stockeasy-mirror`와 전략센터 `스탁이지 미러 감사` 배지를 연결해 최근 기준시각·전략별 일치율·가격차·중복매도 경고를 표시한다. 운영 계좌와 미러 계좌는 의도적으로 분리 표시한다. | [Stock_Strategy.md §11](Stock_Strategy.md) |
| ETF 보류(분석 23·적용 후보 22·289480 보류) | 가격 감사 'KIS만' 불일치 중 ETF 원주가 자동 반영이 '조정 방향·범위 밖'으로 보류한 행(10-08 18,864행). 분배일 변화점 dry-run 완료(REVIEW_PLAN §49-3) — 남은 결정은 22종목 allowlist 적용 승인 |
| C3 ③ | 재작성 49칸 중 38칸은 `restated_annual_20261006_134655`에 포함, 11칸은 DB가 이미 재작성값과 같고 FnGuide 억 단위 반올림(0.5~0.7%)만 남음 → 종료 |
| C3 ④ | DB 오류 미적용 8칸 중 7칸 이미 원문과 일치, 032680 capex 1칸은 D11(단위 의심 종목) 보류 |
| C3 ① | DART 키 갱신 후 별도(OFS) 원문 추가 수집 → 분류 재실행 |
| C3 ② | (10-17) **셋 다 다름 149칸** — 판정표 v3.1 작성 완료 / 사람 판정 미착수 / DB 변경 0건. 스크립트: `build_human_judgement_table_20261017_v31.py` → `human_judgement_table_20261017_v31.csv`. 149건 = net_income 113·total_equity 14·operating_profit 4·revenue 4·total_assets 4·CF 8·total_liabilities 2. **사람 검토 필수 102건**(= no_rcept 19 ∪ multi_cand 67 ∪ q4 30 ∪ restatement 54 합집합). 자동분류 후보(확정 아님): 외부소스정의차이_후보 139건·DART원문오류_후보 10건. rcept_no 130/149 매칭. **다음 단계**: human_verdict·human_note 채운 뒤 → DART원문오류 후보 10건 dry-run → apply 여부 결정. DB 값 자동 변경 없음. |
| 제품별 매출 교체 | 교체된 1,335 종목·연도 모두 품목 수 같거나 늘어남(줄어든 곳 0) → 종료 |
| C4 외국기업 보류 | 이상값 감시에서 '알려진 보류'로 표시(`check_financial_anomalies_daily.py`). ~~남은 새 항목 1건 = 900250 2015년 4분기 원통화 행~~ ✅ 10-07: 2015년 원/위안 환율 원본 없음(ECOS 0000053은 2016-01-04부터, API 조회 확인) → 백업 후 값 NULL(`fx_null_900250_2015_20261006_213451`, 행 자체도 자본 −1·부채=자산+1로 깨져 있었음). 이상값 감시 새 항목 0 |
| 대만·중국 수급·PMI | 연 1회 대체 소스 조사, 없으면 '수집 불가' 유지 |

## D. 숫자 데이터 인수인계
[FINANCIAL_STATEMENTS.md §9-2-7](FINANCIAL_STATEMENTS.md) B(0-a~0-f, 1~6)·§9-2-8. 위 A3·A5·A6·C2~C7과 겹친다.

## E. 해결됐는데 원문에 '미완'으로 남아 있던 것 (10-06 확인 → 원문에 표시함)
| 원문 | 원래 기록 | 확인 결과 |
|---|---|---|
| CLAUDE.md §9 'crontab 잡 전체 ❌' | cron TCC 차단 | 해결(2026-09-24, 같은 표 아래 해결 행 있음) |
| CLAUDE.md 2026-09-29 | 대차·프로그램매매 정지, 키움 IP 재등록 필요 | `program_trading_daily` 10-02·`short_sell_daily` 10-01까지 수집, 키움 IP 확인 10-01 정상 |
| CLAUDE.md 2026-09-29 | `live_signal_registry` 8/14에 멈춤 | 10-02까지 신규 등록 |
| hermes.md 09-25 | 월간피처스냅샷 잡 등록 대기 / 피처 스냅샷 생성기 없음 | `scheduler.py` `월간피처스냅샷` 등록, 스냅샷 10-02까지 |
| hermes.md 09-22 | PIT 프로비넌스 인프라 보류 | `financial_facts_pit`(최초 공시값·재작성값·available_at) 매일 재구축 — 단 S18의 정확한 PIT 로더는 미완(C11) |


## F. Stock System 확장 계획 (2026-10-10 사용자 요청)

상세 구현 계획: [Improvement_Stock_System.md](Improvement_Stock_System.md). 작업·의존성·사용자 결정 정본: [Open_Items_AGI.md](Open_Items_AGI.md). 기존 숫자·매매 신호 정본과 위 항목들은 그대로 유지한다.

| ID | 범위 | 상태·다음 작업 |
|---|---|---|
| AGI | Stock Lab 원문 보관·관심도·기업 보고서·owner 전략·실적/가격 비교·블로그·글로벌 기회, Key Indicator 지표·뉴스 연동, 자동 비중/운용 | **2026-11-15 상태 점검 갱신**. 상세·근거 정본은 [Open_Items_AGI.md](Open_Items_AGI.md) §3 및 [AGI_STATUS_20261115.md](AGI_STATUS_20261115.md)이다. AGI-00 done; AGI-02/03/06 in-progress; AGI-01/09 blocked-by-decision; AGI-04/05/07/08 not-started. D01·D03 done, D02·D04~D08 blocked-by-decision. PostgreSQL 읽기 전용 확인: research_sources 14, research_documents 11,546, company_reports 47, company_report_sections 1,857, ingestion runs 29건 모두 success. 과거의 “이 행은 낡았다” 문구는 최신 표로 정정한다. |

A8의 텔레그램 관심도 중단은 현재 운영 이력으로 유지한다. 이번 요구는 새 관심도 설계(AGI-05)로 연결하며 중단된 모니터를 재가동한 것이 아니다.

### 2026-10-21 C14 후속 검증 상태

C14 감가상각 계정 규칙과 적용·검증 경로는 공통 모듈로 통일했다. 다만 적용 로그의 10배 이상 변경 48건 중 외화 7건은 `FX_REVIEW_REQUIRED`, 비외화 41건은 `UNVERIFIED`로 남아 있다. 41건의 DART 원문·FnGuide 대조가 끝나기 전에는 감가상각 전체 완료나 99.999%를 선언하지 않는다. 읽기 전용 감사 결과는 `research_outputs/financial_rereview_20261002/depreciation_outliers_20261021_131714.csv/json`이다.

### 2026-10-21 분기 FnGuide 수집기·C1 후속 작업

- 분기 수집기 대상 필터를 다음 실행부터 보강했다. 종목코드가 `0`으로 끝나고, `stock_type`이 비어 있어도 종목명에 `우선주` 또는 `우·우B·우C` 표기가 없을 때만 보통주 후보로 남긴다. ETF·ETN 필터는 유지한다. 현재 운영 마스터 기준 후보 2,718개 중 우선주 의심 93개를 제외해 2,625개다. `stock_type` NULL은 373개지만 권위 있는 종목 마스터 출처 없이 일괄 UPDATE하지 않았다.
- 무자료 반복 호출도 보강했다. `fnguide_quarterly_collection_attempt`에 종목·연도·분기별 `no_data`와 시각을 남기고 7일 동안 재호출을 막으며, 성공 시 `saved`로 갱신한다. 현재 실행 PID `53202`는 구 프로세스라 계속 진행하고, 새 필터와 마커는 다음 실행부터 적용한다. `financial_data`와 canonical 수치는 변경하지 않는다.
- 현재 후보 2,625개를 종목당 약 20초로 계산하면 한 분기 약 14.6시간이며, 일일 호출 한도에 걸리면 다음 날 이어받는다. 수집 순서는 2026 Q2 → 2025 Q2 → 2025 Q1 → 2024 Q2/Q3이고, 각 분기 완료 후 검증표 재구축·TTM dry-run을 반복한다.
- 최신 `price_jump_audit` 9,148행 전체 분포는 `quarantined_basis` 4,311, `raw_source_confirmed_jump_review` 1,506, `confirmed_corporate_action` 1,232, `corporate_action_pending_confirmation` 948, `inactive_or_noncommon_review` 578, `coverage_gap_reviewed` 512, `corporate_action_share_count_evidence` 19, `non_equity_symbol` 19, `unresolved_active_common` 10, `confirmed_market_move` 8, `corporate_action_or_delisting_nearby` 4, `coverage_gap` 1이다. 합계 9,148행이며 `return_usable=1`은 confirmed_market_move 8행뿐이다.
- 기업행위 대기 948행은 아직 승격하지 않고 백테스트 가격 단절로 제외한다. 전수 검토용 읽기 전용 파일은 `research_outputs/price_basis_audit/c1_pending_corporate_action_review_20261021.csv`이며 `db_writes=0`이다. 다음 업무는 공시·주식수·조정계수 근거를 배치 검토한 뒤, 근거가 갖춰진 행만 별도 승인 트랙에서 승격하는 것이다.
- **필터 정정:** 이전 `우[A-Z]?$` 이름 규칙은 `294090 이오플로우`, `458650 성우`, `159910 에코글로우`를 오탐으로 제외했다. 이제 `[0-9A-Z]{6}` 코드 중 끝자리 `0`을 기본 보통주 기준으로 사용하고, 이름은 `스팩` 제외에만 사용한다. `0004V0` 같은 영문 혼합 보통주 코드를 포함하며 `00088K`·`28513K` 같은 우선주 코드는 끝자리 규칙으로 제외한다. 회귀 테스트 3개를 추가했다.
- 영문 혼합 코드 86개는 별도 추적한다. 이 중 일부는 스팩·우선주이고, 재무 원장에 값이 없는 신규 상장사도 있으므로 코드 포함과 재무 데이터 존재를 같은 의미로 보지 않는다. 신규 코드의 `financial_data` 누락은 원문 공시 수집 대상 공백으로 별도 조사한다.
- `fnguide_quarterly_collection_attempt`는 `scripts/ops/gen_db_doc.py` 재실행 후 DB 문서에 반영한다. 다음 분기 공시 전 수집을 실행하면 정상적인 무자료도 7일 억제될 수 있으므로, 공시 개시 전에는 해당 분기 attempt 행을 초기화하거나 수집을 시작하지 않는다.
- **진행 재확인:** 2026 Q2 최신 스냅샷은 오늘 기준 201행(당일 신규 13종목·13행)이다. attempt 표에는 `saved` 3건이 있으며, 현재 실행은 기존 프로세스이므로 새 no-data 마커를 소급하지 않는다. 수집 종료 후 검증표 재구축과 TTM dry-run을 별도로 실행한다.
- **2026-10-22 진행 중간 TTM 측정:** Q2 수집이 FnGuide 일일 한도에 도달해 현재 583행까지 늘어난 상태에서 TTM dry-run을 재실행했다. 계약 실패 1,787행(누락 24·2% 미만 drift 1,447·2% 이상 316), 검증 공백 제외 1,587행·연간 불일치 165행으로 자동 적용 후보는 0행이다. 계획 파일은 `research_outputs/valuation_reconciliation_20261018/valuation_ttm_in_progress_20261022.csv/json`이며 DB 쓰기는 0이다. 수집 완료 전의 중간값이므로 최종 수치로 사용하지 않는다.
- **C15 읽기 전용 재파싱 측정:** `backfill_order_backlog_confidence_20260930.py --dry-run` 결과 신뢰도 재분류 1,158건(0.85→0.96 1,148·0.92→0.95 1·0.90→0.95 9), 수용 11,140건, 비율 이상 거부 3,621건, NULL 복원 예정 15건이다. DB 쓰기는 0건이며, 이는 구버전 confidence=0 2,774건 전체 재수집 완료를 의미하지 않는다. 기존 파서 회귀 테스트 10건 통과. 적용은 원문·승인 범위를 별도로 확인한 뒤 진행한다.

### 2026-10-22 감사기준 최신 정정

- C1 가격점프 read-only 분류의 최신 실행 결과는 총 9,150건이다. `confirmed_corporate_action=1,232`, `corporate_action_pending_confirmation=948`, `raw_source_confirmed_jump_review=1,521`, `quarantined_basis=4,311`, `coverage_gap_reviewed=512`, `corporate_action_or_delisting_nearby=4`, `unresolved_active_common=16`, `inactive_or_noncommon_review=586`, `coverage_gap=1`, `non_equity_symbol=19`이다. 이 실행은 DDL·DELETE/INSERT·commit·market-move rule 적용 없이 수행되었고, pending 948건은 여전히 자동 승격하지 않는다. 이전 본문·요약의 9,145/9,148 수치는 과거 실행 결과로 해석한다.
- C15의 최신 read-only 재분류 측정은 2026-10-22 감사기록을 정본으로 삼는다. confidence=0 잔여 2,774건 전체 재수집·적용은 완료되지 않았고, v4에서 의도적으로 격리한 30건은 외화 오독 17건과 원문 부재/비율 이상 13건으로 복원하지 않는다.

- **2026-10-22 후속 확인:** 049470/2022 DART 쿼터 확인은 `status=000`으로 정상이나 `fnlttSinglAcntAll`의 2022~2024 CFS 조회는 모두 `013 조회된 데이터가 없습니다`였고 OFS만 반환됐다. CFS 셀에 OFS를 대체 저장하지 않고 C14 미확보로 유지한다. C15 안전 dry-run은 DB 쓰기 없이 기존 confidence 재분류 1,158건(0.85→0.96 1,148·0.92→0.95 1·0.90→0.95 9), 수용 11,140건, 비율 이상 거부 3,621건, NULL 복원 예정 15건을 재현했다. `tests/test_backlog_parser_c15.py tests/test_dart_backlog_parser.py`는 `30 passed`; 구버전 confidence=0 2,774건의 원문별 v3/v4 비교 재수집은 별도 DART 호출 트랙으로 남긴다.

- **2026-10-22 C14/C15/A6 정정:** 049470/2022는 로컬 주석 원문 `data_raw/dart_doc/049470/2022_20230323000894.zip`과 `cf_adj_dep_from_doc_20261013.csv`의 `1,815,109,838`(두 보고서·DB 일치)로 `DOC_NOTE_MATCH_NEW`다. 최신 C14 고유 비외화 25셀은 `DART_SUM_MATCH_NEW=9`, `DART_RESTATED_MATCH=1`, `DART_COMPARATIVE_MATCH=6`, `DOC_NOTE_MATCH_NEW=9`로 25/25 확인됐다. A6 read-only 집계는 DART CFS 원문이 없고 OFS만 있는 DB CFS 행이 `financial_data 14,695`, `cash_flow_data 13,215`이며 산출물은 `research_outputs/a6_cfs_ofs_copy_audit_20261022.json`이다. C15 구버전 confidence=0 2,774건 중 로컬 문서 1,945건, 미보유 829건, 비교 1,945건; old-pass/current-fail 0, 신규 통과 152, 금액 변경(2% 초과) 55다. 산출물은 `research_outputs/backlog_c15_local_v3_v4_compare_20261022.json`이며 DB 쓰기 0이다.
- C15 NULL 복원 예정 15건은 자동 적용하지 않고 승인 대기다: `010170/2022Q2·Q3, 2023Q1·Q3, 2024Q1`, `064350/2022Q3`, `013700/2025Q1`, `006340/2023Q1·Q3, 2024Q1`, `066590/2022Q4`, `049470/2024Q3·2025Q1`, `084180/2023Q1·Q2`.

- **2026-10-22 A6/C14/C15 재정정:** A6의 파일 존재 수치 14,695건은 폐기한다. DB 값 기준 분류는 CFS=OFS 9,348행(816종목), CFS≠OFS 2,960행(로컬 CFS 미수집 후보), OFS 행 없음 2,387행으로 기록한다. 같은 값 816종목 중 20종목 DART `fnlttSinglAcntAll` 표본을 조회한 결과 `status=013` 13종목, `status=000` 7종목이었다. 000은 DART에 CFS가 존재할 수 있어 'CFS 부재'로 단정하지 않는다.
- 006200/2016 재작성 근거는 `data_raw/dart_doc/006200/2017_20180402004706.zip`이다. 원문은 “2016년 7월 20일 ... 제조사업부문인 (주)티에스피에스를 청산하기로 결의”했고 “비교표시된 연결포괄손익계산서는 ... 중단영업 ... 재작성”했다고 설명한다. 또 별도 주석은 회계정책 변경을 “소급적으로 적용 ... 전기 재무제표와 관련된 주석의 정보를 재작성”했다고 명시한다. 2017 연결 현금흐름표의 감가상각비 비교표시는 2017 `13,142,940,618`, 2016 `15,794,344,948`이다. 따라서 2016 기존 14.4억→157.9억은 중단영업/회계정책 변경에 따른 비교표시 재작성 맥락으로 기록하며, 추가 원인 단정은 하지 않는다.
- C15 로컬 55건의 금액 2% 초과 변경 목록과 `unit_or_scale`·`total_row_or_table_selection`·`other_parser_selection` 힌트는 `research_outputs/backlog_c15_local_v3_v4_compare_20261022.json`의 `amount_changes_gt_2pct`에 기록했다. 원장 적용 전 검토 대상이며, 로컬 미보유 829건 재수집은 후순위다.

- **2026-10-22 최종 C15/A6 정정:** v4 revenue-recognition 문맥 제외와 001530/2021·2022 fixture를 반영했다. 테스트 `32 passed`; 최신 C15 산출물은 2,774 대상·로컬 1,945·미보유 829·old-pass/current-fail 23, 금액 변경 물리 52행·종목연도 dedup 29건이다. `cause_hint`는 폐기하고 원문 발췌 기반 표 유형과 판정만 저장했다. 001530 두 회귀는 해소됐고 C15 원장 적용은 0건이다.
- A6 최종 산출물은 14,695행 exact 비교에서 CFS=OFS 9,348(816종목), CFS≠OFS 2,960, OFS 없음 2,387이다. DART 20표본은 `status=000` 7·`013` 13이며, 000 7건의 DART 손익값과 DB CFS 값 비교 필드를 저장했다. DB·원장 쓰기 0건.

- **2026-10-23 d575319 기준 재감사:** C15 산출물 생성시각 `2026-10-23T21:35:25`, baseline `d575319^`, 구버전 소스 SHA-256 `dc4ee64ce1b6986094c510f389c6767382a79f62c56ff07487666df5f256cedf`. 별도 subprocess self-check에서 구버전 모듈 경로와 금액을 확인했고 `001530/2021` 구버전은 `19,103,000,000`, 신버전은 `19,103,000,000`으로 `5,190,650,000`을 선택하지 않았다. 전체 결과는 old_pass 323·new_pass 452·old-pass/current-fail 23·금액변경 52행·계약잔액 채택 104건이다. 회귀 23건 상세와 원문 발췌는 산출물에 저장했다. 정상 수주잔고 회귀 1건(008370/2021)은 필터를 좁혀 fixture 보강 후 재검증할 작업으로 남겼고, 계약잔액 정책 결정은 보류한다.
- **2026-10-23 A6 재감사:** `research_outputs/a6_cfs_ofs_db_value_audit_20261023.json` 생성시각 `2026-10-23T21:37:12`. CFS_EQUALS_OFS 모집단에서 seed `20261023`으로 2016~2025 각 2종목씩 20개 연간 표본을 추출했고 모든 행에 classification 및 DB CFS/OFS와 DART CFS 비교값을 저장했다. 전수 분류는 9,348·2,960·2,387이다. 003480/2016·001210/2018·000040/2023은 DB와 DART CFS 매출/순이익 불일치의 원인 메모를 별도 기록했으며 수정은 하지 않았다.
- **2026-10-23 최종 교정:** C15 최신 산출물 `2026-10-23T21:44:33`은 별도 subprocess 구버전 worker로 재실행한 결과이며 old_pass 323·new_pass 456·old-pass/current-fail 22·금액 변경 52행·계약잔액 채택 104건이다. 22건 모두 `contract_balance_policy_candidate`로 분류되며 정상 수주잔고 필터 회귀는 0건이다. `001530/2021` self-check는 구버전·신버전 모두 19,103,000,000원이며 신버전은 5,190,650,000원을 선택하지 않는다. A6 최신 산출물 `2026-10-23T21:52:13`은 CFS_EQUALS_OFS 9,348 모집단에서 seed `20261023`으로 연도별 2건씩 추출했고 표본 20건 모두 `classification=CFS_EQUALS_OFS`다. 계약잔액 정책 결정은 이 검증 기록 이후에도 보류한다.

- **2026-10-23 d575319 후속 재검증:** C15 최종 산출물 `research_outputs/backlog_c15_local_v3_v4_compare_20261022.json` 생성시각 `2026-10-23T21:23:04`, 최신 커밋 기준 `3f58c31c48716734f1ab55beccc5136b74943d78`에서 `old_pass_current_fail=0`이다. 종전 23건은 모두 해소되어 현재 회귀 상세 목록은 빈 목록이다. C15 2,774 대상 중 로컬 1,945·미보유 829이며 1,945건은 모두 `same_acceptance`다. v4의 계약잔액 표 채택은 104건으로 집계되었고, “계약잔액을 수주잔고로 인정하지 않고 NULL 유지” 정책 결정 대기 항목으로 올린다. 정상 수주잔고를 제거한 잔여 필터 회귀는 0건이며 fixture 테스트는 `32 passed`다.
- A6 최종 산출물 `research_outputs/a6_cfs_ofs_db_value_audit_20261022.json` 생성시각 `2026-10-23T21:15:25`는 2016~2025 각 2종목, 총 20개 연간(`quarter=0`) 표본이다. 전수 분류는 CFS=OFS 9,348·CFS≠OFS 2,960·OFS 없음 2,387이며, 표본 각 행에 `classification`과 DART CFS 매출·순이익/DB CFS·OFS 값 비교 필드가 있다. DART 표본의 status는 000 19건·013 1건이다. DB·원장 쓰기 0건.
- **2026-10-24 최신 재검증 정본:** C15 최신 산출물 `research_outputs/backlog_c15_local_v3_v4_compare_20261023.json`의 실제 생성시각은 `2026-10-24T20:49:43`이다. `d575319^` 구버전은 별도 subprocess에서 실행됐고 source SHA-256은 `dc4ee64ce1b6986094c510f389c6767382a79f62c56ff07487666df5f256cedf`다. `001530/2021`은 구버전·현재 파서 모두 `19,103,000,000`이며 현재 파서는 `5,190,650,000`을 고르지 않는다. 1,945건 비교 결과 `old_pass=323`, `new_pass=456`, `old_pass_current_fail=22`, `new_pass_old_fail=130`, `amount_changed_gt_2pct=30`, `same_acceptance=1,682`; 22건은 전부 `contract_balance_policy_candidate`다. v4 계약잔액 표 선택은 103건이며 정책 결정은 계속 보류한다. A6 최신 파일 `research_outputs/a6_cfs_ofs_db_value_audit_20261023.json`의 실제 생성시각은 `2026-10-24T20:42:03`이며 CFS_EQUALS_OFS 9,348행에서 seed `20261023`, Q0, 2016~2025 각 2건씩 20표본을 추출했고 20건 모두 `classification=CFS_EQUALS_OFS`다. 전수 분류는 `9,348 / 2,960 / 2,387`; 세 예외 종목의 DB-DART 원인 메모는 산출물에 기록했다. DB·원장 쓰기는 0건이다.
- **2026-10-24 최신 커밋 6168868 기준 후속 판정:** A6의 최신 커밋 산출물은 CFS_EQUALS_OFS 20표본이며 DART 응답은 `013=16`, `000=4`다. C15 금액변경 14건은 원문 근거를 대조해 `v3_correct=1(069920/2025)`, `v4_correct_policy_hold=1(077970/2022)`, `neither_policy_hold=4`, `neither=8`로 판정했다. 상세 목록과 원문 발췌는 `research_outputs/backlog_c15_amount_verdicts_20261024.json`에 있고 자동 적용하지 않는다. A6 정정 후보 `003480/2016`, `001210/2018`, `000040/2023`과 `dart_redownload+align_raw_20261011` 영향범위 read-only 추정은 `research_outputs/a6_redownload_align_scope_20261024.json`에 기록했다. 영향범위는 `financial_data` 연간 CFS 6,679행, `cash_flow_data` 연간 CFS 1,443행, 로컬 CFS 원문 존재 5,747행이며 API 대조는 커밋 6168868의 20표본(013=16, 000=4)+지정 후보 3건으로 제한했다. DB·원장 쓰기 0건이다.

### 2026-10-25 가상매매 v1.5 설계 일시 중지 (99.999% 우선)

- 현재 엔진은 `paper_engine_v1.4`이며 v1~v1.2 무효 계좌 1~3은 검증 증거로 재사용하지 않는다.
- 남은 사용자 결정: registry에 누락된 설정 11개 승인, 종목 범위는 백테스트 정의를 따르는 안을 우선 검토한다.
- 재개 시 첫 커밋: 설정 manifest + DB 없는 공통 golden_cross 규칙 모듈 + 추출 전후 동일성 테스트.
- 상세 설계: [PAPER_ENGINE_V15_DESIGN_20261025.md](PAPER_ENGINE_V15_DESIGN_20261025.md)
- 상태: **일시 중지 (99.999% 우선)**. 계좌 생성·6개월 재실행·서비스 등록은 재개 승인 전 금지.

### 2026-10-25 가격 99.999% 기준선 재감사

- 최신 산출물 생성시각은 `2026-10-25T23:29:04`이며 대상은 2,806종목·8,272,684행이다. 중복키 0건, 소수 원화 후보 0행, 최신성 `current 2,751 / recent_lag 9 / stale_30d 14 / very_stale 27`이다.
- 소수 원화 4,137행은 `data_fix_log.run_id=price_prelisting_remove_20261004_213543`로 해결됐고 현재 후보 0행이다. 기존 문서의 “정책 결정 대기”는 폐기한다.
- OHLC 0 표식은 최신 33행/6종목이다. 사용자 승인 `user_policy_20261025_ohlc_zero_suspended`에 따라 `price_ohlc_zero_suspended_20261025_approval`로 백업 33행·감사 33행·data_fix_log 1행을 기록했고, raw는 보존하며 canonical `return_usable=0`으로 제외했다. 기존 30행 대비 신규 3행은 `0099X0` 2026-09-22·23·28이다. 09-28은 `kis_itemchart_adjusted_0 / historical_overlap_basis_mismatch` 격리 큐와 연결되며, 수집기 차단 제안 위치는 `collect_kis_ohlcv.py:save_batch()`의 gate 이후 DB write 경계다.
- 최신성 50종목 분류 요약은 상장폐지·마스터 종료 35, 거래중 확인 후 수집누락 후보 14, SPAC 1이다. D-5에 따라 SPAC는 검증 범위 밖이며, 거래중 누락 후보 14건은 공식 raw 백필 dry-run만 준비하고 실행하지 않았다. 합병·식별자 변경은 근거 없는 자동 확정을 하지 않았다.
- 99.999% 정의는 사용자 승인 완료(`approval_ref=user_approved_20261026_price_metric_def`)다. 분모는 D-5 보통주·우선주 행, 실패는 중복키·설명되지 않은 OHLC 이상·거래중 최신성 미달·격리 큐/본테이블 불일치·외부 대조 불일치, 승인된 거래정지 표식은 설명된 예외다.
- 3차 범위 정합성 결과: 0원/양수 종가 854행 중 승인 대상 33행을 제외한 821행은 지수·선물 820행, 상장 전·상장폐지 후 1행, 기타 0행이다. D-5 제외 종목은 이 표본에서 0행이다. 산출물은 `research_outputs/price_zero_ohlc_scope_reconcile_20261026.{json,csv}`다.
- D-5 분모 8,150,043행의 실패 구성요소는 중복키 0, 설명되지 않은 OHLC 0, 거래중 최신성 미달 231, 격리 큐/본테이블 불일치 76, KRX 외부 대조의 실제 키 불일치 357이다. `(종목,일자)` 중복 제거 후 실패 664행, 통과율 `99.991853%`, 99.999% 기준 초과 실패 583행이다. 14종목 백필 dry-run은 예상 누락 231행, KRX 공식 원본 후보 204행, 충돌/원본 부재 27행이며 실제 백필은 하지 않았다.
- 주의: `price_history_quality_v`·`canonical_price_history_v` 전체 집계는 인터랙티브 실행 제한으로 건너뛰었고 기존 감사 산출물을 병용했다. 최근 close 검증 로그에는 2026-10-19~23 `mismatch`가 남아 있어 최신 KRX 대조가 필요하다.
- 207940의 2026-09-29~10-01 원주가는 현재 1,385,000/1,391,000/1,429,000원으로 정수 KRX 기준이며, KIS adjusted 입력은 `historical_overlap_basis_mismatch`로 격리되어 있다. 추가 정정은 하지 않았다.
- 과거 4,137행/30행 수치는 역사적 후보 산출물이며 현재 상태를 나타내지 않는다. 현재 소수 원화 후보는 0행이고, OHLC 33행은 승인 정책으로 raw 보존·canonical 제외가 완료됐다. 최신성 50종목 분류 중 거래중 누락 후보 14건만 백필 dry-run 대상으로 남아 있다.
- 산출물: `research_outputs/price_accuracy_recheck_20261003/summary.json`, `price_prelisting_exclusion_candidate_rows_20261004.csv`, `price_zero_ohlc_nontradable_candidate_rows_20261004.csv`, `price_latest_freshness_by_stock.csv`.
- **2026-10-24 A6 원문 전수 비교:** `align_raw_20261011`이 포함된 연간 CFS `financial_data` 6,679행 중 로컬 `data_raw/dart_fnltt/{code}/{year}_0_CFS.json.gz`가 있는 5,747행만 실제 비교했다(로컬 파일 부재 932행은 비교 모집단에서 제외). DB `revenue·net_income`과 원문 당기값 기준 결과는 `MATCH=459`, `MISMATCH=5,106`, `ACCOUNT_MATCH_UNAVAILABLE=182`이며 불일치 전체 목록(종목·연도·DB값·원문값·차이율)은 `research_outputs/a6_align_raw_full_compare_20261024.json`에 저장했다. `003480/2016`은 매출 DB 968,254,000,000 대 원문 299,984,000,000(차이율 222.77%), 순이익 DB -266,843,000,000 대 원문 -457,246,000,000(41.64%)으로 `MISMATCH` 자체 점검을 통과했다. DB·원장 쓰기 0건이다.
- **2026-10-24 C15 적용 제외:** C15의 `neither` 8건(`030190/2022`, `060280/2021`, `096630/2021`, `338220/2022`, `356860/2021~2024`)은 원장 적용 후보에서 제외하고 파서 개선 과제로 고정했다. C15 재실행은 하지 않았다. 상세 판정은 `research_outputs/backlog_c15_amount_verdicts_20261024.json`에 있다.
- **2026-10-24 C15/A6 후속 정밀감사:** 최신 C15 산출물 `research_outputs/backlog_c15_local_v3_v4_compare_20261023.json`(`2026-10-24T21:07:40`)의 금액변경 14건에 `correct_side`와 원문 한 줄 근거를 모두 기록했다. 판정은 `v3 3건·both_wrong 5건·undetermined 5건·v4 1건`이며, 338220/2022의 기존 v4 매출표 오선택 후보는 실제로 양쪽 모두 수주잔고 표를 읽은 사례라 매출표 필터 파서 수정 대상이 아니다(`no_parser_change_from_this_case`). A6 산출물(`2026-10-24T21:00:28`)은 `data_source=dart_redownload+align_raw_20261011`인 CFS 연간 행 30건을 확인하고 seed `20261024`로 전수 30건을 DART 매출·순이익과 대조했다. 불일치 21건, 추정 불일치율 70.0%이며 003480/2016·001210/2018·000040/2023을 포함한 정정 후보 목록을 산출물에 저장했다. DB·원장 수정은 없고, 정책 결정·정정 적용은 보류한다.
- **2026-10-24 A6 비교방법 정정 및 계정 매퍼 보완:** 직전 `MISMATCH=5,106`은 순이익을 일반 `ProfitLoss`로 비교하고 재작성 비교를 하지 않은 과대 집계라 폐기한다. 공통 매퍼 `collectors/dart_statement_account_mapper.py:v1`를 추가해 IFRS ID·`영업수익`·소유주 귀속 순이익 변형을 정규화하고, 비지배·계속/중단영업 오매칭을 차단했다. 소유주 귀속 계정과 매출·순이익의 당기·다음 해 전기·2년 뒤 전전기 값을 200만원 허용오차로 다시 비교한 결과, 로컬 원문 보유 5,747행 기준 `MATCH_ORIGINAL=3,990`, `MATCH_RESTATED=1,237`, `ACCOUNT_UNAVAILABLE=429`, 최종 `MISMATCH=91`이다. `003480/2016`은 `MATCH_RESTATED`다. 상세 산출물은 `research_outputs/a6_align_raw_restatement_20261024.json`이며 DB·원장 쓰기 0건이다.
- **2026-10-25 사람 검토 인수인계 정리:** 자동 read-only 검증은 계속 진행하되 아래 항목은 명시적 사람 판단 없이는 DB·원장·서비스에 반영하지 않는다. (1) C15 계약잔액 표 103건을 수주잔고로 인정할지 여부와 금액변경 14건 중 `undetermined/both_wrong` 건의 정본 선택, (2) A6 `dart_redownload+align_raw_20261011` 영향범위 `financial_data 6,679행`·`cash_flow_data 1,443행`의 정정 여부, (3) 계정 매핑·재작성 기준으로 남은 `MISMATCH 91` 및 `ACCOUNT_UNAVAILABLE 429`의 FnGuide/Naver·원문 대조, (4) C14 UNVERIFIED 해제, (5) 서비스 재시작·KRX 공식행 백필·전략 승격/주문계약 승인. 현재 최신 A6 재작성 비교는 `MATCH_ORIGINAL 3,990 / MATCH_RESTATED 1,237 / ACCOUNT_UNAVAILABLE 429 / MISMATCH 91`이며 모두 read-only다. 사람 승인 전 자동 적용·재시작·정책 완화는 금지한다.
- **2026-10-25 자동 작업 로그:** 이번 세션부터 실행 명령·기준 커밋·산출물 SHA-256·DB 쓰기 여부·사람 승인 경계를 `docs/AUTO_WORK_LOG_20261025.md`에 상세 기록한다. 최신 자동 검증은 관련 테스트 `41 passed`, `git diff --check` 통과, DB·원장 쓰기 0건이다.
- **2026-10-25 A6 자동 triage:** 최신 `MISMATCH 91건`을 필드·차이율별로 세분화했다. `net_income 88건`, `revenue 11건`; 순이익 차이율은 0~1% 23·1~10% 19·10~100% 21·100% 초과 22·비율 없음 3, 매출은 0~1% 2·1~10% 1·100% 초과 8이다. 산출물은 `research_outputs/a6_mismatch_triage_20261025.json`이며 전 행을 사람 검토 대상으로 남겼고 DB·원장 쓰기는 0건이다.
- **2026-10-25 최신 수치 정정:** C15 금액변경 14건의 정본 판정은 최신 산출물 기준 `v3 3 / v4 1 / both_wrong 5 / undetermined 5` 하나로 통일한다. 원장 적용 제외는 `both_wrong 5 + undetermined 5`이며, 과거 `neither 8` 표기는 폐기한다. A6의 과거 `30건 표본·불일치율 70%`는 연결 총 순이익 비교 오류로 폐기하고 전수 재작성 기준 `MISMATCH 91`로 대체한다. A6 외부 대조 및 `ACCOUNT_UNAVAILABLE 429` 계정 분포 dry-run은 `research_outputs/a6_external_alignment_20261025.json`에 기록했다. FnGuide 잔여 284건은 사람 결정이 아니라 `쿼터 대기(자동 재개)`로 이동한다. DB·원장 쓰기 0건.
- **2026-10-25 A6 외부 대조·매퍼 정정:** 기존 `양쪽 모두 불일치 99`는 financial_field_verification에 외부 값이 없어 비교할 수 없었던 결과이므로 폐기한다. 중복 stock-year를 제거한 최신 외부 대조는 92개 고유 키·100개 필드 모두 `external_unavailable`이며, 과거 `financial_source_snapshot` 키별 존재 여부를 함께 산출했다. 비지배지분 계정이 전혀 없는 손익계산서에서만 `ProfitLoss`를 지배주주 순이익으로 허용하는 규칙과 fixture를 추가했다. 최신 단일 실행 A6 전수 결과는 `MATCH_ORIGINAL 3,999 / MATCH_RESTATED 1,246 / ACCOUNT_UNAVAILABLE 409 / MISMATCH 93`이며 DB·원장 쓰기 0건이다. 제품 매출은 행 단위 삭제 없이 종목·연도 C6로 판단하고 있으나 최신 dry-run `58.07%→65.90%, 추가 376·교체 377, double_total 59`는 추가 대조 전 적용하지 않는다.
- **2026-10-25 최신 후속 정정:** A6 최신 수치는 `MATCH_ORIGINAL 4,072 / MATCH_RESTATED 1,252 / ACCOUNT_UNAVAILABLE 309 / MISMATCH 114`이다. 이전 `3,990/1,237/429/91`은 매퍼 보강 전 측정으로 대체한다. `account_candidate_distribution_top20`은 `research_outputs/a6_external_alignment_20261025.json`에 저장했다. `이자수익`·`금융수익` 단독 총매출 매핑은 채택하지 않는다. A6 scope의 `correction_candidates`는 빈 목록이며 003480/2016·001210/2018·000040/2023은 모두 정정 후보에서 제외했다.
- **2026-10-25 제품 매출 작업 상태:** 활성 작업은 없었으므로 read-only dry-run을 직접 재개했다. 숫자 우연 일치 행 삭제를 제거했고 C6는 종목·연도 단위다. 최신 결과는 평가 8,800, 기존 통과 5,110, 새 통과 5,799, 이중합계 보류 59, DB writes 0; 테스트 15 passed다. 이중합계는 원문 행을 삭제하지 않고 보류한다.
- **2026-10-25 제품 파서 회귀 분석 보류:** 56건/27종목, suspect는 진짜 회귀 7건·판단 불가 3건으로 기록했다. 제품 파서는 99.999% 범위 밖이므로 수정·원장 적용을 보류한다. 재개 시 (1) 48건 same-input 후보와 56건의 중복도 확인, (2) 21:19 전후 파서로 현재 입력 12,029개를 재실행한다. 분석 파일은 `research_outputs/product_mix_regression_analysis_20261025.{md,json}`이다. C15 공사계약잔액 정책도 보류(영향 -3,662행·237종목)이며, A6 ProfitLoss fallback 12건은 승인표 `docs/A6_PROFITLOSS_FALLBACK_APPROVAL_20261025.md` 기준 별도 승인 대기다. 제품 후보 624건도 적용하지 않는다.
- 작업 트리 정리 — 보류(인벤토리·계획 문서 참조)
- `scripts/fix/fix_biz_segment_adj_label_20261017.py`, `scripts/fix/fix_s_oil_fy2025_segment_20261017.py`: CLAUDE.md 이력상 적용된 스크립트이나 현재 코드에 DB 쓰기 경로가 남아 있음. 안전 스크립트 묶음 커밋은 보류하고 사용자 판단 대기.
- **2026-10-25 A6 ProfitLoss fallback 적용 완료:** 사용자 승인 `user_approved_20261025_a6_rounding_batch11`에 따라 11건만 drift-check 후 `financial_data`와 `canonical_financial_data`에 반영했다. run_id `a6_profitloss_fallback_20261025T142715Z_bb1a4892`, `data_fix_log.id=1501`, readback 11/11, 동일 명령 재실행 0건. 296640/2022는 보류. 백업 테이블은 `financial_data_backup_a6_profitloss_fallback_20261025`, `canonical_financial_data_backup_a6_profitloss_fallback_20261025`이며 되돌림은 승인표의 11개 키 기준으로 별도 검토한다.
- **2026-10-26 A6 적용 기록 정정:** data_fix_log 1501은 실제 11건 적용, 1502(`...142720Z_40ca4957`)는 7117338 이전 재실행 버그로 실제 변경 0건인데 row_count=11로 남은 역사 기록이다. 삭제·수정하지 않는다. 적용 스크립트는 canonical readback, canonical 누락 fail-closed, 실측 changed row_count를 보강했다.
- **2026-10-26 296640/2022 종결:** DB 2,140,228,828원과 재작성 비교값 2,140,675,053원의 차이 446,225원은 200만원 기준 이내다. `NO_CHANGE_RESTATED_MATCH`로 판정하고 DB·원장 변경 없이 A6 보류를 종결했다.
- **2026-10-26 C13/Q3 작업 기록:** C13 32칸(외화 21·비12월 8·현금흐름 재작성 3)을 기존 잔여 원자료에서 추출해 `research_outputs/c13_residual32_verdicts_20261026.{json,csv}`로 보존했다. 이번 실행은 DB/FnGuide 값과 원인 그룹만 재현했으며 DART rcept·환율/FY 재계산이 없어 32건 모두 `미확정`이다. Q3는 기존 `unit_scale_hold_20261005.json`에서 분기 3 물리 후보 35행을 보존해 `research_outputs/q3_unit_errors_dryrun_20261026.{json,csv}`로 만들었고, DART 배율·분기합 교차검증 전이라 35건 모두 `미확정`이다. 정정 dry-run 적용 대상은 0건이며 DB·원장 쓰기 0건.
- **2026-10-26 C13/Q3 원문 재판정 1차:** 상위 `data_raw/dart_fnltt`를 연결해 C13 32칸 중 원문 계정 연결 12건, `설명된 예외` 4건, `미확정` 28건을 산출했다(계정 매핑·환율/FY/재작성 추가 검증 필요). Q3 35 물리행 중 원문 계정 연결 22행, 정정 후보 0, 미확정 13행이며 분기합·연간 교차검증은 미완료다. 산출물 `research_outputs/c13_residual32_verdicts_20261026.{json,csv}`, `q3_unit_errors_dryrun_20261026.{json,csv}`. DB·원장 쓰기 0건.
- **2026-10-26 C13/Q3 판정 로직 보강 재실행:** C13 외화 원문=DB 동일값을 `DB 오류·원화 미환산`으로 분리하고 `global_macro_data` 평균환율 후보를 계산했다. 최신 결과는 `DB 오류 1 / 설명된 예외 1 / 외부자료 오류 0 / 미확정 30`, 원문 계정 연결 12건이다. Q3는 35 물리행을 필드 단위로 재판정해 `원문 일치 66필드 / 단위오류 후보 0 / 미확정 73필드`; 분기합·연간 교차검증은 추가 작업으로 남았다. 산출물의 `method`에 로직을 기록했고 DB·원장 쓰기 0건이다.
- **가격 99.999% 4차(2026-10-26):** 기준선 `99.991853% (실패 664/8,150,043)`. 14종목 중 13종목은 gap-fill 경계 격리 후 공식 재조정 부재, 084180은 공식 원본 부재다. KRX 공식 보강 204행·잠정 close 357행은 승인 대기이며, 격리 큐 76행은 공식 원본 수신 대기다. 적용기·dry-run·v2 패치는 `scripts/review/apply_price_backfill_krx_20261026.py`, `research_outputs/price_backfill_krx_20261026_dry_run.json`, `research_outputs/price_zero_ohlc_ingestion_guard_20261026_v2.patch`에 있다. DB 쓰기 0건. `collect_kis_ohlcv.py` 미커밋 overlay는 변경·커밋·되돌림하지 않았다.
- **가격 5차(2026-10-26):** KRX 204행과 provisional 959행은 각각 승인 참조가 필요한 dry-run 상태다. 현재 provisional 전체는 16,819행, 10/24 이후 2,730행이다. 204+959 적용 후 예상 미해결은 103행(99.998736%)이며, 99.999%까지 최소 22행 추가 해소가 필요하다. 084180 15행·196490 12행은 공식 원본 부재지만 거래가능 마스터이므로 자동 예외 처리하지 않는다. DB 쓰기 0건.
- **가격 6차(2026-10-26):** 승인 적용 완료. KRX 204행 중 5행 적용·199행 gate 보류(`data_fix_log=1506`), provisional 959행 적용(`data_fix_log=1507`), 두 번째 실행은 변경·추가 로그 0건이다. provisional 공식 불일치는 전수 0행이며 현재 marker 3,165행이다. 자동 KRX 확정 정정 경로는 코드에 반영했지만 재시작하지 않았다. 남은 302행(199 gate 보류·27 공식 원본 부재·76 격리), 예상 99.996294%.
- **2026-10-26 C13 외화·누적 오류 확정 1차:** USD 환율은 `KR_USD_KRW` 직접 사용으로 명시했다. 900340/2026Q2는 CNY 원문값과 DB가 동일해 `DB 오류·원화 미환산`으로 정정 dry-run 후보가 됐고, 3개월 환산 후보는 13,722,699,971원이다. 900120/2026Q3·900310/2025Q3·900070/2025Q3는 원문 누적값과 DB 규모가 누적 저장 후보로 확인되어 dry-run 목록에 기록했다(환율·직전 누적값의 전체 세부 계산은 후속 보강). 9·95xxxx Q2/Q3 순이익 DB/FnGuide 2배 이상 스캔은 4행이다. 적용은 하지 않았다.
- **2026-10-26 C13 공식 환산 재계산:** `convert_foreign_currency_20261003.py`의 `rates()/end()`를 재사용하도록 정정 dry-run을 갱신했다. 공식 기준은 ECOS 731Y001 매매기준율이며 CF 누적·3개월 모두 기말환율이다. 900340 Q2는 원화 미환산 오류, 900310·900070 Q3는 누적 저장 오류 후보로 확정했다. 900120 Q3는 Q2 원문 부재로 DB Q1+Q2 fallback 계산이 필요해 후보로 남겼다. 4건 모두 approval_ref `user_approved_20261026_c13_fx_batch`로 적용 대기이며 실제 적용은 하지 않았다.
# 2026-10-26 가격 7차 실측 및 경계 백필

- overlap 경계 검증 후 KRX 공식 199행을 `price_backfill_krx_20261026_20261026_204602`으로 적용했다. `data_fix_log.id=1508`, backup 199행, readback 199/199이며 즉시 재실행은 planned/changed/log 모두 0건이다. 앞선 5행(`id=1506`)과 합쳐 승인된 KRX 204행은 모두 반영됐다.
- 현재 read-only 재계산은 분모 8,150,043·실패 42행·통과율 **99.999484665%**로 99.999% 기준(81행 이하)을 충족한다. 실패는 거래중 최신성 미달 27행(084180 15·196490 12)과 격리 불일치 15키다. 15키의 현재 출처는 KRX 공식이 아닌 `kis_itemchart_adjusted_0` 11·`market_price_api` 4이므로 boundary76 승인으로 자동 적용하지 않고 보류한다.
- 084180·196490은 `security_master_history.is_tradable=1`인 보통주이고 공식 원본이 없으므로 거래정지·상폐 예외로 승격하지 않았다. 산출물: `research_outputs/price_stage7_20261026.json`.
- `data_fix_log` sequence 지연은 과거 스크립트의 명시적 `id=MAX(id)+1` 삽입(`scripts/data_contract_audit_20260925.py:333`, `scripts/refresh_stock_universe_price_fields_20260926.py:44`)이 원인이다. 현재 적용기는 INSERT 전 `setval`을 수행한다. provisional 자동 정정 코드는 반영됐지만 서비스 재시작 전에는 운영 스케줄러에 적용되지 않는다. `collect_kis_ohlcv.py` 미커밋 overlay는 변경·커밋·되돌림하지 않았다.
- **2026-10-26 가격 유지 장치:** 8000은 `com.stock-dashboard.local`이 실행하는 `/Volumes/Realtek_NVME/stock_dashboard/runtime` 백엔드이며 scheduler는 이 프로세스에서 돈다. 8011은 별도 CEO Briefing 백엔드(`/Volumes/Realtek_NVME/AI System/codex/ceo-briefing-platform/backend`)라 이번 변경 대상이 아니다. 재시작 절차는 `bash scripts/safe_restart_backend.sh` → `lsof -nP -iTCP:8000 -sTCP:LISTEN` → `/api/health`/로그 확인이며, 실패 시 launchd KeepAlive가 복구한다. 이번에는 재시작하지 않았다.
- 갱신 중단 재발 방지를 위해 `scripts/check_and_backfill_daily_coverage.py`가 Naver 후보를 최근 KRX 공식 유효행 overlap과 함께 `gate_price_batch`에 전달하도록 보강했다. overlap 부재·불일치는 격리하고, 동일 키 재실행은 기존 행 때문에 재적용하지 않는다. 신규 테스트 3개 포함 관련 테스트 10개 통과.
- 일일 가격지표 스크립트 `scripts/review/record_price_quality_metric_daily_20261026.py`를 추가했고 오늘 `data_quality_metrics_daily`에 가격 지표 1행을 INSERT했다. 재실행은 0건이다. scheduler에 20:00 코드 등록을 추가했으나 재시작 전에는 운영 반영되지 않는다. 지표는 99.999484665%(실패 42=원본 없음 27+경계 불일치 15)다.
- 재시작 전 provisional 재발 위험: 현재 42행에서 99.999% 허용 상한 81행까지 여유는 39행이다. 과거 959행 정정 중 close 불일치 357행(37.226%)을 임시 추정률로 적용하면 하루 provisional 약 2,730행에서 약 1,016행이 다시 실패할 수 있어, 자동 정정이 작동하지 않는 다음 거래일에 목표 아래로 떨어질 수 있다. 이는 보수적 사전경보이며 재시작 전 실측 확정값이 아니다.
- **2026-10-27 재무 1순위 이관 기록:** Q3 단위 오류 35행과 C13 비12월 결산 8칸을 세션 ①로 이관해 read-only 재감사했다. Q3는 `MATCH 112 / MISMATCH 3 / UNIT_SCALE 1 / ACCOUNT_UNAVAILABLE 23`, C13은 `FISCAL_PERIOD_BASIS 4 / UNRESOLVED 4`다. 새 산출물과 dry-run 계획은 `research_outputs/q3_unit_errors_reaudit_20261027.{json,csv}`, `c13_nondec_reaudit_20261027.{json,csv}`, `q3_c13_correction_exception_dryrun_20261027.json`이며 DB·원장 쓰기 0건이다. Q3 정정 4개 필드와 C13 미확정 4칸은 사용자 승인·추가 계정 확인 대기다. 세션 ②의 범위는 외화 작업으로 유지한다.
- **가격 여유 감사(2026-10-27):** 27행은 공식 거래일 캘린더로 재현했고 084180·196490에 DART 거래정지/상장폐지·정리매매 근거가 있어 설명된 예외 후보로 정리했지만, `is_tradable=1`이라 자동 승격하지 않는다. stage7의 15키 요약은 현재 quarantine 재구성 142키(KIS 124·시장 API 18)와 불일치한다. 최신 본테이블 대조는 없음 30·KRX 불일치 64·일치 46·KRX 없음 2이며, 지표는 실패 121행·통과율 99.998515345%로 재계산됐다. 산출물 `research_outputs/price_margin_audit_20261027.{json,csv}`. 가격 지표는 실패 61행부터 경고한다.
- **가격 99.999% 회복(2026-10-27):** 본테이블-대-KRX 기준으로 실제 누락 30행 중 29행을 승인 적용하고 203400 1행은 거래정지 0원 표식으로 gate 보류했다. 084180 15행은 DART 근거 `20260916900675`로 `TRADING_HALT` 예외 등록했다. 최신 지표는 실패 13행(196490 12 + 203400 1), 통과율 99.999840492%이며 경고 임계값 60행 미만이다. KRX 경계 run/log는 `price_boundary_krx_20261027_20261026_222739`/1596, 예외 run/log는 `price_trading_halt_084180_20261027_20261026_222910`/1597이다. 196490은 10/07 이후 KIS 원본도 없어 실패 유지한다.
- **가격 마스터 상태 정합성(2026-10-26, read-only):** 이전 64행 오집계는 quarantine↔KRX 비교값을 main↔KRX로 잘못 해석한 것이다. 최신 본테이블 기준 139 일치·1 없음(203400)·2 KRX 없음·불일치 0. 203400은 승인된 OHLC 0 거래정지 정책 적합성 dry-run만 완료했으며 등록 승인 대기다. 504종목 DART 상태 분류 산출물은 `research_outputs/tradable_status_reconcile_20261027.{json,csv}`이며 DB·마스터 변경은 없다. 다음 거래일 18:00 provisional 자동정정, 20:00 가격지표 행/경고 결과는 아직 실행 전이다.
- **203400 적용·DART 재수집 진행:** 203400은 승인 적용 완료(`data_fix_log.id=1598`, readback 1/1, 재실행 0건). DART 2021~22 재수집은 2,941 후보 중 현재 41건을 처리했고 모두 013, 오류 0건이다. 관리 세션이 `research_outputs/dart_missing_2021_2022_20261027/`의 state/progress에 이어서 기록한다. 504종목 상태 반영은 패치 초안과 영향 집계까지만 완료했으며, 마스터/후보/보유 원장 적용은 별도 승인 대기다.
- **DART 재수집 중단·목록 재정의:** 실제 중단 state는 214건 처리·전부 `NO_DATA_013`이다. effective_fs·로컬 FS·금융업 재분류 후 `LOCAL_EXISTS_OTHER_FS 2,598 / FINANCIAL_SECTOR 88 / PRE_LISTING 260 / 진짜 수집 후보 255`가 됐다. 표본 20건도 자료 0건·013 20건·오류 0건이어서 전체 재개하지 않는다. 세션 B는 `reclassified.json`을 내부 검사 대상 기준으로 사용해야 한다.
- **거래 상태 구간 적용 대기:** `_load_dart_status_intervals()`와 영향 시뮬레이션은 완료했으나 마스터·스크리너·가상매매에는 아직 적용하지 않았다. `is_tradable 1→0` 164종목, 후보 6종목, 활성 paper 보유 3종목, 과거 체결 125건이다. 승인 문서 `docs/MASTER_STATUS_DART_APPROVAL_20261027.md` 확인 후에만 DDL/마이그레이션을 진행한다.
- **거래 상태 기준 정정:** 공시 우선 결과는 무효다. KRX 공식 시세 우선 재계산은 `TRADING 389 / HALTED 65 / DELISTED 21 / LIQUIDATION_TRADING 29`, `is_tradable 1→0` 86종목이며 후보·보유·과거 체결 영향은 0건이다. 승인 문서를 KRX 우선 기준으로 갱신했으며 마스터/원장에는 적용하지 않았다.
- **종목 마스터 거래 상태 적용 완료:** 사용자 승인 `user_approved_20261027_master_tradable86`으로 상태 구간 504행, HALTED/DELISTED 86건의 마스터 정정, 원본 백업·readback·data_fix_log를 완료했다. LIQUIDATION_TRADING 29건은 신규 매수만 차단한다. KRX 수집 후 일일 재평가 훅은 코드에 반영됐고 다음 재시작부터 운영 적용된다.
- **2026-10-29 Q3 자동 입력 경로 정비:** `data_collector`가 CFS 수집에 성공하면 OFS를 요청하지 않고, CF는 legacy 경로만 사용하도록 정비한다. `--with-ofs` 기본값은 OFF로 유지한다. 담당 세션A, 목표일 2026-11-10. 상태: 진행 대기.
- **2026-10-30 06:52 후 보존성 점검:** 공식 측정 완료 후 세션C의 `check_fix_retention_20261030.py`를 세션C 보고에 기재된 명령으로 실행하고, `OVERWRITTEN` 칸 수를 보고한다. 담당 세션1/세션C, 상태: 실행 대기.
- **2026-10-30 아침 보존성 점검 명령 확정:** `cd /Volumes/Realtek_NVME/stock_dashboard/runtime && venv/bin/python scripts/review/check_fix_retention_20261030.py --output research_outputs/fix_retention_after_morning_20261030.json`을 실행한다. `유지 / SUPERSEDED_BY_APPROVED / OVERWRITTEN` 수를 보고하고, `OVERWRITTEN > 0`이면 해당 칸·현재 `data_source`·덮은 경로를 함께 기록한다.
- **다음 백엔드 재시작 반영 목록 추가:** 세션A `c03ca44`, `ea94311` 및 세션B `7b323a4`, `4354ace`를 다음 승인된 백엔드 재시작 시 반영 대상으로 포함한다. 재시작 전 HEAD·커밋 포함 여부를 확인하고, 승인 없는 재시작은 하지 않는다.
- **api_rate_limiter 호출처별 사용량:** 계측·요약 CLI 있음(2026-11-17). `scripts/ops/api_caller_audit_summary.py`가 `research_outputs/api_caller_audit/*.jsonl`을 읽어 API·호출 지점·DART quota key별 건수와 첫/마지막 시각, malformed 라인 수를 요약한다. 남은 한계: 코드 반영은 프로세스 재시작 전까지 운영 서버에 적용되지 않으며, 기본 caller는 실행 파일명이 아니라 호출 지점(`module:function`)이다. 검증: `python scripts/ops/api_caller_audit_summary.py --days 1 --json` 및 `pytest -q tests/test_api_caller_audit_20261117.py`.
- **ETF·특수 코드 잠정 가격 잔류:** 공식 보강 대상에서 제외되어 잠정값으로 남은 행(예: 2026-10-28 810행)은 공식 원천(KRX ETF 일별) 확인이 필요하다. 담당 세션1, 우선순위 낮음. 상태: 확인 대기.

### 2026-10-31 세션1 후속 인수인계

- **작업 일지 외부 링크 인증 결정 대기:** Cloudflare tunnel 설정에 `newsinfo.cloud`가 있으나 공개 노출·인증 상태가 확인되지 않았다. 작업 일지 Telegram 보고에는 외부 URL을 사용하지 않으며, Cloudflare Access 등 인증 도입 여부는 사용자 결정 대기다.

- **구 PIT 매일 재구축:** `financial_facts_pit_legacy_20261030`은 새 PIT 완료 전에도 `scripts/review/reconstruct_pit_dryrun_20261030.py`의 명시적 snapshot boundary·파일 hash manifest·독립 watermark evidence를 먼저 통과해야 하며, 기본 경로는 DB/레거시 행/운영 상태를 쓰지 않는다. 입력 hash·경계가 바뀌면 resume을 거부하고, 새 PIT가 `complete`이면 `new_pit_complete` clean stop, 아니면 `resume_required`다. apply는 별도 게이트로 유지한다. 담당 세션B, 우선순위 중간. 상태: 계약 구현·실행 대기.
- **교차 검증 추가:** D&A(FnGuide↔DART 주석/XBRL), 주식 수(KRX↔DART↔KIS), 거래소 공시(화면 원천↔DART)를 교차 검증한다. 담당 세션A, 상태: 대기.
- **EPS·PER 정의 확정:** EPS·PER 정의를 고정하고 월 1회 동일 기준 사이트 비교를 수행한다. 담당 세션B, 상태: 대기.
- **DART 확장 승인:** `user_approved_20261031_dart_extend`. 현황은 CB/BW·유증·내부자·거래소공시·관리종목이 있음/부분, 감사의견·감사인 변경·소송/횡령·타법인 출자는 없음. 순서는 교차검증 측정 → 위험신호 → 자사주 → CB/BW 조건 → 지분변동 → 임원보수·출자다. 담당 세션A.
- **DART 추가·연동:** 지분 변동(내부자·5%·최대주주), 주주환원(자사주·배당), 위험 신호(감사의견·감사인 변경·소송·횡령·관리종목), 사람(임원·보수·직원), 출자(타법인)를 공시와 연동한다. 담당 세션A, 상태: 순서 대기.
- **기존 공시 데이터 구조화 재검증:** 내부자·5%·자사주·감사의견·CB/BW·유증 데이터를 DART 구조화 API로 재검증한다. 담당 세션A, 상태: 대기.
- **자금·희석 정보 화면 표시:** 기존 지시의 프론트 표시 이행 여부를 확인한다. 담당 세션A, 상태: 대기.
- **DART 수집·보호 커밋:** 세션A `ba56b8a`(write_protection의 `dart_capex_ppe` 표시), `2277fbd`, `86bc8c2`, `56ca285`, `f16abfa`를 다음 재시작 반영 대기 목록에 둔다. 세션B `bcb2228`(공유 api_limiter 한도 차단 수정, `f16abfa` 회귀)도 함께 반영한다. 재시작 후 `api_limiter.status()["DART"].key_counts["UNASSIGNED"] == 0`, `api_limiter.status()["FNGUIDE"].count_today` 및 공유 한도 차단 동작을 확인한다.
- **KIS·키움 일별 4종:** `ka10008` 전 종목 1일치 수집은 완료했으며 `ka10013` 20종목 smoke를 완료했다. `ka10051`·`ka10059` 파생은 후속 구현 대기.
- **Brian_RAG MPS 크래시:** 담당 세션A, 원인·복구 경로 조사 대기.
- **PIT 완성·백테스트 현실성·전략 재계산:** PIT 완성, 현실성 수정, 전략 45개 재계산은 선행 수정 후 진행한다.
- **다음 백엔드 재시작 반영 대기:** 세션B `492a253`(signal_engine TTM 동일 basis) 및 선행 커밋 `cad7069`(`data_contract_audit_20260925.py`, `add_valuation_history_per_ttm_20260925.py`)을 다음 승인된 재시작 때 반영한다.
- **다음 백엔드 재시작 반영 대기:** 세션F `a6bc28f`(읽기 전용 작업 일지 API). 재시작 후 `/api/worklog/dates`, `/api/worklog/{date}` 200을 확인하고 프론트 빌드 반영 여부를 점검한다.
# 2026-11-07 — 검증 불가 분류(Open Item)

# 2026-11-10 — 오케스트레이터 단일 감독 후속

- **상태: 후속 과제 / 세션B.** `parallel_supervisor.run()`은 `logs/supervisor.lock`의 단일 프로세스 락을 먼저 획득한 뒤에만 `main()`을 순차 실행한다. 따라서 `recover_orphans`의 `supervisor_pid <= 1` 판정은 단일 감독·순차 실행 불변식에서만 유효하다. 후속으로 supervisor/worker heartbeat 기반 생존 판정으로 교체한다. 운영 락 파일은 시험에서 생성하지 않는다.

- **상태: OPEN / 담당: 세션1.** 구조적으로 검증 출처가 없는 칸은 `UNVERIFIABLE_DART_013`, `UNVERIFIABLE_FOREIGN_UNIT`, `UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED`로 별도 분류한다. `financial_field_exception`과 섞지 않으며 독립 KPI(손익·재무상태/현금흐름/CapEx, 고정분모)의 분모에서 제외하고 `검증 불가`로 별도 보고한다. 해결 또는 설명된 예외로 세지 않는다.
- 근거·dry-run: `research_outputs/unverifiable_category_design_20261107.json`. 첫 후보는 DART 013 관측 27건 중 원문·다른 보고서 유형 부재가 확인된 보고서 단위 22건, 해외상장 `unit_unverified` 6칸이며, B-36/B-39 계정 미공시 원천 155칸은 원문 계정 목록 증거가 없어 등록 후보로 확정하지 않았다.
- 재확인 방법: DART 013 재조회와 다른 보고서 유형 재확인, 해외 원문 `currency`·`unit` 확정, 원문 파일의 계정 목록 보강 후 칸 단위 증거가 완성된 경우에만 재판정한다. 테이블 생성·등록은 합의 후다.

# CapEx 미해결 칸 재검증 대기 (2026-11-10)

- **범위·근거:** 최신 고정분모 dry-run `research_outputs/kpi_claude_check_20261110_postf33_baseline_dryrun.json`의 독립 합계는 89,791칸, 확정 89,276칸, 실제 미해소 97칸이다. CapEx 자체는 6,077칸 중 실제 미해소 96칸이며, 나머지 1칸은 손익·재무상태다. 이 항목의 종목군 분류는 세션 인수인계 기준 KOSDAQ 76 / KOSPI 21로 유지한다.
- **본문 추출 필요·원문 부족(약 15~20칸):** F-26 원문 부족 15칸 및 F-29/A-166 산출 불가 칸을 포함한다. 문서 추출기 정확도 산출물은 훈련 `56.25%`(`research_outputs/session1_capex_doc_extractor_accuracy_20261110.json`)와 홀드아웃 `25.0%`(`research_outputs/session1_capex_doc_extractor_holdout_20261110.json`)이며, 표의 연결·별도 범위 불명확, 행 선택, 표 추출 실패가 남아 있다. 95% 이상 새 홀드아웃 또는 XBRL 원문 확보 뒤 재검증한다.
- **원인 불명 불일치(약 30칸):** 065650 하이퍼코퍼레이션, 020400 대동금속, 9xxxxx 외화 종목 및 기타 칸이다. C-124 부분집합 과적합, C-125 단일 계정 과적합·재무활동 계정 혼입, F-34 줄 단위 판정 불가, F-35 DB NULL 기준 누계 비교 설계 오류는 폐기된 설명으로 기록한다. 020400 2026 Q1은 FnGuide가 공구와기구 67.0M을 제외하지만 상반기 누계는 일치하는 관찰을 보존한다.
- **078930 GS 7칸:** 합산 계정만 있고 PP&E 단독 줄이 없다. 사용자 결정(11-10)에 따라 검증 불가로 분리하지 않고 Open Item으로 유지하며, D 판정 1-117의 증거 정정을 기다린다. 근거 파일은 세션1 계정 미공시·본문 확인 산출물이다.
- **095570 AJ네트웍스:** 2026 Q1 CFS·OFS의 파렛트렌탈자산 취득 가산 의심은 A-169에서 계속 확인한다. 정책 변경은 D·Claude 합의 없이는 하지 않는다.
- **950220 네오이뮨텍:** 외화 환산 기준(CF 기말환율 대 평균환율)은 F-31 기준으로 재검증한다.
- **072770 멤레이비티:** 연간 정정공시 원문 확인 전에는 값 변경이나 예외 등록을 하지 않는다.
- **공통 재검증 방법:** 각 칸의 고정분모 키를 DB `financial_field_baseline` 및 `kpi_unresolved_keys`의 areas에서 다시 고정하고, 실제 DART 원문·ledger_reader 행 선택·FnGuide 원천을 독립 대조한다. **하지 말 것:** 부분집합 합 맞추기로 설명을 만들거나, 본문·원문 부족 칸을 `financial_field_unverifiable` 등록으로 넘기지 않는다.

# 2026-11-07 — 세션C 후속 Open Items

- **상태: OPEN / 담당: 세션1.** 비12월 결산 종목 KPI 분모 제외(사용자 결정 2026-11-07, `8700667`). 세션1 산출물 `research_outputs/session1_fiscal_scope_20261107.json` 기준 제외 칸은 손익·재무상태 64, 현금흐름 30, CapEx 64이며, 결산월 UNKNOWN 종목은 2,761개다. UNKNOWN 종목은 DART 기업개황 `acc_mt` 일괄 조회(종목당 1회) 후 결산월을 확정하고 KPI 범위를 재산출한다. 현재 산출물의 non-December 제외 후 잔여는 손익·재무상태 37, 현금흐름 9, CapEx 377이며, 완료로 간주하지 않는다.
- **상태: 배치 안전화 완료 / 운영 적용 대기 (2026-11-17, 읽기 전용).** `scripts/review/fetch_fiscal_month_acc_mt_20261107.py`는 `--limit`(이번 실행의 신규 체크포인트 상한, 기본 100)·`--offset`(정렬된 대상의 고정 시작 위치)으로 제한되며, 같은 명령을 다시 실행하면 `SAVED`/`NO_DATA_013` 대상은 재호출하지 않고 다음 미처리 대상부터 이어간다. 요약 `next_offset`은 재시도 가능한 레코드가 있으면 그 위치를 가리키므로 그 지점부터 재개하면 transient 대상이 누락되지 않는다. 레거시 체크포인트의 `SAVED` 행에 1~12 밖 `acc_mt`가 있거나, `corp_code`가 없어도 현재 corp map으로 issuer를 복원해 성공 이력 중복 호출을 막는다. 대상은 `stock_code`로 중복 제거·정렬하고, 우선주/전환주는 보통주 corp code로 묶어 issuer당 1회만 호출한다. 대표 issuer가 실패한 상태를 `DUPLICATE_CORP`로 오인하지 않으며, 대표 성공 전 중복행은 성공으로 닫지 않는다. corp code 누락·모호, `acc_mt` 누락·비정상(1~12 밖), malformed JSON, DART 오류는 월을 추정하지 않고 `CORP_CODE_MISSING`/`CORP_CODE_AMBIGUOUS`/`INVALID_ACC_MT`/`INVALID_RESPONSE`/`DART_ERROR`로 fail-closed 기록한다. limiter 거부와 transporter 재시도 소진은 `LIMITER_BLOCKED`/`TRANSIENT_EXHAUSTED`로 기록하고 DB 쓰기는 0이다. 체크포인트 append는 `flush`+`fsync` 후 마지막 개행을 보정하며, 입력 fixture의 실제 `__main__` CLI, resume, preferred/common, malformed/missing `acc_mt`, limiter refusal, fully-checkpointed no-op, zero DB writes를 포함한 focused tests 21 passed. 정확한 dry-run: `python3 scripts/review/fetch_fiscal_month_acc_mt_20261107.py --limit 100 --offset 0 --output research_outputs/fiscal_month_acc_mt_20261107.jsonl`. 다음 단계는 산출물 검토 후 **별도 승인** 하에 `apply_fiscal_month_config_20261107.py <candidate.json> --candidate-hash <approved_sha256> --approval-ref <approval> --apply`를 실행하는 것이며, 이번 슬라이스에서는 apply/config write/collection/restart를 하지 않았다.
- **상태: 구현 완료·운영 적용 대기 / 담당: 세션C·세션1.** C-50은 `scripts/ops/legacy_dart_recollect.py`의 `normalize_quarterly_cashflows()`·`update_cf_quarter()`를 통해 matching DART Q1/H1/9M 원문만 CFS/OFS 독립 분기 키로 게이트 후 계획/적재한다. 직전 YTD가 없는 Q2/Q3는 생략하고 Q4는 명시적 분기 원문만 허용하며 연간→분기 fallback·값 추정을 하지 않는다. `tests/test_legacy_dart_recollect_quarterly_cf_20261117.py` 5 passed: Q1~Q4 shape, CFS/OFS 독립, source absence, rerun idempotency, gate rejection, dry-run zero writes, public `process_stock_year()` path. Production collection/apply remains separately gated; no DB write/restart was performed.

# 2026-11-07 — KPI·원장·수집 결정 및 발견 정리

- **상태: 보류 / 담당: 세션1.** 결산월 조회 완료: 12월 2,748 / 비12월 1(0030R0, 리츠 제외) / 우선주 실패 12(보통주 따름). 설정 쓰기 보류.

- **상태: 결정 완료 / 적용 상태는 각 항목별로 별도 확인.** 사용자 KPI 결정: 외화 종목은 DB–FnGuide 차이가 `±0.5%` 이내이고 절대차가 200만원 이내면 확정한다(`8e602bc`, D APPROVE). 비12월 결산 종목은 KPI 분모에서 제외한다(`8700667`, `e81bb43`, D APPROVE). 결산월 UNKNOWN 2,761종목은 DART 기업개황 `acc_mt` 일괄 조회가 진행 중이며 완료로 기록하지 않는다. 근거: `research_outputs/session1_fiscal_scope_20261107.json`.
- **상태: 기록 완료 / 재발 방지 확인은 계속.** 거짓 확정 55칸은 `a19aa61` 및 `cd5010b` 경위로 기록되었고, 최종 분해는 0.5% 기준 확정 53칸과 `FX_BASIS` 2칸이다. 근거 산출물은 해당 커밋의 KPI residual/fx dry-run 산출물이다.
- **상태: OPEN / 보호 범위 검토 중.** 되돌림 보호 근거는 `81d2b22`(write_protection scope), `f9d2924`(refill_capex), `2cc818b`(`INSERT OR REPLACE` 중복 생성 원인 차단), `86d2101`(FnGuide CapEx 쓰기 차단), `b82581b`(Q2 백필)이다. `research_outputs/pending_patch_fnguide_collector_cf_q_da_20261107.patch`는 FnGuide가 CF 3개월치·D&A를 원장에 쓰는 미승인 변경으로 출처와 적용 여부가 확정되지 않아 OPEN으로 유지한다.
- **상태: OPEN / 완전 중복 정리 승인 대기.** 사업 키(`stock_code, year, quarter, is_annual, report_type`) 기준 진짜 중복은 `financial_data` 424그룹, `cash_flow_data` 9,421그룹이다. 원인 후보는 `db_compat`의 `INSERT OR REPLACE` 변환 경로이며, 완전 중복 정리는 별도 승인 전까지 금지한다. C-61 재측정에서 KPI 확정 칸 중 화면값이 FnGuide와 200만원 초과인 칸은 0칸이었다. 근거: `research_outputs/sessionC_screen_dup_impact_20261107.json`, 커밋 `07424db`.
- **상태: 적용 진행 중.** approvals `#74` CF 5칸 D-1 예외 및 `#75` CapEx 215칸 R-CIP 정정은 승인 범위에 기록되어 있다. 세션 B의 실제 적용 결과 수치는 B 보고 후 채운다. 현재 이 문서에는 적용 완료로 기록하지 않는다.
- **상태: OPEN / 수집 대기.** `research_outputs/fetch_request_consolidated_20261107.json`에 로컬 누락 183파일, 영향 KPI 키 129개, 상장 전 의심 41파일이 정리되어 세션1에 전달되었다. 파일 존재 대조와 상장일 근거만 기록했으며 수집·원장 반영은 별도 승인 대상이다. 근거 커밋 `095664b`, 테스트 보완 `2d35575`.
- **상태: OPEN / 세션 A 구축 중.** 검증 불가 표 v5는 세션 A가 구축 중이며, `research_outputs/unverifiable_category_design_20261107.json`의 별도 분류 원칙을 따른다. `financial_field_exception`에 등록하거나 KPI 해결로 세지 않는다.
- **상태: OPEN / 재조회 진행 중.** 주요사항보고서·기업행위 factor는 A안 재조회 59건이 진행 중이다. `factor_wrong` 156칸은 공시 원문·계수 방향 검증 전까지 수정하지 않는다. 근거: `research_outputs/c1_factor_residual_audit_v2_20261107.json` 및 후속 C-45 재조회 작업. 승인·적용은 하지 않았다.
- **상태: OPEN / C안 대기.** 기업행위 factor 보류 복합 사건 18건은 같은 거래정지 기간에 감자·증자·출자전환·차등감자 등 여러 사건과 복수 비율이 겹쳐 단일 factor로 확정하지 않았다. 사건별 factor 곱과 증자 조정이 필요하며 재무 KPI와 무관하고 수정주가에만 영향을 준다. 근거: `research_outputs/sessionC_c45e_held18_20261107.json`, C안(사건 직전·직후 정기보고서 발행주식 총수+가격 불연속) 결과 대기.
- **상태: ✅ 해결(2026-11-17, code/tests/docs only).** `register_explained_exceptions_20261009.py`의 `--apply`는 authoritative `agent_bus.db.approvals`를 SQLite `mode=ro`로 열고 `approval_ref` exact match의 `id DESC LIMIT 1` 최신 decision이 `approve`인 경우에만 진행한다. unknown/missing/unapproved/expired/superseded/malformed ref는 fail-closed이며 dry-run은 approval ref 없이도 read-only로 유지된다. 재검증(읽기 전용) 명령: `python3 -m pytest -q tests/test_register_explained_exceptions_approval_gate_20261117.py tests/test_register_explained_exceptions_20261009.py`; `--apply`는 실행하지 않았다.
- **상태: OPEN / 재확인 대기.** 검증 불가 2칸(FX_BASIS: 900310 2025 Q4 CFS net_income·revenue)은 새 원천 또는 FnGuide 환산 방식이 확인되면 재검사한다. 사용자 결정 2026-11-07(나), approvals #83 적용.
- **상태: OPEN / 원인 불명.** 900250 2025 Q4 및 008700 2025 Q4 CFS net_income은 직접 방식·D-6·평균 환율 모두 재현되지 않고 FnGuide와도 0.5% 밖이다. 재확인 조건은 DB 적재 run 추적 또는 정정공시 수집이다. 손익·재무상태 독립 KPI 잔여로 유지한다.
- **상태: OPEN / 세션 A 대기.** CapEx 값 있음 70칸은 `kpi_residual_keys_v4_20261107.json` 기준으로 지정됐으나, 세션 B R-CIP full ledger scan이 per-cell 정책값을 제공하지 않아 원문 재계산·후보 dry-run 전원 보류 중이다. 세션 B가 운영 추출기+R-CIP 행별 산출물을 제공하면 재검사한다.
- **상태: OPEN / 담당: 세션1·세션C.** C 중복 2,218그룹은 화면 품질 이슈이며 KPI 영향 0으로 측정됐다. 필드별 DART 원문 병합이 필요하고, B 중복 병합은 canonical 컬럼 확정 후 dry-run한다.
- **상태: OPEN / 정정 보류.** 049630 2026 Q2 CFS CapEx는 DB 오류가 확실하지만 1분기 건설중인자산 음수(-6,866,115)의 부호 해석에 따라 계산값이 달라 정정하지 않는다. 원문 부호 해석 또는 정정공시 확인 후 재검사한다.
- **상태: OPEN / 세션1 확인 대기.** CapEx SOURCE_INCONSISTENT 36칸은 같은 기간 DART list.json의 기재정정 여부를 확인해야 한다. 요청 목록: `research_outputs/sessionA_source_inconsistent36_request_20261108.json`.
- **상태: 철회.** `unverifiable_capex_null70_20261108_v1`의 DART_013 13칸 요청은 승인 #88(`unverifiable_dart013_20261108_v2`)과 중복되어 철회했다. 이후 신규 검증 불가 요청은 approvals 및 기존 등록 표와 키 집합을 먼저 대조한다.
- **상태: 적용 완료 / 재확인 대기.** DART_013 13칸(상장 전 기간)을 승인 #88로 `financial_field_unverifiable`에 등록했다. `DART_013`, 화면 라벨 `DART 공시 없음`; 새 원문 또는 비교 가능한 후속 기간 자료가 생기면 재검사한다. 근거: `unverifiable_register_20261108_220303_07fa3a5d95`.
- **KPI 해석 주석 / 외화 유지 칸.** 외화 24종목 확정 칸 중 51칸(손익·재무상태 29 / 현금흐름 20 / CapEx 2)은 DB가 FnGuide와 1만원 이내이고 DART 원문 정책값과는 0.5% 초과 차이다. 출처는 `fnguide_basis`·`fx_cells_20261011_insert`·`fnguide_sub_fx` 등이며, `user_policy_20261028_fx_fnguide_match`에 따라 유지한다. 다만 독립 검증이 아니므로 KPI 보고에서 별도 표기한다. 근거: `research_outputs/sessionD_confirmed_sample_audit_20261108.json` 및 D 보충 결과.
- **독립 표본 감사.** 원문이 있는 확정 칸 58칸 중 55칸이 일치했고, 위 외화 유형은 3칸이었다. 원화 순환 의심은 0칸이며, #75 표본은 10/10 일치했다.
> 2026-11-14 현금흐름 경로 감사(정정): `docs/CASHFLOW_WRITE_PATHS_20261114.md`는 `54092e3` 기준 분류(정기 실행 A 3개 + FnGuide 수집기 / 수동 승인형 B / 기본 실행이 쓰기인 C 4개 미확인)를 따른다. `c8ffc4e`가 이 문서를 'A=0, 보강 필요'로 덮어썼으나 `scheduler.py:1102·2408·4778`이 세 파일을 정기 호출하므로 A 판정이 맞고 되돌렸다. `collect_dart_cashflow_batch.py`의 `--refill-cash`(UPDATE cash_end)는 `safe_update`를 거치도록 수정했고(`0b9a6fc`), 호출처 없는 `check_financial_integrity.fnguide_fill_cashflow`는 실행 시 거부하도록 비활성화했으며, 00:30 정기 `scripts/ops/legacy_dart_recollect.update_cf_annual`에는 `gate_cashflow_row`를 적용했다. 남은 미확인 C: `migrate_datasource.py`(일회성 마킹), `scripts/convert_cf_cumulative_to_quarterly.py`(`run_cf_conversion_after_fnguide.sh`가 `--years 2015-2025`로 호출, 백업 후 전체 변환) — 수동 실행군이며 정기 호출처는 확인하지 못했다. 국내종목 분석 탭: 078930은 `financial-table` CFS 요청이 OFS와 같은 값을 반환(연결 라벨 아래 별도 수치 표시 가능)하므로 데이터 세션 확정 대기.
> 2026-11-17 후속 정정: 이 문단의 "남은 미확인 C"는 해소됐다. 네 진입점 모두 read-only/dry-run 기본 + `--apply --approval-ref` + `gate_cashflow_row` 경계로 바뀌었고, 상세 인벤토리·검증 명령·별도 승인 운영 절차는 `docs/CASHFLOW_WRITE_PATHS_20261114.md` 2026-11-17 섹션과 이 문서 상단 항목을 따른다.

## Stock Info 화면 작동 불량 점검 (2026-11-19 사용자 보고)

- 상태: 부분 해결 / 잔여 라우트·미식별 오류 확인 필요. 사용자 보고 및 전체 Stock Info 탭 점검 결과를 이 섹션에서 관리한다.
  1. 섹터 로테이션 > 미국 리더종목 — fixed (`6a4357d`).
  2. 섹터 로테이션 > RS 히스토리 — fixed (`6a4357d`).
  3. ETF 자금 > ETF 편입액·증감액 — fixed 비교로직 (`01cf6b3`).
  4. 11-18/11-19 ETF 수집 — 11-20 22:32 ETF수집점검 healthy(source_as_of=20261120, coverage=1190). 증거: 게시 잡(`publish_direct_stock_daily.py`)은 품질 게이트를 통과한 최신 날짜만 게시한다. 11-18은 신규 상장 2종목(396510, 414780)의 당일 스케일 부재로 `scale_coverage` 거절(의도된 동작, 11-19 게시 정상), 11-20은 PDF 수집 실패 4종목(157490·157500·161510·192090)으로 미게시(재시도 cron 대기). `/tab2` 1일 비교 기준은 11-17, 5일 비교는 5거래일 전 게시 스냅샷이 없어 빈 목록. `ETF_check/logs/direct_publish.log` 참조.
  5. 국내종목 > 컨센서스 데이터 — 수집 정상, 864/2821 코드만 리포트 보유, UI 커버리지 없음 문구 fixed (`fe28b1c`).
  6. 한국 외국인 자금 9/10 정체 — fixed (`3447c9b`); 지수행 비어 종목합계로 전환, 11-19까지 적재 확인.
  7. 종목선택 국내종목 크롤 — 이상 없음 (005930).
  8. Key Indicator — JS null가드·URL fixed (ceo-briefing-platform 저장소 `638ddc5`); `/api/antigravity/run-command` 및 텔레그램 `channels` add/delete/toggle 라우트는 구현/폐기 결정 필요 → 텔레그램 add/delete/toggle 구현(admin 가드, ceo-briefing-platform 저장소 `447e096`), antigravity run-command UI 제거. `antigravity/monitoring-status`는 의도적으로 유지. `/kai/` 404 미식별.
  9. 외부 stockeasy 연결거부 — 중단 지시로 보류.
  10. Stock Lab Gems 일일(/lab/gems_daily) 오늘 0건 — 06:00 launchd 잡 미로드 + Gemini 구독 로그인 필요(logs/gems_daily.log 10-22 이후 중단). 사용자 로그인 복구 후 launchd 재등록(enable+bootstrap) 완료. 다음 06:00 실행 결과 확인 대기.
  11. /lab/lead_stock_screener 콘솔 ERR_FAILED — 점검 크롤러가 POST /api/cash-conversion-signals/screen 을 차단한 것으로 오탐, 조치 불필요. Stock Lab 전체 크롤: API 4xx/5xx 0건.
  12. 미국 일봉 동기화(06:30) 차단 — 당일 잠정봉을 기준 변경으로 오판해 1,201종목 차단. 잠정봉 허용 로직 fixed (`ae42aa0`, 롤백 재현 1,201→214). 잔여 ~190종목은 실제 수정주가 기준 불일치(stored_adjustment_basis_differs_from_source 192, incoming_invalid_ohlc 22)로 전체 이력 감사·복구 필요(운영 DB 쓰기, 승인 게이트). OPEN. **11-21 적용 완료:** 기준 불일치 192종목 중 107종목 전체 이력 교체(`scripts/ops/us_basis_repair_apply.py` 200bebf, 백업 `us_price_history_backup_basis_*`, 감사 `us_basis_repair_log`, 종목별 동기화 재실행 integrity_failures=[]; Codex 최종 승인). 잔여 85종목은 항목 18.
  13. 미국 가상매매 리밸런싱 — 동기화 rc!=0 이면 건너뛰는 구조로 09-22 이후 정체. 차단 종목 있어도 진행할지(조건 완화) 사용자 결정 대기. **11-21 해결(dd68e15):** 동기화 rc=2(종목별 차단만)면 리밸런싱 진행, 가격 오래됨/없음 종목 주문 거부(fail-closed), 못 판 보유는 run status=partial. 미해결(기존 문제): 지정가를 체결가로 간주, 현금 원장 동시성 미직렬화.
  14. 텔레그램 모니터 재가동 여부 — `/info/telegram`·attention-confirmation 연동. 사용자 결정 대기. 미사용 코드(SemiconductorSectorView, 텔레그램 설정) 정리 대상.
  15. 페이지 신선도 감사 도구 `scripts/ops/page_freshness_audit.py` (`ae42aa0`) — 11-20 158개 GET 점검 산출 `research_outputs/freshness_*.md`. 잔여 stale(inventory-sales 10-02 등)은 후속.
  16. 재고·매출·수주 시그널 `inventory_sales_signals` 10-02 이후 미갱신 — 주간 DART 원가 수집 잡(일 01:50, ~8시간)이 수집이 끝나야 빌드해 중간 종료 시 빌드에 도달하지 못함. fixed (`344feb7`): 수집 전·후 빌드 + 새 행이 기존의 80% 미만이면 DELETE 거부(가드). Codex r1·r2 REJECT 후 r3 APPROVE. 서비스 재시작 후 일요일 잡부터 적용. 운영 DB 읽기 검증: 새 49,818 vs 기존 54,754(91%).
  17. 한국 외국인 수급 폴백(stock_universe 쿼리 실패 시) — ETF 미제외임을 경고 로그와 수집 로그 status=`degraded`로 표시 (`a225d42`). 운영 DB 읽기: 11-17~11-20 폴백과 정상 합계 동일. Codex r1·r2 APPROVE.
  18. 미국 기준 불일치 잔여 — 11-21 Tiingo 교차확인(`scripts/ops/us_basis_repair_crosscheck.py` c797cb3)으로 85종목 재분류: replace_consensus 22종목은 Yahoo·Tiingo 일치+점프 확인 후 전체 이력 교체 적용 완료(2배치, 백업행수 일치, 종목별 동기화 integrity_failures=[], Codex 최종 승인), stored_ok_yahoo_off 7종목은 저장값이 Tiingo와 일치하고 Yahoo 조정이 틀려 수정 불필요(06:30 동기화는 계속 차단될 수 있음), 나머지 56종목은 Yahoo·Tiingo 불일치/OHLC 오류/부분 원본이라 수동 확인 대기(자동 교체 금지).
  19. 수급현황 예탁금 추이 공백 — 네이버가 finance.naver.com/sise/sise_deposit 을 stock.naver.com 클라이언트 렌더링으로 바꿔 HTML 파싱이 0행, 빈 결과가 6시간 캐시돼 기본 60일 구간이 비었음. fixed (`30663d1`): stock.naver.com/api/domestic/market/trendDeposit JSON API로 교체, 빈 결과 비캐시, 실패 시 ECOS 월별 폴백. 같은 화면 market-summary의 오늘 수급 0(지수 행 수급 미수집)도 종목 합산으로 수정. Codex 승인 2회.
  20. 애널리스트 보고서 날짜 오류(삼성전자 2027-07 등) — 체리형부 이미지·파일 91건의 report_date가 본문 월(매월 1일, 미래 4건)로 저장됨(2026-05-26 일회성 가져오기). 게시일(저장명 접두 8자리, 이미지는 파일명 에포크 교차확인)로 정정 fixed (`7e31f1a`, 백업 `report_files_backup_msgdate_20261121173228`). 전 테이블 미래 날짜 스캔 결과는 별도 정리.
  21. 네이버 금융 구조 변경 영향 — finance.naver.com의 sise_index·sise_market_sum·item/main·frgn·coinfo가 stock.naver.com으로 리다이렉트(정적 표 없음), investorDealTrendDay 410, finstate_all·siseJson 404. 주 경로는 KIS/KRX/DART라 직접 영향은 확인되지 않았고 폴백 스크래퍼만 죽음: stock_universe.py(KRX 차단 시 폴백), collectors/krx_collector.py(지수 수급, 지수 행 수급 0의 원인), collect_naver_investor.py, main.py·frontend/main.py 펀더멘털 스크래핑, data_collector.py(레거시). 결정 필요: 폐기 또는 stock.naver.com JSON API 이식.
  22. 가격 커버리지백필 11-20 19:15 실패(rc=1) — 11-20 종가 약 85~136종목 미적재(SK하이닉스 포함, 네이버엔 있음). 원인 로그가 누적 로그에 타임스탬프 없이 섞여 미확정; 스크립트 실행(dry-run 포함)이 자동 권한 분류기에서 거부돼 사용자 허용 대기.
  23. 업데이트 실패가 조용히 묻히던 구조 — 잡 실패는 원장(collection_health.db)에만 남고, 건강 기준이 느슨(kr_price 최소 2,000종목)해 시총 상위 15종목(SK하이닉스·NAVER 등) 누락도 healthy 였으며, 별도 저장소 Key Indicator 는 감시 밖이었음. fixed (d980a70·e207410): `scripts/ops/data_health_watchdog.py` 매일 09:00·19:45(KR 시총 상위 500 100%·잡 실패/재시작 중단·경제지표 지연·컨센서스·미국 일봉) → `/api/data-health`·ERROR 로그. 재시작으로 중단된 잡은 별도 경고(재실행 필요).
  24. Key Indicator 경제지표 6/30 이후 정체 — 키 이름 불일치(BOK_API_KEY vs ECOS_API_KEY)로 한국은행 수집이 조용히 SKIP. fixed (e207410): 키 폴백·로그 키 마스킹·0건이면 실패 처리, Stock Hub 스케줄러 08:10·18:40 수집(d980a70). 잔여: 청년실업률 수집기 없음(데이터 0건), 기재부 RSS XML 파싱 실패, KRX 지수 API 404(Yahoo 폴백).
  25. 네이버 폴백 이식 — finance.naver.com HTML 스크래퍼 사망 → m.stock.naver.com JSON API(`collectors/naver_mobile_api.py`, d980a70)로 stock_universe 폴백·종목 PER/PBR 교체(폴백은 가격·시총을 덮어쓰지 않음, 부분 페이지 거부). 미이식(수요 없음·레거시): collect_naver_investor(item/frgn 이력 백필), krx_collector 지수 수급 폴백, frontend/main.py 구 복사본.
  26. 텔레그램 종목 언급 화면 공백 — LLM 모니터 중단으로 tg_daily_mentions 가 07-10 에서 정지. 수집 본문에서 종목명 일치로 재집계(`scripts/ops/tg_mentions_from_posts.py`, 매일 06:50·20:15, 외부호출 없음) fixed (d980a70).
  27. 실제 실패 중인 잡(11-21 감시자 기준): 퀀트주요지표일일(연결 닫힘 → fixed, 이번 커밋), 재무무결성일일("audit failed: 1"), DART_CF위험군재수집(exit 1), DART연구개발수집(rc=1), 텐버거트리거(rc=1), FnGuideDART전종목검증(connection lost), 데이터계약점검(rc=2, unexplained_jump 1건), 정기보고서즉시반영(OpenDART 013=조회 0건을 실패로 처리 → 다른 세션이 11-21 23:21 수정). 상세 stderr 는 누적 로그에서 소실돼 다음 정규 실행의 원장·감시자 출력으로 원인 확정 예정. 가격 커버리지백필(11-20 19:15 rc=1, 시총 상위 15종목 누락)은 스크립트 실행 허용 대기. Gems 정유·석유화학·에너지: Gemini 계정 2 인증 쿠키 없음(사용자 재로그인 필요).
  28. 재무 원장 무결성 검사 이슈(재무무결성일일 매일 exit 1 = 이슈 발견, 잡 고장 아님; 감시자는 data_issues 경고로 분류) — 11-22 06:20 기준 4개 항목: I1 연간 매출 YoY 10배+(008060·007700 2021), I4 분기 슬롯에 연간값(대신정보통신 2026Q1·2023Q1, MH머트리얼즈 2023Q2), I9 CF 극단값(소프트센 2022 capex 135,423,374억 = 명백한 단위 오류), I10/기타는 리포트 참조. 재무 원장은 KPI 영역이라 승인 게이트(리뷰·apply_cell_fixes) 경유 필요 — 미수정. 리포트: research_outputs/data_integrity_daily/latest_integrity.json·txt. 03:15 FnGuide 전종목검증 연결 끊김은 096edb4 로 수정(다음 실행에서 확인).
  29. **사용자 지시 단일 등록부(2026-11-22)** — 11-20~22 세션의 모든 사용자 지시(UD-01~UD-21)를 `docs/USER_DIRECTIVES_20261122.md` 에 상태·근거·남은 작업·완료 기준·검증 방법과 함께 기록했다. 원칙: Codex가 구현을 주도, Claude는 계획·검증, 한 번에 한 작업 패키지, Codex 독립 리뷰 → Claude 실환경 검증 → 커밋, 마감 압박 없이 증거가 있어야만 완료 처리. 로드맵 P0 Key Indicator 장애·Stock LLM → P1 Gemini 안정화 → P2 Brian_RAG 섹터 보고서 RAG 보강 → P3 데이터 품질 → P4 위생. 이 항목은 등록부가 갱신될 때마다 함께 갱신한다.
