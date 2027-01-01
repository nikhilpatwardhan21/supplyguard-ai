"""Versioned dataset imports. Preview has no side effects and requires no temporary database rows."""

import csv
import hashlib
import io
import json
import os
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import text

from app.tabular import fail, infer, normalize, parse, safe_csv, schema
from app.telemetry import scope, stage, warn

MAX_BYTES = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50")) * 1024**2
ROOT = Path(os.getenv("SAMPLE_DIR", Path(__file__).resolve().parents[2] / "data"))
SAMPLES = {
    "Abt.csv": ("raw", "Products"),
    "Buy.csv": ("raw", "Products"),
    "SCMS.csv": ("raw", "Shipments"),
    "products.csv": ("synthetic", "Products"),
    "suppliers.csv": ("synthetic", "Suppliers"),
    "orders.csv": ("synthetic", "Purchase orders"),
    "inventory.csv": ("synthetic", "Inventory"),
}


def catalogue():
    for name, (folder, domain) in SAMPLES.items():
        manifest = ROOT / folder / "manifest.json"
        if not manifest.is_file() or not (ROOT / folder / name).is_file():
            continue
        entry = json.loads(manifest.read_text(encoding="utf8")).get(name)
        if entry:
            yield dict(
                name=name,
                domain=domain,
                origin="Public" if folder == "raw" else "Synthetic",
                **entry,
            )


def read_input(source_id, name, file, sample, db, user, *, simulated=False):
    if user["role"] == "analyst":
        raise HTTPException(403, "Only admins and stewards can import data.")
    domain = db.scalar(
        text("SELECT domain FROM data_sources WHERE org_id=:org AND id=:id"),
        {"org": user["org_id"], "id": source_id},
    )
    if not domain:
        raise HTTPException(404, "Source not found.")
    with stage("Upload", 1, "File received and fingerprinted."):
        if bool(sample) == bool(file):
            fail("Choose exactly one sample or file.")
        name = name.strip()
        if not name or len(name) > 100 or any(ord(c) < 32 for c in name):
            fail("Enter a dataset name of up to 100 characters.")
        known = list(catalogue())
        if file:
            filename = (file.filename or "").replace(chr(92), "/").split("/")[-1]
            data = file.file.read(MAX_BYTES + 1)
        else:
            if sample not in {e["name"] for e in known}:
                fail("Sample unavailable. Prepare the sample files first.")
            filename = sample
            with (ROOT / SAMPLES[sample][0] / sample).open("rb") as f:
                data = f.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "File exceeds the configured upload limit.")
        if len(filename) > 255 or any(ord(c) < 32 for c in filename):
            fail("Invalid filename.")
        checksum = hashlib.sha256(data).hexdigest()
        match = next((e for e in known if e["sha256"] == checksum), None)
        if sample and (not match or match["name"] != sample):
            fail("Sample checksum changed. Rebuild your sample files.")
        if match and match["domain"] != domain:
            fail("Choose a matching source domain for this sample.")
        origin = "Synthetic" if simulated else match["origin"] if match else "Upload"
        dataset_id = uuid.uuid5(source_id, origin + ":" + name.lower())
        scope(dataset_id)
    with stage("Schema detection") as event:
        head, rows, encoding = parse(data, filename)
        required, fields, suggested = schema(domain, head)
        event["processed"] = len(rows)
        missing = set(required) - suggested.keys()
        if missing and not simulated:
            warn(event, "Missing columns")
            event["summary"] = "Map required fields: " + ", ".join(sorted(missing))
    meta = {
        "filename": filename,
        "encoding": encoding,
        "headers": head,
        "provenance": match or {},
    }
    return (
        {
            "id": dataset_id,
            "org": user["org_id"],
            "source": source_id,
            "name": name,
            "domain": domain,
            "origin": origin,
            "checksum": checksum,
        },
        meta,
        rows,
        required,
        fields,
        suggested,
    )


def duplicate(db, identity):
    return db.scalar(
        text(
            "SELECT version FROM dataset_versions WHERE org_id=:org AND dataset_id=:id AND checksum=:checksum"
        ),
        identity,
    )


BATCH = text("""
WITH batch AS (
 SELECT * FROM jsonb_to_recordset(CAST(:rows AS jsonb))
 AS x(id uuid,n text,raw jsonb,clean jsonb,errors text[],warnings text[])
), inserted AS (
 INSERT INTO raw_records(id,org_id,version_id,source_key,payload,errors,warnings)
 SELECT id,:org,:vid,n,raw,errors,warnings FROM batch RETURNING id
)
INSERT INTO record_versions(org_id,raw_id,revision,payload)
 SELECT :org,b.id,1,b.clean FROM batch b JOIN inserted i USING(id) WHERE cardinality(b.errors)=0
""")


