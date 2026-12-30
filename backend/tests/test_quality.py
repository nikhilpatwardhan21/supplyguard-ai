import json
from datetime import date

import pytest
from conftest import login

from app.quality import WEIGHTS, Settings, analyse
from app.tabular import schema


def compute(domain, headers, rows, settings=None, refs=None, previous=None):
    headers = headers.split()
    return analyse(
        domain,
        headers,
        schema(domain, headers)[2],
        rows,
        settings or Settings(),
        date(2026, 1, 2),
        refs,
        previous,
    )


def test_hand_score_renormalizes():
    result, profiles, issues = compute(
        "Products", "sku name price", [["A", "Motor", "10"], ["B", "Pump", ""]]
    )
    assert result["dimensions"]["Completeness"]["checks"] == 6
    assert result["weight_sum"] == 70
    assert result["score"] == round(100 * (25 * 5 / 6 + 25 + 20) / 70, 2)
    assert result["dimensions"]["Timeliness"]["score"] is None
    assert profiles[2]["stats"]["mean"] == 10
    assert profiles[2]["missing_pct"] == 50
    assert len(issues) == 1 and issues[0]["evidence"]["line"] == 3


def test_only_equivalent_population_can_be_compared():
    def population(a, b):
        return compute("Products", "sku name", [[a, "Rotor"], [b, "Fan"]])[0]["population"]

    assert population("A", "B") == population("B", "A")
    assert population("A", "B") != population("A", "C")
    assert population("A", "A") is None
    assert population("A", "") is None


def test_only_unavailable_weights():
    settings = Settings(weights={k: int(k == "Timeliness") for k in WEIGHTS})
    result, _, _ = compute("Products", "sku name", [["AA", "Valve"]], settings)
    assert result["score"] is None


def test_invalid_and_conflicting():
    result, profiles, issues = compute(
        "Products",
        "sku name price updated_at category",
        [
            ["A", "Motor", "100", "2020-01-01", "Test"],
            ["A", "Pump", "-1", "not-a-date", "Tools"],
            ["?", "", "invalid", "", ""],
        ],
        Settings(categories=["Tools"]),
    )
    assert {
        "Invalid format",
        "Identifier conflict",
        "Repeated identifier",
        "SKU format",
        "Freshness",
        "Positive price",
        "Allowed category",
        "Required field",
    } <= {i["rule"] for i in issues}
    assert profiles[2]["invalid"] == 1 and profiles[2]["stats"]["median"] == 49.5
    assert result["dimensions"]["Timeliness"]["score"] == 0


def test_supplier_email_and_orders():
    _, _, issues = compute("Suppliers", "name email", [["ABC", "broken"]])
    assert issues[0]["rule"] == "Valid email"
    _, _, issues = compute(
        "Purchase orders",
        "order_id sku quantity unit amount price order_date scheduled supplier_id",
        [["1", "x", "-2", "g", "10", "2", "2026-01-02", "2026-01-01", "99"]],
        refs={"sku": {"x": "kg"}, "supplier_id": {"2": None}},
    )
    assert {
        "Non-negative quantity",
        "Line total",
        "Date order",
        "Reference lookup",
        "Compatible units",
    } <= {i["rule"] for i in issues}


def test_currency_and_pack_grouping():
    rows = [[str(i), "Bolt", "10", "USD", "10"] for i in range(12)] + [
        ["b", "Bolt", "999", "INR", "10"],
        ["c", "Bolt", "900", "USD", "50"],
        ["d", "Bolt", "500", "USD", "10"],
    ]
    summary, _, issues = compute("Products", "sku name price currency pack_size", rows)
    assert [i["index"] for i in issues if i["rule"] == "Statistical outlier"] == [14]
    assert summary["insufficient"]["Peer group too small"] == 2
    assert issues[0]["evidence"]["peers"] == 13


def test_known_anomaly_methods():
    rows = [[str(i), "Bolt", str(i + 1), "USD"] for i in range(100)] + [
        ["big", "Bolt", "2500", "USD"]
    ]
    _, _, issues = compute("Products", "sku name price currency", rows)
    assert issues[0]["evidence"]["isolation_score"] is not None
    assert issues[0]["evidence"]["method"] == "IQR + MAD"


def upload(c, source, body, name="Audit"):
    data = {"source_id": source, "name": name}
    files = {"file": ("fixture.csv", body)}
    p = c.post("/api/v1/datasets/upload", data=data, files=files).json()
    url = "/api/v1/datasets/" + p["id"]
    data.update(mapping=json.dumps(p["mapping"]), checksum=p["checksum"])
    assert c.post(url + "/confirm-mapping", data=data, files=files).status_code == 201
    return url


