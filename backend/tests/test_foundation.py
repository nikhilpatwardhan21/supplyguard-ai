"""Integration tests against a fresh, uniquely named local database."""

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import engine
from app.migrate import upgrade
from app.seed import seed


@pytest.fixture(scope="module")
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


auth = "/api/v1/auth/"
sources = "/api/v1/sources"
members = "/api/v1/members"


def test_health_and_unauthenticated(api):
    c = TestClient(api)
    assert c.get("/api/v1/health").json()["pgvector"]
    for path in (auth + "me", sources, members):
        assert c.get(path).status_code == 401
    data = {"email": "admin@north.example.com", "password": "wrong"}
    assert c.post(auth + "login", json=data).status_code == 403
    assert c.post(auth + "login", json=data, headers={"X-SupplyGuard": "web"}).status_code == 401


def test_rotation_logout_and_csrf(api):
    c = login(api)
    token = c.cookies["sg_session"]
    assert c.post(auth + "logout", headers={"x-csrf-token": "bad"}).status_code == 403
    new = c.post(auth + "refresh")
    assert new.status_code == 200 and c.cookies["sg_session"] != token
    assert TestClient(api, cookies={"sg_session": token}).get(auth + "me").status_code == 401
    c.headers["x-csrf-token"] = new.json()["csrf"]
    assert c.post(auth + "logout").status_code == 200
    assert c.get(auth + "me").status_code == 401


def test_expired(api):
    c = login(api)
    with engine(True).begin() as db:
        db.exec_driver_sql("UPDATE sessions SET expires_at=now()-interval '1 second'")
    assert c.get(auth + "me").status_code == 401


def test_role_and_org_boundaries(api):
    analyst = login(api, "analyst")
    admin = login(api)
    steward = login(api, "steward")
    remote = login(api, "admin", "west")
    assert len(admin.get(members).json()) == 3
    assert len(remote.get(members).json()) == 1
    assert steward.get(members).status_code == 403
    assert analyst.get(members).status_code == 403
    data = {"name": "Supplier portal", "domain": "Products"}
    assert analyst.post(sources, json=data).status_code == 403
    assert admin.post(sources, json=dict(data, org_id="unknown")).status_code == 422
    assert steward.post(sources, json=data).status_code == 201
    assert admin.post(sources, json=data).status_code == 409
    assert len(analyst.get(sources).json()) == 1
    assert remote.get(sources).json() == []
    assert remote.post(sources, json=data).status_code == 201
    with engine().begin() as db:
        assert db.scalar(text("SELECT count(*) FROM data_sources")) == 0
        db.execute(
            text("SELECT set_config('sg.org',:id,true)"),
            {"id": admin.get(auth + "me").json()["org_id"]},
        )
        assert db.scalar(text("SELECT count(*) FROM data_sources")) == 1
        assert db.scalar(text("SELECT count(*) FROM audit_events")) == 1


def test_lineage_and_immutability(api):
    with engine(True).begin() as db:
        oid = db.scalar(text("select id from organisations where name='Northstar Supply'"))

        def add(query, **kw):
            return db.scalar(text("INSERT INTO " + query + " RETURNING id"), dict(kw, o=oid))

        source = add("data_sources(org_id,name,domain) values(:o,'catalog','Products')")
        dataset = add(
            "datasets(org_id,source_id,name,domain) values(:o,:s,'sample','Products')", s=source
        )
        ver = add(
            "dataset_versions(org_id,dataset_id,version,checksum) values(:o,:d,1,'fixture')",
            d=dataset,
        )
        raw = add(
            "raw_records(org_id,version_id,source_key,payload) values(:o,:v,'P1',jsonb_build_object('price',12))",
            v=ver,
        )
        rev = add(
            "record_versions(org_id,raw_id,revision,payload) values(:o,:r,1,jsonb_build_object('price',13))",
            r=raw,
        )
    with engine().begin() as db:
        db.execute(text("SELECT set_config('sg.org',:id,true)"), {"id": str(oid)})
        assert db.execute(
            text(
                """SELECT r.payload->>'price',v.payload->>'price' FROM raw_records r JOIN record_versions v ON r.id=v.raw_id WHERE v.id=:v"""
            ),
            {"v": rev},
        ).one() == ("12", "13")
        assert not db.scalar(text("select has_table_privilege('raw_records','UPDATE')"))
        assert not db.scalar(text("select has_table_privilege('sg_reader','users','SELECT')"))
        assert db.scalar(text("select '[1,2]'::vector <-> '[4,6]'::vector")) == 5
