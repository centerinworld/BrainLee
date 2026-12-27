import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ops"))

import gems_topic_deep_research as g  # noqa: E402


def cand(name, score, mtime=1.0):
    return {"file_name": name, "match_score": score, "mtime": mtime}


class SourceScoringTests(unittest.TestCase):
    def test_generic_market_reports_are_excluded(self):
        # v1에서 조선 연구에 섞였던 시황·전략 리포트
        self.assertEqual(g.score_source("ship_lng", "주식시장_전략_시황_한지영_10_22,_숫자가_잘_나와도,_시장의_눈치_키움증권_261022.pdf"), 0)
        self.assertEqual(g.score_source("ship_lng", "투자_Conviction_Call_Panic과_Survival_최악을_알면_최선이_보인다_유안타증권_261019.pdf"), 0)

    def test_industry_prefix_and_company_score(self):
        self.assertGreater(g.score_source("ship_lng", "조선_최광식_다올_선박_한국_LNG선_6척_수주,_Alaska_다올투자증권_261005.pdf"), 0)
        self.assertGreater(g.score_source("ship_lng", "한화오션_특수선_수주를_기대해보자_DB금융투자_261016.pdf"), 0)

    def test_metadata_code_alone_does_not_qualify(self):
        # report_files에 ISC 코드가 잘못 붙은 조선 리포트
        self.assertEqual(g.score_source("semiconductor", "조선_최광식_다올_선박_중국_MISC_LNG선,_Maersk_컨선_다올투자증권_261025.pdf",
                                        "095340", {"095340"}), 0)

    def test_ascii_company_needs_word_boundary(self):
        self.assertFalse(g.has_company("조선_중국_MISC_LNG선", "ISC"))
        self.assertTrue(g.has_company("반도체_ISC_테스트소켓", "ISC"))
        self.assertTrue(g.has_company("삼성전자_HBM", "삼성전자"))


class DiversityTests(unittest.TestCase):
    def test_same_broker_same_companies_is_one_report(self):
        picked = g.select_diverse([cand("한화오션_특수선_수주를_기대해보자_DB금융투자_261016.pdf", 90, 2),
                                   cand("한화오션_특수선_수주를_기대해보자_DB증권_20261016.pdf", 90, 1)], 8, "ship_lng")
        self.assertEqual(len(picked), 1)

    def test_lead_company_cap(self):
        names = ["삼성전자_A_키움증권.pdf", "기업_삼성전자_B_하나증권.pdf", "삼성전자_C_BNK투자증권.pdf", "반도체_D_메리츠증권.pdf"]
        picked = g.select_diverse([cand(n, 100 - i) for i, n in enumerate(names)], 8, "semiconductor")
        self.assertEqual([p["file_name"] for p in picked], [names[0], names[1], names[3]])


