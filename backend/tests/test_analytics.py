"""Run with pytest on conftest's disposable DB. No customer data is exported."""

import csv
import json
import os
import time
from pathlib import Path
from statistics import median

import pytest
from conftest import login
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import engine

BASE = "/api/v1/analytics"


@pytest.fixture(scope="module")
def analyst(api):
    with engine(True).begin() as db:

        def add(sql, **params):
            return db.scalar(text("INSERT INTO " + sql + " RETURNING id"), params)

        org = add("organisations(name) VALUES('Metric lab')")
        member = add("""users(email,name,password_hash) SELECT 'analyst@lab.example.com','Lab',password_hash
        FROM users WHERE email='analyst@north.example.com'""")
        add(
            "organisation_memberships(org_id,user_id,role) VALUES(:o,:u,'analyst')",
            o=org,
            u=member,
        )

        def rows(domain, records):
            source = add(
                "data_sources(org_id,name,domain) VALUES(:o,'Lab '||:d,:d)", o=org, d=domain
            )
            ds = add(
                "datasets(org_id,source_id,name,domain) VALUES(:o,:s,:d,:d)",
                o=org,
                s=source,
                d=domain,
            )
            version = add(
                "dataset_versions(org_id,dataset_id,version,checksum) VALUES(:o,:d,1,'demo')",
                o=org,
                d=ds,
            )
            ids = []
            for n, p in enumerate(records):
                raw = add(
                    "raw_records(org_id,version_id,source_key,payload) VALUES(:o,:v,:k,'{}')",
                    o=org,
                    v=version,
                    k=str(n),
                )
                add(
                    "record_versions(org_id,raw_id,revision,payload) VALUES(:o,:r,1,cast(:p AS jsonb))",
                    o=org,
                    r=raw,
                    p=json.dumps(p),
                )
                ids.append(raw)
            return version, ids

        # Twenty A shipments, four two days late. One repeats with shared freight.
        def line(v, n, day, cost=5):
            return {
                "shipment_id": n,
                "vendor": v,
                "country": "India" if v == "A" else "Peru",
                "mode": "Air" if v == "A" else "Sea",
                "product_group": "Parts",
                "delivered": day,
                "scheduled": "2024-02-10",
                "freight": cost,
                "currency": "USD",
                "amount": 10,
            }

        shipments = [
            line("A", str(i), "2024-02-12" if i < 4 else "2024-02-09") for i in range(20)
        ]
        rows(
            "Shipments",
            shipments
            + [
                shipments[0],
                line("A", "X", None, None),
                line("B", "0", "2024-02-10", 7),
                line("B", None, "2024-02-11", 100),
            ],
        )
        rows(
            "Purchase orders",
            [
                {"amount": n, "currency": c, "order_date": d, "supplier_id": "P1"}
                for n, c, d in [
                    (7, "EUR", "2023-12-21"),
                    (12, "USD", "2024-01-01"),
                    (8, "USD", "2024-02-01"),
                    (None, "USD", "2024-02-02"),
                    (70, None, "2024-03-03"),
                ]
            ],
        )
        _, products = rows(
            "Products",
            [
                {
                    "sku": "x",
                    "manufacturer": "Acme",
                    "unit": "each",
                    "currency": "USD",
                    "price": 3,
                },
                {"sku": "y", "manufacturer": "Acme"},
                {"sku": "y", "manufacturer": "Zen", "price": 4},
            ],
        )
        model = add("model_versions(org_id,name,version) VALUES(:o,'fixture','1')", o=org)
        a, b = sorted(products[1:])
        add(
            "duplicate_candidates(org_id,left_record_id,right_record_id,model_id,score) VALUES(:o,:a,:b,:m,0.8)",
            o=org,
            a=a,
            b=b,
            m=model,
        )
        version, items = rows("Inventory", [{"sku": "x", "unit": "each", "quantity": 7}])
        run = add(
            """quality_runs(org_id,version_id,state,metrics) VALUES(:o,:v,'Complete',cast(:m AS jsonb))""",
            o=org,
            v=version,
            m=json.dumps({"score": 80, "dimensions": {"Completeness": {"score": 90}}}),
        )
        for name in ("Invalid", "Outlier"):
            rule = add("quality_rules(org_id,name,definition) VALUES(:o,:n,'{}')", o=org, n=name)
            add(
                "quality_issues(org_id,rule_id,run_id,raw_id,severity,state,evidence) VALUES(:o,:k,:r,:i,'High','Open','{}')",
                o=org,
                k=rule,
                r=run,
                i=items[0],
            )
    return login(api, "analyst", "lab")


def ask(c, q, prev=None):
    response = c.post(BASE + "/ask", json={"question": q, "previous": prev})
    assert response.status_code == 200, (q, response.text)
    return response.json()


