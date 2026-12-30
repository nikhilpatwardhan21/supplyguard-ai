import csv
import io
import json
from datetime import date

import pytest
from conftest import login
from fastapi import HTTPException
from openpyxl import Workbook

from app import ingestion
from app.tabular import normalize, parse, safe_csv, schema

BASE = "/api/v1/datasets"


def source(client, domain):
    return client.post("/api/v1/sources", json={"name": domain, "domain": domain}).json()["id"]


def test_import(api):
    c = login(api, "steward")
    analyst = login(api, "analyst")
    other = login(api, "admin", "west")
    data = {"name": "Catalogue", "source_id": source(c, "Products")}
    files = {
        "file": (
            "p.csv",
            b'code,name,price\n001,Test,"$1,000.00"\n2,=BAD,bad\n3,,42\n4,Name,1,extra',
        )
    }
    for client, status in ((analyst, 403), (other, 404), (c, 200)):
        r = client.post(BASE + "/upload", data=data, files=files)
        assert r.status_code == status
    p = r.json()
    url = BASE + "/" + p["id"]
    confirm = url + "/confirm-mapping"
    assert c.get(url).status_code == 404
    assert p["total"] == 4 and "sku" not in p["mapping"]
    data.update(checksum=p["checksum"], mapping=json.dumps(p["mapping"]))
    assert c.post(confirm, data=data, files=files).status_code == 422
    data["mapping"] = json.dumps(dict(p["mapping"], sku="code"))
    assert (
        c.post(confirm, data=data, files={"file": ("p.csv", b"code,name\n3,x")}).status_code
        == 409
    )
    assert analyst.post(confirm, data=data, files=files).status_code == 403
    result = c.post(confirm, data=data, files=files)
    assert result.status_code == 201
    counts = result.json()["counts"]
    assert (counts["accepted"], counts["rejected"], counts["missing"]) == (1, 3, 1)
    assert c.post(confirm, data=data, files=files).status_code == 409
    assert c.post(BASE + "/upload", data=data, files=files).json()["duplicate"] == 1
    assert analyst.get(BASE).json()[0]["version"] == 1
    for path in ("", "/preview", "/versions", "/export"):
        assert other.get(url + path).status_code == 404
    rows = c.get(url + "/preview").json()["rows"]
    assert rows[0]["normalized"] == {
        "sku": "001",
        "name": "Test",
        "price": "1000.00",
        "currency": "USD",
    }
    assert rows[0]["raw"][2] == "$1,000.00"
    rejects = list(csv.reader(io.StringIO(c.get(url + "/export?status=rejected").text)))
    assert len(rejects) == 4 and "'=BAD" in rejects[1] and "extra" in rejects[3][2]
    assert len(analyst.get(url + "/export").text.splitlines()) == 2
    data["mapping"] = json.dumps({"name": "name", "sku": "code"})
    files = {"file": ("p.csv", b"code,name\n1,x")}
    data["checksum"] = c.post(BASE + "/upload", data=data, files=files).json()["checksum"]
    assert c.post(confirm, data=data, files=files).json()["version"] == 2
    assert [v["version"] for v in c.get(url + "/versions").json()] == [2, 1]
    assert c.get(url + "/preview?version=1&status=rejected").json()["rows"][0]["line"] == "3"
    assert c.get(url).json()["counts"]["total"] == 1


def test_excel(api):
    c = login(api)
    data = {"name": "January", "source_id": source(c, "Purchase orders")}
    wb = Workbook()
    wb.active.append(["order_id", "sku", "quantity", "order_date", "unit"])
    wb.active.append(["A", "002", 2, date(2026, 1, 2), "KGS"])
    buf = io.BytesIO()
    wb.active.append(["B", "003", 5])
    wb.save(buf)
    files = {"file": ("orders.xlsx", buf.getvalue())}
    p = c.post(BASE + "/upload", data=data, files=files).json()
    url = BASE + "/" + p["id"]
    data.update(checksum=p["checksum"], mapping=json.dumps(p["mapping"]))
    assert c.post(url + "/confirm-mapping", data=data, files=files).status_code == 201
    rows = c.get(url + "/preview").json()["rows"]
    assert rows[1]["errors"] == [] and rows[1]["normalized"]["unit"] is None
    row = rows[0]["normalized"]
    assert row["unit"] == "kg" and row["order_date"] == "2026-01-02"


@pytest.mark.parametrize(
    "payload,filename",
    [
        (b"not excel", "bad.xlsx"),
        (b"id,id\n1,x", "bad.csv"),
        (b"x\n", "empty.csv"),
        (b"x,y\n\x00,2", "bin.csv"),
        (b"hi", "test.xls"),
        (b'x,y\n"broken', "bad.csv"),
    ],
)
def test_bad_file(payload, filename):
    with pytest.raises(HTTPException):
        parse(payload, filename)


def test_limit_and_csrf(api, monkeypatch):
    c = login(api)
    data = {"source_id": source(c, "Inventory"), "name": "Stock"}
    monkeypatch.setattr(ingestion, "MAX_BYTES", 5)
    files = {"file": ("file.csv", b"sku,name\n2,x")}
    assert c.post(BASE + "/upload", data=data, files=files).status_code == 413
    assert (
        c.post(
            BASE + "/upload", data=data, files=files, headers={"x-csrf-token": "invalid"}
        ).status_code
        == 403
    )


def test_parsing():
    h, r, enc = parse("SKU;Name\n003;Café".encode("cp1252"), "data.csv")
    assert enc == "cp1252" and r[0][1] == "Café"
    assert safe_csv(" =3").startswith("'")
    h = ["ID", "Vendor", "Freight Cost (USD)", "Scheduled Delivery Date"]
    required, _, mapping = schema("Shipments", h)
    result, errors, warnings, _ = normalize(
        ["2", "ABC", "Freight Included in Commodity Cost", "2-Jun-06"], h, mapping, required
    )
    assert (
        not errors
        and warnings
        and result["freight"] is None
        and result["scheduled"] == "2006-06-02"
    )


def test_all_prepared_samples(api):
    c = login(api)
    samples = c.get(BASE + "/samples").json()
    if not samples:
        pytest.skip("Prepare sample files to exercise the full imports")
    assert all("mapping" not in s["name"].lower() for s in samples)
    for item in samples:
        data = {"sample": item["name"], "source_id": source_named(c, item), "name": item["name"]}
        p = c.post(BASE + "/upload", data=data).json()
        assert len(p["preview"]) == 20 and p["origin"] == item["origin"]
        data.update(checksum=p["checksum"], mapping=json.dumps(p["mapping"]))
        url = BASE + "/" + p["id"]
        r = c.post(url + "/confirm-mapping", data=data)
        assert r.status_code == 201
        counts = r.json()["counts"]
        print(item["name"], counts)
        assert counts["accepted"] + counts["rejected"] == counts["total"] == item["rows"]
        assert counts["accepted"] > 0
        if item["origin"] == "Public":
            assert counts["rejected"] == 0
        assert len(c.get(url + "/preview?offset=20").json()["rows"]) == 20


def source_named(c, item):
    return c.post(
        "/api/v1/sources", json={"name": item["name"], "domain": item["domain"]}
    ).json()["id"]