def test_run_persistence_permissions_and_history(api):
    c = login(api)
    a = login(api, "analyst")
    s = login(api, "steward")
    west = login(api, "admin", "west")
    source = c.post("/api/v1/sources", json={"name": "Checks", "domain": "Products"}).json()["id"]
    url = upload(
        c, source, b"sku,name,price,currency\nA,Motor,12,INR\nA,Pump,-5,INR\nB,Valve,bad,INR"
    )
    assert c.get(url + "/health").json()["history"] == []
    assert a.post(url + "/analyse").status_code == 403
    assert s.post(url + "/analyse", json={"max_age_days": 10}).status_code == 403
    assert c.post(url + "/analyse", json={"weights": {"Validity": 2}}).status_code == 422
    r = s.post(url + "/analyse")
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["metrics"]["total"] == 3
    assert s.post(url + "/analyse").json()["run_id"] == run["run_id"]
    assert len(a.get(url + "/health").json()["history"]) == 1
    assert a.get(url + "/profile").json()[2]["invalid"] == 1
    path = "/api/v1/quality/issues"
    params = {
        "run_id": run["run_id"],
        "rule": "Positive price",
        "state": "Open",
        "anomalies": "true",
        "source_id": source,
    }
    report = a.get(path, params=params).json()
    assert report["total"] == 1
    detail = path + "/" + report["items"][0]["id"]
    assert a.get(detail).json()["original"][2] == "-5"
    assert west.get(detail).status_code == 404
    assert west.get(url + "/health").status_code == 404
    assert west.get(url + "/profile").status_code == 404
    assert west.get(path, params=params).json()["total"] == 0
    assert west.post(url + "/analyse").status_code == 404
    assert (
        c.post(url + "/analyse", json={"severity": {"Positive price": "Critical"}}).status_code
        == 200
    )
    upload(c, source, b"sku,name,price,currency\nB,Valve,80,INR\nC,Pump,40,INR")
    assert s.post(url + "/analyse").json()["metrics"]["score"] == 100
    assert len(a.get(url + "/health").json()["history"]) == 3
    assert a.get(url + "/profile", params={"run_id": run["run_id"]}).json()[2]["invalid"] == 1


def test_versions_and_foreign_keys(api):
    c = login(api)
    source = c.post("/api/v1/sources", json={"name": "Comparisons", "domain": "Products"}).json()[
        "id"
    ]
    url = upload(c, source, b"sku,name,price,currency\nA,Motor,12,INR")
    upload(c, source, b"sku,name,price,currency\nA,Motor,120,INR")
    result = c.post(url + "/analyse").json()
    assert result["metrics"]["anomalies"] == {"Previous version": 1}
    target = c.post("/api/v1/sources", json={"name": "Counts", "domain": "Inventory"}).json()[
        "id"
    ]
    inv = upload(c, target, b"sku,warehouse,unit,quantity\nB,WH,kg,3")
    assert (
        c.post(inv + "/analyse", json={"product_catalog": url.split("/")[-1]}).json()["metrics"][
            "dimensions"
        ]["Consistency"]["failures"]
        == 1
    )


@pytest.mark.parametrize(
    "name",
    [
        "Abt.csv",
        "Buy.csv",
        "SCMS.csv",
        "products.csv",
        "inventory.csv",
        "suppliers.csv",
        "orders.csv",
    ],
)
def test_prepared_quality(api, name):
    c = login(api)
    sample = next(
        (x for x in c.get("/api/v1/datasets/samples").json() if x["name"] == name), None
    )
    if not sample:
        pytest.skip("Prepare the sample fixtures")
    source = c.post(
        "/api/v1/sources", json={"name": "Quality " + name, "domain": sample["domain"]}
    ).json()["id"]
    data = {"source_id": source, "name": name, "sample": name}
    p = c.post("/api/v1/datasets/upload", data=data).json()
    url = "/api/v1/datasets/" + p["id"]
    data.update(mapping=json.dumps(p["mapping"]), checksum=p["checksum"])
    assert c.post(url + "/confirm-mapping", data=data).status_code == 201
    r = c.post(url + "/analyse")
    assert r.status_code == 200, r.text
    m = r.json()["metrics"]
    print(name, m["score"], m["issue_count"])
    assert m["total"] == sample["rows"]
    assert len(c.get(url + "/profile").json()) == len(p["headers"])
    assert (
        c.get("/api/v1/quality/issues", params={"run_id": r.json()["run_id"]}).json()["total"]
        == m["issue_count"]
    )
