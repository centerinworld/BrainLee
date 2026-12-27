import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient

from route_access_counter import RouteAccessMiddleware


def test_counts_matched_routes_and_skips_static_and_options(tmp_path):
    app = FastAPI()

    @app.get("/items/{item_id}")
    async def item(item_id: str):
        return {"item_id": item_id}

    counter = RouteAccessMiddleware(app, db_path=tmp_path / "route_access.db", flush_interval=3600)
    wrapped = counter

    with TestClient(wrapped) as client:
        assert client.get("/items/one").status_code == 200
        assert client.get("/items/two").status_code == 200
        assert client.options("/items/one").status_code in (200, 405)
        assert client.get("/static/missing").status_code == 404
        counter.flush()
        assert client.get("/items/three").status_code == 200
        counter.flush()

    counter.close()

    with sqlite3.connect(tmp_path / "route_access.db") as conn:
        row = conn.execute(
            "SELECT method, path, hits, last_seen FROM route_access_daily"
        ).fetchone()
    assert row[0] == "GET"
    assert row[1] == "/items/{item_id}"
    assert row[2] == 3
    assert row[3].endswith("+00:00")

