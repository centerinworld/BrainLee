"""Build cumulative, multi-source Gemini Deep Research documents (topic_v2, 2026-10-26).

A run selects recent sector analyst PDFs for one investment topic, attaches a
verified internal fact pack (valuation·quarterly results·flows from our DB),
asks Gemini Deep Research to answer topic-specific research questions with web
sources, and re-tests the previous run's thesis ledger.  After the report is
done, a second plain chat turns the report into a JSON ledger (theses·KPIs·
catalysts·company stances) that the next run must verify — this is what makes
the research cumulative instead of a fresh summary every time.

[v1 품질 문제 → v2 대응]
  - 원문 선정: 메타데이터(stock_name·sector)가 오염돼 시황·전략·IPO 리포트가 섞임
    → 파일명 기준 점수(업종 접두어·핵심기업명·키워드), 시황/전략/ETF 제외, 증권사당 최대 2건
  - "문서에 없으면 미확인" 지시가 Deep Research의 웹 조사를 막아 PDF 요약이 됨
    → 주제별 핵심 조사 질문 + 1차 자료(IR·DART·산업통계) 웹 검증 지시, 숫자마다 출처·기준일
  - 내부 데이터 미사용 → DB 팩트팩(시총·PER·PBR·분기 CFS 실적·YoY·수익률·20일 수급)
  - 누적: 직전 문서 '마지막 1만자'(출처 목록)만 넘김 → 가설 원장(JSON) 검증 루프
  - 저장 본문에 프롬프트·연구계획·사고과정이 섞임 → 보고서 패널만 추출 후 정리
"""
from __future__ import annotations

import argparse
import asyncio
import fcntl
import json
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db_compat import connect_primary_db  # noqa: E402
from ledger_reader import read_financials  # noqa: E402

PROMPT_VERSION = "topic_v2"
MAX_TOPIC_ATTEMPTS_PER_RUN = 5  # hard cap; --max-topics may lower it, never raise it
import os as _os
MAX_SOURCE_BYTES = int(float(_os.environ.get("GEMS_MAX_SOURCE_MB", "2.0")) * 1024 * 1024)
MAX_TOPICS_PER_RUN = 3
STARTING_RX = re.compile(r"조사 시작 중")
START_STALL_SEC = 12 * 60
MAX_WEB_ATTEMPTS_PER_ACCOUNT = 2
MAX_TOPIC_ATTEMPTS_PER_DAY = 4
SCHEDULE_HOUR = 8

