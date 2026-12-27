"""energy_outlook.py — 트릴리온 채널 원문에서 에너지(원유·경유·가스·석탄·원자력·전력) 글 분류 (2026-10-17)

원문은 telegram_collector.py가 telegram_channel_posts(channel_id='Trillion_labs')에 저장한다.
이 모듈은 키워드로 주제를 분류만 한다(LLM 해석 없음). 화면 해설은 frontend/src/views/EnergyOutlookView.jsx.

오탐 주의: '이유가'→'유가', 제약 '파이프라인'→가스, '서울을 경유'→경유, 戰力 '전력'→전력, 영어 'be'→티커 BE.
그래서 한글은 정규식(앞뒤 문맥 제한), 티커는 대소문자 구분으로 찾는다.
"""
from __future__ import annotations

import re

CHANNEL_ID = "Trillion_labs"

_H = r"(?<![가-힣])"  # 앞 글자가 한글이 아님(단어 시작)

TOPICS: dict[str, dict] = {
    "oil": {
        "label": "원유·정유",
        "ko": [r"(?<![이자여보소공우교경])유가(?!증권|족)", r"국제\s?유가", "원유", _H + "석유", "정유", "정제마진",
               r"크랙\s?스프레드", "셰일", "오펙", "OPEC", "감산", "증산", "전략비축유", "호르무즈", "브렌트",
               "두바이유", "산유국", "시추", r"오일\s?메이저"],
        "en": [r"\bWTI\b", r"\bBrent\b", r"\bcrude\b", r"\boil\b"],
        "tickers": ["XOM", "CVX", "OXY", "COP", "SLB", "EOG", "DVN", "FANG", "PSX", "VLO", "MPC", "XLE", "SPR"],
    },
    "diesel": {
        "label": "경유·디젤",
        "ko": [r"경유\s?(가격|값|가|차|크랙|마진|수요|재고|부족)", "디젤", "중간유분", "항공유", _H + "등유"],
        "en": [r"\bdiesel\b", r"\bdistillates?\b", r"\bjet fuel\b"],
        "tickers": [],
    },
    "gas": {
        "label": "천연가스·LNG",
        "ko": ["천연가스", r"(?<![가-힣])가스(?!라이팅)", "헨리허브", "가스전", "가스공사"],
        "en": [r"\bnatural gas\b", r"\bHenry Hub\b", r"\bCheniere\b"],
        "tickers": ["LNG", "LPG", "TTF", "JKM", "EQT", "KMI", "WMB"],
    },
    "coal": {
        "label": "석탄",
        "ko": ["석탄", "연료탄", "원료탄", "유연탄", "탄광"],
        "en": [r"\bcoal\b", r"\bPeabody\b"],
        "tickers": ["BTU", "ARLP", "AMR", "HCC"],
    },
    "nuclear": {
        "label": "원자력·우라늄",
        "ko": ["원전", "원자력", "우라늄", "소형모듈원자로", "핵연료"],
        "en": [r"\buranium\b", r"\bnuclear\b", r"\bCameco\b", r"\bNuScale\b", r"\bOklo\b"],
        "tickers": ["SMR", "CCJ", "OKLO", "CEG", "TLN", "URA"],
    },
    "power": {
        "label": "전력·전력망",
        "ko": [r"전력\s?(망|수요|난|부족|기기|인프라|가격|요금|설비|회사|공급|소비|사용)", "송전", "변압기",
               "발전소", "전기요금", "가스터빈", "태양광", "풍력", "한전"],
        "en": [r"\bpower grid\b", r"\butilit(y|ies)\b", r"\bgas turbine\b"],
        "tickers": ["VST", "NRG", "GEV", "NEE", "TLN"],
    },
}

# 에너지 화면에서 함께 보여 줄 트릴리온 전체 주제.  원문을 LLM으로
# 재작성하지 않고, 재현 가능한 키워드 분류만 한다. 종목 연결은 API에서
# stock_universe/us_stock_meta의 정식 이름을 사용한다.
GENERAL_TOPICS: dict[str, dict] = {
    "biotech_health": {"label": "바이오·헬스케어", "ko": ["바이오", "제약", "임상", "신약", "FDA", "의료기기", "의료 AI"]},
    "semiconductor": {"label": "반도체·AI칩", "ko": ["반도체", "HBM", "메모리", "파운드리", "웨이퍼", "프로브카드", "테스터", "AI칩"]},
    "defense_geopolitics": {"label": "방산·지정학", "ko": ["방산", "미사일", "전쟁", "휴전", "대만", "중동", "이스라엘", "이란", "우크라"]},
    "shipping_logistics": {"label": "해운·물류·조선", "ko": ["해운", "운임", "컨테이너", "탱커", "벌크", "조선", "선박", "톤마일"]},
    "macro_rates_fx": {"label": "거시·금리·환율", "ko": ["금리", "인플레이션", "인플레", "연준", "FOMC", "국채", "환율", "달러", "침체"]},
    "ai_software": {"label": "AI·소프트웨어", "ko": ["인공지능", "데이터센터", "클라우드", "소프트웨어", "생성형 AI"]},
    "secondary_battery": {"label": "2차전지·배터리", "ko": ["2차전지", "배터리", "양극재", "음극재", "리튬", "전고체"]},
    "consumer_kculture": {"label": "소비재·K-컬처", "ko": ["화장품", "뷰티", "엔터", "웹툰", "게임", "의류", "소비재"]},
    "construction_realestate": {"label": "건설·부동산", "ko": ["부동산", "건설", "분양", "재건축", "인프라"]},
}


def _compile(t: dict) -> tuple[re.Pattern, re.Pattern | None]:
    ci = re.compile("|".join(t["ko"] + t["en"]), re.IGNORECASE)
    cs = re.compile(r"(?<![A-Za-z])(" + "|".join(t["tickers"]) + r")(?![A-Za-z])") if t["tickers"] else None
    return ci, cs


PATTERNS = {k: _compile(t) for k, t in TOPICS.items()}
GENERAL_PATTERNS = {k: re.compile("|".join(t["ko"]), re.IGNORECASE) for k, t in GENERAL_TOPICS.items()}


def classify(text: str) -> list[str]:
    """본문이 해당하는 에너지 주제 키 목록(없으면 빈 목록)."""
    if not text:
        return []
    out = []
    for k, (ci, cs) in PATTERNS.items():
        if ci.search(text) or (cs and cs.search(text)):
            out.append(k)
    return out


def classify_all(text: str) -> list[str]:
    """에너지 주제와 일반 주제를 합친 전체 트릴리온 주제."""
    if not text:
        return []
    out = classify(text)
    out.extend(k for k, p in GENERAL_PATTERNS.items() if p.search(text))
    return out
