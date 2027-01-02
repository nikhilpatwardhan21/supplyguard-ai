import logging
import os
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import (
    analytics,
    ingestion,
    match_api,
    operations,
    quality_api,
    security,
    telemetry,
    workflow,
)
from app.db import engine

app = FastAPI(
    title="SupplyGuard AI",
    version="0.1.0",
    openapi_url=None if os.getenv("APP_ENV") == "production" else "/openapi.json",
)
database = engine()
prefix = "/api/v1"


class Credentials(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=256)


class Profile(BaseModel):
    name: str
    email: str
    organisation: str
    org_id: uuid.UUID
    role: Literal["admin", "steward", "analyst"]
    csrf: str


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=80)
    domain: Literal["Products", "Suppliers", "Purchase orders", "Shipments", "Inventory"]


class SavedSource(Source):
    id: uuid.UUID


@app.middleware("http")
async def context(request: Request, call_next):
    rid = str(uuid.uuid4())
    ctx = {"events": [], "rid": rid}
    token = telemetry.trace.set(ctx)
    try:
        response = await call_next(request)
    finally:
        telemetry.trace.reset(token)
        if ctx["events"]:
            from starlette.concurrency import run_in_threadpool

            await run_in_threadpool(telemetry.flush, database, ctx)
    response.headers["X-Request-ID"] = rid
    response.headers["Cache-Control"] = "no-store"
    logging.getLogger("uvicorn.error").info(
        "request_id=%s method=%s status=%s", rid, request.method, response.status_code
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Check your inputs and try again."}, status_code=422)


@app.exception_handler(SQLAlchemyError)
async def unavailable(request, exc):
    return JSONResponse(
        {"detail": "Database unavailable. Check the database service and migrations."},
        status_code=503,
    )


def connection():
    with database.begin() as db:
        yield db


Db = Depends(connection, scope="function")


def current(request: Request, db=Db):
    user = security.verify(db, request)
    telemetry.scope(org=user["org_id"])
    return user


User = Depends(current)
app.include_router(operations.router(User, Db))
app.include_router(analytics.router(User, Db))
app.include_router(ingestion.router(User, Db))
app.include_router(quality_api.router(User, Db))
app.include_router(match_api.router(User, Db))
app.include_router(workflow.router(User, Db, database))


@app.get(prefix + "/health")
def health(db=Db):
    version = db.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
    db.execute(text("SELECT id FROM organisations LIMIT 0"))
    if not version:
        raise HTTPException(503, "Missing vector extension")
    return {"status": "ready", "database": "connected", "pgvector": version}


@app.post(prefix + "/auth/login", response_model=Profile)
def login(data: Credentials, request: Request, response: Response, db=Db):
    if request.headers.get("x-supplyguard") != "web":
        raise HTTPException(403, "Use the SupplyGuard sign-in form.")
    member = security.authenticate(db, str(data.email), data.password.get_secret_value())
    security.revoke(db, request)
    db.execute(text("DELETE FROM sessions WHERE expires_at<=now()"))
    token = security.issue(db, response, member)
    request.cookies[security.cookie] = token
    return security.verify(db, request, login=True)


@app.get(prefix + "/auth/me", response_model=Profile)
def me(user=User):
    return user


@app.post(prefix + "/auth/refresh", response_model=Profile)
def refresh(request: Request, response: Response, user=User, db=Db):
    if not security.revoke(db, request):
        raise HTTPException(401, "Session expired.")
    token = security.issue(db, response, user["member"], user["started_at"])
    return dict(user, csrf=security.digest(token, "csrf"))


@app.post(prefix + "/auth/logout")
def logout(request: Request, response: Response, user=User, db=Db):
    security.revoke(db, request)
    response.delete_cookie(
        security.cookie, path="/", secure=security.secure, httponly=True, samesite="strict"
    )
    return {"signed_out": True}


@app.get(prefix + "/sources", response_model=list[SavedSource])
def sources(user=User, db=Db):
    return (
        db.execute(
            text("SELECT id,name,domain FROM data_sources WHERE org_id=:org ORDER BY name"),
            {"org": user["org_id"]},
        )
        .mappings()
        .all()
    )


@app.post(prefix + "/sources", response_model=SavedSource, status_code=201)
def register(data: Source, user=User, db=Db):
    if user["role"] not in ("admin", "steward"):
        raise HTTPException(403, "A steward or administrator is required.")
    row = (
        db.execute(
            text("""INSERT INTO data_sources(org_id,name,domain) VALUES(:org,:name,:domain)
        ON CONFLICT DO NOTHING RETURNING id,name,domain"""),
            dict(data.model_dump(), org=user["org_id"]),
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(409, "This source name is already registered.")
    db.execute(
        text("""INSERT INTO audit_events(org_id,actor_id,entity_id,action,details)
         VALUES(:org,:actor,:entity,'source.registered',jsonb_build_object('name',cast(:name as text)))"""),
        {
            "org": user["org_id"],
            "actor": user["member"],
            "entity": row["id"],
            "name": row["name"],
        },
    )
    return row


class Member(BaseModel):
    name: str
    email: str
    role: str


@app.get(prefix + "/members", response_model=list[Member])
def members(user=User, db=Db):
    if user["role"] != "admin":
        raise HTTPException(403, "Administrator access required.")
    return (
        db.execute(
            text(
                """SELECT u.name,u.email,m.role FROM organisation_memberships m JOIN users u ON u.id=m.user_id WHERE m.org_id=:org ORDER BY u.name"""
            ),
            {"org": user["org_id"]},
        )
        .mappings()
        .all()
    )
