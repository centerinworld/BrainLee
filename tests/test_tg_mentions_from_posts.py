from scripts.ops import tg_mentions_from_posts as t


def test_name_index_filters_short_generic_and_counts_once_per_post():
    pat, names = t.build_name_index([("삼성전자", "KOSPI"), ("SK하이닉스", "KOSPI"), ("LG", "KOSPI"), ("건설", "KOSPI"),
                                     ("알테오젠", "KOSDAQ"), ("", "KOSPI"), ("12345", "KOSPI"),
                                     ("대신증권", "KOSPI"), ("미래에셋증권", "KOSPI"), ("키움증권", "KOSPI")])
    assert set(names) == {"삼성전자", "SK하이닉스", "알테오젠"}      # 증권사 이름은 소음이라 제외
    posts = [("2026-11-20", "삼성전자 삼성전자 실적 좋다, SK하이닉스도"), ("2026-11-20", "삼성전자 HBM"),
             ("2026-11-19", "알테오젠 급등"), ("2026-11-19", None), ("2026-11-19", "관련 없음")]
    c = t.count_mentions(posts, pat, names)
    assert c["2026-11-20"]["삼성전자"] == 2 and c["2026-11-20"]["SK하이닉스"] == 1   # 같은 글 두 번 언급은 1회
    assert c["2026-11-19"]["알테오젠"] == 1 and "건설" not in c["2026-11-19"]


def test_longest_name_wins_and_empty_universe_safe():
    pat, names = t.build_name_index([("삼성전기", "KOSPI"), ("삼성전자우", "KOSPI"), ("삼성전자", "KOSPI")])
    assert t.count_mentions([("2026-11-20", "삼성전자우 상승")], pat, names)["2026-11-20"] == {"삼성전자우": 1}
    assert t.count_mentions([("d", "x")], *t.build_name_index([])) == {}