TOPICS = {
    "semiconductor": {
        "label": "반도체·HBM·파운드리",
        "prefixes": ["반도체"],
        "companies": ["삼성전자", "SK하이닉스", "한미반도체", "리노공업", "ISC", "이오테크닉스", "원익IPS", "피에스케이홀딩스", "HPSP", "주성엔지니어링", "에프에스티"],
        "keywords": ["HBM", "파운드리", "메모리", "DRAM", "NAND", "소부장", "EUV", "하이퍼스케일러"],
        "questions": [
            "DRAM·NAND 고정거래가/현물가의 최근 3개월 추이와 다음 분기 가격 협상 방향(TrendForce 등 출처)",
            "HBM 세대별(HBM3E/HBM4) 고객·점유율·수율·공급계약 현황과 삼성전자·SK하이닉스·마이크론 격차",
            "주요 하이퍼스케일러(MS·구글·아마존·메타)·엔비디아 최신 실적발표의 CapEx 가이던스 변화",
            "중국 CXMT·YMTC 증설과 수출규제가 범용 메모리 공급에 주는 영향",
            "국내 장비·소부장 기업의 수주·고객사 투자 일정(공시·IR 기준)",
        ],
    },
    "ai_power": {
        "label": "AI 데이터센터·전력기기·원전",
        "prefixes": ["전력", "전력기기", "원전", "유틸리티", "전선"],
        "companies": ["HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "두산에너빌리티", "산일전기", "일진전기", "대한전선", "한전기술", "한국전력"],
        "keywords": ["데이터센터", "전력망", "변압기", "원전", "SMR", "원자로", "AI 전력", "송배전", "가스터빈"],
        "exclude": ["스페이스X", "해외주식"],
        "questions": [
            "미국 변압기·차단기·케이블 리드타임과 가격 추이, 유틸리티·데이터센터 발주 동향",
            "미국 전력 수요 전망(EIA·FERC·주요 유틸리티 IRP)과 데이터센터 전력 계약(PPA) 최신 사례",
            "국내 전력기기 3사 수주잔고·북미 비중·증설 일정과 마진 추이",
            "원전·SMR: 체코·미국 등 수주 파이프라인, 두산에너빌리티 기자재 수주 일정",
            "가스터빈·ESS 등 대체 전원 수요가 국내 기업에 주는 영향",
        ],
    },
    "ship_lng": {
        "label": "조선·LNG·해양 기자재",
        "prefixes": ["조선"],
        "companies": ["HD한국조선해양", "HD현대중공업", "한화오션", "삼성중공업", "한화엔진", "HD현대마린엔진", "HD현대마린솔루션", "한국카본", "동성화인텍", "성광벤드", "태광", "세진중공업", "SK오션플랜트"],
        "keywords": ["LNG", "선박", "해양", "기자재", "신조선가", "수주", "MASGA", "함정", "컨선"],
        "exclude": ["해외주식"],
        "questions": [
            "클락슨 신조선가지수·선종별 신조선가·중고선가의 최근 추이와 발주량(한국/중국 점유율)",
            "선종별 발주 파이프라인(LNG선·컨테이너선·탱커)과 카타르·미국(알래스카 포함) LNG 프로젝트 FID 진행 상황",
            "미국 MASGA·함정 MRO·현지 조선소 투자 진행 상황과 실제 계약 규모",
            "중국 조선소 증설·선표 마감률과 한국 조선소 슬롯 가격 결정력",
            "후판 가격·환율·인건비 등 원가 변수와 조선사별 분기 마진 추이",
        ],
    },
    "battery": {
        "label": "2차전지·양극재·전기차·ESS",
        "prefixes": ["2차전지", "배터리"],
        "companies": ["LG에너지솔루션", "삼성SDI", "SK이노베이션", "에코프로비엠", "에코프로", "포스코퓨처엠", "엘앤에프"],
        "keywords": ["2차전지", "양극재", "전기차", "배터리", "리튬", "전고체", "ESS", "LFP"],
        "exclude": ["제너럴 일렉트릭", "해외주식"],
        "questions": [
            "미국·유럽·중국 전기차 판매 추이와 정책(IRA·관세·보조금) 변화",
            "미국 ESS 수요와 한국 셀 업체의 LFP 라인 전환·수주 현황",
            "리튬·니켈 가격과 양극재 판가·재고평가 영향",
            "CATL·BYD 등 중국 경쟁사의 점유율·가격 전략과 한국 업체 대응",
            "AMPC(첨단제조세액공제) 의존도를 제외한 셀·소재사의 실질 이익",
        ],
    },
    "defense": {
        "label": "방산·우주항공",
        "prefixes": ["방산", "우주", "항공우주", "기계_방산"],
        "companies": ["한화에어로스페이스", "현대로템", "한국항공우주", "LIG디펜스앤에어로스페이스", "한화시스템", "풍산"],
        "keywords": ["방산", "K9", "K2", "천무", "미사일", "NATO", "국방비", "우주", "수출 계약"],
        "exclude": ["해외주식"],
        "questions": [
            "폴란드·중동·루마니아 등 수출 계약의 이행 단계(1차/2차 실행계약)와 신규 협상 파이프라인",
            "NATO·유럽 국방비 증액 집행 속도와 유럽 현지생산 요구가 한국 업체에 주는 영향",
            "업체별 수주잔고·수출 비중·분기 마진 추이",
            "탄약·미사일·우주 발사체 등 신규 사업의 매출 인식 시점",
            "환율·원자재·지정학 이벤트(우크라이나 휴전 등) 시나리오별 수요 변화",
        ],
    },
    "refining_chem": {
        "label": "정유·석유화학·에너지",
        "prefixes": ["정유", "화학", "석유화학", "에너지_화학", "에너지"],
        "companies": ["S-Oil", "SK이노베이션", "LG화학", "롯데케미칼", "금호석유화학", "한화솔루션"],
        "keywords": ["정제마진", "스프레드", "에틸렌", "NCC", "구조조정", "유가", "OPEC"],
        "exclude": ["해외주식"],
        "questions": [
            "싱가포르 복합 정제마진·제품 크랙의 최근 추이와 원인",
            "에틸렌·PE·PP 스프레드와 중국 신증설, 국내 NCC 구조조정(감축 규모·일정) 진행 상황",
            "OPEC+ 증산 정책·유가 전망(EIA·IEA)과 재고평가 영향",
            "업체별 분기 실적 추이와 구조조정·자산매각 이벤트",
            "에너지 안보 관점의 정유 설비 가치 재평가 논거와 반론",
        ],
    },
    "bio": {
        "label": "바이오·제약·CDMO",
        "prefixes": ["바이오", "제약", "헬스케어"],
        "companies": ["삼성바이오로직스", "셀트리온", "알테오젠", "유한양행", "한미약품", "SK바이오팜"],
        "keywords": ["임상", "FDA", "기술이전", "바이오시밀러", "CDMO", "ADC", "비만", "라이선스"],
        "exclude": ["해외주식"],
        "questions": [
            "주요 기업의 임상 단계·데이터 발표 일정·FDA 결정일(PDUFA)",
            "기술이전 계약의 마일스톤·로열티 구조와 최근 체결 사례",
            "CDMO 수주·가동률·증설과 미국 생물보안법 등 정책 영향",
            "바이오시밀러 미국·유럽 점유율과 가격 경쟁",
            "블록버스터 신약(비만·ADC 등) 경쟁 구도에서 국내 기업의 위치",
        ],
    },
}

# The first seven topics above are historical production topics and stay
# byte-for-byte compatible.  These fifteen additions mirror Brian_RAG's
# canonical report_meta.py sectors so the two research surfaces converge.
_MISSING_SECTOR_TOPICS = {
    "automobiles": ("자동차·전기차·모빌리티", ["자동차", "전기차", "EV", "자율주행", "자동차부품"], ["현대차", "기아", "현대모비스", "HL만도", "한온시스템"]),
    "cosmetics_beauty": ("화장품·뷰티", ["화장품", "뷰티", "K뷰티", "ODM", "OEM", "색조", "스킨케어"], ["아모레퍼시픽", "LG생활건강", "코스맥스", "한국콜마", "실리콘투"]),
    "construction": ("건설·건자재", ["건설", "건자재", "주택", "분양", "PF", "SOC", "Construction"], ["현대건설", "삼성물산", "GS건설", "DL이앤씨", "HDC현대산업개발"]),
    "utilities": ("유틸리티", ["유틸리티", "전력", "전력망", "가스", "수도", "요금", "원전", "Utilities"], ["한국전력", "한국가스공사", "한전기술", "두산에너빌리티"]),
    "finance": ("금융·은행·보험·증권", ["은행", "보험", "증권", "금융", "핀테크", "금리", "NIM", "대손비용", "Banks", "Insurance"], ["KB금융", "신한지주", "하나금융지주", "삼성생명", "메리츠금융지주"]),
    "steel_metals": ("철강·금속", ["철강", "금속", "비철", "알루미늄", "구리", "후판", "철광석", "Steel", "Metals"], ["POSCO홀딩스", "현대제철", "고려아연", "풍산", "세아베스틸지주"]),
    "retail_consumer": ("유통·소비재", ["유통", "소비재", "리테일", "음식료", "식품", "의류", "내수", "Retail", "Consumer"], ["삼성물산", "이마트", "롯데쇼핑", "CJ제일제당", "농심", "F&F"]),
    "energy": ("에너지·신재생", ["에너지", "석유", "태양광", "신재생", "원전", "수소", "풍력", "Energy", "Renewable"], ["한화솔루션", "OCI홀딩스", "두산에너빌리티", "씨에스윈드", "HD현대에너지솔루션"]),
    "software_ai": ("IT·소프트웨어·AI", ["소프트웨어", "AI", "인공지능", "인터넷", "게임", "클라우드", "데이터센터", "Software", "Internet"], ["NAVER", "카카오", "삼성SDS", "더존비즈온", "엔씨소프트", "크래프톤"]),
    "telecom_media_ent": ("통신·미디어·엔터", ["통신", "미디어", "엔터", "엔터테인먼트", "콘텐츠", "광고", "Telecom", "Media"], ["SK텔레콤", "KT", "LG유플러스", "하이브", "JYP Ent.", "에스엠"]),
    "electronics_display": ("전자부품·디스플레이", ["전자부품", "디스플레이", "전기전자", "패키지기판", "핸드셋", "OLED", "Electronic", "Display"], ["삼성전기", "LG디스플레이", "LG이노텍", "덕산네오룩스", "심텍"]),
    "transportation": ("운송·항공·해운", ["운송", "항공", "해운", "물류", "항공운임", "컨테이너", "Transportation", "Airlines", "Shipping"], ["대한항공", "HMM", "팬오션", "현대글로비스", "CJ대한통운"]),
    "real_estate_reits": ("부동산·리츠", ["부동산", "리츠", "임대", "오피스", "물류센터", "cap rate", "Realestate", "REITs"], ["SK리츠", "ESR켄달스퀘어리츠", "롯데리츠", "신한알파리츠"]),
    "digital_assets": ("디지털자산", ["디지털자산", "가상자산", "암호화폐", "비트코인", "이더리움", "스테이블코인", "Digital Assets"], ["두나무", "우리기술투자", "한화투자증권"]),
    "leisure_tourism": ("레저·관광", ["레저", "관광", "호텔", "카지노", "여행", "면세점", "Leisure", "Tourism", "Hotel"], ["호텔신라", "파라다이스", "강원랜드", "하나투어", "모두투어"]),
}
for _key, (_label, _keywords, _companies) in _MISSING_SECTOR_TOPICS.items():
    TOPICS[_key] = {
        "label": _label, "prefixes": [_label.split("·", 1)[0]], "companies": _companies,
        "keywords": _keywords,
        "questions": [
            f"{_label}의 최근 수요·가격·점유율 변화와 다음 분기 전망(공식 통계·기업 IR 출처)",
            f"주요 기업({', '.join(_companies[:3])})의 최근 실적·수주·증설·가이던스 변화",
            "정책·관세·금리·환율·원재료가 공급망과 국내 기업에 미치는 영향",
            "국내외 경쟁사와 대체 기술·제품의 가격 및 점유율 변화",
            "상승·하락 촉매와 확인해야 할 리스크를 1차 자료로 교차검증",
        ],
    }

# 시장 전체 시황·전략·자산배분 리포트는 섹터 연구의 근거로 약하다(v1에서 6개 중 2개가 이런 리포트였다).
GENERIC_RX = re.compile(r"주식시장|시황|Strategy|전략_시황|Macro|매크로|ETF|해외주식|채권|Earnings_Revision|Conviction|장마감|Playbook|디지털자산|자산배분|IPO|신규_상장|스몰캡", re.I)
BROKERS = ["다올", "유진", "키움", "유안타", "하나", "메리츠", "SK증권", "신한", "미래에셋", "삼성증권", "KB", "NH", "한국투자", "대신",
           "상상인", "LS증권", "교보", "IBK", "현대차증권", "DB", "한화투자", "iM", "BNK", "하이투자", "이베스트", "신영", "흥국", "부국", "한양", "케이프"]

LOCK = ROOT / "run" / "gems_topic_deep_research.lock"
MIN_REPORT_CHARS = 1500


def memory_guard(run=None) -> tuple[bool, dict]:
    """Fail closed unless real memory pressure is low enough for Chrome.

    2026-12-03 (user decision): the gate used to compare *swap used* with 3 GB.
    Swap pages left behind by earlier peaks are never swapped back in by macOS,
    so after any heavy job the gate stayed shut for days (12-01..03: 18 deferred
    runs) while 80%+ of RAM was free.  The gate now looks at current pressure:
      * system-wide free percentage (memory_pressure) >= 30 when available,
      * free + inactive (reclaimable) memory >= 3 GB,
      * swap not nearly exhausted (used <= 90% of the swap file), which still
        blocks a machine that is actually thrashing.
    """
    runner = run or subprocess.run
    try:
        swap = runner(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True, check=True).stdout
        vm = runner(["vm_stat"], capture_output=True, text=True, check=True).stdout
        used_m = re.search(r"used\s*=\s*([0-9.]+)M", swap)
        total_m = re.search(r"total\s*=\s*([0-9.]+)M", swap)
        page_m = re.search(r"page size of (\d+) bytes", vm)
        free_m = re.search(r"Pages free:\s+(\d+)", vm)
        inactive_m = re.search(r"Pages inactive:\s+(\d+)", vm)
        if not all((used_m, page_m, free_m, inactive_m)):
            return False, {"reason": "resource_parse_failed"}
        used_mb = float(used_m.group(1))
        total_mb = float(total_m.group(1)) if total_m else 0.0
        reclaimable = (int(free_m.group(1)) + int(inactive_m.group(1))) * int(page_m.group(1)) / (1024 ** 2)
        free_pct = None
        try:
            mp = runner(["memory_pressure"], capture_output=True, text=True, check=True).stdout
            pct_m = re.search(r"free percentage:\s*(\d+)%", mp)
            if pct_m:
                free_pct = int(pct_m.group(1))
        except Exception:
            free_pct = None
        swap_exhausted = total_mb > 0 and used_mb > total_mb * 0.9
        pressure_ok = free_pct is None or free_pct >= 30
        ok = (not swap_exhausted) and pressure_ok and reclaimable >= 3072
        detail = {
            "swap_used_mb": round(used_mb, 1),
            "swap_total_mb": round(total_mb, 1),
            "free_inactive_mb": round(reclaimable, 1),
            "free_pct": free_pct,
        }
        return ok, detail
    except Exception as exc:
        return False, {"reason": f"resource_check_failed:{type(exc).__name__}"}


def in_schedule_window(now=None) -> bool:
    now = now or datetime.now()
    return now.hour == SCHEDULE_HOUR


def account_order(accounts: list[str], day: date | None = None) -> list[str]:
    """Alternate the first account by day while preserving requested account set."""
    vals = list(dict.fromkeys(accounts))
    if len(vals) > 1 and (day or date.today()).toordinal() % 2:
        return vals[1:] + vals[:1]
    return vals


def topic_attempts_today(conn, topic_key: str, day: date | None = None) -> int:
    stamp = (day or date.today()).isoformat()
    row = conn.execute(
        "SELECT COUNT(*) FROM gems_topic_research_runs WHERE topic_key=? AND started_at LIKE ?",
        (topic_key, f"{stamp}%"),
    ).fetchone()
    return int(row[0] or 0) if row else 0


def validate_research_contract(topic_key: str, sources: list[dict], previous_run_id=None,
                               previous_exists=True, report_text=None) -> str | None:
    """Return a stable fail-closed reason, or None when the record is usable."""
    if topic_key not in TOPICS:
        return "unknown_topic"
    if not sources:
        return "no_sources"
    source_ids = []
    for source in sources:
        if not isinstance(source, dict) or not source.get("id") or not source.get("path") or not source.get("file_name"):
            return "malformed_source_metadata"
        source_ids.append(source["id"])
    if len(source_ids) != len(set(source_ids)):
        return "duplicate_source_ids"
    if previous_run_id is not None and not previous_exists:
        return "stale_previous_run"
    if report_text is not None and len(report_text.strip()) < MIN_REPORT_CHARS:
        return "report_too_short"
    return None


class RunLock:
    """Prevent overlapping browser sessions from consuming the same Gemini account."""

    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+")
        try:
            fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            self.handle.close()
            self.handle = None
            raise RuntimeError("another Gemini topic research run is active") from exc
        self.handle.write(f"pid={__import__('os').getpid()} started={datetime.now().isoformat()}\n")
        self.handle.flush()
        return self

    def __exit__(self, *_):
        if self.handle is not None:
            fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            self.handle.close()


def ensure_tables(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS gems_research_topics (
        topic_key TEXT PRIMARY KEY, label TEXT NOT NULL, cadence_days INTEGER DEFAULT 7,
        enabled BOOLEAN DEFAULT TRUE, last_run_at TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS gems_topic_research_runs (
        id BIGSERIAL PRIMARY KEY, topic_key TEXT NOT NULL, status TEXT NOT NULL,
        account TEXT, source_count INTEGER DEFAULT 0, source_files TEXT, prompt TEXT,
        report_text TEXT, chat_url TEXT, error TEXT, previous_run_id BIGINT,
        started_at TEXT, finished_at TEXT)""")
    conn.commit()
    for col in ("prompt_version TEXT", "fact_pack TEXT", "ledger_json TEXT", "ledger_error TEXT"):
        try:
            conn.execute(f"ALTER TABLE gems_topic_research_runs ADD COLUMN IF NOT EXISTS {col}")
            conn.commit()
        except Exception:
            conn.rollback()
    for key, cfg in TOPICS.items():
        conn.execute("""INSERT INTO gems_research_topics(topic_key,label)
                       VALUES(?,?) ON CONFLICT(topic_key) DO UPDATE SET label=EXCLUDED.label""",
                    (key, cfg["label"]))
    conn.commit()


# ── 1. 원문 선정 ────────────────────────────────────────────────────────────
def broker_of(file_name: str) -> str:
    for b in BROKERS:
        if b in file_name:
            return b
    return ""


def has_company(name: str, company: str) -> bool:
    """영문 종목명은 단어 경계로 찾는다(예: 'MISC_LNG선'이 'ISC'로 잡히던 문제)."""
    if company.isascii():
        return re.search(rf"(?<![A-Za-z]){re.escape(company)}(?![A-Za-z])", name) is not None
    return company in name


def score_source(topic_key: str, file_name: str, stock_code: str = "", codes: set[str] | None = None) -> int:
    """파일명 기준 주제 적합도. 0이면 제외. 메타데이터(stock_name·sector)는 오염이 심해 쓰지 않는다."""
    cfg = TOPICS[topic_key]
    name = file_name or ""
    lower = name.lower()
    if any(k.lower() in lower for k in cfg.get("exclude", [])):
        return 0
    head = re.split(r"[_\s]", name, maxsplit=1)[0]
    prefix_hit = any(head == p or name.startswith(p + "_") for p in cfg["prefixes"])
    company_hits = sum(has_company(name, c) for c in cfg["companies"])
    keyword_hits = sum(k.lower() in lower for k in cfg["keywords"])
    code_hit = bool(codes and stock_code in codes)
    if GENERIC_RX.search(name) and not (prefix_hit or company_hits):
        return 0
    # 메타데이터 종목코드도 오염돼 있어(조선 리포트에 ISC 코드 등) 단독 근거로 쓰지 않고 가점만 준다.
    if not (prefix_hit or company_hits or keyword_hits >= 2):
        return 0
    return (50 if prefix_hit else 0) + min(company_hits, 2) * 40 + min(keyword_hits, 3) * 10 + (20 if code_hit else 0)


def select_diverse(candidates: list[dict], limit: int, topic_key: str, per_broker: int = 2, per_company: int = 2) -> list[dict]:
    """점수·최신순 정렬 후 다양성 제한.

    - 같은 증권사 최대 per_broker건, 파일명 맨 앞 기업(단건 기업 리포트) 최대 per_company건
    - 같은 증권사 + 같은 언급 기업 묶음은 같은 리포트의 재배포본으로 보고 1건만(예: DB금융투자/DB증권 동일 리포트)
    """
    companies = TOPICS[topic_key]["companies"]
    picked, brokers, leads, titles, signatures = [], {}, {}, set(), set()
    for c in sorted(candidates, key=lambda x: (x["match_score"], x["mtime"]), reverse=True):
        name = c["file_name"]
        title = re.sub(r"^\d{8}_|_?\d{6,8}\.pdf$|\.pdf$", "", name)
        b = broker_of(name)
        hits = frozenset(co for co in companies if has_company(name, co))
        core = re.sub(r"^(?:\d{8}_)?(?:기업|산업|Company)_", "", name)
        lead = next((co for co in companies if core.startswith(co)), "")
        if title in titles or (b and hits and (b, hits) in signatures):
            continue
        if b and brokers.get(b, 0) >= per_broker:
            continue
        if lead and leads.get(lead, 0) >= per_company:
            continue
        titles.add(title)
        if b and hits:
            signatures.add((b, hits))
        brokers[b] = brokers.get(b, 0) + 1
        if lead:
            leads[lead] = leads.get(lead, 0) + 1
        picked.append(c)
        if len(picked) >= limit:
            break
    return picked


def choose_sources(topic_key: str, limit: int = 8, days: int = 45, conn=None) -> list[dict]:
    cutoff = datetime.now() - timedelta(days=days)
    own = conn is None
    conn = conn or connect_primary_db(timeout=30)
    try:
        codes = {c for c, _ in resolve_companies(conn, topic_key)}
        rows = conn.execute("""SELECT id, report_date, stock_code, stock_name, sector, file_name, file_path
                                 FROM report_files
                                WHERE file_path IS NOT NULL AND file_path <> ''
                                ORDER BY id DESC LIMIT 6000""").fetchall()
    finally:
        if own:
            conn.close()
    candidates, seen = [], set()
    for r in rows:
        path = Path(r[6])
        file_name = r[5] or path.name
        score = score_source(topic_key, file_name, r[2] or "", codes)
        if not score or path in seen or not path.exists():
            continue
        # report_date는 미래 날짜 오염이 있어 파일 mtime을 신선도 기준으로 쓴다.
        mtime = path.stat().st_mtime
        if datetime.fromtimestamp(mtime) < cutoff:
            continue
        # 2026-11-28: 3MB+ PDF 첨부 시 Gemini가 '처리 중 오류'로 접수를 거부했다(작은 PDF는 정상) → 크기 상한.
        if path.stat().st_size > MAX_SOURCE_BYTES:
            continue
        seen.add(path)
        candidates.append({"id": r[0], "date": datetime.fromtimestamp(mtime).strftime("%Y-%m-%d"), "stock_code": r[2] or "",
                           "file_name": file_name, "broker": broker_of(file_name), "path": str(path),
                           "match_score": score, "mtime": mtime})
    picked = select_diverse(candidates, limit, topic_key)
    for p in picked:
        p.pop("mtime", None)
    return picked


# ── 2. 내부 검증 데이터(팩트팩) ───────────────────────────────────────────────
def resolve_companies(conn, topic_key: str) -> list[tuple[str, str]]:
    out = []
    for name in TOPICS[topic_key]["companies"]:
        r = conn.execute("SELECT stock_code FROM stock_universe WHERE stock_name=? LIMIT 1", (name,)).fetchone()
        if r and r[0]:
            out.append((r[0], name))
    return out


def _fmt(v, digits=0, suffix=""):
    if v is None:
        return "-"
    return f"{v:,.{digits}f}{suffix}"


def _pct(a, b):
    if a is None or not b:
        return None
    return (a / b - 1) * 100


def build_fact_pack(conn, topic_key: str, today: date | None = None) -> str:
    """종목별 밸류에이션·분기 실적(CFS 우선)·수익률·20일 수급. 단위: 시총 조원, 실적 억원, 수급 억원."""
    today = today or date.today()
    lines = [f"[내부 검증 데이터 · 기준일 {today.isoformat()} · 출처: 대시보드 DB(DART 정규화 재무·KRX/KIS 시세·수급)]",
             "| 기업(코드) | 시총(조) | PER | PBR | 최근분기 | 매출(억) | 영업이익(억) | 매출 YoY | 영업익 YoY | 1M | 3M | 12M | 20일 외국인(억) | 20일 기관(억) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for code, name in resolve_companies(conn, topic_key):
        try:
            u = conn.execute("SELECT market_cap, per, pbr FROM stock_universe WHERE stock_code=? LIMIT 1", (code,)).fetchone()
            fin_rows = read_financials(conn, code=code, annual=False)
            qrow = next((r for r in fin_rows if r[5] == 'CFS'), fin_rows[0] if fin_rows else None)
            q = (qrow[1], qrow[2], qrow[3], qrow[4]) if qrow else None
            yoy = None
            if q:
                yoy_rows = read_financials(conn, code=code, year=q[0] - 1, quarter=q[1], annual=False)
                yoy_row = next((r for r in yoy_rows if r[5] == 'CFS'), yoy_rows[0] if yoy_rows else None)
                yoy = (yoy_row[3], yoy_row[4]) if yoy_row else None
            last = conn.execute("SELECT close FROM price_history WHERE stock_code=? AND close>0 ORDER BY date DESC LIMIT 1", (code,)).fetchone()

            def close_before(days):
                d = (today - timedelta(days=days)).isoformat()
                r = conn.execute("SELECT close FROM price_history WHERE stock_code=? AND close>0 AND date<=? ORDER BY date DESC LIMIT 1", (code, d)).fetchone()
                return r[0] if r else None
            flows = conn.execute("""SELECT SUM(frn_net_buy_amt), SUM(inst_net_buy_amt) FROM (
                                      SELECT frn_net_buy_amt, inst_net_buy_amt FROM price_history
                                       WHERE stock_code=? ORDER BY date DESC LIMIT 20) t""", (code,)).fetchone()
            px = last[0] if last else None
            rets = [_pct(px, close_before(d)) for d in (30, 91, 365)]
            rev = q[2] / 1e8 if q and q[2] is not None else None
            op = q[3] / 1e8 if q and q[3] is not None else None
            rev_y = _pct(q[2], yoy[0]) if q and yoy and yoy[0] and yoy[0] > 0 else None
            op_y = _pct(q[3], yoy[1]) if q and yoy and yoy[1] and yoy[1] > 0 and q[3] is not None else None
            lines.append("| " + " | ".join([
                f"{name}({code})", _fmt(u[0] / 1e4 if u and u[0] else None, 1), _fmt(u[1] if u else None, 1), _fmt(u[2] if u else None, 2),
                f"{q[0]}Q{q[1]}" if q else "-", _fmt(rev), _fmt(op), _fmt(rev_y, 1, "%"), _fmt(op_y, 1, "%"),
                *[_fmt(r, 1, "%") for r in rets],
                _fmt(flows[0] / 100 if flows and flows[0] is not None else None), _fmt(flows[1] / 100 if flows and flows[1] is not None else None),
            ]) + " |")
        except Exception as exc:  # 한 종목 실패가 전체 연구를 막지 않게 한다
            conn.rollback()
            lines.append(f"| {name}({code}) | 조회 실패: {type(exc).__name__} |")
    lines.append("주: YoY는 전년 동분기 대비(전년 적자면 '-'), 수익률은 종가 기준, 수급은 일별 순매수대금 합계.")
    return "\n".join(lines)


# ── 3. 프롬프트 ────────────────────────────────────────────────────────────
def ledger_for_prompt(ledger_json: str | None, previous_report: str | None) -> str:
    """직전 실행의 가설 원장을 다음 실행이 검증할 수 있게 압축. 원장이 없으면 직전 보고서 앞부분(결론부)."""
    if ledger_json:
        try:
            led = json.loads(ledger_json)
            keep = {k: led.get(k) for k in ("theses", "kpis", "catalysts", "companies") if led.get(k)}
            return json.dumps(keep, ensure_ascii=False)[:9000]
        except Exception:
            pass
    if previous_report:
        return "(가설 원장 없음 — 직전 보고서 결론부)\n" + previous_report[:6000]
    return "(첫 연구 — 검증할 직전 가설 없음)"


def build_prompt(topic_key: str, sources: list[dict], fact_pack: str, previous: str) -> str:
    cfg = TOPICS[topic_key]
    inventory = "\n".join(f"- {s['file_name']} ({s['date']})" for s in sources) or "- (이번 회차 첨부 리포트 없음 — 웹 1차 자료 중심으로 조사)"
    questions = "\n".join(f"Q{i}. {q}" for i, q in enumerate(cfg["questions"], 1))
    # 2026-10-27: v2 첫 문장('바이사이드 수석 애널리스트', '투자 판단의 근거')이 있을 때 두 계정 모두 정형 거절이
    # 반복됐다(v1 '투자 권유가 아니라 검증 가능한 투자 연구'는 거절 0건) → 산업 리서치 표현으로 바꾼다.
    return f"""[{cfg['label']}] 산업에 대한 누적 리서치 노트를 작성해 주세요. 매 회차 갱신되는 산업·기업 분석 문서이며, 특정 종목의 매수·매도 권유가 아니라 공개 자료로 검증 가능한 산업 연구입니다.

[조사 방법 — 반드시 지킬 것]
1) 첨부한 증권사 리포트 {len(sources)}개는 '시장 컨센서스와 이견'을 파악하는 출발점일 뿐입니다. 리포트 주장을 그대로 옮기지 말고, 웹에서 1차 자료(기업 IR·실적발표 자료, DART 공시, 정부·협회·국제기구 통계, 산업 데이터 제공사, 해외 경쟁사 실적발표, 주요 경제지)로 검증·보완하세요.
2) 아래 '핵심 조사 질문'에 각각 최신 데이터로 답하세요. 답할 수 없으면 무엇이 부족한지 쓰세요.
3) 아래 '내부 검증 데이터'는 우리 DB의 확정 수치입니다. 밸류에이션·실적 추세·수급 판단은 이 표를 기준으로 하고, 리포트·웹 수치와 다르면 차이를 명시하세요.
4) '직전 가설 원장'의 각 가설을 이번 증거로 [강화/유지/약화/기각] 판정하세요. 직전 체크리스트 항목이 실제로 어떻게 됐는지도 확인하세요.
5) 모든 숫자에는 [출처, 기준일]을 붙이고, 실적치와 추정치를 구분하세요. 출처 없는 숫자와 업종 일반론은 쓰지 마세요. 애널리스트 간 이견은 합치지 말고 보존하세요.

