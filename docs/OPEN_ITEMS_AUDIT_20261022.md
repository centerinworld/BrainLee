# 미결사항 전수 감사 및 인수인계 — 2026-10-22

## 목적

2026-10-22 사용자 지시(미결사항 전수 조치, 가능한 범위 전부 실행, 인간 지원 항목만 보고, 다음 AI가 검토할 수 있게 기록)에 따라 `docs/OPEN_ITEMS.md`와 전략 운영 문서를 다시 읽고, 안전한 범위에서 읽기 전용 운영 감사·회귀검증·정적 결함 수정을 수행했다.

## 이번 실행에서 실제로 한 것

1. `.verification/venv`로 전략 관련 회귀 테스트를 실행했다.
   - 수정 전 결과: `32 passed, 1 failed`
   - 실패 원인: 전략 카탈로그가 `rank_accumulation` 추가로 28개가 되었는데 테스트가 27개를 고정 주장.
   - 조치: `tests/test_backtest_strategy_coverage.py`에서 개수 고정을 제거하고 등록 집합 일치 계약으로 변경.
2. 수정 후 동일 테스트 묶음을 재실행했다.
   - 1차 결과: `33 passed in 12.78s`
   - 실행 명령:
   `.verification/venv/bin/python -m pytest -q runtime/tests/test_strategy_center_audit.py runtime/tests/test_strategy_risk_gate_connection.py runtime/tests/test_selected_strategy_replays.py runtime/tests/test_backtest_strategy_coverage.py runtime/tests/test_backtest_static_contracts.py runtime/tests/test_trend_rules.py`
