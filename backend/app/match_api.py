"""Version-scoped comparison and append-only reviewer decisions."""

import hashlib
import json
import math
from time import perf_counter
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.ingestion import get_version
from app.matching import FEATURES, MODEL_DIR, embeddings, fit_index, heuristic, product, retrieve
from app.telemetry import scope, stage, warn


class Comparison(BaseModel):
    target: UUID
    version: int = Field(ge=1)
    target_version: int = Field(ge=1)


class Review(BaseModel):
    state: Literal["Distinct", "Deferred", "Investigate", "Merge review"]


def writable(user):
    if user["role"] == "analyst":
        raise HTTPException(403, "Only stewards and admins can review products.")


def records(db, org, d):
    if not 1 <= d["counts"]["accepted"] <= 2000:
        raise HTTPException(422, "Choose catalogues with 1 to 2,000 accepted products each.")
    return [
        (r.id, product(r.payload) | {"revision": r.revision})
        for r in db.execute(
            text("""
        SELECT r.id,c.payload,c.revision FROM raw_records r JOIN record_versions c ON c.raw_id=r.id AND c.revision=(SELECT max(revision) FROM record_versions WHERE raw_id=r.id)
        WHERE r.org_id=:org AND r.version_id=:v ORDER BY r.source_key::int
    """),
            {"org": org, "v": d["version_id"]},
        )
    ]


def classify(features, model):
    score = heuristic(features)
    low, high = 0.35, 0.78
    if model:

        def logistic(x):
            return 1 / (1 + math.exp(-max(-50, min(50, x))))

        raw = logistic(
            model["bias"] + sum(x * w for x, w in zip(features, model["weights"], strict=True))
        )
        slope, offset = model["cal"]
        score = logistic(slope * raw + offset)
        low, _, high = model["thresholds"]
    label = "Strong" if score >= high else "Ambiguous" if score >= low else "Likely distinct"
    return round(score, 6), label


INSERT = text("""INSERT INTO duplicate_candidates(org_id,left_record_id,right_record_id,model_id,score,evidence)
SELECT :org,least(a,b),greatest(a,b),:model,score,evidence
FROM jsonb_to_recordset(cast(:rows as jsonb)) AS t(a uuid,b uuid,score float,evidence jsonb)""")
LIST = """SELECT c.id,c.score,c.evidence,c.model_id,c.created_at,
        coalesce(last.state,'Pending') AS state,a.payload AS source,b.payload AS target
        FROM duplicate_candidates c
        JOIN record_versions a ON a.raw_id=cast(c.evidence->>'source' AS uuid) AND a.revision=coalesce(cast(c.evidence->>'source_revision' AS integer),1)
        JOIN record_versions b ON b.raw_id=cast(c.evidence->>'target' AS uuid) AND b.revision=coalesce(cast(c.evidence->>'target_revision' AS integer),1)
        LEFT JOIN LATERAL (SELECT details->>'state' AS state FROM audit_events
          WHERE org_id=:org AND entity_id=c.id AND action='match.review'
          ORDER BY created_at DESC LIMIT 1) last ON true
        WHERE c.org_id=:org"""


def audit(db, user, entity, action, data):
    db.execute(
        text("""INSERT INTO audit_events(org_id,actor_id,entity_id,action,details)
        VALUES (:org,:actor,:id,:action,cast(:data as jsonb))"""),
        {
            "org": user["org_id"],
            "actor": user["member"],
            "id": entity,
            "action": action,
            "data": json.dumps(data),
        },
    )


