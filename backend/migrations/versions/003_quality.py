"""Append-only quality snapshots, profiles, issues and anomaly evidence."""

from alembic import op

revision = "003"
down_revision = "002"

TABLES = "quality_runs,quality_rules,profiling_results,quality_issues,anomaly_results"


def upgrade():
    op.execute(
        "ALTER TABLE profiling_results ADD COLUMN run_id uuid, ADD FOREIGN KEY(org_id,run_id) REFERENCES quality_runs(org_id,id), ADD UNIQUE(org_id,run_id)"
    )
    op.execute("CREATE UNIQUE INDEX quality_rule_key ON quality_rules(org_id,name)")
    op.execute("CREATE INDEX quality_latest ON quality_runs(org_id,version_id,created_at DESC)")
    op.execute("CREATE INDEX issues_filter ON quality_issues(org_id,run_id,severity,state)")
    op.execute(f"GRANT INSERT ON {TABLES} TO sg_app")


def downgrade():
    op.execute(f"REVOKE INSERT ON {TABLES} FROM sg_app")
    for name in ("issues_filter", "quality_latest", "quality_rule_key"):
        op.execute(f"DROP INDEX {name}")
    op.execute("ALTER TABLE profiling_results DROP COLUMN run_id")
