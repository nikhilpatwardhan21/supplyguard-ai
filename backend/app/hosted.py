"""Start the combined web image. Never import the API with setup credentials."""

import os
import sys

from argon2 import PasswordHasher
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import create_engine, text

from app.db import engine
from app.migrate import upgrade


def validate():
    if os.getenv("APP_ENV") != "production" or os.getenv("DEMO_PASSWORD"):
        raise RuntimeError("Use production settings without demo credentials")
    for key in ("DB_HOST", "PGDATABASE", "APP_PASSWORD", "ANALYTICS_PASSWORD", "SESSION_SECRET"):
        if not os.getenv(key):
            raise RuntimeError(f"Missing {key}")
    secrets = [os.environ[k] for k in ("APP_PASSWORD", "ANALYTICS_PASSWORD", "SESSION_SECRET")]
    if min(map(len, secrets)) < 32 or len(set(secrets)) != len(secrets):
        raise RuntimeError("Use separate random secrets of 32+ characters")
    if os.getenv("PGSSLMODE") != "verify-full" and os.environ["DB_HOST"] != "db":
        raise RuntimeError("Use verified TLS for a remote database")
    if os.getenv("INITIAL_ADMIN_PASSWORD") and not os.getenv("POSTGRES_PASSWORD"):
        raise RuntimeError("Remove setup credentials together")


def provision():
    """Initialise a dedicated, empty database. Restarts never change passwords."""
    upgrade()
    with engine(True).begin() as db:
        db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
        if db.scalar(text("SELECT EXISTS(SELECT 1 FROM users)")):
            return
        email = TypeAdapter(EmailStr).validate_python(os.environ["INITIAL_ADMIN_EMAIL"]).lower()
        password = os.environ["INITIAL_ADMIN_PASSWORD"]
        if not 20 <= len(password) <= 256 or password != password.strip():
            raise RuntimeError("Set a private initial admin password of 20 to 256 characters")
        org = db.scalar(text("INSERT INTO organisations(name) VALUES ('Personal') RETURNING id"))
        user = db.scalar(
            text(
                "INSERT INTO users(name,email,password_hash) "
                "VALUES ('Administrator',:email,:digest) RETURNING id"
            ),
            {"email": email, "digest": PasswordHasher().hash(password)},
        )
        db.execute(
            text(
                "INSERT INTO organisation_memberships(org_id,user_id,role) "
                "VALUES(:org,:user,'admin')"
            ),
            {"org": org, "user": user},
        )


def start():
    validate()
    if os.getenv("POSTGRES_PASSWORD"):
        provision()
    for key in ("POSTGRES_PASSWORD", "DB_OWNER", "INITIAL_ADMIN_PASSWORD", "INITIAL_ADMIN_EMAIL"):
        os.environ.pop(key, None)
    with engine().connect() as db:
        if not db.scalar(text("SELECT EXISTS(SELECT 1 FROM organisation_memberships)")):
            raise RuntimeError("Provision the private account before starting the service")
        if not db.scalar(text("SELECT 1 FROM pg_extension WHERE extname='vector'")):
            raise RuntimeError("Missing pgvector")
    reader = engine().url.set(username="sg_reader", password=os.environ["ANALYTICS_PASSWORD"])

    with create_engine(reader, connect_args={"connect_timeout": 12}).connect() as db:
        if db.scalar(text("SHOW transaction_read_only")) != "on":
            raise RuntimeError("Analytics role must be read-only")
        db.execute(text("SELECT 1 FROM analytics.product_quality LIMIT 0"))
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.web:app",
            "--host",
            "0.0.0.0",
            "--port",
            str(int(os.getenv("PORT", "8000"))),
            "--no-access-log",
        ],
    )


if __name__ == "__main__":
    start()