def router(User, Db):
    routes = APIRouter(prefix="/api/v1", tags=["Product matching"])

    @routes.post("/datasets/{dataset_id}/match")
    def match(dataset_id: UUID, body: Comparison, user=User, db=Db):
        writable(user)
        start = perf_counter()
        org = user["org_id"]
        a = get_version(db, user, dataset_id, body.version)
        b = get_version(db, user, body.target, body.target_version)
        if (
            a["id"] == b["id"]
            or a["domain"] != "Products"
            or b["domain"] != "Products"
            or a["origin"] != b["origin"]
        ):
            raise HTTPException(422, "Choose two different product datasets of the same origin.")
        scope(dataset_id)
        path = MODEL_DIR / "quant.onnx"
        semantic = path.is_file() and (MODEL_DIR / "tokenizer.json").is_file()
        ranker = MODEL_DIR / "ranker.json"
        with stage("Model loading"):
            try:
                model = json.loads(ranker.read_text()) if semantic and ranker.is_file() else None
            except (OSError, ValueError) as exc:
                raise HTTPException(503, "Check local ranker files and retry.") from exc
            if model and model["features"] != FEATURES:
                raise HTTPException(503, "Rebuild the local ranker with the current feature set.")
        mode = (
            "MiniLM + logistic"
            if model
            else "MiniLM + heuristic"
            if semantic
            else "Lexical heuristic"
        )
        for key in sorted([dataset_id, body.target]):
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(cast(:key as text),0))"),
                {"key": str(key)},
            )
        generation = db.scalar(
            text(
                """SELECT count(*) FROM record_versions c JOIN raw_records r ON r.id=c.raw_id WHERE r.version_id IN (:a,:b) AND c.revision>1"""
            ),
            {"a": a["version_id"], "b": b["version_id"]},
        )
        key = (
            f"v1/{a['version_id']}/{b['version_id']}/{mode}/"
            + (str(generation) + "/" if generation else "")
            + hashlib.sha256(json.dumps(model).encode()).hexdigest()
        )
        args = {"org": org, "key": key}
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), args)
        prior = db.scalar(
            text(
                """SELECT id FROM model_versions WHERE org_id=:org AND name='Product matching' AND version=:key"""
            ),
            args,
        )
        if prior:
            return {"id": prior, "mode": mode}
        left, right = records(db, org, a), records(db, org, b)
        run = db.scalar(
            text(
                """INSERT INTO model_versions(org_id,name,version) VALUES(:org,'Product matching',:key) RETURNING id"""
            ),
            args,
        )
        lhs = [p for _, p in left]
        rhs = [p for _, p in right]
        vectors = None
        with stage("Embeddings") as embedding:
            if not semantic:
                warn(embedding, "Model unavailable", "Skipped")
                embedding["summary"] = "MiniLM unavailable. Using lexical retrieval."
            else:
                try:
                    vec = embeddings([p["name"] for p in lhs + rhs], path)
                except Exception as exc:
                    raise HTTPException(
                        503, "Local embedding model unavailable. Check model files and retry."
                    ) from exc
                embedding["processed"] = len(lhs) + len(rhs)
                vectors = vec[: len(lhs)], vec[len(lhs) :]
        batch = []
        total = 0

        def flush():
            db.execute(INSERT, {"org": org, "model": run, "rows": json.dumps(batch)})
            batch.clear()

        with stage("Retrieval") as retrieval, stage("Classification") as classification:
            classify_ms = 0
            for i, (ranks, features) in enumerate(
                retrieve(lhs, rhs, fit_index(rhs), vectors, db)
            ):
                retrieval["processed"] = i + 1
                tick = perf_counter()
                for rank, (j, x) in enumerate(features.items(), 1):
                    score, label = classify(x, model)
                    src, dst = str(left[i][0]), str(right[j][0])
                    evidence = {
                        "source_revision": lhs[i]["revision"],
                        "target_revision": rhs[j]["revision"],
                        "source": src,
                        "target": dst,
                        "rank": rank,
                        "label": label,
                        "methods": {k: v.index(j) + 1 for k, v in ranks.items() if j in v},
                        "features": {k: round(v, 5) for k, v in zip(FEATURES, x, strict=True)},
                    }
                    batch.append({"a": src, "b": dst, "score": score, "evidence": evidence})
                    total += 1
                if len(batch) >= 500:
                    flush()
                classify_ms += (perf_counter() - tick) * 1000
                classification["processed"] = total
            classification["active_ms"] = classify_ms
            retrieval["subtract_ms"] = classify_ms
        if batch:
            flush()
        audit(
            db,
            user,
            run,
            "match.completed",
            {
                "left": a["name"],
                "right": b["name"],
                "version": body.version,
                "target_version": body.target_version,
                "mode": mode,
                "total": total,
                "seconds": round(perf_counter() - start, 2),
            },
        )
        return {"id": run, "mode": mode}

    @routes.get("/match-runs")
    def runs(user=User, db=Db):
        return [
            dict(r)
            for r in db.execute(
                text("""SELECT entity_id AS id,details,created_at FROM audit_events
            WHERE org_id=:org AND action='match.completed' ORDER BY created_at DESC"""),
                {"org": user["org_id"]},
            ).mappings()
        ]

    @routes.get("/matches")
    def matches(
        run_id: UUID,
        stage: str = "",
        label: str = "",
        search: str = Query("", max_length=100),
        offset: int = Query(0, ge=0),
        user=User,
        db=Db,
    ):
        sql = LIST + " AND c.model_id=:run"
        args = {"org": user["org_id"], "run": run_id, "offset": offset}
        if stage:
            sql += " AND coalesce(last.state,'Pending')=:state"
            args["state"] = stage
        if label:
            sql += " AND c.evidence->>'label'=:label"
            args["label"] = label
        if search:
            sql += " AND strpos(lower(concat_ws(' ',a.payload->>'sku',a.payload->>'name',b.payload->>'sku',b.payload->>'name')),lower(:q))>0"
            args["q"] = search
        rows = (
            db.execute(text(sql + " ORDER BY c.score DESC,c.id LIMIT 21 OFFSET :offset"), args)
            .mappings()
            .all()
        )
        return {"more": len(rows) > 20, "items": [dict(r) for r in rows[:20]]}

    @routes.get("/matches/{id}")
    def detail(id: UUID, user=User, db=Db):
        row = (
            db.execute(text(LIST + " AND c.id=:id"), {"id": id, "org": user["org_id"]})
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "Candidate not found.")
        return dict(row)

    @routes.post("/matches/{id}/review")
    def review(id: UUID, body: Review, user=User, db=Db):
        writable(user)
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(cast(:id as text),0))"),
            {"id": id},
        )
        row = detail(id, user, db)
        if row["state"] in ("Approved", "Reversed", "Rejected"):
            raise HTTPException(409, "Review the completed decision in Approvals.")
        if row["state"] != body.state:
            audit(db, user, id, "match.review", body.model_dump())
        return {"state": body.state}

    @routes.post("/matches/{id}/mark-distinct")
    def distinct(id: UUID, user=User, db=Db):
        return review(id, Review(state="Distinct"), user, db)

    return routes
