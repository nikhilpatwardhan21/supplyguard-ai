from conftest import login
from test_quality import upload

from app.matching import features, fit_index, heuristic, product, retrieve
from evaluate_matches import split


def test_model_and_unit_conflict():
    a = product(
        {"name": "ＨＰ XZ-123 32 gigabytes", "price": "10", "currency": "USD", "unit": "kg"}
    )
    b = product(
        {"name": "Hewlett Packard XZ123 32GB", "price": "20", "currency": "EUR", "unit": "kg"}
    )
    c = product({"name": "HP XZ999 64GB", "unit": "ml"})
    assert a["model"] == b["model"] == {"xz123"}
    x = features(a, b, 0.5, 0.5, 0.5)
    y = features(a, c, 0.5, 0.5, 0.5)
    assert x[7] and x[11] and x[15]
    assert y[8] and y[12] and y[14]
    assert heuristic(x) > heuristic(y)
    ranks, items = next(retrieve([a], [c, b], fit_index([c, b])))
    assert ranks["Model"] == [1] and list(items) == [1, 0]


def test_no_shared_identity():
    ids = ["La", "Lb", "Rx", "Ry"] + ["L" + str(i) for i in range(50)]
    links = {("a", "x"), ("a", "y"), ("b", "x")}
    parts = split(ids, links)
    assert len({parts[p] for p in ids[:4]}) == 1
    assert set(parts.values()) == {"train", "test", "validation"}
    assert parts == split(ids[::-1], links)


def test_matching(api, tmp_path, monkeypatch):
    c = login(api, "steward")
    a = login(api, "analyst")
    w = login(api, "admin", "west")
    source = c.post(
        "/api/v1/sources", json={"name": "Match fixtures", "domain": "Products"}
    ).json()["id"]
    left = upload(c, source, b"sku,name\nA,Sony TV KDL123\nB,", "Left TV")
    right = upload(c, source, b"sku,name\nC,Sony TV KDL123\nD,Sony TV KDL456", "Right TV")
    body = {"target": right.split("/")[-1], "version": 1, "target_version": 1}
    path = left + "/match"
    assert a.post(path, json=body).status_code == 403
    assert w.post(path, json=body).status_code == 404
    assert c.post(right + "/match", json=body).status_code == 422
    r = c.post(path, json=body)
    assert r.status_code == 200, r.text
    run = r.json()["id"]
    assert c.post(path, json=body).json()["id"] == run
    url = "/api/v1/matches?run_id=" + run
    assert not w.get(url).json()["items"]
    items = a.get(url).json()["items"]
    assert len(items) == 2
    assert items[0]["target"]["sku"] == "C"
    assert items[0]["evidence"]["methods"]["Model"] == 1
    assert len(a.get(url + "&search=KDL456").json()["items"]) == 1
    detail = "/api/v1/matches/" + items[0]["id"]
    assert w.get(detail).status_code == 404
    assert a.post(detail + "/mark-distinct").status_code == 403
    assert w.post(detail + "/mark-distinct").status_code == 404
    for state in ["Deferred", "Investigate", "Merge review"]:
        assert c.post(detail + "/review", json={"state": state}).json()["state"] == state
    for _ in range(2):
        assert c.post(detail + "/mark-distinct").json()["state"] == "Distinct"
    assert a.get(detail).json()["state"] == "Distinct"
    assert len(a.get(url + "&stage=Pending").json()["items"]) == 1
    assert a.get("/api/v1/match-runs").json()[0]["details"]["total"] == 2
    assert w.get("/api/v1/match-runs").json() == []
    monkeypatch.setattr("app.match_api.MODEL_DIR", tmp_path)
    assert c.post(path, json=body).json()["mode"] == "Lexical heuristic"
    spans = c.get("/api/v1/operations/diagnostics").json()["events"]
    assert {"Retrieval", "Classification", "Embeddings"} <= {s["stage"] for s in spans}
    assert any(s["category"] == "Model unavailable" and s["status"] == "Skipped" for s in spans)
    assert any(s["stage"] == "Classification" and s["processed"] == 2 for s in spans)


def test_catalogue_scale(api):
    import json

    import pytest

    c = login(api)
    samples = {item["name"] for item in c.get("/api/v1/datasets/samples").json()}
    if not {"Abt.csv", "Buy.csv"} <= samples:
        pytest.skip("Prepare Abt and Buy sample files")
    ids = []
    for name in ("Abt.csv", "Buy.csv"):
        source = c.post(
            "/api/v1/sources", json={"name": "Review " + name, "domain": "Products"}
        ).json()["id"]
        data = {"source_id": source, "name": "Review " + name, "sample": name}
        p = c.post("/api/v1/datasets/upload", data=data).json()
        ids.append(p["id"])
        data.update(mapping=json.dumps(p["mapping"]), checksum=p["checksum"])
        assert (
            c.post("/api/v1/datasets/" + p["id"] + "/confirm-mapping", data=data).status_code
            == 201
        )
    response = c.post(
        "/api/v1/datasets/" + ids[0] + "/match",
        json={"target": ids[1], "version": 1, "target_version": 1},
    )
    assert response.status_code == 200, response.text
    run = response.json()["id"]
    summary = next(r["details"] for r in c.get("/api/v1/match-runs").json() if r["id"] == run)
    print(summary, flush=True)
    assert summary["total"] == 1081 * 20
    url = "/api/v1/matches?run_id=" + run
    first = c.get(url).json()
    assert first["more"] and len(first["items"]) == 20
    assert c.get(url + "&offset=20").json()["items"][0]["id"] != first["items"][0]["id"]
    assert all(1 <= item["evidence"]["rank"] <= 20 for item in first["items"])
    results = c.get(url + "&search=EZXS88W").json()["items"]
    assert any(
        r["source"]["sku"] == "38477" and r["target"]["sku"] == "10011646" for r in results
    )
