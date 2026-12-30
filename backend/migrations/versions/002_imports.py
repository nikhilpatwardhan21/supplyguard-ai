"""Atomic imports with tenant-scoped version metadata."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute(
        "ALTER TABLE datasets ADD COLUMN origin text NOT NULL DEFAULT 'Upload' CHECK(origin IN ('Public','Synthetic','Upload'))"
    )
    op.execute(
        "CREATE UNIQUE INDEX dataset_identity ON datasets(org_id,source_id,origin,lower(name))"
    )
    op.execute(
        "ALTER TABLE dataset_versions ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}'::jsonb"
    )
    op.execute(
        "ALTER TABLE raw_records ADD COLUMN errors text[] NOT NULL DEFAULT '{}', ADD COLUMN warnings text[] NOT NULL DEFAULT '{}'"
    )
    op.execute(
        "CREATE INDEX rejected_rows ON raw_records(org_id,version_id) WHERE cardinality(errors)>0"
    )
    op.execute(
        "GRANT INSERT ON datasets,dataset_versions,ingestion_jobs,raw_records,record_versions TO sg_app"
    )


def downgrade():
    op.execute(
        "REVOKE INSERT ON datasets,dataset_versions,ingestion_jobs,raw_records,record_versions FROM sg_app"
    )
    op.execute("DROP INDEX rejected_rows")
    op.execute("ALTER TABLE raw_records DROP COLUMN errors,DROP COLUMN warnings")
    op.execute("ALTER TABLE dataset_versions DROP COLUMN metadata")
    op.execute("DROP INDEX dataset_identity")
    op.execute("ALTER TABLE datasets DROP COLUMN origin")