3. 운영 PostgreSQL/API에 대해 읽기 전용 감사 스크립트를 실행했다.
4. 전략센터 실행준비도 최신 결과(2026-10-22 20:35:33 KST)를 확인했다.
5. `high_profit_compound`에 공통 비용모델 미완료 fail-closed 거버넌스 가드를 추가하고 회귀 테스트를 추가했다. 비용모델 재작성 전 이 전략은 `research` 상태를 벗어나지 않는다.
6. 가드 추가 후 동일 테스트 묶음을 재실행했다. 결과: `34 passed in 12.96s`.
7. AGI·가격·재무·TTM 안전계약 묶음에서 선택적 marcap parquet 엔진 부재로 실패하던 가격 감사 테스트를 fail-closed로 수정했다. 수정 후 전체 묶음은 `372 passed, 2 warnings, 12 subtests passed`로 통과했다.
8. 실행준비도 감사가 실제 `STRATEGY_CENTER_PAPER_ENGINES` 레지스트리를 읽도록 수정했다. 레지스트리 12개 중 독립 어댑터와 겹치지 않는 replay 전용 엔진은 10개이며, 독립 어댑터 3개와 명시적 병합 전용 6개만 주문 가능한 어댑터로 인정한다. 따라서 주문 어댑터 누락은 18개, replay까지 포함한 전체 커버리지 누락은 12개다. replay 엔진은 주문 계약이 검증된 어댑터가 아니며 최신 날짜 재실행에 따른 재도색 위험을 가지므로, 실행준비 결론은 여전히 `BLOCKED`다.
9. A6 연결/별도 재무 경로를 다시 정적 스캔했다. 이미 CFS 우선+분기 dedup이 적용된 전략 경로가 다수지만, `financial_data`/`cash_flow_data`를 CFS로 고정하는 운영·검증 경로가 여전히 섞여 있어 전역 일괄 치환은 하지 않았다. 종목별 `preferred_report_type`과 CFS 부재 시 OFS fallback을 공통 helper로 먼저 통합해야 하며, 이 항목은 자동 치환 대상이 아니라 수동 검토 목록으로 유지한다.
10. A6 공통 기반으로 `signal_data_gate.read_financials_preferred_failclosed()`를 추가했다. 명시적 OFS 선호는 CFS로 대체하지 않고, 선호값이 없을 때만 CFS 부재 시 OFS로 fallback하며 basis와 rows를 함께 반환한다. 회귀 테스트 2개를 포함해 관련 테스트 `20 passed`.
11. 사용자 화면의 재무표·현금흐름 API에도 같은 fail-closed basis 선택을 연결했다. 기본 CFS/NULL 행이 없을 때만 OFS를 조회하고, 명시적 OFS 요청 및 종목별 OFS 선호는 CFS와 섞지 않는다. `processor.py`의 분기/연간 fallback 쿼리에도 동일 필터를 적용했다. 관련 회귀 테스트 `43 passed`.
12. 운영 read-only 감사 3종을 재실행했다. 실행준비도는 `BLOCKED`를 유지했고, 전진검증 0개·어댑터 누락 12개·가격 무결성 실패 `vbr` 1개가 재확인되었다. 최신 산출물은 `research_outputs/strategy_center_execution_readiness_latest.json`, `selected_strategy_data_availability_latest.json`, `selected_strategy_price_integrity_latest.json`이다.
13. 재무표 API의 basis 선택을 독립 회귀 테스트로 보강했다. CFS 부재 시 OFS fallback과 명시적 OFS 요청 시 CFS 비혼합을 SQLAlchemy 테스트로 확인했으며, 관련 테스트 `8 passed`다.
14. AGI 기업 리포트의 최근 분기 재무 읽기도 종목별 `preferred_report_type`을 존중하고, 설정이 없으면 CFS/NULL 우선 후 자료가 없을 때 OFS로 fallback하도록 보강했다. 기존 AGI·재무 읽기 회귀 테스트 `25 passed`.
15. `vbr` 가격 무결성 감사를 재실행해 `001880`의 상장구간 종료 후 보유 문제를 재현했지만, 현재 PostgreSQL `selected_run_registry`의 `vbr` hash는 `e8b6a509c97aa804`이고 산출물은 이전 hash `08918f064ded77af`를 가리킨다. 현재 DB에는 이전 hash의 suite member도 없다. 따라서 해당 실패 수치는 현재 선택 기준선의 확정 증거가 아니며, registry·suite·산출물 연결을 먼저 고정해야 한다. 자동매매 차단은 유지한다.
16. registry·suite 연결을 독립 검증하는 read-only 감사기 `scripts/audit_selected_strategy_artifact_links.py`와 회귀 테스트를 추가했다. 독립 연결 2회는 서로 일관된 27개 linked 결과를 냈고 테스트는 `1 passed`였지만, 별도 동일 venv 직접 조회는 `vbr=e8b6…`를 반환하는 반면 감사기는 `vbr=08918…`를 반환했다. 동일 프로세스 내에서도 읽기 경로가 달라지는 원인이 남아 있으므로 registry 연결 완료로 확정하지 않는다.
17. 원인은 workspace root의 구형 `config.py`가 `runtime/config.py`보다 먼저 import되는 경로 결함으로 확인했다. 전략 실행준비도·선택전략 데이터 가용성·가격 무결성·artifact 연결 read-only 감사 4종이 항상 `runtime/`을 import 우선하도록 수정했고, PostgreSQL 기준 실행준비도는 `BLOCKED`(27 전략·누락 어댑터 12·전진검증 0)로 재확인했다. 가격 무결성은 PostgreSQL 기준 `26 passed / 1 failed`이며 `vbr`의 `001880` 상장구간 종료 후 보유 오류가 실제 기준선에서도 재현된다.
18. `vbr` 실패 run의 `parameter_json`을 PostgreSQL에서 read-only 확인했다. 해당 run은 `adjusted_prices=null`, `universe_version=security_master_history_v1_mixed_approx`인 legacy baseline이며, `001880` 거래는 `exit_reason='기간종료(시세부재 전액손실)'`, `exit_price=0`으로 저장되어 있다. 이는 현재 전략 코드의 정상적인 adjusted delisting 청산 결과가 아니라 기준선 재생성/승격 전 차단해야 할 legacy artifact다. exact replay는 DB 쓰기·artifact 생성이 필요하므로 승인 전 실행하지 않는다.
19. 수정된 import 경로로 선택전략 데이터 가용성 감사를 PostgreSQL에서 재실행했다. 공식 선택 162개 구성요소가 `PASS: 162/162`, `failed=0`으로 확인되었지만 이는 입력 available_at 계약만 검증하며, 전략 재현성·수익성·전진검증 통과를 의미하지 않는다.
20. 전략 재현성 read-only 감사도 PostgreSQL 기준으로 재실행했다. 공식 선택 162개 구성요소 모두 `run_count=1`, `passed=0`, `unverified=162`로 확인되었다. 동일 spec 두 번째 실행이 없으므로 재현성 통과로 승격하지 않는다.
21. C15 backlog v4 confidence=0 read-only 감사를 PostgreSQL에서 재실행했다. 현재 30행·12종목이며 `standard_order_table_parser_gap=11`, `foreign_currency_or_mixed=17`, `contract_balance_not_order_backlog=2`로 분류되었다. 자동 적용 후보는 없고, 외화 정책·계약잔액 구분·원문 재파싱이 필요한 상태다.
22. C14 감가상각 정의 검증을 `2023-2024` 범위로 read-only 재실행했다. 5,171개 FnGuide 셀에서 후보 일치율은 `single_row 61.51%`, `xbrl_tag 59.90%`, `sum_rows 93.56%`, `doc_table 96.30%`였다. 다만 후보 없는 셀이 3,981~4,641개이고 외화·이상치 판정까지 자동 확정된 것은 아니므로, 정의 근거는 강화되었지만 C14 전체 완료로 승격하지 않는다.
23. TTM 계약 실패 범위 dry-run을 PostgreSQL에서 재실행했다. 계약 실패 1,787행(현재 basis 창 없음 24·2% 미만 drift 1,447·중대 mismatch 316)이며, 안전 필터 후 `scoped_plan_rows=0`, `db_writes=0`이다. 외화 33·검증되지 않은 창 1,587·Q4-연간 불일치 165·삭제 후보 2가 모두 보류되었다. 전체 재구축 후보는 28,453행이므로 승인 없는 적용은 하지 않았다.
24. 이번 세션에서 변경·추가한 재무 basis, AGI, C15/C14/TTM, 가격 무결성, 전략 거버넌스·재현성 계약을 묶어 회귀검증했다. 결과 `425 passed, 2 warnings, 12 subtests passed`이며 PostgreSQL 기준 실행으로 확인했다.
25. 전진검증 감사기를 PostgreSQL read-only로 교정·재실행했다. 현재 유효한 표본은 `v_contract_momentum` 9회·`v_gc` 7회이며 두 전략 모두 70일 경과로 최소 30신호·90일 조건 미달(`status=collecting`, `passed=false`)이다. 전진검증 미완료는 코드 실패가 아니라 표본·시간 부족으로 분리 기록했다.
26. C1 가격점프 감사의 import shadowing과 `--classify-only` 쓰기 결함을 조사했다. 당시에는 `price_jump_audit` DELETE/INSERT·commit이 발생했으나 다음 항목에서 실제 read-only 모드로 수정했다.
27. C1 `--classify-only`를 실제 read-only로 수정했다. DDL·뷰 재생성·`price_jump_audit` DELETE/INSERT·commit·market-move rule 적용을 모두 건너뛰며, 2026-10-22 20:50 KST PostgreSQL 실행 결과 9,150건을 분류했다. `confirmed_corporate_action=1,232`, `corporate_action_pending_confirmation=948`, `raw_source_confirmed_jump_review=1,521`, `quarantined_basis=4,311`, `unresolved_active_common=16`이며 DB 쓰기 없이 완료했다.
28. C1 read-only 전환 후 가격·전략 무결성·artifact 연결·재무 basis 관련 회귀를 재실행했다. `54 passed`, 문법 검사 및 `git diff --check` 통과.
29. A6 사용자 조회 경로 중 `routes/company_intelligence.py`의 최근 재무 snapshot도 종목별 `preferred_report_type`을 존중하고, 기본 CFS/NULL 부재 시 OFS로 fallback하도록 보강했다. 관련 재무·AGI·거버넌스 회귀 `30 passed`.
30. `routes/cherry_screener.py`의 최근 6분기 재무 조회도 동일한 CFS/NULL 우선·OFS fallback 및 종목별 OFS 선호 규칙으로 보강했다. 관련 재무·AGI 회귀 `25 passed`, 문법·diff 검사 통과.
31. `company_intelligence`·`cherry_screener` 두 사용자 조회 경로에 대해 CFS 부재 OFS fallback과 명시적 OFS 선호를 합성 DB로 검증하는 테스트를 추가했다. 관련 테스트 `10 passed`.
32. `routes/market_radar.py`의 반도체 사용자 재무 조회에서 기간별 CFS/OFS 중복 행을 CFS 우선·CFS 부재 시 OFS로 결정하도록 보강했다. 화면용 집계의 비결정적 덮어쓰기를 제거했으며, 연결/별도 상세표의 양 기준 표시 의도는 유지했다. 문법 검사와 `git diff --check`는 통과했으나 현재 셸의 기본 Python에는 `pytest` 모듈이 없어 해당 테스트 재실행은 환경상 보류되었다.
33. 32번 변경을 프로젝트 검증용 `.verification/venv`에서 재검증했다. `test_market_radar_ticker_normalization.py`, 재무 basis·사용자 route fallback·artifact 연결 테스트를 합쳐 `8 passed`; 따라서 32번의 테스트 보류 문구는 기본 셸 환경에 한정된 것으로 정정한다.
34. `OPEN_ITEMS.md`에 최신 C1 read-only 분류 수치(9,150건)와 C15 잔여 재수집 상태를 별도 최신 정정 블록으로 기록했다. 기존 9,145/9,148건 수치는 과거 실행값으로 보존하고, pending 948건 자동 승격 금지와 DB 무변경 원칙을 명시했다.
35. 현재 작업트리 기준 전략센터·재무 basis·선택전략 replay/artifact·시장레이더 관련 통합 회귀를 로컬 PostgreSQL read-only 접근으로 재실행했다. `42 passed in 12.88s`; 최초 샌드박스 실행은 PostgreSQL 접근 차단으로 수집 단계에서 중단되었고, 접근 허용 후 동일 테스트가 통과했다.
36. 전략 실행준비도 감사는 2026-10-22 20:54 KST에 재실행되어 `BLOCKED`를 재확인했다(27 전략·어댑터 15개·누락 12개·전진검증 0·선택 기준선 205일 경과·가격 무결성 실패 vbr). 후속 데이터 가용성/가격 무결성 감사기는 소스상 `register_artifact` 및 산출물 파일 쓰기 경로가 있어 순수 read-only가 아니므로, 별도 승인 없이 재실행하지 않았다. 이 감사기 계약을 실제 read-only/쓰기 모드로 분리하는 작업이 잔여 결함이다.
37. 위 감사기 2종에 `--no-persist`를 추가해 artifact 등록과 최신 산출물 파일 쓰기를 건너뛰도록 분리했다. 문법·diff 검사를 통과했고 운영 PostgreSQL에서 실제 read-only 실행을 완료했다: 데이터 가용성 `PASS 162/162`(20:55:08), 가격 무결성 `26 passed / 1 failed(vbr)`(20:56:42). 결과는 `/tmp`에만 저장했으며 운영 artifact/latest 파일은 갱신하지 않았다.
38. `scripts/ops/audit_revalidation_integrity.py`에도 `--no-persist`를 추가했다. 이 모드는 기존 suite만 조회하고 새 suite/artifact/latest 파일을 만들지 않는다. 운영 PostgreSQL에서 2026-10-22 20:57:42 KST 실행 결과 `suite_count=10`, `promotion_count=4`였으나 각 후보의 exact replay가 `unverified`라 실제 승격 가능으로 해석하지 않는다. 결과는 `/tmp/stocklab_revalidation_ro.json`에만 저장했다.
39. `scripts/audit_forward_validation.py`에도 `--no-persist`를 추가했다. 운영 PostgreSQL에서 20:58:04 KST 실행 결과 `v_contract_momentum` 9건·70일, `v_gc` 7건·70일 모두 `collecting/passed=false`로 재확인했으며, 최신 전진검증 산출물 파일은 갱신하지 않았다.
40. 전체 데이터 신선도 감사를 `/tmp` 출력으로 read-only 실행했다. 출력 경로가 runtime 밖이면 마지막 요약에서 예외가 나는 버그를 수정했고, 재실행 결과 대상 251개·7일 이상 지연 후보 98개·날짜 해석불가 9개·빈 테이블 11개·조회 오류 1개(`krx_security_share_snapshot`, statement timeout)였다. 지연 후보에는 과거 연구/설정/보관성 테이블과 실제 수집 공백 후보가 섞여 있어 자동 복구·삭제하지 않았으며, 전체 결과는 `/tmp/stocklab_data_freshness_20261022_rerun.md`에만 저장했다.
41. 지연 핵심 테이블의 원인 대조에서 범위를 정정했다. `stock_dashboard.public` PostgreSQL에는 `collection_job_runs` 등이 없지만, 이는 의도된 분리 구조이며 실제 수집 원장은 `runtime/data/collection_health.db` SQLite에 있다. 해당 파일을 SQLite read-only로 확인한 결과 `collection_job_runs` 57,786건·131개 잡·최신 run 2026-10-22 21:00:00(당시 `전종목수급21시`·`스크리너` running)였다. 따라서 98개 지연 후보와 원장 대조는 가능하지만, PostgreSQL 테이블 신선도와 SQLite 잡 dataset 키를 매핑하는 별도 분류가 아직 필요하다. 자동 재수집·삭제는 수행하지 않았다.
42. 코드 추적(`collection_health.py`, `scheduler.py`, `system_map.py`)으로 위 분리 구조가 현재 운영 코드에도 사용됨을 확인했다. PostgreSQL 부재를 시스템 결함으로 분류하지 않고, “PostgreSQL 데이터셋↔SQLite 잡 계약 매핑 공백”으로 잔여사항을 재정의했다.
43. `collection_health.py`의 현재 24개 `DatasetContract`를 정적으로 추출해 신선도 감사의 98개 지연 목록과 테이블명으로 교집합을 확인했다. 계약 대상 중 지연으로 잡힌 것은 `quant_stock_trade_signal_snapshots` 1개뿐이며, 이는 계약상 이벤트 구동형·`allowed_lag=30`일이라 즉시 수집 실패로 확정할 수 없다. 나머지 97개는 계약 외 테이블이므로 역사/연구/보조 데이터와 실제 공백을 별도 분류해야 한다.
44. `quant_stock_trade_signal_snapshots`를 운영 PostgreSQL read-only로 재확인했다. 최신 signal_date는 2026-10-02(총 312행·30종목)이나 SQLite 잡 `퀀트지표트리거`는 2026-10-22 07:40 success이고 계약 snapshot(20:29 기준)은 `healthy`, lag=12, issues=[]로 판정한다. 즉 현재는 이벤트형 무신호 구간으로 분리하며 수집 장애로 승격하지 않는다. 같은 snapshot에서 ETF는 1일 stale로 보였지만 최신 2026-10-21·1,336 positive rows로, 영업일 경계의 경고로 기록만 유지한다.
45. ETF 1일 stale의 원인을 SQLite 잡 원장과 ETF 파이프라인 코드/기록으로 대조했다. `ETF수집점검`은 2026-10-19~21 연속 `failed`이며 원인은 `full_pdf`/`postcondition` 실패와 `direct_source_not_certified`; 2026-10-21 기록은 오늘 파이프라인이 이미 실행되어 재시도하지 않고 원천/launchd 점검을 요구한다. 이는 단순 영업일 경계가 아니라 외부 원천 인증·publish gate 정책으로 인해 2026-10-21 데이터가 미게시된 실제 운영 블로커다. 자동 재시작·외부 수집·게이트 완화는 하지 않았다.
46. ETF 로컬 로그를 추가 대조했다. 2026-10-19~22 `full_pdf`는 매번 Playwright `Page.goto` 30초 timeout으로 KRX 로그인 페이지에 도달하지 못해 exit=1이었고, 이후 `full_pdf_audit`·`rebalance_audit`는 완료했지만 `postcondition`이 `source_control_mode=krx_primary`, `source_control_pass_days=5` 조건 미충족으로 exit=1을 냈다. 따라서 수집 파서/상폐 제외 로직의 일반 성공(`universe 1,183`, `fetched/successes 1,183`, `errors 0`인 직전 성공 run)과 현재 외부 로그인·인증 장애를 분리했다. 코드 우회나 gate 완화는 하지 않았다.
47. `/tmp` 출력 경로에서 발생했던 데이터 신선도 감사기 예외를 `display_output_path()` helper로 고정하고 회귀 테스트 2개를 추가했다. 관련 감사·basis·artifact 회귀 묶음은 `10 passed`, 문법 검사와 `git diff --check`도 통과했다.
48. AGI-02/03/06 구현 주장과 현재 회귀를 재검증했다. migration·ingestion·공개 documents API·company report API/조립 테스트 묶음은 `98 passed, 2 warnings, 12 subtests passed`(8.78초)였다. 따라서 구현된 수직 슬라이스의 코드 회귀는 확인되지 않았지만, AGI-01/09 계약 review, AGI-03 원천 검증, AGI-04 이후 planned 항목, D02·D04~D08 사용자 결정 대기는 여전히 완료로 승격하지 않는다.
49. 다음 AI용 인수인계 매트릭스를 추가했다. 전략 승격·ETF 외부 인증·재무 원장 정책·AGI 사용자 결정·전진검증을 각각 현재 증거, 금지된 자동조치, 사람의 결정/조치, 재검증 명령으로 분리해 기록했다.
50. 수집 원장·계약 회귀를 재검증했다. `test_collection_health.py`, ETF ledger contract, Kiwoom silent-failure, 운영 forensics 테스트 묶음이 `45 passed in 0.33s`였다. 따라서 SQLite 원장/계약 구현의 재현 가능한 코드 회귀는 없고, 현재 ETF 실패는 KRX 외부 로그인·publish gate 상태로 분리된다.
51. 현재 SQLite 원장을 다시 read-only 확인했지만 ETF 성공 실행은 추가되지 않았다. 최신 `ETF수집점검`은 run_id 56840(2026-10-21 22:30) `failed`이며, health snapshot도 2026-10-22 20:29:48 기준이다. 외부 상태 회복 증거가 없어 기존 ETF 인수인계 블로커를 유지한다.
52. C15 backlog v4 confidence=0 triage를 현재 PostgreSQL에서 `/tmp` 출력으로 재실행했다. 결과는 30행·12종목으로 이전과 동일하며 `standard_order_table_parser_gap=11`, `foreign_currency_or_mixed=17`, `contract_balance_not_order_backlog=2`다. 스크립트 자체가 read-only이고 DB 복원/정규화/삭제를 하지 않으므로 자동 적용 후보를 만들지 않았다.
53. C14 감가상각 정의 검증을 `2023-2024` 범위로 PostgreSQL read-only 재실행했다. 5,171개 FnGuide 셀에서 `single_row 61.51%`(326/530), `xbrl_tag 59.90%`(614/1,025), `sum_rows 93.56%`(916/979), `doc_table 96.30%`(1,146/1,190)로 이전과 동일했다. 후보 없음은 3,981~4,641개이며, 외화·충돌·대규모 변경 셀의 정책 판정 전에는 전체 완료로 승격하지 않는다.
54. C14 적용 로그의 10배 이상 변경 셀을 PostgreSQL read-only로 재분류했다. 총 48건 중 `FX_REVIEW_REQUIRED=7`, `UNVERIFIED=41`이며 자동 확정·원장 수정은 하지 않았다. 최신 산출물은 `research_outputs/financial_rereview_20261002/depreciation_outliers_20261022_120554.csv/json`이다.
55. C14 `UNVERIFIED` 41건을 원문 판정 없이 분포만 요약했다. 15종목·2016/2019~2022년, CFS 25건·OFS 16건이며 절대 변동비율 중앙값 10.956배·최대 23,653,327배였다. 최대 사례는 `040300/2019 CFS` old=349 → new=8,255,011,278이나 단위 오류라고 확정하지 않고 원문/FnGuide 대조 대상으로만 남겼다. 이 요약은 사람 검토 우선순위용이며 DB 변경은 없다.
56. `040300/2019 CFS`를 PostgreSQL read-only로 추가 대조했다. `cashflow_fix_log`에는 동일 키에 `349→8,255,011,278` 및 이전 `8,952,008,312→8,255,011,278` 기록이 함께 있고, 별도(OFS) 2019 값은 `8,897,875,319`로 존재한다. `financial_field_verification` 해당 행은 없지만, 로컬 DART 원문은 **존재**한다: `/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/040300/2019_0_CFS.json.gz`. 따라서 “원문 파일 없음”이 아니라 “원문은 있으나 아직 판정하지 않음”이 정확하며, 단위 오류·정상 값·중복 로그 중 어느 것도 확정하지 않았다.
57. C3 사람 판정표 `human_judgement_table_20261017_v31.csv`를 read-only 확인했다. 149행 모두 `human_verdict`와 `human_note`가 공란이며, 사람 판정은 아직 0/149건이다. 문서의 “사람 판정 미착수·DB 변경 0건” 상태가 현재 파일과 일치한다.
58. C14 감가상각 규칙·canonical 정규화·OFS 후보 계약 회귀를 재실행했다. 관련 테스트 `39 passed in 0.31s`; 정의 규칙 변경으로 인한 코드 회귀는 발견되지 않았다.

