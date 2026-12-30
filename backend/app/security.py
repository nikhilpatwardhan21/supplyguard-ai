import hmac
import os
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request, Response
from sqlalchemy import text

secret = os.environ["SESSION_SECRET"].encode()
if len(secret) < 32:
    raise RuntimeError("Set a random SESSION_SECRET of 32+ characters")
secure = os.getenv("APP_ENV") != "development" or os.getenv("COOKIE_SECURE", "true") != "false"
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe())
cookie = "sg_session"


def digest(token: str, kind: str = "session") -> str:
    return hmac.digest(secret, (kind + ":" + token).encode(), "sha256").hex()


def authenticate(db, email, password):
    rows = (
        db.execute(
            text("""SELECT m.id,u.password_hash FROM users u JOIN organisation_memberships m ON u.id=m.user_id
      WHERE u.email=:email"""),
            {"email": email.lower()},
        )
        .mappings()
        .all()
    )
    try:
        hasher.verify(rows[0]["password_hash"] if rows else dummy, password)
    except VerifyMismatchError:
        raise HTTPException(401, "Incorrect email or password.") from None
    if len(rows) != 1:
        raise HTTPException(401, "A single active workspace is required.")
    return rows[0]["id"]


def issue(db, response: Response, member, start=None):
    token = secrets.token_urlsafe(32)
    db.execute(
        text("""INSERT INTO sessions(digest,membership_id,expires_at,started_at)
        VALUES(:digest,:member,least(now()+interval '30 minutes',coalesce(:start,now())+interval '8 hours'),coalesce(:start,now()))"""),
        {"member": member, "digest": digest(token), "start": start},
    )
    response.set_cookie(
        cookie, token, max_age=1800, httponly=True, secure=secure, samesite="strict", path="/"
    )
    return token


def verify(db, request: Request, login=False):
    token = request.cookies.get(cookie, "")
    user = (
        db.execute(
            text("""SELECT u.email,u.name,m.id AS member,m.role,m.org_id,o.name AS organisation,s.started_at
        FROM sessions s JOIN organisation_memberships m ON m.id=s.membership_id
        JOIN users u ON u.id=m.user_id JOIN organisations o ON o.id=m.org_id
        WHERE s.digest=:key AND s.expires_at>now()"""),
            {"key": digest(token)},
        )
        .mappings()
        .first()
    )
    if not user:
        raise HTTPException(401, "Please sign in again.")
    csrf = digest(token, "csrf")
    if (
        not login
        and request.method != "GET"
        and not secrets.compare_digest(
            request.headers.get("x-csrf-token", "").encode(), csrf.encode()
        )
    ):
        raise HTTPException(403, "Invalid session verification.")
    db.execute(text("SELECT set_config('sg.org',:id,true)"), {"id": str(user["org_id"])})
    return dict(user, csrf=csrf)


def revoke(db, request):
    return db.execute(
        text("DELETE FROM sessions WHERE digest=:key"),
        {"key": digest(request.cookies.get(cookie, ""))},
    ).rowcount
