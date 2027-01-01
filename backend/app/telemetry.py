"""Request-local timings. Persist allowlisted diagnostics separately from domain transactions."""

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from time import perf_counter

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

trace = ContextVar("pipeline", default=None)

GUIDANCE = {
    "Missing columns": (
        "Required fields could not be detected.",
        "Map the missing columns or supply a corrected file.",
    ),
    "Invalid mapping": (
        "The mapping does not match the preview.",
        "Preview again and select a unique column for each required field.",
    ),
    "Unsupported encoding": (
        "The file could not be decoded.",
        "Save as UTF-8 CSV or a single-sheet XLSX.",
    ),
    "Type errors": (
        "Some rows failed field checks.",
        "Export rejected rows, correct their values and reimport.",
    ),
    "Database unavailable": (
        "The database operation did not complete.",
        "Check PostgreSQL connectivity, then retry the same operation.",
    ),
    "Model unavailable": (
        "Local model assets are unavailable.",
        "Restore the configured model files before retrying.",
    ),
    "Small sample": (
        "Some peer groups are too small to score.",
        "Collect more comparable rows or check peer settings.",
    ),
    "ERP unavailable": (
        "The simulated ERP feed disconnected.",
        "Retry the simulated import. Existing versions are reused.",
    ),
    "Conflict": (
        "The operation conflicts with saved data.",
        "Check the latest version or decision before retrying.",
    ),
    "Input rejected": (
        "The input failed validation.",
        "Check the file format, required fields and data types.",
    ),
    "Interrupted": (
        "Processing stopped before completion.",
        "Inspect the last saved result and retry the same operation.",
    ),
}


def scope(dataset=None, org=None):
    ctx = trace.get()
    if ctx is not None:
        if dataset:
            ctx["dataset"] = dataset
        if org:
            ctx["org"] = org


def warn(event, category, status="Warning"):
    summary, action = GUIDANCE[category]
    event.update(category=category, status=status, summary=summary, next_action=action)


def failure(stage, error):
    msg = str(getattr(error, "detail", "")).lower()
    if isinstance(error, SQLAlchemyError):
        return "Database unavailable"
    if getattr(error, "status_code", None) == 409:
        return "Conflict"
    if stage == "ERP connector":
        return "ERP unavailable"
    if stage in ("Embeddings", "Model loading"):
        return "Model unavailable"
    if "encoding" in msg or "binary" in msg:
        return "Unsupported encoding"
    if stage == "Mapping":
        return "Invalid mapping"
    if "column" in msg:
        return "Missing columns"
    return (
        "Input rejected" if getattr(error, "status_code", None) in (413, 422) else "Interrupted"
    )


@contextmanager
def stage(name, processed=0, summary="Stage completed."):
    ctx = trace.get()
    event = {
        "stage": name,
        "started_at": datetime.now(UTC),
        "processed": processed,
        "rejected": 0,
        "category": None,
        "status": "Complete",
        "summary": summary,
        "next_action": "No action needed.",
    }
    start = perf_counter()
    try:
        yield event
    except Exception as exc:
        warn(event, failure(name, exc), "Failed")
        raise
    finally:
        elapsed = event.pop("active_ms", 1000 * (perf_counter() - start)) - event.pop(
            "subtract_ms", 0
        )
        event.update(ended_at=datetime.now(UTC), duration_ms=round(max(0, elapsed), 3))
        if ctx is not None:
            ctx["events"].append(dict(event, dataset_id=ctx.get("dataset")))


def flush(engine, ctx):
    if not ctx.get("org") or not ctx["events"]:
        return
    try:
        with engine.begin() as db:
            db.execute(text("SELECT set_config('sg.org',:org,true)"), {"org": str(ctx["org"])})
            db.execute(
                text("""INSERT INTO pipeline_events(org_id,request_id,dataset_id,stage,started_at,ended_at,duration_ms,
            processed,rejected,status,category,summary,next_action) VALUES(:org,:rid,:dataset_id,:stage,:started_at,:ended_at,
            :duration_ms,:processed,:rejected,:status,:category,:summary,:next_action)"""),
                [dict(e, org=ctx["org"], rid=ctx["rid"]) for e in ctx["events"]],
            )
    except SQLAlchemyError:
        logging.getLogger("uvicorn.error").warning(
            "Diagnostics unavailable request_id=%s", ctx["rid"]
        )