## 최신 감사 결과

- 전체 실행준비: `BLOCKED`
- 전진검증 전략: `0`
- 전략센터 등록: `27`
- 런타임 레지스트리: `12` (독립과 중복 제외 replay 전용 `10`; 주문 계약 검증 아님·재도색 위험)
- 독립 어댑터: `3`
- 명시적 병합 신호 전용 어댑터: `6`
- 주문 가능한 어댑터 없음: `18`
- 전체 커버리지 없음(replay 포함): `12`
- 자동매매 허용: `false`
- 최신 선택 백테스트 종료일: `2026-03-31` (2026-10-22 20:50 KST 감사 기준 205일 경과)
- 데이터 가용성: 공식 선택 162개 구성요소 중 `162 passed / 0 failed`.
  이는 입력 행의 available_at 점검 통과이며, 실행 가능·수익성·전진검증 통과를 의미하지 않는다.
- 가격 무결성: PostgreSQL 기준 `26 passed / 1 failed`; `vbr`의 legacy unadjusted baseline에서 `001880` 상장구간 종료 후 보유 오류가 재현되었다. 해당 기준선은 승격 근거로 사용하지 않는다.

## 아직 해결되지 않은 핵심 블로커

1. 공식 선택 162개 구성요소와 재현성 통과 artifact 연결이 없다. 선택 기준선과 동일한 strategy·period·code fingerprint·PIT 시각으로 exact replay를 먼저 만들어야 한다.
2. 전략센터 최신 감사 기준 18개 전략은 주문 가능한 어댑터가 없다(독립 3개와 명시적 병합 전용 6개만 인정). replay 엔진을 주문 어댑터로 간주해 누락을 줄이면 안 되며, 각 전략의 체결시점·현금원장·수수료·손절·중복 실행 계약을 먼저 정의하고 fixture 테스트를 통과시켜야 한다.
3. 백테스트는 `close_D -> next_open`, 가상매매 일부는 현재 close 체결이다. 두 경로를 하나의 체결 모델로 통합하거나 차이를 명시적으로 차단해야 한다.
4. golden_cross의 max_positions/trailing 설정이 백테스트와 가상매매에서 다르다.
5. contract_momentum의 공개일/진입일 규칙이 백테스트와 가상매매에서 다르다.
6. combo 엔진이 현재 유니버스로 과거 전체를 재실행해 최신 날짜 거래만 뽑는 경로가 있어 재도색 위험이 있다.
7. 과거 virtual trade 원장에 orphan sell·현금 음수 등 legacy 오류가 있다. 과거 결과를 정상 성과로 재사용하면 안 된다.
8. `high_profit_compound`는 공통 비용모델 우회 감사가 남아 있다. 재작성 전 비교·승격·자동주문 금지.
9. 전진검증은 30신호·90일 조건을 충족하지 못했다. 시간 경과와 활성 paper 계정/신호가 필요하다.
10. 선택 전략의 기존 가격 무결성 기준선에는 legacy unadjusted run이 남아 있다. `vbr` exact replay를 조정가격·상장폐지 청산 계약으로 재생성하기 전에는 가격 통과를 선언할 수 없다.

## 세부 작업 로그

### 59. C5 매출채권·장기차입금 정의/대조 재검증 (2026-10-22)

