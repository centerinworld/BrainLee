# 주식수 확정 — 2026-12-24 교훈과 재발 방지 (모든 세션 필독)

## 무슨 일이 있었나
1. 최우선인 주식수 확정을 하지 않고 BPS 적용(번호 24~42, 약 6,600칸)에 하루를 썼다. 확정 칸 수를 재지 않았고, 레인 점검 문구("적용 후보가 있으면 적용")가 방향을 정했다.
2. 저장된 자료를 점검하지 않았다. DB와 로컬에 이미 있었다: dart_disclosures(88만 제목), corporate_action_events(33,090행, old_shares→new_shares), dart_equity_issue_events(10,024행), data_raw/dart_doc(사업보고서 14,758), dart_xbrl(20,930), QDOC 압축(36,114).
3. KRX(보통주)와 DART 합계(우선주 포함)를 비교해 "21% 불일치"라고 잘못 보고했다. 보통주끼리는 98.3% 일치(21,117건 중 20,758). 남은 359건 중 32건은 앵커 1000배 단위 오류, 280건은 120일 안에 증자·감자 사건, 47건 설명 불가.
4. 수집 실행기 결함 3개(zsh 패턴 무일치, api_family 열 없음, zsh 예약변수 status)로 시작이 지연·중단됐고 55분을 놓쳤다.
5. Codex 작업 설명이 부실해(모집단·기준·출처 누락) 가짜 PASS, 모집단 불일치 REJECT, 기준이 다른 감사가 나왔다.

## 반영된 프로그램 수정
| 위치 | 내용 |
|---|---|
| `lanes/common_rules.md` | 모든 Codex 작업 앞에 붙는 규약: 보통주/합계 기준, 단위 결함, 모집단 불일치는 REJECT 사유 아님, 저장 자료 우선·DART 재호출 금지, 실제 산출물, 모의 실행, 러너 규칙 |
| `lanes/refill.sh` | 작업에 계약(POPULATION/READ-ONLY)이 없으면 자동 첨부, zsh nonomatch, 수집 감시(watchdog.conf가 있는 폴더) → 이상 시 `lanes/ALERT_FETCH.txt` |
| `scripts/ops/runner_preflight.sh` | 러너 시작 전 검사: `zsh -n`, 예약 변수 사용, py_compile, 3행 오프라인 모의 실행 |
| `scripts/ops/fetch_watchdog.py` | 진행 파일 정지(10분)·러너 사망·미완료 파일 감지, `--expect-files` |
| `codex_tmp/NEXT_ANCHOR_REQUESTS_1225_FINAL/run_1225.sh`, `run_share_open_manifest.py` | status → runstatus, setopt nonomatch, api_family 없는 주기 요청 허용 |
| `scripts/review/share_timeline_charts_20261224.py` | 종목별 주식수 선그래프(변동 없음/있음), 보통주 기준 |
| `tests/test_runner_preflight_watchdog.py` | 위 도구 시험 5개 통과 |

## 앞으로의 순서 (사용자 지시)
1. 작업 전에 상세 계획을 사용자에게 보고(목표·완료 기준·단계·호출량·DB 쓰기·종료 시각·위험).
2. 계획 전에 저장 자료 목록 작성.
3. 주식수 확정: 종목별 선그래프(변동 없음 먼저) → 변동 종목은 공시 본문(전·후 수량)으로 확인 → 공시 없으면 새 DART 호출.
4. 사건이 없으면 주식수는 변하지 않는다 → 종목당 한 번 확정, 매일 재측정 금지. 자기주식 취득·처분은 사건표에 없으므로 분기 공시·사업보고서로 확인.
5. Codex 결과는 표본을 원문에서 직접 계산하기 전에 판정에 쓰지 않는다. 두 출처가 어긋나면 상대가 틀렸다고 하기 전에 내 비교 기준(분류·단위·날짜)부터 점검.
