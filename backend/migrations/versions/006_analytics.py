"""Only explicit projections, fenced by a live session inside the database."""

from alembic import op

revision = "006"
down_revision = "005"

views = {
    "current_rows": """
SELECT r.id,v.id version_id,d.name dataset,d.domain,s.name system,x.payload p
FROM raw_records r JOIN dataset_versions v ON v.id=r.version_id
JOIN datasets d ON d.id=v.dataset_id JOIN data_sources s ON s.id=d.source_id
JOIN LATERAL (SELECT payload FROM record_versions WHERE raw_id=r.id ORDER BY revision DESC LIMIT 1) x ON true
WHERE r.org_id=(SELECT analytics.workspace())
AND NOT EXISTS (SELECT FROM dataset_versions n WHERE n.dataset_id=d.id AND n.version>v.version)
""",
    "product_quality": """
SELECT dataset,system,p->>'sku' sku,p->>'manufacturer' manufacturer,
p->>'supplier_id' supplier,p->>'price' IS NULL missing_price
FROM analytics.current_rows WHERE domain='Products'
""",
    "dataset_health": """
WITH runs AS (
SELECT d.name dataset,d.domain,s.name system,q.created_at::date AS day,
(q.metrics->>'score')::numeric health,
(q.metrics#>>'{dimensions,Completeness,score}')::numeric completeness,
row_number() OVER w AS position,
(q.metrics->>'score')::numeric-lead((q.metrics->>'score')::numeric) OVER w change,
lead(q.created_at) OVER w last_run,q.created_at,q.version_id
FROM quality_runs q JOIN dataset_versions v ON v.id=q.version_id
JOIN datasets d ON d.id=v.dataset_id JOIN data_sources s ON s.id=d.source_id
WHERE q.org_id=(SELECT analytics.workspace())
WINDOW w AS (PARTITION BY q.version_id ORDER BY q.created_at DESC,q.id DESC))
SELECT dataset,domain,system,day,health,completeness,position,
CASE WHEN EXISTS (SELECT FROM approval_decisions a JOIN remediation_proposals m ON m.id=a.proposal_id
JOIN record_versions rv ON rv.id=m.base_id JOIN raw_records r ON r.id=rv.raw_id
WHERE r.version_id=runs.version_id AND a.decision='Approved' AND a.created_at>last_run AND a.created_at<=runs.created_at)
THEN change END approval_delta FROM runs
""",
    "quality_issue_summary": """
WITH prices AS (
SELECT p->>'sku' sku,min(p->>'unit') unit,min(p->>'currency') currency,min((p->>'price')::numeric) price
FROM analytics.current_rows WHERE domain='Products' GROUP BY p->>'sku' HAVING count(*)=1)
SELECT row_number() OVER(PARTITION BY r.id ORDER BY i.id)=1 first_issue,
pr.currency,CASE WHEN pr.currency IS NOT NULL AND pr.price>=0 AND (r.p->>'quantity')::numeric>=0
THEN pr.price*(r.p->>'quantity')::numeric END affected,
r.dataset,r.domain,r.system,i.created_at::date AS day,k.name AS rule,i.severity,
coalesce(r.p->>'supplier_name',r.p->>'supplier_id',r.p->>'vendor') supplier,
coalesce(w.state,'Open') state
FROM analytics.current_rows r JOIN quality_issues i ON i.raw_id=r.id
LEFT JOIN prices pr ON r.domain='Inventory' AND pr.sku=r.p->>'sku' AND pr.unit=r.p->>'unit'
JOIN quality_rules k ON k.id=i.rule_id LEFT JOIN investigation_runs w ON w.issue_id=i.id
WHERE i.run_id=(SELECT id FROM quality_runs WHERE version_id=r.version_id ORDER BY created_at DESC,id DESC LIMIT 1)
""",
    "remediation_history": """
SELECT r.dataset,r.system,c.created_at::date AS day,'pair' kind,
coalesce(w.state,a.state,'Pending') state,w.id IS NOT NULL reviewed,
CASE WHEN w.state IN ('Approved','Rejected','Distinct') THEN extract(epoch FROM w.updated_at-w.created_at)/3600 END hours
FROM duplicate_candidates c JOIN analytics.current_rows r ON r.id=coalesce((c.evidence->>'source')::uuid,c.left_record_id)
JOIN analytics.current_rows t ON t.id=coalesce((c.evidence->>'target')::uuid,c.right_record_id)
LEFT JOIN investigation_runs w ON w.candidate_id=c.id
LEFT JOIN LATERAL (SELECT details->>'state' state FROM audit_events WHERE entity_id=c.id AND action='match.review' ORDER BY created_at DESC LIMIT 1) a ON true
WHERE c.org_id=(SELECT analytics.workspace())
UNION ALL
SELECT d.name,s.name,w.created_at::date,'issue',w.state,true,
CASE WHEN w.state IN ('Approved','Rejected') THEN extract(epoch FROM w.updated_at-w.created_at)/3600 END
FROM investigation_runs w JOIN quality_issues i ON i.id=w.issue_id JOIN raw_records r ON r.id=i.raw_id
JOIN dataset_versions v ON v.id=r.version_id JOIN datasets d ON d.id=v.dataset_id
JOIN data_sources s ON s.id=d.source_id WHERE w.org_id=(SELECT analytics.workspace())
""",
    "procurement_spend": """
SELECT dataset,system,p->>'supplier_id' supplier,(p->>'order_date')::date AS day,
p->>'currency' currency,(p->>'amount')::numeric amount FROM analytics.current_rows WHERE domain='Purchase orders'
""",
    "shipment_summary": """
WITH lines AS (
 SELECT dataset,system,version_id,p->>'shipment_id' shipment,
 CASE WHEN p->>'shipment_id' IS NULL THEN id END unidentified,
 p->>'vendor' vendor,p->>'country' country,p->>'mode' mode,p->>'product_group' product_group,
 (p->>'scheduled')::date scheduled,(p->>'delivered')::date delivered,
 (p->>'freight')::numeric freight,coalesce(p->>'freight_currency',p->>'currency') freight_currency,
 (p->>'amount')::numeric amount,p->>'currency' currency
 FROM analytics.current_rows WHERE domain='Shipments'
), grouped AS (
 SELECT dataset,system,vendor,shipment IS NOT NULL identified,
 CASE WHEN count(country)=count(*) AND min(country)=max(country) THEN min(country) END country,
 CASE WHEN count(mode)=count(*) AND min(mode)=max(mode) THEN min(mode) END mode,
 CASE WHEN count(product_group)=count(*) AND min(product_group)=max(product_group) THEN min(product_group) END product_group,
 CASE WHEN count(scheduled)=count(*) AND min(scheduled)=max(scheduled) THEN min(scheduled) END AS day,
 CASE WHEN count(delivered)=count(*) THEN max(delivered) END delivered,
 CASE WHEN shipment IS NOT NULL AND min(freight)=max(freight) AND count(distinct freight_currency)=1
 AND count(freight_currency) FILTER(WHERE freight IS NOT NULL)=count(freight) THEN max(freight) END freight,
 CASE WHEN count(distinct freight_currency)=1 THEN min(freight_currency) END freight_currency,
 CASE WHEN count(currency)=count(*) AND min(currency)=max(currency) THEN min(currency) END currency,
 CASE WHEN count(amount)=count(*) THEN sum(amount) END amount
 FROM lines GROUP BY version_id,dataset,system,vendor,shipment,unidentified)
 SELECT *,CASE WHEN identified THEN delivered-day END delay FROM grouped
""",
    "supplier_performance": """SELECT dataset,system,vendor,country,mode,product_group,day,delay,identified,currency,amount
FROM analytics.shipment_summary""",
}