def persist(db, user, identity, meta, rows, mapping, required, started):
    with stage("Validation", len(rows), "Import identity and version checked."):
        head = meta["headers"]
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(cast(:key as text),0))"),
            {"key": str(identity["id"])},
        )
        if duplicate(db, identity):
            raise HTTPException(409, "This file is already in the dataset history.")
        db.execute(
            text("""INSERT INTO datasets(id,org_id,source_id,name,domain,origin)
           VALUES(:id,:org,:source,:name,:domain,:origin) ON CONFLICT(id) DO NOTHING"""),
            identity,
        )
        version = db.execute(
            text("""INSERT INTO dataset_versions(org_id,dataset_id,version,checksum,metadata)
            SELECT :org,:id,coalesce(max(version),0)+1,:checksum,cast(:metadata as jsonb)
            FROM dataset_versions WHERE dataset_id=:id AND org_id=:org RETURNING id,version"""),
            dict(identity, metadata=json.dumps(dict(meta, mapping=mapping))),
        ).one()
        params = dict(identity, vid=version.id)
    counts = {"total": len(rows), "accepted": 0, "rejected": 0, "missing": 0, "warnings": 0}
    batch = []
    with stage("Normalisation") as event:
        for index, row in enumerate(rows, 2):
            clean, errors, warnings, missing = normalize(row, head, mapping, required)
            event.update(processed=index - 1, rejected=counts["rejected"] + bool(errors))
            counts["missing"] += missing
            counts["warnings"] += len(warnings)
            counts["rejected" if errors else "accepted"] += 1
            batch.append(
                {
                    "id": str(uuid.uuid4()),
                    "n": str(index),
                    "raw": row,
                    "clean": clean,
                    "errors": errors,
                    "warnings": warnings,
                }
            )
            if len(batch) >= 400 or index == len(rows) + 1:
                db.execute(BATCH, dict(params, rows=json.dumps(batch)))
                batch.clear()
        if counts["rejected"]:
            warn(event, "Type errors")
    counts["duration_ms"] = round((time.monotonic() - started) * 1000)
    state = "Needs review" if counts["rejected"] or counts["warnings"] else "Imported"
    with stage("Save import", len(rows)) as saved:
        saved["rejected"] = counts["rejected"]
        db.execute(
            text(
                "INSERT INTO ingestion_jobs(org_id,version_id,state,counts) VALUES(:org,:vid,:state,cast(:counts as jsonb))"
            ),
            dict(params, state=state, counts=json.dumps(counts)),
        )
        db.execute(
            text("""INSERT INTO audit_events(org_id,actor_id,entity_id,action,details)
            VALUES(:org,:actor,:vid,'dataset.imported',cast(:details as jsonb))"""),
            dict(
                params,
                actor=user["member"],
                details=json.dumps(dict(counts, checksum=identity["checksum"])),
            ),
        )
    return {"id": identity["id"], "version": version.version, "counts": counts, "state": state}


LIST = """SELECT d.id,d.name,d.domain,d.origin,s.name AS source,d.source_id,v.id AS version_id,
 v.version,v.created_at,v.checksum,v.metadata,j.counts,j.state
 FROM datasets d JOIN data_sources s ON s.id=d.source_id
 JOIN dataset_versions v ON d.id=v.dataset_id JOIN ingestion_jobs j ON j.version_id=v.id
 WHERE d.org_id=:org """


def get_version(db, user, dataset_id, version=None):
    rec = (
        db.execute(
            text(
                LIST
                + " AND d.id=:id "
                + ("AND v.version=:version " if version else "")
                + "ORDER BY v.version DESC LIMIT 1"
            ),
            {"org": user["org_id"], "id": dataset_id, "version": version},
        )
        .mappings()
        .first()
    )
    if not rec:
        raise HTTPException(404, "Dataset version not found.")
    return dict(rec)


REQUIRED_SOURCE = Form()
OPTIONAL_FILE = File(None)


