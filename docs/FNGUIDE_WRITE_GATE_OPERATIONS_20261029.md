# FnGuide 쓰기 차단 운영 기록

- 승인: `user_approved_20261029_fnguide_write_gate`
- 적용일: 2026-10-29
- 정책: `FNGUIDE_WRITE_GATE=1`이면 FnGuide 후보가 쓰기 직전에 공통 gate를 통과하지 못할 경우 해당 셀만 거부하고 `research_outputs/fnguide_gate_rejects_YYYYMMDD.jsonl`에 기록한다.

## 적용 위치

1. `com.stock-dashboard.local` launchd 환경변수
2. `com.stock-dashboard.numeric-recollect-fnguide` launchd 환경변수
3. `scripts/review/daily_numeric_recollect.sh` 실행 환경변수

공통 gate 호출자는 `collectors/fnguide_financial_collector.py`, `check_financial_integrity.py`, `scripts/fnguide_integrity_sync.py`이다. 재무 원장 자체를 이 작업에서 변경하지 않는다.

## 반영·검증

- 백엔드: `launchctl kickstart -k gui/$(id -u)/com.stock-dashboard.local`
- 별도 FnGuide 작업: plist 설치본을 갱신한 뒤 `launchctl bootout/bootstrap` 또는 `kickstart`
- 확인: `ps eww <pid>`의 `FNGUIDE_WRITE_GATE=1`, 8000/5173 응답, 감독 프로세스 아래 uvicorn 1개, 60초 PID 유지
- 다음 실행 확인: `fnguide_gate_rejects_YYYYMMDD.jsonl` 사유별 집계 및 최신 분기 1억 배수 유입 0건

## 되돌리기

사용자 승인 후 동일한 세 위치의 값을 `0`으로 바꾸고, 같은 launchctl 반영 절차를 실행한다. 되돌리기 전후의 plist·프로세스 환경변수와 FnGuide 로그를 각각 보존한다.
