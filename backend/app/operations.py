"""Operational summaries over authorised records. No client-specified SQL."""

import csv
import hashlib
import io
import json
import os
import time
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid5

from fastapi import APIRouter, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app import ingestion
from app.tabular import safe_csv
from app.telemetry import scope, stage


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    records: int = Field(ge=0, le=100000000)
    manual: Decimal = Field(ge=0, le=1440, decimal_places=3)
    assisted: Decimal = Field(ge=0, le=1440, decimal_places=3)
    hourly: Decimal = Field(ge=0, le=10000000, decimal_places=2)
    operating: Decimal = Field(ge=0, le=1000000000000, decimal_places=2)


def estimate(s):
    manual = s.records * s.manual / 60
    assisted = s.records * s.assisted / 60
    hours = s.records * (s.manual - s.assisted) / 60
    gross = hours * s.hourly
    return {
        "manual_hours": manual,
        "assisted_hours": assisted,
        "hours": hours,
        "gross": gross,
        "net": gross - s.operating,
    }


class Demo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    simulate_failure: bool = False
    revision: int = Field(default=1, ge=1, le=2)


def erp(db, user, body):
    if user["role"] == "analyst":
        raise HTTPException(403, "Import requires a steward or administrator.")
    org = user["org_id"]
    source = uuid5(org, "simulated-erp-products")
    name = "Simulated ERP - Materials"
    dataset = uuid5(source, "Synthetic:" + name.lower())
    scope(dataset)
    start = time.monotonic()
    with stage("ERP connector") as event:
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:name,0))"),
            {"name": str(dataset)},
        )
        db.execute(
            text("""INSERT INTO data_sources(id,org_id,name,domain)
        VALUES(:id,:org,'Simulated ERP / Materials','Products') ON CONFLICT DO NOTHING"""),
            {"id": source, "org": org},
        )
        if not db.scalar(text("SELECT 1 FROM data_sources WHERE id=:id"), {"id": source}):
            raise HTTPException(409, "The simulated source name is already in use.")
        if body.simulate_failure:
            raise HTTPException(503, "Simulated ERP disconnected. Retry the import.")
        price = "" if body.revision == 1 else "2400"
        raw = f"MATNR,MAKTX,STPRS,WAERS,MEINS\nMX20,Motor MX-20,{price},INR,EA\nAX9,Axle,450,INR,EA\nBX4,Bearing,125,INR,EA"
        event["processed"] = 3
    identity, meta, rows, required, _, _ = ingestion.read_input(
        source,
        name,
        UploadFile(io.BytesIO(raw.encode()), filename="simulated-materials.csv"),
        None,
        db,
        user,
        simulated=True,
    )
    meta["provenance"] = {"connector": "Simulated ERP", "revision": body.revision}
    with stage("Mapping", len(rows)):
        mapping = {
            "sku": "MATNR",
            "name": "MAKTX",
            "price": "STPRS",
            "currency": "WAERS",
            "unit": "MEINS",
        }
        if prior := ingestion.duplicate(db, identity):
            return {"id": dataset, "version": prior, "state": "Already imported"}
        if body.revision == 2 and not db.scalar(
            text("SELECT 1 FROM datasets WHERE id=:id"), {"id": dataset}
        ):
            raise HTTPException(409, "Import simulated revision 1 first.")
    return ingestion.persist(db, user, identity, meta, rows, mapping, required, start)


VERSIONS = """
SELECT d.id,d.name,d.domain,d.origin,s.name AS source,v.id AS vid,v.version,v.created_at,j.state,
(j.counts->>'total')::int AS total,(j.counts->>'rejected')::int AS rejected,
q.id AS run,q.created_at AS scanned,(q.metrics->>'score')::numeric AS score,
(q.metrics->>'issue_count')::int AS issues,q.metrics->'severity' AS severity,
q.metrics->'dimensions' AS dimensions,q.metrics->'insufficient' AS insufficient,
q.metrics->>'population' AS population,q.metrics->'settings' AS settings
FROM datasets d JOIN data_sources s ON d.source_id=s.id JOIN dataset_versions v ON v.dataset_id=d.id
JOIN ingestion_jobs j ON j.version_id=v.id
LEFT JOIN LATERAL (SELECT id,created_at,metrics FROM quality_runs WHERE version_id=v.id ORDER BY created_at DESC,id DESC LIMIT 1) q ON true
WHERE d.org_id=:org AND (cast(:dataset AS uuid) IS NULL OR d.id=:dataset)
AND (cast(:since AS date) IS NULL OR v.created_at>=cast(:since AS date))
AND (cast(:until AS date) IS NULL OR v.created_at<cast(:until AS date)+1)
ORDER BY v.created_at DESC,v.version DESC"""


