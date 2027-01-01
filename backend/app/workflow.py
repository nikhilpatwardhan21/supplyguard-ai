"""Resumable LangGraph transitions. The PostgreSQL snapshot and domain writes commit together."""

import json
from time import monotonic
from typing import Literal, TypedDict
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app import review_tools as tools
from app.match_api import audit, writable
from app.quality_api import run_quality
from app.review_tools import get_record, one, validate_changes


class Subject(BaseModel):
    kind: Literal["issue", "match"]
    id: UUID


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epoch: int = Field(ge=0)
    request_id: UUID
    notes: str = Field(default="", max_length=1500)
    changes: dict[str, str] = Field(default_factory=dict, max_length=40)
    confirm_conflicts: bool = False


class State(TypedDict):
    thread_id: str
    phase: str


ACTIONS = {
    "approve": "Approved",
    "reject": "Rejected",
    "modify": "Review",
    "request-review": "Second review",
    "distinct": "Distinct",
    "defer": "Deferred",
    "reverse": "Reversed",
}
REVIEW = {"Review", "Deferred", "Second review"}


def lock(db, key):
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(cast(:key as text),0))"),
        {"key": str(key)},
    )


def fetch(db, id, locked=False):
    return one(
        db,
        "SELECT id,thread_id,state,epoch,snapshot,updated_at FROM investigation_runs WHERE id=:id"
        + (" FOR UPDATE" if locked else ""),
        id=id,
    )


def subject(db, kind, id):
    if kind == "match":
        row = one(
            db,
            """SELECT c.score,c.evidence,m.version FROM duplicate_candidates c
            JOIN model_versions m ON m.id=c.model_id WHERE c.id=:id""",
            id=id,
        )
        ev = row["evidence"]
        return {
            "subject": str(id),
            "ids": [ev["source"], ev["target"]],
            "type": "Product match",
            "severity": "Review",
            "score": row["score"],
            "model": row["version"],
            "evidence": ev,
        }
    row = one(
        db,
        """SELECT q.raw_id,q.severity,k.name,q.evidence,q.run_id,r.version_id,r.metrics->>'score' AS score
        FROM quality_issues q JOIN quality_rules k ON k.id=q.rule_id JOIN quality_runs r ON r.id=q.run_id WHERE q.id=:id""",
        id=id,
    )
    return {
        "subject": str(id),
        "ids": [str(row["raw_id"])],
        "type": row["name"],
        "severity": row["severity"],
        "model": "Quality rules v1",
        "evidence": row["evidence"],
        "run": str(row["run_id"]),
        "before_score": row["score"],
    }


def evidence(db, s):
    records = [get_record(db, UUID(i)) for i in s["ids"]]
    s["records"] = records
    r = records[0]
    s["facts"] = {
        f.__name__: f(db, r)
        for f in [
            tools.get_related_records,
            tools.retrieve_duplicate_candidates,
            tools.get_quality_rules,
            tools.calculate_price_statistics,
            tools.get_supplier_information,
            tools.get_previous_corrections,
        ]
    }
    if len(records) == 2:
        s["facts"]["previous_decisions"] = [
            dict(v)
            for v in db.execute(
                text(
                    """SELECT details,created_at::text FROM audit_events WHERE entity_id=:id AND action='match.review' ORDER BY created_at DESC LIMIT 10"""
                ),
                {"id": s["subject"]},
            ).mappings()
        ]
    s["impact"] = tools.estimate_impact(records)
    s["report"] = tools.create_proposal(s)
    from app.local_summary import explain

    explain(s["report"])
    s["changes"] = {}
    s["proposed"] = s["report"]["proposed"]
    s["validation"] = (
        "Confirm identity and resolve conflicts."
        if len(records) == 2
        else "Waiting for a verified correction."
    )


def check_current(db, s, reverse):
    for key in sorted({r["dataset_id"] for r in s["records"]}):
        lock(db, key)
    for i, r in enumerate(s["records"]):
        if (
            not reverse
            and len(s["records"]) == 2
            and r["revision"] != s["evidence"].get(("source_revision", "target_revision")[i], 1)
        ):
            raise HTTPException(
                409, "Matching evidence has expired. Compare the current catalogues again."
            )
        now = get_record(db, UUID(r["id"]))
        expected = s["applied"][i] if reverse else r["base"]
        if (
            now["base"] != expected
            or now["latest"] != r["version"]
            or now["canonical"] != (s.get("canonical") if reverse else None)
        ):
            raise HTTPException(
                409, "Record changed or already merged. Review the latest version."
            )
        if not reverse and not now["base"]:
            raise HTTPException(422, "Repair and reimport rejected rows first.")
    if not reverse and s.get("run"):
        latest = db.scalar(
            text(
                "SELECT id FROM quality_runs WHERE version_id=:v ORDER BY created_at DESC LIMIT 1"
            ),
            {"v": s["records"][0]["version_id"]},
        )
        if str(latest) != s["run"]:
            raise HTTPException(409, "A newer quality report exists. Open the latest issue.")


