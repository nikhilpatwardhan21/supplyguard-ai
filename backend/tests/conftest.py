"""Integration tests against a fresh, uniquely named local database."""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db import engine
from app.migrate import upgrade
from app.seed import seed


@pytest.fixture(scope="session")
def api():
    assert (
        os.environ["DB_HOST"] in {"127.0.0.1", "localhost"}
        and os.environ["APP_ENV"] == "development"
    )
    name = "sgtest_" + uuid.uuid4().hex
    admin = engine(True)
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as master:
        master.exec_driver_sql("CREATE DATABASE " + name)
        try:
            with pytest.MonkeyPatch.context() as mp:
                mp.setenv("PGDATABASE", name)
                upgrade()
                upgrade()
                seed()
                seed()
                from app.main import app, database

                assert database.url.database == name
                yield app
                database.dispose()
        finally:
            master.exec_driver_sql("DROP DATABASE " + name + " WITH (FORCE)")


def login(api, role="admin", org="north"):
    c = TestClient(api, headers={"X-SupplyGuard": "web"})
    result = c.post(
        "/api/v1/auth/login",
        json={"email": f"{role}@{org}.example.com", "password": os.environ["DEMO_PASSWORD"]},
    )
    assert result.status_code == 200
    assert "httponly" in result.headers["set-cookie"].lower()
    assert result.json()["role"] == role
    c.headers["x-csrf-token"] = result.json()["csrf"]
    return c