- PostgreSQL primary를 `readonly=True`로 조회했으며 원장 변경은 없었다.
- `financial_extra_accounts` 현재 행은 `trade_other_receivables` 16,348건: `confirmed` 1,038, `mismatch` 2,729, `definition_fit` 1,401, `dart_only` 11,180이다. FnGuide가 실제 존재하는 5,167건만으로 계산한 독립 대조 일치율은 **20.1%**(1,038/5,167)이고, `definition_fit`까지 포함한 학습 적합 포함 수치는 **47.2%**(2,439/5,167)이다. 따라서 문서의 74%는 현재 테이블 전체 기준으로 재현되지 않으며, 학습연도 적합을 검증 일치로 세면 안 된다는 기존 원칙과도 맞지 않는다.
- `long_borrowings` 10,022건: `confirmed` 2,367, `mismatch` 432, `dart_only` 7,223. FnGuide 존재 2,799건 기준 독립 대조 일치율은 **84.6%**로 문서의 85%와 일치한다.
- 원인은 매출채권의 회사별 계정 조합을 FnGuide가 없는 연도에도 적용하는 `definition_fit` 및 다수 `dart_only`/원문 미확보이며, 이 자리에서 정의를 임의로 확정하거나 원장을 재생성하지 않았다. C5는 장기차입금은 확인 가능하지만 매출채권은 **정의 확인 미완료**로 유지한다.
- 사람 필요: FnGuide 원문 확대 수집 및 매출채권 조합 정의 승인/재검증 기준 결정. 관련 구현: `runtime/scripts/review/build_extra_accounts_20261005.py`, `runtime/docs/FINANCIAL_STATEMENTS.md` §8-0-0.

### 60. 제품별 매출 파서 비품목 라벨 방어 보강 (2026-10-22, 71번 정정 반영)

- `collectors/dart_product_mix_collector.py`는 product 열의 `내수·수출·국내·해외·제품·상품`을 비품목으로 가정하면 사업부문|매출유형·사업부문|지역 표의 정상 매출을 지울 수 있다. 이 가정을 철회하고 product 열에서 제외하는 라벨을 `합계·총계`로만 제한했다.
- `000040/2024` 유형 표와 `002680/2022` 지역 표를 포함한 fixture에서 제품·상품·국내·해외 금액 합계를 보존하는지 검증한다. 화면의 비교용 묶음 처리는 파서가 아니라 화면 계층에서 담당한다.
- 회귀 테스트는 정정 후 3건으로 확대되어 통과했고, py_compile 및 `git diff --check`도 통과했다. 기존 `company_product_mix` 원장에는 적용하지 않았으며, 다음 승인된 재파싱 때만 새 규칙이 반영된다.
- 사람 필요: 기존 오염 행의 원문 대조 후 재파싱·원장 교체 승인. 이번 변경만으로 기존 행을 자동 삭제하지 않았다.

### 61. 제품별 매출 원장 잔존 규모 read-only 집계 (2026-10-22)

- 기존 `상품`·`제품`·`국내`·`해외` 등의 잔존 집계는 표의 두 번째 라벨 열이 정상 매출유형/지역인 경우가 섞여 있어 비품목 오염으로 확정할 수 없다. 60번 필터가 이 정상 행을 제거할 수 있었으므로 해당 집계는 오염 규모가 아니라 재분류 대상 수치로 정정한다.
- 비교 산출물에서 old parser 통과/current parser 실패 254건이 확인됐고, 모두 product 열의 비품목 라벨 필터 영향으로 분류됐다. 파서 필터를 철회했으며 원장 삭제·수정은 하지 않았다.

### 62. 제품 파서·AGI 회귀 검증 (2026-10-22)

- 제품 라벨 필터와 AGI 회사 보고서 회귀를 함께 실행했다. PostgreSQL 테스트 격리 스키마를 사용한 결과 **19 passed**.
- 샌드박스 기본 실행에서는 PostgreSQL localhost 접근 제한으로 14건이 실패했으나, 권한 승인 후 동일 테스트를 재실행해 모두 통과했다. 이는 코드 실패가 아니라 실행 환경 권한 차이였다.

### 63. 섹터 정본 우선 AGI 분류 방어 (2026-10-22)

- `stock_universe.sector_large` 읽기 전용 분포에서 소속부/관리 상태 값 117건과 빈 값 158건이 확인됐다. `stock_sector_membership_v2` 및 taxonomy 노드는 실제 존재하며 최신 성공 snapshot을 제공한다.
- `agi/company_report.py`의 템플릿 분류가 최신 `industry` taxonomy 노드를 우선 사용하고, taxonomy 조회가 없을 때만 기존 `sector_mid/sector_large`로 보완하도록 수정했다. taxonomy·원장에는 쓰지 않는다.
- AGI·제품 파서 회귀 **19 passed**, py_compile 및 diff 검사 통과.
- 사람 필요: taxonomy의 산업 노드가 실제 업종 정본으로 승격될지, inferred/observed의 운영 표시 정책을 결정하는 것. 이번 변경은 기존 분류를 일괄 재생성하지 않는다.

### 64. C14 감가상각 이상치 원문 커버리지 재확인 (2026-10-22)

- 최신 `depreciation_outliers_20261022_120554.json`은 48건이며 `UNVERIFIED` 41건, `FX_REVIEW_REQUIRED` 7건이다.
- 로컬 DART 현금흐름 원문 파일 존재 여부를 읽기 전용으로 대조한 결과, 비외화 41건 중 28건, 외화 7건 중 7건은 로컬 원문이 있다. 비외화 13건은 로컬 DART 원문도 없어 이 환경에서 원문 대조가 불가능하다.
- 분류 라벨은 변경하지 않았고 DB도 쓰지 않았다. 원문이 있는 28건은 추가 파서/개별 대조 작업 후보이며, 원문이 없는 13건과 외화 7건은 외부 원문·환율 정책 또는 승인된 예외가 필요하다.

### 65. C14 로컬 DART 원문 계정 후보 추출 (2026-10-22)

- 로컬 DART 원문 28건을 gzip JSON read-only로 읽어 감가상각 관련 계정명을 대조했다. 25건에는 금액이 있는 감가상각/상각 관련 후보 행이 있었고, 3건은 해당 정규식 후보가 없었다.
- 후보에는 `감가상각비`, `사용권자산상각비`, `투자부동산상각비`, `유형자산상각비`, `무형자산상각비`가 함께 나타나므로 단일 계정 선택이 아니라 C14의 자산군 포함·배제 규칙으로 합산 판정해야 한다. 예를 들어 `040300/2019 CFS`는 투자부동산·유형자산·무형자산·사용권자산 상각 행이 모두 존재한다.
- 이는 원문 존재를 확인한 것이며 자동 정합성 판정·원장 수정은 하지 않았다. 25건은 추가 read-only 합산 검토 후보, 3건·원문 부재 13건·외화 7건은 별도 원문/정책 검토로 유지한다.

### 66. C7 비12월 결산 2행 재확인 (2026-10-22)

- `001720`(신영증권)은 `fs_quirk:fiscal_month=3`, `950210`(프레스티지바이오파마)은 `fs_quirk:fiscal_month=6`으로 등록되어 있고, 두 종목 모두 `fs_quirk:fiscal_keyed=1` 재배치 기록이 있다.
- 그러나 현재 원장에는 001720의 CFS/OFS 분기 키가 혼재하고, 950210은 외국기업·USD→KRW 부분 환산 보류 설정 및 일부 분기 결측이 함께 존재한다. 따라서 두 행을 “정합성 완료”로 자동 닫을 근거는 부족하다.
- 키·설정은 read-only로 확인했고 수정하지 않았다. C7은 회계기간 정책과 외국기업 환산 기준을 사람 승인 전까지 보류한다.

### 67. C10 대만·중국 지표 커버리지 재확인 (2026-10-22)

- 최신 코드에는 `global_foreign_flow`의 대만(`TW_FOREIGN_FLOW_USD`)·중국 북향자금(`CN_NORTHBOUND_FLOW_USD`) 슬롯과 글로벌 매크로 화면 경로가 존재하지만, PostgreSQL `global_macro_data` read-only 조회 결과 네 지표 모두 행이 0건이었다: `TW_FOREIGN_FLOW_USD`, `CN_NORTHBOUND_FLOW_USD`, `CN_PMI_MFG`, `CN_EXPORT`.
- 따라서 현재는 대체 소스가 연결된 상태가 아니라 “데이터 없음/수집 불가”를 정직하게 표시하는 설계 상태다. 빈 값을 추정해 채우거나 외부 차단을 우회하지 않았다.
- 사람 필요: TWSE/HKEX·중국 PMI/수출의 승인된 소스·접속 권한·수집 정의 결정. 소스가 확보되기 전에는 C10을 완료 처리하지 않는다.

### 68. C4 외화 종목 보류 상태 재확인 (2026-10-22)

- 네 종목 모두 `fs_quirk:fiscal_keyed=1`과 결산월 설정이 있으며, 통화 설정은 각각 900120/900290=CNY, 950170=JPY, 950210=USD의 “FnGuide 일치 행만 부분 환산·나머지 원통화 보류” 상태다.
- 최근 수정 로그에도 외화 단위/환산 충돌이 남아 있다. 예: 900290 2022 감가상각 71,246,813↔13,612,448,903, 950170 2022 감가상각 14.77↔1,476,555,052, 950210 2025 현금 0.85↔85,061,607. 이는 자동으로 정상값을 선택할 수 있는 단순 결측이 아니다.
- 원장·환율·수정 로그는 변경하지 않았다. C4는 통화·환율 기준일과 원통화 표시/환산 정책 승인이 필요하다.

### 69. ~~미완료 ID-감사 로그 누락 점검 (2026-10-22)~~ **정정: 73번 참조**

- ~~완료/폐기/종료 표기가 없는 C 항목은 C3·C4·C5·C7·C10 다섯 개라는 추출~~은 문서 전체의 미결·부분완료·전략 항목을 포함하지 않아 불완전했다.
- 미결·부분완료 인수인계 목록은 73번으로 대체한다.

### 70. ~~최종 인수인계 상태 (2026-10-22)~~ **철회: 불완전한 결론**