def apply(db, user, s, reverse):
    org = user["org_id"]
    rows = s["records"]
    final = s["proposed"]
    if len(rows) == 2:
        if reverse:
            db.execute(
                text(
                    "UPDATE duplicate_clusters SET active=false WHERE canonical_id=:id AND active"
                ),
                {"id": s["canonical"]},
            )
        else:
            canonical = db.scalar(
                text("""INSERT INTO products(org_id,raw_id,sku,name,price,currency)
            VALUES(:org,:raw,:sku,:name,:price,:currency) RETURNING id"""),
                {
                    "org": org,
                    "raw": rows[0]["id"],
                    "sku": final["sku"],
                    "name": final["name"],
                    "price": final.get("price") if final.get("currency") else None,
                    "currency": final.get("currency"),
                },
            )
            s["canonical"] = str(canonical)
            for r in rows:
                db.execute(
                    text(
                        "INSERT INTO duplicate_clusters(org_id,canonical_id,member_id) VALUES(:org,:canonical,:member)"
                    ),
                    {"org": org, "canonical": canonical, "member": r["id"]},
                )
    versions = []
    s["final"] = []
    for r in rows:
        data = r["fields"].copy()
        if not reverse:
            if len(rows) == 1:
                data = final
            else:
                # Preserve each source key, keep canonical identity in the cluster.
                data.update(
                    {
                        k: v
                        for k, v in final.items()
                        if k not in ("sku", "source") and v is not None
                    }
                )
        revision = r["revision"] + (2 if reverse else 1)
        new = db.scalar(
            text("""INSERT INTO record_versions(org_id,raw_id,revision,payload,restored)
            VALUES(:org,:raw,:revision,cast(:data as jsonb),:restore) RETURNING id"""),
            {
                "org": org,
                "raw": r["id"],
                "revision": revision,
                "data": json.dumps(data),
                "restore": reverse,
            },
        )
        versions.append(str(new))
        s["final"].append({"revision": revision, "fields": data, "id": str(new)})
    s["reversed" if reverse else "applied"] = versions


def decide(db, user, case, action, cmd):
    s = case["snapshot"]
    reverse = action == "reverse"
    if case["epoch"] != cmd.epoch or (
        case["state"] != "Approved" if reverse else case["state"] not in REVIEW
    ):
        raise HTTPException(409, "This decision is stale. Refresh the queue.")
    pair = len(s["ids"]) == 2
    if action == "distinct" and not pair:
        raise HTTPException(422, "Only a product pair can be marked distinct.")
    if cmd.changes and action != "modify":
        raise HTTPException(422, "Save and review edits separately before approving.")
    if pair:
        lock(db, s["subject"])
        if action == "approve":
            latest = db.scalar(
                text(
                    """SELECT details->>'state' FROM audit_events WHERE entity_id=:id AND action='match.review' ORDER BY created_at DESC LIMIT 1"""
                ),
                {"id": s["subject"]},
            )
            if latest == "Distinct":
                raise HTTPException(
                    409, "This pair was marked distinct. Reopen it in Product matching first."
                )
    if action in ("modify", "approve", "reverse"):
        check_current(db, s, reverse)
    if action == "modify":
        if not cmd.changes:
            raise HTTPException(422, "Provide at least one field.")
        s["changes"] = s["changes"] | cmd.changes
        s["proposed"] = validate_changes(s, s["changes"])
        s["validation"] = "Field checks passed. Human approval required."
    if action == "request-review":
        s["requester"] = str(user["member"])
    if action == "approve":
        if s.get("requester") == str(user["member"]):
            raise HTTPException(403, "A different reviewer must approve this request.")
        if pair and s["report"]["conflicts"] and not cmd.confirm_conflicts:
            raise HTTPException(422, "Acknowledge the conflicting attributes first.")
        s["proposed"] = validate_changes(s, s["changes"])
    if action in ("approve", "reverse"):
        apply(db, user, s, reverse)
        s["validation"] = (
            "Previous values restored in a new revision."
            if reverse
            else "Approved changes committed."
        )
    if pair:
        audit(
            db,
            user,
            UUID(s["subject"]),
            "match.review",
            {"state": ACTIONS[action], "workflow": str(case["id"])},
        )
    if s["records"][0]["base"]:
        proposal = db.scalar(
            text("""INSERT INTO remediation_proposals(org_id,investigation_id,base_id,changes,state)
            VALUES(:org,:case,:base,cast(:data as jsonb),:state) RETURNING id"""),
            {
                "org": user["org_id"],
                "case": case["id"],
                "base": s["applied"][0] if reverse else s["records"][0]["base"],
                "data": json.dumps(s["proposed"]),
                "state": ACTIONS[action],
            },
        )
        db.execute(
            text("""INSERT INTO approval_decisions(org_id,proposal_id,actor_id,decision,comments)
            VALUES(:org,:proposal,:actor,:state,:notes)"""),
            {
                "org": user["org_id"],
                "proposal": proposal,
                "actor": user["member"],
                "state": ACTIONS[action],
                "notes": cmd.notes,
            },
        )
    s["outcome"] = ACTIONS[action]
    return "Refresh" if action in ("approve", "reverse") else ACTIONS[action]


