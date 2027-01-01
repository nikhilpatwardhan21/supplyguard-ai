"""Tenant-scoped API for immutable quality runs."""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import text

from app.ingestion import get_version
from app.quality import LEVELS, RULES, Settings, analyse
from app.telemetry import scope, stage

HISTORY = """SELECT r.id AS run_id,r.created_at,v.version,r.metrics
FROM quality_runs r JOIN dataset_versions v ON v.id=r.version_id
WHERE v.dataset_id=:dataset AND r.org_id=:org ORDER BY r.created_at DESC"""
ISSUES = """SELECT q.id,q.run_id,q.raw_id,q.created_at,q.severity,q.state,q.evidence,
 k.name AS rule, d.name AS dataset,d.id AS dataset_id,v.version,s.name AS source
 FROM quality_issues q JOIN quality_rules k ON q.rule_id=k.id
 JOIN quality_runs r ON r.id=q.run_id JOIN dataset_versions v ON v.id=r.version_id
 JOIN datasets d ON d.id=v.dataset_id JOIN data_sources s ON s.id=d.source_id
 JOIN raw_records x ON q.raw_id=x.id WHERE q.org_id=:org"""
INSERT_ISSUES = text("""
WITH items AS (
 SELECT * FROM jsonb_to_recordset(cast(:batch as jsonb))
 AS t(id uuid,raw uuid,rule uuid,severity text,evidence jsonb)
), saved AS (
 INSERT INTO quality_issues(id,org_id,run_id,rule_id,raw_id,severity,state,evidence)
 SELECT id,:org,:run,rule,raw,severity,'Open',evidence FROM items RETURNING id
)
INSERT INTO anomaly_results(org_id,issue_id,method,evidence)
 SELECT :org,i.id,i.evidence->>'method',i.evidence FROM items i JOIN saved USING(id)
 WHERE i.evidence->>'method' IS NOT NULL
""")


def history(db, user, dataset):
    return [
        dict(r)
        for r in db.execute(text(HISTORY), {"dataset": dataset, "org": user["org_id"]}).mappings()
    ]


def read_normalized(db, user, version):
    return db.scalars(
        text("""SELECT c.payload FROM raw_records r JOIN record_versions c ON c.raw_id=r.id AND c.revision=(SELECT max(revision) FROM record_versions WHERE raw_id=r.id)
        WHERE r.org_id=:org AND r.version_id=:version ORDER BY r.source_key::int"""),
        {"org": user["org_id"], "version": version["version_id"]},
    )


def references(db, user, dataset, settings):
    refs = {}
    snapshots = {}
    for field, domain, catalog in [
        ("sku", "Products", settings.product_catalog),
        ("supplier_id", "Suppliers", settings.supplier_catalog),
    ]:
        if not catalog:
            continue
        try:
            ref = get_version(db, user, UUID(catalog))
        except ValueError:
            raise HTTPException(422, "Invalid catalogue identifier.") from None
        if (
            ref["domain"] != domain
            or ref["id"] == dataset["id"]
            or field not in ref["metadata"]["mapping"]
            or ref["origin"] != dataset["origin"]
        ):
            raise HTTPException(
                422,
                "Choose a different, compatible reference catalogue with mapped identifiers and the same origin.",
            )
        if field not in dataset["metadata"]["mapping"]:
            continue
        refs[field] = {
            row[field]: row.get("unit")
            for row in read_normalized(db, user, ref)
            if row.get(field)
        }
        if not refs[field]:
            raise HTTPException(422, "Reference catalogue contains no usable keys.")
        snapshots[field] = str(ref["version_id"])
    return refs, snapshots