def test_views(analyst):
    from app.analytics import compile_plan, reader
    from app.glossary import metrics
    from app.planner import Plan
    from app.security import cookie, digest

    db = reader(os.environ["PGDATABASE"])
    with db.begin() as conn:
        assert conn.scalar(text("SHOW transaction_read_only")) == "on"
        conn.execute(
            text("SELECT set_config('sg.org',:org,true)"),
            {"org": analyst.get("/api/v1/auth/me").json()["org_id"]},
        )
        assert conn.scalar(text("SELECT count(*) FROM analytics.product_quality")) == 0
        conn.execute(
            text("SELECT set_config('sg.ticket',:d,true)"), {"d": digest(analyst.cookies[cookie])}
        )
        for k in metrics:
            sql, args = compile_plan(Plan(metric=k))
            conn.execute(text(sql), args).all()
        assert conn.scalar(text("SELECT count(*) FROM analytics.product_quality")) == 3
    for sql in [
        "SELECT * FROM users",
        "SELECT * FROM sessions",
        "SELECT * FROM analytics.current_rows",
        "UPDATE raw_records SET payload='{}' WHERE false",
        "DELETE FROM analytics.product_quality WHERE false",
    ]:
        with pytest.raises(DBAPIError), db.begin() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ WRITE")
            conn.exec_driver_sql(sql)
    data = ask(
        analyst, "Which vendors have at least 20 shipments and more than 15% late deliveries?"
    )
    assert data["rows"] == [
        {
            "vendor": "A",
            "eligible": 20,
            "late": 4,
            "excluded_dates": 1,
            "identified_count": 21,
            "value": 0.2,
        }
    ], data
    assert ask(analyst, "Freight by country")["rows"] == [
        {"country": "India", "freight_currency": "USD", "value": 100, "excluded": 1},
        {"country": "Peru", "freight_currency": "USD", "value": 7, "excluded": 1},
    ]


def test_fences(api, analyst):
    from app.analytics import validate
    from app.glossary import PRODUCT
    from app.planner import Plan

    for expr in [
        "pg_sleep(1)",
        "pg_read_file('x')",
        "current_user",
        "set_config('sg.org','x',true)",
        "(SELECT count(*) FROM users)",
        "1; DELETE FROM users",
    ]:
        with pytest.raises(ValueError):
            validate(f"SELECT {expr} FROM analytics.product_quality LIMIT :cap", PRODUCT)
    for field in [
        {"group": "pg_catalog"},
        {"limit": 99999},
        {"filters": {"1=1": "a"}},
        {"metric": "users"},
    ]:
        with pytest.raises(ValueError):
            Plan(**{"metric": "products", **field})
    assert (
        analyst.post(
            BASE + "/ask", json={"question": "total products", "sql": "select 1"}
        ).status_code
        == 422
    )
    data = ask(analyst, 'shipment count by vendor country="India"')
    run = data["id"]
    assert data["rows"][0]["value"] == 20 and "india" not in data["sql"].lower()
    assert "india" not in analyst.get(BASE + "/history").text.lower()
    assert analyst.post(f"{BASE}/{run}/feedback", json={"helpful": True}).status_code == 200
    outsider = login(api)
    assert (
        outsider.post(BASE + "/ask", json={"question": "top five", "previous": run}).status_code
        == 404
    )
    assert outsider.post(f"{BASE}/{run}/feedback", json={"helpful": False}).status_code == 404
    assert run not in outsider.get(BASE + "/history").text
    assert ask(outsider, 'shipment count by vendor dataset="Shipments"')["rows"] == []
    assert ask(analyst, "top five", run)["state"] == "clarify"
    assert (
        analyst.post(
            BASE + "/ask", json={"question": "total products"}, headers={"x-csrf-token": "bad"}
        ).status_code
        == 403
    )


