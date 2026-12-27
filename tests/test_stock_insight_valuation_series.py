from routes.tenbagger import _derive_quarterly_valuation_points


def _fin(year, quarter, eps, bps):
    return {"year": year, "quarter": quarter, "eps": eps, "bps": bps}


def _prices(*dates):
    return [{"date": day, "close": close} for day, close in dates]


def test_derives_quarterly_pbr_and_ttm_per_from_existing_rows():
    financial = [_fin(2024, q, 10, 100) for q in range(1, 5)]
    financial += [_fin(2025, q, 12, 120) for q in range(1, 3)]
    prices = _prices(
        ("2024-03-29", 110), ("2024-06-28", 120),
        ("2024-09-30", 130), ("2024-12-30", 140),
        ("2025-03-31", 150), ("2025-06-30", 160),
    )

    rows = _derive_quarterly_valuation_points(financial, prices, limit=20)

    assert len(rows) == 6
    assert rows[0]["year"] == 2024 and rows[0]["quarter"] == 1
    assert rows[0]["pbr"] == 1.1 and rows[0]["per"] is None
    assert rows[3]["per"] == 3.5  # 140 / (10 + 10 + 10 + 10)
    assert all(row["is_derived"] is True for row in rows)
    assert all(row["valuation_source"].startswith("financial_data_") for row in rows)


def test_missing_quarter_breaks_ttm_but_keeps_available_pbr():
    financial = [
        _fin(2024, 1, 10, 100), _fin(2024, 2, 10, 100),
        _fin(2024, 4, 10, 100), _fin(2025, 1, 10, 100),
    ]
    prices = _prices(("2024-03-29", 100), ("2024-06-28", 100),
                     ("2024-12-30", 100), ("2025-03-31", 100))

    rows = _derive_quarterly_valuation_points(financial, prices)

    assert [(r["year"], r["quarter"]) for r in rows] == [
        (2024, 1), (2024, 2), (2024, 4), (2025, 1)
    ]
    assert all(row["per"] is None for row in rows)
    assert all(row["pbr"] == 1.0 for row in rows)


def test_last_close_on_or_before_quarter_end_and_legacy_fallback():
    financial = [_fin(2025, 4, None, 100)]
    prices = _prices(("2025-12-29", 200), ("2026-01-02", 999))
    legacy = [{
        "year": 2024, "quarter": 4, "close_price": 80,
        "eps": 20, "bps": 40, "per": 4, "pbr": 2,
        "market_cap_억": 1,
    }]

    rows = _derive_quarterly_valuation_points(financial, prices, legacy)

    assert rows[0]["close_price"] == 80
    assert rows[0]["is_derived"] is False
    assert rows[1]["close_price"] == 200
    assert rows[1]["pbr"] == 2.0 and rows[1]["is_derived"] is True