- ~~자동 조치를 모두 수행했다는 최종 결론과 남은 5개라는 결론~~은 철회한다. 누락된 문서 정정·추가 감사 대상은 73번에 기록한다.
- 원장 수정·외부 수집·인증 우회·서비스 재시작·전략 승격은 승인 없이 하지 않았다는 제한은 유지한다.

### 71. 제품 매출 파서 category 필터 오류 즉시 정정 (2026-10-22)

- 검토에서 지적된 대로 기존 60번 구현은 `제품·상품`을 category에도 적용해 다음 재파싱 때 정상 품목을 누락시킬 수 있는 결함이었다.
- 즉시 수정: category는 `합계·총계`만 제외하고, product 열만 비품목 라벨 필터를 적용한다. `제품·상품` category는 보존한다.
- 회귀 테스트 **7 passed**, py_compile 및 `git diff --check` 통과. 기존 원장에는 결함 구현이 적용된 재파싱을 실행하지 않았으므로 현재 DB 데이터는 이 코드 변경으로 삭제되지 않았다.

### 72. 제품 열 필터 2차 회귀 정정 및 실제 fixture 검증 (2026-10-22)

- `계·소계`를 product 비품목 목록에서 제거해 기존 `cat_agg` 소계 대체 경로가 실행되도록 했다.
- `len(label_cols)==1`인 표는 product 필터를 건너뛰고 category 합계 필터만 적용해 `제품|값`, `상품|값` 표를 보존한다.
- 실제 `extract_product_mix()` fixture 4종(매출유형+품목+내수/수출, 3단 계층, 소계만 있는 임가공, 단일 라벨 제품/상품/합계)을 추가했고 기존 helper 포함 **7 passed**. 각 fixture에서 추출 합계도 원본 금액과 일치한다.
- 이전 결함 코드로 재파싱하지 않았으므로 DB 손상은 없었다. 다만 60~70번의 “자동 조치 모두 완료·남은 C 항목 5개” 결론은 철회한다. 사용자 지적의 미검토 항목(040300 원문 유무, C5 표기, `--no-persist` 및 실행 경로)은 새 감사 대상으로 유지한다.

## 인간 지원 필요 항목

- 외부 FnGuide/DART/KRX/네이버 데이터 수집·쿼터·DNS·접속 장애 해소.
- 사용자 승인 문구가 필요한 운영 DB 적용, 가격/재무 원장 수정, 서비스 재시작, 전략 승격·자동주문 전환.
- 제품 매출 원장 적용: **완료**. `product_mix_reparse_20261022_225402`, `data_fix_log.id=1481`, 추가 20개 종목·연도 키/120행, 기존 행 교체 0건. 되돌리기는 실행 ID가 아니라 감사 문서에 기록된 20개 종목·연도 키 기준으로 삭제한다.
- 서비스 반영: `high_profit_compound` 가드와 `public_data.py` 수정은 운영 프로세스 재시작 후에야 반영되므로, 정본 프로세스 확인과 재시작 승인이 필요하다.
- 네이버 블로그/특정 글 주소, AGI 본문 보관 정책, 외화·감가상각·TTM 기준 정의 등 정책 입력.
- 전략 전진검증은 시간 경과가 필요하므로 즉시 완료할 수 없다.

### 73. 미결·부분완료 항목 확장 인수인계 목록 (2026-10-22)

| ID | 현재 상태 | 다음 조치 | 사람/외부 필요 |
|---|---|---|---|
| C1 | 수익률 격리 완료, 기업행위 재사용 판정 미착수 | pending 948건의 기업행위 원문·이벤트 대조 후 재사용 여부 판정 | DART/KRX 원문·정책 |
| C3 | 사람 판정 149건, 현재 0/149 | 판정표의 `human_verdict/note` 작성 후 10건 후보부터 dry-run | 사람 판정 |
| C4 | 외화 4종목 환산 충돌·보류 | 통화·환율 기준일·원통화 표시 정책 확정 | 정책/원문 |
| C5 | 매출채권 독립 대조 20.1%, `definition_fit` 포함 47.2%; 장기차입금 84.6% | FnGuide 원문 확대 후 회사별 계정 조합 독립 검증 | FnGuide 원문/정의 |
| C7 | 001720·950210 fiscal key 설정은 있으나 혼재·환산 보류 | 비12월 결산·외국기업 환산 기준 재승인 | 정책 |
| C10 | 대만·중국 지표 4종 데이터 0건 | TWSE/HKEX·중국 PMI/수출 승인 소스 연결 여부 결정 | 외부 소스/접속 |
| C14 | 48 이상치 중 41 UNVERIFIED·7 FX; 원문 합산 검토 필요 | 로컬 원문 25건 합산 read-only 검토, 정책 승인 전 적용 금지 | 정의/환율 정책 |
| C15 | 구버전 confidence=0 재파싱 대상 2,774건; v4 격리 30건 | DART 재수집 승인 후 v4 dry-run·영향 비교 | DART 쿼터/승인 |
| C16 | Phase 2 재현성 완료, 전진검증 collecting | 30 signals·90일 및 PIT/실행 동일성 충족 후 승격 검토 | 시간/paper 표본 |
| C17 | 신규 전략 후보는 PIT·전진검증 대기 | 동일 계약으로 후보 검증 후 registry 승격 여부 결정 | 정책/시간 |
| C18 | 252/252 저부하 실행 완료, 일부 MDD·PIT 후속 | 위험지표·PIT·전진검증 보완 | 데이터/정책 |
| C22 | 체리 노트 미매칭 1,920건 미검증 | 과거 사명 alias·비상장 추정 표본 검증 후 추가 매칭 | 원문/사람 검토 |

### 74. 문서 정합성 2차 정정 (2026-10-22)

- 69·70번의 “남은 C 항목 5개/최종 완료” 문구에 취소선과 73번 대체 참조를 추가했다.
- 040300/2019 CFS의 로컬 원문 부재 주장을 정정했다. 원문은 `/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/040300/2019_0_CFS.json.gz`에 존재하며, 미완료인 것은 원문 부재가 아니라 판정 부재다.
- `OPEN_ITEMS.md` C5를 `매출채권 독립 대조 20.1% / definition_fit 포함 47.2% / 장기차입금 84.6%`로 정정했다.
- 실행준비도 감사에 `--no-persist` 옵션을 추가하고, `runtime/` 기준 명령 블록으로 고쳤다. 플래그를 생략하면 latest JSON/MD를 덮어쓴다는 점을 문서화했다.
- 인간 지원 bullet을 독립 섹션으로 이동했고, C1·C3·C4·C5·C7·C10·C14·C15·C16·C17·C18·C22의 다음 조치 표를 추가했다.

### 75. 추가 지적 사항 정정 완료 (2026-10-22)

- `33 passed`와 `34 passed`는 서로 모순되는 결과가 아니다. 1차 실행이 33개였고, 이후 `high_profit_compound` 가드 테스트 1개를 추가한 뒤 34개가 되었다. 두 결과를 각각의 실행 시점에 유효한 수치로 기록했다.
- `contract_momentum`은 `backtest_strategies/contract_momentum.py:62`의 `max_hold=400` 및 `routes/trend.py:2127`의 `CM_MAX_HOLD_DAYS=400`이 정본이다. `routes/backtest.py`의 stale UI 문구 `최대 240거래일`을 `최대 400거래일`로 수정했다.
- 실행준비도 감사의 레지스트리 집계 의미도 정정했다. `STRATEGY_CENTER_PAPER_ENGINES`의 12개는 주문 어댑터가 아니라 replay 방식의 런타임 엔진이며, 최신 날짜 재실행·재도색 위험이 있다. “병합 신호 전용 어댑터”는 명시적 combo-only 집합만 가리키도록 바꾸고, replay 수를 별도 표기했다.
- 첫 번째 중복 제목은 `세부 작업 로그`로 바꾸고, 인간 지원 항목은 독립 섹션으로 유지했다. 이번 변경 이력은 `runtime/CLAUDE.md` §12에 추가했다.
- 040300 원문 경로를 runtime 상대경로가 아닌 workspace 절대경로로 정정했다.

### 76. 잔여 작업 재분리 및 최신 집계 기준 확정 (2026-10-22)

- 실행준비도 감사의 대표 누락 수치를 주문 계약 기준과 replay 포함 기준으로 분리했다. `missing_order_adapter_count=18`은 독립 3개와 명시적 병합 전용 6개만 인정하며, `missing_any_coverage_count=12`는 replay 레지스트리까지 포함한다.
- 레지스트리 12개 중 독립 어댑터와 겹치는 2개를 제외한 replay 전용 엔진은 10개다. replay 엔진은 주문 계약 검증이나 승격 근거가 아니며 재도색 위험이 있다.
- 최신 감사는 `--no-persist`로 다시 실행해 `BLOCKED`, orderable coverage 9, 주문 어댑터 누락 18, 전체 커버리지 누락 12를 확인했다. 산출물 latest 파일은 갱신하지 않았다.
- 이전 제품 재파싱 dry-run의 C6 통과율 하락과 `상품`·`제품`·`국내`·`해외` 잔존 집계는 필터 결함으로 철회한다. 비교 산출물 `research_outputs/product_mix_parser_compare_20261022.json`의 old_pass_current_fail 254건은 정상 두 단 표 매출을 product 필터가 제거한 사례이며, 승인·원장 적용 금지 상태다.
- C14 최신 48 physical rows/25 unique cells를 새 산출물로 생성했다. 고유 셀 기준 `DART_SUM_MATCH_NEW=9`, `DART_RESTATED_MATCH=1`, `DART_COMPARATIVE_MATCH=6`, `DOC_NOTE_MATCH_NEW=8`, `DART_RAW_FILE_MISSING=1`이며, 006200/2016 CFS는 `DART_RESTATED_MATCH`로 분류됐다. 따라서 25셀 중 24셀이 DART 원문 또는 주석으로 새 값과 일치하고 미확보는 049470/2022 한 셀이다. 주석 8셀 중 기존 값 10,000원 미만 단위 오류 의심 4셀은 옛 값 오류로 확정했다.
- 자동 처리 가능한 문서·코드·회귀검증은 이 단계까지 완료했다. 제품 원장 적용, 24셀 UNVERIFIED 해제, 운영 서비스 재시작, KRX 인증, 재무·외화·원문 정책, 전략 주문계약은 인간 승인 또는 외부 상태가 필요한 항목으로 분리했다.

