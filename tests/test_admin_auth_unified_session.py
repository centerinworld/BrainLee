from http.cookies import SimpleCookie

import security_gate as sg
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.admin_auth import router as admin_router
from routes.portfolio_access import router as legacy_router


def _client():
    app = FastAPI()
    app.include_router(admin_router, prefix="/api/admin-auth")
    app.include_router(legacy_router, prefix="/api/portfolio-access")
    return TestClient(app, base_url="https://testserver")


def _cookies(headers):
    parsed = SimpleCookie()
    for value in headers:
        parsed.load(value)
    return {key: morsel.value for key, morsel in parsed.items()}


def test_login_issues_both_sessions_with_admin_ttl(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", sg.hash_admin_password("test-password"))
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    response = _client().post("/api/admin-auth/login", json={"password": "test-password"})
    assert response.status_code == 200
    assert response.json()["expires_in"] == sg.ADMIN_TTL_SECONDS
    cookies = _cookies(response.headers.get_list("set-cookie"))
    assert sg.valid_admin_cookie(cookies[sg.ADMIN_COOKIE])
    assert sg.valid_invest_cookie(cookies[sg.INVEST_COOKIE])
    assert f"Max-Age={sg.ADMIN_TTL_SECONDS}" in response.headers["set-cookie"]


def test_invest_unlock_issues_both_sessions_with_admin_ttl(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", sg.hash_admin_password("test-password"))
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    response = _client().post("/api/admin-auth/invest-unlock", json={"password": "test-password"})
    assert response.status_code == 200
    assert response.json()["expires_in"] == sg.ADMIN_TTL_SECONDS
    cookies = _cookies(response.headers.get_list("set-cookie"))
    assert sg.valid_admin_cookie(cookies[sg.ADMIN_COOKIE])
    assert sg.valid_invest_cookie(cookies[sg.INVEST_COOKIE])


def test_logout_clears_both_sessions(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", sg.hash_admin_password("test-password"))
    client = _client()
    client.post("/api/admin-auth/login", json={"password": "test-password"})
    response = client.post("/api/admin-auth/logout")
    assert response.status_code == 200
    header = response.headers["set-cookie"]
    assert f'{sg.ADMIN_COOKIE}="";' in header
    assert f'{sg.INVEST_COOKIE}="";' in header


def test_legacy_portfolio_access_is_gone(monkeypatch):
    monkeypatch.setenv("PORTFOLIO_VIEW_PASSWORD", "must-not-be-used")
    client = _client()
    for method, path in (("post", "login"), ("get", "status"), ("post", "logout")):
        assert getattr(client, method)(f"/api/portfolio-access/{path}").status_code == 410
