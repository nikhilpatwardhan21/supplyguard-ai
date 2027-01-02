from secrets import token_hex

import pytest

from app.hosted import validate


def test_personal_config(monkeypatch):
    for key in ("DEMO_PASSWORD", "POSTGRES_PASSWORD", "INITIAL_ADMIN_PASSWORD", "PGSSLMODE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PGDATABASE", "personal")
    monkeypatch.setenv("DB_HOST", "remote.example.com")
    for key in ("APP_PASSWORD", "SESSION_SECRET", "ANALYTICS_PASSWORD"):
        monkeypatch.setenv(key, token_hex(24))
    with pytest.raises(RuntimeError, match="verified TLS"):
        validate()
    monkeypatch.setenv("PGSSLMODE", "verify-full")
    validate()
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", token_hex(24))
    with pytest.raises(RuntimeError, match="setup credentials"):
        validate()
    monkeypatch.setenv("POSTGRES_PASSWORD", token_hex(24))
    validate()
    monkeypatch.setenv("DEMO_PASSWORD", token_hex(24))
    with pytest.raises(RuntimeError, match="demo credentials"):
        validate()
