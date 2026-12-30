from alembic import context

from app.db import engine


def run(db):
    context.configure(connection=db)
    with context.begin_transaction():
        context.run_migrations()


db = context.config.attributes.get("connection")
if db is None:
    with engine(True).connect() as db:
        run(db)
else:
    run(db)
