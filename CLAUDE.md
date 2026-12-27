# 주식 대시보드 — Claude 필수 참조 문서

## 2026-11-09 최신 세션B 인수인계

- 공시 본문 CapEx 파서 `scripts/review/extract_capex_cf_table_v2_20261109.py`·`v3_20261109.py`는 표 단위 구조화까지 완료했지만 연결/별도 scope 독립 입증이 부족해 관련 6~7칸은 보류한다. 상세 결론은 `research_outputs/sessionB_capex_cf_table_v3_conclusions_20261109.json`이다.
- 기업행위 본문 파서는 107건 중 유형 61·주식수 쌍 14·비율 14·일관성 통과 7이며, 9xxxxx 거래소 공시 46건은 비율 추출 불가다. factor 164칸 확대 판정은 보류한다.
- F-7/F-8 순환 감사 공식 441칸은 DART 일치 405·불일치 13·원문 없음 19·계산 불가 4다. 세션B/C/D 로컬 DB·API는 차단되고 세션F만 DB 읽기가 가능하다. 최종 KPI(`kpi_claude_check_20261109_postfx2`)는 독립 분모 89,793·확정 89,268·예외 418·검증 불가 48·미해소 107·해소율 99.8808%이며 11-10 정식 측정에서 재확인한다.

---

## ⚠️ CLAUDE 필수 행동 규칙 (모든 세션에서 자동 적용)

> **이 섹션은 Claude가 반드시 따라야 할 행동 규칙입니다. 예외 없이 적용됩니다.**

### 프로젝트 경로·DB (필수)

- **실제 프로젝트 위치는 `/Volumes/Realtek_NVME/stock_dashboard/runtime/`이며 코드 수정·git 작업은 이곳에서만 한다.** `/Applications/stock_dashboard`는 현재 존재하지 않는 경로(별칭 아님)다. 상위 폴더는 공용 데이터 루트(`.git`은 `.git.retired`로 은퇴, 코드 복사본 만들지 않음).
- **운영 DB = PostgreSQL**(`.env` `POSTGRES_DATABASE_URL`, 데이터 `postgresql16/`). 연결은 `db_compat.connect_primary_db()`. `stock.db`(SQLite)는 레거시 스냅샷 — 운영 판단 근거 금지, PG 실패 시 SQLite 폴백 금지(섹션 2).
- `/Applications/stock_dashboard`, `/System/Volumes/Data/Volumes/...` 사용·하드코딩 금지. 경로는 `Path(__file__)` 기준 또는 `/Volumes/Realtek_NVME/stock_dashboard/...`.
- 키움 REST는 등록 IP에서만 인증됨 — 8050 알림이 오면 포털 허용 IP에 등록(섹션 4).

### ETF 보조 원천 정책

- `ETF_check/secondary_composition_collector.py`는 네이버 전체 구성과 토스 상위구성을 감사용으로만 저장한다. KRX PDF `etf_pdf_full_*`가 정본이며 보조 원천의 날짜 불일치·실패는 정본을 덮어쓰거나 미편입 판정에 사용할 수 없다.

### launchd 로그 경로 규칙

- launchd plist의 `StandardOutPath`/`StandardErrorPath`에는 외장 볼륨(`/Volumes/...`)을 사용하지 않는다. launchd가 시작 전에 로그 파일을 열 때 `EX_CONFIG`(종료 코드 78)가 날 수 있으므로 `/tmp`를 쓰고, 실행 스크립트가 시작 후 실제 로그를 외장 볼륨으로 리다이렉트한다.

### 숫자 데이터 규칙 (필수 — 2026-10-03, 모든 AI 공통)
> **⛔ 최우선 원칙 0: DART 파싱값을 100% 신뢰하지 않는다 — DART 값은 원본 후보일 뿐, FnGuide(필수)·네이버(보조)와 연결·별도를 나눠 값 대조로 일치해야 확정. 불일치·반복 차이는 먼저 우리 파싱 오류를 의심하고 종목 특징(stock_collection_config fs_quirk:*)으로 기록. 목표 99.999%(2026-10-09 상향).**

