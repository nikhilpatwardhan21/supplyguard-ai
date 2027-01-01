"""Compile only glossary-owned expressions. Reader connections never use the app role."""

import json
import os
from functools import lru_cache
from time import perf_counter
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
from sqlglot import exp, parse
from sqlglot.errors import ParseError

from app.db import engine
from app.glossary import SHIP, metrics, search
from app.planner import Guidance, Plan, interpret
from app.security import cookie, digest
from app.telemetry import scope, stage


@lru_cache
def reader(database):
    return create_engine(
        engine().url.set(
            username="sg_reader", password=os.environ["ANALYTICS_PASSWORD"], database=database
        ),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 4},
    )


def compile_plan(plan):
    plan = Plan.model_validate(plan.model_dump())
    m = metrics[plan.metric]
    args = {"cap": plan.limit}
    conditions = [m.where]
    columns = [
        "date_trunc('month',day)::date AS month" if g == "month" else g for g in plan.groups
    ]
    formula = m.formula
    if m.currency == "currency":
        formula += " FILTER(WHERE currency IS NOT NULL)"
    columns.append(formula + " AS value")
    if m.view == SHIP:
        columns.extend(
            [
                "count(delay) AS eligible",
                "count(*) FILTER(WHERE delay IS NULL) AS excluded_dates",
                "count(*) FILTER(WHERE delay>0) AS late",
                "count(*) FILTER(WHERE identified) AS identified_count",
            ]
        )
    if m.extra:
        columns.append(m.extra)
    for i, (name, value) in enumerate(plan.filters.items()):
        conditions.append(f"lower({name})=:f{i}")
        args[f"f{i}"] = value.lower()
    if plan.start:
        conditions.append("day>=:start AND day<:end")
        args.update(start=plan.start, end=plan.end)
    sql = f"SELECT {', '.join(columns)} FROM analytics.{m.view} WHERE " + " AND ".join(conditions)
    if plan.groups:
        sql += " GROUP BY " + ", ".join(str(n + 1) for n in range(len(plan.groups)))
    having = []
    if plan.minimum is not None:
        having.append("count(delay)>=:minimum")
        args["minimum"] = plan.minimum
    if plan.above is not None:
        having.append(m.formula + ">:above")
        args["above"] = plan.above
    if having:
        sql += " HAVING " + " AND ".join(having)
    sort = "month" if plan.group == "month" and plan.limit > 10 else "value"
    sql += (
        f" ORDER BY {sort} {plan.sort} NULLS LAST"
        + "".join(", " + g + " ASC NULLS LAST" for g in plan.groups if g != sort)
        + " LIMIT :cap"
    )
    validate(sql, m.view)
    return sql, args


def validate(sql, view):
    try:
        statements = parse(sql, read="postgres")
    except ParseError as exc:
        raise ValueError("Malformed SQL") from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise ValueError("Expected a single SELECT")
    tree = statements[0]
    tables = list(tree.find_all(exp.Table))
    if (
        view not in {m.view for m in metrics.values()}
        or len(tables) != 1
        or tables[0].db != "analytics"
        or tables[0].name != view
        or tables[0].catalog
        or len(list(tree.find_all(exp.Select))) != 1
        or tree.args.get("locks")
        or tree.find(exp.Into, exp.Join, exp.With, exp.Subquery, exp.Anonymous, exp.Dot)
        or not isinstance(tree.args.get("limit"), exp.Limit)
        or not isinstance(tree.args["limit"].expression, exp.Placeholder)
        or tree.args["limit"].expression.name != "cap"
    ):
        raise ValueError("Unapproved query structure")
    for f in tree.find_all(exp.Func):
        if f.sql_name() not in {
            "OR",
            "AND",
            "COUNT",
            "SUM",
            "AVG",
            "CAST",
            "NULLIF",
            "GREATEST",
            "LOWER",
            "TIMESTAMP_TRUNC",
            "DATE_TRUNC",
        }:
            raise ValueError("Unapproved function " + f.sql_name())


def check(plan, rows):
    m = metrics[plan.metric]
    groups = set()
    for row in rows:
        key = tuple(row[g] for g in plan.groups)
        if key in groups or "value" not in row or len(rows) > plan.limit:
            raise RuntimeError("Invalid result grain")
        groups.add(key)
        v = row["value"]
        if v is not None and (
            m.unit == "ratio" and not 0 <= v <= 1 or m.unit == "money" and not row[m.currency]
        ):
            raise RuntimeError("Invalid unit")
        if "eligible" in row:
            n = row["eligible"]
            if not 0 <= row["late"] <= n <= row["identified_count"]:
                raise RuntimeError("Invalid shipment counts")
            if m.unit == "ratio" and (
                bool(n) != (v is not None)
                or n
                and abs(
                    float(v)
                    - (row["late"] if plan.metric == "late_delivery_rate" else n - row["late"])
                    / n
                )
                > 1e-8
            ):
                raise RuntimeError("Invalid rate")
        if "month" in row and row["month"] and row["month"].day != 1:
            raise RuntimeError("Invalid date")
    if rows and m.view == SHIP and not any(r["identified_count"] for r in rows):
        raise Guidance(
            "No reliable shipment IDs. Map shipment_id and check the vendor and date columns."
        )
    if rows and m.view == SHIP and not any(r["eligible"] for r in rows):
        raise Guidance("No usable delivery dates. Check scheduled and delivered dates.")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=400)
    dataset_id: UUID | None = None
    previous: UUID | None = None


