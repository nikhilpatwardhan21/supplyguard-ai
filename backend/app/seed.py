"""Create local demo users once. Existing credentials are never overwritten."""

import os

from argon2 import PasswordHasher
from sqlalchemy import text

from app.db import engine


def seed():
    if (
        os.environ.get("APP_ENV") != "development"
        or len(os.environ.get("DEMO_PASSWORD", "")) < 16
    ):
        raise RuntimeError(
            "Seed requires development mode and a local demo password of at least 16 characters"
        )
    with engine(True).begin() as db:
        for slug, org, roles in [
            ("north", "Northstar Supply", ["admin", "steward", "analyst"]),
            ("west", "Westline Logistics", ["admin"]),
        ]:
            oid = db.scalar(
                text(
                    "INSERT INTO organisations(name) VALUES(:name) ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id"
                ),
                {"name": org},
            )
            for role in roles:
                email = f"{role}@{slug}.example.com"
                uid = db.scalar(
                    text(
                        "INSERT INTO users(name,email,password_hash) VALUES(:name,:email,:hash) ON CONFLICT DO NOTHING RETURNING id"
                    ),
                    {
                        "name": role.capitalize() + " Demo",
                        "email": email,
                        "hash": PasswordHasher().hash(os.environ["DEMO_PASSWORD"]),
                    },
                )
                if uid:
                    db.execute(
                        text(
                            "INSERT INTO organisation_memberships(org_id,user_id,role) VALUES(:org,:user,:role)"
                        ),
                        {"org": oid, "user": uid, "role": role},
                    )


if __name__ == "__main__":
    seed()