def save(db, user, version, summary, profiles, issues, ids):
    params = {"org": user["org_id"], "run": uuid4(), "version": version["version_id"]}
    db.execute(
        text("""INSERT INTO quality_runs(id,org_id,version_id,state,metrics)
        VALUES(:run,:org,:version,'Complete',cast(:summary as jsonb))"""),
        dict(params, summary=json.dumps(summary)),
    )
    db.execute(
        text("""INSERT INTO profiling_results(org_id,version_id,run_id,metrics)
        VALUES(:org,:version,:run,cast(:profiles as jsonb))"""),
        dict(params, profiles=json.dumps(profiles)),
    )
    for rule in sorted({i["rule"] for i in issues}):
        db.execute(
            text("""INSERT INTO quality_rules(org_id,name,definition)
            VALUES(:org,:name,cast(:definition as jsonb)) ON CONFLICT DO NOTHING"""),
            dict(params, name=rule, definition=json.dumps({"default_severity": RULES[rule]})),
        )
    keys = dict(
        db.execute(text("SELECT name,id FROM quality_rules WHERE org_id=:org"), params).all()
    )
    for start in range(0, len(issues), 500):
        batch = [
            {
                "id": str(uuid4()),
                "rule": str(keys[i["rule"]]),
                "raw": str(ids[i["index"]]),
                "severity": i["severity"],
                "evidence": i["evidence"],
            }
            for i in issues[start : start + 500]
        ]
        db.execute(INSERT_ISSUES, dict(params, batch=json.dumps(batch)))
    db.execute(
        text("""INSERT INTO audit_events(org_id,actor_id,action,entity_id,details)
       VALUES(:org,:actor,'quality.completed',:run,cast(:detail as jsonb))"""),
        dict(
            params,
            actor=user["member"],
            detail=json.dumps(
                {
                    "score": summary["score"],
                    "version": str(params["version"]),
                    "issues": len(issues),
                }
            ),
        ),
    )
    return params["run"]


def run_quality(dataset_id, settings, version, user, db):
    if user["role"] == "analyst" or (settings is not None and user["role"] != "admin"):
        raise HTTPException(403, "Stewards can run checks. Only admins can change rules.")
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(cast(:key as text),0))"),
        {"key": str(dataset_id)},
    )
    data = get_version(db, user, dataset_id, version)
    scope(dataset_id)
    generation = db.scalar(
        text(
            "SELECT count(*) FROM record_versions c JOIN raw_records r ON c.raw_id=r.id WHERE r.version_id=:v AND c.revision>1"
        ),
        {"v": data["version_id"]},
    )
    runs = history(db, user, dataset_id)
    cfg = settings or (Settings(**runs[0]["metrics"]["settings"]) if runs else Settings())
    if not cfg.validate_options():
        raise HTTPException(422, "Check weights, categories and severities.")
    refs, snapshots = references(db, user, data, cfg)
    if runs:
        latest = runs[0]
        old = latest["metrics"]
        if (
            latest["version"] == data["version"]
            and old.get("generation", 0) == generation
            and old["settings"] == cfg.model_dump()
            and old["reference_versions"] == snapshots
        ):
            return latest
    previous = {}
    if data["domain"] == "Products" and data["version"] > 1:
        prior = get_version(db, user, dataset_id, data["version"] - 1)
        for row in read_normalized(db, user, prior):
            key = (row.get("sku"),)
            previous[key] = row if key not in previous else {}
    records = db.execute(
        text(
            """SELECT id,payload FROM raw_records WHERE org_id=:org AND version_id=:vid ORDER BY source_key::int"""
        ),
        {"org": user["org_id"], "vid": data["version_id"]},
    ).all()
    if not records:
        raise HTTPException(422, "No rows available for this version.")
    ids, rows = zip(*records)
    meta = data["metadata"]
    if generation:
        overrides = {
            r.raw_id: r.payload
            for r in db.execute(
                text("""SELECT DISTINCT ON (raw_id) raw_id,c.payload
         FROM record_versions c JOIN raw_records r ON c.raw_id=r.id WHERE r.version_id=:v AND c.revision>1
         ORDER BY raw_id,revision DESC"""),
                {"v": data["version_id"]},
            )
        }
        for raw, row in zip(ids, rows):
            if raw in overrides:
                for field, column in meta["mapping"].items():
                    row[meta["headers"].index(column)] = overrides[raw].get(field) or ""
    summary, profiles, issues = analyse(
        data["domain"],
        meta["headers"],
        meta["mapping"],
        rows,
        cfg,
        data["created_at"].astimezone(UTC).date(),
        refs,
        previous,
    )
    summary.update(
        generation=generation,
        settings=cfg.model_dump(),
        reference_versions=snapshots,
        mapping=meta["mapping"],
    )
    run_id = save(db, user, data, summary, profiles, issues, ids)
    return {
        "run_id": run_id,
        "version": data["version"],
        "created_at": datetime.now(UTC),
        "metrics": summary,
    }


