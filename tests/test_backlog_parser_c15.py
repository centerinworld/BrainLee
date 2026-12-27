"""C15 수주잔고 파서 품질 개선 테스트 — 2026-10-17.

confidence=0.0 2,974건 중 파서 개선으로 해결 가능한 유형별 fixture 테스트.
"""
from __future__ import annotations
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collectors.dart_backlog_collector import _extract_backlog, _extract_backlog_raw


# ─── Fixtures ─────────────────────────────────────────────────────────────────

# 1. 서술형 역방향 숫자: "N억원의 수주잔고를 보유하고 있습니다"
FIXTURE_NARRATIVE_NUMBER = (
    "통신사업부문에서 65억원, 에너지사업부문에서 3억원 등 총 68억원의 수주잔고를 보유하고 있습니다."
    "(주1) 당사의 세부 수주 사항은 영업에 현저한 손실을 초래할 수 있다"
)

# 2. 서술형 수주없음: "관리하지 않고 있습니다"
FIXTURE_NO_BACKLOG_MANAGE = (
    "와 그에 따른 인터넷방송수요의 변화를 정확히 예측할 수 없어 수주물량, 수주잔고 등 "
    "별도 수주상황을 관리하지 않고 있습니다. 5. 위험관리 및 파생거래"
)

# 3. 서술형 수주없음: "정확히 산출하기는 어렵습니다"
FIXTURE_NO_BACKLOG_HARD = (
    "수받아 고객의 요구에 맞추어 생산, 납품하고 있어, 장기간의 수주총액과 수주잔고를 "
    "정확히 산출하기는 어렵습니다. 항공운송 부문 [자회사] (1) 매출실적 (단위: 백만원)"
)

# 4. 단위혼재 표 — 합계행 없음, 건별 수주잔고 금액 합산 필요
FIXTURE_UNIT_MIX_NO_TOTAL = (
    "라. 수주상황 (단위 : 억원) 품목 수주일자 납기 수주총액 기납품액 수주잔고 "
    "수량 금액 수량 금액 수량 금액 "
    "** ICT 교육훈련센터 건립사업 2018년10월 2025년06월 - 30.9 - 27.0 - 3.9 "
    "** 시스템통합 유지보수 2014년02월 2025년02월 - 15.9 - 15.3 - 0.7 "
    "** ERP 고도화 2019년11월 2024년12월 - 5.2 - 4.8 - 0.4 "
    "합 계 - 52.0 - 47.1 - 5.0"
)

# 5. 무형자산 명세의 "수주잔고" → false positive (무형자산 취득원가 변동표)
FIXTURE_INTANGIBLE_FAKE = (
    "4,085,256 - - (430,026) - - - 3,655,230 수주잔고 1,342,815 - - (1,342,815) - - - - "
    "고객관계 9,430,144 - - (123,456) - - - 9,306,688 "
    "영업권 5,000,000 - - - - - - 5,000,000"
)

# 6. 건별표 합계있음: 발주처/사업명 + 수주잔고 열 + 합계행
FIXTURE_PER_CONTRACT_WITH_TOTAL = (
    "(단위: 천원, VAT포함) 발주처 사업명 계약기간 수주금액 (계약금액) 기납품액 수주잔고 "
    "시작일 종료일 "
    "수도권매립지관리공사 2020년 50MW 발전시설 및 부대시설 운영관리 위탁용역 20/01/01 20/12/31 "
    "12,000,000 8,500,000 3,500,000 "
    "한국남동발전 태양광 O&M 20/03/01 20/12/31 5,000,000 3,200,000 1,800,000 "
    "합 계 17,000,000 11,700,000 5,300,000"
)

# 7. 2열 표: "(단위:천원) 구분 수주금액 수주잔고"
FIXTURE_TWO_COL_TABLE = (
    "건을 공개할 경우 영업 등의 악영향을 줄 수 있어 사업분야별로 합산하여 수주 잔고를 기재하였습니다. "
    "(단위 : 천원) 구분 수주금액 수주잔고 "
    "연계솔루션사업 4,501,929 14,810,764 "
    "보안솔루션사업 1,333,757 1,472,590 "
    "합 계 5,835,686 16,283,354"
)

