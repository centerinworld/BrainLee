from scripts.review.build_field_verification_20261003 import fiscal_scope_sets, summarize_kpi_scope


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _Conn:
    def __init__(self):
        self.calls = 0

    def execute(self, sql):
        self.calls += 1
        if "fs_quirk:fiscal_month" in sql:
            return _Result([
                ("338100", "5"),
                ("005930", "12"),
                ("NULL01", None),
            ])
        if "entity_category" in sql:
            return _Result([("338100",)])
        if "stock_universe" in sql:
            return _Result([("338100",), ("950170",), ("005930",), ("NULL01",)])
        return _Result([])


def test_nondec_and_unknown_are_separate_from_reit():
    reit, nondec, unknown = fiscal_scope_sets(_Conn())
    assert "338100" in reit and "338100" in nondec
    assert "950170" not in nondec and "950170" not in reit and "950170" in unknown
    assert "005930" not in nondec and "005930" not in unknown
    assert "NULL01" in unknown and "NULL01" not in nondec


def test_null_fiscal_month_is_not_silently_treated_as_december():
    _, nondec, unknown = fiscal_scope_sets(_Conn())
    assert "NULL01" not in nondec
    assert "NULL01" in unknown


def _row(code, field="revenue", status="확정(2소스)"):
    return (code, 2026, 1, "CFS", field, 100, 100, 100, status)


def test_scope_excludes_nondec_from_both_denominator_and_numerator():
    reit, nondec, unknown = fiscal_scope_sets(_Conn())
    rows = [_row("338100"), _row("005930"), _row("NULL01", status="원인 조사")]
    scoped = [r for r in rows if r[0] not in (reit | nondec)]
    summary = summarize_kpi_scope(
        scoped, {"손익·재무상태": {"revenue"}}, {}, unknown_codes=unknown
    )["손익·재무상태"]
    assert summary["total_cells"] == 2
    assert summary["confirmed"] == 1
    assert summary["unknown_settlement_month"] == 1


def test_reit_and_nondec_filters_are_independent():
    reit, nondec, _ = fiscal_scope_sets(_Conn())
    assert "338100" in reit and "338100" in nondec
    assert "950170" not in reit and "950170" in {"950170"}  # non-DB-configured case is tested below
    assert "005930" not in reit and "005930" not in nondec


def test_950170_without_db_month_is_unknown_until_written():
    _, nondec, unknown = fiscal_scope_sets(_Conn())
    assert "950170" not in nondec
    assert "950170" in unknown


def test_area_balance_has_no_confirmed_residual_asymmetry():
    rows = [
        _row("005930", status="확정(2소스)"),
        _row("005931", status="원인 조사"),
        _row("005932", status="미확인(DB 없음)"),
    ]
    summary = summarize_kpi_scope(
        rows, {"손익·재무상태": {"revenue"}}, {("005931", 2026, 1, "CFS", "revenue"): "DART_013_NO_FILING"}
    )["손익·재무상태"]
    assert summary["total_cells"] == 3
    assert summary["confirmed"] + summary["actual_remaining"] + summary["explained_exception"] == summary["total_cells"]
