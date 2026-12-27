# Backend / Orchestrator restart checklist — 2026-11-15

## 분류별 개수

| 분류 | 개수 |
|---|---:|
| 커밋 확인 | 3 |
| 관련 테스트 통과 | 3 핵심 항목 + 8 최근 변경 테스트 파일 |
| 재시작 반영 확인 | 0 (현재 프로세스 시작 시각을 커밋 시각과 직접 비교할 권한 증거 부족) |
| 재시작 후 확인 대기 | 3 |
| 오케스트레이터 금지 | 1 |

기준: 저장소 HEAD `12675ec` (2026-11-14 19:02:52 KST), PostgreSQL/DB 쓰기 없음. 사용자가 지정한 `runtime/venv/bin/python` 경로는 존재하지 않았고, 저장소의 실제 실행 경로 `venv/bin/python`(`.venvs/py312b` symlink)로 해당 테스트를 실행했다.

## 다음 백엔드 재시작 반영 대기

| 항목 | (a) 커밋 | (b) 관련 테스트 | (c) 현재 실행 프로세스가 이후 재시작했는가 | (d) 재시작 후 확인 |
|---|---|---|---|---|
| signal_engine TTM 동일 basis — `492a253` | ✅ `492a253f` 2026-10-31 15:23:46, `signal_engine.py` | ✅ `tests/test_signal_data_gate.py`: 7 passed | 판정 보류. `lsof`는 PID 41669만 확인했지만 `ps`가 권한 거부되어 시작 시각을 커밋 시각과 비교하지 못함 | `/api/health`; 전략/신호 API에서 TTM 지표와 signal의 statement basis 일치, `logs/backend.launchd.log`에 traceback 없음 |
| data contract audit + valuation history per TTM — `cad7069` | ✅ `cad7069` 2026-10-31 15:34:54, 두 스크립트 | ✅ `tests/test_valuation_ttm_rebuild_guard_20261020.py`: 9 passed | 위와 동일: 재시작 시각 직접 증명 불가 | `/api/health`; TTM valuation 응답의 per-TTM 행/동일 basis; audit 실행 로그에 예외·쓰기 경고 없음. DB는 승인 없는 apply 금지 |
| 읽기 전용 작업 일지 API — `a6bc28f` | ✅ `a6bc28f` 2026-10-31 15:44:14, `main.py/routes/worklog.py/worklog_reader.py` | 전용 파일 미발견; 라우트 추가 커밋의 직접 API 테스트는 미확인 | 위와 동일: 재시작 시각 직접 증명 불가 | `GET /api/worklog/dates` 및 `GET /api/worklog/{date}` → 200; 빈 날짜/잘못된 날짜의 계약 응답; 프론트 build 결과 및 backend log traceback 없음 |

## A5 후속 / `price_provisional` 전수 grep 결과

`OPEN_ITEMS.md`에는 `price_provisional_rows` 관련 대기 항목이 남아 있다. 자동 정정 코드는 커밋됐지만 운영 스케줄러 반영은 다음 승인된 재시작 이후로 기록되어 있다. 10-08·12~15 공식행 백필과 10-16 공식 공개 후 처리는 별도 DB 쓰기 승인 없이는 실행하지 않는다.

재시작 후 확인: `price_provisional_rows` 당일 행 수가 당일 종목 수와 대략 일치하는지, KRX 대조 후 잔여 불일치 0인지, `check_price_vs_krx_daily.py` 경로가 실행됐는지 로그로 확인한다. 현재 테스트 `tests/test_price_provisional_auto_reconcile_20261026.py`는 5 passed, `tests/test_price_quality_metric_contracts.py`는 3 passed이다.

## 2026-11-01 이후 코드 변경 중 재시작 후 회귀 확인 대상

| 영역 | 확인된 코드 변경 | 관련 테스트 실행 결과 |
|---|---|---|
| `main.py/routes/` | worklog API, cell-status/재무 헤더, strategy-center shortfall, investor trends 등 | `test_strategy_center_top_five_status_20261114.py` 등 일부 직접 대상은 존재. 본 점검에서는 가격·쿼터·계약 테스트를 포함해 관련 파일 8개, 총 43 passed |
| `scheduler.py` | 일일 KPI/백로그·계약 관련 잡 및 수집 경로 | `test_dart_backlog_incremental_20261108.py`: 10 passed |
| `signal_engine.py` | TTM basis 일관성 | `test_signal_data_gate.py`: 7 passed |
| `collectors/` | DART backlog, FnGuide 쓰기 게이트/placeholder, 현금흐름 경로 | `test_api_rate_limiter_failure_reason.py`: 2, `test_dart_quota_routing.py`: 3, `test_fnguide_quota_coordination_20261025.py`: 4 passed |

참고: 11월 이후 최근 커밋에는 `main.py`, `routes/`, `scheduler.py`, `collectors/`의 변경이 있었고, 현재 HEAD는 그 변경을 포함한다. 테스트 통과는 코드 계약의 회귀 증거이며, 실행 중 서버가 해당 HEAD를 로드했다는 증거는 아니다.

## 실행 중 서버 / 재시작 증거

- `lsof -nP -iTCP:8000 -sTCP:LISTEN`: `Python` PID `41669`, `127.0.0.1:8000 LISTEN`.
- launchd job `gui/501/com.stock-dashboard.local`은 `running`, launch script는 `scripts/serve_foreground.sh`, CWD는 스크립트상 runtime이다.
- `ps`가 이 환경에서 `operation not permitted`를 반환해 PID 41669의 시작 시각을 확보하지 못했다. 따라서 (c)는 `확인 불가/보류`이며, 재시작됐다고 추정하지 않는다.
- 재시작 자체, 프로세스 종료, launchctl 변경은 하지 않았다.

## 오케스트레이터

`agent_orchestrator` 재시작은 **R9 최종 검토 통과 전 금지**. 이번 점검에서 오케스트레이터 재시작·launchctl 변경·외부 작업은 수행하지 않는다.

## 안전한 재시작 후 최소 확인 순서

1. PID/CWD/실행 명령과 서비스 시작 시각을 확인하고, 각 커밋 시각 이후인지 기록한다.
2. `/api/health`, worklog 2개 endpoint, TTM 관련 read-only API, price provisional 상태를 확인한다.
3. `logs/backend.launchd.log`에서 기동 traceback·import error·scheduler 등록 실패가 없는지 확인한다.
4. DB는 `connect_primary_db(readonly=True)` SELECT/read-back만 사용한다. 백필·apply·원장 변경은 별도 승인 없이는 하지 않는다.

