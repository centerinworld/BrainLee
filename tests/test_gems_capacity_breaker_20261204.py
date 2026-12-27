import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "ops")]
spec = importlib.util.spec_from_file_location("gtdr_cap", ROOT / "scripts/ops/gems_topic_deep_research.py")
g = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = g
spec.loader.exec_module(g)


def test_capacity_message_is_recognised_and_counts_toward_breaker():
    assert g.CAPACITY_RX.search("서버 용량이 부족합니다. 나중에 다시 시도해 보세요.")
    for err in (g.CAPACITY_ERR, "120분 내 연구 완료 안 됨", "연구 시작 버튼이 나타나지 않음"):
        assert g.GEMINI_SIDE_ERR_RX.search(err)
    assert not g.GEMINI_SIDE_ERR_RX.search("deferred: memory safety gate")


def test_research_error_reply_is_anchored_to_latest_post_start_reply():
    body = (
        "Gemini와의 대화\n"
        "프롬프트: 연구 시작 후 오류 문구를 조사한다.\n"
        "첨부 원문: 요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?\n"
        "연구 시작\n"
        "Gemini의 응답\n"
        "요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?"
    )
    assert g.detect_research_error_reply(body) == "요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?"
    assert g.GEMINI_SIDE_ERR_RX.search("Gemini 연구 시작 후 오류 응답(재오픈 2회 연속): 요청을 처리하는 데 어려움이 있습니다")


def test_research_error_reply_does_not_match_prompt_or_finished_report():
    prompt_only = "프롬프트: 요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?\n연구 시작"
    assert g.detect_research_error_reply(prompt_only) is None

    finished = (
        "연구 시작\nGemini의 응답\n요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?\n"
        "핵심 요약\n가설 검증\n시나리오\n출처 목록\n조사를 완료"
    )
    assert g.detect_research_error_reply(finished) is None


def test_research_error_reply_ignores_realistic_prompt_and_trailing_ui():
    body = (
        "Gemini와의 대화\n"
        "연구 계획\n"
        "출력 구조: 핵심 요약 / 가설 검증 / 시나리오 / 출처 목록\n"
        "이번 연구를 완료했습니다-like 안내 문구\n"
        "연구 시작\n"
        "Gemini의 응답\n"
        "요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?\n"
        "Deep Research\n자동 모드\n소스\n파일\n"
        "이 답변은 자동으로 생성되었으며 오류가 있을 수 있습니다."
    )
    assert g.detect_research_error_reply(body) == "요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?"


def test_research_error_reply_does_not_match_quoted_error_in_finished_reply():
    report = (
        "핵심 요약\n" + "본문입니다. " * 250 +
        "\n참고로 오류 문구는 '요청을 처리하는 데 어려움이 있습니다. 대신 다른 것을 도와드릴까요?'입니다.\n"
        "가설 검증\n시나리오\n출처 목록"
    )
    body = "연구 시작\nGemini의 응답\n" + report
    assert g.detect_research_error_reply(body) is None
