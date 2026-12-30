"""Tenant keys travel with every domain reference."""

from alembic import op

revision = "001"
down_revision = None

tables = {
    "data_sources": "name text NOT NULL, domain text NOT NULL, UNIQUE(org_id,name)",
    "datasets": "@data_sources:source, name text NOT NULL, domain text NOT NULL",
    "dataset_versions": "@datasets:dataset, version int NOT NULL, checksum text NOT NULL, UNIQUE(org_id,dataset_id,version), UNIQUE(org_id,dataset_id,checksum)",
    "ingestion_jobs": "@dataset_versions:version, state text NOT NULL, counts jsonb, UNIQUE(org_id,version_id)",
    "raw_records": "@dataset_versions:version, source_key text NOT NULL, payload jsonb NOT NULL, UNIQUE(org_id,version_id,source_key)",
    "record_versions": "@raw_records:raw, revision int NOT NULL, payload jsonb NOT NULL, UNIQUE(org_id,raw_id,revision)",
    "suppliers": "@raw_records:raw, name text NOT NULL",
    "products": "@raw_records:raw, sku text NOT NULL, name text NOT NULL, price numeric(20,4), currency char(3), CHECK(price IS NULL OR currency IS NOT NULL)",
    "product_embeddings": "@products:product, model_version text NOT NULL, embedding vector(384) NOT NULL, UNIQUE(org_id,product_id,model_version)",
    "warehouses": "name text NOT NULL",
    "inventory": "@warehouses:warehouse, @products:product, quantity numeric NOT NULL, unit text NOT NULL, UNIQUE(org_id,warehouse_id,product_id)",
    "purchase_orders": "@suppliers:supplier, source_key text NOT NULL, ordered_at timestamptz",
    "purchase_order_lines": "@purchase_orders:purchase_order, @products:product, quantity numeric NOT NULL, amount numeric(20,4), currency char(3)",
    "shipment_lines": "@raw_records:raw, shipment_key text, vendor text, scheduled date, delivered date, freight numeric(20,4), currency char(3)",
    "profiling_results": "@dataset_versions:version, metrics jsonb NOT NULL",
    "quality_rules": "name text NOT NULL, definition jsonb NOT NULL",
    "quality_runs": "@dataset_versions:version, state text NOT NULL, metrics jsonb",
    "quality_issues": "@quality_runs:run, @quality_rules:rule, @raw_records:raw, severity text NOT NULL, state text NOT NULL, evidence jsonb NOT NULL",
    "model_versions": "name text NOT NULL, version text NOT NULL, UNIQUE(org_id,name,version)",
    "duplicate_candidates": "@raw_records:left_record, @raw_records:right_record, @model_versions:model, score double precision NOT NULL, evidence jsonb, CHECK(left_record_id < right_record_id), UNIQUE(org_id,left_record_id,right_record_id,model_id)",
    "duplicate_clusters": "@products:canonical, @raw_records:member, UNIQUE(org_id,member_id)",
    "anomaly_results": "@quality_issues:issue, method text NOT NULL, evidence jsonb NOT NULL",
    "investigation_runs": "@quality_issues:issue, thread_id uuid NOT NULL UNIQUE, state text NOT NULL",
    "investigation_steps": "@investigation_runs:investigation, step text NOT NULL, evidence jsonb",
    "remediation_proposals": "@investigation_runs:investigation, @record_versions:base, changes jsonb NOT NULL, state text NOT NULL",
    "approval_decisions": "@remediation_proposals:proposal, @organisation_memberships:actor, decision text NOT NULL, comments text, UNIQUE(org_id,proposal_id)",
    "audit_events": "@organisation_memberships:actor, action text NOT NULL, entity_id uuid NOT NULL, details jsonb NOT NULL",
    "analytics_conversations": "@organisation_memberships:owner, context jsonb",
    "analytics_messages": "@analytics_conversations:conversation, body text NOT NULL",
    "analytics_query_runs": "@analytics_messages:message, plan jsonb, duration_ms int, state text NOT NULL",
    "evaluation_runs": "@model_versions:model, benchmark text NOT NULL, state text NOT NULL",
    "evaluation_metrics": "@evaluation_runs:run, name text NOT NULL, value numeric NOT NULL",
}


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE SCHEMA analytics")
    op.execute("GRANT USAGE ON SCHEMA analytics TO sg_reader")
    base = "id uuid PRIMARY KEY DEFAULT gen_random_uuid(), created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()"
    op.execute(f"CREATE TABLE organisations ({base}, name text NOT NULL UNIQUE)")
    op.execute(
        f"CREATE TABLE users ({base}, email text UNIQUE NOT NULL, password_hash text NOT NULL, name text NOT NULL)"
    )
    op.execute(f"""CREATE TABLE organisation_memberships ({base}, org_id uuid NOT NULL REFERENCES organisations,
        user_id uuid NOT NULL REFERENCES users, role text NOT NULL CHECK(role IN ('admin','steward','analyst')),
        UNIQUE(org_id,user_id), UNIQUE(org_id,id))""")
    op.execute("""CREATE TABLE sessions (digest text PRIMARY KEY, membership_id uuid NOT NULL REFERENCES organisation_memberships ON DELETE CASCADE,
        expires_at timestamptz NOT NULL, started_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX session_expiry ON sessions(expires_at)")
    op.execute("GRANT SELECT ON organisations,users,organisation_memberships TO sg_app")
    op.execute("GRANT SELECT,INSERT,DELETE ON sessions TO sg_app")
    for table, definition in tables.items():
        keys = []
        for token in definition.split(", "):
            if token.startswith("@"):
                parent, key = token[1:].split(":")
                definition = definition.replace(token, key + "_id uuid NOT NULL")
                keys.append(key + "_id")
                definition += f", FOREIGN KEY(org_id,{key}_id) REFERENCES {parent}(org_id,id)"
        op.execute(
            f"CREATE TABLE {table} ({base}, org_id uuid NOT NULL REFERENCES organisations, UNIQUE(org_id,id), {definition})"
        )
        for key in keys:
            op.execute(f"CREATE INDEX ON {table}(org_id,{key})")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant ON {table} FOR ALL TO sg_app
            USING(org_id=nullif(current_setting('sg.org',true),'')::uuid)""")
        op.execute(f"GRANT SELECT ON {table} TO sg_app")
    op.execute("GRANT INSERT ON data_sources,audit_events TO sg_app")


def downgrade():
    for name in reversed(tables):
        op.drop_table(name)
    for name in ("sessions", "organisation_memberships", "users", "organisations"):
        op.drop_table(name)
    op.execute("DROP SCHEMA analytics")
