import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from conftest import login
from sqlalchemy.exc import SQLAlchemyError

from app import ingestion

base = "/api/v1/datasets"


def setup(api):
    c = login(api)
    source = c.post("/api/v1/sources", json={"name": "Staging tests", "domain": "Products"})
    if source.status_code == 409:
        source_id = next(
            s["id"] for s in c.get("/api/v1/sources").json() if s["name"] == "Staging tests"
        )
    else:
        source_id = source.json()["id"]
    return c, source_id


def test_atomic_failure(api, monkeypatch):
    c, sid = setup(api)
    files = {"file": ("catalogue.csv", b"sku,name\n" + b"001,motor\n" * 401)}
    data = {"source_id": sid, "name": "Rollback"}
    p = c.post(base + "/upload", data=data, files=files).json()
    url = base + "/" + p["id"]
    data.update(checksum=p["checksum"], mapping=json.dumps(p["mapping"]))
    real = ingestion.normalize
    n = 0

    def injected(*args):
        nonlocal n
        n += 1
        if n == 401:
            raise SQLAlchemyError("simulate a failure after one successful batch")
        return real(*args)

    monkeypatch.setattr(ingestion, "normalize", injected)
    assert c.post(url + "/confirm-mapping", data=data, files=files).status_code == 503
    assert n == 401 and c.get(url).status_code == 404
    monkeypatch.setattr(ingestion, "normalize", real)
    assert c.post(url + "/confirm-mapping", data=data, files=files).json()["version"] == 1


def test_simultaneous_submission(api):
    first, sid = setup(api)
    second = login(api, "steward")
    files = {"file": ("p.csv", b"sku,name\nP1,motor\n")}
    data = {"source_id": sid, "name": "Race"}
    p = first.post(base + "/upload", data=data, files=files).json()
    url = base + "/" + p["id"]
    data.update(checksum=p["checksum"], mapping=json.dumps(p["mapping"]))

    def save(c):
        return c.post(url + "/confirm-mapping", data=data, files=files).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(save, [first, second])) == [201, 409]
    assert len(first.get(url + "/versions").json()) == 1


def test_seed_is_reproducible(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts" / "seed_demo.py"
    spec = importlib.util.spec_from_file_location("generator", script)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    generator.generate(root=tmp_path)
    folder = tmp_path / "synthetic"
    first = (folder / "manifest.json").read_bytes()
    generator.generate(root=tmp_path)
    assert first == (folder / "manifest.json").read_bytes()
    assert (tmp_path / "labels" / "faults.json").is_file()
    assert not (folder / "faults.json").exists()
    assert {k: v["rows"] for k, v in json.loads(first).items()} == {
        "products.csv": 5000,
        "suppliers.csv": 200,
        "orders.csv": 10000,
        "inventory.csv": 5000,
    }
