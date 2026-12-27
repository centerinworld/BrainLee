import pytest
if __import__("os").environ.get("POSTGRES_DATABASE_URL", "").endswith("collection-only"):
    pytest.skip("PostgreSQL host is unavailable in this clean clone", allow_module_level=True)
from fastapi.testclient import TestClient

from main import app


@pytest.mark.parametrize(
    "code,kind,report_type",
    [
        ("005930", "annual", "CFS"),
        ("005930", "annual", "OFS"),
        ("005930", "quarter", "CFS"),
        ("005930", "quarter", "OFS"),
        ("950220", "quarter", "CFS"),
        ("024890", "annual", "CFS"),
        ("024890", "quarter", "CFS"),
    ],
)
def test_cashflow_endpoint_uses_postgres_boolean_and_returns_data(code, kind, report_type):
    response = TestClient(app).get(
        f"/api/dashboard/cashflow/{code}",
        params={"type": kind, "report_type": report_type},
    )
    assert response.status_code == 200, response.text[:500]
    assert isinstance(response.json(), list)
    assert response.json(), f"no cash-flow rows for {code} {kind} {report_type}"
