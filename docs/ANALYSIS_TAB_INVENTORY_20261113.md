# 국내종목 분석 탭 기준선·중복 조사 (2026-11-13)

## 호출 중복 실측 결과 (2026-11-14)

> 운영 백엔드 재시작·POST·DB 쓰기 없이 읽기 전용으로 시도했다. 이 세션에서는 `127.0.0.1:8000`과 `127.0.0.1:5173`이 모두 연결 거부됐고, 운영 URL `https://stock.leanguy.cloud`도 DNS 확인 실패했다. Chrome의 기존 Stock Hub 탭은 CDP 접근이 타임아웃됐다. 따라서 아래는 **브라우저 실측값이 아니라 측정 불가 기록**이다.

### 1. 요청 수 전·후

| 종목 | 전 기준 | 후 기준 | 같은 URL 2회 이상 | 비고 |
|---|---:|---:|---|---|
| 005930 | 미측정 | 미측정 | 미판정 | 로컬/운영 브라우저 연결 불가 |
| 000660 | 미측정 | 미측정 | 미판정 | 로컬/운영 브라우저 연결 불가 |
| 035420 | 미측정 | 미측정 | 미판정 | 로컬/운영 브라우저 연결 불가 |
| 247540 | 미측정 | 미측정 | 미판정 | 로컬/운영 브라우저 연결 불가 |
| 078930 | 미측정 | 미측정 | 미판정 | 로컬/운영 브라우저 연결 불가 |

- 사용자가 지정한 “전” 기준 `bd84a81`과 현재 요청의 “후” 기준 `05ea89b`는 확인했다. 현재 워크트리 HEAD는 이후 단계 2 커밋 `ff5eea5`이므로, 실측을 가장한 수치 비교는 기록하지 않는다.
- 코드 기준으로는 부모 첫 로드가 `chart`, CFS annual/quarter `financial-table`, `fundamentals`, `cashflow`를 1회씩 요청한다(현재 `App.jsx:13261-13270`).

### 2. 폴백 겹침 판정(코드 기준)

| 위치 | 조건 | 첫 로드와 겹침 여부 | 판정 |
|---|---|---|---|
| `13292-13312` | 최초 CFS annual 응답이 빈 배열일 때 15초 폴링 | 첫 요청이 실패/수집 중일 때만 실행 | 유지 |
| `13323-13334` | fundamentals의 PER/PBR가 둘 다 `null`일 때 5초 후 재조회 | 첫 응답이 불완전할 때만 실행 | 유지 |
| `13337-13380` | `summStats.collecting`일 때 25초 주기 재조회 | 수집 진행 상태일 때만 실행 | 유지 |
| `13382-13402` | 최초 chart 결과가 빈 배열일 때 10초 후 chart/financial-table 재시도 | 첫 로드가 빈 결과일 때만 실행 | 유지 |

이 폴백들은 정상 첫 로드와 무조건 중복되는 호출이 아니므로 삭제하지 않았다. 실측 중복이 확인되지 않아 이번 지시에서는 추가 코드 수정 0건이다.

### 3. 회귀·콘솔

- 종목 연속 전환, 탭 전환 복귀, CFS/OFS 전환, 해외 종목 공매도·대차 표시, `AbortError`/unhandled Promise는 브라우저가 열리지 않아 미실행·미확인이다.
- 정적 코드상 부모 상세 요청에는 AbortController가 있고(`App.jsx:13188-13190`), `fetchExec`에도 abort 시 interval/visibility listener 정리가 있다(`App.jsx:13250-13253`).

### 4. 실제 응답 비교

샘플 5종목의 실제 응답을 받지 못했으므로 8개 후보 영역(재무, 컨센서스, 추정실적, 수급, 밸류에이션, 시그널, 매출 구성, 데이터 신뢰도)은 모두 **판정 불가(8건)**로 남긴다. 값이 다르다고 추정해 임의 통합하거나 `CLAUDE.md`에 불일치를 기록하지 않았다.