def advance(db, user, case, action, cmd):
    from app.telemetry import scope, stage

    records = case["snapshot"].get("records", [])
    if records:
        scope(records[0].get("dataset_id"))
    with stage("Remediation", len(records), "Workflow step: " + (action or case["state"])):
        return _advance(db, user, case, action, cmd)


def _advance(db, user, case, action, cmd):
    start = monotonic()
    s = case["snapshot"]
    phase = case["state"]
    info = {
        "actor": user["name"],
        "actor_id": str(user["member"]),
        "workflow": str(case["id"]),
        "from": phase,
    }
    if cmd:
        phase = decide(db, user, case, action, cmd)
        info.update(
            command=cmd.model_dump(mode="json"),
            decision=action,
            notes=cmd.notes,
            original=[r["fields"] for r in s["records"]],
            proposed=s["proposed"],
            final=s.get("final", []),
            model=s["model"],
            affected=s["ids"],
            canonical=s.get("canonical"),
        )
    elif phase == "Gather":
        evidence(db, s)
        phase = "Review"
        info.update(
            tools=[
                "get_record",
                *s["facts"],
                "compare_product_attributes",
                "estimate_impact",
                "create_proposal",
            ],
            result=s["validation"],
        )
    elif phase == "Refresh":
        metrics = []
        for key in sorted({r["dataset_id"] for r in s["records"]}):
            lock(db, key)
        for r in s["records"]:
            report = run_quality(UUID(r["dataset_id"]), None, r["version"], user, db)
            m = report["metrics"]
            metrics.append(
                {
                    "dataset": r["dataset"],
                    "score": m["score"],
                    "issues": m["issue_count"],
                    "run": str(report["run_id"]),
                }
            )
        s["metrics"] = metrics
        info["metrics"] = metrics
        phase = s["outcome"]
    else:
        return phase
    info.update(state=phase, epoch=case["epoch"] + 1, ms=round((monotonic() - start) * 1000))
    db.execute(
        text("""UPDATE investigation_runs SET epoch=epoch+1,updated_at=clock_timestamp(),state=:phase,
        snapshot=cast(:data as jsonb) WHERE id=:id"""),
        {"phase": phase, "data": json.dumps(s), "id": case["id"]},
    )
    db.execute(
        text("""INSERT INTO investigation_steps(org_id,investigation_id,step,evidence)
       VALUES(:org,:id,:step,cast(:data as jsonb))"""),
        {
            "org": user["org_id"],
            "id": case["id"],
            "step": action or case["state"],
            "data": json.dumps(info),
        },
    )
    audit(db, user, case["id"], "workflow." + (action or case["state"]), info)
    return phase


def transaction(engine, user, fn):
    for attempt in range(2):
        try:
            with engine.begin() as db:
                db.execute(
                    text("SELECT set_config('sg.org',:org,true)"), {"org": str(user["org_id"])}
                )
                db.execute(text("SET LOCAL lock_timeout='5s'"))
                db.execute(text("SET LOCAL statement_timeout='45s'"))
                return fn(db)
        except OperationalError:
            if attempt:
                raise


