from scripts.ops.claude_codex_run import refusals, results

GOOD = "- [ ] ZZ fix | 산출: 코드 | 효과: ETF screen publishes again | 입력: 없음 | 차단: 없음\n"


def test_complete_line_passes():
    assert refusals(GOOD, "ZZ", 0) == []


def test_investigation_only_missing_input_and_blocker_are_refused():
    line = "- [ ] ZZ trace | 산출: 조사 | 효과: ETF screen publishes again | 입력: no/such/manifest.json | 차단: XBRL write approval\n"
    problems = " ".join(refusals(line, "ZZ", 0))
    assert "산출" in problems and "no/such/manifest.json" in problems and "차단" in problems


def test_legacy_line_without_fields_is_refused():
    assert len(refusals("- [ ] ZZ look at the backlog\n", "ZZ", 0)) >= 4


def test_three_dead_ends_trip_the_breaker():
    dead = "- [x] A done | 결과: 무산\n" * 3
    assert any("무산" in p for p in refusals(dead + GOOD, "ZZ", 0))
    assert refusals(dead + "- [x] B done | 결과: 코드\n" + GOOD, "ZZ", 0) == []
    assert results(dead) == ["무산"] * 3


def test_running_cap():
    assert refusals(GOOD, "ZZ", 3)