# 8. 금액열만 있는 표: 수주총액 기납품액 수주잔고 금액 금액 금액 + 합계
FIXTURE_AMOUNT_ONLY_TABLE = (
    "2. 수주현황 (단위 : 백만원) 품목 수주일자 납기 수주총액 기납품액 수주잔고 "
    "금액 금액 금액 "
    "아이퀘스트B1 공급 및 구축 '22.06.30까지 - 1,173 415 758 "
    "합 계 - 1,173 415 758"
)

# 9. 기초증감표: 기초계약잔액 신규 ... 기말계약잔액
FIXTURE_INCREMENTAL = (
    "주한 계약 등의 변동내역은 다음과 같습니다. (단위: 천원) "
    "용역명 기초계약잔액 신규계약액 추가변경액 계약취소 공사수익 인식액 기말계약잔액 "
    "투입법 용역적용 계약 581,256 10,883,056 - - 6,225,547 5,238,765 "
    "(3) 누적진행률 기준 용역적용 계약 1,234,567 2,000,000 - - 500,000 2,734,567"
)

# 10–11. 001530 regression reproductions: IFRS 15 revenue-recognition tables
# reuse "계약잔액/수익인식액" labels, but must not outrank the backlog table.
FIXTURE_001530_2021 = (
    "(단위: 백만원) 품목 수주총액 기납품액 수주잔고 금액 금액 금액 "
    "공사 26 0 26 합계 19,103 8,000 19,103 수주잔고 19,103 백만원 "
    "고객과의 계약에서 생기는 수익 (단위: 천원) 구분 제품및상품 공사 임대 기타 합계 "
    "한 시점에 인식 743,187,912 - - - 743,187,912 "
    "기간에 걸쳐 인식 - 60,731,406 5,190,650 3,975,290 69,897,346"
)

FIXTURE_001530_2022 = (
    "(단위: 백만원) 품목 수주총액 기납품액 수주잔고 금액 금액 금액 "
    "공사 30,000 8,913 21,087 수주잔고 21,087 백만원 " + (" 설명" * 400) +
    "고객과의 계약에서 생기는 수익 (단위: 천원) 구분 공사 임대 합계 "
    "수익인식액 73,495,884 5,000,000 78,495,884 기간에 걸쳐 인식"
)

# 12. 정상 수주잔고 표가 앞선 회계정책 문구(계약에서 생기는 수익) 뒤에
# 이어지는 사례. USD는 원화 환산 불가이므로 raw 표 인식과 운영 채택을 분리한다.
FIXTURE_BACKLOG_AFTER_REVENUE_POLICY = (
    '기업회계기준서 제1115호 "고객과의 계약에서 생기는 수익"을 최초 적용하였다. '
    '(단위 : USD) 품목 수주일자 납기 수주총액 기납품액 수주잔고 '
    '수량 금액 수량 금액 수량 금액 품목A 2021년 - 6,557,760 - - - 6,557,760 '
    '합 계 - 7,034,602 - - - 7,034,602'
)


# ─── Tests ────────────────────────────────────────────────────────────────────

class TestNarrativeNumber:
    """서술형 역방향 숫자: 'N억원의 수주잔고를 보유'"""

    def test_extracts_value(self):
        m = _extract_backlog_raw(FIXTURE_NARRATIVE_NUMBER)
        assert m.backlog_confidence > 0, "서술형 역방향 숫자 추출 실패"
        # "68억원" → 6,800,000,000원
        assert abs(m.backlog_amount_krw - 6_800_000_000) < 1e6, (
            f"금액 불일치: {m.backlog_amount_krw}"
        )

    def test_unit(self):
        m = _extract_backlog_raw(FIXTURE_NARRATIVE_NUMBER)
        assert m.backlog_unit in ("억원", "원"), f"단위: {m.backlog_unit}"


class TestNoBacklogNarrative:
    """서술형 수주없음: confidence=0.85로 정상 반환"""

    def test_manage_not(self):
        m = _extract_backlog_raw(FIXTURE_NO_BACKLOG_MANAGE)
        assert m.backlog_confidence >= 0.8, (
            f"수주없음(관리하지않음) 미감지: confidence={m.backlog_confidence}"
        )
        assert m.backlog_amount == 0.0 or m.backlog_amount is None

    def test_hard_to_calculate(self):
        m = _extract_backlog_raw(FIXTURE_NO_BACKLOG_HARD)
        assert m.backlog_confidence >= 0.8, (
            f"수주없음(산출어려움) 미감지: confidence={m.backlog_confidence}"
        )


