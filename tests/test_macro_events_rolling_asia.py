from datetime import date

from collectors import global_macro_event_collector as c


def test_asia_rolling_events_are_estimated_and_in_window():
    today = date(2026, 11, 25)
    rows = c.rolling_estimated_events(today)
    asia = [r for r in rows if r[2] in ("KR", "CN")]
    assert asia, "KR/CN estimated cadence must be generated"
    for day, _t, country, name, code, imp, source in asia:
        assert source.startswith("estimated_"), source
        assert "(예상" in name
        assert today <= date.fromisoformat(day) <= date(2027, 5, 27)
        assert date.fromisoformat(day).weekday() < 5 or source == "estimated_nbs_pmi"
    names = " ".join(r[3] for r in asia)
    assert "기준금리" in names and "PMI" in names and "수출" in names and "소비자물가" in names
    assert len({(r[0], r[3]) for r in rows}) == len(rows)  # idempotent keys: no duplicates
