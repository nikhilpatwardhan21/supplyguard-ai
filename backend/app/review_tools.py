"""Read-only, organisation-scoped evidence collectors and deterministic validation."""

from datetime import date
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.matching import product
from app.quality import Settings, analyse
from app.tabular import DOMAINS, normalize


class Report(BaseModel):
    issue_id: UUID
    type: str
    severity: str
    affected_ids: list[UUID] = Field(min_length=1, max_length=2)
    observations: list[str]
    supporting: list[str]
    conflicts: list[str]
    suspected_cause: str
    recommendation: str
    limitations: list[str]
    proposed: dict[str, str | None]
    human_review: bool = True
    mode: str = "Rule-based summary"


def one(db, sql, **params):
    row = db.execute(text(sql), params).mappings().first()
    if row is None:
        raise HTTPException(404, "Record or workflow not found.")
    return dict(row)


def get_record(db, raw: UUID):
    r = one(
        db,
        """SELECT r.id::text AS id,r.source_key AS line,r.payload AS original,
       d.id::text AS dataset_id,d.name AS dataset,d.domain,d.origin,s.name AS source,
       v.version,v.id::text AS version_id,v.metadata->'mapping' AS mapping,v.metadata->'headers' AS headers,
       c.id::text AS base,c.revision,c.payload AS fields,
       (SELECT max(version) FROM dataset_versions WHERE dataset_id=d.id) AS latest,
       (SELECT canonical_id::text FROM duplicate_clusters WHERE member_id=r.id AND active) AS canonical
       FROM raw_records r JOIN dataset_versions v ON v.id=r.version_id JOIN datasets d ON d.id=v.dataset_id
       JOIN data_sources s ON s.id=d.source_id LEFT JOIN LATERAL
       (SELECT * FROM record_versions WHERE raw_id=r.id ORDER BY revision DESC LIMIT 1)c ON true
       WHERE r.id=:raw""",
        raw=raw,
    )
    if r["fields"] is None:
        cells = dict(zip(r["headers"], r["original"]))
        r["fields"] = {k: cells.get(v) for k, v in r["mapping"].items()}
    r["models"] = (
        sorted(product(r["fields"])["model"])
        if r["domain"] == "Products" and r["fields"].get("name")
        else []
    )
    return r


def get_related_records(db, r):
    return list(
        db.scalars(
            text("""SELECT source_key FROM raw_records x JOIN record_versions c ON c.raw_id=x.id
      WHERE x.version_id=:v AND x.id<>:id AND c.payload->>'sku'=:sku
      AND c.revision=(SELECT max(revision) FROM record_versions WHERE raw_id=x.id)
      ORDER BY source_key LIMIT 5"""),
            {"id": r["id"], "v": r["version_id"], "sku": r["fields"].get("sku")},
        )
    )


def retrieve_duplicate_candidates(db, r):
    return [
        dict(v)
        for v in db.execute(
            text("""SELECT id::text,score FROM duplicate_candidates
       WHERE left_record_id=:id OR right_record_id=:id ORDER BY score DESC LIMIT 3"""),
            {"id": r["id"]},
        ).mappings()
    ]


def get_supplier_information(db, r):
    return list(
        db.scalars(
            text("""SELECT DISTINCT c.payload->>'supplier_name' FROM record_versions c
       JOIN raw_records x ON x.id=c.raw_id JOIN dataset_versions v ON v.id=x.version_id JOIN datasets d ON d.id=v.dataset_id
       WHERE d.domain='Suppliers' AND d.origin=:origin AND c.payload->>'supplier_id'=:sid
       AND v.version=(SELECT max(version) FROM dataset_versions WHERE dataset_id=d.id)
       AND c.revision=(SELECT max(revision) FROM record_versions WHERE raw_id=x.id) LIMIT 3"""),
            {"sid": r["fields"].get("supplier_id"), "origin": r["origin"]},
        )
    )


def get_previous_corrections(db, r):
    return [
        dict(x)
        for x in db.execute(
            text(
                """SELECT revision,payload FROM record_versions WHERE raw_id=:id AND revision>1 ORDER BY revision DESC LIMIT 3"""
            ),
            {"id": r["id"]},
        ).mappings()
    ]


def calculate_price_statistics(db, r):
    f = r["fields"]
    if not f.get("currency") or not f.get("category"):
        return {"count": 0}
    return one(
        db,
        """SELECT count(*) AS count,percentile_cont(.5) WITHIN GROUP (ORDER BY (c.payload->>'price')::float) AS median
        FROM record_versions c JOIN raw_records x ON x.id=c.raw_id WHERE x.version_id=:v AND x.id<>:id
        AND c.payload->>'currency'=:currency AND c.payload->>'category'=:category
        AND c.payload->>'unit' IS NOT DISTINCT FROM cast(:unit as text)
        AND c.payload->>'pack_size' IS NOT DISTINCT FROM cast(:pack as text)
        AND c.payload->>'price' ~ '^[0-9]+([.][0-9]+)?$'
        AND c.revision=(SELECT max(revision) FROM record_versions WHERE raw_id=x.id)""",
        v=r["version_id"],
        id=r["id"],
        currency=f["currency"],
        category=f["category"],
        unit=f.get("unit"),
        pack=f.get("pack_size"),
    )