class TestUnitMixTable:
    """단위혼재 표 (수량/금액 쌍, 합계행 포함)"""

    def test_extracts_total_with_merge(self):
        m = _extract_backlog_raw(FIXTURE_UNIT_MIX_NO_TOTAL)
        assert m.backlog_confidence >= 0.5, (
            f"단위혼재 표 추출 실패: confidence={m.backlog_confidence}"
        )
        # 합계 "5.0억원" 또는 각 건 합산 3.9+0.7+0.4=5.0
        assert m.backlog_amount_krw is not None and m.backlog_amount_krw > 0


class TestIntangibleFalsePositive:
    """무형자산 명세의 '수주잔고' → false positive 차단"""

    def test_rejected(self):
        m = _extract_backlog_raw(FIXTURE_INTANGIBLE_FAKE)
        # 무형자산 문맥의 수주잔고는 BacklogMetric() 또는 confidence=0
        # (또는 매우 낮은 confidence)
        assert m.backlog_confidence < 0.5, (
            f"무형자산 수주잔고 false positive: confidence={m.backlog_confidence}, "
            f"amount={m.backlog_amount_krw}"
        )


class TestPerContractWithTotal:
    """건별표 + 합계행 → 합계 행 수주잔고 채택"""

    def test_extracts_total(self):
        m = _extract_backlog_raw(FIXTURE_PER_CONTRACT_WITH_TOTAL)
        assert m.backlog_confidence > 0, "건별표+합계행 추출 실패"
        # 합계 5,300,000천원 = 5,300,000,000원
        assert m.backlog_amount_krw is not None
        assert abs(m.backlog_amount_krw - 5_300_000_000) < 1e6, (
            f"금액 불일치: {m.backlog_amount_krw}"
        )


class TestTwoColTable:
    """2열 표 (수주금액|수주잔고) + 합계행"""

    def test_extracts_from_two_col(self):
        m = _extract_backlog_raw(FIXTURE_TWO_COL_TABLE)
        assert m.backlog_confidence >= 0.5, (
            f"2열표 추출 실패: confidence={m.backlog_confidence}"
        )
        # 합계 16,283,354천원 = 16,283,354,000원
        if m.backlog_amount_krw:
            assert abs(m.backlog_amount_krw - 16_283_354_000) < 1e6, (
                f"금액 불일치: {m.backlog_amount_krw}"
            )


class TestAmountOnlyTable:
    """금액열만 있는 표 (수량없음) + 합계행"""

    def test_extracts_total(self):
        m = _extract_backlog_raw(FIXTURE_AMOUNT_ONLY_TABLE)
        assert m.backlog_confidence > 0, "금액열만있는표 추출 실패"
        # 합계 758백만원 = 758,000,000원
        assert m.backlog_amount_krw is not None
        assert abs(m.backlog_amount_krw - 758_000_000) < 1e5, (
            f"금액 불일치: {m.backlog_amount_krw}"
        )


class TestIncrementalTable:
    """기초증감표 → 기말계약잔액 추출"""

    def test_extracts_end_balance(self):
        m = _extract_backlog_raw(FIXTURE_INCREMENTAL)
        assert m.backlog_confidence > 0, "기초증감표 추출 실패"
        # 첫 행 기말: 5,238,765천원 or 합계
        assert m.backlog_amount_krw is not None and m.backlog_amount_krw > 0


class Test001530RevenueTableExclusion:
    def test_2021_keeps_backlog_not_rental_revenue(self):
        m = _extract_backlog_raw(FIXTURE_001530_2021)
        assert m.backlog_amount_krw == 19_103_000_000
        assert m.backlog_amount_krw != 5_190_650_000

    def test_2022_keeps_backlog_not_revenue_recognition(self):
        m = _extract_backlog_raw(FIXTURE_001530_2022)
        assert m.backlog_amount_krw == 21_087_000_000
        assert m.backlog_amount_krw != 73_495_884_000


class TestBacklogAfterRevenuePolicy:
    def test_keeps_normal_backlog_table_out_of_revenue_filter(self):
        raw = _extract_backlog_raw(FIXTURE_BACKLOG_AFTER_REVENUE_POLICY)
        assert raw.backlog_amount_krw == 7_034_602

    def test_foreign_currency_remains_operational_policy_hold(self):
        metric = _extract_backlog(FIXTURE_BACKLOG_AFTER_REVENUE_POLICY)
        assert metric.backlog_amount_krw is None
