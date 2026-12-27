# ETF_check 프로젝트 — 종목별 ETF 편입금액 수집기

## 개요
이 프로젝트는 ETF 구성종목(PDF)을 기준으로 전체 한국 주식 종목의 ETF 편입금액을 일별로 산출합니다.

## 데이터 소스와 로그인 범위

- KRX Open API는 ETF 일별 매매정보 등 시장·거래 데이터에 사용합니다.
- 전체 구성종목과 평가금액은 KRX Data Marketplace의 ETF PDF 서비스
  (`MDCSTAT05001`)를 사용합니다. 이 서비스는 KRX 웹 세션이 필요한 별도 데이터 경로이므로,
  Open API 키만으로 대체할 수 있다고 가정하면 안 됩니다.
- KIS는 ETF 시세·일별 거래와 보조 구성정보에 사용합니다. KIS 구성정보만으로는 전체 PDF를
  대체하지 못할 수 있어, PDF 수집 실패 시 자동으로 정본으로 승격하지 않습니다.
- `etfcheck.co.kr` Playwright 로그인 수집기는 과거 비교·검증용 레거시 경로입니다.
  `scripts/run_etf_daily_pipeline.sh`에서는 `ENABLE_ETFCHECK_VALIDATION=0`이 기본값이므로
  운영 수집에 사용하지 않습니다. 검증이 명시적으로 켜진 경우에만 샘플 비교 단계가 실행됩니다.

운영 API의 `/api/etf-check/etf-list/{stock_code}`는 KRX/KIS 직접 스냅샷을 우선 사용합니다.
따라서 ETF 가격·일별 거래정보를 받기 위해 `etfcheck.co.kr` 로그인을 할 필요는 없고,
전체 PDF 편입정보를 받는 KRX 세션 로그인만 별도로 남습니다.

## 파일 구조
```
ETF_check/
├── README.md              # 이 파일
├── init_db.py             # DB 초기화
├── full_pdf_collector_v7.py # 운영 KRX PDF 수집기
├── direct_etf_pipeline.py # KIS 직접 시세·거래 수집기
├── collector.py           # 레거시 etfcheck.co.kr 검증 수집기
├── scheduler.py           # 새벽 12시 자동 실행
├── test_single.py         # 단일 종목 테스트용
├── etf_check.db           # ETF 파이프라인의 레거시 내부 캐시/감사 저장소
└── requirements.txt       # 필요 패키지
```

## DB 스키마
- `etf_inclusion_daily`: 종목별 일별 ETF 편입금액(추정) 저장

## 실행 방법
```bash
# 1. 테스트 (단일 종목)
python test_single.py --code 000660

# 2. 운영 PDF 수집 (KRX 세션 필요)
python full_pdf_collector_v7.py --date YYYYMMDD

# 3. 운영 일일 파이프라인
scripts/run_etf_daily_pipeline.sh YYYYMMDD

# 4. 레거시 외부 비교 검증(명시적으로 켠 경우에만)
ENABLE_ETFCHECK_VALIDATION=1 scripts/run_etf_daily_pipeline.sh YYYYMMDD
```

## 인증 정보
- KRX PDF 수집: `KRX_DATA_ID`, `KRX_DATA_PASS`
- 레거시 외부 비교 검증: `ETFCHECK_EMAIL`, `ETFCHECK_PASSWORD` 등 기존 검증용 환경변수
- 두 인증정보를 혼동하지 말 것. 운영 ETF 목록 API는 레거시 외부 비교 검증 로그인을 요구하지 않습니다.