def router(User, Db):
    routes = APIRouter(prefix="/api/v1", tags=["Data quality"])

    @routes.post("/datasets/{dataset_id}/analyse")
    def run(
        dataset_id: UUID,
        settings: Settings | None = None,
        version: int | None = Query(None, ge=1),
        user=User,
        db=Db,
    ):
        scope(dataset_id)
        with stage("Quality analysis") as event:
            result = run_quality(dataset_id, settings, version, user, db)
            event["processed"] = result["metrics"]["total"]
            return result

    @routes.get("/datasets/{dataset_id}/health")
    def health(dataset_id: UUID, user=User, db=Db):
        d = get_version(db, user, dataset_id)
        return {
            "history": history(db, user, dataset_id),
            "version": d["version"],
            "defaults": Settings(),
            "rules": RULES,
            "levels": LEVELS,
        }

    @routes.get("/datasets/{dataset_id}/profile")
    def profile(dataset_id: UUID, run_id: UUID | None = None, user=User, db=Db):
        get_version(db, user, dataset_id)
        result = db.scalar(
            text(
                """SELECT p.metrics FROM profiling_results p JOIN dataset_versions v ON v.id=p.version_id
            WHERE p.org_id=:org AND v.dataset_id=:dataset AND p.run_id IS NOT NULL """
                + ("AND p.run_id=:run " if run_id else "")
                + " ORDER BY p.created_at DESC LIMIT 1"
            ),
            {"org": user["org_id"], "dataset": dataset_id, "run": run_id},
        )
        if result is None:
            raise HTTPException(404, "Run an analysis to view profiles.")
        return result

    @routes.get("/quality/issues")
    def issues(
        user=User,
        db=Db,
        run_id: UUID | None = None,
        source_id: UUID | None = None,
        severity: str | None = None,
        rule: str | None = None,
        state: str | None = None,
        dimension: str | None = None,
        anomalies: bool = False,
        sort: str = Query("severity", pattern="^(severity|record|latest)$"),
        offset: int = Query(0, ge=0),
        limit: int = Query(25, ge=1, le=100),
    ):
        sql = ISSUES
        params = {"org": user["org_id"], "offset": offset, "limit": limit}
        for name, field, val in [
            ("run", "q.run_id", run_id),
            ("source", "s.id", source_id),
            ("severity", "q.severity", severity),
            ("rule", "k.name", rule),
            ("state", "q.state", state),
            ("dim", "q.evidence->>'dimension'", dimension),
        ]:
            if val:
                sql += " AND " + field + "=:" + name
                params[name] = val
        if not run_id:
            sql += " AND q.run_id IN (SELECT DISTINCT ON (dv.dataset_id) qr.id FROM quality_runs qr JOIN dataset_versions dv ON qr.version_id=dv.id ORDER BY dv.dataset_id,qr.created_at DESC)"
        if anomalies:
            sql += " AND q.evidence->>'method' IS NOT NULL"
        order = {
            "severity": "CASE q.severity WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,x.source_key::int",
            "record": "x.source_key::int",
            "latest": "q.created_at DESC",
        }[sort]
        total = db.scalar(text("SELECT count(*) FROM (" + sql + ") matches"), params)
        items = (
            db.execute(
                text(sql + " ORDER BY " + order + ",q.id LIMIT :limit OFFSET :offset"), params
            )
            .mappings()
            .all()
        )
        return {"total": total, "items": [dict(i) for i in items]}

    @routes.get("/quality/issues/{issue_id}")
    def detail(issue_id: UUID, user=User, db=Db):
        sql = ISSUES.replace(
            "SELECT q.id", "SELECT x.payload AS original,v.metadata->'headers' AS headers,q.id"
        )
        r = (
            db.execute(text(sql + " AND q.id=:id"), {"org": user["org_id"], "id": issue_id})
            .mappings()
            .first()
        )
        if not r:
            raise HTTPException(404, "Issue not found.")
        return dict(r)

    return routes
