from datetime import date, timedelta

from scripts.ops import us_basis_repair_crosscheck as x


def _rows(n=60, px=10.0, start="2024-01-01", f=1.0, step_at=None, step=1.0):
    d0 = date.fromisoformat(start)
    out = []
    for i in range(n):
        p = px * (step if step_at is not None and i >= step_at else 1.0) * f
        out.append(((d0 + timedelta(days=i)).isoformat(), p, p * 1.01, p * 0.99, p, 1000.0))
    return out


def _stored(rows, f=1.0):
    return {r[0]: r[4] * f for r in rows}


def test_stored_ok_when_matches_tiingo_but_yahoo_is_off():
    t = _rows()
    y = _rows(f=16.0)           # yahoo missed a reverse split adjustment
    r = x.classify("A", _stored(t), y, t)
    assert r["decision"] == "stored_ok_yahoo_off"


def test_replace_consensus_when_yahoo_equals_tiingo_and_jump_confirmed():
    t = _rows(step_at=30, step=0.5)      # real -50% move, both sources agree
    y = _rows(step_at=30, step=0.5)
    stored = _stored(t, 6.0)             # our stored basis is different
    r = x.classify("B", stored, y, t)
    assert r["decision"] == "replace_consensus", r


def test_manual_when_jump_not_in_tiingo():
    t = _rows()
    y = _rows(step_at=30, step=0.5)      # yahoo-only jump
    stored = _stored(t, 6.0)
    r = x.classify("C", stored, y, t)
    assert r["decision"] == "manual"


def test_manual_without_tiingo():
    assert x.classify("D", _stored(_rows()), _rows(), [])["decision"] == "manual"


def test_ignore_split_like_flag_in_planner():
    from scripts.ops import us_basis_repair_plan as p
    y = _rows(step_at=30, step=0.5)
    st = [(d, c * 6) for d, c in _stored(y).items()]
    assert p.plan_ticker("E", st, y)["decision"] == "manual_invalid"
    assert p.plan_ticker("E", st, y, ignore_split_like=True)["decision"] == "replace_full"


def test_partial_tiingo_coverage_is_manual():
    t = _rows(step_at=30, step=0.5)
    y = _rows(step_at=30, step=0.5)
    r = x.classify("F", _stored(t, 6.0), y, t[:35])   # tiingo covers only part of yahoo's rows
    assert r["decision"] == "manual" and "coverage" in r["reason"]


def test_ohl_disagreement_is_manual():
    t = _rows(step_at=30, step=0.5)
    y = [(d, o * 1.2, h * 1.2, l * 1.2, c, v) for d, o, h, l, c, v in _rows(step_at=30, step=0.5)]  # closes equal, OHL off
    r = x.classify("G", _stored(t, 6.0), y, t)
    assert r["decision"] == "manual" and "OHL" in r["reason"]


def test_cache_provenance_and_tamper(tmp_path, monkeypatch):
    import json, time
    monkeypatch.setattr(x, "CACHE", tmp_path)
    rows = _rows(5)
    (tmp_path / "AAA.json").write_text(json.dumps({"ticker": "AAA", "fetched_at": time.time(),
                                                   "rows_sha256": x.rows_sha256(rows), "rows": rows}))
    assert x.load_cache("AAA")[0] == [tuple(r) for r in rows]
    data = json.loads((tmp_path / "AAA.json").read_text())
    data["rows"][0][4] = 999.0
    (tmp_path / "AAA.json").write_text(json.dumps(data))
    assert x.load_cache("AAA") is None            # tampered -> treated as missing
    assert x.load_cache("NOPE") is None


def test_consensus_requires_matching_decision(monkeypatch, tmp_path):
    from scripts.ops import us_basis_repair_apply as a
    csvp = tmp_path / "p.csv"
    csvp.write_text("ticker,decision\nAAA,replace_consensus\n")
    monkeypatch.setattr("sys.argv", ["x", "--plan-csv", str(csvp), "--consensus"])
    assert a.main() == 2


def test_missing_stored_date_in_tiingo_is_manual():
    t = _rows(100, step_at=50, step=0.5)
    y = _rows(100, step_at=50, step=0.5)
    stored = _stored(t, 6.0)
    r = x.classify("H", stored, y, t[:70] + t[71:])   # tiingo lacks one date that stored+yahoo have (99/100)
    assert r["decision"] == "manual" and "stored dates" in r["reason"]


def test_future_dated_or_bad_cache_is_not_fresh(tmp_path, monkeypatch):
    import json, time
    assert x.cache_fresh(time.time() - 10)
    assert not x.cache_fresh(time.time() + 3600)
    assert not x.cache_fresh(time.time() - 3 * 86400)
    assert not x.cache_fresh("abc") and not x.cache_fresh(None)
    monkeypatch.setattr(x, "CACHE", tmp_path)
    (tmp_path / "B.json").write_text("{not json")
    assert x.load_cache("B") is None
    (tmp_path / "C.json").write_text(json.dumps({"rows": [[1]], "fetched_at": "x"}))
    assert x.load_cache("C") is None


def test_decision_consensus_requires_consensus_flag(monkeypatch, tmp_path):
    from scripts.ops import us_basis_repair_apply as a
    csvp = tmp_path / "p.csv"
    csvp.write_text("ticker,decision\nAAA,replace_consensus\n")
    monkeypatch.setattr("sys.argv", ["x", "--plan-csv", str(csvp), "--decision", "replace_consensus"])
    assert a.main() == 2