def drive(engine, user, id, action=None, cmd=None):
    # Each graph transition commits its durable next node with all writes.
    # Resumption loads the row again, including after a lost HTTP response.
    def node(name):
        def run(state: State):
            def step(db):
                case = fetch(db, id, True)
                if name == "decision":
                    old = db.scalar(
                        text("""SELECT evidence FROM investigation_steps WHERE investigation_id=:id
                        AND evidence->'command'->>'request_id'=:key"""),
                        {"id": id, "key": str(cmd.request_id)},
                    )
                    if old:
                        if (
                            old["decision"] != action
                            or old["command"] != cmd.model_dump(mode="json")
                            or old["actor_id"] != str(user["member"])
                        ):
                            raise HTTPException(409, "Decision key already used.")
                        return case["state"]
                    return advance(db, user, case, action, cmd)
                if case["state"] == name:
                    return advance(db, user, case, None, None)
                return case["state"]

            return {"phase": transaction(engine, user, step)}

        return run

    case = transaction(engine, user, lambda db: fetch(db, id))
    graph = StateGraph(State)
    for name in ["Gather", "decision", "Refresh"]:
        graph.add_node(name, node(name))

    def route(s):
        return s["phase"] if s["phase"] in ("Gather", "Refresh", "decision") else END

    graph.add_conditional_edges(START, route)
    graph.add_conditional_edges("decision", route)
    graph.add_edge("Refresh", END)
    graph.add_edge("Gather", END)
    thread = str(case["thread_id"])
    graph.compile().invoke(
        {"thread_id": thread, "phase": "decision" if cmd else case["state"]},
        {"recursion_limit": 5, "configurable": {"thread_id": thread}},
    )
    return transaction(engine, user, lambda db: fetch(db, id))


def begin(db, user, kind, id):
    lock(db, id)
    prev = db.scalar(
        text("SELECT id FROM investigation_runs WHERE coalesce(issue_id,candidate_id)=:id"),
        {"id": id},
    )
    if prev:
        return prev
    s = subject(db, kind, id)
    return db.scalar(
        text("""INSERT INTO investigation_runs(org_id,issue_id,candidate_id,thread_id,state,snapshot)
        VALUES(:org,:issue,:candidate,:thread,'Gather',cast(:s as jsonb)) RETURNING id"""),
        {
            "org": user["org_id"],
            "issue": id if kind == "issue" else None,
            "candidate": id if kind == "match" else None,
            "thread": uuid4(),
            "s": json.dumps(s),
        },
    )


def router(User, Db, engine):
    routes = APIRouter(prefix="/api/v1", tags=["Investigations"])

    @routes.post("/investigations/{kind}/{subject_id}")
    def launch(kind: Literal["issue", "match"], subject_id: UUID, user=User):
        writable(user)
        key = transaction(engine, user, lambda db: begin(db, user, kind, subject_id))
        return drive(engine, user, key)

    @routes.post("/investigations")
    def start(body: Subject, user=User):
        return launch(body.kind, body.id, user)

    @routes.get("/approvals")
    def queue(user=User, db=Db):
        return [
            dict(r)
            for r in db.execute(
                text("""SELECT id,epoch,state,updated_at,snapshot->>'type' AS type,
            snapshot->'records'->0->>'dataset' AS dataset,snapshot->>'severity' AS severity FROM investigation_runs
            ORDER BY updated_at DESC""")
            ).mappings()
        ]

    @routes.get("/investigations/{id}")
    @routes.get("/investigations/{id}/steps")
    def steps(id: UUID, user=User, db=Db):
        case = fetch(db, id)
        case["steps"] = [
            dict(x)
            for x in db.execute(
                text("""SELECT created_at,step,evidence FROM investigation_steps
            WHERE investigation_id=:id ORDER BY (evidence->>'epoch')::int"""),
                {"id": id},
            ).mappings()
        ]
        return case

    @routes.post("/approvals/{id}/resume")
    def resume(id: UUID, user=User):
        writable(user)
        return drive(engine, user, id)

    @routes.post("/approvals/{id}/{action}")
    def decide_route(
        id: UUID,
        action: Literal[
            "approve", "reject", "modify", "request-review", "distinct", "defer", "reverse"
        ],
        cmd: Decision,
        user=User,
    ):
        writable(user)
        return drive(engine, user, id, action, cmd)

    return routes