def router(User, Db):
    routes = APIRouter(prefix="/api/v1/datasets", tags=["Datasets"])

    @routes.get("/samples")
    def samples(user=User):
        return list(catalogue()) if user["role"] != "analyst" else []

    @routes.post("/upload")
    def upload(
        source_id: uuid.UUID = REQUIRED_SOURCE,
        name: str = Form(),
        file: UploadFile | None = OPTIONAL_FILE,
        sample: str | None = Form(None),
        user=User,
        db=Db,
    ):
        identity, meta, rows, required, fields, mapping = read_input(
            source_id, name, file, sample, db, user
        )
        return dict(
            **identity,
            **meta,
            total=len(rows),
            preview=rows[:20],
            types=[
                infer([r[i] for r in rows[:100] if len(r) > i])
                for i in range(len(meta["headers"]))
            ],
            required=required,
            fields=fields,
            mapping=mapping,
            duplicate=duplicate(db, identity),
        )

    @routes.post("/{dataset_id}/confirm-mapping", status_code=201)
    def confirm(
        dataset_id: uuid.UUID,
        source_id: uuid.UUID = REQUIRED_SOURCE,
        name: str = Form(),
        checksum: str = Form(),
        mapping: str = Form(),
        file: UploadFile | None = OPTIONAL_FILE,
        sample: str | None = Form(None),
        user=User,
        db=Db,
    ):
        start = time.monotonic()
        identity, meta, rows, required, fields, _ = read_input(
            source_id, name, file, sample, db, user
        )
        with stage("Mapping", len(rows), "Required field mappings verified."):
            if identity["id"] != dataset_id or identity["checksum"] != checksum:
                raise HTTPException(409, "File or dataset changed. Preview again.")
            try:
                selected = json.loads(mapping)
            except ValueError:
                fail("Invalid mapping.")
            if (
                not isinstance(selected, dict)
                or not set(required) <= selected.keys()
                or not selected.keys() <= set(fields)
                or not all(isinstance(v, str) and v in meta["headers"] for v in selected.values())
                or len(set(selected.values())) != len(selected)
            ):
                fail("Map every required field to a different valid column.")
        return persist(db, user, identity, meta, rows, selected, required, start)

    @routes.get("")
    def datasets(
        user=User, db=Db, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)
    ):
        return [
            dict(row)
            for row in db.execute(
                text(
                    "SELECT * FROM (SELECT DISTINCT ON (d.id) "
                    + LIST.removeprefix("SELECT ")
                    + " ORDER BY d.id,v.version DESC) q ORDER BY created_at DESC,id LIMIT :n OFFSET :off"
                ),
                {"org": user["org_id"], "n": limit, "off": offset},
            ).mappings()
        ]

    @routes.get("/{dataset_id}")
    def detail(dataset_id: uuid.UUID, user=User, db=Db):
        return get_version(db, user, dataset_id)

    @routes.get("/{dataset_id}/versions")
    def versions(dataset_id: uuid.UUID, user=User, db=Db):
        get_version(db, user, dataset_id)
        return [
            dict(r)
            for r in db.execute(
                text(LIST + " AND d.id=:id ORDER BY v.version DESC"),
                {"org": user["org_id"], "id": dataset_id},
            ).mappings()
        ]

    @routes.get("/{dataset_id}/preview")
    def preview(
        dataset_id: uuid.UUID,
        version: int | None = Query(None, ge=1),
        status: str = Query("all", pattern="^(all|accepted|rejected|warnings)$"),
        offset: int = Query(0, ge=0),
        user=User,
        db=Db,
    ):
        record = get_version(db, user, dataset_id, version)
        condition = {
            "all": "TRUE",
            "accepted": "cardinality(errors)=0",
            "rejected": "cardinality(errors)>0",
            "warnings": "cardinality(warnings)>0",
        }[status]
        rows = (
            db.execute(
                text(f"""SELECT r.source_key AS line,r.payload AS raw,r.errors,r.warnings,v.revision,v.payload AS normalized
            FROM raw_records r LEFT JOIN record_versions v ON r.id=v.raw_id AND v.revision=(SELECT max(revision) FROM record_versions WHERE raw_id=r.id)
            WHERE r.org_id=:org AND r.version_id=:id AND {condition}
            ORDER BY r.source_key::int LIMIT 21 OFFSET :off"""),
                {"org": user["org_id"], "id": record["version_id"], "off": offset},
            )
            .mappings()
            .all()
        )
        return dict(**record, rows=[dict(r) for r in rows[:20]], more=len(rows) > 20)

    @routes.get("/{dataset_id}/export")
    def export(
        dataset_id: uuid.UUID,
        version: int | None = Query(None, ge=1),
        status: str = Query("accepted", pattern="^(accepted|rejected)$"),
        user=User,
        db=Db,
    ):
        record = get_version(db, user, dataset_id, version)
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        if status == "rejected":
            writer.writerow(
                ["record", "errors", "extra_cells", *map(safe_csv, record["metadata"]["headers"])]
            )
            for line, errors, row in db.execute(
                text(
                    """SELECT source_key,errors,payload FROM raw_records WHERE org_id=:org AND version_id=:id AND cardinality(errors)>0 ORDER BY source_key::int"""
                ),
                {"org": user["org_id"], "id": record["version_id"]},
            ):
                n = len(record["metadata"]["headers"])
                writer.writerow(
                    [
                        line,
                        " | ".join(errors),
                        json.dumps(row[n:]),
                        *map(safe_csv, row[:n]),
                        *([""] * max(n - len(row), 0)),
                    ]
                )
        else:
            fields = list(record["metadata"]["mapping"])
            for key in ("currency", "freight_currency"):
                if key not in fields and (key == "currency" or "freight" in fields):
                    fields.append(key)
            writer.writerow(fields)
            for row in db.scalars(
                text("""SELECT v.payload FROM raw_records r JOIN record_versions v ON v.raw_id=r.id AND v.revision=(SELECT max(revision) FROM record_versions WHERE raw_id=r.id)
            WHERE r.org_id=:org AND r.version_id=:id ORDER BY r.source_key::int"""),
                {"org": user["org_id"], "id": record["version_id"]},
            ):
                writer.writerow([safe_csv(row.get(k) or "") for k in fields])
        return Response(
            "\ufeff" + out.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{status}-v{record["version"]}.csv"'
            },
        )

    return routes