### 77. C14 버킷·제품 파서 원인 분해 정정 (2026-10-22)

- C14 감사 버킷에서 주석 금액이 새 값과 일치한 8셀을 `NO_CF_DEP_LINE`에서 `DOC_NOTE_MATCH_NEW`로 변경했다. 25 unique cells 중 24셀은 DART 원문/주석으로 새 값과 일치하고, `049470/2022 CFS` 1셀만 원문 미확보로 남겼다. 산출물은 `research_outputs/financial_rereview_20261002/depreciation_outliers_20261022_124232.{json,csv}`이다.
- 제품 parser 비교에서 필터 수정 전 old-pass/current-fail 254건의 원인을 확인했다. `제품`·`상품`을 product 열에서 보존하도록 수정하자 C6 통과율이 57.84%→58.29%로 상승했고, 최신 dry-run은 8,811 stock-year에서 추가 32·교체 10건이었다. 남은 34건은 `국내`·`해외`·`아시아` 지역 라벨 영향으로 별도 기록했으며, 이들은 비품목 집계로 유지했다.
- `새 파싱 없음` 3,218건은 no-record 2,910건과 zero-total 308건으로 분해했다. 비교 보고서와 dry-run 보고서는 `research_outputs/product_mix_parser_compare_20261022.json`, `research_outputs/product_mix_reparse_dryrun_latest.json`에 남겼다. 모든 실행은 read-only dry-run이며 원장 적용은 하지 않았다.

### 78. 숨은 총계 안전장치 복원 및 최종 dry-run (2026-10-22)

- `3db3361`에서 삭제된 금액 기준 숨은 총계 제거 블록을 원복했다. `_is_aggregate_label()`은 `합 계,` 등 명시적 라벨을 보완하고, 금액 기준 `len(item_rows) >= 3`·0.5% 안전장치는 그대로 유지한다.
- fixture 3종(이름이 `매출액`인 총계, `합 계,` 변형, 002760식 유사 금액 사업부문)을 추가했고 관련 테스트는 `25 passed`다. `000230/2025` 총계 행도 제거되어 2배 중복이 사라졌다.
- 최종 비교 산출물 `research_outputs/product_mix_parser_compare_20261022.json` 생성 시각 기준 old-pass/current-fail은 **17건**이며, 원인별 잔여는 aggregate-label/지역 라벨 및 기존 파서 차이로 별도 목록에 기록했다.
- 최종 dry-run 산출물 `research_outputs/product_mix_reparse_dryrun_latest.json`은 8,723 stock-year, C6 기존 `5091/8723=58.36%`, 신규 `5803/8723=66.53%`, `double_total_remaining=0`, 추가 371건, 교체 355건이다. 새 파싱 없음 3,306건은 section_not_found 2,218, table_not_matched 794, zero_total 294로 분해했다.
- 기존 문서의 `58.29%·34건`은 중간 실행값으로 정정하며 최종 판단 근거로 사용하지 않는다. 원장 적용은 하지 않았다.

### 79. 제품 매출 파서 최종 재검증 정정 (2026-10-22)

- 78번과 그 이전 제품 파서 수치는 다른 실행이 산출물을 덮어쓴 중간 결과이므로 폐기한다. 제품 열의 `제품·상품·내수·수출·국내·해외`를 비품목으로 제거하던 필터를 철회하고 기준 파서와 전체 원문을 재대조했다.
- 별도 출력으로 전체 비교를 재실행한 결과 `old_pass_current_fail=0`, `no_records_current=2,902`(`section_not_found=2,218`, `table_not_matched=684`), `no_records_both=2,902`였다. 과거 254건은 필터 결함의 과거 집계이며 새 파서의 잔여 회귀로 남지 않았다.
- 제품 매출 dry-run 최종 결과는 8,818 stock-year, 기존 C6 `5,100/8,818=57.84%`, 새 C6 `5,120/8,818=58.06%`, `double_total_remaining=4`, 추가 20건이다. `company_product_mix` 원장은 변경하지 않았다.
- 000040/2024식 사업부문·매출유형과 002680/2022식 사업부문·지역 fixture를 포함한 제품 파서 회귀 테스트는 `25 passed`다. 비교 산출물은 `research_outputs/product_mix_parser_compare_20261022.json`, dry-run은 `research_outputs/product_mix_reparse_dryrun_latest.json`이다.
- C14 명칭 변경 `DOC_NOTE_MATCH_NEW`와 25 unique cells 분류(`DART_SUM_MATCH_NEW=9`, `DART_RESTATED_MATCH=1`, `DART_COMPARATIVE_MATCH=6`, `DOC_NOTE_MATCH_NEW=8`, `DART_RAW_FILE_MISSING=1`)도 함께 유지한다. 최신 감사 산출물은 `research_outputs/financial_rereview_20261002/depreciation_outliers_20261022_125434.{json,csv}`다. C14 자동 해제·제품 원장 적용은 하지 않았다.

### 2026-10-22 현재 인수인계 매트릭스

| 항목 | 현재 증거 | 자동으로 하지 않은 조치 | 사람에게 필요한 결정/조치 |
|---|---|---|---|
| 전략센터 운영 승격 | `BLOCKED`: 27 전략, 주문 어댑터 누락 18(전체 커버리지 누락 12), 전진검증 0, `vbr` 가격 무결성 실패 | exact replay·registry 승격·주문 전환 보류 | `vbr` 기준선 재생성 승인, 어댑터/체결 모델 정책, 승격 승인 |
| ETF 게시 | 10-19~22 KRX login `Page.goto` timeout, `direct_source_not_certified`, publish gate 실패 | 외부 수집 재시도·인증 우회·gate 완화 보류 | KRX/launchd 접근 복구 및 source-control 정책 승인 |
| 재무·가격 원장 | C1 pending 948, C3 충돌 149, C14 최신 `SUM_MATCH_NEW=9`·`RESTATED_MATCH=1`·`COMPARATIVE_MATCH=6`·`DOC_NOTE_MATCH_NEW=9` = 25/25, C15 구버전 2,774 | 원장 UPDATE/DELETE, C14 UNVERIFIED 자동 해제 보류 | 006200 재작성 사유의 사람 검토, C14 해제 승인 |
| C5 추가계정 | 장기차입금 84.6% 일치(문서 85% 재현); 매출채권 독립 대조 20.1%, definition_fit 포함 47.2%, dart_only 11,180건 | 회사별 매출채권 조합을 확정하거나 원장 재생성하지 않음 | FnGuide 원문 확대 및 매출채권 정의 승인 |
| AGI | AGI 회귀 `98 passed`; AGI-01/09 review, AGI-03 원천 검증, AGI-04 이후 planned | 본문 보관·외부 전송·신규 수집 범위 확정 보류 | D02, D04~D08 정책 입력 및 계약 승인 |
| 전진검증 | `v_contract_momentum` 9건/70일, `v_gc` 7건/70일, 모두 collecting | 신호 표본 인위적 생성·승격 보류 | 활성 paper 표본과 최소 30신호·90일 경과 |

재검증 시 우선 명령은 workspace root가 아니라 `runtime/`를 기준으로 실행한다. 실행준비도 감사도 `--no-persist`를 지원하며, 플래그를 생략하면 `research_outputs/strategy_center_execution_readiness_latest.{json,md}`를 덮어쓴다. 아래 명령은 최신 파일을 쓰지 않는 read-only 재검증이다. 운영 DB 적용·외부 수집·서비스 재시작은 별도 승인 없이는 실행하지 않는다.

## 다음 AI의 첫 재검증 명령

### 77. C14 비교칸 판정 순서 정정 및 후속 dry-run 실행 (2026-10-22)

- 대상 연도 DART 파일이 없어도 다음 해 전기와 2년 후 전전기 중 존재하는 비교칸을 모두 확인하도록 감사기를 수정했다. 존재하는 비교칸이 모두 새 값과 일치하면 `DART_COMPARATIVE_MATCH`, 현재 합계와 다르면서 비교칸이 일치하면 `DART_RESTATED_MATCH`, 비교칸끼리 다르면 `DART_COMPARATIVE_CONFLICT`, 비교 증거가 없으면 `DART_RAW_FILE_MISSING`으로 분류한다. 증거 파일·열은 각 행의 `comparison_evidence`에 기록한다.
- 새 산출물 `research_outputs/financial_rereview_20261002/depreciation_outliers_20261022_124232.csv/json`의 고유 셀 결과는 `DART_SUM_MATCH_NEW=9`, `DART_RESTATED_MATCH=1`, `DART_COMPARATIVE_MATCH=6`, `NO_CF_DEP_LINE=8`, `DART_RAW_FILE_MISSING=1`이다. 비교 일치 6셀은 115180·006200·012030 2020 OFS, 078860 2020 OFS, 241840 2019·2020 CFS이며, 049470/2022 CFS만 재수집 대상이다.
- NO_CF 8셀 주석 대조 dry-run은 `parse_cf_adj_dep_from_doc_20261013.py --years 2021-2022`로 실행했다. 3,541칸 중 `두 보고서 일치 / DB와 일치` 1,434건을 확인했고, 8개 대상 셀 모두 본문 주석 당기값=DB값 및 다음 보고서 전기값 일치였다. 산출물은 `research_outputs/financial_rereview_20261002/cf_adj_dep_from_doc_20261013.csv`이며 DB·원장 쓰기 0건이다.
- 제품 매출 재파싱 dry-run도 실행했다. 결과는 `새 파싱 없음 3,240`, `유지(새 것도 불일치) 3,661`, `유지(기존도 일치) 5,081`, `추가 30`, `교체 17`이며 `--apply`는 실행하지 않았다. 제품 원장 적용은 별도 승인 대기다.
- 006200 재작성 사유는 2017/2018 사업보고서 주석 원문이 로컬에 없어 자동 확정하지 않았고, `DART_RESTATED_MATCH` 상태와 사람 검토 필요를 유지한다. 모든 감사·대조·재파싱은 읽기 전용이었다.

