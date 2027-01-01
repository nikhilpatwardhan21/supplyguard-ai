from concurrent.futures import ThreadPoolExecutor

from conftest import login

from app.operations import Scenario, estimate, evaluation

BASE = "/api/v1/operations"


def test_estimate(api):
    body = {"records": 10000, "manual": 2, "assisted": 0.5, "hourly": 300, "operating": 5000}
    c = login(api, "analyst")
    result = c.post(BASE + "/estimate", json=body).json()
    assert (
        float(result["hours"]) == 250
        and float(result["gross"]) == 75000
        and float(result["net"]) == 70000
    )
    assert estimate(Scenario(**{**body, "manual": 0.5, "assisted": 2}))["net"] == -80000
    assert c.post(BASE + "/estimate", json={**body, "records": -1}).status_code == 422
    assert c.post(BASE + "/erp", json={}).status_code == 403


def test_replay_and_dashboard(api):
    c = login(api, "steward")
    other = login(api, "admin", "west")
    assert c.post(BASE + "/erp", json={"simulate_failure": True}).status_code == 503
    assert not any(
        v["name"] == "Simulated ERP - Materials"
        for v in c.get(BASE + "/overview").json()["versions"]
    )
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: c.post(BASE + "/erp", json={}).json(), range(2)))
    assert sorted(r["state"] for r in replies) == ["Already imported", "Imported"]
    key = replies[0]["id"]
    assert c.post(BASE + "/erp", json={}).json()["version"] == 1
    path = BASE + "/overview?dataset=" + key
    assert c.get(path).json()["totals"]["total"] == 3
    assert other.get(path).json()["versions"] == []
    assert (
        other.post(
            "/api/v1/analytics/ask", json={"question": "Total products", "dataset_id": key}
        ).status_code
        == 404
    )
    for revision in [1, 2]:
        if revision == 2:
            assert c.post(BASE + "/erp", json={"revision": 2}).json()["version"] == 2
        result = c.post("/api/v1/datasets/" + key + "/analyse", json=None)
        assert result.status_code == 200, result.text
    data = c.get(path).json()
    assert len(data["versions"]) == 2 and len(data["trends"]) == 2
    assert data["totals"]["total"] == 3
    assert c.get(path + "&since=2099-01-01").json()["versions"] == []
    assert c.get(path + "&since=2030-01-01&until=2001-01-01").status_code == 422
    report = c.get(BASE + "/quality.csv?dataset=" + key)
    assert report.status_code == 200 and len(report.text.splitlines()) == 3
    assert "Simulated ERP" in report.text
    assert c.post(
        "/api/v1/analytics/ask", json={"question": "Total products", "dataset_id": key}
    ).json()["rows"] == [{"value": 3}]
    diagnostic = c.get(BASE + "/diagnostics").json()
    events = [e for e in diagnostic["events"] if e["dataset_id"] == key]
    assert any(e["category"] == "ERP unavailable" and e["status"] == "Failed" for e in events)
    assert {
        "Upload",
        "Schema detection",
        "Mapping",
        "Validation",
        "Normalisation",
        "Scoring",
        "Anomaly detection",
    } <= {e["stage"] for e in events}
    assert all(e["duration_ms"] >= 0 and e["ended_at"] >= e["started_at"] for e in events)
    assert key not in other.get(BASE + "/diagnostics").text
    assert diagnostic["settings"]["Schema"] == "007"


def test_reference_is_opt_in_and_never_masks_local_results(tmp_path, monkeypatch):
    monkeypatch.setenv("EVALUATION_DIR", str(tmp_path))
    monkeypatch.delenv("DEMO_REFERENCE", raising=False)
    assert evaluation() == {}
    monkeypatch.setenv("DEMO_REFERENCE", "1")
    report = evaluation()["matching"]
    assert report["reference"] and report["links"] == 220
    assert report["hits"]["Hybrid"]["5"] == 220
    (tmp_path / "results.json").write_text("{}")
    assert evaluation() == {}