## 기준선

- 대상: `frontend/src/App.jsx`의 `StockAnalysis` 분석 탭(기준선 `/tmp/App.before.jsx` 보관).
- 기존 백업: `frontend/src/App.jsx.bak2`, `frontend/src/App.jsx.bak3` 존재. 삭제하지 않음.
- 최초 기준선 당시 API 확인은 연결 거부였고, 2026-11-14 재시도도 로컬/운영 브라우저 연결 제한으로 실제 응답 비교는 **미확인**이다. 최신 상태는 문서 상단의 호출 실측 결과를 따른다.
- 프론트엔드 외 변경 파일은 이번 작업 범위에서 건드리지 않는다.

## 분석 탭 섹션 인벤토리

| 줄번호 | 제목 | 사용 상태변수 | 사용 API | 표시 항목 |
|---:|---|---|---|---|
| 14724 | 종목 분석 본문/수집 상태 | `selectedStock`, `collecting`, `loading` | `/api/commands/analyze/{code}` | 종목명, 수집 중 안내, 데이터 없음 안내 |
| 14774 | 핵심 지표 타일 | `viewSummStats`, `stockRs`, `marketInfo` | `fundamentals`, `market-info`, `stock-analysis-rs` | 주가, 시가총액, PER/PBR, 매출·영업이익·순이익, RS |
| 14930 | 수급·대차·공매도 | `shortData`, `execData` | `short-sell`, `namu/execution` | 대차잔고, 공매도, 체결강도 |
| 15274 | 데이터 신뢰도 | `dataQuality` | `stock-bundle` 내부 `data-quality` | 검증상태, 출처, 품질 경고 |
| 15310 | 기업 이벤트·리스크 요약 | `corporateActions`, `riskSignals`, `extraSignals` | `stock-bundle`, `extra-signals` | 기업 이벤트, 리스크, 추가 시그널 |
| 15743 | 주가·수급 차트 | `displayChartData`, `chartSignals`, `showInstBar`, `showFrnBar` | `chart`, `stock-bundle`, `extra-signals/chart` | OHLCV, 기관·외국인 누적, 차트 시그널 |
| 16089 | 사업보고서 지표·매출 구성 | `revenueMix`, `stockChData` | `stock-bundle` 내부 `revenue-mix`, `ch-data` | 국내·해외, 제품·부문, R&D, 비용, 차입금, 배당 |
| 16181 | DART 최근 공시 | `disclosures`, `disclosureLoading` | `stock-bundle` 내부 `disclosures`, 5분 폴링 `dashboard/disclosures` | 최근 공시, 제목, 날짜, 링크 |
| 16284 | KRX 공지사항 | `notices` | `stock-bundle` 내부 `notices` | 종목 기본정보 변동 공지 |
| 16314 | 대주주 현황 | `majorHolders` | `stock-bundle` 내부 `insider/major` | 현재 주요주주, 보유비율 |
| 16339 | 심층 인사이트 | `stockInsight` | `stock-bundle` 내부 `stock-insight` | 역사적 밸류, 분기 수급, 임원매매, CB/BW, 신용, 외국인지분 |
| 16633 | 재무제표 | `finTable`, `quarterTable`, `finPeriodTab`, `reportType` | `financial-table` annual/quarter | 매출, 영업이익, 순이익, 자산·부채·자본, 재무 차트 |
| 16706 | 키움 확장 수급 | `stockKiwoom` | `stock-bundle` 내부 `kiwoom/summary` | 수급, 신용, 프로그램 |
| 16855 | 종목 수급·대차 변화 | `stockKiwoom`, `shortData` | `stock-bundle` 내부 `kiwoom/summary`, `short-sell` | 누적 수급, 공매도·대차·신용 변화 |
| 16926 | KIS 종목추정실적 | `stockEstimate` | `stock-bundle` 내부 `estimated-performance` | 추정 매출·성장률·이익·지표 |
| 17036 | 컨센서스 | `consensus` | `consensus`, `stock-bundle` 내부 `consensus-forecast` | 목표주가, 투자의견, 예측치 |
| 17183 | 현금흐름표 | `cfAnnual`, `cfQuarter`, `cfPeriodTab`, `reportType` | `cashflow` annual/quarter | 영업·투자·재무CF, FCF, 현금, 감가상각 |
| 17269 | 수주·품질 보조 신호 | `stockQualitySignals` | `stock-bundle` 내부 `stock-quality-signals` | 선수금, 수주, 현금전환, 재고·매출·수주 |
| 17344 | 매입재료비·재고·수주잔고 | `stockExtra` | `stock-bundle` 내부 `stock-extra` | 연간·분기 재고, 매입재료비, 수주잔고 |
| 17501 | 본사 vs 연결 매출 | `parentVsConsolidated` | `stock-bundle` 내부 `parent-vs-consolidated` | CFS/OFS 매출·영업이익, 자회사 기여 |
| 17536 | 사업현황(CH시트) | `stockChData` | `stock-bundle` 내부 `ch-data` | 부문별 매출, 분기·연간 P&L, 직원수, 매출채권, 판관비 |
| 17778 | 체리형부식 기업분석 | `viewCompanyIntel` | `stock-bundle` 내부 `company-intelligence` | 사업 포지션, 강·약점, 제품, 비교 관점 |
| 18177 | 애널리스트 컨센서스 AI 추출 | `pdfExtracts`, `stockReports` | `/api/reports/stock`, `/api/reports/extracts` | 선행매출, 이익, 목표가, 추출 결과 |
| 18249 | 주요 수출 품목 | `stockHsRevenueContext`, `stockChData` | `quant-major-indicators/stock-context` | HS 코드, 수출 품목, 매출 비중, 근거 수준 |

