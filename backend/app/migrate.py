import os

from alembic import command
from alembic.config import Config
from psycopg import sql

from app.db import engine


def upgrade():
    with engine(True).begin() as db:
        for name, key in (("sg_app", "APP_PASSWORD"), ("sg_reader", "ANALYTICS_PASSWORD")):
            if not db.exec_driver_sql(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (name,)
            ).scalar():
                db.connection.driver_connection.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(name), sql.Literal(os.environ[key])
                    )
                )
        db.exec_driver_sql("ALTER ROLE sg_reader SET default_transaction_read_only = on")
        cfg = Config("alembic.ini")
        cfg.attributes["connection"] = db
        command.upgrade(cfg, "head")


if __name__ == "__main__":
    upgrade()