def get_quality_rules(db, r):
    return (
        db.scalar(
            text(
                """SELECT metrics->'settings' FROM quality_runs WHERE version_id=:v ORDER BY created_at DESC LIMIT 1"""
            ),
            {"v": r["version_id"]},
        )
        or Settings().model_dump()
    )


def compare_product_attributes(records):
    first = records[0]["fields"]
    same, conflict, missing = [], [], []
    if len(records) == 2:
        other = records[1]["fields"]
        for k in sorted(first.keys() | other.keys()):
            a, b = first.get(k), other.get(k)
            if not a or not b:
                missing.append(k)
            elif a == b:
                same.append(k)
            else:
                conflict.append(k)
    return same, conflict, missing


def estimate_impact(records):
    return {
        "records": len(records),
        "datasets": len({r["dataset_id"] for r in records}),
        "raw_changes": 0,
    }


def create_proposal(s):
    rows = s["records"]
    same, conflict, missing = compare_product_attributes(rows)
    pair = len(rows) == 2
    limitations = ["No external inference. Verify changes against a trusted source."]
    if missing:
        limitations.append("Missing on one or both sides: " + ", ".join(missing))
    if not s["facts"]["calculate_price_statistics"]["count"]:
        limitations.append("No comparable category prices available.")
    if not rows[0]["base"]:
        limitations.append(
            "Import validation rejected this row. Repair and reimport the source before approval."
        )
    proposed = rows[0]["fields"].copy()
    if pair:
        for k in rows[1]["fields"]:
            if k not in proposed:
                proposed[k] = None
    ev = s.get("evidence", {})
    observations = [
        f"{r['source']} · {r['dataset']} v{r['version']} · record {r['line']}" for r in rows
    ]
    if pair:
        observations.append(
            f"Candidate score {s['score']:.3f}. Similarity alone cannot confirm identity."
        )
    else:
        observations.append(
            f"{ev['field']} observed {ev['observed'] or 'blank'}. Expected {ev['expected']}."
        )
    return Report(
        issue_id=s["subject"],
        type=s["type"],
        severity=s["severity"],
        affected_ids=[r["id"] for r in rows],
        observations=observations,
        supporting=same,
        conflicts=conflict,
        suspected_cause="Similar listings may refer to the same item or to different variants."
        if pair
        else "A source value or mapping may need correction.",
        recommendation="Choose canonical fields and explicitly confirm conflicts."
        if pair
        else "Enter a verified value and save a proposal for review.",
        limitations=limitations,
        proposed=proposed,
    ).model_dump(mode="json")


def validate_changes(s, changes):
    r = s["records"][0]
    before = s["report"]["proposed"]
    if not r["base"]:
        raise HTTPException(422, "Repair and reimport the rejected record first.")
    if changes.keys() - before.keys() or any(
        len(v) > 4096 or chr(0) in v for v in changes.values()
    ):
        raise HTTPException(422, "Use only existing fields and valid text.")
    new = before | {k: v.strip() or None for k, v in changes.items()}
    pair = len(s["records"]) == 2
    keys = list(new)
    cells = [new[k] or "" for k in keys]
    mapping = {k: k for k in keys}
    required = DOMAINS[r["domain"]][0].split()
    clean, errors, _, _ = normalize(cells, keys, mapping, required)
    if (
        pair
        and clean.get("price")
        and not clean.get("currency")
        and any(r["fields"].get("currency") for r in s["records"])
    ):
        raise HTTPException(422, "Keep a verified currency with the canonical price.")
    if errors:
        raise HTTPException(422, "Check the field values. " + errors[0])
    if not pair and clean == r["fields"]:
        raise HTTPException(422, "A verified change is required.")
    _, _, issues = analyse(
        r["domain"],
        keys,
        mapping,
        [cells],
        Settings(**s["facts"]["get_quality_rules"]),
        date.today(),
    )
    for issue in issues:
        ev = issue["evidence"]
        if ev["dimension"] in ("Validity", "Consistency") and (pair or ev["field"] in changes):
            raise HTTPException(422, ev["field"] + " · " + ev["expected"])
    if not pair:
        field = s["evidence"]["field"]
        if not any(clean.get(k) != r["fields"].get(k) for k in field.split(" + ")):
            raise HTTPException(422, "Correct the flagged field before approval.")
        if field in clean and not clean.get(field):
            raise HTTPException(422, "Provide the missing value.")
    return clean