def rows(db, sql, **params):
    return [dict(r) for r in db.execute(text(sql), params).mappings()]


def overview(db, user, dataset, since, until):
    if since and until and since > until:
        raise HTTPException(422, "End date must follow the start date.")
    versions = rows(db, VERSIONS, org=user["org_id"], dataset=dataset, since=since, until=until)
    latest = {}
    for v in versions:
        latest.setdefault(v["id"], v)
    ids = [v["vid"] for v in latest.values()]
    runs = [v["run"] for v in latest.values() if v["run"]]
    issues = rows(
        db,
        """SELECT k.name AS rule,i.severity,i.evidence->>'method' AS method,
      coalesce(rv.payload->>'supplier_id',rv.payload->>'supplier_name',rv.payload->>'vendor') AS supplier,
      count(*) AS n FROM quality_issues i JOIN quality_rules k ON k.id=i.rule_id
      LEFT JOIN investigation_runs w ON w.issue_id=i.id
      LEFT JOIN LATERAL (SELECT payload FROM record_versions WHERE raw_id=i.raw_id ORDER BY revision DESC LIMIT 1) rv ON true
      WHERE i.run_id=ANY(cast(:runs AS uuid[])) AND coalesce(w.state,'Open') NOT IN ('Approved','Rejected','Distinct')
      GROUP BY 1,2,3,4""",
        runs=runs,
    )
    pending = rows(
        db,
        """WITH subjects AS (
      SELECT i.id,NULL::uuid AS pair,i.raw_id FROM quality_issues i JOIN raw_records x ON x.id=i.raw_id WHERE x.version_id=ANY(cast(:ids AS uuid[]))
      UNION ALL
      SELECT NULL,c.id,r.id FROM duplicate_candidates c JOIN raw_records r
      ON r.id=coalesce((c.evidence->>'source')::uuid,c.left_record_id)
      WHERE r.version_id=ANY(cast(:ids AS uuid[])))
      SELECT count(pair) AS candidates,
      count(*) FILTER(WHERE pair IS NOT NULL AND w.state='Approved') AS confirmed,
      count(*) FILTER(WHERE pair IS NULL AND w.state='Approved') AS corrections,
      count(*) FILTER(WHERE w.state IN ('Review','Second review','Deferred')) AS pending,
      count(distinct raw_id) FILTER(WHERE w.state IN ('Approved','Rejected','Distinct') OR a.reviewed) AS reviewed,
      avg(extract(epoch FROM w.updated_at-w.created_at)/60) FILTER(WHERE w.state IN ('Approved','Rejected','Distinct')) AS minutes
      FROM subjects x LEFT JOIN investigation_runs w ON (w.issue_id=x.id OR w.candidate_id=x.pair)
      LEFT JOIN LATERAL (SELECT true AS reviewed FROM audit_events WHERE entity_id=x.pair AND action='match.review' LIMIT 1) a ON true""",
        ids=ids,
    )[0]

    suppliers = Counter()
    rules = Counter()
    for i in issues:
        if i["supplier"]:
            suppliers[i["supplier"]] += i["n"]
        rules[i["rule"]] += i["n"]
    scores = [v["score"] for v in latest.values() if v["score"] is not None]
    pending.update(
        total=sum(v["total"] for v in latest.values()),
        score=sum(scores) / len(scores) if scores else None,
        issues=sum(i["n"] for i in issues),
        severe=sum(
            i["n"] for i in issues if i["method"] and i["severity"] in ("High", "Critical")
        ),
    )
    if not runs:
        pending.update(issues=None, severe=None)
    trends = rows(
        db,
        """SELECT q.created_at,d.name,d.id,v.version,(q.metrics->>'score')::numeric score,
      (q.metrics->>'issue_count')::int issues FROM quality_runs q JOIN dataset_versions v ON v.id=q.version_id
      JOIN datasets d ON d.id=v.dataset_id WHERE v.id=ANY(cast(:ids AS uuid[])) ORDER BY q.created_at DESC LIMIT 30""",
        ids=[v["vid"] for v in versions],
    )
    for v in versions:
        v["comparable"] = False
        v["change"] = None
        prev = next(
            (u for u in versions if u["id"] == v["id"] and u["version"] == v["version"] - 1), None
        )
        if prev and v["score"] is not None and prev["score"] is not None:
            v["change"] = v["score"] - prev["score"]
            v["comparable"] = bool(
                v["population"]
                and v["population"] == prev["population"]
                and v["settings"] == prev["settings"]
            )
    return {
        "versions": versions,
        "totals": pending,
        "trends": trends,
        "suppliers": suppliers.most_common(10),
        "rules": rules.most_common(10),
    }


