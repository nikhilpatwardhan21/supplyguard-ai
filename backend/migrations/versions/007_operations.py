"""Append-only tenant-scoped operational spans."""

from alembic import op

revision = "007"
down_revision = "006"


def upgrade():
    op.execute("GRANT SELECT(version_num) ON alembic_version TO sg_app")
    op.execute("""CREATE TABLE pipeline_events(
      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      org_id uuid NOT NULL REFERENCES organisations, request_id uuid NOT NULL,
      dataset_id uuid,stage text NOT NULL, started_at timestamptz NOT NULL,
      ended_at timestamptz NOT NULL, duration_ms numeric NOT NULL,
      processed integer NOT NULL, rejected integer NOT NULL,
      status text NOT NULL, category text, summary text NOT NULL, next_action text NOT NULL,
      CHECK(processed>=0 AND rejected>=0 AND duration_ms>=0))""")
    op.execute("CREATE INDEX pipeline_recent ON pipeline_events(org_id,started_at DESC)")
    op.execute("ALTER TABLE pipeline_events ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY tenant ON pipeline_events TO sg_app
      USING (org_id=nullif(current_setting('sg.org',true),'')::uuid)""")
    op.execute("GRANT SELECT,INSERT ON pipeline_events TO sg_app")


def downgrade():
    op.execute("REVOKE SELECT(version_num) ON alembic_version FROM sg_app")
    op.drop_table("pipeline_events")
