"""Regression tests for the domestic-stock consensus no-coverage state."""

from pathlib import Path

from routes import consensus


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, *args):
        class _Result:
            def __init__(self, rows):
                self.rows = rows

            def fetchall(self):
                return self.rows

        return _Result(self.rows)

    def close(self):
        pass


def test_consensus_api_marks_uncovered_stock(monkeypatch):
    monkeypatch.setattr(consensus, "_conn", lambda: _Conn([]))

    payload = consensus.get_consensus("999999", months=24, limit=200)

    assert payload["records"] == []
    assert payload["coverage"] is False


def test_frontend_uses_explicit_korean_empty_state():
    source = Path(__file__).parents[1].joinpath("frontend/src/App.jsx").read_text()

    assert "consensus?.coverage === false" in source
    assert "증권사 리포트 커버리지 없음(수집은 정상)" in source