def report(versions):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Dataset",
            "Source",
            "Origin",
            "Version",
            "Imported UTC",
            "Rows",
            "Rejected",
            "Last scan",
            "Score",
            "Issues",
            "Change (points)",
            "Comparable",
            "Critical",
            "High",
            "Medium",
            "Low",
            "Completeness",
            "Validity",
            "Consistency",
            "Uniqueness",
            "Timeliness",
        ]
    )
    for v in versions:
        writer.writerow(
            [
                safe_csv(v["name"]),
                safe_csv(v["source"]),
                v["origin"],
                v["version"],
                v["created_at"],
                v["total"],
                v["rejected"],
                v["scanned"],
                v["score"],
                v["issues"],
                v["change"],
                v["comparable"],
                *[
                    (v["severity"] or {}).get(k, 0) if v["run"] else None
                    for k in ("Critical", "High", "Medium", "Low")
                ],
                *[
                    (v["dimensions"] or {}).get(k, {}).get("score")
                    for k in (
                        "Completeness",
                        "Validity",
                        "Consistency",
                        "Uniqueness",
                        "Timeliness",
                    )
                ],
            ]
        )
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=quality-report.csv"},
    )


def evaluation():
    root = Path(
        os.getenv(
            "EVALUATION_DIR", Path(__file__).resolve().parents[2] / "artifacts" / "evaluation"
        )
    )
    result = {}
    for key, file in [("matching", "results.json"), ("copilot", "copilot.json")]:
        path = root / file
        reference = key == "matching" and not path.exists() and os.getenv("DEMO_REFERENCE") == "1"
        if reference:
            path = Path(__file__).with_name("matching_reference.json")
        try:
            content = path.read_bytes()
            version = hashlib.sha256(content).hexdigest()[:12]
            data = json.loads(content)
            stamp = datetime.fromtimestamp(path.stat().st_mtime, UTC)
            if key == "matching":
                test = data["test"]
                result[key] = {
                    "reference": reference,
                    "at": data["recorded"] if reference else stamp,
                    "version": version,
                    "links": test["links"],
                    "hits": test["hits"],
                    "models": {
                        name: {k: data[name][k] for k in ("tn_fp_fn_tp", "brier", "end_f1")}
                        for name in ("logistic", "heuristic", "forest")
                    },
                }
            else:
                result[key] = {
                    "at": stamp,
                    "version": version,
                    "summary": {
                        k: data["summary"][k]
                        for k in ("questions", "supported_accuracy", "p95_ms")
                    },
                    "failures": [
                        {
                            "question": r["question"],
                            "expected": r["target"],
                            "actual": r["actual"],
                        }
                        for r in data["examples"]
                        if not r["correct"]
                    ],
                }
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return result


def router(User, Db):
    routes = APIRouter(prefix="/api/v1/operations")

    @routes.get("/overview")
    def dashboard(
        dataset: UUID | None = None,
        since: date | None = None,
        until: date | None = None,
        user=User,
        db=Db,
    ):
        return overview(db, user, dataset, since, until)

    @routes.get("/quality.csv")
    def export(
        dataset: UUID | None = None,
        since: date | None = None,
        until: date | None = None,
        user=User,
        db=Db,
    ):
        return report(overview(db, user, dataset, since, until)["versions"])

    @routes.post("/estimate")
    def scenario(body: Scenario, user=User):
        return estimate(body)

    @routes.post("/erp")
    def simulate(body: Demo, user=User, db=Db):
        return erp(db, user, body)

    @routes.get("/diagnostics")
    def diagnostics(user=User, db=Db):
        return {
            "events": rows(
                db,
                """SELECT p.*,d.name FROM pipeline_events p LEFT JOIN datasets d ON d.id=p.dataset_id
           ORDER BY p.started_at DESC,p.id DESC LIMIT 150""",
            ),
            "audit": rows(
                db,
                """SELECT created_at,action,entity_id,actor_id FROM audit_events ORDER BY created_at DESC LIMIT 80""",
            ),
            "settings": {
                "Schema": db.scalar(text("SELECT version_num FROM alembic_version")),
                "Upload limit (MB)": ingestion.MAX_BYTES // 1024**2,
                "SQL row cap": min(100, max(1, int(os.getenv("MAX_QUERY_ROWS", "100")))),
                "Timeout (s)": max(1, min(15, int(os.getenv("SQL_TIMEOUT_SECONDS", "5")))),
                "Role": user["role"],
            },
            "evaluation": evaluation(),
        }

    return routes