- **재무제표·주가·현금흐름·수주잔고·재고자산·감가상각 등 숫자 데이터를 판정·수집·수정하기 전에 반드시 [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 를 먼저 읽고 그 기준대로만 작업한다.** 정답 소스·정의·판정 규칙·필수 절차·실패 사례·현재 상태·한계가 모두 그 파일에 있다(이 CLAUDE.md의 관련 규칙·이력은 2026-10-03 그 파일 부록 A로 이관).
- 기준(FnGuide vs DART, 지배 vs 전체 등)은 사용자 승인 없이 바꾸지 않는다. 숫자 데이터 작업 기록은 그 파일 §7에 남긴다.
- **미완료 항목 통합 목록(사용자 결정 필요·남은 작업·해결된 낡은 항목): [docs/OPEN_ITEMS.md](docs/OPEN_ITEMS.md)** — 작업을 끝내면 원문과 이 목록을 함께 고친다.
- **매매 신호(계좌현황 추세추종·매도시그널, 차트시그널, 매수후보 진입)는 [docs/SIGNAL_RULES.md](docs/SIGNAL_RULES.md)가 정본** — 코드는 `trend_rules.py` 한 곳. 다른 AI가 이어받을 현황은 docs/FINANCIAL_STATEMENTS.md §9-2-7.

### 서버 재시작 (필수 — 코드 수정 후 반드시 이 방법으로만)

> **직접 uvicorn kill 절대 금지.** launchd `KeepAlive:true` 때문에 kill 후 launchd가 자동 재시작 → 이어서 수동으로 uvicorn 시작하면 두 프로세스가 공존함.
>
> **2026-08-23/24 재발 확인**: `launchctl kickstart -k`만으로도 구 프로세스가 무거운 연산 중이면 SIGTERM을 못 받아 고아 프로세스로 남는 사고가 2회 발생(포트 없이 CPU만 계속 점유, 전체 서버 체감속도 저하의 원인이었음). **반드시 아래 안전 스크립트를 사용할 것** — 재시작 전후 PID를 비교해 고아를 자동 탐지·정리한다.

```bash
# ✅ 권장(2026-08-25 신규) — 고아 프로세스 자동 탐지·정리까지 포함
bash /Volumes/Realtek_NVME/stock_dashboard/runtime/scripts/safe_restart_backend.sh

# ✅ 기존 방법(고아 프로세스 재발 가능 — 재시작 후 반드시 `ps aux`+`lsof -i :8000`으로 직접 확인할 것)
launchctl kickstart -k "gui/$(id -u)/com.stock-dashboard.local"

# ✅ 완전 정지 후 시작
/Volumes/Realtek_NVME/stock_dashboard/runtime/stop.sh
/Volumes/Realtek_NVME/stock_dashboard/runtime/start.sh

# ❌ 금지: kill <pid> 후 nohup uvicorn ... &  → 서버 2개 생김
```

### 세션 시작 시
- **이 파일을 먼저 읽는다.** 파일 내용으로 프로젝트 구조를 파악하고, 불필요한 파일 열람을 최소화한다.
- 작업 전 필요한 정보가 이 파일에 있으면 파일을 새로 열지 않는다.
- **ETF/ETN 정보는 장중(09:00~15:30) 수집 금지.** ETF/ETN 수집은 장 마감 후 배치(야간/새벽 백필 포함)로만 수행한다.
  - 예외(2026-10-28 사용자 승인 "etf 가격 수집해"): 스탁이지 연동 ETF(약 50개)만 평일 15:19 하루 1회 KIS 현재가 조회 — `scripts/ops/stockeasy_1520_snapshot.py snapshot` → `stockeasy_price_1520` 테이블. 다른 ETF/ETN 장중 수집은 계속 금지.

### 작업 완료 시 (필수 — 자동으로 수행)
다음 중 하나라도 해당하면 **이 파일(CLAUDE.md)을 반드시 업데이트**한다:
- [ ] 새 파일 생성 (routes/, collectors/ 등)
- [ ] API 엔드포인트 추가/변경/삭제
- [ ] DB 테이블/컬럼 추가 또는 스키마 변경
- [ ] 프론트엔드 컴포넌트 추가/이동 (줄번호 포함)
- [ ] 스케줄러 잡 추가/변경
- [ ] 버그 수정 (재발 방지를 위해 "알려진 이슈" 섹션에 기록)
- [ ] 환경변수/설정 추가
- [ ] 기존 동작 방식 변경 (단위, 포맷, 로직)

**업데이트 위치**: 해당 섹션을 직접 수정 + 섹션 12(변경 이력)에 날짜와 함께 **정말로 1~3문장만** 기록.

> 🪙 **토큰 최적화 규칙 (2026-09-03 재도입, 2번째 재발)**: 이 CLAUDE.md는 `/Volumes/Realtek_NVME/stock_dashboard/runtime`에서 세션이 시작될 때마다
> **전체가 자동으로 컨텍스트에 로드**됩니다(858KB → 2026-09-03 기준 142KB로 축소). 섹션 11이 2026-07-17 archive 분리 후 6주 만에
> 다시 774KB로 재폭증했던 원인은 항목마다 수백~수천자짜리 상세 리포트를 그대로 붙여넣었기 때문입니다. 재발 방지:
> 1. 변경이력 항목은 **한 줄~세 줄 요약만**. 근거 SQL/CSV/실험 결과/장문 분석은 `docs/` 또는 `scratch/`에 날짜 붙인 별도 파일로 만들고 CLAUDE.md에는 파일 경로만 링크.
> 2. 섹션 12는 최근 20~25개 항목만 유지. 초과분은 오래된 것부터 [docs/CLAUDE_CHANGELOG_ARCHIVE.md](docs/CLAUDE_CHANGELOG_ARCHIVE.md) 맨 아래로 이동.
> 3. CLAUDE.md에 새 표/코드블록/장문 설명을 추가하기 전, 그 정보가 정말 "매 세션 필요"한지 먼저 판단할 것 — 1회성 조사·검증 결과는 CLAUDE.md가 아니라 `docs/`에 남긴다.

### Codex/Claude 병렬 작업 시 충돌 방지 규칙

> **Codex와 Claude가 동시에 이 프로젝트를 수정함. 충돌 방지 필수.**

- 작업 시작 전 `git pull --rebase` 로 최신 코드 동기화
- **같은 파일을 동시에 편집하지 않는다** — 작업 파일을 CLAUDE.md 상단에 미리 명시
- 코드 수정 후: 서버 재시작 필수 — `scripts/safe_restart_backend.sh` 권장(위 규칙 참조). 프론트 수정 시 `cd frontend && npm run build` 먼저
- Python 코드 수정 = 서버 재시작 없이는 변경 미반영 (uvicorn은 모듈 캐시)
- **routes/*.py, ETF_check/routes_etf.py 수정 시**: 서버 재시작 필수
- DB 스키마 변경 시: 다른 AI가 같은 테이블을 수정 중인지 반드시 확인

### 토큰 절약 규칙
- 파일 전체를 읽기 전에 이 문서에서 줄 번호를 확인하고 해당 범위만 읽는다.
- DB 스키마 확인 → 섹션 2 참조 (init_db.py 열지 않음)
- API 엔드포인트 확인 → 섹션 3 참조 (routes/*.py 열지 않음)
- 컴포넌트 위치 확인 → 섹션 6 참조 (App.jsx 전체 스캔 안 함)
- 전체 API/스케줄러/테이블 목록 → `docs/API_ENDPOINTS.md` · `docs/SCHEDULER_JOBS.md` · `docs/DB_TABLES_PG.md` (자동 생성, 수동 편집 금지 — 해당 코드를 바꾼 뒤 `scripts/ops/gen_*_doc.py` 재실행)

> 📦 **재무/현금흐름 무결성 선행 규칙 · FnGuide급 신뢰도 운영 규칙** → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A

## 0. 사이트 구조(2026-09-27 전면 개편) — 먼저 [docs/SYSTEM_MAP.md](docs/SYSTEM_MAP.md)(자동 생성 압축 지도)를 읽고 필요한 파일만 열 것

- 진입: `stock.leanguy.cloud/` **Stock Hub**(4개 선택 + 관리자) → `/info/<탭>` Stock Info · `/lab/<탭>` Stock Lab · `newsinfo.cloud` Key Indicator(별도 사이트, 코드 `/Volumes/Realtek_NVME/AI System/codex/ceo-briefing-platform/frontend`, `hubbar.js`로 허브 바 주입) · `/llm/` Stock LLM(Brian_RAG :8888, **폴더명은 `Brian_RAG`**, 서버 프록시 `routes/llm_proxy.py`, 관리자 로그인 필요) · `/admin/<탭>` 관리자.
- 프런트: `frontend/src/main.jsx → hub/Root.jsx`(History 라우터 `hub/router.js`). **탭 구성의 정본 = `hub/modules.js`**(모듈별 섹션·탭 키). 화면 렌더는 여전히 `App.jsx`의 `activeTab` 스위치 — `App({module, tab})`이 URL을 받고 `setActiveTab`은 URL 이동(모듈 간 이동 포함). 새 탭: modules.js 섹션에 키 추가 → App.jsx `NAV_ITEMS`/`NAV_DEFS`에 아이콘·라벨 → 렌더 스위치. 아래 섹션 6의 App.jsx 줄번호는 이 개편으로 약 +110줄 밀렸다(근사치, `grep -n 'const 이름 ='`).
- **디자인**: 클린 라이트(newsinfo와 동일 팔레트: 파랑 `#1a73e8`, 배경 `#f4f6fb`, 선 `#e2e6ef`). 토큰은 `index.css :root`(레거시 변수명 `--bg-dark`·`--accent-mint`·`--text-secondary`는 이름만 유지하고 값이 라이트), 허브·앱바·관리자 CSS는 `hub/hub.css`. 기존 화면의 인라인 다크 색은 `scripts/ops/light_theme_codemod.py`(pass1~4, 파일 첫 줄 마커로 재실행 방지)로 일괄 변환 — **새 코드는 인라인 hex 대신 `var(--surface/--line/--text/--primary…)`를 쓸 것**. 잔여 개별 화면 디테일은 페이지별 후속 작업.
- **관리자 인증**: `POST /api/admin-auth/login`(routes/admin_auth.py) → 서명 쿠키 `sd_admin`(8h, HttpOnly). `security_gate._owner_ok`가 이 쿠키를 API 토큰·Cloudflare Access와 같은 owner 자격으로 인정. 비밀번호는 `.env` `ADMIN_PASSWORD_HASH` — **최초 설정은 이 PC에서 `http://localhost:5173/admin` 접속 시 뜨는 설정 화면**(`POST /api/admin-auth/setup`, 미설정+터널 아닌 요청만 허용, 인터넷 경유는 403) 또는 `scripts/ops/set_admin_password.py`. 미설정 시 로그인 503 fail-closed. `/api/sysmap/*`는 관리자 전용(OWNER_GET_PREFIXES).
- **시스템 현황**(`/admin/system_map`): `system_map.py`가 코드·API·스케줄러·데이터 계보(테이블→쓰는 파일→읽는 API→화면)를 소스에서 자동 집계, 소스 fingerprint가 바뀌면 정적 부분 재계산·화면 15초 자동 갱신. 데이터 신선도·수집 실행은 기존 `collection_health.DATASET_CONTRACTS`를 재사용 — **새 수집 데이터는 그 계약(또는 `system_map.EXTRA_DATASETS`)에 등록하면 지도에 나타난다.**
- 신규 백엔드: `routes/admin_auth.py`(/api/admin-auth) · `routes/hub.py`(/api/hub/status, 허브 모듈 가동 표시) · `routes/llm_proxy.py`(/llm) · `routes/system_map.py`(/api/sysmap). vite preview 프록시에 `/llm` 추가(`frontend/vite.config.js`, launchd 재시작 필요).
- 토큰 최적화: 이 파일 변경 이력은 최근 12개만 유지(`scripts/ops/trim_claude_changelog.py`, 초과분은 `docs/CLAUDE_CHANGELOG_ARCHIVE.md` 맨 아래로 이동). 코드 탐색은 SYSTEM_MAP → grep → 필요한 줄만.

---

## 1. 프로젝트 구조

```
/Volumes/Realtek_NVME/stock_dashboard/            # 공용 데이터 루트 (git 아님, .git.retired)
├── postgresql16/  stock.db(레거시 SQLite)  reports/  logs/  browser_profiles/  antigravity_workspace/venv/   # 삭제 금지
└── runtime/                                       # ★ 운영본 = 유일한 git 저장소 (LaunchAgent com.stock-dashboard.local)
    ├── main.py            # FastAPI 앱 + 라우터 등록 (~7,370줄) — 서버 진입점(:8000)
    ├── scheduler.py       # CollectionScheduler, 루프 116개 (~6,080줄) → docs/SCHEDULER_JOBS.md
    ├── signal_engine.py   # 시그널/스크리너 계산 (~6,200줄)
    ├── tenbagger_engine.py / peak_monitor.py / kis_client.py / notifier.py(텔레그램)
    ├── config.py          # .env 로드 (DATABASE_URL, IS_POSTGRES)
    ├── db_compat.py       # ★ sqlite3 스타일 API를 PostgreSQL로 라우팅 — connect_primary_db()
    ├── db_utils.py / database.py / models.py
    ├── runtime_pg_bootstrap/  # sitecustomize.py: 스크립트의 sqlite3.connect를 PG로 리다이렉트(PYTHONPATH로 주입)
    ├── routes/            # FastAPI 라우터 41개 → 목록 docs/API_ENDPOINTS.md
    ├── collectors/        # 외부 수집기 47개 (kis/krx/dart/kiwoom/yahoo/fnguide/…)
    ├── backtest_strategies/  backtest.py(래퍼)  # 전략 43개 파일, 백테스트/전략센터
    ├── ETF_check/         # ETF 수집·검증 (crontab, 별도 routes_etf)
    ├── employment_monitor/  Sector_define/  hs_trade_lab/   # 고용정보 / 섹터정의 / 수출입 HS
    ├── scripts/           # 배치·백필·운영 스크립트 ~300개 (ops/ 하위: gen_*_doc.py, quant_indicators_cron.py 등)
    ├── tests/  verification/  scratch/(일회성 분석)  research_outputs/  docs/  backups/
    ├── frontend/src/App.jsx  + views/*.jsx            # React SPA (~18,670줄, 섹션 6)
    ├── data/  data_cache/                             # 런타임 데이터(미추적)
    ├── launchd/  run/                                 # plist 사본
    └── .claude/hooks/     # session_start.sh(매 프롬프트 CLAUDE.md 지시 주입), session_stop.sh
```

- 문서: `CLAUDE.md`(이 파일, 매 세션 로드) · `hermes.md`/`hermes_change.md`(Hermes 에이전트 작업 현황/변경 로그) · `docs/*.md`(자동 생성 정본: SCHEDULER_JOBS / API_ENDPOINTS / DB_TABLES_PG, 아카이브: CLAUDE_CHANGELOG_ARCHIVE / CLAUDE_KNOWN_ISSUES_RESOLVED) · `PROJECT_MASTER.md`(폐기 안내 — 정본은 이 파일) · `docs/legacy/`(3~5월 SQLite 시대 문서, 참고용).
- 스크립트를 직접 실행할 땐 PG 라우팅을 위해: `cd runtime && set -a; . ./.env; set +a; PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 <script>`.
- **Python 환경(2026-09-25 전환)**: 운영 `runtime/venv` = 심볼릭 링크 → `.venvs/py312`(**Python 3.12.14**, numpy 2.2.6, pandas 2.3.3, pykrx 1.2.9). 롤백용 `.venvs/py311`(3.11.15, numpy 1.26.4, pykrx 1.2.4)과 패키지 목록 `.venvs/freeze_py311_20260924.txt`·`requirements-py312-candidate.txt`·`requirements-core.lock` 보존. 롤백: `rm venv && ln -s .venvs/py311 venv && scripts/safe_restart_backend.sh`. 절차·금지사항(pandas 3·Python 3.14·제자리 업그레이드 금지): `docs/HANDOFF_GITHUB_ADOPTION_20260924.md` §9. OpenDartReader는 PyPI 0.2.3이 ≥3.13을 요구해 3.11 venv의 순수 파이썬 패키지를 복사해 사용. 연구용 별도 venv: `/Volumes/Realtek_NVME/stock_dashboard/research_venv`(Python 3.11, numpy 2.4.6, vectorbt·alphalens-reloaded·quantstats·PyPortfolioOpt, DB 직접 접속 없이 `data_cache/research/*.parquet`만 읽음; alphalens `utils.py`에 월말 희소 날짜용 로컬 패치가 있어 재설치 시 재적용).

---

## 2. DB 스키마 및 저장 위치

### DB/저장 경로 강제 규칙 (2026-09-04)

> **운영 기준 DB는 PostgreSQL이다. 모든 운영 조회, 백테스트, 전략 검증, run registry 및
> `signal_experiment_ledger` 기록은 `.env`의 `POSTGRES_DATABASE_URL`을 그대로 사용한다.**

- 기본 연결은 반드시 `config.DATABASE_URL` + `db_compat.connect_primary_db()`를 사용한다. 백테스트 명령에서 `POSTGRES_DATABASE_URL`이나 `DATABASE_URL`을 `sqlite:`로 덮어써 PostgreSQL 라우팅을 우회하지 않는다.
- PostgreSQL 데이터 디렉터리와 프로젝트 데이터·캐시·연구 산출물은 모두 외장 SSD의 `/Volumes/Realtek_NVME/stock_dashboard/` 아래에 둔다.
- `/Volumes/Realtek_NVME/stock_dashboard/runtime/`은 **LaunchAgent 운영본이자 유일한 git 저장소**다(상위 폴더는 공용 데이터 루트 — `postgresql16/`·`stock.db`·`reports/`·`logs/`). 코드는 runtime에서 수정하고, **대용량 데이터·산출물·DB 경로는 상위 정규 경로 `/Volumes/Realtek_NVME/stock_dashboard/...`를 쓴다**(runtime 하위에 새 대용량 데이터 생성 금지).
- `stock.db`는 레거시/오프라인 호환용 SQLite 스냅샷이다. 운영 성과 판정, 전략 채택·기각, 원장 기록의 근거로 사용하지 않는다. 독립 SQLite side DB가 꼭 필요한 경우에도 저장 위치는 외장 SSD 아래로 제한하고 용도를 명시한다.
- 운영 PostgreSQL 접속 실패 시 SQLite로 자동 또는 수동 폴백해 검증을 계속하지 않는다. 실패 원인을 해결한 뒤 PostgreSQL에서 처음부터 재실행한다.

### 주요 테이블

| 테이블 | 행수 | 핵심 컬럼 | 용도 |
|--------|------|-----------|------|
| `price_history` | 1023.7만 | stock_code, date, open/high/low/close, volume, inst_net_buy, frn_net_buy, ind_net_buy, **inst_net_buy_amt**, **frn_net_buy_amt**, **ind_net_buy_amt** | 일별 OHLCV + 투자자수급 |
| `stock_universe` | 5,459 | stock_code, stock_name, market, sector_large, shares_issued, market_cap, per, pbr, roe, roa | 전 종목 마스터 |
| `financial_data` | 20.1만 | stock_code, year, quarter, revenue, operating_profit, net_income, total_assets, total_equity, eps, bps, is_annual | 재무제표 |
| `peak_holding` | 366 | stock_code, stock_name, buy_price, current_price, quantity, entry_date, is_active, strategy, profit_pct | 가상매매 보유 |
| `peak_trade` | 818 | stock_name, tx_type(buy/sell), price, quantity, profit, strategy | 가상매매 거래내역 |
| `portfolio` | 10 | stock_code, quantity, avg_price, bought_at | 실제 포트폴리오(PG 정본 — SQLite 자동복구 제외, 섹션 9) |
| `portfolio_snapshot` | 4,482 | snapshot_date, stock_code, close_price, quantity, eval_amount, profit_pct | 일별 스냅샷 |
| `portfolio_tx` | 86 | stock_code, tx_type, quantity, price, tx_date | 거래내역 |
| `signal_config` | 26 | scope, name, label, logic_type, params, is_active | 시그널 설정 |
| `signal_result` | 1.4만 | config_id, stock_code, signal(green/yellow/red), score | 시그널 결과 |
| `stock_meta` | 2,784 | stock_code, float_shares, shares_outstanding | 유동주식수 |
| `short_sell_daily` | 393.4만 | bas_dt, stock_code, short_qty, borrow_bal_qty, borrow_bal_pct | 대차잔고/공매도 |
| `buy_candidates` | 31 | stock_code, target_price, memo | 매수 후보 |
| `watchlist` | 191 | stock_code | 관심종목 |
| `telegram_channels` | 14 | channel_id, channel_name | 텔레그램 채널 |
| `report_files` | 2.6만 | stock_code, sector, report_date, file_path | 섹터 보고서 |
| `backtest_runs` | 3,209 | run_id, status, total_return_pct, trades_json | 백테스트 결과 |
| `backtest_equity_curve` | 33.6만 | run_id, date, equity, source(engine/realized_pnl/realized_pnl_assumed_100m/mtm_reconstructed) | **PK `(run_id,source,date)`, 조회는 뷰 `backtest_equity_curve_best_v`(engine>mtm>realized>assumed, `quality` 컬럼), `backtest_common._save_result`가 자동 저장(`backtest_equity.py`)** ★2026-09-24 신설 — 백테스트 자산곡선 저장 통일(`equity_json`은 전부 비어 있음). `research/build_backtest_equity_curves_20260924.py`·`reconstruct_mtm_equity_20260924.py` |
| `price_coverage_gap_reviewed` | 524 | stock_code, event_date, previous_date, reason, evidence | ★2026-09-24 신설 — 원본이 없어 못 채우는 coverage_gap의 사유·근거(감사가 `coverage_gap_reviewed`로 분류, 재검토 방지) |
| `price_history_fix_backup` | 449.7만 | run_id, stock_code, date, old_*/new_* OHLCV, reason | 모든 가격 교체/삽입의 백업(삽입은 old NULL) — 롤백용. `data_fix_log`와 run_id로 연결 |
| `strategy_feature_snapshot_rebuild[_adj[_legit]|_v3]_20260924` | 18.1만 | strategy_feature_snapshot과 동일 컬럼 | 생성기 재실행 결과(원본 미변경). `_adj`=기업행위 4분류 전부 수익률 0, **`_adj_legit`=DART확정+발행주식수 근거 있는 것만**, **`_v3`=adj_legit+시점 정합 TTM PER/PBR(`--ttm-valuation`, 권장; 기존 `valuation_history.per`는 분기별 정의가 달라 삼성 PER 60/144/52처럼 무효)**. 검증: 원본(raw) 라벨은 역분할·감자의 가짜 상승을 양성으로 셈 — label_10x_24m 양성 1,474(1.23%)→adj_legit 980(0.82%)/adj 813, label_3x_12m 10,176(6.83%)→8,885(5.96%). 변경 행의 96%가 창 안에 마스크 이벤트 보유. **⚠ 기저율 문구 정정(2026-09-26)**: 위 0.82%/1.23%는 옛 18.1만 행 스냅샷(v2/v3) 기준이며, 현재 운영 `strategy_feature_snapshot`(v4, 190,609행)의 실측 기저율은 label_10x_24m 1,171건(0.61%)·label_3x_12m 9,432건(4.95%) — 인용 시 v4 값을 쓸 것 |
| `strategy_feature_snapshot` | 19.1만 | **정본(2026-09-25)=v4 생성기 결과: `scripts/build_strategy_research_dataset.py --adjust-jumps --legit-only --ttm-valuation`(폐지 보통주 포함·시점 정합 TTM PER·기업행위만 수익률 0). 월간 재생성=`scripts/refresh_feature_snapshot_monthly.py`(스테이징→점검→교체). 백업 `strategy_feature_snapshot_legacy_20260925`.**  snapshot_date, stock_code, close_price, market_cap_억, per, pbr, ret_20d/60d/120d, dist_high_252, vol_ratio_20d, supply_20d_억, label_2x/3x_6m/12m, **forward_max_ret_24m/36m, label_3x/5x/10x_24m, label_5x/10x_36m**, heuristic_score, model_score_6m/12m | 전략 연구용 월말 피처 스냅샷 + forward 라벨 + 휴리스틱/ML 점수. `scripts/build_strategy_research_dataset.py`가 생성/전량 재구축. ★신규(2026-07-05) / **2026-08-08 24·36개월 라벨 7컬럼 추가** — 실제 10배 종목은 중위 609일(1.7년) 소요라 기존 12개월 창으로는 86.9%가 관측 불가였음. 라벨 유효구간: 24m는 스냅샷 ≤2024-08-07(126,879행), 36m는 ≤2023-08-08(97,188행). 기준율 label_10x_24m 1.50% / label_10x_36m 2.37%. **모든 라벨은 비율 스케일(1.0=+100%) — 3배=2.0, 5배=4.0, 10배=9.0** |
| `investor_trading_daily` | 452.0만 | bas_dt, stock_code, indv_net, inst_net, frgn_net | ⚠️ deprecated — 원천 API 폐지, 매수전용 오염값. 사용 금지(대체: `kiwoom_investor_daily`, 섹션 9 참조) |
| `foreign_holding_daily` | 10.8만 | bas_dt, stock_code, frgn_hold_pct | ✅ Kiwoom ka10008 경유 적재 중 |
| `kiwoom_investor_daily` | 472.8만 | stock_code, dt, ind_invsr, frgnr_invsr, orgn + 세부기관분류 | ✅ 키움 ka10059 (개인/외국인/기관 + 10개 기관세부) |
| `financial_source_snapshot` | 15.8만 | stock_code, year, is_annual, report_type, data_source('fnguide'), revenue, op_profit, net_income, verification_status | FnGuide 원본 스냅샷 (마스터) |
| `financial_anomalies` | 5,339 | stock_code, anomaly_type, severity, is_resolved | 재무 이상 분류 (unit_error/cfs_ofs/large_discrepancy 등) |
| `stock_collection_config` | 310 | stock_code, config_key, config_value | 종목별 수집 특성 (report_type/unit_verified 등) |
| `company_mapping_profile` | 1.7만 | stock_code('*'=공통), standard_key, source_system, account_id(XBRL), account_label_raw, confidence_score, valid_from/to, verified_by, is_active | 기업별 DART 계정 매핑 프로파일. 2026-07-21 확장: DART fnlttSinglAcntAll 실계정id를 financial_data와 대조검증해 revenue/operating_profit/net_income/total_assets/total_equity 5개 키 기준 2,282종목 확정(is_active=1) + 검증대기 다수(is_active=0, review 큐) |
| `dart_raw_accounts` | 112 | stock_code, year, quarter, report_code, fs_div, account_id, account_nm, thstrm_amount, rcept_no | DART 원문 계정 저장. anchor_mismatch 4종목 2022년 CFS 원문(DART account_id는 API 미제공) ★신규(2026-05-16) |
| `data_quality_issues` | 79 | stock_code, year, quarter, table_name, field_name, reason_code(SOURCE_MISSING/ANCHOR_MISMATCH 등), severity, is_resolved | Null Sentinel — ANCHOR_MISMATCH 4건(HIGH)+SOURCE_MISSING 75건(금융업 DART미제공) ★신규(2026-05-16) |
| `data_lock` | 6,840 | stock_code, year, table_name, is_locked, lock_basis('dart_verified'), lock_hash(md5) | Freeze 정책 — 2019~2022 DART 검증 완료 전량 잠금. financial 1,282건+cashflow 5,558건 ★신규(2026-05-16) |
| `fin_quarterly_validation_flags` | 51.8만 | stock_code, year, quarter, field, check_type(ANNUAL_CONSISTENCY/DART_FG_CROSS), dart_value, fnguide_value, annual_value, quarterly_sum, ratio, status(CONFIRMED/AMBIGUOUS/STRUCTURAL/OPEN), ai_verdict, notes | 분기 재무 3중 검증 (DART+FnGuide+AI). ★신규(2026-05-23) |
| `tenbagger_results` | 3,961 | stock_code, stock_name, total_score, axis1~6, reasons, run_time | 텐버거 발굴 엔진 결과 (6축 스코어링). ★신규(2026-06) |
| `tenbagger_daily_alerts` | 613 | alert_date, stock_code, stock_name, total_score, reasons, is_new(신규=1), best_reason(왜 최고 종목인지 분석), created_at. UNIQUE(alert_date, stock_code) | 텐버거 아침 알림 이력. tenbagger_morning_alert.py 실행시 저장. ★신규(2026-06-13) |
| `tenbagger_ai_analysis` | 8 | stock_code, analysis_text, created_at | DeepSeek 심층 분석 캐시(24h). ★신규(2026-06) |
| `dart_backlog_quarterly` | 1.8만 | stock_code, fiscal_year, fiscal_quarter, report_type, backlog_amount_krw, source_rcept_no | 수주잔고 분기별 추이. order_backlog와 병렬 저장. ★신규(2026-06) |
| `dart_cost_quarterly` | 6.7만 | stock_code, fiscal_year, fiscal_quarter, cogs, sg_a, gross_margin_pct | 원가 구조 분기별. cost_structure와 병렬 저장. ★신규(2026-06) |
| `dart_tenbagger_triggers_quarterly` | 10.4만 | stock_code, fiscal_year, fiscal_quarter, metric_name, metric_value, yoy_pct, trigger_level | 텐버거 트리거 지표 (BACKLOG_SURGE 등). ★신규(2026-06) |
| `kiwoom_credit_balance` | 408.9만 | stock_code, dt, credit_balance_qty, credit_balance_amt, credit_ratio, new_credit_qty, repay_credit_qty | Kiwoom ka10013 신용거래잔고(일별). tenbagger_engine credit_trend 우선 소스. 5년치 수집 진행중(max_pages=13). ★신규(2026-06) |
| `kiwoom_foreign_flow` | 30.9만 | stock_code, date, weight(외국인지분율%), frg_hold_qty | Kiwoom ka10008 외국인 지분율 추이. ★신규(2026-06) |
| `investor_flow_quarterly` | 9.0만 | stock_code, year, quarter, ind_net_sum, frgnr_net_sum, orgn_net_sum, trading_days, source | 투자자 분기별 순매수 집계(price_history 기반, 2018~2026, 3962종목). ★신규(2026-06-11) |
| `foreign_flow_quarterly` | 8.7만 | stock_code, year, quarter, frn_net_buy_amt_sum, frn_net_buy_qty_sum, trading_days, weight_end, source | 외국인 분기별 순매수 집계(price_history 기반, 2019~2026, 3890종목). ★신규(2026-06-11) |
| `dart_insider_holdings` | 6.2만 | stock_code, corp_code, officer_name, trade_type(취득/처분), shares, report_date, is_ceo | DART 임원 매매 공시. tenbagger_engine insider_signal 소스. ★신규(2026-06) |
| `order_backlog` | 2.1만 | stock_code, year, quarter, backlog_amount, backlog_normalized(백만원), data_source | 수주잔고 (건설/조선 등). ★신규(2026-06) |
| `cost_structure` | 5.3만 | stock_code, year, quarter, cogs_pct, sg_a_pct, gross_margin_pct | 원가율 구조. ★신규(2026-06) |
| `cost_breakdown` | 2.4만 | stock_code, year, quarter, material_cost, labor_cost, overhead | 원가 세부 분해. ★신규(2026-06) |
| `dilution_events` | 2.1만 | stock_code, rcept_no, event_type(CB/BW/EB/RIGHTS/BONUS), issue_amount, dilution_pct, conversion_price, put_option_date | 희석 이벤트. 건수 기반 리스크는 사용 가능하나, issue_amount는 12,015행(67.80%) / 1,238종목으로 **금액 기반 리스크는 부분완료**. DART 과거 문서 cp949/euc-kr 디코딩 보강 후 2020년 74.6%, 2021년 58.6%, 2022년 74.0%까지 복구. 목표 커버리지 80%+. `dart_disclosure_parse` 잔여는 대부분 만기전취득/자기전환사채/종속회사/권리락/가격확정 등 금액 필드로 해석하면 안 되는 레거시 행. ★신규(2026-06, 2026-07-21 보강) |
| `triple_pattern_daily` | 354 | stock_code, dt, triple_score, tenbagger_score, supply_signal | BigQuery 3배주 복합 신호 일별. ★신규(2026-06) |
| `valuation_history` | 6.6만 | stock_code, year, quarter, period_end, close_price, eps, bps, per, pbr, market_cap_억, **per_ttm, ttm_net_income(2026-09-25, 회계기간 TTM — `per`는 분기별 정의 상이라 비교 불가)** | 분기별 역사적 PBR/PER 밸류에이션 이력. financial_data+price_history 기반 계산. ★신규(2026-06-11) |
| `price_close_verify_log` | - | trade_date, sampled, compared, close_mismatch, mismatch_pct, status | ★2026-09-25 `scripts/verify_daily_close_vs_official.py`(스케줄러 `종가공식검증` 19:30) — 종가 표본 80종목을 pykrx 공식값과 대조, 불일치>5%면 텔레그램+실패 |
| `segment_revenue` | 2.6만 | stock_code, corp_code, year, quarter, segment_name, revenue(백만원), operating_profit(백만원), assets(백만원), report_type | DART 사업부문/세그먼트 매출. **⚠️ "95% 커버" 표기 주의**: 2,561종목(95.10%)은 `segment_name`이 `연결전체`(총계 1행)만 있어도 카운트된 값 — 실제 제품/사업부/지역별 세부 breakdown이 있는 종목은 **319종목(12.23%)뿐**(2026-07-29 재감사, `scripts/audit_segment_dilution_coverage.py`). 제품노출도 기반 신호에는 반드시 breakdown coverage(12.23%) 기준으로 판단할 것 — 95%는 "데이터 존재 여부"이지 "세그먼트 분해 가능 여부"가 아님. ★신규(2026-06-11, 2026-07-21 현황 정정, 2026-07-29 breakdown 커버리지 분리) |
| `program_trading_daily` | 3,484 | dt, market(KOSPI/KOSDAQ), prog_net_buy_amt(억원), arb_net_buy_amt(차익,억원), non_arb_net_buy_amt(비차익,억원), source | KRX 프로그램매매 일별. KRX MDCSTAT05301(KOSPI)/05401(KOSDAQ) Playwright 수집. 스케줄러 18:20 KRX프로그램매매 잡 등록완료, KRX 로그인 정상화 시 자동수집. ★신규(2026-06-13) |
| `dart_rd_patent_signals` | 2,501 | stock_code, rcept_no, rcept_dt, report_nm, signal_type(patent/tech_transfer/rd_contract/license), amount_krw, notes. UNIQUE(rcept_no, signal_type) | DART 특허/기술이전/R&D/라이선스 공시. dart_disclosures 파싱. 텐버거 엔진 연동(1년내 기술이전+3점/특허+2점/R&D+1점). ★신규(2026-06-15) |
| `analyst_pdf_extracts` | 461 | report_id(UNIQUE), stock_code, target_price, opinion, fwd_eps_1y, fwd_rev_1y, fwd_per, extracted_at, raw_text | PDF 보고서에서 gpt-4o-mini로 추출한 컨센서스 지표 캐시. routes/reports.py 자동 생성. ★신규(2026-07-05) |
| `earnings_signals` | 2,724 | stock_code, signal_type(turnaround/revenue_surge/profit_accel), ttm_eps, qoq_streak | TTM 실적 신호 자동 탐지. ★신규(2026-06-01) |
| `quant_major_indicator_catalog` | 301 | indicator_key(epic:N:M), epic_indicator_name, status, source_system, frequency, base_unit | EPIC 대체지표 카탈로그. ★신규(2026-06) |
| `quant_major_indicator_series` | 21.8만 | indicator_key, period_str(YYYY-MM), value, unit, source | 퀀트 주요지표 시계열. ★신규(2026-06) |
| `margin_balance_daily` | 9.3만 | stock_code, dt, credit_balance, collected_at | 신용잔고 일별 (kiwoom_credit_balance fallback용). ★신규(2026-06) |
| `live_orders` | 48 | order_id, parent_order_id, mode, strategy_key, stock_code, side, order_type, qty, limit_price, status, filled_qty, avg_fill_price, decision_reason | 실전형 주문 생애주기 마스터. `kis_paper_orders`(구)와 병행 기록. ★신규(2026-07-23, Codex A1 제안) |
| `live_order_events` | 96 | order_id, event_ts, event_type(SUBMITTED/FILLED/...), qty_delta, price, detail | 주문별 이벤트 로그. ★신규(2026-07-23) |
| `live_fills` | 48 | order_id, fill_ts, fill_qty, fill_price, cumulative_qty | 개별 체결 기록(현재는 단일체결만, 부분체결 확장 여지). ★신규(2026-07-23) |
| `live_cash_ledger` | 1 | ts, mode, delta_krw, balance_after, reason, ref_order_id | 페이퍼 현금원장(seed 1억원 기본, `KIS_PAPER_INITIAL_CASH`로 조정). ★신규(2026-07-23) |
| `risk_gate_decisions` | 1,982 | ts, stock_code, side, strategy_key, decision, reasons, gate_snapshot, order_id | A2 리스크게이트 판정 이력(전량 기록, 차단/통과 모두). ★신규(2026-07-23, Codex A2 제안) |

> 📦 **중요 단위 규칙(시가총액 억원·수급 백만원)** → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A

### 수급 공식 기준 (사용자 정책 2026-10-29)

- `price_history`의 수급 금액(`inst_net_buy_amt`, `frn_net_buy_amt`, `ind_net_buy_amt`)은 **키움 ka10059 장마감 순매수 금액(백만원)**을 정본으로 한다(`orgn`=기관, `frgnr_invsr + natfor`=외국인 합계, `ind_invsr`=개인).
- KIS `FHKST01010900` 장중 수급은 잠정·보완값으로 표시하며, 키움 장마감 값 수신 후 확정한다. 수량(주) 필드는 독립 검증 원천이 없어 `미검증`으로 표시한다.
- 정책 참조: `user_policy_20261029_supply_kiwoom_close`.

### DB 연결 패턴
```python
# 운영 주 DB 표준: .env의 PostgreSQL 연결을 유지
from db_compat import connect_primary_db
conn = connect_primary_db(timeout=30)

# SQLAlchemy (ORM 필요 시)
from database import get_db
db: Session = Depends(get_db)
```

`sqlite3.connect("stock.db")` 직접 연결은 독립 SQLite 도구 또는 명시적 레거시 점검 외에는 금지한다.
⚠️ 위 규칙과 별개로, 남아있는 legacy SQLite 도구도 `DB_PATH = "stock.db"`(상대경로) 직접 선언은 금지 — cwd가 어긋나면 빈 stray DB가 그 자리에 생성됨(2026-09-12 사고, 섹션 9 참조). 반드시 `from db_utils import STOCK_DB_PATH as DB_PATH`(절대경로) 사용.

### 지수/ETF 제외 필터 (price_history 조회 시 항상 적용)
```sql
WHERE stock_code NOT LIKE '%^%'   -- ^KS11, ^KQ11, ^IXIC 등
  AND stock_code NOT LIKE 'GC%'   -- 금 선물
  AND stock_code NOT LIKE 'CL%'   -- 원유 선물
  AND stock_code NOT LIKE '%-F'   -- 선물
  AND stock_code NOT LIKE '%=%'   -- 통화 (USDKRW=X 등)
  AND stock_code NOT LIKE 'NQ%'   -- 나스닥 선물
  AND stock_code NOT LIKE 'ES%'   -- S&P 선물
```

---
> **`stock_universe`는 종목당 1행**(2026-09-24~): 과거 base_date 스냅샷은 `stock_universe_history`로 이관(`stock_universe_history.py`, `update_from_krx` 종료 시 자동 실행, 백업 `stock_universe_backup_20260924`). 조회 시 base_date 조건 불필요.
> 행수는 2026-09-24 PostgreSQL 추정치. 전체 테이블(407개)·컬럼은 [docs/DB_TABLES_PG.md](docs/DB_TABLES_PG.md)(자동 생성: `python3 scripts/ops/gen_db_doc.py`).


## 3. API 엔드포인트

### 2026-10-25 주도주 조건 스크리너
- `POST /api/cash-conversion-signals/screen` — `cash_conversion_signals`의 종목별 최신행을 읽기 전용으로 조회한다. `rules`는 허용된 숫자/텍스트 필드와 연산자만 사용하며, `join=AND|OR`, `fs_div=CFS|OFS|ALL`, `limit`(≤500)·`offset` 페이지 조회를 지원하고 `truncated`/`has_more`를 응답한다(내부 `rn` 컬럼은 응답에서 제거).
- `ALL`은 종목별로 CFS와 OFS를 각각 최신행으로 유지한다. OR 조건은 `rn=1 AND (조건1 OR 조건2)`로 묶어 과거 분기 누수를 차단한다.

> 전체 459개 엔드포인트 — **정본은 [docs/API_ENDPOINTS.md](docs/API_ENDPOINTS.md)**(자동 생성: `python3 scripts/ops/gen_api_doc.py`)와 `http://127.0.0.1:8000/docs`. 라우터 파일은 `routes/*.py`, 등록은 `main.py`의 `include_router`. 새 라우트 추가 후 서버 재시작 → gen_api_doc 재실행.
> 예전 수기 목록(파라미터·캐시키 설명 포함)은 [docs/CLAUDE_API_SECTION_ARCHIVE_20260924.md](docs/CLAUDE_API_SECTION_ARCHIVE_20260924.md).

| 그룹(prefix) | 개수 | 그룹 | 개수 |
|---|--:|---|--:|
| `/api/tenbagger` | 46 | `/api/quant-major-indicators` | 6 |
| `/api/backtest` | 43 | `/api/consensus` | 5 |
| `/api/trend` | 28 | `/api/dart-excel` | 5 |
| `/api/signals` | 24 | `/api/cherry-screener` | 4 |
| `/api/dashboard` | 22 | `/api/company-intelligence` | 4 |
| `/api/us` | 19 | `/api/earnings-signals` | 4 |
| `/api/kiwoom` | 18 | `/api/ingest` | 4 |
| `/api/market-indicators` | 18 | `/api/insider` | 4 |
| `/api/global-macro` | 17 | `/api/cash-conversion-signals` | 3 |
| `/api/market-radar` | 15 | `/api/contract-advance-signals` | 3 |
| `/api/cafe-signals` | 14 | `/api/global-foreign-flow` | 3 |
| `/api/kis-trading` | 14 | `/api/inventory-sales-signals` | 3 |
| `/api/commands` | 13 | `/api/notices` | 3 |
| `/api/portfolio` | 11 | `/api/extra-signals` | 2 |
| `/api/reports` | 9 | `/api/investment-decisions` | 2 |
| `/api/detailed-analysis` | 8 | `/api/realtime` | 2 |
| `/api/employment-v2` | 8 | `/api/us-13f` | 2 |
| `/api/etf-check` | 8 | `/` | 1 |
| `/api/sector-rotation` | 8 | `/api/antigravity` | 1 |
| `/api/stock-analysis-rs` | 8 | `/api/market-regime` | 1 |
| `/api/us-virtual` | 8 | `/api/namu` | 1 |
| `/api/order-contracts` | 7 | `/api/peer-compare` | 1 |
| `/api/sector-define` | 7 | `/api/search` | 1 |
| `/api/telegram` | 7 | `/api/source-intelligence` | 1 |
| `/api/buy-candidates` | 6 | `/api/strategy-data-lab` | 1 |
| `/api/dart-contracts` | 6 |  |  |

핵심 규칙: 시그널 캐시키/TTL은 섹션 5, DB 연결은 섹션 2·8, 단위는 섹션 2 '중요 단위 규칙'.

## 4. 스케줄러 (scheduler.py)

> `CollectionScheduler`(scheduler.py)가 FastAPI 프로세스 안에서 스레드 루프 116개를 돌린다. **전체 잡 목록·시각은 [docs/SCHEDULER_JOBS.md](docs/SCHEDULER_JOBS.md)**(자동 생성: `python3 scripts/ops/gen_scheduler_doc.py`). 잡 추가/변경 시 등록부(`self._loops` 리스트 주석에 시각·설명 기재) 수정 후 재생성.
> DB 쓰기 잡은 `_DB_WRITE_JOBS`에 등록해 배타 락을 건다(읽기 전용/로깅 잡은 제외). 실패 잡은 자동 재시도하지 않는 것이 많으므로 결측일은 스크립트로 백필(`scripts/`).
> 키움 REST는 **등록 IP에서만 인증**된다. `키움IP감시`(24h/10분)가 공인 IP 변경을 감지해 8050이면 텔레그램 알림 — 알림의 IP를 키움 포털 허용 IP에 등록(2026-09-24).

### ETF 수집 스케줄 (crontab — ETF_check/scheduler.py)
| 시간 | 실행 모드 | 설명 |
|------|-----------|------|
| 20:30 평일 | `--once` | 메인 수집 (장 마감 후) |
| 23:30 평일 | `--retry` | 실패 종목 재수집 |
| 02:30 화~토 | `--backfill` | 전날 최종 백필 (재수집 실패 시 보완) |

현재 운영 원본은 KRX PDF 전수 + KIS CU 배율이다. ETF Check 표본 수집 단계와 `retry_etfcheck_k_sample.sh` 크론은 2026-09-19 중단했으며, KRX PDF/운용사 예외/KIS 배율 재시도만 유지한다.

### 퀀트 주요지표 자동 수집 (crontab — scripts/ops/quant_indicators_cron.py) ★신규(2026-06-13)
| 시간 | 모드 | 설명 | 소요 |
|------|------|------|------|
| 19:30 평일 | `daily` | 시장폭/대차잔고/기준금리/카지노공시 | ~37초 |
| 08:00 월요일 | `weekly` | K-Line BDI/BCI/BPI/BSI, SteelBenchmarker 중국 | ~5분 |
| 05:00 매월 12일 | `monthly` | KAMA/KOSIS/KTO/KPX/지하철/철도/관세청/ECOS 등 전체 | ~40분 |
| 05:00 매년 1월 20일 | `annual` | HIRA 의료통계, ITSTAT IPTV 가입자 | ~10분 |

**리스크 회피 설계**: FastAPI 서버와 완전히 분리된 별도 프로세스로 실행 (scheduler.py 내부 X, crontab으로만). PID 파일로 중복 실행 방지. 각 수집기 try/except 감싸 하나 실패해도 나머지 계속 진행. DB busy_timeout=300000(5분). 수동 실행: `python3 scripts/ops/quant_indicators_cron.py --mode all`

---

## 5. 공유 캐시 (_signal_cache, main.py)

```python
_signal_cache = {}
# 키 목록: 'market', 'trend', 'value', 'combo_candidates', 'combo_v2', 'trigger',
#          'stock_{code}', 'prices', 'macro'
# 값 구조: {'data': [...], 'at': time.time()}
# TTL: 시그널 1800초, 주가 300초

# routes/signals.py에서 접근 방법:
def _cache():
    import main as _m
    return _m._signal_cache
```

---

## 6. 프론트엔드 컴포넌트 (App.jsx)

- `frontend/src/views/LeadStockScreenerView.jsx` / 탭 키 `lead_stock_screener`: FCF·CAPEX·매출·현금전환·품질 플래그를 조건 행으로 조합하는 주도주 후보 스크리너. 300개씩 조회하고 `has_more`이면 '더 보기'로 같은 조건을 이어 조회한다(마지막 조회 조건을 ref로 고정). `revenue_mismatch_suspect`를 화면에 표시한다.

**App.jsx = 18,670줄**. ★2026-09-03 대규모 분리: `Screener`/`PeakView`(→`StrategyCenterView.jsx`)/`BacktestView`/`StrategyHub` 등 8개 컴포넌트가 App.jsx에서 `frontend/src/views/*.jsx` 개별 파일로 이동하고 `React.lazy()`로 로드되도록 변경(토큰 최적화, 섹션 11 참조). 아래 표는 2026-09-04 기준 재검증된 최신 줄번호. `const App = () => {`는 12896줄에서 시작.

⚠️ **분리 시 주의**: App.jsx 모듈 스코프에 있던 헬퍼 함수(`fmtKrw`, `fmtPctUs` 등)는 별도 파일(별도 ES 모듈)로는 자동으로 따라가지 않는다 — 분리 시 반드시 `frontend/src/utils.js`에 있는지 확인 후 명시적으로 import할 것. 2026-09-04에 이 누락으로 인한 `ReferenceError` 크래시 2건이 실제로 발생(섹션 9 참조).

### 별도 파일로 분리된 컴포넌트 (views/)
| 파일 | 탭 키 / 용도 |
|------|-------|
| `frontend/src/views/MarketIndicatorsView.jsx` | market_indicators |
| `frontend/src/views/MarketRadarView.jsx` | market_radar |
| `frontend/src/views/SemiconductorView.jsx` | semiconductor_sector (탭 렌더가 실제 사용하는 파일) |
| `frontend/src/views/SectorFollowupView.jsx` | sector_followup (MarketRadar 내부) / hot_sector |
| `frontend/src/views/SectorRotationView.jsx` | sector_rotation |
| `frontend/src/views/PeerCompareView.jsx` | peer_compare (NAV '동종기업 비교') ★신규(2026-09-24 운영 등록) — `/api/peer-compare/compare`, PostgreSQL `company_product_mix` 매출구성 |
| `frontend/src/views/QuantMajorIndicatorsView.jsx` | quant_indicators (내부에서 `CafeSignalsView.jsx`의 `QuantCafeSignalsPanel` import) |
| `frontend/src/views/CafeSignalsView.jsx` | QuantMajorIndicatorsView 내부 서브패널(단독 탭 아님) |
| `frontend/src/views/StockAnalysisRsView.jsx` | stock_rs |
| `frontend/src/views/TenbaggerProjectView.jsx` | tenbagger_proj (nav 라벨 "조건 필터") |
| `frontend/src/views/RiskGateMonitorView.jsx` | risk_gate — routes/kis_trading.py 리스크게이트/주문생애주기/현금원장 모니터 |
| `frontend/src/views/SignalImpactView.jsx` | signal_impact |
| `frontend/src/views/DartExcelView.jsx` | dart_excel |
| `frontend/src/views/StrategyCenterView.jsx` | trend (구 `PeakView`) ★2026-09-03 App.jsx에서 분리 |
| `frontend/src/views/Screener.jsx` | screener / 전략센터(StrategyHub) `hubTab==='stocks'` 내부 embed ★2026-09-03 분리 |
| `frontend/src/views/StrategyHub.jsx` | strategy_hub (내부에 Screener embed, `데이터 라우팅` 탭 포함) ★2026-09-03 분리 |
| `frontend/src/views/BacktestView.jsx` | backtest ★2026-09-03 분리 |
| `frontend/src/views/StockDecisionEvidencePanel.jsx` | 분석(`analysis`) 메인 화면 내부, 즉시 로드(lazy 아님) |
| `frontend/src/views/InvestmentDecisionTaskPanel.jsx` | 분석(`analysis`) 메인 화면 내부, 즉시 로드(lazy 아님) |
| `frontend/src/views/SectorSignalSummary.jsx` | macro(매크로 탭 최상단, `MacroDashboard`의 `<SignalBoard>` 바로 다음) 내부, 즉시 로드(lazy 아님) ★신규(2026-09-08) — `/api/sector-rotation/dashboard-summary` 카드 |
| `frontend/src/views/CherryNotesView.jsx` | cherry_notes(Lab '테마 리서치', 관리자 전용) ★신규(2026-10-17) — 체리형부 채널 정리, `/api/cherry-notes/*`(routes/cherry_notes.py, security_gate OWNER_GET_PREFIXES). 공용 종목 분석 창 `views/CompanyDrawer.jsx` |
| `frontend/src/views/EnergyOutlookView.jsx` | energy_outlook(Lab '테마 리서치', `React.lazy`) ★신규(2026-10-17) — 트릴리온 채널 원문 기반 에너지 투자 가이드, `/api/energy-outlook/summary·posts`(routes/energy_outlook.py, 분류 `energy_outlook.py`) |
| `frontend/src/views/GlobalForeignFlowView.jsx` | global_foreign_flow(`React.lazy`) ★신규(2026-09-08) — 아시아 5개국 외국인 자금흐름, `/api/global-foreign-flow/*` |
| `frontend/src/EtfCheckView.jsx` | etf_check (views/ 밖, src 바로 아래) |
| `frontend/src/utils.js` | API, isKRMarketOpen, isUSMarketOpen, fmtKrw, fmtPctUs 등 공유 유틸 ★2026-09-04 fmtKrw/fmtPctUs 추가 |
| `frontend/src/cellStatus.js` | 재무·현금흐름 칸 상태 매핑(기간 파서·필드 별칭·예외/검증불가 조회) |
| `frontend/src/App.jsx` `StockAnalysis` / `cellStatusFor` | 분석 화면 재무·현금흐름 칸의 예외·검증불가 배지 및 단위 일치 툴팁(현재 약 14346/14662줄) |

### App.jsx 내 컴포넌트 → 탭 키 → 시작 줄번호 → 위치 (2026-09-24 재생성, 줄번호는 편집 시 밀리므로 근사치 — 정확한 위치는 `grep -n 'const 이름 =' frontend/src/App.jsx`)
| 컴포넌트 | 탭 키 | 줄번호 | 위치 |
|---------|-------|--------|------|
| `SignalBoard` | (헤더 상시 노출) | 112 | module-level |
| `SignalSettings` | (settings 내부) | 835 | module-level |
| `SettingsView` | settings | 1016 | module-level |
| `EmploymentView` | employment | 1392 | module-level |
| `USInsightView` | (미국 인사이트) | 1553 | module-level |
| `TradeAnalysis2` | hs_trade2 | 1746 | module-level |
| `DartContractView` | dart_contracts | 3645 | module-level |
| `DetailedAnalysisView` | detailed_analysis | 5526 | module-level (isMobile prop) |
| `USStocksView` | us_stocks | 6047 | module-level (isMobile prop, 미국주식/스크리너/인사이트/바이오/13F 거물 동향 탭) |
| `BuyCandidateView` | buy_candidates | 7646 | module-level (changeStock/changeTab prop) |
| `PortfolioView` | portfolio | 8297 | module-level |
| `SectorReports` | reports | 9595 | module-level |
| `TenbaggerView` | tenbagger | 9707 | module-level |
| `MegatrendView` | megatrend | 10701 | module-level |
| `TelegramMentions` | telegram | 10901 | module-level |
| `ExportHealthView` | export_health | 11159 | module-level |
| `HardeningPlanPanel`/`TurnaroundWatchPanel`/`ConsensusRevisionPanel`/`CherryScreenerPanel` | exp_roadmap 내부 서브패널(pageTab: hardening/turnaround/cherry/consensus) | 11429/11544/12326/12416 | module-level |
| `ExperimentRoadmapView` | exp_roadmap (nav 라벨 "실험 로드맵") | 12649 | module-level |
| `WatchlistView` | watchlist | 13426 | App 내부 (closure) |
| `MacroDashboard` | macro | 13522 | App 내부 (`React.useState(() => function ...)` 패턴으로 안정화, closure) |
| `AIInsight` | insight | 18102 | App 내부 (closure) |
| `SystemStatus` | system | 18179 | App 내부 (closure) |

### 렌더 스위치 탭 (App.jsx ~18500줄대) — 2026-09-04 기준 확인된 키
```
macro / market_indicators / market_radar / analysis / us_stocks / quant_indicators
stock_rs / semiconductor_sector / detailed_analysis / buy_candidates / watchlist
portfolio / screener / strategy_hub / tenbagger / tenbagger_proj / sector_rotation
dart_excel / dart_contracts / megatrend / trend / reports / insight / system
export_health / telegram / settings / backtest / hs_trade2 / employment / etf_check
hot_sector / risk_gate / signal_impact / exp_roadmap
```
※ `global_econ` 탭은 2026-07-02부로 `ceo-briefing-platform` 프론트엔드로 이관되어 stock_dashboard 메뉴에서 제거됨.
※ 이 목록은 App.jsx 렌더 스위치의 `activeTab===` 조건을 grep한 결과이며, 전수 확인은 아님 — 새 탭 추가/삭제 시 이 섹션을 갱신할 것(섹션 상단 필수 행동 규칙 참조).

### 전역 상태 (App 최상위)
```javascript
const [activeTab, setActiveTab]          // 현재 탭
const [stockCode, setStockCode]          // 분석 중인 종목코드
const [portfolioAuth, setPortfolioAuth]  // 포트폴리오 인증
const API = (path) => path               // vite proxy → :8000
```

---

## 7. 환경변수 (.env)

```
KIS_APP_KEY / KIS_APP_SECRET          # KIS API (주가, 수급, 체결)
KIS_ACCOUNT_NO=63109821 / KIS_ACCOUNT_PROD=01
KRX_API_KEY=115C0F...                 # KRX (현재 data.krx.co.kr 접근 불가)
PUBLIC_DATA_API_KEY=93b5be...         # 공공데이터포털 (주가 OK, 투자자API 404)
DART_API_KEY / DART_API_KEY2 / DART_API_KEY3  # DART 3-key 로테이션 필수
TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID
TELEGRAM_API_ID / TELEGRAM_API_HASH / TELEGRAM_PHONE
KIWOOM_ENABLED=true                   # 키움 REST는 호출 IP 등록 필수(미등록 시 8050 오류)
KIWOOM_APP_KEY / KIWOOM_SECRET_KEY
KIWOOM_BASE_URL=https://api.kiwoom.com
KIWOOM_WS_URL=
ESTAT_APP_ID=                          # 일본 e-Stat API 앱ID(무료 가입 즉시 발급) — collectors/mof_japan_flow_collector.py, 미설정 시 스킵
```


**Python/라이브러리**: 위 섹션 1의 Python 3.12 환경 참조. pykrx 1.2.9는 import 시 `KRX_ID/KRX_PW` 미설정 안내를 출력하지만 종목 OHLCV는 동작(1.2.4와 동일값); ETF(`get_etf_ohlcv_by_date`)·전종목 일괄(`get_market_ohlcv_by_ticker`)은 두 버전 모두 불가. pykrx 호출을 `ThreadPoolExecutor` 안에서 돌리면 멈추므로 순차 호출할 것(0.03초/건).
---

- 가상매매 가드(`virtual_trade_guards.py`, 기본 적용, `.env`로 개별 해제): `VT_REGIME_FILTER`(KOSPI<MA60이면 모멘텀/돌파 신규진입 차단, v_recovery·value 제외) · `VT_EXPOSURE_LIMIT`(종목당 `VT_MAX_POS_PER_STOCK`=2, 섹터 `VT_SECTOR_CAP_PCT`=35%) · `VT_BREAKEVEN_STOP`(+`VT_BREAKEVEN_ARM_PCT`=10% 도달 후 본전 이탈 청산) · `VT_ENTRY_CONFIRM`=shadow(당일 등락<+3% 진입은 차단 없이 `virtual_guard_log` 기록, `enforce`로 전환 가능)

## 8. 핵심 코딩 패턴

> 📦 **현재가 조회 패턴** → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A

### Telegram 야간 알림 억제 (peak_monitor.py)
```python
_cur_h = datetime.now().hour
if not (8 <= _cur_h < 22):
    sent = False  # 22:00~08:00 알림 보류 (모멘텀 easy 등 오발송 방지)
```

### 시그널 stale-while-revalidate 패턴 (routes/signals.py)
```python
# TTL 내: 캐시 즉시 반환
# TTL 초과: 캐시 즉시 반환 + 백그라운드 갱신 시작 (_bg_compute)
```

> 📦 **수급 금액 단위 변환** → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A

### 라우터 등록 위치 (main.py 38~56줄)
```python
from routes.market_indicators import router as _market_indicators_router
app.include_router(_market_indicators_router, prefix="/api/market-indicators", tags=["market-indicators"])
```

### ETF 수집실패일 필터 패턴 (etf_inclusion_daily 조회 시 항상 적용)
```python
# etf_count=0 AND etf_amount=0 → 수집 실패일. 반드시 유효 데이터만 사용
valid_rows = [r for r in rows if (r["etf_count"] or 0) > 0 or (r["etf_amount"] or 0) > 0]
# get_available_dates에서도:
WHERE e.etf_amount > 0   -- 수집실패일 제외 필수
```

### 섹터 분류 기준 (sector_large만 신뢰)
```python
# sector_mid는 분류 오류 多 (e.g. 한국항공우주 → '상업서비스') — 사용 금지
# 섹터 분류·그룹핑은 반드시 sector_large 기준으로
sector = conn.execute("SELECT sector_large FROM stock_universe WHERE stock_code=?", (code,)).fetchone()["sector_large"]
```

### HS코드 공동 매핑 시 섹터 교집합 필터 (재발방지)
```python
# HS코드 단독 매칭은 이종업종 혼입 위험. 반드시 sector_large 교집합 필터 적용
# 예: extra_signals.py _get_hs_export_info() 참조
same_sector_codes = {r["stock_code"] for r in mc.execute(
    f"SELECT stock_code FROM stock_universe WHERE stock_code IN ({placeholders}) AND sector_large=?",
    all_codes + [own_sector]
).fetchall()}
```

> 📦 **종목별 수집 특성·FnGuide 동기화·데이터 소스 우선순위·DART 불일치 원칙·PER/PBR·EPS/BPS 계산** → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A

## 9. 알려진 이슈 & 제한사항

| 항목 | 상태 | 내용 |
|------|------|------|
| K-mydata | ❌ 인증실패 | KRX_API_KEY가 K-mydata용 아님 |
| 스탁이지 API 로그인 필수 | ⚠️ 운영 규칙(2026-10-26) | 2026-10-22부터 로그인 필수. `stockeasy_browser.py login`(사용자 소셜 로그인 1회)로 세션 유지, 풀리면 재로그인(하루 1회 텔레그램 알림). 무료 사이트 — 모든 작업 합계 하루 3회만 열고, 새 수집은 따로 열지 말고 `stockeasy_visit_extras.py`에 넣는다. **조회는 `stockeasy_browser.SLOTS`(거래일 3회)로만, 짧은 주기 폴링 재도입 금지**(24시간 연결 거부 반복의 원인) |
| ETF 일봉 price_history 공백 | ⚠️ 원인 미해결 | ETF 종가가 2026-06-05 이후 0/누락. 스탁이지 연동 ETF 48개만 `scripts/ops/backfill_stockeasy_etf_prices.py`로 보완. 일일 수집 경로 원인 조사 필요 |
| Gemini "세션 만료" 오판 | ✅ 수정됨(2026-10-26) | Gemini 화면 개편 때마다 본문 글자 기반 로그인 판정이 깨질 수 있음. 판정은 계정 아바타 링크(`gemini_browser.ACCOUNT_LINK_SEL`) 기준. '만료'가 뜨면 재로그인 전에 `logs/deep_research/*_topic_login_required.png` 진단 스크린샷부터 확인 |
| pykrx | ❌ Empty | KRX 서버 차단으로 빈 DataFrame |
| TWSE(대만) 외국인 순매수 수집 | ❌ 접속 차단(2026-09-08 확인) | `/rwd/`·`/exchangeReport/` 등 데이터 경로가 이 Mac 네트워크에서 WAF 307("FOR SECURITY REASONS")로 전부 차단됨(루트 도메인은 200으로 정상 — 데이터 경로만 선별 차단). Referer/User-Agent 조정, Playwright 풀브라우저 모두 동일하게 막힘 — IP/지역 기반 차단으로 추정. 대체 소스 없이는 `TW_FOREIGN_FLOW_USD` 수집 불가(`collectors/asia_foreign_flow_collector.py`의 `collect_tw_foreign_flow`는 코드는 있으나 상시 0건). 우회 시도(프록시/스푸핑)는 정책상 하지 않음. |
| 중국 북향자금(HKEX Stock Connect) 순매수 수집 | ⚠️ 미구현 | 사이트 자체는 접근 가능하나(hkex.com.hk 200) Historical-Daily 통계표가 JS로 동적 렌더링됨 — Playwright로 네트워크 캡처해 찾은 `/eng/csm/DailyStat/data_tab_daily_YYYYMMDDe.js`는 Turnover(거래대금)만 있고 실제 순매수(Net Buy/Sell) 필드가 없어 사용 불가. 실제 net flow가 나오는 엔드포인트는 날짜검색 인터랙션 뒤에 있는 것으로 추정되나 미확인 — 후속 조사 필요, `CN_NORTHBOUND_FLOW_USD` 현재 0건. |
| 공공데이터포털 투자자API | ❌ 404 | getStocInvtTrdnInfo 서비스 폐지 |
| foreign_holding_daily | ⚠️ 2026-09-23 이후 정지(2026-10-06 실측) | 이전 기록의 '06-08 정지'는 낡음. 외국인 지분율 최신값은 `kiwoom_foreign_flow`(9/23까지 정상) 사용 |
| ~~**crontab 잡 전체**~~ | ✅ 해결(2026-09-24 — 아래 해결 행) | macOS TCC가 cron의 외장 볼륨 쓰기를 거부(`/var/mail/brainlee`: `Operation not permitted`) → quant_indicators·HS daily_refresh·telegram·ETF 재시도·cron_3am 등 미실행. 사용자 조치: 전체 디스크 접근 권한에 `/usr/sbin/cron` 추가 또는 LaunchAgent 이전. 상세 [docs/SYSTEM_REVIEW_20260924.md](docs/SYSTEM_REVIEW_20260924.md) |

### 키움 REST API 확인된 엔드포인트 (URI: /api/dostk/stkinfo, Bearer 토큰)
| API-ID | 설명 | 필수 파라미터 |
|--------|------|--------------|
| `ka10001` | 종목기본정보 (PER/PBR/ROE/EPS/BPS/유동주식수/외국인지분율/시가총액/매출/영업이익/순이익) | stk_cd |
| `ka10002` | 증권사별매매 (당일 상위 브로커 매수/매도) | stk_cd |
| `ka10003` | 체결정보 (틱 체결 목록) | stk_cd |
| `ka10013` | 신용거래동향 (신용잔고 추이) | stk_cd, dt, qry_tp |
| `ka10015` | 일별거래상세 (거래량·투자자 수급 포함) | stk_cd, strt_dt, end_dt |
| `ka10058` | 투자자별매매상위종목 (invsr_tp별 순매수상위) | trde_tp, mrkt_tp, strt_dt, end_dt, invsr_tp, stex_tp |
| `ka10059` | **종목별투자자일별순매수** (개인/외국인/기관+10개 세부기관, 100행/page) | stk_cd, amt_qty_tp, trde_tp, dt, unit_tp | ✅ 수집기 정상(2026-07-21 수정, 2026-09-24 재실측): `trde_tp='0'`=순매수, `'1'`=매수, `'2'`=매도, `amt_qty_tp='1'`=금액(백만원)/`'2'`=수량. 005930 2026-09-23 순매수 = `price_history` 순매수와 1% 이내 일치. |
| `ka10095` | 관심종목 현재 시세 (복수 종목 동시 조회) | stk_cd |
| `ka10100` | 종목 상장기본정보 (상장일, 감사의견, 업종, 대형/중형/소형주) | stk_cd |

URI: /api/dostk/frgnistt
| `ka10008` | 외국인종목별매매동향 (외국인 보유주식수/지분율 추이) | stk_cd |
| `ka10009` | 외국인+기관 복합 (orgn_daly_nettrde+frgnr_daly_nettrde) | stk_cd |
| 글로벌 인텔리전스 PMI/중국 수출 | ⚠️ 미연결 | 안정적인 공식 무료 API를 아직 붙이지 못해 `CN_EXPORT`, `CN_PMI_MFG`, `EU_PMI_MFG`, `US_ISM_MFG`는 2026-07-17 기준 0건. FRED/World Bank 확장으로 정책금리·스프레드·세계무역량은 보강 완료. |
| **crontab 전 잡 실행 불가(macOS TCC)** | ✅ 해결(2026-09-24, 사용자가 `/usr/sbin/cron`에 전체 디스크 접근 권한 부여) | 2026-08-28~09-24 모든 cron 잡이 `Operation not permitted`(외장볼륨 쓰기 거부, `/var/mail/brainlee`)로 실행 안 됨. 권한 부여 후 테스트 잡으로 쓰기 성공 확인, 퀀트지표 weekly/monthly는 수동 캐치업. **재발 시 점검**: `/var/mail/brainlee` 의 `Operation not permitted`, 로그 파일 mtime. macOS 업데이트 후 권한이 초기화될 수 있음 |
| **가상매매 공통 하드스탑 미실행(2026-07-23~09-24)** | ✅ 수정(2026-09-24) | `_auto_hardstop_all_strategies`(전 전략 -10% 손절)가 V18 추천 빌드 안에서만 호출됐는데 V14/V18 장중 루프가 7/23 삭제되며 스케줄러에서 한 번도 안 돌았음(value -24~-45% 방치·HDC -10.5% 미청산 확인). 전용 루프 `가상매매공통손절`(장중 5분) 신설 + 본전스톱 추가. **재발방지**: 안전장치 함수는 다른 기능의 부산물 호출에 얹지 말고 독립 스케줄 잡으로 둘 것 |
| **삭제한 포트폴리오 행이 SQLite에서 부활** | ✅ 수정(2026-10-02) | 06:10 `PostgreSQL커트오버검증`이 PG 행수<SQLite 행수를 "뒤처짐"으로 보고 `sync_sqlite_bridge_delta.py`로 SQLite 스냅샷을 upsert → 09-29 사용자가 지운 49행이 원래 id로 되살아나 보유수량 이중 합산(172670 95,182주). `verify_postgres_cutover.POSTGRES_USER_MANAGED_TABLES`(portfolio/portfolio_tx/watchlist/buy_candidates)는 판정 제외 + 브리지도 거부. **사용자 관리 테이블을 새로 만들면 이 집합에 추가할 것.** |
| **백테스트 가격 = 원주가, 기업행위 보정은 전략별(공용 엔진은 없음)** | ⚠️ 알려진 한계(2026-10-06) | 신호는 끊긴 원주가로 계산되고, 보정(진입가 보정·보유 재기준)은 14개 전략에만 있다. 공용 일반 엔진 9개 등은 무상증자·분할 가짜 손실 가능. 수정 계획: docs/REVIEW_PLAN_20261006.md §1·§4 W1~W3, docs/Stock_Strategy.md S28 |
---

> 📦 숫자 데이터 관련 이슈 12행 → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A

### 해결된 이슈 — 재발방지 규칙 요약 (전문: [docs/CLAUDE_KNOWN_ISSUES_RESOLVED.md](docs/CLAUDE_KNOWN_ISSUES_RESOLVED.md))
- **모바일에서 계좌현황(포트폴리오) 진입 불가**: `window.prompt`/`alert`/`confirm` 등 브라우저 네이티브 다이얼로그는 모바일 인앱 브라우저 호환성이 보장되지 않으므로 신규 UI에 사용 금지 — 항상 앱 내부 모달 컴포넌트 사용(기존 `window.confirm` 사용처 다수 잔존, 동일 부류 위험 후속 검토 필요). 또한 NAV_ITEMS가 기능 추가로 계속 길어지고 있으므로, 자주 쓰는 개인화 메뉴(계좌/매수후보 등)는 새 항목 
- **Screener/StrategyCenterView `fmtKrw`/`fmtPctUs` 스코프 버그**: 컴포넌트를 별도 파일로 분리할 때는 반드시 참조하는 모든 헬퍼가 import돼 있는지 확인(섹션 6 상단 경고 참조).
- **백테스트 market_cap 단위 오류 반복**: 500억+=500, 1000억+=1000, 5조+=50000 (억원 그대로)
- **ETF 수집실패일 오표시**: ETF 관련 쿼리 시 반드시 `WHERE etf_amount > 0` 또는 valid_rows 필터 적용
- **섹터 트렌드 오분류**: 섹터 분류는 반드시 `sector_large` 기준으로. `sector_mid`는 신뢰도 낮음
- **수출공동 표시 이종업종 혼입**: HS코드 기반 공동 매핑 시 반드시 sector_large 교집합 필터 필수

> 📦 **9-1 데이터 검증 규칙(EPS/BPS 신뢰 계층·shares_issued·외부 비교)** → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A

## 10. 고용정보 페이지 — 데이터 수집·로직 필수 참조

> **이 섹션을 먼저 읽지 않고 고용정보 관련 코드를 수정하지 말 것.**

### 파일 구조
```
employment_monitor/
├── routes_employment_v2.py   # FastAPI 라우터 (/api/employment-v2/*)
├── collect_labor_welfare.py  # WLB 수집기 (근로복지공단 고용보험)
├── collect_nps_monthly.py    # NPS 수집기 (국민연금 월별 신규/상실)
└── employment.db             # 고용정보 전용 DB (stock.db 아님)
```

### 두 데이터 소스의 본질적 차이 (반드시 이해할 것)

| 항목 | WLB (고용보험) | NPS (국민연금) |
|------|--------------|--------------|
| 테이블 | `wlb_monthly` | `nps_monthly` |
| 데이터 성격 | **스톡(Stock)** — 특정 시점 피보험자 총 수 | **플로우(Flow)** — 월별 신규취득/상실 건수 |
| 현재 보유 월 | `202505`(2026-05-04 수집), `202605`(2026-05-09~15 수집) | `202504`~`202603` 완전(2111~2151개사), `202604`~이후 대부분 미수집 |
| API 특성 | **날짜 파라미터 없음** → 실행 시점의 현재 데이터만 반환 | 월별 과거 조회 가능 |
| 용도 | 현재 피보험자 수 표시 | 기간별 순증감 계산 |

### ⚠️ WLB API 핵심 제약 (절대 잊지 말 것)
```
WLB API는 날짜 파라미터가 없다.
--month YYYYMM 은 DB 저장 레이블일 뿐, 과거 데이터를 가져오지 않는다.
즉, 언제 실행해도 항상 "실행 시점의 현재 데이터"만 수집된다.

현재 DB 상태:
- data_ym='202505': 2026-05-04에 수집 → 2026년 5월 초 시점의 피보험자 수
- data_ym='202605': 2026-05-09~15에 수집 → 2026년 5월 중순 시점의 피보험자 수
- data_ym='202504', '202506': 잘못된 레이블로 수집 → 이미 삭제됨

⚠️ 202505도 2026-05-04에 수집된 것. "2025년 5월" 데이터가 아님. 레이블 주의.
```

### NPS 데이터 해석 규칙
```
nps_monthly.data_ym = '202603'
  → 2026년 3월 한 달 동안 국민연금에 신규 가입한 인원(new_hires)과 상실한 인원(terminations)
  → net_change = new_hires - terminations (그 달의 순증감)

기간별 순증감 = 각 종목의 최신 data_ym 기준으로 N개월 net_change 누적합
(전체 통일 ref_ym 고정 방식 사용 금지 — 최신 데이터 있는 종목을 무시하게 됨)
```

### 이상값 필터에 대하여
```
⚠️ Claude가 임의로 이상값 필터(2000명 절대값, 평균의 5배 등)를 추가/변경하지 말 것.
합병·분사·법인 전환은 실제 사업 이벤트이며, 필터 기준은 사용자가 결정한다.
현재 코드에 필터가 있다면 사용자 확인 후에만 수정할 것.
```

### 피보험자 수 표시
```
1순위: WLB 202605 실측값
2순위: 미수집 종목은 NPS 누적 추정 또는 미표시 (사용자 결정)
⚠️ 202605 없다고 202505 자동 fallback 금지 — WLB 레이블 신뢰도 문제 있음
```

### API 엔드포인트 (routes_employment_v2.py)
```
GET /api/employment-v2/trend           # 종목별 피보험자+기간별순증감 (메인 테이블)
  ?sort_by=workers|1m|3m|6m|1y
  ?limit=200
GET /api/employment-v2/insurance/chart # 기업별 그래프
  ?code=047810
GET /api/employment-v2/insurance       # 고용보험 상시인원 순위
GET /api/employment-v2/annual-top      # 사업보고서 기준 연간 인원 순위
```

### 알려진 데이터 한계 및 미결 사항
- NPS 202604는 정상 기준월(2,084종목)로 수집됨. 202605는 취득/상실 API가 대표 종목에서도 `totalCount=0`을 반환해 아직 화면 기준월에서 제외(`nps_ref_ym=202604` 유지).
- WLB 202605 미수집 종목 275개 (에코프로 086520 포함) — 재수집 필요
- WLB data_ym 레이블이 실제 수집 시점과 다를 수 있음 — 레이블 정책 재정의 필요
- NPS는 국민연금 기준이므로 고용보험 미가입 프리랜서·특수고용직 제외

---

## 11. 자주 수정하는 작업별 파일 가이드

### 알려진 이슈 추가 — 2026-11-14

| 항목 | 상태 | 내용 |
|---|---|---|
| 078930 연결 재무제표 표시 | ⚠️ 데이터 문제(미해결) | `/api/dashboard/financial-table/078930?report_type=CFS` 2020~2025 매출이 OFS 값과 동일(예: 2025 3,693억). `/api/dart-excel/ch-data/078930`의 CFS 매출은 154,442억(2020)로 크게 다름. 분석 탭 '연결재무제표 기준' 라벨 아래 별도 수치가 표시될 수 있음. OPEN_ITEMS의 078930 CFS/OFS 혼입 건과 동일 원인 추정. 프론트에서 임의 보정 금지, 데이터 세션에서 확정. |
| 분석 탭 중복 호출 | ✅ 수정 | 005930·000660에서 `extra-signals/chart` 6회 → 1회. 이후 요청 32→27건. |
| 프론트 미정의 변수 | ✅ 수정 | `fin`(ff5eea5 회귀, 9718916로 복원)·`changeStock/changeTab`(DartContractView). 분석 탭 변경 후 `npx eslint src/App.jsx`의 `no-undef` 전·후 비교 필수(빌드는 미정의 변수를 못 잡음). |

### 알려진 이슈 추가 — 2026-11-10

- **#107 오류 정정:** 표준계정코드가 없는 구성 계정 누락으로 7칸을 별도 정정·재검증 대상으로 남겼다. 근거는 `research_outputs/sessionF_f23_zero_capex_annual10_20261110.json` 및 당일 승인 기록이며, 원문 계정·기간을 재확인하기 전 자동 적용하지 않는다.
- **#107 오류 정정 후속:** #115 재검증에서는 표준 ID만으로 계정을 선택하지 않고 원문 계정명·기간·rcept를 함께 보존한다. 관련 Open Item은 `docs/OPEN_ITEMS.md`의 2026-11-10 CapEx 재검증 대기 항목을 따른다.

### 주도주 조건 스크리너
- 백엔드: `routes/cash_conversion_signals.py`
- 프론트: `frontend/src/views/LeadStockScreenerView.jsx`, `frontend/src/App.jsx`, `frontend/src/hub/modules.js`
- 회귀 테스트: `tests/test_cash_conversion_screen.py`
- 2026-10-25 보완: 첫 조회부터 300개 상한 '잘림' 경고가 뜨던 문제 → `offset` 페이지 조회 + '더 보기' 버튼으로 교체(기본 조건 임계값은 변경 안 함). 테스트 3→9개(숫자 지표 contains 거부·빈 값 거부·NULL 연산·offset 전달).

| 작업 | 파일 | 참고 위치 |
|------|------|-----------|
| 새 API 엔드포인트 추가 | `routes/new.py` 생성 → `main.py` 등록 | main.py 38~56줄 |
| 시그널 로직 수정 | `signal_engine.py` | 섹션 1 함수목록 참조 |
| 스케줄 시간 수정 | `scheduler.py` | `_seconds_until()` 호출부 |
| 가상매매 로직 | `routes/trend.py` + `peak_monitor.py` | — |
| 포트폴리오 로직 | `routes/portfolio.py` | — |
| 프론트 탭 추가 | `App.jsx`: 컴포넌트 + NAV_ITEMS + 렌더스위치 | 줄: 7459, 7585 |
| 재무 칸 상태 배지 | `frontend/src/App.jsx` `StockAnalysis`·`cellStatusFor`(약 14346·14662), `frontend/src/cellStatus.js` | `/api/cell-status/{code}` 응답을 기간·CFS/OFS·필드별로 매핑 |
| Telegram 알림 | `peak_monitor.py` + `notifier.py` | — |
| DB 스키마 변경 | `init_db.py` + `migrate_db.py` | — |
| KIS 수집 로직 | `collectors/kis_collector.py` | — |
| 환경변수 추가 | `.env` + `config.py` | — |

---

## 12. 변경 이력

2026-12-27(Claude 순위 수치 자동 갱신) 사용자 승인: `scripts/refresh_w5_rankings.py`가 W5 21개 전략을 재실행·분석하고 전부 성공했을 때만 `strategy_w5_distribution`에 `w5_<날짜>`로 적재한다. launchd `com.stock-dashboard.cron.w5_refresh` (매월 2일 01:00, `launchd/`에 원본, 로그 `../logs/w5_refresh.log`, 끄기: `launchctl bootout gui/$(id -u)/com.stock-dashboard.cron.w5_refresh`). 2026-12-27 수동 전체 실행은 약 1시간 30분, 1회에 backtest_runs가 약 900행(~12MB, 추정) 는다.

2026-12-27(Claude v_gc·v_contract_momentum 신규 매수 중단) 사용자 승인: 선정에서 뺀 두 전략의 별도 가상계좌는 `virtual_trading_ledger.BUY_HALTED_ACCOUNTS`로 신규 매수(자동·`/api/trend/buy`)만 막고 보유분 매도·평가는 계속한다. 다시 사게 하려면 그 목록에서 지운다. 테스트 tests/test_buy_halted_accounts_20261227.py.

2026-12-27(Claude 재실행 근거 등록 순서) `rerun_all_after_audit_rebuild.py`·`rerun_selected_after_price_repair.py`가 새 suite를 선택한 뒤 맨 끝에 한 번만 무결성 근거를 등록해, 도중(중단 시 계속)에는 그 전략이 `legacy`로 선정에서 빠졌다. 선택 전에 `register_suite_integrity`로 후보의 price·survivorship·corporate_action 근거를 먼저 등록한다. 주의: `PGOPTIONS`/URL의 `default_transaction_read_only=on`은 `connect_primary_db()` 쓰기 연결이 첫 연결부터 덮어쓴다(psycopg `read_only=False` → `BEGIN READ WRITE`) — 쓰기 방지 수단으로 믿지 말 것.

2026-12-27(Claude sector_focus 선정 보류·010620 합병 반영) 사용자 승인으로 `STRATEGY_CENTER_SELECTION_HOLD`에 `sector_focus`를 더했다(전략센터 선정은 v8·earnings_conviction 2개). HD현대미포(010620) 합병 결과를 `delisting_outcomes`에 추가(`scripts/ops/add_delisting_outcome_010620_20261227.py`, `data_fix_log.id=438354`, 되돌리기: 그 행 삭제) — 이전에는 백테스트가 전액 손실로 처리했다. 저장된 순위 수치는 다시 계산하지 않았다.

2026-12-27(Claude KOSPI 비교·목록 편향) `_SECTOR_GROUPS`(현재 시점에 고른 70종목)를 쓰는 `sector_focus`·`golden_cross`의 백테스트 수치는 뒤늦게 고른 목록에 크게 기댄다: 시점별 업종 상위 종목으로 바꾸면 sector_focus CAGR 16.1→4.6%(KOSPI 15.0%), golden_cross는 목록을 빼면 17.7→8.8%. 14개 전략·조건 탐색에서 KOSPI 상회를 믿을 만한 방법은 없었다. 연구 코드 `research/beat_market_*_20261227.py`(읽기 전용), 운영 규칙 변경 없음.

2026-12-27(Claude 종목 마스터 과거 이력 복구) 10/26 거래상태 반영(`scripts/review/apply_master_status_20261027.py`)이 상장일부터 이어지는 한 행의 `is_tradable`을 0으로 바꿔, 나중에 정지·상폐된 86종목이 **과거** 시점 백테스트 종목군에서도 빠졌다. 상태 변경일에서 구간을 나누도록 수정하고, 사용자 승인으로 `scripts/ops/repair_master_history_20261227.py`를 적용(백업 `security_master_history_tradable_backup_20261027` run_id `master_history_split_20261227`, `data_fix_log.id=438292`; 오늘의 거래 가능 여부 2670/88은 불변). `minervini`를 주간 재검증 목록에 추가하고, `golden_cross`·`contract_momentum`은 전략센터 선정에서 제외(`STRATEGY_CENTER_SELECTION_HOLD`, 기존 보유는 매도 전용).

2026-12-27(Claude 가상계좌 손절 대금 누락 수정) 공통 손절 `_auto_hardstop_all_strategies`가 `peak_trade`만 남기고 현금 원장을 안 불러 손절 때마다 계좌 현금이 사라졌다(`v_gc` 매수 중단 원인). 원장 매수가 있는 보유만 입금하도록 수정, 누락 30건은 `scripts/ops/backfill_hardstop_cash_20261227.py --apply`로 복구(백업 `virtual_cash_*_backup_20261227`). 함께: 병합조합 컴포넌트도 같은 신호 창(`_fresh_replay_signals`) 사용, `backtest.py` 바깥 래퍼가 `__confirmed_end__` 표시를 지우던 것 수정, 가드 로그 `value` 기준가 오류 20행 비움(백업 `virtual_guard_log_backup_20261227`).

2026-12-27(Claude 전략센터 가상매매 신호 0건 수정) `with_confirmed_end`(10-07)로 run `end_date`가 최신일보다 1~2일 앞서는데 `routes/trend.py`가 "오늘 날짜" 신호만 찾아 sc_* 매수·매도가 0건이었다 → 직전 run end 이후~이번 end 창으로 잡고 지난 신호는 현재가 체결. 병합조합 경로(`_combo_refresh_component`)는 같은 문제가 남아 있음(스케줄 없음). 보고: `/Volumes/Realtek_NVME/AI System/docs/STOCK_IMPROVEMENT_REPORT_20261227.md`.

2026-12-26(Claude 스탁이지 동기화 재설계) 끊김 원인은 하루 140~210회 조회 뒤 24시간 단위 연결 거부(정황) + 로그인 만료 무알림. `stockeasy_browser.py`를 거래일 15:30·16:30·17:30 각 1회, 하루 3회 상한(사용자 지시, 실패해도 같은 시간대 재접속 없음, 상태 `data_cache/stockeasy_access_state.json`)으로 바꾸고, 원장·RS·화면·리서치 대화는 `stockeasy_visit_extras.py`가 같은 방문에서 함께 받으며(launchd compare·site-daily는 16:50, 저장분만 읽음) `peak_monitor.refresh_snapshot`이 하루 1회 텔레그램으로 알린다. 현재 사이트의 모멘텀 Easy(portfolio 5)를 `momentum_v2_mirror`로 추가(20자리, 남은 현금÷빈 자리), 미러는 매도 먼저·현재가 전 종목 갱신. 구 모멘텀 `momentum_mirror`는 사용자 결정으로 종료(`peak_monitor.RETIRED_MIRRORS`). 15:19 매도 판정은 사라진 연동 ETF를 과거 기록으로 복원(`ref_source` 표시). 상세 docs/STOCKEASY_RECONCILIATION_20261027.md §7.

2026-11-14(후속 3건) ①078930 화면 요청 확인: `localhost:5173/info` 분석 탭이 `financial-table/078930`을 annual CFS·quarter CFS·annual OFS 3건 호출, 현재 응답은 CFS=연결(134,624부터)·OFS=별도(3,653부터)로 서로 다르고 헤더·라벨 정상. 최초 'CFS=OFS' 증상은 재현 불가(오버라이드는 git 이력상 7fc9185 이전에 없었음 — 당시 서버가 미커밋 변형을 실행했을 가능성, 미확정). ②분기 대체 조회(연간 행 전무 종목, 65개 중 분기 OFS 행 보유 12개)에서 `X-Report-Type-Used`를 실제 반환 행 기준 CFS|OFS|MIXED로 기록하고 프런트 라벨에 '연결·별도 혼합' 추가, 반환 행 값은 불변(324조합 차이 0), 테스트에 행 값·MIXED 단언 추가(d0ea1f6, Codex 통과). ③ESLint 오류 175→121(빈 블록 주석·미사용 catch 변수, f0b26ab); 남은 건은 미사용 변수 90·set-state-in-effect 23 등으로 의미 검토가 필요해 보류. overheat-risk·sector-ai-leaders 등 signals/tenbagger/research 계열은 다른 세션이 담당, 재시작은 해당 커밋 후 1회로 합산 예정(미실행).

2026-11-14(e630607~cfe1c99 Codex 검토·7fc9185 되돌림) Codex 읽기 전용 검토 후 지적을 원본·DB로 재확인: 쿼리 동치·KIS 토큰·ingest 배치·US LIMIT 1은 반박, `finBasisUsed` stale만 수정(5b5db92). `processor.py` 지주사 OFS 우선(:203)·CFS 부재 OFS 폴백·분기 대체 조회 `_rt_filter`는 기존 정책이 아니라 7fc9185에서 새로 생긴 것이라 사용자 결정으로 되돌림(basis_out·`X-Report-Type-*` 헤더·`finBasisUsed` 라벨은 유지). 7fc9185~1 대비 81종목×연간/분기×CFS/OFS 324조합 반환 차이 0, 078930 CFS는 연결값 복귀, Codex 재검토 APPROVE. 기존 이슈(미수정): 연간 CFS 부재 시 분기 대체 조회는 report_type 필터가 없어 별도 행이 섞일 수 있다(`processor.py` 분기 대체 블록).

2026-11-13(OPEN_ITEMS 완료 항목 검토) 근거 표기를 정정하고 FnGuide 게이트 기본값 OFF를 명시했다. 작업 1~5 확인 결과: 도입 커밋·3개 환경변수 경로와 우회 쓰기 경로 확인(코드 미수정), R1 run ID 10행 확인, 승인 #120~#123 대조는 DB 식별 행 부재로 미확인, replay purge dry-run은 0건·0행으로 정리됨; 지정 테스트 73 passed.

2026-11-13(FnGuide 현금흐름 게이트 적용) `cash_flow_data` INSERT/UPDATE 직전에 기존 게이트와 보호표식 검사를 연결했다. 단위 오류·보호표식 덮어쓰기는 `skipped`로 차단하며, 회귀 테스트 포함 지정 5개 파일은 76 passed다.
2026-11-14(프론트 회귀·현금흐름 경로 감사) 분석 탭 변경 후에는 `npx eslint src/App.jsx`의 `no-undef` 건수를 전·후 비교한다. 현금흐름 경로 분류와 테스트 수 정정은 `docs/CASHFLOW_WRITE_PATHS_20261114.md`에 기록했으며 운영 DB 쓰기·재시작은 하지 않았다.

2026-10-21(replay 정리 경로 정정) 무효 replay 정리 스크립트의 실제 경로는 `scripts/fix/purge_invalid_replay_runs_20261021.py`다.

2026-11-12(자동화 라운드 최신 상태) KPI 고정분모·승인 #120~#123·A-174·P2/P3 분류와 남은 미결의 담당/다음 행동을 `docs/OPEN_ITEMS.md` 맨 위에 갱신했다. 근거: `research_outputs/kpi_claude_check_20261112_postp3_baseline_dryrun.json`, 커밋 `915f3ef`·`343013d`.

2026-11-10(검증 이력·오케스트레이터 정리) approvals #110~#115의 검증 불가/CapEx 정정 적용 기록과 오케스트레이터 개선 8커밋을 기록했다. 감사에서 2건의 REJECT가 확인되어 최신 승인 행 판정과 미해소 CapEx Open Item 재검증을 유지한다. 근거: `research_outputs/kpi_claude_check_20261110_postf33_baseline_dryrun.json`, `logs/worklog_20261110.md`.

2026-11-10(정식 고정분모 재검증) 위 dry-run의 독립 합계는 89,791칸 중 89,276칸 확정, 실제 미해소 97칸(확정률 99.4264%)이며 CapEx는 6,077칸 중 실제 미해소 96칸이다. 본문 추출 정확도는 훈련 56.25%, 홀드아웃 25.0%로 95% 기준 미달이므로 검증 불가 등록 대신 Open Item으로 유지한다. 근거: `research_outputs/kpi_claude_check_20261110_postf33_baseline_dryrun.json`, `research_outputs/session1_capex_doc_extractor_accuracy_20261110.json`, `research_outputs/session1_capex_doc_extractor_holdout_20261110.json`.

2026-11-09(배지 툴팁 단위) 재무 상태 배지의 DB/FnGuide 툴팁을 표와 같은 억원·반올림·천 단위 구분으로 통일했다. `frontend/src/App.jsx`만 수정하고 빌드했으며 백엔드 재시작은 하지 않았다.

2026-11-08(재무 상태 배지) `StockAnalysis`가 `/api/cell-status/{code}`의 예외·검증불가 상태를 재무/현금흐름 칸에 표시하도록 `frontend/src/cellStatus.js`와 `App.jsx`를 연결했다. 툴팁 DB/FnGuide 값은 표와 같은 억원·천 단위 형식으로 표시하며, 종목 전환 요청은 개별 실패가 전체 화면을 비우지 않도록 처리한다.

2026-10-30(ETF 무료 보조 원천) 네이버 구성 전체와 토스 상위구성을 `etf_secondary_*` 감사 테이블에 별도 저장하도록 추가했다. KRX PDF는 계속 정본이며 보조 원천의 실패·기준일 불일치는 정본 상태나 미편입 판정을 바꾸지 않는다.

2026-10-30(KRX PDF 세션 만료 자동복구) 전체 ETF PDF 수집 중 KRX가 장시간 세션을 폐기해도 전체 배치를 중단하지 않도록 `KRXSession.fetch()`가 401/403/`LOGOUT` 감지 시 기존 브라우저 컨텍스트를 폐기하고 새 컨텍스트로 재로그인한 뒤 현재 ISIN 요청을 한 번 재시도하도록 수정했다. 기존에 성공한 스냅샷은 유지되며 재인증 실패만 수집 실패로 기록된다.

2026-10-25(Claude 사용자 결정 반영) C15 계약잔액 B 정책을 사용자가 확정했고, C14 비외화 감가상각 이상치 25셀은 DART 원문 근거로 `VERIFIED_DART_SOURCE` 분류(사용자 승인, DB 변경 없음). 같은 날 승인에 따라 백엔드를 재시작해 주도주 스크리너 `/screen` API를 운영에 반영했다.

2026-10-22(Codex 감사 정정) 제품 매출 파서의 category/product 필터를 분리하고 소계·단일 라벨 표 fixture 7건을 통과시켰다. 전략센터 실행준비도 감사에 `--no-persist`를 추가했으며, C5 수치·040300 원문 경로·미결 인수인계 목록을 `docs/OPEN_ITEMS_AUDIT_20261022.md`에 정정 기록했다. 운영 원장·재파싱은 실행하지 않았다.

2026-10-22(Codex 제품 매출 원장 적용) 승인된 제품 매출 재파싱 추가 20개 종목·연도 120행을 `product_mix_reparse_20261022_225402`로 적용했고 `data_fix_log.id=1481`에 기록했다. 기존 행 교체는 0건이며 되돌리기는 실행 ID가 아닌 20개 종목·연도 키 기준 삭제다.

2026-10-21(Claude 숫자 데이터 — 감가상각 라벨 매칭 보강 + 외화 종목 사고 수정) C14 미결 과제(FnGuide 22% 미일치 원인)를 추적해 '감가상각' 문자열만 보던 구현이 '사용권자산상각비'·'투자부동산상각비' 등 '감가'가 빠진 라벨을 놓치고 있었음을 발견 — `align_depreciation_annual_20261013.py`·`parse_cf_adj_dep_from_doc_20261013.py`·`verify_depreciation_definition_20261013.py`의 포함/배제 규칙 구체화, FnGuide 일치율 78.2%→93.15%. 2016~2022 연간 1,486칸 재정렬 적용 중 외화 보고 종목(900120·900290·008700·900110) 7칸이 환산 전 원통화로 덮어써지는 사고 발생 → 즉시 원복(readback 0 불일치), 두 스크립트에 `stock_collection_config fs_quirk:reporting_currency` 전체 24종목을 동적 제외하는 가드 추가(기존 6종목 하드코딩이 사고 원인). 테스트 9개 통과. 상세 `docs/PLAN_99_99_NUMERIC_20261009.md` §7 10-21, `docs/OPEN_ITEMS.md` C14.

2026-10-21(Claude AGI-06 OSAT 승격 + 보고서 재조립 결함 수정, 2차 외부 검토 반영) OSAT 비교군 inferred 2종목(036540 SFA반도체·061970 LB세미콘)을 애널리스트 리포트 원문 근거로 verified 승격(잠정). 2차 검토(Codex) P1·P2 포함 수정: ① migration **0005**(`company_report_sections.is_current` 포인터)로 A→B→A 콘텐츠 복귀 후에도 "현재"가 실제 되돌아온 값을 가리키게 수정(이전 1차 수정은 크래시만 막았을 뿐 포인터가 여전히 과거 B를 가리키던 결함, 실측 298380) — `get_current_report()` 응답에 `content_hash`도 추가. ② 승격 2종목의 `evidence_json["source"]`가 다른 5종목과 똑같이 DART로 잘못 적혀있던 것을 종목별 실제 출처로 수정 + `provisional:true`/confidence 90으로 DART 직접근거(96)와 구분, `CompanyReportsView.jsx`에 "(리포트 근거·잠정)" 배지 추가. ③ `stock_sector_membership_v2` 중복 노출 결함(`LATEST_MEMBERSHIPS_SQL`로 수정). 테스트 283 passed. 상세 `docs/Open_Items_AGI.md` AGI-06.

2026-10-18(재무 연도·소스 동적 연동) 국내종목 재무 API의 고정 연도 범위(2016~2025/2019~2025)와 2025년 고정 분기 검증 문구를 제거했다. 실제 `financial_data`·`cash_flow_data`·`financial_source_snapshot` 및 최신 `financial_field_verification` 원장에서 표시 연도와 소스를 계산하며, ALT는 2021 FnG·2022 D+F(DART 교차검증)·2023~2025 D+F+N으로 표시되고 원장이 없는 연도는 임의 생성하지 않는다.

2026-10-18(재무 연도별 매트릭스 오탐 수정) 연도×항목 매트릭스도 최신 `financial_field_verification`의 연도별 상태를 우선하도록 수정했다. 에이엘티 2023년 매출처럼 최신 원장은 `확정(3소스)`인데 레거시 `cf_validation_flags`만 `WARN`인 경우 `✅ D+F+N`으로 일치 표시한다.

2026-10-18(재무 경고 오탐 수정) 국내종목 재무 카드가 최신 `financial_field_verification` 확정 결과를 무시하고 레거시 `cf_validation_flags`의 잘못된 금융업 구조적차이 플래그를 우선해 매출 재확인 경고를 표시하던 문제를 수정했다. 최신 원장의 필드별 확정 상태를 우선하고, 원인 조사 상태만 경고로 표시한다.

2026-10-18(국내종목 번들에 대차·공매도 포함) 상세 번들 API가 `/api/buy-candidates/short-sell/{code}` 응답을 `short_sell`로 함께 반환하도록 보강했고, 프론트가 번들 수신 즉시 대차·공매도 상태를 주입하도록 수정했다. 별도 요청 지연·실패 시에도 카드가 빈 값으로 남지 않도록 화면 데이터 경로를 단일화했다.

2026-10-18(휴장일 수급·공매도 재호출 차단) 종목 페이지 진입 시 `commands/analyze` 수급 갱신과 KIS 대차·공매도 보완 조회가 주말·공휴일에도 반복되던 경로를 거래일 게이트로 차단했다. 휴장일에는 직전 확정 거래일 캐시만 반환한다.

2026-10-18(대차·공매도 카드 공백 표시) 국내종목 화면에서 `shortData`가 도착하기 전 카드 자체가 숨겨지던 조건을 수정했다. 국내 종목이면 대차·공매도 박스를 먼저 렌더링하고, 데이터 수신 전에는 `수집 중`/`-`를 표시한다.

2026-10-18(국내종목 대차잔고 지연) `services/short_sale_service.py`의 KIS 공매도 갱신을 동기 요청에서 종목별 중복 방지 백그라운드 갱신으로 바꿨다. 검증된 `short_sell_daily` 캐시는 즉시 반환하고, 국내종목 페이지 대차 카드가 네트워크 지연 때문에 늦게 나타나는 문제를 제거했다.

2026-10-18(ETF 상태 API 기준 수정) `/api/etf-check/status`가 퇴역 `collection_log`의 8월 오류를 현재 오류로 표시하던 문제를 수정했다. 최신 직접 게시(`etf_direct_stock_publication`), KRX PDF 완료(`etf_pdf_full_run`), KIS 스케일(`etf_scale_daily`)을 현재 판정 기준으로 사용하고 레거시 로그는 비권위 이력으로 분리했다.

2026-10-17(독립 슬리브 후보 프런트·재현 러너) StrategyHub에 연구 후보 카드(70:30, ticket 6%, 12회 분포)를 추가하고 `scripts/ops/run_isolated_sleeve_candidate.py`를 신설했다. 프런트 build 및 PostgreSQL 재현 출력(+524.52%, 최저 +484.79%, CV 3.06%)을 확인했으며 통합 MDD·90일 모의체결 전 자동주문은 차단한다.

2026-10-17(최종 후보 최적화) 독립 슬리브 `sector_focus 70% + v2 30%`, 각 `ticket_pct=0.06`을 12회 검증해 평균·중앙값 +524.52%, 최저 +484.79%, CV 3.06%를 확인했다. 현재 최선 연구 후보로 기록했으며 독립 실행 모드·통합 MDD·90일 모의체결 구현 전에는 자동주문을 켜지 않는다. 상세 [docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md](docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md).

2026-10-17(독립 전략 슬리브 400% 후보 발견) 공유계좌 경쟁을 제거하고 sector_focus 67%·v2 33%를 각 독립 슬리브(ticket_pct 8%, 최대 10종목)로 운용한 12회 결합분포가 평균 +531.30%, 중앙값 +549.95%, 최저 +403.05%, CV 10.78%였다. 실계좌 슬리브 실행 모드·통합 MDD·90일 모의체결 구현 전까지 paper 후보로만 둔다. 상세 [docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md](docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md).

2026-10-17(신호 품질 우선순위 1차) sector_score 기반 우선순위로 기준 경로 +436.49%(MDD -34.18%)를 얻었지만 타이브레이크 중앙값 +348.72%, CV 11.42%로 경로 의존성은 남았다. 다음은 날짜별 전략 슬롯·종목 위험예산 분리 실험이다.

2026-11-06 D&A KPI를 독립 합계에서 분리해 `D&A(분리·Open Item)`으로 별도 보고하기로 결정했다. 근거는 FnGuide 직접값 정책과 DART fallback 0.91% 일치율이며, 기존 측정행은 수정하지 않고 다음 측정부터 적용한다.

2026-10-17(400% 후보 자본상한 실험) `ticket_pct=0.08` 후보에 sector:v2 자본상한 50:50·60:40을 적용했으나 수익률 +177.64%·+191.01%로 악화되어 기각했다. 단순 자본분할 대신 신호 품질·선택순서 개선을 우선한다.

2026-10-17(400% 후보 구성 실험) `ticket_pct=0.08`·sector priority 1.1·v2 priority 1.0에서 기준 경로 +430.43%(MDD -34.00%)를 확인했지만 타이브레이크 중앙값 +340.51%, 범위 +279.52~+394.58%, CV 11.91%로 운 의존성이 커 자동매매 승격을 보류했다.

2026-10-17(400% 목표 재탐색) `ticket_pct=0.10`은 한 경로 +588.48%지만 타이브레이크 중앙값 +367.45%, 범위 +213.91~+438.31%, CV 17.23%로 상용화에서 제외했다. 688.94%→403.09%는 과거 PIT·동일일 종가 버그 수정 영향, 이후 현재 기준 +247.90~+320.34%는 데이터·가격·재무 tie-break 기준 변경 영향으로 분해해 기록했다. 상세 [docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md](docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md).

2026-10-17(600% 조합 현재 재실행) 원본 조건(섹터 피라미딩+v2+병합 최소보유 60일)을 현재 코드로 재실행해 2020~현재 +247.90%(MDD -37.07%), 최근 1년 +13.79%(MDD -31.49%)를 확인했다. 600% 헤드라인은 재현되지 않았고, 6구간 워크포워드·모의체결·타이브레이크 안정성 통과 전까지 paper trading 후보로만 둔다. 상세 [docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md](docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md).

2026-10-17(과거 고수익 구성 현재 재백테스트) `v2+sector_focus`를 최신 코드·확정주가 기준으로 재실행해 병합계좌 누적 +282.97%, MDD -35.35%, 663건을 산출했다. 과거 +403.09%는 재현되지 않았고 타이브레이크 분포 중앙값 +257.43%로 경로 의존성이 확인되어 운영 승격을 보류했다. 상세 [docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md](docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md).

> 📦 숫자 데이터(재무·가격·현금흐름·수주잔고·원가·감가상각·검증 플래그) 변경 이력 34건 → 이관: [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) 부록 A. 새 숫자 데이터 작업 기록은 그 파일 §7에.


> 🪙 **토큰 최적화**: 이 섹션은 매 세션 자동 로드된다. **항목은 1~3문장만**, 근거/SQL/장문 분석은 `docs/`에 날짜 파일로 두고 링크만. 최근 1~2주(약 15개)만 유지하고 초과분은 [docs/CLAUDE_CHANGELOG_ARCHIVE.md](docs/CLAUDE_CHANGELOG_ARCHIVE.md) 맨 아래로 이동.

### 2026-10-14(Claude AGI-06 재검토 — 테스트 DB 격리 수정)
- 재검토 지적: 바로 아래 항목의 ③ 수정("999999 자기완결형 픽스처")이 **운영 `public`에 직접 INSERT/DELETE**하는 방식이었다 — "테스트는 일회용 스키마에서" 원칙 위반, 중단·동시 실행 시 잔존 위험. `routes/agi.py`에 `_company_reports_schema()` 교체 지점 추가(기본 `None`=`public`, 테스트만 모킹) → `/documents`의 `get_service` 교체와 같은 방식으로 `tests/test_agi_company_report_api.py`가 `isolated_schema()` 임시 스키마만 쓰도록 재작성. `public.company_reports` 행 수·067310 `updated_at` 불변 확인(쓰기 0건). 테스트 281 passed, 재시작·실서비스 재확인 완료. 상세 `docs/Open_Items_AGI.md` AGI-06.

### 2026-10-14(Claude AGI-06 외부 검토 5건 반영)
- 외부 검토(Codex) 지적 반영: ① launchd `agi-company-report-refresh`를 `launchctl start`로 실제 1회 트리거해 `runs=0`→`1`(exit 0) 확인. ② `store_original='no'` 정책 스킵이 `skipped_duplicate`에 잘못 합산되던 결함 — migration **0004**(`skipped_no_store_policy` 컬럼, `public` 적용)로 수정, `_store_post`가 bool 대신 `"stored"/"duplicate"/"policy_skipped"` 3상태 반환(`agi/service.py`·`agi/repository.py`·`agi/adapters/blog.py`). ③ `test_agi_company_report_api.py`가 운영 067310 데이터 의존이던 것을 `stock_code='999999'` 픽스처로 1차 교체했으나, 그 픽스처를 **운영 `public`에 직접 INSERT/DELETE**하는 방식이라 "테스트는 일회용 스키마에서" 원칙에 안 맞다는 재검토를 받아 **2차 수정**: `routes/agi.py`에 `_company_reports_schema()` 교체 지점을 추가해 `/documents`(`get_service` 모킹)와 같은 방식으로 테스트가 `isolated_schema()` 임시 스키마를 가리키게 하고, `generate_and_store_report(..., schema=schema)`로 그 스키마에만 쓴다 — `public.company_reports`는 테스트 전후 행 수·updated_at 불변 확인됨. ④ 설계 문서 `AGI_06_COMPANY_REPORT_DESIGN_20261013.md` 구현 상태 갱신. ⑤ 투자포인트·리스크 섹션은 아직 범위 밖(AGI-07 과제로 명시, 임의 확장 안 함). 테스트 280 passed, 재시작·`gen_db_doc` 재생성 완료. 상세 `docs/Open_Items_AGI.md` AGI-06.

### 2026-10-14(Claude AGI-06 기업 보고서 1차 구현 + API + 공개 화면)
- 신규 테이블 `company_reports`/`company_report_sections`(migration 0003, 콘텐츠 해시 기반 revision), 조립 모듈 `agi/company_report.py`(업종 템플릿 7종 — 반도체/금융지주/의료기기/수주산업/배당유틸리티/지주SOTP/소재밸류체인/범용). 실제 보유 18종목 생성 완료(하나마이크론 067310 실제 수치가 참고한 메리츠 리포트와 일치 확인).
- API `GET /api/agi/company-reports`·`/company-reports/{code}`(SELECT 전용) — `routes/agi.py` 기존 파일에 추가, `main.py` 수정 없음. **사용자 지시("Stock Lab에 공개화면 만들어줘")로 owner 전용→공개(인증 없음)로 전환**(`/documents`와 동급). 상세 `docs/AGI_06_COMPANY_REPORT_DESIGN_20261013.md`·`docs/AGI_06_SECTOR_REPORT_SAMPLES_20261013.md`, 진행 기록 `docs/Open_Items_AGI.md` AGI-06.
- 자동 갱신: launchd `com.stock-dashboard.agi-company-report-refresh`(매일 07:00, `scripts/review/agi_company_report_refresh_20261014.py`) — `company_reports`+`portfolio`+`buy_candidates` 종목을 매일 재조립, 섹션 콘텐츠 해시가 같으면 쓰기 0건(바뀐 데이터만 새 revision). 1차 실행으로 47종목(기존 18+신규 29) 생성 확인.
- 공개 화면: `frontend/src/views/CompanyReportsView.jsx` 신설(종목 검색/선택 + 개요·분기실적QoQ·마진괴리·사업구성·최근공시·업종고유 섹션, CSS 변수 사용), Stock Lab '종목 발굴'에 `company_reports` 탭 등록(`hub/modules.js`+`App.jsx`). `npm run build`→`safe_restart_backend.sh` 재시작 후 실서비스 도메인에서 인증 없이 200·count=47 확인.

### 2026-10-15 Stock Lab D14~D17 실행 확인·미이관 6개 전략 티켓화
- D14~D17(2026-10-07 검토자 결정)이 실제로 전부 코드까지 구현돼 있음을 git log로 확인(`31d78fd`·`5d087b1`·`f9947d2`) — 결정 문서와 실행 상태가 따로 논다는 걸 재확인, 다음 세션은 결정표만 보고 '미완료'로 오판하지 말 것.
- 등록 전략 26개 중 10-14 재실행 대상 21개 외 `composite`·`high_profit_compound`·`regime_adaptive`·`se_momentum`·`turnaround`·`v4`는 PIT/조정가격 미이관 — 주간 자동 재검증(일요일 01:30)으로 신선도는 유지 중(`high_profit_compound`만 16일 지연, 수동 재실행). 이관 실행 티켓(참고 커밋·소요 추정)은 Stock_Strategy.md §9 2026-10-15.
- 다른 세션의 미커밋 변경(`routes/backtest.py` 등, `strategy_research_guard.py`)은 Phase 1과 겹칠 수 있어 건드리지 않음 — docs/OPEN_ITEMS.md C11에 명시.

### 2026-10-15(Stock Lab 전략 성과 표시 보완)
- `/api/backtest/matrix`의 6개 구간 수익률과 별도 연속운용 실측 결과를 화면에서 구분하고, 연속운용 결과가 없는 전략에는 구간 평균을 보조 표시하도록 `frontend/src/views/StrategyHub.jsx`를 수정했다. PIT 검증·PIT 근사·레거시 상태는 실행 완료 여부가 아니라 검증 수준임을 화면에 명시했다.

### 2026-10-15(전략센터 검증·실행 전력화 계획)
- 전략 승격 상태(`research`→`validated`→`paper`→`limited_live`→`operational`)와 PIT·재현성·전진 실행 동일성·비용 검증 게이트를 `docs/STRATEGY_OPERATIONALIZATION_PLAN.md`로 고정했다. OPEN_ITEMS C16에 Phase 1 상태·계약 정규화부터 착수하도록 등록했으며 자동 주문은 별도 승인 전까지 금지한다.

### 2026-10-15(전략센터 Phase 1 승격 상태·차단 사유)
- `/api/backtest/matrix`의 전략 governance에 `readiness_state`, `execution_adapter`, `promotion_blockers`를 추가하고 `StrategyHub`에 연구 전용·종이운용 가능 상태를 표시했다. PIT 근사·기간 미완료·위험지표 미완료·paper 어댑터 부재는 fail-closed로 연구 전용에 남고 자동매매는 계속 비활성이다.
- 운영 API 확인 결과 27개 중 `paper` 2개·`research` 25개이며 `operational` 승격은 0개다. C16은 Phase 1 완료·Phase 2(PIT·재현성 전면 검증) 대기로 갱신했다.

### 2026-10-15(전략센터 Phase 2-1 재현성 게이트)
- 동일 지문 재실행의 수익률·MDD·승률·거래 수를 비교하는 `compare_reproducibility()`를 추가하고, 검증 기록이 없는 전략을 `reproducibility_unverified`로 fail-closed 처리했다. 운영 확인 결과 27개 전략 모두 동일 지문 2회 비교 전이라 현재 readiness는 전부 `research`다.
- 읽기 전용 기존 이력 감사 스크립트 `scripts/ops/audit_strategy_reproducibility.py`를 추가했다. 반복 실행 증거가 없으면 자동 통과시키지 않고 재실행 대기 목록으로 남긴다.
- 전략센터 선택 registry 기준 27개×6구간=162개 조합을 감사한 결과 동일 지문 반복 실행 0건(통과 0·실패 0·미검증 162)으로 확인했다. 다른 전략·비선택 run의 반복 실행은 승격 근거로 사용하지 않는다.
- 선택을 바꾸지 않고 한 전략·구간을 두 번 실행하는 `scripts/ops/run_strategy_reproducibility_probe.py`를 추가했다. probe 결과는 해당 구간 증거일 뿐 전략 전체 승격으로 간주하지 않는다.
- `v8` `20.3~21.11` 구간 probe 1건은 동일 run hash·source fingerprint·성과지표로 통과했으며 원장에 기록했다. 전략 전체는 나머지 5개 구간도 통과해야 readiness 승격 대상이 된다.

### 2026-10-15(전략 탐색 범위 확장 계획)
- 현재 27개 전략을 최적 전략으로 간주하지 않고, registry 밖 후보와 변동성·이익의 질·촉매·breadth·매도 전용·앙상블 전략군을 분리 탐색하는 [docs/STRATEGY_DISCOVERY_PLAN.md](docs/STRATEGY_DISCOVERY_PLAN.md)를 추가했다. 신규 후보는 기존과 동일한 PIT·비용·재현성·전진검증 계약을 통과하기 전 등록·승격하지 않는다.
- 시스템 부하를 제한한 전체 카탈로그 probe `scripts/ops/run_strategy_catalog_probe.py`를 추가했다. 기본은 최근 1개 구간을 직렬 실행하며, `--all-periods`는 별도 장시간 배치로만 실행한다.
- 최근 구간 smoke에서 `meta_v2`·`v10_hs`·`v11_hs`·`v1_dart`는 실행 전 `catalog_probe_fallback_v2` 불변 spec을 선등록한 뒤 재실행해 모두 `done`으로 감사 기록했다. fallback은 저장·감사 계약을 보장할 뿐 PIT·전진검증·위험지표 충족을 뜻하지 않으며, 전략별 readiness 승격 근거로 자동 사용하지 않는다. probe 시간 초과·예외는 `error`로 정리해 `running` 잔류를 막는다. `high_profit_compound`는 5초 제한 검증에서 `error`로 정리되어 별도 성능 개선 대상으로 남았다. 다음 단계는 저부하 6개 구간 확장과 고비용 전략의 제한 시간·쿼리 프로파일링이다.
- 2026-10-17 6기간 확장: `meta_v2`·`v10_hs`·`v11_hs`·`v1_dart` 각 6/6 `done`. `meta_v2`는 평균 14.37%·4/6 양수이나 MDD 6/6 미산출, `v10_hs`는 평균 20.32%·최악 MDD -53.57%, `v11_hs`는 평균 18.04%·최악 MDD -32.76%, `v1_dart`는 평균 6.07%·2/6 양수·최악 MDD -24.24%로 확인했다. 수익률만으로 승격하지 않고 위험지표 누락·음수 구간을 readiness 차단 사유로 유지한다.
- 같은 날 핵심 5개 전략(`deep_recovery`, `golden_cross`, `minervini_sepa_vcp`, `v12`, `v8`)도 6기간을 완료했다. 평균 수익률은 각각 -8.26%(1/6 양수·MDD 미산출), 32.36%(4/6·최악 MDD -35.93%), -1.62%(0/6·4/6 무거래), 14.79%(5/6·최악 MDD -26.71%), 21.97%(4/6·최악 MDD -18.10%)였다. 성과·위험지표·거래활동이 부족한 전략은 자동 승격하지 않는다.
- 신규 후보 7개 6기간 probe도 완료했다. `aqr_multifactor` 평균 10.03%(4/6·최악 MDD -30.60%), `piotroski_value` 17.28%(2/6·최악 MDD -32.64%)만 후속 재현성/PIT/전진검증 대상으로 남겼다. `patent_catalyst`는 평균 12.61%지만 MDD 전부 미산출, `dual_momentum` 0.91%(1/6), `magic_formula` -3.91%(2/6), `segment_revenue_divergence` -0.38%(거래 0~11건·MDD 미산출)로 연구 후보 보류다. `peg`는 내부 저장 키가 `v_peg`라 별도 매핑 집계가 필요하다.
- 선택 registry 전략 재현성: `v8` `20.3~21.11` probe를 동일 hash·source fingerprint·성과지표로 재확인했고, `v12` 같은 기간도 동일 조건으로 신규 통과 기록을 남겼다. 두 probe 모두 `registry_changed=false`; 전체 readiness 승격은 나머지 기간 검증과 PIT·전진검증 게이트를 계속 요구한다.
- 전체 discoverable 카탈로그 6기간 배치를 완료했다. 기간별 최신 run 기준 252개 조합 모두 `done`이다. `regime_adaptive`는 마지막 강제청산 전에 연결을 닫던 수명주기 버그를 수정해 해당 기간도 `done`으로 재검증했다. `run_strategy_catalog_probe.py`의 전체 실행 재개 시 `only=None`을 잘못 순회하던 결함도 수정했다(완료 구간 유지·재개 가능).
- `high_profit_compound`는 시장 약세 게이트를 후보 집계보다 먼저 수행하고, 종목별 복합 인덱스 조회로 최근 252일 지표를 계산하도록 개선했다. 6개 기간을 90초 제한 내 재실행했으며 수익률은 +127.18%, -34.17%, +16.57%, -40.24%, +6.02%, +8.02%였다. MDD는 엔진 미산출이므로 readiness 승격 근거로 사용하지 않는다.
- 재현성 후속 검증: `v8`과 `v12`를 동일 6기간으로 각각 2회 저속 재실행했으며, 12/12 구간에서 run hash·수익률·MDD·거래 수가 일치했다. 나머지 25개 전략은 아직 동일 지문 반복 실행 증거가 없어 `reproducibility_unverified` 차단을 유지한다.
- 재현성 검증 중 `run_hash`가 Git 커밋 ID까지 포함해 문서 커밋만으로 hash가 변하는 결함을 발견했다. `backtest_common._record_run_spec`는 실행 코드 지문을 hash에 사용하고 Git 커밋은 감사 메타데이터로만 보존하도록 수정했으며, 기존 반복 결과는 수정 후 재검증해야 한다.
- `data_asof_ts`를 hash에서 제외하면 자동 갱신된 재무값이 바뀌어도 같은 hash가 남는 문제가 확인됐다(`magic_formula` 42.36%→42.65%). 제외 변경은 되돌렸고, `run_strategy_catalog_probe.py --data-asof-ts`로 동일 고정 시각을 두 번 전달하는 방식으로 재현성 검증을 고정한다. 고정 as-of 없이 실행한 기존 반복 결과는 통과 증거로 사용하지 않는다.
- `magic_formula`는 동일 종목·연도·보고서 유형의 재무 중복행 10,097개 그룹에서 정렬이 비결정적이던 문제를 `updated_at DESC, id DESC`로 수정했다. 고정 as-of 최신 기간 2회 결과가 hash·수익률 41.67%·MDD -17.20%·거래 27건으로 일치했다.
- 고정 as-of 최신 기간 2회 검증에서 `aqr_multifactor`, `composite`, `contract_momentum`, `dual_conviction`, `dual_momentum`, `earnings_conviction`, `earnings_supply_discovery`, `extreme_dd_volume`, `magic_formula`, `meta_v2`가 모두 hash·수익률·MDD·거래 수 일치로 통과했다.
- `minervini_sepa_vcp`·`minervini_trend_template`·`peg`는 래퍼가 `data_asof_ts`를 하위 일반 엔진에 전달하지 않아 고정 as-of가 적용되지 않던 결함을 확인했다. 세 래퍼에 인자를 전달하도록 수정했고, 수정 후 재현성 2회 검증을 다시 수행해야 한다.

### 2026-10-14 Stock Lab W5 분포 재실행(최신 데이터 반영)
- 10-08 W5/W6 재실행(`w5_20261008`) 이후 5일간 진행된 재무 정밀도(99.9%) 수정분을 반영해 이관 완료 21개 전략(일반엔진 8·v12·golden_cross·sector_focus·v8·W5b 9개) 전부를 같은 방법론(선택순서 무작위 12회 중앙값, 순위고정 전략은 단일값)으로 재실행 — `scripts/run_w5a_20261013.py`/`run_w5b_20261013.py`(기존 1008 스크립트 복제, 결과 파일만 날짜 갱신, 원본 보존), `strategy_w5_distribution`에 `w5_20261013` 라벨로 적재(126행). `w5_overlay.py`가 최신 라벨을 자동 선택해 매트릭스·전략허브에 서버 재시작 없이 반영됨(확인: `/api/backtest/matrix` `w5_distribution_label=w5_20261013`).
- 가격 전용 전략(v_trend·golden_cross·deep_recovery 등)은 변화 0(예상대로 — 이 기간 가격 데이터는 안 바뀜). 재무/실적 신호를 쓰는 전략(v2·earnings_conviction·earnings_supply_discovery·moonshot_turnaround·recovery·sector_focus)은 구간별 ±1~14%p 변동 — 재무 재작성 반영으로 판단, 상세는 Stock_Strategy.md §9.
- 아직 미이관 전략(~20개, 자체 루프·이벤트 패널형)은 이번 재실행 대상이 아니다 — 생존편향·원주가 미보정 상태 그대로 남아 있음(Stock_Strategy.md Phase 설계 §5 참조).

### 2026-09-24 소스/운영 저장소 통합 1~2단계 (runtime을 단일 기준으로)
- 발견: `/Volumes/Realtek_NVME/stock_dashboard`(소스, 63커밋)와 `runtime/`(운영, 별도 git 저장소)은 **히스토리가 무관한 두 저장소**(같은 GitHub 원격). 코드는 runtime이 훨씬 앞서 있음(main.py 7,366 vs 5,549줄). 앞으로 코드 수정은 **runtime 한 곳**에서만 한다. - 1단계: runtime 미커밋 623건을 5개 논리 커밋으로 보호(`3c3a893`~`b05d613`, push 안 함, `data/`·`data_cache/`·`.verification/`·`hs_trade_lab/data/` 및 런타임 상태 json은 제외). - 2단계: 소스에만 있던 tracked 파일 80개를 덮어쓰기 없이 이식(`73965d5`) — `routes/peer_… (전문: docs/CLAUDE_CHANGELOG_ARCHIVE.md '2026-09-24 소스/운영 저장소 통합 1~2단계 (runti')

### 2026-09-24 문서 전면 최신화·최적화 (토큰 절약)
- CLAUDE.md 243KB→~85KB: 섹션 1(구조)·2(테이블 행수 407개 기준)·6(줄번호) 재생성, 섹션 3(API)·4(스케줄러)는 자동 생성 정본(`docs/API_ENDPOINTS.md`/`SCHEDULER_JOBS.md`/`DB_TABLES_PG.md`, `scripts/ops/gen_*_doc.py`)으로 대체, 해결된 이슈 54건·이전 변경이력은 `docs/CLAUDE_KNOWN_ISSUES_RESOLVED.md`/`CLAUDE_CHANGELOG_ARCHIVE.md`로 이관(원본 백업 `backups/CLAUDE.runtime_before_optimize_20260924.md`). - hermes.md 138→63KB, hermes_change.md 50→12KB(9/23 이전 → `docs/hermes_*archive*`). PROJECT_MASTER 등 3~5월 SQ… (전문: docs/CLAUDE_CHANGELOG_ARCHIVE.md)


### 2026-09-24 2차 점검 (Claude) — 상세 docs/SYSTEM_REVIEW_20260924.md §D
- **PG 이관 시 컬럼 DEFAULT 366개(172테이블) 유실** → 생략 INSERT가 NULL 저장(실적신호 8월 이후 1,629건이 화면·알림에서 전부 누락 등). 360개 `SET DEFAULT` 복구(price_history 수급 숫자 컬럼은 NULL=결측 유지로 제외), 플래그 NULL 백필(`restore_null_defaults_20260924_175758`). 신규 테이블/컬럼은 PG DDL에 DEFAULT를 직접 명시할 것.
- 실적 트리거 TTM(CFS+OFS 이중합산·흑자전환 2년전 비교) 수정 후 기존 신호 1,029건 비활성. tenbagger/screener/signal_engine/routes/tenbagger의 CFS/OFS·연간(quarter 0/4) 혼재 QoQ/YoY 수정, D&A는 `depreciation_q`. `treasury_buyback` 7/10 정지 → `scripts/ops/sync_treasury_buyback_from_dart.py`(공시 갱신 시 자동) + 정규 분류 `event_class`. 실적신호 API 10s→0.08s.


> 📦 2026-09-27: 이 아래 최근 12개 항목만 유지 — 이전 항목(45개 + 관련 소제목/색인)은 [docs/CLAUDE_CHANGELOG_ARCHIVE.md](docs/CLAUDE_CHANGELOG_ARCHIVE.md) 맨 아래 「CLAUDE.md에서 이동」 절. (`scripts/ops/trim_claude_changelog.py`)

2026-09-29(Codex Stock LLM 상세분석 품질 개선): `routes/detailed_analysis.py`와 `/Volumes/Realtek_NVME/Brian_RAG`의 `services/insight.py`/`services/market_data.py`/`services/gemini_extractor.py`/`rag/hybrid_engine.py`를 함께 수정. 기업 기본정보를 stock_universe에서 보강하고, 분기 재무/현금흐름은 `(year, quarter)`별 CFS 우선 대표행으로 dedupe해 2026Q2 같은 최신 분기가 2025년 연간보다 먼저 나오게 함. “어떤 기업이야”류 질의가 `기업` 단어 때문에 SQL_ONLY로 오분류되지 않게 HYBRID 라우팅하고, 회사가 명시된 단독 질문에서는 taxonomy 옆길 결과를 제외. 프롬프트는 “어떤 기업인가→돈 버는 구조→최신 실적→투자 판단” 형식으로 강제. 회사 질의 검색 후보·LLM tokens/context를 줄여 응답 체감 속도 개선.

2026-09-29(Codex Stock LLM DB 신호 확장): Brian_RAG `services/market_data.py`/`services/insight.py`에 텔레그램 관심도·원문 단서(`telegram_stock_mentions`/`tg_daily_mentions`/`telegram_messages`), DART 최근 공시, 공급계약, R&D·특허, 수주잔고, 컨센서스/목표가, KIS 추정실적, 원가·재고·감가상각, 임직원, 내부자/대량보유 이벤트를 기업별 정량 신호로 추가. 질문이 매번 달라져도 기업 기본 설명뿐 아니라 긍정 요인과 리스크 요인을 함께 분리해 답하도록 프롬프트 규칙 보강. 텔레그램은 확정 사실이 아닌 시장 관심/소문성 단서로 낮은 신뢰도를 명시하게 함.

2026-09-29(Codex Stock LLM 종합 보고서화): Brian_RAG 기업 질문 답변을 짧은 Q&A가 아니라 최소 1,800자~3,000자 종합 보고서 형식으로 변경. 목차는 요약 투자 의견/기업 정체성/핵심 데이터 테이블/실적·사업부문/여러 소스 종합/긍정 요인/리스크/확인 지표/최종 판단으로 고정하고, Open LLM 출력 여유를 company mode `max_tokens=2400`, `num_ctx=14000`으로 확대. 회사 질문 검색은 사용자 원문을 보존한 확장 쿼리로 변경하고 후보 64→재랭킹 32→최종 20개 근거까지 사용해 애널리스트 보고서·텔레그램·공시·기초 DB를 더 넓게 통합하도록 조정.

2026-09-29(Codex Stock LLM 대상기업 오인 방지): 삼성전자 질의에서 협력사/장비사 리포트를 대상 기업 자체로 오인하는 문제 확인. Brian_RAG `rag/hybrid_engine.py`에서 회사 단독 질문은 `company_name = 대상기업` 리포트를 우선 검색하고, 자체 리포트가 부족할 때만 `mentioned_companies` 간접 언급 리포트를 보조로 사용하도록 수정. `services/insight.py` 프롬프트에 대상 기업 고정 규칙 추가: 다른 회사 리포트는 고객·공급망·섹터 맥락으로만 쓰고 대상 기업 사업모델로 오인하지 말 것.

2026-09-29(Codex Stock LLM 핵심 숫자 검증 블록): 사용자 지적(최신 분기가 Q1로 나오고 연간/분기 이익이 뒤섞이는 문제) 반영. Brian_RAG `services/insight.py`에 서버 생성 `검증된 핵심 데이터` 블록 추가: 최신 분기/최근 연간/사업부문/목표가/컨센서스/추정실적/텔레그램 관심도를 DB에서 직접 삽입하고 최종 답변 맨 앞에 붙임. LLM은 핵심 데이터 테이블 숫자를 이 블록에서만 복사하도록 강제. 최신 분기 영업이익이 최근 연간보다 큰 경우 누적값/정의 차이 가능성을 표시하고 단일분기 실적으로 해석 금지. KIS 추정실적이 최근 연간 이익 대비 4배 초과하면 “단위/정의 검증 필요” 표시. 하드웨어 확인: Apple M4 10코어, 16GB RAM, 설치 모델 `qwen2.5:7b-instruct` 1개 — 14B 상시 운영은 메모리 여유상 신중.

2026-09-26(Claude) 게이트를 다중 사용자 사이트에 맞게 재설계: public(일반 조회·검색 분석) / viewer(계좌현황 — 서버가 검증하는 비밀번호 쿠키 `pf_view`, `POST /api/portfolio-access/login`, 비밀번호는 `.env` `PORTFOLIO_VIEW_PASSWORD`로 이동) / owner(쓰기·다운로드·내보내기·설정 — API 토큰 또는 관리자 이메일 Access JWT). IP당 분당 300회 조회 제한. 일반 사용자 쓰기 허용 목록 `API_PUBLIC_WRITE_PATTERNS`. Cloudflare Access 앱은 관리자 이메일만 허용해 친구 접근을 막으므로 제거/조정 필요(사용자 결정). 상세 HANDOFF §16-5.

2026-09-26(Claude) `v_gc` 신규 진입 shadow 추가(`VT_SHADOW_STRATEGIES=momentum,peak,v_gc`, 사용자 승인). CEO 플랫폼(api.newsinfo.cloud)의 관리자 확인이 쿼리 `role=admin`(클라이언트 입력)뿐임을 발견 — Access 재설정 필요, 근본 수정은 CEO 백엔드 세션 과제(HANDOFF §16-6).

- **2026-09-26 (Codex 선택 전략 재감사)**: `holding_windows()`가 BUY 이벤트+완결 행 혼합 원장을 이중 보유로 계산하던 결함을 수정(기간말 phantom 창 제거). KRX KIND 증거로 126340·107640의 KONEX 이전상장 구간을 `security_master_history`에 복구하고 재빌드 지속 예외를 추가(백업 `security_master_history_backup_codex_20260926_konex`); SPAC 전신인 127980·162300·380540 과거구간은 차단 유지. 선택 전략 감사 **23/4→26/1**, 유일 실패 `low_base_breakout`(SPAC identity survivorship 5). v4는 최신 suite `3a1df776883808d8` 기준 PIT verified이나 성과 avg6 +10.24%·4/6 양수, governance `retired`, 독립 forward 원장 없음 — 화면의 낡은 +19.46% 설명 정정. 상세 `hermes.md` 13:35 절.

- **2026-09-26 (Codex 한국 주식 다중 분류 개편)**: 평면 `sector` 분류를 대체할 출처·스냅샷·근거 보존형 `sector_taxonomy_nodes`/`stock_sector_membership_v2`/`sector_taxonomy_source_runs`를 신설했다. StockEasy 최신 공개 API(2,553종목), Kiwoom 공식 업종·테마 구성 API, 기존 기준선과 DART 제품 매출 기반 내부 밸류체인/공정/소재/경쟁군을 분리 적재해 일반주식 2,793종목 100% 커버. 제이엠티·디케이티·한국컴퓨터는 `전자부품→EMS·모듈 조립→PBA·FPBA·모듈 조립→OLED·스마트기기 PBA/FPBA 제조사` 검증 경쟁군으로 연결했다. `/api/sector-taxonomy/*`, 프론트 `종목 다중분류`, 매일 20:10 `종목다중분류` 잡 추가. 깨진 StockEasy HTML 파서는 현재 JSON API+2,000종목 fail-closed로 교체. 전체 551 passed/54 subtests, 프론트 build, 운영 API 200, PID 9818→21069. 기준·소스·운영 규칙은 `docs/sector_taxonomy_20260926.md`, 상세 결과는 `hermes.md` 14:10 절.
  - 34차 완료(15:20): DART 분기 원문 55,414키 수집(`dart_q_full*.jsonl`, 3샤드 병렬, 한도 미도달) → `apply_dart_parent_basis_quarterly_20260926.py --apply`(2016~2025Q1: 순이익·자본 지배주주 기준 전환 34,243필드, NULL 채움 10,993; 금융업종은 매출·영업이익 채움 제외, run_id `dart_parent_basis_quarterly_20260926_145929`) → `rederive_q4_fnguide_basis_20260926.py --apply`(Q4=연간−Q1−Q2−Q3, 재무상태표는 연간값; 19,714 종목-연도, 흐름 22,452·BS 8,524필드, run_id `q4_fnguide_basis_20260926_150000`). 단 Q4 매출이 음수가 된 257건(연간<Q1~Q3 합: 입력 불일치)은 이전 값으로 되돌림(`..._revert`) — 연간/분기 입력 출처 검토 필요 목록. → 4분기 검증(QUARTERLY_4WAY) 재실행: CONFIRMED 54,697·CLOSE_MATCH 221,011·STRUCTURAL 75,775·SELF_CONSISTENT 80,903·OPEN 4,043·AMBIGUOUS 71. → 분기 현금흐름 `apply_cf_quarterly_dart_20260926.py --apply`(YTD=DART, *_q=YTD 차분, Q4=연간; 변경 29,767·채움 10,167, run_id `cf_quarterly_dart_20260926_151905`). 이상 행: `cash_flow_data`에 미래 기간 행 2개(001080 2026Q3, 2026 Q4 연간; 8/9 dart_api_unified) — 삭제 여부 사용자 확인 대기. 기준 잔여 결측(상장 보통주, 최선 행 기준): 순이익 분기 2016~2024 연 25~130건대, Q4 2022~2024 매출·영업이익·순이익 120~380건, 2024Q1~Q3·2025Q1 자산·자본 77~257건.

2026-09-27(Claude 사이트 전면 개편) Stock Hub 허브(`/`)+`/info`·`/lab`·`/admin` 라우팅, 관리자 비밀번호 로그인(`sd_admin`), Stock LLM `/llm` 프록시(관리자 전용), 전 화면 라이트 테마(코드모드 pass1~4), 관리자 시스템 현황(`system_map.py`, 자동 갱신)·`docs/SYSTEM_MAP.md`, CLAUDE.md 147→~97KB. 배포: 백엔드 재시작 + `frontend` 빌드 교체. 상세 §0.
2026-09-27(Claude) newsinfo 서버(:5500 정적/:8011 API)를 launchd(`com.ceo-briefing.frontend`/`backend`, KeepAlive)로 등록 — 재부팅 후 502 재발 방지. 관리자 비밀번호 브라우저 초기 설정 추가.
2026-09-27(Claude) 구분선 가시성 강화(사용자 요청): `--line` #cdd4e1·`--line-strong` #aab4c8, 표 행 1px/머리글 2px !important(`index.css` 맨 아래), 앱바·사이드바·헤더 2px, 인라인 border 알파 하한 0.2(코드모드 pass5).
2026-09-27(Claude) UI 개선: 사이드바 섹션 접이식(+/−, 현재 섹션 자동 펼침, localStorage `sd_nav_open_<모듈>`), 표 색상(머리글 #dbe6f7·첫 열 #eaf0fa·짝수행 #f1f4fa·호버 #e3ecfb, `index.css` 맨 아래 `#main-scroll table` 규칙), 글자 진하게(`--text` #0b1220·`--text-muted` #334155), 남은 어두운 배경 정리(코드모드 pass6·7).
2026-09-27(Claude 2차 개편) ① Key Indicator(newsinfo.cloud) 첫 화면을 **공개**(로그인 없음) 주요 경제지표·뉴스정보로 교체(`frontend/index.html`+`keyindicator.js/css`, 백엔드 `role_gate.PUBLIC_READ` GET 화이트리스트만 role=staff로 통과). 기존 관리 콘솔은 `console.html`로 이동해 stock 관리자 › `Key Indicator 관리`(iframe, `hub/AdminKeyIndicator.jsx`)에서 연다. ② 아이디·PIN 계정 삭제(DB 백업 `backups/ceo_briefing.db.before_pin_removal_20260927`, 하드코딩 기본 PIN 제거) — newsinfo 로그인은 `backend/admin_password.py`가 stock `.env`의 ADMIN_PASSWORD_HASH로 검증(비밀번호 1개 공용). ③ 「내 투자」(매수후보·계좌현황)는 메뉴 진입부터 관리자 비밀번호(`LOCKED_TABS`), 사이드바 맨 아래로 이동, 별도 `PORTFOLIO_VIEW_PASSWORD`·`pf_view` 폐지(security_gate viewer=관리자 전용, `/api/buy-candidates` 포함). ④ 배포 시 옛 해시 파일 보존(`scripts/deploy_frontend.sh`)+오래된 탭 자동 새로고침(`main.jsx`) — 배포 직후 lazy 화면 오류 방지.
2026-09-27(Claude) 「내 투자」(매수후보+계좌현황) 잠금 재설계: 관리자 로그인과 **별개로** 비밀번호를 다시 입력해 발급하는 `sd_invest` 쿠키(30분)가 있어야 열림(`POST /api/admin-auth/invest-unlock`·`invest-status`·`invest-lock`, security_gate viewer 단계는 관리자 쿠키를 인정하지 않음, API 토큰·Access 관리자만 예외). 화면은 잠금 시 하위 메뉴 숨김·🔒/🔓 표시·「지금 잠그기」.
2026-09-27(Claude) 「오늘의 섹터 신호」(`views/SectorSignalSummary.jsx`)를 전체 섹터 한 표(섹터·신호등·핵심 사유 한 줄, 행 클릭=섹터 로테이션 상세)로 개편. Info 메뉴 재편: 시황(주요 지표·수급 현황·종합 RS·자금 흐름·섹터 지표·섹터 로테이션·ETF 자금)/종목/퀀트지표/공시·리포트/내 투자, 라벨 이모지 자동 제거(`stripEmoji`).
2026-09-27(Claude RS 점검) RS 계산이 5가지 — [docs/RS_METHODS_REVIEW_20260927.md](docs/RS_METHODS_REVIEW_20260927.md). 종합 RS 섹터 칩의 "100"은 화면이 최저~최고로 늘린 값이라 제거(반도체 실제 12M 평균 RS 74.9).
2026-09-27(Claude) 키움 8050 재확인: 등록 IP(49.170.20.30)는 안 바뀌었고(`logs/kiwoom_ip_state.json`) 지금 직접 발급 테스트·최신 백엔드 세션의 `키움외국인지분율`(133,823행)도 정상 — 오늘 낮 실패 9,444건은 재시작 이전 구간의 일시 장애(429 폭주 직후 8050 다발)로 추정, 현재는 정상. 텔레그램 관심도 수집은 사용자 지시로 재개 보류(대안 검토 중, `telegram_monitor.py` 비활성 유지).
2026-09-27(Claude UI 마무리) ① 모바일 사이드바 높이가 하단 고정 메뉴(60px)를 빼지 않아 맨 아래 섹션(「내 투자」)이 그 뒤에 가려져 눌러도 하단 메뉴 버튼이 대신 눌리던 문제 수정(App.jsx aside height calc). ② 「섹터 지표」를 「섹터 분류」로 개명해 반도체 섹터 바로 아래로 이동(퀀트지표 섹션), 내부의 주도섹터 진입신호 표는 섹터 로테이션과 중복이라 제거(MarketRadarView.jsx) — 섹터 로테이션이 정본. ③ 국내 종목 상세 재무 지표 타일(7→8칸)에 RS(종합) 추가, 신규 경량 엔드포인트 `GET /api/stock-analysis-rs/stock/{code}`(대시보드 캐시 재사용, 재계산 없음) — 최초 구현이 StockAnalysis의 안정화 클로저(_saState.current 패턴) 밖에서 상태를 직접 참조해 절대 갱신되지 않던 버그를 `_saState.current.stockRs`로 수정. ④ Stock Lab 내부 가로 탭(전략 센터 6개·실험 로드맵 5개)을 Stock Info처럼 왼쪽 메뉴로 재배열 — StrategyHub/ExperimentRoadmapView에 initialHubTab/initialPageTab prop 추가(MarketRadarView initialSector와 동일 패턴), 탭 키는 `strategy_hub_*`/`exp_roadmap_*`. ⑤ Stock LLM을 정식 모듈로 승격(`/stock-llm`, 키도 경로와 동일하게 `stock-llm` — 라우터가 첫 URL 세그먼트를 그대로 MODULES 키로 조회하므로 `llm`처럼 다르면 허브로 튕김) — 다른 모듈과 동일한 AppBar+왼쪽 사이드바 안에서 Brian_RAG를 iframe으로 연다(`hub/StockLlmView.jsx`). iframe 내부 UI가 예상(밝은 테마)과 다른 다른 구성(어두운 테마, 검색/분류체계/주제 탭)으로 떠 있음 — 다른 세션이 Brian_RAG 프런트를 별도로 교체한 것으로 보임, 내부 테마는 이 세션 책임범위 밖이라 손대지 않음.
2026-09-27(Claude) Stock LLM 내부 테마 라이트 전환: `/Volumes/Realtek_NVME/Brian_RAG/ui/dashboard.html`(다른 세션이 오늘 저녁 새로 만든 정식 프런트 — 기존 web_app.py 인라인 HTML은 폐기됨, `web_app.py.bak_20260927`에 구버전 보존)의 `:root` 다크 토큰 + 태그/배너/인사이트 텍스트 리터럴 색을 라이트로 교체(백업 `runtime/backups/brian_rag_dashboard.html.before_light_20260927`). Brian_RAG는 별도 비-git 폴더라 이 커밋 범위 밖 — 파일 직접 수정만 적용, 재시작 불필요(정적 파일 즉시 반영 확인).
2026-09-27(Claude) 섹터 분류(구 섹터 지표) 재정리: 메뉴 순서를 반도체 섹터 앞으로, 가로 스크롤 탭(오른쪽 섹터가 안 보이던 문제) → 15개 섹터 전체를 감싸는 히트 그리드로 교체 — 박스 하나에 위 미국(전일 대표주 평균, 워크포워드 검증 6섹터만)/아래 한국(당일 평균등락) %, 붉음=상승·푸름=하락 배경 강도, 한국 등락 내림차순 정렬로 핫한 섹터가 상단에 오도록. 미국 신호 키 체계(auto_ev/healthcare/financials/materials/industrials)가 섹터 탭 키와 달라 매핑(US_KEY_TO_RADAR_KEY) 추가. 새 API 호출: `/api/market-radar/all`(기존에 있었으나 이 화면에서 미사용이던 15섹터 요약).
2026-09-27(Claude 미국 종목 페이지 정보 격차 보강 — 수급 제외) 사용자가 국내 종목 페이지 수준 정보를 미국 페이지에도 요청, 수급(기관/외국인 순매수)만 범위에서 제외하고 진행. **먼저 정정**: 직전 조사에서 "컨센서스/RS 없음"이라 답했으나 오답이었음 — `/api/us/stocks/detail/{ticker}`(main.py get_us_stock_detail)는 이미 `target_mean_price/recommendations_summary/earnings_estimate/revenue_estimate`(yfinance) 등 컨센서스 전체와 `rs_score`(S&P500 대비 3개월 초과수익) 를 반환하고 프론트([App.jsx:7528](frontend/src/App.jsx:7528) 부근, `rs_score`는 7034/7159)도 이미 렌더링 중 — 국내 전용으로 막힌 건 별개 라우트 `/api/consensus`뿐. 실제 빠져 있던 건 두 가지: ① **주봉/월봉**: `us_price_history`가 일봉만 저장하고 `us_market_data.aggregate_weekly_ohlcv`가 있어도 API/화면과 미연결이었음 → `us_market_data.py`에 `aggregate_monthly_ohlcv` 신규(공통 로직은 `_aggregate_by_bucket`로 통합) + `/api/us/stocks/chart/{ticker}`에 `period=daily|weekly|monthly` 파라미터 추가(원본 일봉을 그대로 집계) + 프론트에 일봉/주봉/월봉 토글과 10년 구간 버튼 추가(`chartPeriodUs` state, App.jsx:6083/6282/7234). 브라우저로 AAPL 일/주/월봉 전환 확인 완료. ② **재무제표/현금흐름 커버리지 감사 부재**: 국내는 DART 다층검증이 있는데 미국은 온디맨드 수집뿐이라 커버리지 통계가 없었음 → `scripts/audit_us_financial_coverage.py` 신설(연간/분기별 종목 커버리지 %, 핵심 필드 NULL율, 상세페이지 최소기준 미달 표본) → `docs/us_financial_coverage_audit_latest.md`. 결과: 유니버스 3,676개 중 연간 재무 90.78%·현금흐름 90.72% 커버, 미달 종목은 대부분 SPAC(블랭크체크 회사, 재무가 원래 얇음). `tests/test_us_market_data.py`에 월봉 테스트 추가, 전체 통과.
2026-09-27(Claude 섹터 로테이션 ↔ 섹터 분류 통합) 사용자 지시("두 화면 섹터가 안 맞는다, 세분화가 좋겠다, 미국 주식 없으면 대표종목 추가")로 두 화면을 18개 섹터로 일치시킴. ① `sector_rotation.py`(10개)에 `market_radar.py`의 radar_sector_override 큐레이션을 재사용해 8개 신규(자동차/산업재·건설/해운/금융·지주/소재·화학/철강·비철금속/통신·플랫폼/IT·하드웨어) 추가, "전력기기" label→"전력산업"으로 표시명만 통일(dict 키는 backtest_common.py 등 다른 참조 보존을 위해 유지). ② `market_radar.py`(15개)에 반대로 로테이션에만 있던 3개(기판/패키지·화장품/뷰티·의료기기/미용) 신규 추가 — 국내 종목은 로테이션 큐레이션 재사용, 해외 대표주는 신규 선정(`scripts/ops/seed_new_radar_sectors_20260927.py`, radar_sector_override에 35건 적재). "K방산"→"방산" 표시명 통일. ③ 미국 오버나잇 신호: 기존 6개 검증 섹터(_SECTOR_LEADLAG_DEFS, backtested_hit_rate 있음)는 유지하고, 나머지 12개는 워크포워드 검증 없는 대표종목 바스켓 단순평균을 `_SECTOR_REP_BASKETS`로 신규 추가해 `validated:false`로 구분 반환(과장 방지) — 화면은 "미국·참고" 라벨과 옅은 명도로 구분 표시. 새 종목의 미국 시세는 PG `us_price_history`(신호 계산용)와 `us_market.db`(섹터 상세 화면용) 두 곳 모두에 yfinance로 적재 필요함을 이번에 재확인(두 DB가 별도 경로 — 각 55개/58개 티커 2년치 적재). 재정렬 후 `/api/sector-rotation/refresh-cache`(DB 캐시, `sector_rotation_cache` 테이블) 수동 실행 필요 — 다음 스케줄러 실행부터는 자동 반영.
2026-09-27(Claude 미국 주도섹터·주도주 판정 신규) 사용자 지시("미국 나스닥/S&P500도 주도섹터·주도주 판정해줘, 섹터로테이션/섹터분류 중 어디가 맞을지 판단, 전체 구성도 정리")로 ① 역할 분리 결정: **섹터 로테이션=점수·4분면·리더종목을 산출하는 판정 엔진**(국내 담당 함수가 이미 그 역할), **섹터 분류=시세 비교/탐색 카탈로그**(점수 로직 없음) — 신규 기능은 섹터 로테이션에 추가하고 섹터 분류 헤더에 안내 문구만 추가. ② 신규 `routes/us_sector_rotation.py`: 11개 GICS 유사 섹터(SPDR 섹터 ETF 11종 XLK/XLF/XLE/XLI/XLP/XLY/XLV/XLB/XLU/XLRE/XLC를 섹터지표로, us_stock_meta.sector와 매핑) × `?universe=sp500|nasdaq`(us_stock_meta.index_name 필터, 벤치마크 SPY/QQQ). 국내와 달리 수급·실적 데이터가 없어 가격·거래량 팩터(RS 초과수익 4주/12주 + 거래량비 + 섹터폭[52주고점권 비율])만으로 점수·Leading/Improving/Weakening/Lagging 4분면·진입단계 산출(임계값은 국내와 동일 BUY65+/WATCH40+ 유지). 리더종목(주도주)은 **52주 고점권 모멘텀 기준**(IBD/오닐 스타일)으로 국내(52주 저점 근처 저평가 반전 후보)와 의도적으로 반대 방향 — 시장 성격 차이(미국=추세 추종, 국내=수급 선행) 반영. API 4종(leadership/scores/rotation-map/top-picks), 모듈 내 캐시 TTL 15분. SPY/QQQ/11개 섹터ETF+미도입 티커(원자력·해운·소재 등 대표주) 총 68종을 yfinance로 PG `us_price_history`에 2년치 신규 적재. ③ `SectorRotationView.jsx`에 국내/S&P500/나스닥 상단 토글 추가 — 기존 4탭(주도섹터·진입/섹터스코어/4분면맵/RS히스토리) 중 앞 3개를 국내·미국 공용으로 재사용(같은 컴포넌트가 API만 갈아끼움), RS히스토리는 미국 월별 데이터 미제공이라 미국 모드에서 숨김. 국내 전용 컬럼(외국인·기관수급/수출·영업이익YoY)은 미국 모드에서 RS·거래량비·섹터폭·기간수익률로 교체. S&P500 11섹터 계산 ~11초, 나스닥(3,600종목) ~23초 — 캐시 히트 시 즉시 응답.
2026-09-27(Claude 국내/미국 리더종목 기준 차이 강조 + 미국→국내 선행신호) 사용자 지시 2건("설계 차이를 명확히 표시" · "국내는 미국의 후행이니 미국 결과를 국내에 적용 가능하게") 반영. ① **기준 차이 배너**: SectorRotationView.jsx 상단에 국내(🇰🇷 52주 저점권 저평가 반전)/미국(🇺🇸 52주 고점권 모멘텀 추종) 2단 카드를 탭·토글과 무관하게 항상 노출, 현재 선택된 시장 쪽을 굵은 테두리로 강조 — 이전엔 subtitle 한 줄이라 놓치기 쉬웠음. ② **미국 선행→국내 후행 신호 신규**: `scripts/ops/analyze_us_kr_sector_leadlag_20260927.py`로 미국 섹터 ETF 당일등락 vs "다음 국내 거래일" KR 섹터 바스켓 등락의 방향일치율을 실측(2024-09-30~2026-09-23, 483쌍, 학습60%/검증40%, market_radar.py의 기존 6개 검증 신호와 같은 정렬 방식) — 18개 KR 섹터 중 16개가 미국 GICS 섹터에 매핑되고 검증 적중률 49.0~66.0%(원자력·2차전지는 대응 섹터 없음, 매핑 제외). 결과를 `routes/sector_rotation.py`의 `US_TO_KR_LEADLAG`(정적 표, tier: strong≥58%/moderate 54~58%/weak<54%)에 반영, 신규 `GET /api/sector-rotation/us-leadlag?universe=sp500`가 이 표 + `us_sector_rotation._score_sector_us()`로 얻은 미국 섹터의 "지금" 국면을 결합해 반환. 프런트(국내 모드 전용)는 ① 상단 요약 배너(18개 섹터 방향 ▲▼ pill, tier 색점) ② 주도섹터 진입 테이블의 섹터명 아래 인라인 배지(`🇺🇸▲기술` 등)로 표시 — 신뢰도 낮은 신호(weak)까지 굳이 강조하지 않되 투명하게 함께 보여줌. 결과 원본은 `docs/us_kr_sector_leadlag_backtest_20260927.json`(재현 가능).
2026-09-29(Claude 계좌현황 포트폴리오 전면 교체) 사용자가 HTS 캡처(10종목, 2개 소계로 검산: 572,194,343/102,306,727 + 6,907,500/-745,350)를 주고 "이게 전체 보유종목"이라고 확정 — 반영 범위를 먼저 AskUserQuestion으로 확인 후(기존 DB에 이미지에 없는 종목 30여개가 더 있어 삭제 여부가 갈림) 사용자가 "전체 교체, 나머지 삭제"를 명시적으로 선택. `scripts/ops/replace_portfolio_20260929.py`로 기존 `portfolio` 53행 전량을 `backups/portfolio_backup_20260929.csv`에 백업한 뒤 삭제하고, 캡처 10종목(에이엘티·아이엠티·에스티아이·티에프이·월덱스·에스지헬스케어·큐리오시스·리브스메드·LS에코에너지·AJ네트웍스)만 정확한 수량·매입가로 재삽입(매입총액 역산으로 검산 완료, 큐리오시스는 기존 DB에 없어 stock_universe에서 코드 494120 신규 조회). `GET /api/portfolio`로 10종목 정확히 반영 확인.
2026-09-29(Claude 미결 3건 검토 — governance 전략 재판정·수급 신호 유효성 검증) ① **v5/vbr/v1_value 재활성화 불가 확정**: v5(-4.65%, +0/6), v1_value(-2.67%, +2/6)는 9/27 재계산으로 더 악화. vbr은 avg6 +22.8%·+3/6이나 rank=legacy(verification_status=0)라 governance 기준 `rank >= 1` 미달 — 재실행해도 동일 결과. 세 전략 모두 retired 유지. ② **kiwoom_foreign_flow(외국인지분율) 신호 기각**: 2026-03~09 6개월 데이터, 20일 weight 변화 → 30/60일 forward return, Q5-Q1 spread ≤ +1.05pp, Spearman r=0.025~0.042 → 경제적 무의미. ③ **kiwoom_investor_daily 수급 신호 예측력 없음**: 대형주 500개 2021~2025 월말 스냅샷(22,545개). orgn 20일 누적 → 3/6/12개월: Spearman r=-0.008~+0.002(p>0.20, 무의미). frgnr_invsr 12개월: r=-0.031(p<0.001, **역방향** — 외국인이 판 종목이 오히려 12개월 수익률이 높음, Q5-Q1=-5.42pp). **결론: backtest에 직접 연결 가치 없음**, price_history 기존 inst_net_buy/frn_net_buy로 충분. 분석 스크립트: `scratch/kiwoom_investor_signal_test_20260929.py`. ④ **삼성전자 가격 오류 확인**: price_history 2022~2024 기간 2배 이상 급변일 = 0건, price_jump_audit 2022+ 행 없음. 이전 세션 "2배 이상 중복 행" 메시지는 재무 데이터(CFS/OFS 혼재, is_annual=True 연간합계 vs False 분기증분 4.3배 차이)에서 유래한 것으로 주가 오류 아님.
2026-09-29(Claude Key Indicator 공개 화면 — 상세 이력 복원 + 관리 콘솔 링크 제거) 사용자 지시 2건: ① "예전엔 주요 경제지표 페이지가 상세 내역을 보여줬는데 지금은 안 보인다" ② "Key Indicator 페이지에 관리자 콘솔 링크가 그대로 살아있다, 삭제해". 코드는 이 저장소 밖 `/Volumes/Realtek_NVME/AI System/codex/ceo-briefing-platform/frontend`(newsinfo.cloud, 정적 `python -m http.server 5500`로 서빙). 조사 결과: 9/27 공개화면 단순화 당시 옛 상세뷰(10년 이력 차트+표, `kai.js`의 `showDetail()`)가 통째로 빠졌는데, 정작 **백엔드 API(`/api/eco/indicators/{code}/history`, `/api/global-macro/timeseries/{code}`)는 이미 `role_gate.py` PUBLIC_READ에 등록돼 있어 프런트만 안 쓰고 있던 상태**(백엔드 변경 불필요). 또한 현재 관리 콘솔(`console.html`+`admin-console-runtime-v2.js`)에는 애초 경제지표 페이지 자체가 없어(구식 `kai.js`에만 존재, 배선 안 됨) "복원할 관리자판"도 실질적으로 없었음 — 그래서 공개 화면(`keyindicator.js`) 안에 직접 상세이력 모달을 새로 구현: 국내·글로벌 지표 표의 행 클릭 → 모달에서 의존성 없는 인라인 SVG 스파크라인 차트 + 최근 30건 표(날짜·값·증감·증감률) 표시(`index.html`+`keyindicator.js`+`keyindicator.css`, 캐시버스터 `?v=20260929`). `index.html` 헤더의 `<a class="ki-admin" href=".../admin/admin_ki">관리 콘솔(관리자)</a>` 링크는 완전 삭제(공개 페이지에 관리자 진입점을 노출하지 않음 — 실제 관리자 접근은 stock.leanguy.cloud 관리자 메뉴로만). 브라우저에서 국내(실업률, 125건 10년치)·글로벌(WTI 원유, 1,047건) 둘 다 정상 동작 확인.
2026-09-29(Claude 전체 점검 8건 — 키움 IP 재등록 필요/체인 잡 6주 정지 수정/포트폴리오 다크색 잔재/성능) 사용자가 한 번에 8가지 문제 제기, 전수 조사·수정. **⚠️ 사용자 조치 필요**: 공인 IP가 9/24 이후 `49.170.20.30→49.170.20.33`으로 또 바뀌었는데 키움 포털에 미등록(8050) — `logs/kiwoom_ip_state.json` 확인, 새 IP를 키움 REST API 포털 허용 IP에 등록해야 함. 이게 ③④번(대차/공매도·프로그램매매 정지)의 직접 원인. ① **로딩 속도**: `analysis`(국내종목) 페이지가 종목 하나 열 때 API를 **55개 동시 호출**하고 그중 `/api/company-intelligence/company/{code}`가 18초·`/api/extra-signals/extra-signals/{code}` 14초·`/api/kiwoom/summary` 12.9초 등 개별 응답 자체가 매우 느림 — company-intelligence는 캐시가 전혀 없이 텍스트근거 스캔+동료비교+**매 GET마다 DB 재기록(`_persist_profile`)**까지 하고 있어 10분 TTL 캐시(`_COMPANY_INTEL_CACHE`, `?refresh=true`로 우회 가능)를 추가— 이 한 엔드포인트만 조치, 나머지 다수 느린 엔드포인트는 이번엔 손 못 댐(후속 필요, 목록은 이 항목 참고). ② **계좌현황 색상 불일치**: `App.jsx` PortfolioView의 외인/기관 수급 타일이 라이트테마 전환 코드모드가 못 잡은 하드코딩 다크네이비 배경(`rgba(20,30,50,0.75)`)에 다크텍스트를 얹고 있어 거의 안 보였음 — 이미 계산돼 있던 `light().bg`(연한 초록/빨강/회색 틴트)를 쓰도록 수정. 같은 패턴을 전체 프런트에서 재검색해 `EtfCheckView.jsx`의 sticky 표 헤더(`rgba(10,18,50,0.98)`, 98% 불투명 다크네이비)도 동일 문제로 발견·수정(다른 페이지와 통일된 `#dbe6f7`/`#14315f`). `rgba(0,0,0,0.6x)` 3건은 모달 배경 딤 처리라 정상— 오탐 아님. ③④ **대차/공매도·프로그램매매 정지**: `program_trading_daily`·`broker_program_market_daily` 둘 다 9/23에 멈춤 — 원인은 키움 8050(위 IP 재등록 필요 항목). ⑤ **바닥/반등 신호**: `routes/extra_signals.py`가 매 요청마다 price_history 최신값으로 즉시 재계산하는 구조라 스케줄러 없이도 매일 자동 반영됨(정상 동작, 응답이 느린 건 ①과 같은 원인). ⑥ **투자 근거·검증 8/13 정지 — 6주간 조용히 막혀있던 잡 체인 발견·수정**: `_job_krx_base_info`(매일 18:35) 안에서 자본행위보정→가격급변감사→외부가격검증→시장국면→설명형신호→**전략센터전진신호(`live_signal_registry` 적재)**→신호사후성과→전진검증감사가 순차 `if returncode==0` 중첩 조건으로 체인돼 있는데, 첫 단계 `build_corporate_action_adjustment_engine.py`의 `stock_price_daily` 전체 LAG 윈도우함수 스캔(격리실행 시 ~18~20초)이 스케줄러 동시부하 시 기본 statement_timeout(30s)을 매일 초과해 `QueryCanceled`로 실패 → 이후 7단계 전부 한 번도 안 돌아 `live_signal_registry` 8/13 이후 신규 신호 0건(live_signal_outcomes는 기존 신호 사후추적만 계속 업데이트돼 "부분적으로는 최신"이라 더 못 알아챘음). 스크립트 세션 한정 `SET statement_timeout='120s'`로 수정(전역 30s는 유지, `scripts/audit_and_repair_postgres_data.py` 등 기존 선례와 동일 패턴) — 수동 실행으로 1단계 확인 완료(성공, 4,637건 처리), 2~8단계는 이 커밋 시점 백그라운드로 체인 실행 중(가격급변감사가 몇 분 걸릴 수 있음 — CLAUDE.md 알려진 이슈의 "서버 재시작 직후 price_history AccessExclusiveLock" 항목과 같은 스크립트). ⑦ Key Indicator 복원 — 바로 위 항목 참고(같은 세션에서 처리, 실제로는 반영돼 있었고 브라우저 캐시 문제로 추정 — 사용자에게 강력 새로고침 안내). ⑧ **git 충돌 없음** — `git status`에 충돌 마커 無, merge/rebase 진행 상태 無, 현재 브랜치는 원격보다 2커밋 앞선 정상 상태.
2026-09-29(Claude ETF 자금 페이지 경고 배너 근본 수정 — 상장폐지 ETF 자동 감지·제외) 사용자 지시("이티에프는 계속 폐기 생성이 되는데 적절한 조치를해") — 바로 위 항목 ③에서 원인만 규명하고 미뤄둔 건을 마무리. **근본원인**: KIS 마스터파일(ETF 유니버스 동기화 소스)이 KRX 상장폐지를 즉시 반영 안 해, 상폐된 종목(454180/464240/488200/488210)이 유니버스에 계속 남아 매일 빈 PDF를 내고, 파이프라인 안에 독립적으로 존재하던 **all-or-nothing "전종목 성공" 판정 게이트 4곳**(`full_pdf_audit.health()`/`full_pdf_collector.assess_and_publish()`/`verify_daily_pipeline.verify()`/`publish_direct_stock_daily._quality_gate()`)이 전부 이 4개 때문에 9/23 이후 영구적으로 "미완료"로 막혀 있었음(1,171/1,175=99.7% 정상 수집되고도 화면엔 "6일째 갱신 안 됨"으로 표시). **조치**: 신규 `ETF_check/etf_delisting_watch.py`(`etf_delisting_exclusion` 테이블 신설) — 최근 PDF 스냅샷이 threshold일(기본 2일) 연속 empty/error인 종목을 자동 감지해 제외 등록, 이후 성공하면 자동 복구(self-healing)하는 상시 감시 스테이지. 4개 게이트 전부에 `_excluded_delisted_tickers()` 필터를 추가해 PDF 관련 커버리지 체크(스냅샷·성공건수)만 제외 반영하고, 시가총액(`etf_scale_daily`)은 상폐 후에도 값이 남아있어 원래 전체 유니버스 기준 그대로 유지(직접 쿼리로 확인 후 반영). `scripts/run_etf_daily_pipeline.sh`에 `delisting_watch` 스테이지를 `full_pdf` 직후 비차단(파이프라인 전체를 막지 않음)으로 추가. 검증: 이미 수집된 9/29 스냅샷으로 4개 게이트 전부 재실행해 통과 확인(`verify_daily_pipeline` ok:true, `latest_publishable_date()`가 9/23→9/29로 복구) → `run_etf_direct_publish.sh` 실행해 `published:2693` 반영 → 브라우저에서 `/info/etf_check` 경고 배너 사라지고 "최근 수집일: 2026-09-29" 정상 표시 확인. 향후 새 ETF가 상폐돼도 사람 개입 없이 2일 내 자동 격리된다.
2026-09-29(Claude 후속 — 전 페이지·탭 전수 점검 + 8건 마무리) 사용자 지시("페이지마다 들어가서 에러 확인, 탭도 눌러봐" · "나머지 항목도 완벽하게 마무리"). ① **잡 체인 재검증 완료**: 백그라운드로 돌리던 2~8단계(가격급변감사→...→전진검증감사) 전부 exit=0 완료 확인. 다만 6단계(전략센터전진신호)가 `captured:0, skipped_existing_episode:8`을 반환 — `live_signal_registry`가 여전히 8/14·37건에 멈춰 있는 이유는 현재 추적 중인 두 전략(v_contract_momentum·v_gc)의 "에피소드"가 6주 정지 동안 한 번도 안 닫혀 여전히 "열려있는" 것으로 간주돼 신규 등록을 스킵하기 때문(중복 방지 로직 자체는 정상 동작) — 두 전략 모두 `elapsed_calendar_days:47`(정책 horizon 20일을 훌쩍 넘음), `status:collecting`으로 조만간 결과가 확정되며 앞으로 매일 정상 실행되므로 며칠 내 자연 해소 예상, 강제 조치 안 함. ② **전 페이지 콘솔 에러 전수 점검**: Stock Info 21개 탭 + Stock Lab 16개 탭 + 허브 랜딩, 총 38개 화면을 새 브라우저 탭(과거 세션 잔여 에러 섞임 방지)으로 전부 열어 콘솔 에러 확인 — **전부 에러 0건**. 잠금 화면(내 투자·관리자·Stock LLM)도 정상적으로 잠금 UI만 표시(크래시 없음). 섹터 로테이션(국내→S&P500 전환, 4분면 맵), 섹터 분류(기판/패키지 타일 클릭) 등 페이지 내부 탭·클릭도 직접 눌러 확인 — 전부 정상. ③ **신규 발견: ETF 자금 페이지 자체 경고 배너 — 원인 규명**: `etf_check` 탭 상단에 "ETF 데이터가 최근 6일 갱신 안 됨(9/23 기준)" 경고가 떠 있어 조사 — 일별 파이프라인(`run_etf_daily_pipeline.sh`)은 매일 정상 실행 중이고 1175개 중 1171개(99.7%)는 매일 새로 수집되고 있으나, **`etf_pdf_full_audit`의 "healthy" 판정이 all-or-nothing이라 단 1개 티커라도 빈 PDF면 그날 전체가 "미완료"로 처리**되고, 정확히 4개 티커(454180/464240/488200/488210)가 9/28부터 계속 빈 PDF(`raw_pdf/*/454180.json.gz`가 9/23 1750바이트→9/28부터 46바이트=빈 배열 `[]`)를 반환해 그 뒤로 "healthy" 날짜가 하나도 안 쌓임. 웹 검색으로 488210(KIWOOM K-반도체북미공급망)이 **9/22 KRX 상장폐지 공시**, 9/23부터 거래량 0임을 확인 — 나머지 3개도 같은 시기 상장폐지로 추정(개별 확인은 못 함). `stock_universe`에도 4개 다 없음(교차 확인). **코드 수정은 보류**: ETF 유니버스가 KIS 마스터파일(`KIS_MASTER_ALNUM_V2`) 동기화에 의존하는데 그 파일이 아직 이 4개를 안 뺀 상태로 보이고, 운영 중인 금융데이터 파이프라인의 판정 로직을 이 세션에서 검증 없이 건드리는 위험을 피하기 위해 원인 규명까지만 하고 실제 제외 처리는 다음 세션/사용자 확인 후로 넘김(운용사 상장폐지 공시 근거: 키움자산운용 488210, 상세 조사 시 KIND 공시사이트 acptNo 기반 검색 가능).
2026-10-02(Claude SQLite 제거 마무리 — live_signal_tracker + capture_signals + routes 핵심 파일): ① `live_signal_tracker.py` `update_outcomes` 함수 PG 전환 완료: `conn.row_factory=sqlite3.Row` 제거, `signal["key"]` dict 접근 → `cur.execute()+cols` 방식, `?`→`%s`, `connect_stock_db`→`db_compat.connect_primary_db`. ② `scripts/capture_strategy_center_forward_signals.py` PG 전환: `connect_stock_db`→`db_compat.connect_primary_db`, `conn.execute()`→`cur.execute()`, `?`→`%s`. ③ routes/ 핵심 파일 `connect_stock_db`→`db_compat.connect_primary_db` 명시 교체: `trend.py`(3곳, `STOCK_DB_PATH`+`DB_PATH` 제거), `signals.py`(1곳), `contract_advance_signals.py`(1곳+`DB_PATH` 제거), `company_intelligence.py`(4곳), `cherry_screener.py`(2곳+마이그레이션 주석 제거). ④ 확인: `db_utils.connect_stock_db`는 `IS_POSTGRES=True` 시 이미 `PostgresCompatConnection`을 반환 → `scheduler.py` 등 30개+ 잔여 파일은 동작 정상이므로 긴급 교체 불필요. ⑤ `db_compat.PostgresCompatCursor`가 SQL `?`→`%s` 자동 변환 확인 — 기존 SQLite 쿼리 호환.
2026-10-02(Claude 프론트엔드 최적화 4건 + hidden 탭 5개 복원 + Key Indicator 개선):
① extra_signals 3분 캐시(`_EXTRA_SIGNALS_CACHE`, TTL 180s), kiwoom summary 5분 캐시(`_KIWOOM_SUMMARY_CACHE`, TTL 300s) — 14초·12.9초 응답 캐시 처리.
② Stock LLM 접속 시 왼쪽 메뉴 2개 생기는 버그 수정: `App.jsx` aside에 `display: module === 'stock-llm' ? 'none' : 'flex'` + 모바일 오버레이도 stock-llm 제외.
③ 모바일 API 토큰 팝업 `window.prompt` → DOM 인라인 모달(`apiToken.js` 전면 재작성, 취소 후 10분 쿨다운 유지).
④ `modules.js` hidden 탭 5개 → 각 섹션으로 복원(info: watchlist·insight → 종목 섹션, lab: screener·megatrend → 종목발굴, backtest → 전략센터); `App.jsx` NAV_ITEMS에 5개 아이콘·라벨 추가(커밋 40d22ef).
⑤ newsinfo.cloud `index.html` 탭 바에 「🛰️ 시장분석 · AI 인텔리전스 ↗」(/kai/) 바로가기 추가 — 9/27 공개화면 교체로 사라진 kai.js 기능 접근 복원. 이력 모달(스파크라인 차트·상세 이력 30건) 및 CSS도 함께 커밋(ceo-briefing-platform 1d0dba2).

2026-09-30(Claude Stock LLM LLM 보강 정체 개선): 사용자가 `/stock-llm/llm_console`의 "LLM 보강"이 2711 근처에서 정체된다고 지적. Brian_RAG Postgres 확인 결과 실제 enriched는 2,714건까지 올라갔고 `com.brian-rag.enrich` launchd job도 running 상태였으나, 한 건당 20~50초 걸리는 7B Ollama 추론 + `EOF while parsing` JSON 잘림 실패 + hourly StartInterval 때문에 중간 yield 후 최대 1시간 쉬는 구조가 체감 정체의 원인. `/Volumes/Realtek_NVME/Brian_RAG/scripts/run_enrichment.py`에 compact JSON 규칙과 truncation retry(CompanyFacts 1800→2800 tokens, ReportFacts 1200→2200 tokens)를 추가. `scripts/run_enrich_job.py`는 사용자 interactive insight가 없고 ingest가 끝난 상태에서 최대 55분 동안 idle loop를 돌며 pending reports를 계속 처리하도록 변경하고, idle turbo governor 기본값(duty 0.95, max_cpu 90)을 적용. `scripts/service/install_launchd.sh`의 enrich StartInterval은 3600→600초로 축소해 프로세스가 끝나도 10분 내 재시도하게 함. 문법 확인은 `ast.parse`로 통과(`py_compile`은 외부 Brian_RAG `__pycache__` 쓰기 sandbox 제한으로 사용 불가).
| 2026-11-16 | Stock Lab 프론트 오류처리 보강(commit 4989aa4): BacktestView 폴링 언마운트·삭제 안전, GemsDailyView/StrategyHub ExperimentLedger/MegatrendView r.ok 오류 표시. Kiwoom 신용v2·외국인한도 수집기 스케줄 등록은 승인참조 하드코딩 문제로 철회(사용자 결정 대기). 급등락 _load_series V2 재작성은 속도 이득 없어 되돌림. |
| 2026-11-17 | 급등락 _load_series 가속: stock_universe 조인의 36억 행 Join Filter 제거(유니버스 메타 선조회+200코드 청크 가격 조회+REPEATABLE READ 스냅샷). 운영 DB 신/구 JSON 동일(982,808행), 180s→20s. 오케스트레이터 orch_submit 다리·DeepSeek 폴백 활성화(agent_orchestrator 574790e); 큐 정지(worker_count=0) 원인은 조사 대기. |

2026-10-02(Claude 포트폴리오 행 부활 정리 — 사용자 지시 "원인 확인 후 정리해") 원인: 커트오버 자동복구(SQLite→PG 브리지)가 09-29 사용자 삭제분 49행을 되살림(로그 `portfolio: scanned=49 sqlite=50 postgres=59`). 49행 백업(`portfolio_backup_revived_rows_20261002`) 후 삭제 → 10종목(run_id `portfolio_revived_cleanup_20261002`), 사용자 관리 테이블 4종을 자동복구 판정·브리지에서 제외.
2026-10-02(Claude 파일·잡 정리 — 사용자 지시 "필요없는 잡·파이썬·md 정리", 방식 "보관 폴더로 이동" 선택) 운영 코드·launchd·스케줄러·정본 문서(CLAUDE.md/SYSTEM_MAP/hermes) 어디에서도 참조되지 않는 Python 289개(루트 23·scripts 266)·md 396개, scratch 14일 초과 1,348개(157→18MB), 완료된 launchd `us_delisted_backfill`을 `/Volumes/Realtek_NVME/stock_dashboard/archive_20261002/`로 이동(목록 `MANIFEST_*.txt`, 복원은 같은 상대 경로로 mv). `.claude/` 설정은 제외. 이동 후 전체 테스트 619 통과.
2026-10-03(Claude 숫자 데이터 자동 재수집) launchd `com.stock-dashboard.numeric-recollect-dart`(00:20, DART 키1·3, 한도 소진 시 종료)·`-fnguide`(04:00, FnGuide wcomp 원문 저장 1,000건+원문 대조) 신설(`scripts/review/daily_numeric_recollect.sh`). 스케줄러 `FnGuideDART전종목검증` 한도 450→150종목. 외국기업 16종목 재무 원화 환산(`fx_krw_20261003_131733`). 상세 [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) §6·§7.
2026-10-03(Claude Codex 의견 반영) 신규 테이블 `financial_field_verification`(현행 기준 필드 확정 상태)·`financial_facts_pit`(최초 공시값/재작성값·available_at), 매일 자동 재구축. `/api/dashboard/data-quality` 등급을 현행 기준으로 fail-closed(대조 없음=U, 원인 조사=C, 전부 일치=A), 응답에 `current_verification` 추가. 상세 docs/FINANCIAL_STATEMENTS.md §9-1.
2026-10-03(Claude 감가상각·CapEx 구성요소) 신규 테이블 `financial_dep_capex_components`(매일 재구축), `/api/dashboard/cashflow` 연간 응답에 dep_ppe·dep_rou·amort_intangible·capex_intangible·dep_cf_line_basis 추가, 종목 현금흐름표에 내역 행(App.jsx cfRows, 데이터 있을 때만). 정의는 docs/FINANCIAL_STATEMENTS.md §2-1.
2026-10-03(Codex 가격 99.99% 재확인/Claude 적용 큐) PostgreSQL `price_history` 2,801종목·8,239,506행 읽기 전용 감사 결과, 결정적 내부 게이트 통과율 상한 99.949427%로 목표 미달. 별도 핸드오프 문서는 만들지 않고, 99.99% 달성 방법·미점검 항목·Claude 적용 조건을 [docs/FINANCIAL_STATEMENTS.md](docs/FINANCIAL_STATEMENTS.md) §9-2-2에 통합.
2026-10-03(Claude .env 통합) 기준 파일 `runtime/.env` 하나로 통합(루트·antigravity·worktree는 링크, ceo-briefing은 자동 생성), launchd `com.stock-dashboard.env-sync`. DART 4번 키 추가·키 4개 순차 사용. 상세 [docs/ENV_MANAGEMENT.md](docs/ENV_MANAGEMENT.md).
2026-10-05(Claude 비12월 결산·수주잔고·Codex 검증 검토) 비12월 결산 기간 키를 회계연도(결산월 연도)+회계분기로 통일(`fiscal_period.py`, 저장 경로 전부 적용, 재배치 1,222행). 수주잔고는 원문 항등식(수주총액−기납품=잔고)으로 판정 가능 7,408행 100%(정정 773행·order_backlog 동기화, 매일 측정). Codex 제3자 검증 항목별 검토는 docs/FINANCIAL_STATEMENTS.md §9-2-6, 기준은 §2-7·§2-4-1.
2026-10-05(Claude 신호·신규상장·매출구성) 추세추종 공통 판정 `trend_rules.py`(모멘텀Easy MA5<MA20×0.96·피크Easy MA20<MA60·손절 -8%·추적 -20%, 무상증자 원주가 급변 보정)로 계좌현황 추세추종/매도시그널(`routes/portfolio.py`)과 차트시그널 종합 판정(`routes/extra_signals.py`) 통일 — 추세 유지 중 밸류만으로 매도 신호 금지. 신규 상장 매일 편입·상장 초기 가격 KIS 채움(`scripts/ops/sync_new_listings.py`, 예전엔 월 1회). 국내/해외 매출 `revenue_geography`(XBRL 지역 주석)+제품별 매출을 종목 페이지에 표시(`/api/dashboard/revenue-mix/{code}`, 묶음 `revenue_mix`).
2026-10-05(Claude 매도 기준가·사업보고서 지표 2021~) 계좌현황 매도시그널을 보유/반등 관찰/매도 + 매도 기준가(`trend_rules.exit_signal`)로 재설계. 사업보고서 본문 원문 수집(`fetch_dart_business_docs_20261005.py`)·파서(`parse_business_docs_20261005.py`: 연구개발비·가동률·원재료 가격·내수/수출·비용 성격·제품별 2021~22)·추가 계정(`build_extra_accounts_20261005.py`: 매출채권·차입금·사채·금융원가·이자)·배당 수집기 대상 전 종목화, 종목 페이지 '사업보고서 지표' 카드. 검증 기준 docs/FINANCIAL_STATEMENTS.md §8-0-0.
2026-10-05(Claude Stock Lab 전략 센터 중복 제거) "3배 라벨 연구 요약"·"휴리스틱 vs ML 상위 추천 품질" 등 연구 카드가 전략 센터 모든 페이지에 반복되던 문제 수정 — 전용 메뉴 `strategy_hub_research`(3배 후보 연구)로 분리. 시장 국면·검증 배너는 성과 매트릭스 전용, 선택 전략 요약은 추천 종목 화면 전용, 왼쪽 메뉴와 중복이던 페이지 내부 탭 버튼과 국면 배너와 중복이던 "현재 국면 전략 우선순위" 카드 삭제, 백테스트 메뉴는 실행 목록 기본 화면. V-SECTOR 설명 패널의 미정의 변수(`strategyAudit`) 크래시도 수정.
2026-10-05 오후(Claude 외부 검토 반영) 매도시그널 추세 이탈을 현재가 비교 → 원 전략대로 5일선 비교, 피크Easy 진입 252일 이력 조건, SIGNAL_RULES.md에 '원 전략과 다른 점'(이 조합은 백테스트 안 함) 명시. 인수인계 §9-2-7에 §9-2-8 결함(1,000배 오류·06:20 반복 루프·리츠·외화) 우선 배치, KRX 주가 백필 완료 반영. 루트 CLAUDE.md·AGENTS.md(신설)·세션 훅에 진입 경로 추가(루트 훅의 옛 App.jsx 경로 수정).
2026-10-05(Claude Stock Lab 전략 재검토 문서) 여러 AI 공동 검토용 [docs/Stock_Strategy.md](docs/Stock_Strategy.md) 신설 — Lab 구조 지도, 발견 15건(S01~S15: 후보 풀 무제한/백테스트 선택 규칙 불일치, 가치 스크리너 OR 조건 850종목, 어댑터 없는 전략 13개 등), Phase 0~5 개선 순서, 전략 인벤토리, 사용자 결정 대기 D1~D6. 코드 변경 없음.
2026-10-05 밤(Claude 2차 검토 반영) 06:20 `재무무결성일일` 보고 전용(값 변경 안 함, 사용자 승인), 단위 오류 복원·재적용 1,000배 거부, 리츠 키 원상 복구·`fiscal_period.is_reit`, 외화 2026Q2 원통화 정리·반기 백필 외화 제외, 매일 이상값 감시 `scripts/ops/check_financial_anomalies_daily.py`(→`data_anomaly_daily`), 매수후보 무상증자 보정, `tests/test_trend_rules.py`, 백테스트 `se_momentum(exit_mode=)` 옵션, 가격 감사 독립 소스·OHLC. 상세 docs/FINANCIAL_STATEMENTS.md §7·§9-2-7.
2026-10-05(Claude Stock_Strategy P0-5) 4분기 단독 재무의 공개일 폴백을 익년 2/15 → 연간 실제 공시일(없으면 익년 3/31)로 변경(`backtest_common._release_date`, 전략 SQL 14곳, `routes/tenbagger.py`·`cherry_screener.py`) — 미래 참조(S16) 제거, 4분기 35,808행 중 35,806행의 공개일이 늦어짐. 백테스트 재실행 전이라 성과 영향 미측정, 회귀 테스트 `tests/test_q4_release_date_20261005.py`. 상세 docs/Stock_Strategy.md.
2026-10-05(Claude Stock_Strategy P0-6/P0-7) 백테스트 run 해시에 공시일 표·정정 로그·PIT 표 버전(`_data_revision_extras`) 추가. 코드·데이터 지문은 이미 있었음(S19 정정). PIT 재무 로더(P0-6)는 PIT 표에 EPS/BPS/ROE·분기 단독값이 없고 순이익·자본 기준 일치율이 60~76%라 구현 보류 — 선행 조건은 docs/Stock_Strategy.md.
2026-10-05(Claude Stock_Strategy P0-3) Screener "Logic v1 — 전체 577종목"은 서버 캐시가 비었을 때 브라우저가 점수 하한·추세 필수·하락장 차단 없이 가치/추세/재무를 2개 이상 겹치게 한 대체 계산이었음(같은 데이터로 577 재현). 대체 계산 삭제, `get_combo_candidates`가 캐시 없을 때 사전계산 시작, `GET /api/signals/combo-status`(단계별 개수) 추가. 서버 정식 콤보는 0종목이며 재무 1,210·가치 850 통과(변별력 문제)·추세 4는 별도 과제(docs/Stock_Strategy.md S25·S26).
2026-10-05(Claude Stock_Strategy P0-2) 매트릭스 거래 0건 구간은 v12·v8·v4의 21.12~22.10으로, KOSPI>MA120 시장 필터가 그 구간 225일 중 0일 통과한 정상 동작(결함 아님). 필터 유무가 전략 평균 수익률 비교에 섞이므로 공통 지표에 현금 보유 비율 필요(docs/Stock_Strategy.md S08·S09).
2026-10-05(Claude Stock_Strategy P0-4 부분) docs/Stock_Strategy.md §6-2에 전략 27개 설명·손절/익절·시총·월한도를 코드에서 추출해 정리. 발견: 백테스트 가치 조건(Graham 25%+ OR PBR<0.7&PER<10)이 화면 가치 스크리너(15%+ OR PBR<1&PER<15)보다 훨씬 엄격 — 같은 이름의 두 규칙.
2026-10-05(Claude Stock_Strategy 잔여 처리) P0-5·P0-7 커밋(e3d76b7), D11: 공개일 게이팅 재무 로더 13곳이 `fs_quirk:dart_unit_error` 기간 34행을 입력에서 제외(fe897d5, DB 값 불변). 추세 스크리너가 적은 이유는 계산 오류가 아니라 '당일 거래량 2배' 단일 조건(월말 34시점 중앙값 RSI 통과 50→최종 10, S26). `scripts/rerun_post_fix_compare_20261005.py`로 전 전략 비교 재실행(선택 안 함, 결과 research_outputs/post_fix_20261005_rerun.json, 이전 매트릭스 matrix_pre_data_fix_20261004.json). P0-9 Codex 수락 검증 의뢰서는 docs/Stock_Strategy.md §9.
2026-10-06(Claude Stock_Strategy P0-8a) 전 전략 6구간 비교 재실행 완료(선택·화면 교체 없음). 가격·재무 무관 전략 4개는 동일, v12(paper_core)는 평균 23.3→16.2·최악 −1.5→−22.7, 평균 상승분 상당수는 데이터 정정 효과(4개 전략 분리). 8개 전략은 실행 직후 가격 무결성 게이트 실패(원인 미규명). 상세 docs/Stock_Strategy.md §9.
2026-10-06(Claude Stock_Strategy) 가격 무결성 게이트 실패 8개 전략은 실제 보유구간 오염 이벤트 때문. v12 22.11~23.10 −47pp는 077500 분할(2023-10-23) 가격 미조정 −64% 가짜 손실로 추정(D12, docs/Stock_Strategy.md §9).
2026-10-06(Claude Stock_Strategy S27) v12 22.11~23.10 −47pp는 데이터·코드가 아니라 선착순 매수 선택이 `ORDER BY` 없는 `stock_universe` 조회(물리 순서) 순서를 따라 결과가 바뀐 것 — 결정 D13 대기. run 지문의 `data_fix_log`에서 지수·환율 보정 등 무관 기록 제외, 비교 재실행 스크립트가 이전 결과를 지우지 않게 수정·v12 결과 복구. 상세 docs/Stock_Strategy.md §9.
2026-10-06(Claude Stock_Strategy D13 점수 순, 사용자 결정) v12 매수 후보를 조건 통과 종목 전체에서 개별 RS(종목 3개월−섹터 평균) 순·동점 종목코드로 선택, 종목 조회 ORDER BY 추가(`selection_order`, 기본 score). 2회 실행 동일 확인, 선택 순서만으로 구간 수익률 최대 24.9pp 차이 — 결과·원장 research_outputs/v12_selection_order_20261006.json·signal_experiment_ledger. 상세 docs/Stock_Strategy.md §9.
2026-10-06(Claude) 야간 작업 확인·후속: 사업보고서 파서 idle-in-transaction 실패 수정·재실행(원문 12,024건), 배당 무배당 재조회 건너뛰기, 4분기 재계산 5칸. 흩어진 미완료를 [docs/OPEN_ITEMS.md](docs/OPEN_ITEMS.md)로 통합(사용자 결정 필요 A·남은 작업 C·해결됐는데 남아 있던 E), CLAUDE.md·hermes.md 낡은 항목 표시.
2026-10-06(Claude Stock_Strategy v12 재점검) 매수 기회일의 62~86%에서 조건 통과 종목(중앙 4~7)이 빈 자리(중앙 1~2)보다 많고, 점수(RS) 순은 무작위 순서 12개 대비 8~67 백분위로 선별력 없음. v12에 확정 기업행위 포지션 재기준 추가(무상증자 가짜 손실 제거, S28 — 일반 엔진 등 13개 전략은 미적용). 개선 가설 H1~H6·평가 기준은 docs/Stock_Strategy.md §9.
2026-10-06 오후(Claude) OPEN_ITEMS C 처리: 시가·고가·저가 정정, 제품별 매출 2021~25 재파싱(`scripts/review/reparse_product_mix_20261006.py`), 미분류 필드 3자 분류(`classify_unclassified_fields_20261006.py`), 외부 확인 재작성값 매일 자동 반영, 퀀트지표 외국인 보유 키움 대체, 조합 백테스트 6기간(우위 없음 — docs/SIGNAL_RULES.md §5).
2026-10-06(Claude) docs/REVIEW_PLAN_20261006.md §3 문서 정리 반영(정정 표시·상태 통일·OPEN_ITEMS 링크·§9 가격 한계 1행). W1~W8 실행은 D12 등 사용자 결정 대기.
2026-10-06(Claude Stock_Strategy W1, D12 ② 승인) 조정 가격 공용 로더 `backtest_common.load_adjusted_prices` 신설(확정 계수로 후진 조정, 계수 미확정 단절은 breaks·excluded_ranges로 반환). 아직 어떤 엔진도 사용하지 않음(W2~W3 대기). 테스트 tests/test_adjusted_prices_20261006.py.
2026-10-06(Claude Stock_Strategy W1 보강) 조정 가격 로더 단절 기준을 가격제한폭 초과(거래정지 재개 제외)로 바꾸고 quarantined_basis 제외, 청산용 last_day_before_break·run 지문(계수·단절 감사 버전) 추가. 2015년 이후 단절 종목 841·제외 종목-연 1,524. W2는 아직.
2026-10-07(Claude Stock_Strategy W2) 공용 일반 엔진(_run_generic_backtest)에 조정 가격 옵션(adjusted_prices, 기본 꺼짐) 통합 — 일반 엔진 7개 전략 6구간에서 기준선과 거래 목록 동일(영향 0), 단절 전 청산·제외 구간 로직은 자체 루프 전략(W3)에서 실제 시험 필요. 공백≥60일 단절·내용 해시 지문(§7-2 A·B). 상세 docs/Stock_Strategy.md §9.
2026-10-07(Claude Stock_Strategy W2 최종) 일반 엔진 8개 전략 6구간 기존 vs 조정 비교 완료(미래 정보 편향 제거+기업행위 조정 효과, 우열 판단 금지, 생존편향 별도). 48쌍 중 27구간에서 거래 목록이 달라짐(무효 쌍 9 포함), 구간별 최대 ±수십pp. 상세 docs/Stock_Strategy.md §9.
2026-10-07(Claude) REVIEW_PLAN_20261006 §13 결정 적용·§14 잔여 처리: Stock_Strategy §8-1·OPEN_ITEMS A에 결정 기록, A5 10/2 KRX 값 감사 제외, A6 규칙(FINANCIAL §2-8, 재표기는 CFS 전용 조회 77곳 선행), D2 퇴역 배지·D3 위험 지표 열(`strategy_governance` metrics max_drawdown_pct·return_to_mdd), D11 단위 의심 표시(`/api/dashboard/revenue-mix` unit_suspect), C8 원인 분리(코드 차이). 프런트 배포는 다른 세션 미커밋 정리 뒤(A9), N1은 Lab 세션 W2.5.
2026-10-07(Claude Stock_Strategy W3-1) v12 조정 가격 이관 비교(6구간×{기준선,조정}×{점수 순,무작위 12}): 077500 인적분할 −64% 가짜 손실→공시 후 단절 전 청산 +6.4%, 196170 무상증자 보유는 재기준과 동일 결과, 052710은 이동평균 변화로 청산 시점 달라짐(원인 미검증). 마지막 두 구간은 데이터 지문 불일치로 비교 무효에 가까움.
2026-10-07(Claude 원주가 잠정 처리) 당일 KIS 값은 장 마감 뒤에도 바뀌는 잠정값(KRX 시간외 단일가 반영 추정) — 신규 `price_provisional_rows`(당일 행 표시: 게이트 + DB 트리거 `price_history_mark_provisional`), `scripts/ops/check_price_vs_krx_daily.py`가 KRX 공식값 수신 시 교체·표시 해제·오래 남은 표시 알림. 원인 관측 launchd `com.stock-dashboard.kis-close-probe`(10-07~08만, 이후 해제). 상세 docs/FINANCIAL_STATEMENTS.md §5 실패 27, REVIEW_PLAN_20261006 §17~19.
2026-10-07(Claude Stock_Strategy W3-2) v12 마지막 두 구간 재실행(유효 짝 11/13·8/13)·golden_cross 조정 이관 6구간 비교(유효 5/6, 보유 중 단절 0건, 인공물 필터 제거 효과 포함). 우열 판단 금지, 196170 2020 거래 사라진 원인 미조사. docs/Stock_Strategy.md §9.
2026-10-07(Claude Stock_Strategy §22) golden_cross 갈림일 추적: 196170 미보유는 기준선이 2020-07 −50% 사건으로 263050을 미리 제외했던 미래 정보 편향 + 현금 소진 연쇄, 차단 후보일 14·13건이 ±10pp 경로 민감도. 공시 빌리기 제한(15→3건). 진단 훅 golden_cross.GC_DIAG. docs/Stock_Strategy.md §9.
2026-10-07(Claude Stock_Strategy W3-3) sector_focus 조정 가격 이관(옵트인) 6구간 비교: 4개 구간 거래 동일, 20.3~21.11 33.3→25.9(원인 미분해), 단절 청산 0건, 후보군 생존 편향은 미해결. docs/Stock_Strategy.md §9.
2026-10-07(Claude 스탁이지 미러 계좌) `peak_mirror`·`momentum_mirror`·`value_mirror` 가상계좌(스탁이지 보유 그대로, 위험게이트·노출 합산·공통 손절 제외, 실주문 영구 차단), `peak_holding`·`peak_trade.source_price` 열, `peak_monitor.sync_mirror`. 백테스트 end는 `backtest_common.confirmed_end_date`로 잠정 가격 전날까지. 상세 docs/Stock_Strategy.md §11, REVIEW_PLAN_20261006 §23~24.
2026-10-07(Claude 백테스트 확정 가격 보완) 잠정 날짜 컷은 그날 잠정 ≥ 50%인 날만·잔여 잠정 행은 그 행만 제외(`provisional_rows`), `backtest_runs.requested_end_date` 추가, `backtest.py`의 `run_backtest*` 전부 `with_confirmed_end` 래퍼, 연구 입력에서 미러 거래 제외. 상세 REVIEW_PLAN_20261006 §25-4.
2026-10-07(Claude Stock_Strategy N1) 일반 엔진 조정 모드에 PIT 유니버스(상장폐지 종목 포함, 구간별 41~73개)·신호일 이력·PIT 시총·폐지 청산·정리매매 면제 추가, 폐지 140종목 가격 누락 62,185행 공식 표로 채움(delisted_price_fill_20261007_112641). 폐지 종목 매수는 48개 run 합계 5건. 기본값 전환은 W5.
2026-10-07(Claude Stock_Strategy §26-3 ①~③·⑤) 일반 엔진 선택 순서를 코드 순 선착순→점수 순(`selection_order` code|score|random:N, 숨은 Phase B 코드 정렬도 제거)으로 바꾸고 8전략×6구간×14순서 분포 측정(v1_value·v2·v5는 순서 무관, 나머지는 무작위 범위가 넓고 score는 대체로 중앙값 이하), 폐지 청산은 마스터 폐지 확정+종료일 10일 이내만(아니면 `unevaluable_delisting`), `MIN_HISTORY_ROWS` 전략별 최소 이력(vbr 슬라이스 버그 노출), 2026 폐지 76종목 공시 분류 — Stock_Strategy §9, 테스트 `tests/test_selection_delisting_history_20261007.py`.
2026-10-09(Claude 숫자 데이터) 연결 회사의 별도(OFS) 원문 수집 `fetch_dart_cashflow_20261002.py --ofs-extra`(야간 00:20, DART 000·013 외 상태는 빈 성공 저장 금지, 동시 실행 잠금)·적용 `scripts/review/apply_ofs_extra_20261009.py`(원문 후보 적재, 교체는 FnGuide 일치·CapEx 정의·항등식만, readback·재측정), 화면 거짓 경고 정리 `refresh_fin_validation_flags_20261009.py`(사용자 실행 대기). 확정률 72.29% — 해석·재검토 인계 docs/REVIEW_PLAN_20261006.md §50~§51.
2026-10-12(Claude 숫자 데이터) 2021~22 OpenDART 단일 경로 내부 확인 99.95%(연결 미작성 `fin_norm.effective_fs`, 재작성 기준 통일, 원문 > 잠금, 규모 검사 — `scripts/review/align_pre_window_to_raw_20261011.py`). 스케줄러 00:05 `데이터무결성후속검증`의 매출 덮어쓰기를 보고 전용으로 바꾸고 덮어쓴 9행 복원(`restore_followup_overwrite_20261012.py`). 상세 docs/PLAN_99_99_NUMERIC_20261009.md §7, FINANCIAL §5 실패 28·29.
2026-10-17(v8 MDD 계산 결함 수정) 최신기간 감사에서 보유 종목의 거래일 가격 공백을 0원으로 마킹해 MDD -99.92%가 발생하는 버그를 발견했다. 마지막 관측 종가를 carry-forward하도록 수정하고 정적 테스트 17개(27 subtests 포함) 및 최신기간 2회 재실행을 통과시켰으며 MDD는 -24.96%로 정정됐다.
2026-10-17(전략 검증기간 명시화) 카탈로그 probe 기본기간(2025-06~2026-03)이 현재 최신 가격일(2026-10-16)을 반영하지 못하는 문제를 확인해 `--start-date`·`--end-date` 옵션을 추가했다. 기본기간은 기존 비교 호환성을 위해 유지하고, 최신 성과 판단은 명시적 최신기간으로 별도 실행한다.
2026-10-17(전진검증 체인 재점검) 기존 캡처·성과 업데이트·감사 스크립트를 순서대로 실행했다. 캡처는 중복 에피소드 24건을 정상 스킵했고, outcome 신규 갱신은 0건이었다. 감사 결과 `v_gc` 8 episodes/65일, `v_contract_momentum` 9 episodes/65일로 모두 collecting이며 최소 30 signals·90일 조건 미달이다.
2026-10-17(전략 운영 문서 정합성) registry 27개와 discoverable 42개를 구분하고, 고정 as-of 2회 검증표를 `docs/STRATEGY_REPRODUCIBILITY_20261017.md`로 기록했다. 재현성 통과와 PIT·MDD·전진검증 승격은 별도 게이트로 유지한다.
2026-10-17(고수익 전략 재현성) `high_profit_compound`는 기본 90초 제한을 초과해 300초 제한으로 2회 재실행했고 동일 run_hash·수익률 8.02%·거래 13건을 확인했다. MDD 미산출은 승격 게이트에서 계속 차단한다.
2026-10-17(전략 거래비용 감사) 공통 `_net_profit()` 적용 여부를 전수 점검해 `high_profit_compound`만 `per_stock*수익률` 직접 계산으로 비용 모델을 우회하는 것을 확인했다. 해당 전략은 legacy/승격 제외를 유지하고 재작성 티켓은 [docs/STRATEGY_COST_AUDIT_20261017.md](docs/STRATEGY_COST_AUDIT_20261017.md)에 기록했다.
2026-10-17(수익률 개선 계획) `composite`의 최신기간 −23.10%와 6기간 변동성을 재확인하고, 점수 판별력·위험예산 포트폴리오·국면별 노출·매도 분포·전략 앙상블을 학습/검증 분리로 시험하는 계획을 [docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md](docs/STRATEGY_RETURN_IMPROVEMENT_PLAN_20261017.md)에 기록했다.
2026-10-17(수익률 개선 1차 실험) 최신기간에서 score80은 −16.39%, 슬롯20은 −27.59%, 이벤트 보정 제거는 −6.66%였지만 다른 기간 교차검증에서 일관성이 없어 모두 채택하지 않았다. 결과와 다음 실험 우선순위를 개선 계획서에 추가했다.
2026-10-17(과거 고수익 수치 재확인) 600%대 병합 run은 오염가격·버그로 무효화됐고, 재현 가능한 역사적 병합 run은 약 403.09%로 정정됐다. 이는 최신 composite −23.10%와 다른 실험 지표이므로 현재 승격 근거로 사용하지 않는다.
2026-10-17(최신 기준 혼용 정정) 최신 검증은 확정 주가 종료일 2026-10-15·재무 최신 확정분기 2026Q2·고정 as-of를 기준으로 했으며, 역사적 403% 병합계좌 수치를 현재 성과처럼 설명하지 않도록 문서 기준을 분리했다.
2026-10-17(composite 유효성 재판정) 최신기간 −23.10%·MDD 미산출·PIT approximate·전진검증 미충족으로 `composite`를 운영 유효 전략으로 판정하지 않았다. 함수 기본 threshold 60과 API 설명 65의 불일치도 확인해 정합성 해결을 승격 선행조건으로 기록했다.
2026-10-17(HS 전략 재현성 보강) `v10_hs`·`v11_hs` fallback 실행기가 고정 as-of를 무시하던 결함을 확인해 `_run_generic_backtest_with_sc`와 두 래퍼에 `data_asof_ts` 전달·재무행 tie-break를 추가했다. 정적 회귀 테스트 26개(27 subtests) 통과; 두 전략은 고정 as-of 2회 재실행에서 run_hash·수익률·MDD·거래수가 일치했다.
2026-10-17(전략 재현성 결함 수정) `piotroski_value`가 동일 run_hash에서 결과가 달라지는 것을 발견해 `financial_data`·`cash_flow_data` 중복 행 선택에 `updated_at DESC, id DESC` tie-break를 추가했다. 정적 회귀 테스트 26개(27 subtests) 통과; 고정 as-of 2회 재실행 결과 run_hash·수익률·MDD·거래수·상태가 일치했다.
2026-10-17(전략 재현성 고도화) 고정 `data_asof_ts=2026-10-17 09:40:00` 기준 discoverable 전략 카탈로그 42개 전부를 2회 직렬 실행해 run_hash·수익률·MDD·거래수·상태가 모두 일치함을 확인. Minervini SEPA/VCP·Trend Template·PEG 래퍼의 as-of 전달 결함을 수정하고 `OPEN_ITEMS.md` C16에 반영했으며, 아직 전체 전략의 과거기간·PIT·전진검증 승격은 미완료.
2026-10-17 밤(Claude 체리형부 채널 정리) 체리형부 대화방 9곳(25.1Q~26.10, '적절한 지식과 검증된 판단', 유료 봇 '자료실')은 **사용자 계정 세션(`telegram_session_user`)만 가입**돼 있어 수집기(다른 계정)가 접근 못 하던 것 → `scripts/ops/backfill_cherry_channels.py`로 전체 39,215건 저장, launchd `com.stock-dashboard.cherry-channels`(08:50, 최근 3일 + `cherry_notes.py` 재빌드), 중복 등록 채널 216 비활성. 사용자 지적(글 1개가 아니라 이어지는 문맥으로 봐야 함)으로 **글 묶음** 공용 모듈 `telegram_threads.py`(답장·10분 이내 이어쓰기·새 회사 분리, 접두어 오탐 차단) → `telegram_threads`(14,126 묶음, (channel_id, first_msg_id) upsert로 id 고정)·`cherry_company_profile`, 분류표 `cherry_taxonomy.py`. 반도체 11개 세부 업종은 사람이 읽고 정리한 노트 `research_outputs/cherry_notes/curated_semi.json`(근거는 '채널|첫글번호' 키), 그 외 업종은 자동 집계.
2026-10-17 저녁(Claude 후속 5건) ① Gems 잡 v3: `gemini_gems_worker.py`가 구독형 Gemini 웹으로 리포트 PDF를 실제 분석(하루 `GEMS_DAILY_MAX`=10, 로그인 없으면 0건을 사실대로 기록), `gems_daily_learned_logs.status`(analyzed/failed/placeholder/seed_unverified) 추가, Antigravity 대시보드는 analyzed만 표시. ② NotebookLM 로봇 runtime 이관·`gemini_browser.launch` 사용, 루트 로봇·로그인 스크립트는 연결 파일로 교체. ③ 미국주식 화면 백그라운드 보완 요청(`POST /api/us/stocks/refresh`)이 일반 방문자에게 토큰 창을 띄우던 것 `apiToken.js` `silentAuth`로 차단, 다른 화면에서 넘긴 티커(`sd_us_open`)가 첫 목록 로드에 NVDA로 덮이던 것 수정. ④ `biz_segment`는 다른 세션이 10-17 재파싱(`[조정]` 행 도입) — 분석 창은 조정·중단영업 행 제외·부문 총액 대비 비중, 남은 42행은 OPEN_ITEMS C20(파서 세션). ⑤ scheduler 등록부 '소스인텔리전스주간' 주석을 실제(매일 20:00)로 정정.
2026-10-17 오후(Claude 에너지 가이드 초보자용 개편 + 종목 분석 창 + 구독형 Gemini 딥 리서치) `views/EnergyOutlookView.jsx` 전면 개편(용어 사전·주장 12개 해설·업종 판정), 종목 칩 → 분석 창 `GET /api/energy-outlook/company/{code}`(국내=국내종목 화면 API 재사용 + DART 「사업의 개요」 `theme_company.py`, 미국=상세 API + `us_company_profile_cache`), 쉬운 설명 `energy_outlook_notes.py`. 딥 리서치는 사용자 지시로 **구독형 Gemini 웹**(API 아님): `scripts/ops/theme_deep_research.py` → `theme_research_reports`, launchd `com.stock-dashboard.theme-deep-research`(매월 1·16일 05:30), API `/api/energy-outlook/research`. **Gemini 로그인 소실 근본 원인**: Playwright 기본 `--use-mock-keychain`이 진짜 Chrome 쿠키를 복호화 못 해 삭제 → 프로필은 `gemini_browser.py` launch()로만 연다(OPEN_ITEMS C21). 기존 `gemini_gems_worker.py`(06:00)는 Gemini를 실제로 호출하지 않고 파일명만 기록한다(로그의 '✅ Gemini Advanced'는 가짜). `main.py` 미국 상세 온디맨드 수집이 종가 NaN 행을 INSERT OR REPLACE로 덮어쓰던 결함 수정(4행 복구).
2026-10-17(Claude 트릴리온 채널 원문 저장 + 에너지 투자 가이드) `telegram_channels`에 `Trillion_labs`(본문만, PDF·사진 끔) 등록해 매일 08:30 수집기가 원문을 `telegram_channel_posts`에 저장, 전체 이력 9,083건 백필. Stock Lab '테마 리서치 › 에너지 투자 가이드'(`views/EnergyOutlookView.jsx`, API `routes/energy_outlook.py`, 키워드 분류 `energy_outlook.py`·테스트) 신설 — 국내 수익률은 `load_adjusted_prices`(원주가면 LS ELECTRIC 4/13 5:1이 -77% 가짜 하락). 미국 에너지 29종목을 `us_stock_meta`(index_name='ETF')에 보충 등록·2년치 백필(`scripts/ops/register_energy_outlook_tickers_20261017.py`).
2026-10-12 23시(Claude 숫자 데이터, 사용자 위임 '사람이 결정해야 할 걸 굳이') 2021·2022 내부 확인 전 영역 100%(4분기 같은 기준 규칙 R→O→비움, 단위 오기 양방향, OpenDART 013 확인), 2023~26 고정 분모 손익·재무상태 99.6866%·현금흐름 99.7009%(해결률 99.971%·99.952%). 원문 추출 보강(`scripts/review/financial_rereview_20261002.extract`: 자산총계 빈 칸·0 → 자본과부채총계, 지배자본 = 자본총계 − 비지배, 매출 이름 '영업수익(매출액)'), 칸별 판정 적용 공용 도구 `scripts/review/apply_reviewed_cells_20261012.py`(행 삽입 `--insert`). 상세 PLAN §7 10-12 22:30~23:08, FINANCIAL §5 실패 30~32.
2026-10-18(독립 슬리브 통합 검증) `merged_simulator.py`가 일별 `equity_curve`를 반환하도록 보강됐고 `scripts/ops/run_isolated_sleeve_candidate.py`가 통합 MDD·2/3배 비용 스트레스를 산출한다. 고정 원장 결과는 통합 MDD -36.86%, 비용 3배 +482.29%이며 PIT·90일 전진 종이체결·실행 검증 전 자동주문 차단을 유지한다. 프런트 후보 카드와 `tests/test_isolated_sleeve_candidate.py`를 갱신했다.
2026-10-18(전진검증 수집 확장) `capture_strategy_center_forward_signals.py`·`audit_forward_validation.py`에 `v2`·`sector_focus` 및 `sc_*` paper 계정을 추가하고 감사 SQL의 동적 전략 자리표시자 결함을 수정했다. `verify_forward_validation.py`는 `sc_v2`·`sc_sector_focus`를 paper 계정으로 평가하며, 실제 계정이 선정되기 전에는 표본을 만들지 않고 자동주문도 열지 않는다.
2026-10-21(체리형부 정독 노트 적재 — 업종·회사별 집계 반영) 사람이 20개 batch(묶음 7,103개, 2022-05~2026-10)를 정독해 쓴 노트(`research_outputs/cherry_notes/reading/notes_01~20.jsonl`)가 완성돼 `cherry_reading.py`로 `cherry_reading_notes`(7,103건)·`cherry_reading_company`(멘션 7,744건, 국내 종목 604개·4,500건 매칭)에 적재했다 — 두 테이블·적재 스크립트·소비 API(`/api/cherry-notes/insights`·`/company/{code}/timeline`)·화면(InsightBrowser·Timeline)은 10-17에 이미 구현돼 있었고 이번에 처음 데이터가 채워짐. 일부 batch(notes_11)가 업종 키를 한글 자유표기로 써 집계가 쪼개지던 것을 `SECTOR_ALIAS`로 표준 키에 정규화(매크로→macro 등 7종), 사명 변경으로 안 잡히던 `NAME_ALIAS`(LIG넥스원→079550) 추가, 프론트 `CherryNotesView.jsx`에 범용 "반도체" 칩 추가 후 빌드+`safe_restart_backend.sh` 재시작. `cherry_reading.py` DELETE→전체삽입은 단일 트랜잭션(마지막 conn.commit() 1회)으로 중간 장애 시 기존 데이터 자동 롤백. 21:54 기준 `/api/cherry-notes/insights`·`/company/{code}/timeline` 재검증 HTTP 200·ready:true, DB 수치 위와 일치 확인. 미매칭 멘션 3,244건 중 677건 해외종목(설계상 제외)·647건 추출 노이즈 확인, 나머지 1,920건(국내 비상장 추정)은 개별 미검증.
2026-10-25(A6 ProfitLoss fallback) 사용자 승인 ref `user_approved_20261025_a6_rounding_batch11`로 반올림 설명 가능 11건을 drift-check·백업·canonical 동기화 후 적용(readback 11/11, 재실행 0건, data_fix_log 1501); 296640/2022는 보류.
2026-10-26(Claude Stock Lab Gemini Deep Research 세션 만료 오판 + topic_v2 품질 개편) **세션 만료는 오판**: 쿠키·로그인은 정상이었는데 Gemini 화면 개편으로 "새 채팅"이 아이콘(aria-label)만 남아 `gemini_browser.login_state_from_page`가 본문 글자로 판정하다 정상 로그인을 만료로 판정(10-23~26 login_required 3회, Gems 06:00 잡도 동일) → 계정 아바타 링크 `a[aria-label^="Google 계정"]`(`ACCOUNT_LINK_SEL`)를 1순위 신호로 사용. `scripts/ops/gems_topic_deep_research.py` topic_v2: ①원문 선정 파일명 기준(업종 접두어·핵심기업·키워드, 시황/전략/ETF/IPO 제외, 메타데이터 종목코드는 가점만(오염), 영문 종목명 단어경계, 증권사·선두기업 각 2건, 재배포본 중복 제거, 8건/45일) ②DB 팩트팩(시총·PER·PBR·최근분기 CFS 매출/영업익·YoY·1M/3M/12M·20일 외국인/기관 억원) ③주제별 핵심 조사질문 5개 + 웹 1차자료 검증 지시(v1의 "문서에 없으면 미확인"이 웹 조사를 막았음) ④가설 원장: 완료 후 새 일반 채팅에서 보고서→JSON(theses·kpis·catalysts·companies) `ledger_json`, 다음 회차가 각 가설을 강화/유지/약화/기각 판정 ⑤보고서 패널만 추출·사고과정 제거 ⑥주제 7개(반도체·전력·조선·2차전지·방산·정유화학·바이오, quality_growth 제외), auto=성공 이력이 가장 오래된 주제, 계정 1→2 폴백. 테이블 `gems_topic_research_runs`에 prompt_version·fact_pack·ledger_json·ledger_error 추가. `/api/gems/research`에 label·ledger 필드, `GemsDailyView` 가설 원장 표. launchd `gems-topic-deep-research` 인자 `--source-limit 8 --account 1,2`. 테스트 `tests/test_gems_topic_deep_research.py`·`test_gemini_auth_guard.py` 17개.
2026-10-26(Claude 스탁이지 로그인 필수 대응 + 로직 역추정 착수) **원인**: 2026-10-22 16:13부터 스탁이지 데이터 API가 로그인 필수(holdings는 비로그인 연결 끊김, rs/dashboard-data 401), 로그인은 소셜 OAuth만. **연결**: `stockeasy_browser.py` 신규(전용 프로필 `browser_profiles/stockeasy`, gemini_browser.LAUNCH_KW, 사용자 1회 `stockeasy_browser.py login`, 3전략 holdings를 1회 브라우저 실행으로 받아 `data_cache/stockeasy_portfolios.json` 240초 공유 캐시·프로필 잠금), `stockeasy_analyzer.fetch_strategy_api`는 로그인 세션 경로만 사용. **사용자 지시: 무료 사이트라 전략 데이터만, 부담 최소** → 비로그인 재요청·HTML 대체 요청(`peak_monitor`·`run_analysis`)·없는 로그인 URL POST(시작 시)·20:10 종목다중분류 StockEasy 소스(`--skip-stockeasy`) 제거. **정답 원장**: 매도 거래내역 1회 수집 `scripts/ops/stockeasy_pull_sell_history.py` → `stockeasy_trade_history`(모멘텀 352·Peak 365, reason·연동 섹터 ETF 포함, 원본 research_outputs/). **ETF 시세 공백**: price_history ETF 종가가 2026-06-05 이후 0/누락 → `scripts/ops/backfill_stockeasy_etf_prices.py`(연동 ETF 48개 KIS 일봉, 4,797행 갱신) — 상시 수집 원인은 미해결. **매도 규칙 재현**(`scripts/research/stockeasy_rule_replay.py --stop-mode low`): Peak=장중 저가 −8% 손절 OR 종가<20일선 → 매도일 정확 일치 95.6%; 모멘텀=장중 저가 −8% 손절 OR 연동 ETF 종가<ETF 20일선 → 86.3%(나머지 45건은 15:20 판정 vs 종가 차이, 사이트 매도일 ETF가 20일선 대비 +0.00~0.43%). **매수 필요조건**(`stockeasy_buy_features.py`): Peak=52주 종가 신고가(96%)·연동 ETF>20일선(351/352); 모멘텀=연동 ETF>20일선(302/302)·종목>20일선(345/348). Peak 매수 리플레이(`stockeasy_buy_replay.py`, 유니버스=연동 ETF 구성종목) 재현율 94.6%·정밀도 20.1% → 추가 선별조건 미규명. 기존 `stockeasy_logic_tracker.md`의 P/R 100%는 산식·스냅샷 오류로 무효.
2026-10-27(Claude Deep Research 실행 안정화) run 9: 웹 68곳 조사 후 Gemini "보고서 작성 중" 3시간+ 정체 → `WRITING_RX`·`STALL_SEC`(45분) 정체 감지, 출처 목록 패널을 보고서로 저장하지 않는 `is_report_text` 가드. run 10~13: 두 계정 모두 정형 거절("언어 모델일 뿐…") 반복 — 프롬프트 첫 문장을 산업 리서치 표현으로 완화(바이사이드/투자 판단 문구 제거), 계정 2가 Flash로 열리던 문제 `ensure_pro_mode`(메뉴 항목 "3.1 Pro"), 거절·계획 미생성 시 다음 계정으로 전환. 하룻밤 10여 회 시도 후 표현과 무관하게 거절 → 이용 제한 추정, 수동 중단(run 13). launchd 08:00 인자 정리(`--source-limit 6 --account 1,2 --timeout-min 90`, 실행되지 않던 중복 인자 제거). **스탁이지 추가**: 사이트 화면의 모멘텀 Easy는 portfolioId **5**(1호 신, 최대 20종목, 2026-10-19 시작, 1호 구=1번 "스탁이지50"과 같은 규칙·같은 거래 8/8); Peak·모멘텀 최대 20종목(Peak 보유 최대 정확히 20). Peak 매수: 직전 52주 **장중 고가** 돌파 기준으로 정밀도 20→46%; 종목→ETF 배정·자리 부족 시 선택 기준은 미규명(짝 비교 최고 64%).
2026-10-27(Claude Deep Research 보고서 수집 수정) run 14(반도체, 08:00 계정 2)는 'done'이었지만 저장 본문 4,941자 = 대화 화면(프롬프트 되풀이+연구 계획+완료 안내). 원인: `REPORT_JS`의 `[class*="immersive"]`·message-content 대체 경로가 패널이 비었을 때 대화 전체를 집음. 수정: 패널 태그(`deep-research-immersive-panel`/`immersive-panel`)만 읽고 비면 `immersive-entry-chip` 클릭 후 재시도(`read_report`), `PROMPT_ECHO_RX` 가드, 끝에 출처 목록이 붙은 실제 보고서는 통과(첫 '새 창에서 열기' 앞 본문 ≥1500자). `--recover RUN_ID`(끝난 대화에서 보고서만 재수집, 새 연구 없음)로 run 14 복구 = 29,141자. 원장 요청은 두 계정 정형 거절 → 정기 실행 끝에 `backfill_missing_ledger`(원장 없는 최근 완료 회차 1건, 일반 채팅). v1 run 3(조선)도 같은 대화 화면 저장으로 확인 — 필요 시 `--recover 3`. 테스트 23개 통과.
2026-10-27(Claude 스탁이지 세션S 검증 원장) `docs/STOCKEASY_RECONCILIATION_20261027.md`에 'Claude 검증 원장' 절 추가 — 다른 AI 재검토 기준 문서(재검토 절차·기록 표 포함). 신규 연구 스크립트(읽기 전용): `scripts/research/stockeasy_momentum_buy_replay.py`(매수 필요조건 날짜 리플레이·순위·연속 상회 일수), `scripts/research/stockeasy_momentum_rs_check.py`(RS12·RS1 시장 백분위). 요지: 매도 규칙 9/9 지지(조건부), 매수 필요조건 후보 = ETF>20일선 298/298·종가≥20일선×0.97 333/333·RS1≥72 335/336, RS12≥80·MA20≥MA60 필수 아님, 리플레이 정밀도 0.5%·재현율 88~97%, 순위 규칙 미발견. `stock_universe.stock_type` NULL 373개(스탁이지 거래 44종목) 입력 누락 결함.
2026-10-27(Claude 세션S 승인 작업) ①`stock_universe.stock_type` NULL 373행을 KRX `kind_stkcert_nm`로 채움(보통주 283·우선주 90; `scripts/review/fix_stock_type_from_krx_kind_20261027.py`, 백업 `stock_universe_backup_stock_type_20261027`, data_fix_log) + `collectors/krx_isu_base_info.py`가 NULL일 때 stock_type을 채우도록 수정(재발 방지). 영향: `stock_type='보통주'` 필터 사용처에 보통주 283개 추가, `COALESCE(stock_type,'보통주')` 사용처에서 우선주 90개 제외. ② `stockeasy_rules.py` 신규(스탁이지 매도 규칙 단일 구현: 장중 −8% 손절 우선, 모멘텀 ETF·피크 종목 20일선(당일 포함)) + `tests/test_stockeasy_rules.py`; `scripts/research/stockeasy_rule_replay.py` 기본 경로가 사용. ③ 연구 스크립트 `scripts/research/stockeasy_buy_feature_auc.py` 신규, `stockeasy_buy_replay.py`에 `--fresh`. 백엔드 안전 재시작(PID 27257).
2026-10-27(Claude 추세추종 자료 보관) 스탁이지 운영자 블로그(love392722) 추세추종 관련 글 461개 본문 저장 `research_outputs/trend_blog_love392722/`(`scripts/research/collect_trend_blog_love392722.py`, 증분·요청 간격 1~1.5초), 유튜브 '깡토의 추세추종' 자막 보관. 정리 문서 `docs/TREND_FOLLOWING_PLAYBOOK_KKANGTO.md`(원칙·발굴/진입·2% 룰/유닛·분산일/FTD·Easy 전략 vs 재량 매매 구분·적용 아이디어). 연구 스크립트 `scripts/research/stockeasy_market_regime.py`(분산일·FTD 상태기계). 개인 연구용 — 원문 재배포 금지.
2026-10-28(Claude 세션S) 스탁이지 복구 확인 후 portfolio 5·2 원장 1회 보존, 공식 가이드 원문 저장 `research_outputs/stockeasy_guides/`. 신규 연구 스크립트: `scripts/research/stockeasy_exit_shadow.py`(혼합 방식 — 사이트 매수 고정, `stockeasy_rules`로 매도 판정, 사이트 결과와 일별 대조, `research_outputs/stockeasy_reconciliation/exit_shadow/`), `scripts/research/stockeasy_wedge_pop_scan.py`, `scripts/research/naver_cafe_reader.py`(네이버 카페 — 사용자가 직접 로그인한 전용 프로필 `browser_profiles/naver`, 비밀번호 저장 안 함). 결과: 신 1호 매도 8/8, 피크 매도 정밀도 91.6%·재현율 98.0%.
2026-10-28(Claude 세션S 혼합 방식) `scripts/ops/stockeasy_1520_snapshot.py` 신규 — `snapshot`(15:19: 연동 ETF+사이트 보유 종목 KIS 현재가 → 신규 테이블 `stockeasy_price_1520`(trade_date, stock_code, kind, price, day_low, day_high, day_open, observed_at, raw_json) → `stockeasy_rules`로 오늘 매도 예측을 사이트 갱신(15:25) 전에 `research_outputs/stockeasy_reconciliation/predictions_1520/<날짜>.json`에 선기록, 덮어쓰기 금지) / `compare`(16:10: 원장 수집 후 예측 vs 사이트 매도 대조, history.jsonl). launchd 파일 `scripts/ops/launchd/`(`install.sh`로 사용자가 등록). `stockeasy_rules.py`에 수정주가(`load_price_factors`·`adjust_prices`, 원가격 끊김 확인 시만) 추가. `backfill_stockeasy_etf_prices.py`에 보존 원장 ETF 포함·`--missing-only`(483020 119일 채움). 실주문 연결 없음.
2026-10-28(Claude 세션S 사이트 재료 보존) `scripts/research/stockeasy_site_daily.py` 신규 — 사용자 승인으로 스탁이지 종합 RS·52주 신고가·시장신호 API를 16:20 하루 1회 원본 보존(`research_outputs/stockeasy_site_daily/<날짜>/`). launchd 파일 `scripts/ops/launchd/com.stock-dashboard.stockeasy-site-daily.plist`(install.sh에 포함). RS 열 정의: rs_list [코드, 이름, 대섹터코드, 대섹터, 중섹터번호, 중섹터, RS12, RS1, RS3, RS6, MTT, 시총(억), 시장, 종가, 등락률].
2026-10-28(Claude 세션S 스탁이지 정의 지표 구축) `stockeasy_metrics.py` 신규(사이트와 같은 정의: RS12 분기 2배 가중·RS 1/2/3/6M 21/42/63/126거래일 전 종목 백분위, 섹터·지수 RS 시총 가중, 시장신호 20/200일선 아래 비율·52주 신고/신저·Breadth·ADR, 종가 52주 신고가+저변동성 제외, IBD 분산일·FTD 상태) + `tests/test_stockeasy_metrics.py`. 사전계산 `scripts/ops/build_stockeasy_metrics.py` → `data_cache/se_metrics/<날짜>.json`(launchd 16:40 파일 준비, install.sh). API `routes/stockeasy_metrics_api.py` → `/api/se-metrics/summary·rs·sectors·market-monitor·new-high`(main.py 등록, 백엔드 재시작). 사이트 대조 `scripts/research/validate_stockeasy_metrics.py`(10/28: RS1·RS3 중앙값 −0.2~0점·3점 이내 79~88%, RS12·RS6 +2점 편향 미해결, 사이트 신고가 10종목 중 9종목 포함). 기존 `/api/stock-analysis-rs`(초과수익 방식)는 그대로.
2026-10-28(Claude 세션S 화면·돌파워치·ETF 신호) 종합 RS 화면(`frontend/src/views/StockAnalysisRsView.jsx`, 탭 키 `stock_rs`)에 4번째 탭 '스탁이지 정의' 추가 → 신규 `frontend/src/views/StockeasyMetricsPanel.jsx`(하위 탭: 종합 RS·섹터 RS·시장신호·돌파워치·52주 신고가·ETF 신호, 기본 시총 1,000억 이상). 기존 탭 선택 색(#f9fafb, 밝은 테마에서 안 보임) → #111827 수정. `stockeasy_metrics.py`에 `breakout_watch`(직전 252일 장중고가 기준, 돌파성공 ≤3.5%·터치 후 밀림·임박 ≤1.5%·근접 ≤6%·관찰 ≤15%, RS ≥70·거래대금 ≥70억 — 10/28 사이트 13종목 중 12종목 같은 상태) · `etf_signals`(20일선 유지/이탈 연속 일수·이격률 — 사이트 KODEX AI반도체TOP2플러스 '이탈 14일' 일치) 추가, API `/api/se-metrics/breakout-watch`·`/etf-signals`. 사이트 돌파워치·ETF 섹터는 서버 렌더링이라 `stockeasy_site_daily.py`가 화면 텍스트(`*_text.txt`)를 함께 보존. ETF 신호는 가격 있는 ETF만(10/28 41개) — ETF 일별 가격 수집 정정 필요.
2026-10-29(Claude 세션S 보유종목 규칙 매도) `scripts/portfolio_sell_signal_alert.py`(스케줄러 `_job_portfolio_sell_alerts` 평일 15:00 텔레그램 요약)에 점수와 무관한 "⛔ 규칙 매도" 3종 추가: 장중 저가 ≤ 매입가×0.92(−8% 손절) / 종가 < MA60(첫 이탈·n일째 표시) / 매입 후 최고가 +20% 이상 이후 당일 −7% 이상 하락(급등 후 장대음봉). 규칙 해당 종목은 limit과 무관하게 모두 포함·맨 위 정렬. 근거: `scripts/research/exit_rule_compare.py` 스탁이지 매수 716건 비교(피크 손절+60일선 평균 11.2%, 모멘텀 장대음봉 5.5%) — 결과 `research_outputs/exit_rule_compare_20261029.json`. db_compat import를 sys.path 설정 뒤로 이동(직접 실행 시 ModuleNotFoundError 수정). 테스트 `tests/test_portfolio_sell_rules.py`(3). 자동매도 없음(알림만).
2026-10-29(Claude 세션S 보유종목 매도 알림 단순화) `scripts/portfolio_sell_signal_alert.py` 점수제(손실·고점이탈·MA·외국인/기관 수급·프로그램·대차 합산, min_score 6) 폐지 → 가격 규칙만: 매도 ①장중 저가 ≤ 매입가×0.92 ②종가 < MA60×0.97 이고 MA20 < MA60(연속 일수 표시) / 경고 매입 후 최고가 +20% 이상 이후 당일 −7% 이상 하락. 근거: 716건 비교에서 점수제는 평균은 높지만(피크 18.1%) 중앙값 −10%·모멘텀 최악 −57.5%, 수급·대차·프로그램 항목은 빼도 성과 저하 없음; 채택 조합은 피크 12.6%·모멘텀 5.8%·최악 −33%. 해당 종목 전부 보고(limit 없음). `--min-score`·`--limit`은 스케줄러 호환용으로 남기되 무시. `portfolio_sell_signal_alerts.score` 열 = 매도 규칙 해당 개수, reasons_json = {sells, warns}. 이전 버전 사본: scratchpad. 테스트 `tests/test_portfolio_sell_rules.py`(4 — 텔레그램 HTML에 이스케이프 안 된 "<" 금지 포함, 첫 발송 400 can't parse entities 재발 방지).
| 2026-11-07 | 사용자 결정에 따라 구조적으로 검증 출처가 없는 칸을 `UNVERIFIABLE_DART_013`·`UNVERIFIABLE_FOREIGN_UNIT`·`UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED`로 분리 설계했다. 독립 KPI 고정분모에서 제외하고 별도 Open Item으로 보고하며, `financial_field_unverifiable` 생성·등록은 합의 후로 보류한다. | `research_outputs/unverifiable_category_design_20261107.json` |
| 2026-11-07 | 종목 분석 재무제표·현금흐름표에 읽기 전용 `GET /api/cell-status/{code}` 예외·검증 불가 배지를 연결했다. 구현 위치는 `routes/cell_status.py`와 `frontend/src/App.jsx`이며 API 실패 시 기존 표는 유지한다. 백엔드 재시작·DB 쓰기는 하지 않았다. | C-85, 커밋 `4dcc967`·`0a10968` |
| 2026-11-13 | 작업 J3 문서 갱신: 사람 결정 13건을 `docs/HUMAN_DECISIONS_20261113.md`로 정리하고, OPEN_ITEMS 최신 자동화 라운드·P4/F-40/Q1/Q2 상태와 11-10 CapEx 해결 주석을 반영했다. 최신 KPI는 승인 #125의 `307870` 2칸 정정 전 baseline dry-run 수치다. DB 쓰기·git 커밋은 하지 않았다. | `research_outputs/kpi_claude_check_20261113_postapply14_baseline_dryrun.json` |
| 2026-11-14 | 현금흐름 쓰기 경로를 A/B/C로 분류하고 정기 A 3개 경로에 `gate_cashflow_row`를 연결했다. 신규 경로 테스트와 기존 `test_financial_write_paths.py`는 통과했으며, FnGuide 일회성 applier는 보호표식·revert 이력 사유로 read-only stub화했다. DB 쓰기·`--apply`는 하지 않았다. | `docs/CASHFLOW_WRITE_PATHS_20261114.md` |
| 2026-11-14 | **세션 정리·보강(`0b9a6fc`)**: ①`c8ffc4e`가 `CASHFLOW_WRITE_PATHS_20261114.md`를 'A=0, 보강 필요'로 덮어쓴 오분류를 `54092e3` 기준으로 복원(`scheduler.py:1102·2408·4778`이 3개 경로를 정기 호출). ②`collect_dart_cashflow_batch --refill-cash`가 `safe_update` 없이 직접 UPDATE하던 문제 수정. ③`check_financial_integrity.fnguide_fill_cashflow`(호출처 없음, 게이트·보호 없음) 실행 시 거부로 비활성화. ④`scripts/ops/legacy_dart_recollect.update_cf_annual`(00:30 정기)에 `gate_cashflow_row` 적용. ⑤분석 탭 `extra-signals/chart` 한 종목 6회 중복 호출 제거(focus·visibility 1분 제한, 진입 직후 재조회 방지, AbortController). ⑥`DartContractView` 행 클릭 시 `changeStock/changeTab` 미정의(ReferenceError) 수정(props 전달). 프론트 `eslint no-undef` 0건. 테스트 5개 파일 81 passed. | `0b9a6fc`, `docs/CASHFLOW_WRITE_PATHS_20261114.md` |
| 2026-11-14 | **전체 테스트 점검 후속**: ①`collectors/fnguide_financial_collector.upsert_financial`의 `financial_data` INSERT가 86d2101(11-07) 이후 컬럼 14개/값 13개로 어긋나 FnGuide 신규 행 삽입이 항상 실패하던 버그 수정(`VALUES` 자리표시자 보정, 회귀 테스트). ②`tests/test_enhance_pit_rcept_dt_20261017.py` 12건: 40e72ea의 PIT 테이블명 변경에 맞춰 픽스처 갱신. ③미조치 기존 실패(원인 미조사): `test_apply_ofs_doc_candidates_20261010`(5)·`test_apply_ofs_extra_canonical_20261009`(6)·`test_register_explained_exceptions_20261009`(7)·`test_apply_explained_exceptions_generic`·`test_c1_factor_fix*`·`test_pit_reader`·`test_pit_financial_loader`·`test_generic_engine_adjusted`·`test_da_pipeline_session_c`(변경 전에도 동일 실패). 미추적 `test_fnguide_da_collector_mapping_20261103.py` 3건은 되돌린 D&A writer(86d2101)용이라 설계 결정 전까지 보류. 전체 `pytest tests`는 40건 실패에서 중단돼 나머지 구간 미검증. | 커밋 참조 |
| 2026-11-14 | **전 페이지 점검·개선**: ①US 종목 화면(`USStocksView`)의 사업요약이 조건부 IIFE 안에서 `useState`를 호출해, 사업요약 유무가 다른 종목으로 전환하면 훅 개수가 달라져 렌더가 깨질 수 있던 문제를 `BusinessSummaryText` 컴포넌트로 분리해 수정. ②`false &&`로 비활성화돼 있던 고용 화면 죽은 코드 122줄 삭제(`rules-of-hooks` 위반 11건→0). ③-1 `/api/market-indicators/volume-surge`가 전체 `price_history` GROUP BY로 statement timeout(500, 30초)이던 것을 최신일 −7일 하한을 먼저 적용해 0.4초로 단축(핸들러 직접 호출 검증, 서버 재시작 후 반영). ③-2 `/api/reports/ready`(7~43초)에 5분, `/api/surge-drop/candidates`(10~25초)에 조건별 2분 메모리 캐시 추가. 또한 `routes/surge_drop.py`의 `substr(date,1,10)` 비-sargable 조건을 `date >= ? AND date < ?`(+`_latest_date` 최신일 인덱스 조회)로 바꿔 첫 호출 27초→약 10초(`_latest_date` 7.6초→0.06초). 남은 시간은 90만 행 로드 비용(재시작 후 반영). ③-3 `/api/us/stocks/list` 기초 쿼리의 `us_price_history`(390만 행) GROUP BY 자기조인을 `LEFT JOIN LATERAL … ORDER BY date DESC LIMIT 1`(인덱스 `(ticker,date DESC)`)로 교체: 캐시 미스 시 4.6~30초(타임아웃 500)→0.11초, 3729건·최신일 일치 검증(재시작 후 반영). ③-4 `routes/market_indicators.py` `get_turnover_top`(전일 종가)·`get_turnover_breakout_signals`(20일 평균 거래량)의 전체 이력 윈도우/`DISTINCT ON` 쿼리를 `VALUES … CROSS JOIN LATERAL … LIMIT`로 교체: `/api/trend/turnover/recommendations` 3.7초→0.3초(20개 코드 prev_close·avg20 이전 쿼리와 불일치 0건). ③-5 `POST /api/ingest/investor-trends`(로그상 127회·평균 28초·최대 162초, DB 점유로 다른 API 지연의 원인 후보)의 날짜별 `.first()` N회 조회를 종목당 `IN` 1회 조회로 교체하고 루프 안 임포트를 제거. 이전 구현과 동일 동작임을 `tests/test_ingest_investor_trends_batch_20261114.py`(휴장일·가격행 없음·잘못된 날짜 스킵)로 신/구 양쪽 통과 확인(재시작 후 반영). ③-6 `signal_engine.get_market_regime_snapshot`(`/api/signals/market-regime`, 로그 평균 48초·콜드 41~48초)의 `_latest_trade_date_market`·flow(70일)·breadth·신고가/신저가·up_ratio_alt 쿼리가 `substr(ph.date,1,10)` 또는 전체 이력 GROUP BY로 price_history(1,024만 행)를 전체 스캔하던 것을 `ph.date >= ?`(최신일 기준 14/140/10/20일 하한, `_price_history_lower`)로 교체: 콜드 47.8초→1.2초, 신/구 `markets` 출력 완전 동일 확인(재시작 후 반영). ③-7 전 탭 52개를 브라우저로 순회 점검(콘솔 오류): 종목/탭 전환으로 취소된 요청이 `Detail load error`(AbortError)로 콘솔에 오류 기록되던 것을 억제(`App.jsx` fetchStockDetail catch). 그 밖의 탭은 콘솔 오류 0건. ③-8 `routes/kiwoom.py` 대량체결 KIS 확인(`/rankings/large-trades/confirmation`)의 종목별 최신 수급 조회를 전체 이력 `ROW_NUMBER` 윈도우+`substr(date)`에서 `VALUES … LATERAL … LIMIT 1`로 교체: 4.08초→0.03초, 응답 items 완전 동일(재시작 후 반영). 테스트를 운영 DB 없이 돌리려면 `POSTGRES_DATABASE_URL`(config.py 우선순위)을 존재하지 않는 주소로 덮어쓴다(`DATABASE_URL`만 바꾸면 운영 DB에 연결됨). ③-9 `routes/us_sector_rotation.py` 섹터 breadth·리더종목 쿼리의 전 종목 전체 이력 `ROW_NUMBER` 윈도우를 종목별 `LATERAL … LIMIT 260`으로 교체: `get_us_leadership` sp500 7.0→0.4초, nasdaq 21.3→2.8초, 신/구 출력·섹터별 picks 차이 0(재시작 후 반영). ③-10 로그 집계(최근 30만 줄)에서 반복 오류 상위 2건 수정: ①`kis_client._issue_token` 실패 후에도 호출마다 `tokenP`를 다시 POST(5,468회 `EGWN`/분당 1회 제한)하고 `timeout`도 없던 것을 60초 쿨다운+10초 타임아웃으로 변경(`tests/test_kis_token_retry_cooldown_20261114.py`). ②`api_rate_limiter`의 `DART 일일 쿼터 소진` ERROR(4,658회)를 API별 10분 1회로 제한. 전체 테스트를 운영 DB 차단(`POSTGRES_DATABASE_URL`)으로 실행: 2,206 passed, 실패 178·오류 66 중 DB 접속 외 원인은 5건(D&A 매핑 2·c1 산출물 2·da_pipeline 1, 모두 기존 알려진 항목). ③-11 `GET /api/trend/strategy-center/top-five`가 실행가능 전략 부족(3/5) 시 미처리 `RuntimeError`로 500+ASGI 트레이스백을 반복하던 것을 상태 조회 전용 `strict=False`로 바꿔 선택된 전략과 `ok`/`expected_count`/`shortfall`을 반환(화면 `StrategyCenterView`는 `strategies`만 사용해 3개라도 표시). 실행 경로(`execute_strategy_center_top_five_now`)는 기존 정책 유지(`tests/test_strategy_center_top_five_status_20261114.py`). ③-12 `kis_client.get_index_investor`의 pykrx 폴백이 존재하지 않는 `get_market_net_purchases_of_business_day`를 호출해 AttributeError 경고를 340회 반복하던 것을 `hasattr` 확인 후 1회 경고·None 반환으로 변경(동작 동일, 로그만 정리). 참고: `pykrx` 임포트는 라이브러리 자체가 KRX 로그인을 시도하므로 테스트에서 직접 임포트하지 않는다. ③-13 **078930 CFS/OFS 혼입 원인 확정**: 데이터 오류가 아니라 `stock_collection_config.preferred_report_type='OFS'`(지주사 196종목, '연결보다 별도재무제표가 실체 반영')가 `report_type=CFS` 요청을 덮어써 별도 값을 반환하는데 화면은 '연결재무제표 기준'으로 표기하던 라벨 불일치였다(DB엔 CFS 2025 매출 251,841억·OFS 3,693억이 각각 정상). **[2026-11-14 정정] 아래의 '지주사 별도 우선 정책'은 기존 정책이 아니라 7fc9185에서 새로 생긴 동작이었고 같은 날 사용자 결정으로 되돌렸다(CFS 요청은 연결값 반환). 078930 최초 관찰 원인은 미확정.** `processor.get_financial_summary(..., basis_out=)`가 실제 적용 기준을 기록→`GET /api/dashboard/financial-table/{code}` 응답 헤더 `X-Report-Type-Used`/`X-Report-Type-Requested`(본문 배열은 그대로)→프론트 `finBasisUsed` 상태로 라벨을 '별도(개별)재무제표 기준 (연결 요청 → 별도 기준으로 표시 중)'처럼 사실대로 표시. `tests/test_financial_table_basis_header_20261114.py` 4건. (되돌림 후 재시작 반영 예정.) ③-14 **재시작 적용·재측정(2026-11-14 사용자 승인, `launchctl kickstart -k gui/$UID/com.stock-dashboard.local`, 프론트 재빌드 포함)**: cafe-signals 500→200(0.08초), volume-surge 0.48초, market-regime 2.0초, turnover/recommendations 1.9초, US 목록 2.2초, top-five 200(0.75초), `X-Report-Type-Used: OFS` 헤더 확인·dist 번들에 반영. 콜드 호출은 reports/ready 21.8초·surge-drop/candidates 17.4초(이후 캐시 0.01초 이내). reports/ready 콜드 비용은 `screener.advanced_screening`이 전 종목 `_score_stock`을 도는 구조적 비용. ③-15 ESLint 정리: 렌더 중 컴포넌트 생성(`static-components` 6건)이던 `ExperimentRoadmapView`의 `P`와 `CherryNotesView.CompanyCard`의 `List`를 모듈 레벨로 이동(무상태, 출력 동일; 매 렌더 재마운트 제거), `App.jsx` 판단 시그널 정규식 `/[✅🟡🔴]/`(서로게이트 쌍 깨짐)을 `(?:✅|🟡|🔴)` 교체. `vite build` 통과(프론트는 다음 재시작/재빌드 때 반영). ③`routes/cafe_signals.py` `/macro-signal-backtests`가 PostgreSQL에서 `SUM(boolean)` 때문에 500이던 것을 `SUM(CASE WHEN …)`로 수정(서버 재시작 후 반영). ④기존 실패 테스트 원인 분류: 정본 쓰기 동결(`CANONICAL_WRITE` 기본 0)을 켜지 않아 실패하던 `test_apply_ofs_doc_candidates`·`test_apply_ofs_extra_canonical`은 autouse fixture로 해결, `register_explained_exceptions` 18건은 스크립트가 `--approval-ref`를 요구하도록 바뀐 뒤 테스트가 따라가지 못한 것이라 갱신, `test_pit_reader`·`test_pit_financial_loader`는 `%s`→`?` 플레이스홀더 단언 갱신. 전체 GET 294개 점검: 오류는 `/api/trend/strategy-center/top-five`(실행 가능 전략 3개뿐이라 의도된 fail-closed RuntimeError→500), `/api/agi/admin/documents`(401 정상)이고, 지연 5초 이상 19개·20초 초과 15개는 별도 성능 과제. 잔여 미해결 테스트: `test_c1_factor_fix*`(라이브 데이터 고정값 417·네트워크 의존), `test_generic_engine_adjusted`(066350 상장폐지 실데이터 의존), `test_apply_explained_exceptions_generic`(운영 DB 접속), `test_da_pipeline_session_c`. | 커밋 참조 |
| 2026-11-14 | **/api/signals/overheat-risk 성능(500→0.3초)**: 전체 이력(1,000만 행) `ROW_NUMBER` 윈도우+`NOT EXISTS/LEAD`로 30초 statement timeout(500)이던 쿼리를 `routes/signals.py::_overheat_rows`로 교체 — `stock_universe`(시총≥300·6자리)만 뽑아 종목별 최근 61 종가를 `VALUES … CROSS JOIN LATERAL … ORDER BY date DESC LIMIT 61`(인덱스 `(stock_code,date)`, 500종목 청크)로 읽고 파이썬에서 `a≥b×2`·점프필터(인접 60쌍 비율>2.0/<0.5)·ret60 내림차순·limit 적용. 운영 DB에서 신/구(`statement_timeout=0`) 동시 실행: 신 0.31초/구 2004초, 10건 순서·값 동일. Codex 정적 대조 APPROVE(동률 순서는 구 SQL도 비결정적). 재시작 후 반영. 미완: sector-ai-leaders(tenbagger `_local_leaders_for_keywords`)·high-profit-candidates·triple-winners-by-year(Codex 샌드박스는 DB 접속 불가 → 코드는 Codex, 운영 대조는 Claude 분담). |
| 2026-11-14 | **느린 API 2건 추가 개선**: ①`routes/tenbagger.py::_local_leaders_for_keywords`(`/api/tenbagger/sector-ai-leaders` 30초 timeout 500): price_history 전체 `latest`/`p20` CTE를 후보 150종목 선필터+종목별 `LATERAL`(최신 종가·`OFFSET 19`)로 교체 — 7개 키워드 ret_20d 독립검증 불일치 0, 신 0.0~2.6초(구 쿼리는 30분 초과). 조인 순서 변경으로 가격 없는 종목이 150 슬롯을 차지하지 않게 됨(현재 데이터엔 해당 0건). ②`screener.py::high_profit_compound_screening`(`/api/signals/high-profit-candidates`): `price_agg`의 전체 이력 `ROW_NUMBER`를 종목별 `LATERAL … LIMIT 252`+`FILTER` 집계로 교체: 18.66초→1.36초, 결과 10건 완전 동일. Codex 정적 대조 APPROVE. **triple-winners-by-year 개선안은 신/구 불일치(전체 구간)·무개선(20.1초 vs 14.1초)이라 되돌림(HEAD 유지)**. 재시작 후 반영. |
| 2026-11-14 | **느린 API 추가 개선(패키지 B)**: ①`routes/signals.py::get_trigger_ranking` 수급·가격·대차 조회를 `IN(...) 전체이력`에서 `VALUES … CROSS JOIN LATERAL … LIMIT 6/2/60`(500종목 청크)으로 교체: 쿼리 5.1초→0.02초, 20종목 수급(6행)·대차(60행) 이력 완전 동일. **값 변경 1건(버그 수정)**: 기존 가격 쿼리는 `ORDER BY stock_code, date DESC LIMIT 종목수×2`가 전체에 걸려 앞쪽 일부 종목만 현재가·전일가를 얻고 나머지는 비었음(20종목 중 9종목 None) → 신 쿼리는 종목당 최근 2행을 반환해 전 종목 가격이 채워짐. ②`routes/kiwoom.py::kiwoom_investor_status` 2쿼리→스칼라 서브쿼리 1쿼리: 9.3초→1.5초, 응답 동일. Codex APPROVE. **되돌림(HEAD 유지)**: `scripts/strategy_monthly_picks.py::_load_price_features` LATERAL 안은 `stock_universe` 기준이라 890종목이 빠져 결과가 달랐고(2,711행 vs 3,601행) 속도도 같아(5.9 vs 5.6초) 반려. 미처리: price-integrity(12.7초)·kiwoom/data-status(6.7초)·triple-winners-by-year(14~20초)는 의미 보존이 어려워 별도 설계 필요. 재시작 후 반영. |
| 2026-11-15 | **느린 API 라운드 C 결과(코드 변경 없음)**: Codex가 price-integrity(`routes/research_lab.py:123`)·triple-winners-by-year(`routes/tenbagger.py:493`)는 의미 보존 가능한 수정안을 내지 못했고(수정 없음), kiwoom `/data-status`는 `KiwoomCollector()._ensure_tables()` 제거안을 냈으나 실측상 `_ensure_tables`는 0.01초라 지연 원인이 아니고(콜드 9초는 큰 테이블 COUNT, 2회차 0.66초) 응답도 실시간 값이라 동일성 증명 불가 → 되돌림. 세 항목은 콜드 첫 호출 비용(캐시/요약 테이블 도입 같은 별도 설계 필요). 재시도 교훈: Codex에 문서 폴더(CLAUDE.md·docs·research_outputs) 읽기를 허용하면 출력이 넘쳐 결론 없이 종료되므로 소스 파일과 줄 범위를 지정한다. |
| 2026-11-15 | **전체 GET 282개 측정 후 개선(라운드 D/E)**: 측정 결과 5xx·타임아웃 5개(turnover-breakout-live 500, surge-drop 4개)·3초 이상 24개. ①`/api/market-indicators/turnover-breakout-live` 500(statement timeout)의 실제 원인은 뒤쪽 20일 평균 거래량 쿼리의 전체 이력 `ROW_NUMBER`였음 → `VALUES … CROSS JOIN LATERAL … LIMIT 20`(500종목 청크)로 교체(400종목 6.13초→0.02초, 결과 동일). 분봉·틱 `substr(ts,1,10)=?`는 `[day_start, day_end)` 범위로, 요청마다 실행하던 `_ensure_turnover_signal_tables`는 프로세스당 1회 가드(`_TURNOVER_TABLES_READY`)로 변경(INSERT 대상 `turnover_breakout_live_log` 보장은 유지). ②`routes/stock_analysis_rs.py::_compute_52w_high_dashboard`(`/api/stock-analysis-rs/high52-data`) 종목별 최근 260행을 `VALUES … LATERAL … LIMIT 260`으로: 37.4초→6.0초, 결과는 `updated_at` 타임스탬프 외 동일. ③콜드 첫 호출 3건(price-integrity·kiwoom/data-status·triple-winners-by-year)에 `endpoint_swr_cache.py`(stale-while-revalidate: 신선 시 즉시, TTL 초과 시 이전 값 즉시+백그라운드 1회 갱신, cold 동시요청은 키별 락으로 1회 계산, 반환은 deepcopy) 적용(TTL 1800/60/1800초), `main.py` 시작 워밍업 스레드가 화면 기본 인자로 미리 계산. 테스트 `tests/test_endpoint_swr_cache_20261115.py` 4건(`--noconftest`로 실행). Codex 검토: 1차 REJECT(cold 중복 계산·캐시 오염)→수정 후 APPROVE. 재시작 후 반영. 보류: `routes/surge_drop.py` 파생맵 1회 계산안은 신/구 대조 진행 중(미커밋). 미처리·보고: 재무·현금흐름 중복 키(`financial_data` 719·`cash_flow_data` 12,569·`dart_employee_count` 8,920·`tenbagger_results` 355)와 NPS 월별 107일 정체는 운영 DB 쓰기·정책 판단이 필요해 사람 결정 대기(`research_outputs/all_page_data_quality_20261115.md`). |
| 2026-11-15 | **turnover-breakout-live 500 최종 해결**: 20일 평균 쿼리 교체 후에도 500이어서 쿼리별로 재측정 → 실제 병목은 ①`rows` 쿼리(`ROW_NUMBER` CTE `mq`, 분봉 0건인 날 133초 — 빈 범위에서 플래너가 나쁜 조인 순서 선택)와 ②`tick_rows` 쿼리(구체화 CTE에 인덱스가 없어 종목당 상관 서브쿼리 3개가 23만 행을 반복 스캔, 25초). ①은 `su_latest`를 `DISTINCT ON (stock_code) ORDER BY updated_at DESC`로, `mq`를 종목별 `LEFT JOIN LATERAL … ORDER BY minute_ts DESC LIMIT 1`로 교체(11-15 123초→0.03초, 11-13 0.41→0.37초, 행 집합 동일). ②는 상관 서브쿼리를 `DISTINCT ON` 3개(`day_last`·`m_first`·`m_last`)로 교체(25초→1초, 동률 없는 종목 불일치 0). **값 변경(의도)**: 같은 `(stock_code,event_ts)`에 틱이 여러 개(11-13 46,806그룹·2,250종목)인 경우 기존 `LIMIT 1`은 임의 행(가격 0 틱을 고르기도 함)이었으나 이제 `last_price>0` 우선으로 결정적 선택(0원 시가 1,185→825). Codex APPROVE. 반려 기록: surge-drop `compare_strategies` 파생맵 1회 계산안은 결과 동일하나 753초 vs 786초로 무개선이라 되돌림(이 엔드포인트는 구조상 12분 이상, 별도 설계 필요). |
| 2026-11-15 | **triple-winners-by-year SWR 워밍업 실패 수정**: 재시작 직후 워밍업에서 `_triple_winners_by_year`가 30초 statement timeout에 걸려 캐시가 채워지지 않았음(`[캐시워밍] 엔드포인트 사전계산 실패`) → `routes/tenbagger.py::_ro_conn`에 `timeout` 매개변수(기본 30, 기존 호출 불변)를 추가하고 이 무거운 연간 집계 계산만 180초로 실행(읽기 전용, 응답 값 불변; 사용자 요청은 SWR 캐시를 쓰므로 대기하지 않음). Codex APPROVE. |
| 2026-11-15 | **tenbagger 느린 4개 엔드포인트 SWR 캐시(라운드 G1)**: `/turnaround-filter`(콜드 11.5초)·`/action-signals`(4.2초)는 TTL 300초(쿼리에 `DATE('now')`·현재 시각 사용), `/empirical-scoreboard`(4.0초)·`/bq-composite`(3.2초)는 TTL 1800초. 키에 모든 요청 파라미터 포함, 계산 본문은 `_get_*`로 분리(쿼리·응답 값 불변), `main.py` 워밍업 튜플에 명시 인자로 추가. 참고: `action-signals`는 엔진 내부 `_ACTION_SIGNALS_CACHE`와 이중 캐시(기능 충돌 없음, 만료만 이중화). Codex APPROVE. 운영 관찰: Codex 대기 스크립트는 `pgrep -f "codex exec"`로 확인한다(`codex-cli/bin/codex exec`는 실제 프로세스 경로 `CodexCLI.app/Contents/MacOS/codex exec`와 달라 완료로 오판). |
| 2026-11-15 | **라운드 H(Codex 4개 병렬)**: ①`/api/surge-drop/candidates`(15초)·`/strategy-candidates`(15.7초) 기존 120초 메모리 캐시(`_CANDIDATES_CACHE`)를 공용 SWR(TTL 600초, 키에 전 파라미터)로 교체하고 계산을 `_compute_candidates`/`_compute_strategy_candidates`로 분리(가상매매 `surge_drop_paper.py`는 `_run_strategy_candidates`를 직접 호출하므로 캐시 영향 없음). ②`/api/sector-taxonomy/overview`(3.3초)·`/api/us-virtual/candidates`(3.1초) SWR(TTL 1800초). ③`main.py` 워밍업에 sector-taxonomy overview, us-virtual candidates, surge-drop candidates(화면 인자 120/40/10/limit100)·strategy-candidates(limit=30) 추가. **반려(되돌림)**: `routes/us_sector_rotation.py::_pct_change/_vol_ratio` `OFFSET` 재작성은 결과 동일(computed_at 제외)이나 0.41초 vs 0.42초로 이득이 없어(HEAD가 이미 LATERAL 최적화) 되돌림. **미수정(구조상)**: `/api/buy-candidates`는 GET 중 테이블/인덱스 생성·`commit()`을 수행해 읽기 전용이 아님; surge-drop `/backtest`·`/compare`·`/operational`·`/walk-forward`는 반복 전체 이력 로드/백테스트가 병목(별도 설계 필요). Codex 분석표(수정 없음): `/dashboard/macro`·`/reports/ready`(main.py, 읽기전용·SWR 가능/기존 300초 캐시), energy-outlook·company-intelligence·market-radar·backtest(matrix·monthly-picks·combinations)는 다른 세션이 편집 중인 파일이라 보류. Codex APPROVE. |
| 2026-11-15 | **라운드 J(느린 GET 5건, 역할: Codex 실행·Claude 확정·Codex 최종 검토)**: ①`/api/buy-candidates`(콜드 4.5초→0.08초, 응답 31건 JSON 동일): 가격·시총·270일 이력 쿼리를 `VALUES … CROSS JOIN LATERAL … LIMIT`로, GET 안 `CREATE TABLE/INDEX`+`commit()`은 프로세스당 1회 가드(`_BUY_CANDIDATES_SCHEMA_READY`+락)로(**SWR 미적용**: 사용자가 방금 추가한 후보가 즉시 보여야 함). ②`/api/dashboard/macro`(4.7초) SWR 300초 — 계산이 요청 범위 DB 세션을 캡처하면 백그라운드 갱신이 닫힌 세션을 쓰게 되므로 `_compute_macro_dashboard`가 자체 `_SessionLocal()` 세션을 연다. ③`/api/backtest/matrix`(21초, 키 include_legacy, TTL 900)·`/monthly-picks`(21.5초, 키 signal_date/top_n/sizing, TTL 300)·`/combinations/list`(6.2초, TTL 900) SWR. ④`/api/market-radar/all`·`/sector-us-overnight-signals`: GET 안 DDL(`_ensure_radar_tables`)·`PRAGMA journal_mode=WAL`을 프로세스당 1회 이중 확인 잠금 가드로, SWR 300초. ⑤`main.py` 워밍업에 위 항목과 화면 호출 인자를 맞춘 호출 추가(Codex 검토에서 발견·수정: backtest matrix는 StrategyHub=true/BacktestView=생략(false) 두 키 모두 워밍, action-signals limit=50·bq-composite limit=100·us-virtual limit=20·strategy-candidates limit=30). **운영 규칙**: Codex 추론 강도 low(기계적)/medium(생성·분석·수정, 기본)/high(검증·최종 확정·코드 검토)로 `-c model_reasoning_effort` 지정. 커밋 주의: `routes/backtest.py`·`market_radar.py`에는 10월에 남은 무관한 미커밋 변경이 있어(어느 세션 것도 아님, 11-15 피어 확인) **이번 변경분만 패치(`git apply --cached`)로 커밋**했고 잔여 변경은 작업 트리에 그대로 둠. |
| 2026-11-15 | **라운드 M(정적 스캔 후속, Codex medium 실행·Claude 확정·Codex high 최종 검토)**: Codex 정적 스캔(`research_outputs/codex_static_scan_20261115.md`) 기반. ①GET 안 요청마다 DDL/PRAGMA 제거(프로세스당 1회 이중 확인 잠금 가드): `main.py::_ensure_us_tables`(`/api/us/stocks/list`·`/screener/presets`), `routes/sector_define.py`(`/posts`·`/post/{id}`), `routes/kiwoom.py`(`/conditions/status`). ②`routes/stock_analysis_rs.py` 헬퍼 `_fetch_recent_prices`·벤치마크 조회의 전체 이력 `ROW_NUMBER`→`VALUES … LATERAL … LIMIT`: 200종목 2.91초→0.21초, 신/구 결과 동일. ③`routes/portfolio.py` 이력 쿼리 동일 패턴: 10종목 0.246→0.007초, 결과 동일. ④프런트 ESLint 안전 정리(미사용 상태값·인자 제거): `DartExcelView`·`MarketRadarView`·`PeerCompareView` 3개(오류 116→114, 빌드 통과). **교훈(반려)**: Codex 정리가 `MarketIndicatorsView.jsx`의 사용 중인 `summary` 상태값을 `[, setSummary]`로 바꿔 렌더 시 `ReferenceError`를 만들 뻔함 — `vite build`와 ESLint는 통과하므로 정적 도구로는 잡히지 않았고 **high 강도 코드 검토가 발견**. 해당 파일은 HEAD로 되돌리고 프런트 번들 재빌드(10:44). 프런트 정리는 ESLint·build 통과만으로 확정하지 말고 제거 식별자의 JSX·훅 의존성·import 참조를 rg로 확인할 것. **오탐 기록**: `hs_trade_lab/app/main.py`의 `date('now')`/`strftime`은 별도 앱이 SQLite(`hs_trade_lab.db`)를 쓰므로 정상. **보류(사용자 판단)**: surge-drop `/compare`·`/walk-forward` 등 12분 백테스트는 `_backtest` 종목×날짜 Python 이중 루프+설정 간 캐시 미공유가 원인(Codex 설계안 `research_outputs/codex_surge_drop_design_20261115.md`, 단계별 15~35%↑ 추정, 구조 변경이라 결과 exact diff 검증 필요). |
| 2026-11-15 | **라운드 R(감사 오탐 정정·가드 보강·SWR 2건, Codex 실행·high 검토)**: ①`/api/kiwoom/investor/status`(콜드 1.7~4.9초) SWR 60초(예외 결과는 캐시 안 함), `/api/sector-rotation/us-leadlag`(3.9초) SWR 1800초 + 워밍업 `get_sector_us_leadlag(universe="sp500")`. ②`routes/market_indicators.py::_TURNOVER_TABLES_READY` 가드를 이중 확인 잠금(`_ensure_turnover_signal_tables_once`)으로 보강. ③`tests/test_ddl_once_guards_20261115.py`(DDL 1회 가드 9개: 성공 후 재호출 DDL 0회·예외 후 재시도·동시 첫 호출 DDL 총 1회) — high 검토 3회 반려 후 승인. ④**데이터 품질 감사 `duplicate_grain` 정정**: `scripts/audit_all_page_data_quality.py`의 중복 계산(`rows - COUNT(DISTINCT 연결키)`)이 키 구성 컬럼 NULL(연간 행 `quarter IS NULL`)이면 연결 결과가 NULL이라 COUNT에서 빠져 과대 집계됐음(financial_data 719·cash_flow_data 12,569 = quarter NULL 행 수와 일치) → 키를 PostgreSQL `ROW(...)`(NULL 구분, `COUNT(DISTINCT ROW(..))`는 NULL 필드 행도 셈)로 바꾸고 SQLite 경로는 길이 접두 인코딩, `consensus_targets`의 text/record 혼합 COALESCE 제거(34개 TableCheck 일관), 테스트 `tests/test_audit_null_safe_key_20261115.py`. **정정된 실제 중복(읽기 전용 실측, `scripts/ops/analyze_duplicate_grain_20261115.py`·`research_outputs/dup_grain_analysis_20261115.md`)**: financial_data 217그룹(전부 연간 CFS 2016~2020, 100% 값이 다른 두 버전·data_source 상이)·cash_flow_data 2,544그룹(99.9% 값 상이, CFS 2016~2025·OFS 2016~2021 연간)·dart_employee_count 1,614그룹/초과 8,929행(99.4% 완전 동일, 주로 2026 반기 11012)·tenbagger_results 355그룹(90.7% 동일). **어떤 데이터도 수정하지 않음**: 정본 선택/삭제는 DB 쓰기와 정책 판단이라 사용자 결정 대기. 참고(NPS): `nps_workplace_monthly`는 스케줄러(06:00 `collect_nps_monthly.py`)가 갱신하는 `nps_monthly`와 달리 `update_nps_daily.py`만 갱신하고 미등록이라 107일 정체(`research_outputs/nps_stale_root_cause_20261115.md`) — 새 수집 잡 등록은 사용자 결정 대기. |
| 2026-11-15 | **surge-drop 백테스트 설정 간 캐시 공유(U1, 결과 완전 동일)**: `routes/surge_drop.py`에서 `/compare`·`/walk-forward` 호출 범위 안에서만 stress·regime·sector/relative/flow·`_signal_at` 결과를 설정(13개 config) 간 공유(`_new_backtest_context()`가 요청마다 생성, 전역 캐시 없음, 캐시 키에 lookback·min_runup·min_crash·require_crash 포함, `reasons` 복사로 오염 방지). 단일 `/backtest`는 기존과 동일(context=None). **정확 비교(신/구 JSON `sort_keys` 문자열 일치, 최근 180일 구간, 운영 PG 읽기 전용)**: compare 246.9→192.9초·walk-forward 252.4→191.5초·backtest 168.3→168.7초 모두 `SAME=True`(개선 약 22%). **발견**: 180일 구간 단일 `/backtest`도 168초라 병목은 설정 루프가 아니라 단일 백테스트의 기본 비용(데이터 적재·신호 계산)임 — 프로파일링 후속. Codex high APPROVE. 재시작 후 반영. |
2026-11-14 | CapEx 고정분모 미해소 85칸 전수 검토 문서와 재실행 생성기를 추가하고 Open Item에 재검토 절차·금지사항을 기록했다. DB 쓰기·서비스 재시작·git 커밋은 하지 않았다. | `docs/CAPEX_REVIEW_20261114.md`, `scripts/review/sessionAuto_capex_review_doc_20261114.py`
| 2026-11-17 | 급등주 무거운 엔드포인트(backtest/compare/walk-forward/operational) endpoint_swr_cache(TTL 1800s, LRU 512, refcount, 락 정리) + main.py warm-up 추가, `_load_series` RR 스냅샷 180s→20s. 재시작 후 2번째 호출 <0.03s. 커밋: dbcb700·829df19. |
| `financial_data` 신규 컬럼 | - | gross_profit, cost_of_sales, pretax_income, tax_expense, interest_expense, discontinued_ops_income | 신규 재무제표 라인아이템 |
| `cash_flow_detail` | - | amount_raw, amount_cash_effect | 현금흐름 상세 라인아이템 |
| 잡 | 일정 | 설명 |
|---|---|---|
| 정기보고서즉시반영 | 20분, 07–24시 | 정기보고서 즉시 반영 |
| 분기실적catchup | 06:10, 마감 후 10일 13:10 | 분기 실적 catch-up |
### 알려진 이슈 추가 — 2026-11-23

- 2026-12-13 NEWSINT2: news ingest orchestration, idempotent startup schema, and legacy SQLite seed path completed with offline regression coverage; seed rows are loaded before the explicit apply path.

- data_collector가 10-01부터 중단(NameError os) → Q3 미적재 → `f8c2e11` 수정 → 수집기 import·분기 적재 회귀 점검.
- quarter catch-up의 PG boolean `is_annual` COALESCE/idle-transaction → `cc0bee6` 수정 → boolean 명시 변환·트랜잭션 종료 확인.
- DART 013 빈 페이지 → `c030f32` 수정 → OpenDART status 013(no data)을 EMPTY PAGE(total_count 0, list [])로 처리해 해당 기간 filings 부재가 run을 중단하지 않도록 함.
- 별도만 공시되는 항목의 OFS fallback 누락 → `4697d23` 수정 → CFS 실패 시 OFS fallback 규칙 유지.
- stale alert 38,014건·020 quota → `cf23a70` 수정 → stale 집계와 DART 020 quota를 분리 점검.
- ingest ReadTimeout → `7e601fe` 수정 → ingest timeout·재시도 설정을 유지.
- catch-up↔ingest API 자기교착(열린 트랜잭션 상태로 localhost ingest 호출, 요청마다 `write_gate_log` CREATE INDEX) → `3dd08c3` 수정(ingest 전 commit, DDL은 startup에서 수행·실패해도 계속, lock/idle timeout) → 열린 트랜잭션에서 ingest 호출·요청별 DDL 금지.
- write gate CFS 결손 NCI / 자본잠식 예외 → `ef9a75a` 수정 → CFS 결손 NCI와 자본잠식 예외를 별도 판정.
- FnGuide 스냅샷 대상 분기 Q2 고정 → `5a54d62` 수정 → 스냅샷 기준 분기를 입력·검증.
- 신규 컬럼을 `models.py` 매핑 전에 사용 → `ba7f144` 수정 → 마이그레이션을 먼저 적용하고 `apply_cell_fixes` 화이트리스트 갱신.
- 검토 규칙: 외부값이 after보다 before에 더 가까우면 수정 불가; `RAW_FILE_MISSING`을 `DART_013`으로 재라벨 금지; parity 작업은 actual_remaining 상태만 대상.
- `f25536a` 알려진 이슈: `apply_cell_fixes` external_closer_to_before guard; DART_013 requires raw 013 response evidence; catch-up skipped_locked exit 0.


| 2026-11-21~23 | 관련 커밋: `f8c2e11`, `c030f32`, `3a3d301`, `ef9a75a`, `cc0bee6`, `4697d23`, `5a54d62`, `06543c1`, `cf23a70`, `b572afe`, `4002653`, `7e601fe`, `10c432f`, `4bf3381`, `ba7f144`, `3dd08c3`, `f25536a`. 신규 DB 컬럼은 `financial_data.gross_profit/cost_of_sales/pretax_income/tax_expense/interest_expense/discontinued_ops_income`, 신규 테이블은 `cash_flow_detail(amount_raw, amount_cash_effect)`이다. 신규 스케줄러 잡은 `정기보고서즉시반영`(20분, 07–24시)과 `분기실적catchup`(06:10, 마감 후 10일 13:10)이다. |