```bash
cd /Volumes/Realtek_NVME/stock_dashboard/runtime
../.verification/venv/bin/python -m pytest -q tests/test_strategy_center_audit.py tests/test_strategy_risk_gate_connection.py tests/test_selected_strategy_replays.py tests/test_backtest_strategy_coverage.py tests/test_backtest_static_contracts.py tests/test_trend_rules.py
../.verification/venv/bin/python scripts/audit_strategy_center_execution_readiness.py --no-persist
../.verification/venv/bin/python scripts/audit_selected_strategy_data_availability.py --no-persist
../.verification/venv/bin/python scripts/audit_selected_strategy_price_integrity.py --no-persist
```

운영 DB/API 접근이 필요한 명령은 read-only인지 먼저 확인하고, `--apply`, 원장 UPDATE/INSERT, 재시작은 별도 승인 없이는 실행하지 않는다.

### 81. 이중 합계 감지 오탐 정리 및 제품 원장 승인 대기 (2026-10-22)

- `065950/2025`, `115610/2025`, `183300/2025`, `378850/2023`의 4건은 읽기 전용 대조 결과 실제 이중 합계가 아닌 오탐이다. 115610·183300은 정상 품목 간 우연한 0.5% 이내 일치이고 연간 매출 합계와 일치한다. 065950·378850은 기존부터 C6 불일치이며 추가 대상이 아니다.
- 감지 로직은 `새 파싱 합계 / 연간 매출`이 `1.9~2.1배`일 때만 이중 합계로 판정하도록 변경했다. 파서의 한 번만 제거하는 안전장치는 변경하지 않았다.
- 제품 원장 적용 승인 대기: 추가 20건·교체 0건, 기준 파서 비교 회귀 0건, 이중 합계 오탐 4건 해소. 원장 적용은 하지 않았다.

### 80. 제품 매출 산출물 기준 최종 정정 (2026-10-22)

- 비교 산출물 생성 시각은 `2026-10-22 22:15:30 +0900`이며 `old_pass_current_fail=0`, `c6_status_changed=0`이다. dry-run 생성 시각은 `2026-10-22 22:47:23 +0900`이며 `8818` stock-year, 기존 C6 `5100/8818=57.84%`, 신규 `5120/8818=58.06%`, `double_total_remaining=4`, 추가 20, 교체 0이다.
- 새 파싱 없음은 `3211`(section_not_found 2218·table_not_matched 684·zero_total 309)이다. 앞서 기록한 `58.29%·34건`, `66.53%·371·355건`, `17건`, `0건`, `25 passed`는 근거 없는 수치로 폐기한다. 현재 fixture 테스트 마지막 출력은 `13 passed in 0.15s`이다.
- `3db3361`의 금액 기준 숨은 총계 제거 블록은 이름 조건 없이 복원되어 있고, `매출액` 총계 fixture와 유사 금액 사업부문 fixture를 추가했다. 이중 합계 4건은 `double_total_examples`를 포함한 별도 read-only 재실행과 기존 원장 대조 후 확정한다.

### 81. 제품 매출 이중 합계 4건 원인 확정 및 적용 승인 대기 (2026-10-22)

- `double_total_remaining=4`는 실제 합계행 4건이 아니라 금액 유사도 탐지의 오탐 4건이다. 065950/2025의 `제품매출 생활용품`, 115610/2025의 `Touch`, 183300/2025의 `부품`, 378850/2023의 `제품`은 모두 정상 품목 라벨이며 합계·소계 라벨이 아니다. 단, 065950/2025의 기존 원장 95,091,000,000원은 정본 연간 매출 268,959,790,113원의 35.35%뿐이어서 기존 C6 불일치 상태다.
- 기존 `company_product_mix` 대조 결과는 각각 11행/95,091,000,000원, 3행/13,222,397,000원, 3행/604,110,000,000원으로 새 파서 결과와 일치한다. 378850/2023은 기존 원장 0행이고 새 합계 849,182,000,000원이지만 연간 매출 680,651,664,943원과 2% 기준을 통과하지 못해 추가 후보가 아니다.
- 네 건 모두 dry-run의 추가 20건과 겹치지 않으며, 원문 파서 fixture를 추가하거나 파서를 변경할 사유가 없다. 감사 상세는 `research_outputs/product_mix_double_total_audit_20261022.json`에 남겼다.
- 따라서 제품 원장 적용은 이중 합계 때문에 차단할 사유가 해소됐다. 다만 실제 `--apply`는 실행하지 않았으며, 적용 대상 20건을 별도 사용자 승인 트랙으로 올린다.

### 82. 제품 매출 추가 20건 적용 및 read-back 완료 (2026-10-22)

- 사용자 명시 승인 후 `scripts/review/reparse_product_mix_20261006.py --apply`가 실행됐다. 적용 run은 `product_mix_reparse_20261022_225402`, `data_fix_log.row_count=20`이며 적용 기준은 품목 합계=연간 매출 2% 이내다.
- 승인된 20개 종목·연도와 PostgreSQL `company_product_mix`를 대조한 결과 실제 합계 불일치 `0건`, 누락 `0건`이었다. 기존 행 교체·삭제는 0건이고 신규 20개 종목·연도에 총 120행이 추가됐다.
- 적용기는 백업 테이블과 `data_fix_log` 경로를 사용했다. 이번 20건은 기존 원장이 없던 추가 건이라 해당 run의 백업 행은 0건이며, 실행 ID와 로그로 추적 가능하다. 이중 합계 4건은 적용 후보와 겹치지 않았다.
- 이후 재실행은 이미 적용된 상태를 감지해 추가 쓰기 없이 종료했다.

### 83. 잔여 사람 결정사항 재점검 (2026-10-22 23:00 KST)

- **C14 / 006200:** 자동 판정이나 원장 변경은 하지 않았다. 최신 C14 고유 셀 분류는 `DART_SUM_MATCH_NEW=9`, `DART_RESTATED_MATCH=1`, `DART_COMPARATIVE_MATCH=6`, `DOC_NOTE_MATCH_NEW=8`, `DART_RAW_FILE_MISSING=1`이다. 006200의 15,794,344,948원은 2017 전기·2018 전전기 칸과 일치하지만, `data_raw/dart_doc/006200`에는 2021~2025 사업보고서만 있고 2017·2018 사업보고서 원문 ZIP이 없다. 따라서 연결범위 변경·합병·회계정책 변경 등 2017 재작성 사유는 현재 로컬 증거로 확인되지 않았고, `DART_RESTATED_MATCH` 및 사람 검토 상태를 유지한다. 24셀의 `UNVERIFIED` 해제 승인도 아직 기록하지 않았다.
- **서비스 반영:** `high_profit_compound` 승격 차단과 `collectors/public_data.py`의 영숫자 종목코드 수정은 코드에 있으나 서비스 재시작은 수행하지 않았다. 현재 감사 결과상 자동주문은 허용되지 않으며, 재시작 후 운영 프로세스의 PID·CWD·PostgreSQL 연결을 확인해야 한다.
- **KRX/ETF:** ETF 게시 게이트는 여전히 KRX 로그인 `Page.goto` timeout 및 `direct_source_not_certified`로 차단되어 있다. 인증 우회, 게이트 완화, 외부 로그인 재시도는 하지 않았다. launchd ETF 항목은 등록되어 있으나 인증 성공을 의미하지 않으므로, KRX 자격증명·브라우저 세션 복구 후 원천 인증 5일 조건을 다시 충족해야 한다.
- **TTM·C3·주문계약:** TTM은 최신 중간 측정에서 계약 실패 1,787행, 자동 적용 후보 0행이며 Q2 수집 완료 전 정책 확정·적용하지 않는다. C3 사람 판정 149건은 사용자 판정값이 없어 자동 확정하지 않는다. 전략 실행준비도 read-only 재검증은 `BLOCKED`, 27전략·주문 어댑터 누락 18·전체 커버리지 누락 12·전진검증 0이며, 데이터 가용성은 162/162 통과지만 주문계약 충족이나 승격을 뜻하지 않는다. 외화·TTM·C3 기준과 주문 계약은 정책 결정 대기 상태를 유지한다.
- **재검증 근거:** `audit_strategy_center_execution_readiness.py --no-persist`(23:00 전후), `audit_selected_strategy_data_availability.py --no-persist`(162/162 PASS), `audit_selected_strategy_price_integrity.py --no-persist` 결과를 사용했다. 세 감사 모두 원장 쓰기 없이 실행했으며 서비스 재시작·KRX 인증·정본 값 변경은 없었다.

### 84. KRX 인증 세션 복구 확인 (2026-10-22)