class Feedback(BaseModel):
    helpful: bool


HISTORY = """ FROM analytics_query_runs r JOIN analytics_messages m ON m.id=r.message_id
JOIN analytics_conversations c ON c.id=m.conversation_id WHERE c.owner_id=:member AND c.org_id=:org"""


def router(User, Db):
    routes = APIRouter(prefix="/api/v1/analytics")

    @routes.get("/glossary")
    def glossary(q: str = "", user=User):
        return {k: metrics[k].definition() for k in (search(q[:200].lower()) if q else metrics)}

    @routes.get("/history")
    def history(user=User, db=Db):
        return (
            db.execute(
                text(
                    "SELECT r.id,r.created_at,r.plan,r.duration_ms,r.feedback"
                    + HISTORY
                    + " ORDER BY r.created_at DESC LIMIT 30"
                ),
                {"member": user["member"], "org": user["org_id"]},
            )
            .mappings()
            .all()
        )

    @routes.post("/{run}/feedback")
    def feedback(run: UUID, data: Feedback, user=User, db=Db):
        if not db.execute(
            text(
                "UPDATE analytics_query_runs SET feedback=:vote WHERE id=:run AND id IN (SELECT r.id"
                + HISTORY
                + ")"
            ),
            {"run": run, "vote": data.helpful, "member": user["member"], "org": user["org_id"]},
        ).rowcount:
            raise HTTPException(404, "Answer not found.")
        return {"saved": True}

    @routes.post("/ask")
    def ask(data: Question, request: Request, user=User, db=Db):
        start = perf_counter()
        ids = {"member": user["member"], "org": user["org_id"]}
        previous = None
        if data.previous:
            saved = db.scalar(
                text("SELECT r.plan" + HISTORY + " AND r.id=:id"), dict(**ids, id=data.previous)
            )
            if not saved:
                raise HTTPException(404, "Answer not found.")
            if (
                saved["filters"]
                and not (data.dataset_id and list(saved["filters"]) == ["dataset"])
                and not search(data.question.lower())
            ):
                return {
                    "state": "clarify",
                    "message": "Restate the metric and quoted filters. Private filter values are not stored.",
                }
            previous = Plan(
                **{k: v for k, v in saved.items() if k in Plan.model_fields and k != "filters"}
            )
        try:
            plan = interpret(data.question, previous)
            if data.dataset_id:
                name = db.scalar(
                    text("SELECT name FROM datasets WHERE id=:id"), {"id": data.dataset_id}
                )
                if name is None:
                    raise HTTPException(404, "Dataset not found.")
                if (
                    db.scalar(
                        text("SELECT count(*) FROM datasets WHERE lower(name)=lower(:n)"),
                        {"n": name},
                    )
                    != 1
                ):
                    raise Guidance(
                        "More than one dataset has this name. Use a unique name or specify a system filter."
                    )
                plan = Plan(**{**plan.model_dump(), "filters": {**plan.filters, "dataset": name}})
            sql, args = compile_plan(plan)
            timeout = max(1, min(15, int(os.getenv("SQL_TIMEOUT_SECONDS", "5"))))
            if data.dataset_id:
                scope(data.dataset_id)
            with stage("SQL execution", summary="Read-only query completed.") as event:
                with reader(db.engine.url.database).begin() as conn:
                    conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                    conn.exec_driver_sql(f"SET LOCAL statement_timeout='{timeout}s'")
                    conn.execute(
                        text("SELECT set_config('sg.ticket',:ticket,true)"),
                        {"ticket": digest(request.cookies[cookie])},
                    )
                    if conn.scalar(text("SELECT analytics.workspace()")) != user["org_id"]:
                        raise HTTPException(403, "Workspace access expired.")
                    rows = [dict(row) for row in conn.execute(text(sql), args).mappings()]
                event["processed"] = len(rows)
            check(plan, rows)
        except Guidance as e:
            return {"state": e.state, "message": str(e)}
        except (ValueError, OverflowError):
            return {
                "state": "clarify",
                "message": "Check the requested grouping, limit, filters and dates against the glossary.",
            }
        ms = round((perf_counter() - start) * 1000)
        context = plan.context()
        safe = json.dumps({**context, "filters": dict.fromkeys(plan.filters, "[redacted]")})
        run = db.scalar(
            text("""WITH c AS (INSERT INTO analytics_conversations(org_id,owner_id,context)
        VALUES(:org,:member,cast(:safe AS jsonb)) RETURNING id),
        m AS (INSERT INTO analytics_messages(org_id,conversation_id,body) SELECT :org,id,:name FROM c RETURNING id)
        INSERT INTO analytics_query_runs(org_id,message_id,plan,duration_ms,state)
        SELECT :org,id,cast(:safe AS jsonb),:ms,'answered' FROM m RETURNING id"""),
            dict(**ids, safe=safe, name=plan.metric, ms=ms),
        )
        return {
            "id": run,
            "state": "answered",
            "rows": rows,
            "plan": context,
            "sql": sql,
            "parameters": args,
            "duration_ms": ms,
            "metric": metrics[plan.metric].definition(),
        }

    return routes