[핵심 조사 질문]
{questions}

[첨부 리포트]
{inventory}

{fact_pack}

[직전 가설 원장]
{previous}

[출력 구조]
0. 핵심 요약 5줄 (이번 회차에 판단이 바뀐 것 우선)
1. 직전 가설 검증표: 가설 | 판정 | 새 증거(출처·기준일)
2. 핵심 조사 질문별 답변 (Q1~Q{len(cfg['questions'])})
3. 산업 KPI 표: KPI | 최신값 | 직전값 | 방향 | 출처·기준일
4. 애널리스트 관점 비교표: 리포트 | 핵심 주장 | 근거 숫자 | 목표가/의견 | 핵심 가정 | 우리 검증 결과
5. 기업별 영향 분석: 내부 검증 데이터의 실적·밸류에이션 지표와 산업 변화를 결합해 산업 변화가 각 기업에 [긍정/중립/부정/미확인] 중 어떤 영향을 주는지와 근거
6. 시장이 아직 덜 반영했을 가능성이 있는 변화 3개와 각각의 반증 조건
7. 시나리오(강세/기준/약세): 확률과 그 근거, 관찰할 선행지표
8. 다음 7일·30일 카탈리스트 캘린더: 날짜 | 이벤트 | 확인 시 판단 변화
9. 출처 목록"""


LEDGER_PROMPT = """아래는 방금 완성된 [{label}] 섹터 연구 보고서입니다. 추가 웹 조사는 하지 말고, 이 보고서에 있는 내용만으로 다음 회차 검증용 '가설 원장'을 JSON 하나로만 출력하세요(설명 문장 없이 ```json 코드블록 하나).

스키마:
{{"summary": "핵심 요약 3문장",
 "theses": [{{"id": "T1", "claim": "검증 가능한 가설", "stance": "bull|bear|neutral", "status": "new|strengthened|maintained|weakened|rejected", "evidence": "근거와 출처·기준일", "falsifier": "기각 조건", "confidence": 0.0}}],
 "kpis": [{{"name": "KPI", "value": "값", "unit": "단위", "as_of": "YYYY-MM-DD", "source": "출처", "direction": "up|down|flat"}}],
 "catalysts": [{{"date": "YYYY-MM-DD 또는 YYYY-MM", "event": "이벤트", "watch": "확인 시 판단 변화"}}],
 "companies": [{{"name": "기업명", "stance": "수혜|중립|불리|미확인", "reason": "근거"}}]}}

theses는 최대 8개, kpis 최대 12개, catalysts 최대 10개.

[보고서]
{report}"""


# ── 4. 응답 정리·원장 파싱 ──────────────────────────────────────────────────
STRUCTURE_MARKERS = ("핵심 요약", "가설 검증", "시나리오", "출처 목록")


def report_is_final(text: str) -> bool:
    """True only for the finished report (>=2 of the required output sections), not the research-progress panel
    (2026-11-25 run 45: a 'thinking + source list' panel ending with '최종 보고서를 완성하는 데 최대 30분' was saved as done)."""
    t = text or ""
    return sum(1 for m in STRUCTURE_MARKERS if m in t) >= 2


def clean_report_text(text: str) -> str:
    """보고서 패널 본문만 남긴다: 앞쪽 UI와 Gemini 후미 패널을 제거.

    ``보고서에서 사용된 소스``/``찾았지만 사용되지 않은 소스``는 Gemini UI가
    보고서 뒤에 붙이는 별도 패널의 제목이다. 보고서 본문의 문장이나 제목에
    같은 단어가 포함된 경우를 자르지 않도록 standalone line만 경계로 삼고,
    경계 뒤에만 있던 구조 마커를 잃게 되는 후보는 건너뛴다.
    """
    t = (text or "").replace(" ", " ").strip()
    m = re.search(r"\n공유 및 내보내기\n(?:만들기\n)?", t)
    if m:
        t = t[m.end():]
    original_markers = {marker for marker in STRUCTURE_MARKERS if marker in t}
    for trailer in re.finditer(r"^[ \t]*(?:보고서에서 사용된 소스|찾았지만 사용되지 않은 소스)[ \t]*$", t, re.M):
        prefix = t[:trailer.start()]
        if original_markers.issubset({marker for marker in STRUCTURE_MARKERS if marker in prefix}):
            t = prefix
            break
    cut = re.search(r"\n사고 과정\n", t)
    if cut:
        t = t[:cut.start()]
    return re.sub(r"[ \t]+\n", "\n", t).strip()


def parse_ledger(text: str) -> dict | None:
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    try:
        led = json.loads(raw)
    except Exception:
        return None
    if not isinstance(led, dict) or not isinstance(led.get("theses"), list):
        return None
    return led


# ── 5. 브라우저 실행 ──────────────────────────────────────────────────────────
async def attach_files(page, paths: list[str]) -> bool:
    from gemini_deep_research_ui import click_text
    try:
        async with page.expect_file_chooser(timeout=8000) as fc:
            if not await click_text(page, [r"^업로드 및 도구$", r"^Upload(?: and )?tools?$", r"업로드 메뉴", r"^\+$"]):
                return False
            await page.wait_for_timeout(500)
            await click_text(page, [r"^파일 업로드", r"^Upload files?"], timeout=3000)
        await (await fc.value).set_files(paths)
    except Exception:
        inputs = page.locator('input[type="file"]')
        if not await inputs.count():
            return False
        await inputs.first.set_input_files(paths)
    await page.wait_for_timeout(5000 + 1500 * len(paths))
    return True


# 보고서 패널 태그만 읽는다. 2026-10-27 run 14: 패널이 아직 비어 있을 때 '[class*="immersive"]'·message-content 대체 경로가
# 대화 전체(프롬프트 되풀이 + 연구 계획 + '완료' 안내 4,941자)를 보고서로 저장했다.
REPORT_JS = """() => {
  const pick = s => [...document.querySelectorAll(s)].map(e => e.innerText || '').sort((a, b) => b.length - a.length)[0] || '';
  for (const s of ['deep-research-immersive-panel', 'immersive-panel']) {
    const t = pick(s); if (t.length >= 1500) return t;
  }
  return '';
}"""


async def read_report(page) -> str:
    """보고서 패널 본문. 패널이 닫혀 있거나 비어 있으면 대화 속 보고서 카드(immersive-entry-chip)를 눌러 연다."""
    for attempt in range(3):
        text = clean_report_text(await page.evaluate(REPORT_JS))
        if is_report_text(text):
            return text
        chip = page.locator("immersive-entry-chip")
        try:
            if await chip.count():
                await chip.last.click(timeout=5000)
        except Exception:
            pass
        await page.wait_for_timeout(8000)
        if attempt == 1:
            await reopen(page)
    return ""


async def build_ledger(ctx, label: str, report: str) -> tuple[dict | None, str | None]:
    """새 일반 채팅에서 보고서 → JSON 원장. Deep Research 채팅의 후속 질문은 새 연구를 시작할 수 있어 분리한다."""
    import gemini_browser as gb
    page = await ctx.new_page()
    try:
        await gb.new_chat(page)
        await gb.send_prompt(page, LEDGER_PROMPT.format(label=label, report=report[:60000]))
        answer = await gb.wait_answer(page, timeout_sec=420)
        led = parse_ledger(answer)
        return (led, None) if led else (None, f"원장 JSON 파싱 실패(응답 {len(answer or '')}자)")
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"[:500]
    finally:
        await page.close()


PROMPT_ECHO_RX = re.compile(r"\[조사 방법 — 반드시 지킬 것\]|^Gemini와의 대화$|연구 계획을 짜봤어요|^말씀하신 내용 ", re.M)
WRITING_RX = re.compile(r"보고서 작성 중|Generating report|Writing report", re.I)
STALL_SEC = 45 * 60


def is_report_text(text: str) -> bool:
    """출처 목록 패널('웹사이트 N개 조사 완료' + 사이트명 나열)을 보고서로 오인하지 않는다."""
    if len(text or "") < 1500:
        return False
    head = text[:400]
    if re.search(r"웹사이트 \d+개 조사|\d+ websites? (researched|browsed)", head, re.I):
        return False
    # 대화 화면 전체(프롬프트 되풀이·연구 계획)는 보고서가 아니다(run 14)
    if PROMPT_ECHO_RX.search(text):
        return False
    # 출처 목록만 있는 패널은 첫 '새 창에서 열기' 앞에 본문이 거의 없다. 실제 보고서는 끝에 출처 목록이 붙어도 앞 본문이 길다(run 14: 29,141자).
    first = text.find("새 창에서 열기")
    return first < 0 or first >= 1500 or len(re.findall(r"새 창에서 열기", text)) < 10


REFUSAL_RX = re.compile(r"능력 밖|도와드릴 수(?:가)? 없|언어 모델일 뿐|text-based AI|just a language model|can't help with that|I'm not able to help", re.I)
RESEARCH_ERROR_REPLY_RX = re.compile(
    r"요청을 처리하는 데 어려움이 있습니다\s*[.!]?\s*대신 다른 것을 도와드릴까요\??"
    r"|I'm having trouble processing your request\.?\s*Can I help with something else\??",
    re.I,
)
RESEARCH_COMPLETE_RX = re.compile(
    r"Docs로 내보내기|Export to Docs|공유 및 내보내기|조사를 완료|research is complete|"
    r"completed your research|완료했습니다",
    re.I,
)


def detect_research_error_reply(body: str) -> str | None:
    """Return a Gemini error reply only when it is the latest post-start reply.

    The page body also contains the prompt and attached-source text.  Anchor the
    match to the last ``Gemini의 응답`` marker after ``연구 시작`` and reject a
    finished report, so the same sentence in a prompt/source/report is inert.
    Completion and report markers are evaluated only in that latest reply
    segment; the prompt is allowed to contain the research-plan template.
    """
    text = body or ""
    if not text:
        return None
    start = text.rfind("연구 시작")
    reply = text.rfind("Gemini의 응답")
    if start < 0 or reply <= start:
        return None
    latest_reply = text[reply + len("Gemini의 응답"):]
    if report_is_final(latest_reply) or RESEARCH_COMPLETE_RX.search(latest_reply):
        return None
    # A finished report may quote the same sentence in its body.  The error
    # must be the first reply content, within a small allowance for whitespace.
    match = RESEARCH_ERROR_REPLY_RX.match(latest_reply[:240].lstrip())
    if not match:
        return None
    return match.group(0).strip()


async def reopen(page) -> None:
    url = page.url
    if re.search(r"/app/[0-9a-f]{8,}", url):
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=90000)
            await page.wait_for_timeout(8000)
        except Exception:
            pass


async def ensure_pro_mode(page) -> None:
    """모드 선택기가 Flash면 Pro로 바꾼다(2026-10-27 계정 2가 Flash로 열려 계획 단계에서 정체)."""
    btn = page.locator('[data-test-id="bard-mode-menu-button"]')
    try:
        if not await btn.count():
            return
        label = (await btn.first.get_attribute("aria-label")) or ""
        if "Pro" in label:
            return
        await btn.first.click()
        await page.wait_for_timeout(800)
        items = page.locator('[role="menuitem"], [role="menuitemradio"], [role="option"]')
        for i in range(await items.count()):
            txt = (await items.nth(i).inner_text()).strip()
            # 메뉴 항목 예: '3.1 Pro\n고급 추론' (버전 번호가 앞에 붙는다)
            if re.match(r"^(?:[\d.]+\s*)?Pro\b", txt):
                await items.nth(i).click()
                await page.wait_for_timeout(1000)
                return
        await page.keyboard.press("Escape")
    except Exception:
        pass

# 2026-12-04 run 118: Gemini 가 '서버 용량이 부족합니다'로 응답 — 새 채팅 재시도는 부하만 늘린다.
CAPACITY_RX = re.compile(r"서버 용량이 부족|at capacity|out of capacity", re.I)
CAPACITY_ERR = "Gemini 서버 용량 부족"
# 회로 차단기에 세는 Gemini 측 오류(2회 연속이면 남은 주제를 보류한다)
GEMINI_SIDE_ERR_RX = re.compile(
    r"시작 버튼|전송되지|도구를 찾지|시작되지 않음|문제가 발생|첨부 실패|서버 용량|연구 완료 안 됨|"
    r"요청을 처리하는 데 어려움|다른 것을 도와드릴까요"
)


async def submit_and_start(page, prompt: str, sources: list[dict]) -> tuple[bool, str]:
    """새 채팅 → Deep Research → 첨부 → 전송 → '연구 시작'. (시작됨, 실패 사유)

    2026-10-26 실측: 같은 입력이 간헐적으로 ①전송되지 않거나(URL이 /app 그대로, run 7)
    ②즉시 정형 거절("텍스트 기반 AI라서 능력 밖")로 끝났다 → 전송·거절을 확인해 호출부가 새 채팅으로 재시도.
    """
    import gemini_browser as gb
    from gemini_deep_research_ui import click_text, select_deep_research
    await page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=90000)
    await page.wait_for_timeout(4000)
    await click_text(page, [r"^새 채팅$", r"^New chat$"], timeout=3000)
    await page.wait_for_timeout(1500)
    await ensure_pro_mode(page)
    if not await select_deep_research(page):
        return False, "Deep Research 도구를 찾지 못함"
    if sources and not await attach_files(page, [s["path"] for s in sources]):
        return False, "다중 원문 PDF 첨부 실패"
    await gb.send_prompt(page, prompt)
    for _ in range(12):  # 전송 확인: 대화가 만들어지면 URL이 /app/<id>
        await page.wait_for_timeout(5000)
        if re.search(r"/app/[0-9a-f]{8,}", page.url):
            break
    else:
        return False, "프롬프트가 전송되지 않음(대화 미생성)"
    for i in range(60):
        await page.wait_for_timeout(10000)
        # 헤드리스 페이지는 스트리밍 갱신을 놓쳐 계획이 서버에 생성돼도 '조사 계획 생성 중'에 머문다(run 8 실측:
        # 같은 대화를 다시 열면 '연구 시작'이 있었음) → 1분마다 대화를 다시 연다.
        if i and i % 6 == 0:
            await reopen(page)
        if await click_text(page, [r"^연구 시작$", r"^리서치 시작$", r"^Start research$"], timeout=3000):
            return True, ""
        body = await page.inner_text("body")
        tail = body[body.rfind("Gemini의 응답"):] if "Gemini의 응답" in body else body[-1500:]
        if CAPACITY_RX.search(tail):
            return False, CAPACITY_ERR
        if REFUSAL_RX.search(tail):
            return False, "Gemini 정형 거절 응답(연구 계획 미생성)"
    return False, "연구 시작 버튼이 나타나지 않음"


async def run_web(prompt: str, sources: list[dict], account: str, timeout_min: int, label: str,
                  max_attempts: int = MAX_WEB_ATTEMPTS_PER_ACCOUNT) -> dict:
    from playwright.async_api import async_playwright
    import gemini_browser as gb
    from gemini_deep_research_ui import capture_diagnostics
    safe, resource = memory_guard()
    if not safe:
        return {"status": "deferred", "error": "deferred: memory safety gate", "resource": resource}
    if not gb.auth_cookie_count(account):
        return {"status": "login_required", "error": f"계정 {account} 인증 쿠키 없음"}
    async with async_playwright() as p:
        ctx = await gb.launch(p, account, headless=True, wait_sec=60)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        try:
            if not await gb.is_logged_in(page):
                await capture_diagnostics(page, "topic_login_required")
                return {"status": "login_required", "error": f"계정 {account} Gemini 로그인 화면 확인 실패(진단: logs/deep_research)"}
            started, err = False, ""
            for attempt in range(1, max(1, min(max_attempts, MAX_WEB_ATTEMPTS_PER_ACCOUNT)) + 1):
                started, err = await submit_and_start(page, prompt, sources)
                if started:
                    break
                await capture_diagnostics(page, f"topic_submit_retry{attempt}")
                if err == CAPACITY_ERR:
                    break
            if not started:
                await capture_diagnostics(page, "topic_start_missing")
                # 정형 거절은 계정 일일 한도 소진 때 반복된다(2026-10-27 실측: 같은 계정 연속 거절) → 다른 계정으로 넘긴다
                status = "refused" if err.startswith("Gemini 정형 거절") else "failed"
                if err in ("연구 시작 버튼이 나타나지 않음", "프롬프트가 전송되지 않음(대화 미생성)"):
                    status = "refused"  # 계정 상태 문제일 수 있으므로 다른 계정으로 넘긴다
                return {"status": status, "error": err, "chat_url": page.url, "attempts": attempt}
            deadline = time.time() + timeout_min * 60
            ticks = 0
            writing_since = None
            starting_since = None
            error_reply_reopen_hits = 0
            while time.time() < deadline:
                await page.wait_for_timeout(30000)
                ticks += 1
                reopened = ticks % 6 == 0
                if reopened:  # 3분마다 다시 열어 완료 화면을 받는다(위와 같은 스트리밍 누락)
                    await reopen(page)
                body = await page.inner_text("body")
                # 2026-12-05 run 127: Gemini returned a plain error immediately
                # after "연구 시작" and no report panel was created.  Require the
                # same latest-reply error after two consecutive reopen checks so a
                # transient/stale DOM render cannot terminate a healthy run.
                if reopened:
                    error_reply = detect_research_error_reply(body)
                    error_reply_reopen_hits = error_reply_reopen_hits + 1 if error_reply else 0
                    if error_reply_reopen_hits >= 2:
                        await capture_diagnostics(page, "topic_research_error_reply")
                        return {
                            "status": "failed",
                            "error": f"Gemini 연구 시작 후 오류 응답(재오픈 2회 연속): {error_reply}",
                            "chat_url": page.url,
                            "attempts": attempt,
                        }
                # 2026-11-25 run 46: '연구 시작' 이후 90분 내내 '조사 시작 중...'에 머물렀다(계정 한도/Gemini 측 지연) →
                # 12분 넘게 시작 단계면 포기하고 다른 계정으로 넘긴다.
                if STARTING_RX.search(body) and not WRITING_RX.search(body):
                    starting_since = starting_since or time.time()
                    if time.time() - starting_since > START_STALL_SEC:
                        await capture_diagnostics(page, "topic_never_started")
                        return {"status": "refused", "error": f"조사가 {START_STALL_SEC // 60}분 넘게 시작되지 않음(계정 한도/Gemini 지연 의심)", "chat_url": page.url, "attempts": attempt}
                else:
                    starting_since = None
                # 2026-10-26 run 9 실측: 웹 조사 68곳 완료 후 '보고서 작성 중...'에서 3시간+ 멈춤(Gemini 측).
                # 이 상태의 패널은 출처 목록뿐이므로 보고서로 받지 않고, 45분 넘게 지속되면 원인을 남기고 끝낸다.
                if WRITING_RX.search(body):
                    writing_since = writing_since or time.time()
                    if time.time() - writing_since > STALL_SEC:
                        await capture_diagnostics(page, "topic_report_stalled")
                        return {"status": "failed", "error": f"Gemini 보고서 작성 단계 {STALL_SEC // 60}분 이상 정체", "chat_url": page.url, "attempts": attempt}
                    continue
                if re.search(r"(Docs로 내보내기|Export to Docs|공유 및 내보내기|조사를 완료|research is complete|completed your research|완료했습니다)", body) \
                        and not re.search(r"(연구 중|리서치 중|Researching|웹사이트 검색 중)", body[-3000:]):
                    text = await read_report(page)
                    if text and not report_is_final(text):
                        continue  # still the progress panel — keep waiting until the structured report appears
                    if text:
                        chat_url = page.url
                        led, led_err = await build_ledger(ctx, label, text)
                        return {"status": "done", "report_text": text, "chat_url": chat_url,
                                "ledger_json": json.dumps(led, ensure_ascii=False) if led else None, "ledger_error": led_err}
            await capture_diagnostics(page, "topic_timeout")
            return {"status": "failed", "error": f"{timeout_min}분 내 연구 완료 안 됨", "chat_url": page.url, "attempts": attempt}
        except Exception as e:
            await capture_diagnostics(page, "topic_error")
            return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:800], "chat_url": page.url, "attempts": locals().get("attempt", 0)}
        finally:
            await ctx.close()


# ── 6. 실행 ─────────────────────────────────────────────────────────────────
def pick_auto_topic(conn) -> str:
    """성공한 연구가 가장 오래된(또는 없는) 주제부터. 실패한 주제가 다음 날 우선 재시도된다."""
    rows = conn.execute("""SELECT topic_key, MAX(finished_at) FROM gems_topic_research_runs
                            WHERE status='done' GROUP BY topic_key""").fetchall()
    last = {r[0]: r[1] or "" for r in rows}
    return min(TOPICS, key=lambda k: (last.get(k, ""), list(TOPICS).index(k)))


def pick_topics(conn, limit: int = MAX_TOPICS_PER_RUN) -> list[str]:
    """Return the least-recently-done topics first, including never-run topics."""
    rows = conn.execute("""SELECT topic_key, MAX(finished_at) FROM gems_topic_research_runs
                            WHERE status='done' GROUP BY topic_key""").fetchall()
    last = {r[0]: r[1] or "" for r in rows}
    # a topic that already used today's attempt cap must not take a slot (it would only return 'deferred')
    open_topics = [k for k in TOPICS if topic_attempts_today(conn, k) < MAX_TOPIC_ATTEMPTS_PER_DAY]
    return sorted(open_topics, key=lambda k: (last.get(k, ""), list(TOPICS).index(k)))[:limit]


def run_topic(topic_key: str, accounts: list[str], limit: int, days: int, timeout_min: int, dry_run: bool) -> dict:
    conn = connect_primary_db(timeout=30)
    try:
        ensure_tables(conn)
        if not dry_run:
            attempts_today = topic_attempts_today(conn, topic_key)
            if attempts_today >= MAX_TOPIC_ATTEMPTS_PER_DAY:
                return {"topic": topic_key, "status": "deferred", "error": "daily topic attempt cap reached",
                        "attempts_today": attempts_today}
        sources = choose_sources(topic_key, limit, days, conn=conn)
        fact_pack = build_fact_pack(conn, topic_key)
        prev = conn.execute("""SELECT id, report_text, ledger_json FROM gems_topic_research_runs
                                WHERE topic_key=? AND status='done' ORDER BY id DESC LIMIT 1""", (topic_key,)).fetchone()
        previous = ledger_for_prompt(prev[2] if prev else None, prev[1] if prev else None)
        reason = validate_research_contract(topic_key, sources, prev[0] if prev else None, bool(prev))
        if reason:
            return {"topic": topic_key, "status": "failed", "error": reason, "source_count": len(sources)}
        prompt = build_prompt(topic_key, sources, fact_pack, previous)
        if dry_run:
            return {"topic": topic_key, "label": TOPICS[topic_key]["label"], "sources": sources, "prompt_chars": len(prompt),
                    "previous_run": prev[0] if prev else None, "prompt": prompt}
        started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rid = conn.execute("""INSERT INTO gems_topic_research_runs(topic_key,status,source_count,source_files,prompt,previous_run_id,started_at,prompt_version,fact_pack)
                             VALUES(?,?,?,?,?,?,?,?,?) RETURNING id""",
                           (topic_key, "running", len(sources), json.dumps(sources, ensure_ascii=False), prompt,
                            prev[0] if prev else None, started, PROMPT_VERSION, fact_pack)).fetchone()[0]
        conn.commit()
    finally:
        conn.close()
    res, used = {"status": "login_required", "error": "계정 없음"}, None
    for acct in account_order(accounts):
        used = acct
        res = asyncio.run(run_web(prompt, sources, acct, timeout_min, TOPICS[topic_key]["label"]))
        if res["status"] in ("done", "deferred"):
            break
    quality_error = validate_research_contract(topic_key, sources, prev[0] if prev else None, bool(prev), res.get("report_text"))
    if quality_error and res.get("status") == "done":
        res = {**res, "status": "failed", "error": quality_error}
    persisted_status = "done" if res.get("status") == "done" else ("deferred" if res.get("status") == "deferred" else "failed")
    conn = connect_primary_db(timeout=30)
    try:
        conn.execute("""UPDATE gems_topic_research_runs SET status=?,account=?,report_text=?,chat_url=?,error=?,finished_at=?,
                               ledger_json=?,ledger_error=? WHERE id=?""",
                     (persisted_status, used, res.get("report_text"), res.get("chat_url"), res.get("error"),
                      datetime.now().strftime("%Y-%m-%d %H:%M:%S"), res.get("ledger_json"), res.get("ledger_error"), rid))
        conn.execute("UPDATE gems_research_topics SET last_run_at=?,updated_at=CURRENT_TIMESTAMP WHERE topic_key=?", (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), topic_key))
        conn.commit()
    finally:
        conn.close()
    return {"id": rid, "topic": topic_key, "status": persisted_status, "account": used, "source_count": len(sources),
            "report_chars": len(res.get("report_text") or ""), "ledger": bool(res.get("ledger_json")),
            "error": res.get("error") or res.get("ledger_error")}


async def fetch_existing_report(chat_url: str, account: str, label: str) -> dict:
    """끝난 Deep Research 대화에서 보고서만 다시 읽는다(새 연구를 시작하지 않음 — 사용량 소모 없음)."""
    from playwright.async_api import async_playwright
    import gemini_browser as gb
    async with async_playwright() as p:
        ctx = await gb.launch(p, account, headless=True, wait_sec=60)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        try:
            await page.goto(chat_url, wait_until="domcontentloaded", timeout=90000)
            await page.wait_for_timeout(10000)
            text = await read_report(page)
            if not text:
                return {"error": "보고서 패널을 읽지 못함"}
            led, led_err = await build_ledger(ctx, label, text)
            return {"report_text": text, "ledger_json": json.dumps(led, ensure_ascii=False) if led else None, "ledger_error": led_err}
        finally:
            await ctx.close()


def recover_run(run_id: int) -> dict:
    """status='done'인데 보고서 대신 대화 화면이 저장된 회차(2026-10-27 run 14)를 같은 대화에서 다시 받아 덮어쓴다."""
    conn = connect_primary_db(timeout=30)
    try:
        row = conn.execute("SELECT topic_key, account, chat_url, report_text FROM gems_topic_research_runs WHERE id=?", (run_id,)).fetchone()
    finally:
        conn.close()
    if not row or not row[2]:
        return {"id": run_id, "error": "회차 또는 chat_url 없음"}
    res = asyncio.run(fetch_existing_report(row[2], row[1] or "1", TOPICS[row[0]]["label"]))
    if res.get("error"):
        return {"id": run_id, **res}
    conn = connect_primary_db(timeout=30)
    try:
        conn.execute("UPDATE gems_topic_research_runs SET report_text=?, ledger_json=?, ledger_error=? WHERE id=?",
                     (res["report_text"], res["ledger_json"], res["ledger_error"], run_id))
        conn.commit()
    finally:
        conn.close()
    return {"id": run_id, "old_chars": len(row[3] or ""), "report_chars": len(res["report_text"]),
            "ledger": bool(res["ledger_json"]), "ledger_error": res["ledger_error"]}


async def _ledger_only(account: str, label: str, report: str) -> tuple[dict | None, str | None]:
    from playwright.async_api import async_playwright
    import gemini_browser as gb
    async with async_playwright() as p:
        ctx = await gb.launch(p, account, headless=True, wait_sec=60)
        try:
            return await build_ledger(ctx, label, report)
        finally:
            await ctx.close()


def backfill_missing_ledger(accounts: list[str]) -> dict | None:
    """보고서는 있는데 원장이 없는 최근 완료 회차 1건의 원장을 다시 만든다(일반 채팅 1회 — Deep Research 사용량 없음).
    2026-10-27 run 14: 보고서 복구 후 원장 요청이 두 계정 모두 정형 거절 → 다음 정기 실행에서 재시도."""
    conn = connect_primary_db(timeout=30)
    try:
        row = conn.execute("""SELECT id, topic_key, account, report_text FROM gems_topic_research_runs
                               WHERE status='done' AND ledger_json IS NULL AND length(report_text) >= 1500
                               ORDER BY id DESC LIMIT 1""").fetchone()
    finally:
        conn.close()
    if not row or not is_report_text(row[3]):
        return None
    led, err = None, None
    for acct in [row[2], *[a for a in accounts if a != row[2]]]:
        led, err = asyncio.run(_ledger_only(acct or "1", TOPICS[row[1]]["label"], row[3]))
        if led:
            break
    conn = connect_primary_db(timeout=30)
    try:
        conn.execute("UPDATE gems_topic_research_runs SET ledger_json=?, ledger_error=? WHERE id=?",
                     (json.dumps(led, ensure_ascii=False) if led else None, None if led else err, row[0]))
        conn.commit()
    finally:
        conn.close()
    return {"ledger_backfill": row[0], "ok": bool(led), "error": None if led else err}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recover", type=int, help="완료 회차의 보고서를 같은 대화에서 다시 받는다(새 연구 없음)")
    ap.add_argument("--topic", choices=["auto", "all", *TOPICS], default="auto")
    ap.add_argument("--max-topics", type=int, default=MAX_TOPIC_ATTEMPTS_PER_RUN)
    ap.add_argument("--source-limit", type=int, default=8)
    ap.add_argument("--days", type=int, default=45)
    ap.add_argument("--account", default="1,2", help="순서대로 시도(로그인 실패 시 다음 계정)")
    ap.add_argument("--timeout-min", type=int, default=120)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="allow execution outside the 08:00 schedule window")
    a = ap.parse_args()
    if not a.force and not a.dry_run and not in_schedule_window():
        print(json.dumps({"status": "skipped", "error": "outside 08:00 schedule window"}, ensure_ascii=False))
        return
    if a.recover:
        with RunLock(LOCK):
            print(json.dumps(recover_run(a.recover), ensure_ascii=False))
        return
    accounts = [x.strip() for x in a.account.split(",") if x.strip()]
    if a.topic == "auto":
        conn = connect_primary_db(timeout=30)
        try:
            ensure_tables(conn)
            topics = [pick_auto_topic(conn)]
        finally:
            conn.close()
    else:
        if a.topic == "all":
            conn = connect_primary_db(timeout=30)
            try:
                ensure_tables(conn)
                topics = pick_topics(conn, MAX_TOPICS_PER_RUN)
            finally:
                conn.close()
        else:
            topics = [a.topic]
    try:
        with RunLock(LOCK):
            consecutive_gemini_errors = 0
            for topic in topics[:min(a.max_topics, MAX_TOPIC_ATTEMPTS_PER_RUN, MAX_TOPICS_PER_RUN)]:
                if consecutive_gemini_errors >= 2:
                    # 2026-11-26: both accounts returned Gemini-side errors on consecutive topics — stop hammering the
                    # service (it only extends throttling); the next scheduled run retries.
                    print(json.dumps({"topic": topic, "status": "deferred", "error": "circuit breaker: 2 consecutive Gemini-side errors"}, ensure_ascii=False))
                    continue
                out = run_topic(topic, accounts, a.source_limit, a.days, a.timeout_min, a.dry_run)
                if out.get("status") in ("failed", "refused") and GEMINI_SIDE_ERR_RX.search(str(out.get("error") or "")):
                    consecutive_gemini_errors += 1
                elif out.get("status") == "done":
                    consecutive_gemini_errors = 0
                if a.dry_run:
                    out = {k: v for k, v in out.items() if k != "prompt"} | {"sources": [s["file_name"] for s in out["sources"]]}
                print(json.dumps(out, ensure_ascii=False))
            if not a.dry_run:
                filled = backfill_missing_ledger(accounts)
                if filled:
                    print(json.dumps(filled, ensure_ascii=False))
    except RuntimeError as exc:
        print(json.dumps({"status": "skipped", "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(0)


if __name__ == "__main__":
    main()
