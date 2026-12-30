"""Allow append-only product candidates under existing tenant policies."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("GRANT INSERT ON duplicate_candidates,model_versions TO sg_app")
    op.execute(
        "CREATE INDEX candidate_scores ON duplicate_candidates(org_id,model_id,score DESC,id)"
    )
    op.execute(
        "CREATE INDEX match_events ON audit_events(org_id,entity_id,created_at DESC) WHERE action='match.review'"
    )


def downgrade():
    op.execute("DROP INDEX match_events")
    op.execute("DROP INDEX candidate_scores")
    op.execute("REVOKE INSERT ON duplicate_candidates,model_versions FROM sg_app")
