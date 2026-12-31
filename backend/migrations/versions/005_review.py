"""Durable tenant-scoped workflow checkpoints and append-only decisions."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute("""ALTER TABLE investigation_runs ALTER COLUMN issue_id DROP NOT NULL,
    ADD COLUMN candidate_id uuid, ADD FOREIGN KEY(org_id,candidate_id) REFERENCES duplicate_candidates(org_id,id),
    ADD CHECK(num_nonnulls(issue_id,candidate_id)=1),
    ADD COLUMN snapshot jsonb NOT NULL DEFAULT '{}', ADD COLUMN epoch integer NOT NULL DEFAULT 0""")
    op.execute(
        "CREATE UNIQUE INDEX case_subject ON investigation_runs(org_id,coalesce(issue_id,candidate_id))"
    )
    op.execute(
        "CREATE INDEX steps_by_case ON investigation_steps(org_id,investigation_id,created_at)"
    )
    op.execute(
        "ALTER TABLE duplicate_clusters DROP CONSTRAINT duplicate_clusters_org_id_member_id_key"
    )
    op.execute("ALTER TABLE duplicate_clusters ADD COLUMN active boolean NOT NULL DEFAULT true")
    op.execute(
        "CREATE UNIQUE INDEX one_active_product ON duplicate_clusters(org_id,member_id) WHERE active"
    )
    op.execute("GRANT UPDATE(active) ON duplicate_clusters TO sg_app")
    op.execute(
        "GRANT INSERT ON investigation_runs,investigation_steps,products,duplicate_clusters,remediation_proposals,approval_decisions TO sg_app"
    )
    op.execute("GRANT UPDATE(state,snapshot,epoch,updated_at) ON investigation_runs TO sg_app")
    op.execute("ALTER TABLE record_versions ADD COLUMN restored boolean DEFAULT false NOT NULL")


def downgrade():
    op.execute("ALTER TABLE record_versions DROP COLUMN restored")
    op.execute("REVOKE UPDATE(state,snapshot,epoch,updated_at) ON investigation_runs FROM sg_app")
    op.execute(
        "REVOKE INSERT ON investigation_runs,investigation_steps,products,duplicate_clusters,remediation_proposals,approval_decisions FROM sg_app"
    )
    op.execute("DROP INDEX one_active_product")
    op.execute("ALTER TABLE duplicate_clusters DROP COLUMN active, ADD UNIQUE(org_id,member_id)")
    op.execute("DROP INDEX steps_by_case")
    op.execute("DROP INDEX case_subject")
    op.execute(
        "ALTER TABLE investigation_runs DROP COLUMN snapshot, DROP COLUMN epoch, DROP COLUMN candidate_id, ALTER COLUMN issue_id SET NOT NULL"
    )