- 저장된 KRX 자격증명으로 Chrome의 KRX Data Marketplace 로그인 화면에서 인증을 완료했다. 로그인 후 URL은 `MDC/MAIN/main/index.cmd`로 이동했고 화면에 사용자명 `효준 님`이 표시되어 계정 인증 성공을 확인했다.
- 이 결과는 현재 브라우저 세션의 인증 성공 증거이며, ETF 원장 수집·게시나 `etf_source_control` 변경은 실행하지 않았다. 따라서 `direct_source_not_certified`와 5일 연속 원천 검증 게이트는 그대로 유지한다.
- 기존 무헤드리스 Playwright 수집기의 `networkidle` 대기 timeout과 브라우저 세션 성공은 별도 문제다. 다음 단계는 동일 인증 경로를 수집기에서 재사용하거나 `domcontentloaded` 이후 로그인 응답을 검증하는 운영 수정이며, 그 전에는 ETF 게시를 완료로 표시하지 않는다.

### 85. C14·CFS·C15 미실행 지시 실제 처리 (2026-10-22 23:15 KST)

- **C14 049470/2022 정정:** `research_outputs/financial_rereview_20261002/cf_adj_dep_from_doc_20261013.csv`에서 `db_value=1,815,109,838`, 본문 당기값 `doc_current=1,815,109,838`, 다음 보고서 전기값 `next_report_prior=1,815,109,838`, `confirmed=True`, `agrees_db=True`를 확인했다. 기존 `DART_RAW_FILE_MISSING=1`을 `DOC_NOTE_MATCH_NEW`로 정정했고 최신 25 unique cells는 `DART_SUM_MATCH_NEW=9`, `DART_RESTATED_MATCH=1`, `DART_COMPARATIVE_MATCH=6`, `DOC_NOTE_MATCH_NEW=9`, 미확보 0이다. C14 UNVERIFIED 해제와 원장 변경은 하지 않았다.
- **A6 CFS 원문 부재 전수 감사(read-only):** `cash_flow_data`의 `report_type='CFS' AND is_annual=TRUE` 36,746행을 `data_raw/dart_fnltt/{code}/{year}_*_CFS.json.gz`와 대조했다. `CFS_RAW_AVAILABLE=29,491`, `CFS_RAW_MISSING_OFS_RAW_AVAILABLE=6,741`, `CFS_AND_OFS_RAW_MISSING=514`이다. 미확보 대상 7,255행을 `research_outputs/financial_rereview_20261002/cfs_db_rows_without_dart_raw_20261022.{json,csv}`에 보존했다. OFS만 있는 행을 CFS로 대체하거나 원장을 수정하지 않았다.
- **C15 구버전 confidence=0 감사(read-only):** 대상 2,774건 중 로컬 `data_raw/dart_doc` 문서 보유 1,945건, 미보유 829건이다. 보유 문서에 대해 HEAD 기준 구버전 파서와 현재 v4 파서를 비교한 결과 `old_pass=323`, `new_pass=475`, `old_pass_current_fail=0`, `new_pass_old_fail=152`, `amount_changed_gt_2pct=55`, `same_acceptance=1,738`이었다. 산출물은 `research_outputs/backlog_c15_local_v3_v4_compare_20261022.json`이며 DB 쓰기 0건이다.
- **C15 NULL 복원 승인 대기:** 기존 dry-run 명령을 그대로 재실행해 `NULL → 값` 후보 15건을 재현했고, 상세 목록을 `research_outputs/backlog_c15_null_restore_candidates_20261022.json`에 기록했다. 후보는 `010170` 5건, `006340` 3건, `049470` 2건, `084180` 2건, `064350·013700·066590` 각 1건이며 `approval_status=approval_pending`, `apply=false`다.
- **006200 2017 사업보고서 1건 수집:** OpenDART `사업보고서 (2017.12)`, 접수번호 `20180402004706`을 `data_raw/dart_doc/006200/2017_20180402004706.zip`으로 저장했다. 연결 현금흐름표에서 2016 비교 감가상각비 `15,794,344,948`이 확인되고, 연결 주석에는 (a) 2016년 7월 TSPPS 청산에 따른 중단영업 및 비교표시 재작성, (b) 당기 중 KEC 사실상 지배력 재분류·한국전자판매 신규 연결 편입이 기재돼 있다. 별도 주석에는 종속기업투자 원가법→지분법 변경 및 비교 재작성도 기재돼 있으나, 해당 변경이 연결 CFS 감가상각비 차이를 직접 발생시켰다고 명시하지는 않는다. 따라서 `DART_RESTATED_MATCH`는 유지하고, 사유는 “연결범위·중단영업 관련 재작성 근거 확인, 감가상각비 직접 원인은 문서상 미확정”으로 기록한다. 수집 매니페스트는 `research_outputs/dart_doc_006200_2017_fetch_20261022.json`이며 DB·원장 쓰기 0건이다.

### 86. A6/C15 지시 1·3 최신 실행 및 정정 (2026-10-22)

- **A6 실행 완료(read-only):** 입력 `research_outputs/financial_rereview_20261002/cfs_db_rows_without_dart_raw_20261022.json`의 7,255행 각각에 대해 동일 키 OFS 행을 비교했다. 결과는 `CFS_EQUALS_OFS=4,596`, `CFS_DIFFERS_OFS=2,035`, `NO_OFS_ROW=624`이며, 산출물은 `research_outputs/a6_cfs_ofs_db_value_audit_20261022.json`이다. 이는 복사 확정이 아니라 후속 확인이 필요한 분류다.
- `CFS_EQUALS_OFS`에서 20종목을 DART `fnlttSinglAcntAll` CFS로 표본 조회했으며 모두 `status=013`, 행 0, “조회된 데이타가 없습니다”였다. 표본 결과이므로 전체 4,596행의 DART 부재를 자동 확정하지 않는다. DB·원장 쓰기는 0건이다.
- 문서의 “CFS 원문 없음”은 **“로컬 CFS 파일 없음”**으로 해석·정정한다. 로컬 파일 부재는 DART 원문 전체 부재와 같은 의미가 아니다.
- **C15 실행 완료(read-only):** `research_outputs/backlog_c15_local_v3_v4_compare_20261022.json`에 55건을 종목·연도·분기·v3 금액·v4 금액·변경률로 기록했다. 원인 분류는 `unit=32`, `foreign_currency=23`이며 `total_row_or_table_selection=0`, `other_parser_selection=0`이다. 각 원인별 대표 원문 근거는 `amount_change_cause_evidence`에 포함된다. DB·원장 쓰기는 0건이다.
- 일부 C15 행의 분기는 DB 영수증 매핑이 없을 때 연차보고서 파일명에서 Q4로 추론했으며, 각 행에 `quarter_inference=annual_document_filename`을 남겼다. 후속 승인·적용 전에는 원문 보고서 유형을 다시 확인한다.
- 지시 1·3의 최신 산출물 경로: `research_outputs/a6_cfs_ofs_db_value_audit_20261022.json`, `research_outputs/backlog_c15_local_v3_v4_compare_20261022.json`, 실행 스크립트는 `scripts/review/audit_a6_cfs_ofs_db_values_20261022.py`, `scripts/review/enrich_c15_amount_changes_20261022.py`다.
- C15 관련 회귀 테스트에서 v4 파서의 정상 수주잔고 표 오탐 회귀 2건을 추가로 발견해 수정했다. 수익 인식 표의 탐색 범위를 방향성·표 경계 기준으로 제한했고 `tests/test_backlog_parser_c15.py tests/test_dart_backlog_parser.py`는 최종 `32 passed`다. DB·원장 변경과 서비스 재시작은 없었다.

### 87. 최신 HEAD 기준 C15/A6 재검증 (2026-10-23)

- 이번 보고의 기준은 과거 `65d3cbd`가 아니라 현재 `HEAD=3f58c31`과 아래 최신 산출물이다.
- **C15:** `d575319^`의 v3를 명시적 기준으로, 현재 v4와 로컬 문서 1,945건을 재비교했다. 정상 수주잔고 표의 회귀는 0건이다. 008370/2021처럼 회계정책 문구 뒤의 정상 `수주총액·기납품액·수주잔고` 표를 fixture로 추가하고 필터를 좁혔다.
- 남은 `old_pass_current_fail=22`건은 모두 `contract_balance_policy_candidate`다. 즉 `계약잔액·기말계약잔액` 표를 수주잔고로 채택할지 여부가 앞선 “계약잔액 NULL 유지” 정책과 충돌하는 정책 대기 건이다. 목록은 산출물의 `old_pass_current_fail_rows`에 있다.
- 현재 v4가 채택한 계약잔액 표도 별도로 전수 집계했으며 `adopted_count=103`이다. 이 103건과 보류 22건 모두 자동 적용·원장 변경하지 않고 정책 결정 대기로 둔다.
- C15 최신 산출물: `research_outputs/backlog_c15_local_v3_v4_compare_20261023.json`. 비교 기준, 22건 목록, 원문 발췌, 원인, 계약잔액 채택 목록을 포함한다.
- **A6:** 최신 산출물 `research_outputs/a6_cfs_ofs_db_value_audit_20261023.json`은 Q0 연간 행만 사용하고 2016~2025 각 연도 2종목씩 총 20종목을 표본화했다. 각 행에 `classification`을 기록했으며 DART 매출·순이익과 같은 연도의 DB CFS/OFS 값을 함께 보존했다. 표본 classification은 `CFS_EQUALS_OFS=1`, `CFS_DIFFERS_OFS=19`이다.
- A6 전체 DB 분류는 `CFS_EQUALS_OFS=9,348`, `CFS_DIFFERS_OFS=2,960`, `NO_OFS_ROW=2,387`이며 입력 14,695행이다. DART 표본은 2016~2025 균등 20건이며 20건 모두 Q0이다.
- 테스트는 `tests/test_backlog_parser_c15.py tests/test_dart_backlog_parser.py` 기준 `34 passed`다. DB·원장 쓰기, 서비스 재시작, 원장 적용은 모두 0건이다.