class ReportAndLedgerTests(unittest.TestCase):
    def test_clean_report_strips_ui_and_thinking(self):
        raw = "Gemini와의 대화\n프롬프트 원문...\n연구 시작\n조선업 문서\n목차\n공유 및 내보내기\n만들기\n본문 제목\n1. 결론\n내용\n사고 과정\n중간 생각"
        self.assertEqual(g.clean_report_text(raw), "본문 제목\n1. 결론\n내용")

    def test_clean_report_strips_gemini_source_trailer(self):
        report = (
            "부동산 리츠 누적 리서치 노트\n"
            "0. 핵심 요약 5줄\n본문의 출처 설명 문장입니다.\n"
            "1. 직전 가설 검증표\n가설 검증 내용입니다.\n"
            "7. 시나리오\n기준 시나리오입니다.\n"
            "9. 출처 목록\n보고서에서 사용된 소스에 대한 본문 설명은 잘리지 않아야 합니다.\n"
            "보고서에서 사용된 소스\n"
            "사이트 제목\n새 창에서 열기\n" * 4
            + "찾았지만 사용되지 않은 소스\n미사용 사이트\n새 창에서 열기\n"
            + "사고 과정\n최대 30분 정도 소요될 수 있습니다."
        )
        cleaned = g.clean_report_text(report)
        self.assertIn("9. 출처 목록", cleaned)
        self.assertIn("본문 설명은 잘리지 않아야 합니다.", cleaned)
        self.assertNotIn("새 창에서 열기", cleaned)
        self.assertNotIn("최대 30분 정도 소요", cleaned)

    def test_clean_report_does_not_cut_before_required_marker(self):
        raw = "본문\n보고서에서 사용된 소스\n7. 시나리오\n후속 본문\n9. 출처 목록\n출처"
        self.assertEqual(g.clean_report_text(raw), raw)

    def test_clean_report_requires_standalone_trailer_line(self):
        raw = "본문\n이 문장에는 보고서에서 사용된 소스가 언급됩니다.\n후속 본문"
        self.assertEqual(g.clean_report_text(raw), raw)

    def test_parse_ledger_from_code_block(self):
        text = '설명\n```json\n{"summary": "s", "theses": [{"id": "T1", "claim": "c"}]}\n```'
        self.assertEqual(g.parse_ledger(text)["theses"][0]["id"], "T1")

    def test_parse_ledger_rejects_non_ledger(self):
        self.assertIsNone(g.parse_ledger("JSON 없음"))
        self.assertIsNone(g.parse_ledger('{"summary": "theses 없음"}'))

    def test_previous_block_prefers_ledger_over_report_tail(self):
        led = json.dumps({"theses": [{"id": "T1", "claim": "가설"}], "noise": "x"}, ensure_ascii=False)
        out = g.ledger_for_prompt(led, "직전 보고서")
        self.assertIn("가설", out)
        self.assertNotIn("noise", out)
        self.assertTrue(g.ledger_for_prompt(None, "결론부" + "x" * 9000).startswith("(가설 원장 없음"))

    def test_prompt_requires_web_verification_and_questions(self):
        prompt = g.build_prompt("ship_lng", [{"file_name": "조선_a.pdf", "date": "2026-10-25"}], "[내부 검증 데이터]", "(첫 연구)")
        self.assertIn("1차 자료", prompt)
        self.assertIn("Q5.", prompt)
        self.assertIn("[내부 검증 데이터]", prompt)
        self.assertNotIn("문서에 없는 사실은 추측하지 말고", prompt)


class ReportGuardTests(unittest.TestCase):
    def test_source_list_panel_is_not_report(self):
        panel = "한국 반도체 섹터 심층 분석\n웹사이트 68개 조사 완료\n" + "trendforce.com\nDRAM Price Trends\n새 창에서 열기\n" * 60
        self.assertFalse(g.is_report_text(panel))

    def test_report_with_trailing_source_list_passes(self):
        report = "반도체 산업 누적 리서치 노트\n0. 핵심 요약 5줄\n" + "본문 문장입니다. " * 300 + "\n9. 출처 목록\n" + "thelec.net\n기사 제목\n새 창에서 열기\n" * 40
        self.assertTrue(g.is_report_text(report))

    def test_real_report_passes(self):
        report = "누적 투자 연구 보고서: 반도체\n1. 결론\n" + "본문 문장입니다. " * 300
        self.assertTrue(g.is_report_text(report))

    def test_chat_transcript_is_not_report(self):
        # 2026-10-27 run 14: 패널 대신 대화 화면 전체가 저장됨(프롬프트 되풀이 + 연구 계획 + 완료 안내)
        chat = ("Gemini와의 대화\nPDF\n20261001_반도체.pdf\n말씀하신 내용 [반도체·HBM·파운드리] 산업에 대한 누적 리서치 노트를\n"
                "[조사 방법 — 반드시 지킬 것]\n" + "1) 첨부한 증권사 리포트... " * 100 +
                "\nGemini의 응답\n연구 계획을 짜봤어요.\nI've completed your research.")
        self.assertFalse(g.is_report_text(chat))

    def test_report_js_has_no_page_wide_fallback(self):
        self.assertNotIn('[class*="immersive"]', g.REPORT_JS)
        self.assertNotIn("message-content", g.REPORT_JS)

    def test_writing_state_detected(self):
        self.assertTrue(g.WRITING_RX.search("한국 반도체 섹터 심층 분석\n보고서 작성 중..."))


if __name__ == "__main__":
    unittest.main()


def test_report_is_final_rejects_progress_panel():
    import importlib.util, sys
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("gtdr", Path(__file__).resolve().parents[1] / "scripts" / "ops" / "gems_topic_deep_research.py")
    m = importlib.util.module_from_spec(spec); sys.modules["gtdr"] = m; spec.loader.exec_module(m)
    progress = "생각하는 과정 표시\n...\n최종 보고서를 완성하는 데 최대 30분 정도 소요될 수 있습니다."
    assert not m.report_is_final(progress)
    assert m.report_is_final("0. 핵심 요약 5줄\n...\n1. 직전 가설 검증표\n")