## 중복 8개 영역 판정

| 영역 | 중복 위치 | 상태/API 비교 | 판정 | 근거·조치 |
|---|---|---|---|---|
| 1. 핵심 재무 요약 | 부모 `13250`, 내부 보강 `14395` | 동일 `fundamentals/{code}` | 동일 데이터 | 내부 보강 호출 제거 대상. 표시 fallback은 부모 상태로 유지 검토 |
| 2. 주가 차트 | 부모 `13248`, 내부 보강 `14396` | 동일 `chart/{code}?days=...`, 기간은 다를 수 있음 | 값/요청 범위 다를 수 있음 | `chartDays`가 365 미만이면 내부는 365, 부모는 최소 365라 기본 범위는 같음. 서버 미확인 |
| 3. 재무표 CFS | 부모 `13249-13250`, reportType effect `13410-13411`, collecting poll `13334-13336` | URL의 `report_type` 및 polling 경로가 다름 | 값이 다를 수 있음 | CFS/OFS 전환은 캐시 전환으로 통합 필요. 샘플 응답 미확인 |
| 4. 현금흐름 CFS | 부모 `13253-13254`, reportType effect `13412-13413`, background poll `13287-13288`, collecting poll `13338-13339` | 초기 CFS 명시, 전환은 reportType, 폴링은 reportType 생략 | 값이 다를 수 있음 | 생략 시 기본값 CFS라는 코드 근거. OFS 상태에서 잘못된 CFS 재조회 가능성 있어 통합 필요 |
| 5. 대차·공매도 | bundle 내부 `short-sell`, 부모 `13235` 별도 호출 | 같은 API지만 호출 주체가 다름 | 동일 데이터 | bundle 응답을 source of truth로 사용하고 부모 별도 호출 제거 대상 |
| 6. 차트 시그널 | bundle 내부 `extra-signals/chart`, 내부 10분 폴링 `14468` | API는 같지만 폴링 query cache-buster가 추가됨 | 동일 데이터(최신성만 다름) | 초기 bundle + 폴링 유지. 종목 전환 취소용 AbortController 보강 대상 |
| 7. 공시 | bundle 내부 `disclosures`, 5분 폴링 `14546` | 같은 표시 항목·같은 API | 동일 데이터 | 초기 bundle 사용, 폴링만 유지. 종목 변경 취소 필요 |
| 8. 컨센서스 | 부모 `13255` `/api/consensus`, bundle 내부 `consensus-forecast`, UI `17036` | API/응답 계약이 다름 | 값이 다를 수 있음 | 임의 통합 금지. 두 API의 실제 응답 비교는 서버 기동 후 별도 불일치 목록으로 보고 |

