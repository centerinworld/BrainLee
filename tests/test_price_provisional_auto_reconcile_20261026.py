import importlib.util
from pathlib import Path

PATH = Path(__file__).parents[1] / "scripts/review/apply_price_provisional_close_krx_20261026.py"
spec = importlib.util.spec_from_file_location("provisional_reconcile_20261026", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FakeResult:
    def __init__(self, rows=(), rowcount=0):
        self._rows = list(rows)
        self.rowcount = rowcount

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConn:
    def __init__(self, rows, cleared=0):
        self.rows = rows
        self.cleared = cleared
        self.calls = []
        self.select_count = 0

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if sql.lstrip().startswith("SELECT"):
            self.select_count += 1
            # The second SELECT is the raw-only candidate query.  Keep this
            # fixture focused on the public official path.
            if self.select_count == 2:
                return FakeResult([])
            return FakeResult(self.rows)
        return FakeResult(rowcount=self.cleared)


def source_row(old=(100, 110, 90, 105, 10), new=(101, 111, 91, 106, 11)):
    return ("005930", "2026-10-26", *old, *new)


def test_official_row_replaces_provisional_and_clears_marker(monkeypatch):
    conn = FakeConn([source_row()], cleared=1)
    seen = {}
    monkeypatch.setattr(mod, "apply_rows", lambda c, rows, ref: seen.update(rows=rows, ref=ref) or {"changed": 1})
    result = mod.reconcile_provisional_rows(conn, "2026-10-26")
    assert len(seen["rows"]) == 1
    assert seen["ref"] == mod.AUTO_POLICY_REF
    assert result["markers_cleared"] == 1


def test_without_official_row_marker_is_kept(monkeypatch):
    conn = FakeConn([], cleared=0)
    monkeypatch.setattr(mod, "apply_rows", lambda *args: {"changed": 0})
    result = mod.reconcile_provisional_rows(conn, "2026-10-26")
    assert result["planned"] == 0
    assert result["markers_cleared"] == 0


def test_rerun_equal_official_row_is_zero_change(monkeypatch):
    conn = FakeConn([source_row(old=(100, 110, 90, 105, 10), new=(100, 110, 90, 105, 10))], cleared=0)
    seen = {}
    monkeypatch.setattr(mod, "apply_rows", lambda c, rows, ref: seen.update(rows=rows) or {"changed": 0})
    result = mod.reconcile_provisional_rows(conn, "2026-10-26")
    assert seen["rows"] == []
    assert result["changed"] == 0
    assert result["markers_cleared"] == 0


def test_without_day_scans_all_official_dates(monkeypatch):
    conn = FakeConn([source_row()], cleared=1)
    seen = {}
    monkeypatch.setattr(mod, "apply_rows", lambda c, rows, ref: seen.update(rows=rows) or {"changed": 1})
    result = mod.reconcile_provisional_rows(conn, None)
    assert len(seen["rows"]) == 1
    assert result["markers_cleared"] == 1


def test_apply_rows_isolates_one_readback_failure_and_continues(monkeypatch, tmp_path):
    class RowConn:
        def __init__(self):
            self.updated = []
            self.failures = []

        def execute(self, sql, params=()):
            normalized = " ".join(sql.split()).lower()
            if normalized.startswith("select open,high,low,close,volume from price_history"):
                code = params[0]
                if code == "BAD001" and "where" in normalized:
                    return FakeResult([(100, 110, 90, 105, 10)])
                if code == "GOOD01":
                    return FakeResult([(101, 111, 91, 106, 11)] if code in self.updated else [(100, 110, 90, 105, 10)])
                return FakeResult([])
            if normalized.startswith("update price_history"):
                code = params[-2]
                if code == "BAD001":
                    raise RuntimeError("injected readback/write failure")
                self.updated.append(code)
                return FakeResult(rowcount=1)
            return FakeResult(rowcount=1)

    conn = RowConn()
    artifact = tmp_path / "failures.json"
    monkeypatch.setattr(mod, "_record_reconcile_failures", lambda failures: artifact.write_text(__import__("json").dumps(failures)) or str(artifact))
    rows = [
        {"stock_code": "BAD001", "date": "2026-10-28", "old": [100, 110, 90, 105, 10],
         "new": [101, 111, 91, 106, 11], "fields": ["close"]},
        {"stock_code": "GOOD01", "date": "2026-10-28", "old": [100, 110, 90, 105, 10],
         "new": [101, 111, 91, 106, 11], "fields": ["close"]},
    ]
    result = mod.apply_rows(conn, rows, mod.AUTO_POLICY_REF)
    assert conn.updated == ["GOOD01"]
    assert result["changed"] == 1
    assert result["reconcile_failures"] == 1
    assert artifact.exists()
