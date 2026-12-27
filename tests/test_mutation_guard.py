from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
import os
import subprocess
import sys

from routes._guard import require_mutation_guard


def _app():
    app = FastAPI()
    app.router.dependencies.append(Depends(require_mutation_guard))

    @app.post("/mutate")
    def mutate():
        return {"ok": True}

    @app.get("/read")
    def read():
        return {"ok": True}

    return app


def test_loopback_allowed_without_owner_token(monkeypatch):
    monkeypatch.delenv("OWNER_API_TOKEN", raising=False)
    client = TestClient(_app(), client=("127.0.0.1", 1234))
    assert client.post("/mutate").status_code == 200


def test_remote_denied_without_owner_token(monkeypatch):
    monkeypatch.delenv("OWNER_API_TOKEN", raising=False)
    client = TestClient(_app(), client=("203.0.113.10", 1234))
    assert client.post("/mutate").status_code == 403


def test_remote_requires_and_accepts_owner_token(monkeypatch):
    monkeypatch.setenv("OWNER_API_TOKEN", "owner-secret")
    client = TestClient(_app(), client=("203.0.113.10", 1234))
    assert client.post("/mutate").status_code == 403
    assert client.post("/mutate", headers={"X-Owner-Token": "wrong"}).status_code == 403
    assert client.post("/mutate", headers={"X-Owner-Token": "owner-secret"}).status_code == 200


def test_reads_are_unchanged(monkeypatch):
    monkeypatch.setenv("OWNER_API_TOKEN", "owner-secret")
    client = TestClient(_app(), client=("203.0.113.10", 1234))
    assert client.get("/read").status_code == 200


def test_entrypoint_loads_without_eager_db_init(tmp_path):
    env = os.environ.copy()
    env.update(
        {
            "POSTGRES_DATABASE_URL": "postgresql+psycopg://none:none@127.0.0.1:1/none",
            "RUNTIME_SKIP_DB_INIT": "1",
            "DART_API_KEY": "test",
            "KIS_APP_KEY": "test",
            "KIS_APP_SECRET": "test",
            "KIS_ACCOUNT_NO": "test",
            "TELEGRAM_API_ID": "test",
            "TELEGRAM_API_HASH": "test",
            "TELEGRAM_PHONE": "test",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import main; assert main.app.title"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert "sqlalchemy.exc.OperationalError" not in result.stderr
    assert "backtest_strategies.rank_accumulation" in result.stderr