## 기준선 요청량·위험 메모

- 브라우저 네트워크 요청 수와 샘플 응답은 2026-11-14에도 측정하지 못했다(상단의 최신 측정 불가 기록 참조).
- `stock-bundle` 구현은 `fundamentals`, `chart`, `financial-table`, `cashflow`를 제공하지 않는다. 따라서 현재 4개 호출을 bundle로 치환할 코드 근거가 없다.
- `reportType` 변경 effect에는 `AbortController`가 있으나 초기 `fetchStockDetail`의 다수 fetch와 `StockAnalysis` 내부 보강·번들·공시 fetch는 별도 취소 제어가 없다.
- 다음 단계에서는 API 계약을 바꾸지 않고 프론트 상태 캐시와 AbortController만 정리한다.

## 단계 1 결과 (2026-11-13)

- `StockAnalysis` 내부의 `fundamentals`·`chart` 보강 Promise.all을 제거하고 부모 `fetchStockDetail` 상태를 fallback 상태에 동기화했다.
- 분석 탭의 별도 `short-sell` 호출을 제거하고 `stock-bundle.short_sell`을 사용한다. insight 탭 호출은 유지했다.
- 최초 `reportType=CFS`에서는 재조회하지 않고, 실제 CFS/OFS 변경 때만 `financial-table`·`cashflow`를 조회한다. 기존 AbortController cleanup은 유지했다.
- 부모 상세 로드에 AbortController를 추가해 종목 전환/탭 이탈 시 요청을 취소한다.
- 요청 수 측정: 브라우저 탭 연결 제한으로 네트워크 탭/read_network_requests의 전·후 실측은 **미확인**. 따라서 동일 URL 중복 0건을 운영 네트워크 기준으로 선언하지 않는다. 코드 기준으로 제거한 중복은 fundamentals/chart/short-sell 각 1개 호출 경로다.
- `cd frontend && npm run build`: 통과.

## 단계 2·3 결과 (2026-11-14)

- 사업현황의 중복 손익표 2개(분기 손익 추이·연간 손익 요약)를 제거했다. OPM은 원래 CH시트 표에서 계산되던 값이므로 임의로 재무제표에 옮기지 않았다.
- 부문별 매출, 직원수, 매출채권, 판관비는 재무제표와 표시 목적·데이터 계약이 달라 유지했다.
- `fetchExec`는 장중(`isKRMarketOpen()`)이고 `document.visibilityState === 'visible'`일 때만 최초/60초 폴링하며, 숨김 해제 시 1회 갱신한다.
- 컨센서스(한경/KIS/PDF 추출), 수급(키움 요약/수급·대차/심층 인사이트), 시그널·매출 구성은 API 응답 계약이 달라 실제 값 대조 없이 통합하지 않았다. 불일치 보고 대상이다.
- React 섹션 파일 분리와 SectionCard 공통화는 대형 단일 컴포넌트의 렌더 경계·상태 이동을 추가 검증한 뒤 별도 단계로 남겼다. 이번 커밋에서는 동작 위험이 낮은 중복 제거와 visibility 게이트만 반영했다.
- `cd frontend && npm run build`: 통과.
