import os

from sqlalchemy import URL, create_engine


def engine(admin=False):
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            username=os.getenv("DB_OWNER", "postgres") if admin else "sg_app",
            password=os.environ["POSTGRES_PASSWORD" if admin else "APP_PASSWORD"],
            host=os.getenv("DB_HOST", "db"),
            port=int(os.getenv("PGPORT", "5432")),
            database=os.getenv("PGDATABASE", "supplyguard"),
        ),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 12 if os.getenv("APP_ENV") == "production" else 4},
        hide_parameters=True,
    )