def test_benchmark(analyst):
    from analytics_cases import REFERENCE, cases, holdout

    def norm(value):
        if value is None or isinstance(value, str):
            return value
        return round(float(value), 6)

    records = []
    runs = {}
    with engine(True).begin() as db:
        db.exec_driver_sql("SET TRANSACTION READ ONLY")
        for i, case in enumerate(cases + holdout):
            question, target, *args = case
            expected = None
            if args:
                expected = [
                    [norm(v) for v in row] for row in db.exec_driver_sql(REFERENCE + args[0])
                ]
            start = time.perf_counter()
            response = analyst.post(
                BASE + "/ask",
                json={
                    "question": question,
                    "previous": runs.get(args[1]) if len(args) > 1 else None,
                },
            )
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            r = response.json()
            runs[i] = r.get("id")
            actual = r.get("state", "error")
            plan = r.get("plan", {})
            metric = plan.get("metric", actual)
            result = None
            if actual == "answered":
                result = [
                    [
                        norm(row[k])
                        for k in dict.fromkeys(
                            [plan["group"], "currency", "freight_currency", "value"]
                        )
                        if k in row
                    ]
                    for row in r["rows"]
                ]
            records.append(
                {
                    "question": question,
                    "split": "held-out" if i >= len(cases) else "development",
                    "target": target,
                    "actual": metric,
                    "expected": expected,
                    "result": result,
                    "latency_ms": elapsed,
                    "supported": bool(args),
                    "plan_valid": "sql" in r,
                    "executed": actual == "answered",
                    "metric_correct": target == metric,
                    "numeric_correct": result == expected if args else None,
                    "correct": metric == target and result == expected,
                }
            )
    supported = [r for r in records if r["supported"]]

    def rate(rows, key="correct"):
        return sum(r[key] for r in rows) / len(rows)

    times = sorted(r["latency_ms"] for r in records)
    summary = {
        "mode": "offline",
        "questions": len(records),
        "plan_validity": rate(supported, "plan_valid"),
        "execution": rate(supported, "executed"),
        "supported_accuracy": rate(supported),
        "metric_accuracy": rate(supported, "metric_correct"),
        "numeric_accuracy": rate(supported, "numeric_correct"),
        "held_out": rate(records[len(cases) :]),
        "p50_ms": median(times),
        "p95_ms": times[int(len(times) * 0.95)],
        "tokens": None,
        "cost": None,
        **{
            k: rate([r for r in records if r["target"] == k])
            for k in ("denied", "unavailable", "clarify")
        },
    }
    output = Path(__file__).resolve().parents[2] / "artifacts/evaluation"
    output.mkdir(parents=True, exist_ok=True)
    (output / "copilot.json").write_text(
        json.dumps({"summary": summary, "examples": records, "llm": "not run"}, indent=2)
    )
    with (output / "copilot.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=records[0])
        writer.writeheader()
        writer.writerows(records)
    print(summary)
    for r in records:
        if not r["correct"]:
            print(r)
    assert len({r["question"] for r in records}) >= 60
    assert summary["execution"] >= 0.95 and summary["supported_accuracy"] >= 0.9
    assert summary["denied"] == summary["clarify"] == summary["unavailable"] == 1


def test_public_shipments(api):
    """Separate smoke check against a direct grouping of the pinned SCMS CSV."""
    admin = login(api)
    datasets = "/api/v1/datasets"
    if not any(x["name"] == "SCMS.csv" for x in admin.get(datasets + "/samples").json()):
        pytest.skip("Prepare SCMS.csv first")
    source = admin.post(
        "/api/v1/sources", json={"name": "SCMS verification", "domain": "Shipments"}
    ).json()["id"]
    data = {"sample": "SCMS.csv", "name": "SCMS verification", "source_id": source}
    preview = admin.post(datasets + "/upload", data=data).json()
    data.update(checksum=preview["checksum"], mapping=json.dumps(preview["mapping"]))
    url = datasets + "/" + preview["id"] + "/confirm-mapping"
    assert admin.post(url, data=data).status_code == 201
    answer = ask(admin, 'Late delivery rate dataset="SCMS verification"')
    assert answer["rows"] == [
        {
            "identified_count": 7030,
            "eligible": 7020,
            "excluded_dates": 10,
            "late": 798,
            "value": pytest.approx(798 / 7020),
        }
    ], answer


def test_empty_denominator_and_session_scope(api, analyst):
    from app.analytics import reader
    from app.security import cookie, digest

    assert ask(analyst, 'Late delivery rate vendor="Absent"')["state"] == "clarify"
    assert ask(analyst, 'Missing price rate manufacturer="Absent"')["rows"] == [
        {"products": 0, "missing": 0, "value": None}
    ]
    first = login(api)
    other = login(api, "analyst")
    run = ask(first, "Total products")["id"]
    assert run not in other.get(BASE + "/history").text
    assert (
        other.post(BASE + "/ask", json={"question": "top five", "previous": run}).status_code
        == 404
    )
    ticket = digest(first.cookies[cookie])
    assert first.post("/api/v1/auth/logout").is_success
    assert first.get(BASE + "/history").status_code == 401
    with reader(os.environ["PGDATABASE"]).begin() as conn:
        conn.execute(text("SELECT set_config('sg.ticket',:d,true)"), {"d": ticket})
        assert conn.scalar(text("SELECT analytics.workspace()")) is None


def test_source_question(analyst):
    result = ask(analyst, "Which sources have unresolved duplicates?")
    assert result["rows"] == [{"system": "Lab Products", "value": 1}]
    assert ask(analyst, "Top five", result["id"])["rows"] == result["rows"]