def upgrade():
    # Views join by globally unique IDs, without an org_id prefix.
    op.execute("CREATE INDEX analytics_revision ON record_versions(raw_id,revision DESC)")
    op.execute("CREATE INDEX analytics_run ON quality_runs(version_id,created_at DESC,id DESC)")
    op.execute(
        "CREATE INDEX analytics_decisions ON audit_events(entity_id,created_at DESC) WHERE action='match.review'"
    )
    op.execute(
        "CREATE INDEX analytics_pair ON investigation_runs(candidate_id) WHERE candidate_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX analytics_subject ON investigation_runs(issue_id) WHERE issue_id IS NOT NULL"
    )
    op.execute("""CREATE FUNCTION analytics.workspace() RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path=pg_catalog AS $$
    SELECT m.org_id FROM public.sessions s JOIN public.organisation_memberships m ON m.id=s.membership_id
    WHERE s.digest=current_setting('sg.ticket',true) AND s.expires_at>statement_timestamp()
    AND m.role IN ('admin','analyst','steward') $$""")
    op.execute("REVOKE ALL ON FUNCTION analytics.workspace() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION analytics.workspace() TO sg_reader")
    for name, sql in views.items():
        op.execute(f"CREATE VIEW analytics.{name} WITH (security_barrier=true) AS {sql}")
        if name != "current_rows":
            op.execute(f"GRANT SELECT ON analytics.{name} TO sg_reader")
    op.execute(
        "GRANT INSERT ON analytics_conversations,analytics_messages,analytics_query_runs TO sg_app"
    )
    op.execute("ALTER TABLE analytics_query_runs ADD feedback boolean")
    op.execute("GRANT UPDATE(feedback) ON analytics_query_runs TO sg_app")


def downgrade():
    for idx in ("revision", "run", "decisions", "pair", "subject"):
        op.execute(f"DROP INDEX analytics_{idx}")
    op.execute("ALTER TABLE analytics_query_runs DROP COLUMN feedback")
    op.execute(
        "REVOKE INSERT ON analytics_conversations,analytics_messages,analytics_query_runs FROM sg_app"
    )
    for name in reversed(views):
        op.execute(f"DROP VIEW analytics.{name}")
    op.execute("DROP FUNCTION analytics.workspace()")
